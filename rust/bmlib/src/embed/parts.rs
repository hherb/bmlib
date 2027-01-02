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

//! The part files of a model download: their names, and whose they are (#1006,
//! #1008).
//!
//! A part outlives its download when the network broke off or the process was
//! ended, and the next download continues it. Whether one is free is asked of
//! the operating system, which drops a file lock with the process that held
//! it; a process ID in the name could not say so, being given out again.

use std::fs::{File, OpenOptions};
use std::io::{self, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, SystemTime};

/// bmlib 0.16.0 and crate 0.7.0 and older hold no lock on their parts, so only
/// age says such a part is nobody's: a download writes at least once a minute,
/// or gives up.
const OLD_PART_AGE: Duration = Duration::from_secs(24 * 3600);

/// How many digits of the file's sha256 a part's name carries.
const SHA_DIGITS: usize = 16;

/// An open part file, deleted on drop (an error, a cancel or a panic) unless
/// it was published or left for a later download.
pub(super) struct Part {
    path: PathBuf,
    pub(super) file: File,
    /// `false` only on a file system without file locks, where no later call
    /// could tell that the part is free, so it is never kept.
    locked: bool,
    armed: bool,
}

impl Part {
    fn new(path: PathBuf, file: File, locked: bool) -> Self {
        Part {
            path,
            file,
            locked,
            armed: true,
        }
    }

    /// Empty the file.
    pub(super) fn restart(&mut self) -> io::Result<()> {
        self.file.set_len(0)?;
        self.file.seek(SeekFrom::Start(0)).map(|_| ())
    }

    /// Sync the file to disk and rename it to `final_path`, the lock held over
    /// the rename.
    pub(super) fn publish(mut self, final_path: &Path) -> io::Result<()> {
        self.file.sync_all()?;
        std::fs::rename(&self.path, final_path)?;
        self.armed = false;
        Ok(())
    }

    /// Let go of the file for a later download to continue, if it can.
    pub(super) fn leave(mut self) {
        let empty = self.file.metadata().map_or(true, |m| m.len() == 0);
        self.armed = empty || !self.locked;
    }
}

impl Drop for Part {
    fn drop(&mut self) {
        if self.armed {
            let _ = std::fs::remove_file(&self.path);
        }
    }
}

/// Reading and writing, and on Windows with every other reader and writer shut
/// out: there the open itself is the lock. Renaming and deleting stay allowed.
fn options() -> OpenOptions {
    let mut options = File::options();
    options.read(true).write(true);
    #[cfg(windows)]
    {
        use std::os::windows::fs::OpenOptionsExt;
        const FILE_SHARE_DELETE: u32 = 4;
        options.share_mode(FILE_SHARE_DELETE);
    }
    options
}

/// Lock the file for this handle alone; `false` if another one has it.
#[cfg(unix)]
fn try_lock(file: &File) -> io::Result<bool> {
    use std::os::fd::AsRawFd;
    // `flock`, not `fcntl`'s lock: that one is per process, and threads
    // download too. std's `File::try_lock` is newer than this crate's Rust.
    // SAFETY: the descriptor is open for the life of `file`; no memory is touched.
    if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0 {
        return Ok(true);
    }
    let e = io::Error::last_os_error();
    if e.kind() == io::ErrorKind::WouldBlock {
        return Ok(false);
    }
    Err(e)
}

/// The open was the lock ([`options`]).
#[cfg(not(unix))]
fn try_lock(_file: &File) -> io::Result<bool> {
    Ok(true)
}

/// Whether `path` still names the regular file that is open: its last owner may
/// have renamed it to the final name, or deleted it, between this call's open
/// and its lock.
#[cfg(unix)]
fn is_at(file: &File, path: &Path) -> bool {
    use std::os::unix::fs::MetadataExt;
    match (file.metadata(), std::fs::symlink_metadata(path)) {
        (Ok(open), Ok(named)) => {
            open.is_file() && (open.dev(), open.ino()) == (named.dev(), named.ino())
        }
        _ => false,
    }
}

