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

//! The LLM chunk processor — the oracle and the named tests.
//!
//! The corpus diffs the pure half, and one batch over a scripted model, against
//! Python's. The named tests state the rules the oracle cannot: why the render is
//! one pass, and why an unusable confidence is not zero.

mod common;

use bmlib::context_processor::data_types::ConsolidatedItem;
use bmlib::context_processor::llm_processor::{
    extract_from_batch, format_consolidated_item, format_item, is_scored_chunk, read_confidence,
    read_findings, render_template, validate_template, BatchRequest, ChunkItem, ContextModel,
    LlmChunkProcessor, ModelCallError, PromptTemplates, RequestFailure,
    DEFAULT_EXTRACTION_CONFIDENCE,
};
use bmlib::context_processor::{
    Item, IterativeContextProcessor, ProcessingConfig, ProcessingStatus,
};
use serde_json::{json, Value};
use std::collections::BTreeMap;

const CASES: &str = include_str!("data/llm_processor_cases.json");
const EXPECTED: &str = include_str!("data/llm_processor_expected.json");

fn run(case: &Value) -> Value {
    let a = &case["args"];
    match case["fn"].as_str().unwrap_or_default() {
        "is_scored_chunk" => json!(is_scored_chunk(&a["item"])),
        "render" => json!(render_template(
            a["template"].as_str().unwrap_or_default(),
            a["query"].as_str().unwrap_or_default(),
            a["content"].as_str().unwrap_or_default(),
        )),
        "validate_template" => match validate_template(
            a["template"].as_str().unwrap_or_default(),
            a["name"].as_str().unwrap_or_default(),
        ) {
            Ok(()) => Value::Null,
            Err(message) => json!(message),
        },
        "format_item" => json!(format_item(
            &a["item"],
            a["index"].as_u64().unwrap_or(0) as usize
        )),
        "format_consolidated_item" => {
            let mut item = ConsolidatedItem::new(
                a["item"]["content"]
                    .as_str()
                    .unwrap_or_default()
                    .to_string(),
                BTreeMap::new(),
            );
            if let Some(metadata) = a["item"].get("metadata").and_then(Value::as_object) {
                for (key, value) in metadata {
                    item.metadata.insert(key.clone(), value.clone());
                }
            }
            json!(format_consolidated_item(
                &item,
                a["index"].as_u64().unwrap_or(0) as usize
            ))
        }
        "extract" => {
            let model = Scripted {
                plain: Ok(a["reply"].as_str().unwrap_or_default().to_string()),
                json: Ok(a["reply"].clone()),
                prompts: std::sync::Mutex::new(Vec::new()),
            };
            let metadata: BTreeMap<String, Value> =
                serde_json::from_value(a["metadata"].clone()).expect("metadata");
            let result = extract_from_batch(
                &model,
                &BatchRequest {
                    templates: &templates(),
                    batch_content: "content",
                    query: "query",
                    batch_metadata: &metadata,
                    temperature: 0.1,
                    max_tokens: 100,
                    use_structured_output: a["structured"].as_bool().expect("structured"),
                },
            )
            .expect("an answer");
            json!({
                "content": result.content,
                "confidence": result.confidence,
                "key_findings": result.metadata.get("key_findings"),
            })
        }
        other => panic!("unknown fn {other:?}"),
    }
}

