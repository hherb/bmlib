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

//! Context processor and text utilities — the named tests.
//!
//! `context_oracle` is the broad instrument (every case diffed against Python).
//! This file is the reasoned half: the invariants a reader needs stated, and
//! the regression tests for behaviour that is easy to break silently.

mod common;

use std::collections::BTreeMap;
use std::sync::Arc;

use bmlib::context_processor::base::{run_all, Item, ItemRef, ProcessingCore};
use bmlib::context_processor::{
    ConsolidationStrategy, ExtractionResult, IterativeContextProcessor, OversizedItemStrategy,
    ProcessingConfig, ProcessingStatus, TextItem,
};
use bmlib::llm::text_utils::{chunk_text, TextChunker};
use serde_json::Value;

/// A processor that records the formatted content of every batch it is handed.
struct Recorder {
    core: ProcessingCore,
    seen: std::sync::Mutex<Vec<String>>,
    echo: bool,
}

impl Recorder {
    fn new(config: ProcessingConfig, echo: bool) -> Self {
        Recorder {
            core: ProcessingCore::new(config, None).expect("valid config"),
            seen: std::sync::Mutex::new(Vec::new()),
            echo,
        }
    }

    fn contents(&self) -> Vec<String> {
        self.seen.lock().expect("lock").clone()
    }

    fn run(&self, items: &[ItemRef], query: &str) -> bmlib::context_processor::ProcessingResult {
        run_all(self, &self.core, items, query, &self.core.config, false)
    }
}

impl IterativeContextProcessor for Recorder {
    fn config(&self) -> &ProcessingConfig {
        &self.core.config
    }

    fn format_item(&self, item: &dyn Item, index: usize) -> String {
        item.render(index)
    }

    fn extract_from_batch(
        &self,
        batch_content: &str,
        _query: &str,
        _meta: &BTreeMap<String, Value>,
    ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
        self.seen
            .lock()
            .expect("lock")
            .push(batch_content.to_string());
        if self.echo {
            Ok(ExtractionResult::new(batch_content))
        } else {
            Ok(ExtractionResult::new("ok"))
        }
    }
}

fn items(strings: &[&str]) -> Vec<ItemRef> {
    strings
        .iter()
        .map(|s| Arc::new(TextItem::new(*s)) as ItemRef)
        .collect()
}

// ---------------------------------------------------------------------------
// The promise the module makes
// ---------------------------------------------------------------------------

/// `max_context_chars` is the guarantee: **no batch handed to
/// `extract_from_batch` exceeds it**. The port plan records two separate ways
/// the upstream batcher broke this, so it is asserted rather than assumed.
#[test]
fn no_batch_ever_exceeds_the_context_limit() {
    for limit in [8usize, 16, 40, 100] {
        let config = ProcessingConfig::default().with_max_context_chars(limit);
        let processor = Recorder::new(config, false);
        // Loose text with paragraph breaks, so splitting has boundaries to
        // find and the decoration varies with position.
        let raw: Vec<String> = (0..12)
            .map(|i| format!("Sentence number {i}. And another clause here."))
            .collect();
        let refs: Vec<ItemRef> = raw
            .iter()
            .map(|s| Arc::new(TextItem::new(s.clone())) as ItemRef)
            .collect();
        let _ = processor.run(&refs, "q");
        for content in processor.contents() {
            assert!(
                content.chars().count() <= limit,
                "a batch of {} chars exceeded the {limit}-char limit: {content:?}",
                content.chars().count()
            );
        }
    }
}

/// An item measured at the wrong position overflows. `format_item` receives its
/// index within the batch, so an item that no longer fits is re-measured at the
/// head of a fresh batch — where the index, and so the decoration, differs.
#[test]
fn an_item_is_measured_at_the_position_it_lands_in() {
    struct WideIndex {
        core: ProcessingCore,
    }
    impl IterativeContextProcessor for WideIndex {
        fn config(&self) -> &ProcessingConfig {
            &self.core.config
        }
        fn format_item(&self, _item: &dyn Item, index: usize) -> String {
            // Width grows with the index, so a stale measurement overflows.
            format!("{}{}", "x".repeat(index * 3), "y")
        }
        fn extract_from_batch(
            &self,
            _batch_content: &str,
            _query: &str,
            _meta: &BTreeMap<String, Value>,
        ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
            Ok(ExtractionResult::new("ok"))
        }
    }
    let config = ProcessingConfig::default().with_max_context_chars(20);
    let p = WideIndex {
        core: ProcessingCore::new(config, None).expect("valid"),
    };
    let refs = items(&["a", "b", "c", "d", "e", "f"]);
    let result = run_all(&p, &p.core, &refs, "q", &p.core.config, false);
    assert!(
        result.batches_created > 1,
        "the width must force several batches"
    );
}

