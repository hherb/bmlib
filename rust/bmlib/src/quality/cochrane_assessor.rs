// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

//! Cochrane-aligned study assessment.
//!
//! A port of `bmlib/quality/cochrane_assessor.py`. Produces a
//! [`CochraneStudyAssessment`] — the Cochrane Handbook's study-characteristics
//! table plus the nine-domain Risk of Bias assessment — from a paper's title and
//! text.
//!
//! Text larger than one context is reduced to an evidence digest by
//! `bmlib.context_processor` first, so the nine-domain judgement is always made
//! once, over content that fits. Truncation is not an option here: allocation
//! concealment and blinding live in Methods and attrition in Results, so a
//! head-of-string cut drops exactly the evidence the domains are about. "Fits" is
//! checked by **measuring the digest**, not by trusting the harness's own
//! `ProcessingStatus` — a status of `TRUNCATED` names the harness's recursion
//! ceiling, not the size of what it produced, so a digest that is still
//! oversized after condensing is refused rather than judged.
//!
//! Reference: Cochrane Handbook for Systematic Reviews of Interventions
//! (<https://training.cochrane.org/handbook>).
//!
//! # The condensation seam
//!
//! The Python condenses by constructing an `LLMChunkProcessor` over itself, and
//! both halves are ported: [`LlmCondenser`] is the assessor-as-agent map-reduce,
//! over the ported harness and this module's own prompts and query. The
//! [`Condenser`] trait is the seam a caller with a different map-reduce supplies.
//! This module keeps the **rules** the Python applies to whatever a condenser
//! returns: a failed run, an empty digest and an oversized digest are all refused,
//! and a run that did not complete cleanly attaches a note saying so. With no
//! condenser configured an oversized paper is refused rather than sent whole — see
//! [`CochraneAssessor::assess`].
//!
//! *The three sentences above said `LLMChunkProcessor` "is not ported (it follows
//! the `llm` package), so the map-reduce is a `Condenser` the caller supplies"*
//! — which its own `use` line contradicted. Written when only the harness and the
//! prompts were ported; [`LlmCondenser`] arrived later and the paragraph was not
//! revisited.

use crate::context_processor::llm_processor::{
    ContextModel, LlmChunkProcessor, ModelCallError, PromptTemplates, RequestFailure,
};
use crate::context_processor::{
    summarise_batch_errors, ProcessingConfig, ProcessingResult, ProcessingStatus, ProgressInfo,
};
use crate::llm::LLMMessage;
use crate::pyvalue::{python_repr, python_str, python_strip, truthy};
use crate::quality::agent_chat::{format_template, stopped_by_host, JsonChat};
use crate::quality::cochrane_models::{
    CochraneInterventions, CochraneNotes, CochraneOutcomes, CochraneParticipants,
    CochraneRiskOfBias, CochraneStudyAssessment, CochraneStudyCharacteristics, RiskOfBiasItem,
    RiskOfBiasJudgement, ROB_JUDGEMENT_UNCLEAR,
};
use crate::quality::json_fields;
use serde_json::Value;
use std::sync::Arc;

/// Text longer than this is condensed before assessment.
///
/// Roughly 12k tokens, so a whole research paper usually passes through
/// uncondensed while still leaving room in a 32k-token window for the
/// ~4k-character prompt and a 16384-token answer. The context processor's own
/// 4000-character default would condense almost every full text and most long
/// abstracts.
pub const DEFAULT_CONDENSE_THRESHOLD_CHARS: usize = 48_000;

/// Whole assessment attempts before giving up.
///
/// `chat_json` retries transport and JSON-shape failures inside each one; this
/// outer bound covers a reply that **parses but carries no risk-of-bias
/// section**. Two, not three: a model that omits it twice has misread the
/// prompt, and the bound keeps the worst case at six model calls rather than
/// nine.
const ASSESSMENT_ATTEMPTS: usize = 2;

/// Stand-in support text for a domain the model did not report.
const NO_INFORMATION: &str = "Not reported or insufficient information to assess";

/// The default sampling temperature, as the Python's `__init__` sets it.
pub const DEFAULT_TEMPERATURE: f64 = 0.1;

/// The default output ceiling, as the Python's `__init__` sets it.
///
/// The reply carries nine judgements with their supporting text plus the
/// characteristics table, so it is substantially larger than Tier 3's, and a reasoning
/// model's thinking counts against it (#995).
pub const DEFAULT_MAX_TOKENS: i64 = 16384;

/// `BaseAgent.chat_json`'s own default, which the Python tiers do not override.
pub const DEFAULT_MAX_RETRIES: usize = 3;

/// The nine Cochrane domains: response key, domain name, bias type, outcome type.
///
/// One table rather than nine hand-written constructor calls, and the source of
/// the `bias_type` values [`crate::quality::collapse_risk_of_bias`] groups by.
pub const ROB_DOMAINS: [(&str, &str, &str, Option<&str>); 9] = [
    (
        "random_sequence_generation",
        "Random sequence generation",
        "selection bias",
        None,
    ),
    (
        "allocation_concealment",
        "Allocation concealment",
        "selection bias",
        None,
    ),
    (
        "baseline_outcome_measurements",
        "Baseline outcome measurements",
        "selection bias",
        None,
    ),
    (
        "baseline_characteristics",
        "Baseline characteristics",
        "selection bias",
        None,
    ),
    (
        "blinding_participants_personnel",
        "Blinding of participants and personnel",
        "performance bias",
        None,
    ),
    (
        "blinding_outcome_assessment_subjective",
        "Blinding of outcome assessment (subjective outcomes)",
        "detection bias",
        Some("subjective"),
    ),
    (
        "blinding_outcome_assessment_objective",
        "Blinding of outcome assessment (objective outcomes)",
        "detection bias",
        Some("objective"),
    ),
    (
        "incomplete_outcome_data",
        "Incomplete outcome data",
        "attrition bias",
        None,
    ),
    (
        "selective_reporting",
        "Selective reporting",
        "reporting bias",
        None,
    ),
];

/// The system prompt, copied byte-for-byte from the Python.
pub const COCHRANE_SYSTEM_PROMPT: &str = "\
You are a medical research methodologist specialising in systematic reviews \
and Cochrane methodology.

