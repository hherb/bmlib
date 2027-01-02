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

//! The embedding model files and a verified download.
//!
//! A file is never visible at its final path unless its size and sha256
//! matched.

/// A model file pinned to a repository revision, size and checksum.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ModelFile {
    /// Hugging Face repository.
    pub repo: &'static str,
    /// Commit the file is pinned to.
    pub revision: &'static str,
    /// File name within the repository.
    pub file: &'static str,
    /// Exact size in bytes.
    pub size: u64,
    /// Lower-case hex sha256.
    pub sha256: &'static str,
}

impl ModelFile {
    /// The revision-pinned download URL.
    #[must_use]
    pub fn url(&self) -> String {
        format!(
            "https://huggingface.co/{}/resolve/{}/{}",
            self.repo, self.revision, self.file
        )
    }

    /// Refuse a file that cannot be pinned: `revision` must be a 40-hex commit
    /// (a branch name would defeat the pinning), `file` a bare file name (it is
    /// joined to the download directory), `size` positive and `sha256` 64
    /// lower-case hex digits (any other spelling never verifies, so every
    /// launch would fetch the file again). Python checks the same on
    /// construction; the fields here are public, so the download checks.
    ///
    /// # Errors
    ///
    /// A message naming the field.
    pub const fn check(&self) -> Result<(), &'static str> {
        if !is_lower_hex(self.revision, 40) {
            return Err("revision must be a 40-hex commit");
        }
        if !is_bare_file_name(self.file) {
            return Err("file must be a bare file name");
        }
        if self.size == 0 {
            return Err("size must be positive");
        }
        if !is_lower_hex(self.sha256, 64) {
            return Err("sha256 must be 64 lower-case hex digits");
        }
        Ok(())
    }
}

const fn is_lower_hex(s: &str, len: usize) -> bool {
    let b = s.as_bytes();
    if b.len() != len {
        return false;
    }
    let mut i = 0;
    while i < b.len() {
        if !matches!(b[i], b'0'..=b'9' | b'a'..=b'f') {
            return false;
        }
        i += 1;
    }
    true
}

const fn is_bare_file_name(s: &str) -> bool {
    let b = s.as_bytes();
    if b.is_empty()
        || (b.len() == 1 && b[0] == b'.')
        || (b.len() == 2 && b[0] == b'.' && b[1] == b'.')
    {
        return false;
    }
    let mut i = 0;
    while i < b.len() {
        if matches!(b[i], b'/' | b'\\' | 0) {
            return false;
        }
        i += 1;
    }
    true
}

const REPO: &str = "hherb/snowflake-arctic-embed-l-v2.0-gguf";
const REVISION: &str = "c0a1ca8894e853259b9e2aeb1a873f6d50ae5701";

/// Snowflake Arctic Embed L v2.0, half precision.
pub const ARCTIC_EMBED_L_V2_F16: ModelFile = ModelFile {
    repo: REPO,
    revision: REVISION,
    file: "snowflake-arctic-embed-l-v2.0-F16.gguf",
    size: 1_157_672_160,
    sha256: "19227acecdaead5b4272216bda90c9025fa25c243f2abffe755cf89c7fc1b719",
};

/// Snowflake Arctic Embed L v2.0, 8-bit quantised.
pub const ARCTIC_EMBED_L_V2_Q8_0: ModelFile = ModelFile {
    repo: REPO,
    revision: REVISION,
    file: "snowflake-arctic-embed-l-v2.0-Q8_0.gguf",
    size: 634_554_720,
    sha256: "363d89f6c2476bd5dcb010780884ab19ba3ba19b17aed0953a53877524323b88",
};

const _: () = assert!(ARCTIC_EMBED_L_V2_F16.check().is_ok());
const _: () = assert!(ARCTIC_EMBED_L_V2_Q8_0.check().is_ok());

#[cfg(feature = "model-download")]
mod verified {
    use super::ModelFile;
    use sha2::{Digest, Sha256};
    use std::fmt;
    use std::fs::File;
    use std::io::Read;
    use std::path::Path;