#[test]
fn the_port_agrees_with_python_on_every_case() {
    let cases: Value = serde_json::from_str(CASES).expect("cases parse");
    let expected: Value = serde_json::from_str(EXPECTED).expect("expected parse");
    let cases = cases.as_array().expect("cases is a list");
    let wants = expected["cases"].as_array().expect("cases");

    let mut failures: Vec<String> = Vec::new();
    for (case, want) in cases.iter().zip(wants.iter()) {
        let name = case["name"].as_str().unwrap_or_default();
        assert_eq!(name, want["name"].as_str().unwrap_or_default());
        assert!(
            want["ok"].as_bool().unwrap_or(false),
            "{name}: {}",
            want["error"]
        );
        // A `corrected` block is a case where the port deliberately differs: the
        // corpus carries the value the port must produce and its `why` is the
        // reason. It must still differ from Python's own answer — a correction
        // that has become Python's answer pins nothing, which is what the
        // retired `divergence` flag on `quality_llm`'s `flag-string` case had
        // become.
        let expected_value = match case.get("corrected") {
            Some(corrected) => {
                assert!(
                    want["value"] != corrected["value"],
                    "{name}: the correction is Python's own answer, so it pins nothing"
                );
                corrected["value"].clone()
            }
            None => want["value"].clone(),
        };
        common::log_capture::start();
        let got = run(case);
        let logged = json!(common::log_capture::take_lines("bmlib.context_processor"));
        if logged != want["logged"] {
            failures.push(format!(
                "  {name}\n    python logged: {}\n    rust logged:   {logged}",
                want["logged"]
            ));
        }
        if got != expected_value {
            failures.push(format!(
                "  {name}\n    expected: {}\n    rust:     {}",
                serde_json::to_string(&expected_value).unwrap_or_default(),
                serde_json::to_string(&got).unwrap_or_default()
            ));
        }
    }
    assert!(
        failures.is_empty(),
        "{} of {} diverge:\n{}",
        failures.len(),
        cases.len(),
        failures.join("\n")
    );
}

#[test]
fn the_constants_are_pythons() {
    let expected: Value = serde_json::from_str(EXPECTED).expect("expected");
    assert_eq!(
        DEFAULT_EXTRACTION_CONFIDENCE,
        expected["tables"]["DEFAULT_EXTRACTION_CONFIDENCE"]
            .as_f64()
            .expect("confidence")
    );
}

// ---------------------------------------------------------------------------
// Templates
// ---------------------------------------------------------------------------

