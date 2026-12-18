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

//! The model's reading of a paper's transparency statements, and the agent
//! that asks.
//!
//! Not `bmlib::transparency`, the API analyzer, which asks CrossRef and
//! PubMed. This module asks a model what the paper's own text says about
//! funding, conflicts of interest, data availability, author contributions
//! and registration: one call over the full text
//! ([`TransparencyAgent::assess`]), and, for a statement judged
//! `not_reported` over a condensed paper, the same question for that
//! statement alone over a digest made for it ([`TransparencyAgent::recheck`]).
//! The reply is read by [`read_transparency_reply`], which locates every quote
//! in the paper as passed.
//!
//! Nothing is truncated: a paper over the window is condensed once, keeping
//! the sentences that bear on the statements asked, and the reply says it was
//! (`condensed_from_chars`). The prompts ask for no score, quality or
//! confidence. Reached by module path, not re-exported at the `quality` root.
//!
//! A port of `bmlib/quality/transparency_agent.py`; the prompts are pinned by
//! `tests/fixtures/transparency_replies.json`.

use std::sync::atomic::AtomicBool;

use serde_json::{json, Value};

use crate::context_processor::ProcessingConfig;
use crate::pyvalue::python_strip;
use crate::quality::agent_chat::JsonChat;
use crate::quality::cochrane_assessor::{
    DEFAULT_CONDENSE_THRESHOLD_CHARS, DEFAULT_MAX_RETRIES, DEFAULT_TEMPERATURE,
};
pub use crate::quality::design_agent::ProposalError;
use crate::quality::full_text_agent::DEFAULT_MAX_TOKENS;
use crate::quality::full_text_agent::{
    ask_until_readable, check_similarity, check_stop, condense_once_or_empty, step_prompt_chars,
    Sampling, LABEL_CHARS,
};
pub use crate::quality::full_text_agent::{LlmQueryCondenser, QueryCondenser};
use crate::quality::transparency_models::{read_transparency_reply, Statement, TransparencyReply};

/// Bumped whenever the prompts below change, so a stored reading says which
/// wording produced it. Python's `TRANSPARENCY_PROMPT_VERSION`.
pub const TRANSPARENCY_PROMPT_VERSION: u32 = 1;

/// Where the question has the asked statements' definitions put in.
const STATEMENTS_PLACEHOLDER: &str = "{statements}";

/// The system turn. Byte-identical to Python's; the contract pins it.
pub const TRANSPARENCY_SYSTEM_PROMPT: &str = r##"You are an expert in research transparency, open science and publication ethics.

CRITICAL RULES:
1. Base everything ONLY on what is ACTUALLY PRESENT in the text
2. DO NOT invent, assume or fabricate any information
3. Judge only what the paper itself says; never what you know of the authors or the journal
4. Return ONLY valid JSON, no explanation"##;

/// The question, with the reply shape; `{statements}` is filled with each
/// asked statement's definition, and the paper follows it. Byte-identical to
/// Python's.
pub const TRANSPARENCY_TASK_PROMPT: &str = r##"Assess how fully the research paper below reports the transparency statements listed here. Extract ONLY information that is ACTUALLY PRESENT in the text. The statements may sit anywhere: end-matter, author notes, footnotes, acknowledgements, the methods or the abstract.

For each statement give:
- statement: its name, exactly as listed
- judgement: "reported", "partly_reported" or "not_reported" as defined for it below (only "registration" may also be "not_applicable")
- explanation: one or two sentences saying why
- quotes: 1-3 passages copied VERBATIM from the paper that support your judgement. Copy them character for character; do not paraphrase, shorten with ellipses, or join sentences. A statement judged "not_reported" needs no quote.
- data_level: for data_availability only, how open the data are as the paper says: "open" (a public repository or openly downloadable), "on_request" (from the authors on request), "restricted" (access under conditions such as ethics or a data-use agreement) or "not_available" (the paper says they are not available). Null when the paper does not say, and for every other statement.

The statements:

{statements}

Beside the statements, list the facts that belong to the statements asked:
- funders (funding): each funder the paper names, with the passages that name it
- conflicts (conflicts_of_interest): each conflict the paper declares, with the author it concerns (null if the paper does not say whose) and the passages that declare it. Do not list "none declared"; that is a judgement.
- registry_ids (registration): each registry identifier the paper gives for this study, exactly as printed, with the passages that give it. Do not list identifiers of other studies.
Leave a list empty when the paper gives none, or when its statement is not asked.

