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

//! PICO extraction with quotes verified against the paper.
//!
//! A port of `bmlib/quality/pico_agent.py` (StudyAnalyzer item 7; the design
//! is `docs/superpowers/specs/2026-10-30-pico-agent-design.md`).

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::LazyLock;

use regex::Regex;

use serde_json::Value;

use crate::agents::ChatJsonError;
use crate::citations::passage_match::ELLIPSIS_PIECE_MIN_WORDS;
use crate::citations::{find_passage, split_at_ellipses, InvalidSimilarity, PassageMatch};
use crate::context_processor::llm_processor::{ContextModel, PromptTemplates};
use crate::context_processor::ProcessingConfig;
use crate::fulltext::canonical::{count_words, UNSPACED_SCRIPT_RANGES};
use crate::llm::LLMMessage;
use crate::pyvalue::{json_type_name, python_strip, repr_str};
use crate::quality::agent_chat::{refused_by_stop, JsonChat, STOPPED_MESSAGE};
use crate::quality::cochrane_assessor::{
    clamped_confidence, condense_checked, Condenser, LlmCondenser,
    DEFAULT_CONDENSE_THRESHOLD_CHARS, DEFAULT_MAX_RETRIES, DEFAULT_TEMPERATURE,
};
use crate::quality::full_text_agent::Sampling;
use crate::quality::json_fields;
use crate::quality::pico_models::{
    PicoCitation, PicoContradictedQuote, PicoError, PicoExtraction, PicoPart, PicoPartState,
    PicoPrepared, PicoSuitability,
};

/// How many times a question is asked when its reply parses but cannot be read
/// (so it is asked once more) — the Cochrane assessor's `ASSESSMENT_ATTEMPTS`.
pub(crate) const READ_ATTEMPTS: usize = 2;

/// The error when every reply to `label` was refused, each refusal named
/// (#958). Replies refused for one and the same reason name it once.
pub(crate) fn unread_message(label: &str, problems: &[String]) -> String {
    let told = if problems.windows(2).all(|pair| pair[0] == pair[1]) {
        problems.first().cloned().unwrap_or_default()
    } else {
        let numbered: Vec<String> = (1..)
            .zip(problems)
            .map(|(n, problem)| format!("reply {n}: {problem}"))
            .collect();
        numbered.join("; ")
    };
    format!(
        "{label}: {} replies could not be read: {told}",
        problems.len()
    )
}

/// The `log` target: Python's logger name for this module.
const LOG_TARGET: &str = "bmlib.quality.pico_agent";

/// The four parts, in the order they are read, reported and averaged.
pub const PICO_PARTS: [&str; 4] = ["population", "intervention", "comparison", "outcome"];

// --- Prompts: byte-identical to Python's; the oracle pins them ---

/// Python's `PICO_SYSTEM_PROMPT`.
pub const PICO_SYSTEM_PROMPT: &str = r##"You are an expert in clinical research methodology and evidence-based medicine.

CRITICAL RULES:
1. Base everything ONLY on what is ACTUALLY PRESENT in the text
2. DO NOT invent, assume, or fabricate any information
3. Describe THIS study, not studies it references
4. Return ONLY valid JSON, no explanation; use null, never NaN or Infinity, for a number you cannot give"##;

/// Python's `SUITABILITY_TASK_PROMPT`.
pub const SUITABILITY_TASK_PROMPT: &str = r##"Determine whether the document below is an INTERVENTION STUDY suitable for PICO (Population, Intervention, Comparison, Outcome) extraction.

A document is SUITABLE if it is:
- A randomized controlled trial (RCT)
- A clinical trial with an intervention
- A cohort study with an intervention or exposure
- A case-control study
- A comparative effectiveness study
- Any primary research testing an intervention, treatment, or exposure

A document is NOT SUITABLE if it is:
- A systematic review or meta-analysis (it reviews other studies and does not test an intervention itself)
- A narrative review or literature review
- An editorial, commentary, or opinion piece
- A case report or case series (no comparison group)
- A cross-sectional survey (no intervention)
- A basic science or laboratory study (not clinical)
- A qualitative study without quantifiable outcomes

KEY INDICATORS of an intervention study:
- It tests a specific treatment, drug, procedure, or intervention
- It has a defined patient population or study participants
- It includes a control or comparison group (or a baseline comparison)
- It measures specific outcomes or endpoints
- It reports results from actual participants, not a review of literature

Assess:
1. is_intervention_study: does this study test an intervention, treatment or exposure on participants?
2. has_comparison: does it have a control or comparison group?
3. is_suitable: should PICO components be extracted? (true for an intervention study)
4. confidence: how confident you are in this assessment (0.0-1.0)
5. rationale: a brief explanation (2-3 sentences)
6. study_type: the type of study (e.g. "RCT", "cohort study", "systematic review", "case-control study")

Do not confuse a systematic review (which reviews other studies) with primary research. Look for evidence of actual participant enrollment and intervention. If uncertain, lean towards NOT SUITABLE and say why in the rationale."##;

/// Python's `SUITABILITY_RESPONSE_FORMAT`.
pub const SUITABILITY_RESPONSE_FORMAT: &str = r##"Respond with JSON in exactly this shape:

{
    "is_intervention_study": true,
    "has_comparison": true,
    "is_suitable": true,
    "confidence": 0.9,
    "rationale": "This is an RCT testing intervention X in population Y with control group Z.",
    "study_type": "randomized controlled trial"
}"##;

/// Python's `EXTRACTION_TASK_PROMPT`.
pub const EXTRACTION_TASK_PROMPT: &str = r##"Extract the PICO components (Population, Intervention, Comparison, Outcome) from the research paper below.

For EACH of the four components give:
- description: what the paper says, specific and close to its wording
- reported: false ONLY when the paper says nothing about this component; otherwise true
- confidence: 0.0-1.0, using the scale below
- quotes: 1-3 passages copied VERBATIM from the paper that support the description. Copy them character for character; do not paraphrase, shorten with ellipses, or join sentences. Give no quotes when reported is false.

1. Population (P): who was studied — demographics (age, sex, condition), inclusion and exclusion criteria, setting.
   Example: "Adults aged 40-65 with type 2 diabetes and HbA1c > 7%, recruited from primary care clinics"

