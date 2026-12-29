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

//! The Retraction Watch export kept in a shared folder, over bmlib's
//! `library::retraction_watch`: a library's `retraction-watch/`
//! ([`PaperLibrary::retraction_watch`]) or a folder an app keeps in its own
//! storage ([`RetractionWatchStore::at`]). Copies are the CSV exactly as
//! downloaded, written once; each installation's record names the copy it
//! uses; [`RetractionWatchStore::remove_unused`] removes older copies no
//! record names. Build the lookup from a copy's bytes with [`RetractionIndex`].

use std::path::Path;
use std::sync::Arc;

use bmlib::library as lib;

use crate::{signed, Installation, LibraryError, PaperLibrary};

/// One copy of the export in the folder.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchCopy {
    /// Its file name, `export-YYYY-MM-DD-<12 hex>.csv`.
    pub name: String,
    /// The day it was downloaded, `YYYY-MM-DD`, from its name.
    pub downloaded_on: String,
    /// The first 12 hex digits of its SHA-256, from its name.
    pub digest_prefix: String,
    /// Its size in bytes; 0 while it is not downloaded.
    pub size: i64,
    /// Only an iCloud placeholder is there: listed, never read or removed.
    pub not_downloaded: bool,
}

impl From<lib::ExportCopy> for RetractionWatchCopy {
    fn from(c: lib::ExportCopy) -> Self {
        let lib::ExportCopy {
            name,
            downloaded_on,
            digest_prefix,
            size,
            not_downloaded,
        } = c;
        Self {
            name,
            downloaded_on,
            digest_prefix,
            size: signed(size),
            not_downloaded,
        }
    }
}

impl TryFrom<RetractionWatchCopy> for lib::ExportCopy {
    type Error = LibraryError;

    /// A copy an app passes back. Its size goes into the record
    /// `record_use` writes, so a negative one is refused as `BadName`, the
    /// error for a copy that is not what it says.
    fn try_from(c: RetractionWatchCopy) -> Result<Self, LibraryError> {
        let RetractionWatchCopy {
            name,
            downloaded_on,
            digest_prefix,
            size,
            not_downloaded,
        } = c;
        let Ok(size) = u64::try_from(size) else {
            return Err(LibraryError::BadName { name });
        };
        Ok(Self {
            name,
            downloaded_on,
            digest_prefix,
            size,
            not_downloaded,
        })
    }
}

/// An installation's record of the copy it uses.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchRecord {
    /// Who wrote it.
    pub installation: Installation,
    /// The copy's file name.
    pub name: String,
    /// The copy's SHA-256, 64 lowercase hex digits.
    pub sha256: String,
    /// The copy's size in bytes.
    pub size: i64,
    /// The day the copy was downloaded, `YYYY-MM-DD`.
    pub downloaded_on: String,
    /// When the record was written.
    pub recorded_at: String,
}

impl From<lib::ExportRecord> for RetractionWatchRecord {
    fn from(r: lib::ExportRecord) -> Self {
        let lib::ExportRecord {
            installation,
            name,
            sha256,
            size,
            downloaded_on,
            recorded_at,
        } = r;
        Self {
            installation: installation.into(),
            name,
            sha256,
            size: signed(size),
            downloaded_on,
            recorded_at,
        }
    }
}

/// Something in the folder that is neither a copy nor a readable record.
/// Every case but `StrayEntry` and `LeftoverTemp` withholds
/// [`RetractionWatchStore::remove_unused`].
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Enum)]
pub enum RetractionWatchProblem {
    /// Not a copy and not `records/`: a person's own, left alone.
    StrayEntry {
        /// Its name.
        name: String,
    },
    /// A temporary of an atomic write (`records/<name>` when in `records/`).
    LeftoverTemp {
        /// Its name.
        name: String,
    },
    /// A record that cannot be read.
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
        version: i64,
    },
    /// A readable record not named `<app>-<id>.json` after its installation.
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

impl From<lib::ExportProblem> for RetractionWatchProblem {
    fn from(p: lib::ExportProblem) -> Self {
        use lib::ExportProblem as P;
        match p {
            P::StrayEntry { name } => Self::StrayEntry { name },
            P::LeftoverTemp { name } => Self::LeftoverTemp { name },
            P::UnreadableRecord { file, reason } => Self::UnreadableRecord { file, reason },
            P::NewerRecord { file, version } => Self::NewerRecord {
                file,
                version: signed(version),
            },
            P::MisnamedRecord { file } => Self::MisnamedRecord { file },
            P::RecordNotDownloaded { file } => Self::RecordNotDownloaded { file },
        }
    }
}

/// What [`RetractionWatchStore::list`] found.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchListing {
    /// The copies, newest first (by download day, a tie by name).
    pub copies: Vec<RetractionWatchCopy>,
    /// The readable records, by file name.
    pub records: Vec<RetractionWatchRecord>,
    /// Everything else found.
    pub problems: Vec<RetractionWatchProblem>,
}

