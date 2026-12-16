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

//! Source fetcher registry.
//!
//! A port of `bmlib/publications/fetchers/registry.py`.
//!
//! Fetchers are registered by source name; new ones can be registered at
//! runtime. All share a uniform calling convention, which in Python is a
//! documented keyword protocol and here is a trait.
//!
//! # The resume-keyword check is the type system's job
//!
//! Python's `_check_accepts_resume_keywords` introspects a fetcher's signature
//! and refuses a `resumable=True` registration whose callable accepts neither
//! `**kwargs` nor the three resume keywords. The reason is concrete: `sync`
//! reads the *descriptor* to decide whether to pass those keywords, so a
//! descriptor declaring more than its fetcher accepts raises `TypeError` inside
//! the per-day handler — recording that day `failed`, **on every day of the
//! range, on every later run**. Loud, but once per day rather than once per
//! mistake, and at a place that names the day instead of the registration.
//!
//! In Rust that failure cannot be expressed. [`FetchRequest`] carries the resume
//! state as an `Option`, and the descriptor's `resumable` flag says whether the
//! *sync loop* fills it in. A fetcher that ignores it is a fetcher that ignores
//! an `Option` — not one that raises on an unexpected keyword. So the check has
//! no counterpart, and the guarantee is stronger: the mistake is unrepresentable
//! rather than caught.
//!
//! What the flag still decides is behaviour, so it is not decoration: a
//! `resumable` source is handed `completed_parts` and may answer a part with
//! [`PartDisposition::Skipped`], which is what makes an interrupted partitioned
//! day resume rather than restart.

use std::collections::BTreeMap;

use chrono::NaiveDate;

use crate::publications::fetchers::biorxiv::{BIORXIV_SETTLE_DAYS, DETAILS_SETTLE_DAYS};
use crate::publications::models::{
    FetchResult, FetchedRecord, PartCheckpoint, SettleDaysError, SourceDescriptor, SourceParam,
};
use crate::publications::sync::LoadPartsError;

/// The resume state a partitioned day may carry.
///
/// Present only for a source whose descriptor says `resumable`; absent
/// otherwise, which is what stops a third-party fetcher written against an
/// earlier bmlib from being handed something it does not expect.
#[derive(Debug, Clone, Default, PartialEq, Eq)]
pub struct ResumeState {
    /// Parts a previous run finished, keyed by part key.
    pub completed_parts: BTreeMap<String, PartCheckpoint>,
}

/// What a fetcher reported about one part.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum PartDisposition {
    /// The part was walked and its records delivered.
    Completed {
        /// The checkpoint describing the part, or `None` for a part that came up
        /// short of its own promise.
        ///
        /// **`None` is not "nothing happened"**: the part's records are still
        /// stored, and the boundary still drains the caller's buffer. What it
        /// withholds is the *checkpoint* — the day is recorded `failed` and
        /// re-offered, and a checkpoint written beside the gap would make the
        /// retry skip the one part holding it. Python's
        /// `on_part_finished(PartCheckpoint | None)` is this, and a vocabulary
        /// that could only say `Completed { checkpoint }` would force a fetcher to
        /// either claim a checkpoint it had not earned or report no boundary at
        /// all — the second being the peak the drain exists to remove, on exactly
        /// the degraded days it matters most.
        checkpoint: Option<PartCheckpoint>,
    },
    /// The part matched a stored checkpoint and was skipped.
    Skipped {
        /// The part key that matched.
        part_key: String,
    },
}

/// Something a fetcher reports back while it runs.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Progress {
    /// A page was fetched.
    Page {
        /// How many records the walk has delivered so far.
        delivered: i64,
        /// The count the source promised, when it named one.
        promised: Option<i64>,
    },
    /// A part finished.
    PartFinished(PartDisposition),
}

/// Everything a fetcher is given for one day.
#[derive(Debug, Clone)]
pub struct FetchRequest {
    /// The day being fetched.
    pub date: NaiveDate,
    /// The source's own configuration, as the caller supplied it.
    pub config: BTreeMap<String, String>,
    /// Resume state, for a resumable source that has one.
    pub resume: Option<ResumeState>,
}

impl FetchRequest {
    /// A request for a day with no resume state.
    #[must_use]
    pub fn new(date: NaiveDate) -> Self {
        FetchRequest {
            date,
            config: BTreeMap::new(),
            resume: None,
        }
    }

