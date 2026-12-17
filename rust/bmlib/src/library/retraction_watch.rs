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
//! it uses. A copy older than the one an installation has just recorded, and
//! named by no record, is removed by that installation (StudyAnalyzer's design
//! `2026-12-08-overview-retraction-design.md` §4).
//! Python's `bmlib.library.retraction_watch` is the twin, held to this by
//! `tests/fixtures/library_retraction_watch.json`.

use std::fs;
use std::io;
use std::path::{Path, PathBuf};

use serde::Serialize;
use serde_json::Value;

use super::files::{
    check_folder, component, create_dir_new, io_error, listing, read_bytes, remove_file,
    sha256_hex, write_once, write_replace,
};
use super::ids::Installation;
use super::open::Library;
use super::record::{bad, string, whole};
use super::{LibraryError, RecordProblem, DIGEST_PREFIX_HEX, RECORDS_DIR};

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

/// One copy of the export in the folder.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExportCopy {
    /// Its file name, as [`export_name`] makes it.
    pub name: String,
    /// The day it was downloaded, `YYYY-MM-DD`, from its name.
    pub downloaded_on: String,
    /// The first 12 hex digits of its SHA-256, from its name.
    pub digest_prefix: String,
    /// Its size in bytes; 0 while it is not downloaded.
    pub size: u64,
    /// Only an iCloud placeholder is there: listed, never read or removed.
    pub not_downloaded: bool,
}

/// Something in the folder that is neither a copy nor a readable record.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ExportProblem {
    /// A file or folder that is not a copy and not `records/`: a person's own,
    /// left alone.
    StrayEntry {
        /// Its name.
        name: String,
    },
    /// A temporary of an atomic write, in flight or left by a crash
    /// (`records/` ones named with that prefix).
    LeftoverTemp {
        /// Its name.
        name: String,
    },
    /// A record that cannot be read; the reason says why.
    UnreadableRecord {
        /// Its file name in `records/`.
        file: String,
        /// Why.
        reason: String,
    },
    /// A record a newer bmlib wrote.
    NewerRecord {
        /// Its file name in `records/`.
        file: String,
        /// The version it carries.
        version: u32,
    },
    /// A readable record under a name that is not its installation's
    /// (`<app>-<id>.json`), such as a sync service's conflicted copy.
    MisnamedRecord {
        /// Its file name in `records/`.
        file: String,
    },
    /// A record present only as an iCloud placeholder.
    RecordNotDownloaded {
        /// Its file name in `records/`.
        file: String,
    },
}

impl ExportProblem {
    /// Whether this problem means some installation's use cannot be known, so
    /// no copy may be removed.
    fn hides_a_user(&self) -> bool {
        !matches!(self, Self::StrayEntry { .. } | Self::LeftoverTemp { .. })
    }

    /// The problem in a few words, naming the file.
    #[must_use]
    pub fn describe(&self) -> String {
        match self {
            Self::StrayEntry { name } => format!("{name} is not a copy of the export"),
            Self::LeftoverTemp { name } => format!("{name} is a temporary file"),
            Self::UnreadableRecord { file, reason } => {
                format!("the record {file} cannot be read: {reason}")
            }
            Self::NewerRecord { file, version } => {
                format!("the record {file} is version {version}, newer than this bmlib reads")
            }
            Self::MisnamedRecord { file } => {
                format!("the record {file} is not named after its installation")
            }
            Self::RecordNotDownloaded { file } => {
                format!("the record {file} is not downloaded")
            }
        }
    }
}

/// What [`ExportStore::list`] found.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct ExportListing {
    /// The copies, newest first: by download day, a tie by name, both
    /// descending.
    pub copies: Vec<ExportCopy>,
    /// The readable records, by file name.
    pub records: Vec<ExportRecord>,
    /// Everything else found.
    pub problems: Vec<ExportProblem>,
}

/// A copy's bytes, and their SHA-256.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExportRead {
    /// The bytes, exactly as saved.
    pub bytes: Vec<u8>,
    /// Their SHA-256, 64 lowercase hex digits.
    pub sha256: String,
}

