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

"""Tests for the Europe PMC day-by-day sync fetcher (``fetch_europepmc``).

The shared oracle corpus (``rust/oracle/europepmc_sync_cases.json``) pins every
outcome in both languages; these pin what it cannot see: the pause between
requests, the registry and ``sync()``'s default set, and a failing ``on_record``.
"""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock, call, patch

import pytest

from bmlib.db import connect_sqlite
from bmlib.publications.fetchers import ALL_SOURCES
from bmlib.publications.fetchers.europepmc import EUROPEPMC_REST_BASE, fetch_europepmc
from bmlib.publications.fetchers.registry import _ensure_builtins, get_source
from bmlib.publications.models import FetchedRecord, FetchResult, Grant
from bmlib.publications.schema import ensure_schema
from bmlib.publications.sync import _ledger_name, sync

# The package re-exports `sync` the function under the module's own name.
sync_module = sys.modules["bmlib.publications.sync"]

DAY = date(2024, 3, 5)
QUERY = 'OPEN_ACCESS:Y AND (TITLE:"depression")'


def _hit(n: int, *, pmcid: str | None = None, open_access: bool = True) -> dict:
    """One ``resultType=core`` hit, first indexed on :data:`DAY`."""
    hit: dict = {
        "id": str(40000000 + n),
        "source": "MED",
        "pmid": str(40000000 + n),
        "title": f"Trial {n}",
        "firstPublicationDate": "2024-01-20",
        "firstIndexDate": "2024-03-05",
        "isOpenAccess": "Y" if open_access else "N",
        "inEPMC": "Y" if pmcid else "N",
    }
    if pmcid:
        hit["pmcid"] = pmcid
    return hit


def _page(hits: list[object], hit_count: object, next_cursor: str | None) -> dict:
    """A Europe PMC search envelope."""
    page: dict = {"hitCount": hit_count, "resultList": {"result": hits}}
    if next_cursor is not None:
        page["nextCursorMark"] = next_cursor
    return page


def _client(pages: list[object]) -> MagicMock:
    """A mock httpx client answering *pages* in order."""
    client = MagicMock()
    responses = []
    for body in pages:
        response = MagicMock()
        response.json.return_value = body
        response.raise_for_status.return_value = None
        responses.append(response)
    client.get.side_effect = responses
    return client


def _run(
    client: MagicMock, query: str = QUERY, email: str | None = None
) -> tuple[FetchResult, list[FetchedRecord], MagicMock]:
    records: list[FetchedRecord] = []
    with patch("bmlib.publications.fetchers.europepmc.time.sleep") as sleep:
        result = fetch_europepmc(client, DAY, on_record=records.append, query=query, email=email)
    return result, records, sleep


def _params(client: MagicMock, n: int) -> dict:
    return client.get.call_args_list[n].kwargs["params"]


def test_query_gets_the_day_as_an_index_day_or_a_full_text_day():
    client = _client([_page([_hit(1)], 1, None)])
    _run(client)
    assert client.get.call_args_list[0].args[0] == f"{EUROPEPMC_REST_BASE}/search"
    assert _params(client, 0) == {
        "query": f"({QUERY}) AND (FIRST_IDATE:[2024-03-05 TO 2024-03-05]"
        " OR FT_CDATE:[2024-03-05 TO 2024-03-05])",
        "resultType": "core",
        "format": "json",
        "pageSize": 1000,
        "cursorMark": "*",
    }


def test_a_record_whose_full_text_came_on_the_day_is_taken():
    # Indexed months earlier, so only its full-text date puts it in the day (#792).
    late = _hit(1) | {"firstIndexDate": "2023-11-20", "fullTextReceivedDate": "2024-03-05"}
    result, records, _ = _run(_client([_page([late], 1, None)]))
    assert result.status == "completed"
    assert [r.title for r in records] == ["Trial 1"]