    /// Read a configuration value.
    #[must_use]
    pub fn config_value(&self, key: &str) -> Option<&str> {
        self.config.get(key).map(String::as_str)
    }
}

/// What a fetcher produced for one day.
#[derive(Debug, Clone, PartialEq)]
pub struct FetchOutcome {
    /// How many records the walk handed to the caller's [`FetchSink`].
    ///
    /// **Every** record the server handed over, not only the ones the day's
    /// store accepts: reconciliation compares this against the promise, and
    /// counting parsed records instead would report a phantom shortfall on
    /// every day carrying a PubMed book chapter.
    ///
    /// A count rather than the records, because the records went to the sink as
    /// they were read — carrying them here too would be a second copy, and the
    /// second copy is the peak the sink exists to remove (#105). It is the same
    /// number the sink saw, [`CountingSink`] being the only way a walk delivers
    /// one.
    pub record_count: i64,
    /// The fetcher's own status word.
    pub status: String,
    /// The count the source promised, when it named one.
    pub promised: Option<i64>,
    /// Whether a page delivered nothing while the promise was unmet.
    pub stalled: bool,
    /// An error message, when the walk failed outright.
    pub error: Option<String>,
    /// Something the caller should know about a day that still completed.
    pub note: Option<String>,
    /// How many parts the walk completed or skipped, in order.
    pub parts: Vec<PartDisposition>,
}

impl FetchOutcome {
    /// A completed walk that promised nothing.
    #[must_use]
    pub fn completed(record_count: i64) -> Self {
        FetchOutcome {
            record_count,
            status: "completed".to_string(),
            promised: None,
            stalled: false,
            error: None,
            note: None,
            parts: Vec::new(),
        }
    }

    /// A failed walk.
    #[must_use]
    pub fn failed(message: impl Into<String>) -> Self {
        FetchOutcome {
            record_count: 0,
            status: "failed".to_string(),
            promised: None,
            stalled: false,
            error: Some(message.into()),
            note: None,
            parts: Vec::new(),
        }
    }

    /// This outcome as a [`FetchResult`] for the day record.
    #[must_use]
    pub fn to_fetch_result(&self, source: &str, date: NaiveDate) -> FetchResult {
        FetchResult {
            source: source.to_string(),
            date: date.format("%Y-%m-%d").to_string(),
            record_count: self.record_count,
            status: self.status.clone(),
            error: self.error.clone(),
            note: self.note.clone(),
        }
    }
}

/// Why a fetcher could not run.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FetchError {
    /// The request never completed.
    ///
    /// **Reported as Python's `TransportError`, the base class, deliberately.**
    /// `httpx` raises `ConnectError` for a refused connection or a DNS failure,
    /// `ReadTimeout` for a server that accepts and never answers, and `ReadError`
    /// for a connection reset — all subclasses of `httpx.TransportError`
    /// (measured 2026-09-27). This variant does not distinguish them, so the base
    /// name is the only one that is true whichever happened; it is also what
    /// `fulltext/service.rs::fetch_error_name` has always said, and the four
    /// `error_type_name` tables in `biorxiv.rs`, `openalex.rs`, `pubmed.rs` and
    /// `sync.rs` now agree with it. They said `RemoteProtocolError` until #361 —
    /// the *narrowest* of the four, and a false claim about the peer for three of
    /// them. The residual (Python names the subclass, the port the base) is a §9
    /// row.
    Transport(String),
    /// The source answered, and the answer carried a non-success status.
    ///
    /// **A variant of its own, and the split is Python's.** Python's
    /// `response.raise_for_status()` raises `httpx.HTTPStatusError` for a
    /// 4xx/5xx and a `httpx.TransportError` subclass for a request that never
    /// arrived; each walker catches both and stores
    /// `f"{type(exc).__name__}: {exc}"`, so the two reach a caller under
    /// different names. One Rust variant for both reported a 500 as a
    /// `RemoteProtocolError` — a protocol violation, which is not what the
    /// source did — and **no corpus case could see it**: `fetch/http-error`
    /// served a *list payload* on both sides and never made a request that had
    /// a status at all (#349).
    HttpStatus {
        /// The URL that answered.
        url: String,
        /// The status it answered with.
        status: u16,
    },
    /// The response could not be read as the shape the source documents.
    Malformed(String),
    /// The source's own configuration is incomplete or wrong.
    Config(String),
    /// A stored checkpoint could not be read, so the day cannot be resumed.
    ResumeUnreadable(String),
}

