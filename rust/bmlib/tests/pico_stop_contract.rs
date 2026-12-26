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

//! The PICO agent's `num_ctx` and stop, against the shared fixture
//! `tests/fixtures/pico_stop_num_ctx.json` (#640, #641, #642), and, at the
//! end, every full-text agent under a stop only its chat or its condenser
//! holds (#963).
//!
//! Python's `TestTheStopAndNumCtxContract` runs the same cases. Each runs the
//! real agent, the real map-reduce and a real [`LlmClient`] over a fake Ollama
//! transport, so what is pinned is what reaches the wire: the `num_ctx` in
//! every request body and how many requests a stop lets through.

use std::collections::BTreeMap;
use std::num::NonZeroU32;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use bmlib::context_processor::{
    ProcessingConfig, ProcessingResult, ProcessingStatus, ProgressInfo,
};
use bmlib::llm::LlmClient;
use bmlib::publications::fetchers::{FetchError, HttpClient, HttpResponse};
use bmlib::quality::pico_agent::PicoAgent;
use bmlib::quality::{LlmChat, LlmContextModel, PicoError};
use serde_json::{json, Value};

mod common;

const FIXTURE: &str = include_str!("../../../tests/fixtures/pico_stop_num_ctx.json");

/// An Ollama server that answers JSON mode with the fixture's reply and plain
/// requests with its digest, and sets the stop as the case's request arrives.
struct FakeOllama {
    json_reply: String,
    digest: String,
    stop: Arc<AtomicBool>,
    stop_at: Option<usize>,
    fail_at_stop: bool,
    fail_at: Vec<usize>,
    malformed_at: Option<usize>,
    /// The first request answered with a body that is not JSON, as is every
    /// later one.
    malformed_from: Option<usize>,
    /// The request answered with an HTTP error status, and that status.
    status_at: Option<(usize, u16)>,
    /// The first request answered with that status, as is every later one.
    status_from: Option<(usize, u16)>,
    /// Each request's `options.num_ctx`, `None` where the key is absent.
    num_ctx_sent: Mutex<Vec<Option<Value>>>,
}

impl HttpClient for FakeOllama {
    fn get(&self, _url: &str) -> Result<HttpResponse, FetchError> {
        Err(FetchError::Transport("this fake only serves POST".into()))
    }

    fn post_json(
        &self,
        _url: &str,
        body: &Value,
        _headers: &BTreeMap<String, String>,
    ) -> Result<HttpResponse, FetchError> {
        let index = {
            let mut sent = self.num_ctx_sent.lock().expect("lock");
            sent.push(body["options"].get("num_ctx").cloned());
            sent.len() - 1
        };
        if self.fail_at.contains(&index) {
            return Err(FetchError::Transport("the connection was reset".into()));
        }
        if self.malformed_at == Some(index) || self.malformed_from.is_some_and(|k| index >= k) {
            return Ok(HttpResponse::from_bytes(200, b"not json".to_vec()));
        }
        let status = self
            .status_at
            .filter(|(at, _)| *at == index)
            .or(self.status_from.filter(|(from, _)| index >= *from));
        if let Some((_, status)) = status {
            let body = json!({"error": "refused"}).to_string();
            return Ok(HttpResponse::from_bytes(status, body.into_bytes()));
        }
        if self.stop_at == Some(index) {
            self.stop.store(true, Ordering::SeqCst);
            if self.fail_at_stop {
                return Err(FetchError::Transport("the server went away".into()));
            }
        }
        let content = if body["format"] == json!("json") {
            &self.json_reply
        } else {
            &self.digest
        };
        let answer = json!({
            "message": {"role": "assistant", "content": content},
            "done": true,
            "done_reason": "stop",
        });
        Ok(HttpResponse::from_bytes(
            200,
            answer.to_string().into_bytes(),
        ))
    }
}

/// What one case ended in: each request's `num_ctx`, the error kind, a
/// `request_failed`'s `retryable` (#659) and `status` (#662), the result's
/// notes, and the condensation's progress reports (#609).
type Run = (
    Vec<Option<Value>>,
    Option<&'static str>,
    Option<(bool, Option<u16>)>,
    Vec<String>,
    Vec<String>,
);

/// One condensation progress report as the fixture writes it (#609): the
/// stage, the batch reached of this level's batches, the level, and the items
/// accounted for of this level's items (#673).
fn progress_line(info: &ProgressInfo) -> String {
    format!(
        "{} {}/{} level {} items {}/{}",
        info.stage,
        info.current_batch,
        info.total_batches,
        info.recursion_level,
        info.current_item,
        info.total_items
    )
}