/// **Substitution is one pass, not two chained replacements.** A second pass runs
/// over what the first substituted, so a query containing the literal `{content}`
/// would have the whole batch spliced into it — doubling a prompt that was sized
/// to fit exactly, which is the context overflow this module exists to prevent.
#[test]
fn the_render_is_one_pass() {
    let rendered = render_template("Q {query} C {content}", "{content}", "REAL");
    assert_eq!(
        rendered, "Q {content} C REAL",
        "the substituted query is not re-scanned"
    );
    // And a template holding literal braces keeps them.
    assert_eq!(
        render_template(r#"{"a": 1} {query} {content}"#, "q", "c"),
        r#"{"a": 1} q c"#
    );
    // A brace that is not one of the two placeholders is untouched.
    assert_eq!(
        render_template("{other} {query} {content}", "q", "c"),
        "{other} q c"
    );
    // Every occurrence is filled, not just the first.
    assert_eq!(render_template("{query}{query}{content}", "q", "c"), "qqc");
}

/// A template missing a placeholder is **refused at construction**, naming which
/// parameter is short — a caller with two templates needs to know which to fix.
#[test]
fn a_template_missing_a_placeholder_is_named() {
    assert!(validate_template("{query} {content}", "extraction_prompt").is_ok());
    let err = validate_template("only {query}", "consolidation_prompt").expect_err("refused");
    assert!(err.contains("{content}"), "{err}");
    assert!(err.contains("consolidation_prompt"), "{err}");
    let err = validate_template("only {content}", "extraction_prompt").expect_err("refused");
    assert!(err.contains("{query}"), "{err}");

    // And the pair validates together.
    let bad = PromptTemplates {
        extraction_prompt: "no placeholders".to_string(),
        consolidation_prompt: "{query} {content}".to_string(),
    };
    assert!(bad.validate().is_err());
}

/// A scored chunk is rendered with its score; a plain string with an `[Item N]`
/// header. **A JSON boolean score is rejected although it is a number** — a
/// caller's mistake, and rendering it as `score 1.00` would hide that.
#[test]
fn a_scored_chunk_shows_its_score_and_a_boolean_score_is_refused() {
    assert!(is_scored_chunk(&json!(["text", 0.5])));
    assert!(
        !is_scored_chunk(&json!(["text", true])),
        "a bool is not a score"
    );
    assert!(
        !is_scored_chunk(&json!(["a", 1, 2])),
        "three members is not a pair"
    );
    assert!(
        !is_scored_chunk(&json!([1, 0.5])),
        "the text must be a string"
    );
    assert!(!is_scored_chunk(&json!("text")));
    assert!(!is_scored_chunk(&json!(null)));

    assert_eq!(
        format_item(&json!(["chunk text", 0.5]), 0),
        "[Chunk 1, score 0.50]\nchunk text"
    );
    assert_eq!(
        format_item(&json!("plain chunk"), 0),
        "[Item 1]\nplain chunk"
    );
    // An unexpected type gets the `[Item N]` header too, as the source renders it.
    assert!(format_item(&json!({"a": 1}), 4).starts_with("[Item 5]"));
}

/// The consolidated header names the level **as the metadata spells it** — the
/// source's f-string coerces, so an integer `3` and the string `"3"` both print
/// as `3`, and a non-numeric value prints as itself.
#[test]
fn the_consolidated_level_is_printed_as_depicted() {
    let with_level = |value: Value| {
        let mut item = ConsolidatedItem::new("summary", BTreeMap::new());
        item.metadata.insert("recursion_level".to_string(), value);
        format_consolidated_item(&item, 0)
    };
    assert_eq!(
        format_consolidated_item(&ConsolidatedItem::new("s", BTreeMap::new()), 0),
        "[Consolidated level 0, item 1]\ns"
    );
    assert_eq!(
        with_level(json!(2)),
        "[Consolidated level 2, item 1]\nsummary"
    );
    assert_eq!(
        with_level(json!("3")),
        "[Consolidated level 3, item 1]\nsummary"
    );
}

// ---------------------------------------------------------------------------
// Extraction
// ---------------------------------------------------------------------------

/// A scripted model.
struct Scripted {
    plain: Result<String, String>,
    json: Result<Value, String>,
    /// Every prompt it was asked, so a test can assert which template was used.
    prompts: std::sync::Mutex<Vec<String>>,
}

impl Scripted {
    fn plain(content: &str) -> Self {
        Scripted {
            plain: Ok(content.to_string()),
            json: Ok(json!({})),
            prompts: std::sync::Mutex::new(Vec::new()),
        }
    }

    fn structured(value: Value) -> Self {
        Scripted {
            plain: Ok(String::new()),
            json: Ok(value),
            prompts: std::sync::Mutex::new(Vec::new()),
        }
    }

    fn asked(&self) -> Vec<String> {
        self.prompts.lock().expect("lock").clone()
    }
}

impl ContextModel for Scripted {
    fn complete(&self, prompt: &str, _t: f64, _m: i64) -> Result<String, String> {
        self.prompts.lock().expect("lock").push(prompt.to_string());
        self.plain.clone()
    }

    fn complete_json(&self, prompt: &str, _t: f64, _m: i64) -> Result<Value, String> {
        self.prompts.lock().expect("lock").push(prompt.to_string());
        self.json.clone()
    }
}

fn templates() -> PromptTemplates {
    PromptTemplates {
        extraction_prompt: "EXTRACT {query} FROM {content}".to_string(),
        consolidation_prompt: "MERGE {query} FROM {content}".to_string(),
    }
}

fn metadata(level: u64) -> BTreeMap<String, Value> {
    let mut map = BTreeMap::new();
    map.insert("recursion_level".to_string(), json!(level));
    map.insert("batch_index".to_string(), json!(7));
    map
}

/// **Level 0 uses the extraction prompt; every level above uses the consolidation
/// prompt**, which asks the model to merge rather than extract.
#[test]
fn the_prompt_depends_on_the_level() {
    let model = Scripted::plain("answer");
    let result = extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "BODY",
            query: "Q",
            batch_metadata: &metadata(0),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: false,
        },
    )
    .expect("extracts");
    assert_eq!(result.content, "answer");
    assert!(
        model.asked()[0].starts_with("EXTRACT"),
        "{:?}",
        model.asked()
    );

    let model = Scripted::plain("answer");
    extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "BODY",
            query: "Q",
            batch_metadata: &metadata(2),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: false,
        },
    )
    .expect("extracts");
    assert!(model.asked()[0].starts_with("MERGE"), "{:?}", model.asked());
}

