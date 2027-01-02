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

//! The shared paper library (`bmlib::library`) for the apps: open a folder the
//! user chose, scan it, find a paper or a file, read a file with its digest
//! checked, save, record a use, release, and remove.
//!
//! **What comes in is validated** by bmlib's own constructors: identifiers by
//! `PaperIds::canonical` (raw values are accepted and come back canonical), an
//! installation by `Installation::new`. A refusal is the same [`LibraryError`]
//! bmlib returns. File and folder names are checked where bmlib uses them.
//!
//! **Every [`PaperLibrary`] call but `root` does disk I/O on the calling
//! thread**; call them off the main thread. A [`LibraryScan`] is a snapshot: a
//! later save does not change it.
//!
//! Values going out are copied with exhaustive destructuring, so a field bmlib
//! adds fails to compile here until it is carried across. Add fields only at
//! the end (Kotlin destructures by position).

use std::path::Path;
use std::sync::Arc;

use bmlib::library as lib;

// ---------------------------------------------------------------------------
// Records
// ---------------------------------------------------------------------------

/// What a stored source file is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, uniffi::Enum)]
pub enum SourceKind {
    /// A PDF.
    Pdf,
    /// JATS XML.
    Jats,
    /// An HTML page.
    Html,
    /// Markdown.
    Markdown,
    /// Plain text.
    Text,
}

impl From<lib::SourceKind> for SourceKind {
    fn from(k: lib::SourceKind) -> Self {
        match k {
            lib::SourceKind::Pdf => Self::Pdf,
            lib::SourceKind::Jats => Self::Jats,
            lib::SourceKind::Html => Self::Html,
            lib::SourceKind::Markdown => Self::Markdown,
            lib::SourceKind::Text => Self::Text,
        }
    }
}

impl From<SourceKind> for lib::SourceKind {
    fn from(k: SourceKind) -> Self {
        match k {
            SourceKind::Pdf => Self::Pdf,
            SourceKind::Jats => Self::Jats,
            SourceKind::Html => Self::Html,
            SourceKind::Markdown => Self::Markdown,
            SourceKind::Text => Self::Text,
        }
    }
}

/// A paper's identifiers. Coming out of the library each is canonical or
/// `None`; going in, raw values are canonicalised and blank ones dropped.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct PaperIds {
    /// PubMed ID: digits without leading zeros, or `PPR` and digits.
    pub pmid: Option<String>,
    /// DOI: lower-case, starting `10.` and holding a `/`.
    pub doi: Option<String>,
    /// PubMed Central ID: `PMC` and digits without leading zeros.
    pub pmcid: Option<String>,
}

impl From<lib::PaperIds> for PaperIds {
    fn from(ids: lib::PaperIds) -> Self {
        let lib::PaperIds { pmid, doi, pmcid } = ids;
        Self { pmid, doi, pmcid }
    }
}

impl TryFrom<PaperIds> for lib::PaperIds {
    type Error = LibraryError;
    fn try_from(ids: PaperIds) -> Result<Self, LibraryError> {
        let PaperIds { pmid, doi, pmcid } = ids;
        Ok(lib::PaperIds::canonical(
            pmid.as_deref(),
            doi.as_deref(),
            pmcid.as_deref(),
        )?)
    }
}

/// What an app knows of a paper: its identifiers and what names its folder.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct PaperInfo {
    /// The paper's identifiers.
    pub ids: PaperIds,
    /// Its title.
    pub title: Option<String>,
    /// Its publication year.
    pub year: Option<i32>,
    /// Its first author's name.
    pub first_author: Option<String>,
}

impl From<lib::PaperInfo> for PaperInfo {
    fn from(p: lib::PaperInfo) -> Self {
        let lib::PaperInfo {
            ids,
            title,
            year,
            first_author,
        } = p;
        Self {
            ids: ids.into(),
            title,
            year,
            first_author,
        }
    }
}

impl TryFrom<PaperInfo> for lib::PaperInfo {
    type Error = LibraryError;
    fn try_from(p: PaperInfo) -> Result<Self, LibraryError> {
        let PaperInfo {
            ids,
            title,
            year,
            first_author,
        } = p;
        Ok(Self {
            ids: ids.try_into()?,
            title,
            year,
            first_author,
        })
    }
}

/// One app on one machine, which writes its own record per paper.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct Installation {
    /// The app, `[a-z0-9]{1,40}`.
    pub app: String,
    /// This installation, `[a-z0-9-]{1,64}`. Generate it once and keep it.
    pub id: String,
    /// A name a person recognises, such as the machine's: 1 to 200
    /// characters, no control or bidirectional control characters and no
    /// line or paragraph separator (U+2028, U+2029).
    pub label: String,
}

impl From<lib::Installation> for Installation {
    fn from(i: lib::Installation) -> Self {
        let lib::Installation { app, id, label } = i;
        Self { app, id, label }
    }
}

impl TryFrom<Installation> for lib::Installation {
    type Error = LibraryError;
    fn try_from(i: Installation) -> Result<Self, LibraryError> {
        Ok(lib::Installation::new(&i.app, &i.id, &i.label)?)
    }
}

