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

"""Trial and review registry IDs found in a paper's text.

Pure pattern matching, no model.  The pattern list is pinned to
``tests/fixtures/registry_ids.json``, which Rust's
``quality::registry_ids`` asserts against too.  Offsets are code points,
end exclusive.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Source: bmlibrarian's TRIAL_REGISTRY_PATTERNS.  PROSPERO is widened to take
# the bare CRD number and the 12 digits it has issued since 2025; it alone is
# under a case-insensitive flag throughout (inline, so Rust shares the string).
# ChiCTR's tail is ASCII: ``\w`` differs between Python and Rust, and took the
# CJK word after an ID.  A hyphen joins only its letter group and its number
# (``ChiCTR-IOR-17013080``), so an ID stops at a dash before a word or a second
# ID (``ChiCTR2000029308—the``, a typographic dash read as ``-``).  INPLASY,
# OSF, IRCT, jRCT and EU CTR are new, and so are JPRN's registry prefixes
# (``JPRN-jRCTs031180001``) and the one white space between a registry's
# letters and its number (``NCT 05167019``, #908).  The second EudraCT pattern
# reads an EU CT number printed under that word (#867); it is its own pattern,
# not an optional tail, so that ``EudraCT 2004-000123-12-001`` still gives the
# first one's match.  The two EU CT patterns read an EU CT number under its
# own word (``EU CT``, ``EU-CT``, ``EUCT`` or ``CTIS``), in its three-group
# form too (#926), the same pair for the same reason.
# OSF spells out both cases (#869: its DOIs are printed in capitals), because a
# case-insensitive flag reads U+0131 as ``i`` in Python and not in Rust.
# ``\x1c-\x1f`` stands beside each ``\s`` because Python's ``\s`` holds those
# four and Rust's does not.
REGISTRY_PATTERNS: tuple[str, ...] = (
    r"NCT[\s\x1c-\x1f]?\d{8}",
    r"ISRCTN[\s\x1c-\x1f]?\d{8,}",
    r"EudraCT(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"EudraCT(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}-\d{2}",
    r"(?:EU[\s\x1c-\x1f-]?CT|CTIS)(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"(?:EU[\s\x1c-\x1f-]?CT|CTIS)(?:[\s\x1c-\x1f:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}-\d{2}",
    r"ACTRN[\s\x1c-\x1f]?\d{14}",
    r"ChiCTR(?:-[A-Za-z]{2,5})?-?[0-9][A-Za-z0-9]*",
    r"CTRI/\d{4}/\d+/\d+",
    r"DRKS[\s\x1c-\x1f]?\d{8}",
    r"JPRN-[A-Za-z]+-?\d+",
    r"KCT[\s\x1c-\x1f]?\d{7}",
    r"PACTR[\s\x1c-\x1f]?\d{15}",
    r"SLCTR/\d{4}/\d+",
    r"TCTR[\s\x1c-\x1f]?\d{11}",
    r"UMIN[\s\x1c-\x1f]?\d{9}",
    r"NTR\d{4,}",
    r"(?i)(?:PROSPERO[\s\x1c-\x1f]*)?CRD[\s\x1c-\x1f]?\d{11,12}",
    r"INPLASY\d{9,10}",
    r"[Oo][Ss][Ff]\.[Ii][Oo]/[A-Za-z0-9]{5}",
    r"IRCT[\s\x1c-\x1f]?\d{12,14}N\d+",
    r"jRCT(?:[sabc]\d{9}|\d{10})",
    r"\d{4}-\d{6}-\d{2}-\d{2}",
)

# Forms that are an ID only when a whole string is judged (a model-named ID,
# whose quote backs it), never found in running text: EudraCT without its word,
# and ANZCTR's ``p`` (prospectively registered), which a text's ID is found
# without (#869).
WHOLE_ONLY_PATTERNS: tuple[str, ...] = (r"\d{4}-\d{6}-\d{2}", r"ACTRN\d{14}p")

# Typographic dashes PDF extraction and publisher HTML print inside an ID
# (#927): U+2010-U+2015, the minus sign, the small and the full-width
# hyphen-minus.  Each is read as ``-`` before any pattern is tried, one code
# point for one, so offsets do not move and a found ID reads with ``-``.
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe63\uff0d"
_FOLD_DASHES = str.maketrans(dict.fromkeys(DASHES, "-"))

_COMPILED = tuple(re.compile(p) for p in REGISTRY_PATTERNS)
_WHOLE = tuple(re.compile(p) for p in REGISTRY_PATTERNS + WHOLE_ONLY_PATTERNS)
# A leading registry word and its connectors, which do not tell IDs apart.
_PREFIX = re.compile(r"^(?:PROSPERO|(?:EUDRACT|EU-?CT|CTIS)(?:[:.#-]|NUMBERS?|NR|NO)*)")
# ANZCTR's ``p`` after the number, upper-cased as `_bare` meets it.
_ANZCTR_P = re.compile(r"^(ACTRN\d{14})P$")
# An EU CT number's fourth group, which counts the resubmissions of one
# application (#871): ``2023-507370-41-00`` and ``2023-507370-41`` are one ID.
_EU_CT_COUNTER = re.compile(r"^(\d{4}-\d{6}-\d{2})-\d{2}$")
# One white space between a letter and a digit (``ISRCTN 12345678``), #908.
_LETTER_SPACE_DIGIT = re.compile(r"([A-Za-z])[\s\x1c-\x1f]([0-9])")


@dataclass(frozen=True)
class RegistryMatch:
    """One registry ID: its text, with ``-`` for a typographic dash (`DASHES`),
    and its span (code points, end exclusive)."""

    id: str
    start: int
    end: int


def is_registry_id(candidate: str) -> bool:
    """True if the whole stripped string matches one registry pattern.

    One white space between a letter and a digit is closed up first (#908):
    papers print ``NCT 05167019`` and a model names the ID as printed.  No
    other white space is, so ``ChiCTR is good`` and ``NCT 0516 7019`` are
    refused.  A typographic dash reads as ``-`` (`DASHES`, #927).
    """
    stripped = _LETTER_SPACE_DIGIT.sub(r"\1\2", candidate.strip().translate(_FOLD_DASHES))
    return any(p.fullmatch(stripped) for p in _WHOLE)


def _ascii_digit(char: str) -> bool:
    return char.isascii() and char.isdigit()


def _ascii_letter(char: str) -> bool:
    return char.isascii() and char.isalpha()


def _cut_from_longer(text: str, start: int, end: int) -> bool:
    """True if ``text[start:end]`` is cut out of a longer number or path (#860).

    That is: an ASCII digit directly before its first digit or directly after
    its last (``NCT123456789``), or an ASCII letter directly after its last
    letter (``osf.io/prepr`` of ``osf.io/preprints``).  A word boundary is not
    the test, on purpose: a letter against an ID's first letter, or after its
    last digit, is a lost space or a suffix (``RecruitingNCT04248998``,
    ``ACTRN12620000034932p``), which real papers print far more often than a
    longer token.  The figures are in ``docs/DECISIONS.md`` (*quality*, #860).
    """
    # An empty string, at either end of the text, is no digit and no letter.
    before = text[start - 1 : start] if start else ""
    first, last, after = text[start], text[end - 1], text[end : end + 1]
    return (
        (_ascii_digit(before) and _ascii_digit(first))
        or (_ascii_digit(last) and _ascii_digit(after))
        or (_ascii_letter(last) and _ascii_letter(after))
    )


def _scan(text: str) -> list[RegistryMatch]:
    """Every match in text order; where two overlap, the earlier (then longer) wins.

    A match cut out of a longer number or path is no match (`_cut_from_longer`).
    The text's typographic dashes read as ``-`` (`DASHES`), so a match's ``id``
    has ``-`` where the text may print another dash.
    """
    text = text.translate(_FOLD_DASHES)
    hits = sorted(
        (m.start(), -m.end(), m.group())
        for p in _COMPILED
        for m in p.finditer(text)
        if not _cut_from_longer(text, m.start(), m.end())
    )
    out: list[RegistryMatch] = []
    last_end = 0
    for start, neg_end, ident in hits:
        if start < last_end:
            continue
        last_end = -neg_end
        out.append(RegistryMatch(ident, start, last_end))
    return out


def _distinct(matches: list[RegistryMatch]) -> list[RegistryMatch]:
    """Each distinct ID (after normalising) once, at its first span."""
    seen: set[str] = set()
    out: list[RegistryMatch] = []
    for m in matches:
        if _normalise(m.id) not in seen:
            seen.add(_normalise(m.id))
            out.append(m)
    return out


def find_registry_ids(text: str) -> list[RegistryMatch]:
    """Every registry ID in text order, each distinct ID (after normalising) once at its first span.

    Where two patterns match overlapping text, the earlier (then longer) wins.
    """
    return _distinct(_scan(text))


def _bare(ident: str) -> str:
    """Upper case, ``-`` for a dash, no whitespace, no leading registry word, no ANZCTR ``p``.

    The registry words dropped are PROSPERO, EudraCT and EU CT's (`_PREFIX`).
    """
    squashed = "".join(ident.translate(_FOLD_DASHES).upper().split())
    return _ANZCTR_P.sub(r"\1", _PREFIX.sub("", squashed, count=1))


def _normalise(ident: str) -> str:
    """The form two IDs are compared in: `_bare`, and no EU CT number's fourth group (#871)."""
    return _EU_CT_COUNTER.sub(r"\1", _bare(ident))


def quote_holds_id(quote: str, ident: str) -> bool:
    """True if *quote* prints the registry ID *ident* (#876).

    Only letters and digits are compared, without case, whatever stands between
    them, because papers print ``NCT 05167019``, ``NCT# 03393013`` and EudraCT
    numbers with a typographic hyphen.  What the comparison of IDs drops is
    not asked for (a PROSPERO, EudraCT or EU CT word, ANZCTR's ``p``, an EU
    CT number's fourth group, #871): a quote that prints ``2023-507370-41`` or
    ``2023-507370-41-01`` holds ``2023-507370-41-00``, the same ID.  An ID
    cut out of a longer number or word is not held, by `_cut_from_longer`'s
    rule.  A string `is_registry_id` refuses is held by no quote.
    """
    if not is_registry_id(ident):
        return False
    chars = [c for c in _normalise(ident).lower() if c.isalnum() or not c.isascii()]
    before = "(?:^|[^0-9])" if _ascii_digit(chars[0]) else ""
    after = "(?:$|[^0-9])" if _ascii_digit(chars[-1]) else "(?:$|[^a-z])"
    return re.search(before + "[^a-z0-9]*".join(chars) + after, quote.lower()) is not None


def registry_ids_found(
    text: str, named: list[str], skip: list[tuple[int, int]]
) -> list[RegistryMatch]:
    """`find_registry_ids`, minus matches overlapping a skip span or already named.

    *named* are IDs `is_registry_id` accepts: a refused one (``nct01234567``) is
    compared all the same, and would take the text's ID off the list (#876).
    The skip filter runs before the once-each rule, so an ID first seen in a skip
    span still counts where it appears again in the body.
    """
    named_set = {_normalise(n) for n in named}
    return _distinct(
        [
            m
            for m in _scan(text)
            if _normalise(m.id) not in named_set
            and not any(m.start < e and s < m.end for s, e in skip)
        ]
    )
