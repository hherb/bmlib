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

"""Tests for ``scripts/sample_europepmc_days.py`` (#792), offline.

What is pinned: a count that could not be taken is never stored as a number;
a run that lost too many of one search's counts, or in which one search counted
the same on every day, leaves the corpus as it was; the corpus is published,
never written in place; each run counts again every day the corpus holds; the
summary's ages, changes and tally are what the snapshots compute to; the live
client sends ``sync()``'s header and the address, and retries a throttled
request; the open-access search is the one ``fetch_europepmc`` sends; and the
committed corpus is one the summary can read.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from bmlib._user_agent import user_agent
from bmlib.publications.fetchers import europepmc as fetcher

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "sample_europepmc_days.py"
if str(_PATH.parent) not in sys.path:  # the sampler imports `_sampling` from scripts/
    sys.path.insert(0, str(_PATH.parent))
_spec = importlib.util.spec_from_file_location("bmlib_europepmc_day_sampler", _PATH)
if _spec is None or _spec.loader is None:  # pragma: no cover - the script is in-tree
    raise ImportError(f"cannot load the sampler from {_PATH}")
sampler = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sampler)

CORPUS = Path(__file__).resolve().parent / "data" / "europepmc_day_counts.json"
INDEX_DAY, FULL_TEXT_DAY, OPEN_ACCESS, FETCHED_DAY = sampler.DEFAULT_SEARCHES
LIVE_GET = sampler.live_get  # before the fixture below replaces it
MAX_PROBE_ATTEMPTS = sys.modules["_sampling"].MAX_PROBE_ATTEMPTS


@pytest.fixture(autouse=True)
def no_live_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No test reaches Europe PMC or the committed corpus, whatever it mutates."""

    def refuse(email: str | None, transport: Any = None) -> Any:
        raise AssertionError("a test reached the live client")

    monkeypatch.setattr(sampler, "live_get", refuse)
    out = tmp_path / "counts.json"
    monkeypatch.setattr(sampler, "DEFAULT_OUT", out)
    return out


def _answering(counts: dict[str, Any]) -> Any:
    """A ``get`` answering each query with its entry: a count, a payload, or an exception."""

    def get(params: dict[str, Any]) -> Any:
        assert params == {
            "query": params["query"],
            "resultType": "idlist",
            "format": "json",
            "pageSize": 1,
        }
        answer = counts[params["query"]]
        if isinstance(answer, Exception):
            raise answer
        return {"hitCount": answer} if isinstance(answer, int) else answer

    return get


def _every_day(found: int) -> Any:
    """A ``get`` answering every query with *found*."""
    return lambda params: {"hitCount": found}


def _by_day(failing: str = "\0", zero: str = "\0") -> Any:
    """A ``get`` answering with the day of the month, so no search counts alike every day.

    A query starting with *failing* raises; one starting with *zero* counts 0.
    """

    def get(params: dict[str, Any]) -> Any:
        query = params["query"]
        if query.startswith(failing):
            raise RuntimeError("down")
        if query.startswith(zero):
            return {"hitCount": 0}
        match = re.search(r"\d{4}-\d\d-(\d\d)", query)
        assert match is not None
        return {"hitCount": int(match.group(1))}

    return get


class TestACountNotTakenIsNotANumber:
    def test_a_count_is_the_hit_count(self) -> None:
        assert sampler.count(_answering({"q": 7}), "q") == 7

    def test_an_empty_day_is_zero(self) -> None:
        assert sampler.count(_answering({"q": 0}), "q") == 0

    @pytest.mark.parametrize(
        "answer",
        [
            RuntimeError("503"),
            {"hitCount": True},
            {"hitCount": None},
            {"hitCount": -1},
            {"hitCount": "7"},
            {},
            [7],
        ],
    )
    def test_an_answer_with_no_count_is_a_reason(self, answer: Any) -> None:
        assert isinstance(sampler.count(_answering({"q": answer}), "q"), str)

    @pytest.mark.parametrize(
        ("answer", "why"),
        [
            (RuntimeError("down"), "RuntimeError: down"),
            ({"hitCount": "7"}, "the answer carries no hitCount"),
            ([7], "the answer carries no hitCount"),
        ],
    )
    def test_the_reason_says_why(self, answer: Any, why: str) -> None:
        assert sampler.count(_answering({"q": answer}), "q") == why

    def test_a_snapshot_lists_it_and_stores_no_number(self) -> None:
        get = _answering(
            {
                "FIRST_IDATE:[2026-12-01 TO 2026-12-01]": 5,
                "FIRST_IDATE:[2026-12-02 TO 2026-12-02]": RuntimeError("timeout"),
            }
        )
        now = datetime(2026, 12, 6, 1, 2, 3, tzinfo=UTC)
        snapshot = sampler.take_snapshot(get, ["2026-12-01", "2026-12-02"], [INDEX_DAY], now)
        assert snapshot == {
            "taken_at": "2026-12-06T01:02:03+00:00",
            "counts": {INDEX_DAY: {"2026-12-01": 5}},
            "unmeasured": {f"{INDEX_DAY} 2026-12-02": "RuntimeError: timeout"},
        }