/// A source file in a paper's folder, with the digest it should have. An app
/// stores `sha256` and `kind`, and finds the file again with
/// [`LibraryScan::find_digest`] given both.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct FileRef {
    /// The paper's folder, under `papers/`.
    pub folder: String,
    /// The file's name in the folder.
    pub name: String,
    /// The full SHA-256 the bytes must have, 64 lowercase hex digits.
    pub sha256: String,
    /// What the file is.
    pub kind: SourceKind,
}

impl From<lib::FileRef> for FileRef {
    fn from(f: lib::FileRef) -> Self {
        let lib::FileRef {
            folder,
            name,
            sha256,
            kind,
        } = f;
        Self {
            folder,
            name,
            sha256,
            kind: kind.into(),
        }
    }
}

impl From<FileRef> for lib::FileRef {
    fn from(f: FileRef) -> Self {
        let FileRef {
            folder,
            name,
            sha256,
            kind,
        } = f;
        Self {
            folder,
            name,
            sha256,
            kind: kind.into(),
        }
    }
}

/// One source file an installation's record lists.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct FileEntry {
    /// The SHA-256 of the bytes, 64 lowercase hex digits.
    pub sha256: String,
    /// What the file is.
    pub kind: SourceKind,
    /// Its name in the folder.
    pub name: String,
    /// Where the bytes came from, such as a repository's name; may be empty.
    pub origin: String,
    /// Its size in bytes.
    pub size: i64,
    /// When it was saved, as the writer formatted it.
    pub saved_at: String,
}

impl From<lib::FileEntry> for FileEntry {
    fn from(e: lib::FileEntry) -> Self {
        let lib::FileEntry {
            sha256,
            kind,
            name,
            origin,
            size,
            saved_at,
        } = e;
        Self {
            sha256,
            kind: kind.into(),
            name,
            origin,
            size: crate::signed(size),
            saved_at,
        }
    }
}

/// One installation's account of a paper (bmlib's `Record`).
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct LibraryRecord {
    /// Who wrote the record.
    pub installation: Installation,
    /// What it knows of the paper.
    pub paper: PaperInfo,
    /// The files it uses.
    pub files: Vec<FileEntry>,
}

impl From<lib::Record> for LibraryRecord {
    fn from(r: lib::Record) -> Self {
        let lib::Record {
            installation,
            paper,
            files,
        } = r;
        Self {
            installation: installation.into(),
            paper: paper.into(),
            files: files.into_iter().map(Into::into).collect(),
        }
    }
}

/// One paper's folder as found on disk.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct PaperFolder {
    /// The folder's name under `papers/`.
    pub folder: String,
    /// The union of the records' identifiers; the first record wins a
    /// conflict, which the scan reports as [`LibraryProblem::ConflictingIds`].
    pub ids: PaperIds,
    /// The valid, correctly named records, by file name.
    pub records: Vec<LibraryRecord>,
    /// The source files present, by name. A name that is not UTF-8 is left
    /// out and shown only as a [`LibraryProblem::UndecodableName`]; such a
    /// file is still deleted with its folder by `remove_folder` (#796). A
    /// symbolic link (to a file or a folder), FIFO, device or socket is left
    /// out too, shown as a [`LibraryProblem::SpecialFile`] (#778), and so is a
    /// folder, shown as a [`LibraryProblem::StrayFolder`] (#855).
    pub files_on_disk: Vec<String>,
}

impl From<&lib::PaperFolder> for PaperFolder {
    fn from(f: &lib::PaperFolder) -> Self {
        let lib::PaperFolder {
            folder,
            records,
            files_on_disk,
        } = f;
        Self {
            folder: folder.clone(),
            ids: f.ids().into(),
            records: records.iter().cloned().map(Into::into).collect(),
            files_on_disk: files_on_disk.clone(),
        }
    }
}

/// Who uses a file, from [`LibraryScan::used_by`].
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct FileUsers {
    /// The installations whose record in the folder lists the file.
    pub installations: Vec<Installation>,
    /// `false` when the folder holds a record the scan could not count
    /// (unreadable, newer, misnamed, not downloaded, or a record write in
    /// flight; see [`LibraryScan::problems`]), so others may use the file too.
    /// Say so before offering to remove it.
    pub complete: bool,
}

/// The folder of a record the scan found and did not count, if `p` is one.
fn uncounted_record(p: &lib::Problem) -> Option<&str> {
    use lib::Problem as P;
    match p {
        P::UnreadableRecord { folder, .. }
        | P::UnreadableFolder { folder, .. }
        | P::NewerRecord { folder, .. }
        | P::RecordNotDownloaded { folder, .. }
        | P::MisnamedRecord { folder, .. } => Some(folder),
        // A temp in `records/` may be a record not yet written in full.
        P::LeftoverTemp { folder, name } if name.starts_with(&format!("{}/", lib::RECORDS_DIR)) => {
            Some(folder)
        }
        P::LeftoverTemp { .. }
        | P::ConflictingIds { .. }
        // The record is read and counted; only its display text was cleaned.
        | P::BidiControl { .. }
        | P::UnrecordedFile { .. }
        | P::StrayEntry { .. }
        | P::BadFolderName { .. }
        | P::UndecodableName { .. }
        | P::SpecialFile { .. }
        | P::StrayFolder { .. } => None,
    }
}