/// No owner can have been in between: its handle would have refused the open.
#[cfg(not(unix))]
fn is_at(file: &File, _path: &Path) -> bool {
    file.metadata().is_ok_and(|m| m.is_file())
}

/// Open and lock the part at `path`, or `None` if it is not to be had.
fn take(path: PathBuf) -> Option<Part> {
    let file = options().open(&path).ok()?;
    let ours = try_lock(&file).unwrap_or(false) && is_at(&file, &path);
    ours.then(|| Part::new(path, file, true))
}

/// Whose part a file name says it is.
#[derive(PartialEq)]
enum Named<'a> {
    /// This version's, with the first digits of the checksum.
    Sha(&'a str),
    /// Python's or Rust's before the checksum was in the name.
    Old,
}

fn is_hex_digit(b: u8) -> bool {
    matches!(b, b'0'..=b'9' | b'a'..=b'f')
}

fn is_hex(s: &str) -> bool {
    s.bytes().all(is_hex_digit)
}

/// Read a part's name; `None` for any other file's.
fn read_name<'a>(name: &'a str, file: &str) -> Option<Named<'a>> {
    let middle = name
        .strip_prefix('.')?
        .strip_prefix(file)?
        .strip_prefix('.')?
        .strip_suffix(".part")?;
    if let Some((sha, id)) = middle.split_once('.') {
        let id_ok = !id.is_empty() && id.bytes().all(|b| b == b'-' || is_hex_digit(b));
        return (sha.len() == SHA_DIGITS && is_hex(sha) && id_ok).then_some(Named::Sha(sha));
    }
    let numbers: Vec<&str> = middle.split('-').collect();
    let rust = numbers.len() == 3
        && numbers
            .iter()
            .all(|n| !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit()));
    (rust || (middle.len() == 32 && is_hex(middle))).then_some(Named::Old)
}

/// The longest part of this very file that no download holds.
///
/// Every other free part of `file` is deleted: a shorter one, one of another
/// checksum, and one of an older bmlib not written to for a day.
pub(super) fn claim_left_part(directory: &Path, file: &str, sha256: &str) -> Option<Part> {
    let mut best: Option<(u64, Part)> = None;
    // An unreadable directory has no part to offer.
    for entry in std::fs::read_dir(directory).ok()?.flatten() {
        let name = entry.file_name();
        let Some(named) = name.to_str().and_then(|n| read_name(n, file)) else {
            continue;
        };
        let Some(mut part) = take(entry.path()) else {
            continue;
        };
        let Ok(found) = part.file.metadata() else {
            part.armed = false;
            continue;
        };
        if named == Named::Old {
            // A clock that cannot say (a time in the future) spares the file.
            let age = found
                .modified()
                .ok()
                .and_then(|t| SystemTime::now().duration_since(t).ok());
            part.armed = age.is_some_and(|a| a >= OLD_PART_AGE);
        } else if named == Named::Sha(&sha256[..SHA_DIGITS])
            && best.as_ref().is_none_or(|(len, _)| found.len() > *len)
        {
            best = Some((found.len(), part)); // the one it replaces is deleted
        }
    }
    best.map(|(_, part)| part)
}

/// Create a part file named for this call alone.
pub(super) fn new_part(directory: &Path, file: &str, sha256: &str) -> io::Result<Part> {
    static CALLS: AtomicU64 = AtomicU64::new(0);
    loop {
        let nanos = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .map_or(0, |d| d.as_nanos());
        let path = directory.join(format!(
            ".{file}.{}.{}-{nanos}-{}.part",
            &sha256[..SHA_DIGITS],
            std::process::id(),
            CALLS.fetch_add(1, Ordering::Relaxed)
        ));
        let open = options().create_new(true).open(&path)?;
        match try_lock(&open) {
            Ok(true) if is_at(&open, &path) => return Ok(Part::new(path, open, true)),
            // Another call found it before it was locked, and has it now.
            Ok(_) => {}
            Err(_) => return Ok(Part::new(path, open, false)),
        }
    }
}