Give exactly one entry in "statements" for each statement listed above, each once and no others, and facts only for the listed statements. Respond with JSON in exactly this shape, where the words in angle brackets stand for values you choose:

{
    "statements": [
        {
            "statement": "<one of the listed statements>",
            "judgement": "<one of the four judgements>",
            "explanation": "<one or two sentences>",
            "quotes": ["<a passage copied verbatim from the paper>"],
            "data_level": null
        }
    ],
    "funders": [
        {
            "name": "National Heart Foundation",
            "quotes": ["This study was funded by the National Heart Foundation."]
        }
    ],
    "conflicts": [
        {
            "author": "A. Smith",
            "declared": "consulting fees from Acme Pharma",
            "quotes": ["A. Smith reports consulting fees from Acme Pharma."]
        }
    ],
    "registry_ids": [
        {
            "id": "NCT01234567",
            "quotes": ["The trial was registered at ClinicalTrials.gov (NCT01234567)."]
        }
    ]
}"##;

/// What each judgement means for each statement (design section 4.2), as the
/// prompt states it, in the order of [`Statement::ALL`]. Byte-identical to
/// Python's `STATEMENT_DEFINITIONS`.
pub const STATEMENT_DEFINITIONS: [(Statement, &str); 5] = [
    (
        Statement::Funding,
        r##"funding: who paid for the study.
  - reported: the paper names its funders, or says explicitly that there was no funding
  - partly_reported: a vague mention only (for example "supported by industry")
  - not_reported: nothing about funding"##,
    ),
    (
        Statement::ConflictsOfInterest,
        r##"conflicts_of_interest: the authors' declared conflicts or competing interests.
  - reported: a statement for each author, or an explicit "none"
  - partly_reported: a generic or incomplete statement
  - not_reported: no declaration"##,
    ),
    (
        Statement::DataAvailability,
        r##"data_availability: whether and how the data can be had.
  - reported: the paper says whether the data can be had and how, at any level of openness (open, on request, restricted or not available)
  - partly_reported: the paper says data exist or are available, but gives no route to them
  - not_reported: nothing about the data"##,
    ),
    (
        Statement::AuthorContributions,
        r##"author_contributions: what each author did.
  - reported: each author's role is given (CRediT or similar)
  - partly_reported: roles for some authors only
  - not_reported: no roles given"##,
    ),
    (
        Statement::Registration,
        r##"registration: whether the study was registered. This applies to trials (a trial registry such as ClinicalTrials.gov, ISRCTN, the EU CTR or ANZCTR) and to systematic reviews (a protocol registry such as PROSPERO, OSF or INPLASY; PRISMA 2020 item 24a). For any other design (observational, case report, laboratory) it is "not_applicable": quote the sentence that shows the design. A registration the paper does report counts as reported whatever the design.
  - reported: a registry and an ID
  - partly_reported: a registry, or "registered", without an ID
  - not_reported: a trial or systematic review with no registration given
  - not_applicable: any other design, with the quote that shows it"##,
    ),
];

/// What the condensation keeps when all five statements are asked.
pub const TRANSPARENCY_CONDENSE_QUERY: &str = r##"Every sentence that bears on the paper's transparency statements, kept verbatim, wherever it sits (end-matter, author notes, footnotes, acknowledgements, methods, abstract): who funded the study; the authors' conflicts or competing interests; whether and how the data can be had; what each author contributed; and the study's design with any registration, registry name or registry ID."##;

/// The explanation of a statement a re-check found nothing on (#909): the
/// paper, condensed for that statement alone, kept no passage. Python's
/// `EMPTY_DIGEST_EXPLANATION`.
pub const EMPTY_DIGEST_EXPLANATION: &str =
    "The paper, condensed for this statement alone, held no passage about it.";

/// The reply that reads every `asked` statement as `not_reported`, no quote
/// (#909): what a re-check answers when the condensation kept nothing, read
/// through [`read_transparency_reply`] like a model's reply. Python's
/// `_nothing_found_reply`.
fn nothing_found_reply(asked: &[Statement]) -> Value {
    let statements: Vec<Value> = asked
        .iter()
        .map(|s| {
            json!({
                "statement": s.as_str(),
                "judgement": "not_reported",
                "explanation": EMPTY_DIGEST_EXPLANATION,
                "quotes": [],
                "data_level": null,
            })
        })
        .collect();
    json!({"statements": statements, "funders": [], "conflicts": [], "registry_ids": []})
}