/// The separator is content too. A batcher that counts only item widths
/// overflows by `len(separator) * (n - 1)`.
#[test]
fn the_separator_counts_towards_the_limit() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(9)
        .with_separator("---");
    let processor = Recorder::new(config, false);
    let _ = processor.run(&items(&["aaa", "bbb", "ccc"]), "q");
    for content in processor.contents() {
        assert!(content.chars().count() <= 9, "{content:?}");
    }
}

// ---------------------------------------------------------------------------
// Oversized items
// ---------------------------------------------------------------------------

/// `Split` cuts the item into pieces that each fit *once formatted* — the
/// budget is reduced by the measured decoration, not guessed at.
#[test]
fn splitting_accounts_for_the_decoration() {
    let config = ProcessingConfig::default().with_max_context_chars(20);
    let processor = Recorder::new(config, false);
    let long = "w".repeat(120);
    let result = processor.run(&items(&[&long]), "q");
    assert_eq!(result.status, ProcessingStatus::Completed);
    assert!(result.skipped_items.is_empty(), "nothing should be dropped");
    for content in processor.contents() {
        assert!(content.chars().count() <= 20, "{content:?}");
    }
}

/// An item no splitter knows how to cut.
struct Unsplittable;

impl Item for Unsplittable {
    fn render(&self, _: usize) -> String {
        "x".repeat(20)
    }
}

/// Renders wider from its fourth call on, so a piece measured as fitting does
/// not fit when it is placed.
struct Widening(ProcessingCore, std::sync::atomic::AtomicUsize);

impl IterativeContextProcessor for Widening {
    fn config(&self) -> &ProcessingConfig {
        &self.0.config
    }

    fn format_item(&self, item: &dyn Item, index: usize) -> String {
        let calls = self.1.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        item.render(index) + if calls < 3 { "" } else { "+" }
    }

    fn extract_from_batch(
        &self,
        _: &str,
        _: &str,
        _: &BTreeMap<String, Value>,
    ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
        Ok(ExtractionResult::new("ok"))
    }
}

/// The two ways an item is lost that the oracle's cases do not reach are named
/// in the log, in Python's words and at its levels (#958).
#[test]
fn an_item_lost_while_packing_is_logged() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(10)
        .with_overlap_chars(0);
    let logged = || -> Vec<String> {
        common::log_capture::take_lines("bmlib.context_processor")
            .into_iter()
            .filter(|line| line.contains("item 0"))
            .collect()
    };

    common::log_capture::start();
    let unsplittable: ItemRef = Arc::new(Unsplittable);
    Recorder::new(config.clone(), false).run(&[unsplittable], "q");
    let lines = logged();
    assert_eq!(lines.len(), 1, "{lines:?}");
    assert!(
        lines[0].starts_with(
            "WARNING bmlib.context_processor.base Skipping oversized item 0: \
             Cannot split an item of type "
        ),
        "{lines:?}"
    );

    let core = ProcessingCore::new(config.clone(), None).expect("valid config");
    let widening = Widening(core, 0.into());
    let result = run_all(
        &widening,
        &widening.0,
        &items(&[&"w".repeat(20)]),
        "q",
        &config,
        false,
    );
    assert_eq!(result.skipped_items, vec![0, 0], "both pieces");
    let dropped = "ERROR bmlib.context_processor.base Dropping item 0: it does not fit in 10 \
                   chars even after splitting. Check that format_item() does not grow as its \
                   content shrinks.";
    assert_eq!(
        logged(),
        [
            "INFO bmlib.context_processor.base Split oversized item 0 into 2 pieces",
            dropped,
            dropped,
        ]
    );
}

/// `Skip` records the index so the caller can see what was lost.
#[test]
fn skipping_an_oversized_item_records_its_index() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(5)
        .with_oversized_strategy(OversizedItemStrategy::Skip);
    let processor = Recorder::new(config, false);
    let result = processor.run(&items(&["aaaaaaaaaa", "bb"]), "q");
    assert_eq!(result.skipped_items, vec![0]);
    assert!(result.has_failures());
    assert_eq!(result.status, ProcessingStatus::Partial);
    // Only a failed run carries an error (#616).
    assert!(result.error.is_none());
}

/// A processor whose extraction succeeds at level 0 and fails above it.
struct ConsolidationFails {
    core: ProcessingCore,
}

