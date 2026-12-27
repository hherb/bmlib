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

//! What the agents that ask one question over a paper's full text share.
//!
//! The design proposal, the primary-outcome extraction and the RoB 2 agent
//! each need the same plumbing: refuse a bad window up front, condense a paper
//! that does not fit once for a query of their own, ask until the reply reads,
//! and send nothing once the caller's stop is set. It lives here once, as
//! plain functions over the agent's pieces; each agent maps [`Failure`] onto
//! its own error type. Python's `quality/_full_text_agent.py`.
//! [`PicoAgent`](crate::quality::pico_agent::PicoAgent) predates this and keeps
//! its own copy of the same rules.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use serde_json::Value;

use crate::agents::{ChatJsonError, JSON_CORRECTION_NOTE};
use crate::context_processor::llm_processor::{ContextModel, PromptTemplates};
use crate::context_processor::{
    ProcessingConfig, ProcessingResult, ProcessingStatus, ProgressCallback, ProgressInfo,
};
use crate::llm::LLMMessage;
use crate::quality::agent_chat::{refused_by_stop, JsonChat};
use crate::quality::cochrane_assessor::{
    condense_checked, CondenseRefusal, Condenser, LlmCondenser,
};
use crate::quality::pico_agent::{
    unread_message, PICO_CONDENSE_CONSOLIDATION_PROMPT, PICO_CONDENSE_EXTRACTION_PROMPT,
    READ_ATTEMPTS,
};

/// How much of the title names the paper in a log line or a condensation label.
pub const LABEL_CHARS: usize = 60;

/// The `log` target: Python's logger name for this module.
pub(crate) const LOG_TARGET: &str = "bmlib.quality._full_text_agent";

/// The reply's output ceiling for every full-text agent (design, outcome, RoB 2
/// and the unattended pipeline). Python's `_full_text_agent.DEFAULT_MAX_TOKENS`.
///
/// A reasoning model's thinking counts against `max_tokens`: one RoB 2 domain
/// took 8,651 output tokens, mostly thinking, so 4096 or even 8192 cut replies
/// short. It is a ceiling, not a cost: a model stops when its reply is done. A
/// caller whose model allows less clips it to `LlmClient::model_limits`, where
/// the provider states a limit (OpenAI and Mistral state none).
/// [`PicoAgent`](crate::quality::pico_agent::PicoAgent) keeps the Cochrane
/// assessor's 4096.
pub const DEFAULT_MAX_TOKENS: i64 = 16384;

/// Condenses an oversized text for one stated need.
///
/// [`Condenser`] with the query a parameter, so one condenser serves agents
/// that gather different evidence. The *rules* applied to its result are
/// `condense_checked`'s, as for every condenser.
pub trait QueryCondenser {
    /// Condense `text` (the paper named by `label`) for `query`, to the budget
    /// in `config`.
    fn condense(
        &mut self,
        query: &str,
        text: &str,
        label: &str,
        config: &ProcessingConfig,
    ) -> ProcessingResult;

    /// Whether the caller has asked the run to end, as
    /// [`Condenser::stop_requested`]. Read after each condensation, failed or
    /// finished, and by RoB 2 before each domain: while it is true the agent
    /// ends in its stop, even when it holds none itself (#963). The default
    /// never stops.
    fn stop_requested(&self) -> bool {
        false
    }
}

/// The characters of the longest prompt one step sends, without the paper.
///
/// Each of `asks` is a system prompt and the question as sent with an empty
/// title and paper. The step's longest request is its system prompt plus the
/// longer of its question and the two condensation prompts for `query` (with
/// empty content), as a retry after an unparseable reply sends it: with
/// [`JSON_CORRECTION_NOTE`] after a blank line. A condensation request sends no
/// system prompt, so for it this is an upper bound. Python's
/// `step_prompt_chars`.
pub(crate) fn step_prompt_chars(asks: &[(&str, String)], query: &str) -> usize {
    let condensing = [
        PICO_CONDENSE_EXTRACTION_PROMPT,
        PICO_CONDENSE_CONSOLIDATION_PROMPT,
    ]
    .iter()
    .map(|template| {
        template
            .replace("{query}", query)
            .replace("{content}", "")
            .chars()
            .count()
    })
    .max()
    .unwrap_or(0);
    let longest = asks
        .iter()
        .map(|(system, question)| system.chars().count() + question.chars().count().max(condensing))
        .max()
        .unwrap_or(0);
    longest + "\n\n".len() + JSON_CORRECTION_NOTE.chars().count()
}

