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

"""Tests for ``scripts/sample_biorxiv_details_days.py`` (#759), offline.

What is pinned: a total that could not be read is never stored as a number,
and only ``"no posts found"`` with an empty collection is a 0; a run that lost
too many of one server's totals, or in which one server declared the same on
every day, leaves the corpus as it was; the corpus is published, never written
in place; each run counts again every day the corpus holds; the summary's
ages, changes and tally are what the snapshots compute to; the live client
asks for the page ``fetch_biorxiv`` asks for first, sends ``sync()``'s header,
and retries a throttled request; and the committed corpus is one the summary
can read.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from bmlib._user_agent import user_agent
from bmlib.publications.fetchers import biorxiv as fetcher

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "sample_biorxiv_details_days.py"
if str(_PATH.parent) not in sys.path:  # the sampler imports `_sampling` from scripts/
    sys.path.insert(0, str(_PATH.parent))
_spec = importlib.util.spec_from_file_location("bmlib_biorxiv_details_day_sampler", _PATH)
if _spec is None or _spec.loader is None:  # pragma: no cover - the script is in-tree
    raise ImportError(f"cannot load the sampler from {_PATH}")
sampler = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sampler)

CORPUS = Path(__file__).resolve().parent / "data" / "biorxiv_details_day_counts.json"
LIVE_GET = sampler.live_get  # before the fixture below replaces it
NO_POSTS = {"messages": [{"status": "no posts found"}], "collection": []}


@pytest.fixture(autouse=True)
def no_live_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No test reaches bioRxiv or the committed corpus, whatever it mutates."""

    def refuse(email: str | None, transport: Any = None) -> Any:
        raise AssertionError("a test reached the live client")

    monkeypatch.setattr(sampler, "live_get", refuse)
    out = tmp_path / "counts.json"
    monkeypatch.setattr(sampler, "DEFAULT_OUT", out)
    return out


def _page(total: Any) -> dict[str, Any]:
    return {"messages": [{"status": "ok", "total": total}], "collection": [{}]}


def _answer(payload: Any) -> Any:
    """A ``get`` answering every request with *payload*, or raising it."""

    def get(server: str, day: str) -> Any:
        if isinstance(payload, Exception):
            raise payload
        return payload

    return get


def _by_day(failing: str = "\0") -> Any:
    """A ``get`` declaring the day of the month (plus 100 on medRxiv); *failing* raises."""

    def get(server: str, day: str) -> Any:
        if server == failing:
            raise RuntimeError("down")
        return _page(str(int(day[-2:]) + (100 if server == "medrxiv" else 0)))

    return get


class TestATotalNotReadIsNotANumber:
    def test_a_total_is_read_as_the_fetcher_reads_it(self) -> None:
        assert sampler.count(_answer(_page("56")), "biorxiv", "2026-12-06") == 56

    def test_no_posts_found_is_zero(self) -> None:
        assert sampler.count(_answer(NO_POSTS), "biorxiv", "2026-12-07") == 0

    @pytest.mark.parametrize(
        "answer",
        [
            RuntimeError("down"),
            [],
            {},
            {"messages": "ok"},
            {"messages": []},
            {"messages": [{"status": "ok"}], "collection": []},
            {"messages": [{"status": "no posts found"}]},
            {"messages": [{"status": "no posts found"}], "collection": [{}]},
            _page(True),
            _page("many"),
        ],
    )
    def test_an_answer_with_no_usable_total_is_none(self, answer: Any) -> None:
        assert sampler.count(_answer(answer), "biorxiv", "2026-12-06") is None

    def test_a_snapshot_lists_it_and_stores_no_number(self) -> None:
        now = datetime(2026, 12, 7, 12, tzinfo=UTC)
        snapshot = sampler.take_snapshot(_by_day(failing="medrxiv"), ["2026-12-05"], now)

        assert snapshot == {
            "taken_at": "2026-12-07T12:00:00+00:00",
            "counts": {"biorxiv": {"2026-12-05": 5}, "medrxiv": {}},
            "unmeasured": ["medrxiv 2026-12-05"],
        }


class TestWhichDaysARunCounts:
    def test_the_days_the_corpus_holds_the_recent_ones_and_the_named_ones(self) -> None:
        corpus = {"snapshots": [{"counts": {"biorxiv": {"2024-01-15": 207}, "medrxiv": {}}}]}

        days = sampler.days_to_count(corpus, date(2026, 12, 7), 2, [date(2025, 6, 1)])

        assert days == ["2024-01-15", "2025-06-01", "2026-12-06", "2026-12-07"]