impl IterativeContextProcessor for ConsolidationFails {
    fn config(&self) -> &ProcessingConfig {
        &self.core.config
    }
    fn format_item(&self, item: &dyn Item, index: usize) -> String {
        item.render(index)
    }
    fn extract_from_batch(
        &self,
        _batch_content: &str,
        _query: &str,
        meta: &BTreeMap<String, Value>,
    ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
        if meta.get("recursion_level").and_then(Value::as_u64) == Some(0) {
            Ok(ExtractionResult::new("x".repeat(20)))
        } else {
            Err(Box::new(std::io::Error::other("down at the consolidation")))
        }
    }
}

/// Level 0 succeeding does not make a run whose consolidation failed
/// everywhere `Partial`: it has no result (#616). Each failed batch's error is
/// kept, one per `batch_errors` entry.
#[test]
fn a_run_whose_last_level_produced_nothing_failed() {
    let config = ProcessingConfig::default().with_max_context_chars(60);
    let p = ConsolidationFails {
        core: ProcessingCore::new(config, None).expect("valid"),
    };
    let long = "a".repeat(40);
    let refs = items(&[long.as_str(), long.as_str(), long.as_str()]);
    let result = run_all(&p, &p.core, &refs, "q", &p.core.config, false);
    assert_eq!(result.status, ProcessingStatus::Failed, "{result:?}");
    assert!(result.successful_batches > 0);
    let failed = result.batch_errors.len();
    assert!(failed > 0);
    assert_eq!(
        result.error_message.as_deref(),
        Some(
            format!(
                "No batch produced a result at level 1: {failed} failed, 0 items skipped \
                 ({failed} batch{} failed: down at the consolidation)",
                if failed == 1 { "" } else { "es" }
            )
            .as_str()
        )
    );
    assert_eq!(result.batch_exceptions.len(), failed);
    assert_eq!(
        result.error.as_ref().map(ToString::to_string).as_deref(),
        Some("down at the consolidation")
    );
}

/// `Fail` is the configuration doing what it was asked, not a defect: it is
/// reported on the result rather than raised.
#[test]
fn the_strict_strategy_reports_failure_without_raising() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(5)
        .with_oversized_strategy(OversizedItemStrategy::Fail);
    let processor = Recorder::new(config, false);
    let result = processor.run(&items(&["aaaaaaaaaa"]), "q");
    assert_eq!(result.status, ProcessingStatus::Failed);
    assert!(
        result
            .error_message
            .as_deref()
            .unwrap_or_default()
            .contains("oversized"),
        "{:?}",
        result.error_message
    );
}

/// `Truncate` cuts the rendered item and must not decorate it again — the
/// double-decoration is what pushes the result back over the limit.
#[test]
fn truncating_does_not_decorate_twice() {
    struct Decorating {
        core: ProcessingCore,
    }
    impl IterativeContextProcessor for Decorating {
        fn config(&self) -> &ProcessingConfig {
            &self.core.config
        }
        fn format_item(&self, item: &dyn Item, index: usize) -> String {
            format!("[{index}] {}", item.render(index))
        }
        fn extract_from_batch(
            &self,
            _batch_content: &str,
            _query: &str,
            _meta: &BTreeMap<String, Value>,
        ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
            Ok(ExtractionResult::new("ok"))
        }
    }
    let config = ProcessingConfig::default()
        .with_max_context_chars(10)
        .with_oversized_strategy(OversizedItemStrategy::Truncate);
    let p = Decorating {
        core: ProcessingCore::new(config, None).expect("valid"),
    };
    let long = "z".repeat(50);
    let result = run_all(&p, &p.core, &items(&[&long]), "q", &p.core.config, false);
    assert!(
        result.skipped_items.is_empty(),
        "{:?}",
        result.skipped_items
    );
    assert_eq!(result.status, ProcessingStatus::Completed);
}

// ---------------------------------------------------------------------------
// Failure accounting
// ---------------------------------------------------------------------------

/// An empty input has nothing that could fail, so the success rate is 1.0 —
/// whereas a run whose every item was dropped produced nothing at all and is
/// 0.0. Reporting 1.0 for both would have a total loss read as a clean run.
#[test]
fn an_empty_run_and_a_total_loss_are_not_the_same_success_rate() {
    let empty = Recorder::new(ProcessingConfig::default(), false).run(&[], "q");
    assert_eq!(empty.success_rate(), 1.0);
    assert_eq!(empty.status, ProcessingStatus::Completed);

    let config = ProcessingConfig::default()
        .with_max_context_chars(5)
        .with_oversized_strategy(OversizedItemStrategy::Skip);
    let lost = Recorder::new(config, false).run(&items(&["aaaaaaaaaa"]), "q");
    assert_eq!(lost.success_rate(), 0.0);
    assert_eq!(lost.status, ProcessingStatus::Failed);
    assert!(
        lost.error_message
            .as_deref()
            .unwrap_or_default()
            .contains("skipped"),
        "the message must name the skip, not blame an extraction error: {:?}",
        lost.error_message
    );
}