2. Intervention (I): what was done to the study population — the treatment, procedure or exposure, with dose, frequency and duration where stated.
   Example: "Metformin 1000mg twice daily for 12 weeks"

3. Comparison (C): what the intervention was compared against — placebo, standard care, no treatment, or an alternative intervention.
   Example: "Placebo tablets twice daily for 12 weeks"
   A study the paper describes as single-arm or uncontrolled HAS a reported comparison: say there was no comparison group, set reported to true, and quote the passage that says so.

4. Outcome (O): what was measured — primary and secondary outcomes, how they were measured, and when.
   Example: "Change in HbA1c from baseline to 12 weeks (primary); fasting glucose and body weight (secondary)"

Also give:
- study_type: the study design if clear (RCT, cohort study, case-control, cross-sectional, ...), or null
- sample_size: the number of participants if stated (e.g. "N=150"), or null

Confidence scale:
- 1.0 = explicitly stated, no ambiguity
- 0.8 = clearly stated but some details missing
- 0.6 = can be inferred but not explicitly stated
- 0.4 = partially mentioned, significant uncertainty
- 0.2 = barely mentioned, high uncertainty"##;

/// Python's `EXTRACTION_RESPONSE_FORMAT`.
pub const EXTRACTION_RESPONSE_FORMAT: &str = r##"Respond with JSON in exactly this shape:

{
    "population": {
        "description": "who was studied",
        "reported": true,
        "confidence": 0.9,
        "quotes": ["a passage copied verbatim from the paper"]
    },
    "intervention": {
        "description": "what was done",
        "reported": true,
        "confidence": 0.9,
        "quotes": ["a passage copied verbatim from the paper"]
    },
    "comparison": {
        "description": "what it was compared against",
        "reported": true,
        "confidence": 0.9,
        "quotes": ["a passage copied verbatim from the paper"]
    },
    "outcome": {
        "description": "what was measured",
        "reported": true,
        "confidence": 0.9,
        "quotes": ["a passage copied verbatim from the paper"]
    },
    "study_type": "randomized controlled trial",
    "sample_size": "N=150"
}"##;

/// Python's `PICO_CONDENSE_QUERY`.
pub const PICO_CONDENSE_QUERY: &str = r##"Everything needed to identify the study's PICO: the study design; who was studied (age, sex, condition, inclusion and exclusion criteria, setting) and how many; the intervention (treatment, dose, frequency, duration); what it was compared against, or that there was no comparison group; and the outcomes measured, how, and when."##;

/// Python's `PICO_CONDENSE_EXTRACTION_PROMPT`.
pub const PICO_CONDENSE_EXTRACTION_PROMPT: &str = r##"Extract VERBATIM every passage of this paper that bears on the following.

Needed: {query}

Paper section:
{content}

INSTRUCTIONS:
- Copy the passages character for character; do not paraphrase or shorten them, since each will be checked against the paper word for word
- Keep numbers, doses, group sizes and timepoints exactly
- Say nothing about what the text does not report
- Return plain text

Extracted passages:"##;

/// Python's `PICO_CONDENSE_CONSOLIDATION_PROMPT`.
pub const PICO_CONDENSE_CONSOLIDATION_PROMPT: &str = r##"Merge these extracted passages into one collection of passages.

Needed: {query}

Extracted passages:
{content}

INSTRUCTIONS:
- Keep every passage VERBATIM, character for character; drop only exact duplicates
- Preserve numbers, doses, group sizes and timepoints exactly
- Return plain text

Consolidated passages:"##;

/// How many word tokens a quote must hold to back a claim (#910): `"."` or
/// `"the"` is found in any paper, so it would back anything. A single token
/// that mixes letters and decimal digits (an ID such as `NCT01234567`) is
/// enough on its own. Python's `QUOTE_MIN_WORDS` is the same, and
/// `tests/fixtures/quote_pieces.json` pins both.
pub const QUOTE_MIN_WORDS: usize = 2;

/// A word token: one letter or number of a script written without spaces
/// ([`UNSPACED_SCRIPT_RANGES`]), or a maximal run of the other Unicode letters
/// and numbers (Python's `\w` without the underscore). Python's `_WORD_TOKEN`.
/// Above the BMP the range alone decides: every character assigned there is a
/// Han letter, and Python 3.11's tables (Unicode 14) lack Extensions H and I.
static WORD_TOKEN: LazyLock<Regex> = LazyLock::new(|| {
    let ranges = |keep: fn(&(u32, u32)) -> bool| -> String {
        UNSPACED_SCRIPT_RANGES
            .iter()
            .filter(|r| keep(r))
            .map(|(low, high)| format!("\\x{{{low:X}}}-\\x{{{high:X}}}"))
            .collect()
    };
    let unspaced = ranges(|_| true);
    let bmp = ranges(|&(_, high)| high <= 0xFFFF);
    let astral = ranges(|&(low, _)| low > 0xFFFF);
    Regex::new(&format!(
        "[[\\p{{L}}\\p{{N}}]&&[{bmp}]]|[{astral}]|[[\\p{{L}}\\p{{N}}]--[{unspaced}]]+"
    ))
    .expect("a valid pattern")
});

/// A Unicode letter, and a decimal digit (Python's `isalpha` and `isdecimal`).
static LETTER: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\p{L}").expect("a valid pattern"));
static DIGIT: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"\p{Nd}").expect("a valid pattern"));

/// Whether `quote` holds too few words to back a claim (#910). Python's
/// `quote_is_too_short`.
///
/// True when it holds fewer than [`QUOTE_MIN_WORDS`] word tokens, unless it is
/// one token that mixes letters and decimal digits, as an ID does. A letter or
/// number of a script written without spaces is a token on its own, so
/// `"研究"` is two.
/// `"."`, `"the"` and `"研"` are too short; `"Wellcome Trust"`, `"n = 120"`,
/// `"研究"` and `"NCT01234567"` are not.
#[must_use]
pub fn quote_is_too_short(quote: &str) -> bool {
    let tokens: Vec<&str> = WORD_TOKEN.find_iter(quote).map(|m| m.as_str()).collect();
    match tokens.as_slice() {
        tokens if tokens.len() >= QUOTE_MIN_WORDS => false,
        [token] => !(LETTER.is_match(token) && DIGIT.is_match(token)),
        _ => true,
    }
}

