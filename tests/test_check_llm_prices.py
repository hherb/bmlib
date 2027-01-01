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

"""``scripts/check_llm_prices.py``: a built-in price that is no longer the listed one."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from bmlib.llm.providers import get_provider

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check_llm_prices.py"
_spec = importlib.util.spec_from_file_location("check_llm_prices", _PATH)
assert _spec is not None and _spec.loader is not None
check_llm_prices = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_llm_prices)
check = check_llm_prices.check

_PER_TOKEN = {
    "prompt": "input_cost",
    "completion": "output_cost",
    "input_cache_read": "cached_input_cost",
    "input_cache_write": "cache_write_cost",
}


def _listed() -> list[dict[str, object]]:
    """OpenAI's built-in table as OpenRouter would list it."""
    rows: list[dict[str, object]] = []
    for model, price in type(get_provider("openai", api_key="x")).MODEL_PRICING.items():
        pricing: dict[str, object] = _prices(price)
        # OpenRouter says "from 272,000" where OpenAI says "above".
        pricing["overrides"] = [
            {**_prices(rule), "min_prompt_tokens": rule.min_prompt_tokens - 1}
            for rule in price.rules
        ]
        rows.append({"id": f"openai/{model}", "created": 1, "pricing": pricing})
    return rows


def _prices(price: object) -> dict[str, object]:
    values = {key: getattr(price, name) for key, name in _PER_TOKEN.items()}
    return {key: repr(v / 1_000_000) for key, v in values.items() if v is not None}


def _fetch(rows: list[dict[str, object]]):
    reply = {"data": rows, "links": {"next": None}, "total_count": len(rows)}
    return lambda url: json.dumps(reply)


def _row(rows: list[dict[str, object]], model: str) -> dict:
    return next(row for row in rows if row["id"] == f"openai/{model}")


def test_the_built_in_prices_agree_with_the_same_prices_listed():
    assert check("openai", _fetch(_listed())) == []


@pytest.mark.parametrize("key", list(_PER_TOKEN))
def test_a_price_that_changed_is_named(key):
    rows = _listed()
    _row(rows, "gpt-6-luna")["pricing"][key] = "0.00009"
    (problem,) = check("openai", _fetch(rows))
    assert problem.startswith("openai:gpt-6-luna: ")
    assert f"{_PER_TOKEN[key]} is " in problem and "90 listed" in problem


@pytest.mark.parametrize(
    "change", [{"min_prompt_tokens": 100_000}, {"prompt": "0.00009"}, {"utc_days": ["monday"]}]
)
def test_a_condition_or_its_price_that_changed_is_named(change):
    rows = _listed()
    _row(rows, "gpt-6-luna")["pricing"]["overrides"][0].update(change)
    (problem,) = check("openai", _fetch(rows))
    assert problem.startswith("openai:gpt-6-luna: ")


def test_a_condition_that_went_away_is_named():
    rows = _listed()
    _row(rows, "gpt-6-luna")["pricing"]["overrides"] = []
    (problem,) = check("openai", _fetch(rows))
    assert problem.startswith("openai:gpt-6-luna: ")


def test_the_same_prices_written_as_other_rules_agree():
    rows = _listed()
    pricing = _row(rows, "gpt-6-luna")["pricing"]
    base = {key: value for key, value in pricing.items() if key != "overrides"}
    halves = [{**base, "utc_start": 0, "utc_end": 1200}, {**base, "utc_start": 1200, "utc_end": 0}]
    pricing["overrides"] += halves
    assert check("openai", _fetch(rows)) == []


def test_a_price_that_differs_for_some_minutes_is_named():
    rows = _listed()
    window = {"prompt": "0.00009", "utc_start": 410, "utc_end": 415}
    _row(rows, "gpt-6-luna")["pricing"]["overrides"].append(window)
    (problem,) = check("openai", _fetch(rows))
    assert "04:10" in problem


def test_a_price_the_providers_page_does_not_state_is_not_compared():
    rows = _listed()
    _row(rows, "gpt-4o")["pricing"]["input_cache_write"] = "0.00009"
    assert check("openai", _fetch(rows)) == []


def test_a_default_model_with_no_row_is_named():
    rows = [row for row in _listed() if row["id"] != "openai/gpt-4o"]
    assert check("openai", _fetch(rows)) == ["openai:gpt-4o: no listed price"]


def test_an_unfiltered_reply_is_not_agreement():
    others = [
        {"id": f"{author}/x", "created": 1, "pricing": {"prompt": "0", "completion": "0"}}
        for author in ("anthropic", "deepseek", "mistralai", "google")
    ]
    (problem,) = check("openai", _fetch(_listed() + others))
    assert problem == "openai: not checked: the price list is not filtered by provider"


def test_a_failed_request_is_not_agreement():
    def fail(url: str) -> str:
        raise OSError("no route")

    assert check("openai", fail) == ["openai: not checked: no route"]


def test_main_asks_every_provider_and_fails_on_any_problem(monkeypatch, capsys):
    asked = []

    def one(provider, fetch):
        asked.append(provider)
        return ["gemini: not checked: no route"] if provider == "gemini" else []

    monkeypatch.setattr(check_llm_prices, "check", one)
    assert check_llm_prices.main() == 1
    assert asked == ["anthropic", "openai", "deepseek", "mistral", "gemini"]
    assert capsys.readouterr().out == "gemini: not checked: no route\n"


def test_main_passes_when_all_agree(monkeypatch, capsys):
    monkeypatch.setattr(check_llm_prices, "check", lambda provider, fetch: [])
    assert check_llm_prices.main() == 0
    assert "agree" in capsys.readouterr().out