CRITICAL RULES:
1. Extract ONLY information that is ACTUALLY PRESENT in the text
2. DO NOT invent, assume, or fabricate any information
3. For anything not reported, use \"Not reported\" or \"Details not reported\"
4. Assess THIS study's methodology, not studies it references
5. Return ONLY valid JSON, no explanation; use null, never NaN or Infinity, for a number you cannot give";

/// The task prompt, copied byte-for-byte from the Python.
pub const COCHRANE_TASK_PROMPT: &str = "\
Conduct a complete Cochrane-style assessment of the study below.

Extract the STUDY CHARACTERISTICS table: methods (the study design, e.g.
\"Parallel randomised trial\"); participants (setting, population, inclusion and
exclusion criteria, total participants, group sizes); interventions
(description, control, duration); outcomes (description, primary, secondary,
timepoints); and notes (follow-up periods, funding, conflicts of interest,
ethical approval, trial registration, publication status).

Then judge the NINE Cochrane RISK OF BIAS domains. For each, give a judgement
of exactly \"Low risk\", \"High risk\" or \"Unclear risk\", plus the text supporting
it:

a) Random sequence generation (selection bias) — low if adequate
   (computer-generated, random number table), high if inadequate (alternation,
   birth date), unclear if not reported.
b) Allocation concealment (selection bias) — low if adequate (central
   allocation, sealed opaque envelopes), high if open lists, unclear if not
   reported.
c) Baseline outcome measurements (selection bias) — low if similar at
   baseline, high if they differed materially, unclear if not reported.
d) Baseline characteristics (selection bias) — low if balanced, high if
   important imbalances, unclear if not reported.
e) Blinding of participants and personnel (performance bias) — low if blinded
   or the outcome is unlikely to be affected by its absence.
f) Blinding of outcome assessment, SUBJECTIVE outcomes (detection bias) —
   patient-reported measures, quality of life.
g) Blinding of outcome assessment, OBJECTIVE outcomes (detection bias) —
   mortality, laboratory values.
h) Incomplete outcome data (attrition bias) — low if dropout is low, balanced
   across groups and handled appropriately.
i) Selective reporting (reporting bias) — low if every pre-specified outcome
   is reported.";

/// The response-format prompt, copied byte-for-byte from the Python.
pub const COCHRANE_RESPONSE_FORMAT: &str = "\
Respond with JSON in exactly this shape:

{
    \"study_characteristics\": {
        \"methods\": \"study design description\",
        \"participants\": {
            \"setting\": \"location/country\",
            \"population\": \"description of participants\",
            \"inclusion_criteria\": [\"criterion 1\"],
            \"exclusion_criteria\": [\"criterion 1\"],
            \"total_participants\": 45,
            \"group_sizes\": {\"intervention\": 25, \"control\": 20},
            \"baseline_characteristics_reported\": true
        },
        \"interventions\": {
            \"description\": \"intervention description\",
            \"intervention_groups\": [\"group 1\"],
            \"control_description\": \"control description\",
            \"duration\": \"duration\"
        },
        \"outcomes\": {
            \"description\": \"outcomes measured\",
            \"primary_outcomes\": [\"outcome 1\"],
            \"secondary_outcomes\": [\"outcome 1\"],
            \"outcome_timepoints\": [\"1 month\", \"3 months\"]
        },
        \"notes\": {
            \"follow_up_periods\": [\"6 months\", \"12 months\"],
            \"funding_source\": \"funding info\",
            \"conflicts_of_interest\": \"conflicts\",
            \"ethical_approval\": \"approval status\",
            \"trial_registration\": \"registration id\",
            \"publication_status\": \"full publication\",
            \"additional_notes\": [\"note 1\"]
        }
    },
    \"risk_of_bias\": {
        \"random_sequence_generation\": {\"judgement\": \"Low risk\", \"support_for_judgement\": \"...\"},
        \"allocation_concealment\": {\"judgement\": \"Unclear risk\", \"support_for_judgement\": \"...\"},
        \"baseline_outcome_measurements\": {\"judgement\": \"Low risk\", \"support_for_judgement\": \"...\"},
        \"baseline_characteristics\": {\"judgement\": \"Low risk\", \"support_for_judgement\": \"...\"},
        \"blinding_participants_personnel\": {
            \"judgement\": \"High risk\", \"support_for_judgement\": \"...\"
        },
        \"blinding_outcome_assessment_subjective\": {
            \"judgement\": \"High risk\", \"support_for_judgement\": \"...\"
        },
        \"blinding_outcome_assessment_objective\": {
            \"judgement\": \"Low risk\", \"support_for_judgement\": \"...\"
        },
        \"incomplete_outcome_data\": {\"judgement\": \"Low risk\", \"support_for_judgement\": \"...\"},
        \"selective_reporting\": {\"judgement\": \"Unclear risk\", \"support_for_judgement\": \"...\"}
    },
    \"overall_confidence\": 0.7,
    \"evidence_level\": \"Level 2 (moderate-high)\",
    \"assessment_notes\": [\"note 1\"]
}

Use null for any field the text does not report. Every one of the nine
risk_of_bias domains must be present. Respond ONLY with valid JSON.";

/// What the digest must preserve.
///
/// A digest that drops these is a digest the assessment pass cannot judge from.
pub const CONDENSE_QUERY: &str = "Everything needed for a Cochrane assessment: the \
study design; the setting, population and group sizes; the interventions and \
controls; the outcomes measured and when; funding, conflicts of interest, \
ethical approval and trial registration; and the reported detail behind each \
risk of bias domain — how the randomisation sequence was generated, how \
allocation was concealed, whether groups were comparable at baseline, who was \
blinded to what, how much outcome data was missing and how it was handled, and \
whether every pre-specified outcome was reported.";

/// The map-stage prompt, copied byte-for-byte from the Python.
///
/// Rendered with [`render_condense_extraction`]; the placeholders are `{query}`
/// and `{content}`, as the Python names them.
pub const CONDENSE_EXTRACTION_PROMPT: &str = "\
Extract, verbatim where possible, every passage of this paper that bears on \
the following.

Needed: {query}

