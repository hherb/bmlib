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

"""Whether a canonical text looks like a whole paper rather than its abstract.

A publisher's landing page converts as cleanly as its full-text page, so a
converter cannot tell the two apart; this check reads the result, from any
format. It is a heuristic and **unmeasured**: :data:`MIN_BODY_WORDS` and the
heading rule are a starting point without a corpus behind them, and a case
report or letter with no IMRaD headings fails it.

Each heading is classified by the PDF segmenter's pattern table
(:func:`bmlib.fulltext.segmenter.match_section_type`). A section under an
*Abstract* or *References* heading (at a deeper level, up to the next section
at that heading's level or above) belongs to it, so a structured abstract's
own *Methods* and *Results* are not the paper's.
"""

from __future__ import annotations

from dataclasses import dataclass

from bmlib.fulltext.canonical.model import CanonicalText, is_white_space
from bmlib.fulltext.models import SectionType
from bmlib.fulltext.segmenter import match_section_type

#: The fewest words a paper's body (its blocks outside the abstract and the
#: references) must hold. Unmeasured: a structured abstract runs to some 400
#: words and a research letter to about 1,000; a longer abstract page or a
#: shorter paper is misjudged.
MIN_BODY_WORDS = 1000

#: The code point ranges, inclusive, of the scripts written without spaces
#: between words: Thai, Lao, Myanmar, Khmer, the Japanese kana and Han (with
#: 々, 〆 and 〇).  Each of their characters is a word of its own to
#: :func:`count_words`, and each letter or number to
#: :func:`bmlib.quality.quote_is_too_short`, as Unicode's default word
#: boundaries (UAX #29) split Han.  Rust's ``UNSPACED_SCRIPT_RANGES`` is the
#: same, and ``tests/fixtures/quote_pieces.json`` pins both.
#: shortcut: a word of kana, Thai, Lao, Khmer or Myanmar spans several
#: characters, and :func:`count_words` counts their combining and punctuation
#: marks too, so their counts run high; a dictionary segmenter (ICU) would
#: count them right, once a paper in those scripts is measured.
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

#: Headings whose sections, and those nested under them, are not the body.
_NOT_BODY = frozenset({SectionType.ABSTRACT, SectionType.REFERENCES})

#: The section that must be found, and the ones of which one must be too.
_REQUIRED = SectionType.METHODS
_ONE_OF = frozenset({SectionType.RESULTS, SectionType.DISCUSSION})


@dataclass(frozen=True)
class FullTextAssessment:
    """What :func:`assess_full_text` found, and its verdict.

    ``section_types`` are the classified headings outside the abstract and the
    references (those two themselves included), each once, in document order;
    ``body_words`` counts the words of the blocks outside them. The verdict,
    :attr:`is_full_text`, is computed from the two, so no assessment can carry
    one they contradict.
    """

    section_types: tuple[SectionType, ...]
    body_words: int

    @property
    def is_full_text(self) -> bool:
        """Whether the text looks like a whole paper (see :func:`assess_full_text`)."""
        return (
            _REQUIRED in self.section_types
            and any(k in _ONE_OF for k in self.section_types)
            and self.body_words >= MIN_BODY_WORDS
        )

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-serialisable form, the shape the shared contract pins."""
        return {
            "is_full_text": self.is_full_text,
            "section_types": [t.value for t in self.section_types],
            "body_words": self.body_words,
        }


def is_unspaced_script(ch: str) -> bool:
    """Whether *ch* is in a script written without spaces (:data:`UNSPACED_SCRIPT_RANGES`)."""
    code = ord(ch)
    return any(low <= code <= high for low, high in UNSPACED_SCRIPT_RANGES)


def count_words(text: str) -> int:
    """The number of words in *text*.

    A word is a run of characters that are not :func:`is_white_space`, but a
    character of a script written without spaces (:func:`is_unspaced_script`)
    is a word on its own: ``"研究ACE2"`` is three words.
    """
    words = 0
    in_word = False
    for ch in text:
        if is_white_space(ch):
            in_word = False
        elif is_unspaced_script(ch):
            words += 1
            in_word = False
        elif not in_word:
            words += 1
            in_word = True
    return words


def assess_full_text(text: CanonicalText) -> FullTextAssessment:
    """Judge whether *text* is a whole paper (see the module docstring).

    It is when a *Methods* heading and a *Results* or *Discussion* one lie
    outside the abstract and the references, and the body holds at least
    :data:`MIN_BODY_WORDS`.
    """
    found: list[SectionType] = []
    body_words = 0
    excluded_level: int | None = None
    for section in text.sections:
        if excluded_level is not None and section.level > excluded_level:
            continue
        excluded_level = None
        kind = SectionType.UNKNOWN
        if section.heading_span is not None:
            kind, _ = match_section_type(text.span_text(section.heading_span))
        if kind is not SectionType.UNKNOWN and kind not in found:
            found.append(kind)
        if kind in _NOT_BODY:
            excluded_level = section.level
            continue
        body_words += sum(count_words(text.span_text(b.span)) for b in section.blocks)
    return FullTextAssessment(tuple(found), body_words)