impl std::fmt::Display for FetchError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            FetchError::Transport(m) => write!(f, "{m}"),
            FetchError::HttpStatus { url, status } => write!(f, "{url} returned HTTP {status}"),
            FetchError::Malformed(m) => write!(f, "{m}"),
            FetchError::Config(m) => write!(f, "{m}"),
            FetchError::ResumeUnreadable(m) => write!(f, "{m}"),
        }
    }
}

impl std::error::Error for FetchError {}

impl From<LoadPartsError> for FetchError {
    fn from(e: LoadPartsError) -> Self {
        FetchError::ResumeUnreadable(e.to_string())
    }
}

/// The HTTP transport a walker needs.
///
/// One method, and a **response object** rather than a string, because the
/// status code is what separates "the source answered, and the answer is not
/// what we wanted" from "the request never arrived" — and the three source
/// walkers all branch on it.
///
/// This is the boundary a test replaces. The Python fetchers take any object
/// with `get`/`raise_for_status`/`json`, and their tests pass a fake; a trait is
/// the same seam with the shape written down.
pub trait HttpClient {
    /// Issue a GET request.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the request never completed. A response
    /// with a non-success status is **not** an error here — it is a
    /// [`HttpResponse`], because what a walker does with a 404 or a 429 differs
    /// from what it does with no connection at all.
    fn get(&self, url: &str) -> Result<HttpResponse, FetchError>;

    /// Issue a GET request carrying headers.
    ///
    /// For an API that authenticates a read (a model's metadata). The default
    /// **refuses**, naming the method, rather than dropping the headers and
    /// sending an unauthenticated GET: that would come back as a 401 that reads
    /// as a bad key.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the request never completed, as
    /// [`HttpClient::get`]; [`FetchError::Config`] when this client cannot send
    /// headers (the default). A non-success status is a [`HttpResponse`].
    fn get_with_headers(
        &self,
        url: &str,
        _headers: &std::collections::BTreeMap<String, String>,
    ) -> Result<HttpResponse, FetchError> {
        Err(FetchError::Config(format!(
            "this HttpClient does not implement get_with_headers (GET {url})"
        )))
    }

    /// Issue a GET carrying headers and hand back the body as it arrives.
    ///
    /// For a download too large to hold in memory (a MECA package,
    /// `fulltext::meca::s3::download_object`), which
    /// [`HttpClient::get_with_headers`] would read whole. The body has no
    /// size cap and no whole-body time limit; a client should give up on a
    /// connection that sends nothing for a while instead (`UreqClient`: each
    /// read within `timeout_seconds`) and follow no redirect (a 3xx is a
    /// response). The default **refuses**, naming the method, as
    /// `get_with_headers`'s does.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the request never got a response;
    /// [`FetchError::Config`] when this client cannot stream (the default). A
    /// non-success status is an [`HttpStream`] whose body holds the server's
    /// error.
    fn get_with_headers_stream(
        &self,
        url: &str,
        _headers: &std::collections::BTreeMap<String, String>,
    ) -> Result<HttpStream, FetchError> {
        Err(FetchError::Config(format!(
            "this HttpClient does not implement get_with_headers_stream (GET {url})"
        )))
    }

    /// Issue a JSON POST.
    ///
    /// The default **refuses**, naming the method, rather than silently issuing a
    /// GET: a client that only serves the read-only fetchers should say so, and a
    /// GET to an endpoint expecting a POST returns a confusing 405 or 404 that
    /// reads as a wrong URL.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the request never completed — the same
    /// contract as [`HttpClient::get`], and for the same reason: a non-success
    /// status is a [`HttpResponse`] for the caller to read, not an error here.
    fn post_json(
        &self,
        url: &str,
        _body: &serde_json::Value,
        _headers: &std::collections::BTreeMap<String, String>,
    ) -> Result<HttpResponse, FetchError> {
        Err(FetchError::Transport(format!(
            "this HttpClient does not implement post_json (POST {url})"
        )))
    }

