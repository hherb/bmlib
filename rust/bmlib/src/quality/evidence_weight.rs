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

//! The unattended evidence-weight pipeline: paper in, number out, nobody confirming.
//!
//! A port of `bmlib/quality/evidence_weight.py`. [`assess_unattended`] chains
//! the earlier pieces: design proposal, then (not an RCT, or not a
//! parallel-group one: stop) primary outcomes, then (none: stop) RoB 2 over
//! **all** of them, then the evidence ladder per outcome, then the paper's
//! weight. Machine proposals are accepted as they come; that is what
//! "unattended" means. A reader who confirms each step uses the pieces directly.
//!
//! A failure is never a score. An outcome whose risk of bias was not assessed,
//! whose result was refused, or whose result cannot be laddered has `ladder`
//! `None` and the reason in `ladder_error`; the paper's weight is the largest
//! of the ladders that were built (`None` when there are none).

use std::fmt;
use std::sync::atomic::AtomicBool;

use serde_json::{json, Value};

use crate::context_processor::ProcessingConfig;
use crate::quality::agent_chat::JsonChat;
use crate::quality::cochrane_assessor::{
    DEFAULT_CONDENSE_THRESHOLD_CHARS, DEFAULT_MAX_RETRIES, DEFAULT_TEMPERATURE,
};
use crate::quality::design_agent::{DesignAgent, DesignProposal, ProposalError, QueryCondenser};
use crate::quality::evidence_ladder::{
    build_ladder, paper_weight, start_level, EvidenceLadder, LadderSettings, Level, LADDER_VERSION,
};
use crate::quality::full_text_agent::DEFAULT_MAX_TOKENS;
use crate::quality::outcome_agent::{OutcomeAgent, OutcomeProposal, ProposedOutcome};
use crate::quality::rob2_agent::{
    list, object, text, DomainResult, OutcomeRob2, Rob2Agent, Rob2Run, Rob2RunError,
};

/// Wire `status` of a paper whose design the RoB 2 core questions do not cover.
const STATUS_NOT_COVERED: &str = "not_covered";
/// Wire `status` of a covered trial in which the model found no primary outcome.
const STATUS_NO_PRIMARY_OUTCOME: &str = "no_primary_outcome";
/// Wire `status` of a trial taken all the way through.
const STATUS_ASSESSED: &str = "assessed";

/// How every step of [`assess_unattended`] asks the model: the options the
/// design, outcome and RoB 2 agents each take, passed to all three.
///
/// `num_ctx` is not here: it belongs to the [`JsonChat`] every step shares
/// (`LlmChat::with_num_ctx`). Python's `assess_unattended` takes these as
/// keyword arguments, `num_ctx` among them.
#[derive(Debug, Clone)]
pub struct AgentOptions {
    /// Sampling temperature.
    pub temperature: f64,
    /// The reply's output ceiling.
    pub max_tokens: i64,
    /// `chat_json`'s attempts per question.
    pub max_retries: usize,
    /// The budget beyond which a step condenses the paper first.
    pub condense_config: ProcessingConfig,
}

impl Default for AgentOptions {
    /// The agents' own defaults.
    fn default() -> Self {
        AgentOptions {
            temperature: DEFAULT_TEMPERATURE,
            max_tokens: DEFAULT_MAX_TOKENS,
            max_retries: DEFAULT_MAX_RETRIES,
            condense_config: ProcessingConfig::default()
                .with_max_context_chars(DEFAULT_CONDENSE_THRESHOLD_CHARS),
        }
    }
}

/// Why [`assess_unattended`] or [`assess_outcome`] ended without a result: a
/// step's own error, or invalid settings.
#[derive(Debug, Clone, PartialEq)]
#[non_exhaustive]
pub enum EvidenceWeightError {
    /// The design or outcome proposal could not be made.
    Proposal(ProposalError),
    /// The RoB 2 run was refused or stopped.
    Rob2(Rob2RunError),
    /// The ladder settings fail [`LadderSettings::validate`] (its message).
    /// Python cannot build such settings (#818).
    InvalidSettings(String),
}

impl fmt::Display for EvidenceWeightError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            EvidenceWeightError::Proposal(e) => e.fmt(f),
            EvidenceWeightError::Rob2(e) => e.fmt(f),
            EvidenceWeightError::InvalidSettings(e) => {
                write!(f, "the ladder settings are invalid: {e}")
            }
        }
    }
}

impl std::error::Error for EvidenceWeightError {}

impl From<ProposalError> for EvidenceWeightError {
    fn from(error: ProposalError) -> Self {
        EvidenceWeightError::Proposal(error)
    }
}

impl From<Rob2RunError> for EvidenceWeightError {
    fn from(error: Rob2RunError) -> Self {
        EvidenceWeightError::Rob2(error)
    }
}

/// `from_json`'s refusal of a design the ladder does not cover.
const NOT_COVERED: &str = "the design is not one the ladder covers";

