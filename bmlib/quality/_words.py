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

"""A paper's text as the rule-based readers take it (issue #957).

A JATS or HTML text prints a ``<sup>`` of digits in Unicode's characters
(#952), and a citation mark is written so: ``trial¹²``, ``2019³``.  Python's
``\\w`` holds them, so a mark set against a phrase hid the phrase from every
pattern that ends it on ``\\b``.  The extractors and the RoB 2 D5 checks read
a mark as spaces; Rust's ``quality::extractors::without_marks`` is the same
function.
"""

from __future__ import annotations

import re

#: The digits a ``<sup>`` of digits is printed in
#: (:func:`bmlib.fulltext._sup_sub.script_digits`).
RAISED_DIGITS = "⁰¹²³⁴⁵⁶⁷⁸⁹"

# A whole run of them that no word character follows. Possessive and anchored
# at the run's start, so a long run before a letter is read once.
_MARK = re.compile(rf"(?<![{RAISED_DIGITS}])[{RAISED_DIGITS}]++(?!\w)")


def without_marks(text: str) -> str:
    """*text* with each citation mark as spaces, one for each of its digits.

    A mark is a run of :data:`RAISED_DIGITS` that no letter, digit or
    underscore follows directly: ``trial¹² in`` and ``10³ cells``, not the mass
    number of ``¹⁵N``.  A lowered digit is part of its symbol (``N₅₀``,
    ``H₂O``) and is left.  The result is as many characters long as *text*, so
    an offset into one is an offset into the other: a pattern is run on the
    result, and the evidence is cut from *text*.
    """
    return _MARK.sub(lambda match: " " * len(match.group()), text)
