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

"""The Retraction Watch export kept in a folder several apps share.

A library's ``retraction-watch/`` folder (or one an app keeps in its own storage) holds
copies of the export's CSV exactly as downloaded, each written once under
``export-YYYY-MM-DD-<first 12 hex of SHA-256>.csv``, and ``records/<app>-<installation>.json``,
one per installation, naming the copy it uses. A copy older than the one an installation
has just recorded, and named by no record, is removed by that installation. Rust's
``bmlib::library::retraction_watch`` is the twin, held to this by
``tests/fixtures/library_retraction_watch.json``.
"""

from __future__ import annotations

import builtins
import json
import stat
from dataclasses import dataclass
from pathlib import Path

from bmlib._strict_json import strict_json_loads
from bmlib.library.constants import (
    DIGEST_PREFIX_HEX,
    EXPORT_RECORD_FORMAT,
    EXPORT_RECORD_VERSION,
    RECORDS_DIR,
)
from bmlib.library.errors import BadName, DigestMismatch, LibraryError, NotDownloaded
from bmlib.library.files import (
    check_folder,
    component,
    create_dir_new,
    io_error,
    is_not_downloaded,
    listing,
    read_bytes,
    remove_file,
    sha256_hex,
    write_once,
    write_replace,
)
from bmlib.library.ids import Installation
from bmlib.library.records import RecordProblem, _bad, _is_int, _string, _whole
from bmlib.library.save import _check_who, _now

_EXPORT_PREFIX = "export-"
_EXPORT_SUFFIX = ".csv"
_DIGITS = frozenset("0123456789")
_HEX = frozenset("0123456789abcdef")
_U32_MAX = 2**32 - 1


@dataclass(frozen=True)
class ExportRecord:
    """An installation's account of the copy of the export it uses."""

    installation: Installation
    name: str  # the copy's file name in the folder
    sha256: str  # 64 lowercase hex digits; the first 12 are in ``name``
    size: int
    downloaded_on: str  # ``YYYY-MM-DD``, as in ``name``
    recorded_at: str  # as the writer formatted it


def _is_day(text: str) -> bool:
    """True for ``YYYY-MM-DD`` in ASCII digits, month 01-12 and day 01-31 (no calendar
    check beyond that: the date only orders copies)."""
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    digits = text[:4] + text[5:7] + text[8:]
    if not set(digits) <= _DIGITS:
        return False
    return 1 <= int(text[5:7]) <= 12 and 1 <= int(text[8:]) <= 31


def _is_hex(text: str, length: int) -> bool:
    """True for *length* lowercase hex digits."""
    return len(text) == length and set(text) <= _HEX


def export_name(downloaded_on: str, sha256: str) -> str:
    """The file name of a copy downloaded on *downloaded_on* (``YYYY-MM-DD``) whose bytes
    have the SHA-256 *sha256* (64 lowercase hex digits).

    Raises:
        BadName: naming the date or the digest that is not in that shape.
    """
    if not _is_day(downloaded_on):
        raise BadName(downloaded_on)
    if not _is_hex(sha256, 64):
        raise BadName(sha256)
    return f"{_EXPORT_PREFIX}{downloaded_on}-{sha256[:DIGEST_PREFIX_HEX]}{_EXPORT_SUFFIX}"


def parse_export_name(name: str) -> tuple[str, str] | None:
    """The download day and digest prefix of a copy's file name, or ``None`` for a name
    :func:`export_name` does not make."""
    if not (name.startswith(_EXPORT_PREFIX) and name.endswith(_EXPORT_SUFFIX)):
        return None
    core = name[len(_EXPORT_PREFIX) : -len(_EXPORT_SUFFIX)]
    day, rest = core[:10], core[10:]
    if not rest.startswith("-"):
        return None
    prefix = rest[1:]
    if not (_is_day(day) and _is_hex(prefix, DIGEST_PREFIX_HEX)):
        return None
    return day, prefix


