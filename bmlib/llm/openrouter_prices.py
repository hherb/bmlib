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

"""OpenRouter's price list for one provider, read and searched (#996).

Pure: :mod:`bmlib.llm.price_book` makes the request. OpenRouter is the source
because its ``providers=`` filter answers with the provider's own prices.
Without the filter a row holds the price of whichever host it picked.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from bmlib._strict_json import strict_json_loads
from bmlib.llm.model_listing import GEMINI_MODEL_PREFIX
from bmlib.llm.pricing import ModelPricing, PriceRule

_MODELS_URL = "https://openrouter.ai/api/v1/models?providers="
_PRICE = re.compile(r"\d+(\.\d+)?([eE][+-]?\d+)?", re.ASCII)
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MIDNIGHT = 2400
#: The names DeepSeek answers with its newest Flash model, and bills as it.
_DEEPSEEK_FLASH_NAMES = {
    "deepseek-flash",
    "deepseek-v4-flash",
    "deepseek-v4-flash-vision-exp",
    "deepseek-chat",
    "deepseek-reasoner",
}
#: The largest whole number JSON readers agree on.
_MAX_WHOLE = 2**53


class PriceListError(ValueError):
    """A reply refused whole: no price in it can be trusted."""


@dataclass(frozen=True)
class PriceSource:
    """How OpenRouter names a provider: in the filter, and in front of its model ids."""

    filter_name: str
    author: str


PRICE_SOURCES: dict[str, PriceSource] = {
    "anthropic": PriceSource("anthropic", "anthropic"),
    "openai": PriceSource("openai", "openai"),
    "deepseek": PriceSource("deepseek", "deepseek"),
    "mistral": PriceSource("mistral", "mistralai"),
    "gemini": PriceSource("Google AI Studio", "google"),
}


@dataclass(frozen=True)
class ListedPrice:
    """One model's price, with OpenRouter's id and the time it was listed (Unix)."""

    id: str
    created: int
    pricing: ModelPricing


@dataclass(frozen=True)
class PriceList:
    """A provider's prices, and the ids of its models whose price could not be read."""

    rows: tuple[ListedPrice, ...]
    unread: tuple[str, ...]


def price_url(provider: str) -> str:
    """The address of one provider's prices."""
    return _MODELS_URL + quote(PRICE_SOURCES[provider].filter_name)


def read_price_list(provider: str, text: str) -> PriceList:
    """Read OpenRouter's reply for *provider*, a name in :data:`PRICE_SOURCES`.

    Another author's models, a ``:`` variant (another service) and a model with
    a fee per call are skipped. A model whose price cannot be read for certain
    is left out and named in ``unread``.

    Raises:
        PriceListError: The reply is not the whole, filtered list.
    """
    try:
        reply = strict_json_loads(text)
    except json.JSONDecodeError as exc:
        raise PriceListError(f"the price list is not JSON: {exc.msg}") from exc
    if not isinstance(reply, dict):
        raise PriceListError("the price list is not an object")
    data = reply.get("data")
    if not isinstance(data, list):
        raise PriceListError("the price list holds no list of models")
    for row in data:
        if not isinstance(row, dict):
            raise PriceListError("the price list holds a model that is not an object")
        if not isinstance(row.get("id"), str):
            raise PriceListError("the price list holds a model without an id")
    links = reply.get("links")
    if not isinstance(links, dict) or links.get("next", "") is not None:
        raise PriceListError("the price list has more than one page, or does not say")
    total = reply.get("total_count")
    if not is_whole(total):
        raise PriceListError("the price list states no total_count")
    if total != len(data):
        raise PriceListError(f"the price list holds {len(data)} of {total} models")
    # An unknown filter name is ignored without an error, and the whole list
    # comes back with other hosts' prices. No one provider serves all five.
    authors = {row["id"].partition("/")[0] for row in data}
    if authors >= {source.author for source in PRICE_SOURCES.values()}:
        raise PriceListError("the price list is not filtered by provider")

    rows, unread = [], []
    for row in data:
        model_id = row["id"]
        if not model_id.startswith(PRICE_SOURCES[provider].author + "/") or ":" in model_id:
            continue
        try:
            pricing = _read_pricing(row.get("pricing"))
            if not is_whole(row.get("created")):
                raise ValueError("no creation time")
        except ValueError:
            unread.append(model_id)
            continue
        if pricing is not None:
            rows.append(ListedPrice(model_id, row["created"], pricing))
    if not rows:
        raise PriceListError(f"the price list holds no price for {provider} that can be read")
    return PriceList(tuple(rows), tuple(unread))


def is_whole(value: Any) -> bool:
    """Whether a JSON value is a count: a whole number, no bool, not negative."""
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= _MAX_WHOLE


