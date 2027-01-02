# bmlib — shared library for biomedical literature tools
# Copyright (C) 2024-2026 Dr Horst Herb
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""The embedding model files and a verified download.

Stdlib only. A file is never visible at its final path unless its size and
sha256 matched.
"""

from __future__ import annotations

import hashlib
import http.client
import logging
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from bmlib import __version__
from bmlib.embed._parts import Part, claim_left_part, new_part

logger = logging.getLogger(__name__)

BLOCK_SIZE = 1024 * 1024
HTTP_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class ModelFile:
    """A model file pinned to a repository revision, size and checksum.

    Raises:
        ValueError: On construction, unless ``revision`` is a 40-hex commit (a
            branch name would defeat the pinning), ``file`` a bare file name
            (it is joined to the download directory), ``size`` positive and
            ``sha256`` 64 lower-case hex digits (any other spelling never
            verifies, so every launch would fetch the file again).
    """

    repo: str
    revision: str
    file: str
    size: int
    sha256: str

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[0-9a-f]{40}", self.revision):
            raise ValueError(f"revision must be a 40-hex commit, not {self.revision!r}")
        if self.file in ("", ".", "..") or Path(self.file).name != self.file or "\\" in self.file:
            raise ValueError(f"file must be a bare file name, not {self.file!r}")
        if self.size <= 0:
            raise ValueError(f"size must be positive, not {self.size}")
        if not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
            raise ValueError(f"sha256 must be 64 lower-case hex digits, not {self.sha256!r}")

    def url(self) -> str:
        """Return the revision-pinned download URL."""
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.file}"


_REPO = "hherb/snowflake-arctic-embed-l-v2.0-gguf"
_REVISION = "c0a1ca8894e853259b9e2aeb1a873f6d50ae5701"

ARCTIC_EMBED_L_V2_F16 = ModelFile(
    _REPO,
    _REVISION,
    "snowflake-arctic-embed-l-v2.0-F16.gguf",
    1157672160,
    "19227acecdaead5b4272216bda90c9025fa25c243f2abffe755cf89c7fc1b719",
)
ARCTIC_EMBED_L_V2_Q8_0 = ModelFile(
    _REPO,
    _REVISION,
    "snowflake-arctic-embed-l-v2.0-Q8_0.gguf",
    634554720,
    "363d89f6c2476bd5dcb010780884ab19ba3ba19b17aed0953a53877524323b88",
)


class ModelVerificationError(Exception):
    """A model file's size or sha256 is not the pinned one.

    Only ever raised as :class:`SizeMismatchError` or
    :class:`ChecksumMismatchError`, whose class attribute ``what`` (``"size"``
    or ``"sha256"``) says which, so the two can never disagree.
    """

    what: ClassVar[str]

    def __init__(self, path: Path, expected: int | str, actual: int | str) -> None:
        super().__init__(f"{path}: {self.what} is {actual}, expected {expected}")
        self.path = path
        self.expected = expected
        self.actual = actual

    def __reduce__(self) -> tuple[Any, ...]:  # ``args`` holds the message, not the fields
        return type(self), (self.path, self.expected, self.actual), self.__dict__


class SizeMismatchError(ModelVerificationError):
    """The size is not the pinned one (Rust: ``ModelError::SizeMismatch``).

    ``actual`` is ``"more than N"`` for a download stopped at its first excess block.
    """

    what = "size"


class ChecksumMismatchError(ModelVerificationError):
    """The sha256 is not the pinned one (Rust: ``ModelError::ChecksumMismatch``)."""

    what = "sha256"


class DownloadCancelled(Exception):  # noqa: N818 - a cancel, not an error
    """The caller's ``progress`` hook returned ``False``; nothing was kept."""


class ModelDownloadError(OSError):
    """The network side of a download failed; no model file was kept.

    After a retryable one the bytes that arrived are, and the next
    :func:`download_model` continues from them.

    Only ever raised as :class:`ModelTransportError` or
    :class:`ModelStatusError`. An ``OSError``, as the ``urllib`` errors it
    replaces were, so a file-system failure stays a plain ``OSError`` beside it.
    """

    @property
    def retryable(self) -> bool:
        """Whether the same request may succeed later (Rust: ``is_retryable``)."""
        raise NotImplementedError


class ModelTransportError(ModelDownloadError):
    """No answer: no connection, a timeout, or a body that broke off.

    Rust: ``ModelError::Transport``. Always worth a retry.
    """

    @property
    def retryable(self) -> bool:
        """Always ``True``."""
        return True


class ModelStatusError(ModelDownloadError):
    """The server refused the request (Rust: ``ModelError::Status``).

    Only 408, 429 and a 5xx are worth a retry.
    """

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message

    def __reduce__(self) -> tuple[Any, ...]:  # ``args`` holds the text, not the fields
        return type(self), (self.status, self.message), self.__dict__

    @property
    def retryable(self) -> bool:
        """``True`` for 408, 429 and 500-599."""
        return self.status in (408, 429) or 500 <= self.status <= 599


def _check(path: Path, model: ModelFile, size: int, sha256: str) -> None:
    if size != model.size:
        raise SizeMismatchError(path, model.size, size)
    if sha256 != model.sha256:
        raise ChecksumMismatchError(path, model.sha256, sha256)


