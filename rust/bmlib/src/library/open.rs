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

//! Opening a library folder.

use std::path::{Path, PathBuf};

use serde::Serialize;

use super::files::{
    create_dir_new, exists, file_len, first_user_entry, io_error, is_dir_following_links,
    list_names, read_bytes, sha256_hex, write_once,
};
use super::{
    LibraryError, EXPORT_RECORD_FORMAT, LIBRARY_FOLDER, LIBRARY_FORMAT, LIBRARY_VERSION,
    MARKER_FILE, MAX_RECORD_PROBE_BYTES, PAPERS_DIR, RECORDS_DIR, RECORD_FORMAT,
};

/// A user-chosen folder of papers, opened and checked.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Library {
    root: PathBuf,
}

/// The library in a folder the user picked ([`Library::open_in`]).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Chosen {
    /// The library: the picked folder itself, or its [`LIBRARY_FOLDER`].
    pub library: Library,
    /// Whether this call made the library; `false` when it was there already.
    pub made: bool,
}

/// The marker file's content, field order fixed as written.
#[derive(Serialize)]
struct Marker {
    format: &'static str,
    version: u32,
}

/// [`LibraryError::NotALibrary`] for `root`, saying why.
fn not_a_library(root: &Path, reason: String) -> LibraryError {
    LibraryError::NotALibrary {
        path: root.to_owned(),
        reason,
    }
}

/// Validate a marker's bytes: JSON, the right format, and a version that is a
/// positive integer within `u32` (the rule records use) no newer than ours.
fn check_marker(root: &Path, bytes: &[u8]) -> Result<(), LibraryError> {
    let value: serde_json::Value = serde_json::from_slice(bytes)
        .map_err(|e| not_a_library(root, format!("{MARKER_FILE} is not JSON: {e}")))?;
    if value["format"].as_str() != Some(LIBRARY_FORMAT) {
        return Err(not_a_library(
            root,
            format!("{MARKER_FILE} is not a {LIBRARY_FORMAT} marker"),
        ));
    }
    let version = value["version"]
        .as_u64()
        .and_then(|v| u32::try_from(v).ok())
        .filter(|v| *v >= 1)
        .ok_or_else(|| {
            not_a_library(
                root,
                format!("{MARKER_FILE}: version must be a positive integer"),
            )
        })?;
    if version > LIBRARY_VERSION {
        return Err(LibraryError::NewerLibrary {
            version: u64::from(version),
        });
    }
    Ok(())
}

/// Refuse a `root` that is missing or not a folder, as
/// [`LibraryError::Unreachable`].
fn check_reachable(root: &Path) -> Result<(), LibraryError> {
    if is_dir_following_links(root) {
        return Ok(());
    }
    // The root is followed through links, so an unplugged drive behind one is
    // not there.
    let reason = if root.exists() {
        "not a folder"
    } else {
        "no such folder"
    };
    Err(LibraryError::Unreachable {
        path: root.to_owned(),
        reason: reason.to_owned(),
    })
}

/// Whether `dir` holds a marker file, valid or not.
fn holds_marker(dir: &Path) -> Result<bool, LibraryError> {
    let marker = dir.join(MARKER_FILE);
    exists(&marker).map_err(|e| io_error(&marker, &e, false))
}

/// Whether `dir` holds a record a library writes, a paper's or the Retraction
/// Watch folder's: a `.json` file whose `format` is one of theirs. So `dir` is
/// a `records/` folder of a library.
///
/// The folder may be any app's, so a file is read only when it is named
/// `.json` and no larger than [`MAX_RECORD_PROBE_BYTES`], and anything that
/// cannot be listed, read or parsed is no evidence.
fn holds_record(dir: &Path) -> bool {
    let names = list_names(dir).unwrap_or_default();
    names.iter().filter(|n| n.ends_with(".json")).any(|name| {
        let path = dir.join(name);
        file_len(&path).is_ok_and(|len| len <= MAX_RECORD_PROBE_BYTES)
            && read_bytes(&path)
                .ok()
                .and_then(|bytes| serde_json::from_slice::<serde_json::Value>(&bytes).ok())
                .is_some_and(|value| {
                    matches!(
                        value["format"].as_str(),
                        Some(RECORD_FORMAT | EXPORT_RECORD_FORMAT)
                    )
                })
    })
}