/// `sha256` if it is 64 lowercase hex digits, the only digests the library
/// names files by; else `BadIdentifier` (field `"sha256"`), where bmlib would
/// match nothing and so answer "not found", "nobody" or "released".
fn check_digest(sha256: &str) -> Result<(), LibraryError> {
    let hex = |b: u8| b.is_ascii_digit() || (b'a'..=b'f').contains(&b);
    if sha256.len() == 64 && sha256.bytes().all(hex) {
        return Ok(());
    }
    Err(lib::LibraryError::BadIdentifier {
        field: "sha256",
        value: sha256.to_owned(),
    }
    .into())
}

/// Something odd a scan found and did not use.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Enum)]
pub enum LibraryProblem {
    /// A record file could not be read, is not a valid record, or its name is
    /// not UTF-8 (shown lossily).
    UnreadableRecord {
        /// The paper's folder.
        folder: String,
        /// The record file.
        file: String,
        /// Why.
        reason: String,
    },
    /// A paper folder or its `records/` directory could not be listed.
    UnreadableFolder {
        /// The paper's folder.
        folder: String,
        /// Why.
        reason: String,
    },
    /// A record written by a newer layout.
    NewerRecord {
        /// The paper's folder.
        folder: String,
        /// The record file.
        file: String,
        /// Its version.
        version: i64,
    },
    /// A record present only as an iCloud placeholder or evicted (dataless):
    /// its installation's uses are unknown until it is downloaded.
    RecordNotDownloaded {
        /// The paper's folder.
        folder: String,
        /// The record file it stands for.
        file: String,
    },
    /// A temporary file of an atomic write, in flight or left by a crash.
    /// Never deleted.
    LeftoverTemp {
        /// The paper's folder.
        folder: String,
        /// The file, as `records/<name>` when it is in `records/`.
        name: String,
    },
    /// A valid record whose file name is not its installation's.
    MisnamedRecord {
        /// The paper's folder.
        folder: String,
        /// The record file.
        file: String,
    },
    /// Two records of one folder hold different values for one identifier.
    ConflictingIds {
        /// The paper's folder.
        folder: String,
        /// `"pmid"`, `"doi"` or `"pmcid"`.
        field: String,
    },
    /// A record's title, first author or a file's origin held a
    /// bidirectional control as stored, which can make text read as
    /// something else. The record is used, with a space there (#865).
    BidiControl {
        /// The paper's folder.
        folder: String,
        /// The record file.
        file: String,
        /// `"title"`, `"first_author"` or `"origin"`.
        field: String,
    },
    /// A source file no valid record lists.
    UnrecordedFile {
        /// The paper's folder.
        folder: String,
        /// The file.
        name: String,
    },
    /// An entry of `papers/` that is not a folder, a symbolic link to one
    /// included, or whose name is not UTF-8 (shown lossily).
    StrayEntry {
        /// The entry.
        name: String,
    },
    /// A paper folder named so that bmlib cannot address it (`con`, say). It is
    /// still scanned and listed, but every call naming it fails with `BadName`
    /// until the user renames it (#789).
    BadFolderName {
        /// The paper's folder.
        folder: String,
    },
    /// A file or folder in a paper folder whose name is not UTF-8, shown
    /// lossily. It is not among the folder's files: only show it, never pass
    /// it back as a file name; ask the user to rename it (#796).
    UndecodableName {
        /// The paper's folder.
        folder: String,
        /// The entry's name, lossily.
        name: String,
    },
    /// An entry of a paper folder that is neither a regular file nor a folder
    /// itself: a symbolic link, a FIFO, a device or a socket. It is not among
    /// the folder's files, since reading, noting or saving over it is refused
    /// (`not a regular file`); `remove_file` removes the entry itself, never
    /// what a link points to (#778).
    SpecialFile {
        /// The paper's folder.
        folder: String,
        /// The entry.
        name: String,
    },
    /// A folder itself in a paper folder (`records/` aside) or in its
    /// `records/`, its name not starting with `.` (ignored, as a file's is).
    /// bmlib never makes one, so its contents are no paper's files or records
    /// and are not read; `remove_folder` still deletes them with the paper
    /// (#855).
    StrayFolder {
        /// The paper's folder.
        folder: String,
        /// The folder's name, as `records/<name>` when in `records/`.
        name: String,
    },
}