/// The production [`QueryCondenser`]: [`LlmCondenser`] over the PICO
/// verbatim-passage prompts, built afresh for each call's query.
pub struct LlmQueryCondenser<'a> {
    model: &'a dyn ContextModel,
    temperature: f64,
    max_tokens: i64,
    /// Shared, as each condensation builds a condenser of its own.
    progress: Option<Arc<ProgressCallback>>,
}

impl<'a> LlmQueryCondenser<'a> {
    /// Condense through `model`, sampling as the agent this serves would.
    #[must_use]
    pub fn new(model: &'a dyn ContextModel, temperature: f64, max_tokens: i64) -> Self {
        LlmQueryCondenser {
            model,
            temperature,
            max_tokens,
            progress: None,
        }
    }

    /// Hand every [`ProgressInfo`] a condensation reports to `callback`; as
    /// `PrismaCondenser::with_progress`. Python's `LlmQueryCondenser(progress=)`.
    #[must_use]
    pub fn with_progress(
        mut self,
        callback: impl Fn(&ProgressInfo) + Send + Sync + 'static,
    ) -> Self {
        self.progress = Some(Arc::new(Box::new(callback)));
        self
    }
}

impl QueryCondenser for LlmQueryCondenser<'_> {
    fn condense(
        &mut self,
        query: &str,
        text: &str,
        label: &str,
        config: &ProcessingConfig,
    ) -> ProcessingResult {
        let templates = PromptTemplates {
            extraction_prompt: PICO_CONDENSE_EXTRACTION_PROMPT.to_string(),
            consolidation_prompt: PICO_CONDENSE_CONSOLIDATION_PROMPT.to_string(),
        };
        let condenser = match LlmCondenser::with_prompts(
            self.model,
            templates,
            query,
            self.temperature,
            self.max_tokens,
        ) {
            Ok(condenser) => condenser,
            Err(error) => return ProcessingResult::failed(error),
        };
        let mut condenser = match &self.progress {
            Some(progress) => {
                let progress = Arc::clone(progress);
                condenser.with_progress(move |info| progress(info))
            }
            None => condenser,
        };
        condenser.condense(text, label, config)
    }

    fn stop_requested(&self) -> bool {
        self.model.stop_requested()
    }
}

/// A [`QueryCondenser`] pinned to one query, as the plain [`Condenser`]
/// `condense_checked` takes.
pub(crate) struct Bound<'c> {
    pub(crate) inner: &'c mut dyn QueryCondenser,
    pub(crate) query: &'c str,
}

impl Condenser for Bound<'_> {
    fn condense(&mut self, text: &str, label: &str, config: &ProcessingConfig) -> ProcessingResult {
        self.inner.condense(self.query, text, label, config)
    }

    fn stop_requested(&self) -> bool {
        self.inner.stop_requested()
    }
}

// --- The shared steps ---

/// Why a shared step failed, before an agent names it in its own error type.
#[derive(Debug, Clone, PartialEq)]
pub enum Failure {
    /// The caller's stop was set.
    Stopped,
    /// The paper did not fit and could not be condensed to fit.
    CondensationFailed(String),
    /// The provider failed or refused a request.
    RequestFailed {
        /// What failed, in the transport's or the server's words.
        message: String,
        /// Whether sending the request again may succeed
        /// ([`crate::llm::ChatError::is_retryable`]); a 401 is `false`.
        retryable: bool,
        /// The HTTP status the server answered with (401 or 403 is a refused
        /// key); `None` where no HTTP answer came.
        status: Option<u16>,
    },
    /// Every reply was unusable or cut off, or named something outside the
    /// allowed set.
    Unreadable(String),
}

