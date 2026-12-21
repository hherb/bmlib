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

"""The scripts written without spaces between words.

A leaf module, so both :mod:`bmlib.fulltext._titles` and
:mod:`bmlib.fulltext.canonical.assess` can read the ranges without an import
cycle (the canonical package imports the segmenter, which imports
``_titles``). The public name is
:data:`bmlib.fulltext.canonical.UNSPACED_SCRIPT_RANGES`.
"""

from __future__ import annotations

#: The code point ranges, inclusive, of the scripts written without spaces
#: between words: Thai, Lao, Myanmar, Khmer, the Japanese kana and Han (with
#: 々, 〆 and 〇).  Each of their characters is a word of its own to
#: :func:`bmlib.fulltext.canonical.count_words`, and each letter or number to
#: :func:`bmlib.quality.quote_is_too_short` and to the PDF title's
#: :func:`bmlib.fulltext._titles.normalise`, as Unicode's default word
#: boundaries (UAX #29) split Han.  Rust's ``UNSPACED_SCRIPT_RANGES`` is the
#: same, and ``tests/fixtures/quote_pieces.json`` pins both.
#: shortcut: a word of kana, Thai, Lao, Khmer or Myanmar spans several
#: characters, and :func:`~bmlib.fulltext.canonical.count_words` counts their
#: combining and punctuation marks too, so their counts run high; a
#: dictionary segmenter (ICU) would count them right, once a paper in those
#: scripts is measured.
UNSPACED_SCRIPT_RANGES: tuple[tuple[int, int], ...] = (
    (0x0E00, 0x0E7F),  # Thai
    (0x0E80, 0x0EFF),  # Lao
    (0x1000, 0x109F),  # Myanmar
    (0x1780, 0x17FF),  # Khmer
    (0x3005, 0x3007),  # 々 〆 〇
    (0x3040, 0x30FF),  # Hiragana, Katakana
    (0x31F0, 0x31FF),  # Katakana Phonetic Extensions
    (0x3400, 0x4DBF),  # CJK Unified Ideographs Extension A
    (0x4E00, 0x9FFF),  # CJK Unified Ideographs
    (0xF900, 0xFAFF),  # CJK Compatibility Ideographs
    (0xFF66, 0xFF9F),  # Halfwidth Katakana
    (0x20000, 0x323AF),  # Han: Extensions B to I, Compatibility Supplement (not J)
)