/// The ladder's start level for `design`, or `None` when the ladder does not
/// cover it (no start level, no layout, or a layout other than parallel-group).
///
/// The `start` a caller driving the steps itself passes to [`assess_outcome`],
/// and the rule [`assess_unattended`] returns [`EvidenceWeight::NotCovered`]
/// on. [`start_level`] alone reads the study design and not the layout, so it
/// starts a cluster or crossover trial as it starts a parallel-group one
/// (#896). On `None`, ask for no outcomes and run no RoB 2 step.
#[must_use]
pub fn covered_start(design: &DesignProposal) -> Option<Level> {
    let covered = design.rct_layout.is_some_and(|layout| layout.is_covered());
    start_level(design.design).filter(|_| covered)
}

/// One primary outcome taken through RoB 2 and the ladder.
#[derive(Debug, Clone, PartialEq)]
pub struct AssessedOutcome {
    /// The proposed outcome.
    pub outcome: ProposedOutcome,
    /// Its RoB 2 result.
    pub rob2: OutcomeRob2,
    /// Its ladder; `None` when `rob2.overall` is `None` or the result was
    /// refused (then see `ladder_error`).
    pub ladder: Option<EvidenceLadder>,
    /// Why there is no ladder; `None` when there is one.
    pub ladder_error: Option<String>,
}

impl AssessedOutcome {
    /// Python's `to_dict()`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        json!({
            "outcome": self.outcome.to_json(),
            "rob2": self.rob2.to_json(),
            "ladder": self.ladder,
            "ladder_error": self.ladder_error,
        })
    }

    /// Python's `from_dict()`.
    ///
    /// # Errors
    ///
    /// A message naming the field that is absent, of the wrong type or value,
    /// or saying a ladder and a ladder error are both given or both absent.
    pub fn from_json(value: &Value) -> Result<Self, String> {
        let data = object(value, "the assessed outcome")?;
        let ladder = match data.get("ladder") {
            None | Some(Value::Null) => None,
            Some(raw) => Some(
                serde_json::from_value::<EvidenceLadder>(raw.clone())
                    .map_err(|e| format!("ladder: {e}"))?,
            ),
        };
        let ladder_error = match data.get("ladder_error") {
            None | Some(Value::Null) => None,
            Some(Value::String(error)) => Some(error.clone()),
            Some(_) => return Err("ladder_error is not text".to_string()),
        };
        if ladder.is_some() == ladder_error.is_some() {
            return Err("exactly one of ladder and ladder_error is set".to_string());
        }
        Ok(AssessedOutcome {
            outcome: ProposedOutcome::from_json(data.get("outcome").unwrap_or(&Value::Null))?,
            rob2: OutcomeRob2::from_json(data.get("rob2").unwrap_or(&Value::Null))?,
            ladder,
            ladder_error,
        })
    }
}

/// What [`assess_unattended`] returns.
// One value per paper, never held in bulk; boxing `Assessed` would only make matching on it clumsier.
#[allow(clippy::large_enum_variant)]
#[derive(Debug, Clone, PartialEq)]
pub enum EvidenceWeight {
    /// The paper is not a parallel-group randomised trial; nothing more was asked.
    NotCovered {
        /// The design proposal that said so.
        design: DesignProposal,
    },
    /// A covered trial in which no primary outcome was found; RoB 2 was not asked.
    NoPrimaryOutcome {
        /// The design proposal.
        design: DesignProposal,
        /// The (empty) outcome proposal, which may still say it was condensed.
        outcomes: OutcomeProposal,
    },
    /// A covered trial taken through every step.
    Assessed {
        /// The design proposal.
        design: DesignProposal,
        /// The outcome proposal (never empty).
        outcomes: OutcomeProposal,
        /// The RoB 2 run over all its outcomes.
        run: Rob2Run,
        /// One entry per outcome, in order.
        assessed: Vec<AssessedOutcome>,
        /// The largest ladder weight; `None` when no ladder was built.
        paper_weight: Option<f64>,
        /// Whether the model saw a digest in any step.
        condensed: bool,
        /// The ladder rules that built the ladders ([`LADDER_VERSION`]).
        ladder_version: String,
        /// The ladder's numbers they were built with.
        settings: LadderSettings,
    },
}

impl EvidenceWeight {
    /// Python's `to_dict()` of any variant, tagged by `status`.
    #[must_use]
    pub fn to_json(&self) -> Value {
        match self {
            EvidenceWeight::NotCovered { design } => {
                json!({"status": STATUS_NOT_COVERED, "design": design.to_json()})
            }
            EvidenceWeight::NoPrimaryOutcome { design, outcomes } => json!({
                "status": STATUS_NO_PRIMARY_OUTCOME,
                "design": design.to_json(),
                "outcomes": outcomes.to_json(),
            }),
            EvidenceWeight::Assessed {
                design,
                outcomes,
                run,
                assessed,
                paper_weight,
                condensed,
                ladder_version,
                settings,
            } => json!({
                "status": STATUS_ASSESSED,
                "design": design.to_json(),
                "outcomes": outcomes.to_json(),
                "run": run.to_json(),
                "assessed": assessed.iter().map(AssessedOutcome::to_json).collect::<Vec<_>>(),
                "paper_weight": paper_weight,
                "condensed": condensed,
                "ladder_version": ladder_version,
                "settings": settings,
            }),
        }
    }

