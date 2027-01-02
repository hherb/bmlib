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

"""A user-chosen folder of papers, opened and checked."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from bmlib._strict_json import strict_json_loads
from bmlib.library.constants import (
    EXPORT_RECORD_FORMAT,
    LIBRARY_FOLDER,
    LIBRARY_FORMAT,
    LIBRARY_VERSION,
    MARKER_FILE,
    MAX_RECORD_PROBE_BYTES,
    PAPERS_DIR,
    RECORD_FORMAT,
    RECORDS_DIR,
    RETRACTION_WATCH_DIR,
)
from bmlib.library.errors import FileClash, NewerLibrary, NotALibrary, Unreachable
from bmlib.library.files import (
    create_dir_new,
    exists,
    file_len,
    first_user_entry,
    io_error,
    is_dir_following_links,
    list_names,
    read_bytes,
    sha256_hex,
    write_once,
)
from bmlib.library.ids import Installation, PaperInfo, SourceKind
from bmlib.library.retraction_watch import ExportStore
from bmlib.library.save import (
    record_file_use,
    release_file,
    remove_paper_folder,
    remove_source_file,
    save_file,
)
from bmlib.library.scan import FileRef, Scan, read_file, scan_library

_U32_MAX = 2**32 - 1


class Library:
    """An opened library folder."""

    def __init__(self, root: Path) -> None:
        """Wrap *root* as is; use :func:`open_library`, which checks it."""
        self._root = root

    @property
    def root(self) -> Path:
        """The library's folder."""
        return self._root

    def scan(self) -> Scan:
        """Read every paper folder; trouble inside one is a :class:`Problem`. Never writes."""
        return scan_library(self._root)

    def read(self, file: FileRef) -> bytes:
        """Read a file's bytes, checking them against ``file.sha256`` (see :func:`read_file`)."""
        return read_file(self._root, file)

    def save(
        self,
        who: Installation,
        paper: PaperInfo,
        data: bytes,
        kind: SourceKind,
        origin: str,
    ) -> FileRef:
        """Save *data* for *paper* and note it in *who*'s record (see :func:`save_file`).

        Never overwrites: a file of that name with other bytes raises :class:`FileClash`.
        """
        return save_file(self._root, who, paper, data, kind, origin)

    def record_use(self, who: Installation, paper: PaperInfo, file: FileRef) -> None:
        """Note in *who*'s record that it uses *file*, already in the library, merging *paper*
        as :meth:`save` does (see :func:`record_file_use`)."""
        record_file_use(self._root, who, paper, file)

    def release(self, who: Installation, file: FileRef) -> None:
        """Drop *file* from *who*'s record only; the file stays (see :func:`release_file`)."""
        release_file(self._root, who, file)

    def remove_file(self, file: FileRef) -> None:
        """Delete one source file, the manual clear (see :func:`remove_source_file`)."""
        remove_source_file(self._root, file)

    def remove_folder(self, folder: str) -> None:
        """Delete a paper's whole folder, the manual clear (see :func:`remove_paper_folder`)."""
        remove_paper_folder(self._root, folder)

    def retraction_watch(self) -> ExportStore:
        """The library's Retraction Watch folder (made by the first save)."""
        return ExportStore(self.root / RETRACTION_WATCH_DIR)


@dataclass(frozen=True)
class Chosen:
    """The library in a folder the user picked (:func:`open_library_in`)."""

    library: Library
    """The library: the picked folder itself, or its ``LIBRARY_FOLDER``."""
    made: bool
    """Whether this call made the library; ``False`` when it was there already."""


def _check_marker(root: Path, data: bytes) -> None:
    """Validate a marker's bytes: JSON, the right format, and a version that is a positive
    integer within ``u32`` (the rule records use) no newer than ours."""
    try:
        value = strict_json_loads(data.decode("utf-8"))
    except ValueError as e:
        raise NotALibrary(root, f"{MARKER_FILE} is not JSON: {e}") from e
    if not isinstance(value, dict) or value.get("format") != LIBRARY_FORMAT:
        raise NotALibrary(root, f"{MARKER_FILE} is not a {LIBRARY_FORMAT} marker")
    version = value.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or not 1 <= version <= _U32_MAX:
        raise NotALibrary(root, f"{MARKER_FILE}: version must be a positive integer")
    if version > LIBRARY_VERSION:
        raise NewerLibrary(version)