/// A **plain** answer carries the default confidence, and the batch's index and
/// level are copied onto the result.
#[test]
fn a_plain_answer_carries_the_default_confidence() {
    let model = Scripted::plain("  padded answer  ");
    let result = extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "B",
            query: "Q",
            batch_metadata: &metadata(1),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: false,
        },
    )
    .expect("extracts");
    assert_eq!(result.content, "padded answer", "the answer is trimmed");
    assert_eq!(result.confidence, DEFAULT_EXTRACTION_CONFIDENCE);
    assert_eq!(result.recursion_level, 1);
    assert_eq!(result.batch_index, Some(7));
    // No findings means no `key_findings` key at all.
    assert!(!result.metadata.contains_key("key_findings"));
}

/// Structured output is used **only at level 0**, and it reads the model's own
/// confidence and findings.
#[test]
fn structured_output_is_read_at_level_zero() {
    let model = Scripted::structured(json!({
        "extracted_content": "  the content  ",
        "confidence": 0.42,
        "key_findings": ["one", "two"],
    }));
    let result = extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "B",
            query: "Q",
            batch_metadata: &metadata(0),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: true,
        },
    )
    .expect("extracts");
    assert_eq!(result.content, "the content");
    assert_eq!(result.confidence, 0.42);
    assert_eq!(
        result.metadata.get("key_findings"),
        Some(&json!(["one", "two"]))
    );

    // At level 1 the same flag is ignored: the answer is a plain completion.
    let model = Scripted::plain("merged");
    let result = extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "B",
            query: "Q",
            batch_metadata: &metadata(1),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: true,
        },
    )
    .expect("extracts");
    assert_eq!(result.content, "merged");
}

/// **Content that is not a string is no content, at no confidence** (#570). A
/// `null` was stored as the text `"null"` at the model's confidence, and an
/// object as its JSON, which then fed consolidation as if the model wrote it.
#[test]
fn content_that_is_not_text_is_no_content() {
    for answer in [
        json!({"extracted_content": null, "confidence": 0.8}),
        json!({"extracted_content": {"a": 1}, "confidence": 0.8, "key_findings": ["k"]}),
        json!({"extracted_content": ["x"], "confidence": 0.8}),
        json!({"extracted_content": 5, "confidence": 0.8}),
        json!({"confidence": 0.8}),
    ] {
        let model = Scripted::structured(answer.clone());
        let result = extract_from_batch(
            &model,
            &BatchRequest {
                templates: &templates(),
                batch_content: "B",
                query: "Q",
                batch_metadata: &metadata(0),
                temperature: 0.2,
                max_tokens: 100,
                use_structured_output: true,
            },
        )
        .expect("extracts");
        assert_eq!(result.content, "", "{answer}");
        assert_eq!(result.confidence, 0.0, "{answer}");
        assert!(!result.metadata.contains_key("key_findings"), "{answer}");
    }
}

/// **An unusable confidence falls back to the default, not to zero.** A model that
/// reported `"high"` has not said it is unsure, and recording zero would let
/// `min_confidence_threshold` discard a good extraction for a type error.
#[test]
fn an_unusable_confidence_is_the_default() {
    assert_eq!(read_confidence(&json!({})), DEFAULT_EXTRACTION_CONFIDENCE);
    assert_eq!(
        read_confidence(&json!({"confidence": "high"})),
        DEFAULT_EXTRACTION_CONFIDENCE
    );
    assert_eq!(
        read_confidence(&json!({"confidence": null})),
        DEFAULT_EXTRACTION_CONFIDENCE
    );
    // A reported number is clamped, not discarded.
    assert_eq!(read_confidence(&json!({"confidence": 0.25})), 0.25);
    assert_eq!(read_confidence(&json!({"confidence": 1.5})), 1.0);
    assert_eq!(read_confidence(&json!({"confidence": -0.5})), 0.0);
    // And a numeric string is read, as Python's `float()` reads it.
    assert_eq!(read_confidence(&json!({"confidence": "0.3"})), 0.3);
}