Paper section:
{content}

INSTRUCTIONS:
- Quote or closely paraphrase what the text actually says
- Keep numbers, group sizes, timepoints and named funders exactly
- Say nothing about what the text does not report — omissions are recorded by
  the assessment step, not invented here
- Return plain text

Extracted evidence:";

/// The reduce-stage prompt, copied byte-for-byte from the Python.
///
/// Rendered with [`render_condense_consolidation`].
pub const CONDENSE_CONSOLIDATION_PROMPT: &str = "\
Merge these extracted passages into one evidence summary.

Needed: {query}

Extracted evidence:
{content}

INSTRUCTIONS:
- Merge overlapping passages, keeping every distinct detail
- Preserve numbers, group sizes, timepoints and named funders exactly
- Keep the methodological detail even where it seems minor: it is what the
  risk of bias judgements rest on
- Return plain text

Consolidated evidence:";

/// Render the map-stage prompt.
#[must_use]
pub fn render_condense_extraction(query: &str, content: &str) -> String {
    format_template(
        CONDENSE_EXTRACTION_PROMPT,
        &[("query", query), ("content", content)],
    )
}

/// Render the reduce-stage prompt.
#[must_use]
pub fn render_condense_consolidation(query: &str, content: &str) -> String {
    format_template(
        CONDENSE_CONSOLIDATION_PROMPT,
        &[("query", query), ("content", content)],
    )
}

/// Reduces oversized text to an evidence digest that fits one context.
///
/// Python's `condense_text` runs `LLMChunkProcessor` with the agent as its
/// agent. [`LlmCondenser`] below is that class — over the Cochrane prompts
/// and [`CONDENSE_QUERY`] by default, or another agent's through
/// [`LlmCondenser::with_prompts`] — and it is what a caller wants unless they
/// have their own map-reduce.
///
/// A caller *may* supply one: every agent applies the Python's checks to
/// whatever a condenser returns, in `condense_checked` — a failed run, an
/// empty digest and a digest that still does not fit are all refused there —
/// so a different map-reduce is judged by the same rules and sends the same
/// bytes if it uses these prompts.
pub trait Condenser {
    /// Condense `text` for the paper named by `label`.
    ///
    /// `config` is the calling agent's own [`ProcessingConfig`], so an
    /// implementation batches to the same budget the agent measures the digest
    /// against.
    fn condense(&mut self, text: &str, label: &str, config: &ProcessingConfig) -> ProcessingResult;

    /// Whether the caller has asked the run to end (#642). A refusal while
    /// this is true is the host's stop, not a failure, so
    /// [`CochraneAssessor`] does not log it (#930), and
    /// [`PicoAgent`](crate::quality::pico_agent::PicoAgent) ends in its stopped
    /// error, a digest that finished discarded (#963). The default never stops.
    fn stop_requested(&self) -> bool {
        false
    }
}

/// The map-reduce the [`Condenser`] seam exists for, for real.
///
/// Python's `condense_text` runs `LLMChunkProcessor` with the agent itself as
/// the agent. This is that half: the ported harness
/// ([`LlmChunkProcessor`])
/// driven by a [`ContextModel`], over two prompts and a query — the Cochrane
/// ones [`render_condense_extraction`] renders and [`CONDENSE_QUERY`] states,
/// or another agent's. The *rules* applied to the result live in
/// `condense_checked` — a failed run, an empty digest and an oversized digest
/// are refused there, not here — so a caller who supplies their own
/// `Condenser` is judged by the same rules as this one.
///
/// **Until this existed the seam had no production implementation at all**: the
/// only `Condenser` in the crate was a test stub, so "the condensation
/// map-reduce runs only against a stub" was exact. Nothing else was missing —
/// the harness, the prompts, the query and the per-batch call were all ported
/// and tested; what was absent was the three lines that bind them.
pub struct LlmCondenser<'a> {
    model: &'a dyn ContextModel,
    templates: PromptTemplates,
    query: String,
    temperature: f64,
    max_tokens: i64,
    /// Shared, as each condensation builds a processor of its own.
    progress: Option<Arc<crate::context_processor::ProgressCallback>>,
}

impl<'a> LlmCondenser<'a> {
    /// Condense through `model`, sampling as the agent this stands in for would.
    ///
    /// # Errors
    ///
    /// The condensation prompts are module constants and carry both
    /// placeholders; this checks rather than assumes, because a template edited
    /// to lose one would otherwise send the model a prompt with a literal
    /// `{content}` in it — the failure mode `validate_template` exists for.
    pub fn new(
        model: &'a dyn ContextModel,
        temperature: f64,
        max_tokens: i64,
    ) -> Result<Self, String> {
        Self::with_prompts(
            model,
            condense_templates(),
            CONDENSE_QUERY,
            temperature,
            max_tokens,
        )
    }

    /// Condense through `model` over another agent's prompts and query.
    ///
    /// The PICO agent's case: the same map-reduce, gathering different
    /// evidence. [`LlmCondenser::new`] is this over the Cochrane prompts.
    ///
    /// # Errors
    ///
    /// Either template lacking a placeholder, as for [`LlmCondenser::new`].
    pub fn with_prompts(
        model: &'a dyn ContextModel,
        templates: PromptTemplates,
        query: &str,
        temperature: f64,
        max_tokens: i64,
    ) -> Result<Self, String> {
        templates.validate()?;
        Ok(LlmCondenser {
            model,
            templates,
            query: query.to_string(),
            temperature,
            max_tokens,
            progress: None,
        })
    }

    /// Hand every [`ProgressInfo`] a condensation reports to `callback`, so a
    /// caller can show how far a long text got (#609); Python's
    /// `condense_progress`. A callback that panics is caught and logged, and
    /// the run goes on.
    #[must_use]
    pub fn with_progress(
        mut self,
        callback: impl Fn(&ProgressInfo) + Send + Sync + 'static,
    ) -> Self {
        self.progress = Some(Arc::new(Box::new(callback)));
        self
    }
}

/// The two condensation prompts, as the templates a processor validates.
fn condense_templates() -> PromptTemplates {
    PromptTemplates {
        extraction_prompt: CONDENSE_EXTRACTION_PROMPT.to_string(),
        consolidation_prompt: CONDENSE_CONSOLIDATION_PROMPT.to_string(),
    }
}