    /// Issue a JSON POST and hand back the body as it arrives.
    ///
    /// For a streamed answer (server-sent events), which
    /// [`HttpClient::post_json`] would hold back until the server closed the
    /// connection. The default **refuses**, naming the method, for the reason
    /// `post_json`'s does: a client that cannot stream should say so rather
    /// than make a caller's progress display wait for the whole answer.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the request never got a response, and
    /// [`FetchError::Config`] when it could not be made at all: this client
    /// cannot stream (the default), or the body could not be encoded. A
    /// caller may retry the first and not the second. A non-success status is
    /// an [`HttpStream`] whose body holds the server's error, the same
    /// contract as `post_json`.
    fn post_json_stream(
        &self,
        url: &str,
        _body: &serde_json::Value,
        _headers: &std::collections::BTreeMap<String, String>,
    ) -> Result<HttpStream, FetchError> {
        Err(FetchError::Config(format!(
            "this HttpClient does not implement post_json_stream (POST {url})"
        )))
    }

    /// [`HttpClient::post_json_stream`], given up once `abandoned` is set.
    ///
    /// For a stream its caller may stop before the server answers (#649): a
    /// local model server sends nothing until it has read the whole prompt,
    /// which for a long paper takes minutes, and it stops reading only when
    /// the connection closes. Once `abandoned` is set, a client that honours
    /// it fails the read it is waiting in (the stream's opening or its body)
    /// and writes nothing more, so the request's connection closes; a write
    /// or connect already under way runs to its own limit first.
    ///
    /// The default ignores `abandoned` and calls `post_json_stream`, so the
    /// request runs on until the server answers or a timeout ends it. A
    /// client that wraps another forwards this method, or its wrapped
    /// client's interrupt is lost.
    ///
    /// # Errors
    ///
    /// As [`HttpClient::post_json_stream`]; a request given up is
    /// [`FetchError::Transport`], and a body given up fails its next read
    /// with an I/O error.
    fn post_json_stream_with_cancel(
        &self,
        url: &str,
        body: &serde_json::Value,
        headers: &std::collections::BTreeMap<String, String>,
        abandoned: std::sync::Arc<std::sync::atomic::AtomicBool>,
    ) -> Result<HttpStream, FetchError> {
        let _ = abandoned;
        self.post_json_stream(url, body, headers)
    }
}

/// A response whose body is read as it arrives.
///
/// What [`HttpClient::post_json_stream`] returns. The body is a reader, not
/// bytes, because a streamed answer is consumed while the server is still
/// writing it; reading it to the end is reading the whole answer.
pub struct HttpStream {
    /// The HTTP status code.
    pub status: u16,
    /// The body, read as the server sends it.
    pub body: Box<dyn std::io::Read + Send>,
}

impl HttpStream {
    /// Whether the status is a success.
    #[must_use]
    pub fn is_success(&self) -> bool {
        (200..300).contains(&self.status)
    }
}

impl std::fmt::Debug for HttpStream {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("HttpStream")
            .field("status", &self.status)
            .finish_non_exhaustive()
    }
}

/// A response body and its status.
///
/// # Why the body is bytes
///
/// **A `String` cannot carry a PDF.** This type used to hold a body already
/// decoded through a lossy UTF-8 read, so the PDFs the full-text service
/// downloads (tiers 1d and 2) reached the disk cache with every non-UTF-8 byte
/// replaced by U+FFFD — and nothing detected it. U+FFFD is valid UTF-8, a PDF's
/// `%PDF` magic prefix is ASCII and survives, and the cache's only check was
/// that prefix, so a corrupt file was written and read back as a healthy one.
/// The arithmetic is exact: the 273 bytes of `%PDF-1.4\n` followed by `0..=255`
/// become 529, and are not byte-identical to what the server sent.
///
/// Holding the bytes the server sent makes that corruption unrepresentable.
/// A **lossy** read is exactly what this type exists to stop happening a second
/// time, so [`HttpResponse::text`] is strict and refuses a body that is not
/// valid UTF-8; a caller that genuinely does not care uses
/// [`HttpResponse::text_or_empty`].
#[derive(Debug, Clone, PartialEq)]
pub struct HttpResponse {
    /// The HTTP status code.
    pub status: u16,
    /// The body, exactly as the server sent it.
    pub body: Vec<u8>,
}

impl HttpResponse {
    /// A `200 OK` carrying `body` as raw bytes.
    #[must_use]
    pub fn ok(body: impl Into<Vec<u8>>) -> Self {
        HttpResponse {
            status: 200,
            body: body.into(),
        }
    }