class TestALostCountIsTakenAgain:
    def test_the_next_run_counts_its_day(
        self, monkeypatch: pytest.MonkeyPatch, no_live_run: Path
    ) -> None:
        earlier = {
            "taken_at": "2026-01-10T00:00:00+00:00",
            "counts": {INDEX_DAY: {}},
            "unmeasured": {f"{INDEX_DAY} 2026-01-01": "ConnectError: x"},
        }
        no_live_run.write_text(json.dumps({"how_to_rederive": "x", "snapshots": [earlier]}))
        monkeypatch.setattr(sampler, "live_get", lambda email: _by_day())

        assert sampler.main(["--recent", "0"]) == 0

        [_, added] = json.loads(no_live_run.read_text(encoding="utf-8"))["snapshots"]
        assert added["counts"][INDEX_DAY] == {"2026-01-01": 1}


class TestTheSummary:
    CORPUS = {
        "snapshots": [
            {
                "taken_at": "2026-12-06T01:00:00+00:00",
                "counts": {
                    INDEX_DAY: {
                        "2026-12-01": 100,
                        "2026-12-02": 50,
                        "2026-12-03": 20,
                        "2026-12-05": 9,
                    }
                },
            },
            {
                # 23:30 in New York on the 9th is the 10th in UTC.
                "taken_at": "2026-12-09T23:30:00-05:00",
                "counts": {
                    INDEX_DAY: {"2026-12-01": 96, "2026-12-02": 50, "2026-12-03": 25},
                    OPEN_ACCESS: {"2026-12-01": 40},
                },
            },
        ]
    }

    def test_a_day_counted_twice_is_a_row_by_age(self) -> None:
        assert sampler.summarise(self.CORPUS) == [
            {
                "search": INDEX_DAY,
                "day": "2026-12-01",
                "counts_by_age": [(5, 100), (9, 96)],
                "change": -4,
            },
            {
                "search": INDEX_DAY,
                "day": "2026-12-02",
                "counts_by_age": [(4, 50), (8, 50)],
                "change": 0,
            },
            {
                "search": INDEX_DAY,
                "day": "2026-12-03",
                "counts_by_age": [(3, 20), (7, 25)],
                "change": 5,
            },
        ]

    def test_two_counts_of_one_age_keep_the_order_they_were_taken_in(self) -> None:
        # Stored newest first, and the day shrank: sorted by count it would read as growth.
        corpus = {
            "snapshots": [
                {"taken_at": "2026-12-06T03:00:00+00:00", "counts": {INDEX_DAY: {"2026-12-01": 6}}},
                {"taken_at": "2026-12-06T01:00:00+00:00", "counts": {INDEX_DAY: {"2026-12-01": 7}}},
            ]
        }
        [row] = sampler.summarise(corpus)
        assert row["counts_by_age"] == [(5, 7), (5, 6)]
        assert row["change"] == -1

    def test_it_prints_the_series_and_the_tally(self, capsys: pytest.CaptureFixture[str]) -> None:
        sampler.print_summary(self.CORPUS)
        assert capsys.readouterr().out.splitlines() == [
            f"{INDEX_DAY}  2026-12-01  age 5: 100  age 9: 96  (-4)",
            f"{INDEX_DAY}  2026-12-02  age 4: 50  age 8: 50  (+0)",
            f"{INDEX_DAY}  2026-12-03  age 3: 20  age 7: 25  (+5)",
            f"{INDEX_DAY}: 3 days counted more than once, 1 grew, 1 shrank",
            f"{INDEX_DAY}: 1 days counted once settled and again since, 0 grew (+0)",
        ]

    @staticmethod
    def _one_day(*counts: tuple[str, int]) -> dict[str, Any]:
        return {
            "snapshots": [
                {"taken_at": taken, "counts": {INDEX_DAY: {"2026-12-01": found}}}
                for taken, found in counts
            ]
        }

    # 2026-12-01 is over at 2026-12-02 12:00 UTC, and settled three days later.
    def test_a_count_a_second_before_the_day_settled_is_not_a_settled_count(self) -> None:
        corpus = self._one_day(("2026-12-05T11:59:59+00:00", 50), ("2026-12-09T00:00:00+00:00", 13))
        assert sampler.settled_growth(corpus) == {}

    def test_a_count_taken_as_the_day_settles_is_one(self) -> None:
        corpus = self._one_day(
            ("2026-12-05T12:00:00+00:00", 20),
            ("2026-12-06T00:00:00+00:00", 12),
            ("2026-12-09T00:00:00+00:00", 13),
        )
        assert sampler.settled_growth(corpus) == {INDEX_DAY: (1, 0, 0)}

    def test_growth_is_counted_from_the_highest_settled_count(self) -> None:
        corpus = self._one_day(
            ("2026-12-05T12:00:00-00:00", 10),
            ("2026-12-06T00:00:00+00:00", 12),
            ("2026-12-09T00:00:00+00:00", 17),
        )
        assert sampler.settled_growth(corpus) == {INDEX_DAY: (1, 1, 5)}

    def test_settled_is_the_fetchers_settle_period(self) -> None:
        from bmlib.publications.fetchers.europepmc import EUROPEPMC_SETTLE_DAYS

        assert sampler.SETTLE_DAYS == EUROPEPMC_SETTLE_DAYS

    def test_one_snapshot_shows_no_change(self, capsys: pytest.CaptureFixture[str]) -> None:
        sampler.print_summary({"snapshots": self.CORPUS["snapshots"][:1]})
        assert capsys.readouterr().out == (
            "no day has been counted twice yet: run again on a later day\n"
        )


