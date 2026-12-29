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

"""The shared agreement contract, ``tests/fixtures/agreement.json``.

The same file Rust's ``rust/bmlib/tests/agreement_contract.rs`` asserts
against.  ``scripts/make_agreement.py`` writes it and must still build it; the
figures themselves are counted by hand in ``tests/test_agreement.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bmlib.quality.agreement import LeftOutReason, agreement_items, agreement_report
from scripts.make_agreement import contract_text, pools, record_sets

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "agreement.json"
CONTRACT: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_the_script_still_builds_the_fixture() -> None:
    assert contract_text() == FIXTURE.read_text(encoding="utf-8")


def test_the_items_are_the_contracts() -> None:
    assert list(agreement_items()) == CONTRACT["items"]


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["name"])
def test_every_case_gives_its_report(case: dict[str, Any]) -> None:
    report = agreement_report(record_sets(case))
    assert report.to_dict() == case["report"]
    assert pools(report) == case["pools"]


def test_the_cases_cover_every_reason_and_every_kind_of_pair() -> None:
    reports = [c["report"] for c in CONTRACT["cases"]]
    assert {x["reason"] for r in reports for x in r["left_out"]} == {
        reason.value for reason in LeftOutReason
    }
    pairs = {
        (r["raters"][p["a"]]["kind"], r["raters"][p["b"]]["kind"], p["a"] == p["b"])
        for r in reports
        for p in r["pairs"]
    }
    assert pairs == {
        ("machine", "machine", True),
        ("machine", "machine", False),
        ("machine", "human", False),
        ("human", "human", False),
    }