impl From<&lib::Problem> for LibraryProblem {
    fn from(p: &lib::Problem) -> Self {
        use lib::Problem as P;
        match p.clone() {
            P::UnreadableRecord {
                folder,
                file,
                reason,
            } => Self::UnreadableRecord {
                folder,
                file,
                reason,
            },
            P::UnreadableFolder { folder, reason } => Self::UnreadableFolder { folder, reason },
            P::NewerRecord {
                folder,
                file,
                version,
            } => Self::NewerRecord {
                folder,
                file,
                version: crate::signed(version),
            },
            P::RecordNotDownloaded { folder, file } => Self::RecordNotDownloaded { folder, file },
            P::LeftoverTemp { folder, name } => Self::LeftoverTemp { folder, name },
            P::MisnamedRecord { folder, file } => Self::MisnamedRecord { folder, file },
            P::ConflictingIds { folder, field } => Self::ConflictingIds {
                folder,
                field: field.to_owned(),
            },
            P::BidiControl {
                folder,
                file,
                field,
            } => Self::BidiControl {
                folder,
                file,
                field: field.to_owned(),
            },
            P::UnrecordedFile { folder, name } => Self::UnrecordedFile { folder, name },
            P::StrayEntry { name } => Self::StrayEntry { name },
            P::BadFolderName { folder } => Self::BadFolderName { folder },
            P::UndecodableName { folder, name } => Self::UndecodableName { folder, name },
            P::SpecialFile { folder, name } => Self::SpecialFile { folder, name },
            P::StrayFolder { folder, name } => Self::StrayFolder { folder, name },
        }
    }
}

// ---------------------------------------------------------------------------
// Errors
// ---------------------------------------------------------------------------

/// Why a library call failed: bmlib's `LibraryError`, case for case. Paths are
/// strings. Its exported `Display` is bmlib's own wording, fit to show the
/// user: Kotlin's `toString()` (not `message`, which is UniFFI's field list),
/// and Swift's `description`, which `errorDescription` reads once the app adds
/// `extension LibraryError: CustomStringConvertible {}` (UniFFI 0.32.2 leaves
/// the conformance out). No field is named `message`, which collides with
/// Kotlin's `Throwable.message`.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Error)]
#[uniffi::export(Display)]
pub enum LibraryError {
    /// From [`PaperLibrary::open`] only: the library's folder is missing or not
    /// a folder (an unmounted drive, a revoked bookmark). The library may come
    /// back, so offer to try again rather than choosing another folder. Once
    /// open, a folder that vanishes reads as `Io` from `scan` and `save`,
    /// `Missing` from `read`, `record_use`, `remove_file` and `remove_folder`,
    /// and `release` succeeds (there is nothing to release).
    Unreachable {
        /// The folder.
        path: String,
        /// Why.
        reason: String,
    },
    /// The folder holds something other than a library.
    NotALibrary {
        /// The folder.
        path: String,
        /// Why.
        reason: String,
    },
    /// The library's layout is newer than this bmlib.
    NewerLibrary {
        /// Its layout version.
        version: i64,
    },
    /// The library cannot be written.
    ReadOnly {
        /// What could not be written.
        path: String,
    },
    /// An identifier is not valid.
    BadIdentifier {
        /// `"pmid"`, `"doi"` or `"pmcid"`; `"sha256"` from
        /// [`LibraryScan::find_digest`].
        field: String,
        /// The value refused.
        value: String,
    },
    /// An installation is not acceptable.
    BadInstallation {
        /// `"app"`, `"id"` or `"label"`.
        field: String,
        /// Why.
        reason: String,
    },
    /// A folder or file name that is not one plain path component.
    BadName {
        /// The name.
        name: String,
    },
    /// The file is not there. From [`PaperLibrary::remove_folder`], `folder` is
    /// `papers` and `name` the paper's folder.
    Missing {
        /// The paper's folder.
        folder: String,
        /// The file.
        name: String,
    },
    /// Only an iCloud placeholder is here, or the file is evicted (dataless):
    /// it is not downloaded yet.
    NotDownloaded {
        /// The paper's folder; the library's own folder, as a full path, for
        /// its marker.
        folder: String,
        /// The file.
        name: String,
    },
    /// The file's bytes are not the ones its digest names.
    DigestMismatch {
        /// The paper's folder.
        folder: String,
        /// The file.
        name: String,
        /// The digest asked for.
        expected: String,
        /// The digest of the bytes found.
        found: String,
    },
    /// A different file of that name is already there; nothing was overwritten.
    FileClash {
        /// The paper's folder (a full path before #755).
        folder: String,
        /// The file.
        name: String,
    },
    /// A record from a newer layout is in the way.
    NewerRecord {
        /// The paper's folder.
        folder: String,
        /// The record file.
        file: String,
        /// Its version.
        version: i64,
    },
    /// A JATS whose own identifiers name another paper (bmlib #766), from
    /// [`PaperLibrary::save`] and [`PaperLibrary::record_use`]: one in the
    /// paper's folder, or the one being saved (`folder` `None`). Nothing was
    /// written; offer the manual clear of a `folder`, or, with none, keep the
    /// file out as another paper's.
    ForeignJats {
        /// The paper's folder holding the JATS; `None` for the bytes being saved.
        folder: Option<String>,
        /// The JATS file.
        name: String,
        /// The first contradicting identifier: `"pmid"`, `"doi"` or `"pmcid"`.
        field: String,
        /// The JATS's own value.
        theirs: String,
        /// The paper's value.
        ours: String,
    },
    /// Any other failure: the file system's, or a record that cannot be read
    /// or written back, or no free folder name (the reason says which).
    Io {
        /// The path concerned.
        path: String,
        /// Why.
        reason: String,
    },
}

