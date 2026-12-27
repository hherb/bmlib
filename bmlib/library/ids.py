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

"""Source kinds, canonical identifiers and installations."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum

from bmlib.library.constants import MAX_LABEL_CHARS
from bmlib.library.errors import BadIdentifier, BadInstallation
from bmlib.publications.storage import _normalize_doi

_APP = re.compile(r"[a-z0-9]{1,40}")
_ID = re.compile(r"[a-z0-9-]{1,64}")
# Unicode's Bidi_Control characters: the Arabic letter mark (#865), the marks, the embeddings
# and overrides, the isolates.
_BIDI = frozenset("\u061c\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
# Neither Cc nor a bidi control, but most renderers break the line there, as they do at the
# newline the control check already catches (#865).
_LINE_SEPARATORS = "\u2028\u2029"


def is_bidi_control(c: str) -> bool:
    """True for the bidirectional control characters that could disguise text shown to people."""
    return c in _BIDI


def _is_control(c: str) -> bool:
    """True for a Unicode Cc character (Rust's ``char::is_control``)."""
    return ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F


def disguises_text(c: str) -> bool:
    """True for a character that could disguise text shown to people: a control (Cc), a bidi
    control, or the line or paragraph separator (U+2028, U+2029).

    A folder name and a record's display text show it as a space; a label holding one is
    refused.
    """
    return _is_control(c) or is_bidi_control(c) or c in _LINE_SEPARATORS


def display_text(s: str) -> str:
    """*s* with a space for each character :func:`disguises_text` is true of.

    A record's title, first author and origin are shown to people (the manual clear), and
    another app may have written them, so they are cleaned when a record is read and when
    it is written (#755). The installation's label is refused instead.
    """
    return "".join(" " if disguises_text(c) else c for c in s)


class SourceKind(str, Enum):  # noqa: UP042 (the brief fixes str + Enum)
    """What a stored source file is. The values are the hand-off format's names."""

    PDF = "pdf"
    JATS = "jats"
    HTML = "html"
    MARKDOWN = "markdown"
    TEXT = "text"

    def extension(self) -> str:
        """The file extension, without a dot."""
        return {"jats": "xml", "markdown": "md", "text": "txt"}.get(self.value, self.value)

    @classmethod
    def parse(cls, name: str) -> SourceKind | None:
        """The kind named ``name`` (exactly, lower-case), or ``None``."""
        try:
            return cls(name)
        except ValueError:
            return None


def _ascii_digits(s: str) -> bool:
    """True when *s* is one or more ASCII digits (``str.isdigit`` alone admits others)."""
    return s != "" and s.isascii() and s.isdigit()


def _digits_without_zeros(s: str) -> str | None:
    """Leading zeros stripped from ASCII digits; ``None`` for none or all zeros."""
    if not _ascii_digits(s):
        return None
    return s.lstrip("0") or None


def _canonical_pmid(raw: str) -> str:
    """A PMID in canonical form: ASCII digits without leading zeros, or a preprint's ``PPR``
    (any case in, upper case out) and digits. Surrounding space is trimmed.

    Raises:
        BadIdentifier: the value is neither.
    """
    s = raw.strip()
    if s[:3].isascii() and s[:3].upper() == "PPR":
        if not _ascii_digits(s[3:]):
            raise BadIdentifier("pmid", raw)
        return "PPR" + s[3:]
    digits = _digits_without_zeros(s)
    if digits is None:
        raise BadIdentifier("pmid", raw)
    return digits


def _canonical_pmcid(raw: str) -> str:
    """A PMCID in canonical form, ``PMC`` and digits without leading zeros; the ``PMC`` prefix
    may be missing or in any case. Surrounding space is trimmed.

    Raises:
        BadIdentifier: the value is not one.
    """
    s = raw.strip()
    if s[:3].isascii() and s[:3].upper() == "PMC":
        s = s[3:]
    digits = _digits_without_zeros(s)
    if digits is None:
        raise BadIdentifier("pmcid", raw)
    return "PMC" + digits


def _canonical_doi(raw: str) -> str | None:
    """A DOI as publications' ``_normalize_doi`` gives it (lower case, no resolver prefix),
    which must then start ``10.`` and hold a ``/``; ``None`` when it is blank.

    Raises:
        BadIdentifier: the normalised value is not a DOI.
    """
    doi = _normalize_doi(raw)
    if doi is None:
        return None
    if not (doi.startswith("10.") and "/" in doi):
        raise BadIdentifier("doi", raw)
    return doi


@dataclass(frozen=True)
class PaperIds:
    """A paper's identifiers, each in canonical form or absent."""

    pmid: str | None = None
    doi: str | None = None
    pmcid: str | None = None

    def is_empty(self) -> bool:
        """True when no identifier is known."""
        return self.pmid is None and self.doi is None and self.pmcid is None

    def shares_any(self, other: PaperIds) -> bool:
        """True when both hold the same value for at least one identifier."""
        return any(
            a is not None and a == b
            for a, b in ((self.pmid, other.pmid), (self.doi, other.doi), (self.pmcid, other.pmcid))
        )

    def merged(self, other: PaperIds) -> tuple[PaperIds, list[str]]:
        """``self`` with its gaps filled from ``other``.

        Where both hold different values ``self``'s is kept and the field's name is in
        the second item.
        """
        conflicts: list[str] = []
        picked: dict[str, str | None] = {}
        for field in ("pmid", "doi", "pmcid"):
            a, b = getattr(self, field), getattr(other, field)
            if a is not None and b is not None and a != b:
                conflicts.append(field)
            picked[field] = b if a is None else a
        return PaperIds(**picked), conflicts


def canonical_ids(
    pmid: str | None = None, doi: str | None = None, pmcid: str | None = None
) -> PaperIds:
    """Canonical identifiers from raw ones; blank values become ``None``.

    Raises:
        BadIdentifier: naming the first field that is not valid.
    """

    def present(v: str | None) -> str | None:
        """*v* unless it is absent or only whitespace."""
        return v if v is not None and v.strip() else None

    p, d, c = present(pmid), present(doi), present(pmcid)
    return PaperIds(
        pmid=None if p is None else _canonical_pmid(p),
        doi=None if d is None else _canonical_doi(d),
        pmcid=None if c is None else _canonical_pmcid(c),
    )


@dataclass(frozen=True)
class PaperInfo:
    """What a folder name is built from."""

    ids: PaperIds
    title: str | None = None
    year: int | None = None
    first_author: str | None = None


@dataclass(frozen=True)
class Installation:
    """One app on one machine, which writes its own record per paper."""

    app: str
    id: str
    label: str

    @classmethod
    def new(cls, app: str, id: str, label: str) -> Installation:
        """A validated installation.

        Raises:
            BadInstallation: naming the field that is not acceptable.
        """
        if not _APP.fullmatch(app):
            raise BadInstallation("app", "1-40 characters of a-z and 0-9")
        if not _ID.fullmatch(id):
            raise BadInstallation("id", "1-64 characters of a-z, 0-9 and -")
        if not 1 <= len(label) <= MAX_LABEL_CHARS:
            raise BadInstallation("label", "must be 1 to 200 characters")
        if any(disguises_text(c) for c in label):
            raise BadInstallation(
                "label", "must not hold control, bidi or line separator characters"
            )
        return cls(app, id, label)

    def record_file_name(self) -> str:
        """The name of this installation's record file in a paper's folder."""
        return f"{self.app}-{self.id}.json"
