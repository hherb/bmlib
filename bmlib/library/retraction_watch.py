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
one per installation, naming the copy it uses. A copy no record names is removed by whoever
records a newer one. Rust's ``bmlib::library::retraction_watch`` is the twin, held to this
by ``tests/fixtures/library_retraction_watch.json``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from bmlib._strict_json import strict_json_loads
from bmlib.library.constants import (
    DIGEST_PREFIX_HEX,
    EXPORT_RECORD_FORMAT,
    EXPORT_RECORD_VERSION,
)
from bmlib.library.errors import BadName, LibraryError
from bmlib.library.ids import Installation
from bmlib.library.records import RecordProblem, _bad, _is_int, _string, _whole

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