/// What a condensation's note calls the call it is for, for `statement` alone.
fn recheck_stage(statement: Statement) -> String {
    format!("the transparency re-check of {}", statement.as_str())
}

/// The definition of `statement` in [`STATEMENT_DEFINITIONS`].
fn definition(statement: Statement) -> &'static str {
    STATEMENT_DEFINITIONS
        .iter()
        .find(|(s, _)| *s == statement)
        .map_or("", |(_, text)| text)
}

/// The question for the `asked` statements, with their definitions put in.
fn question(asked: &[Statement]) -> String {
    let definitions = asked
        .iter()
        .map(|s| definition(*s))
        .collect::<Vec<_>>()
        .join("\n\n");
    TRANSPARENCY_TASK_PROMPT.replace(STATEMENTS_PLACEHOLDER, &definitions)
}

/// The characters of the longest prompt a step asking `asked` sends, without
/// the paper and its title: the system prompt plus the longer of the question
/// (as sent, with an empty title and paper) and the condensation prompts for
/// the longest of the queries the step may use, each as a retry after an
/// unparseable reply sends it. A caller subtracts it from the window when
/// sizing the paper's budget. Python's `transparency_prompt_chars`.
#[must_use]
pub fn transparency_prompt_chars(asked: &[Statement]) -> usize {
    let question = format!("{}\n\nPaper Title: \n\nPaper Text:\n", question(asked));
    let longest = std::iter::once(TRANSPARENCY_CONDENSE_QUERY)
        .chain(asked.iter().map(|s| s.condense_query()))
        .max_by_key(|q| q.chars().count())
        .unwrap_or(TRANSPARENCY_CONDENSE_QUERY);
    step_prompt_chars(&[(TRANSPARENCY_SYSTEM_PROMPT, question)], longest)
}

/// Asks a model what a paper says about its transparency statements.
///
/// Text over `condense_config.max_context_chars` is condensed once by the
/// configured [`QueryCondenser`] (see [`LlmQueryCondenser`]); with none
/// configured it is refused as [`ProposalError::CondensationFailed`], never
/// sent whole or cut. A stop is read before each request and the condensation.
pub struct TransparencyAgent<'a> {
    chat: &'a mut dyn JsonChat,
    condenser: Option<&'a mut dyn QueryCondenser>,
    temperature: f64,
    max_tokens: i64,
    max_retries: usize,
    condense_config: ProcessingConfig,
    stop: Option<&'a AtomicBool>,
}

impl<'a> TransparencyAgent<'a> {
    /// An agent asking through `chat`, with the full-text agents' defaults
    /// (`max_tokens` [`DEFAULT_MAX_TOKENS`], 16384).
    #[must_use]
    pub fn new(chat: &'a mut dyn JsonChat) -> Self {
        TransparencyAgent {
            chat,
            condenser: None,
            temperature: DEFAULT_TEMPERATURE,
            max_tokens: DEFAULT_MAX_TOKENS,
            max_retries: DEFAULT_MAX_RETRIES,
            condense_config: ProcessingConfig::default()
                .with_max_context_chars(DEFAULT_CONDENSE_THRESHOLD_CHARS),
            stop: None,
        }
    }

    /// End a call before its next request once `stop` is set.
    #[must_use]
    pub fn with_stop(mut self, stop: &'a AtomicBool) -> Self {
        self.stop = Some(stop);
        self
    }