/// The quotes found, the quotes lost, the quotes the paper contradicts
/// (#647), and how many were not usable text.
pub type QuoteCheck = (
    Vec<PicoCitation>,
    Vec<String>,
    Vec<PicoContradictedQuote>,
    usize,
);

/// Locate the model's quotes in `text`. Python's `verify_quotes`.
///
/// A quote too short to back a claim ([`quote_is_too_short`]) is listed as not
/// found, unsearched (#910).
///
/// # Errors
///
/// `min_similarity` outside (0, 1], as [`find_passage`] refuses it.
pub fn verify_quotes(
    quotes: Option<&Value>,
    text: &str,
    min_similarity: f64,
) -> Result<QuoteCheck, InvalidSimilarity> {
    let Some(quotes) = quotes.filter(|value| !value.is_null()) else {
        return Ok((Vec::new(), Vec::new(), Vec::new(), 0));
    };
    // A bare string reads as a list of one (#577).
    let one;
    let quotes = if quotes.is_string() {
        one = vec![quotes.clone()];
        &one
    } else if let Some(quotes) = quotes.as_array() {
        quotes
    } else {
        log::debug!(
            target: LOG_TARGET,
            "Reading quotes as none: the answer was a {}",
            json_type_name(quotes)
        );
        return Ok((Vec::new(), Vec::new(), Vec::new(), 1));
    };

    let mut citations: Vec<PicoCitation> = Vec::new();
    let mut not_found: Vec<String> = Vec::new();
    let mut contradicted: Vec<PicoContradictedQuote> = Vec::new();
    let mut dropped = 0usize;
    for quote in quotes {
        let Some(quote) = quote.as_str().filter(|q| !python_strip(q).is_empty()) else {
            dropped += 1;
            continue;
        };
        if quote_is_too_short(quote) {
            log::info!(
                target: LOG_TARGET,
                "Quote {} is listed as not found: it holds fewer than {QUOTE_MIN_WORDS} words (#910)",
                repr_str(quote)
            );
            not_found.push(quote.to_string());
            continue;
        }
        let matches = locate(quote, text, min_similarity)?;
        if let Some(contradiction) = matches.iter().find_map(|m| m.contradiction) {
            contradicted.push(PicoContradictedQuote {
                quote: quote.to_string(),
                contradiction,
            });
            continue;
        }
        if !matches.iter().all(PassageMatch::matched) {
            not_found.push(quote.to_string());
            continue;
        }
        for found in matches {
            let Some(span) = found.span else {
                continue; // unreachable: every match is accepted
            };
            // Each span once, in the order the quotes came.
            if citations
                .iter()
                .any(|c| c.start == span.start && c.end == span.end)
            {
                continue;
            }
            citations.push(PicoCitation {
                start: span.start,
                end: span.end,
                text: span.text,
                similarity: found.similarity,
                exact: found.exact,
            });
        }
    }
    Ok((citations, not_found, contradicted, dropped))
}

/// Where `quote` is in `text`: the whole quote, or else its pieces. Python's
/// `_locate`.
///
/// The whole quote first, so a quote the paper holds as given (an ellipsis
/// and all) is matched as before. When it is neither found nor contradicted
/// and it holds an ellipsis, the pieces [`split_at_ellipses`] cuts it into are
/// located one by one, unless a piece is shorter than
/// [`ELLIPSIS_PIECE_MIN_WORDS`] words ([`count_words`], which counts a
/// character of a script written without spaces as a word), which would match
/// almost anywhere: then the whole quote's miss stands.
fn locate(
    quote: &str,
    text: &str,
    min_similarity: f64,
) -> Result<Vec<PassageMatch>, InvalidSimilarity> {
    let whole = find_passage(quote, text, min_similarity)?;
    if whole.matched() || whole.contradiction.is_some() {
        return Ok(vec![whole]);
    }
    let pieces = split_at_ellipses(quote);
    if pieces.is_empty()
        || pieces
            .iter()
            .any(|p| count_words(p) < ELLIPSIS_PIECE_MIN_WORDS)
    {
        return Ok(vec![whole]);
    }
    pieces
        .iter()
        .map(|piece| find_passage(piece, text, min_similarity))
        .collect()
}

/// Read one PICO part and verify its quotes. Python's `read_part`.
///
/// Quotes given beside `reported: false` are verified too (#577): one the
/// paper holds makes the part reported, and the rest stay on the part as not
/// found, contradicted or dropped. A part that stays not reported may have a blank or
/// absent description, read as `""` when absent (#618); a reported part may
/// not.
///
/// # Errors
///
/// A message when `value` is not an object, its `description` is neither a
/// string nor absent, or a reported part's description is absent or blank.
pub fn read_part(
    value: Option<&Value>,
    text: &str,
    min_similarity: f64,
) -> Result<PicoPart, String> {
    let Some(object) = value.filter(|value| value.is_object()) else {
        return Err(format!(
            "expected an object, got {}",
            value.map_or("NoneType", crate::agents::json_type_name)
        ));
    };
    let (citations, quotes_not_found, quotes_contradicted, quotes_dropped) =
        verify_quotes(object.get("quotes"), text, min_similarity).map_err(|e| e.to_string())?;
    // Only an explicit `false` is an absence: a garbled flag must not hide a
    // part the model described.
    let reported = json_fields::flag(object, "reported") != Some(false) || !citations.is_empty();
    let description = match object.get("description").filter(|value| !value.is_null()) {
        Some(Value::String(description)) => description.clone(),
        None if !reported => String::new(),
        other => {
            return Err(format!(
                "description is a {}, not text",
                other.map_or("NoneType", crate::agents::json_type_name)
            ))
        }
    };
    // A blank description shows nothing, as `null` does, so it is asked again (#578).
    if reported && python_strip(&description).is_empty() {
        return Err("description is blank".to_string());
    }
    let confidence = clamped_confidence(object.get("confidence"));
    let state = if !reported {
        PicoPartState::NotReported
    } else if !citations.is_empty() {
        PicoPartState::Verified
    } else if !quotes_contradicted.is_empty() {
        PicoPartState::Contradicted
    } else {
        PicoPartState::Unverified
    };
    Ok(PicoPart {
        description,
        state,
        confidence,
        citations,
        quotes_not_found,
        quotes_contradicted,
        quotes_dropped,
    })
}