impl From<lib::LibraryError> for LibraryError {
    fn from(e: lib::LibraryError) -> Self {
        use lib::LibraryError as E;
        let s = |p: &Path| p.display().to_string();
        match e {
            E::Unreachable { path, reason } => Self::Unreachable {
                path: s(&path),
                reason,
            },
            E::NotALibrary { path, reason } => Self::NotALibrary {
                path: s(&path),
                reason,
            },
            E::NewerLibrary { version } => Self::NewerLibrary {
                version: crate::signed(version),
            },
            E::ReadOnly { path } => Self::ReadOnly { path: s(&path) },
            E::BadIdentifier { field, value } => Self::BadIdentifier {
                field: field.to_owned(),
                value,
            },
            E::BadInstallation { field, reason } => Self::BadInstallation {
                field: field.to_owned(),
                reason,
            },
            E::BadName { name } => Self::BadName { name },
            E::Missing { folder, name } => Self::Missing { folder, name },
            E::NotDownloaded { folder, name } => Self::NotDownloaded { folder, name },
            E::DigestMismatch {
                folder,
                name,
                expected,
                found,
            } => Self::DigestMismatch {
                folder,
                name,
                expected,
                found,
            },
            E::FileClash { folder, name } => Self::FileClash { folder, name },
            E::NewerRecord {
                folder,
                file,
                version,
            } => Self::NewerRecord {
                folder,
                file,
                version: crate::signed(version),
            },
            E::ForeignJats {
                folder,
                name,
                field,
                theirs,
                ours,
            } => Self::ForeignJats {
                folder,
                name,
                field: field.to_owned(),
                theirs,
                ours,
            },
            E::Io { path, reason } => Self::Io {
                path: s(&path),
                reason,
            },
        }
    }
}

/// The `&'static str` bmlib names a field with. bmlib and this module only
/// ever name these seven; anything else (an error the app built itself) reads
/// as `"value"`.
fn field_name(field: &str) -> &'static str {
    ["pmid", "doi", "pmcid", "sha256", "app", "id", "label"]
        .into_iter()
        .find(|f| *f == field)
        .unwrap_or("value")
}

impl LibraryError {
    /// The bmlib error this one was made from, for its wording.
    fn to_core(&self) -> lib::LibraryError {
        use lib::LibraryError as E;
        let p = |s: &str| std::path::PathBuf::from(s);
        match self.clone() {
            Self::Unreachable { path, reason } => E::Unreachable {
                path: p(&path),
                reason,
            },
            Self::NotALibrary { path, reason } => E::NotALibrary {
                path: p(&path),
                reason,
            },
            Self::NewerLibrary { version } => E::NewerLibrary {
                version: u64::try_from(version).unwrap_or(0),
            },
            Self::ReadOnly { path } => E::ReadOnly { path: p(&path) },
            Self::BadIdentifier { field, value } => E::BadIdentifier {
                field: field_name(&field),
                value,
            },
            Self::BadInstallation { field, reason } => E::BadInstallation {
                field: field_name(&field),
                reason,
            },
            Self::BadName { name } => E::BadName { name },
            Self::Missing { folder, name } => E::Missing { folder, name },
            Self::NotDownloaded { folder, name } => E::NotDownloaded { folder, name },
            Self::DigestMismatch {
                folder,
                name,
                expected,
                found,
            } => E::DigestMismatch {
                folder,
                name,
                expected,
                found,
            },
            Self::FileClash { folder, name } => E::FileClash { folder, name },
            Self::NewerRecord {
                folder,
                file,
                version,
            } => E::NewerRecord {
                folder,
                file,
                version: u32::try_from(version).unwrap_or(0),
            },
            Self::ForeignJats {
                folder,
                name,
                field,
                theirs,
                ours,
            } => E::ForeignJats {
                folder,
                name,
                field: field_name(&field),
                theirs,
                ours,
            },
            Self::Io { path, reason } => E::Io {
                path: p(&path),
                reason,
            },
        }
    }
}

impl std::fmt::Display for LibraryError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        self.to_core().fmt(f)
    }
}
impl std::error::Error for LibraryError {}

// ---------------------------------------------------------------------------
// Objects
// ---------------------------------------------------------------------------

/// What [`library_open_in`] settled on.
#[derive(Debug, uniffi::Record)]
pub struct ChosenLibrary {
    /// The library: the picked folder itself, or its folder `Paper library`.
    pub library: Arc<PaperLibrary>,
    /// Whether the call made the library; `false` when it was there already.
    /// Say which to the user: a second app that made one instead of finding
    /// the first app's has picked another folder.
    pub made: bool,
}

/// The library in the folder the user picked, made if there is none: the rule
/// for iOS, whose folder picker makes no folders, so that two apps come to the
/// same folder from the same pick. `picked` if it holds the marker; else its
/// folder `Paper library` if that does; else `Paper library` is made in
/// `picked` and a library in it. An empty `picked` is not made a library
/// itself, as [`PaperLibrary::open`] would make it.
///
/// # Errors
///
/// What [`PaperLibrary::open`] returns, for `picked` or the folder used; and
/// `NotALibrary` when there is no library yet and `picked` can be seen to lie
/// inside one (its `papers` folder, say).
#[uniffi::export]
pub fn library_open_in(picked: String) -> Result<ChosenLibrary, LibraryError> {
    let chosen = lib::Library::open_in(Path::new(&picked))?;
    Ok(ChosenLibrary {
        library: Arc::new(PaperLibrary(chosen.library)),
        made: chosen.made,
    })
}