/// Why `picked` can be seen to lie inside a library, where a new library would
/// be one within another; `None` when nothing shows it.
///
/// A folder above `picked` (links resolved) holds a marker; or `picked` is a
/// `records/` folder of a library; or its own `records/` is one, so it is a
/// paper's folder or the Retraction Watch folder; or a folder in it has one,
/// so it is a library's `papers/`. All but the first are what works on iOS,
/// whose grant ends at the picked folder: a folder above that cannot be
/// examined is no evidence. So a folder inside another app's library passes
/// there when it holds no record that can be read, an empty one above all.
fn inside_a_library(picked: &Path) -> Result<Option<String>, LibraryError> {
    let resolved = std::fs::canonicalize(picked)
        .or_else(|_| std::path::absolute(picked))
        .unwrap_or_else(|_| picked.to_owned());
    let above = resolved
        .ancestors()
        .skip(1)
        .any(|dir| exists(&dir.join(MARKER_FILE)).unwrap_or(false));
    if above {
        return Ok(Some(format!(
            "the folder is inside a library (a folder above it holds {MARKER_FILE})"
        )));
    }
    if holds_record(picked) {
        return Ok(Some("the folder holds a library's records".to_owned()));
    }
    if holds_record(&picked.join(RECORDS_DIR)) {
        return Ok(Some(
            "the folder is inside a library (its records hold a library's records)".to_owned(),
        ));
    }
    let names = list_names(picked).map_err(|e| io_error(picked, &e, false))?;
    Ok(names
        .iter()
        .find(|name| holds_record(&picked.join(name).join(RECORDS_DIR)))
        .map(|name| format!("the folder holds a library's papers (found {name})")))
}

impl Library {
    /// Open the library at `root`, creating the marker and `papers/` in an
    /// empty folder.
    ///
    /// # Errors
    ///
    /// [`LibraryError::Unreachable`] when `root` is missing or not a folder;
    /// [`LibraryError::NotALibrary`] when it holds anything but a valid marker
    /// (or only ignored names); [`LibraryError::NewerLibrary`] when the
    /// marker's version is newer than [`LIBRARY_VERSION`];
    /// [`LibraryError::ReadOnly`] or [`LibraryError::Io`] when the marker or
    /// `papers/` cannot be written; [`LibraryError::Io`] when the marker is not
    /// a regular file, `papers/` is not a folder itself (#761), or either
    /// cannot be read or examined.
    pub fn open(root: &Path) -> Result<Library, LibraryError> {
        Self::open_at(root, true)
    }

    /// The library in the folder the user picked, made if there is none: the
    /// rule for a platform whose folder picker makes no folders (iOS), where
    /// two apps must come to the same folder from the same pick. In this
    /// order:
    ///
    /// 1. `picked` holds a marker: it is the library;
    /// 2. its folder [`LIBRARY_FOLDER`] holds a marker: that is the library;
    /// 3. otherwise [`LIBRARY_FOLDER`] is made in `picked`, and a library in
    ///    it, as [`Library::open`] makes one.
    ///
    /// Unlike [`Library::open`], an empty `picked` is not made a library
    /// itself. [`Chosen::made`] says which happened.
    ///
    /// # Errors
    ///
    /// What [`Library::open`] returns, for `picked` or for the folder used;
    /// and [`LibraryError::NotALibrary`] when there is no library yet and
    /// `picked` can be seen to lie inside one (a folder above it holds a
    /// marker, or it is a library's `papers/`, a paper's folder, the
    /// Retraction Watch folder or a `records/`), since a library would be
    /// made within a library.
    pub fn open_in(picked: &Path) -> Result<Chosen, LibraryError> {
        if let Some(library) = Self::existing_in(picked)? {
            return Ok(Chosen {
                library,
                made: false,
            });
        }
        if let Some(reason) = inside_a_library(picked)? {
            return Err(not_a_library(picked, reason));
        }
        let folder = picked.join(LIBRARY_FOLDER);
        create_dir_new(&folder).map_err(|e| io_error(&folder, &e, true))?;
        Ok(Chosen {
            library: Self::open(&folder)?,
            made: true,
        })
    }