    /// A `200 OK` carrying a text body.
    ///
    /// [`HttpResponse::ok`] already accepts a `&str` or a `String`, but a text
    /// caller reading as a text caller is worth the second name: the byte
    /// constructor is the one a PDF takes.
    #[must_use]
    pub fn ok_text(body: impl Into<String>) -> Self {
        HttpResponse {
            status: 200,
            body: body.into().into_bytes(),
        }
    }

    /// A response with an explicit status and raw bytes.
    #[must_use]
    pub fn from_bytes(status: u16, body: Vec<u8>) -> Self {
        HttpResponse { status, body }
    }

    /// The body as **strict** UTF-8.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the body is not valid UTF-8. Strict and
    /// not lossy, deliberately: a lossy read is the silent corruption the byte
    /// body exists to prevent, and a caller cannot tell a server's real U+FFFD
    /// from a substituted one.
    pub fn text(&self) -> Result<&str, FetchError> {
        std::str::from_utf8(&self.body)
            .map_err(|_| FetchError::Transport("the body is not valid UTF-8".to_string()))
    }

    /// The body as text, or `""` when it is not valid UTF-8.
    ///
    /// For a caller that genuinely does not care — a human-readable diagnostic
    /// that is never parsed as data — and nowhere else. It is not a softer
    /// [`HttpResponse::text`]: an undecodable body reads as *empty*, which is a
    /// missing answer rather than a mangled one.
    #[must_use]
    pub fn text_or_empty(&self) -> &str {
        std::str::from_utf8(&self.body).unwrap_or("")
    }

    /// Whether the status is a success.
    #[must_use]
    pub fn is_success(&self) -> bool {
        (200..300).contains(&self.status)
    }

    /// The body parsed as JSON.
    ///
    /// # Errors
    ///
    /// [`FetchError::Transport`] when the body is not valid UTF-8 — JSON is
    /// required to be UTF-8, so such a body is not JSON either — and
    /// [`FetchError::Malformed`] naming the URL when it will not parse, because
    /// that is a claim about the source and not about the caller.
    pub fn json(&self, url: &str) -> Result<serde_json::Value, FetchError> {
        let text = self.text()?;
        serde_json::from_str(text).map_err(|e| {
            FetchError::Malformed(format!("{url} returned a body that is not JSON: {e}"))
        })
    }
}

/// A source fetcher.
///
/// One method, because that is the whole convention: fetch one day, report what
/// arrived, and report the promise so the walk can be reconciled against it.
pub trait Fetcher: Send + Sync {
    /// Fetch one day, handing every record to `sink` as it is read.
    ///
    /// The records go to the sink rather than into [`FetchOutcome`] so the caller
    /// can store them **one part at a time**: a part boundary arrives as
    /// [`Progress::PartFinished`], and that is where `sync` drains its buffer, so
    /// its peak is one part's records rather than the day's (#105's 242,216-record
    /// day). A source with no parts — every source but a partitioned PubMed day —
    /// drains once at the end of the day, which is what Python does for it too.
    ///
    /// The count the sink received is reported in
    /// [`FetchOutcome::record_count`]; [`CountingSink`] is how a walk keeps the
    /// two from disagreeing.
    ///
    /// # Errors
    ///
    /// [`FetchError`] when the walk could not be performed. A walk that ran but
    /// delivered too little is **not** an error here — it is an [`FetchOutcome`]
    /// whose `status` is `failed`, because the day was genuinely attempted and
    /// the reconciliation is what judges it. A walk that fails partway still
    /// leaves the records it already delivered with the sink, which is what makes
    /// a day that fails on its tenth page keep its first nine pages.
    fn fetch(
        &self,
        request: &FetchRequest,
        sink: &mut dyn FetchSink,
    ) -> Result<FetchOutcome, FetchError>;
}