def _read_marker(marker: Path) -> bytes:
    """The marker file's bytes.

    :raises Io: it cannot be read.
    """
    try:
        return read_bytes(marker)
    except OSError as e:
        raise io_error(marker, e, write=False) from e


def _marker_exists(marker: Path) -> bool:
    """Whether anything is at *marker*; one that cannot be examined raises :class:`Io`."""
    try:
        return exists(marker)
    except OSError as e:
        raise io_error(marker, e, write=False) from e


def _check_reachable(root: Path) -> None:
    """Refuse a *root* that is missing or not a folder, as :class:`Unreachable`."""
    if not is_dir_following_links(root):
        # The root is followed through links, so an unplugged drive behind one is not there.
        raise Unreachable(root, "not a folder" if root.exists() else "no such folder")


def _holds_record(directory: Path) -> bool:
    """Whether *directory* holds a record a library writes, a paper's or the Retraction Watch
    folder's: a ``.json`` file whose ``format`` is one of theirs. So *directory* is a
    ``records/`` folder of a library.

    The folder may be any app's, so a file is read only when it is named ``.json`` and no
    larger than ``MAX_RECORD_PROBE_BYTES``, and anything that cannot be listed, read or
    parsed is no evidence.
    """
    try:
        names = list_names(directory)
    except OSError:
        return False
    for name in names:
        if not name.endswith(".json"):
            continue
        path = directory / name
        try:
            if file_len(path) > MAX_RECORD_PROBE_BYTES:
                continue
            value = strict_json_loads(read_bytes(path).decode("utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(value, dict) and value.get("format") in (
            RECORD_FORMAT,
            EXPORT_RECORD_FORMAT,
        ):
            return True
    return False


def _marker_above(picked: Path) -> bool:
    """Whether a folder above *picked* (links resolved) holds a marker. One that cannot be
    examined is no evidence: on iOS the grant ends at the picked folder."""
    try:
        resolved = picked.resolve()
    except (OSError, RuntimeError):  # a loop of links
        resolved = picked.absolute()
    for directory in resolved.parents:
        try:
            if exists(directory / MARKER_FILE):
                return True
        except OSError:
            continue
    return False


def _inside_a_library(picked: Path) -> str | None:
    """Why *picked* can be seen to lie inside a library, where a new library would be one
    within another; ``None`` when nothing shows it.

    A folder above *picked* holds a marker; or *picked* is a ``records/`` folder of a library;
    or its own ``records/`` is one, so it is a paper's folder or the Retraction Watch folder;
    or a folder in it has one, so it is a library's ``papers/``. All but the first are what
    works on iOS (:func:`_marker_above`). So a folder inside another app's library passes
    there when it holds no record that can be read, an empty one above all.

    :raises Io: *picked* cannot be listed.
    """
    if _marker_above(picked):
        return f"the folder is inside a library (a folder above it holds {MARKER_FILE})"
    if _holds_record(picked):
        return "the folder holds a library's records"
    if _holds_record(picked / RECORDS_DIR):
        return "the folder is inside a library (its records hold a library's records)"
    try:
        names = list_names(picked)
    except OSError as e:
        raise io_error(picked, e, write=False) from e
    for name in names:
        if _holds_record(picked / name / RECORDS_DIR):
            return f"the folder holds a library's papers (found {name})"
    return None


def _existing_in(picked: Path) -> Library | None:
    """The library *picked* or its ``LIBRARY_FOLDER`` already holds, the first of the two
    with a marker; ``None`` when neither has one."""
    _check_reachable(picked)
    for directory in (picked, picked / LIBRARY_FOLDER):
        if _marker_exists(directory / MARKER_FILE):
            return _open_at(directory, make=False)
    return None


def open_library_in(picked: Path) -> Chosen:
    """The library in the folder the user picked, made if there is none: the rule for a
    platform whose folder picker makes no folders (iOS), where two apps must come to the same
    folder from the same pick. In this order:

    1. *picked* holds a marker: it is the library;
    2. its folder ``LIBRARY_FOLDER`` holds a marker: that is the library;
    3. otherwise ``LIBRARY_FOLDER`` is made in *picked*, and a library in it, as
       :func:`open_library` makes one.

    Unlike :func:`open_library`, an empty *picked* is not made a library itself.
    ``Chosen.made`` says which happened.

    :raises NotALibrary: besides :func:`open_library`'s reasons, there is no library yet and
        *picked* can be seen to lie inside one (a folder above it holds a marker, or it is a
        library's ``papers/``, a paper's folder, the Retraction Watch folder or a
        ``records/``), since a library would be made within a library.
    :raises LibraryError: what :func:`open_library` raises, for *picked* or the folder used.
    """
    library = _existing_in(picked)
    if library is not None:
        return Chosen(library, made=False)
    reason = _inside_a_library(picked)
    if reason is not None:
        raise NotALibrary(picked, reason)
    folder = picked / LIBRARY_FOLDER
    try:
        create_dir_new(folder)
    except OSError as e:
        raise io_error(folder, e, write=True) from e
    return Chosen(open_library(folder), made=True)


def find_library_in(picked: Path) -> Library:
    """The library already in the folder the user picked, by rules 1 and 2 of
    :func:`open_library_in`. It never makes a library, so one that is gone is reported and not
    replaced by an empty one: the call for a folder remembered from an earlier pick. A
    ``papers/`` missing from the library found is made, as :func:`open_library` makes it.

    :raises NotALibrary: neither folder holds a marker.
    :raises LibraryError: what :func:`open_library` raises for a folder that holds one.
    """
    library = _existing_in(picked)
    if library is None:
        raise NotALibrary(
            picked, f"neither the folder nor its {LIBRARY_FOLDER} holds {MARKER_FILE}"
        )
    return library


def open_library(root: Path) -> Library:
    """Open the library at *root*, creating the marker and ``papers/`` in an empty folder.

    :raises Unreachable: *root* is missing or not a folder.
    :raises NotALibrary: it holds anything but a valid marker (or only ignored names).
    :raises NewerLibrary: the marker's version is newer than ``LIBRARY_VERSION``.
    :raises ReadOnly: the marker or ``papers/`` cannot be written.
    :raises Io: the marker is not a regular file, ``papers/`` is not a folder itself (#761),
        or either cannot be read or examined.
    """
    return _open_at(root, make=True)


def _open_at(root: Path, *, make: bool) -> Library:
    """:func:`open_library`, or with *make* off the same for a folder that holds a marker:
    one without is then :class:`NotALibrary`."""
    _check_reachable(root)
    marker = root / MARKER_FILE
    first = None
    if not _marker_exists(marker):
        try:
            first = first_user_entry(root)
        except OSError as e:
            raise io_error(root, e, write=False) from e
    # The marker is looked at again after the folder seemed taken: another opener may have
    # published it (and papers/) in between.
    if _marker_exists(marker):
        _check_marker(root, _read_marker(marker))
    elif first is not None:
        raise NotALibrary(root, f"the folder is not empty (found {first}) and has no {MARKER_FILE}")
    elif not make:
        raise NotALibrary(root, f"the folder has no {MARKER_FILE}")
    else:
        text = json.dumps(
            {"format": LIBRARY_FORMAT, "version": LIBRARY_VERSION}, indent=2, ensure_ascii=False
        )
        data = (text + "\n").encode("utf-8")
        try:
            write_once(marker, data, sha256_hex(data))
        except FileClash:
            # Another opener published a marker first: it decides, not ours.
            _check_marker(root, _read_marker(marker))
    papers = root / PAPERS_DIR
    try:
        create_dir_new(papers)
    except OSError as e:
        raise io_error(papers, e, write=True) from e
    return Library(root)