/// How an agent samples: what `chat_json` is asked for.
#[derive(Debug, Clone, Copy)]
pub struct Sampling {
    /// Sampling temperature.
    pub temperature: f64,
    /// The reply's output ceiling.
    pub max_tokens: i64,
    /// `chat_json`'s attempts per question.
    pub max_retries: usize,
}

/// Whether an optional stop is set.
#[must_use]
pub fn stopped(stop: Option<&AtomicBool>) -> bool {
    stop.is_some_and(|stop| stop.load(Ordering::SeqCst))
}

/// [`Failure::Stopped`] once the stop is set.
///
/// # Errors
///
/// [`Failure::Stopped`].
pub fn check_stop(stop: Option<&AtomicBool>) -> Result<(), Failure> {
    if stopped(stop) {
        Err(Failure::Stopped)
    } else {
        Ok(())
    }
}

/// Refuse a `min_similarity` outside (0, 1]; NaN fails both comparisons.
///
/// # Errors
///
/// A message naming `min_similarity` and the value.
pub fn check_similarity(min_similarity: f64) -> Result<(), String> {
    if min_similarity > 0.0 && min_similarity <= 1.0 {
        Ok(())
    } else {
        Err(format!(
            "min_similarity must be a number in (0, 1], got {min_similarity}"
        ))
    }
}

/// Condense `text` once for `query` and return the digest.
///
/// Refused rather than sent whole or cut: no condenser, a failed run, an empty
/// or oversized digest (`condense_checked`'s rules), a stop set while it ran
/// (its digest may be partial; the agent's stop or the condenser's own,
/// #963), and a digest that lost part of the text (#906): the results of the
/// agents that call this cannot say their digest was incomplete. The run is
/// asked to end at its first failed batch, so a lost batch is a failed
/// request, with `retryable` and `status`. A failed run and an oversized
/// digest are logged at WARNING, as in Python; a stop is not (#930).
///
/// # Errors
///
/// [`Failure::Stopped`], [`Failure::RequestFailed`] when a request failed the
/// map-reduce, or [`Failure::CondensationFailed`].
pub fn condense_once(
    condenser: Option<&mut dyn QueryCondenser>,
    query: &str,
    title: &str,
    text: &str,
    config: &ProcessingConfig,
    stage: &str,
    stop: Option<&AtomicBool>,
) -> Result<String, Failure> {
    condense_once_or_empty(condenser, query, title, text, config, stage, stop, false)
}

/// [`condense_once`], but with `empty_ok` an empty digest of a run that did not
/// end `partial` is returned as `""` instead of refused (#909): the caller
/// asked for one thing, and the paper holds none of it. Python's
/// `_condense_once(empty_ok=)`.
///
/// # Errors
///
/// As [`condense_once`].
#[allow(clippy::too_many_arguments)]
pub(crate) fn condense_once_or_empty(
    condenser: Option<&mut dyn QueryCondenser>,
    query: &str,
    title: &str,
    text: &str,
    config: &ProcessingConfig,
    stage: &str,
    stop: Option<&AtomicBool>,
    empty_ok: bool,
) -> Result<String, Failure> {
    let Some(condenser) = condenser else {
        return Err(Failure::CondensationFailed(
            "no condenser configured".to_string(),
        ));
    };
    let label: String = title.chars().take(LABEL_CHARS).collect();
    let mut bound = Bound {
        inner: condenser,
        query,
    };
    // The run ends at its first failed batch (#906), so a lost batch is
    // reported as its failed request and no digest is made without it.
    let config = &config.clone().with_continue_on_error(false);
    let condensed = condense_checked(&mut bound, text, &label, config, stage);
    check_stop(stop)?;
    // The condenser's own stop, where the agent holds none (#963).
    if bound.stop_requested() {
        return Err(Failure::Stopped);
    }
    let refused = |reason: &str| {
        format!(
            "a {}-character text could not be condensed to fit {} characters: {reason}",
            text.chars().count(),
            config.max_context_chars,
        )
    };
    if let Err(CondenseRefusal {
        empty: Some(status),
        ..
    }) = &condensed
    {
        if empty_ok && *status != ProcessingStatus::Partial {
            return Ok(String::new());
        }
    }
    let (digest, _notes, status) = condensed.map_err(|refusal| {
        refusal.log(&label);
        let message = refused(&refusal.reason);
        match refusal.request {
            Some(request) => Failure::RequestFailed {
                message,
                retryable: request.retryable,
                status: request.status,
            },
            None => Failure::CondensationFailed(message),
        }
    })?;
    if status == ProcessingStatus::Partial {
        // A skipped item, or a condenser that went on past a failed batch.
        return Err(Failure::CondensationFailed(refused(&format!(
            "part of the text was left out of the digest (status: {})",
            status.as_str()
        ))));
    }
    Ok(digest)
}