def _snapshot(taken_at: str, counts: dict[str, dict[str, int]]) -> dict[str, Any]:
    return {"taken_at": taken_at, "counts": counts, "unmeasured": []}


class TestTheSummary:
    def test_age_is_counted_from_the_end_of_the_day_in_utc(self) -> None:
        taken = datetime(2026, 12, 7, 12, tzinfo=UTC)
        assert sampler.age_in_days("2026-12-06", taken) == 0.5
        assert sampler.age_in_days("2026-12-07", taken) == -0.5
        assert sampler.age_in_days("2026-11-23", taken) == 13.5

    def test_age_reads_a_timestamp_in_another_zone_as_the_same_instant(self) -> None:
        taken = datetime.fromisoformat("2026-12-07T22:00:00+10:00")
        assert sampler.age_in_days("2026-12-06", taken) == 0.5

    def test_a_day_counted_twice_is_a_row_by_age_in_the_order_taken(self) -> None:
        corpus = {
            "snapshots": [
                _snapshot("2026-12-09T00:00:00+00:00", {"biorxiv": {"2026-12-06": 60}}),
                _snapshot(
                    "2026-12-07T12:00:00+00:00",
                    {"biorxiv": {"2026-12-06": 56, "2026-12-05": 77}},
                ),
            ]
        }

        assert sampler.summarise(corpus) == [
            {
                "server": "biorxiv",
                "day": "2026-12-06",
                "counts_by_age": [(0.5, 56), (2.0, 60)],
                "change": 4,
            }
        ]

    def test_it_prints_the_series_and_the_tally(self, capsys: pytest.CaptureFixture[str]) -> None:
        corpus = {
            "snapshots": [
                _snapshot("2026-12-07T12:00:00+00:00", {"medrxiv": {"2026-12-05": 92}}),
                _snapshot("2026-12-08T12:00:00+00:00", {"medrxiv": {"2026-12-05": 90}}),
            ]
        }

        sampler.print_summary(corpus)

        out = capsys.readouterr().out.splitlines()
        assert out == [
            "medrxiv  2026-12-05  age 1.5: 92  age 2.5: 90  (-2)",
            "medrxiv: 1 days counted more than once, 0 grew, 1 shrank",
        ]

    def test_one_snapshot_shows_no_change(self, capsys: pytest.CaptureFixture[str]) -> None:
        sampler.print_summary(
            {"snapshots": [_snapshot("2026-12-07T12:00:00+00:00", {"biorxiv": {"2026-12-05": 7}})]}
        )
        assert capsys.readouterr().out == "no day has been counted twice yet: run again later\n"