/// A copy's bytes, and their SHA-256.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchRead {
    /// The bytes, exactly as saved.
    pub bytes: Vec<u8>,
    /// Their SHA-256, 64 lowercase hex digits: pass it to
    /// [`RetractionWatchStore::record_use`].
    pub sha256: String,
}

/// A copy that could not be removed.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchFailedRemoval {
    /// The copy's name.
    pub name: String,
    /// What the system said.
    pub reason: String,
}

/// What [`RetractionWatchStore::remove_unused`] did.
#[derive(Debug, Clone, PartialEq, Eq, uniffi::Record)]
pub struct RetractionWatchRemoval {
    /// The copies removed, by name.
    pub removed: Vec<String>,
    /// The copies that could not be removed.
    pub failed: Vec<RetractionWatchFailedRemoval>,
    /// Why nothing was removed, when a record could not be accounted for.
    pub withheld: Option<String>,
}

/// The export's folder.
#[derive(Debug, uniffi::Object)]
pub struct RetractionWatchStore(lib::ExportStore);

#[uniffi::export]
impl PaperLibrary {
    /// The library's Retraction Watch folder (made by the first save).
    pub fn retraction_watch(&self) -> Arc<RetractionWatchStore> {
        Arc::new(RetractionWatchStore(self.inner().retraction_watch()))
    }
}

#[uniffi::export]
impl RetractionWatchStore {
    /// The store in `dir`, an app's own folder for when no library is set.
    /// It need not exist yet; its parent must, by the first save.
    #[uniffi::constructor]
    pub fn at(dir: String) -> Arc<Self> {
        Arc::new(Self(lib::ExportStore::at(Path::new(&dir))))
    }

    /// The store's folder.
    pub fn dir(&self) -> String {
        self.0.dir().display().to_string()
    }

    /// Every copy, record and problem. A folder that does not exist lists
    /// nothing and is not made.
    ///
    /// # Errors
    ///
    /// `Io` (or `NotDownloaded`) when the folder or its `records/` exists but
    /// cannot be listed.
    pub fn list(&self) -> Result<RetractionWatchListing, LibraryError> {
        let found = self.0.list()?;
        Ok(RetractionWatchListing {
            copies: found.copies.into_iter().map(Into::into).collect(),
            records: found.records.into_iter().map(Into::into).collect(),
            problems: found.problems.into_iter().map(Into::into).collect(),
        })
    }

    /// Save a downloaded copy, written once; the same bytes the same day are
    /// not written twice.
    ///
    /// # Errors
    ///
    /// `BadName` (`downloaded_on` not `YYYY-MM-DD`), `FileClash`, `ReadOnly`
    /// or `Io`.
    pub fn save(
        &self,
        bytes: Vec<u8>,
        downloaded_on: String,
    ) -> Result<RetractionWatchCopy, LibraryError> {
        Ok(self.0.save(&bytes, &downloaded_on)?.into())
    }

    /// A copy's bytes, checked against the digest in its name.
    ///
    /// # Errors
    ///
    /// `NotDownloaded`, `DigestMismatch` or `Io`.
    pub fn read(&self, copy: RetractionWatchCopy) -> Result<RetractionWatchRead, LibraryError> {
        let read = self.0.read(&copy.try_into()?)?;
        Ok(RetractionWatchRead {
            bytes: read.bytes,
            sha256: read.sha256,
        })
    }

    /// Write `who`'s record: it uses `copy`, whose whole digest is `sha256`.
    ///
    /// # Errors
    ///
    /// `BadInstallation`, `DigestMismatch` (`sha256` not the copy's),
    /// `ReadOnly` or `Io`.
    pub fn record_use(
        &self,
        who: Installation,
        copy: RetractionWatchCopy,
        sha256: String,
    ) -> Result<(), LibraryError> {
        Ok(self
            .0
            .record_use(&who.try_into()?, &copy.try_into()?, &sha256)?)
    }

    /// Remove every downloaded copy older than `keep` that no record names;
    /// nothing when a record cannot be accounted for (`withheld` says which).
    ///
    /// # Errors
    ///
    /// `BadName` for a `keep` that is not what it says, before anything is
    /// removed; `Io` when the folder cannot be listed.
    pub fn remove_unused(
        &self,
        keep: RetractionWatchCopy,
    ) -> Result<RetractionWatchRemoval, LibraryError> {
        let done = self.0.remove_unused(&keep.try_into()?)?;
        Ok(RetractionWatchRemoval {
            removed: done.removed,
            failed: done
                .failed
                .into_iter()
                .map(|(name, reason)| RetractionWatchFailedRemoval { name, reason })
                .collect(),
            withheld: done.withheld,
        })
    }
}

#[cfg(test)]
#[path = "retraction_watch_tests.rs"]
mod tests;