/// Send the question and read the reply, asking again once if `read` refuses it.
///
/// `read` returns a message for a reply it cannot use. The stop is read before
/// each request, and it or the chat's own (#963) wins over whatever a request
/// failed with. Each refused reply is logged at WARNING under Python's logger
/// name, as Python logs it (#958).
///
/// # Errors
///
/// [`Failure::Stopped`]; [`Failure::RequestFailed`] for a transport failure;
/// [`Failure::Unreadable`] for a cut-off or unparseable reply, or when every
/// reply was refused by `read` (each refusal's message is carried, #958).
pub fn ask_until_readable<T>(
    chat: &mut dyn JsonChat,
    system_prompt: &str,
    prompt: &str,
    sampling: Sampling,
    stop: Option<&AtomicBool>,
    label: &str,
    read: impl Fn(&Value) -> Result<T, String>,
) -> Result<T, Failure> {
    let messages = vec![LLMMessage::system(system_prompt), LLMMessage::user(prompt)];
    let mut problems = Vec::new();
    for attempt in 0..READ_ATTEMPTS {
        check_stop(stop)?;
        let data = match chat.chat_json(
            &messages,
            sampling.temperature,
            sampling.max_tokens,
            sampling.max_retries,
            true,
        ) {
            Ok(outcome) => outcome.value,
            // The chat's own stop too, where the agent holds none (#963).
            Err(error) if stopped(stop) || chat.stop_requested() || refused_by_stop(&error) => {
                return Err(Failure::Stopped)
            }
            Err(
                error @ ChatJsonError::Transport {
                    retryable, status, ..
                },
            ) => {
                return Err(Failure::RequestFailed {
                    message: error.to_string(),
                    retryable,
                    status,
                })
            }
            Err(error) => return Err(Failure::Unreadable(error.to_string())),
        };
        match read(&data) {
            Ok(result) => return Ok(result),
            Err(message) => {
                log::warn!(
                    target: LOG_TARGET,
                    "Unusable reply for {label} (attempt {}/{READ_ATTEMPTS}): {message}",
                    attempt + 1
                );
                problems.push(message);
            }
        }
    }
    Err(Failure::Unreadable(unread_message(label, &problems)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::agents::ChatJsonOutcome;
    use serde_json::json;

    /// Answers each request with the next canned reply, repeating the last.
    struct Canned(Vec<Result<Value, ChatJsonError>>, usize);

    impl JsonChat for Canned {
        fn chat_json(
            &mut self,
            _messages: &[LLMMessage],
            _temperature: f64,
            _max_tokens: i64,
            _max_retries: usize,
            _require_dict: bool,
        ) -> Result<ChatJsonOutcome, ChatJsonError> {
            let index = self.1.min(self.0.len() - 1);
            self.1 += 1;
            self.0[index].clone().map(|value| ChatJsonOutcome {
                value,
                attempts: 1,
                repaired: false,
            })
        }
    }

    const SAMPLING: Sampling = Sampling {
        temperature: 0.1,
        max_tokens: 100,
        max_retries: 1,
    };

    fn ask(chat: &mut Canned, stop: Option<&AtomicBool>) -> Result<i64, Failure> {
        ask_until_readable(chat, "sys", "q", SAMPLING, stop, "label", |v| {
            v["n"]
                .as_i64()
                .ok_or_else(|| "n is not a number".to_string())
        })
    }

    #[test]
    fn a_readable_reply_is_returned_and_an_unreadable_one_is_asked_again() {
        // #958: each refused reply is logged as Python logs it.
        let logged = || -> Vec<(log::Level, String)> {
            crate::log_capture::take(LOG_TARGET)
                .into_iter()
                .map(|r| (r.level, r.message))
                .collect()
        };
        let refusal = |attempt: usize| {
            let message =
                format!("Unusable reply for label (attempt {attempt}/2): n is not a number");
            (log::Level::Warn, message)
        };
        crate::log_capture::start();
        let mut chat = Canned(vec![Ok(json!({})), Ok(json!({"n": 4}))], 0);
        assert_eq!(ask(&mut chat, None), Ok(4));
        assert_eq!(chat.1, 2);
        assert_eq!(logged(), [refusal(1)]);
        let mut chat = Canned(vec![Ok(json!({}))], 0);
        let Err(Failure::Unreadable(message)) = ask(&mut chat, None) else {
            panic!("refused")
        };
        // #958: two replies refused for one reason name it once.
        assert_eq!(
            message,
            "label: 2 replies could not be read: n is not a number"
        );
        assert_eq!(chat.1, READ_ATTEMPTS);
        assert_eq!(logged(), [refusal(1), refusal(2)]);
        // And replies refused for different reasons are both named.
        let mut chat = Canned(vec![Ok(json!({})), Ok(json!({"n": "four"}))], 0);
        let read = |v: &Value| v["n"].as_i64().ok_or_else(|| format!("n is {}", v["n"]));
        assert_eq!(
            ask_until_readable(&mut chat, "sys", "q", SAMPLING, None, "label", read),
            Err(Failure::Unreadable(
                "label: 2 replies could not be read: reply 1: n is null; reply 2: n is \"four\""
                    .into()
            ))
        );
    }

    #[test]
    fn failures_are_told_apart_and_a_stop_wins() {
        let down = ChatJsonError::Transport {
            message: "down".into(),
            attempts: 1,
            retryable: true,
            status: None,
        };
        let mut chat = Canned(vec![Err(down.clone())], 0);
        assert!(matches!(
            ask(&mut chat, None),
            Err(Failure::RequestFailed {
                retryable: true,
                status: None,
                ..
            })
        ));
        for (status, retryable) in [(401, false), (503, true)] {
            let answered = ChatJsonError::Transport {
                message: format!("HTTP {status}"),
                attempts: 1,
                retryable,
                status: Some(status),
            };
            let mut chat = Canned(vec![Err(answered)], 0);
            assert!(matches!(
                ask(&mut chat, None),
                Err(Failure::RequestFailed { retryable: r, status: Some(s), .. })
                    if r == retryable && s == status
            ));
        }
        let cut = ChatJsonError::Truncated {
            stop_reason: "length".into(),
            budget: 1,
            attempts: 1,
        };
        let mut chat = Canned(vec![Err(cut)], 0);
        assert!(matches!(ask(&mut chat, None), Err(Failure::Unreadable(_))));

        let stop = AtomicBool::new(true);
        let mut chat = Canned(vec![Ok(json!({"n": 1}))], 0);
        assert_eq!(ask(&mut chat, Some(&stop)), Err(Failure::Stopped));
        assert_eq!(chat.1, 0);
    }

    #[test]
    fn a_request_that_failed_the_condensation_carries_its_status() {
        use crate::context_processor::llm_processor::{ModelCallError, RequestFailure};

        struct Refused(RequestFailure);
        impl QueryCondenser for Refused {
            fn condense(
                &mut self,
                _q: &str,
                _t: &str,
                _l: &str,
                _c: &ProcessingConfig,
            ) -> ProcessingResult {
                let mut result = ProcessingResult::failed("boom");
                result.error = Some(std::sync::Arc::new(ModelCallError {
                    message: "boom".to_string(),
                    request: self.0,
                }));
                result
            }
        }
        let config = ProcessingConfig::default().with_max_context_chars(10);
        for (retryable, status) in [(false, Some(401)), (true, Some(503)), (true, None)] {
            let mut refused = Refused(RequestFailure { retryable, status });
            let failure = condense_once(Some(&mut refused), "q", "t", "text", &config, "s", None);
            assert!(matches!(
                failure,
                Err(Failure::RequestFailed { retryable: r, status: s, .. })
                    if r == retryable && s == status
            ));
        }
    }

    #[test]
    fn similarity_and_stop_helpers() {
        assert!(check_similarity(0.5).is_ok() && check_similarity(1.0).is_ok());
        for bad in [0.0, 1.1, -1.0, f64::NAN] {
            assert!(check_similarity(bad).is_err(), "{bad}");
        }
        assert!(!stopped(None));
        assert_eq!(
            check_stop(Some(&AtomicBool::new(true))),
            Err(Failure::Stopped)
        );
    }

    /// #906: the results of the agents that condense once cannot say their
    /// digest is incomplete, so one that lost part of the text is no digest.
    #[test]
    fn a_digest_that_lost_a_batch_is_refused_and_the_run_told_to_end_at_it() {
        /// Says its digest ended with the status given; keeps what it was asked.
        struct Lossy(ProcessingStatus, Vec<(bool, usize)>);
        impl QueryCondenser for Lossy {
            fn condense(
                &mut self,
                _q: &str,
                _t: &str,
                _l: &str,
                config: &ProcessingConfig,
            ) -> ProcessingResult {
                self.1
                    .push((config.continue_on_error, config.max_context_chars));
                let mut result = ProcessingResult::failed("unused");
                result.status = self.0;
                result.final_result.content = "digest".to_string();
                result
            }
        }
        let config = ProcessingConfig::default().with_max_context_chars(10);
        let mut lossy = Lossy(ProcessingStatus::Partial, Vec::new());
        let refused = condense_once(Some(&mut lossy), "q", "t", "some text", &config, "s", None);
        assert_eq!(
            refused,
            Err(Failure::CondensationFailed(
                "a 9-character text could not be condensed to fit 10 characters: part of the \
                 text was left out of the digest (status: partial)"
                    .to_string()
            ))
        );
        assert_eq!(lossy.1, [(false, 10)]);
        // A run stopped at the recursion ceiling read every batch: its digest is used.
        let mut truncated = Lossy(ProcessingStatus::Truncated, Vec::new());
        let used = condense_once(
            Some(&mut truncated),
            "q",
            "t",
            "some text",
            &config,
            "s",
            None,
        );
        assert_eq!(used, Ok("digest".to_string()));
    }

    #[test]
    fn a_refused_condensation_is_logged_but_not_an_empty_digest_or_a_stop() {
        /// Ends with this status and digest, the host's stop set or not.
        struct Ends(ProcessingStatus, &'static str, bool);
        impl QueryCondenser for Ends {
            fn condense(
                &mut self,
                _q: &str,
                _t: &str,
                _l: &str,
                _c: &ProcessingConfig,
            ) -> ProcessingResult {
                let mut result = ProcessingResult::failed("boom");
                result.status = self.0;
                result.final_result.content = self.1.to_string();
                result
            }

            fn stop_requested(&self) -> bool {
                self.2
            }
        }
        let config = ProcessingConfig::default().with_max_context_chars(10);
        let failed = "the map-reduce failed: boom";
        let long = "the digest is 12 characters, over the 10-character budget (status: completed)";
        for (status, digest, stop, reason) in [
            (ProcessingStatus::Failed, "", false, Some(failed)),
            (ProcessingStatus::Failed, "", true, None),
            (
                ProcessingStatus::Completed,
                "twelve chars",
                false,
                Some(long),
            ),
            (ProcessingStatus::Completed, "twelve chars", true, None),
            (ProcessingStatus::Completed, " ", false, None),
        ] {
            crate::log_capture::start();
            let mut condenser = Ends(status, digest, stop);
            let ended = condense_once(
                Some(&mut condenser),
                "q",
                "A trial",
                "some text",
                &config,
                "s",
                None,
            );
            assert_eq!(ended == Err(Failure::Stopped), stop, "{ended:?}");
            assert!(ended.is_err());
            let expected: Vec<String> = reason
                .map(|reason| {
                    format!(
                        "WARNING bmlib.quality._condense \
                         Could not condense the text of A trial: {reason}"
                    )
                })
                .into_iter()
                .collect();
            assert_eq!(crate::log_capture::take_lines("bmlib.quality"), expected);
        }
    }

    #[test]
    fn condensing_without_a_condenser_fails_and_a_stop_wins() {
        let config = ProcessingConfig::default().with_max_context_chars(10);
        let none = condense_once(None, "q", "t", &"x".repeat(50), &config, "s", None);
        assert!(matches!(none, Err(Failure::CondensationFailed(_))));

        struct Fixed;
        impl QueryCondenser for Fixed {
            fn condense(
                &mut self,
                _q: &str,
                _t: &str,
                _l: &str,
                _c: &ProcessingConfig,
            ) -> ProcessingResult {
                let mut result = ProcessingResult::failed("unused");
                result.status = ProcessingStatus::Completed;
                result.final_result.content = "digest".to_string();
                result
            }
        }
        let ok = condense_once(Some(&mut Fixed), "q", "t", "text", &config, "s", None);
        assert_eq!(ok.as_deref(), Ok("digest"));
        let stop = AtomicBool::new(true);
        let stopped = condense_once(
            Some(&mut Fixed),
            "q",
            "t",
            "text",
            &config,
            "s",
            Some(&stop),
        );
        assert_eq!(stopped, Err(Failure::Stopped));
    }

    /// A model that answers every request with one passage.
    struct Passage;

    impl ContextModel for Passage {
        fn complete(&self, _p: &str, _t: f64, _m: i64) -> Result<String, String> {
            Ok("a passage".to_string())
        }

        fn complete_json(&self, _p: &str, _t: f64, _m: i64) -> Result<Value, String> {
            Ok(json!({"passages": []}))
        }
    }

    #[test]
    fn the_query_condenser_reports_progress() {
        let reports = std::sync::Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let counter = std::sync::Arc::clone(&reports);
        let mut condenser = LlmQueryCondenser::new(&Passage, 0.1, 100).with_progress(move |_| {
            counter.fetch_add(1, Ordering::SeqCst);
        });
        let text = "A sentence about the trial. ".repeat(200);
        let config = ProcessingConfig::default().with_max_context_chars(500);
        let _ = condenser.condense("anything", &text, "label", &config);
        let first = reports.load(Ordering::SeqCst);
        assert!(first >= 1);
        // Each condensation builds its own condenser; the callback must reach every one.
        let _ = condenser.condense("anything", &text, "label", &config);
        assert_eq!(reports.load(Ordering::SeqCst), 2 * first);
    }

    #[test]
    fn step_prompt_chars_takes_the_longest_ask_and_the_condensation() {
        let query = "the trial's randomisation";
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
        let correction = 2 + JSON_CORRECTION_NOTE.chars().count();
        assert_eq!(
            step_prompt_chars(&[("S", "q".to_string())], query),
            1 + condensing + correction
        );
        let long = "q".repeat(condensing + 7);
        let asks = [("S", "q".to_string()), ("SS", long.clone())];
        assert_eq!(
            step_prompt_chars(&asks, query),
            2 + long.chars().count() + correction
        );
    }
}