/// Run one case.
fn run(fixture: &Value, case: &Value) -> Run {
    let stop = Arc::new(AtomicBool::new(false));
    let transport = Arc::new(FakeOllama {
        json_reply: fixture["json_reply"].to_string(),
        digest: fixture["digest"].as_str().expect("digest").to_string(),
        stop: stop.clone(),
        stop_at: case["stop_at_request"].as_u64().map(|k| k as usize),
        fail_at_stop: case["request_at_stop"] == json!("fails"),
        fail_at: case["fail_requests"]
            .as_array()
            .map(|ks| {
                ks.iter()
                    .map(|k| k.as_u64().expect("an index") as usize)
                    .collect()
            })
            .unwrap_or_default(),
        malformed_at: case["malformed_request"].as_u64().map(|k| k as usize),
        malformed_from: case["malformed_from_request"].as_u64().map(|k| k as usize),
        status_at: case["status_request"].as_u64().map(|k| {
            let status = case["status"].as_u64().expect("a status_request's status");
            (k as usize, u16::try_from(status).expect("a u16"))
        }),
        status_from: case["status_from_request"].as_u64().map(|k| {
            let status = case["status"]
                .as_u64()
                .expect("a status_from_request's status");
            (k as usize, u16::try_from(status).expect("a u16"))
        }),
        num_ctx_sent: Mutex::new(Vec::new()),
    });
    let mut client = LlmClient::new(transport.clone());
    client.retry_base_delay = Duration::ZERO;
    let model = fixture["model"].as_str().expect("model");
    let num_ctx = case["num_ctx"]
        .as_u64()
        .and_then(|n| NonZeroU32::new(u32::try_from(n).expect("a u32")));

    let mut chat = LlmChat::new(&client, model)
        .with_num_ctx(num_ctx)
        .with_stop(&stop);
    let condenser_model = LlmContextModel::new(&client, model)
        .with_num_ctx(num_ctx)
        .with_stop(&stop);
    let progress = Arc::new(Mutex::new(Vec::new()));
    let reports = progress.clone();
    let mut condenser = PicoAgent::pico_condenser(&condenser_model, 0.1, 4096)
        .expect("the PICO prompts")
        .with_progress(move |info| reports.lock().expect("lock").push(progress_line(info)));
    let budget = fixture["max_context_chars"].as_u64().expect("budget") as usize;
    let mut agent = PicoAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(ProcessingConfig::default().with_max_context_chars(budget))
        .with_stop(&stop);
    if case["stop_before"] == json!(true) {
        stop.store(true, Ordering::SeqCst);
    }

    let title = fixture["title"].as_str().expect("title");
    let text = fixture["text_unit"]
        .as_str()
        .expect("text_unit")
        .repeat(case["text_repeat"].as_u64().expect("text_repeat") as usize);
    let similarity = fixture["min_similarity"].as_f64().expect("similarity");
    let outcome: Result<Vec<String>, PicoError> = match case["fn"].as_str().expect("fn") {
        "extract" => agent.extract(title, &text, similarity).map(|r| r.notes),
        "suitability" => agent.check_suitability(title, &text).map(|r| r.notes),
        "prepare" => agent.prepare(title, &text).map(|p| p.notes().to_vec()),
        "prepared" => agent.prepare(title, &text).and_then(|prepared| {
            assert!(prepared.digest().is_some(), "a prepared case condenses");
            agent.check_suitability_prepared(&prepared)?;
            agent
                .extract_prepared(&prepared, similarity)
                .map(|r| r.notes)
        }),
        other => panic!("unknown fn {other}"),
    };
    drop(agent);
    let sent = transport.num_ctx_sent.lock().expect("lock").clone();
    let progress = progress.lock().expect("lock").clone();
    match outcome {
        Ok(notes) => (sent, None, None, notes, progress),
        Err(error) => {
            let failure = match &error {
                PicoError::RequestFailed {
                    retryable, status, ..
                } => Some((*retryable, *status)),
                _ => None,
            };
            (sent, Some(error.kind()), failure, Vec::new(), progress)
        }
    }
}

#[test]
fn the_stopped_kind_is_the_fixtures() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture parses");
    assert_eq!(
        PicoError::Stopped(None).kind(),
        fixture["stopped_kind"].as_str().expect("stopped_kind")
    );
}

/// The retry cases' counts assume this many tries, as Python's do.
#[test]
fn the_attempts_are_the_fixtures() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture parses");
    assert_eq!(
        u64::from(bmlib::quality::CONTEXT_MODEL_ATTEMPTS),
        fixture["context_model_attempts"]
            .as_u64()
            .expect("context_model_attempts")
    );
}