impl Condenser for LlmCondenser<'_> {
    fn condense(
        &mut self,
        text: &str,
        _label: &str,
        config: &ProcessingConfig,
    ) -> ProcessingResult {
        // `use_structured_output` is `false`: Python's `_condense` leaves the
        // flag at its default, so every level is a plain completion.
        match LlmChunkProcessor::new(
            self.model,
            self.templates.clone(),
            config.clone(),
            false,
            self.temperature,
            self.max_tokens,
        ) {
            Ok(processor) => match &self.progress {
                Some(progress) => {
                    let progress = Arc::clone(progress);
                    processor
                        .with_progress(Box::new(move |info| progress(info)))
                        .process(text, &self.query)
                }
                None => processor.process(text, &self.query),
            },
            // Neither agent's `with_condense_config` validates, and a
            // `Condenser` is public, so a caller can hand this any
            // configuration: the refusal is a result rather than a panic.
            Err(error) => ProcessingResult::failed(error),
        }
    }

    fn stop_requested(&self) -> bool {
        self.model.stop_requested()
    }
}

/// The progress callback [`CochraneAssessor::assess_batch`] calls.
///
/// Called `(current, total, title)` before each study, as the Python's
/// `progress_callback` is. Named so the batch signature reads as one argument
/// rather than a nested type.
pub type ProgressCallback<'a> = &'a mut dyn FnMut(usize, usize, &str);

/// The counters [`CochraneAssessor::get_stats`] reports.
#[derive(Debug, Clone, PartialEq)]
pub struct CochraneStats {
    /// Every [`CochraneAssessor::assess`] call.
    pub total_assessments: u64,
    /// The calls that returned an assessment.
    pub successful_assessments: u64,
    /// The calls that did not.
    pub failed_assessments: u64,
    /// A **subset** of the failures: the ones that were an unusable reply
    /// rather than a transport error or a rejected confidence.
    pub parse_failures: u64,
    /// `successful_assessments / total_assessments`, or 0.0 when none were made.
    pub success_rate: f64,
}

/// The keyword arguments of [`CochraneAssessor::assess`].
#[derive(Debug, Clone, Default)]
pub struct AssessOptions<'a> {
    /// Cochrane's `"Author Year"` study label. Unset, it falls back to
    /// `"document {document_id}"` and then to the title; no surname is guessed
    /// from an author list.
    pub study_id: Option<&'a str>,
    /// PubMed id, recorded on the characteristics table.
    pub pmid: Option<&'a str>,
    /// DOI, recorded on the characteristics table.
    pub doi: Option<&'a str>,
    /// The caller's own row id.
    pub document_id: Option<i64>,
    /// Reject an assessment whose `overall_confidence` falls below this. Zero,
    /// the default, rejects nothing.
    pub min_confidence: f64,
}

/// One study for [`CochraneAssessor::assess_batch`].
///
/// The Python's batch helper takes dicts keyed by `assess`'s own parameter
/// names; this is the typed form of the same record.
#[derive(Debug, Clone, Default)]
pub struct StudyInput {
    /// The paper's title.
    pub title: String,
    /// The text to assess — full text or abstract.
    pub text: Option<String>,
    /// Cochrane's `"Author Year"` study label.
    pub study_id: Option<String>,
    /// PubMed id.
    pub pmid: Option<String>,
    /// DOI.
    pub doi: Option<String>,
    /// The caller's own row id.
    pub document_id: Option<i64>,
}

/// Produces Cochrane-aligned assessments of individual studies.
///
/// The Python's constructor takes an `LLMClient`, a model string, a
/// `TemplateEngine` and a `ProcessingConfig`. Here the client is the
/// [`JsonChat`] seam (the model string lives on the implementation, e.g.
/// [`crate::quality::agent_chat::LlmChat`]), the template engine is unused
/// because this agent's prompts are module constants, and the condensation
/// configuration is [`CochraneAssessor::with_condense_config`].
pub struct CochraneAssessor<'a> {
    chat: &'a mut dyn JsonChat,
    condenser: Option<&'a mut dyn Condenser>,
    temperature: f64,
    max_tokens: i64,
    max_retries: usize,
    condense_config: ProcessingConfig,
    total_assessments: u64,
    successful_assessments: u64,
    failed_assessments: u64,
    parse_failures: u64,
}

impl<'a> CochraneAssessor<'a> {
    /// An assessor over `chat`, with the Python's sampling defaults and
    /// condensation threshold.
    ///
    /// No [`Condenser`] is configured, so text longer than the threshold is
    /// refused until [`CochraneAssessor::with_condenser`] supplies one.
    #[must_use]
    pub fn new(chat: &'a mut dyn JsonChat) -> Self {
        CochraneAssessor {
            chat,
            condenser: None,
            temperature: DEFAULT_TEMPERATURE,
            max_tokens: DEFAULT_MAX_TOKENS,
            max_retries: DEFAULT_MAX_RETRIES,
            condense_config: ProcessingConfig::default()
                .with_max_context_chars(DEFAULT_CONDENSE_THRESHOLD_CHARS),
            total_assessments: 0,
            successful_assessments: 0,
            failed_assessments: 0,
            parse_failures: 0,
        }
    }

    /// Configure the map-reduce pass for oversized text.
    #[must_use]
    pub fn with_condenser(mut self, condenser: &'a mut dyn Condenser) -> Self {
        self.condenser = Some(condenser);
        self
    }

    /// Override the sampling temperature.
    #[must_use]
    pub fn with_temperature(mut self, temperature: f64) -> Self {
        self.temperature = temperature;
        self
    }

    /// Override the output ceiling.
    #[must_use]
    pub fn with_max_tokens(mut self, max_tokens: i64) -> Self {
        self.max_tokens = max_tokens;
        self
    }

    /// Override the retry budget.
    #[must_use]
    pub fn with_max_retries(mut self, max_retries: usize) -> Self {
        self.max_retries = max_retries;
        self
    }

    /// Override the condensation configuration.
    #[must_use]
    pub fn with_condense_config(mut self, condense_config: ProcessingConfig) -> Self {
        self.condense_config = condense_config;
        self
    }