    /// Read and hash block size.
    pub(super) const BLOCK_SIZE: usize = 1024 * 1024;

    /// Why a model file could not be verified or downloaded.
    #[derive(Debug)]
    pub enum ModelError {
        /// A file-system failure.
        Io(std::io::Error),
        /// The size is not the pinned one.
        SizeMismatch {
            /// Pinned size.
            expected: u64,
            /// Size found.
            actual: u64,
        },
        /// The sha256 is not the pinned one.
        ChecksumMismatch {
            /// Pinned digest.
            expected: String,
            /// Digest found.
            actual: String,
        },
        /// No answer: no connection, a timeout, a stall, or a body that broke
        /// off. Always worth a retry.
        Transport(String),
        /// The server refused the request; only 408, 429 and a 5xx are worth
        /// a retry.
        Status {
            /// The HTTP status.
            status: u16,
            /// What the client said of it.
            message: String,
        },
        /// The caller's `progress` hook returned `false`; nothing was kept.
        Cancelled,
        /// The [`ModelFile`] cannot be pinned (see [`ModelFile::check`]).
        Invalid(&'static str),
    }

    impl fmt::Display for ModelError {
        fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
            match self {
                ModelError::Io(e) => write!(f, "model file error: {e}"),
                ModelError::SizeMismatch { expected, actual } => {
                    write!(f, "model size is {actual}, expected {expected}")
                }
                ModelError::ChecksumMismatch { expected, actual } => {
                    write!(f, "model sha256 is {actual}, expected {expected}")
                }
                ModelError::Transport(m) => write!(f, "model download failed: {m}"),
                ModelError::Status { status, message } => {
                    write!(f, "model download refused: HTTP {status}: {message}")
                }
                ModelError::Cancelled => write!(f, "model download cancelled"),
                ModelError::Invalid(m) => write!(f, "invalid model file: {m}"),
            }
        }
    }

    impl ModelError {
        /// Whether the same download may succeed later: a transport fault, or
        /// a 408, 429 or 5xx status (Python: `ModelDownloadError.retryable`).
        pub fn is_retryable(&self) -> bool {
            match self {
                ModelError::Transport(_) => true,
                ModelError::Status { status, .. } => matches!(status, 408 | 429 | 500..=599),
                _ => false,
            }
        }
    }

    impl std::error::Error for ModelError {
        fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
            match self {
                ModelError::Io(e) => Some(e),
                _ => None,
            }
        }
    }

    impl From<std::io::Error> for ModelError {
        fn from(e: std::io::Error) -> Self {
            ModelError::Io(e)
        }
    }

    /// Compare a measured size and digest with the pinned ones, size first.
    pub(super) fn check(
        expected_size: u64,
        expected_sha256: &str,
        size: u64,
        sha256: &str,
    ) -> Result<(), ModelError> {
        if size != expected_size {
            return Err(ModelError::SizeMismatch {
                expected: expected_size,
                actual: size,
            });
        }
        if sha256 != expected_sha256 {
            return Err(ModelError::ChecksumMismatch {
                expected: expected_sha256.to_string(),
                actual: sha256.to_string(),
            });
        }
        Ok(())
    }

    /// Check a file's size, then its streamed sha256.
    ///
    /// # Errors
    ///
    /// [`ModelError::SizeMismatch`] or [`ModelError::ChecksumMismatch`] on a
    /// mismatch; [`ModelError::Io`] if the file cannot be read.
    pub fn verify_model(path: &Path, model: &ModelFile) -> Result<(), ModelError> {
        verify_file(path, model.size, model.sha256)
    }

    /// [`verify_model`] for a bare size and digest.
    pub(super) fn verify_file(path: &Path, size: u64, sha256: &str) -> Result<(), ModelError> {
        let found = std::fs::metadata(path)?.len();
        if found != size {
            return Err(ModelError::SizeMismatch {
                expected: size,
                actual: found,
            });
        }
        let mut file = File::open(path)?;
        let mut hasher = Sha256::new();
        let mut block = vec![0u8; BLOCK_SIZE];
        loop {
            let n = file.read(&mut block)?;
            if n == 0 {
                break;
            }
            hasher.update(&block[..n]);
        }
        check(size, sha256, found, &format!("{:x}", hasher.finalize()))
    }
}