def parse_export_record(text: str) -> ExportRecord:
    """Read an installation's record of the copy it uses.

    The format is checked first, then the version (a newer one is ``newer`` whatever
    else it holds), then the installation, the copy's name, its digest (whose first 12
    digits must be the name's), size, download day (the name's) and ``recorded_at``.
    Unknown fields are ignored.

    Raises:
        RecordProblem: ``unreadable`` with the reason, or ``newer``.
    """
    try:
        root = strict_json_loads(text)
    except ValueError as err:  # JSONDecodeError is one
        _bad(f"not JSON: {err}")
    if not isinstance(root, dict):
        _bad("a record must be a JSON object")
    if root.get("format") != EXPORT_RECORD_FORMAT:
        _bad(f"format is not {EXPORT_RECORD_FORMAT!r}")
    version = root.get("version")
    if not _is_int(version) or not 1 <= version <= _U32_MAX:
        _bad("version must be a positive integer")
    if version > EXPORT_RECORD_VERSION:
        raise RecordProblem("newer", version=version)
    inst = root.get("installation")
    if not isinstance(inst, dict):
        _bad("installation must be an object")
    try:
        installation = Installation.new(
            _string(inst, "app", "installation"),
            _string(inst, "id", "installation"),
            _string(inst, "label", "installation"),
        )
    except LibraryError as err:
        _bad(str(err))
    name = _string(root, "name", "record")
    parsed = parse_export_name(name)
    if parsed is None:
        _bad(f"name {name!r} is not a copy of the export")
    day, prefix = parsed
    sha = _string(root, "sha256", "record")
    if not _is_hex(sha, 64):
        _bad("sha256 must be 64 lowercase hex digits")
    if sha[:DIGEST_PREFIX_HEX] != prefix:
        _bad(f"sha256 does not match the name {name!r}")
    size = _whole(root.get("size"))
    if size is None or not 0 <= size < 2**64:
        _bad("size must be a non-negative integer")
    downloaded_on = _string(root, "downloaded_on", "record")
    if downloaded_on != day:
        _bad(f"downloaded_on does not match the name {name!r}")
    return ExportRecord(
        installation=installation,
        name=name,
        sha256=sha,
        size=size,
        downloaded_on=downloaded_on,
        recorded_at=_string(root, "recorded_at", "record"),
    )


def render_export_record(record: ExportRecord) -> str:
    """The record as JSON text: two-space indent, fixed key order, a trailing newline.
    Rust's ``render_export_record`` writes the same bytes."""
    out = {
        "format": EXPORT_RECORD_FORMAT,
        "version": EXPORT_RECORD_VERSION,
        "installation": {
            "app": record.installation.app,
            "id": record.installation.id,
            "label": record.installation.label,
        },
        "name": record.name,
        "sha256": record.sha256,
        "size": record.size,
        "downloaded_on": record.downloaded_on,
        "recorded_at": record.recorded_at,
    }
    return json.dumps(out, indent=2, ensure_ascii=False) + "\n"


@dataclass(frozen=True)
class ExportCopy:
    """One copy of the export in the folder."""

    name: str  # as :func:`export_name` makes it
    downloaded_on: str  # ``YYYY-MM-DD``, from the name
    digest_prefix: str  # the first 12 hex digits of its SHA-256, from the name
    size: int  # 0 while it is not downloaded
    not_downloaded: bool  # only an iCloud placeholder: listed, never read or removed


@dataclass(frozen=True)
class ExportProblem:
    """Something in the folder that is neither a copy nor a readable record.

    ``kind`` is one of (with the fields it uses): ``stray_entry`` (``name``): not a copy and
    not ``records/``, a person's own, left alone; ``leftover_temp`` (``name``, as
    ``records/<name>`` there); ``unreadable_record`` (``file``, ``reason``);
    ``newer_record`` (``file``, ``version``); ``misnamed_record`` (``file``): a readable
    record not named ``<app>-<id>.json`` after its installation; ``record_not_downloaded``
    (``file``). Every kind but the first two withholds :meth:`ExportStore.remove_unused`.
    """

    kind: str
    name: str | None = None
    file: str | None = None
    reason: str = ""
    version: int = 0

    def hides_a_user(self) -> bool:
        """Whether some installation's use cannot be known, so no copy may be removed."""
        return self.kind not in ("stray_entry", "leftover_temp")

    def describe(self) -> str:
        """The problem in a few words, naming the file. Rust's ``describe`` says the same."""
        return {
            "stray_entry": f"{self.name} is not a copy of the export",
            "leftover_temp": f"{self.name} is a temporary file",
            "unreadable_record": f"the record {self.file} cannot be read: {self.reason}",
            "newer_record": (
                f"the record {self.file} is version {self.version}, newer than this bmlib reads"
            ),
            "misnamed_record": f"the record {self.file} is not named after its installation",
            "record_not_downloaded": f"the record {self.file} is not downloaded",
        }[self.kind]


@dataclass(frozen=True)
class ExportListing:
    """What :meth:`ExportStore.list` found: the copies newest first (by download day, a tie
    by name, both descending), the readable records by file name, and every problem."""

    copies: tuple[ExportCopy, ...] = ()
    records: tuple[ExportRecord, ...] = ()
    problems: tuple[ExportProblem, ...] = ()


@dataclass(frozen=True)
class ExportRead:
    """A copy's bytes, exactly as saved, and their SHA-256 (64 lowercase hex digits)."""

    data: bytes
    sha256: str