    /// Python's `evidence_weight_from_dict()`, by `status`.
    ///
    /// # Errors
    ///
    /// A message when `status` is unknown, `ladder_version` is not
    /// [`LADDER_VERSION`], the settings fail [`LadderSettings::validate`], a
    /// field is absent or of the wrong type or value, or the parts disagree
    /// with what [`assess_unattended`] writes (a `not_covered` design the
    /// ladder covers; a `no_primary_outcome` or `assessed` design it does not;
    /// primary outcomes under `no_primary_outcome` or none under `assessed`; a
    /// different number of outcomes, RoB 2 results or assessed outcomes; a RoB
    /// 2 result named for another outcome; an assessed outcome other than the
    /// one [`assess_outcome`] rebuilds from the design, run, outcome and
    /// settings, #813; a `paper_weight` that is not the largest ladder weight;
    /// a `condensed` other than what the design, outcome and RoB 2 steps
    /// record).
    pub fn from_json(value: &Value) -> Result<Self, String> {
        let data = object(value, "the evidence weight")?;
        let status = text(data, "status")?;
        let part = |key: &str| data.get(key).unwrap_or(&Value::Null);
        let design = DesignProposal::from_json(part("design"))?;
        let start = covered_start(&design);
        if status == STATUS_NOT_COVERED {
            if start.is_some() {
                return Err("a not_covered result's design is one the ladder covers".to_string());
            }
            return Ok(EvidenceWeight::NotCovered { design });
        }
        let outcomes = OutcomeProposal::from_json(part("outcomes"))?;
        if status == STATUS_NO_PRIMARY_OUTCOME {
            if start.is_none() {
                return Err(NOT_COVERED.to_string());
            }
            if !outcomes.outcomes.is_empty() {
                return Err("a no_primary_outcome result has primary outcomes".to_string());
            }
            return Ok(EvidenceWeight::NoPrimaryOutcome { design, outcomes });
        }
        if status != STATUS_ASSESSED {
            return Err(format!(
                "status \"{status}\" is not {STATUS_NOT_COVERED}, {STATUS_NO_PRIMARY_OUTCOME} or {STATUS_ASSESSED}"
            ));
        }
        let ladder_version = text(data, "ladder_version")?;
        if ladder_version != LADDER_VERSION {
            return Err(format!(
                "ladder_version {ladder_version} is not {LADDER_VERSION}"
            ));
        }
        let settings = serde_json::from_value::<LadderSettings>(part("settings").clone())
            .map_err(|e| e.to_string())?;
        let run = Rob2Run::from_json(part("run"))?;
        let assessed = list(data, "assessed")?
            .iter()
            .map(AssessedOutcome::from_json)
            .collect::<Result<Vec<_>, _>>()?;
        if assessed.len() != run.outcomes.len() || assessed.len() != outcomes.outcomes.len() {
            return Err("outcomes, run and assessed do not have the same length".to_string());
        }
        let start = start.ok_or(NOT_COVERED)?;
        if assessed.is_empty() {
            return Err("an assessed result has no primary outcomes".to_string());
        }
        for (index, ((one, proposed), rob2)) in assessed
            .iter()
            .zip(&outcomes.outcomes)
            .zip(&run.outcomes)
            .enumerate()
        {
            if rob2.outcome != proposed.name {
                return Err(format!(
                    "run.outcomes[{index}] is not the RoB 2 result of outcome {index}"
                ));
            }
            if one.outcome != *proposed || one.rob2 != *rob2 {
                return Err(format!(
                    "assessed[{index}] is not outcome {index} of outcomes and run"
                ));
            }
            let rebuilt = assess_outcome(start, &run.study, proposed, rob2, &settings)
                .map_err(|e| e.to_string())?;
            if *one != rebuilt {
                let field = if one.ladder != rebuilt.ladder {
                    "ladder"
                } else {
                    "ladder_error"
                };
                return Err(format!(
                    "assessed[{index}]'s {field} is not the one its design, \
                     RoB 2 result, reported result and settings give"
                ));
            }
        }
        let expected = weight_of(&assessed);
        let given = match data.get("paper_weight") {
            None | Some(Value::Null) => None,
            Some(number) => Some(number.as_f64().ok_or("paper_weight is not a number")?),
        };
        if given != expected {
            // Python's repr: `None` or the bare number, never `Some(..)`.
            let shown = |w: Option<f64>| w.map_or("None".to_string(), |w| format!("{w:?}"));
            return Err(format!(
                "paper_weight {} is not the largest ladder weight {}",
                shown(given),
                shown(expected)
            ));
        }
        let condensed = data
            .get("condensed")
            .and_then(Value::as_bool)
            .ok_or("condensed is not a boolean")?;
        if condensed != any_condensed(&design, &outcomes, &run) {
            return Err(
                "condensed is not what the design, outcome and RoB 2 steps record".to_string(),
            );
        }
        Ok(EvidenceWeight::Assessed {
            design,
            outcomes,
            run,
            assessed,
            paper_weight: expected,
            condensed,
            ladder_version: ladder_version.to_string(),
            settings,
        })
    }
}

/// The largest weight of the ladders built.
fn weight_of(assessed: &[AssessedOutcome]) -> Option<f64> {
    let ladders: Vec<EvidenceLadder> = assessed.iter().filter_map(|a| a.ladder.clone()).collect();
    paper_weight(&ladders)
}