def _price(value: Any) -> float:
    """Dollars per token, as a decimal string, in dollars per million."""
    if not isinstance(value, str) or not _PRICE.fullmatch(value):
        raise ValueError("not a price")
    price = float(value) * 1_000_000
    if not math.isfinite(price):
        raise ValueError("not a finite price")
    return price


def _read_pricing(raw: Any) -> ModelPricing | None:
    """A model's price, or ``None`` if it also has a fee per call.

    Raises:
        ValueError: A price or a condition cannot be read.
    """
    if not isinstance(raw, dict):
        raise ValueError("no pricing")
    if _price(raw.get("request", "0")):
        return None
    overrides = raw.get("overrides", [])
    if not isinstance(overrides, list):
        raise ValueError("overrides is not a list")
    rules = tuple(_read_rule(raw, override) for override in overrides)
    return ModelPricing(*_costs(raw), rules=rules)


def _costs(raw: dict[str, Any]) -> tuple[float, float, float | None, float | None]:
    return (
        _price(raw.get("prompt")),
        _price(raw.get("completion")),
        _price(raw["input_cache_read"]) if "input_cache_read" in raw else None,
        _price(raw["input_cache_write"]) if "input_cache_write" in raw else None,
    )


def _read_rule(base: dict[str, Any], override: Any) -> PriceRule:
    """An override's price. A price it does not state is the base's.

    In an override every price is a string and every condition is not, so an
    unknown string is a price bmlib does not count, and anything else unknown a
    condition it cannot judge.
    """
    if not isinstance(override, dict):
        raise ValueError("an override is not an object")
    conditions = {key for key, value in override.items() if not isinstance(value, str)}
    if not conditions or conditions - {"min_prompt_tokens", "utc_days", "utc_start", "utc_end"}:
        raise ValueError("an override with no condition, or an unknown one")
    if _price(override.get("request", "0")):
        raise ValueError("an override with a fee per call")
    threshold = override.get("min_prompt_tokens", 0)
    if not is_whole(threshold):
        raise ValueError("min_prompt_tokens is not a whole number")
    days: tuple[int, ...] = ()
    if "utc_days" in override:
        if not isinstance(override["utc_days"], list) or not override["utc_days"]:
            raise ValueError("utc_days is not a list of days")
        days = tuple(_DAYS.index(day) for day in override["utc_days"])
    start = end = None
    if "utc_start" in override or "utc_end" in override:
        start, end = _minutes(override.get("utc_start")), _minutes(override.get("utc_end"))
        # Which day would the hours after midnight belong to? It does not say.
        if days and 0 < end <= start:
            raise ValueError("a window past midnight on named days")
    return PriceRule(
        *_costs({**base, **override}),
        min_prompt_tokens=threshold,
        utc_days=days,
        utc_start=start,
        utc_end=end,
    )


def _minutes(value: Any) -> int:
    """Minutes after midnight of a time written as the number HHMM."""
    if not is_whole(value) or value > _MIDNIGHT or value % 100 >= 60:
        raise ValueError("not a time")
    return int(value % _MIDNIGHT // 100 * 60 + value % 100)


def find_row(provider: str, model: str, rows: Sequence[ListedPrice]) -> ListedPrice | None:
    """The row with the price of *model*, as *provider* names it, or ``None``.

    An exact name wins. Otherwise only an alias the provider documents is
    followed, to the newest model it can mean. Nothing else is guessed.
    """
    name = comparable(provider, model)
    alias = _alias(provider, name)
    tests: list[Callable[[str], object]] = [name.__eq__]
    if alias is not None:
        tests.append(re.compile(alias, re.ASCII).fullmatch)
    for test in tests:
        found = [row for row in rows if test(comparable(provider, row.id.partition("/")[2]))]
        if found:
            return max(found, key=lambda row: (row.created, row.id))
    return None


def comparable(provider: str, model: str) -> str:
    """*model* as it is compared: in lowercase, without what its writers vary."""
    name = model.lower().replace(".", "-")
    return name.removeprefix(GEMINI_MODEL_PREFIX) if provider == "gemini" else name


def _alias(provider: str, name: str) -> str | None:
    """A pattern for the models *name* stands for, if it is an alias."""
    if provider == "anthropic" and (dated := re.fullmatch(r"(.+)-\d{8}", name, re.ASCII)):
        return re.escape(dated[1])
    if provider == "deepseek":
        if name in _DEEPSEEK_FLASH_NAMES:
            return r"deepseek-v\d+(-\d+)?-flash(-\d{4})?"
        if name == "deepseek-v4-pro":
            return r"deepseek-v4-pro-\d{4}"
    if provider == "mistral" and name.endswith("-latest"):
        return re.escape(name.removesuffix("-latest")) + r"-[\d-]+"
    if provider == "gemini" and (latest := re.fullmatch(r"gemini-(.+)-latest", name)):
        return r"gemini-[\d-]+-" + re.escape(latest[1])
    # OpenAI's dated versions of one model can differ in price.
    return None