def test_a_stored_record_seen_again_on_its_full_text_day_gains_its_full_text():
    # The point of #792: indexed closed on one day, open on the day its text arrived.
    closed = _hit(1, open_access=False)
    opened = _hit(1, pmcid="PMC123") | {"fullTextReceivedDate": "2024-03-06"}
    clients = {
        DAY: _client([_page([closed], 1, None)]),
        DAY + timedelta(days=1): _client([_page([opened], 1, None)]),
    }

    def fetcher(client, target_date, **kwargs):
        return fetch_europepmc(clients[target_date], target_date, **kwargs)

    conn = connect_sqlite(":memory:")
    with (
        patch("bmlib.publications.sync.get_fetcher", return_value=fetcher),
        patch("bmlib.publications.fetchers.europepmc.time.sleep"),
    ):
        report = sync(
            conn,
            sources=["europepmc"],
            date_from=DAY,
            date_to=DAY + timedelta(days=1),
            source_configs={"europepmc": {"query": QUERY}},
        )

    assert report.errors == []
    [(pmid, pmcid, open_access)] = conn.execute(
        "SELECT pmid, pmcid, is_open_access FROM publications"
    ).fetchall()
    assert (pmid, pmcid, open_access) == ("40000001", "PMC123", 1)
    [(url,)] = conn.execute("SELECT url FROM fulltext_sources").fetchall()
    assert url.endswith("/PMC123/fullTextXML")


@pytest.mark.parametrize(
    "dates",
    [
        {"firstIndexDate": "2023-11-20"},
        {"firstIndexDate": "2023-11-20", "fullTextReceivedDate": "2024-03-06"},
        {"firstIndexDate": None, "fullTextReceivedDate": 20240305},
    ],
)
def test_a_record_of_another_day_fails_the_day(dates):
    result, records, _ = _run(_client([_page([_hit(1) | dates], 1, None)]))
    assert result.status == "failed"
    assert result.error == (
        "Europe PMC returned a record neither first indexed on 2024-03-05 nor given its"
        " full text then, so the search did not keep to the day (an unbalanced bracket in"
        " the query drops its date clause)"
    )
    assert records == []


def test_two_pages_follow_the_cursor_with_one_pause_between():
    client = _client([_page([_hit(1), _hit(2)], 3, "AoE1"), _page([_hit(3)], 3, None)])
    result, records, sleep = _run(client)
    assert [r.title for r in records] == ["Trial 1", "Trial 2", "Trial 3"]
    assert _params(client, 1)["cursorMark"] == "AoE1"
    assert result == FetchResult(
        source="europepmc", date="2024-03-05", record_count=3, status="completed"
    )
    assert sleep.call_args_list == [call(1.0)]


def test_a_one_page_day_does_not_pause():
    client = _client([_page([_hit(1)], 1, None)])
    result, _, sleep = _run(client)
    assert result.status == "completed"
    sleep.assert_not_called()


def test_an_empty_day_pauses_before_checking_the_query_with_the_email():
    client = _client([_page([], 0, None), {"hitCount": 9, "resultList": {"result": []}}])
    result, _, sleep = _run(client, email="a@b.org")
    assert result.status == "completed"
    assert _params(client, 0)["email"] == "a@b.org"
    assert _params(client, 1) == {
        "query": f"({QUERY})",
        "resultType": "lite",
        "format": "json",
        "pageSize": 1,
        "email": "a@b.org",
    }
    assert sleep.call_args_list == [call(1.0)]


def test_a_walk_short_of_its_count_fails_however_little_is_missing():
    client = _client([_page([_hit(n) for n in range(1, 100)], 100, None)])
    result, records, _ = _run(client)
    assert len(records) == 99
    assert result.status == "failed"
    assert result.record_count == 99
    assert result.error == (
        "europepmc delivered 99 of 100 records for 2024-03-05 and then sent no new"
        " cursor, so the walk stopped short"
    )


def test_transport_error_fails_day_naming_it():
    client = MagicMock()
    client.get.side_effect = OSError("network is unreachable")
    result, _, _ = _run(client)
    assert result.status == "failed"
    assert result.error == "OSError: network is unreachable"


def test_a_failing_on_record_is_not_blamed_on_europe_pmc():
    client = _client([_page([_hit(1), _hit(2)], 2, None)])

    def on_record(record: FetchedRecord) -> None:
        if record.title == "Trial 2":
            raise RuntimeError("database is locked")

    with patch("bmlib.publications.fetchers.europepmc.time.sleep"):
        result = fetch_europepmc(client, DAY, on_record=on_record, query=QUERY)
    assert result.status == "failed"
    assert result.record_count == 1
    assert result.error == (
        "Handing on a Europe PMC record for 2024-03-05 failed: RuntimeError: database is locked"
    )


