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

"""The shared registry-ID contract, ``tests/fixtures/registry_ids.json``."""

from __future__ import annotations

import json
from pathlib import Path

from bmlib.quality.registry_ids import (
    DASHES,
    REGISTRY_PATTERNS,
    WHOLE_ONLY_PATTERNS,
    RegistryMatch,
    find_registry_ids,
    is_registry_id,
    quote_holds_id,
    registry_ids_found,
)

CONTRACT = json.loads(
    (Path(__file__).parent / "fixtures" / "registry_ids.json").read_text(encoding="utf-8")
)


def _triples(matches: list[RegistryMatch]) -> list[list[object]]:
    return [[m.id, m.start, m.end] for m in matches]


def test_patterns_match_fixture() -> None:
    assert list(REGISTRY_PATTERNS) == CONTRACT["patterns"]
    assert list(WHOLE_ONLY_PATTERNS) == CONTRACT["whole_only_patterns"]
    assert DASHES == CONTRACT["dashes"]


def test_fixture_cases() -> None:
    assert CONTRACT["cases"]
    for case in CONTRACT["cases"]:
        name = case["name"]
        assert _triples(find_registry_ids(case["text"])) == case["find"], name
        skip = [tuple(s) for s in case["skip"]]
        found = registry_ids_found(case["text"], case["named"], skip)
        assert _triples(found) == case["found"], name
        for candidate, expected in case["is_id"].items():
            assert is_registry_id(candidate) is expected, (name, candidate)


def test_offsets_are_code_points() -> None:
    text = "é NCT12345678"
    assert find_registry_ids(text) == [RegistryMatch("NCT12345678", 2, 13)]
    assert text[2:13] == "NCT12345678"


def test_a_quote_holds_an_id_as_the_fixture_says() -> None:
    """#876: letters and digits are compared, so a printed space or dash is no mismatch."""
    assert CONTRACT["quotes"]
    for case in CONTRACT["quotes"]:
        assert quote_holds_id(case["quote"], case["id"]) is case["holds"], case["name"]