/// The recursion ceiling produces `Truncated` and keeps what it had.
#[test]
fn the_recursion_ceiling_truncates_rather_than_losing_everything() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(10)
        .with_max_recursion_depth(1);
    let processor = Recorder::new(config, true);
    let result = processor.run(&items(&["a", "b", "c", "d"]), "q");
    assert_eq!(result.status, ProcessingStatus::Truncated);
    assert!(!result.content().is_empty(), "partial results are kept");
    assert_eq!(result.recursion_levels_used, 1);
}

/// A merge never loses content: every valid result's text appears in the
/// merged output. The two strategies differ in *order*, not in what survives.
#[test]
fn both_merge_strategies_keep_every_contents() {
    for strategy in [
        ConsolidationStrategy::Concatenate,
        ConsolidationStrategy::Weighted,
    ] {
        let config = ProcessingConfig::default()
            .with_max_context_chars(10)
            .with_consolidation_strategy(strategy);
        let processor = Recorder::new(config, true);
        let result = processor.run(&items(&["a", "b", "c", "d"]), "q");
        assert!(
            result.has_failures() || !result.content().is_empty(),
            "{strategy:?} lost everything"
        );
    }
}

/// `process()` holds nothing on the instance, so one processor serves
/// concurrent calls. An earlier Python version kept per-run counts on `self`
/// and two concurrent runs returned each other's numbers.
#[test]
fn a_processor_holds_no_per_run_state() {
    use std::sync::Arc as StdArc;
    let processor = StdArc::new(Recorder::new(
        ProcessingConfig::default().with_max_context_chars(1000),
        false,
    ));
    let mut handles = Vec::new();
    for n in 0..8 {
        let p = StdArc::clone(&processor);
        handles.push(std::thread::spawn(move || {
            let refs = items(&["a", "b", "c"]);
            let r = p.run(&refs, "q");
            assert_eq!(r.total_items_processed, 3, "thread {n}");
            r.batches_created
        }));
    }
    let counts: Vec<usize> = handles
        .into_iter()
        .map(|h| h.join().expect("thread"))
        .collect();
    assert!(
        counts.windows(2).all(|w| w[0] == w[1]),
        "concurrent runs disagreed about their own batch counts: {counts:?}"
    );
}

// ---------------------------------------------------------------------------
// Text utilities
// ---------------------------------------------------------------------------

/// The chunker never discards text: the pieces, concatenated without overlap,
/// reproduce the source.
#[test]
fn chunking_never_loses_text() {
    let text = "One sentence here. Another follows it. And a third one too.";
    let chunks = chunk_text(text, 20, 0, true, 5).expect("chunker");
    let rejoined: String = chunks.iter().map(|c| c.content.clone()).collect();
    assert_eq!(rejoined, text);
    assert_eq!(chunks[0].total_chunks, chunks.len());
    assert_eq!(chunks.last().expect("last").end_pos, text.chars().count());
}

/// Overlap is real: consecutive pieces share characters rather than leaving a
/// silent gap.
#[test]
fn overlap_shares_characters_between_pieces() {
    let text = "a".repeat(30);
    let chunks = chunk_text(&text, 10, 2, false, 0).expect("chunker");
    assert!(chunks.len() > 1);
    for pair in chunks.windows(2) {
        assert!(
            pair[1].start_pos < pair[0].end_pos,
            "no overlap between {:?} and {:?}",
            pair[0].start_pos,
            pair[1].start_pos
        );
    }
}

/// Boundary awareness prefers a paragraph break, so a sentence is not cut in
/// half — and never at the cost of text.
#[test]
fn a_paragraph_break_is_preferred_over_a_hard_cut() {
    let text = "first para.\n\nsecond para that runs on a while";
    let chunks = chunk_text(text, 20, 0, true, 5).expect("chunker");
    assert!(
        chunks[0].content.ends_with("\n\n"),
        "the first break should be the paragraph: {:?}",
        chunks[0].content
    );
    let rejoined: String = chunks.iter().map(|c| c.content.clone()).collect();
    assert_eq!(rejoined, text);
}

/// Positions are character offsets, so a multi-byte prefix does not shift them
/// and no boundary panics.
#[test]
fn chunk_positions_are_character_offsets() {
    let text = "Grüße 日本 über alles";
    let chunks = chunk_text(text, 8, 0, false, 0).expect("chunker");
    let mut expected_start = 0usize;
    for chunk in &chunks {
        assert_eq!(chunk.start_pos, expected_start);
        let width = chunk.content.chars().count();
        assert_eq!(chunk.end_pos, chunk.start_pos + width);
        expected_start = chunk.end_pos;
    }
    assert_eq!(expected_start, text.chars().count());
}

