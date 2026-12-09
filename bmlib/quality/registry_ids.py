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
# the bare CRD number; it alone is case-insensitive (scoped inline flag, so
# Rust shares the string).  The last three (INPLASY, OSF, EU CTR) are new.
REGISTRY_PATTERNS: tuple[str, ...] = (
    r"NCT\d{8}",
    r"ISRCTN\d{8,}",
    r"EudraCT(?:[\s:.#-]|(?i:numbers?|nr|no))*\d{4}-\d{6}-\d{2}",
    r"ACTRN\d{14}",
    r"ChiCTR[\w-]+",
    r"CTRI/\d{4}/\d+/\d+",
    r"DRKS\d{8}",
    r"JPRN-[A-Z]+\d+",
    r"KCT\d{7}",
    r"PACTR\d{15}",
    r"SLCTR/\d{4}/\d+",
    r"TCTR\d{11}",
    r"UMIN\d{9}",
    r"NTR\d{4,}",
    r"(?i:(?:PROSPERO\s*)?CRD\d{11})",
    r"INPLASY\d{9,10}",
    r"osf\.io/[a-z0-9]{5}",
    r"\d{4}-\d{6}-\d{2}-\d{2}",
)

# Forms that are an ID only when a whole string is judged (a model-named ID,
# whose quote backs it), never found in running text: EudraCT without its word.
WHOLE_ONLY_PATTERNS: tuple[str, ...] = (r"\d{4}-\d{6}-\d{2}",)

# In running text an ID is no part of a longer word or number (#860).  The
# boundary is ASCII on purpose: Python's and Rust's Unicode ``\w`` differ, and
# an ID beside CJK text or a superscript note marker is still an ID.
_COMPILED = tuple(re.compile(rf"(?a:\b)(?:{p})(?a:\b)") for p in REGISTRY_PATTERNS)
_WHOLE = tuple(re.compile(p) for p in REGISTRY_PATTERNS + WHOLE_ONLY_PATTERNS)
# A leading registry word and its connectors, which do not tell IDs apart.
_PREFIX = re.compile(r"^(?:PROSPERO|EUDRACT(?:[:.#-]|NUMBERS?|NR|NO)*)")


@dataclass(frozen=True)
class RegistryMatch:
    """One registry ID: its text and its span (code points, end exclusive)."""

    id: str
    start: int
    end: int


def is_registry_id(candidate: str) -> bool:
    """True if the whole stripped string matches one registry pattern."""
    stripped = candidate.strip()
    return any(p.fullmatch(stripped) for p in _WHOLE)


def _scan(text: str) -> list[RegistryMatch]:
    """Every match in text order; where two overlap, the earlier (then longer) wins."""
    hits = sorted((m.start(), -m.end(), m.group()) for p in _COMPILED for m in p.finditer(text))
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


def _normalise(ident: str) -> str:
    """Upper case, whitespace removed, a leading PROSPERO or EudraCT word dropped."""
    return _PREFIX.sub("", "".join(ident.upper().split()), count=1)


def registry_ids_found(
    text: str, named: list[str], skip: list[tuple[int, int]]
) -> list[RegistryMatch]:
    """`find_registry_ids`, minus matches overlapping a skip span or already named.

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