def verify_model(path: Path, model: ModelFile) -> None:
    """Check a file's size, then its streamed sha256.

    Raises:
        ModelVerificationError: On a mismatch.
        OSError: If the file cannot be read.
    """
    size = path.stat().st_size
    if size != model.size:
        raise SizeMismatchError(path, model.size, size)
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(BLOCK_SIZE):
            digest.update(block)
    _check(path, model, size, digest.hexdigest())


class _StalePartError(Exception):
    """The bytes an earlier download left cannot be built on."""


def _open(url: str, start: int) -> http.client.HTTPResponse:
    """Request ``url`` from byte ``start`` on."""
    headers = {"User-Agent": f"bmlib/{__version__}"}
    if start:
        headers["Range"] = f"bytes={start}-"
    request = urllib.request.Request(url, headers=headers)
    try:
        response: http.client.HTTPResponse = urllib.request.urlopen(
            request, timeout=HTTP_TIMEOUT_SECONDS
        )
    except urllib.error.HTTPError as exc:
        exc.close()
        if start and exc.code == 416:
            raise _StalePartError(f"the server has nothing from byte {start} on") from exc
        raise ModelStatusError(exc.code, str(exc.reason)) from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ModelTransportError(str(exc)) from exc
    return response


def _read(response: http.client.HTTPResponse) -> bytes:
    try:
        return response.read(BLOCK_SIZE)
    except (OSError, http.client.HTTPException) as exc:
        raise ModelTransportError(str(exc)) from exc


def _fetch(
    model: ModelFile, part: Part, progress: Callable[[int, int], bool | None] | None
) -> None:
    """Fill ``part`` from where it stops, then check its size and sha256.

    Raises:
        _StalePartError: If what the part held beforehand may be at fault, so
            that only a download from the first byte can tell.
    """
    out = part.file
    digest = hashlib.sha256()
    kept = 0  # the bytes of an earlier download this one builds on
    out.seek(0)
    while block := out.read(BLOCK_SIZE):
        digest.update(block)
        kept += len(block)
    done = kept
    try:
        if done < model.size:
            with _open(model.url(), kept) as response:
                if kept and response.status != 206:  # the whole file, from its first byte
                    part.restart()
                    digest = hashlib.sha256()
                    kept = done = 0
                elif kept and not (response.headers["Content-Range"] or "").lower().startswith(
                    f"bytes {kept}-"
                ):
                    raise _StalePartError(f"the server did not continue from byte {kept}")
                while block := _read(response):
                    out.write(block)
                    digest.update(block)
                    done += len(block)
                    if done > model.size:  # stop at the first excess block
                        raise SizeMismatchError(part.path, model.size, f"more than {model.size}")
                    if progress is not None and progress(done, model.size) is False:
                        raise DownloadCancelled(f"download of {model.file} cancelled")
                if response.length:  # the connection closed before Content-Length was met
                    raise ModelTransportError(f"body broke off after {done} bytes")
        _check(part.path, model, done, digest.hexdigest())
    except ModelVerificationError as exc:
        if kept:
            raise _StalePartError(str(exc)) from exc
        raise


def download_model(
    model: ModelFile,
    directory: Path,
    progress: Callable[[int, int], bool | None] | None = None,
) -> Path:
    """Return the verified model file in ``directory``, downloading it if needed.

    An already-verified file costs no network, but it is re-hashed on every
    call (about 1 s per GB), so call this once per launch. A mismatched one is
    deleted, with a WARNING, and fetched again. The download goes through a
    temporary file named for this call alone (``.<file>.<checksum>.<id>.part``),
    which is synced to disk before the rename, so concurrent calls cost
    bandwidth and never a corrupt file.

    A download that broke off is continued: the temporary file is kept after a
    retryable error, and after the process was ended, and the next call takes
    it up with a ``Range`` request. One whose bytes turn out unusable is
    downloaded from the start within the same call, with a WARNING. The file is
    removed on any other failure and on a cancel. Every call also removes the
    temporary files of ``model.file`` that no running download holds and it
    does not continue.

    Args:
        model: The pinned file.
        directory: Where the file lives (created if missing).
        progress: Called as ``progress(done_bytes, model.size)`` per block,
            ``done_bytes`` counting what an earlier call fetched; it falls back
            when a download starts over. Returning exactly ``False`` cancels
            the download; ``None`` or ``True`` carries on.

    Returns:
        The final path.

    Raises:
        ModelVerificationError: If the downloaded bytes are not the pinned ones
            (a body shorter or longer than the pinned size included).
        ModelTransportError: If no answer came, or the body broke off.
        ModelStatusError: If the server answered with a non-success status.
        OSError: On a file-system failure.
        DownloadCancelled: If ``progress`` returned ``False``.
    """
    directory.mkdir(parents=True, exist_ok=True)
    final = directory / model.file
    if final.exists():
        try:
            verify_model(final, model)
        except ModelVerificationError as exc:
            logger.warning("deleting %s and fetching it again: %s", final, exc)
            final.unlink(missing_ok=True)  # a concurrent call may have got there first
        else:
            if left := claim_left_part(directory, model.file, model.sha256):
                left.discard()
            return final
    part = claim_left_part(directory, model.file, model.sha256) or new_part(
        directory, model.file, model.sha256
    )
    try:
        while True:
            try:
                _fetch(model, part, progress)
                break
            except _StalePartError as exc:
                logger.warning("starting the download of %s over: %s", model.file, exc)
                part.restart()  # so the next round builds on nothing, and is the last
        part.publish(final)
    except BaseException as exc:
        if isinstance(exc, ModelDownloadError) and exc.retryable:
            part.leave()
        else:
            part.discard()
        raise
    return final
