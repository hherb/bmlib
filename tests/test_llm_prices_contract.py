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
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from bmlib.llm import LLMResponse, price_book, refresh_prices, reset_prices
from bmlib.llm.client import call_cost
from bmlib.llm.openrouter_prices import (
    PRICE_SOURCES,
    ListedPrice,
    PriceListError,
    find_row,
    price_url,
    read_price_list,
)
from bmlib.llm.price_book import read_saved_prices
from bmlib.llm.pricing import ModelPricing, PriceRule, cost_of
from bmlib.llm.providers import get_provider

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


def _flat(pricing: ModelPricing | PriceRule) -> dict[str, Any]:
    """A pricing's numbers by name, for an approximate comparison."""
    fields = {k: v for k, v in vars(pricing).items() if k not in ("rules", "utc_days")}
    return {k: v if v is None else pytest.approx(v, rel=1e-12) for k, v in fields.items()}


def assert_same_pricing(got: ModelPricing, want: ModelPricing) -> None:
    """Prices within rounding; conditions exactly."""
    assert vars(got).keys() == vars(want).keys()
    assert _flat(got) == {k: v for k, v in vars(want).items() if k != "rules"}
    assert [rule.utc_days for rule in got.rules] == [rule.utc_days for rule in want.rules]
    for rule, wanted in zip(got.rules, want.rules, strict=True):
        assert _flat(rule) == {k: v for k, v in vars(wanted).items() if k != "utc_days"}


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


class TestReplies:
    @pytest.mark.parametrize("case", _cases("replies"))
    def test_case(self, case: dict[str, Any]) -> None:
        text = case.get("reply_text") or json.dumps(case["reply"])
        if "error" in case:
            with pytest.raises(PriceListError) as refused:
                read_price_list(case["provider"], text)
            assert case["error"] in str(refused.value)
            return
        prices = read_price_list(case["provider"], text)
        assert [(row.id, row.created) for row in prices.rows] == [
            (row["id"], row["created"]) for row in case["rows"]
        ]
        for got, want in zip(prices.rows, case["rows"], strict=True):
            assert_same_pricing(got.pricing, _pricing(want["pricing"]))
        assert list(prices.unread) == case["unread"]


class TestNames:
    @pytest.mark.parametrize("case", _cases("names"))
    def test_case(self, case: dict[str, Any]) -> None:
        listed = [ListedPrice(row["id"], row["created"], ModelPricing()) for row in case["listed"]]
        # In either order: the newest is asked for, not the first.
        for rows in (listed, listed[::-1]):
            found = find_row(case["provider"], case["model"], rows)
            assert (found.id if found else None) == case["id"]


class TestSavedFiles:
    @pytest.mark.parametrize("case", _cases("saved_files"))
    def test_case(self, case: dict[str, Any]) -> None:
        text = case.get("text") or json.dumps(case["file"])
        if case.get("refused"):
            with pytest.raises(ValueError):
                read_saved_prices(text)
            return
        saved = read_saved_prices(text)
        assert saved.keys() == case["providers"].keys()
        for name, want in case["providers"].items():
            assert saved[name].fetched_at == datetime.fromisoformat(want["fetched_at"])
            assert [(row.id, row.created, row.pricing) for row in saved[name].rows] == [
                (row["id"], row["created"], _pricing(row["pricing"])) for row in want["rows"]
            ]


class TestCalls:
    @pytest.fixture(autouse=True)
    def _saved_prices(self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
        """The prices an app saved earlier, in use because a refresh failed."""

        def fetch(url: str) -> str:
            raise OSError("no network")

        reset_prices()
        monkeypatch.setattr(price_book, "_fetch", fetch)
        path = tmp_path / "prices.json"
        path.write_text(json.dumps(FIXTURE["call_prices"]), encoding="utf-8")
        refresh_prices("deepseek", path=path)
        yield
        reset_prices()

    @pytest.mark.parametrize("case", _cases("calls"))
    def test_case(self, case: dict[str, Any]) -> None:
        own = get_provider(case["provider"]).default_base_url
        base_url = case.get("base_url") or own + case.get("base_url_suffix", "")
        provider = get_provider(case["provider"], api_key="k", base_url=base_url)
        response = LLMResponse(content="", **case["response"])
        cost = call_cost(provider, case["model"], response, datetime.fromisoformat(case["at"]))
        assert cost == (None if case["cost"] is None else pytest.approx(case["cost"], rel=1e-12))


class TestTheRequest:
    def test_it_names_one_provider(self) -> None:
        base = "https://openrouter.ai/api/v1/models?providers="
        assert {name: price_url(name) for name in PRICE_SOURCES} == {
            "anthropic": base + "anthropic",
            "openai": base + "openai",
            "deepseek": base + "deepseek",
            "mistral": base + "mistral",
            "gemini": base + "Google%20AI%20Studio",
        }