    /// The library already in the folder the user picked, by rules 1 and 2 of
    /// [`Library::open_in`]. It never makes a library, so one that is gone is
    /// reported and not replaced by an empty one: the call for a folder
    /// remembered from an earlier pick. A `papers/` missing from the library
    /// found is made, as [`Library::open`] makes it.
    ///
    /// # Errors
    ///
    /// [`LibraryError::NotALibrary`] when neither folder holds a marker;
    /// otherwise what [`Library::open`] returns for a folder that holds one.
    pub fn find_in(picked: &Path) -> Result<Library, LibraryError> {
        Self::existing_in(picked)?.ok_or_else(|| {
            not_a_library(
                picked,
                format!("neither the folder nor its {LIBRARY_FOLDER} holds {MARKER_FILE}"),
            )
        })
    }

    /// The library `picked` or its [`LIBRARY_FOLDER`] already holds, the
    /// first of the two with a marker; `None` when neither has one.
    fn existing_in(picked: &Path) -> Result<Option<Library>, LibraryError> {
        check_reachable(picked)?;
        for dir in [picked.to_owned(), picked.join(LIBRARY_FOLDER)] {
            if holds_marker(&dir)? {
                return Self::open_at(&dir, false).map(Some);
            }
        }
        Ok(None)
    }

    /// [`Library::open`], or with `make` off the same for a folder that holds
    /// a marker: one without is then [`LibraryError::NotALibrary`].
    fn open_at(root: &Path, make: bool) -> Result<Library, LibraryError> {
        check_reachable(root)?;
        let marker = root.join(MARKER_FILE);
        let marker_exists = || holds_marker(root);
        let user_entry = if marker_exists()? {
            None
        } else {
            first_user_entry(root).map_err(|e| io_error(root, &e, false))?
        };
        // The marker is looked at again after the folder seemed taken: another
        // opener may have published it (and `papers/`) in between.
        if marker_exists()? {
            check_marker(
                root,
                &read_bytes(&marker).map_err(|e| io_error(&marker, &e, false))?,
            )?;
        } else if let Some(first) = user_entry {
            return Err(not_a_library(
                root,
                format!("the folder is not empty (found {first}) and has no {MARKER_FILE}"),
            ));
        } else if !make {
            return Err(not_a_library(
                root,
                format!("the folder has no {MARKER_FILE}"),
            ));
        } else {
            let mut text = serde_json::to_string_pretty(&Marker {
                format: LIBRARY_FORMAT,
                version: LIBRARY_VERSION,
            })
            .expect("marker serialises");
            text.push('\n');
            match write_once(&marker, text.as_bytes(), &sha256_hex(text.as_bytes())) {
                Ok(_) => {}
                // Another opener published a marker first: it decides, not ours.
                Err(LibraryError::FileClash { .. }) => {
                    check_marker(
                        root,
                        &read_bytes(&marker).map_err(|e| io_error(&marker, &e, false))?,
                    )?;
                }
                Err(e) => return Err(e),
            }
        }
        let papers = root.join(PAPERS_DIR);
        create_dir_new(&papers).map_err(|e| io_error(&papers, &e, true))?;
        Ok(Library {
            root: root.to_owned(),
        })
    }

    /// The library's folder.
    #[must_use]
    pub fn root(&self) -> &Path {
        &self.root
    }
}