/// A findings list that is **not a list** yields nothing rather than being coerced
/// — the source's `list(...)` over a string would split it into characters, which
/// is a shape no caller asked for.
#[test]
fn findings_must_be_a_list() {
    assert_eq!(read_findings(&json!({"key_findings": ["a", "b"]})).len(), 2);
    assert!(read_findings(&json!({"key_findings": "abc"})).is_empty());
    assert!(read_findings(&json!({"key_findings": null})).is_empty());
    assert!(read_findings(&json!({})).is_empty());
}

/// **A transport failure is an `Err`, not an empty extraction**, so the harness can
/// record it against the batch it came from rather than losing the batch's index.
#[test]
fn a_transport_failure_is_reported() {
    let model = Scripted {
        plain: Err("connection refused".to_string()),
        json: Ok(json!({})),
        prompts: std::sync::Mutex::new(Vec::new()),
    };
    let error = extract_from_batch(
        &model,
        &BatchRequest {
            templates: &templates(),
            batch_content: "B",
            query: "Q",
            batch_metadata: &metadata(0),
            temperature: 0.2,
            max_tokens: 100,
            use_structured_output: false,
        },
    )
    .expect_err("fails");
    assert!(error.contains("connection refused"), "{error}");
}

// ---------------------------------------------------------------------------
// The processor
// ---------------------------------------------------------------------------

/// The map-reduce Python calls `LLMChunkProcessor`: the ported harness bound to
/// a model, which is the half that had no implementation at all.
#[test]
fn the_processor_runs_the_map_reduce_through_the_model() {
    // The default 4,000-character budget, so a 200-character text is one batch
    // and the digest fits: the run completes rather than recursing to the
    // ceiling. The ceiling is exercised by the test below.
    let model = Scripted::plain("a digest");
    let processor = LlmChunkProcessor::new(
        &model,
        templates(),
        ProcessingConfig::default(),
        false,
        0.2,
        100,
    )
    .expect("a valid processor");

    let result = processor.process(&"x".repeat(200), "Q");

    let asked = model.asked();
    assert!(!asked.is_empty(), "the model was never asked");
    assert!(
        result.content().contains("a digest"),
        "the digest is the model's: {:?}",
        result.content()
    );
    assert!(result.is_complete(), "{:?}", result.status);
}

/// **The consolidated level's header reaches the model.** This is the assertion
/// that ties the processor to `ItemRouting`: before the harness routed
/// consolidated items through `format_consolidated_item`, this prompt was the
/// bare digest and the class could not be written at all.
#[test]
fn the_consolidated_level_carries_its_header_into_the_prompt() {
    let model = Scripted::plain("a digest");
    let processor = LlmChunkProcessor::new(
        &model,
        templates(),
        ProcessingConfig::default().with_max_context_chars(40),
        false,
        0.2,
        100,
    )
    .expect("a valid processor");

    let result = processor.process(&"x".repeat(200), "Q");
    assert!(
        result.recursion_levels_used >= 1,
        "the run must recurse for this to mean anything: {result:?}"
    );

    let asked = model.asked();
    assert!(
        asked.iter().any(|prompt| prompt.starts_with("MERGE")),
        "no consolidation prompt was sent: {asked:#?}"
    );
    assert!(
        asked
            .iter()
            .any(|prompt| prompt.contains("[Consolidated level 0, item 1]")),
        "the consolidated header never reached the model: {asked:#?}"
    );
}

/// A scored chunk renders with its score and **keeps it on every piece**, which
/// is what `ConsolidationStrategy::Weighted` sorts on.
#[test]
fn a_scored_chunk_renders_and_splits_with_its_score() {
    let scored = ChunkItem::scored("abcdef", 0.5);
    assert_eq!(scored.render(0), "[Chunk 1, score 0.50]\nabcdef");
    let pieces = scored.split(2, 0).expect("splittable");
    assert!(pieces.len() > 1, "the text must actually split");
    for piece in &pieces {
        assert!(
            piece.render(0).starts_with("[Chunk 1, score 0.50]\n"),
            "a piece lost its score: {:?}",
            piece.render(0)
        );
    }
    assert_eq!(ChunkItem::new("abcdef").render(1), "[Item 2]\nabcdef");
    // The length `split` cuts against is the text's, without the header (#892).
    assert_eq!(scored.content_chars(), Some(6));
    assert_eq!(ChunkItem::new("naïve").content_chars(), Some(5));
}