#[test]
fn every_case_agrees_with_the_fixture() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture parses");
    let cases = fixture["cases"].as_array().expect("cases");
    assert!(!cases.is_empty());
    for case in cases {
        let name = case["name"].as_str().expect("name");
        let (sent, error, failure, notes, progress) = run(&fixture, case);
        let expected = &case["expected"];
        assert_eq!(error, expected["error"].as_str(), "{name}: the error kind");
        // Stated on every `request_failed` case, and on no other.
        assert_eq!(
            failure.map(|(retryable, _)| retryable),
            expected["retryable"].as_bool(),
            "{name}: retryable"
        );
        assert_eq!(
            failure.map(|(_, status)| status),
            expected
                .get("status")
                .map(|status| status.as_u64().map(|n| u16::try_from(n).expect("a u16"))),
            "{name}: status"
        );
        assert_eq!(
            sent.len() as u64,
            expected["requests"].as_u64().expect("requests"),
            "{name}: the requests sent"
        );
        // A null `num_ctx` sends no key at all.
        let expected_num_ctx = Some(case["num_ctx"].clone()).filter(|n| !n.is_null());
        for num_ctx in &sent {
            assert_eq!(num_ctx, &expected_num_ctx, "{name}: a request's num_ctx");
        }
        // #658: a degraded condensation's one note names the failed batch's cause.
        if error.is_none() {
            match expected["note"].as_array() {
                None => assert!(notes.is_empty(), "{name}: no note, got {notes:?}"),
                Some(parts) => {
                    assert_eq!(notes.len(), 1, "{name}: one note, got {notes:?}");
                    for part in parts {
                        let part = part.as_str().expect("a note part");
                        assert!(
                            notes[0].contains(part),
                            "{name}: {part:?} in {:?}",
                            notes[0]
                        );
                    }
                }
            }
        }
        // #609: every report the condensation made, failed and stopped runs too.
        let expected_progress: Vec<String> = expected["progress"]
            .as_array()
            .expect("progress")
            .iter()
            .map(|line| line.as_str().expect("a progress line").to_string())
            .collect();
        assert_eq!(progress, expected_progress, "{name}: the progress reports");
    }
}

// ---------------------------------------------------------------------------
// LlmContextModel's own rules (#641)
// ---------------------------------------------------------------------------

/// One scripted answer per request: `Ok((status, Ollama content, done_reason))`
/// or a transport fault; the last repeats.
struct Scripted {
    answers: Vec<Result<(u16, String, String), String>>,
    requests: Mutex<Vec<Value>>,
    stop_on_request: Option<Arc<AtomicBool>>,
}

impl Scripted {
    fn new(answers: Vec<Result<(u16, &str, &str), &str>>) -> Arc<Self> {
        Arc::new(Scripted {
            answers: answers
                .into_iter()
                .map(|a| {
                    a.map(|(s, c, d)| (s, c.to_string(), d.to_string()))
                        .map_err(str::to_string)
                })
                .collect(),
            requests: Mutex::new(Vec::new()),
            stop_on_request: None,
        })
    }

    fn requests(&self) -> usize {
        self.requests.lock().expect("lock").len()
    }
}

impl HttpClient for Scripted {
    fn get(&self, _url: &str) -> Result<HttpResponse, FetchError> {
        Err(FetchError::Transport("this fake only serves POST".into()))
    }

    fn post_json(
        &self,
        _url: &str,
        body: &Value,
        _headers: &BTreeMap<String, String>,
    ) -> Result<HttpResponse, FetchError> {
        let index = {
            let mut requests = self.requests.lock().expect("lock");
            requests.push(body.clone());
            requests.len() - 1
        };
        if let Some(stop) = &self.stop_on_request {
            stop.store(true, Ordering::SeqCst);
        }
        let answer = &self.answers[index.min(self.answers.len() - 1)];
        match answer {
            Err(fault) => Err(FetchError::Transport(fault.clone())),
            // `RAW` sends `content` as the whole body.
            Ok((status, content, done_reason)) if done_reason == "RAW" => Ok(
                HttpResponse::from_bytes(*status, content.clone().into_bytes()),
            ),
            Ok((status, content, done_reason)) => {
                let body = json!({
                    "message": {"role": "assistant", "content": content},
                    "done": true,
                    "done_reason": done_reason,
                });
                Ok(HttpResponse::from_bytes(
                    *status,
                    body.to_string().into_bytes(),
                ))
            }
        }
    }
}

fn scripted_client(transport: Arc<Scripted>) -> LlmClient {
    let mut client = LlmClient::new(transport);
    client.retry_base_delay = Duration::ZERO;
    client
}

use bmlib::context_processor::llm_processor::ContextModel;
use bmlib::quality::CONTEXT_MODEL_ATTEMPTS;