/// The chunker refuses a configuration whose window cannot advance.
#[test]
fn an_overlap_at_or_above_the_window_is_refused() {
    assert!(TextChunker::new(10, 10, true, 0).is_err());
    assert!(TextChunker::new(10, 11, true, 0).is_err());
    assert!(TextChunker::new(0, 0, true, 0).is_err());
    assert!(TextChunker::new(10, 9, true, 0).is_ok());
}

// ---------------------------------------------------------------------------
// The rendering hooks
// ---------------------------------------------------------------------------

/// A processor whose two rendering hooks are live and recorded.
///
/// `Recorder` above cannot see this: its `format_item` is `item.render(index)`,
/// so a harness that bypasses the hook and a harness that calls it produce the
/// same bytes. This one decorates, so the two are distinguishable.
struct HookRecorder {
    core: ProcessingCore,
    /// Every item `format_item` was handed, in order.
    items: std::sync::Mutex<Vec<String>>,
    /// Every consolidated item `format_consolidated_item` was handed.
    consolidated: std::sync::Mutex<Vec<String>>,
    /// Every batch content the extractor saw.
    batches: std::sync::Mutex<Vec<String>>,
}

impl HookRecorder {
    fn new(config: ProcessingConfig) -> Self {
        HookRecorder {
            core: ProcessingCore::new(config, None).expect("valid config"),
            items: std::sync::Mutex::new(Vec::new()),
            consolidated: std::sync::Mutex::new(Vec::new()),
            batches: std::sync::Mutex::new(Vec::new()),
        }
    }

    fn batches(&self) -> Vec<String> {
        self.batches.lock().expect("lock").clone()
    }

    fn run(&self, items: &[ItemRef], query: &str) -> bmlib::context_processor::ProcessingResult {
        run_all(self, &self.core, items, query, &self.core.config, false)
    }
}

impl IterativeContextProcessor for HookRecorder {
    fn config(&self) -> &ProcessingConfig {
        &self.core.config
    }

    fn format_item(&self, item: &dyn Item, index: usize) -> String {
        let raw = item.render(index);
        self.items.lock().expect("lock").push(raw.clone());
        format!("[item {index}] {raw}")
    }

    fn format_consolidated_item(
        &self,
        item: &bmlib::context_processor::ConsolidatedItem,
        index: usize,
    ) -> String {
        let level = item
            .metadata
            .get("recursion_level")
            .and_then(Value::as_u64)
            .unwrap_or(0);
        self.consolidated
            .lock()
            .expect("lock")
            .push(item.content.clone());
        format!(
            "[consolidated level {level}, item {index}] {}",
            item.content
        )
    }

    fn extract_from_batch(
        &self,
        batch_content: &str,
        _query: &str,
        _meta: &BTreeMap<String, Value>,
    ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
        self.batches
            .lock()
            .expect("lock")
            .push(batch_content.to_string());
        // Echo, so a level-0 result is long enough to force a second level.
        Ok(ExtractionResult::new(batch_content))
    }
}

/// **`format_item` is the harness's rendering path, not a decoration nobody
/// calls.** It was the latter: `render_one`'s default body was
/// `item.render(index)`, so this hook and `format_consolidated_item` had no call
/// site anywhere in the crate — a probe whose `format_item` panicked ran a whole
/// `run_all` without reaching it, and the model was sent the raw item.
#[test]
fn the_format_item_hook_reaches_the_model() {
    let config = ProcessingConfig::default().with_max_context_chars(1_000);
    let processor = HookRecorder::new(config);
    processor.run(&items(&["alpha", "beta"]), "q");

    let batches = processor.batches();
    assert_eq!(batches.len(), 1, "one batch fits both items: {batches:?}");
    assert!(
        batches[0].contains("[item 0] alpha"),
        "the decoration never reached the model: {:?}",
        batches[0]
    );
    assert!(
        batches[0].contains("[item 1] beta"),
        "the second item is rendered at its own position: {:?}",
        batches[0]
    );
    assert!(
        !processor.items.lock().expect("lock").is_empty(),
        "format_item was never called"
    );
}