/// Read an extraction reply. Python's `read_extraction`.
///
/// # Errors
///
/// A message naming the first part that is missing or unusable.
pub fn read_extraction(
    data: &Value,
    text: &str,
    min_similarity: f64,
) -> Result<PicoExtraction, String> {
    let mut parts: Vec<PicoPart> = Vec::with_capacity(PICO_PARTS.len());
    for name in PICO_PARTS {
        let part = read_part(data.get(name), text, min_similarity)
            .map_err(|error| format!("{name}: {error}"))?;
        parts.push(part);
    }

    // A correctly identified absence must not pull the mean down. Summed left
    // to right in PICO order, as Python's hand-rolled loop is (Python avoids
    // `sum()`, which compensates its rounding on 3.12+), so the two agree bit
    // for bit.
    let values: Vec<f64> = parts
        .iter()
        .filter(|part| part.state != PicoPartState::NotReported)
        .filter_map(|part| part.confidence)
        .collect();
    let overall_confidence = if values.is_empty() {
        None
    } else {
        Some(values.iter().fold(0.0, |sum, value| sum + value) / values.len() as f64)
    };

    let mut parts = parts.into_iter();
    let mut next = || parts.next().expect("four parts were read");
    Ok(PicoExtraction {
        population: next(),
        intervention: next(),
        comparison: next(),
        outcome: next(),
        study_type: json_fields::text(data, "study_type"),
        sample_size: sample_size(data),
        overall_confidence,
        condensed_from_chars: None,
        condensation_status: None,
        notes: Vec::new(),
    })
}

/// Read a suitability reply. Python's `read_suitability`.
///
/// # Errors
///
/// A message when `is_suitable` is not a boolean.
pub fn read_suitability(data: &Value) -> Result<PicoSuitability, String> {
    let Some(is_suitable) = data.get("is_suitable").and_then(Value::as_bool) else {
        return Err(format!(
            "is_suitable is a {}, not a boolean",
            data.get("is_suitable")
                .map_or("NoneType", crate::agents::json_type_name)
        ));
    };
    Ok(PicoSuitability {
        is_suitable,
        is_intervention_study: json_fields::flag(data, "is_intervention_study"),
        has_comparison: json_fields::flag(data, "has_comparison"),
        study_type: json_fields::text(data, "study_type"),
        confidence: clamped_confidence(data.get("confidence")),
        rationale: json_fields::text(data, "rationale"),
        condensed_from_chars: None,
        condensation_status: None,
        notes: Vec::new(),
    })
}

/// Extracts a study's PICO, every part backed by passages of the paper.
///
/// A port of Python's `PicoAgent`. Two independent calls:
/// [`check_suitability`](Self::check_suitability) says whether the paper has a
/// PICO at all, and [`extract`](Self::extract) extracts it; a caller may run
/// the extraction whatever the check answered. Each returns its result or a
/// [`PicoError`] naming why not.
///
/// Text over `condense_config.max_context_chars` is condensed by the
/// configured [`Condenser`] (see [`PicoAgent::pico_condenser`]); with none
/// configured it is refused as [`PicoError::CondensationFailed`] rather than
/// sent whole or cut.
///
/// A stop ([`with_stop`](Self::with_stop)) is read before each model call and
/// the condensation; once set, the call returns [`PicoError::Stopped`].
pub struct PicoAgent<'a> {
    chat: &'a mut dyn JsonChat,
    condenser: Option<&'a mut dyn Condenser>,
    temperature: f64,
    max_tokens: i64,
    max_retries: usize,
    condense_config: ProcessingConfig,
    stop: Option<&'a AtomicBool>,
}

impl<'a> PicoAgent<'a> {
    /// An agent asking through `chat`, with the Cochrane assessor's defaults but
    /// for the output ceiling, 4096.
    #[must_use]
    pub fn new(chat: &'a mut dyn JsonChat) -> Self {
        PicoAgent {
            chat,
            condenser: None,
            temperature: DEFAULT_TEMPERATURE,
            max_tokens: 4096,
            max_retries: DEFAULT_MAX_RETRIES,
            condense_config: ProcessingConfig::default()
                .with_max_context_chars(DEFAULT_CONDENSE_THRESHOLD_CHARS),
            stop: None,
        }
    }

    /// End a call before its next request once `stop` is set (#642).
    ///
    /// Read before each model call and before and after the condensation; an
    /// error from the chat or the condenser while it is set is
    /// [`PicoError::Stopped`], carrying that error's message, in place of `RequestFailed`, `Truncated`,
    /// `UnusableReply` or `CondensationFailed`, and so is a condensation that
    /// finished while it was set (its digest may be partial). A request
    /// already sent runs to its end, and a call that then succeeds returns its
    /// result: a caller that must not keep it reads the stop again. Give the
    /// chat and the condenser's model the same stop
    /// ([`LlmChat::with_stop`](crate::quality::LlmChat::with_stop),
    /// [`LlmContextModel::with_stop`](crate::quality::LlmContextModel::with_stop))
    /// so a map-reduce sends nothing more once it is set.
    #[must_use]
    pub fn with_stop(mut self, stop: &'a AtomicBool) -> Self {
        self.stop = Some(stop);
        self
    }

    /// Condense oversized text through `condenser`.
    #[must_use]
    pub fn with_condenser(mut self, condenser: &'a mut dyn Condenser) -> Self {
        self.condenser = Some(condenser);
        self
    }

    /// Sampling temperature.
    #[must_use]
    pub fn with_temperature(mut self, temperature: f64) -> Self {
        self.temperature = temperature;
        self
    }

    /// The reply's output ceiling.
    #[must_use]
    pub fn with_max_tokens(mut self, max_tokens: i64) -> Self {
        self.max_tokens = max_tokens;
        self
    }

    /// `chat_json`'s attempts per question.
    #[must_use]
    pub fn with_max_retries(mut self, max_retries: usize) -> Self {
        self.max_retries = max_retries;
        self
    }

    /// The budget beyond which text is condensed first.
    #[must_use]
    pub fn with_condense_config(mut self, condense_config: ProcessingConfig) -> Self {
        self.condense_config = condense_config;
        self
    }