    /// Condense an oversized paper through `condenser`.
    #[must_use]
    pub fn with_condenser(mut self, condenser: &'a mut dyn QueryCondenser) -> Self {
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

    /// Ask all five statements over the paper, condensing it once if it does
    /// not fit.
    ///
    /// Citation offsets are code points into `text` exactly as passed.
    /// `condensed_from_chars` is the stripped text's length in code points
    /// when the model saw a digest, else `None`.
    ///
    /// # Errors
    ///
    /// [`ProposalError`] naming why no reading could be made.
    pub fn assess(
        &mut self,
        title: &str,
        text: &str,
        min_similarity: f64,
    ) -> Result<TransparencyReply, ProposalError> {
        self.ask(
            title,
            text,
            &Statement::ALL,
            TRANSPARENCY_CONDENSE_QUERY,
            min_similarity,
            "the transparency assessment",
            false,
        )
    }

    /// Ask one `statement` over the paper, condensed for it alone if it does
    /// not fit. A text that fits the window is asked whole, without
    /// condensing. The arguments, result and errors are those of
    /// [`TransparencyAgent::assess`], but for one case (#909): when the
    /// condensation reads every batch and keeps nothing, the paper holds
    /// nothing on `statement`, and the reply reads it `not_reported` (no
    /// quote, [`EMPTY_DIGEST_EXPLANATION`]), with no request to the model.
    /// `assess` refuses that digest as `CondensationFailed`, as a run that
    /// lost a batch is here too.
    ///
    /// # Errors
    ///
    /// [`ProposalError`] naming why no reading could be made.
    pub fn recheck(
        &mut self,
        title: &str,
        text: &str,
        statement: Statement,
        min_similarity: f64,
    ) -> Result<TransparencyReply, ProposalError> {
        self.ask(
            title,
            text,
            &[statement],
            statement.condense_query(),
            min_similarity,
            &recheck_stage(statement),
            true,
        )
    }

    /// The flow both questions share: check, condense once if over budget,
    /// ask, read. With `empty_ok`, a digest the condensation left empty, every
    /// batch read, answers each statement asked `not_reported` without a
    /// request (#909): a prompt over an empty paper would be judged as no
    /// paper.
    #[allow(clippy::too_many_arguments)]
    fn ask(
        &mut self,
        title: &str,
        text: &str,
        asked: &[Statement],
        query: &str,
        min_similarity: f64,
        stage: &str,
        empty_ok: bool,
    ) -> Result<TransparencyReply, ProposalError> {
        check_similarity(min_similarity).map_err(|_| ProposalError::InvalidSimilarity)?;
        let title = python_strip(title);
        let stripped = python_strip(text);
        if stripped.is_empty() {
            return Err(ProposalError::EmptyInput);
        }
        check_stop(self.stop)?;

        let stripped_chars = stripped.chars().count();
        let condensed = stripped_chars > self.condense_config.max_context_chars;
        let digest;
        let sent = if condensed {
            digest = condense_once_or_empty(
                match self.condenser.as_mut() {
                    Some(condenser) => Some(&mut **condenser),
                    None => None,
                },
                query,
                title,
                stripped,
                &self.condense_config,
                stage,
                self.stop,
                empty_ok,
            )?;
            if digest.is_empty() {
                log::info!(
                    target: "bmlib.quality.transparency_agent",
                    "{stage} of {}: the condensed paper holds nothing on it, read as not_reported",
                    crate::pyvalue::repr_str(&title.chars().take(LABEL_CHARS).collect::<String>())
                );
                let mut reply = read_transparency_reply(
                    &nothing_found_reply(asked),
                    asked,
                    text,
                    min_similarity,
                )
                .map_err(ProposalError::Unreadable)?;
                reply.condensed_from_chars = Some(stripped_chars);
                return Ok(reply);
            }
            digest.as_str()
        } else {
            stripped
        };

        let prompt = format!(
            "{}\n\nPaper Title: {title}\n\nPaper Text:\n{sent}",
            question(asked)
        );
        let label = format!(
            "{stage} of {}",
            crate::pyvalue::repr_str(&title.chars().take(LABEL_CHARS).collect::<String>())
        );
        let sampling = Sampling {
            temperature: self.temperature,
            max_tokens: self.max_tokens,
            max_retries: self.max_retries,
        };
        let mut reply = ask_until_readable(
            &mut *self.chat,
            TRANSPARENCY_SYSTEM_PROMPT,
            &prompt,
            sampling,
            self.stop,
            &label,
            |data| read_transparency_reply(data, asked, text, min_similarity),
        )?;
        reply.condensed_from_chars = condensed.then_some(stripped_chars);
        Ok(reply)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::agents::JSON_CORRECTION_NOTE;
    use crate::agents::{ChatJsonError, ChatJsonOutcome};
    use crate::context_processor::{ProcessingResult, ProcessingStatus};
    use crate::llm::LLMMessage;
    use crate::quality::pico_agent::{
        PICO_CONDENSE_CONSOLIDATION_PROMPT, PICO_CONDENSE_EXTRACTION_PROMPT,
    };
    use serde_json::{json, Value};

    const FUNDING: &str = "This study was funded by the National Heart Foundation.";
    const REGISTRATION: &str = "The trial was registered as NCT01234567 before enrolment.";
    const SIM: f64 = 0.9;
    const FIXTURE: &str = include_str!("../../../../tests/fixtures/transparency_replies.json");

    fn text() -> String {
        format!("{FUNDING} {REGISTRATION}")
    }

    fn filler() -> String {
        "Filler sentence about nothing. ".repeat(20)
    }

    fn entry(statement: Statement, judgement: &str, quotes: Vec<&str>) -> Value {
        json!({
            "statement": statement.as_str(),
            "judgement": judgement,
            "explanation": "why",
            "quotes": quotes,
            "data_level": null,
        })
    }

    fn whole_reply() -> Value {
        let entries: Vec<Value> = Statement::ALL
            .iter()
            .map(|s| match s {
                Statement::Funding => entry(*s, "reported", vec![FUNDING]),
                _ => entry(*s, "not_reported", vec![]),
            })
            .collect();
        json!({"statements": entries, "funders": [], "conflicts": [], "registry_ids": []})
    }

    fn one_reply(statement: Statement) -> Value {
        json!({
            "statements": [entry(statement, "reported", vec![REGISTRATION])],
            "funders": [], "conflicts": [], "registry_ids": [],
        })
    }

    /// Answers each request with the next canned reply, repeating the last.
    struct Canned {
        replies: Vec<Result<Value, ChatJsonError>>,
        sent: Vec<String>,
        system: Vec<String>,
    }

    impl Canned {
        fn of(value: Value) -> Self {
            Canned {
                replies: vec![Ok(value)],
                sent: Vec::new(),
                system: Vec::new(),
            }
        }
    }

    impl JsonChat for Canned {
        fn chat_json(
            &mut self,
            messages: &[LLMMessage],
            _temperature: f64,
            _max_tokens: i64,
            _max_retries: usize,
            _require_dict: bool,
        ) -> Result<ChatJsonOutcome, ChatJsonError> {
            self.system.push(messages[0].content.clone());
            self.sent.push(messages[messages.len() - 1].content.clone());
            let index = (self.sent.len() - 1).min(self.replies.len() - 1);
            self.replies[index].clone().map(|value| ChatJsonOutcome {
                value,
                attempts: 1,
                repaired: false,
            })
        }
    }

    /// A condenser returning a fixed digest and recording its query and text.
    struct Scripted {
        digest: String,
        status: ProcessingStatus,
        calls: Vec<(String, String)>,
    }

    impl Scripted {
        fn new(digest: &str) -> Self {
            Scripted {
                digest: digest.to_string(),
                status: ProcessingStatus::Completed,
                calls: Vec::new(),
            }
        }
    }

    impl QueryCondenser for Scripted {
        fn condense(
            &mut self,
            query: &str,
            text: &str,
            _label: &str,
            _config: &ProcessingConfig,
        ) -> ProcessingResult {
            self.calls.push((query.to_string(), text.to_string()));
            let mut result = ProcessingResult::failed("unused");
            result.status = self.status;
            result.final_result.content = self.digest.clone();
            result
        }
    }

    fn small_budget(chars: usize) -> ProcessingConfig {
        ProcessingConfig::default().with_max_context_chars(chars)
    }

    #[test]
    fn assess_whole_paper() {
        let mut chat = Canned::of(whole_reply());
        let reply = TransparencyAgent::new(&mut chat)
            .assess("A trial", &text(), SIM)
            .expect("read");
        let asked: Vec<Statement> = reply.statements.iter().map(|s| s.statement).collect();
        assert_eq!(asked, Statement::ALL.to_vec());
        assert_eq!(reply.condensed_from_chars, None);
        assert_eq!(chat.system[0], TRANSPARENCY_SYSTEM_PROMPT);
        assert!(chat.sent[0].contains(&text()) && chat.sent[0].contains("Paper Title: A trial"));
        assert!(Statement::ALL
            .iter()
            .all(|s| chat.sent[0].contains(definition(*s))));
        assert!(!chat.sent[0].contains("{statements}"));
        assert_eq!(reply.statements[0].quoted.citations[0].text, FUNDING);
    }

    #[test]
    fn assess_condenses_once() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = Scripted::new("A digest that does not contain the quote.");
        let mut chat = Canned::of(whole_reply());
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .assess("A trial", &text, SIM)
            .expect("read");
        assert_eq!(
            condenser.calls,
            vec![(
                TRANSPARENCY_CONDENSE_QUERY.to_string(),
                text.trim().to_string()
            )]
        );
        assert_eq!(
            reply.condensed_from_chars,
            Some(text.trim().chars().count())
        );
        assert_eq!(chat.sent.len(), 1);
        assert!(chat.sent[0].contains("A digest that does not"));
    }

    #[test]
    fn recheck_condenses_with_statement_query() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = Scripted::new("A digest.");
        let mut chat = Canned::of(one_reply(Statement::Registration));
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .recheck("A trial", &text, Statement::Registration, SIM)
            .expect("read");
        assert_eq!(
            condenser.calls,
            vec![(
                Statement::Registration.condense_query().to_string(),
                text.trim().to_string()
            )]
        );
        assert_eq!(
            reply.condensed_from_chars,
            Some(text.trim().chars().count())
        );
    }