#[test]
fn context_model_sends_one_user_message_with_its_settings() {
    let transport = Scripted::new(vec![Ok((200, "the digest", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_num_ctx(NonZeroU32::new(16384));

    assert_eq!(
        model.complete("a prompt", 0.2, 512),
        Ok("the digest".into())
    );
    let body = transport.requests.lock().expect("lock")[0].clone();
    assert_eq!(
        body["messages"],
        json!([{"role": "user", "content": "a prompt"}])
    );
    assert_eq!(body["options"]["num_ctx"], json!(16384));
    assert_eq!(body["options"]["temperature"], json!(0.2));
    assert_eq!(body["options"]["num_predict"], json!(512));
    assert!(
        body.get("format").is_none(),
        "a plain completion is not JSON mode"
    );
}

#[test]
fn context_model_ceiling_is_error() {
    // Ollama's one ceiling reason, which the client reads as "length".
    let transport = Scripted::new(vec![Ok((200, "half a pass", "length"))]);
    let client = scripted_client(transport.clone());
    let error = LlmContextModel::new(&client, "ollama:qwen3")
        .complete("p", 0.0, 10)
        .expect_err("a cut-off completion");
    assert!(error.contains("truncated"), "{error}");
    assert_eq!(transport.requests(), 1, "a truncation is not retried");
}

/// #616: each call says whether its request failed, and how.
#[test]
fn context_model_reports_the_last_calls_request_failure() {
    use bmlib::context_processor::llm_processor::RequestFailure;
    let transport = Scripted::new(vec![
        Err("reset"),
        Ok((200, "the digest", "stop")),
        Ok((401, "refused", "stop")),
        Ok((200, "half a pass", "length")),
        Err("reset"),
    ]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert_eq!(model.last_request_failure(), None, "no call yet");
    model
        .complete("p", 0.0, 10)
        .expect("an answer on the retry");
    assert_eq!(
        model.last_request_failure(),
        None,
        "a retried success clears it"
    );
    model.complete("p", 0.0, 10).expect_err("a refusal");
    assert_eq!(
        model.last_request_failure(),
        Some(RequestFailure {
            retryable: false,
            status: Some(401)
        })
    );
    model.complete("p", 0.0, 10).expect_err("a truncation");
    assert_eq!(
        model.last_request_failure(),
        None,
        "a truncation is no request's"
    );
    model
        .complete("p", 0.0, 10)
        .expect_err("every attempt fails");
    assert_eq!(
        model.last_request_failure(),
        Some(RequestFailure {
            retryable: true,
            status: None
        })
    );
}

#[test]
fn context_model_json_is_an_object() {
    let transport = Scripted::new(vec![Ok((200, r#"{"extracted_content": "x"}"#, "stop"))]);
    let client = scripted_client(transport.clone());
    let value = LlmContextModel::new(&client, "ollama:qwen3")
        .complete_json("p", 0.0, 10)
        .expect("an object");
    assert_eq!(value, json!({"extracted_content": "x"}));
    let body = transport.requests.lock().expect("lock")[0].clone();
    assert_eq!(body["format"], json!("json"));
}

#[test]
fn context_model_non_object_is_error() {
    let transport = Scripted::new(vec![Ok((200, "[1, 2]", "stop"))]);
    let client = scripted_client(transport.clone());
    let error = LlmContextModel::new(&client, "ollama:qwen3")
        .complete_json("p", 0.0, 10)
        .expect_err("an array is no object");
    assert!(!error.is_empty());
}

#[test]
fn context_model_retries_transport() {
    // A fault, then an answer: one result, two requests.
    let transport = Scripted::new(vec![Err("reset"), Ok((200, "the digest", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert_eq!(model.complete("p", 0.0, 10), Ok("the digest".into()));
    assert_eq!(transport.requests(), 2);

    // A retryable HTTP status is retried too.
    let transport = Scripted::new(vec![Ok((503, "busy", "stop")), Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert_eq!(model.complete_json("p", 0.0, 10), Ok(json!({})));
    assert_eq!(transport.requests(), 2);

    // Failures past the attempts: an error after every attempt, saying so.
    let transport = Scripted::new(vec![Err("reset")]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    let error = model
        .complete("p", 0.0, 10)
        .expect_err("every attempt fails");
    assert!(
        error.starts_with(&format!("after {CONTEXT_MODEL_ATTEMPTS} attempts: ")),
        "{error}"
    );
    assert!(error.contains("reset"), "{error}");
    assert_eq!(transport.requests(), CONTEXT_MODEL_ATTEMPTS as usize);
}

/// #646: a refusal no retry changes is sent once, in both calls; a 408 is
/// retried.
#[test]
fn context_model_does_not_retry_a_refusal() {
    for status in [400, 401, 404] {
        let transport = Scripted::new(vec![Ok((status, "refused", "stop"))]);
        let client = scripted_client(transport.clone());
        let model = LlmContextModel::new(&client, "ollama:qwen3");
        let error = model.complete("p", 0.0, 10).expect_err("a refusal");
        assert!(error.contains(&format!("HTTP {status}")), "{error}");
        assert_eq!(transport.requests(), 1, "HTTP {status}: complete");

        let transport = Scripted::new(vec![Ok((status, "refused", "stop"))]);
        let client = scripted_client(transport.clone());
        let model = LlmContextModel::new(&client, "ollama:qwen3");
        model.complete_json("p", 0.0, 10).expect_err("a refusal");
        assert_eq!(transport.requests(), 1, "HTTP {status}: complete_json");
    }
    let transport = Scripted::new(vec![Ok((408, "slow", "stop")), Ok((200, "x", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert_eq!(model.complete("p", 0.0, 10), Ok("x".into()));
    assert_eq!(transport.requests(), 2);
}

/// Python's `LLMChunkProcessor` retries the same statuses.
#[test]
fn the_retried_statuses_are_the_fixtures() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture parses");
    let statuses: Vec<u16> = fixture["retried_statuses"]
        .as_array()
        .expect("retried_statuses")
        .iter()
        .map(|s| u16::try_from(s.as_u64().expect("a status")).expect("a u16"))
        .collect();
    assert_eq!(statuses, bmlib::llm::RETRYABLE_STATUSES);
}

#[test]
fn context_model_malformed_answer_is_not_retried() {
    let transport = Scripted::new(vec![Ok((200, "not json", "RAW"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert!(model.complete("p", 0.0, 10).is_err());
    assert_eq!(transport.requests(), 1);
    // The structured path too: `chat_json` reports it as its `Transport`.
    let transport = Scripted::new(vec![Ok((200, "not json", "RAW"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    assert!(model.complete_json("p", 0.0, 10).is_err());
    assert_eq!(transport.requests(), 1);
}

/// Refused before anything is sent, so this pins the error, not the retry rule
/// (`context_model_malformed_answer_is_not_retried` pins that).
#[test]
fn context_model_unknown_provider_sends_nothing() {
    let transport = Scripted::new(vec![Ok((200, "x", "stop"))]);
    let client = scripted_client(transport.clone());
    let error = LlmContextModel::new(&client, "nosuch:model")
        .complete("p", 0.0, 10)
        .expect_err("no such provider");
    assert!(error.contains("nosuch"), "{error}");
    assert_eq!(transport.requests(), 0);
}

#[test]
fn context_model_stop_sends_nothing_and_is_not_retried() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "x", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
    assert_eq!(
        model.complete("p", 0.0, 10),
        Err(bmlib::quality::STOPPED_MESSAGE.to_string())
    );
    assert!(model.complete_json("p", 0.0, 10).is_err());
    assert_eq!(transport.requests(), 0);

    // A fault while the stop is set is not retried.
    let stop = Arc::new(AtomicBool::new(false));
    let mut transport = Scripted::new(vec![Err("reset")]);
    Arc::get_mut(&mut transport)
        .expect("unshared")
        .stop_on_request = Some(stop.clone());
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
    // The fault itself, returned at once rather than after a backoff wait.
    let error = model.complete("p", 0.0, 10).expect_err("a fault");
    assert!(error.contains("reset"), "{error}");
    assert_eq!(transport.requests(), 1);

    // The structured path too, where only the stop keeps a transport fault
    // from its retry.
    let stop = Arc::new(AtomicBool::new(false));
    let mut transport = Scripted::new(vec![Err("reset")]);
    Arc::get_mut(&mut transport)
        .expect("unshared")
        .stop_on_request = Some(stop.clone());
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
    let error = model.complete_json("p", 0.0, 10).expect_err("a fault");
    assert!(error.contains("reset"), "{error}");
    assert!(!error.contains(bmlib::quality::STOPPED_MESSAGE), "{error}");
    assert_eq!(transport.requests(), 1);
}

#[test]
fn llm_chat_stop_sends_nothing() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let messages = [bmlib::llm::LLMMessage::user("hi")];
    assert!(chat.chat_json(&messages, 0.0, 10, 3, true).is_err());
    assert_eq!(transport.requests(), 0);
}

#[test]
fn stopped_says_why() {
    assert_eq!(
        PicoError::Stopped(None).to_string(),
        bmlib::quality::STOPPED_MESSAGE
    );
    // The failure the stop is reported over is kept, not discarded.
    assert_eq!(
        PicoError::Stopped(Some("missing API key".into())).to_string(),
        format!(
            "{}; the request under way failed: missing API key",
            bmlib::quality::STOPPED_MESSAGE
        )
    );
}

/// A failure the stop is reported over is kept on the error; the stop's own
/// refusal of a re-ask is not repeated as one.
#[test]
fn stopped_keeps_the_failure_it_replaces() {
    let stop = Arc::new(AtomicBool::new(false));
    let mut transport = Scripted::new(vec![Err("the server went away")]);
    Arc::get_mut(&mut transport)
        .expect("unshared")
        .stop_on_request = Some(stop.clone());
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let mut agent = PicoAgent::new(&mut chat).with_stop(&stop);
    match agent.extract("A trial", "Adults were enrolled.", 0.9) {
        Err(PicoError::Stopped(Some(failure))) => {
            assert!(failure.contains("the server went away"), "{failure}");
        }
        other => panic!("{other:?}"),
    }

    // An unusable reply, then `chat_json`'s re-ask refused by the stop.
    let stop = Arc::new(AtomicBool::new(false));
    let mut transport = Scripted::new(vec![Ok((200, "not json", "stop"))]);
    Arc::get_mut(&mut transport)
        .expect("unshared")
        .stop_on_request = Some(stop.clone());
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let mut agent = PicoAgent::new(&mut chat).with_stop(&stop);
    assert_eq!(
        agent.extract("A trial", "Adults were enrolled.", 0.9),
        Err(PicoError::Stopped(None))
    );
    assert_eq!(transport.requests(), 1);
}

/// The agent's own stop, over a chat that has none: no call is made.
#[test]
fn the_agents_stop_holds_over_any_chat() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    // No `with_stop` on the chat: only the agent knows.
    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let mut agent = PicoAgent::new(&mut chat).with_stop(&stop);

    assert_eq!(
        agent.extract("A trial", "Adults were enrolled.", 0.9),
        Err(PicoError::Stopped(None))
    );
    assert_eq!(
        agent.check_suitability("A trial", "Adults were enrolled."),
        Err(PicoError::Stopped(None))
    );
    assert_eq!(transport.requests(), 0);

    // Nor is a long paper condensed by a condenser model that has no stop.
    let condenser_model = LlmContextModel::new(&client, "ollama:qwen3");
    let mut condenser =
        PicoAgent::pico_condenser(&condenser_model, 0.1, 4096).expect("the PICO prompts");
    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let mut agent = PicoAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(ProcessingConfig::default().with_max_context_chars(1000))
        .with_stop(&stop);
    let long = "Adults were enrolled. ".repeat(200);
    assert_eq!(
        agent.prepare("A trial", &long),
        Err(PicoError::Stopped(None))
    );
    assert_eq!(transport.requests(), 0);
}

// --- #963: a stop the chat or the condenser holds, and the agent does not ---

use bmlib::quality::transparency_agent::TransparencyAgent;
use bmlib::quality::{
    assess_unattended, AgentOptions, DesignAgent, Domain, EvidenceWeightError, JsonChat,
    LadderSettings, LlmQueryCondenser, OutcomeAgent, Prisma2020Agent, PrismaCondenser, PrismaError,
    ProposalError, ProposedOutcome, QueryCondenser, Rob2Agent, Rob2Digests, Rob2RunError,
    CHECKLIST,
};

const SHORT: &str = "Adults were enrolled.";

fn an_outcome() -> ProposedOutcome {
    ProposedOutcome {
        name: "SBP".to_string(),
        timepoint: None,
        result: None,
        result_error: None,
        citations: Vec::new(),
        quotes_not_found: Vec::new(),
        contradicted: Vec::new(),
        quotes_dropped: 0,
    }
}

/// Python's agent is its own chat, so its stop is one flag. In Rust a host
/// may give the flag to the chat alone: every agent still ends in its stop,
/// not in a failed request, and sends nothing.
#[test]
fn the_chats_stop_stops_an_agent_that_holds_none() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let chat = || LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);

    let mut pico_chat = chat();
    let mut pico = PicoAgent::new(&mut pico_chat);
    assert_eq!(
        pico.extract("A trial", SHORT, 0.9),
        Err(PicoError::Stopped(None))
    );
    assert_eq!(
        pico.check_suitability("A trial", SHORT),
        Err(PicoError::Stopped(None))
    );

    let mut prisma_chat = chat();
    let suitability = Prisma2020Agent::new(&mut prisma_chat).check_suitability("A review", SHORT);
    assert!(
        matches!(suitability, Err(PrismaError::Stopped(None))),
        "{suitability:?}"
    );

    let mut transparency_chat = chat();
    let reply = TransparencyAgent::new(&mut transparency_chat).assess("A trial", SHORT, 0.9);
    assert!(matches!(reply, Err(ProposalError::Stopped)), "{reply:?}");

    let mut design_chat = chat();
    let design = DesignAgent::new(&mut design_chat).propose("A trial", SHORT, 0.9);
    assert!(matches!(design, Err(ProposalError::Stopped)), "{design:?}");

    let mut outcome_chat = chat();
    let outcomes = OutcomeAgent::new(&mut outcome_chat).propose("A trial", SHORT, 0.9);
    assert!(
        matches!(outcomes, Err(ProposalError::Stopped)),
        "{outcomes:?}"
    );

    let mut rob2_chat = chat();
    let run = Rob2Agent::new(&mut rob2_chat).assess("A trial", SHORT, &[an_outcome()], 0.9);
    assert!(matches!(run, Err(Rob2RunError::Stopped)), "{run:?}");

    // RoB 2 reads it before a condensation too, whose model holds no stop.
    let model = LlmContextModel::new(&client, "ollama:qwen3");
    let mut condenser = LlmQueryCondenser::new(&model, 0.1, 4096);
    let long = "Adults were enrolled. ".repeat(200);
    let run = Rob2Agent::new(&mut rob2_chat)
        .with_condenser(&mut condenser)
        .with_condense_config(ProcessingConfig::default().with_max_context_chars(1000))
        .assess("A trial", &long, &[an_outcome()], 0.9);
    assert!(matches!(run, Err(Rob2RunError::Stopped)), "{run:?}");

    assert_eq!(transport.requests(), 0);
}

/// The stop set while the first request is under way: `chat_json`'s re-ask of
/// the unparseable reply is refused, and that ends the RoB 2 run. It went on
/// to the next domain before, each one recorded as failed.
#[test]
fn the_chats_stop_set_during_a_request_ends_a_rob2_run() {
    let stop = Arc::new(AtomicBool::new(false));
    let mut transport = Scripted::new(vec![Ok((200, "not json", "stop"))]);
    Arc::get_mut(&mut transport)
        .expect("unshared")
        .stop_on_request = Some(stop.clone());
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let run = Rob2Agent::new(&mut chat).assess("A trial", SHORT, &[an_outcome()], 0.9);
    assert!(matches!(run, Err(Rob2RunError::Stopped)), "{run:?}");
    assert_eq!(transport.requests(), 1);
}

/// The same for a stop only the condenser's model holds: a long paper's
/// condensation is refused, and the agent ends in its stop, as Python's does
/// on a `ProcessingStoppedError` whatever the agent holds.
#[test]
fn the_condensers_stop_stops_an_agent_that_holds_none() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
    let config = || ProcessingConfig::default().with_max_context_chars(1000);
    let long = "Adults were enrolled. ".repeat(200);

    let mut pico_condenser = PicoAgent::pico_condenser(&model, 0.1, 4096).expect("the prompts");
    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let prepared = PicoAgent::new(&mut chat)
        .with_condenser(&mut pico_condenser)
        .with_condense_config(config())
        .prepare("A trial", &long);
    assert_eq!(prepared, Err(PicoError::Stopped(None)));

    let mut prisma_condenser = PrismaCondenser::new(&model, 0.1, 4096);
    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let part = Prisma2020Agent::new(&mut chat)
        .with_condenser(&mut prisma_condenser)
        .with_condense_config(config())
        .prepare_part("A review", &long, &[CHECKLIST[0].id]);
    assert!(matches!(part, Err(PrismaError::Stopped(None))), "{part:?}");

    let mut condenser = LlmQueryCondenser::new(&model, 0.1, 4096);

    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let reply = TransparencyAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .assess("A trial", &long, 0.9);
    assert!(matches!(reply, Err(ProposalError::Stopped)), "{reply:?}");

    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let design = DesignAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .propose("A trial", &long, 0.9);
    assert!(matches!(design, Err(ProposalError::Stopped)), "{design:?}");

    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let outcomes = OutcomeAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .propose("A trial", &long, 0.9);
    assert!(
        matches!(outcomes, Err(ProposalError::Stopped)),
        "{outcomes:?}"
    );

    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let run = Rob2Agent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .assess("A trial", &long, &[an_outcome()], 0.9);
    assert!(matches!(run, Err(Rob2RunError::Stopped)), "{run:?}");

    assert_eq!(transport.requests(), 0);
}

/// The chat's stop, set while a request is under way that then fails for a
/// reason of its own, is still the stop: Python's agent reads any failure
/// under its one flag so. It came back as a retryable request failure, and a
/// RoB 2 run whose last request it was ended `Ok`.
#[test]
fn the_chats_stop_wins_over_the_failure_of_the_request_under_way() {
    common::log_capture::start();
    let failing = || {
        let stop = Arc::new(AtomicBool::new(false));
        let mut transport = Scripted::new(vec![Err("timed out")]);
        Arc::get_mut(&mut transport)
            .expect("unshared")
            .stop_on_request = Some(stop.clone());
        (stop, transport)
    };

    let (stop, transport) = failing();
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    match PicoAgent::new(&mut chat).extract("A trial", SHORT, 0.9) {
        Err(PicoError::Stopped(Some(failure))) => {
            assert!(failure.contains("timed out"), "{failure}");
        }
        other => panic!("{other:?}"),
    }
    assert_eq!(transport.requests(), 1);

    let (stop, transport) = failing();
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let paper = assess_unattended(
        &mut chat,
        None,
        None,
        &LadderSettings::default(),
        &AgentOptions::default(),
        "A trial",
        SHORT,
        0.9,
    );
    assert!(
        matches!(
            paper,
            Err(EvidenceWeightError::Proposal(ProposalError::Stopped))
        ),
        "{paper:?}"
    );
    assert_eq!(transport.requests(), 1);

    // D5, a RoB 2 run's last domain: no later request is there to be refused.
    let (stop, transport) = failing();
    let client = scripted_client(transport.clone());
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);
    let d5 = Rob2Agent::new(&mut chat).assess_domain(
        Domain::D5,
        "A trial",
        SHORT,
        Some(&an_outcome()),
        0.9,
        &mut Rob2Digests::default(),
    );
    assert!(matches!(d5, Err(Rob2RunError::Stopped)), "{d5:?}");
    assert_eq!(transport.requests(), 1);
    assert_eq!(
        common::log_capture::take("bmlib.quality.rob2_agent"),
        Vec::new()
    );
}

/// A condenser that returns a whole digest while its own stop is set.
struct StoppedAtTheEnd;

impl QueryCondenser for StoppedAtTheEnd {
    fn condense(
        &mut self,
        _query: &str,
        _text: &str,
        _label: &str,
        _config: &ProcessingConfig,
    ) -> ProcessingResult {
        let mut result = ProcessingResult::failed("unused");
        result.status = ProcessingStatus::Completed;
        result.final_result.content = "A digest.".to_string();
        result
    }

    fn stop_requested(&self) -> bool {
        true
    }
}

/// A stop set during the last condensation request: the digest is whole, and
/// the run ends all the same. PRISMA 2020's half goes through PICO's
/// `prepare_text`, so it holds for both.
#[test]
fn a_whole_digest_under_the_condensers_stop_is_a_stop() {
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let config = || ProcessingConfig::default().with_max_context_chars(1000);
    let long = "Adults were enrolled. ".repeat(200);

    let mut chat = LlmChat::new(&client, "ollama:qwen3");
    let design = DesignAgent::new(&mut chat)
        .with_condenser(&mut StoppedAtTheEnd)
        .with_condense_config(config())
        .propose("A trial", &long, 0.9);
    assert!(matches!(design, Err(ProposalError::Stopped)), "{design:?}");

    let part = Prisma2020Agent::new(&mut chat)
        .with_condenser(&mut StoppedAtTheEnd)
        .with_condense_config(config())
        .prepare_part("A review", &long, &[CHECKLIST[0].id]);
    assert!(matches!(part, Err(PrismaError::Stopped(None))), "{part:?}");
    assert_eq!(transport.requests(), 0);
}

/// A condensation the host's stop refused is no failure, so nothing is logged
/// (#930); with no stop set the same path logs one line (#958).
#[test]
fn a_condensation_the_host_stopped_is_not_logged_by_prepare_text() {
    let long = "Adults were enrolled. ".repeat(200);
    for (stopped, lines) in [(true, 0), (false, 1)] {
        let stop = AtomicBool::new(stopped);
        let client = scripted_client(Scripted::new(vec![Err("boom")]));
        let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
        let mut chat = LlmChat::new(&client, "ollama:qwen3");
        let mut condenser = PrismaCondenser::new(&model, 0.1, 4096);
        common::log_capture::start();
        let part = Prisma2020Agent::new(&mut chat)
            .with_condenser(&mut condenser)
            .with_condense_config(ProcessingConfig::default().with_max_context_chars(1000))
            .prepare_part("A review", &long, &[CHECKLIST[0].id]);
        assert_eq!(matches!(part, Err(PrismaError::Stopped(_))), stopped);
        let logged = common::log_capture::take("bmlib.quality._condense");
        assert_eq!(logged.len(), lines, "{logged:?}");
    }
}

/// The other side: with every flag held and none set, a failure is a failure,
/// a server's words that quote [`STOPPED_MESSAGE`](bmlib::quality::STOPPED_MESSAGE)
/// included.
#[test]
fn a_failure_with_no_stop_set_is_not_a_stop() {
    let stop = AtomicBool::new(false);
    let fault = format!("proxy: {}", bmlib::quality::STOPPED_MESSAGE);
    let transport = Scripted::new(vec![Err(fault.as_str())]);
    let client = scripted_client(transport);
    let model = LlmContextModel::new(&client, "ollama:qwen3").with_stop(&stop);
    let config = || ProcessingConfig::default().with_max_context_chars(1000);
    let long = "Adults were enrolled. ".repeat(200);
    let mut chat = LlmChat::new(&client, "ollama:qwen3").with_stop(&stop);

    let asked = DesignAgent::new(&mut chat).propose("A trial", SHORT, 0.9);
    assert!(
        matches!(asked, Err(ProposalError::RequestFailed { .. })),
        "{asked:?}"
    );

    let mut condenser = LlmQueryCondenser::new(&model, 0.1, 4096);
    let condensed = DesignAgent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .propose("A trial", &long, 0.9);
    assert!(
        matches!(condensed, Err(ProposalError::RequestFailed { .. })),
        "{condensed:?}"
    );

    let mut condenser = PrismaCondenser::new(&model, 0.1, 4096);
    let part = Prisma2020Agent::new(&mut chat)
        .with_condenser(&mut condenser)
        .with_condense_config(config())
        .prepare_part("A review", &long, &[CHECKLIST[0].id]);
    assert!(
        matches!(part, Err(PrismaError::RequestFailed { .. })),
        "{part:?}"
    );
}

/// A `JsonChat` that forwards the request and not `stop_requested()`: the
/// refusal's message alone still ends the run.
struct Wrapped<'a>(LlmChat<'a>);

impl JsonChat for Wrapped<'_> {
    fn chat_json(
        &mut self,
        messages: &[bmlib::llm::LLMMessage],
        temperature: f64,
        max_tokens: i64,
        max_retries: usize,
        require_dict: bool,
    ) -> Result<bmlib::agents::ChatJsonOutcome, bmlib::agents::ChatJsonError> {
        self.0
            .chat_json(messages, temperature, max_tokens, max_retries, require_dict)
    }
}

#[test]
fn a_wrapped_chats_refusal_is_a_stop() {
    let stop = AtomicBool::new(true);
    let transport = Scripted::new(vec![Ok((200, "{}", "stop"))]);
    let client = scripted_client(transport.clone());
    let mut chat = Wrapped(LlmChat::new(&client, "ollama:qwen3").with_stop(&stop));
    assert_eq!(
        PicoAgent::new(&mut chat).extract("A trial", SHORT, 0.9),
        Err(PicoError::Stopped(None))
    );
    let design = DesignAgent::new(&mut chat).propose("A trial", SHORT, 0.9);
    assert!(matches!(design, Err(ProposalError::Stopped)), "{design:?}");
    assert_eq!(transport.requests(), 0);
}