/// **A transport failure is a `Failed` run naming the stage**, as Python's
/// `RuntimeError(f"LLM extraction failed: {exc}")` is — and the batch that
/// raised is recorded rather than the run silently reporting no output.
#[test]
fn a_model_failure_is_recorded_against_its_batch() {
    let model = Scripted {
        plain: Err("connection refused".to_string()),
        json: Ok(json!({})),
        prompts: std::sync::Mutex::new(Vec::new()),
    };
    let processor = LlmChunkProcessor::new(
        &model,
        templates(),
        ProcessingConfig::default().with_max_context_chars(40),
        false,
        0.2,
        100,
    )
    .expect("a valid processor");

    let error = processor
        .extract_from_batch("BODY", "Q", &metadata(0))
        .expect_err("the failure must surface");
    assert!(
        error
            .to_string()
            .contains("LLM extraction failed: connection refused"),
        "{error}"
    );

    let result = processor.process("some text", "Q");
    assert_eq!(result.status, ProcessingStatus::Failed);
    assert_eq!(result.failed_batches, vec![0]);
    // The model said nothing of a request (#616), so none is claimed.
    let error = result.error.as_deref().expect("a failed run's error");
    assert!(!error.is::<ModelCallError>(), "{error}");
}

/// A model whose every call is refused with HTTP 401 and says so.
struct Refused;

const REFUSAL: RequestFailure = RequestFailure {
    retryable: false,
    status: Some(401),
};

impl ContextModel for Refused {
    fn complete(&self, _prompt: &str, _t: f64, _m: i64) -> Result<String, String> {
        Err("HTTP 401: refused".to_string())
    }

    fn complete_json(&self, _prompt: &str, _t: f64, _m: i64) -> Result<Value, String> {
        Err("HTTP 401: refused".to_string())
    }

    fn last_request_failure(&self) -> Option<RequestFailure> {
        Some(REFUSAL)
    }
}

/// #616: a failed request's own account survives the harness's record, so a
/// caller can tell a refused key from an outage; and under fail-fast the
/// batch's error is kept, not the harness's wrapper.
#[test]
fn a_failed_request_is_kept_as_a_model_call_error() {
    for continue_on_error in [true, false] {
        let processor = LlmChunkProcessor::new(
            &Refused,
            templates(),
            ProcessingConfig::default()
                .with_max_context_chars(40)
                .with_continue_on_error(continue_on_error),
            false,
            0.2,
            100,
        )
        .expect("a valid processor");
        let result = processor.process("some text", "Q");
        assert_eq!(result.status, ProcessingStatus::Failed);
        let error = result
            .error
            .as_deref()
            .and_then(|error| error.downcast_ref::<ModelCallError>())
            .unwrap_or_else(|| panic!("continue_on_error {continue_on_error}: {:?}", result.error));
        assert_eq!(error.request, REFUSAL);
        assert_eq!(error.message, "LLM extraction failed: HTTP 401: refused");
    }
}

/// A template edited to lose a placeholder is refused at construction, naming
/// which parameter is short — Python's `ValueError`. The constructor takes the
/// configuration too, so an invalid one is refused the same way rather than
/// producing a processor whose every run fails the same unusual way.
#[test]
fn a_short_template_or_a_bad_configuration_is_refused_at_construction() {
    let model = Scripted::plain("x");
    let short = PromptTemplates {
        extraction_prompt: "no placeholders".to_string(),
        consolidation_prompt: "{query} {content}".to_string(),
    };
    let error = LlmChunkProcessor::new(&model, short, ProcessingConfig::default(), false, 0.2, 100)
        .expect_err("a short template is refused");
    assert!(error.contains("extraction_prompt"), "{error}");

    let error = LlmChunkProcessor::new(
        &model,
        templates(),
        ProcessingConfig::default().with_min_confidence_threshold(2.0),
        false,
        0.2,
        100,
    )
    .expect_err("an out-of-range threshold is refused");
    assert!(
        error.contains("confidence") || error.contains("2"),
        "{error}"
    );
}
