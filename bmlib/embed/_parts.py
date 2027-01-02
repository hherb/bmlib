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

"""The part files of a model download: their names, and whose they are (#1006, #1008).

Stdlib only. A part outlives its download when the network broke off or the
process was ended, and the next download continues it. Whether one is free is
asked of the operating system, which drops a file lock with the process that
held it; a process ID in the name could not say so, being given out again.
"""

from __future__ import annotations

import contextlib
import os
import re
import stat
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

_OLD_PART_AGE_SECONDS = 24 * 3600
"""bmlib 0.16.0 and older hold no lock on their parts, so only age says such a
part is nobody's: a download writes at least once a minute, or gives up."""


@dataclass
class Part:
    """An open part file.

    ``locked`` is ``False`` only on a file system without file locks, where no
    later call could tell that the part is free, so it is never kept.
    """

    path: Path
    file: BinaryIO
    locked: bool

    def restart(self) -> None:
        """Empty the file."""
        self.file.seek(0)
        self.file.truncate()

    def publish(self, final: Path) -> None:
        """Sync the file to disk and rename it to ``final``."""
        self.file.flush()
        os.fsync(self.file.fileno())
        # The lock is held over the rename, but Windows renames no open file.
        # shortcut: there, another call may open the part in between and fail
        # this rename; retry it if a Windows host ever reports that.
        if sys.platform == "win32":
            self.file.close()
        os.replace(self.path, final)
        self.file.close()

    def leave(self) -> None:
        """Let go of the file for a later download to continue, if it can."""
        try:
            self.file.flush()
            empty = os.fstat(self.file.fileno()).st_size == 0
        except OSError:
            empty = True
        if empty or not self.locked:
            self.discard()
        else:
            self.file.close()

    def discard(self) -> None:
        """Delete the file. Raises nothing: it runs beside the caller's own error."""
        if sys.platform == "win32":  # which deletes no open file
            with contextlib.suppress(OSError):
                self.file.close()
        with contextlib.suppress(OSError):
            self.path.unlink(missing_ok=True)
        with contextlib.suppress(OSError):
            self.file.close()


def _try_lock(handle: BinaryIO) -> bool:
    """Lock the file for this handle alone; ``False`` if another one has it.

    Raises:
        OSError: If the file system has no locks.
    """
    if sys.platform == "win32":
        import msvcrt

        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except PermissionError:
            return False
    else:
        import fcntl  # flock, not lockf: that one is per process, and threads download too

        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
    return True


def _is_at(handle: BinaryIO, path: Path) -> bool:
    """Whether ``path`` still names the regular file ``handle`` has open.

    Its last owner may have renamed it to the final name, or deleted it,
    between this call's open and its lock.
    """
    try:
        opened = os.fstat(handle.fileno())
        return stat.S_ISREG(opened.st_mode) and os.path.samestat(opened, path.lstat())
    except OSError:
        return False


def _take(path: Path) -> Part | None:
    """Open and lock the part at ``path``, or ``None`` if it is not to be had."""
    try:
        handle = path.open("r+b")
    except OSError:
        return None
    with contextlib.suppress(OSError):
        if _try_lock(handle) and _is_at(handle, path):
            return Part(path, handle, locked=True)
    handle.close()
    return None


def claim_left_part(directory: Path, file: str, sha256: str) -> Part | None:
    """Return the longest part of this very file that no download holds.

    Every other free part of ``file`` is deleted: a shorter one, one of another
    checksum, and one of bmlib 0.16.0 or older not written to for a day.
    """
    name = re.compile(
        rf"\.{re.escape(file)}\."
        r"(?:(?P<sha>[0-9a-f]{16})\.[0-9a-f-]+|[0-9a-f]{32}|[0-9]+-[0-9]+-[0-9]+)\.part"
    )
    best: Part | None = None
    best_size = 0
    try:
        paths = [path for path in directory.iterdir() if name.fullmatch(path.name)]
    except OSError:
        return None  # an unreadable directory has no part to offer
    for path in paths:
        part = _take(path)
        if part is None:
            continue
        found = os.fstat(part.file.fileno())
        match = name.fullmatch(path.name)
        sha = match["sha"] if match else None
        if sha is None and time.time() - found.st_mtime < _OLD_PART_AGE_SECONDS:
            part.file.close()
        elif sha == sha256[:16] and (best is None or found.st_size > best_size):
            if best is not None:
                best.discard()
            best, best_size = part, found.st_size
        else:
            part.discard()
    return best


def new_part(directory: Path, file: str, sha256: str) -> Part:
    """Create a part file named for this call alone.

    Raises:
        OSError: If it cannot be created.
    """
    while True:
        path = directory / f".{file}.{sha256[:16]}.{uuid.uuid4().hex}.part"
        handle = path.open("x+b")
        try:
            ours = _try_lock(handle) and _is_at(handle, path)
        except OSError:
            return Part(path, handle, locked=False)
        if ours:
            return Part(path, handle, locked=True)
        handle.close()  # another call found it before it was locked, and has it now