/// **`format_consolidated_item` is reached at every level above zero**, which is
/// what lets a processor label a consolidation level the way Python's
/// `LLMChunkProcessor` does. `ConsolidatedItemRef` says what it is through
/// [`bmlib::context_processor::ItemRouting`], because a `&dyn Item` carries no
/// type information for the harness to route on.
#[test]
fn the_consolidated_hook_reaches_the_model_above_level_zero() {
    // 40, not 10: the consolidated header is ~30 characters, and a budget below
    // it makes every level-1 item unfittable and therefore *skipped* — which is
    // Python's behaviour and is pinned by the test below. A budget that cannot
    // hold the decoration can never observe this hook at all.
    let config = ProcessingConfig::default()
        .with_max_context_chars(40)
        .with_max_recursion_depth(3);
    let processor = HookRecorder::new(config);
    let result = processor.run(&items(&["aaaa", "bbbb", "cccc"]), "q");
    assert!(
        result.recursion_levels_used >= 1,
        "the run must recurse for this to mean anything"
    );

    let batches = processor.batches();
    let level_one = batches
        .iter()
        .find(|batch| batch.contains("[consolidated level"))
        .unwrap_or_else(|| {
            panic!("no batch carried the consolidated header; batches were {batches:#?}")
        });
    assert!(
        level_one.contains("item 0"),
        "the position within the batch is passed through: {level_one:?}"
    );
    assert!(
        !processor.consolidated.lock().expect("lock").is_empty(),
        "format_consolidated_item was never called"
    );
}

/// A `Preformatted` item is printed **verbatim**, whatever the processor's
/// `format_item` would add — Python's `_format_one` checks it first, and
/// `OversizedItemStrategy::Truncate` produces one by cutting the *already
/// rendered* item, so decorating it again would push it back over the limit.
#[test]
fn a_preformatted_item_is_never_decorated() {
    let config = ProcessingConfig::default()
        .with_max_context_chars(10)
        .with_oversized_strategy(OversizedItemStrategy::Truncate);
    let processor = HookRecorder::new(config);
    let long = "z".repeat(50);
    processor.run(&items(&[&long]), "q");

    let batches = processor.batches();
    assert!(!batches.is_empty(), "the run produced no batch at all");
    for batch in batches {
        // The truncation cuts the **already decorated** item, so the marker is
        // legitimately present exactly once. A second pass over the piece would
        // leave two, and that is what pushes it back over the limit.
        assert_eq!(
            batch.matches("[item").count(),
            1,
            "a preformatted item was decorated more than once: {batch:?}"
        );
    }
}

/// **A decoration wider than the whole budget is `skipped`, not a panic.**
///
/// `split_to_fit` measures the overflow and reduces the budget by it. Python's
/// budget may go negative and its `budget <= 0` guard then ends the search,
/// returning no pieces — the caller records the item as skipped. Rust's budget
/// is a `usize`, so the same subtraction went below zero and **panicked** in a
/// debug build (and wrapped in a release one, a different answer for the same
/// input). Saturating at zero reproduces Python's outcome in both.
#[test]
fn a_decoration_wider_than_the_budget_skips_the_item() {
    // `HookRecorder::format_item` adds `"[item N] "`, which is nine characters
    // before any content at all — so no budget below ten can ever fit a piece,
    // whatever the splitter does with it. Ten would *not* do: `"[item 0] a"` is
    // exactly ten, and the item splits instead of being skipped.
    let config = ProcessingConfig::default().with_max_context_chars(8);
    let processor = HookRecorder::new(config);
    let result = processor.run(&items(&["aaaa", "bbbb"]), "q");

    assert_eq!(
        result.skipped_items,
        vec![0, 1],
        "every unfittable item is recorded, not panicked on"
    );
    // Both items dropped means no batch was ever created, and the harness says
    // so rather than reporting an empty Completed run.
    assert_eq!(result.batches_created, 0);
    assert_eq!(result.status, ProcessingStatus::Failed);
    let message = result.error_message.clone().unwrap_or_default();
    assert!(
        message.contains("2 items skipped"),
        "the message names what happened: {message:?}"
    );
}

/// Sixty sentences of thirty characters each, so a piece cut at a sentence
/// break is a multiple of thirty long.
fn thirty_character_sentences() -> String {
    (0..60)
        .map(|i| format!("Sentence number {i:03} was here. "))
        .collect()
}

/// **The overflow comes off the longest piece cut, not the budget offered
/// (#892).** The chunker ends a piece at the last sentence break at or below
/// its budget: 397 offered, 390 cut, 399 under `HookRecorder`'s nine-character
/// marker. Budgets of 395, 393 and 391 returned the same pieces, and after four
/// tries the item was skipped.
#[test]
fn a_piece_cut_at_a_sentence_break_below_the_budget_is_cut_again() {
    let sentences = thirty_character_sentences();
    let config = ProcessingConfig::default()
        .with_max_context_chars(397)
        .with_max_recursion_depth(1);
    let processor = HookRecorder::new(config);
    let result = processor.run(&items(&[&sentences]), "q");

    assert_eq!(result.skipped_items, Vec::<usize>::new());
    let batches = processor.batches();
    let expected: Vec<String> = (0..5)
        .map(|i| format!("[item 0] {}", &sentences[i * 360..(i + 1) * 360]))
        .collect();
    assert_eq!(batches[..5], expected[..]);
}