/// What [`ExportStore::remove_unused`] did.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct ExportRemoval {
    /// The copies removed, by name.
    pub removed: Vec<String>,
    /// The copies that could not be removed, each with what the system said.
    pub failed: Vec<(String, String)>,
    /// Why nothing was removed, when a record could not be accounted for.
    pub withheld: Option<String>,
}

/// The export's folder: a library's `retraction-watch/`, or one an app keeps
/// in its own storage.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExportStore {
    dir: PathBuf,
}

impl Library {
    /// The library's Retraction Watch folder (made by the first save).
    #[must_use]
    pub fn retraction_watch(&self) -> ExportStore {
        ExportStore::at(&self.root().join(RETRACTION_WATCH_DIR))
    }
}

/// The folder's name, for errors that name a folder.
fn folder_label(dir: &Path) -> String {
    super::files::file_name(dir)
}

impl ExportStore {
    /// The store in `dir`, which need not exist yet (its parent must, by the
    /// first save).
    #[must_use]
    pub fn at(dir: &Path) -> ExportStore {
        ExportStore {
            dir: dir.to_owned(),
        }
    }

    /// The store's folder.
    #[must_use]
    pub fn dir(&self) -> &Path {
        &self.dir
    }

    /// Refuse a folder or `records/` that is a link or a file, so nothing is
    /// read, written or removed through one (#761). A missing one passes.
    fn check_folders(&self) -> Result<(), LibraryError> {
        check_folder(&self.dir)?;
        check_folder(&self.dir.join(RECORDS_DIR))
    }

    /// The path of `copy`, once its name is a copy's name and agrees with its
    /// fields; [`LibraryError::BadName`] otherwise (a name from a caller
    /// becomes a path).
    fn check_copy(&self, copy: &ExportCopy) -> Result<PathBuf, LibraryError> {
        let parsed = parse_export_name(&copy.name);
        if parsed.as_ref().map(|(d, p)| (d.as_str(), p.as_str()))
            != Some((copy.downloaded_on.as_str(), copy.digest_prefix.as_str()))
        {
            return Err(LibraryError::BadName {
                name: copy.name.clone(),
            });
        }
        Ok(self.dir.join(&copy.name))
    }

    /// Every copy, record and problem in the folder. A folder that does not
    /// exist lists nothing and is not made.
    ///
    /// # Errors
    ///
    /// The folder, or its `records/`, exists but cannot be listed, or is a
    /// link or a file ([`LibraryError::Io`]); a copy cannot be examined.
    pub fn list(&self) -> Result<ExportListing, LibraryError> {
        self.check_folders()?;
        let mut out = ExportListing::default();
        let found = match listing(&self.dir) {
            Ok(found) => found,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(out),
            Err(e) => return Err(io_error(&self.dir, &e, false)),
        };
        for name in found.names {
            if name == RECORDS_DIR {
                continue;
            }
            match parse_export_name(&name) {
                Some((downloaded_on, digest_prefix)) => {
                    let path = self.dir.join(&name);
                    let seen =
                        fs::symlink_metadata(&path).map_err(|e| io_error(&path, &e, false))?;
                    if !seen.is_file() {
                        // A link or a folder under a copy's name is never read or removed.
                        out.problems.push(ExportProblem::StrayEntry { name });
                        continue;
                    }
                    out.copies.push(ExportCopy {
                        name,
                        downloaded_on,
                        digest_prefix,
                        size: seen.len(),
                        not_downloaded: false,
                    });
                }
                None => out.problems.push(ExportProblem::StrayEntry { name }),
            }
        }
        for name in found.placeholders {
            match parse_export_name(&name) {
                Some((downloaded_on, digest_prefix)) => out.copies.push(ExportCopy {
                    name,
                    downloaded_on,
                    digest_prefix,
                    size: 0,
                    not_downloaded: true,
                }),
                None => out.problems.push(ExportProblem::StrayEntry { name }),
            }
        }
        out.problems.extend(
            found
                .undecodable
                .into_iter()
                .map(|name| ExportProblem::StrayEntry { name }),
        );
        out.problems.extend(
            found
                .temps
                .into_iter()
                .map(|name| ExportProblem::LeftoverTemp { name }),
        );
        out.copies
            .sort_by(|a, b| (&b.downloaded_on, &b.name).cmp(&(&a.downloaded_on, &a.name)));
        self.list_records(&mut out)?;
        Ok(out)
    }