class TestARun:
    def test_it_appends_a_snapshot_and_keeps_the_earlier_ones(
        self, monkeypatch: pytest.MonkeyPatch, no_live_run: Path
    ) -> None:
        earlier = {
            "taken_at": "2026-11-01T00:00:00+00:00",
            "counts": {INDEX_DAY: {"2026-10-01": 3}, "KW:x AND FIRST_IDATE:[{day} TO {day}]": {}},
            "unmeasured": {},
        }
        no_live_run.write_text(json.dumps({"how_to_rederive": "x", "snapshots": [earlier]}))
        monkeypatch.setattr(sampler, "live_get", lambda email: _every_day(4))

        assert sampler.main(["--recent", "0"]) == 0

        corpus = json.loads(no_live_run.read_text(encoding="utf-8"))
        assert corpus["snapshots"][0] == earlier
        [_, added] = corpus["snapshots"]
        # The day the corpus held, under the default searches and the one it carried.
        assert added["counts"] == {
            search: {"2026-10-01": 4}
            for search in (*sampler.DEFAULT_SEARCHES, "KW:x AND FIRST_IDATE:[{day} TO {day}]")
        }
        assert added["unmeasured"] == {}

    EARLIER = {
        "taken_at": "2026-01-10T00:00:00+00:00",
        "counts": {INDEX_DAY: {"2026-01-01": 3}},
        "unmeasured": {},
    }

    def test_a_run_that_lost_too_many_of_one_searchs_counts_leaves_the_corpus_alone(
        self,
        monkeypatch: pytest.MonkeyPatch,
        no_live_run: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        no_live_run.write_text(json.dumps({"how_to_rederive": "x", "snapshots": [self.EARLIER]}))
        before = no_live_run.read_bytes()
        monkeypatch.setattr(sampler, "live_get", lambda email: _by_day(failing="FT_CDATE"))
        # Five searches: the lost one is a fifth of the run's counts, all of its own.
        search = "KW:x AND FIRST_IDATE:[{day} TO {day}]"

        assert sampler.main(["--recent", "0", "--search", search]) == 1

        assert no_live_run.read_bytes() == before
        [held] = no_live_run.parent.glob("counts.*.unreportable.json")
        unreportable = json.loads(held.read_text())
        assert unreportable["unmeasured"] == {f"{FULL_TEXT_DAY} 2026-01-01": "RuntimeError: down"}
        assert capsys.readouterr().err.splitlines() == [
            "  not counted: FT_CDATE:[2026-01-01 TO 2026-01-01]: RuntimeError: down",
            "ERROR: 1 of 1 counts of FT_CDATE:[{day} TO {day}] could not be taken",
            f"ERROR: the snapshot is in {held}, not the corpus",
        ]

    def test_a_search_that_counts_alike_on_every_day_is_refused(
        self,
        monkeypatch: pytest.MonkeyPatch,
        no_live_run: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        # A misspelt field matches nothing, with HTTP 200: zero is no finding then.
        monkeypatch.setattr(sampler, "live_get", lambda email: _by_day(zero="FT_CDATE"))
        days = ["--day", "2026-01-01", "--day", "2026-01-02"]

        assert sampler.main(["--recent", "0", *days]) == 1

        assert not no_live_run.exists()
        assert capsys.readouterr().err.splitlines()[0] == (
            "ERROR: FT_CDATE:[{day} TO {day}] counted 0 on every day, so it did not keep to"
            " the day (a misspelt field matches nothing; an unbalanced bracket drops the"
            " date clause)"
        )

    def test_a_few_lost_counts_are_listed_in_the_corpus(
        self, monkeypatch: pytest.MonkeyPatch, no_live_run: Path
    ) -> None:
        get = _by_day()

        def flaky(params: dict[str, Any]) -> Any:
            if params["query"] == "FT_CDATE:[2026-01-01 TO 2026-01-01]":
                raise RuntimeError("down")
            return get(params)

        monkeypatch.setattr(sampler, "live_get", lambda email: flaky)
        # One of the search's five counts: exactly the share that is still kept.
        days = [arg for n in range(1, 6) for arg in ("--day", f"2026-01-0{n}")]

        assert sampler.main(["--recent", "0", *days]) == 0

        [snapshot] = json.loads(no_live_run.read_text(encoding="utf-8"))["snapshots"]
        assert snapshot["unmeasured"] == {f"{FULL_TEXT_DAY} 2026-01-01": "RuntimeError: down"}
        assert snapshot["counts"][FULL_TEXT_DAY] == {f"2026-01-0{n}": n for n in range(2, 6)}

    def test_the_corpus_is_published_never_written_in_place(
        self, monkeypatch: pytest.MonkeyPatch, no_live_run: Path
    ) -> None:
        seen: list[bool] = []
        replace = os.replace

        def watching(src: Any, dst: Any) -> None:
            if Path(dst) == no_live_run:
                seen.append(no_live_run.exists())
            replace(src, dst)

        monkeypatch.setattr(os, "replace", watching)
        monkeypatch.setattr(sampler, "live_get", lambda email: _by_day())

        assert sampler.main(["--recent", "0", "--day", "2026-01-01", "--day", "2026-01-02"]) == 0

        assert seen == [False]
        assert json.loads(no_live_run.read_text(encoding="utf-8"))["snapshots"]

    def test_the_summary_makes_no_request(
        self, no_live_run: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        no_live_run.write_text(json.dumps({"how_to_rederive": "x", "snapshots": [self.EARLIER]}))
        assert sampler.main(["--summary"]) == 0
        assert capsys.readouterr().out == (
            "no day has been counted twice yet: run again on a later day\n"
        )

    def test_a_summary_of_no_corpus_is_refused(self, capsys: pytest.CaptureFixture[str]) -> None:
        # A mistyped --out is not a corpus with no repeated day.
        with pytest.raises(SystemExit) as raised:
            sampler.main(["--summary"])
        assert raised.value.code == 2
        assert "no corpus at" in capsys.readouterr().err

    def test_a_search_with_no_day_is_refused(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as raised:
            sampler.main(["--search", "OPEN_ACCESS:Y"])
        assert raised.value.code == 2
        assert "a search needs {day} where the day goes" in capsys.readouterr().err

    def test_a_run_with_no_day_is_refused(self, capsys: pytest.CaptureFixture[str]) -> None:
        with pytest.raises(SystemExit) as raised:
            sampler.main(["--recent", "0"])
        assert raised.value.code == 2
        assert "no day to count" in capsys.readouterr().err


class TestTheLiveClient:
    @pytest.fixture(autouse=True)
    def no_waiting(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sampler, "_make_pacer", lambda interval: lambda url: None)
        monkeypatch.setattr(sys.modules["_sampling"], "_sleep_for", lambda seconds: None)

    @staticmethod
    def _client(answers: list[int]) -> tuple[Any, list[httpx.Request]]:
        sent: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return httpx.Response(answers.pop(0), json={"hitCount": 7})

        return httpx.MockTransport(answer), sent

    def test_it_sends_syncs_header_and_the_address(self) -> None:
        transport, sent = self._client([200])
        get = LIVE_GET("me@example.org", transport)

        assert sampler.count(get, "q") == 7

        [request] = sent
        assert request.url.copy_with(query=None) == httpx.URL(sampler._SEARCH_URL)
        assert dict(request.url.params) == {
            "query": "q",
            "resultType": "idlist",
            "format": "json",
            "pageSize": "1",
            "email": "me@example.org",
        }
        assert request.headers["User-Agent"] == user_agent("me@example.org", httpx.__version__)

    def test_with_no_address_it_sends_syncs_unknown(self) -> None:
        transport, sent = self._client([200])

        assert sampler.count(LIVE_GET(None, transport), "q") == 7

        [request] = sent
        assert "email" not in request.url.params
        assert request.headers["User-Agent"] == user_agent("unknown", httpx.__version__)

    @pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
    def test_a_throttled_or_failed_request_is_asked_again(self, status: int) -> None:
        transport, sent = self._client([status, 200])

        assert sampler.count(LIVE_GET(None, transport), "q") == 7
        assert len(sent) == 2

    def test_a_request_throttled_every_time_is_not_counted(self) -> None:
        transport, sent = self._client([429] * MAX_PROBE_ATTEMPTS)

        found = sampler.count(LIVE_GET(None, transport), "q")

        assert isinstance(found, str) and found.startswith("HTTPStatusError: ")
        assert len(sent) == MAX_PROBE_ATTEMPTS

    @pytest.mark.parametrize("status", [404, 503])
    def test_a_failed_counts_reason_does_not_carry_the_address(self, status: int) -> None:
        # The reason is committed in the corpus, and httpx's message quotes the URL.
        transport, _ = self._client([status] * MAX_PROBE_ATTEMPTS)

        found = sampler.count(LIVE_GET("me@example.org", transport), "q")

        assert found == f"HTTPStatusError: HTTP {status}"

    def test_a_dropped_connection_is_asked_again(self) -> None:
        sent: list[httpx.Request] = []

        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            if len(sent) == 1:
                raise httpx.RemoteProtocolError("Server disconnected", request=request)
            return httpx.Response(200, json={"hitCount": 7})

        assert sampler.count(LIVE_GET(None, httpx.MockTransport(answer)), "q") == 7
        assert len(sent) == 2


class TestTheSearchIsTheFetchers:
    def test_the_last_search_is_what_fetch_europepmc_sends_for_open_access(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sent: list[tuple[str, dict[str, Any]]] = []

        class _Response:
            def raise_for_status(self) -> None:
                pass

            def json(self) -> Any:
                return {"hitCount": 0, "resultList": {"result": []}}

        class _Client:
            def get(self, url: str, params: dict[str, Any]) -> _Response:
                sent.append((url, params))
                return _Response()

        monkeypatch.setattr(fetcher.time, "sleep", lambda seconds: None)
        fetcher.fetch_europepmc(
            _Client(), date(2026, 12, 1), on_record=lambda record: None, query="OPEN_ACCESS:Y"
        )

        url, params = sent[0]
        assert url == sampler._SEARCH_URL
        assert params["query"] == FETCHED_DAY.replace("{day}", "2026-12-01")


class TestTheCommittedCorpus:
    def test_it_is_one_the_summary_reads(self) -> None:
        corpus = sampler.load_corpus(CORPUS, sampler.HOW_TO_REDERIVE)
        assert corpus["how_to_rederive"] == sampler.HOW_TO_REDERIVE
        assert corpus["snapshots"]
        for snapshot in corpus["snapshots"]:
            assert datetime.fromisoformat(snapshot["taken_at"]).tzinfo is not None
            for search, per_day in snapshot["counts"].items():
                assert "{day}" in search
                for day, found in per_day.items():
                    date.fromisoformat(day)
                    assert type(found) is int and found >= 0
            assert isinstance(snapshot["unmeasured"], dict)
            for key, why in snapshot["unmeasured"].items():
                search, day = key.rsplit(" ", 1)
                assert day not in snapshot["counts"][search]
                assert isinstance(why, str) and why
        sampler.summarise(corpus)