@dataclass(frozen=True)
class ExportRemoval:
    """What :meth:`ExportStore.remove_unused` did: the copies removed by name, those that
    could not be removed with what the system said, and why nothing was removed when a
    record could not be accounted for."""

    removed: tuple[str, ...] = ()
    failed: tuple[tuple[str, str], ...] = ()
    withheld: str | None = None


@dataclass(frozen=True)
class ExportStore:
    """The export's folder: a library's ``retraction-watch/`` (:meth:`Library.retraction_watch`)
    or one an app keeps in its own storage. *dir* need not exist yet; its parent must, by
    the first save."""

    dir: Path

    def _check_folders(self) -> None:
        """Refuse a folder or ``records/`` that is a link or a file, so nothing is read,
        written or removed through one (#761). A missing one passes.

        Raises:
            Io: one of them is not a directory itself.
        """
        check_folder(self.dir)
        check_folder(self.dir / RECORDS_DIR)

    def _check_copy(self, copy: ExportCopy) -> Path:
        """The path of *copy*, once its name is a copy's name and agrees with its fields.

        Raises:
            BadName: the name is not one :func:`export_name` makes, or its day or digest
                prefix is not the copy's.
        """
        if parse_export_name(copy.name) != (copy.downloaded_on, copy.digest_prefix):
            raise BadName(copy.name)
        return self.dir / copy.name

    def list(self) -> ExportListing:
        """Every copy, record and problem in the folder. A folder that does not exist lists
        nothing and is not made.

        Raises:
            LibraryError: the folder, or its ``records/``, exists but cannot be listed, or
                is a link or a file (``Io``), or a copy cannot be examined.
        """
        self._check_folders()
        try:
            found = listing(self.dir)
        except FileNotFoundError:
            return ExportListing()
        except OSError as err:
            raise io_error(self.dir, err, write=False) from err
        copies: list[ExportCopy] = []
        problems: builtins.list[ExportProblem] = []
        for name in found.names:
            if name == RECORDS_DIR:
                continue
            parsed = parse_export_name(name)
            if parsed is None:
                problems.append(ExportProblem("stray_entry", name=name))
                continue
            path = self.dir / name
            try:
                seen = path.lstat()
            except OSError as err:
                raise io_error(path, err, write=False) from err
            if not stat.S_ISREG(seen.st_mode):
                # A link or a folder under a copy's name is never read or removed.
                problems.append(ExportProblem("stray_entry", name=name))
                continue
            copies.append(ExportCopy(name, parsed[0], parsed[1], seen.st_size, False))
        for name in found.placeholders:
            parsed = parse_export_name(name)
            if parsed is None:
                problems.append(ExportProblem("stray_entry", name=name))
            else:
                copies.append(ExportCopy(name, parsed[0], parsed[1], 0, True))
        problems += [ExportProblem("stray_entry", name=n) for n in found.undecodable]
        problems += [ExportProblem("leftover_temp", name=n) for n in found.temps]
        copies.sort(key=lambda c: (c.downloaded_on, c.name), reverse=True)
        records = self._list_records(problems)
        return ExportListing(tuple(copies), tuple(records), tuple(problems))

    def _list_records(self, problems: builtins.list[ExportProblem]) -> builtins.list[ExportRecord]:
        """Read ``records/``, adding what cannot be read to *problems*."""
        directory = self.dir / RECORDS_DIR
        try:
            found = listing(directory)
        except FileNotFoundError:
            return []
        except OSError as err:
            raise io_error(directory, err, write=False) from err
        records: builtins.list[ExportRecord] = []
        for file in found.names:
            try:
                text = read_bytes(directory / file).decode("utf-8")
            except UnicodeDecodeError:
                problems.append(ExportProblem("unreadable_record", file=file, reason="not UTF-8"))
                continue
            except OSError as err:
                if is_not_downloaded(err):
                    problems.append(ExportProblem("record_not_downloaded", file=file))
                else:
                    problems.append(ExportProblem("unreadable_record", file=file, reason=str(err)))
                continue
            try:
                record = parse_export_record(text)
            except RecordProblem as problem:
                if problem.kind == "newer":
                    problems.append(
                        ExportProblem("newer_record", file=file, version=problem.version)
                    )
                else:
                    problems.append(
                        ExportProblem("unreadable_record", file=file, reason=problem.reason)
                    )
                continue
            if file != record.installation.record_file_name():
                problems.append(ExportProblem("misnamed_record", file=file))
                continue
            records.append(record)
        problems += [ExportProblem("record_not_downloaded", file=f) for f in found.placeholders]
        problems += [
            ExportProblem("unreadable_record", file=f, reason="its name is not UTF-8")
            for f in found.undecodable
        ]
        problems += [ExportProblem("leftover_temp", name=f"{RECORDS_DIR}/{n}") for n in found.temps]
        return records

    def save(self, data: bytes, downloaded_on: str) -> ExportCopy:
        """Save a downloaded copy, written once under the name :func:`export_name` gives
        it; the same bytes saved again the same day are found there and not written twice.
        Makes the folder and its ``records/`` when absent.

        Raises:
            BadName: *downloaded_on* is not ``YYYY-MM-DD``.
            FileClash: other bytes hold the name.
            LibraryError: a write failed.
        """
        sha = sha256_hex(data)
        name = export_name(downloaded_on, sha)
        for directory in (self.dir, self.dir / RECORDS_DIR):
            try:
                create_dir_new(directory)
            except OSError as err:
                raise io_error(directory, err, write=True) from err
        write_once(self.dir / name, data, sha)
        return ExportCopy(name, downloaded_on, sha[:DIGEST_PREFIX_HEX], len(data), False)

    def read(self, copy: ExportCopy) -> ExportRead:
        """A copy's bytes, checked against the digest in its name.

        Raises:
            NotDownloaded: the copy is only a placeholder.
            DigestMismatch: the bytes are not the ones saved (changed, or cut short).
            BadName: *copy* is not a copy's name with its own day and digest prefix.
            LibraryError: the read failed, or the folder is a link (``Io``).
        """
        path = self._check_copy(copy)
        self._check_folders()
        if copy.not_downloaded:
            raise NotDownloaded(str(self.dir), copy.name)
        try:
            data = read_bytes(path)
        except OSError as err:
            raise io_error(path, err, write=False) from err
        sha = sha256_hex(data)
        if sha[:DIGEST_PREFIX_HEX] != copy.digest_prefix:
            raise DigestMismatch(self.dir.name, copy.name, copy.digest_prefix, sha)
        return ExportRead(data, sha)

    def record_use(self, who: Installation, copy: ExportCopy, sha256: str) -> None:
        """Write *who*'s record: it uses *copy*, whose whole digest is *sha256* (from
        :meth:`read` or the bytes saved). Replaces its earlier record; no other
        installation's record is touched.

        Raises:
            DigestMismatch: *sha256* is not 64 lowercase hex digits starting with the
                copy's prefix.
            BadInstallation: *who* is not an installation :meth:`Installation.new` makes.
            BadName: *copy* is not a copy's name with its own day and digest prefix.
            LibraryError: the write failed, or the folder is a link (``Io``).
        """
        _check_who(who)
        self._check_copy(copy)
        self._check_folders()
        if not _is_hex(sha256, 64) or sha256[:DIGEST_PREFIX_HEX] != copy.digest_prefix:
            raise DigestMismatch(self.dir.name, copy.name, copy.digest_prefix, sha256)
        record = ExportRecord(
            installation=who,
            name=copy.name,
            sha256=sha256,
            size=copy.size,
            downloaded_on=copy.downloaded_on,
            recorded_at=_now(),
        )
        directory = self.dir / RECORDS_DIR
        try:
            create_dir_new(directory)
        except OSError as err:
            raise io_error(directory, err, write=True) from err
        write_replace(
            directory / component(who.record_file_name()),
            render_export_record(record).encode("utf-8"),
        )

    def remove_unused(self, keep: ExportCopy) -> ExportRemoval:
        """Remove every downloaded copy older than *keep* (the copy just recorded, which a
        synced folder may not show a record for yet) that no record names. A copy of
        *keep*'s day or later is never removed: another app may have just saved it and not
        yet recorded it. Nothing is removed
        when any record cannot be accounted for (unreadable, newer, misnamed or not
        downloaded): ``withheld`` says which. A copy that cannot be removed is listed in
        ``failed``, never raised.

        Raises:
            BadName: *keep* is not what it says (:meth:`_check_copy`): its day decides what
                is removed, so one that is not a copy's day removes nothing (#902).
            LibraryError: the folder cannot be listed.
        """
        self._check_copy(keep)
        found = self.list()
        hiding = next((p for p in found.problems if p.hides_a_user()), None)
        if hiding is not None:
            return ExportRemoval(withheld=hiding.describe())
        named = {r.name for r in found.records}
        removed: builtins.list[str] = []
        failed: builtins.list[tuple[str, str]] = []
        for copy in found.copies:
            older = copy.downloaded_on < keep.downloaded_on
            if not older or copy.not_downloaded or copy.name in named:
                continue
            try:
                remove_file(self.dir / copy.name)
            except OSError as err:
                failed.append((copy.name, str(err)))
            else:
                removed.append(copy.name)
        return ExportRemoval(tuple(sorted(removed)), tuple(failed))
