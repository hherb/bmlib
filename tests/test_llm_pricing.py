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

"""Tests for the prices an app fetches, keeps and saves (#996)."""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from bmlib import __version__
from bmlib.llm import (
    LLMClient,
    LLMMessage,
    LLMResponse,
    PriceRefreshStatus,
    get_token_tracker,
    price_book,
    providers,
    refresh_prices,
    reset_prices,
    reset_token_tracker,
)
from bmlib.llm.client import call_cost
from bmlib.llm.openrouter_prices import PRICE_SOURCES
from bmlib.llm.price_book import fetched_price, read_saved_prices
from bmlib.llm.pricing import ModelPricing
from bmlib.llm.providers import get_provider
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider

NAMES = {"deepseek": "deepseek/deepseek-v9", "openai": "openai/gpt-x"}


@pytest.fixture(autouse=True)
def _empty_book() -> Iterator[None]:
    reset_prices()
    yield
    reset_prices()


def reply(provider: str = "deepseek", prompt: str = "0.000002") -> str:
    row = {
        "id": NAMES[provider],
        "created": 5,
        "pricing": {"prompt": prompt, "completion": "0.000008"},
    }
    return json.dumps({"data": [row], "total_count": 1, "links": {"next": None}})


def answer(monkeypatch: pytest.MonkeyPatch, fetch: Callable[[str], str]) -> None:
    monkeypatch.setattr(price_book, "_fetch", fetch)


def answer_each(url: str) -> str:
    return reply(url.partition("providers=")[2])


def fail(exc: Exception) -> Callable[[str], str]:
    def fetch(url: str) -> str:
        raise exc

    return fetch


def input_cost(provider: str, model: str) -> float | None:
    price = fetched_price(provider, model)
    return None if price is None else price.input_cost


def warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]


def write_old_prices(path: Path) -> None:
    """Prices of 400 days ago, as a refresh then saved them."""
    row = {"id": NAMES["deepseek"], "created": 1, "pricing": {"input_cost": 7, "output_cost": 9}}
    entry = {"fetched_at": "2025-11-27T09:00:00+00:00", "rows": [row]}
    saved = {"format": "bmlib.llm_prices", "version": 1, "providers": {"deepseek": entry}}
    path.write_text(json.dumps(saved), encoding="utf-8")


