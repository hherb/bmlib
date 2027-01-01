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

"""What an LLM call costs: prices, the conditions on them, and the arithmetic.

Every price is in US dollars per million tokens.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

_TOKENS_PER_PRICE = 1_000_000


@dataclass(frozen=True)
class PriceRule:
    """A price that holds instead of the base price, under a condition.

    All the conditions a rule states must hold. A cached or cache-write price of
    ``None`` is the rule's own input price.

    Attributes:
        input_cost: Dollars per million input tokens.
        output_cost: Dollars per million output tokens.
        cached_input_cost: Per million tokens read from the provider's cache.
        cache_write_cost: Per million tokens written to it.
        min_prompt_tokens: The prompt length it holds from, included.
        utc_days: The days it holds on, Monday 0; empty is every day.
        utc_start: Minutes after midnight UTC it holds from, included.
        utc_end: Minutes after midnight UTC it holds to, not included. An end at
            or before the start runs past midnight.
    """

    input_cost: float
    output_cost: float
    cached_input_cost: float | None = None
    cache_write_cost: float | None = None
    min_prompt_tokens: int = 0
    utc_days: tuple[int, ...] = ()
    utc_start: int | None = None
    utc_end: int | None = None

    def holds(self, input_tokens: int, at: datetime) -> bool:
        """Whether a prompt of *input_tokens* at *at*, in UTC, has this price."""
        if input_tokens < self.min_prompt_tokens:
            return False
        if self.utc_days and at.weekday() not in self.utc_days:
            return False
        if self.utc_start is None or self.utc_end is None:
            return True
        minute = at.hour * 60 + at.minute
        if self.utc_start < self.utc_end:
            return self.utc_start <= minute < self.utc_end
        return minute >= self.utc_start or minute < self.utc_end


@dataclass
class ModelPricing:
    """A model's price in US dollars per million tokens.

    ``cached_input_cost`` and ``cache_write_cost`` are ``None`` where the
    provider states none, and those tokens then cost ``input_cost``. ``rules``
    are the prices that hold instead at some hours or prompt lengths (#996).
    """

    input_cost: float = 0.0
    output_cost: float = 0.0
    cached_input_cost: float | None = None
    cache_write_cost: float | None = None
    rules: tuple[PriceRule, ...] = ()


def cost_of(
    pricing: ModelPricing,
    input_tokens: int,
    output_tokens: int,
    *,
    cached_input_tokens: int = 0,
    cache_write_tokens: int = 0,
    at: datetime,
) -> float:
    """Return what a call cost in US dollars.

    Args:
        pricing: The model's price.
        input_tokens: The whole prompt, cached and written tokens included.
        output_tokens: The answer, its reasoning included.
        cached_input_tokens: How many of the prompt's were read from the cache.
        cache_write_tokens: How many of the prompt's were written to it.
        at: When the call was made. Of several rules that hold then, the one
            with the highest ``min_prompt_tokens`` counts, the first among equals.

    Raises:
        ValueError: *at* states no offset, so its hour in UTC is unknown.
    """
    if at.utcoffset() is None:
        raise ValueError("at must be an aware datetime")
    at = at.astimezone(UTC)
    holding = [rule for rule in pricing.rules if rule.holds(input_tokens, at)]
    price: ModelPricing | PriceRule = max(
        holding, key=lambda rule: rule.min_prompt_tokens, default=pricing
    )
    cached = price.input_cost if price.cached_input_cost is None else price.cached_input_cost
    written = price.input_cost if price.cache_write_cost is None else price.cache_write_cost
    uncached_tokens = input_tokens - cached_input_tokens - cache_write_tokens
    return (
        uncached_tokens / _TOKENS_PER_PRICE * price.input_cost
        + cached_input_tokens / _TOKENS_PER_PRICE * cached
        + cache_write_tokens / _TOKENS_PER_PRICE * written
        + output_tokens / _TOKENS_PER_PRICE * price.output_cost
    )