    /// The map-reduce over the PICO condensation prompts, for
    /// [`with_condenser`](Self::with_condenser).
    ///
    /// # Errors
    ///
    /// A condensation prompt lacking a placeholder (they are constants, so
    /// this is a defect in this module).
    pub fn pico_condenser(
        model: &'a dyn ContextModel,
        temperature: f64,
        max_tokens: i64,
    ) -> Result<LlmCondenser<'a>, String> {
        LlmCondenser::with_prompts(
            model,
            PromptTemplates {
                extraction_prompt: PICO_CONDENSE_EXTRACTION_PROMPT.to_string(),
                consolidation_prompt: PICO_CONDENSE_CONSOLIDATION_PROMPT.to_string(),
            },
            PICO_CONDENSE_QUERY,
            temperature,
            max_tokens,
        )
    }

    /// Make a paper ready for both PICO calls, condensing it at most once
    /// (#638).
    ///
    /// Hand the result to [`check_suitability_prepared`](Self::check_suitability_prepared)
    /// and [`extract_prepared`](Self::extract_prepared), and to each retry of
    /// either, so a long paper's map-reduce is not run again before every
    /// call. It can be stored with [`PicoPrepared::to_json`], and is for an
    /// agent with this one's `max_context_chars`: another refuses it before
    /// any request.
    ///
    /// # Errors
    ///
    /// [`PicoError::EmptyInput`], [`PicoError::CondensationFailed`],
    /// [`PicoError::RequestFailed`] (a condensation request, #616) or
    /// [`PicoError::Stopped`].
    pub fn prepare(&mut self, title: &str, text: &str) -> Result<PicoPrepared, PicoError> {
        self.prepare_for(title, text, "the suitability check and extraction")
    }

    /// Say whether the paper is an intervention study with a PICO.
    ///
    /// # Errors
    ///
    /// [`PicoError`] naming why no answer could be made.
    pub fn check_suitability(
        &mut self,
        title: &str,
        text: &str,
    ) -> Result<PicoSuitability, PicoError> {
        let prepared = self.prepare_for(title, text, "the suitability check")?;
        self.check_suitability_prepared(&prepared)
    }

    /// [`check_suitability`](Self::check_suitability) over a paper
    /// [`prepare`](Self::prepare) made ready.
    ///
    /// # Errors
    ///
    /// [`PicoError::PreparedOverBudget`] or [`PicoError::PreparedUnderBudget`]
    /// when `prepared` was made by an agent with another budget, before any
    /// request; otherwise [`PicoError`] naming why no answer could be made.
    pub fn check_suitability_prepared(
        &mut self,
        prepared: &PicoPrepared,
    ) -> Result<PicoSuitability, PicoError> {
        let sent = self.sent(prepared)?;
        let label = format!(
            "PICO suitability check of {}",
            repr_prefix(prepared.title())
        );
        let mut suitability = self.ask(
            SUITABILITY_TASK_PROMPT,
            SUITABILITY_RESPONSE_FORMAT,
            prepared.title(),
            sent,
            read_suitability,
            &label,
        )?;
        suitability.condensed_from_chars = prepared.condensed_from_chars();
        suitability.condensation_status = prepared.condensation_status().map(str::to_string);
        suitability.notes = prepared.notes().to_vec();
        Ok(suitability)
    }

    /// Extract the paper's PICO and verify each part's quotes against `text`.
    ///
    /// Citation offsets are `char` indices into `text` exactly as passed.
    ///
    /// # Errors
    ///
    /// [`PicoError::InvalidSimilarity`] for a `min_similarity` outside (0, 1],
    /// before any request; otherwise [`PicoError`] naming why no breakdown
    /// could be made.
    pub fn extract(
        &mut self,
        title: &str,
        text: &str,
        min_similarity: f64,
    ) -> Result<PicoExtraction, PicoError> {
        // Refused before the condensation, so a caller's mistake costs no request.
        check_similarity(min_similarity)?;
        let prepared = self.prepare_for(title, text, "extraction")?;
        self.extract_prepared(&prepared, min_similarity)
    }

    /// [`extract`](Self::extract) over a paper [`prepare`](Self::prepare) made
    /// ready. Quotes are verified against [`PicoPrepared::text`], the paper as
    /// passed to `prepare`, never the digest.
    ///
    /// # Errors
    ///
    /// [`PicoError::InvalidSimilarity`], [`PicoError::PreparedOverBudget`] or
    /// [`PicoError::PreparedUnderBudget`], before any request; otherwise
    /// [`PicoError`] naming why no breakdown could be made.
    pub fn extract_prepared(
        &mut self,
        prepared: &PicoPrepared,
        min_similarity: f64,
    ) -> Result<PicoExtraction, PicoError> {
        check_similarity(min_similarity)?;
        let sent = self.sent(prepared)?;
        let label = format!("PICO extraction of {}", repr_prefix(prepared.title()));
        // Quotes are verified against the paper, never the digest.
        let mut extraction = self.ask(
            EXTRACTION_TASK_PROMPT,
            EXTRACTION_RESPONSE_FORMAT,
            prepared.title(),
            sent,
            |data| read_extraction(data, prepared.text(), min_similarity),
            &label,
        )?;
        extraction.condensed_from_chars = prepared.condensed_from_chars();
        extraction.condensation_status = prepared.condensation_status().map(str::to_string);
        extraction.notes = prepared.notes().to_vec();
        Ok(extraction)
    }

    /// Strip the input, refuse an empty one, condense an oversized one;
    /// `stage` names the calls the digest is for in a degraded run's note.
    fn prepare_for(
        &mut self,
        title: &str,
        text: &str,
        stage: &str,
    ) -> Result<PicoPrepared, PicoError> {
        let condenser = self
            .condenser
            .as_mut()
            .map(|condenser| &mut **condenser as &mut dyn Condenser);
        prepare_text(
            condenser,
            title,
            text,
            &self.condense_config,
            stage,
            self.stop,
        )
    }

    /// What `prepared` sends, refused unless this agent would have made it.
    fn sent<'p>(&self, prepared: &'p PicoPrepared) -> Result<&'p str, PicoError> {
        sent_within(prepared, self.condense_config.max_context_chars)
    }

    fn ask<T>(
        &mut self,
        task: &str,
        response_format: &str,
        title: &str,
        text: &str,
        read: impl Fn(&Value) -> Result<T, String>,
        label: &str,
    ) -> Result<T, PicoError> {
        let sampling = Sampling {
            temperature: self.temperature,
            max_tokens: self.max_tokens,
            max_retries: self.max_retries,
        };
        ask_json(
            &mut *self.chat,
            PICO_SYSTEM_PROMPT,
            &wrapped_prompt(task, response_format, title, text),
            sampling,
            self.stop,
            label,
            LOG_TARGET,
            read,
        )
    }
}