    /// Assess one study against the Cochrane template.
    ///
    /// Either field may be `None`. With both missing there is nothing to assess
    /// and no model call is made — left to itself the model returns a
    /// fully-formed nine-domain judgement for a paper it was told nothing about.
    ///
    /// The caller chooses what *text* is: full text gives a real risk-of-bias
    /// assessment, an abstract gives a weak one. Text longer than the
    /// condensation threshold is condensed first, and the result says so through
    /// [`CochraneStudyAssessment::condensed_from_chars`] and
    /// [`CochraneStudyAssessment::condensation_status`]. A digest that still does
    /// not fit the budget after condensing is not judged, and neither is an
    /// oversized paper when no [`Condenser`] is configured.
    ///
    /// `min_confidence` rejects only a **reported** confidence below the bar: an
    /// assessment whose confidence could not be parsed (`overall_confidence` is
    /// `None`) is kept regardless of how high the bar is set. An unknown
    /// confidence is not a low one — the same rule keeps
    /// `transparency::models::calculate_risk_level` from treating an
    /// undetermined COI disclosure as a missing one.
    ///
    /// Returns the assessment, or `None` if it could not be made. `None` rather
    /// than an all-`"Unclear risk"` stand-in: that would be indistinguishable
    /// from a real assessment in which the model genuinely judged every domain
    /// unclear, and anything persisting results would store the fabrication
    /// permanently.
    pub fn assess(
        &mut self,
        title: Option<&str>,
        text: Option<&str>,
        options: AssessOptions<'_>,
    ) -> Option<CochraneStudyAssessment> {
        let title = title.unwrap_or("").trim();
        let text = text.unwrap_or("").trim();
        let label = options
            .study_id
            .filter(|id| !id.is_empty())
            .map(str::to_string)
            .unwrap_or_else(|| match options.document_id {
                Some(document_id) => format!("document {document_id}"),
                None => title.chars().take(60).collect(),
            });

        self.total_assessments += 1;

        if title.is_empty() && text.is_empty() {
            warn("Cannot assess: both title and text are empty");
            self.failed_assessments += 1;
            return None;
        }

        let mut notes: Vec<String> = Vec::new();
        let mut condensed_from: Option<i64> = None;
        let mut condensation_status: Option<String> = None;
        let mut digest: Option<String> = None;

        // `len(text)` is a character count, not a byte count.
        let text_length = text.chars().count();
        if text_length > self.condense_config.max_context_chars {
            match self.condense(text, &label) {
                Some((digest_text, digest_notes, status)) => {
                    notes = digest_notes;
                    condensation_status = Some(status.as_str().to_string());
                    condensed_from = Some(text_length as i64);
                    digest = Some(digest_text);
                }
                None => {
                    self.failed_assessments += 1;
                    return None;
                }
            }
        }

        let text_to_send: &str = digest.as_deref().unwrap_or(text);
        let mut assessment = self.attempt_assessment(
            title,
            text_to_send,
            &label,
            &notes,
            condensed_from,
            condensation_status.as_deref(),
        )?;

        assessment.study_characteristics.study_id =
            resolve_study_id(options.study_id, options.document_id, title);
        assessment.study_characteristics.document_id = options.document_id;
        assessment.study_characteristics.document_title = if title.is_empty() {
            None
        } else {
            Some(title.to_string())
        };
        assessment.study_characteristics.pmid = options.pmid.map(str::to_string);
        assessment.study_characteristics.doi = options.doi.map(str::to_string);

        if let Some(confidence) = assessment.overall_confidence {
            if confidence < options.min_confidence {
                log::info!(
                    target: LOG_TARGET,
                    "Discarding the assessment of {label}: confidence {confidence:.2} is below \
                     the {:.2} minimum",
                    options.min_confidence
                );
                self.failed_assessments += 1;
                return None;
            }
        }

        self.successful_assessments += 1;
        Some(assessment)
    }

    /// Assess several studies, keeping the ones that succeeded.
    ///
    /// A convenience loop over [`CochraneAssessor::assess`]. `progress` is
    /// called `(current, total, title)` before each study. A study that could
    /// not be assessed is absent from the result; [`CochraneAssessor::get_stats`]
    /// counts it.
    pub fn assess_batch(
        &mut self,
        studies: &[StudyInput],
        min_confidence: f64,
        mut progress: Option<ProgressCallback<'_>>,
    ) -> Vec<CochraneStudyAssessment> {
        let total = studies.len();
        let mut assessments: Vec<CochraneStudyAssessment> = Vec::new();

        for (index, study) in studies.iter().enumerate() {
            if let Some(callback) = progress.as_deref_mut() {
                callback(index + 1, total, &study.title);
            }
            let options = AssessOptions {
                study_id: study.study_id.as_deref(),
                pmid: study.pmid.as_deref(),
                doi: study.doi.as_deref(),
                document_id: study.document_id,
                min_confidence,
            };
            if let Some(assessment) =
                self.assess(Some(&study.title), study.text.as_deref(), options)
            {
                assessments.push(assessment);
            }
        }

        log::info!(
            target: LOG_TARGET,
            "Assessed {} of {total} studies",
            assessments.len()
        );
        assessments
    }

    /// Report what this assessor has done.
    ///
    /// `total_assessments` counts **every** [`CochraneAssessor::assess`] call, so
    /// `successful_assessments + failed_assessments == total_assessments` and
    /// `success_rate` can report a failure. (The Python's own comment records
    /// that upstream incremented the total only on the success path, after every
    /// failure had returned, so its `success_rate` could only ever be 1.0.)
    /// `parse_failures` is a subset of the failures, naming the ones that were an
    /// unusable reply rather than a transport error or a rejected confidence.
    #[must_use]
    pub fn get_stats(&self) -> CochraneStats {
        CochraneStats {
            total_assessments: self.total_assessments,
            successful_assessments: self.successful_assessments,
            failed_assessments: self.failed_assessments,
            parse_failures: self.parse_failures,
            success_rate: if self.total_assessments == 0 {
                0.0
            } else {
                self.successful_assessments as f64 / self.total_assessments as f64
            },
        }
    }