    /// Read `records/` into `out`.
    fn list_records(&self, out: &mut ExportListing) -> Result<(), LibraryError> {
        let dir = self.dir.join(RECORDS_DIR);
        let found = match listing(&dir) {
            Ok(found) => found,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok(()),
            Err(e) => return Err(io_error(&dir, &e, false)),
        };
        for file in found.names {
            let text = read_bytes(&dir.join(&file)).map(String::from_utf8);
            let problem = match text {
                Ok(Ok(text)) => match parse_export_record(&text) {
                    Ok(record) => {
                        let own = record.installation.record_file_name();
                        if own == file {
                            out.records.push(record);
                            continue;
                        }
                        ExportProblem::MisnamedRecord { file }
                    }
                    Err(RecordProblem::Newer(version)) => {
                        ExportProblem::NewerRecord { file, version }
                    }
                    Err(RecordProblem::Unreadable(reason)) => {
                        ExportProblem::UnreadableRecord { file, reason }
                    }
                },
                Ok(Err(_)) => ExportProblem::UnreadableRecord {
                    file,
                    reason: "not UTF-8".to_owned(),
                },
                Err(e) if super::files::is_not_downloaded(&e) => {
                    ExportProblem::RecordNotDownloaded { file }
                }
                Err(e) => ExportProblem::UnreadableRecord {
                    file,
                    reason: e.to_string(),
                },
            };
            out.problems.push(problem);
        }
        out.problems.extend(
            found
                .placeholders
                .into_iter()
                .map(|file| ExportProblem::RecordNotDownloaded { file }),
        );
        out.problems
            .extend(
                found
                    .undecodable
                    .into_iter()
                    .map(|file| ExportProblem::UnreadableRecord {
                        file,
                        reason: "its name is not UTF-8".to_owned(),
                    }),
            );
        out.problems.extend(
            found
                .temps
                .into_iter()
                .map(|name| ExportProblem::LeftoverTemp {
                    name: format!("{RECORDS_DIR}/{name}"),
                }),
        );
        Ok(())
    }

    /// Save a downloaded copy, written once under the name [`export_name`]
    /// gives it; the same bytes saved again the same day are found there and
    /// not written twice. Makes the folder and its `records/` when absent.
    ///
    /// # Errors
    ///
    /// [`LibraryError::BadName`] for a `downloaded_on` that is not
    /// `YYYY-MM-DD`; [`LibraryError::FileClash`] when other bytes hold the
    /// name; a write that fails.
    pub fn save(&self, bytes: &[u8], downloaded_on: &str) -> Result<ExportCopy, LibraryError> {
        let sha256 = sha256_hex(bytes);
        let name = export_name(downloaded_on, &sha256)?;
        for dir in [self.dir.clone(), self.dir.join(RECORDS_DIR)] {
            create_dir_new(&dir).map_err(|e| io_error(&dir, &e, true))?;
        }
        write_once(&self.dir.join(&name), bytes, &sha256)?;
        Ok(ExportCopy {
            name,
            downloaded_on: downloaded_on.to_owned(),
            digest_prefix: sha256[..DIGEST_PREFIX_HEX].to_owned(),
            size: bytes.len() as u64,
            not_downloaded: false,
        })
    }

