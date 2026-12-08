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

//! The Retraction Watch export kept in a folder several apps share.
//!
//! A library's `retraction-watch/` folder (or one an app keeps in its own
//! storage) holds copies of the export's CSV exactly as downloaded, each
//! written once under `export-YYYY-MM-DD-<first 12 hex of SHA-256>.csv`, and
//! `records/<app>-<installation>.json`, one per installation, naming the copy
//! it uses. A copy no record names is removed by whoever records a newer one
//! (StudyAnalyzer's design `2026-12-08-overview-retraction-design.md` §4).
//! Python's `bmlib.library.retraction_watch` is the twin, held to this by
//! `tests/fixtures/library_retraction_watch.json`.

use serde::Serialize;
use serde_json::Value;

use super::ids::Installation;
use super::record::{bad, string, whole};
use super::{LibraryError, RecordProblem, DIGEST_PREFIX_HEX};

/// The folder in a library holding the export's copies.
pub const RETRACTION_WATCH_DIR: &str = "retraction-watch";
/// The `format` value of an installation's record of the copy it uses.
pub const EXPORT_RECORD_FORMAT: &str = "bmlib-retraction-watch-record";
/// The record layout version this code reads and writes.
pub const EXPORT_RECORD_VERSION: u32 = 1;
/// What every copy's name starts with.
const EXPORT_PREFIX: &str = "export-";
/// What every copy's name ends with.
const EXPORT_SUFFIX: &str = ".csv";

/// An installation's account of the copy of the export it uses.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExportRecord {
    /// Who wrote the record.
    pub installation: Installation,
    /// The copy's file name in the folder.
    pub name: String,
    /// The copy's SHA-256, 64 lowercase hex digits; its first 12 are in `name`.
    pub sha256: String,
    /// The copy's size in bytes.
    pub size: u64,
    /// The day the copy was downloaded, `YYYY-MM-DD`, as in `name`.
    pub downloaded_on: String,
    /// When the record was written, as the writer formatted it.
    pub recorded_at: String,
}

/// True for `YYYY-MM-DD` in ASCII digits, month 01–12 and day 01–31 (no
/// calendar check beyond that: the date only orders copies).
fn is_day(text: &str) -> bool {
    let b = text.as_bytes();
    let digits = |r: std::ops::Range<usize>| b[r].iter().all(u8::is_ascii_digit);
    if b.len() != 10 || b[4] != b'-' || b[7] != b'-' || !digits(0..4) || !digits(5..7) {
        return false;
    }
    if !digits(8..10) {
        return false;
    }
    let two = |i: usize| u32::from(b[i] - b'0') * 10 + u32::from(b[i + 1] - b'0');
    (1..=12).contains(&two(5)) && (1..=31).contains(&two(8))
}