class TestARun:
    @staticmethod
    def _run(monkeypatch: pytest.MonkeyPatch, get: Any, out: Path, *argv: str) -> int:
        monkeypatch.setattr(sampler, "live_get", lambda email: get)
        return sampler.main(["--out", str(out), *argv])

    def test_it_appends_a_snapshot_and_keeps_the_earlier_ones(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        out = tmp_path / "counts.json"
        earlier = _snapshot("2026-01-01T00:00:00+00:00", {"biorxiv": {"2024-01-15": 15}})
        out.write_text(json.dumps({"how_to_rederive": "x", "snapshots": [earlier]}))

        assert self._run(monkeypatch, _by_day(), out, "--recent", "2") == 0

        corpus = json.loads(out.read_text())
        assert corpus["snapshots"][0] == earlier
        latest = corpus["snapshots"][1]
        assert "2024-01-15" in latest["counts"]["biorxiv"]  # counted again
        assert len(latest["counts"]["medrxiv"]) == 3
        assert latest["unmeasured"] == []

    def test_a_run_that_lost_too_many_of_one_servers_totals_leaves_the_corpus_alone(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "counts.json"

        assert self._run(monkeypatch, _by_day(failing="medrxiv"), out, "--recent", "3") == 1

        assert not out.exists()
        held = json.loads(out.with_suffix(".unreportable.json").read_text())
        assert held["counts"]["medrxiv"] == {}
        assert "ERROR: 3 of 3 totals of medrxiv could not be read" in capsys.readouterr().err

    def test_a_server_that_declares_alike_on_every_day_is_refused(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "counts.json"

        assert self._run(monkeypatch, _answer(_page(9)), out, "--recent", "2") == 1

        assert not out.exists()
        err = capsys.readouterr().err
        assert "ERROR: biorxiv declared 9 on every day, so it did not keep to the day" in err
        assert "ERROR: medrxiv declared 9 on every day" in err

    def test_a_few_lost_totals_are_listed_in_the_corpus(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        out = tmp_path / "counts.json"
        good = _by_day()

        def get(server: str, day: str) -> Any:
            if (server, day) == ("biorxiv", "2026-01-01"):
                raise RuntimeError("down")
            return good(server, day)

        days = [f"--day=2026-01-{n:02d}" for n in range(1, 11)]
        assert self._run(monkeypatch, get, out, "--recent", "0", *days) == 0

        [snapshot] = json.loads(out.read_text())["snapshots"]
        assert snapshot["unmeasured"] == ["biorxiv 2026-01-01"]
        assert "2026-01-01" not in snapshot["counts"]["biorxiv"]

    def test_the_corpus_is_published_never_written_in_place(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        out = tmp_path / "counts.json"
        seen: list[bool] = []
        replace = os.replace

        def spy(src: Any, dst: Any) -> None:
            seen.append(Path(dst).exists())
            replace(src, dst)

        monkeypatch.setattr(os, "replace", spy)

        assert self._run(monkeypatch, _by_day(), out, "--recent", "2") == 0
        assert seen == [False]

    def test_the_summary_makes_no_request(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        out = tmp_path / "counts.json"
        out.write_text(json.dumps({"how_to_rederive": "x", "snapshots": []}))

        assert sampler.main(["--out", str(out), "--summary"]) == 0  # the fixture refuses live

    def test_a_summary_of_no_corpus_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            sampler.main(["--out", str(tmp_path / "none.json"), "--summary"])

    def test_a_run_with_no_day_is_refused(self, tmp_path: Path) -> None:
        with pytest.raises(SystemExit):
            sampler.main(["--out", str(tmp_path / "counts.json"), "--recent", "0"])


class TestTheLiveClient:
    @pytest.fixture(autouse=True)
    def no_waiting(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sampler, "_make_pacer", lambda interval: lambda url: None)
        monkeypatch.setattr(sampler, "_sleep_for", lambda seconds: None)

    @staticmethod
    def _client(answers: list[int]) -> tuple[Any, list[httpx.Request]]:
        sent: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return httpx.Response(answers.pop(0), json=_page("56"))

        return httpx.MockTransport(answer), sent

    def test_it_asks_for_the_page_fetch_biorxiv_asks_for_first(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fetched: list[str] = []

        class _Response:
            def raise_for_status(self) -> None:
                pass

            def json(self) -> Any:
                return NO_POSTS

        class _Client:
            def get(self, url: str) -> _Response:
                fetched.append(url)
                return _Response()

        fetcher.fetch_biorxiv(
            _Client(),
            date(2026, 12, 6),
            on_record=lambda record: None,
            server="medrxiv",
            endpoint="details",
        )
        transport, sent = self._client([200])

        assert sampler.count(LIVE_GET(None, transport), "medrxiv", "2026-12-06") == 56

        [request] = sent
        assert [str(request.url)] == fetched

    def test_it_sends_syncs_header(self) -> None:
        transport, sent = self._client([200])

        sampler.count(LIVE_GET("me@example.org", transport), "biorxiv", "2026-12-06")

        [request] = sent
        assert request.headers["User-Agent"] == user_agent("me@example.org", httpx.__version__)

    def test_with_no_address_it_sends_syncs_unknown(self) -> None:
        transport, sent = self._client([200])

        sampler.count(LIVE_GET(None, transport), "biorxiv", "2026-12-06")

        [request] = sent
        assert request.headers["User-Agent"] == user_agent("unknown", httpx.__version__)

    @pytest.mark.parametrize("status", [429, 503])
    def test_a_throttled_request_is_asked_again(self, status: int) -> None:
        transport, sent = self._client([status, 200])

        assert sampler.count(LIVE_GET(None, transport), "biorxiv", "2026-12-06") == 56
        assert len(sent) == 2

    def test_a_request_throttled_every_time_is_not_counted(self) -> None:
        transport, sent = self._client([429] * sampler.MAX_PROBE_ATTEMPTS)

        assert sampler.count(LIVE_GET(None, transport), "biorxiv", "2026-12-06") is None
        assert len(sent) == sampler.MAX_PROBE_ATTEMPTS


class TestTheCommittedCorpus:
    def test_it_is_one_the_summary_reads(self) -> None:
        corpus = sampler.load_corpus(CORPUS)
        assert corpus["how_to_rederive"] == sampler.HOW_TO_REDERIVE
        assert corpus["snapshots"]
        for snapshot in corpus["snapshots"]:
            assert datetime.fromisoformat(snapshot["taken_at"]).tzinfo is not None
            assert set(snapshot["counts"]) == set(sampler.SERVERS)
            for per_day in snapshot["counts"].values():
                for day, found in per_day.items():
                    date.fromisoformat(day)
                    assert type(found) is int and found >= 0
        sampler.summarise(corpus)