    /// A copy's bytes, checked against the digest in its name.
    ///
    /// # Errors
    ///
    /// [`LibraryError::NotDownloaded`] for a placeholder;
    /// [`LibraryError::DigestMismatch`] when the bytes are not the ones saved
    /// (changed, or cut short); [`LibraryError::BadName`] for a copy whose
    /// name is not a copy's with its own day and digest prefix;
    /// [`LibraryError::Io`] for a folder that is a link; a read that fails.
    pub fn read(&self, copy: &ExportCopy) -> Result<ExportRead, LibraryError> {
        let path = self.check_copy(copy)?;
        self.check_folders()?;
        if copy.not_downloaded {
            return Err(LibraryError::NotDownloaded {
                folder: self.dir.display().to_string(),
                name: copy.name.clone(),
            });
        }
        let bytes = read_bytes(&path).map_err(|e| io_error(&path, &e, false))?;
        let sha256 = sha256_hex(&bytes);
        if sha256[..DIGEST_PREFIX_HEX] != copy.digest_prefix {
            return Err(LibraryError::DigestMismatch {
                folder: folder_label(&self.dir),
                name: copy.name.clone(),
                expected: copy.digest_prefix.clone(),
                found: sha256,
            });
        }
        Ok(ExportRead { bytes, sha256 })
    }

    /// Write `who`'s record: it uses `copy`, whose whole digest is `sha256`
    /// (from [`ExportStore::read`] or the bytes saved). Replaces its earlier
    /// record; no other installation's record is touched.
    ///
    /// # Errors
    ///
    /// [`LibraryError::DigestMismatch`] when `sha256` is not 64 lowercase hex
    /// digits starting with the copy's prefix; [`LibraryError::BadInstallation`]
    /// or [`LibraryError::BadName`] for an installation [`Installation::new`]
    /// refuses or a copy that is not what its name says;
    /// [`LibraryError::Io`] for a folder that is a link; a write that fails.
    pub fn record_use(
        &self,
        who: &Installation,
        copy: &ExportCopy,
        sha256: &str,
    ) -> Result<(), LibraryError> {
        super::save::check_who(who)?;
        self.check_copy(copy)?;
        self.check_folders()?;
        if !is_hex(sha256, 64) || sha256[..DIGEST_PREFIX_HEX] != copy.digest_prefix {
            return Err(LibraryError::DigestMismatch {
                folder: folder_label(&self.dir),
                name: copy.name.clone(),
                expected: copy.digest_prefix.clone(),
                found: sha256.to_owned(),
            });
        }
        let record = ExportRecord {
            installation: who.clone(),
            name: copy.name.clone(),
            sha256: sha256.to_owned(),
            size: copy.size,
            downloaded_on: copy.downloaded_on.clone(),
            recorded_at: super::save::now(),
        };
        let dir = self.dir.join(RECORDS_DIR);
        create_dir_new(&dir).map_err(|e| io_error(&dir, &e, true))?;
        write_replace(
            &dir.join(component(&who.record_file_name())?),
            render_export_record(&record).as_bytes(),
        )
    }

    /// Remove every downloaded copy older than `keep` (the copy just recorded,
    /// which a synced folder may not show a record for yet) that no record
    /// names. A copy of `keep`'s day or later is never removed: another app may
    /// have just saved it and not yet recorded it.
    /// Nothing is removed when any record cannot be accounted for (unreadable,
    /// newer, misnamed or not downloaded): `withheld` says which. A copy
    /// that cannot be removed is listed in `failed`, never an error.
    ///
    /// # Errors
    ///
    /// [`LibraryError::BadName`] for a `keep` that is not what it says, as
    /// [`ExportStore::read`] refuses it: its day decides what is removed, so
    /// one that is not a copy's day removes nothing (#902). The folder cannot
    /// be listed.
    pub fn remove_unused(&self, keep: &ExportCopy) -> Result<ExportRemoval, LibraryError> {
        self.check_copy(keep)?;
        let found = self.list()?;
        let mut out = ExportRemoval::default();
        if let Some(problem) = found.problems.iter().find(|p| p.hides_a_user()) {
            out.withheld = Some(problem.describe());
            return Ok(out);
        }
        for copy in found.copies {
            let used = copy.downloaded_on >= keep.downloaded_on
                || copy.not_downloaded
                || found.records.iter().any(|r| r.name == copy.name);
            if used {
                continue;
            }
            match remove_file(&self.dir.join(&copy.name)) {
                Ok(()) => out.removed.push(copy.name),
                Err(e) => out.failed.push((copy.name, e.to_string())),
            }
        }
        out.removed.sort();
        Ok(out)
    }
}