/// A library folder, opened and checked.
///
/// Not `Library`: every UniFFI Kotlin binding imports `com.sun.jna.Library`,
/// which would shadow a class of that name and break the Android build.
#[derive(Debug, uniffi::Object)]
pub struct PaperLibrary(lib::Library);

impl PaperLibrary {
    /// The core library, for this crate's other modules.
    pub(crate) fn inner(&self) -> &lib::Library {
        &self.0
    }
}

#[uniffi::export]
impl PaperLibrary {
    /// Open the library at `root`, creating it in an empty folder. On macOS and
    /// iOS, `root` is the path of the resolved security-scoped bookmark, whose
    /// access the app holds for as long as it uses the library.
    ///
    /// # Errors
    ///
    /// `Unreachable` (missing or not a folder), `NotALibrary` (holds other
    /// things), `NewerLibrary`, `ReadOnly` or `Io`.
    #[uniffi::constructor]
    pub fn open(root: String) -> Result<Arc<Self>, LibraryError> {
        Ok(Arc::new(Self(lib::Library::open(Path::new(&root))?)))
    }

    /// The library already in the folder the user picked: `picked` itself if
    /// it holds the marker, else its folder `Paper library` if that does. It
    /// never makes a library, so one that is gone is reported and not replaced
    /// by an empty one: the call for a bookmark resolved at launch, where
    /// [`library_open_in`] is the call for a fresh pick.
    ///
    /// # Errors
    ///
    /// `NotALibrary` when neither folder holds a marker; otherwise what
    /// [`PaperLibrary::open`] returns for a folder that holds one.
    #[uniffi::constructor]
    pub fn find_in(picked: String) -> Result<Arc<Self>, LibraryError> {
        Ok(Arc::new(Self(lib::Library::find_in(Path::new(&picked))?)))
    }

    /// The library's folder: as given to [`PaperLibrary::open`], or the one
    /// [`library_open_in`] or [`PaperLibrary::find_in`] settled on.
    pub fn root(&self) -> String {
        self.0.root().display().to_string()
    }

    /// Read every paper folder. Never writes.
    ///
    /// # Errors
    ///
    /// `Io` when `papers/` cannot be listed; trouble inside a folder is a
    /// [`LibraryScan::problems`] entry instead.
    pub fn scan(&self) -> Result<Arc<LibraryScan>, LibraryError> {
        Ok(Arc::new(LibraryScan(self.0.scan()?)))
    }

    /// A file's bytes, checked against `file.sha256`.
    ///
    /// # Errors
    ///
    /// `BadName`, `NotDownloaded`, `Missing`, `DigestMismatch` or `Io`.
    pub fn read(&self, file: FileRef) -> Result<Vec<u8>, LibraryError> {
        Ok(self.0.read(&file.into())?)
    }

    /// Save `bytes` for `paper` and note them in `who`'s record. Bytes already
    /// in the library are not written again: the use goes to the folder that
    /// holds them. Returns where the file is. The record holds the title,
    /// first author and `origin` with each control or bidi character, and each
    /// line or paragraph separator, as a space, so a scan can return text that
    /// differs from the text passed.
    ///
    /// # Errors
    ///
    /// `BadInstallation` or `BadIdentifier` (nothing written), `FileClash`
    /// (nothing overwritten), `NewerRecord`, `NotDownloaded`, `ReadOnly` or
    /// `Io`; `ForeignJats` when `bytes` are a JATS naming another paper or the
    /// folder holds one, and `NotDownloaded` or `DigestMismatch` when a JATS
    /// there cannot be checked (nothing written).
    pub fn save(
        &self,
        who: Installation,
        paper: PaperInfo,
        bytes: Vec<u8>,
        kind: SourceKind,
        origin: String,
    ) -> Result<FileRef, LibraryError> {
        let (who, paper) = (who.try_into()?, paper.try_into()?);
        Ok(self
            .0
            .save(&who, &paper, &bytes, kind.into(), &origin)?
            .into())
    }

    /// Note in `who`'s record that it uses `file`, a file already in the
    /// library (one another app saved, say). The bytes are read and checked
    /// first.
    ///
    /// # Errors
    ///
    /// `BadInstallation`, `BadIdentifier`, `NewerRecord`, `ReadOnly` or `Io`
    /// as for [`PaperLibrary::save`]; `Missing`, `NotDownloaded` or
    /// `DigestMismatch` from reading the file (`NotDownloaded` also when
    /// `who`'s own record is only a placeholder), and `BadName` for a name that
    /// is not one path component or not the library's name for those bytes
    /// (nothing written); `ForeignJats` when the file is a JATS naming another
    /// paper or its folder holds one, another JATS there that cannot be read
    /// failing as reading it does (nothing written).
    pub fn record_use(
        &self,
        who: Installation,
        paper: PaperInfo,
        file: FileRef,
    ) -> Result<(), LibraryError> {
        let (who, paper) = (who.try_into()?, paper.try_into()?);
        Ok(self.0.record_use(&who, &paper, &file.into())?)
    }