/// Where a fetcher's records and progress go while it walks.
///
/// Python's fetcher takes `on_record` and `on_progress` as two callbacks; here
/// they are two methods of one object, and the reason is the caller's state
/// rather than taste: the part-boundary flush needs the day's buffer **and** its
/// database handle at once, and two closures cannot both hold `&mut` to those.
/// The alternatives were a `RefCell` per field (interior mutability for a problem
/// a single sink does not have) or a second buffer.
///
/// **A sink must not hold the batch it accumulates.** That is the point of the
/// interface: the caller drains its buffer at [`Progress::PartFinished`], which
/// is how a day too large for one session is stored one part at a time rather
/// than held whole (#105).
pub trait FetchSink {
    /// One record the source delivered, in reading order.
    ///
    /// Called for **every** record the server handed over, before it is stored —
    /// see [`FetchOutcome::record_count`] for why the count is of the server's
    /// records rather than of the ones the day's store accepts.
    fn record(&mut self, record: FetchedRecord);

    /// Something the walk is doing.
    ///
    /// [`Progress::PartFinished`] is the boundary the caller drains its buffer
    /// at, and it is sent for **every** part that finished, not only the parts
    /// that earned a checkpoint: see `sync`'s flush for why the two are not the
    /// same event.
    fn progress(&mut self, progress: Progress);
}

/// A [`FetchSink`] that counts what passes through it.
///
/// The count and the records used to be one thing — `FetchOutcome::records.len()`
/// — so they could not disagree, and the doc on that field says so. With the
/// records going to the caller, this keeps the property: [`record`](Self::record)
/// hands the record on and counts it in the same call, and
/// [`delivered`](Self::delivered) is the only reader. A walk that reports a count
/// has therefore reported exactly what its caller received.
pub struct CountingSink<'a> {
    sink: &'a mut dyn FetchSink,
    delivered: i64,
}

impl<'a> CountingSink<'a> {
    /// Wrap a caller's sink.
    pub fn new(sink: &'a mut dyn FetchSink) -> Self {
        CountingSink { sink, delivered: 0 }
    }

    /// Deliver one record to the caller, and count it.
    pub fn record(&mut self, record: FetchedRecord) {
        self.sink.record(record);
        self.delivered += 1;
    }

    /// Forward a progress event to the caller.
    pub fn progress(&mut self, progress: Progress) {
        self.sink.progress(progress);
    }

    /// How many records have been delivered so far.
    #[must_use]
    pub fn delivered(&self) -> i64 {
        self.delivered
    }
}

/// The registry's refusal to resolve a name.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UnknownSource {
    /// The name asked for.
    pub name: String,
    /// The names that are registered, sorted.
    pub available: Vec<String>,
}

impl std::fmt::Display for UnknownSource {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "Unknown source {:?}. Available: {:?}",
            self.name, self.available
        )
    }
}

impl std::error::Error for UnknownSource {}

/// The source registry.
///
/// A struct rather than a module-level global, which is the one deliberate
/// shape change from Python. A process-wide mutable registry is a global that
/// tests must share and order around; here each caller owns one, and a test
/// states exactly what is registered.
#[derive(Default)]
pub struct Registry {
    entries: BTreeMap<String, Entry>,
}

struct Entry {
    descriptor: SourceDescriptor,
    fetcher: Box<dyn Fetcher>,
}

impl std::fmt::Debug for Registry {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Registry")
            .field("sources", &self.source_names())
            .finish()
    }
}

impl Registry {
    /// An empty registry.
    #[must_use]
    pub fn new() -> Self {
        Registry::default()
    }

    /// Register a fetcher, replacing any entry under the same name.
    ///
    /// Replacing rather than refusing is the documented behaviour: registering
    /// under a built-in name overrides it.
    ///
    /// # Errors
    ///
    /// [`SettleDaysError`] when the descriptor's settle period is unusable.
    /// **Checked again although [`SourceDescriptor::with_settle_days`] checked
    /// it**: the field is public, so a value set since then reaches day
    /// selection, where the arithmetic happens outside every per-day handler.
    pub fn register(
        &mut self,
        descriptor: SourceDescriptor,
        fetcher: Box<dyn Fetcher>,
    ) -> Result<(), SettleDaysError> {
        descriptor.check_settle_days()?;
        self.entries.insert(
            descriptor.name.clone(),
            Entry {
                descriptor,
                fetcher,
            },
        );
        Ok(())
    }

    /// Descriptors for every registered source, in name order.
    #[must_use]
    pub fn list_sources(&self) -> Vec<SourceDescriptor> {
        self.entries
            .values()
            .map(|e| e.descriptor.clone())
            .collect()
    }

    /// Names of every registered source, in name order.
    #[must_use]
    pub fn source_names(&self) -> Vec<String> {
        self.entries.keys().cloned().collect()
    }

