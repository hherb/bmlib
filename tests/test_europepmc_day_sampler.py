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
a run that lost too many counts leaves the corpus as it was; each run counts
again every day the corpus holds; the summary's ages and changes are what the
snapshots compute to; the open-access search is the one ``fetch_europepmc``
sends; and the committed corpus is one the summary can read.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest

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


@pytest.fixture(autouse=True)
def no_live_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No test reaches Europe PMC or the committed corpus, whatever it mutates."""

    def refuse(email: str | None) -> Any:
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
    def test_an_answer_with_no_count_is_none(self, answer: Any) -> None:
        assert sampler.count(_answering({"q": answer}), "q") is None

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
            "unmeasured": ["FIRST_IDATE:[2026-12-02 TO 2026-12-02]"],
        }


class TestWhichDaysARunCounts:
    def test_the_days_the_corpus_holds_the_recent_ones_and_the_named_ones(self) -> None:
        corpus = {
            "snapshots": [
                {"counts": {INDEX_DAY: {"2026-10-01": 1}, OPEN_ACCESS: {"2026-10-02": 1}}},
                {"counts": {INDEX_DAY: {"2026-11-30": 1}}},
            ]
        }
        days = sampler.days_to_count(corpus, date(2026, 12, 6), 2, [date(2025, 12, 1)])
        assert days == [
            "2025-12-01",
            "2026-10-01",
            "2026-10-02",
            "2026-11-30",
            "2026-12-05",
            "2026-12-06",
        ]


class TestTheSummary:
    CORPUS = {
        "snapshots": [
            {
                "taken_at": "2026-12-06T01:00:00+00:00",
                "counts": {INDEX_DAY: {"2026-12-01": 100, "2026-12-05": 9}},
            },
            {
                # 23:30 in New York on the 9th is the 10th in UTC.
                "taken_at": "2026-12-09T23:30:00-05:00",
                "counts": {INDEX_DAY: {"2026-12-01": 96}, OPEN_ACCESS: {"2026-12-01": 40}},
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
            }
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
            f"{INDEX_DAY}: 1 days counted more than once, 0 grew, 1 shrank",
        ]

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
            "unmeasured": [],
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
        assert added["unmeasured"] == []

    def test_a_run_that_lost_too_many_counts_leaves_the_corpus_alone(
        self,
        monkeypatch: pytest.MonkeyPatch,
        no_live_run: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def get(params: dict[str, Any]) -> Any:
            if params["query"].startswith("FT_CDATE"):
                raise RuntimeError("down")
            return {"hitCount": 1}

        monkeypatch.setattr(sampler, "live_get", lambda email: get)

        assert sampler.main(["--recent", "1"]) == 1

        assert not no_live_run.exists()
        unreportable = json.loads(no_live_run.with_suffix(".unreportable.json").read_text())
        assert len(unreportable["unmeasured"]) == 1
        assert "ERROR: 1 of 4 counts could not be taken" in capsys.readouterr().err

    def test_a_few_lost_counts_are_listed_in_the_corpus(
        self, monkeypatch: pytest.MonkeyPatch, no_live_run: Path
    ) -> None:
        def get(params: dict[str, Any]) -> Any:
            if params["query"] == "FT_CDATE:[2026-01-01 TO 2026-01-01]":
                raise RuntimeError("down")
            return {"hitCount": 1}

        monkeypatch.setattr(sampler, "live_get", lambda email: get)
        # One of the eight counts: under the share that sets a run aside.
        days = ["--day", "2026-01-01", "--day", "2026-01-02"]

        assert sampler.main(["--recent", "0", *days]) == 0

        [snapshot] = json.loads(no_live_run.read_text(encoding="utf-8"))["snapshots"]
        assert snapshot["unmeasured"] == ["FT_CDATE:[2026-01-01 TO 2026-01-01]"]
        assert snapshot["counts"][FULL_TEXT_DAY] == {"2026-01-02": 1}

    def test_the_summary_makes_no_request(self, capsys: pytest.CaptureFixture[str]) -> None:
        assert sampler.main(["--summary"]) == 0
        assert "no day has been counted twice yet" in capsys.readouterr().out

    def test_a_search_with_no_day_is_refused(self) -> None:
        with pytest.raises(SystemExit):
            sampler.main(["--search", "OPEN_ACCESS:Y"])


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
        corpus = sampler.load_corpus(CORPUS)
        assert corpus["how_to_rederive"] == sampler.HOW_TO_REDERIVE
        assert corpus["snapshots"]
        for snapshot in corpus["snapshots"]:
            assert datetime.fromisoformat(snapshot["taken_at"]).tzinfo is not None
            for search, per_day in snapshot["counts"].items():
                assert "{day}" in search
                for day, found in per_day.items():
                    date.fromisoformat(day)
                    assert type(found) is int and found >= 0
        sampler.summarise(corpus)
