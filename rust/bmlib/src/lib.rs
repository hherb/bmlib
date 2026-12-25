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

//! Shared library for biomedical literature tools — the Rust port of
//! [`bmlib`](https://github.com/hherb/bmlib).
//!
//! # What this port is
//!
//! Functionally equivalent to the Python library, **and equivalent to a
//! corrected version of it**: where the Python library is wrong, this
//! implements the intended behaviour rather than reproducing the defect. The
//! sixteen defects found while planning the port are enumerated in the port
//! plan, and each Rust module that fixes one says so where it does.
//!
//! What is deliberately **kept** is `docs/DECISIONS.md` — the Python
//! repository's register of investigated non-fixes. Those are the
//! specification, not a defect list. When a clean-up here would change one of
//! them, it does not happen.
//!
//! # The plan
//!
//! `docs/plans/2026-09-26-rust-port-roadblocks.md` in the Python repository
//! carries the analysis, the dependency policy and the phase order. All four
//! phases are complete: [`db`] and the pure modules; `publications`; the LLM
//! protocols, [`agents`] and the LLM quality tiers; then `jats_parser`,
//! [`transparency`] and [`fulltext`], with MuPDF behind a wrapper.
//!
//! What remains open is narrow, and the repository's `HANDOVER_RUST.md` is the
//! register of it: no differential oracle for [`db`], whose rules are pinned by
//! named tests run under both dialects instead, and no TLS in the PostgreSQL
//! connection.
//!
//! # Dependency policy
//!
//! Link a native library where a solved general problem has one; hand-roll
//! what is bmlib's own decision. So: `rusqlite` and `serde` for the plumbing,
//! hand-written code for the routing, invariants and heuristics that are the
//! library's actual value.

#![warn(missing_docs)]
#![warn(clippy::all)]

pub mod agents;
pub mod atomic;
pub mod citations;
pub mod context_processor;
pub mod db;
pub mod embed;
pub mod fulltext;
#[cfg(feature = "http-ureq")]
pub mod http;
pub mod library;
pub mod llm;
pub mod publications;
pub mod quality;
pub mod secrets;
pub mod templates;
pub mod transparency;

/// Python's `bool()`, `str()` and `repr()` for a decoded JSON value, in one place.
///
/// Private: three modules needed the first and three the second, and their
/// copies had already drifted (#350). Nothing outside the crate reads these.
mod pyvalue;

/// The integration tests' log capture, for a unit test that checks what was
/// logged and at which level.
#[cfg(test)]
#[allow(dead_code)]
#[path = "../tests/common/log_capture.rs"]
pub(crate) mod log_capture;

pub use db::{Db, DbError, Row, Value};

/// The manual's `rust` blocks (`docs/manual/`), compiled and run as doc-tests
/// so an example cannot drift from the API. Its examples open SQLite.
#[cfg(all(doctest, feature = "sqlite"))]
mod manual {
    #[doc = include_str!("../docs/manual/db.md")]
    struct Db;
    #[doc = include_str!("../docs/manual/embed.md")]
    struct Embed;
    #[doc = include_str!("../docs/manual/agents.md")]
    struct Agents;
    #[doc = include_str!("../docs/manual/atomic.md")]
    struct Atomic;
    #[doc = include_str!("../docs/manual/citations.md")]
    struct Citations;
    #[doc = include_str!("../docs/manual/context_processor.md")]
    struct ContextProcessor;
    #[doc = include_str!("../docs/manual/fulltext.md")]
    struct Fulltext;
    #[doc = include_str!("../docs/manual/http.md")]
    struct Http;
    #[doc = include_str!("../docs/manual/library.md")]
    struct Library;
    #[doc = include_str!("../docs/manual/llm.md")]
    struct Llm;
    #[doc = include_str!("../docs/manual/publications.md")]
    struct Publications;
    #[doc = include_str!("../docs/manual/quality.md")]
    struct Quality;
    #[doc = include_str!("../docs/manual/secrets.md")]
    struct Secrets;
    #[doc = include_str!("../docs/manual/templates.md")]
    struct Templates;
    #[doc = include_str!("../docs/manual/transparency.md")]
    struct Transparency;
}