    /// Drop the file with `file.sha256` and `file.kind` from `who`'s record in
    /// `file.folder` (`file.name` need only be a plain name). The file and
    /// other records stay. A file the record does not list, or a folder `who`
    /// has no record in, is already released, so that is `Ok`.
    ///
    /// # Errors
    ///
    /// `BadInstallation`, `BadName`, `NewerRecord`, `NotDownloaded`,
    /// `ReadOnly` or `Io`; `BadIdentifier` (field `"sha256"`) for a digest
    /// that is not 64 lowercase hex digits, which would match nothing and so
    /// read as released (nothing written).
    pub fn release(&self, who: Installation, file: FileRef) -> Result<(), LibraryError> {
        let who = who.try_into()?;
        check_digest(&file.sha256)?;
        Ok(self.0.release(&who, &file.into())?)
    }

    /// Delete the source file `file.folder`/`file.name`: the user's manual
    /// clear, never automatic. `sha256` and `kind` are not checked.
    ///
    /// # Errors
    ///
    /// `BadName`, `Missing`, `ReadOnly` or `Io`.
    pub fn remove_file(&self, file: FileRef) -> Result<(), LibraryError> {
        Ok(self.0.remove_file(&file.into())?)
    }

    /// Delete a paper's whole folder, records included: the user's manual
    /// clear, never automatic. Files whose names are not UTF-8 go with it,
    /// though `files_on_disk` does not list them (#796), as do folders inside
    /// it ([`LibraryProblem::StrayFolder`], #855) and entries whose names start
    /// with `.`, which a scan does not list at all.
    ///
    /// # Errors
    ///
    /// `BadName`, `Missing`, `ReadOnly` or `Io`.
    pub fn remove_folder(&self, folder: String) -> Result<(), LibraryError> {
        Ok(self.0.remove_folder(&folder)?)
    }
}

/// What [`PaperLibrary::scan`] found: a snapshot, unchanged by later saves.
#[derive(Debug, uniffi::Object)]
pub struct LibraryScan(lib::Scan);

#[uniffi::export]
impl LibraryScan {
    /// Every paper folder, ordered by name.
    pub fn folders(&self) -> Vec<PaperFolder> {
        // Destructured so a field bmlib adds to `Scan` fails to compile here.
        let lib::Scan {
            folders,
            problems: _,
        } = &self.0;
        folders.iter().map(Into::into).collect()
    }

    /// Everything odd, in the order found.
    pub fn problems(&self) -> Vec<LibraryProblem> {
        self.0.problems.iter().map(Into::into).collect()
    }

    /// Every folder of the paper(s) matching `ids`: a paper split across
    /// folders by its identifiers comes back whole.
    ///
    /// # Errors
    ///
    /// `BadIdentifier` for an identifier that is not valid.
    pub fn find(&self, ids: PaperIds) -> Result<Vec<PaperFolder>, LibraryError> {
        let ids = ids.try_into()?;
        Ok(lib::find(&self.0, &ids)
            .into_iter()
            .map(Into::into)
            .collect())
    }

    /// The file named for `sha256`, if any; with `kind`, only the file stored
    /// as that kind (the same bytes saved as two kinds are two files). Only
    /// the name is looked at; [`PaperLibrary::read`] checks the bytes.
    ///
    /// # Errors
    ///
    /// `BadIdentifier` (field `"sha256"`) for a digest that is not 64
    /// lowercase hex digits, which bmlib would answer with "not found".
    pub fn find_digest(
        &self,
        sha256: String,
        kind: Option<SourceKind>,
    ) -> Result<Option<FileRef>, LibraryError> {
        check_digest(&sha256)?;
        Ok(lib::find_digest(&self.0, &sha256, kind.map(Into::into)).map(Into::into))
    }

    /// Every folder's index into [`LibraryScan::folders`], grouped into the
    /// folders that are one paper (a folder alone is a group of one); each
    /// group and the list sorted. An index is an `i32`, which is what Kotlin
    /// indexes a list with.
    pub fn group(&self) -> Vec<Vec<i32>> {
        lib::group(&self.0)
            .into_iter()
            .map(|g| {
                g.into_iter()
                    .map(|i| i32::try_from(i).unwrap_or(i32::MAX))
                    .collect()
            })
            .collect()
    }

    /// The installations whose record in `folder` lists a file with this
    /// digest, and whether that list is complete; `None` for a folder the scan
    /// did not find.
    ///
    /// # Errors
    ///
    /// `BadIdentifier` (field `"sha256"`) for a digest that is not 64
    /// lowercase hex digits, which would otherwise read as "nobody".
    pub fn used_by(
        &self,
        folder: String,
        sha256: String,
    ) -> Result<Option<FileUsers>, LibraryError> {
        check_digest(&sha256)?;
        let Some(f) = self.0.folders.iter().find(|f| f.folder == folder) else {
            return Ok(None);
        };
        Ok(Some(FileUsers {
            installations: f
                .used_by(&sha256)
                .into_iter()
                .cloned()
                .map(Into::into)
                .collect(),
            complete: !self
                .0
                .problems
                .iter()
                .any(|p| uncounted_record(p) == Some(folder.as_str())),
        }))
    }