    #[test]
    fn recheck_over_a_fitting_text_asks_the_whole_text() {
        let mut condenser = Scripted::new("unused");
        let mut chat = Canned::of(one_reply(Statement::Registration));
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .recheck("A trial", &text(), Statement::Registration, SIM)
            .expect("read");
        assert!(condenser.calls.is_empty());
        assert_eq!(reply.condensed_from_chars, None);
        assert!(chat.sent[0].contains(&text()));
    }

    #[test]
    fn recheck_asks_one_statement() {
        let mut chat = Canned::of(whole_reply());
        let result = TransparencyAgent::new(&mut chat).recheck(
            "A trial",
            &text(),
            Statement::Registration,
            SIM,
        );
        assert!(chat.sent[0].contains(definition(Statement::Registration)));
        for s in &Statement::ALL[..4] {
            assert!(!chat.sent[0].contains(definition(*s)));
        }
        // A five-statement reply is unreadable: it names statements not asked.
        assert!(
            matches!(&result, Err(ProposalError::Unreadable(m)) if m.contains("was not asked"))
        );
    }

    #[test]
    fn quotes_located_in_whole_text() {
        let text = format!("{}{} {}", "Preamble. ".repeat(30), self::text(), filler());
        let mut condenser = Scripted::new("A digest.");
        let mut chat = Canned::of(whole_reply());
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .assess("A trial", &text, SIM)
            .expect("read");
        let citation = &reply.statements[0].quoted.citations[0];
        let found: String = text
            .chars()
            .skip(citation.start)
            .take(citation.end - citation.start)
            .collect();
        assert_eq!(found, FUNDING);
        assert!(citation.start > 0);
    }