def test_oa_record_has_fulltext_xml_source():
    client = _client([_page([_hit(1, pmcid="PMC123")], 1, None)])
    _, records, _ = _run(client)
    [source] = records[0].fulltext_sources
    assert source.url.endswith("/PMC123/fullTextXML")
    assert source.format == "xml"


@pytest.mark.parametrize("query", ["", "   ", "\t\n"])
def test_blank_query_fails_without_a_request(query):
    client = MagicMock()
    result, _, _ = _run(client, query=query)
    assert result.status == "failed"
    assert result.error == "Europe PMC needs a search: the query parameter is empty"
    client.get.assert_not_called()


def test_a_query_blank_only_to_python_is_sent_as_rust_sends_it():
    """U+001C is whitespace to ``str.strip`` but not to Rust's ``trim`` (#557)."""
    client = _client([_page([], 0, None), {"hitCount": 0, "resultList": {"result": []}}])
    result, _, _ = _run(client, query="\x1c")
    assert client.get.call_count == 2
    assert result.status == "failed"
    assert "the query is broken" in result.error


def test_records_delivered_against_a_promise_of_none_fail_the_day():
    # A count of 0 beside records is a broken envelope, not an empty day (#912).
    client = _client([_page([_hit(1), _hit(2)], 0, None)])
    result, stored, _ = _run(client)
    assert result.status == "failed"
    assert result.error == (
        "Europe PMC promised no records for 2024-03-05 but its first page carried 2"
    )
    assert stored == []


@pytest.mark.parametrize("hit_count", [None, "3", True, 2.0, -1])
def test_a_hit_count_that_is_not_a_count_fails_day(hit_count):
    client = _client([_page([], hit_count, None)])
    result, _, _ = _run(client)
    assert result.status == "failed"
    assert result.error == (
        "Europe PMC returned a page with no hitCount that is a count for 2024-03-05"
    )


def test_registered_as_an_opt_in_source_with_a_required_query():
    _ensure_builtins()
    descriptor, fetcher = get_source("europepmc")
    assert fetcher is fetch_europepmc
    assert descriptor.display_name == "Europe PMC"
    assert [(p.name, p.required) for p in descriptor.params] == [
        ("query", True),
        ("email", False),
    ]
    assert descriptor.opt_in is True
    assert descriptor.settle_days == 3
    assert descriptor.ledger_param == "query"


# The day ledger is keyed by the query (#793). The name is pinned as a literal,
# not re-derived here, and Rust's sync test pins the same one: two languages
# sharing a database must find each other's days.
LEDGER = "europepmc?query=sha256:eea9973167d9659fa8e1b8ab58b302e8c7c750ead7877d5e4d320178cf3df7c5"


def _sync_queries(conn, *queries: object) -> tuple[list, list[str]]:
    """Sync :data:`DAY` once per query; return the reports and each fetch's query."""
    fetched: list[str] = []

    def fetcher(client, target_date, *, on_record, on_progress=None, query, **kwargs):
        fetched.append(query)
        return FetchResult(
            source="europepmc", date=target_date.isoformat(), record_count=0, status="completed"
        )

    reports = []
    for query in queries:
        config = {} if query is None else {"query": query}
        with patch("bmlib.publications.sync.get_fetcher", return_value=fetcher):
            reports.append(
                sync(
                    conn,
                    sources=["europepmc"],
                    date_from=DAY,
                    date_to=DAY,
                    source_configs={"europepmc": config},
                )
            )
    return reports, fetched


def _ledger_rows(conn) -> list[tuple[str, str, str]]:
    rows = conn.execute("SELECT source, date, status FROM download_days ORDER BY source")
    return [tuple(row) for row in rows]


def test_a_day_is_recorded_under_the_query_it_was_fetched_with():
    conn = connect_sqlite(":memory:")
    _sync_queries(conn, QUERY)
    assert _ledger_rows(conn) == [(LEDGER, "2024-03-05", "completed")]


def test_a_settled_day_is_not_fetched_again_under_the_same_query():
    conn = connect_sqlite(":memory:")
    _, fetched = _sync_queries(conn, QUERY, QUERY)
    assert fetched == [QUERY]


