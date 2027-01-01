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

"""The shared price contract, ``tests/fixtures/llm_prices.json`` (#996).

Rust's ``tests/llm_prices_contract.rs`` asserts the same file.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from bmlib.llm.pricing import ModelPricing, PriceRule, cost_of

FIXTURE: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "llm_prices.json").read_text(encoding="utf-8")
)


def _cases(section: str) -> list[Any]:
    """The section's cases as pytest parameters, never none."""
    cases = FIXTURE[section]
    assert cases, section
    return [pytest.param(case, id=case["name"]) for case in cases]


def _pricing(raw: dict[str, Any]) -> ModelPricing:
    """Build the pricing a case states."""
    rules = tuple(
        PriceRule(**{**rule, "utc_days": tuple(rule.get("utc_days", ()))})
        for rule in raw.get("rules", ())
    )
    return ModelPricing(**{**raw, "rules": rules})


class TestCosts:
    @pytest.mark.parametrize("case", _cases("costs"))
    def test_case(self, case: dict[str, Any]) -> None:
        cost = cost_of(
            _pricing(case["pricing"]),
            case["input_tokens"],
            case["output_tokens"],
            cached_input_tokens=case["cached_input_tokens"],
            cache_write_tokens=case["cache_write_tokens"],
            at=datetime.fromisoformat(case["at"]),
        )
        assert cost == pytest.approx(case["cost"], rel=1e-12)

    def test_a_moment_without_an_offset_is_refused(self) -> None:
        """Read as local or as UTC, it could be the wrong side of a peak."""
        with pytest.raises(ValueError, match="aware"):
            cost_of(ModelPricing(2.0, 8.0), 1, 1, at=datetime(2027, 1, 4, 1, 0))