    /// The descriptor for a source.
    ///
    /// # Errors
    ///
    /// [`UnknownSource`], naming what is registered.
    pub fn descriptor(&self, name: &str) -> Result<&SourceDescriptor, UnknownSource> {
        self.entries
            .get(name)
            .map(|e| &e.descriptor)
            .ok_or_else(|| UnknownSource {
                name: name.to_string(),
                available: self.source_names(),
            })
    }

    /// The fetcher for a source.
    ///
    /// # Errors
    ///
    /// [`UnknownSource`], naming what is registered.
    pub fn fetcher(&self, name: &str) -> Result<&dyn Fetcher, UnknownSource> {
        self.entries
            .get(name)
            .map(|e| e.fetcher.as_ref())
            .ok_or_else(|| UnknownSource {
                name: name.to_string(),
                available: self.source_names(),
            })
    }

    /// Whether a source is registered.
    #[must_use]
    pub fn contains(&self, name: &str) -> bool {
        self.entries.contains_key(name)
    }

    /// Whether a source's descriptor declares it accepts resume state.
    ///
    /// An **unknown** source answers `false` rather than raising, matching
    /// Python: a source supplied through an override need not be registered, so
    /// `descriptor` would raise for a source that nonetheless has a working
    /// fetcher — and that raise would escape the per-day handler into a
    /// cleanup-only block and lose the whole multi-source run's report.
    #[must_use]
    pub fn is_resumable(&self, name: &str) -> bool {
        self.entries
            .get(name)
            .is_some_and(|e| e.descriptor.resumable)
    }
}

/// The descriptors for the built-in sources.
///
/// Kept separate from the fetchers so the metadata can be inspected — and
/// diffed against Python — without a network client in hand.
#[must_use]
pub fn builtin_descriptors() -> Vec<SourceDescriptor> {
    vec![
        SourceDescriptor {
            name: "pubmed".to_string(),
            display_name: "PubMed".to_string(),
            description: "NCBI PubMed biomedical literature database".to_string(),
            params: vec![SourceParam {
                name: "api_key".to_string(),
                description: "NCBI API key for higher rate limits".to_string(),
                required: false,
                default: None,
                secret: true,
            }],
            resumable: true,
            settle_days: 0,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "biorxiv".to_string(),
            display_name: "bioRxiv".to_string(),
            description: "Preprint server for biology".to_string(),
            params: vec![SourceParam {
                name: "api_key".to_string(),
                description: "API key (reserved)".to_string(),
                required: false,
                default: None,
                secret: true,
            }],
            resumable: false,
            settle_days: BIORXIV_SETTLE_DAYS,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "biorxiv-details".to_string(),
            display_name: "bioRxiv (all postings)".to_string(),
            description: "Preprint server for biology (every version, by the day it was posted)"
                .to_string(),
            params: vec![SourceParam {
                name: "api_key".to_string(),
                description: "API key (reserved)".to_string(),
                required: false,
                default: None,
                secret: true,
            }],
            resumable: false,
            settle_days: DETAILS_SETTLE_DAYS,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "medrxiv".to_string(),
            display_name: "medRxiv".to_string(),
            description: "Preprint server for health sciences".to_string(),
            params: vec![SourceParam {
                name: "api_key".to_string(),
                description: "API key (reserved)".to_string(),
                required: false,
                default: None,
                secret: true,
            }],
            resumable: false,
            settle_days: BIORXIV_SETTLE_DAYS,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "medrxiv-details".to_string(),
            display_name: "medRxiv (all postings)".to_string(),
            description:
                "Preprint server for health sciences (every version, by the day it was posted)"
                    .to_string(),
            params: vec![SourceParam {
                name: "api_key".to_string(),
                description: "API key (reserved)".to_string(),
                required: false,
                default: None,
                secret: true,
            }],
            resumable: false,
            settle_days: DETAILS_SETTLE_DAYS,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "openalex".to_string(),
            display_name: "OpenAlex".to_string(),
            description: "Open catalog of scholarly works, authors, and institutions".to_string(),
            params: vec![
                SourceParam {
                    name: "email".to_string(),
                    description: "Contact email for polite API access".to_string(),
                    required: true,
                    default: None,
                    secret: false,
                },
                SourceParam {
                    name: "api_key".to_string(),
                    description: "OpenAlex API key for premium access".to_string(),
                    required: false,
                    default: None,
                    secret: true,
                },
            ],
            resumable: false,
            settle_days: 0,
            opt_in: false,
            ledger_param: None,
            recheck_age_percent: 0,
        },
        SourceDescriptor {
            name: "europepmc".to_string(),
            display_name: "Europe PMC".to_string(),
            description: "Europe PMC search (peer-reviewed and preprint records)".to_string(),
            params: vec![
                SourceParam {
                    name: "query".to_string(),
                    description: "Europe PMC search, without a date clause".to_string(),
                    required: true,
                    default: None,
                    secret: false,
                },
                SourceParam {
                    name: "email".to_string(),
                    description: "Contact email sent to Europe PMC".to_string(),
                    required: false,
                    default: None,
                    secret: false,
                },
            ],
            resumable: false,
            settle_days: crate::publications::fetchers::europepmc::EUROPEPMC_SETTLE_DAYS,
            opt_in: true,
            ledger_param: Some("query".to_string()),
            recheck_age_percent:
                crate::publications::fetchers::europepmc::EUROPEPMC_RECHECK_AGE_PERCENT,
        },
    ]
}

