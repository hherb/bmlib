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

"""Compare bmlib's built-in prices with the ones OpenRouter lists now.

Run it before a release. It reads one public list per provider, with no key, and
writes nothing. A difference is settled on the provider's own price page, never
by copying the listed price into the table.

Usage: ``python scripts/check_llm_prices.py``; exit 1 names each difference, and
each provider that could not be checked.
"""

from __future__ import annotations

import http.client
import itertools
import math
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from bmlib.llm.openrouter_prices import (
    PRICE_SOURCES,
    PriceListError,
    find_row,
    price_url,
    read_price_list,
)
from bmlib.llm.price_book import _fetch
from bmlib.llm.pricing import ModelPricing, cost_of
from bmlib.llm.providers import get_provider

_MONDAY = datetime(2027, 1, 4, tzinfo=UTC)


def check(provider: str, fetch: Callable[[str], str]) -> list[str]:
    """What is wrong with *provider*'s built-in prices, one line per model."""
    try:
        listed = read_price_list(provider, fetch(price_url(provider)))
    except (OSError, http.client.HTTPException, PriceListError) as exc:
        return [f"{provider}: not checked: {exc}"]
    problems = [f"{provider}: the listed price of {id} could not be read" for id in listed.unread]
    for model, built_in in type(get_provider(provider, api_key="none")).MODEL_PRICING.items():
        row = find_row(provider, model, listed.rows)
        difference = "no listed price" if row is None else _difference(built_in, row.pricing)
        if difference:
            problems.append(f"{provider}:{model}: {difference}")
    return problems


def _difference(built_in: ModelPricing, listed: ModelPricing) -> str | None:
    """The first price that differs at any hour or prompt length.

    What a token costs is compared, as one price can be written as several
    rules. It can change only where a rule of either side begins or ends. A
    cached or cache-write price the table leaves out is not compared: the
    provider's page states none.
    """
    rules = (*built_in.rules, *listed.rules)
    minutes = sorted({0} | {m for r in rules for m in (r.utc_start, r.utc_end) if m is not None})
    # The providers say "above 272,000", OpenRouter says from 272,000.
    lengths = sorted({1000} | {max(r.min_prompt_tokens + d, 1) for r in rules for d in (-9, 9)})
    for day, minute, length in itertools.product(range(7), minutes, lengths):
        at = _MONDAY + timedelta(days=day, minutes=minute)
        ours, theirs = _rates(built_in, length, at), _rates(listed, length, at)
        for name, rate in ours.items():
            stated = name in ("input_cost", "output_cost") or getattr(built_in, name) is not None
            if stated and not math.isclose(rate, theirs[name], rel_tol=1e-6):
                return (
                    f"{name} is {rate:g} built in, {theirs[name]:g} listed"
                    f" ({at:%a %H:%M} UTC, {length} input tokens)"
                )
    return None


def _rates(pricing: ModelPricing, length: int, at: datetime) -> dict[str, float]:
    """Dollars per million tokens of each kind, in a prompt of *length* at *at*."""
    per_million = 1_000_000 / length
    plain = cost_of(pricing, length, 0, at=at)
    return {
        "input_cost": plain * per_million,
        "output_cost": (cost_of(pricing, length, length, at=at) - plain) * per_million,
        "cached_input_cost": cost_of(pricing, length, 0, cached_input_tokens=length, at=at)
        * per_million,
        "cache_write_cost": cost_of(pricing, length, 0, cache_write_tokens=length, at=at)
        * per_million,
    }


def main() -> int:
    """Check every provider with a price source; 1 if anything is wrong."""
    problems = [problem for provider in PRICE_SOURCES for problem in check(provider, _fetch)]
    print("\n".join(problems) or "the built-in prices agree with the listed ones")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