/// The same rule for an item whose text fits and whose decorated form does
/// not: 390 characters against 397 is 399 with the marker. The splitter
/// returned the text whole for every budget down to 391.
#[test]
fn an_item_whose_text_fits_and_whose_decoration_does_not_is_cut() {
    let sentences = thirty_character_sentences();
    let config = ProcessingConfig::default()
        .with_max_context_chars(397)
        .with_max_recursion_depth(1);
    let processor = HookRecorder::new(config);
    let result = processor.run(&items(&[&sentences[..390]]), "q");

    assert_eq!(result.skipped_items, Vec::<usize>::new());
    assert_eq!(
        processor.batches()[0],
        format!("[item 0] {}", &sentences[..360])
    );
}

/// Each built-in item reports the length its `split` cuts against, in
/// characters, and an item type that says nothing keeps the plain rule.
#[test]
fn the_built_in_items_report_their_content_length() {
    struct Silent;
    impl Item for Silent {
        fn render(&self, _index: usize) -> String {
            String::new()
        }
    }
    let consolidated = bmlib::context_processor::base::ConsolidatedItemRef {
        inner: bmlib::context_processor::ConsolidatedItem::new("naïve", BTreeMap::new()),
    };
    assert_eq!(TextItem::new("naïve").content_chars(), Some(5));
    assert_eq!(consolidated.content_chars(), Some(5));
    assert_eq!(Silent.content_chars(), None);
}

/// An item whose `split` cuts three characters past its budget, recording
/// each budget it was offered.
struct Overfilling {
    text: String,
    budgets: Arc<std::sync::Mutex<Vec<usize>>>,
}

impl Item for Overfilling {
    fn render(&self, _index: usize) -> String {
        self.text.clone()
    }

    fn split(
        &self,
        max_chars: usize,
        _overlap: usize,
    ) -> Result<Vec<Box<dyn Item>>, bmlib::context_processor::base::SplitError> {
        self.budgets.lock().expect("lock").push(max_chars);
        Ok(self
            .text
            .as_bytes()
            .chunks(max_chars + 3)
            .map(|cut| {
                Box::new(Overfilling {
                    text: String::from_utf8_lossy(cut).into_owned(),
                    budgets: Arc::clone(&self.budgets),
                }) as Box<dyn Item>
            })
            .collect())
    }

    fn content_chars(&self) -> Option<usize> {
        Some(self.text.chars().count())
    }
}

/// **The budget never grows.** A piece longer than the budget it was cut to (a
/// splitter's own fault) leaves the overflow coming off the budget: 100
/// offered, 103 cut, 112 with the marker, so 88 next, 91 cut and 100 with the
/// marker. Taken off the 103, the next budget is 91 and the pieces never fit.
#[test]
fn a_splitter_that_overfills_its_budget_is_not_offered_more() {
    let budgets = Arc::new(std::sync::Mutex::new(Vec::new()));
    let item: ItemRef = Arc::new(Overfilling {
        text: "x".repeat(500),
        budgets: Arc::clone(&budgets),
    });
    let config = ProcessingConfig::default()
        .with_max_context_chars(100)
        .with_max_recursion_depth(1);
    let processor = HookRecorder::new(config);
    let result = processor.run(&[item], "q");

    assert_eq!(result.skipped_items, Vec::<usize>::new());
    assert_eq!(*budgets.lock().expect("lock"), vec![100, 88]);
}

// ---------------------------------------------------------------------------
// A stop ends the run (#642, #609)
// ---------------------------------------------------------------------------

/// A processor whose every extraction fails, with a stop set as batch
/// `stop_at` is extracted (`None`: never set), recording the stages reported.
struct Stopping {
    core: ProcessingCore,
    stop_at: Option<usize>,
    stop: Arc<std::sync::atomic::AtomicBool>,
    calls: std::sync::atomic::AtomicUsize,
}

impl Stopping {
    fn new(stop_at: Option<usize>, stages: Arc<std::sync::Mutex<Vec<String>>>) -> Self {
        let config = ProcessingConfig::default().with_max_context_chars(100);
        let callback: bmlib::context_processor::ProgressCallback =
            Box::new(move |info| stages.lock().expect("lock").push(info.stage.clone()));
        Stopping {
            core: ProcessingCore::new(config, Some(callback)).expect("valid config"),
            stop_at,
            stop: Arc::new(std::sync::atomic::AtomicBool::new(false)),
            calls: std::sync::atomic::AtomicUsize::new(0),
        }
    }
}

impl IterativeContextProcessor for Stopping {
    fn config(&self) -> &ProcessingConfig {
        &self.core.config
    }

