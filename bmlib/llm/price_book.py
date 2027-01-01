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

"""The prices in use: fetched when the app asks, and kept in its file (#996).

bmlib never fetches a price by itself. An app calls :func:`refresh_prices` when
a key is saved and at each start, and a call is then costed at the prices its
provider charged at the last refresh.
"""

from __future__ import annotations

import dataclasses
import http.client
import json
import logging
import math
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from bmlib import __version__
from bmlib._atomic import atomic_write
from bmlib._strict_json import strict_json_loads
from bmlib.llm.openrouter_prices import (
    PRICE_SOURCES,
    ListedPrice,
    PriceListError,
    find_row,
    is_whole,
    price_url,
    read_price_list,
)
from bmlib.llm.pricing import ModelPricing, PriceRule

logger = logging.getLogger(__name__)

#: How long the server may stay silent.
FETCH_TIMEOUT_SECONDS = 10.0
#: The largest reply read. A provider's list is about 100 KB.
MAX_REPLY_BYTES = 5_000_000

_FILE_FORMAT = "bmlib.llm_prices"
_FILE_VERSION = 1
_MINUTES_PER_DAY = 24 * 60


class PriceRefreshStatus(StrEnum):
    """What :func:`refresh_prices` did."""

    UPDATED = "updated"
    FAILED = "failed"
    NOT_NEEDED = "not_needed"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class PriceRefresh:
    """The outcome of :func:`refresh_prices`.

    Attributes:
        status: ``updated``; ``failed``, and the prices known before stay in
            use; ``not_needed`` for a free provider; or ``unsupported`` for one
            with no price source.
        prices_as_of: When the prices now in use were fetched.
        models: How many models they price.
        detail: Why the prices were not fetched, or not saved.
    """

    status: PriceRefreshStatus
    prices_as_of: datetime | None = None
    models: int = 0
    detail: str | None = None


@dataclass(frozen=True)
class FetchedPrices:
    """One provider's prices, and when they were fetched."""

    fetched_at: datetime
    rows: tuple[ListedPrice, ...]


#: The prices in use, by provider.
_BOOK: dict[str, FetchedPrices] = {}
#: Covers the book. Every chat takes it, so it is never held during I/O.
_LOCK = threading.Lock()
#: Covers the file: reading it, merging into it and writing it are one step.
#: Taken before ``_LOCK``, never after it.
_FILE_LOCK = threading.Lock()
#: The models already said to have no price.
_UNPRICED_SAID: set[tuple[str, str]] = set()


def refresh_prices(provider: str, *, path: Path | None = None) -> PriceRefresh:
    """Fetch what *provider* charges now, and use it for every later call.

    Blocks for as long as the request takes, so call it off a UI thread. The
    prices saved at *path* are in use while it runs, and stay in use if it
    fails. The request names the provider to OpenRouter and nothing else: no
    key, nothing about the user.

    Args:
        provider: The provider's name in bmlib, case-insensitively.
        path: Where the prices are kept between runs, one file for all
            providers. Without it they last for the process. Two processes
            must not share a file: the last to write wins.

    Returns:
        What happened. A network, server, format or file fault is reported here
        and as one WARNING, never raised.
    """
    name = _provider_name(provider)
    if name not in PRICE_SOURCES:
        if _is_free(name):
            return PriceRefresh(PriceRefreshStatus.NOT_NEEDED)
        return PriceRefresh(PriceRefreshStatus.UNSUPPORTED, detail=f"no price source for {name}")
    if path is not None:
        _load(path)
    try:
        prices = read_price_list(name, _fetch(price_url(name)))
    except (OSError, http.client.HTTPException, PriceListError) as exc:
        logger.warning("The prices of %s were not refreshed: %s", name, exc)
        return _outcome(PriceRefreshStatus.FAILED, name, str(exc))
    if prices.unread:
        logger.warning(
            "OpenRouter's price could not be read for %d models of %s: %s",
            len(prices.unread),
            name,
            ", ".join(prices.unread),
        )
    fetched = FetchedPrices(datetime.now(UTC).replace(microsecond=0), prices.rows)
    detail = None
    with _FILE_LOCK:
        with _LOCK:
            _BOOK[name] = fetched
        if path is not None:
            try:
                _save(path, name, fetched)
            except OSError as exc:
                detail = f"the prices were not saved: {exc}"
                logger.warning("The prices of %s are in use but not saved: %s", name, exc)
    return _outcome(PriceRefreshStatus.UPDATED, name, detail)


def fetched_price(provider: str, model: str) -> ModelPricing | None:
    """The fetched or saved price of *model*, or ``None`` if none is known."""
    name = _provider_name(provider)
    with _LOCK:
        fetched = _BOOK.get(name)
    row = find_row(name, model, fetched.rows) if fetched else None
    return row.pricing if row else None


def say_unpriced(provider: str, model: str) -> None:
    """Warn that the cost of *model* is not known, once per process."""
    key = (_provider_name(provider), model)
    with _LOCK:
        if key in _UNPRICED_SAID:
            return
        _UNPRICED_SAID.add(key)
    logger.warning("No price is known for %s:%s, so the cost of its calls is unknown", *key)


def reset_prices() -> None:
    """Forget every fetched price (for tests). Saved files are left alone."""
    with _LOCK:
        _BOOK.clear()
        _UNPRICED_SAID.clear()


def _provider_name(provider: str) -> str:
    return provider.strip().lower()


def _is_free(name: str) -> bool:
    # Imported here: the providers ask this module for their prices.
    from bmlib.llm.providers import get_provider

    try:
        return get_provider(name).is_free
    except Exception:  # an app's own provider may raise anything
        return False