    /// Run the model and parse its reply, retrying a structural failure.
    ///
    /// Failure accounting lives in here, so a `None` return has always recorded
    /// exactly one outcome — the invariant `successful + failed == total`
    /// depends on it.
    ///
    /// `label` names the study in log lines: why a `None` was returned is
    /// logged at WARNING, as in Python, unless the host's stop ended the
    /// request.
    fn attempt_assessment(
        &mut self,
        title: &str,
        text: &str,
        label: &str,
        notes: &[String],
        condensed_from: Option<i64>,
        condensation_status: Option<&str>,
    ) -> Option<CochraneStudyAssessment> {
        let prompt = format!(
            "{COCHRANE_TASK_PROMPT}\n\nPaper Title: {title}\n\nPaper Text:\n{text}\n\n\
             {COCHRANE_RESPONSE_FORMAT}"
        );
        let messages = [
            LLMMessage::system(COCHRANE_SYSTEM_PROMPT),
            LLMMessage::user(prompt),
        ];

        for attempt in 1..=ASSESSMENT_ATTEMPTS {
            let data = match self.chat.chat_json(
                &messages,
                self.temperature,
                self.max_tokens,
                self.max_retries,
                true,
            ) {
                Ok(outcome) => outcome.value,
                Err(error) => {
                    // There is no second whole-assessment attempt, because
                    // `chat_json` has already spent its own retries on the
                    // transport.
                    if !stopped_by_host(&*self.chat, &error) {
                        warn(&format!("Cochrane assessment of {label} failed: {error}"));
                    }
                    self.failed_assessments += 1;
                    return None;
                }
            };

            // The Python catches `(ValueError, TypeError, AttributeError)` here
            // — not `Exception` — because the only documented failure is the
            // missing risk_of_bias section, and a `KeyError` escaping would be a
            // defect worth seeing. The port's parser reports its refusals as an
            // `Err`, so every refusal is retried and nothing escapes.
            //
            // // QUIRK: the narrow catch is reproduced as "any refusal retries"
            // rather than by classifying the parser's errors. `Exception` and
            // these three are the same set for every refusal the parser can
            // produce, so the port would need a classified error type to tell
            // them apart — and the one difference, an error type that ought to
            // escape, is unreachable from JSON.
            match parse_cochrane_assessment(&data, notes, condensed_from, condensation_status) {
                Ok(assessment) => return Some(assessment),
                Err(reason) => warn(&format!(
                    "Unusable Cochrane response for {label} \
                     (attempt {attempt}/{ASSESSMENT_ATTEMPTS}): {reason}"
                )),
            }
        }

        self.parse_failures += 1;
        self.failed_assessments += 1;
        None
    }

    /// Reduce oversized text to an evidence digest that fits one context.
    ///
    /// Returns `(digest, notes, status)`, or `None` when no condenser is
    /// configured, the run failed, produced nothing to judge, or produced a
    /// digest that still does not fit the budget.
    fn condense(
        &mut self,
        text: &str,
        label: &str,
    ) -> Option<(String, Vec<String>, ProcessingStatus)> {
        // Under this module's name: an empty digest, as Python's assessor logs it,
        // and a missing condenser. The rest is `CondenseRefusal::log`.
        let refused =
            |reason: &str| warn(&format!("Could not condense the text of {label}: {reason}"));
        let Some(condenser) = self.condenser.as_mut() else {
            // Rust only (#930); the wording is `full_text_agent::condense_once`'s.
            refused("no condenser configured");
            return None;
        };
        let condensed = condense_checked(
            &mut **condenser,
            text,
            label,
            &self.condense_config,
            "assessment",
        );
        condensed
            .map_err(|refusal| {
                // A refusal under the host's stop ends the run unlogged (#642, #930).
                if !condenser.stop_requested() {
                    refusal.log(label);
                    if refusal.empty.is_some() {
                        refused(&refusal.reason);
                    }
                }
            })
            .ok()
    }
}

/// Run `condenser` and apply the rules every agent applies to its digest.
///
/// A failed run (a provider failure during the map-reduce included), an empty
/// digest and a digest that still exceeds `config.max_context_chars` are all
/// refused, the `Err` saying which, worded as Python's `CondensationRefused`.
/// A run that did not complete cleanly carries a note naming `stage` (e.g.
/// `"assessment"`, `"extraction"`, `"the suitability check"`), so each
/// agent's stored note keeps its wording. Python's
/// `bmlib.quality._condense.condense_text`.
///
/// # Errors
///
/// Why the digest was refused.
pub(crate) fn condense_checked(
    condenser: &mut dyn Condenser,
    text: &str,
    label: &str,
    config: &ProcessingConfig,
    stage: &str,
) -> Result<(String, Vec<String>, ProcessingStatus), CondenseRefusal> {
    let result = condenser.condense(text, label, config);

    if result.status == ProcessingStatus::Failed {
        // Python interpolates the `Optional[str]`, so an absent message reads
        // `None` there too.
        return Err(CondenseRefusal {
            reason: format!(
                "the map-reduce failed: {}",
                result.error_message.as_deref().unwrap_or("None")
            ),
            // Python's `__cause__` (#616): a failed request failed the run.
            request: worst_request(&result),
            empty: None,
        });
    }

    // Python's `str.strip()`, which also strips U+001C-U+001F; `str::trim`
    // does not.
    let digest = python_strip(&result.final_result.content).to_string();
    if digest.is_empty() {
        // A prompt over an empty string returns a confident judgement of no
        // paper at all.
        return Err(CondenseRefusal {
            reason: "the map-reduce produced an empty digest".into(),
            request: None,
            empty: Some(result.status),
        });
    }

    // `result.status` says how the harness's own run ended — `truncated`
    // means the recursion ceiling was hit, `partial` means a batch failed —
    // it does not say whether the digest that came out the other end
    // actually fits. In particular `truncated` names the recursion ceiling,
    // not the content size: the harness returns whatever the last level held
    // once `max_recursion_depth` is reached, oversized or not. So this checks
    // the same thing `context_processor` checks about itself — the measured
    // length of what is about to be sent — rather than trusting the status to
    // imply it; a status check would not have caught a digest that overflows
    // the budget it was supposed to fit.
    let digest_length = digest.chars().count();
    if digest_length > config.max_context_chars {
        return Err(format!(
            "the digest is {digest_length} characters, over the {}-character budget \
             (status: {})",
            config.max_context_chars,
            result.status.as_str()
        )
        .into());
    }

    let mut notes: Vec<String> = Vec::new();
    if result.status != ProcessingStatus::Completed {
        // The cause is named (#658): a bad key and an outage call for different remedies.
        let causes = summarise_batch_errors(&result.batch_errors);
        let causes = if causes.is_empty() {
            causes
        } else {
            format!(" ({causes})")
        };
        notes.push(format!(
            "Source text was condensed before {stage}; the condensation finished with \
             status {}, so the digest may be incomplete{causes}.",
            result.status.as_str()
        ));
    }
    Ok((digest, notes, result.status))
}