    /// The paper's newest source file of `kind` that may be served for `ids`,
    /// not yet read: the full-text service's rule (`newest_source`), for an
    /// app whose own lookup chain reads the library. Only a file a record lists
    /// under identifiers not contradicting `ids` is chosen, newest by
    /// `saved_at`. Read it with [`PaperLibrary::read`], which checks its
    /// digest; a file that fails that check is to be reported, not passed
    /// over for an older one.
    ///
    /// # Errors
    ///
    /// `BadIdentifier` for an identifier that is not valid.
    pub fn newest_source(
        &self,
        ids: PaperIds,
        kind: SourceKind,
    ) -> Result<Option<FileRef>, LibraryError> {
        let ids = ids.try_into()?;
        Ok(bmlib::fulltext::newest_source(&self.0, &ids, kind.into()).map(Into::into))
    }

    /// Whether `who`'s record in `file.folder` already lists `file` (digest
    /// and kind): the service's check before it notes a use (`lists_use`).
    /// When it does not, note the use with [`PaperLibrary::record_use`].
    ///
    /// # Errors
    ///
    /// `BadInstallation` naming the field that is not acceptable;
    /// `BadIdentifier` (field `"sha256"`) for a digest that is not 64
    /// lowercase hex digits, which would otherwise read as "not listed".
    pub fn lists_use(&self, who: Installation, file: FileRef) -> Result<bool, LibraryError> {
        let who = who.try_into()?;
        check_digest(&file.sha256)?;
        Ok(bmlib::fulltext::lists_use(&self.0, &who, &file.into()))
    }
}

/// A request's identifiers as the library's, with the fields refused.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct LibraryIds {
    /// The identifiers that are valid, canonical.
    pub ids: PaperIds,
    /// The fields refused, as `"pmid"`, `"doi"` or `"pmc_id"`, in that order.
    pub dropped: Vec<String>,
}

/// Where two sets of identifiers name different papers.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct IdContradiction {
    /// The field, as `"pmid"`, `"doi"` or `"pmc_id"`.
    pub field: String,
    /// The first set's value.
    pub theirs: String,
    /// The second set's value.
    pub ours: String,
}

// ---------------------------------------------------------------------------
// Functions
// ---------------------------------------------------------------------------

/// Canonical identifiers from raw ones; blank values become `None`. Use it to
/// check identifiers before storing them.
///
/// # Errors
///
/// `BadIdentifier` naming the first field that is not valid.
#[uniffi::export]
pub fn paper_ids_canonical(
    pmid: Option<String>,
    doi: Option<String>,
    pmcid: Option<String>,
) -> Result<PaperIds, LibraryError> {
    Ok(lib::PaperIds::try_from(PaperIds { pmid, doi, pmcid })?.into())
}

/// A validated installation.
///
/// # Errors
///
/// `BadInstallation` naming the field that is not acceptable.
#[uniffi::export]
pub fn installation_new(
    app: String,
    id: String,
    label: String,
) -> Result<Installation, LibraryError> {
    Ok(lib::Installation::new(&app, &id, &label)?.into())
}

/// A lookup's identifiers as the library's: each of `pmid`, `doi` and `pmcid`
/// made canonical on its own, so one bad value costs only that identifier
/// (the full-text service's `library_ids`; blank and absent are the same).
/// Unlike [`paper_ids_canonical`], it never fails: what it refuses is listed.
#[uniffi::export]
pub fn library_ids(pmid: Option<String>, doi: Option<String>, pmcid: Option<String>) -> LibraryIds {
    let (ids, dropped) = bmlib::fulltext::library_ids(
        pmid.as_deref().unwrap_or(""),
        doi.as_deref(),
        pmcid.as_deref(),
    );
    LibraryIds {
        ids: ids.into(),
        dropped: dropped.into_iter().map(str::to_owned).collect(),
    }
}

/// The first identifier on which `theirs` contradicts `ours`, or `None` when
/// they agree; a field absent on either side agrees. The full-text service's
/// rule (`contradiction`) for a library JATS's own identifiers (from
/// [`parse_jats`](crate::parse_jats), through [`library_ids`]) against the
/// request's: a contradiction means the file is another paper's.
///
/// # Errors
///
/// `BadIdentifier` for an identifier that is not valid.
#[uniffi::export]
pub fn paper_ids_contradiction(
    theirs: PaperIds,
    ours: PaperIds,
) -> Result<Option<IdContradiction>, LibraryError> {
    let (theirs, ours): (lib::PaperIds, lib::PaperIds) = (theirs.try_into()?, ours.try_into()?);
    Ok(
        bmlib::fulltext::contradiction(&theirs, &ours).map(|(field, theirs, ours)| {
            IdContradiction {
                field: field.to_owned(),
                theirs: theirs.to_owned(),
                ours: ours.to_owned(),
            }
        }),
    )
}

#[cfg(test)]
#[path = "library_tests.rs"]
mod tests;