#[cfg(feature = "model-download")]
pub use verified::{verify_model, ModelError};

#[cfg(all(feature = "model-download", feature = "http-ureq"))]
mod download {
    use super::super::parts::{claim_left_part, new_part, Part};
    use super::verified::{check, verify_file, BLOCK_SIZE};
    use super::{is_bare_file_name, is_lower_hex, ModelError, ModelFile};
    use sha2::{Digest, Sha256};
    use std::io::{Read, Seek, SeekFrom, Write};
    use std::path::{Path, PathBuf};
    use std::sync::mpsc::RecvTimeoutError;
    use std::time::Duration;

    /// Longest wait for a connection, the response headers or one body block.
    const IDLE_TIMEOUT: Duration = Duration::from_secs(60);

    /// Why [`fetch`] failed.
    enum FetchError {
        /// What the part held beforehand may be at fault, so that only a
        /// download from the first byte can tell.
        StalePart(String),
        /// A failure for the caller.
        Model(ModelError),
    }

    impl<E: Into<ModelError>> From<E> for FetchError {
        fn from(e: E) -> Self {
            FetchError::Model(e.into())
        }
    }

    /// Return the verified model file in `directory`, downloading it if needed.
    ///
    /// An already-verified file costs no network, but it is re-hashed on
    /// every call (about 1 s per GB), so call this once per launch. A
    /// mismatched one is deleted, with a WARNING logged, and fetched again.
    /// The download goes through a temporary file named for this call alone
    /// (`.<file>.<checksum>.<id>.part`), which is synced to disk before the
    /// rename, so concurrent calls cost bandwidth and never a corrupt file.
    ///
    /// A download that broke off is continued: the temporary file is kept
    /// after a retryable error ([`ModelError::is_retryable`]), and after the
    /// process was ended, and the next call takes it up with a `Range`
    /// request. One whose bytes turn out unusable is downloaded from the start
    /// within the same call, with a WARNING logged. The file is removed on any
    /// other failure and on a cancel. Every call also removes the temporary
    /// files of `model.file` that no running download holds and it does not
    /// continue.
    ///
    /// `progress(done_bytes, model.size)` runs after each block, `done_bytes`
    /// counting what an earlier call fetched; it falls back when a download
    /// starts over. Returning `false` cancels the download.
    ///
    /// # Errors
    ///
    /// [`ModelError`]: a mismatch (a body longer or shorter than the pinned
    /// size included), a file-system failure ([`ModelError::Io`]), no answer
    /// ([`ModelError::Transport`]), a refused request ([`ModelError::Status`]),
    /// [`ModelError::Cancelled`], or [`ModelError::Invalid`].
    pub fn download_model(
        model: &ModelFile,
        directory: &Path,
        progress: &mut dyn FnMut(u64, u64) -> bool,
    ) -> Result<PathBuf, ModelError> {
        download_model_from(&model.url(), model, directory, progress)
    }

    /// [`download_model`] from an explicit `url`, which tests point at a
    /// loopback server.
    ///
    /// # Errors
    ///
    /// As [`download_model`].
    pub fn download_model_from(
        url: &str,
        model: &ModelFile,
        directory: &Path,
        progress: &mut dyn FnMut(u64, u64) -> bool,
    ) -> Result<PathBuf, ModelError> {
        model.check().map_err(ModelError::Invalid)?;
        download_verified(
            url,
            model.file,
            model.size,
            model.sha256,
            directory,
            progress,
        )
    }