/// True for `len` lowercase hex digits.
fn is_hex(text: &str, len: usize) -> bool {
    text.len() == len && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

/// The file name of a copy downloaded on `downloaded_on` (`YYYY-MM-DD`)
/// whose bytes have the SHA-256 `sha256` (64 lowercase hex digits).
///
/// # Errors
///
/// [`LibraryError::BadName`] naming the date or the digest that is not in
/// that shape.
pub fn export_name(downloaded_on: &str, sha256: &str) -> Result<String, LibraryError> {
    if !is_day(downloaded_on) {
        return Err(LibraryError::BadName {
            name: downloaded_on.to_owned(),
        });
    }
    if !is_hex(sha256, 64) {
        return Err(LibraryError::BadName {
            name: sha256.to_owned(),
        });
    }
    Ok(format!(
        "{EXPORT_PREFIX}{downloaded_on}-{}{EXPORT_SUFFIX}",
        &sha256[..DIGEST_PREFIX_HEX]
    ))
}

/// The download day and digest prefix of a copy's file name, or `None` for a
/// name [`export_name`] does not make.
#[must_use]
pub fn parse_export_name(name: &str) -> Option<(String, String)> {
    let core = name
        .strip_prefix(EXPORT_PREFIX)?
        .strip_suffix(EXPORT_SUFFIX)?;
    let (day, prefix) = (core.get(..10)?, core.get(10..)?);
    let prefix = prefix.strip_prefix('-')?;
    (is_day(day) && is_hex(prefix, DIGEST_PREFIX_HEX)).then(|| (day.to_owned(), prefix.to_owned()))
}

/// Read an installation's record of the copy it uses.
///
/// The format is checked first, then the version (a newer one is
/// [`RecordProblem::Newer`] whatever else it holds), then the installation,
/// the copy's name, its digest (whose first 12 digits must be the name's),
/// size, download day (the name's) and `recorded_at`. Unknown fields are
/// ignored.
///
/// # Errors
///
/// [`RecordProblem::Unreadable`] with the reason, or [`RecordProblem::Newer`].
pub fn parse_export_record(text: &str) -> Result<ExportRecord, RecordProblem> {
    let root: Value = serde_json::from_str(text)
        .map_err(|e| RecordProblem::Unreadable(format!("not JSON: {e}")))?;
    if !root.is_object() {
        return bad("a record must be a JSON object");
    }
    if root.get("format").and_then(Value::as_str) != Some(EXPORT_RECORD_FORMAT) {
        return bad(format!("format is not {EXPORT_RECORD_FORMAT:?}"));
    }
    let Some(version) = root
        .get("version")
        .and_then(Value::as_u64)
        .and_then(|v| u32::try_from(v).ok())
        .filter(|v| *v >= 1)
    else {
        return bad("version must be a positive integer");
    };
    if version > EXPORT_RECORD_VERSION {
        return Err(RecordProblem::Newer(version));
    }
    let Some(inst) = root.get("installation").filter(|v| v.is_object()) else {
        return bad("installation must be an object");
    };
    let installation = Installation::new(
        string(inst, "app", "installation")?,
        string(inst, "id", "installation")?,
        string(inst, "label", "installation")?,
    )
    .map_err(|e| RecordProblem::Unreadable(e.to_string()))?;
    let name = string(&root, "name", "record")?;
    let Some((day, prefix)) = parse_export_name(name) else {
        return bad(format!("name {name:?} is not a copy of the export"));
    };
    let sha256 = string(&root, "sha256", "record")?;
    if !is_hex(sha256, 64) {
        return bad("sha256 must be 64 lowercase hex digits");
    }
    if sha256[..DIGEST_PREFIX_HEX] != prefix {
        return bad(format!("sha256 does not match the name {name:?}"));
    }
    let Some(size) = root.get("size").and_then(|v| {
        v.as_u64()
            .or_else(|| whole(v).and_then(|n| u64::try_from(n).ok()))
    }) else {
        return bad("size must be a non-negative integer");
    };
    let downloaded_on = string(&root, "downloaded_on", "record")?;
    if downloaded_on != day {
        return bad(format!("downloaded_on does not match the name {name:?}"));
    }
    Ok(ExportRecord {
        installation,
        name: name.to_owned(),
        sha256: sha256.to_owned(),
        size,
        downloaded_on: downloaded_on.to_owned(),
        recorded_at: string(&root, "recorded_at", "record")?.to_owned(),
    })
}

/// The record's installation, as written.
#[derive(Serialize)]
struct OutInstallation<'a> {
    app: &'a str,
    id: &'a str,
    label: &'a str,
}

/// The whole record as written, keys in this order.
#[derive(Serialize)]
struct OutRecord<'a> {
    format: &'static str,
    version: u32,
    installation: OutInstallation<'a>,
    name: &'a str,
    sha256: &'a str,
    size: u64,
    downloaded_on: &'a str,
    recorded_at: &'a str,
}

/// The record as JSON text: two-space indent, fixed key order, a trailing
/// newline. Python's `render_export_record` writes the same bytes.
#[must_use]
pub fn render_export_record(record: &ExportRecord) -> String {
    let out = OutRecord {
        format: EXPORT_RECORD_FORMAT,
        version: EXPORT_RECORD_VERSION,
        installation: OutInstallation {
            app: &record.installation.app,
            id: &record.installation.id,
            label: &record.installation.label,
        },
        name: &record.name,
        sha256: &record.sha256,
        size: record.size,
        downloaded_on: &record.downloaded_on,
        recorded_at: &record.recorded_at,
    };
    // Plain structs of strings and numbers cannot fail to serialise.
    let mut text = serde_json::to_string_pretty(&out).expect("record serialises");
    text.push('\n');
    text
}
