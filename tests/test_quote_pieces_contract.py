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

"""The shared contract for quotes split at their ellipses: spans are code-point indices."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bmlib.citations import split_at_ellipses
from bmlib.citations.passage_match import ELLIPSIS_PIECE_MIN_WORDS
from bmlib.fulltext.canonical import UNSPACED_SCRIPT_RANGES, count_words
from bmlib.quality import QUOTE_MIN_WORDS, quote_is_too_short, verify_quotes

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "quote_pieces.json").read_text(encoding="utf-8")
)


def test_min_piece_words_matches_the_contract() -> None:
    assert _FIXTURE["min_piece_words"] == ELLIPSIS_PIECE_MIN_WORDS


def test_min_quote_words_matches_the_contract() -> None:
    assert _FIXTURE["min_quote_words"] == QUOTE_MIN_WORDS


def test_unspaced_script_ranges_match_the_contract() -> None:
    assert [list(r) for r in UNSPACED_SCRIPT_RANGES] == _FIXTURE["unspaced_script_ranges"]


def test_each_character_of_an_unspaced_script_is_a_word() -> None:
    """Both ends of every range are a word each; a neighbour in no range is not."""
    for low, high in UNSPACED_SCRIPT_RANGES:
        assert count_words(f"a{chr(low)}{chr(high)}b") == 4
        for code in (low - 1, high + 1):
            if not any(lo <= code <= hi for lo, hi in UNSPACED_SCRIPT_RANGES):
                assert count_words(chr(code) * 2) == 1, hex(code)


@pytest.mark.parametrize("case", _FIXTURE["floor_cases"], ids=lambda c: repr(c["quote"]))
def test_floor_case(case: dict[str, Any]) -> None:
    assert quote_is_too_short(case["quote"]) is case["too_short"]


@pytest.mark.parametrize("case", _FIXTURE["split_cases"], ids=lambda c: c["name"])
def test_split_case(case: dict[str, Any]) -> None:
    assert split_at_ellipses(case["quote"]) == case["pieces"]


@pytest.mark.parametrize("case", _FIXTURE["verify_cases"], ids=lambda c: c["name"])
def test_verify_case(case: dict[str, Any]) -> None:
    citations, not_found, contradicted, dropped = verify_quotes(
        case["quotes"], case["text"], case["min_similarity"]
    )
    expected = case["expected"]
    assert [{"start": c.start, "end": c.end, "text": c.text} for c in citations] == expected[
        "citations"
    ]
    assert not_found == expected["not_found"]
    assert [[c.quote, c.contradiction.value] for c in contradicted] == expected["contradicted"]
    assert dropped == expected["dropped"]