    /// Fetch `url` into `directory/file`, kept only if its size and sha256
    /// match; the same atomic, resumable, cancellable, already-verified-is-free
    /// download as [`download_model_from`], for any file rather than a Hugging Face
    /// model (so no `revision` rule).
    ///
    /// # Errors
    ///
    /// As [`download_model`]; [`ModelError::Invalid`] if `file` is not a bare
    /// file name, `size` is zero or `sha256` is not 64 lower-case hex digits.
    pub fn download_verified(
        url: &str,
        file: &str,
        size: u64,
        sha256: &str,
        directory: &Path,
        progress: &mut dyn FnMut(u64, u64) -> bool,
    ) -> Result<PathBuf, ModelError> {
        if !is_bare_file_name(file) {
            return Err(ModelError::Invalid("file must be a bare file name"));
        }
        if size == 0 {
            return Err(ModelError::Invalid("size must be positive"));
        }
        if !is_lower_hex(sha256, 64) {
            return Err(ModelError::Invalid(
                "sha256 must be 64 lower-case hex digits",
            ));
        }
        std::fs::create_dir_all(directory)?;
        let final_path = directory.join(file);
        if final_path.exists() {
            match verify_file(&final_path, size, sha256) {
                Ok(()) => {
                    drop(claim_left_part(directory, file, sha256)); // which deletes it
                    return Ok(final_path);
                }
                Err(
                    e @ (ModelError::SizeMismatch { .. } | ModelError::ChecksumMismatch { .. }),
                ) => {
                    log::warn!(
                        target: "bmlib.embed.model",
                        "deleting {} and fetching it again: {e}",
                        final_path.display()
                    );
                    match std::fs::remove_file(&final_path) {
                        // a concurrent call may have got there first
                        Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(e.into()),
                        _ => {}
                    }
                }
                Err(other) => return Err(other),
            }
        }
        let mut part = match claim_left_part(directory, file, sha256) {
            Some(left) => left,
            None => new_part(directory, file, sha256)?,
        };
        loop {
            match fetch(url, size, sha256, &mut part, progress) {
                Ok(()) => break,
                Err(FetchError::StalePart(why)) => {
                    log::warn!(
                        target: "bmlib.embed.model",
                        "starting the download of {file} over: {why}"
                    );
                    part.restart()?; // so the next round builds on nothing, and is the last
                }
                Err(FetchError::Model(e)) => {
                    if e.is_retryable() {
                        part.leave();
                    }
                    return Err(e);
                }
            }
        }
        part.publish(&final_path)?;
        Ok(final_path)
    }

    /// Fill `part` from where it stops, failing as soon as it holds more than
    /// `size` bytes, then check its size and sha256.
    fn fetch(
        url: &str,
        size: u64,
        sha256: &str,
        part: &mut Part,
        progress: &mut dyn FnMut(u64, u64) -> bool,
    ) -> Result<(), FetchError> {
        let mut hasher = Sha256::new();
        // The bytes of an earlier download this one builds on.
        let mut kept: u64 = 0;
        part.file.seek(SeekFrom::Start(0))?;
        let mut block = vec![0u8; BLOCK_SIZE];
        loop {
            let n = part.file.read(&mut block)?;
            if n == 0 {
                break;
            }
            hasher.update(&block[..n]);
            kept += n as u64;
        }
        let mut done = kept;
        let result = if done < size {
            receive(url, size, part, &mut hasher, &mut kept, &mut done, progress)
        } else {
            Ok(())
        };
        let result = match result {
            Ok(()) => check(size, sha256, done, &format!("{:x}", hasher.finalize())),
            Err(FetchError::Model(e)) => Err(e),
            Err(stale) => return Err(stale),
        };
        result.map_err(|e| match e {
            ModelError::SizeMismatch { .. } | ModelError::ChecksumMismatch { .. } if kept > 0 => {
                FetchError::StalePart(e.to_string())
            }
            _ => FetchError::Model(e),
        })
    }