def test_a_changed_query_fetches_a_day_the_old_one_completed():
    """Broadening the search must reach the days the narrower one settled (#793)."""
    conn = connect_sqlite(":memory:")
    broader = QUERY.replace("OPEN_ACCESS:Y AND ", "")
    _, fetched = _sync_queries(conn, QUERY, broader, QUERY)
    # Each query once: a second app on the same database with the other query
    # neither blocks nor is blocked.
    assert fetched == [QUERY, broader]
    assert len(_ledger_rows(conn)) == 2


def test_a_query_differing_only_in_spacing_is_another_ledger():
    """No normalisation: a missed equivalence costs a re-fetch, a wrong one loses records."""
    conn = connect_sqlite(":memory:")
    _, fetched = _sync_queries(conn, QUERY, f" {QUERY}")
    assert fetched == [QUERY, f" {QUERY}"]


@pytest.mark.parametrize(
    ("query", "why"),
    [(None, "it has no 'query' in its source config"), (7, "its 'query' is int, not a string")],
)
def test_without_a_query_string_the_source_is_skipped_unfetched(query, why):
    """No ledger can be named, so no day is fetched or recorded; one line says why."""
    conn = connect_sqlite(":memory:")
    reports, fetched = _sync_queries(conn, query)
    assert fetched == []
    assert _ledger_rows(conn) == []
    assert reports[0].errors == [
        f"europepmc: no day selected: its days are recorded by query, and {why}"
    ]
    assert reports[0].sources_synced == []


@pytest.mark.parametrize("config", [None, "query", ["query"]])
def test_a_source_config_that_is_not_a_mapping_skips_the_source(config):
    """It used to fail each day inside the day's guard; it must not escape ``sync()``."""
    conn = connect_sqlite(":memory:")
    report = sync(
        conn,
        sources=["europepmc"],
        date_from=DAY,
        date_to=DAY,
        source_configs={"europepmc": config},
    )
    assert report.errors == [
        "europepmc: no day selected: its days are recorded by query, and its source config"
        f" is {type(config).__name__}, not a mapping"
    ]
    assert _ledger_rows(conn) == []


# The same literals as Rust's `the_ledger_name_is_pythons_for_these_values`. The
# decomposed "é" is there because the precomposed one survives a normalisation.
@pytest.mark.parametrize(
    ("source", "config", "name"),
    [
        ("pubmed", {"query": "x"}, "pubmed"),
        ("no-such-source", {}, "no-such-source"),
        (
            "europepmc",
            {"query": ""},
            "europepmc?query=sha256:"
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        ),
        (
            "europepmc",
            {"query": " TITLE:x "},
            "europepmc?query=sha256:"
            "a0cf2b4ec3c6e7df0b8efabee32ac333a656c39fc21e045cb66d348ed57a6810",
        ),
        (
            "europepmc",
            {"query": 'TITLE:"caf\xe9"'},
            "europepmc?query=sha256:"
            "da0060c53270912c2202d4e2ed9bfcd85fd9126980097559b8887d336b5b9d4a",
        ),
        (
            "europepmc",
            {"query": 'TITLE:"cafe\u0301"'},
            "europepmc?query=sha256:"
            "4c284c61bdf1dd743c7dedca865719a5b5c0b2ac1ebeb6a6dda8baed6b40354f",
        ),
    ],
)
def test_the_ledger_name_of_these_values(source, config, name):
    assert _ledger_name(source, config) == name


@pytest.mark.parametrize(
    ("value", "why"),
    [
        (True, "its 'query' is bool, not a string"),
        (None, "its 'query' is NoneType, not a string"),
        (["a"], "its 'query' is list, not a string"),
        ("\udc80", "its 'query' is not text UTF-8 can encode"),
    ],
)
def test_a_value_no_ledger_can_be_named_for_is_refused(value, why):
    with pytest.raises(ValueError) as refused:
        _ledger_name("europepmc", {"query": value})
    assert str(refused.value) == f"its days are recorded by query, and {why}"


def _storing(count: int, *, grants: bool = False):
    """A europepmc fetcher stub delivering *count* records, completed."""

    def fetcher(client, target_date, *, on_record, on_progress=None, query, **kwargs):
        for n in range(count):
            record = FetchedRecord(title=f"Paper {n}", doi=f"10.1/{n}", source="europepmc")
            if grants:
                record.grants = [Grant(agency="NIH")]
            on_record(record)
        return FetchResult(
            source="europepmc", date=target_date.isoformat(), record_count=count, status="completed"
        )

    return fetcher