/// A registry with every built-in source wired to its fetcher.
///
/// [`builtin_descriptors`] describes the sources; this is what makes them
/// *fetchable*. The two belong together because the failure they can drift into is a
/// source that is described and has no fetcher, which `sync()` reports one day at a
/// time as `No fetcher found for source: name` — a runtime symptom of a
/// registration mistake. A test asserts the two lists agree.
///
/// A client is shared by every fetcher rather than passed per call, which is the
/// one shape change the port's `Registry` makes to Python's: there a fetcher is a
/// function taking the client, here it owns one.
///
/// # Errors
///
/// [`SettleDaysError`] when a descriptor's settle period is unusable, which
/// [`Registry::register`] checks for the reason it states there.
///
/// # Panics
///
/// When a descriptor has no fetcher here. That is a mistake in this crate rather
/// than in a caller's data — the arm to add is in this function — and it is caught
/// by the test that asserts [`Registry::list_sources`] against
/// [`builtin_descriptors`], so it cannot reach a release silently.
pub fn builtin_registry(
    client: std::sync::Arc<dyn HttpClient + Send + Sync>,
) -> Result<Registry, SettleDaysError> {
    let mut registry = Registry::new();
    for descriptor in builtin_descriptors() {
        let fetcher: Box<dyn Fetcher> = match descriptor.name.as_str() {
            "pubmed" => Box::new(crate::publications::fetchers::pubmed::PubMedFetcher::http(
                client.clone(),
            )),
            // The two servers differ by name only, which is what `BiorxivFetcher`'s
            // own `server` field is for.
            "biorxiv" | "medrxiv" => {
                Box::new(crate::publications::fetchers::biorxiv::BiorxivFetcher::new(
                    client.clone(),
                    &descriptor.name,
                ))
            }
            // The same servers through `/details` (#341): a name of its own, so
            // the day ledger keeps the two populations apart.
            "biorxiv-details" | "medrxiv-details" => Box::new(
                crate::publications::fetchers::biorxiv::BiorxivFetcher::new(
                    client.clone(),
                    descriptor.name.trim_end_matches("-details"),
                )
                .with_endpoint(crate::publications::fetchers::biorxiv::Endpoint::Details),
            ),
            "openalex" => Box::new(crate::publications::fetchers::openalex::OpenAlexFetcher {
                client: client.clone(),
            }),
            "europepmc" => Box::new(crate::publications::fetchers::europepmc::EuropePmcFetcher {
                client: client.clone(),
            }),
            other => panic!(
                "builtin_descriptors lists {other}, which builtin_registry has no fetcher for"
            ),
        };
        registry.register(descriptor, fetcher)?;
    }
    Ok(registry)
}

/// A registry with only the built-in descriptors and no fetchers.
///
/// For a caller that wants the metadata — [`Registry::descriptor`] and
/// [`Registry::list_sources`] answer without one — and for the tests that diff the
/// descriptors against Python without a network client in hand. A caller that wants
/// to *fetch* wants [`builtin_registry`].
#[must_use]
pub fn descriptors_only() -> Vec<SourceDescriptor> {
    builtin_descriptors()
}