/// The user turn of a question: the task, the paper and the reply's format.
///
/// Concatenated, never formatted, so braces in a paper are text. Shared with
/// the PRISMA 2020 agent.
pub(crate) fn wrapped_prompt(task: &str, response_format: &str, title: &str, text: &str) -> String {
    format!("{task}\n\nPaper Title: {title}\n\nPaper Text:\n{text}\n\n{response_format}")
}

/// Strip the input, refuse an empty one, and condense one over
/// `config.max_context_chars` through `condenser`; never cut.
///
/// `stage` names the calls the digest is for in a degraded run's note. The
/// stop is read before the condensation and after it (the condenser's own too,
/// #963), and wins over whatever the condensation failed with. Shared with the
/// PRISMA 2020 agent.
///
/// # Errors
///
/// [`PicoError::EmptyInput`], [`PicoError::CondensationFailed`] (no
/// condenser, or a refused digest), [`PicoError::RequestFailed`] (a request
/// failed the map-reduce, #616) or [`PicoError::Stopped`].
pub(crate) fn prepare_text(
    condenser: Option<&mut dyn Condenser>,
    title: &str,
    text: &str,
    config: &ProcessingConfig,
    stage: &str,
    stop: Option<&AtomicBool>,
) -> Result<PicoPrepared, PicoError> {
    // Quotes are located in the text as passed, unstripped, so an offset
    // indexes the string the caller will highlight.
    let original = text.to_string();
    let title = python_strip(title).to_string();
    let text = python_strip(text);
    if title.is_empty() && text.is_empty() {
        return Err(PicoError::EmptyInput);
    }
    // `len(text)` is a character count, not a byte count.
    let length = text.chars().count();
    if length <= config.max_context_chars {
        return Ok(prepared(title, original, None, None, Vec::new()));
    }

    if stopped(stop) {
        return Err(PicoError::Stopped(None));
    }
    let label: String = title.chars().take(60).collect();
    let Some(condenser) = condenser else {
        return Err(PicoError::CondensationFailed(
            "no condenser configured".to_string(),
        ));
    };
    let condensed = condense_checked(condenser, text, &label, config, stage);
    // A run stopped part-way can end in a partial digest, which is no
    // digest of the paper, as well as in a failure. The condenser's own stop
    // counts where the agent holds none (#963).
    if stopped(stop) || condenser.stop_requested() {
        return Err(stopped_over(condensed.err().map(|refusal| refusal.reason)));
    }
    let (digest, notes, status) = condensed.map_err(|refusal| {
        refusal.log(&label);
        let message = format!(
            "a {length}-character text could not be condensed to fit {} characters: {}",
            config.max_context_chars, refusal.reason
        );
        // A failed request is one, as on a short paper (#616).
        match refusal.request {
            Some(request) => PicoError::RequestFailed {
                message,
                retryable: request.retryable,
                status: request.status,
            },
            None => PicoError::CondensationFailed(message),
        }
    })?;
    Ok(prepared(
        title,
        original,
        Some(digest),
        Some(status.as_str().to_string()),
        notes,
    ))
}

/// What `prepared` sends, refused unless an agent with `budget` would have
/// made it: over the budget, or condensed though it would send the text whole.
/// Shared with the PRISMA 2020 agent.
///
/// # Errors
///
/// [`PicoError::PreparedOverBudget`] or [`PicoError::PreparedUnderBudget`].
pub(crate) fn sent_within(prepared: &PicoPrepared, budget: usize) -> Result<&str, PicoError> {
    let sent = prepared.sent();
    let chars = sent.chars().count();
    if chars > budget {
        return Err(PicoError::PreparedOverBudget { chars, budget });
    }
    if prepared.digest().is_some() {
        let chars = python_strip(prepared.text()).chars().count();
        if chars <= budget {
            return Err(PicoError::PreparedUnderBudget { chars, budget });
        }
    }
    Ok(sent)
}

/// Send one question and read the reply, asking again once if `read` refuses it.
///
/// The stop is read before each request, and a stop set during a request that
/// failed, the chat's own included (#963), wins over the failure. Shared with
/// the PRISMA 2020 agent.
///
/// # Errors
///
/// [`PicoError::Stopped`], [`PicoError::Truncated`],
/// [`PicoError::RequestFailed`], or [`PicoError::UnusableReply`] (an
/// unparseable reply, or `read` refused every reply; each refusal's message
/// is carried, after `label`, and each is logged at WARNING, #958).
///
/// `log_target` is the Python logger the calling agent's refusals are logged
/// under: PICO's own, and `_full_text_agent`'s for PRISMA 2020, whose Python
/// agent asks through the shared base.
// One more than clippy's seven: the target cannot be folded into another
// argument, and each caller passes a constant.
#[allow(clippy::too_many_arguments)]
pub(crate) fn ask_json<T>(
    chat: &mut dyn JsonChat,
    system_prompt: &str,
    prompt: &str,
    sampling: Sampling,
    stop: Option<&AtomicBool>,
    label: &str,
    log_target: &str,
    read: impl Fn(&Value) -> Result<T, String>,
) -> Result<T, PicoError> {
    let messages = vec![LLMMessage::system(system_prompt), LLMMessage::user(prompt)];

    let mut problems = Vec::new();
    for attempt in 0..READ_ATTEMPTS {
        if stopped(stop) {
            return Err(PicoError::Stopped(None));
        }
        let data = match chat.chat_json(
            &messages,
            sampling.temperature,
            sampling.max_tokens,
            sampling.max_retries,
            true,
        ) {
            Ok(outcome) => outcome.value,
            // A stop set during the call wins over whatever it failed with,
            // as does the chat's own where the agent holds none (#963).
            Err(error) if stopped(stop) || chat.stop_requested() || refused_by_stop(&error) => {
                return Err(stopped_over(Some(error.to_string())))
            }
            Err(error @ ChatJsonError::Truncated { .. }) => {
                return Err(PicoError::Truncated(error.to_string()))
            }
            Err(
                error @ ChatJsonError::Transport {
                    retryable, status, ..
                },
            ) => {
                return Err(PicoError::RequestFailed {
                    message: error.to_string(),
                    retryable,
                    status,
                })
            }
            Err(error) => return Err(PicoError::UnusableReply(error.to_string())),
        };
        match read(&data) {
            Ok(result) => return Ok(result),
            Err(message) => {
                log::warn!(
                    target: log_target,
                    "Unusable reply for {label} (attempt {}/{READ_ATTEMPTS}): {message}",
                    attempt + 1
                );
                problems.push(message);
            }
        }
    }
    Err(PicoError::UnusableReply(unread_message(label, &problems)))
}

