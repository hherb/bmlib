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

"""Tests for ``scripts/_sampling.py``.

The pacing and throttling rules covered here were learned from a live run
that measured its own throttling instead of the population it was aiming at —
``sample_free_pdf_urls.py``'s first run sampled one host 300 times in 300
seconds and reported HTTP 429 as its dominant finding. They moved out of
``tests/test_free_pdf_sampler.py`` together with the code they pin, so that a
second sampler inherits both the helpers and their tests rather than a copy
of each.

No real sleeping: every test that reaches a wait stubs ``_sleep_for`` or
drives an injected clock.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "_sampling.py"
_spec = importlib.util.spec_from_file_location("bmlib_sampling_helpers", _PATH)
if _spec is None or _spec.loader is None:  # pragma: no cover - the module is in-tree
    raise ImportError(f"cannot load the sampling helpers from {_PATH}")
helpers = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = helpers
_spec.loader.exec_module(helpers)


class _Resp:
    """A minimal stand-in for a throttled response, carrying headers only."""

    def __init__(self, status_code: int, headers: dict[str, str] | None = None) -> None:
        self.status_code = status_code
        self.headers = headers or {}


class TestOnlyURLsBMLibWouldFetchArueProbeable:
    """``is_probeable`` moved here with the rest of the shared helpers, but
    its test stayed behind in ``test_free_pdf_sampler.py``, reaching it
    through that sampler's re-export.

    That left the helper covered only for as long as one particular sampler
    keeps importing it — so the module CLAUDE.md maps to this file had no test
    of its own for the one function that decides what bmlib will fetch.
    """

    def test_http_and_https_are_probeable(self) -> None:
        assert helpers.is_probeable("https://e/a.pdf") is True
        assert helpers.is_probeable("http://e/a.pdf") is True

    def test_no_other_scheme_is(self) -> None:
        """The URLs come from third-party JSON, so the scheme is not bmlib's
        to assume: ``file://`` would read the local disk, and neither is a
        *download failure* that belongs in a rate setting a log level."""
        assert helpers.is_probeable("file:///etc/passwd") is False
        assert helpers.is_probeable("ftp://e/a.pdf") is False
        assert helpers.is_probeable("data:application/pdf;base64,AAAA") is False
        assert helpers.is_probeable("") is False


class TestTheIntervalIsComputedOverAttemptsActuallyMade:
    """A threshold rule (#68's 5%) needs an interval, not a point estimate."""

    def test_known_wilson_values(self) -> None:
        lo, hi = helpers.wilson(0, 300)
        assert lo == pytest.approx(0.0, abs=1e-9)
        assert hi == pytest.approx(0.012643, abs=1e-5)

        lo, hi = helpers.wilson(15, 300)
        assert lo == pytest.approx(0.030531, abs=1e-5)
        assert hi == pytest.approx(0.080848, abs=1e-5)

    def test_the_interval_straddles_the_decision_threshold_at_five_percent(self) -> None:
        """Why the spec asks for an interval: 15/300 is exactly 5%, and the
        sample does not actually settle which side of the rule it falls on."""
        lo, hi = helpers.wilson(15, 300)
        assert lo < 0.05 < hi

    def test_no_attempts_is_an_error_not_an_interval(self) -> None:
        with pytest.raises(ValueError):
            helpers.wilson(0, 0)


class TestThePacerSpacesRequestsPerHostNotGlobally:
    """Run 1 paced every request on one global clock; one host's throttling
    then throttled every other host's pacing too, for no reason — the fix
    tracks the last request time per host."""

    def test_a_hosts_first_request_does_not_wait(self, monkeypatch: pytest.MonkeyPatch) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://a.example/x")
        assert sleeps == []

    def test_a_second_request_to_the_same_host_waits_out_the_remainder(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 101.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://a.example/x")
        pace("https://a.example/y")
        assert sleeps == [2.0]

    def test_a_request_already_past_the_interval_does_not_wait(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 104.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://a.example/x")
        pace("https://a.example/y")
        assert sleeps == []

    def test_a_different_host_does_not_wait_for_an_unrelated_hosts_pacing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 100.1])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://a.example/x")
        pace("https://b.example/y")
        assert sleeps == []


class TestARetryAfterIsHonouredWithinItsClamp:
    """The delay function itself. That the *callers* apply it is pinned where
    they live — ``tests/test_free_pdf_sampler.py`` drives it through
    ``probe()``, which is what would catch a caller that stopped calling it.
    """

    def test_a_retry_after_under_the_cap_is_honoured_unchanged(self) -> None:
        assert helpers._throttle_delay(_Resp(429, headers={"Retry-After": "5"}), 1) == 5.0

    def test_an_enormous_retry_after_is_capped(self) -> None:
        delay = helpers._throttle_delay(_Resp(503, headers={"Retry-After": "86400"}), 1)
        assert delay == helpers.MAX_RETRY_AFTER_SECONDS

    def test_a_negative_retry_after_cannot_reach_time_sleep(self) -> None:
        """``time.sleep(-1)`` raises, which would end the run on a header a
        server is free to send."""
        assert helpers._throttle_delay(_Resp(429, headers={"Retry-After": "-30"}), 1) == 0.0

    def test_an_absent_header_falls_back_to_the_backoff(self) -> None:
        assert helpers._throttle_delay(_Resp(429), 1) == helpers.RETRY_BACKOFF_SECONDS[0]
        assert helpers._throttle_delay(_Resp(429), 2) == helpers.RETRY_BACKOFF_SECONDS[1]

    def test_an_http_date_is_not_mistaken_for_seconds(self) -> None:
        """``int("Wed, 21 Oct 2015 07:28:00 GMT")`` raises; the fallback is
        the backoff, not a crash and not a zero."""
        header = {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"}
        assert (
            helpers._throttle_delay(_Resp(429, headers=header), 1)
            == (helpers.RETRY_BACKOFF_SECONDS[0])
        )


class TestThePacerIsAdmissionControlNotASerialiser:
    """Parallel workers must not defeat the per-host rate, nor each other.

    The pacer is what bounds requests *per host*, so it has to hold under
    concurrency: two threads racing on the same host must not both read the
    same "last request" time and fire together. It paces the *start* of each
    request rather than waiting for the previous one to finish, so transfers
    overlap while the host still sees at most one new request per interval —
    which is the property the 429s in sample_free_pdf_urls.py's first run were
    about.
    """

    def test_concurrent_requests_to_one_host_are_still_spaced(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import threading

        sleeps: list[float] = []
        sleep_lock = threading.Lock()

        def record(seconds: float) -> None:
            with sleep_lock:
                sleeps.append(seconds)

        monkeypatch.setattr(helpers, "_sleep_for", record)
        # A clock frozen at one instant, so the waits are exactly readable:
        # the first caller goes free, and each later one must wait out the
        # interval *from the slot the previous one took*, not from the same
        # instant. Against a frozen clock that means 3s, then 6s, then 9s.
        pace = helpers._make_pacer(3.0, clock=lambda: 100.0)
        threads = [threading.Thread(target=pace, args=("https://a.example/x",)) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        # This is the discriminating assertion: four threads all reading the
        # same last-request time — the race — would each compute the same 3.0
        # and fire together, giving [3.0, 3.0, 3.0]. Sorted, because which
        # thread wins which slot is up to the scheduler; the set of waits is
        # not.
        assert sorted(sleeps) == [3.0, 6.0, 9.0]

    def test_two_hosts_do_not_block_each_other(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The point of pacing per host: a slow host must not stall a fast one
        even when both are in flight on different threads."""
        import threading

        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        pace = helpers._make_pacer(3.0, clock=lambda: 100.0)
        threads = [
            threading.Thread(target=pace, args=(f"https://host{i}.example/x",)) for i in range(4)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sleeps == []


class TestAHostMeasuredToNeedRoomGetsIt:
    """bioRxiv sits behind Cloudflare with a rolling per-minute limit and
    answers a violation with 429 and Retry-After: 55, so exceeding it costs a
    minute of the run rather than one slow request. A title-sampler run at
    3s across 4 workers spent 21 of 32 bioRxiv attempts unmeasured, nearly all
    of them self-inflicted. Europe PMC showed no such behaviour at the same
    interval, which is why this is per host and not a new global default.
    """

    def test_a_listed_host_waits_longer_than_the_default(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 100.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://www.biorxiv.org/content/1.full.pdf")
        pace("https://www.biorxiv.org/content/2.full.pdf")
        assert sleeps == [helpers.HOST_INTERVAL_OVERRIDES["www.biorxiv.org"]]

    def test_an_unlisted_host_keeps_the_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The control: the override must not become a global slowdown."""
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 100.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock))
        pace("https://europepmc.org/a.pdf")
        pace("https://europepmc.org/b.pdf")
        assert sleeps == [3.0]

    def test_a_wider_caller_default_is_not_narrowed_by_an_override(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A caller who asked for 20s did not mean to speed bioRxiv up to 8."""
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 100.0])
        pace = helpers._make_pacer(20.0, clock=lambda: next(clock))
        pace("https://www.biorxiv.org/content/1.full.pdf")
        pace("https://www.biorxiv.org/content/2.full.pdf")
        assert sleeps == [20.0]

    def test_overrides_can_be_switched_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)
        clock = iter([100.0, 100.0])
        pace = helpers._make_pacer(3.0, clock=lambda: next(clock), overrides={})
        pace("https://www.biorxiv.org/content/1.full.pdf")
        pace("https://www.biorxiv.org/content/2.full.pdf")
        assert sleeps == [3.0]


class TestADaySamplersCorpus:
    """What the two day samplers share (#844): a lost count is counted again,
    and no snapshot is ever overwritten."""

    def test_a_run_counts_the_held_days_the_lost_ones_the_recent_ones_and_the_named_ones(
        self,
    ) -> None:
        corpus = {
            "snapshots": [
                {
                    "counts": {"biorxiv": {"2024-01-15": 207}, "medrxiv": {}},
                    "unmeasured": {"medrxiv 2023-05-02": "ConnectError: x"},
                },
                # A Europe PMC key: the search has spaces, the day is the last word.
                {
                    "counts": {"FIRST_IDATE:[{day} TO {day}]": {"2026-11-30": 1}},
                    "unmeasured": {"FIRST_IDATE:[{day} TO {day}] 2022-02-02": "x"},
                },
                # An empty pre-#844 list still reads; a non-empty one is refused.
                {"counts": {}, "unmeasured": []},
            ]
        }

        days = helpers.days_to_count(corpus, date(2026, 12, 7), 2, [date(2025, 6, 1)])

        assert days == [
            "2022-02-02",
            "2023-05-02",
            "2024-01-15",
            "2025-06-01",
            "2026-11-30",
            "2026-12-06",
            "2026-12-07",
        ]

    def test_a_lost_count_listed_without_its_day_is_refused(self) -> None:
        # Before #844 a lost Europe PMC count was listed as its whole query.
        corpus = {
            "snapshots": [
                {
                    "taken_at": "2026-12-02T08:00:00+00:00",
                    "counts": {},
                    "unmeasured": ["FIRST_IDATE:[2026-12-02 TO 2026-12-02]"],
                }
            ]
        }

        with pytest.raises(ValueError, match="without their day"):
            helpers.days_to_count(corpus, date(2026, 12, 7), 0, [])

    def test_no_corpus_is_an_empty_one(self, tmp_path: Path) -> None:
        assert helpers.load_corpus(tmp_path / "none.json", "how") == {
            "how_to_rederive": "how",
            "snapshots": [],
        }

    def test_a_corpus_written_reads_back(self, tmp_path: Path) -> None:
        corpus = {"how_to_rederive": "ü", "snapshots": [{"counts": {}}]}
        helpers.write_json(tmp_path / "c.json", corpus)
        assert helpers.load_corpus(tmp_path / "c.json", "other") == corpus
        assert "ü" in (tmp_path / "c.json").read_text(encoding="utf-8")

    def test_a_second_refused_snapshot_does_not_overwrite_the_first(
        self, tmp_path: Path, capsys: pytest.CaptureFixture[str]
    ) -> None:
        out = tmp_path / "counts.json"
        first = {"taken_at": "2026-12-07T08:10:54+00:00", "counts": {"a": {"2026-12-01": 1}}}
        second = {"taken_at": "2026-12-07T14:00:00+05:00", "counts": {"a": {"2026-12-01": 2}}}

        assert helpers.hold_refused(out, first, ["lost"]) == 1
        assert helpers.hold_refused(out, second, ["lost"]) == 1

        assert not out.exists()
        held = {path.name: json.loads(path.read_text()) for path in tmp_path.iterdir()}
        assert held == {
            "counts.20261207T081054Z.unreportable.json": first,
            "counts.20261207T090000Z.unreportable.json": second,  # read in UTC
        }
        err = capsys.readouterr().err.splitlines()
        assert err[:2] == [
            "ERROR: lost",
            f"ERROR: the snapshot is in {tmp_path / 'counts.20261207T081054Z.unreportable.json'},"
            " not the corpus",
        ]


class TestADaySamplersGetAsksAgainOnlyWhenItShould:
    """``get_with_retries`` (#844): a lost count cannot be re-taken at its age."""

    @staticmethod
    def _get(
        monkeypatch: pytest.MonkeyPatch, answers: list[int | Exception]
    ) -> tuple[Any, list[str], list[float]]:
        import httpx

        paced: list[str] = []
        sleeps: list[float] = []
        monkeypatch.setattr(helpers, "_sleep_for", sleeps.append)

        def answer(request: httpx.Request) -> httpx.Response:
            found = answers.pop(0)
            if isinstance(found, Exception):
                raise httpx.RemoteProtocolError(str(found), request=request)
            return httpx.Response(found, json={})

        client = httpx.Client(transport=httpx.MockTransport(answer))
        return (
            lambda: helpers.get_with_retries(client, "https://example.org/x", paced.append),
            paced,
            sleeps,
        )

    @pytest.mark.parametrize("first", [429, 500, 522, Exception("Server disconnected")])
    def test_a_throttle_a_5xx_or_a_drop_is_asked_again_after_a_wait(
        self, monkeypatch: pytest.MonkeyPatch, first: int | Exception
    ) -> None:
        get, paced, sleeps = self._get(monkeypatch, [first, 200])

        assert get().status_code == 200
        assert paced == ["https://example.org/x"] * 2
        assert sleeps == [helpers.RETRY_BACKOFF_SECONDS[0]]

    def test_another_4xx_is_not_asked_again(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import httpx

        get, paced, sleeps = self._get(monkeypatch, [404])

        with pytest.raises(httpx.HTTPStatusError):
            get()
        assert (len(paced), sleeps) == (1, [])

    def test_a_5xx_every_time_raises_after_the_last_attempt(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import httpx

        get, paced, sleeps = self._get(monkeypatch, [503] * helpers.MAX_PROBE_ATTEMPTS)

        with pytest.raises(httpx.HTTPStatusError):
            get()
        assert len(paced) == helpers.MAX_PROBE_ATTEMPTS
        assert sleeps == list(helpers.RETRY_BACKOFF_SECONDS)

    def test_a_drop_every_time_raises_the_drop(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import httpx

        get, paced, _ = self._get(monkeypatch, [Exception("gone")] * helpers.MAX_PROBE_ATTEMPTS)

        with pytest.raises(httpx.RemoteProtocolError, match="gone"):
            get()
        assert len(paced) == helpers.MAX_PROBE_ATTEMPTS