    #[test]
    fn never_cut() {
        let text = format!("{} {}", text(), "x".repeat(200_000));
        let mut condenser = Scripted::new("A digest.");
        let mut chat = Canned::of(whole_reply());
        TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(500))
            .assess("A trial", &text, SIM)
            .expect("read");
        assert_eq!(condenser.calls[0].1, text.trim());
        let prefix: String = text.trim().chars().take(500).collect();
        assert!(chat.sent.iter().all(|m| !m.contains(&prefix)));
    }

    #[test]
    fn stopped_before_call_sends_nothing() {
        let stop = AtomicBool::new(true);
        let mut chat = Canned::of(whole_reply());
        let result =
            TransparencyAgent::new(&mut chat)
                .with_stop(&stop)
                .assess("A trial", &text(), SIM);
        assert_eq!(result, Err(ProposalError::Stopped));
        let result = TransparencyAgent::new(&mut chat).with_stop(&stop).recheck(
            "A trial",
            &text(),
            Statement::Funding,
            SIM,
        );
        assert_eq!(result, Err(ProposalError::Stopped));
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn empty_input() {
        let mut chat = Canned::of(whole_reply());
        assert_eq!(
            TransparencyAgent::new(&mut chat).assess("A trial", "  ", SIM),
            Err(ProposalError::EmptyInput)
        );
        assert_eq!(
            TransparencyAgent::new(&mut chat).recheck("A trial", "", Statement::Funding, SIM),
            Err(ProposalError::EmptyInput)
        );
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn invalid_similarity() {
        let mut chat = Canned::of(whole_reply());
        for bad in [0.0, 1.5, f64::NAN] {
            assert_eq!(
                TransparencyAgent::new(&mut chat).assess("A trial", &text(), bad),
                Err(ProposalError::InvalidSimilarity)
            );
        }
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn partial_digest_is_refused() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = Scripted::new(&"d".repeat(300));
        condenser.status = ProcessingStatus::Partial;
        let mut chat = Canned::of(whole_reply());
        let result = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .assess("A trial", &text, SIM);
        assert!(
            matches!(&result, Err(ProposalError::CondensationFailed(m)) if m.contains("partial"))
        );
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn oversized_paper_without_a_condenser_fails_visibly() {
        let mut chat = Canned::of(whole_reply());
        let result = TransparencyAgent::new(&mut chat)
            .with_condense_config(small_budget(20))
            .assess("A trial", &text(), SIM);
        assert!(matches!(result, Err(ProposalError::CondensationFailed(_))));
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn an_unreadable_reply_is_asked_twice_then_refused() {
        let mut chat = Canned::of(json!({"statements": "none"}));
        let result = TransparencyAgent::new(&mut chat).assess("A trial", &text(), SIM);
        assert!(matches!(result, Err(ProposalError::Unreadable(_))));
        assert_eq!(chat.sent.len(), 2);
    }

    #[test]
    fn a_failed_request_is_reported() {
        let down = ChatJsonError::Transport {
            message: "down".into(),
            attempts: 1,
            retryable: true,
            status: None,
        };
        let mut chat = Canned::of(whole_reply());
        chat.replies = vec![Err(down)];
        assert!(matches!(
            TransparencyAgent::new(&mut chat).assess("A trial", &text(), SIM),
            Err(ProposalError::RequestFailed {
                retryable: true,
                status: None,
                ..
            })
        ));
    }

    #[test]
    fn the_prompts_ask_for_no_number() {
        let task = TRANSPARENCY_TASK_PROMPT.to_lowercase();
        for word in ["score", "confidence", "quality"] {
            assert!(!task.contains(word), "{word}");
        }
        assert_eq!(TRANSPARENCY_PROMPT_VERSION, 1);
    }

    #[test]
    fn every_statement_has_a_definition_and_a_distinct_condense_query() {
        for (statement, text) in STATEMENT_DEFINITIONS {
            assert!(text.contains(statement.as_str()));
            assert!(!statement.condense_query().is_empty());
        }
        let order: Vec<Statement> = STATEMENT_DEFINITIONS.iter().map(|(s, _)| *s).collect();
        assert_eq!(order, Statement::ALL.to_vec());
        let registration = definition(Statement::Registration);
        assert!(registration.contains("PROSPERO") && registration.contains("not_applicable"));
        assert!(registration.contains("whatever the design"));
        let queries: std::collections::HashSet<&str> =
            Statement::ALL.iter().map(|s| s.condense_query()).collect();
        assert_eq!(queries.len(), Statement::ALL.len());
    }

    #[test]
    fn prompts_match_fixture() {
        let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
        let prompts = &fixture["prompts"];
        assert_eq!(
            u64::from(TRANSPARENCY_PROMPT_VERSION),
            prompts["prompt_version"]
        );
        assert_eq!(TRANSPARENCY_SYSTEM_PROMPT, prompts["system_prompt"]);
        assert_eq!(TRANSPARENCY_TASK_PROMPT, prompts["task_prompt"]);
        assert_eq!(TRANSPARENCY_CONDENSE_QUERY, prompts["condense_query"]);
        for statement in Statement::ALL {
            let key = statement.as_str();
            assert_eq!(definition(statement), prompts["definitions"][key], "{key}");
            assert_eq!(
                statement.condense_query(),
                prompts["condense_queries"][key],
                "{key}"
            );
        }
        assert_eq!(prompts["definitions"].as_object().expect("map").len(), 5);
        assert_eq!(
            prompts["condense_queries"].as_object().expect("map").len(),
            5
        );
        assert_eq!(
            EMPTY_DIGEST_EXPLANATION,
            prompts["empty_digest_explanation"]
        );
    }

    /// A [`Scripted`] condenser whose digest is `digest`, ending `status`.
    fn ending(digest: &str, status: ProcessingStatus) -> Scripted {
        let mut condenser = Scripted::new(digest);
        condenser.status = status;
        condenser
    }

    /// #909: every batch read and nothing kept means the paper holds nothing
    /// on the statement; the reply is the fixture's `nothing_found` reading.
    #[test]
    fn a_recheck_whose_digest_is_empty_reads_not_reported() {
        let text = format!("{} {}", text(), filler());
        let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
        let case = fixture["cases"]
            .as_array()
            .expect("cases")
            .iter()
            .find(|c| c["name"] == "nothing_found")
            .expect("the nothing_found case");
        let mut expected = case["expected"].clone();
        expected["condensed_from_chars"] = json!(text.trim().chars().count());
        let mut condenser = ending(" \n ", ProcessingStatus::Completed);
        let mut chat = Canned::of(whole_reply());
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .recheck("A trial", &text, Statement::DataAvailability, SIM)
            .expect("read");
        assert_eq!(reply.to_json(), expected);
        assert!(chat.sent.is_empty());
    }

    /// A run stopped at the recursion ceiling read every batch (#906).
    #[test]
    fn a_recheck_reads_an_empty_digest_of_a_truncated_run() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = ending("", ProcessingStatus::Truncated);
        let mut chat = Canned::of(whole_reply());
        let reply = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .recheck("A trial", &text, Statement::Funding, SIM)
            .expect("read");
        assert_eq!(reply.statements[0].judgement.as_str(), "not_reported");
    }

    /// #906 holds: an empty digest of a run that lost a batch proves nothing.
    #[test]
    fn an_empty_digest_that_lost_a_batch_is_still_refused() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = ending("", ProcessingStatus::Partial);
        let mut chat = Canned::of(whole_reply());
        let error = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .recheck("A trial", &text, Statement::Funding, SIM)
            .expect_err("refused");
        assert!(
            matches!(&error, ProposalError::CondensationFailed(m) if m.contains("empty digest")),
            "{error:?}"
        );
        assert!(chat.sent.is_empty());
    }

    #[test]
    fn assess_still_refuses_an_empty_digest() {
        let text = format!("{} {}", text(), filler());
        let mut condenser = ending("", ProcessingStatus::Completed);
        let mut chat = Canned::of(whole_reply());
        let error = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .assess("A trial", &text, SIM)
            .expect_err("refused");
        assert!(
            matches!(&error, ProposalError::CondensationFailed(m)
                if m.contains("the map-reduce produced an empty digest")),
            "{error:?}"
        );
    }

    /// A condenser that sets the stop while it runs, then keeps nothing.
    struct StopsWhileCondensing<'s>(&'s AtomicBool);

    impl QueryCondenser for StopsWhileCondensing<'_> {
        fn condense(
            &mut self,
            _query: &str,
            _text: &str,
            _label: &str,
            _config: &ProcessingConfig,
        ) -> ProcessingResult {
            self.0.store(true, std::sync::atomic::Ordering::SeqCst);
            let mut result = ProcessingResult::failed("unused");
            result.status = ProcessingStatus::Completed;
            result
        }
    }

    #[test]
    fn a_stop_during_an_empty_recheck_wins() {
        let text = format!("{} {}", text(), filler());
        let stop = AtomicBool::new(false);
        let mut condenser = StopsWhileCondensing(&stop);
        let mut chat = Canned::of(whole_reply());
        let error = TransparencyAgent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(small_budget(200))
            .with_stop(&stop)
            .recheck("A trial", &text, Statement::Funding, SIM)
            .expect_err("stopped");
        assert!(matches!(error, ProposalError::Stopped), "{error:?}");
    }

    #[test]
    fn transparency_prompt_chars_counts_the_longest_sent_prompt() {
        for asked in [Statement::ALL.to_vec(), vec![Statement::Registration]] {
            let question = format!("{}\n\nPaper Title: \n\nPaper Text:\n", question(&asked));
            let correction = "\n\n".len() + JSON_CORRECTION_NOTE.chars().count();
            let sent =
                TRANSPARENCY_SYSTEM_PROMPT.chars().count() + question.chars().count() + correction;
            assert_eq!(transparency_prompt_chars(&asked), sent);
            let queries = std::iter::once(TRANSPARENCY_CONDENSE_QUERY)
                .chain(asked.iter().map(|s| s.condense_query()));
            for query in queries {
                let condensing = [
                    PICO_CONDENSE_EXTRACTION_PROMPT,
                    PICO_CONDENSE_CONSOLIDATION_PROMPT,
                ]
                .iter()
                .map(|t| {
                    t.replace("{query}", query)
                        .replace("{content}", "")
                        .chars()
                        .count()
                })
                .max()
                .expect("two prompts");
                assert!(question.chars().count() >= condensing);
            }
        }
    }
}