/// [`PicoError::Stopped`] over `failure`, dropped where it is no more than
/// the stop's own refusal.
pub(crate) fn stopped_over(failure: Option<String>) -> PicoError {
    PicoError::Stopped(failure.filter(|failure| !failure.contains(STOPPED_MESSAGE)))
}

/// Whether an optional stop is set.
pub(crate) fn stopped(stop: Option<&AtomicBool>) -> bool {
    stop.is_some_and(|stop| stop.load(Ordering::SeqCst))
}

/// Refuse a `min_similarity` outside (0, 1]; NaN fails both comparisons, so it
/// is refused too.
pub(crate) fn check_similarity(min_similarity: f64) -> Result<(), PicoError> {
    if min_similarity > 0.0 && min_similarity <= 1.0 {
        Ok(())
    } else {
        Err(PicoError::InvalidSimilarity(min_similarity))
    }
}

/// A [`PicoPrepared`] `prepare_for` built: its rules hold by construction
/// (`condense_checked` refuses a blank digest and a `Failed` run).
fn prepared(
    title: String,
    text: String,
    digest: Option<String>,
    status: Option<String>,
    notes: Vec<String>,
) -> PicoPrepared {
    PicoPrepared::new(title, text, digest, status, notes)
        .expect("prepare_for keeps PicoPrepared's rules")
}

/// Python's `repr(title[:60])`, for a log label.
pub(crate) fn repr_prefix(title: &str) -> String {
    crate::pyvalue::repr_str(&title.chars().take(60).collect::<String>())
}