/// The ladder error of an outcome whose overall judgement is `None`, naming why if known.
fn not_assessed(study: &DomainResult, rob2: &OutcomeRob2) -> String {
    let mut failed: Vec<String> = std::iter::once(study)
        .chain(&rob2.domains)
        .filter_map(|d| match d {
            DomainResult::Failed { domain, reason, .. } => {
                Some(format!("{domain:?} failed ({reason})"))
            }
            DomainResult::Assessed(_) => None,
        })
        .collect();
    if let Some(error) = &rob2.escalation_error {
        failed.push(format!("the escalation question failed ({error})"));
    }
    let base = "the outcome's risk of bias was not assessed";
    if failed.is_empty() {
        base.to_string()
    } else {
        format!("{base}: {}", failed.join("; "))
    }
}

/// Why no ladder can be built for this outcome, or `None` when one can.
///
/// The text is stored and compared on read (#813), here and in Python's twin:
/// reword it (or [`not_assessed`]'s, or a `build_ladder` refusal
/// [`assess_outcome`] stores) only with a [`LADDER_VERSION`] bump, or every
/// stored result with such an outcome reads as edited.
fn ladder_error(
    study: &DomainResult,
    outcome: &ProposedOutcome,
    rob2: &OutcomeRob2,
) -> Option<String> {
    if rob2.overall.is_none() {
        return Some(not_assessed(study, rob2));
    }
    outcome
        .result_error
        .as_ref()
        .map(|error| format!("the reported result was refused: {error}"))
}

/// Take one outcome's combined RoB 2 result through the evidence ladder.
///
/// The step after [`crate::quality::combine_outcome`] for a caller that
/// drives RoB 2 a step at a time; [`assess_unattended`] calls it for every
/// outcome. `start` is the design's [`covered_start`] (`None` for a design not
/// covered: then there is nothing to assess), `study` the run's D1.
/// An outcome whose risk of bias was not assessed (naming each failed domain
/// and a failed escalation), whose reported result was refused, or whose
/// result cannot be laddered has `ladder` `None` and the reason in
/// `ladder_error`, never a score. The paper's weight is then
/// [`paper_weight`] of the ladders that were built.
///
/// # Errors
///
/// [`EvidenceWeightError::InvalidSettings`] when `settings` fail
/// [`LadderSettings::validate`]: a caller's mistake, not a fact about the
/// outcome, so it is never an outcome's `ladder_error` (#818).
pub fn assess_outcome(
    start: Level,
    study: &DomainResult,
    outcome: &ProposedOutcome,
    rob2: &OutcomeRob2,
    settings: &LadderSettings,
) -> Result<AssessedOutcome, EvidenceWeightError> {
    settings
        .validate()
        .map_err(EvidenceWeightError::InvalidSettings)?;
    let mut error = ladder_error(study, outcome, rob2);
    let mut ladder = None;
    if let (None, Some(overall)) = (&error, rob2.overall) {
        match build_ladder(start, overall, outcome.result.as_ref(), settings) {
            Ok(built) => ladder = Some(built),
            Err(message) => error = Some(message),
        }
    }
    Ok(AssessedOutcome {
        outcome: outcome.clone(),
        rob2: rob2.clone(),
        ladder,
        ladder_error: error,
    })
}

/// Whether the model saw a digest in the design, outcome or any RoB 2 step.
fn any_condensed(design: &DesignProposal, outcomes: &OutcomeProposal, run: &Rob2Run) -> bool {
    design.condensed
        || outcomes.condensed
        || std::iter::once(&run.study)
            .chain(run.outcomes.iter().flat_map(|o| &o.domains))
            .any(|d| matches!(d, DomainResult::Assessed(a) if a.condensed))
}