def _outcome(status: PriceRefreshStatus, name: str, detail: str | None) -> PriceRefresh:
    with _LOCK:
        known = _BOOK.get(name)
    if known is None:
        return PriceRefresh(status, detail=detail)
    return PriceRefresh(status, known.fetched_at, len(known.rows), detail)


def _fetch(url: str) -> str:
    """The body at *url*.

    Raises:
        OSError: No answer, or an error status.
        http.client.HTTPException: The answer broke off.
        PriceListError: The body is too large, or is not UTF-8.
    """
    # Not the shared user_agent(), which carries a contact address.
    request = urllib.request.Request(url, headers={"User-Agent": f"bmlib/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            body: bytes = response.read(MAX_REPLY_BYTES + 1)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise
    if len(body) > MAX_REPLY_BYTES:
        raise PriceListError(f"the price list is larger than {MAX_REPLY_BYTES} bytes")
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise PriceListError("the price list is not UTF-8") from exc


def _load(path: Path) -> None:
    """Use the prices saved at *path*, where they are newer than those in use."""
    with _FILE_LOCK:
        try:
            saved = read_saved_prices(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            logger.warning("The saved prices at %s are not used: %s", path, exc)
            return
        with _LOCK:
            for name, prices in saved.items():
                known = _BOOK.get(name)
                if known is None or prices.fetched_at > known.fetched_at:
                    _BOOK[name] = prices


def _save(path: Path, name: str, prices: FetchedPrices) -> None:
    """Put one provider's prices into the file, keeping the others'."""
    try:
        saved = read_saved_prices(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # absent, or _load has said what is wrong with it
        saved = {}
    saved[name] = prices
    document = {
        "format": _FILE_FORMAT,
        "version": _FILE_VERSION,
        "providers": {key: _entry(value) for key, value in saved.items()},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write(path, json.dumps(document, ensure_ascii=False).encode("utf-8"))


def _entry(prices: FetchedPrices) -> dict[str, Any]:
    def stated(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        return {key: value for key, value in pairs if value is not None and value != ()}

    rows = [dataclasses.asdict(row, dict_factory=stated) for row in prices.rows]
    return {"fetched_at": prices.fetched_at.isoformat(), "rows": rows}


def read_saved_prices(text: str) -> dict[str, FetchedPrices]:
    """Read a file :func:`refresh_prices` wrote: the prices by provider.

    Raises:
        ValueError: It is not such a file, or any part of it cannot be read.
    """
    document = strict_json_loads(text)
    if not isinstance(document, dict) or document.get("format") != _FILE_FORMAT:
        raise ValueError("not a file of bmlib's saved prices")
    version = document.get("version")
    if not is_whole(version) or version != _FILE_VERSION:
        raise ValueError(f"version {version!r} of the saved prices is not known")
    providers = document.get("providers")
    if not isinstance(providers, dict):
        raise ValueError("the saved prices name no providers")
    return {name: _read_entry(entry) for name, entry in providers.items()}


def _read_entry(entry: Any) -> FetchedPrices:
    if not isinstance(entry, dict) or not isinstance(entry.get("rows"), list):
        raise ValueError("a provider's saved prices hold no rows")
    fetched_at = entry.get("fetched_at")
    if not isinstance(fetched_at, str):
        raise ValueError("a provider's saved prices hold no date")
    at = datetime.fromisoformat(fetched_at)
    if at.utcoffset() is None:
        raise ValueError(f"fetched_at {fetched_at!r} states no offset")
    try:
        at = at.astimezone(UTC)
    except OverflowError as exc:
        raise ValueError(f"fetched_at {fetched_at!r} is out of range") from exc
    return FetchedPrices(at, tuple(_read_row(row) for row in entry["rows"]))


def _read_row(row: Any) -> ListedPrice:
    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
        raise ValueError("a saved price names no model")
    if not is_whole(row.get("created")):
        raise ValueError(f"the saved price of {row['id']} has no creation time")
    costs, rest = _read_costs(row.get("pricing"), {"rules"})
    rules = rest.get("rules", [])
    if not isinstance(rules, list):
        raise ValueError("saved rules are not a list")
    pricing = ModelPricing(**costs, rules=tuple(_read_rule(rule) for rule in rules))
    return ListedPrice(row["id"], row["created"], pricing)


def _read_costs(raw: Any, others: set[str]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The four prices, and the members named in *others*. ``null`` is absent."""
    if not isinstance(raw, dict):
        raise ValueError("a saved price is not an object")
    stated = {key: value for key, value in raw.items() if value is not None}
    rest = {key: stated.pop(key) for key in others if key in stated}
    if not stated.keys() <= {"input_cost", "output_cost", "cached_input_cost", "cache_write_cost"}:
        raise ValueError("a saved price has a member that is not known")
    if not {"input_cost", "output_cost"} <= stated.keys():
        raise ValueError("a saved price lacks its input or output price")
    for value in stated.values():
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise ValueError("a saved price is not a number")
        if not (math.isfinite(value) and value >= 0):
            raise ValueError("a saved price is negative")
    return stated, rest


def _read_rule(raw: Any) -> PriceRule:
    costs, rest = _read_costs(raw, {"min_prompt_tokens", "utc_days", "utc_start", "utc_end"})
    days = rest.pop("utc_days", [])
    if not isinstance(days, list) or not all(is_whole(day) and day < 7 for day in days):
        raise ValueError("saved utc_days are not days of the week")
    if ("utc_start" in rest) != ("utc_end" in rest):
        raise ValueError("a saved window has no start or no end")
    if not all(is_whole(value) for value in rest.values()):
        raise ValueError("a saved condition is not a whole number")
    if max(rest.get("utc_start", 0), rest.get("utc_end", 0)) >= _MINUTES_PER_DAY:
        raise ValueError("a saved window is past the end of the day")
    return PriceRule(**costs, utc_days=tuple(days), **rest)