/// Python's `_sample_size`: a string verbatim, an integer as its digits (#578).
///
/// A float is refused, as in Python, whose `str(150.0)` is `"150.0"`. An
/// integer past 64 bits arrives here as a float and is refused, where Python
/// keeps it; no participant count is that big.
fn sample_size(data: &Value) -> Option<String> {
    match data.get("sample_size") {
        Some(Value::Number(number)) if number.is_i64() || number.is_u64() => {
            Some(number.to_string())
        }
        _ => json_fields::text(data, "sample_size"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    const TEXT: &str = "Adults aged 40-65 were randomised to metformin or placebo.";
    const SIM: f64 = 0.9;

    fn part(overrides: Value) -> Value {
        let mut value = json!({
            "description": "Adults aged 40 to 65",
            "reported": true,
            "confidence": 0.9,
            "quotes": ["Adults aged 40-65"],
        });
        for (key, item) in overrides.as_object().expect("an object") {
            value[key] = item.clone();
        }
        value
    }

    #[test]
    fn a_found_quote_is_the_papers_span() {
        let result = read_part(
            Some(&part(json!({"quotes": ["adults aged 40–65"]}))),
            TEXT,
            SIM,
        )
        .expect("a part");
        assert_eq!(result.state, PicoPartState::Verified);
        assert_eq!(result.citations[0].text, "Adults aged 40-65");
        assert_eq!(result.citations[0].start, 0);
    }

    #[test]
    fn quotes_as_a_bare_string() {
        // #577: a bare string is read as a list of one.
        let result = read_part(
            Some(&part(json!({"quotes": "Adults aged 40-65"}))),
            TEXT,
            SIM,
        )
        .expect("a part");
        assert_eq!(result.state, PicoPartState::Verified);
        assert_eq!(result.quotes_dropped, 0);

        let blank = read_part(Some(&part(json!({"quotes": "  "}))), TEXT, SIM).expect("a part");
        assert_eq!(blank.state, PicoPartState::Unverified);
        assert_eq!(blank.quotes_dropped, 1);
    }

    #[test]
    fn quotes_beside_not_reported_are_verified() {
        // #577: a quote found makes the part reported; the rest are kept.
        let found = read_part(Some(&part(json!({"reported": false}))), TEXT, SIM).expect("a part");
        assert_eq!(found.state, PicoPartState::Verified);
        assert_eq!(found.citations[0].text, "Adults aged 40-65");

        let lost = read_part(
            Some(&part(json!({"reported": false, "quotes": ["insulin", 3]}))),
            TEXT,
            SIM,
        )
        .expect("a part");
        assert_eq!(lost.state, PicoPartState::NotReported);
        assert_eq!(lost.quotes_not_found, ["insulin"]);
        assert_eq!(lost.quotes_dropped, 1);
    }

    #[test]
    fn a_quote_the_paper_contradicts_keeps_its_reason() {
        // #647: a changed number clears the threshold but is refused (#632).
        let quote = "Adults aged 40-60 were randomised to metformin or placebo.";
        let result = read_part(
            Some(&part(json!({"quotes": ["insulin", quote]}))),
            TEXT,
            SIM,
        )
        .expect("a part");
        assert_eq!(result.state, PicoPartState::Contradicted);
        assert_eq!(result.quotes_not_found, ["insulin"]);
        assert_eq!(
            result.quotes_contradicted,
            [PicoContradictedQuote {
                quote: quote.to_string(),
                contradiction: crate::citations::PassageContradiction::Number,
            }]
        );
        assert_eq!(
            result.to_json()["quotes_contradicted"],
            json!([{"quote": quote, "contradiction": "number"}])
        );

        let found = read_part(
            Some(&part(json!({"quotes": [quote, "or placebo"]}))),
            TEXT,
            SIM,
        )
        .expect("a part");
        assert_eq!(found.state, PicoPartState::Verified);
        assert_eq!(found.quotes_contradicted.len(), 1);
    }

    #[test]
    fn a_not_reported_part_may_have_no_description() {
        // #618: nothing to describe is a fair answer for a part the paper omits.
        for (blank, expected) in [(json!(""), ""), (json!("   "), "   "), (Value::Null, "")] {
            let overrides = json!({"description": blank, "reported": false, "quotes": []});
            let result = read_part(Some(&part(overrides)), TEXT, SIM).expect("a part");
            assert_eq!(result.state, PicoPartState::NotReported);
            assert_eq!(result.description, expected);
        }
        let mut absent = part(json!({"reported": false, "quotes": []}));
        absent
            .as_object_mut()
            .expect("an object")
            .remove("description");
        let result = read_part(Some(&absent), TEXT, SIM).expect("a part");
        assert_eq!(result.description, "");

        let overrides = json!({"description": 3, "reported": false, "quotes": []});
        let error = read_part(Some(&part(overrides)), TEXT, SIM).expect_err("not text");
        assert_eq!(error, "description is a int, not text");
    }

    #[test]
    fn overall_confidence_skips_unreported_parts() {
        let data = json!({
            "population": part(json!({"confidence": 0.9})),
            "intervention": part(json!({"confidence": 0.7})),
            "comparison": part(json!({"reported": false, "confidence": 0.1, "quotes": []})),
            "outcome": part(json!({"confidence": null})),
        });
        let extraction = read_extraction(&data, TEXT, SIM).expect("an extraction");
        assert_eq!(extraction.overall_confidence, Some((0.9 + 0.7) / 2.0));
    }

    #[test]
    fn a_missing_part_names_itself() {
        let data = json!({
            "population": part(json!({})),
            "intervention": part(json!({})),
            "outcome": part(json!({})),
        });
        let error = read_extraction(&data, TEXT, SIM).expect_err("comparison is missing");
        assert!(error.starts_with("comparison: "), "{error}");
    }

    #[test]
    fn a_blank_description_is_refused_as_null_is() {
        // "\x1c" is blank to Python's `str.strip` and not to `trim`. The quote
        // is found, so `reported: false` is overruled and the part is reported.
        for blank in ["", "   ", "\n\t", "\x1c"] {
            for reported in [true, false] {
                let overrides = json!({"description": blank, "reported": reported});
                let error =
                    read_part(Some(&part(overrides)), TEXT, SIM).expect_err("a blank description");
                assert_eq!(error, "description is blank");
            }
        }
    }

    #[test]
    fn an_integer_sample_size_is_kept_as_its_digits() {
        for (value, expected) in [
            (json!(150), Some("150")),
            (json!(0), Some("0")),
            (json!(150.0), None),
            (json!(true), None),
            (json!("N=150"), Some("N=150")),
            (Value::Null, None),
        ] {
            let mut data = json!({
                "population": part(json!({})),
                "intervention": part(json!({})),
                "comparison": part(json!({})),
                "outcome": part(json!({})),
            });
            data["sample_size"] = value.clone();
            let extraction = read_extraction(&data, TEXT, SIM).expect("an extraction");
            assert_eq!(extraction.sample_size.as_deref(), expected, "{value}");
        }
    }

    #[test]
    fn suitability_requires_a_bool_is_suitable() {
        assert!(read_suitability(&json!({"is_suitable": "yes"})).is_err());
    }

    /// What this thread logged under the agent's target since the capture
    /// started, or since the last call.
    fn logged() -> Vec<(log::Level, String)> {
        crate::log_capture::take(LOG_TARGET)
            .into_iter()
            .map(|r| (r.level, r.message))
            .collect()
    }

    #[test]
    fn quotes_that_are_not_a_list_are_logged_at_debug() {
        // #958: Python logs it; the reply still counts one unusable quote.
        crate::log_capture::start();
        for (quotes, python_type) in [(json!({"a": 1}), "dict"), (json!(7), "int")] {
            let (citations, not_found, contradicted, dropped) =
                verify_quotes(Some(&quotes), TEXT, SIM).expect("a check");
            assert!(citations.is_empty() && not_found.is_empty() && contradicted.is_empty());
            assert_eq!(dropped, 1);
            assert_eq!(
                logged(),
                [(
                    log::Level::Debug,
                    format!("Reading quotes as none: the answer was a {python_type}")
                )]
            );
        }
    }

    /// A chat that answers `{}` to every request.
    struct Empty;

    impl JsonChat for Empty {
        fn chat_json(
            &mut self,
            _messages: &[LLMMessage],
            _temperature: f64,
            _max_tokens: i64,
            _max_retries: usize,
            _require_dict: bool,
        ) -> Result<crate::agents::ChatJsonOutcome, ChatJsonError> {
            Ok(crate::agents::ChatJsonOutcome {
                value: json!({}),
                attempts: 1,
                repaired: false,
            })
        }
    }

    #[test]
    fn each_refused_reply_is_logged() {
        // #958: the result carries no refusal when the second reply is read,
        // so the log is then the first one's only trace.
        crate::log_capture::start();
        let sampling = Sampling {
            temperature: 0.0,
            max_tokens: 100,
            max_retries: 1,
        };
        let refusal = |attempt: usize| {
            let message = format!("Unusable reply for label (attempt {attempt}/2): no parts");
            (log::Level::Warn, message)
        };
        let ask = |read: &dyn Fn(&Value) -> Result<(), String>| {
            ask_json(
                &mut Empty, "sys", "q", sampling, None, "label", LOG_TARGET, read,
            )
        };
        assert_eq!(
            ask(&|_| Err("no parts".to_string())),
            Err(PicoError::UnusableReply(
                "label: 2 replies could not be read: no parts".into()
            ))
        );
        assert_eq!(logged(), [refusal(1), refusal(2)]);

        // #958: replies refused for different reasons are both named.
        let asked = std::cell::Cell::new(0);
        let differing = |_: &Value| {
            asked.set(asked.get() + 1);
            Err(format!("fault {}", asked.get()))
        };
        assert_eq!(
            ask(&differing),
            Err(PicoError::UnusableReply(
                "label: 2 replies could not be read: reply 1: fault 1; reply 2: fault 2".into()
            ))
        );
        crate::log_capture::take(LOG_TARGET);

        let asked = std::cell::Cell::new(0);
        let second_reply_only = |_: &Value| {
            asked.set(asked.get() + 1);
            if asked.get() == 1 {
                Err("no parts".to_string())
            } else {
                Ok(())
            }
        };
        assert_eq!(ask(&second_reply_only), Ok(()));
        assert_eq!(logged(), [refusal(1)]);
    }
}