def _sync_day(conn, fetcher, day: date = DAY):
    with patch("bmlib.publications.sync.get_fetcher", return_value=fetcher):
        return sync(
            conn,
            sources=["europepmc"],
            date_from=day,
            date_to=day,
            source_configs={"europepmc": {"query": QUERY}},
        )


def _seed_day(conn, source: str, day: date, status: str, count: int, fetched_at: str) -> None:
    ensure_schema(conn)
    conn.execute(
        "INSERT INTO download_days (source, date, status, record_count, downloaded_at,"
        " last_verified_at, peak_count) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source, day.isoformat(), status, count, fetched_at, fetched_at, count),
    )
    conn.commit()


def test_a_re_fetch_is_held_to_the_peak_recorded_under_its_query():
    """#346's refusal reads the ledger's row, and its line names the row to delete."""
    conn = connect_sqlite(":memory:")
    now = datetime.now(tz=UTC)
    day = now.date() - timedelta(days=1)
    _seed_day(conn, LEDGER, day, "failed", 105, now.isoformat())

    report = _sync_day(conn, _storing(0), day)

    rows = conn.execute("SELECT source, status, record_count, peak_count FROM download_days")
    assert [tuple(row) for row in rows] == [(LEDGER, "failed", 0, 105)]
    assert report.errors == [
        f"europepmc/{day.isoformat()}: stored 0 record(s) where an earlier fetch of this"
        " unfinished day stored 105 — below the 50% floor, so the day is recorded as failed,"
        " for up to 33 days after it ended. Delete this day's download_days row (source"
        f" '{LEDGER}') if the day really shrank"
    ]


def test_a_day_recorded_under_the_plain_name_is_fetched_again():
    """A 0.14.0 row says nothing of the query it was fetched with, so it settles no day."""
    conn = connect_sqlite(":memory:")
    _seed_day(conn, "europepmc", DAY, "completed", 5, "2024-03-20T00:00:00+00:00")
    _, fetched = _sync_queries(conn, QUERY)
    assert fetched == [QUERY]
    assert _ledger_rows(conn) == [
        ("europepmc", "2024-03-05", "completed"),
        (LEDGER, "2024-03-05", "completed"),
    ]


def test_only_the_ledger_rows_carry_the_ledger_name():
    """The report, the grants and the day lock: the first two name the source."""
    conn = connect_sqlite(":memory:")
    locked: list[str] = []
    real_lock = sync_module._lock_day

    def lock(conn, name, day):
        locked.append(name)
        real_lock(conn, name, day)

    with patch.object(sync_module, "_lock_day", lock):
        first = _sync_day(conn, _storing(1, grants=True))
        second = _sync_day(conn, _storing(1, grants=True))  # no day left to fetch

    assert (first.sources_synced, second.sources_synced) == (["europepmc"], ["europepmc"])
    assert (first.errors, first.records_added) == ([], 1)
    grants = conn.execute("SELECT source FROM publication_grants")
    assert [row[0] for row in grants] == ["europepmc"]
    assert locked == [LEDGER]


def test_sync_with_no_sources_named_leaves_europepmc_out():
    """Without the query it needs, every default run would skip it with an error line."""
    ran: list[str] = []

    def fake_get_fetcher(name):
        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            ran.append(name)
            return FetchResult(
                source=name, date=target_date.isoformat(), record_count=0, status="completed"
            )

        return fetcher

    conn = connect_sqlite(":memory:")
    with patch("bmlib.publications.sync.get_fetcher", side_effect=fake_get_fetcher):
        report = sync(conn, date_from=DAY, date_to=DAY)
    assert "europepmc" in ALL_SOURCES
    assert sorted(report.sources_synced) == sorted(s for s in ALL_SOURCES if s != "europepmc")
    assert "europepmc" not in ran