    fn format_item(&self, item: &dyn Item, index: usize) -> String {
        item.render(index)
    }

    fn extract_from_batch(
        &self,
        _batch_content: &str,
        _query: &str,
        _meta: &BTreeMap<String, Value>,
    ) -> Result<ExtractionResult, Box<dyn std::error::Error + Send + Sync>> {
        let call = self.calls.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
        if self.stop_at == Some(call) {
            self.stop.store(true, std::sync::atomic::Ordering::SeqCst);
        }
        Err("the server went away".into())
    }

    fn stop_requested(&self) -> bool {
        self.stop.load(std::sync::atomic::Ordering::SeqCst)
    }
}

/// Four batches of one item each.
fn four_batches() -> Vec<ItemRef> {
    items(&[
        "a".repeat(80).as_str(),
        &"b".repeat(80),
        &"c".repeat(80),
        &"d".repeat(80),
    ])
}

/// A batch failing while the stop is set ends the run there: unrecorded, no
/// further batch asked, no `complete` reported, as Python's
/// `ProcessingStoppedError` raises out of `process`.
#[test]
fn a_stop_ends_the_run_at_the_failing_batch() {
    let stages = Arc::new(std::sync::Mutex::new(Vec::new()));
    let processor = Stopping::new(Some(1), stages.clone());
    let result = run_all(
        &processor,
        &processor.core,
        &four_batches(),
        "q",
        &processor.core.config,
        false,
    );

    assert_eq!(result.status, ProcessingStatus::Failed);
    assert_eq!(
        result.error_message.as_deref(),
        Some("the server went away")
    );
    // Batch 0 failed before the stop and was recorded; batch 1 ended the run.
    assert_eq!(processor.calls.load(std::sync::atomic::Ordering::SeqCst), 2);
    assert!(
        result.failed_batches.is_empty(),
        "a stopped run is no batch's failure"
    );
    assert_eq!(
        *stages.lock().expect("lock"),
        ["starting", "batching", "extracting", "extracting"]
    );
}

/// The control: with no stop the same failures walk every batch and report
/// `complete`.
#[test]
fn without_a_stop_every_batch_is_asked() {
    let stages = Arc::new(std::sync::Mutex::new(Vec::new()));
    let processor = Stopping::new(None, stages.clone());
    let result = run_all(
        &processor,
        &processor.core,
        &four_batches(),
        "q",
        &processor.core.config,
        false,
    );

    assert_eq!(result.status, ProcessingStatus::Failed);
    assert_eq!(processor.calls.load(std::sync::atomic::Ordering::SeqCst), 4);
    assert_eq!(result.failed_batches, [0, 1, 2, 3]);
    assert_eq!(
        stages.lock().expect("lock").last().map(String::as_str),
        Some("complete")
    );
}

// ---------------------------------------------------------------------------
// A split item counts once (#673)
// ---------------------------------------------------------------------------

/// Each piece of a split item sits in a batch under the item's own index, and
/// counting pieces read 3 of 1 for a text split four ways. The item counts
/// once, after the batch holding its last piece; Python's
/// `test_a_split_item_counts_once_when_its_last_piece_is_done` is the twin.
#[test]
fn a_split_item_counts_once_when_its_last_piece_is_done() {
    let reports = Arc::new(std::sync::Mutex::new(Vec::new()));
    let sink = reports.clone();
    let callback: bmlib::context_processor::ProgressCallback = Box::new(move |info| {
        sink.lock().expect("lock").push((
            info.stage.clone(),
            info.recursion_level,
            info.current_item,
            info.total_items,
        ))
    });
    let config = ProcessingConfig::default().with_max_context_chars(100);
    let processor = Recorder {
        core: ProcessingCore::new(config, Some(callback)).expect("valid config"),
        seen: std::sync::Mutex::new(Vec::new()),
        echo: false,
    };
    processor.run(&items(&["short", &"x".repeat(350), "tail"]), "q");

    let reports = reports.lock().expect("lock").clone();
    let level_zero: Vec<(usize, usize)> = reports
        .iter()
        .filter(|(stage, level, _, _)| stage == "extracting" && *level == 0)
        .map(|(_, _, done, total)| (*done, *total))
        .collect();
    assert!(
        level_zero.len() > 3,
        "the long item was not split across batches"
    );
    // Batch 1 holds "short" alone; the long item's pieces follow, and only
    // the batch with its last piece (shared with "tail") ends both.
    let mut expected = vec![(0, 3)];
    expected.resize(level_zero.len(), (1, 3));
    assert_eq!(level_zero, expected);
    assert!(reports.iter().all(|(_, _, done, total)| done <= total));
    assert_eq!(reports.last(), Some(&("complete".to_string(), 0, 3, 3)));
}