class TestARefresh:
    def test_the_prices_are_in_use_and_saved(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        answer(monkeypatch, answer_each)
        path = tmp_path / "new" / "llm_prices.json"
        before = datetime.now(UTC).replace(microsecond=0)
        result = refresh_prices("deepseek", path=path)
        assert (result.status, result.models, result.detail) == ("updated", 1, None)
        assert result.prices_as_of is not None
        assert before <= result.prices_as_of <= datetime.now(UTC)
        assert input_cost("deepseek", "deepseek-v9") == pytest.approx(2)
        assert fetched_price("deepseek", "deepseek-v8") is None
        assert fetched_price("openai", "gpt-x") is None
        saved = read_saved_prices(path.read_text(encoding="utf-8"))["deepseek"]
        assert saved.fetched_at == result.prices_as_of
        assert [row.id for row in saved.rows] == ["deepseek/deepseek-v9"]
        assert warnings(caplog) == []

    def test_every_price_member_survives_the_file(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        pricing = {
            "prompt": "0.000002",
            "completion": "0.000008",
            "input_cache_read": "0.0000002",
            "input_cache_write": "0.0000025",
            "overrides": [
                {"utc_days": ["monday"], "utc_start": 0, "utc_end": 430, "prompt": "0.000004"},
                {"min_prompt_tokens": 99, "prompt": "0", "completion": "0.000016"},
            ],
        }
        row = {"id": NAMES["deepseek"], "created": 5, "pricing": pricing}
        text = json.dumps({"data": [row], "total_count": 1, "links": {"next": None}})
        answer(monkeypatch, lambda url: text)
        path = tmp_path / "p.json"
        refresh_prices("deepseek", path=path)
        fetched = fetched_price("deepseek", "deepseek-v9")
        assert fetched is not None and len(fetched.rules) == 2
        reset_prices()
        answer(monkeypatch, fail(OSError("down")))
        refresh_prices("deepseek", path=path)
        assert fetched_price("deepseek", "deepseek-v9") == fetched

    def test_the_file_is_published_never_written_in_place(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        answer(monkeypatch, answer_each)
        path = tmp_path / "p.json"
        absent: list[bool] = []
        replace = os.replace

        def spy(src: Any, dst: Any) -> None:
            absent.append(not path.exists())
            replace(src, dst)

        monkeypatch.setattr(os, "replace", spy)
        refresh_prices("deepseek", path=path)
        assert absent == [True]
        assert path.exists()

    def test_the_provider_is_folded_to_lowercase(self, monkeypatch: pytest.MonkeyPatch) -> None:
        answer(monkeypatch, answer_each)
        assert refresh_prices("DeepSeek").status is PriceRefreshStatus.UPDATED
        assert input_cost("DeepSeek", "deepseek-v9") == pytest.approx(2)

    def test_another_providers_saved_prices_are_kept(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        answer(monkeypatch, answer_each)
        path = tmp_path / "p.json"
        refresh_prices("openai", path=path)
        reset_prices()  # the next start of the app
        refresh_prices("deepseek", path=path)
        assert read_saved_prices(path.read_text()).keys() == {"openai", "deepseek"}
        assert input_cost("openai", "gpt-x") == pytest.approx(2)

    def test_two_providers_at_once_are_both_kept(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        both_asked = threading.Barrier(2, timeout=10)

        def fetch(url: str) -> str:
            both_asked.wait()
            return answer_each(url)

        answer(monkeypatch, fetch)
        path = tmp_path / "p.json"
        threads = [
            threading.Thread(target=refresh_prices, args=(name,), kwargs={"path": path})
            for name in NAMES
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert read_saved_prices(path.read_text()).keys() == NAMES.keys()

    def test_without_a_path_no_file_is_touched(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        monkeypatch.chdir(tmp_path)
        answer(monkeypatch, answer_each)
        assert refresh_prices("deepseek").status == "updated"
        assert list(tmp_path.iterdir()) == []

    def test_a_model_left_out_is_named_once(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        listed = json.loads(reply())
        listed["data"].append({"id": "deepseek/odd-1", "created": 1, "pricing": {}})
        listed["total_count"] = 2
        answer(monkeypatch, lambda url: json.dumps(listed))
        assert refresh_prices("deepseek").models == 1
        assert len(warnings(caplog)) == 1
        assert "deepseek/odd-1" in warnings(caplog)[0]


class TestNoRequestIsMade:
    @pytest.mark.parametrize(
        ("provider", "status"),
        [("ollama", "not_needed"), ("omlx", "not_needed"), ("acme", "unsupported")],
    )
    def test_for(
        self, provider: str, status: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        answer(monkeypatch, fail(AssertionError("a request was made")))
        result = refresh_prices(provider, path=tmp_path / "p.json")
        assert (result.status, result.models, result.prices_as_of) == (status, 0, None)
        assert list(tmp_path.iterdir()) == []


class TestAFailure:
    @pytest.mark.parametrize(
        ("fetch", "reason"),
        [
            (fail(TimeoutError("timed out")), "timed out"),
            (fail(OSError("no route")), "no route"),
            (lambda url: "<html>", "not JSON"),
        ],
        ids=["timeout", "network", "format"],
    )
    def test_leaves_the_saved_prices_in_use(
        self,
        fetch: Callable[[str], str],
        reason: str,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = tmp_path / "p.json"
        write_old_prices(path)
        before = path.read_bytes()
        answer(monkeypatch, fetch)
        result = refresh_prices("deepseek", path=path)
        assert (result.status, result.models) == ("failed", 1)
        assert result.prices_as_of == datetime(2025, 11, 27, 9, tzinfo=UTC)
        assert reason in (result.detail or "")
        assert input_cost("deepseek", "deepseek-v9") == 7
        assert path.read_bytes() == before
        assert len(warnings(caplog)) == 1

    def test_with_nothing_saved_there_is_no_price(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        answer(monkeypatch, fail(OSError("no route")))
        result = refresh_prices("deepseek", path=tmp_path / "p.json")
        assert (result.status, result.models, result.prices_as_of) == ("failed", 0, None)
        assert len(warnings(caplog)) == 1  # a missing file is no fault

    def test_an_older_file_does_not_replace_newer_prices(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        answer(monkeypatch, answer_each)
        refresh_prices("deepseek")
        path = tmp_path / "p.json"
        write_old_prices(path)
        answer(monkeypatch, fail(OSError("no route")))
        refresh_prices("deepseek", path=path)
        assert input_cost("deepseek", "deepseek-v9") == pytest.approx(2)

    def test_prices_that_cannot_be_saved_are_in_use(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        answer(monkeypatch, answer_each)
        (tmp_path / "file").write_text("")
        result = refresh_prices("deepseek", path=tmp_path / "file" / "p.json")
        assert result.status == "updated"
        assert "not saved" in (result.detail or "")
        assert input_cost("deepseek", "deepseek-v9") == pytest.approx(2)
        assert any("not saved" in line for line in warnings(caplog))

    @pytest.mark.parametrize(
        "damaged",
        [
            b"\xff{",
            # A date whose time in UTC is before the year 1.
            b'{"format": "bmlib.llm_prices", "version": 1, "providers":'
            b' {"deepseek": {"fetched_at": "0001-01-01T00:00:00+05:00", "rows": []}}}',
        ],
    )
    def test_a_damaged_file_is_replaced_with_one_warning(
        self,
        damaged: bytes,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        path = tmp_path / "p.json"
        path.write_bytes(damaged)
        answer(monkeypatch, answer_each)
        assert refresh_prices("deepseek", path=path).status == "updated"
        assert read_saved_prices(path.read_text()).keys() == {"deepseek"}
        assert len(warnings(caplog)) == 1


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs a named pipe")
@pytest.mark.parametrize("stalled", ["reading", "saving"])
def test_a_chat_does_not_wait_for_a_stalled_disk(
    stalled: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A pipe stands for the file: reading it lasts until its writer closes it."""
    path = tmp_path / "prices.json"

    def fetch(url: str) -> str:
        if stalled == "reading":
            raise OSError("no route")
        os.mkfifo(path)
        return answer_each(url)

    answer(monkeypatch, fetch)
    if stalled == "reading":
        os.mkfifo(path)
    refresh = threading.Thread(target=refresh_prices, args=("deepseek",), kwargs={"path": path})
    chat = threading.Thread(target=fetched_price, args=("openai", "gpt-x"), daemon=True)
    refresh.start()
    while not path.exists():
        time.sleep(0.001)
    with path.open("wb"):  # opens once the refresh reads
        chat.start()
        chat.join(timeout=5)
        waited = chat.is_alive()
    refresh.join(timeout=5)
    assert not waited
    assert not refresh.is_alive()


def test_the_saved_prices_are_in_use_while_the_request_runs(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "p.json"
    write_old_prices(path)
    seen: list[float | None] = []

    def fetch(url: str) -> str:
        chat = threading.Thread(target=lambda: seen.append(input_cost("deepseek", "deepseek-v9")))
        chat.start()
        chat.join(timeout=10)
        return answer_each(url)

    answer(monkeypatch, fetch)
    refresh_prices("deepseek", path=path)
    assert seen == [7]


class _Server(HTTPServer):
    status = 200
    body = b""
    stall = False
    asked: list[tuple[str, dict[str, str]]]


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        self.server.asked.append((self.path, dict(self.headers)))
        if self.server.stall:
            released.wait(timeout=10)
        self.send_response(self.server.status)
        self.end_headers()
        self.wfile.write(self.server.body)

    def log_message(self, format: str, *args: Any) -> None:
        pass


released = threading.Event()


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Server]:
    """OpenRouter, on this machine."""
    released.clear()
    server = _Server(("127.0.0.1", 0), _Handler)
    server.asked = []
    server.body = reply().encode()
    monkeypatch.setattr(
        price_book, "price_url", lambda name: f"http://127.0.0.1:{server.server_port}/?p={name}"
    )
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    yield server
    released.set()
    server.shutdown()
    thread.join()
    server.server_close()


class TestTheRequest:
    def test_says_only_that_bmlib_asks(
        self, server: _Server, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-secret")
        assert refresh_prices("deepseek").status == "updated"
        [(path, headers)] = server.asked
        assert path == "/?p=deepseek"
        assert headers.pop("User-Agent") == f"bmlib/{__version__}"
        assert headers.keys() <= {"Host", "Connection", "Accept-Encoding"}

    def test_a_server_error(self, server: _Server) -> None:
        server.status = 500
        result = refresh_prices("deepseek")
        assert (result.status, "500" in (result.detail or "")) == ("failed", True)

    def test_a_stalled_server(self, server: _Server, monkeypatch: pytest.MonkeyPatch) -> None:
        server.stall = True
        monkeypatch.setattr(price_book, "FETCH_TIMEOUT_SECONDS", 0.05)
        assert refresh_prices("deepseek").status == "failed"

    def test_a_body_over_the_limit(self, server: _Server, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(price_book, "MAX_REPLY_BYTES", len(server.body))
        assert refresh_prices("deepseek").status == "updated"
        monkeypatch.setattr(price_book, "MAX_REPLY_BYTES", len(server.body) - 1)
        result = refresh_prices("deepseek")
        assert (result.status, "larger than" in (result.detail or "")) == ("failed", True)

    def test_a_body_that_is_not_utf8(self, server: _Server) -> None:
        server.body = b"\xff"
        assert refresh_prices("deepseek").status == "failed"


MILLION = LLMResponse(content="", input_tokens=1_000_000, output_tokens=1_000_000)
PEAK = datetime(2027, 1, 4, 2, tzinfo=UTC)
WEEKEND = datetime(2027, 1, 2, 2, tzinfo=UTC)


class TestTheBuiltInPrices:
    @pytest.mark.parametrize("name", PRICE_SOURCES)
    def test_every_default_model_has_one(self, name: str) -> None:
        provider = get_provider(name, api_key="k")
        price = provider.get_model_pricing(provider.default_model)
        assert price is not None and 0 < price.input_cost < price.output_cost

    @pytest.mark.parametrize("name", sorted(set(PRICE_SOURCES) - {"anthropic"}))
    def test_the_offline_list_has_the_same(self, name: str) -> None:
        provider = get_provider(name, api_key="k")
        assert isinstance(provider, OpenAICompatibleProvider)
        assert provider.default_model in [model.model_id for model in provider.FALLBACK_MODELS]
        for model in provider.FALLBACK_MODELS:
            assert model.pricing == provider.MODEL_PRICING[model.model_id]

    @pytest.mark.parametrize("model", ["deepseek-flash", "deepseek-chat", "deepseek-v4-flash"])
    def test_deepseek_charges_twice_as_much_at_peak(self, model: str) -> None:
        provider = get_provider("deepseek", api_key="k")
        assert call_cost(provider, model, MILLION, PEAK) == pytest.approx(1.5)
        assert call_cost(provider, model, MILLION, WEEKEND) == pytest.approx(0.75)

    def test_a_fetched_price_comes_first(self, monkeypatch: pytest.MonkeyPatch) -> None:
        provider = get_provider("deepseek", api_key="k")
        listed = reply().replace("deepseek-v9", "deepseek-v9-flash-0101")
        answer(monkeypatch, lambda url: listed)
        refresh_prices("deepseek")
        assert call_cost(provider, "deepseek-flash", MILLION, PEAK) == pytest.approx(10)
        # A model the list does not hold keeps its built-in price.
        assert call_cost(provider, "deepseek-v4-pro", MILLION, PEAK) == pytest.approx(5.28)


class _AppProvider(OpenAICompatibleProvider):
    """A provider an app registered, at an address the app chose."""

    PROVIDER_NAME = "acme"
    DISPLAY_NAME = "Acme"
    DEFAULT_BASE_URL = "https://acme.example/v1"
    MODEL_PRICING = {"m": ModelPricing(1.0, 2.0)}


class _AppCostProvider(_AppProvider):
    def calculate_cost(self, model: str, input_tokens: int, output_tokens: int) -> float:
        return 42.0


class _BareProvider(_AppProvider):
    def __init__(self) -> None:
        """An app's own, which leaves the base class's set-up out."""


class _BrokenProvider(_AppProvider):
    def __init__(self, **kwargs: Any) -> None:
        raise RuntimeError("no key")


class TestAnAppsOwnProvider:
    def test_one_without_an_address_is_costed(self) -> None:
        response = LLMResponse(content="", input_tokens=1_000_000)
        assert call_cost(_BareProvider(), "m", response, datetime.now(UTC)) is not None

    def test_a_refresh_survives_one_that_cannot_be_built(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setitem(providers._REGISTRY, "broken", _BrokenProvider)
        assert refresh_prices("broken").status == "unsupported"

    def test_its_table_is_used_at_any_address(self) -> None:
        provider = _AppProvider(api_key="k", base_url="https://eu.acme.example/v1")
        assert call_cost(provider, "m", MILLION, PEAK) == pytest.approx(3)
        assert call_cost(provider, "n", MILLION, PEAK) is None

    def test_its_own_calculate_cost_is_asked(self) -> None:
        cancelled = LLMResponse(content="", stop_reason="cancelled")
        assert call_cost(_AppCostProvider(api_key="k"), "n", cancelled, PEAK) == 42.0


class TestCalculateCost:
    def test_tokens_at_the_price_now(self) -> None:
        provider = get_provider("mistral", api_key="k", base_url="https://elsewhere.example")
        assert provider.calculate_cost("mistral-large-latest", 1_000_000, 0) == pytest.approx(0.7)

    def test_no_price_is_no_cost(self) -> None:
        assert get_provider("mistral", api_key="k").calculate_cost("nobody", 1, 1) is None

    def test_a_free_provider(self) -> None:
        assert get_provider("omlx").calculate_cost("anything", 1, 1) == 0.0


class TestAnUnknownPriceIsSaidOnce:
    def test_per_model(self, caplog: pytest.LogCaptureFixture) -> None:
        provider = get_provider("anthropic", api_key="k")
        for model in ("claude-future-99", "claude-future-99", "claude-future-98"):
            # Each chat may use a new provider instance.
            call_cost(get_provider("anthropic", api_key="k"), model, MILLION, PEAK)
        assert [line.count("claude-future-99") for line in warnings(caplog)] == [1, 0]
        call_cost(provider, provider.default_model, MILLION, PEAK)
        assert len(warnings(caplog)) == 2

    def test_not_where_the_price_is_not_the_reason(self, caplog: pytest.LogCaptureFixture) -> None:
        away = get_provider("openai", api_key="k", base_url="https://proxy.example/v1")
        assert call_cost(away, "gpt-4o", MILLION, PEAK) is None
        here = get_provider("openai", api_key="k")
        assert call_cost(here, "gpt-4o", LLMResponse(content=""), PEAK) is None
        assert warnings(caplog) == []


def test_a_chat_is_recorded_with_its_cost_and_time(monkeypatch: pytest.MonkeyPatch) -> None:
    def chat(self: Any, messages: Any, **kwargs: Any) -> LLMResponse:
        return LLMResponse(
            content="hi", input_tokens=1_000_000, output_tokens=0, cached_input_tokens=1_000_000
        )

    provider = get_provider("mistral", api_key="k")
    monkeypatch.setattr(type(provider), "chat", chat)
    reset_token_tracker()
    client = LLMClient(default_provider="mistral")
    before = datetime.now(UTC)
    client.chat([LLMMessage(role="user", content="x")], model="mistral:mistral-large-latest")
    client.chat([LLMMessage(role="user", content="x")], model="mistral:nobody")
    priced, unpriced = get_token_tracker().get_recent_records(2)
    reset_token_tracker()
    assert priced.cost_usd == pytest.approx(0.07)  # all of it from the cache
    assert before <= priced.timestamp <= datetime.now(UTC)
    assert unpriced.cost_usd is None


def test_a_listed_model_without_a_price_has_none(monkeypatch: pytest.MonkeyPatch) -> None:
    class Client:
        class models:  # noqa: N801 - the SDK's name
            @staticmethod
            def list() -> list[Any]:
                return [type("M", (), {"id": "claude-future-99"})()]

    provider = get_provider("anthropic", api_key="k")
    monkeypatch.setattr(provider, "_get_client", lambda: Client())
    assert [model.pricing for model in provider.list_models()] == [None]