/// Take one paper from full text to its evidence weight, with nobody confirming.
///
/// Every step uses `chat`, the optional `condenser`, `stop` and `options`;
/// `text`'s citation offsets are code points into it exactly as passed.
///
/// # Errors
///
/// [`EvidenceWeightError`] when a step could not be made at all (empty text,
/// bad `min_similarity`, stop, an unreadable proposal), wrapping its own error;
/// [`EvidenceWeightError::InvalidSettings`] for `settings` that fail
/// [`LadderSettings::validate`], before any request (#818).
// The borrowed chat, condenser and stop cannot share a struct with the owned options.
#[allow(clippy::too_many_arguments)]
pub fn assess_unattended(
    chat: &mut dyn JsonChat,
    mut condenser: Option<&mut dyn QueryCondenser>,
    stop: Option<&AtomicBool>,
    settings: &LadderSettings,
    options: &AgentOptions,
    title: &str,
    text: &str,
    min_similarity: f64,
) -> Result<EvidenceWeight, EvidenceWeightError> {
    settings
        .validate()
        .map_err(EvidenceWeightError::InvalidSettings)?;
    let design = {
        let mut agent = DesignAgent::new(&mut *chat)
            .with_temperature(options.temperature)
            .with_max_tokens(options.max_tokens)
            .with_max_retries(options.max_retries)
            .with_condense_config(options.condense_config.clone());
        if let Some(stop) = stop {
            agent = agent.with_stop(stop);
        }
        if let Some(condenser) = condenser.as_mut() {
            agent = agent.with_condenser(&mut **condenser);
        }
        agent.propose(title, text, min_similarity)?
    };
    let Some(start) = covered_start(&design) else {
        return Ok(EvidenceWeight::NotCovered { design });
    };

    let outcomes = {
        let mut agent = OutcomeAgent::new(&mut *chat)
            .with_temperature(options.temperature)
            .with_max_tokens(options.max_tokens)
            .with_max_retries(options.max_retries)
            .with_condense_config(options.condense_config.clone());
        if let Some(stop) = stop {
            agent = agent.with_stop(stop);
        }
        if let Some(condenser) = condenser.as_mut() {
            agent = agent.with_condenser(&mut **condenser);
        }
        agent.propose(title, text, min_similarity)?
    };
    if outcomes.outcomes.is_empty() {
        return Ok(EvidenceWeight::NoPrimaryOutcome { design, outcomes });
    }

    let run = {
        let mut agent = Rob2Agent::new(&mut *chat)
            .with_temperature(options.temperature)
            .with_max_tokens(options.max_tokens)
            .with_max_retries(options.max_retries)
            .with_condense_config(options.condense_config.clone());
        if let Some(stop) = stop {
            agent = agent.with_stop(stop);
        }
        if let Some(condenser) = condenser.as_mut() {
            agent = agent.with_condenser(&mut **condenser);
        }
        agent.assess(title, text, &outcomes.outcomes, min_similarity)?
    };

    let assessed = outcomes
        .outcomes
        .iter()
        .zip(&run.outcomes)
        .map(|(proposed, rob2)| assess_outcome(start, &run.study, proposed, rob2, settings))
        .collect::<Result<Vec<_>, _>>()?;
    let paper_weight = weight_of(&assessed);
    let condensed = any_condensed(&design, &outcomes, &run);
    Ok(EvidenceWeight::Assessed {
        design,
        outcomes,
        run,
        assessed,
        paper_weight,
        condensed,
        ladder_version: LADDER_VERSION.to_string(),
        settings: settings.clone(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::agents::{ChatJsonError, ChatJsonOutcome};
    use crate::llm::LLMMessage;
    use crate::quality::rob2_agent::tests::{
        low_run, Condenser, PLANNED_HOSPITALISATION, SIM, TEXT as RANDOMISED,
    };
    use crate::quality::rob2_algorithm::{Domain, Judgement};
    use std::sync::atomic::Ordering;

    const DESIGN_QUOTE: &str = "Participants were randomly assigned 1:1 to metformin or placebo.";
    const OUTCOME_QUOTE: &str = "The primary outcome was all-cause mortality at 28 days.";

    fn text() -> String {
        format!("{DESIGN_QUOTE} {OUTCOME_QUOTE} {PLANNED_HOSPITALISATION} {RANDOMISED}")
    }

    fn design(study_design: &str, layout: Option<&str>) -> Value {
        json!({
            "study_design": study_design,
            "rct_layout": layout,
            "quotes": [DESIGN_QUOTE],
            "reasoning": "Why.",
        })
    }

    fn outcome(name: &str, ci_low: f64, ci_high: f64) -> Value {
        json!({
            "name": name,
            "timepoint": "28 days",
            "quotes": [OUTCOME_QUOTE],
            "result": {
                "measure": "risk ratio", "scale": "ratio", "estimate": 0.7,
                "ci_low": ci_low, "ci_high": ci_high, "ci_level": 0.95, "n_analysed": 1200,
            },
        })
    }

    fn outcomes(list: Vec<Value>) -> Value {
        json!({ "primary_outcomes": list })
    }

    /// Answers each request with the next reply; sets `stop` at request `stop_at`.
    /// Records each request's sampling as `(temperature, max_tokens, max_retries)`.
    struct Scripted<'s> {
        replies: Vec<Value>,
        sent: usize,
        stop: Option<(&'s AtomicBool, usize)>,
        sampling: Vec<(f64, i64, usize)>,
    }

    impl<'s> Scripted<'s> {
        fn new(replies: Vec<Value>) -> Self {
            Scripted {
                replies,
                sent: 0,
                stop: None,
                sampling: Vec::new(),
            }
        }
    }

    impl JsonChat for Scripted<'_> {
        fn chat_json(
            &mut self,
            _messages: &[LLMMessage],
            temperature: f64,
            max_tokens: i64,
            max_retries: usize,
            _require_dict: bool,
        ) -> Result<ChatJsonOutcome, ChatJsonError> {
            self.sampling.push((temperature, max_tokens, max_retries));
            self.sent += 1;
            if let Some((stop, at)) = self.stop {
                if self.sent == at {
                    stop.store(true, Ordering::SeqCst);
                }
            }
            Ok(ChatJsonOutcome {
                value: self
                    .replies
                    .get(self.sent - 1)
                    .expect("no more replies")
                    .clone(),
                attempts: 1,
                repaired: false,
            })
        }
    }

    fn run(chat: &mut Scripted<'_>, text: &str) -> Result<EvidenceWeight, EvidenceWeightError> {
        assess_unattended(
            chat,
            None,
            None,
            &LadderSettings::default(),
            &AgentOptions::default(),
            "A trial",
            text,
            SIM,
        )
    }

    fn assessed(result: EvidenceWeight) -> (Vec<AssessedOutcome>, Option<f64>, bool) {
        match result {
            EvidenceWeight::Assessed {
                assessed,
                paper_weight,
                condensed,
                ..
            } => (assessed, paper_weight, condensed),
            other => panic!("not assessed: {other:?}"),
        }
    }

    #[test]
    fn a_design_not_covered_stops_after_one_request() {
        for (study, layout) in [
            ("cohort_prospective", None),
            ("rct", Some("crossover")),
            ("rct", Some("cluster")),
        ] {
            let mut chat = Scripted::new(vec![design(study, layout)]);
            let result = run(&mut chat, &text()).expect("result");
            assert!(
                matches!(result, EvidenceWeight::NotCovered { .. }),
                "{study}"
            );
            assert_eq!(chat.sent, 1);
        }
    }

    /// #896: the start a step caller passes is the rule the one-shot stops on.
    /// `start_level` reads the study design alone, so it starts a cluster or
    /// crossover trial as it starts a parallel-group one.
    #[test]
    fn a_design_not_covered_has_no_start() {
        for (study, layout, by_design_alone) in [
            ("cohort_prospective", None, None),
            ("rct", Some("crossover"), Some(Level::High)),
            ("rct", Some("cluster"), Some(Level::High)),
        ] {
            let mut chat = Scripted::new(vec![design(study, layout)]);
            let result = run(&mut chat, &text()).expect("result");
            let EvidenceWeight::NotCovered { design } = result else {
                panic!("{study} {layout:?} is covered");
            };
            assert_eq!(start_level(design.design), by_design_alone);
            assert_eq!(crate::quality::covered_start(&design), None);
        }
        let mut chat = Scripted::new(vec![design("rct", Some("parallel")), outcomes(vec![])]);
        let EvidenceWeight::NoPrimaryOutcome { design, .. } =
            run(&mut chat, &text()).expect("result")
        else {
            panic!("not NoPrimaryOutcome");
        };
        assert_eq!(covered_start(&design), Some(Level::High));
    }

    #[test]
    fn no_primary_outcome_stops_before_rob2() {
        let mut chat = Scripted::new(vec![design("rct", Some("parallel")), outcomes(vec![])]);
        let result = run(&mut chat, &text()).expect("result");
        let EvidenceWeight::NoPrimaryOutcome { outcomes, .. } = result else {
            panic!("not NoPrimaryOutcome");
        };
        assert!(outcomes.outcomes.is_empty());
        assert_eq!(chat.sent, 2);
    }

    #[test]
    fn a_step_that_cannot_be_made_names_its_own_error() {
        let mut chat = Scripted::new(vec![]);
        let error = run(&mut chat, "   ").expect_err("empty");
        assert_eq!(
            error,
            EvidenceWeightError::Proposal(ProposalError::EmptyInput)
        );
        assert_eq!(error.to_string(), "the paper's text is empty");
    }

    /// #818: settings `validate` refuses fail the run before any request.
    #[test]
    fn invalid_settings_are_refused_before_any_request() {
        let settings = LadderSettings {
            weight_high: 0.2,
            weight_low: 0.9,
            ..LadderSettings::default()
        };
        let reason = settings.validate().expect_err("invalid");
        let mut chat = Scripted::new(one_outcome_replies());
        let error = assess_unattended(
            &mut chat,
            None,
            None,
            &settings,
            &AgentOptions::default(),
            "A trial",
            &text(),
            SIM,
        )
        .expect_err("refused");
        assert_eq!(chat.sent, 0);
        assert_eq!(error, EvidenceWeightError::InvalidSettings(reason.clone()));
        assert_eq!(
            error.to_string(),
            format!("the ladder settings are invalid: {reason}")
        );
    }

    #[test]
    fn a_stop_in_rob2_is_the_rob2_error() {
        let stop = AtomicBool::new(false);
        let mut chat = Scripted::new(vec![
            design("rct", Some("parallel")),
            outcomes(vec![outcome("Mortality", 0.55, 0.88)]),
        ]);
        chat.stop = Some((&stop, 2));
        let error = assess_unattended(
            &mut chat,
            None,
            Some(&stop),
            &LadderSettings::default(),
            &AgentOptions::default(),
            "A trial",
            &text(),
            SIM,
        )
        .expect_err("stopped");
        assert_eq!(error, EvidenceWeightError::Rob2(Rob2RunError::Stopped));
    }

    fn one_outcome_replies() -> Vec<Value> {
        let mut replies = vec![
            design("rct", Some("parallel")),
            outcomes(vec![outcome("Mortality", 0.55, 0.88)]),
        ];
        replies.extend(low_run(1));
        replies
    }

    #[test]
    fn one_outcome_runs_through_to_a_weight() {
        let mut chat = Scripted::new(one_outcome_replies());
        let (assessed, weight, condensed) = assessed(run(&mut chat, &text()).expect("result"));
        assert_eq!(chat.sent, 2 + 5);
        let [only] = assessed.as_slice() else {
            panic!("one outcome");
        };
        assert_eq!(
            (only.outcome.name.as_str(), &only.ladder_error),
            ("Mortality", &None)
        );
        let ladder = only.ladder.as_ref().expect("ladder");
        assert_eq!((ladder.start, ladder.level), (Level::High, Level::High));
        assert_eq!(weight, Some(ladder.weight));
        assert_eq!(weight, Some(LadderSettings::default().weight_high));
        assert!(!condensed);
    }

    #[test]
    fn the_result_says_which_rules_and_wording_made_it() {
        let mut chat = Scripted::new(one_outcome_replies());
        match run(&mut chat, &text()).expect("result") {
            EvidenceWeight::Assessed {
                design,
                outcomes,
                ladder_version,
                settings,
                ..
            } => {
                assert_eq!(ladder_version, LADDER_VERSION);
                assert_eq!(settings, LadderSettings::default());
                assert_eq!(
                    design.prompt_version,
                    crate::quality::design_agent::DESIGN_PROMPT_VERSION
                );
                assert_eq!(
                    outcomes.prompt_version,
                    crate::quality::outcome_agent::OUTCOME_PROMPT_VERSION
                );
            }
            other => panic!("not assessed: {other:?}"),
        }
    }

    #[test]
    fn a_refused_result_has_no_ladder_and_the_other_outcome_sets_the_weight() {
        let mut replies = vec![
            design("rct", Some("parallel")),
            outcomes(vec![
                outcome("Mortality", 0.55, 0.88),
                outcome("Hospitalisation", 0.9, 0.5),
            ]),
        ];
        replies.extend(low_run(2));
        let mut chat = Scripted::new(replies);
        let (assessed, weight, _) = assessed(run(&mut chat, &text()).expect("result"));
        assert_eq!(chat.sent, 2 + 9);
        let [good, bad] = assessed.as_slice() else {
            panic!("two outcomes");
        };
        assert_eq!(bad.rob2.overall, Some(Judgement::Low));
        let refusal = bad.outcome.result_error.clone().expect("refused");
        assert!(bad.ladder.is_none());
        assert_eq!(
            bad.ladder_error,
            Some(format!("the reported result was refused: {refusal}"))
        );
        assert_eq!(weight, good.ladder.as_ref().map(|l| l.weight));
        assert!(weight.is_some());
    }

    fn bad_d3() -> Value {
        json!({"answers": {"3.1": {"answer": "Unclear", "quotes": [], "reasoning": "x"}}})
    }

    #[test]
    fn a_failed_domain_leaves_that_outcome_not_assessed() {
        let mut replies = vec![
            design("rct", Some("parallel")),
            outcomes(vec![
                outcome("Mortality", 0.55, 0.88),
                outcome("Hospitalisation", 0.55, 0.88),
            ]),
        ];
        let rob2 = low_run(2);
        // D1, D2, a D3 that stays unreadable after the re-ask, D4, D5; then the second outcome.
        replies.extend([rob2[0].clone(), rob2[1].clone(), bad_d3(), bad_d3()]);
        replies.extend(rob2[3..].iter().cloned());
        let mut chat = Scripted::new(replies);
        let (assessed, weight, _) = assessed(run(&mut chat, &text()).expect("result"));
        let [failed, fine] = assessed.as_slice() else {
            panic!("two outcomes");
        };
        assert!(failed.rob2.overall.is_none() && failed.ladder.is_none());
        let error = failed.ladder_error.as_deref().expect("reason");
        assert!(
            error.starts_with("the outcome's risk of bias was not assessed: D3 failed ("),
            "{error}"
        );
        assert!(error.contains("answers.3.1.answer"), "{error}");
        assert_eq!(weight, fine.ladder.as_ref().map(|l| l.weight));
        assert!(weight.is_some());
    }

    #[test]
    fn no_ladder_at_all_is_no_weight() {
        let mut replies = vec![
            design("rct", Some("parallel")),
            outcomes(vec![outcome("Mortality", 0.55, 0.88)]),
            json!({"answers": {}}),
            json!({"answers": {}}),
        ];
        replies.extend(low_run(1)[1..].iter().cloned());
        let mut chat = Scripted::new(replies);
        let result = run(&mut chat, &text()).expect("result");
        // A D1 failure's ladder_error and a null paper_weight both read back (#813).
        assert_eq!(
            EvidenceWeight::from_json(&result.to_json()),
            Ok(result.clone())
        );
        let (assessed, weight, _) = assessed(result);
        let error = assessed[0].ladder_error.as_deref().expect("reason");
        assert!(
            assessed[0].ladder.is_none() && error.contains("D1 failed ("),
            "{error}"
        );
        assert_eq!(weight, None);
    }

    #[test]
    fn a_paper_over_the_window_is_flagged_condensed() {
        let big = format!(
            "{} {}",
            text(),
            "Filler sentence about nothing. ".repeat(2000)
        );
        let mut condenser = Condenser(Vec::new());
        let mut chat = Scripted::new(one_outcome_replies());
        let result = assess_unattended(
            &mut chat,
            Some(&mut condenser),
            None,
            &LadderSettings::default(),
            &AgentOptions::default(),
            "A trial",
            &big,
            SIM,
        )
        .expect("result");
        assert_eq!(
            EvidenceWeight::from_json(&result.to_json()),
            Ok(result.clone())
        );
        assert!(assessed(result).2);
        assert_eq!(condenser.0.len(), 2 + 5);
    }

    /// Records the budget of every condensation it is asked for.
    struct Budgets(Vec<usize>);

    impl QueryCondenser for Budgets {
        fn condense(
            &mut self,
            query: &str,
            text: &str,
            label: &str,
            config: &ProcessingConfig,
        ) -> crate::context_processor::ProcessingResult {
            self.0.push(config.max_context_chars);
            Condenser(Vec::new()).condense(query, text, label, config)
        }
    }

    #[test]
    fn every_option_reaches_all_three_steps() {
        let options = AgentOptions {
            temperature: 0.4,
            max_tokens: 777,
            max_retries: 2,
            condense_config: ProcessingConfig::default().with_max_context_chars(100),
        };
        let mut condenser = Budgets(Vec::new());
        let mut chat = Scripted::new(one_outcome_replies());
        let result = assess_unattended(
            &mut chat,
            Some(&mut condenser),
            None,
            &LadderSettings::default(),
            &options,
            "A trial",
            &text(),
            SIM,
        )
        .expect("result");
        assert!(assessed(result).2);
        // Design, outcomes, then D1-D5: every step condensed at the small budget.
        assert_eq!(condenser.0, vec![100; 2 + 5]);
        assert_eq!(chat.sampling, vec![(0.4, 777, 2); 2 + 5]);
    }

    fn parts() -> (DesignProposal, OutcomeProposal, Rob2Run) {
        let mut chat = Scripted::new(one_outcome_replies());
        match run(&mut chat, &text()).expect("result") {
            EvidenceWeight::Assessed {
                design,
                outcomes,
                run,
                ..
            } => (design, outcomes, run),
            other => panic!("not assessed: {other:?}"),
        }
    }

    #[test]
    fn condensed_if_any_step_was() {
        let (d, o, r) = parts();
        assert!(!any_condensed(&d, &o, &r));
        let mut one = d.clone();
        one.condensed = true;
        assert!(any_condensed(&one, &o, &r));
        let mut one = o.clone();
        one.condensed = true;
        assert!(any_condensed(&d, &one, &r));
        let mut one = r.clone();
        let DomainResult::Assessed(domain) = &mut one.outcomes[0].domains[2] else {
            panic!("D4 assessed");
        };
        domain.condensed = true;
        assert_eq!(domain.domain, Domain::D4);
        assert!(any_condensed(&d, &o, &one));
    }

    fn assessed_two() -> EvidenceWeight {
        let mut replies = vec![
            design("rct", Some("parallel")),
            outcomes(vec![
                outcome("Mortality", 0.55, 0.88),
                outcome("Hospitalisation", 0.9, 0.5),
            ]),
        ];
        replies.extend(low_run(2));
        run(&mut Scripted::new(replies), &text()).expect("result")
    }

    #[test]
    fn every_status_round_trips_through_json() {
        let results = [
            run(
                &mut Scripted::new(vec![design("cohort_prospective", None)]),
                &text(),
            )
            .expect("not covered"),
            run(
                &mut Scripted::new(vec![design("rct", Some("parallel")), outcomes(vec![])]),
                &text(),
            )
            .expect("none"),
            assessed_two(),
        ];
        for original in results {
            let wire: Value = serde_json::from_str(&original.to_json().to_string()).expect("json");
            assert_eq!(EvidenceWeight::from_json(&wire), Ok(original));
        }
    }

    #[test]
    fn what_does_not_add_up_is_refused() {
        type Change = fn(&mut Value);
        let cases: [(Change, &str); 11] = [
            (|w| w["status"] = json!("maybe"), "status \"maybe\""),
            (
                |w| w["ladder_version"] = json!("ladder/0"),
                "ladder_version ladder/0 is not",
            ),
            (
                |w| w["settings"]["high_steps"] = json!(-1),
                "high_steps must be a whole",
            ),
            (
                |w| drop(w.as_object_mut().unwrap().remove("settings")),
                "the ladder settings are not an object",
            ),
            (
                |w| w["design"]["prompt_version"] = json!(-1),
                "fits 32 bits",
            ),
            (
                |w| {
                    drop(
                        w["outcomes"]
                            .as_object_mut()
                            .unwrap()
                            .remove("prompt_version"),
                    )
                },
                "prompt_version is not a whole",
            ),
            (|w| w["paper_weight"] = json!(0.1), "paper_weight"),
            (
                |w| drop(w["assessed"].as_array_mut().unwrap().pop()),
                "same length",
            ),
            (
                |w| w["assessed"].as_array_mut().unwrap().reverse(),
                "assessed[0] is not outcome 0",
            ),
            (
                |w| w["assessed"][0]["ladder_error"] = json!("x"),
                "exactly one",
            ),
            (
                |w| w["assessed"][0]["ladder"]["level"] = json!("best"),
                "ladder",
            ),
        ];
        for (change, message) in cases {
            let mut wire = assessed_two().to_json();
            change(&mut wire);
            let error = EvidenceWeight::from_json(&wire).expect_err(message);
            assert!(error.contains(message), "{error} lacks {message}");
        }
    }
}