/// The failed request a failed run's refusal names (#616), worst first: one
/// no retry cures, then one a retry may; among equals, the last. Python's
/// `_failure_cause`, which ranks a bmlib defect above both; Rust has none.
fn worst_request(result: &ProcessingResult) -> Option<RequestFailure> {
    let mut worst: Option<RequestFailure> = None;
    let requests = result
        .batch_exceptions
        .iter()
        .chain(result.error.iter())
        .filter_map(|error| error.downcast_ref::<ModelCallError>())
        .map(|error| error.request);
    for request in requests {
        if !request.retryable || worst.is_none_or(|w| w.retryable) {
            worst = Some(request);
        }
    }
    worst
}

/// Why [`condense_checked`] refused a digest: Python's
/// `CondensationRefusedError`.
#[derive(Debug)]
pub(crate) struct CondenseRefusal {
    /// The refusal's message.
    pub(crate) reason: String,
    /// The request that failed the run, when one did (#616).
    pub(crate) request: Option<RequestFailure>,
    /// How the run ended, when it was refused for an empty digest: Python's
    /// `EmptyDigestError.status` (#909). A caller that asked for one thing may
    /// read an empty digest of a run that lost nothing as "none of it".
    pub(crate) empty: Option<ProcessingStatus>,
}

impl CondenseRefusal {
    /// Log the refusal at WARNING, under the name of the Python module that
    /// does (`_condense`). Not an empty digest, whose level is the caller's:
    /// one that asked for one thing reads it as an answer (#925). The caller
    /// asks first whether the host stopped the run, which is not logged (#930).
    pub(crate) fn log(&self, label: &str) {
        if self.empty.is_none() {
            log::warn!(
                target: "bmlib.quality._condense",
                "Could not condense the text of {label}: {}",
                self.reason
            );
        }
    }
}

impl From<String> for CondenseRefusal {
    fn from(reason: String) -> Self {
        CondenseRefusal {
            reason,
            request: None,
            empty: None,
        }
    }
}

impl From<&str> for CondenseRefusal {
    fn from(reason: &str) -> Self {
        reason.to_string().into()
    }
}

/// Pick the Cochrane study label, without guessing a surname.
///
/// // QUIRK: the fallbacks are Python's two different emptiness tests. An empty
/// `study_id` string falls back (`if study_id:` is truthiness), but a
/// `document_id` of **0** does not (`if document_id is not None` is presence),
/// so a caller whose row ids start at 0 gets `"Study 0"` rather than the title.
/// Reproduced because the two tests are what the Python wrote, and a port that
/// unified them would relabel a study.
fn resolve_study_id(study_id: Option<&str>, document_id: Option<i64>, title: &str) -> String {
    if let Some(study_id) = study_id.filter(|id| !id.is_empty()) {
        return study_id.to_string();
    }
    if let Some(document_id) = document_id {
        return format!("Study {document_id}");
    }
    if title.is_empty() {
        "Unknown study".to_string()
    } else {
        title.to_string()
    }
}

/// Build a [`CochraneStudyAssessment`] from the model's parsed reply.
///
/// Extracted as a pure function of the parsed JSON, the way
/// [`crate::quality::llm_parsers`] extracts the other two tiers' readers, so the
/// rules are testable — and differentially testable against Python — without a
/// model.
///
/// # Errors
///
/// If the reply carries no risk-of-bias section. Nine fabricated `"Unclear
/// risk"` defaults would be indistinguishable from a real assessment.
pub fn parse_cochrane_assessment(
    data: &Value,
    notes: &[String],
    condensed_from_chars: Option<i64>,
    condensation_status: Option<&str>,
) -> Result<CochraneStudyAssessment, String> {
    let rob_data = match data.get("risk_of_bias") {
        Some(Value::Object(map)) if !map.is_empty() => Value::Object(map.clone()),
        _ => return Err("the response carries no risk_of_bias section".to_string()),
    };

    // `_as_dict`'s rule, which is the one #295 generalises: a model that answers
    // `null` or a bare string for a whole section must not take the assessment
    // down with it. The section's own reader then supplies its `"Not reported"`
    // defaults. This is `json_fields::mapping`, not a second spelling of it.
    let sc_data = json_fields::mapping(data, "study_characteristics");

    let characteristics = CochraneStudyCharacteristics::new(
        "", // replaced by the caller
        // A string only: `methods` is annotated as text, so an object or a
        // number reads as unstated (#332). Why the judgement alone still
        // stringifies is on `or_default_text`.
        nonempty_text_or(&sc_data, "methods", "Not reported"),
        CochraneParticipants::from_json(&json_fields::mapping(&sc_data, "participants")),
        CochraneInterventions::from_json(&json_fields::mapping(&sc_data, "interventions")),
        CochraneOutcomes::from_json(&json_fields::mapping(&sc_data, "outcomes")),
        CochraneNotes::from_json(&json_fields::mapping(&sc_data, "notes")),
    );

    // Python includes the model's list **as it stands** when it is a list and
    // ignores anything else; this keeps the strings and drops a non-string
    // member, the same narrowing `llm_parsers::as_string_list` makes and for the
    // same reason — a number in a list of notes is not a note.
    let model_notes = json_fields::str_list(data, "assessment_notes").unwrap_or_default();
    let all_notes: Vec<String> = notes.iter().cloned().chain(model_notes).collect();

    let mut assessment =
        CochraneStudyAssessment::new(characteristics, parse_risk_of_bias(&rob_data));
    assessment.overall_confidence = clamped_confidence(data.get("overall_confidence"));
    // The field is annotated `str | None` in the Python and the prompt asks for
    // one of seven strings, so a number here is out of contract and reads as
    // unstated rather than being stringified into a level nobody named.
    assessment.evidence_level = json_fields::text(data, "evidence_level");
    assessment.assessment_notes = if all_notes.is_empty() {
        None
    } else {
        Some(all_notes)
    };
    assessment.condensed_from_chars = condensed_from_chars;
    assessment.condensation_status = condensation_status.map(str::to_string);

    Ok(assessment)
}