    /// Stream `url` from byte `kept` on into `part`. `kept` and `done` go back
    /// to 0 if the server sends the whole file instead.
    fn receive(
        url: &str,
        size: u64,
        part: &mut Part,
        hasher: &mut Sha256,
        kept: &mut u64,
        done: &mut u64,
        progress: &mut dyn FnMut(u64, u64) -> bool,
    ) -> Result<(), FetchError> {
        let config = ureq::Agent::config_builder()
            // ureq has no per-read body timeout (`timeout_recv_body` is a total
            // budget), so these bound connecting and the headers, and the body
            // loop below bounds each block: Python's idle `timeout=60`.
            .timeout_resolve(Some(IDLE_TIMEOUT))
            .timeout_connect(Some(IDLE_TIMEOUT))
            .timeout_send_request(Some(IDLE_TIMEOUT))
            .timeout_recv_response(Some(IDLE_TIMEOUT))
            .user_agent(crate::http::default_user_agent())
            .build();
        let agent = ureq::Agent::new_with_config(config);
        // ureq would offer gzip, and a byte range of a compressed file is no
        // part of this one.
        let mut request = agent.get(url).header("Accept-Encoding", "identity");
        if *kept > 0 {
            request = request.header("Range", format!("bytes={kept}-"));
        }
        let response = request.call().map_err(|e| match e {
            ureq::Error::StatusCode(416) if *kept > 0 => {
                FetchError::StalePart(format!("the server has nothing from byte {kept} on"))
            }
            ureq::Error::StatusCode(status) => FetchError::Model(ModelError::Status {
                status,
                message: e.to_string(),
            }),
            _ => FetchError::Model(ModelError::Transport(e.to_string())),
        })?;
        if *kept > 0 && response.status().as_u16() != 206 {
            // The whole file, from its first byte.
            part.restart()?;
            hasher.reset();
            (*kept, *done) = (0, 0);
        } else if *kept > 0 {
            let range = response.headers().get("Content-Range");
            let range = range.and_then(|v| v.to_str().ok()).unwrap_or_default();
            if !range
                .to_ascii_lowercase()
                .starts_with(&format!("bytes {kept}-"))
            {
                return Err(FetchError::StalePart(format!(
                    "the server did not continue from byte {kept}"
                )));
            }
        }
        let mut reader = response.into_body().into_reader();
        // A thread reads, so the loop can give up on a stalled block.
        // shortcut: on a stall the thread stays blocked in `read` (the socket
        // has no read timeout) until the OS drops the connection; give the
        // agent a body timeout if a long-lived process sees many stalls.
        let (tx, rx) = std::sync::mpsc::sync_channel::<std::io::Result<Vec<u8>>>(1);
        std::thread::spawn(move || loop {
            let mut buf = vec![0u8; BLOCK_SIZE];
            match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    buf.truncate(n);
                    if tx.send(Ok(buf)).is_err() {
                        break;
                    }
                }
                Err(e) => {
                    let _ = tx.send(Err(e));
                    break;
                }
            }
        });
        loop {
            let block = match rx.recv_timeout(IDLE_TIMEOUT) {
                // A read error here is the connection's, not the disk's.
                Ok(block) => block.map_err(|e| ModelError::Transport(e.to_string()))?,
                Err(RecvTimeoutError::Timeout) => {
                    return Err(ModelError::Transport("download stalled".to_string()).into());
                }
                Err(RecvTimeoutError::Disconnected) => return Ok(()),
            };
            part.file.write_all(&block)?;
            hasher.update(&block);
            *done += block.len() as u64;
            if *done > size {
                return Err(ModelError::SizeMismatch {
                    expected: size,
                    actual: *done,
                }
                .into());
            }
            if !progress(*done, size) {
                return Err(ModelError::Cancelled.into());
            }
        }
    }
}

#[cfg(all(feature = "model-download", feature = "http-ureq"))]
pub use download::{download_model, download_model_from, download_verified};