def test_a_keyed_sources_part_checkpoints_are_kept_per_query():
    """``download_day_parts`` is keyed as ``download_days`` is: resume only the same search."""
    import hashlib

    from bmlib.publications.fetchers.registry import _REGISTRY, register_source
    from bmlib.publications.models import PartCheckpoint, SourceDescriptor

    seen: list[list[str]] = []

    def fetch(client, day, *, on_record, on_progress=None, completed_parts=None,
              on_part_finished=None, on_part_skipped=None, query):  # fmt: skip
        seen.append(sorted(completed_parts or {}))
        on_part_finished(PartCheckpoint("stub", "a", 1, 1))
        # Failed, so the day stays open and its checkpoint is kept for a resume.
        return FetchResult(source="keyed", date=day.isoformat(), record_count=0, status="failed")

    register_source(
        SourceDescriptor("keyed", "Keyed", "a stub", resumable=True, ledger_param="query"), fetch
    )
    conn = connect_sqlite(":memory:")
    try:
        for query in ("q1", "q1", "q2"):
            sync(
                conn,
                sources=["keyed"],
                date_from=DAY,
                date_to=DAY,
                source_configs={"keyed": {"query": query}},
            )
    finally:
        _REGISTRY.pop("keyed", None)
    assert seen == [[], ["a"], []]
    rows = conn.execute("SELECT source FROM download_day_parts")
    assert sorted(row[0] for row in rows) == sorted(
        f"keyed?query=sha256:{hashlib.sha256(q).hexdigest()}" for q in (b"q1", b"q2")
    )


def test_a_completed_keyed_day_clears_the_part_rows_of_its_own_query():
    """Left behind, they would have a later re-fetch of the day skip those parts."""
    from bmlib.publications.fetchers.registry import _REGISTRY, register_source
    from bmlib.publications.models import PartCheckpoint, SourceDescriptor

    statuses = iter(["failed", "completed"])
    locked: list[str] = []
    real_lock = sync_module._lock_day

    def lock(conn, name, day):
        locked.append(name)
        real_lock(conn, name, day)

    def fetch(client, day, *, on_record, on_progress=None, completed_parts=None,
              on_part_finished=None, on_part_skipped=None, query):  # fmt: skip
        on_part_finished(PartCheckpoint("stub", "a", 1, 1))
        return FetchResult(
            source="keyed", date=day.isoformat(), record_count=0, status=next(statuses)
        )

    register_source(
        SourceDescriptor("keyed", "Keyed", "a stub", resumable=True, ledger_param="query"), fetch
    )
    conn = connect_sqlite(":memory:")
    ledger = "keyed?query=sha256:c75de8c1b7c3ae5252091267a736a9bf57001d80e82668b3cb3cd09e2f6a43cb"
    try:
        with patch.object(sync_module, "_lock_day", lock):
            for expected_parts in (1, 0):
                sync(
                    conn,
                    sources=["keyed"],
                    date_from=DAY,
                    date_to=DAY,
                    source_configs={"keyed": {"query": "q1"}},
                )
                parts = conn.execute("SELECT source FROM download_day_parts").fetchall()
                assert len(parts) == expected_parts
    finally:
        _REGISTRY.pop("keyed", None)
    assert _ledger_rows(conn) == [(ledger, "2024-03-05", "completed")]
    # Each run: the part's own transaction, then the day's.
    assert locked == [ledger] * 4


def test_a_keyed_days_error_lines_name_the_source():
    """The ledger name is the row's; a line about the day says ``europepmc/<day>``."""

    def fetcher(client, target_date, *, on_record, on_progress=None, query, **kwargs):
        return FetchResult(
            source="europepmc",
            date=target_date.isoformat(),
            record_count=0,
            status="partial",
            error="boom",
        )

    report = _sync_day(connect_sqlite(":memory:"), fetcher)
    assert report.errors == [
        "europepmc/2024-03-05: boom",
        "europepmc/2024-03-05: fetcher returned unknown status 'partial'; recorded as failed",
    ]


def test_a_descriptor_whose_ledger_param_is_not_a_string_skips_the_source():
    """A registrant's mistake costs its source a line, not every source the report."""
    from bmlib.publications.fetchers.registry import _REGISTRY, register_source
    from bmlib.publications.models import SourceDescriptor

    register_source(
        SourceDescriptor("keyed", "Keyed", "a stub", ledger_param=["query"]),  # the mistake
        _storing(0),
    )
    try:
        report = sync(
            connect_sqlite(":memory:"),
            sources=["keyed"],
            date_from=DAY,
            date_to=DAY,
            source_configs={"keyed": {"query": "q1"}},
        )
    finally:
        _REGISTRY.pop("keyed", None)
    assert report.errors == ["keyed: no day selected: its ledger_param is list, not a string"]