/// Build the nine-domain assessment from the model's `risk_of_bias`.
///
/// Every judgement is normalised through [`RiskOfBiasJudgement::from_string`].
/// Writing the model's raw string through — as upstream did — stores an invalid
/// value for a model that answers `"low"` rather than `"Low risk"`, and
/// [`CochraneRiskOfBias::summary_counts`] then skips that domain entirely,
/// silently reporting eight of nine.
///
/// A domain the model omitted defaults to `"Unclear risk"`. That is honest
/// per-domain degradation of an otherwise good answer; a missing **section** is
/// rejected by the caller instead.
fn parse_risk_of_bias(rob_data: &Value) -> CochraneRiskOfBias {
    let mut items: Vec<RiskOfBiasItem> = Vec::with_capacity(ROB_DOMAINS.len());
    for (key, domain, bias_type, outcome_type) in ROB_DOMAINS {
        let raw = json_fields::mapping(rob_data, key);
        let judgement = RiskOfBiasJudgement::from_string(&or_default_text(
            &raw,
            "judgement",
            ROB_JUDGEMENT_UNCLEAR,
        ))
        .as_str()
        .to_string();
        items.push(RiskOfBiasItem::new(
            domain,
            bias_type,
            judgement,
            // A **string only** (#332): a number or a boolean states no support
            // rather than being written through `str()` as `"12"` or `"True"`.
            nonempty_text_or(&raw, "support_for_judgement", NO_INFORMATION),
            outcome_type.map(str::to_string),
        ));
    }

    let mut it = items.into_iter();
    CochraneRiskOfBias {
        random_sequence_generation: it.next().expect("nine domains"),
        allocation_concealment: it.next().expect("nine domains"),
        baseline_outcome_measurements: it.next().expect("nine domains"),
        baseline_characteristics: it.next().expect("nine domains"),
        blinding_participants_personnel: it.next().expect("nine domains"),
        blinding_outcome_assessment_subjective: it.next().expect("nine domains"),
        blinding_outcome_assessment_objective: it.next().expect("nine domains"),
        incomplete_outcome_data: it.next().expect("nine domains"),
        selective_reporting: it.next().expect("nine domains"),
    }
}

/// Read the model's confidence, clamped to 0.0–1.0.
///
/// A model reporting 1.4 would outrank every honest result and defeat
/// `min_confidence`. An unusable value becomes `None` rather than a fabricated
/// number — and *unusable* includes **a boolean and a non-finite number**
/// (#332): `float(True)` is `1.0`, the most confident answer there is, and a
/// `NaN` is no measurement. The reading is Python's `as_float`, shared through
/// the private `json_fields` module: a numeric string is parsed (`"0.8"` is
/// 0.8), and a bool, a list, an object, `"nan"` and `"inf"` are refused.
///
/// The clamp is Python's `min(1.0, max(0.0, x))`, which is not `f64::clamp`
/// for `-0.0`; see `json_fields::py_clamp`.
///
/// A refused value that was present is logged at WARNING, as Python logs it:
/// an unstated confidence is kept under any `min_confidence` bar, so the line is
/// the only trace that the model answered one.
pub(crate) fn clamped_confidence(value: Option<&Value>) -> Option<f64> {
    let value = value.filter(|value| !value.is_null())?;
    let Some(confidence) = json_fields::as_float(Some(value)) else {
        warn(&format!(
            "Model reported an unusable confidence {}; recording none",
            python_repr(value)
        ));
        return None;
    };
    Some(json_fields::py_clamp(confidence, 0.0, 1.0))
}

/// The `log` target: Python's logger name for this module.
const LOG_TARGET: &str = "bmlib.quality.cochrane_assessor";

/// Log one WARNING, under the Python module's logger name.
fn warn(message: &str) {
    log::warn!(target: LOG_TARGET, "{message}");
}

/// Python's `x or default` for a **judgement** field: truthiness, then `str()`.
///
/// `or` is **truthiness**, not presence: an empty string, a `0`, a `false` and
/// an empty list all take the default, and anything else is rendered by
/// [`python_str`].
///
/// The risk-of-bias `judgement` is the one field still read this way, and
/// deliberately (`docs/DECISIONS.md`, "quality — reading a model's JSON"): a
/// judgement is only ever looked up in the judgement vocabulary, where an
/// unrecognised value already maps to "Unclear risk" through
/// [`RiskOfBiasJudgement::from_string`] — so a judgement of `5` becomes the text
/// `"5"` and then `"Unclear risk"`, the answer it would have reached anyway.
/// Every other text field has no such vocabulary and reads through
/// [`nonempty_text_or`] instead, which does not stringify.
fn or_default_text(section: &Value, key: &str, default: &str) -> String {
    match section.get(key) {
        Some(value) if truthy(value) => python_str(value),
        _ => default.to_string(),
    }
}

/// Python's `as_text(value) or default`: a **non-empty string** verbatim, the
/// default otherwise.
///
/// The sibling of [`or_default_text`], and the difference is the point: this one
/// does not stringify, so a number or an object states nothing where `str()`
/// would record `str({"a": 1})` as prose (#332). An **empty string** takes the
/// default, because `or` is truthiness — which is why this is not named after
/// Python's `text_or`, which keeps an empty string.
fn nonempty_text_or(section: &Value, key: &str, default: &str) -> String {
    json_fields::text(section, key)
        .filter(|text| !text.is_empty())
        .unwrap_or_else(|| default.to_string())
}
