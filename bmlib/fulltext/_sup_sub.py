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

"""The digits of a ``<sup>`` or ``<sub>``, as Unicode prints them (issue #952).

Shared by the JATS reader and the HTML converter; Rust's is
``fulltext::jats_text::script_digits``.
"""

from __future__ import annotations

#: What a deposit writes for a script's sign: a plus, or a minus spelled as a
#: hyphen, a dash or U+2212.
_PLUS = "+"
_MINUSES = "-\u2010\u2011\u2012\u2013\u2212"
_SIGNS = frozenset(_PLUS + _MINUSES)

#: The white space a deposit sets inside a script (``<sup>\u2212\u20093</sup>``).
#: Listed, and not a Unicode property, so that both languages agree. U+0000 is
#: the reader's mark for a line break in a table cell.
_SPACES = "\x00 \t\n\r\u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f"
_WITHOUT_SPACES = str.maketrans("", "", _SPACES)


def _table(digits: str, plus: str, minus: str) -> dict[int, int]:
    """A translation of ASCII digits and every sign to one script's characters."""
    return str.maketrans("0123456789" + _PLUS + _MINUSES, digits + plus + minus * len(_MINUSES))


#: Each script element's characters. Every one replaces one character by one,
#: so an offset into the text stays true.
_SCRIPT_DIGITS = {
    "sup": _table("⁰¹²³⁴⁵⁶⁷⁸⁹", "⁺", "⁻"),
    "sub": _table("₀₁₂₃₄₅₆₇₈₉", "₊", "₋"),
}

#: The elements :func:`script_digits` reads.
SCRIPTS = frozenset(_SCRIPT_DIGITS)

#: Every digit :func:`script_digits` prints.
PRINTED_DIGITS = frozenset("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉")


def script_digits(name: str, text: str) -> str:
    """The *text* of a closed ``<sup>`` or ``<sub>`` (*name*), its digits raised or lowered.

    Only a text that is digits, with at most one sign before or after them:
    ``10<sup>3</sup>`` reads ``10³`` and not ``103``, ``Ca<sup>2+</sup>``
    ``Ca²⁺``. Any other text (``a``, ``th``, ``1,2``) is returned as it is, as
    Unicode has no comma and few letters to print it with. The result is as
    many characters long as *text*.
    """
    bare = text.translate(_WITHOUT_SPACES)
    if bare[:1] in _SIGNS:
        bare = bare[1:]
    elif bare[-1:] in _SIGNS:
        bare = bare[:-1]
    if not (bare.isascii() and bare.isdigit()):
        return text
    return text.translate(_SCRIPT_DIGITS[name])
