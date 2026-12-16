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

"""Tests for the sync orchestrator and public API."""

from __future__ import annotations

import logging
import sys
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from bmlib.db import (
    connect_sqlite,
    execute,
    fetch_all,
    fetch_one,
    fetch_scalar,
    transaction_depth,
)
from bmlib.fulltext.models import FullTextSourceEntry
from bmlib.publications.fetchers import ALL_SOURCES
from bmlib.publications.fetchers.pubmed import EFETCH_URL, ESEARCH_URL, fetch_pubmed
from bmlib.publications.fetchers.registry import get_source, list_sources
from bmlib.publications.models import (
    FetchedRecord,
    FetchResult,
    PartCheckpoint,
    SyncReport,
)
from bmlib.publications.schema import ensure_schema
from bmlib.publications.storage import get_publication_by_doi
from bmlib.publications.sync import (
    _REFUSAL_GRACE_DAYS,
    _clear_day_parts,
    _day_was_over_when_fetched,
    _DayOutcome,
    _days_needing_fetch,
    _judge_against_peak,
    _ledger_name,
    _load_day_parts,
    _record_day_part,
    _source_is_resumable,
    _source_recheck_age_percent,
    _source_settle_days,
    _store_records,
    sync,
)

# ``bmlib.publications`` re-exports the sync *function* under its submodule's
# own name, so ``from bmlib.publications import sync`` — and pytest's dotted
# ``monkeypatch.setattr`` target, which resolves the same way — both land on
# the function. ``sys.modules`` reaches the module the spies below patch.
_SYNC_MODULE = sys.modules["bmlib.publications.sync"]


def _fresh_conn():
    """Return an in-memory SQLite connection with the publications schema."""
    conn = connect_sqlite(":memory:")
    ensure_schema(conn)
    return conn


def _insert_download_day(
    conn,
    source,
    day,
    status="completed",
    last_verified_at=None,
    downloaded_at=None,
    record_count=10,
    peak_count=None,
):
    """Insert a download_days row for testing.

    *downloaded_at* defaults to now, which is what a fetch of a past day
    records; the tests for issue #95 pass it explicitly, since the whole
    question there is whether the fetch happened before the day was over.
    """
    now = datetime.now(tz=UTC).isoformat()
    dl = downloaded_at if downloaded_at is not None else now
    lv = last_verified_at if last_verified_at else now
    execute(
        conn,
        "INSERT INTO download_days (source, date, status, record_count, downloaded_at,"
        " last_verified_at, peak_count) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (source, day.isoformat(), status, record_count, dl, lv, peak_count),
    )
    conn.commit()


def _make_fake_fetcher(records):
    """Create a fake fetcher that calls on_record with the given FetchedRecords.

    Parameters
    ----------
    records:
        List of :class:`FetchedRecord` instances to pass to on_record.

    Returns
    -------
    callable
        A fake fetcher matching the real fetcher signature.
    """

    def fake_fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
        for rec in records:
            on_record(rec)
        return FetchResult(
            source=rec.source if records else "test",
            date=target_date.isoformat(),
            record_count=len(records),
            status="completed",
        )

    return fake_fetcher


def _record(pmid):
    """Return a minimal :class:`FetchedRecord` identified only by *pmid*."""
    return FetchedRecord(title=f"Paper {pmid}", pmid=pmid, source="pubmed")


def _sample_raw_record(doi="10.1234/test.001", title="Test Paper", source="pubmed"):
    """Return a sample :class:`FetchedRecord` as produced by a fetcher."""
    return FetchedRecord(
        doi=doi,
        title=title,
        authors=["Author A", "Author B"],
        abstract="A test abstract.",
        journal="Test Journal",
        publication_date="2024-06-15",
        publication_types=["journal-article"],
        keywords=["testing"],
        is_open_access=False,
        license=None,
        source=source,
        fulltext_sources=[
            FullTextSourceEntry(url=f"https://example.com/{doi}.pdf", format="pdf", source=source),
        ],
    )


# ---------------------------------------------------------------------------
# Task 7: _days_needing_fetch tests
# ---------------------------------------------------------------------------


class TestDaysNeedingFetch:
    def test_all_days_needed_when_empty(self):
        """All days in range should be returned when no download_days rows exist."""
        conn = _fresh_conn()
        # Use a date range that does NOT include today
        d_from = date(2024, 6, 10)
        d_to = date(2024, 6, 12)
        days = _days_needing_fetch(conn, "pubmed", date_from=d_from, date_to=d_to)
        assert days == [date(2024, 6, 10), date(2024, 6, 11), date(2024, 6, 12)]

    def test_skips_completed_days(self):
        """Completed days should be skipped (when not today)."""
        conn = _fresh_conn()
        d_from = date(2024, 6, 10)
        d_to = date(2024, 6, 12)

        # Mark the middle day as completed
        _insert_download_day(conn, "pubmed", date(2024, 6, 11))

        days = _days_needing_fetch(conn, "pubmed", date_from=d_from, date_to=d_to)
        assert date(2024, 6, 11) not in days
        assert date(2024, 6, 10) in days
        assert date(2024, 6, 12) in days

    def test_retries_failed_days(self):
        """Days with status='failed' should be included for retry."""
        conn = _fresh_conn()
        d_from = date(2024, 6, 10)
        d_to = date(2024, 6, 11)

        _insert_download_day(conn, "pubmed", date(2024, 6, 10), status="failed")
        _insert_download_day(conn, "pubmed", date(2024, 6, 11), status="completed")

        days = _days_needing_fetch(conn, "pubmed", date_from=d_from, date_to=d_to)
        assert date(2024, 6, 10) in days
        assert date(2024, 6, 11) not in days

    def test_today_is_included_even_when_already_completed(self):
        """Today is offered again — but by the durability rule, not a special case.

        This used to be named for, and assert, the ``if current == today``
        branch #95 removed. It still passes, for a different reason: a row
        written during today is always earlier than its own 12:00-UTC-tomorrow
        boundary. The argument is in
        ``TestACompletedDayIsDurableOnlyOnceTheDayIsOver``; this is the older
        suite's coverage of the same contract.
        """
        conn = _fresh_conn()
        today = date.today()

        _insert_download_day(conn, "pubmed", today)

        days = _days_needing_fetch(conn, "pubmed", date_from=today, date_to=today)
        assert today in days

    def test_recheck_old_days(self):
        """Days with old last_verified_at should be re-fetched when recheck_days > 0."""
        conn = _fresh_conn()
        d = date(2024, 6, 10)
        old_date = (datetime.now(tz=UTC) - timedelta(days=30)).isoformat()
        _insert_download_day(conn, "pubmed", d, last_verified_at=old_date)

        days = _days_needing_fetch(conn, "pubmed", date_from=d, date_to=d, recheck_days=7)
        assert d in days


# ---------------------------------------------------------------------------
# Task 7: sync tests
# ---------------------------------------------------------------------------


class TestSync:
    def test_sync_stores_records(self):
        """sync should store records and update download_days tracker."""
        conn = _fresh_conn()
        today = date.today()
        yesterday = today - timedelta(days=1)

        records = [
            _sample_raw_record(doi="10.1234/sync.001", title="Sync Paper 1"),
            _sample_raw_record(doi="10.1234/sync.002", title="Sync Paper 2"),
        ]
        fake_fetcher = _make_fake_fetcher(records)

        report = sync(
            conn,
            sources=["test_source"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"test_source": fake_fetcher},
        )

        assert report.records_added == 2
        assert report.records_merged == 0
        assert report.records_failed == 0
        assert report.days_processed == 1
        assert "test_source" in report.sources_synced

        # Verify records were stored
        pub1 = get_publication_by_doi(conn, "10.1234/sync.001")
        assert pub1 is not None
        assert pub1.title == "Sync Paper 1"

        pub2 = get_publication_by_doi(conn, "10.1234/sync.002")
        assert pub2 is not None
        assert pub2.title == "Sync Paper 2"

        # Verify the full-text source (a FullTextSourceEntry dataclass) was
        # extracted and stored, not silently dropped.
        from bmlib.db import fetch_all

        fts_rows = fetch_all(
            conn,
            "SELECT * FROM fulltext_sources WHERE publication_id = ?",
            (pub1.id,),
        )
        assert len(fts_rows) == 1
        assert fts_rows[0]["url"] == "https://example.com/10.1234/sync.001.pdf"
        assert fts_rows[0]["format"] == "pdf"

        # Verify download_days was updated
        row = fetch_one(
            conn,
            "SELECT * FROM download_days WHERE source = ? AND date = ?",
            ("test_source", yesterday.isoformat()),
        )
        assert row is not None
        assert row["status"] == "completed"
        assert row["record_count"] == 2

    def test_sync_commits_once_per_day(self):
        """A day's records must be written in one batch commit, not one per record."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        records = [_sample_raw_record(doi=f"10.1234/batch.{i:03d}") for i in range(5)]
        fake_fetcher = _make_fake_fetcher(records)

        statements: list[str] = []
        conn.set_trace_callback(statements.append)
        try:
            report = sync(
                conn,
                sources=["test_source"],
                date_from=yesterday,
                date_to=yesterday,
                email="test@example.com",
                _fetcher_override={"test_source": fake_fetcher},
            )
        finally:
            conn.set_trace_callback(None)

        assert report.records_added == 5
        commits = [s for s in statements if s.strip().upper().startswith("COMMIT")]
        assert len(commits) == 1  # records + download_days row, one commit per day

    def test_sync_holds_no_transaction_during_fetch(self):
        """The day's write transaction must not span the network-bound fetch.

        Records are buffered while the fetcher streams and stored afterwards
        in one short transaction, so SQLite's write lock is never held across
        network I/O and rate-limit sleeps.
        """
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)
        records = [_sample_raw_record(doi=f"10.1234/lock.{i:03d}") for i in range(3)]

        in_txn_during_fetch: list[bool] = []

        def probing_fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            for rec in records:
                on_record(rec)
                in_txn_during_fetch.append(conn.in_transaction)
            return FetchResult(
                source="test_source",
                date=target_date.isoformat(),
                record_count=len(records),
                status="completed",
            )

        report = sync(
            conn,
            sources=["test_source"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"test_source": probing_fetcher},
        )

        assert report.records_added == 3
        assert not any(in_txn_during_fetch)

    def test_sync_failing_record_does_not_corrupt_batch(self):
        """A record that fails to store must not take the rest of the day with it."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        bad = _sample_raw_record(doi="10.1234/fail.bad")
        bad.title = None  # violates publications.title NOT NULL
        records = [
            _sample_raw_record(doi="10.1234/fail.001"),
            bad,
            _sample_raw_record(doi="10.1234/fail.002"),
        ]
        fake_fetcher = _make_fake_fetcher(records)

        report = sync(
            conn,
            sources=["test_source"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"test_source": fake_fetcher},
        )

        assert report.records_added == 2
        assert report.records_failed == 1
        assert get_publication_by_doi(conn, "10.1234/fail.001") is not None
        assert get_publication_by_doi(conn, "10.1234/fail.002") is not None
        assert get_publication_by_doi(conn, "10.1234/fail.bad") is None

        row = fetch_one(
            conn,
            "SELECT * FROM download_days WHERE source = ? AND date = ?",
            ("test_source", yesterday.isoformat()),
        )
        assert row is not None
        assert row["record_count"] == 2

    def test_sync_skips_completed_days(self):
        """sync should skip completed days that are not today."""
        conn = _fresh_conn()
        past_day = date(2024, 6, 10)

        # Pre-mark the day as completed
        _insert_download_day(conn, "test_source", past_day)

        call_count = 0

        def counting_fetcher(client, target_date, *, on_record, **kwargs):
            nonlocal call_count
            call_count += 1
            return FetchResult(
                source="test_source",
                date=target_date.isoformat(),
                record_count=0,
                status="completed",
            )

        report = sync(
            conn,
            sources=["test_source"],
            date_from=past_day,
            date_to=past_day,
            email="test@example.com",
            _fetcher_override={"test_source": counting_fetcher},
        )

        assert call_count == 0
        assert report.days_processed == 0

    def test_sync_calls_on_record_callback(self):
        """sync should call on_record callback for each record."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        records = [
            _sample_raw_record(doi="10.1234/cb.001"),
            _sample_raw_record(doi="10.1234/cb.002"),
        ]
        fake_fetcher = _make_fake_fetcher(records)

        callback_records: list[FetchedRecord] = []
        sync(
            conn,
            sources=["test_source"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            on_record=callback_records.append,
            _fetcher_override={"test_source": fake_fetcher},
        )

        assert len(callback_records) == 2
        assert callback_records[0].doi == "10.1234/cb.001"
        assert callback_records[1].doi == "10.1234/cb.002"

    def test_sync_handles_empty_fetcher(self):
        """sync should handle a fetcher that returns no records."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        # Empty fetcher that returns no records
        def empty_fetcher(client, target_date, *, on_record, **kwargs):
            return FetchResult(
                source="test_source",
                date=target_date.isoformat(),
                record_count=0,
                status="completed",
            )

        report = sync(
            conn,
            sources=["test_source"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"test_source": empty_fetcher},
        )

        assert report.records_added == 0
        assert report.records_merged == 0
        assert report.records_failed == 0
        assert report.days_processed == 1
        assert report.errors == []

    def test_sync_merges_duplicate_records(self):
        """Duplicate DOIs across fetcher calls should be merged, not duplicated."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        # First pass: add a record
        records1 = [_sample_raw_record(doi="10.1234/dup.001", source="source_a")]
        fake_a = _make_fake_fetcher(records1)

        # Second pass: same DOI from a different source
        records2 = [_sample_raw_record(doi="10.1234/dup.001", source="source_b")]
        fake_b = _make_fake_fetcher(records2)

        report = sync(
            conn,
            sources=["source_a", "source_b"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"source_a": fake_a, "source_b": fake_b},
        )

        assert report.records_added == 1
        assert report.records_merged == 1

    def test_a_keyless_record_is_found_again_by_its_record_id(self):
        """A record with no DOI or PMID is stored once, by its source's ID (#794)."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)
        record = replace(
            _sample_raw_record(doi=None, source="source_a"), source_record_id="PPR:PPR1"
        )

        report = sync(
            conn,
            sources=["source_a"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"source_a": _make_fake_fetcher([record, record, record])},
        )

        assert (report.records_added, report.records_merged) == (1, 2)
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 1
        rows = fetch_all(conn, "SELECT source, record_id FROM publication_record_ids")
        assert [tuple(row) for row in rows] == [("source_a", "PPR:PPR1")]

    def test_an_empty_record_id_fails_the_record(self):
        """``""`` is refused, as in Rust: stored unkeyed it would duplicate (#794)."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)
        record = replace(_sample_raw_record(doi=None, source="source_a"), source_record_id="")

        report = sync(
            conn,
            sources=["source_a"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={"source_a": _make_fake_fetcher([record])},
        )

        assert (report.records_added, report.records_failed) == (0, 1)
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 0

    def test_an_unkeyed_record_is_stored_and_reported(self, caplog):
        """No DOI, PMID or record ID: stored, and the coming duplicate is named."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)
        record = _sample_raw_record(doi=None, source="source_a")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.sync"):
            report = sync(
                conn,
                sources=["source_a"],
                date_from=yesterday,
                date_to=yesterday,
                email="test@example.com",
                _fetcher_override={"source_a": _make_fake_fetcher([record])},
            )

        assert report.records_added == 1
        assert "has no DOI, PMID or record ID: stored unkeyed" in caplog.text

    def test_a_keyed_record_is_not_reported_unkeyed(self, caplog):
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)
        record = replace(
            _sample_raw_record(doi=None, source="source_a"), source_record_id="PPR:PPR1"
        )

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.sync"):
            sync(
                conn,
                sources=["source_a"],
                date_from=yesterday,
                date_to=yesterday,
                email="test@example.com",
                _fetcher_override={"source_a": _make_fake_fetcher([record])},
            )

        assert "stored unkeyed" not in caplog.text

    def test_sync_defaults(self):
        """sync with no sources/dates uses every non-opt-in source and yesterday-today."""
        conn = _fresh_conn()

        # Create a fake fetcher for all sources
        def noop_fetcher(client, target_date, *, on_record, **kwargs):
            return FetchResult(
                source="test",
                date=target_date.isoformat(),
                record_count=0,
                status="completed",
            )

        overrides = {s: noop_fetcher for s in ALL_SOURCES}

        report = sync(
            conn,
            email="test@example.com",
            _fetcher_override=overrides,
        )

        # Yesterday and today for every built-in source, the `*-details` ones included
        # (#341), but not the opt-in `europepmc`, which needs a query (#790)
        default = [s for s in ALL_SOURCES if s != "europepmc"]
        assert report.days_processed == len(default) * 2
        assert set(report.sources_synced) == set(default)

    def test_sync_unknown_source_reports_error(self):
        """sync with an unknown source should report an error."""
        conn = _fresh_conn()
        yesterday = date.today() - timedelta(days=1)

        report = sync(
            conn,
            sources=["nonexistent"],
            date_from=yesterday,
            date_to=yesterday,
            email="test@example.com",
            _fetcher_override={},
        )

        assert len(report.errors) == 1
        assert "nonexistent" in report.errors[0]


# ---------------------------------------------------------------------------
# Task 8: Public API tests
# ---------------------------------------------------------------------------


class TestPublicAPI:
    def test_imports(self):
        from bmlib.publications import (
            DownloadDay,
            FetchResult,
            FullTextSource,
            Publication,
            SyncProgress,
            SyncReport,
            add_fulltext_source,
            ensure_schema,
            get_publication_by_doi,
            get_publication_by_pmid,
            store_publication,
            sync,
        )

        assert sync is not None
        assert Publication is not None
        assert SyncReport is not None
        assert FullTextSource is not None
        assert DownloadDay is not None
        assert SyncProgress is not None
        assert FetchResult is not None
        assert store_publication is not None
        assert get_publication_by_doi is not None
        assert get_publication_by_pmid is not None
        assert add_fulltext_source is not None
        assert ensure_schema is not None


class TestSyncPersistsGrantsAndAffiliations:
    """A fetcher's grants and affiliations must survive the whole sync path.

    They are new fields on ``FetchedRecord``, and the fields that are *not*
    persisted (``pmc_id``'s predecessor, ``extras``) show how quietly that can
    go wrong: the fetcher populates them, sync drops them, and nothing raises.
    """

    def test_grants_and_affiliations_reach_the_database(self):
        from bmlib.publications.models import AuthorAffiliation, Grant
        from bmlib.publications.storage import get_author_affiliations, get_grants

        conn = _fresh_conn()
        day = date(2024, 6, 11)

        record = _sample_raw_record(
            doi="10.1234/funded", title="A funded paper", source="test_source"
        )
        record.grants = [Grant(agency="NHLBI", grant_id="R01", country="United States")]
        record.author_affiliations = [
            AuthorAffiliation(author="Smith, J", affiliation="St Elsewhere", position=0),
            AuthorAffiliation(author="Brown, A", affiliation="Pfizer Inc", position=1),
        ]

        sync(
            conn,
            sources=["test_source"],
            date_from=day,
            date_to=day,
            email="test@example.com",
            _fetcher_override={"test_source": _make_fake_fetcher([record])},
        )

        pub = get_publication_by_doi(conn, "10.1234/funded")
        assert pub is not None

        grants = get_grants(conn, pub.id)
        assert [(g.agency, g.grant_id, g.country) for g in grants] == [
            ("NHLBI", "R01", "United States")
        ]

        affiliations = get_author_affiliations(conn, pub.id)
        assert [(a.author, a.affiliation, a.position) for a in affiliations] == [
            ("Smith, J", "St Elsewhere", 0),
            ("Brown, A", "Pfizer Inc", 1),
        ]

        # sync() stamps the provenance the fetcher left blank. Without these
        # two assertions the whole stamping step can be deleted and every test
        # still passes: unstamped rows land in the "" bucket, satisfy NOT NULL,
        # and read back byte-identical on the columns above.
        assert {g.source for g in grants} == {"test_source"}
        assert {a.source for a in affiliations} == {"test_source"}

    def test_a_record_without_them_stores_cleanly(self):
        """The common case — every non-PubMed fetcher supplies neither."""
        from bmlib.publications.storage import get_author_affiliations, get_grants

        conn = _fresh_conn()
        day = date(2024, 6, 11)

        sync(
            conn,
            sources=["test_source"],
            date_from=day,
            date_to=day,
            email="test@example.com",
            _fetcher_override={"test_source": _make_fake_fetcher([_sample_raw_record()])},
        )

        pub = get_publication_by_doi(conn, "10.1234/test.001")
        assert get_grants(conn, pub.id) == []
        assert get_author_affiliations(conn, pub.id) == []

    def test_two_sources_coexist_through_sync(self):
        """The flip-flop bug, guarded where it would actually happen.

        Every other cross-source test reaches ``store_publication`` directly
        and sets ``source`` by hand, so none of them exercises the stamping
        that makes the scoping work in production. Here neither fetcher sets
        ``source`` — exactly as the real ones do not — and the rows must still
        land in separate buckets and stay there across repeated syncs.
        """
        from bmlib.publications.models import Grant
        from bmlib.publications.storage import get_grants

        conn = _fresh_conn()
        day = date(2024, 6, 11)

        def fetcher_for(source: str, agency: str):
            def fetch(client, target_date, *, on_record, on_progress=None, **kwargs):
                record = _sample_raw_record(doi="10.1234/funded", source=source)
                record.grants = [Grant(agency=agency)]  # deliberately unstamped
                on_record(record)
                return FetchResult(
                    source=source,
                    date=target_date.isoformat(),
                    record_count=1,
                    status="completed",
                )

            return fetch

        # Sync each source twice, interleaved — the shape that used to leave
        # whichever source ran last holding the only surviving grant.
        for source, agency in [
            ("pubmed", "NHLBI"),
            ("openalex", "Wellcome Trust"),
            ("pubmed", "NHLBI"),
            ("openalex", "Wellcome Trust"),
        ]:
            sync(
                conn,
                sources=[source],
                date_from=day,
                date_to=day,
                email="test@example.com",
                _fetcher_override={source: fetcher_for(source, agency)},
            )

        pub = get_publication_by_doi(conn, "10.1234/funded")
        assert sorted((g.source, g.agency) for g in get_grants(conn, pub.id)) == [
            ("openalex", "Wellcome Trust"),
            ("pubmed", "NHLBI"),
        ]


class TestTheDayStatusReflectsWhatActuallyHappened:
    """Issues #89 and #90 — a failure must not be stored as a completed day.

    ``download_days`` is what ``_days_needing_fetch()`` consults on the next
    run, so a day wrongly stored as ``completed`` is never offered again and
    its records are permanently absent. The transient ``SyncReport`` is
    discarded; the row is not.
    """

    _DAY = date(2024, 6, 15)

    def _day_row(self, conn, source="test_source"):
        from bmlib.db import fetch_one

        return fetch_one(
            conn,
            "SELECT * FROM download_days WHERE source = ? AND date = ?",
            (source, self._DAY.isoformat()),
        )

    def _fetcher_returning(self, status, error=None, records=()):
        def fetch(client, target_date, *, on_record, on_progress=None, **kwargs):
            for rec in records:
                on_record(rec)
            return FetchResult(
                source="test_source",
                date=target_date.isoformat(),
                record_count=len(records),
                status=status,
                error=error,
            )

        return fetch

    def _sync(self, conn, fetcher):
        return sync(
            conn,
            sources=["test_source"],
            date_from=self._DAY,
            date_to=self._DAY,
            email="test@example.com",
            _fetcher_override={"test_source": fetcher},
        )

    # -- #89: the status allowlist -----------------------------------------

    def test_an_unknown_status_is_recorded_as_failed(self):
        """ "partial" is not "failed", and was therefore stored as success."""
        conn = _fresh_conn()

        self._sync(conn, self._fetcher_returning("partial", error="half the pages timed out"))

        assert self._day_row(conn)["status"] == "failed"

    def test_an_unknown_status_leaves_the_day_to_be_retried(self):
        conn = _fresh_conn()

        self._sync(conn, self._fetcher_returning("error", error="boom"))

        assert _days_needing_fetch(conn, "test_source", date_from=self._DAY, date_to=self._DAY) == [
            self._DAY
        ]

    def test_an_unknown_status_is_named_in_the_report(self):
        """register_source() is public, so a third-party spelling must be visible."""
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher_returning("partial"))

        assert any("partial" in e for e in report.errors)

    def test_a_completed_status_is_still_completed(self):
        """Negative control: failing closed must not fail an ordinary day."""
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher_returning("completed"))

        assert self._day_row(conn)["status"] == "completed"
        assert report.errors == []

    # -- #90: records that failed to store ---------------------------------

    def test_a_day_whose_records_all_failed_to_store_is_recorded_failed(self):
        conn = _fresh_conn()
        bad = _sample_raw_record(doi="10.1234/store.bad")
        bad.title = None  # violates publications.title NOT NULL

        self._sync(conn, self._fetcher_returning("completed", records=[bad]))

        row = self._day_row(conn)
        assert row["status"] == "failed"
        assert row["record_count"] == 0

    def test_a_partial_store_failure_also_fails_the_day(self):
        """A day missing one record by name is missing it durably."""
        conn = _fresh_conn()
        bad = _sample_raw_record(doi="10.1234/store.bad")
        bad.title = None
        good = _sample_raw_record(doi="10.1234/store.good")

        self._sync(conn, self._fetcher_returning("completed", records=[good, bad]))

        row = self._day_row(conn)
        assert row["status"] == "failed"
        assert row["record_count"] == 1  # the good one was still stored

    def test_a_store_failure_reaches_the_report_errors(self):
        """It used to leave only per-record logs and a source-less counter."""
        conn = _fresh_conn()
        bad = _sample_raw_record(doi="10.1234/store.bad")
        bad.title = None

        report = self._sync(conn, self._fetcher_returning("completed", records=[bad]))

        assert len(report.errors) == 1
        assert "test_source/2024-06-15" in report.errors[0]
        assert report.records_failed == 1

    def test_a_failed_store_leaves_the_day_to_be_retried(self):
        """store_publication merges, so re-fetching the day is idempotent."""
        conn = _fresh_conn()
        bad = _sample_raw_record(doi="10.1234/store.bad")
        bad.title = None

        self._sync(conn, self._fetcher_returning("completed", records=[bad]))

        assert _days_needing_fetch(conn, "test_source", date_from=self._DAY, date_to=self._DAY) == [
            self._DAY
        ]

    def test_a_clean_day_is_not_offered_again(self):
        """Negative control for the retry: a good day still completes."""
        conn = _fresh_conn()
        good = _sample_raw_record(doi="10.1234/store.good")

        self._sync(conn, self._fetcher_returning("completed", records=[good]))

        assert (
            _days_needing_fetch(conn, "test_source", date_from=self._DAY, date_to=self._DAY) == []
        )

    def test_the_store_failure_log_names_the_exception_type(self, caplog):
        """A TypeError here is a bmlib defect, not bad data from the source.

        The handler stays broad — one bad record must not lose the batch — so
        the type is what tells the two apart in a log.
        """
        import logging
        from unittest.mock import patch

        conn = _fresh_conn()
        good = _sample_raw_record(doi="10.1234/store.good")

        with patch(
            "bmlib.publications.sync.store_publication",
            side_effect=TypeError("unexpected keyword argument"),
        ):
            with caplog.at_level(logging.ERROR, logger="bmlib.publications.sync"):
                self._sync(conn, self._fetcher_returning("completed", records=[good]))

        assert "TypeError" in caplog.text
        assert "test_source/2024-06-15" in caplog.text


class TestWhatTheCallerIsToldAboutAnImperfectDay:
    """A day that completes imperfectly, and a failure with nothing to say.

    Both used to leave the caller with a clean-looking report: a shortfall
    below the failure floor reached only a log line, and an error whose
    message was empty was dropped from ``errors`` by a truthiness test.
    """

    _DAY = date(2024, 6, 15)

    def _fetcher(self, *, status="completed", error=None, note=None):
        def fetch(client, target_date, *, on_record, on_progress=None, **kwargs):
            return FetchResult(
                source="test_source",
                date=target_date.isoformat(),
                record_count=0,
                status=status,
                error=error,
                note=note,
            )

        return fetch

    def _sync(self, conn, fetcher):
        return sync(
            conn,
            sources=["test_source"],
            date_from=self._DAY,
            date_to=self._DAY,
            email="test@example.com",
            _fetcher_override={"test_source": fetcher},
        )

    def test_a_short_day_that_completes_is_reported(self):
        """Up to half a day's records can go missing on this path.

        The day is stored ``completed`` and never re-offered, so unless the
        shortfall is returned there is no surface on which an operator could
        later ask which completed days came up short.
        """
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher(note="delivered 600 of 1000 records"))

        assert any("delivered 600 of 1000" in n for n in report.notes)
        assert report.errors == []

    def test_a_note_is_kept_apart_from_the_errors(self):
        """The two call for different responses: a retry, versus no retry."""
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher(note="delivered 600 of 1000 records"))

        assert report.notes != []
        assert not any("600" in e for e in report.errors)

    def test_an_ordinary_day_carries_no_note(self):
        """Negative control: the notes channel must not fill up on every day."""
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher())

        assert report.notes == []

    def test_a_note_on_a_failed_day_is_not_reported_as_a_note(self):
        """A failed day is retried, so a shortfall on it is not news."""
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher(status="failed", error="boom", note="short"))

        assert report.notes == []

    def test_an_error_with_an_empty_message_still_reaches_the_report(self):
        """``str(OSError())`` is ``""``, which a truthiness test drops.

        The day is retried either way, so nothing is lost — but if the cause
        is deterministic the day fails on every run while the report shows no
        errors at all, and the operator has nothing to work from.
        """
        conn = _fresh_conn()

        report = self._sync(conn, self._fetcher(status="failed", error=""))

        assert len(report.errors) == 1
        assert "test_source/2024-06-15" in report.errors[0]


class TestTheReadSideAgreesWithTheWriteSide:
    """``_days_needing_fetch`` must not treat an unrecognised status as done."""

    _DAY = date(2024, 6, 15)

    def test_a_day_stored_with_an_unrecognised_status_is_offered_again(self):
        """The mirror of #89, on the read side.

        ``_resolve_day_status`` now refuses to *write* anything but
        ``completed``/``failed``. Read through ``== "failed"``, any other
        value already in the table — written by an older bmlib, a third-party
        writer, or a future ``partial`` status — counts as done and the day is
        never fetched again.
        """
        conn = _fresh_conn()
        _insert_download_day(conn, "test_source", self._DAY, status="in_progress")

        needed = _days_needing_fetch(conn, "test_source", date_from=self._DAY, date_to=self._DAY)

        assert needed == [self._DAY]

    def test_a_completed_day_is_still_not_offered_again(self):
        """Negative control: the allowlist must not re-offer every day."""
        conn = _fresh_conn()
        _insert_download_day(conn, "test_source", self._DAY, status="completed")

        needed = _days_needing_fetch(conn, "test_source", date_from=self._DAY, date_to=self._DAY)

        assert needed == []


class TestTheFetcherAndTheDurableRowMeet:
    """The seam issue #88 is actually about, which neither half tested.

    Every fetcher test stops at ``FetchResult``; every sync test injects a
    hand-made one. Nothing ran a real reconciliation through to the row that
    decides whether the day is ever fetched again.
    """

    _DAY = date(2024, 6, 15)

    def _sync_with_biorxiv_serving(self, conn, payload):
        from unittest.mock import MagicMock

        from bmlib.publications.fetchers.biorxiv import fetch_biorxiv

        response = MagicMock()
        response.json.return_value = payload
        response.raise_for_status = MagicMock()
        http = MagicMock()
        http.get.return_value = response

        def fetch(client, target_date, *, on_record, on_progress=None, **kwargs):
            return fetch_biorxiv(http, target_date, on_record=on_record)

        return sync(
            conn,
            sources=["biorxiv"],
            date_from=self._DAY,
            date_to=self._DAY,
            email="test@example.com",
            _fetcher_override={"biorxiv": fetch},
        )

    def test_a_short_walk_fails_its_day_and_the_day_comes_back(self):
        """One preprint against a promised 250: stored failed, offered again."""
        payload = {
            "messages": [{"total": "250", "count": "1"}],
            "collection": [
                {
                    "doi": "10.1101/2024.06.15.000001",
                    "title": "A preprint",
                    "date": "2024-06-15",
                    "version": "1",
                    "category": "genomics",
                }
            ],
        }
        conn = _fresh_conn()

        report = self._sync_with_biorxiv_serving(conn, payload)

        row = fetch_one(
            conn,
            "SELECT * FROM download_days WHERE source = ? AND date = ?",
            ("biorxiv", self._DAY.isoformat()),
        )
        assert row["status"] == "failed"
        assert any("delivered 1 of 250" in e for e in report.errors)
        assert _days_needing_fetch(conn, "biorxiv", date_from=self._DAY, date_to=self._DAY) == [
            self._DAY
        ]

    def test_a_whole_walk_completes_and_the_day_stays_done(self):
        """Negative control across the same seam."""
        payload = {
            "messages": [{"total": "1", "count": "1"}],
            "collection": [
                {
                    "doi": "10.1101/2024.06.15.000002",
                    "title": "A preprint",
                    "date": "2024-06-15",
                    "version": "1",
                    "category": "genomics",
                }
            ],
        }
        conn = _fresh_conn()

        report = self._sync_with_biorxiv_serving(conn, payload)

        assert report.errors == []
        assert _days_needing_fetch(conn, "biorxiv", date_from=self._DAY, date_to=self._DAY) == []


class TestACompletedDayIsDurableOnlyOnceTheDayIsOver:
    """Issue #95 — a day fetched *as* today was stored done and never revisited.

    ``sync()``'s default window is ``[yesterday, today]``, so a 09:00 cron
    captured today as it stood at 09:00 and recorded it ``completed``.
    Tomorrow that day is neither ``today`` nor ``failed``, so with the
    documented default ``recheck_days=0`` it was never offered again and
    everything indexed over the remaining 15 hours was permanently absent.
    No rule in ``_reconcile.py`` can see it: the source's own count agreed at
    09:00, because the walk really did deliver everything that existed then.

    The rule that replaces the old ``if current == today`` special case: a
    completed day is durable only once it was fetched after that day had
    ended **in every timezone**, which is 12:00 UTC the following day.
    """

    _DAY = date(2024, 6, 15)

    def _needed(self, conn, source="test_source"):
        return _days_needing_fetch(conn, source, date_from=self._DAY, date_to=self._DAY)

    def test_a_day_fetched_while_it_was_still_running_is_offered_again(self):
        """The issue, reproduced: a morning fetch of a day still in progress."""
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-15T09:00:00+00:00"
        )

        assert self._needed(conn) == [self._DAY]

    def test_a_day_fetched_after_it_ended_everywhere_is_not_offered_again(self):
        """Negative control: the rule must not re-offer every completed day.

        Without this, "always re-offer" passes the test above and costs every
        installation a permanent re-fetch of its whole date range.

        Deliberately *not* at the boundary instant — it sits days past it, so
        that this and ``test_noon_utc_the_next_day_is_late_enough`` are two
        data points rather than one. They were the same timestamp until
        review, which made the boundary test's claim below false and left the
        control unable to fail for its own reason alone.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-20T00:00:00+00:00"
        )

        assert self._needed(conn) == []

    def test_noon_utc_the_next_day_is_late_enough(self):
        """The boundary is inclusive, and which side it falls on is load-bearing.

        12:00 UTC on D+1 is midnight in UTC-12, the last zone on earth to
        finish day D. A fetch at exactly that instant saw the whole day
        everywhere, so it is durable — and ``<`` versus ``<=`` here is a
        one-character edit no other test in this class notices.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-16T12:00:00+00:00"
        )

        assert self._needed(conn) == []

    def test_a_second_before_noon_utc_the_next_day_is_not(self):
        """The other side of the same boundary.

        At 11:59:59 UTC on D+1 it is still 23:59:59 on day D in UTC-12, so a
        source keeping that calendar has not finished the day. All three
        built-in sources are US-based (UTC-5 to UTC-8), which is why the
        obvious rule — "the UTC *date* is past the day" — is not safe: it
        would call a fetch at 00:30 UTC on D+1 durable while PubMed's own
        day D still had five hours to run.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-16T11:59:59+00:00"
        )

        assert self._needed(conn) == [self._DAY]

    def test_an_offset_timestamp_is_compared_as_an_instant_not_as_a_wall_clock(self):
        """13:00+02:00 on D+1 is 11:00 UTC — still inside day D somewhere.

        Reading the date off the string, or dropping the offset, would call
        this durable. The comparison is between instants.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-16T13:00:00+02:00"
        )

        assert self._needed(conn) == [self._DAY]

    def test_a_timestamp_that_cannot_be_read_is_not_read_as_durable(self, caplog):
        """Fail closed, and say so.

        ``downloaded_at`` is ``NOT NULL TEXT`` and bmlib has always written an
        aware UTC ISO timestamp, so an unreadable value came from somewhere
        else. Treating it as durable would lose the day permanently; the
        re-fetch it triggers rewrites the column, so it heals itself.
        """
        conn = _fresh_conn()
        _insert_download_day(conn, "test_source", self._DAY, downloaded_at="not a timestamp")

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            assert self._needed(conn) == [self._DAY]

        # All three halves matter: the phrase is unique to this line, the
        # value is what the operator has to recognise, and `(source, date)` is
        # the row's actual key — without it the operator is told a row is bad
        # but not which one. Asserting only the phrase and the value let two
        # mutations of the identifying arguments survive.
        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert any(
            "unusable downloaded_at" in m
            and "'not a timestamp'" in m
            and f"test_source/{self._DAY.isoformat()}" in m
            for m in warnings
        ), warnings

    def test_a_naive_timestamp_is_not_read_as_durable(self):
        """A naive value must fail closed rather than raise.

        Comparing a naive datetime with an aware one raises ``TypeError``,
        which would abort the whole sync from inside day selection — before a
        single record is fetched — rather than cost one merge-idempotent
        re-fetch.
        """
        conn = _fresh_conn()
        _insert_download_day(conn, "test_source", self._DAY, downloaded_at="2024-06-20T12:00:00")

        assert self._needed(conn) == [self._DAY]

    def test_a_timestamp_that_is_not_a_string_is_not_read_as_durable(self):
        """The shape a schema change would produce, not a hypothetical one.

        ``downloaded_at`` is ``TEXT`` in both DDLs. Were the PostgreSQL side
        ever given a real timestamp type, psycopg2 would hand back a
        ``datetime`` — already aware, already correct, and not a string.
        Failing closed costs a re-fetch of every completed day; reading it
        through ``fromisoformat`` unguarded would raise ``TypeError`` from
        inside day selection and abort the sync instead.
        """
        assert not _day_was_over_when_fetched(
            "test_source", self._DAY, datetime(2024, 6, 20, 12, tzinfo=UTC)
        )

    def test_a_day_that_has_not_happened_yet_is_offered_again(self):
        """The same defect one step further out, and the rule covers it too.

        A caller whose ``date_to`` is in the future had those days stored
        ``completed`` with no records and never revisited. Under the old
        special case only ``today`` was re-offered.
        """
        conn = _fresh_conn()
        future = date.today() + timedelta(days=3)
        _insert_download_day(conn, "test_source", future)

        assert _days_needing_fetch(conn, "test_source", date_from=future, date_to=future) == [
            future
        ]

    def test_today_is_still_offered_although_the_special_case_is_gone(self):
        """The claim that made removing ``if current == today`` safe.

        12:00 UTC on D+1 is not merely late enough to be safe — it is exactly
        the instant beyond which "now" can no longer fall inside day D
        anywhere on earth. So a row written during today is always earlier
        than its own boundary, in every timezone, and the timestamp rule
        subsumes the special case rather than approximating it.
        """
        conn = _fresh_conn()
        today = date.today()
        _insert_download_day(conn, "test_source", today)

        assert _days_needing_fetch(conn, "test_source", date_from=today, date_to=today) == [today]

    def test_a_day_synced_as_today_is_not_stored_as_durable(self):
        """The seam: what ``sync()`` actually writes, read by the actual rule.

        The rule can only be exercised against a *past* day, and the clock
        cannot be advanced, so this asserts on the stored value directly —
        the day ``sync()`` has just recorded ``completed`` is one the
        durability rule will offer again tomorrow.
        """
        conn = _fresh_conn()
        today = date.today()
        records = [_sample_raw_record(source="test_source")]

        sync(
            conn,
            sources=["test_source"],
            date_from=today,
            date_to=today,
            _fetcher_override={"test_source": _make_fake_fetcher(records)},
        )

        row = fetch_one(
            conn,
            "SELECT * FROM download_days WHERE source = ? AND date = ?",
            ("test_source", today.isoformat()),
        )
        assert row["status"] == "completed"
        assert not _day_was_over_when_fetched("test_source", today, row["downloaded_at"])

    def test_each_day_in_a_window_is_judged_against_its_own_boundary(self):
        """Every other test in this class uses a one-day window, and that hid a bug.

        Review found that passing ``date_from`` where the loop passes
        ``current`` — judging every day in the window against the *first*
        day's boundary — survived the entire suite, because with
        ``date_from == date_to`` the two are the same object. Under that
        mutant a 14:00 UTC cron on the default two-day window stores **today**
        as durable and loses the rest of the day: #95 exactly, reintroduced
        silently.

        So the window here spans two days whose answers differ, which is also
        the shape ``sync()`` actually runs with.
        """
        conn = _fresh_conn()
        first, second = date(2024, 6, 15), date(2024, 6, 16)
        # Both timestamps sit past `first`'s boundary (2024-06-16T12:00Z) and
        # before `second`'s (2024-06-17T12:00Z), which is what makes the two
        # days' answers differ. Deliberately clear of the boundary instant so
        # this stays a test about *which day* is judged and leaves `>=` versus
        # `>` to `test_noon_utc_the_next_day_is_late_enough` alone.
        _insert_download_day(conn, "test_source", first, downloaded_at="2024-06-16T18:00:00+00:00")
        _insert_download_day(conn, "test_source", second, downloaded_at="2024-06-16T20:00:00+00:00")

        assert _days_needing_fetch(conn, "test_source", date_from=first, date_to=second) == [second]

    def test_a_timestamp_from_the_future_is_not_read_as_durable(self, caplog):
        """The one shape that read cleanly and still could not be true.

        The guard was loud about a value it could not *parse* and silent about
        one asserting the day was fetched tomorrow. A restored backup, a host
        resuming with a bad RTC, or an external writer puts a past-the-boundary
        timestamp on a day that is still running; every such day then reads
        durable forever at ``recheck_days=0``. That is #95's own failure mode —
        permanent, invisible loss — so it fails closed and warns like the rest.
        """
        conn = _fresh_conn()
        today = date.today()
        _insert_download_day(conn, "test_source", today, downloaded_at="9999-12-31T00:00:00+00:00")

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            assert _days_needing_fetch(conn, "test_source", date_from=today, date_to=today) == [
                today
            ]

        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert any(
            "downloaded_at in the future" in m and f"test_source/{today.isoformat()}" in m
            for m in warnings
        ), warnings

    def test_a_clock_a_few_minutes_fast_is_still_believed(self):
        """Negative control for the bound above: ordinary skew is not a defect.

        Without a tolerance the future check fires on hosts whose clocks
        differ by seconds, costing a re-fetch every run. The asymmetry decides
        the size — too tight costs one merged day, too loose loses one
        permanently — so the tolerance is small, not generous.
        """
        conn = _fresh_conn()
        soon = (datetime.now(tz=UTC) + timedelta(minutes=1)).isoformat()
        _insert_download_day(conn, "test_source", self._DAY, downloaded_at=soon)

        assert self._needed(conn) == []

    def test_a_non_string_timestamp_fails_closed_through_day_selection_too(self, monkeypatch):
        """The non-string path, exercised where it would actually be hit.

        ``test_a_timestamp_that_is_not_a_string_is_not_read_as_durable`` calls
        the rule directly, so its claim about aborting *day selection* is
        argued but never run — and the column is ``TEXT``, so no insert can
        produce the shape. Faking the row is the only way to cover the path a
        PostgreSQL DDL change would create.
        """
        # Via `sys.modules`, not `import bmlib.publications.sync as ...`: the
        # package exports a `sync` *function*, which shadows the submodule of
        # the same name on the parent, so the plain import binds the function.
        sync_module = sys.modules["bmlib.publications.sync"]

        row = {
            "date": self._DAY.isoformat(),
            "status": "completed",
            "downloaded_at": datetime(2024, 6, 20, 12, tzinfo=UTC),
            "last_verified_at": None,
        }
        monkeypatch.setattr(sync_module, "fetch_all", lambda *a, **kw: [row])

        assert self._needed(_fresh_conn()) == [self._DAY]

    def test_an_unusable_last_verified_at_rechecks_rather_than_raising(self, caplog):
        """The sibling column, which was still being read raw.

        ``datetime.fromisoformat`` on a corrupt ``last_verified_at`` raised
        ``ValueError`` out of day selection, escaping ``sync()`` — whose
        ``try`` carries only a ``finally`` — and killing the whole
        multi-source run before a single record was fetched, ``SyncReport``
        and all. Reachable only when ``downloaded_at`` is *good* and this one
        is not, since a bad ``downloaded_at`` short-circuits above it.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn,
            "test_source",
            self._DAY,
            downloaded_at="2024-06-20T00:00:00+00:00",
            last_verified_at="not a timestamp",
        )

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            assert _days_needing_fetch(
                conn, "test_source", date_from=self._DAY, date_to=self._DAY, recheck_days=7
            ) == [self._DAY]

        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert any(
            "unusable last_verified_at" in m and f"test_source/{self._DAY.isoformat()}" in m
            for m in warnings
        ), warnings

    def test_a_non_string_last_verified_at_rechecks_rather_than_raising(self, monkeypatch):
        """The non-string shape on the sibling column, which is not the same path.

        ``downloaded_at`` short-circuits before rule 4, so a DDL change that
        moved *both* columns to a real timestamp type never reaches this one.
        Only a change to `last_verified_at` alone does — but the ``isinstance``
        guard exists either way, and without a test removing it survives the
        whole suite while turning a recheck into a ``TypeError`` that aborts
        the run.
        """
        sync_module = sys.modules["bmlib.publications.sync"]
        row = {
            "date": self._DAY.isoformat(),
            "status": "completed",
            "downloaded_at": "2024-06-20T00:00:00+00:00",
            "last_verified_at": datetime(2024, 6, 20, tzinfo=UTC),
        }
        monkeypatch.setattr(sync_module, "fetch_all", lambda *a, **kw: [row])

        assert _days_needing_fetch(
            _fresh_conn(), "test_source", date_from=self._DAY, date_to=self._DAY, recheck_days=7
        ) == [self._DAY]

    def test_a_null_last_verified_at_rechecks_without_warning(self, caplog):
        """Negative control: ``NULL`` is the documented state, not a defect.

        Rule 4 already answers "never verified" by rechecking. Warning on it
        would fire for every row of a fresh install with ``recheck_days`` set,
        which is how a real warning gets tuned out.
        """
        conn = _fresh_conn()
        _insert_download_day(
            conn, "test_source", self._DAY, downloaded_at="2024-06-20T00:00:00+00:00"
        )
        # The helper substitutes now for a falsy `last_verified_at`, so the
        # NULL this test is about has to be written separately.
        execute(
            conn,
            "UPDATE download_days SET last_verified_at = NULL WHERE source = ? AND date = ?",
            ("test_source", self._DAY.isoformat()),
        )
        conn.commit()

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            assert _days_needing_fetch(
                conn, "test_source", date_from=self._DAY, date_to=self._DAY, recheck_days=7
            ) == [self._DAY]

        assert [r.getMessage() for r in caplog.records if r.levelname == "WARNING"] == []


class TestSyncRefusesAWindowItCannotWalk:
    """Issue #99 — a caller bug must not escape as ``OverflowError``.

    ``sync()``'s ``try`` carries only a ``finally``, so an exception raised
    from inside day selection kills the whole multi-source run and loses the
    ``SyncReport`` with it — before a single record is fetched. That is worse
    than the per-day losses the rest of this module guards against, because it
    is total rather than per-day.

    The fix is validation at ``sync()``'s entry, **not** an
    ``except OverflowError`` at the helpers: swallowing it there would convert
    a caller bug into a silent re-fetch, which is the failure mode the whole
    #88–#95 family exists to remove.
    """

    @staticmethod
    def _fetcher():
        return _make_fake_fetcher([])

    def test_a_window_ending_on_the_last_representable_date_is_rejected(self):
        """Day selection asks what day follows its last one, so ``date.max`` cannot be it.

        This drives the empty-database path, where the loop's own
        ``current += timedelta(days=1)`` is the operation that would overflow.
        The durability rule's ``day + timedelta(days=1)`` is a *second*
        overflow source on the same input and is unreachable from here, since
        it needs a stored completed row;
        :meth:`test_both_overflow_sources_are_real_without_the_guard` is what
        reproduces each of them directly.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="date_to"):
            sync(
                conn,
                sources=["test_source"],
                date_from=date.max,
                date_to=date.max,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_both_overflow_sources_are_real_without_the_guard(self):
        """The precondition ``_validate_window`` exists to guarantee, reproduced.

        Called directly, so the entry-point guard is bypassed and the two
        distinct overflows are visible one at a time — which is what makes
        the rejection above a fix rather than a ritual. Rule 1 (no row at
        all) reaches the loop's own increment; a stored completed row reaches
        the durability rule's ``day + timedelta(days=1)`` first, before the
        loop ever increments.
        """
        with pytest.raises(OverflowError):
            _days_needing_fetch(_fresh_conn(), "test_source", date_from=date.max, date_to=date.max)

        conn = _fresh_conn()
        _insert_download_day(conn, "test_source", date.max)

        with pytest.raises(OverflowError):
            _days_needing_fetch(conn, "test_source", date_from=date.max, date_to=date.max)

    def test_a_window_ending_one_day_earlier_still_runs(self):
        """Positive control at the boundary: ``date.max - 1 day`` is legal end to end.

        Without this, widening the rejection — to ``>= date.max - 30 days``,
        say — passes the whole suite. The stored completed row matters: it is
        what makes the durability rule's own ``day + timedelta(days=1)`` run
        on the largest day the guard accepts, landing exactly on ``date.max``.
        """
        conn = _fresh_conn()
        last = date.max - timedelta(days=1)
        # Empty, so #446's hold to a legacy row's count has nothing to refuse.
        _insert_download_day(conn, "test_source", last, record_count=0)

        report = sync(
            conn,
            sources=["test_source"],
            date_from=last,
            date_to=last,
            _fetcher_override={"test_source": self._fetcher()},
        )

        assert report.errors == []
        assert "test_source" in report.sources_synced

    def test_a_negative_recheck_days_is_rejected(self):
        """Silently ignored today: ``recheck_days > 0`` is simply False.

        A caller passing a negative window has misunderstood the parameter,
        and the current answer — recheck nothing — is the opposite of what
        they asked for, delivered without a word.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="recheck_days"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=self._day(),
                recheck_days=-1,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_a_boolean_recheck_days_is_rejected(self):
        """``isinstance(True, int)`` holds, so ``True`` read as one day.

        The entry check exists to refuse what is not a whole number of days;
        a boolean is a caller asking a yes/no question of a count (the shape
        of issue #313, at this entry).
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="recheck_days"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=self._day(),
                recheck_days=True,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_the_boolean_refusal_does_not_explain_a_float(self):
        conn = _fresh_conn()

        expected = "recheck_days must be a whole number of days, got bool$"
        with pytest.raises(ValueError, match=expected):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=self._day(),
                recheck_days=True,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_a_recheck_window_reaching_before_the_calendar_is_rejected(self):
        """``today - timedelta(days=recheck_days)`` has to land on a real date.

        No stored row is set up, deliberately: validation raises before day
        selection issues a single query, so a row here would read as though
        the recheck path were being exercised when nothing ever looks at it.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="recheck_days"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=self._day(),
                recheck_days=10**9,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_an_ordinary_window_and_recheck_window_still_run(self):
        """Negative control: the guard must reject only what it names.

        The stored row is what makes this cover the arithmetic #99 is about.
        Against an empty database, day selection takes the "no row at all"
        branch and ``today - timedelta(days=recheck_days)`` is never
        evaluated, so an accepted ``recheck_days`` proves only that the guard
        let it past. A completed row last verified long ago forces rule 4,
        and the day comes back because the recheck window really was walked.
        """
        conn = _fresh_conn()
        day = self._day()
        _insert_download_day(
            conn,
            "test_source",
            day,
            last_verified_at=(datetime.now(tz=UTC) - timedelta(days=30)).isoformat(),
        )

        report = sync(
            conn,
            sources=["test_source"],
            date_from=day,
            date_to=day,
            recheck_days=7,
            _fetcher_override={"test_source": self._fetcher()},
        )

        assert report.days_processed == 1
        assert report.errors == []

    def test_the_deepest_recheck_the_calendar_allows_is_accepted(self):
        """Boundary. ``today - timedelta(days=(today - date.min).days)`` is ``date.min``.

        That is a real date, so the value is legal and must not be rejected —
        which is what pins the bound as ``>`` rather than ``>=``. The day is
        *not* re-offered, because a recheck window reaching back to the start
        of the calendar cannot make a row verified today look stale.
        """
        conn = _fresh_conn()
        day = self._day()
        _insert_download_day(conn, "test_source", day)

        report = sync(
            conn,
            sources=["test_source"],
            date_from=day,
            date_to=day,
            recheck_days=(date.today() - date.min).days,
            _fetcher_override={"test_source": self._fetcher()},
        )

        assert report.days_processed == 0
        assert report.errors == []

    def test_one_day_deeper_than_the_calendar_is_rejected(self):
        """The other side of the same boundary, so no looser bound passes.

        ``10**9`` alone leaves every bound between here and a billion
        indistinguishable — including one that would accept a value which
        really does overflow.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="recheck_days"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=self._day(),
                recheck_days=(date.today() - date.min).days + 1,
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_an_empty_window_is_still_the_ordinary_way_to_ask_for_nothing(self):
        """Deliberately **not** rejected, and pinned so it is not "tidied" into a raise.

        ``date_from > date_to`` is what the natural incremental-sync idiom
        produces once it has caught up — ``date_from = last_synced + 1 day``,
        ``date_to = today`` — so rejecting it would turn a caller that is up to
        date into a crashing one. It writes nothing and claims no day, which
        is why it is unlike the caller bugs above.
        """
        conn = _fresh_conn()
        today = date.today()

        report = sync(
            conn,
            sources=["test_source"],
            date_from=today,
            date_to=today - timedelta(days=1),
            _fetcher_override={"test_source": self._fetcher()},
        )

        assert report.days_processed == 0
        assert report.errors == []
        assert "test_source" in report.sources_synced

    def test_the_window_is_refused_before_an_http_client_is_built(self, monkeypatch):
        """The one claim in the fix that no other test reaches.

        ``sync()`` builds one ``httpx.Client`` *outside* the ``try`` whose
        ``finally`` closes it, so a validation raised after that point escapes
        with the connection pool still open. Every other test here passes
        ``_fetcher_override``, which skips the client entirely — so without
        this, moving the guard below the client build passes the whole suite.
        """
        httpx = pytest.importorskip("httpx")
        built: list[object] = []
        monkeypatch.setattr(httpx, "Client", lambda *a, **kw: built.append(object()))

        with pytest.raises(ValueError, match="date_to"):
            sync(_fresh_conn(), sources=["pubmed"], date_from=date.max, date_to=date.max)

        assert built == []

    def test_the_client_carries_the_shared_user_agent(self, monkeypatch):
        """Issue #196: one header for the whole library, not an inline copy.

        ``sync()`` built ``bmlib/<v> (mailto:<email>)`` inline — byte for byte
        the shape ClinicalTrials.gov refused for a release (#194) — outside
        the function that pins the header and outside the sampler that probes
        it. Pinned at the level a caller exercises, as
        ``test_analyze_sends_it`` pins the analyzer's: a module can hold a
        perfect helper and hand the client something else. The window is
        empty, so no request is made.
        """
        httpx = pytest.importorskip("httpx")
        from bmlib._user_agent import user_agent

        captured: dict = {}

        def _capture(*args, **kwargs):
            captured.update(kwargs)
            return MagicMock()

        monkeypatch.setattr(httpx, "Client", _capture)

        sync(
            _fresh_conn(),
            sources=["openalex"],
            date_from=date(2024, 1, 2),
            date_to=date(2024, 1, 1),
            email="who@example.org",
        )

        header = captured["headers"]["User-Agent"]
        assert header == user_agent("who@example.org", httpx.__version__)
        assert "python-httpx/" in header

    def test_a_datetime_is_refused_where_a_date_is_required(self):
        """``datetime`` subclasses ``date``, so this is the one caller bug mypy allows.

        ``datetime.now()`` for ``date.today()`` is a far likelier slip than
        ``date.max``, and it defeats every value-based guard: ``datetime.max
        == date.max`` is ``False``, so nothing here fired before the type
        check existed.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="date_to"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day(),
                date_to=datetime.now(),
                _fetcher_override={"test_source": self._fetcher()},
            )

        with pytest.raises(ValueError, match="date_from"):
            sync(
                conn,
                sources=["test_source"],
                date_from=datetime.now(),
                date_to=date.today(),
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_a_datetime_window_never_reaches_the_download_days_table(self):
        """The reason the type check is a fix and not tidiness.

        A ``datetime`` on *both* ends does not raise at all: the comparison
        and the increment both work, and the run reports success while
        writing ``download_days.date`` values carrying a time component. No
        later date-keyed lookup can ever match such a row, so the day is
        re-fetched forever and the table accumulates rows nothing reads.
        """
        conn = _fresh_conn()
        moment = datetime.now() - timedelta(days=2)

        with pytest.raises(ValueError):
            sync(
                conn,
                sources=["test_source"],
                date_from=moment,
                date_to=moment,
                _fetcher_override={"test_source": self._fetcher()},
            )

        assert fetch_all(conn, "SELECT date FROM download_days") == []

    def test_a_date_shaped_string_is_refused(self):
        """``DownloadDay.date`` and ``FetchResult.date`` are both ``str`` in this module.

        So a caller reading a date back out of the model and handing it
        straight to ``sync()`` is a natural mistake, and it used to escape as
        ``AttributeError`` from inside day selection — losing the report.
        """
        conn = _fresh_conn()

        with pytest.raises(ValueError, match="date_from"):
            sync(
                conn,
                sources=["test_source"],
                date_from=self._day().isoformat(),
                date_to=date.today(),
                _fetcher_override={"test_source": self._fetcher()},
            )

    def test_a_recheck_days_that_is_not_a_whole_number_is_refused(self):
        """``nan`` slipped both value guards, one comparison away from the negative case.

        ``nan < 0`` and ``nan > bound`` are both ``False``, so it passed
        validation and then silently disabled rechecking at
        ``recheck_days > 0`` — the exact silent path this issue closed for
        negative values.
        """
        conn = _fresh_conn()

        for bad in (float("nan"), 1.5, "7", None):
            with pytest.raises(ValueError, match="recheck_days"):
                sync(
                    conn,
                    sources=["test_source"],
                    date_from=self._day(),
                    date_to=self._day(),
                    recheck_days=bad,
                    _fetcher_override={"test_source": self._fetcher()},
                )

    @staticmethod
    def _day():
        return date.today() - timedelta(days=5)


class TestAFetcherThatBreaksItsContractFailsOnlyItsDay:
    """A registered fetcher must not be able to take the whole run down.

    ``register_source()`` is public, so a third-party fetcher is exactly the
    caller that will get the contract wrong. The ``except Exception`` around
    the call already absorbs a fetcher that *raises*; what escaped was a
    fetcher that *returns* — successfully — something without a ``.status``.
    The ``AttributeError`` came from ``_resolve_day_status``, outside that
    handler's reach, and propagated through the ``finally`` and out of
    ``sync()``, losing the ``SyncReport`` for every source.
    """

    @staticmethod
    def _day():
        return date.today() - timedelta(days=3)

    def test_a_fetcher_that_forgets_to_return_fails_its_day_not_the_run(self, caplog):
        """The commonest shape of the bug, and the one that lost the report."""
        conn = _fresh_conn()

        def forgot_the_return(client, day, **kwargs):
            return None

        with caplog.at_level("ERROR"):
            report = sync(
                conn,
                sources=["good", "bad"],
                date_from=self._day(),
                date_to=self._day(),
                _fetcher_override={"good": _make_fake_fetcher([]), "bad": forgot_the_return},
            )

        assert "good" in report.sources_synced
        assert any("bad" in error for error in report.errors)
        assert (
            fetch_one(
                conn,
                "SELECT status FROM download_days WHERE source = ?",
                ("bad",),
            )["status"]
            == "failed"
        )

    def test_the_offending_type_is_named(self, caplog):
        """A bare message cannot tell a broken fetcher from a broken source."""
        conn = _fresh_conn()

        with caplog.at_level("ERROR"):
            sync(
                conn,
                sources=["bad"],
                date_from=self._day(),
                date_to=self._day(),
                _fetcher_override={"bad": lambda client, day, **kw: {"status": "completed"}},
            )

        assert any("dict" in record.getMessage() for record in caplog.records)

    def test_a_well_behaved_fetcher_is_untouched(self):
        """Negative control: the guard rejects only what is not a FetchResult."""
        conn = _fresh_conn()

        report = sync(
            conn,
            sources=["good"],
            date_from=self._day(),
            date_to=self._day(),
            _fetcher_override={"good": _make_fake_fetcher([])},
        )

        assert report.errors == []
        assert report.days_processed == 1


class TestAWindowReachingIntoTheFutureSaysSo:
    """A day that has not happened cannot ever be recorded durably.

    ``_day_was_over_when_fetched`` compares against 12:00 UTC on the day
    after, which for a future day is unsatisfiable — so the row is written
    ``completed`` and re-offered on every run for the life of the
    installation. That is the permanent, invisible cost this module's other
    rules exist to keep out, and it was reported at no log level and in no
    field of the ``SyncReport``.

    Rejecting the window was considered and refused: the past half of a
    window ending tomorrow is perfectly fetchable, and raising would throw it
    away too. Making the cost answerable from the return value is what
    ``SyncReport.notes`` is already for.
    """

    def test_a_future_window_is_reported_as_a_note(self, caplog):
        """Visible in the return value, not only in a log line."""
        conn = _fresh_conn()
        ahead = date.today() + timedelta(days=3)

        with caplog.at_level("WARNING"):
            report = sync(
                conn,
                sources=["test_source"],
                date_from=date.today(),
                date_to=ahead,
                _fetcher_override={"test_source": _make_fake_fetcher([])},
            )

        assert any("future" in note for note in report.notes)
        assert any("future" in record.getMessage() for record in caplog.records)

    def test_a_window_ending_today_says_nothing(self):
        """Negative control: the ordinary default window must stay quiet."""
        conn = _fresh_conn()

        report = sync(
            conn,
            sources=["test_source"],
            date_from=date.today() - timedelta(days=1),
            date_to=date.today(),
            _fetcher_override={"test_source": _make_fake_fetcher([])},
        )

        assert report.notes == []


class TestDayPartCheckpoints:
    """Checkpoints are what makes a very large day resumable."""

    def test_a_checkpoint_round_trips(self):
        conn = connect_sqlite(":memory:")
        ensure_schema(conn)
        cp = PartCheckpoint(
            part_scheme="edat-range",
            part_key="edat:2023-04-10:2023-08-31",
            promised=9375,
            record_count=9375,
        )

        _record_day_part(conn, "pubmed", date(2024, 1, 1), cp)

        assert _load_day_parts(conn, "pubmed", date(2024, 1, 1)) == {cp.part_key: cp}

    def test_recording_the_same_part_twice_updates_rather_than_duplicates(self):
        conn = connect_sqlite(":memory:")
        ensure_schema(conn)
        key = "edat:2023-04-10:2023-08-31"
        _record_day_part(
            conn, "pubmed", date(2024, 1, 1), PartCheckpoint("edat-range", key, 10, 10)
        )
        _record_day_part(
            conn, "pubmed", date(2024, 1, 1), PartCheckpoint("edat-range", key, 12, 12)
        )

        stored = _load_day_parts(conn, "pubmed", date(2024, 1, 1))

        assert len(stored) == 1
        assert stored[key].promised == 12

    def test_parts_are_scoped_to_their_source_and_day(self):
        conn = connect_sqlite(":memory:")
        ensure_schema(conn)
        cp = PartCheckpoint("edat-range", "edat:2023-04-10:2023-08-31", 1, 1)
        _record_day_part(conn, "pubmed", date(2024, 1, 1), cp)

        assert _load_day_parts(conn, "pubmed", date(2024, 1, 2)) == {}
        assert _load_day_parts(conn, "biorxiv", date(2024, 1, 1)) == {}

    def test_clearing_removes_only_that_day(self):
        conn = connect_sqlite(":memory:")
        ensure_schema(conn)
        cp = PartCheckpoint("edat-range", "edat:2023-04-10:2023-08-31", 1, 1)
        _record_day_part(conn, "pubmed", date(2024, 1, 1), cp)
        _record_day_part(conn, "pubmed", date(2024, 1, 2), cp)

        _clear_day_parts(conn, "pubmed", date(2024, 1, 1))

        assert _load_day_parts(conn, "pubmed", date(2024, 1, 1)) == {}
        assert _load_day_parts(conn, "pubmed", date(2024, 1, 2)) == {cp.part_key: cp}

    def test_a_day_split_into_several_parts_returns_every_one(self):
        """The whole point of this table: a day is more than one part.

        A test that only checked ``len(stored) == 3`` would still pass if
        ``_load_day_parts`` collapsed every row onto one key — so this
        checks each part is present under its own key, with its own
        ``promised``/``record_count``, not merely that the count is right.
        """
        conn = connect_sqlite(":memory:")
        ensure_schema(conn)
        day = date(2024, 1, 1)
        first = PartCheckpoint("edat-range", "edat:2023-01-01:2023-04-30", 8000, 8000)
        second = PartCheckpoint("edat-range", "edat:2023-05-01:2023-08-31", 9375, 9200)
        third = PartCheckpoint("edat-range", "edat:2023-09-01:2023-12-31", 7500, 7500)
        _record_day_part(conn, "pubmed", day, first)
        _record_day_part(conn, "pubmed", day, second)
        _record_day_part(conn, "pubmed", day, third)

        stored = _load_day_parts(conn, "pubmed", day)

        assert stored == {
            first.part_key: first,
            second.part_key: second,
            third.part_key: third,
        }


class TestWhichSourcesMayBeResumed:
    """`sync()` may only pass the resume keywords to a source that declares them."""

    def test_a_source_that_declares_itself_resumable(self):
        assert _source_is_resumable("pubmed") is True

    def test_a_source_that_does_not_declare_itself_resumable(self):
        assert _source_is_resumable("biorxiv") is False

    def test_an_unregistered_source_is_not_resumable(self):
        """It must answer, not raise.

        `sync()` asks before it looks at ``_fetcher_override``, so a name the
        registry has never heard of reaches this — and an exception here would
        escape the per-day handler and take the whole run's report with it.
        """
        assert _source_is_resumable("no_such_source_exists") is False


class TestAnUnreadableCheckpointCostsADayNotTheRun:
    """The part read runs before the per-day handler is entered.

    `sync()`'s source loop carries only a `finally` that closes the client, so
    anything raised outside the per-day `try` leaves `sync()` without
    returning a `SyncReport` at all — every source's work in that run becomes
    unreportable. The rule this module already applies to `_source_is_resumable`
    one line above, applied to the database read beside it.

    Failing *safe* rather than closed, uniquely here: unreadable checkpoints
    mean "nothing may be skipped", which costs a re-fetch of that day, and
    `store_publication` merges. Failing closed would let one corrupt row stop
    a source's days from ever being fetched.
    """

    def test_a_read_failure_fails_the_day_and_still_returns_a_report(self):
        conn = _fresh_conn()
        day = date.today() - timedelta(days=3)

        def exploding_load(*_args, **_kwargs):
            raise RuntimeError("connection reset while reading download_day_parts")

        with patch("bmlib.publications.sync._load_day_parts", exploding_load):
            report = sync(
                conn,
                sources=["pubmed"],
                date_from=day,
                date_to=day,
                _fetcher_override={"pubmed": _make_fake_fetcher([_record("1")])},
            )

        assert isinstance(report, SyncReport)
        assert report.errors
        assert "download_day_parts" in report.errors[0]
        assert (
            fetch_scalar(
                conn,
                "SELECT status FROM download_days WHERE source = ? AND date = ?",
                ("pubmed", day.isoformat()),
            )
            == "failed"
        )

    def test_an_unreadable_row_does_not_let_a_later_run_skip_its_part(self):
        # The reason it fails the day rather than proceeding with no
        # checkpoints: a day fetched as if from scratch is correct, but
        # recording it `completed` on a run that could not read what an
        # earlier run had already stored would be recording success over an
        # unknown. The day is re-offered instead.
        conn = _fresh_conn()
        day = date.today() - timedelta(days=3)
        execute(
            conn,
            "INSERT INTO download_day_parts (source, date, part_scheme, part_key,"
            " promised, record_count, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("pubmed", day.isoformat(), "edat-range", "edat:a:b", "?", 5, "2026-08-20T00:00:00"),
        )
        conn.commit()

        report = sync(
            conn,
            sources=["pubmed"],
            date_from=day,
            date_to=day,
            _fetcher_override={"pubmed": _make_fake_fetcher([_record("1")])},
        )

        assert isinstance(report, SyncReport)
        assert report.errors
        assert (
            fetch_scalar(
                conn,
                "SELECT status FROM download_days WHERE source = ? AND date = ?",
                ("pubmed", day.isoformat()),
            )
            == "failed"
        )


class TestSyncResumesAPartitionedDay:
    """The flush boundary and the checkpoint boundary are the same boundary."""

    @staticmethod
    def _fetcher(parts, *, fail_after=None, short=()):
        """A fake resumable fetcher emitting *parts* as (key, [record, ...]).

        Mirrors the two part-level rules `fetch_pubmed` really applies: a part
        is skipped only while its stored checkpoint still promises what this
        run's plan reports for it, and a part named in *short* is reported
        with ``None`` rather than a checkpoint — which is what the real
        fetcher does for a part that reconciled short of its own promise:
        flush the records, checkpoint nothing.
        """
        short = set(short)

        def fetch(
            client,
            day,
            *,
            on_record,
            on_progress=None,
            completed_parts=None,
            on_part_finished=None,
            on_part_skipped=None,
            **config,
        ):
            completed_parts = completed_parts or {}
            emitted = 0
            for index, (key, records) in enumerate(parts):
                prior = completed_parts.get(key)
                if prior is not None and prior.promised == len(records):
                    if on_part_skipped is not None:
                        on_part_skipped(key)
                    continue
                for record in records:
                    on_record(record)
                    emitted += 1
                if fail_after is not None and index == fail_after:
                    return FetchResult(
                        source="pubmed",
                        date=day.isoformat(),
                        record_count=emitted,
                        status="failed",
                        error="part exploded",
                    )
                if on_part_finished is not None:
                    on_part_finished(
                        None
                        if key in short
                        else PartCheckpoint("edat-range", key, len(records), len(records))
                    )
            return FetchResult(
                source="pubmed", date=day.isoformat(), record_count=emitted, status="completed"
            )

        return fetch

    @staticmethod
    def _sync(conn, fetcher):
        """Run one day of ``pubmed`` through *fetcher*."""
        return sync(
            conn,
            date_from=date(2024, 1, 1),
            date_to=date(2024, 1, 1),
            sources=["pubmed"],
            email="t@example.com",
            _fetcher_override={"pubmed": fetcher},
        )

    def test_a_failed_day_keeps_the_parts_that_finished(self):
        conn = _fresh_conn()
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        self._sync(conn, self._fetcher(parts, fail_after=1))

        stored = _load_day_parts(conn, "pubmed", date(2024, 1, 1))
        assert set(stored) == {"edat:a:a"}, "the finished part survives the failed day"
        # The un-checkpointed tail is still stored — the day is retried, and
        # `store_publication` merges, so nothing is lost either way.
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 2
        row = fetch_one(
            conn,
            "SELECT status FROM download_days WHERE source = ? AND date = ?",
            ("pubmed", "2024-01-01"),
        )
        assert row["status"] == "failed"

    def test_a_completed_day_drops_its_part_rows(self):
        conn = _fresh_conn()
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        self._sync(conn, self._fetcher(parts))

        assert _load_day_parts(conn, "pubmed", date(2024, 1, 1)) == {}
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 2

    def test_every_write_transaction_of_the_day_locks_it_before_reading(self, monkeypatch):
        """#447: the lock comes first in each part's flush and in the closing
        block, ahead of the store loop's reads and of the stored row's, and
        inside the same transaction as they are — a lock taken in a block of
        its own is released before the store begins.

        The closing block's order is what the two-connection test in
        ``test_backends.py`` exercises; a part's flush is pinned here. On
        SQLite the lock is the database's one write lock, so taken first it
        also stops a concurrent commit refusing the store loop's write after
        its read, which ``_store_records`` would count as a failed record.
        """
        conn = _fresh_conn()
        blocks = [0]
        events: list[tuple[str, int | None]] = []
        real_transaction = _SYNC_MODULE.transaction

        @contextmanager
        def numbered(conn_):
            if transaction_depth(conn_) == 0:
                blocks[0] += 1
            with real_transaction(conn_):
                yield conn_

        def spy(name, real):
            def call(conn_, *args):
                events.append((name, blocks[0] if transaction_depth(conn_) else None))
                return real(conn_, *args)

            return call

        monkeypatch.setattr(_SYNC_MODULE, "transaction", numbered)
        for name in ("_lock_day", "_store_records", "_read_stored_day"):
            monkeypatch.setattr(_SYNC_MODULE, name, spy(name, getattr(_SYNC_MODULE, name)))
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        self._sync(conn, self._fetcher(parts))

        first, second, closing = (block for name, block in events if name == "_lock_day")
        assert None not in (first, second, closing)
        assert len({first, second, closing}) == 3
        assert events == [
            ("_lock_day", first),
            ("_store_records", first),
            ("_lock_day", second),
            ("_store_records", second),
            ("_lock_day", closing),
            ("_store_records", closing),
            ("_read_stored_day", closing),
        ]

    def test_the_buffer_is_emptied_per_part_not_per_day(self, monkeypatch):
        """Peak memory is one part, not one day — the point of the whole change.

        A 240,000-record day is what forces this; the assertion is on the
        *batch sizes* handed to the store, since that is the buffer's high
        water mark. The trailing empty batch is the per-day store, which still
        runs and finds nothing left.
        """
        conn = _fresh_conn()
        batches: list[int] = []

        def spy(conn_, source, day, records):
            batches.append(len(records))
            return _store_records(conn_, source, day, records)

        monkeypatch.setattr(_SYNC_MODULE, "_store_records", spy)
        parts = [
            ("edat:a:a", [_record("1"), _record("2")]),
            ("edat:b:b", [_record("3")]),
        ]

        self._sync(conn, self._fetcher(parts))

        assert batches == [2, 1, 0]

    def test_a_noted_parts_records_are_stored_even_though_it_is_not_checkpointed(self, monkeypatch):
        """Flushing is unconditional; checkpointing is what a part has to earn.

        The fetcher reports a part that reconciled short with ``None`` rather
        than a checkpoint. Storing only the checkpointed parts would leave
        every such part's records in the buffer until some later part
        reconciled clean, or until the day's closing store — so a degraded
        source returning 37 noted parts of a 242,216-record day would hold the
        whole day in memory, the peak this per-part flush exists to remove
        (#105 review, F1). The batch sizes are asserted as well as the stored
        rows, because after the day's final store the two implementations are
        indistinguishable: both leave every record present.
        """
        conn = _fresh_conn()
        batches: list[int] = []
        checkpointed: list[str] = []

        def store_spy(conn_, source, day, records):
            batches.append(len(records))
            return _store_records(conn_, source, day, records)

        def checkpoint_spy(conn_, source, day, checkpoint):
            checkpointed.append(checkpoint.part_key)
            _record_day_part(conn_, source, day, checkpoint)

        monkeypatch.setattr(_SYNC_MODULE, "_store_records", store_spy)
        monkeypatch.setattr(_SYNC_MODULE, "_record_day_part", checkpoint_spy)
        parts = [
            ("edat:a:a", [_record("1"), _record("2")]),
            ("edat:b:b", [_record("3")]),
        ]

        self._sync(conn, self._fetcher(parts, short={"edat:a:a"}))

        assert batches == [2, 1, 0], "the noted part's records are flushed at its own boundary"
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 3
        # The day completes, so its part rows are dropped — the checkpoint has
        # to be observed as it is written rather than read back afterwards.
        assert checkpointed == ["edat:b:b"], (
            "the noted part is flushed but must not be checkpointed"
        )

    def test_a_parts_records_and_its_checkpoint_commit_in_one_transaction(
        self, tmp_path, monkeypatch
    ):
        """Observed from a second connection, at the instant of the checkpoint.

        Afterwards an atomic flush and a store-then-checkpoint pair are
        indistinguishable — both leave the records and the row present — so
        the only moment they differ is while the write is in flight. If this
        part's records are already visible elsewhere when its checkpoint goes
        in, the two committed separately, and a crash between them would leave
        a checkpoint attesting to records a rollback discarded.
        """
        db = tmp_path / "sync.db"
        conn = connect_sqlite(db)
        ensure_schema(conn)
        observer = connect_sqlite(db)
        visible_at_checkpoint: list[int] = []

        def spy(conn_, source, day, checkpoint):
            visible_at_checkpoint.append(
                fetch_scalar(observer, "SELECT COUNT(*) FROM publications")
            )
            _record_day_part(conn_, source, day, checkpoint)

        monkeypatch.setattr(_SYNC_MODULE, "_record_day_part", spy)
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        self._sync(conn, self._fetcher(parts))

        # One record per part: at each checkpoint only the *earlier* parts have
        # committed, so this part's own record is still uncommitted.
        assert visible_at_checkpoint == [0, 1]
        assert fetch_scalar(observer, "SELECT COUNT(*) FROM publications") == 2

    def test_a_part_holding_a_record_that_would_not_store_is_not_checkpointed(self, monkeypatch):
        """Fully walked is not the same as fully stored.

        ``_store_records`` swallows a per-record failure so one bad record
        cannot lose the batch, and the day is then recorded ``failed`` and
        re-offered. Checkpointing the part beside the gap would make that
        retry *skip* the very part holding it — the record would be lost
        silently and permanently, which is the whole failure mode the
        checkpoints are supposed to be safe against.
        """
        conn = _fresh_conn()
        real_store_publication = _SYNC_MODULE.store_publication

        def flaky(conn_, pub, **kwargs):
            if pub.pmid == "1":
                raise RuntimeError("this record cannot be stored")
            return real_store_publication(conn_, pub, **kwargs)

        monkeypatch.setattr(_SYNC_MODULE, "store_publication", flaky)
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        report = self._sync(conn, self._fetcher(parts))

        assert set(_load_day_parts(conn, "pubmed", date(2024, 1, 1))) == {"edat:b:b"}
        assert any("failed to store" in e for e in report.errors)

    def test_the_day_record_count_covers_parts_an_earlier_run_stored(self):
        conn = _fresh_conn()
        _record_day_part(
            conn, "pubmed", date(2024, 1, 1), PartCheckpoint("edat-range", "edat:a:a", 1, 1)
        )
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]

        self._sync(conn, self._fetcher(parts))

        row = fetch_one(
            conn,
            "SELECT record_count FROM download_days WHERE source = ? AND date = ?",
            ("pubmed", "2024-01-01"),
        )
        assert row["record_count"] == 2, "the whole day, not this run's share"

    def test_a_day_whose_every_part_was_already_stored_completes_on_the_credit_alone(self):
        # The state a crash between the last part's checkpoint and the
        # `download_days` write leaves behind, and a realistic restart
        # position. Every part is skipped, so this run walks nothing: the
        # fetcher's own `record_count` is 0 and the day's stored count comes
        # entirely from the credit. Without that credit the day would record 0
        # records — or, if the day-total reconcile were reached with nothing
        # delivered, fail outright.
        conn = _fresh_conn()
        parts = [("edat:a:a", [_record("1")]), ("edat:b:b", [_record("2")])]
        for key, records in parts:
            _record_day_part(
                conn,
                "pubmed",
                date(2024, 1, 1),
                PartCheckpoint("edat-range", key, len(records), len(records)),
            )

        report = self._sync(conn, self._fetcher(parts))

        assert report.errors == []
        row = fetch_one(
            conn,
            "SELECT status, record_count FROM download_days WHERE source = ? AND date = ?",
            ("pubmed", "2024-01-01"),
        )
        assert row["status"] == "completed"
        assert row["record_count"] == 2, "the whole day, none of which this run walked"
        assert _load_day_parts(conn, "pubmed", date(2024, 1, 1)) == {}

    def test_a_completed_day_clears_part_rows_for_a_non_resumable_source_too(self):
        # The delete is deliberately not gated on `resumable`. Gating it would
        # strand a source's rows the moment its descriptor stopped declaring
        # it resumable — to resurface if it ever declared it again, letting a
        # much later run skip parts against a plan that no longer matches.
        # Every other test of the delete uses `pubmed`, which is resumable, so
        # none of them can tell a gated delete from an ungated one.
        conn = _fresh_conn()
        day = date(2024, 1, 1)
        _record_day_part(conn, "biorxiv", day, PartCheckpoint("edat-range", "edat:a:a", 1, 1))
        assert _load_day_parts(conn, "biorxiv", day), "setup: the row must exist to be cleared"

        sync(
            conn,
            sources=["biorxiv"],
            date_from=day,
            date_to=day,
            _fetcher_override={"biorxiv": _make_fake_fetcher([_record("1")])},
        )

        assert _load_day_parts(conn, "biorxiv", day) == {}

    def test_a_skipped_part_is_credited_at_what_it_stored_not_what_it_promised(self):
        # `promised` counts the record elements the source delivered;
        # `record_count` counts those the fetcher parsed and stored. PubMed's
        # efetch returns `<PubmedBookArticle>` elements the fetcher skips, so
        # any part carrying a book chapter has `record_count < promised`, and
        # crediting the wrong one overstates `download_days.record_count` on
        # every such day. Every other fixture here sets the two equal, which
        # is exactly what makes them unable to tell the two apart.
        conn = _fresh_conn()
        _record_day_part(
            conn, "pubmed", date(2024, 1, 1), PartCheckpoint("edat-range", "edat:a:a", 2, 1)
        )
        # Two delivered elements, so the stored `promised` of 2 still matches
        # and the part is skipped — but only one of them was ever a record.
        parts = [("edat:a:a", [_record("1"), _record("2")]), ("edat:b:b", [_record("3")])]

        self._sync(conn, self._fetcher(parts))

        row = fetch_one(
            conn,
            "SELECT record_count FROM download_days WHERE source = ? AND date = ?",
            ("pubmed", "2024-01-01"),
        )
        assert row["record_count"] == 2, "the skipped part stored 1, not the 2 it promised"

    def test_a_re_fetched_part_is_not_credited_on_top_of_its_own_records(self):
        """A part whose count moved is walked again — and must be counted once.

        Such a part is in neither set: it is not skipped (its records were
        stored by this run) and, having come up short, it is not checkpointed
        either. Crediting every prior part this run did not checkpoint would
        add its stored ``record_count`` on top of the records just stored.
        """
        conn = _fresh_conn()
        _record_day_part(
            conn, "pubmed", date(2024, 1, 1), PartCheckpoint("edat-range", "edat:a:a", 1, 1)
        )
        # The part now holds two records where the checkpoint promised one, so
        # the fetcher re-walks it; `short` makes that re-walk come up short, so
        # it is not checkpointed.
        parts = [
            ("edat:a:a", [_record("1"), _record("2")]),
            ("edat:b:b", [_record("3")]),
        ]

        self._sync(conn, self._fetcher(parts, short={"edat:a:a"}))

        row = fetch_one(
            conn,
            "SELECT record_count FROM download_days WHERE source = ? AND date = ?",
            ("pubmed", "2024-01-01"),
        )
        assert fetch_scalar(conn, "SELECT COUNT(*) FROM publications") == 3
        assert row["record_count"] == 3, "the re-fetched part is counted once, not twice"

    def test_a_non_resumable_fetcher_is_called_with_todays_keywords_only(self):
        """`register_source()` is public, so a fetcher may predate these names.

        The stub deliberately declares **no** ``**kwargs``, so any keyword
        `sync()` adds for a resumable source — ``completed_parts``,
        ``on_part_finished``, ``on_part_skipped`` — raises `TypeError` at the
        call. That is caught by the per-day handler, which turns a working
        source into a failed day, so an empty ``report.errors`` is what pins
        the guard. A stub with ``**kwargs`` would absorb the extras and make
        this a claim about a fetcher that happens to tolerate them.
        """
        conn = _fresh_conn()
        calls: list[date] = []

        def strict(client, day, *, on_record, on_progress=None):
            calls.append(day)
            return FetchResult(
                source="biorxiv", date=day.isoformat(), record_count=0, status="completed"
            )

        report = sync(
            conn,
            date_from=date(2024, 1, 1),
            date_to=date(2024, 1, 1),
            sources=["biorxiv"],
            email="t@example.com",
            _fetcher_override={"biorxiv": strict},
        )

        # Without this the assertion below passes vacuously: a fetcher that
        # was never called also records no errors.
        assert calls == [date(2024, 1, 1)]
        assert report.errors == []


class TestSyncResumesThroughTheRealPubMedFetcher:
    """The one seam the per-module fakes cannot cover.

    ``tests/test_sync.py`` drives `sync()` with a fake that re-implements the
    fetcher's skip rule, and ``tests/test_pubmed_fetcher.py`` drives the real
    fetcher with hand-built ``completed_parts`` dicts that never reach a
    database. So no test made a real ``_part_key()`` survive a round trip
    through ``download_day_parts`` and come back matching a key the planner
    produces on a later run — which `docs/DECISIONS.md` names as the
    worst-kind cost of an opaque key, because a mismatch re-fetches every
    unfinished day in full and **nothing is raised**.

    It also pins the three keyword names, which are spelled independently on
    the two sides of the call.
    """

    _DAY = date(2024, 1, 1)

    @staticmethod
    def _client(distribution, *, break_part=None):
        """A fake E-utilities backend over an EDAT -> record-count mapping.

        *break_part* is the populated date whose EFetch returns a document
        `_efetch_page` refuses, which fails that part and so the day.
        """
        import itertools
        import re as _re

        from tests.test_pubmed_fetcher import (
            MINIMAL_ARTICLE_XML,
            _make_efetch_xml,
            _make_esearch_xml,
        )

        sessions: dict[str, dict] = {}
        counter = itertools.count(1)
        calls = {"efetch": 0}

        def span(term):
            m = _re.search(r'"([\d/]+)"\[EDAT\] : "([\d/]+)"\[EDAT\]', term)
            if m is None:
                return None
            return (
                datetime.strptime(m.group(1), "%Y/%m/%d").date(),
                datetime.strptime(m.group(2), "%Y/%m/%d").date(),
            )

        def count_for(term):
            s = span(term)
            if s is None:
                return sum(distribution.values())
            lo, hi = s
            return sum(n for d, n in distribution.items() if lo <= d <= hi)

        def get(url, params=None):
            params = params or {}
            response = MagicMock()
            if url == ESEARCH_URL:
                key = str(next(counter))
                count = count_for(params["term"])
                response.text = _make_esearch_xml(count, query_key=key)
                s = span(params["term"])
                days = [d for d in distribution if s[0] <= d <= s[1]] if s is not None else []
                sessions[key] = {"total": count, "day": days[0] if len(days) == 1 else None}
                return response
            if url == EFETCH_URL:
                calls["efetch"] += 1
                state = sessions[params["query_key"]]
                if break_part is not None and state["day"] == break_part:
                    response.text = "<eFetchResult><ERROR>boom</ERROR></eFetchResult>"
                    return response
                n = max(
                    0,
                    min(int(params["retmax"]), state["total"] - int(params["retstart"])),
                )
                response.text = _make_efetch_xml(*([MINIMAL_ARTICLE_XML] * n))
                return response
            raise AssertionError(f"unexpected URL {url}")

        client = MagicMock()
        client.get.side_effect = get
        return client, calls

    def _sync(self, conn, client):
        def fetcher(_client, target_date, **kwargs):
            return fetch_pubmed(client, target_date, **kwargs)

        return sync(
            conn,
            sources=["pubmed"],
            date_from=self._DAY,
            date_to=self._DAY,
            _fetcher_override={"pubmed": fetcher},
        )

    @patch("bmlib.publications.fetchers.pubmed.time.sleep", lambda *_: None)
    @patch("bmlib.publications.fetchers.pubmed.EFETCH_PAGE_SIZE", 2)
    @patch("bmlib.publications.fetchers.pubmed.EFETCH_MAX_RETRIEVABLE", 2)
    def test_a_day_broken_mid_walk_resumes_without_refetching_its_stored_parts(self):
        distribution = {date(2023, 6, 1) + timedelta(days=i): 2 for i in range(4)}
        conn = _fresh_conn()

        # Run 1: the last part's EFetch is refused, so the day fails with the
        # earlier parts stored and checkpointed.
        broken, first_calls = self._client(distribution, break_part=max(distribution))
        report = self._sync(conn, broken)

        assert report.errors, "setup: the first run must fail the day"
        stored = _load_day_parts(conn, "pubmed", self._DAY)
        assert stored, "setup: the parts that finished must be checkpointed"
        assert (
            fetch_scalar(
                conn,
                "SELECT status FROM download_days WHERE source = ? AND date = ?",
                ("pubmed", self._DAY.isoformat()),
            )
            == "failed"
        )

        # Run 2: the same day, nothing broken. The keys the planner builds must
        # match the keys the first run wrote, or every part is walked again.
        whole, second_calls = self._client(distribution)
        report = self._sync(conn, whole)

        assert report.errors == []
        assert (
            fetch_scalar(
                conn,
                "SELECT status FROM download_days WHERE source = ? AND date = ?",
                ("pubmed", self._DAY.isoformat()),
            )
            == "completed"
        )
        assert second_calls["efetch"] < first_calls["efetch"], (
            "the second run re-fetched everything: the planner's part keys did not"
            " match the ones stored, so resume degraded to a full re-fetch"
        )
        # The day completed, so its part rows are gone.
        assert _load_day_parts(conn, "pubmed", self._DAY) == {}
        # The fixture article carries one PMID, so the eight delivered records
        # dedupe to a single row. What matters here is the day's own count,
        # which covers the parts the *first* run stored as well as this one's
        # — the credit that stops a day fetched across two runs from being
        # recorded as holding only the second run's share.
        assert (
            fetch_scalar(
                conn,
                "SELECT record_count FROM download_days WHERE source = ? AND date = ?",
                ("pubmed", self._DAY.isoformat()),
            )
            == 8
        )


class TestADayTheSourceFillsLateIsRevisitedUntilItSettles:
    """#325 — bioRxiv's ``/pubs`` files a record under its publication's date
    and learns of the publication weeks later.

    Measured 2026-09-27 as one snapshot: the bioRxiv week just ended held 1
    record, and every week six or more weeks old a steady ~500. Under #95's
    boundary alone a day
    fetched the morning after is durable, and ``sync()``'s default window
    ``[yesterday, today]`` has moved past it by the next run — so every day
    would be stored nearly empty and never looked at again.
    """

    _SETTLE = 90

    @staticmethod
    def _at(day, days_after, clock):
        """An aware UTC timestamp *days_after* *day*, at *clock*."""
        return f"{(day + timedelta(days=days_after)).isoformat()}T{clock}+00:00"

    def test_the_boundary_moves_by_the_settle_period(self):
        day = date(2024, 6, 15)

        assert not _day_was_over_when_fetched(
            "s", day, "2024-06-16T12:00:00+00:00", settle_days=self._SETTLE
        )
        assert not _day_was_over_when_fetched(
            "s", day, "2024-09-14T11:59:59+00:00", settle_days=self._SETTLE
        )
        # D+1 12:00 UTC, ninety days on: inclusive, as the #95 boundary is.
        assert _day_was_over_when_fetched(
            "s", day, "2024-09-14T12:00:00+00:00", settle_days=self._SETTLE
        )

    def test_a_day_in_the_window_fetched_before_it_settled_is_offered(self):
        conn = _fresh_conn()
        day = date(2024, 6, 15)
        _insert_download_day(conn, "s", day, downloaded_at="2024-06-20T00:00:00+00:00")

        assert _days_needing_fetch(
            conn, "s", date_from=day, date_to=day, settle_days=self._SETTLE
        ) == [day]
        # Negative control: the same row is durable for a source settling at once.
        assert _days_needing_fetch(conn, "s", date_from=day, date_to=day) == []

    def test_an_unsettled_day_outside_the_window_is_offered(self):
        """The case the boundary alone cannot reach: the window moved on."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=10)
        _insert_download_day(conn, "s", early, downloaded_at=self._at(early, 1, "13:00:00"))

        needed = _days_needing_fetch(
            conn,
            "s",
            date_from=today - timedelta(days=1),
            date_to=today,
            settle_days=self._SETTLE,
        )

        assert needed == [early, today - timedelta(days=1), today]

    def test_an_unsettled_day_is_offered_however_old_it_is(self):
        """No floor: a cron stopped for a season must not strand its last days."""
        conn = _fresh_conn()
        today = date.today()
        old = today - timedelta(days=400)
        _insert_download_day(conn, "s", old, downloaded_at=self._at(old, 2, "00:00:00"))

        assert _days_needing_fetch(
            conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
        ) == [old, today]

    def test_a_settled_day_outside_the_window_is_not_offered(self):
        conn = _fresh_conn()
        today = date.today()
        old = today - timedelta(days=400)
        _insert_download_day(conn, "s", old, downloaded_at=self._at(old, 100, "00:00:00"))

        assert _days_needing_fetch(
            conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
        ) == [today]

    def test_a_source_settling_at_once_ignores_rows_outside_the_window(self):
        """PubMed and OpenAlex are unchanged: the window alone decides for them."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=10)
        _insert_download_day(conn, "s", early, downloaded_at=self._at(early, 0, "09:00:00"))

        assert _days_needing_fetch(conn, "s", date_from=today, date_to=today) == [today]

    @pytest.mark.parametrize("status", ["failed", "in_progress"])
    def test_a_day_that_did_not_complete_outside_the_window_is_offered(self, status):
        """Rule 5 fetches these days, so it owns their retries (PR #343's review).

        A revisit that fails overwrites the completed row with ``failed``; a
        rule selecting completed rows alone then never offered the day again.
        Any status but ``completed`` counts, rule 2's allowlist.
        """
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=200)
        _insert_download_day(
            conn, "s", early, status=status, downloaded_at=self._at(early, 150, "00:00:00")
        )

        assert _days_needing_fetch(
            conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
        ) == [early, today]

    def test_a_failed_day_outside_the_window_is_left_to_the_window_when_nothing_settles(self):
        """PubMed and OpenAlex are unchanged: rule 5 does not run for them."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=10)
        _insert_download_day(
            conn,
            "s",
            early,
            status="failed",
            downloaded_at=self._at(early, 1, "13:00:00"),
        )

        assert _days_needing_fetch(conn, "s", date_from=today, date_to=today) == [today]

    @pytest.mark.parametrize("failure", ["returns failed", "raises"])
    def test_a_revisit_that_fails_does_not_strand_the_day(self, failure):
        """The review's reproduction: run 1 completes early, run 2's revisit
        fails, and run 3 must still offer the day."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=10)
        fetched: list[date] = []
        fail_once = [True]

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            fetched.append(target_date)
            if target_date == early and len([d for d in fetched if d == early]) == 2:
                fail_once[0] = False
                if failure == "raises":
                    raise RuntimeError("503 from /pubs")
                return FetchResult(
                    source="biorxiv",
                    date=early.isoformat(),
                    record_count=0,
                    status="failed",
                    error="HTTPStatusError: 503",
                )
            return FetchResult(
                source="biorxiv", date=target_date.isoformat(), record_count=0, status="completed"
            )

        for window in (early, today, today):
            sync(
                conn,
                sources=["biorxiv"],
                date_from=window,
                date_to=window,
                _fetcher_override={"biorxiv": fetcher},
            )

        assert not fail_once[0], "the revisit never failed, so the test proved nothing"
        assert fetched == [early, early, today, early, today]

    def test_an_unsettled_day_after_the_window_is_offered(self):
        """A backfill window in the past still revisits a recent unsettled day."""
        conn = _fresh_conn()
        today = date.today()
        recent = today - timedelta(days=5)
        _insert_download_day(conn, "s", recent, downloaded_at=self._at(recent, 1, "13:00:00"))
        backfill = date(2020, 1, 1)

        assert _days_needing_fetch(
            conn, "s", date_from=backfill, date_to=backfill, settle_days=self._SETTLE
        ) == [backfill, recent]

    def test_rows_outside_the_window_are_sorted_among_the_windows_days(self):
        conn = _fresh_conn()
        today = date.today()
        a, b, c = (today - timedelta(days=n) for n in (300, 40, 10))
        _insert_download_day(conn, "s", a, downloaded_at=self._at(a, 200, "00:00:00"))  # settled
        _insert_download_day(conn, "s", b, downloaded_at=self._at(b, 1, "13:00:00"))
        _insert_download_day(conn, "s", c, downloaded_at=self._at(c, 1, "13:00:00"))

        assert _days_needing_fetch(
            conn,
            "s",
            date_from=today - timedelta(days=20),
            date_to=today - timedelta(days=20),
            settle_days=self._SETTLE,
        ) == [b, today - timedelta(days=20), c]

    def test_a_revisit_settles_the_day_and_it_is_not_offered_again(self):
        """The loop closes: the fetch that settles a day is its last."""
        conn = _fresh_conn()
        today = date.today()
        old = today - timedelta(days=200)
        _insert_download_day(conn, "biorxiv", old, downloaded_at=self._at(old, 1, "13:00:00"))
        fetched: list[date] = []

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            fetched.append(target_date)
            return FetchResult(
                source="biorxiv", date=target_date.isoformat(), record_count=0, status="completed"
            )

        # A window already stored settled, so only rule 5 can offer anything.
        settled = today - timedelta(days=150)
        _insert_download_day(
            conn, "biorxiv", settled, downloaded_at=self._at(settled, 100, "00:00:00")
        )
        for _ in range(2):
            sync(
                conn,
                sources=["biorxiv"],
                date_from=settled,
                date_to=settled,
                _fetcher_override={"biorxiv": fetcher},
            )

        # Fetched now, two hundred days after it ended: settled by that fetch.
        assert fetched == [old]

    def test_a_stored_day_near_the_end_of_the_calendar_does_not_overflow(self):
        """The review's reproduction: ``sync()`` accepts ``date_to`` of
        9999-12-30, and adding the settle period to it used to raise
        ``OverflowError`` out of day selection on every later run."""
        conn = _fresh_conn()
        far = date(9999, 12, 30)

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            return FetchResult(
                source="biorxiv", date=target_date.isoformat(), record_count=0, status="completed"
            )

        sync(
            conn,
            sources=["biorxiv"],
            date_from=far,
            date_to=far,
            _fetcher_override={"biorxiv": fetcher},
        )
        today = date.today()
        report = sync(
            conn,
            sources=["biorxiv"],
            date_from=today,
            date_to=today,
            _fetcher_override={"biorxiv": fetcher},
        )

        assert report.days_processed == 2  # today, and the far day, unsettled

    def test_a_row_dated_the_last_day_of_the_calendar_is_skipped_and_named(self, caplog):
        """No ``datetime`` represents the end of ``date.max``, so it cannot be
        judged or fetched; an external writer is the only way to store it."""
        conn = _fresh_conn()
        today = date.today()
        _insert_download_day(conn, "s", date.max, downloaded_at="2024-06-16T00:00:00+00:00")

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            needed = _days_needing_fetch(
                conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
            )

        assert needed == [today]
        assert any("'9999-12-31'" in r.getMessage() for r in caplog.records)

    def test_recheck_days_still_applies_to_a_settled_day_in_the_window(self):
        conn = _fresh_conn()
        today = date.today()
        old = today - timedelta(days=300)
        stale = (today - timedelta(days=30)).isoformat() + "T00:00:00+00:00"
        _insert_download_day(
            conn, "s", old, downloaded_at=self._at(old, 200, "00:00:00"), last_verified_at=stale
        )

        assert (
            _days_needing_fetch(conn, "s", date_from=old, date_to=old, settle_days=self._SETTLE)
            == []
        )
        assert _days_needing_fetch(
            conn, "s", date_from=old, date_to=old, recheck_days=7, settle_days=self._SETTLE
        ) == [old]

    def test_only_rows_that_exist_are_revisited(self):
        """The window still decides which days a caller asked for."""
        conn = _fresh_conn()
        today = date.today()

        assert _days_needing_fetch(
            conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
        ) == [today]

    def test_an_empty_window_still_revisits_unsettled_days(self):
        """What incremental sync passes once caught up: ``date_from > date_to``."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=3)
        _insert_download_day(conn, "s", early, downloaded_at=self._at(early, 1, "13:00:00"))

        assert _days_needing_fetch(
            conn,
            "s",
            date_from=today + timedelta(days=1),
            date_to=today,
            settle_days=self._SETTLE,
        ) == [early]

    def test_a_row_whose_date_cannot_be_read_is_skipped_and_named(self, caplog):
        conn = _fresh_conn()
        today = date.today()
        execute(
            conn,
            "INSERT INTO download_days (source, date, status, record_count, downloaded_at,"
            " last_verified_at) VALUES (?, ?, ?, ?, ?, ?)",
            ("s", "not-a-date", "completed", 1, "2024-06-16T00:00:00+00:00", None),
        )
        conn.commit()

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            needed = _days_needing_fetch(
                conn, "s", date_from=today, date_to=today, settle_days=self._SETTLE
            )

        assert needed == [today]
        assert any(
            "unusable date" in r.getMessage() and "'not-a-date'" in r.getMessage()
            for r in caplog.records
        )

    def test_sync_reads_the_settle_period_from_the_descriptor(self):
        """End to end: a bioRxiv day left behind by the window is fetched again."""
        conn = _fresh_conn()
        today = date.today()
        early = today - timedelta(days=10)
        _insert_download_day(
            conn,
            "biorxiv",
            early,
            downloaded_at=self._at(early, 1, "13:00:00"),
        )
        fetched: list[date] = []

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            fetched.append(target_date)
            return FetchResult(
                source="biorxiv", date=target_date.isoformat(), record_count=0, status="completed"
            )

        sync(
            conn,
            sources=["biorxiv"],
            date_from=today,
            date_to=today,
            _fetcher_override={"biorxiv": fetcher},
        )

        assert fetched == [early, today]

    def test_the_built_in_preprint_sources_declare_ninety_days(self):
        assert _source_settle_days("biorxiv") == 90
        assert _source_settle_days("medrxiv") == 90
        assert _source_settle_days("pubmed") == 0
        assert _source_settle_days("openalex") == 0

    def test_an_unregistered_source_settles_at_once(self):
        assert _source_settle_days("no-such-source") == 0
        assert _source_recheck_age_percent("no-such-source") == 0

    def test_a_descriptor_mutated_to_an_unusable_value_skips_its_source_loudly(self):
        """Registration checked it, but ``get_source`` hands out the live object.

        A negative value would raise nothing and move #95's boundary earlier;
        a non-integer would raise out of day selection and lose the report.
        """
        conn = _fresh_conn()
        today = date.today()
        descriptor = get_source("biorxiv")[0]
        fetched: list[str] = []

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            fetched.append(target_date.isoformat())
            return FetchResult(
                source="pubmed", date=target_date.isoformat(), record_count=0, status="completed"
            )

        original = descriptor.settle_days
        descriptor.settle_days = -1
        try:
            report = sync(
                conn,
                sources=["biorxiv", "pubmed"],
                date_from=today,
                date_to=today,
                _fetcher_override={"biorxiv": fetcher, "pubmed": fetcher},
            )
        finally:
            descriptor.settle_days = original

        assert any(
            e.startswith("biorxiv: no day selected:") and "settle_days=-1" in e
            for e in report.errors
        )
        assert fetched == [today.isoformat()]  # pubmed only


class TestASettledDayIsFetchedAgainAsItAges:
    """#858: records start matching a Europe PMC search long after a day settled.

    Open access granted later, a publication type added by later indexing, a full
    text dated on a day a year old: no settle period covers them, so a completed
    day is due again once its age has grown by a declared share since its last
    fetch. Ages count from noon UTC after the day.
    """

    _SETTLE = 3
    _PERCENT = 50

    def _needed(self, conn, day, **kwargs):
        today = date.today()
        return day in _days_needing_fetch(
            conn,
            "s",
            **{
                "date_from": today,
                "date_to": today,
                "settle_days": self._SETTLE,
                "recheck_age_percent": self._PERCENT,
                **kwargs,
            },
        )

    @staticmethod
    def _store(conn, *, fetched_at_age, age, name="s"):
        """Store a day now *age* days past its end, last fetched at *fetched_at_age*."""
        now = datetime.now(tz=UTC)
        day = (now - timedelta(days=age)).date() - timedelta(days=1)
        ended = datetime(day.year, day.month, day.day, 12, tzinfo=UTC) + timedelta(days=1)
        fetched = ended + timedelta(days=fetched_at_age)
        _insert_download_day(
            conn,
            name,
            day,
            downloaded_at=fetched.isoformat(),
            last_verified_at=fetched.isoformat(),
        )
        return day

    # A day's age is its whole days give or take one, so each case stays clear of the
    # boundary; the oracle's `recheck-age/*` cases pin it to the second.
    @pytest.mark.parametrize(
        ("fetched_at_age", "age", "due"),
        [(4, 10, True), (10, 12, False), (200, 290, False), (200, 310, True)],
    )
    def test_a_day_is_due_once_it_is_half_as_old_again(self, fetched_at_age, age, due):
        conn = _fresh_conn()
        day = self._store(conn, fetched_at_age=fetched_at_age, age=age)

        assert self._needed(conn, day) is due
        # The same answer when the window covers the day.
        assert self._needed(conn, day, date_from=day, date_to=day) is due

    def test_a_source_declaring_none_leaves_a_settled_day_alone(self):
        conn = _fresh_conn()
        day = self._store(conn, fetched_at_age=4, age=400)

        assert not self._needed(conn, day, recheck_age_percent=0)
        assert not self._needed(conn, day, recheck_age_percent=0, date_from=day, date_to=day)

    def test_a_day_with_no_row_outside_the_window_is_not_invented(self):
        """The window still decides which days were ever asked for."""
        today = date.today()

        assert _days_needing_fetch(
            _fresh_conn(),
            "s",
            date_from=today,
            date_to=today,
            settle_days=self._SETTLE,
            recheck_age_percent=self._PERCENT,
        ) == [today]

    def test_recheck_days_still_offers_a_day_that_is_not_due_by_age(self):
        conn = _fresh_conn()
        day = self._store(conn, fetched_at_age=200, age=230)

        assert not self._needed(conn, day, date_from=day, date_to=day)
        assert self._needed(conn, day, date_from=day, date_to=day, recheck_days=7)

    def test_sync_reads_it_from_the_descriptor_and_a_re_fetch_settles_it(self):
        """End to end: a daily run picks the old day up once, then leaves it."""
        conn = _fresh_conn()
        config = {"europepmc": {"query": "OPEN_ACCESS:Y"}}
        ledger = _ledger_name("europepmc", config["europepmc"])
        day = self._store(conn, fetched_at_age=10, age=100, name=ledger)
        today = date.today()
        fetched: list[date] = []

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            fetched.append(target_date)
            return FetchResult(
                source="europepmc", date=target_date.isoformat(), record_count=0, status="completed"
            )

        for _ in range(2):
            sync(
                conn,
                sources=["europepmc"],
                date_from=today,
                date_to=today,
                source_configs=config,
                _fetcher_override={"europepmc": fetcher},
            )

        assert fetched == [day, today, today]

    def test_only_europe_pmc_declares_it(self):
        assert {d.name: d.recheck_age_percent for d in list_sources() if d.recheck_age_percent} == {
            "europepmc": 50
        }


class TestAReFetchNeverSettlesADayOnAWeakerCount:
    """#346 — a re-fetch's lower count used to replace a higher one, unasked.

    The maintainer chose (2026-10-06), and chose again once PR review had
    found the first cut refusing every upgraded preprint day for ever: a
    completed re-fetch storing fewer than ``SHORTFALL_FAILURE_RATIO`` of
    ``peak_count`` — the most any fetch of the day stored — **fails** while
    the stored row is not yet final and the day is inside its refusal window
    (``settle_days`` + ``_REFUSAL_GRACE_DAYS``); any other completed fetch
    below the count the day was last *recorded* at completes with a note —
    a completed row's own count, or the peak where the row is failed. A row
    with no peak (written by an earlier bmlib) is held to nothing for a
    source declaring ``settle_days``, and to its own count otherwise (#446). The
    issue's scenario is the first test: a bioRxiv day holding
    105 records, revisited by the fetch that settles it while ``/pubs``
    serves its quiet-day body.
    """

    _DAY = date.today() - timedelta(days=100)  # inside bioRxiv's 120-day window

    @staticmethod
    def _at(day, days_after):
        """An aware UTC timestamp *days_after* *day*, at midnight."""
        return f"{(day + timedelta(days=days_after)).isoformat()}T00:00:00+00:00"

    @staticmethod
    def _stale():
        return (date.today() - timedelta(days=30)).isoformat() + "T00:00:00+00:00"

    @staticmethod
    def _storing(count, *, status="completed", source="biorxiv", raises=False, note=None):
        """A fetcher that stores *count* distinct records and returns *status*."""

        def fetcher(client, target_date, *, on_record, on_progress=None, **kwargs):
            for n in range(count):
                on_record(FetchedRecord(title=f"P{n}", pmid=str(100_000 + n), source=source))
            if raises:
                raise RuntimeError("503 from the source")
            return FetchResult(
                source=source,
                date=target_date.isoformat(),
                record_count=count,
                status=status,
                error=None if status == "completed" else "fetch failed",
                note=note,
            )

        return fetcher

    def _sync(self, conn, fetcher, *, source="biorxiv", day=None, recheck_days=0):
        day = day or self._DAY
        return sync(
            conn,
            sources=[source],
            date_from=day,
            date_to=day,
            recheck_days=recheck_days,
            _fetcher_override={source: fetcher},
        )

    @staticmethod
    def _row(conn, source="biorxiv"):
        return fetch_one(
            conn,
            "SELECT status, record_count, peak_count FROM download_days WHERE source = ?",
            (source,),
        )

    def _stored(self, conn, count=105, *, source="biorxiv", day=None, status="completed", **kw):
        """A row an earlier fetch of this version wrote: peak and count alike.

        Fetched fifty days after its day by default, which is unsettled for a
        preprint source and final for one settling at once.
        """
        day = day or self._DAY
        kw.setdefault("downloaded_at", self._at(day, 50))
        _insert_download_day(
            conn, source, day, status=status, record_count=count, peak_count=count, **kw
        )

    # -- the issue's scenario ------------------------------------------------

    def test_the_settling_fetch_of_an_empty_body_fails_and_keeps_the_peak(self, caplog):
        conn = _fresh_conn()
        self._stored(conn)

        with caplog.at_level("ERROR", logger="bmlib.publications.sync"):
            report = self._sync(conn, self._storing(0))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 105)
        assert report.errors == [
            f"biorxiv/{self._DAY.isoformat()}: stored 0 record(s) where an earlier fetch of"
            " this unfinished day stored 105 — below the 50% floor, so the day is recorded"
            " as failed, for up to 120 days after it ended. Delete this day's download_days"
            " row if the day really shrank"
        ]
        assert report.notes == []
        assert report.errors[0] in caplog.messages

    def test_the_refused_day_is_offered_again(self):
        conn = _fresh_conn()
        self._stored(conn)
        self._sync(conn, self._storing(0))

        assert _days_needing_fetch(
            conn, "biorxiv", date_from=self._DAY, date_to=self._DAY, settle_days=90
        ) == [self._DAY]

    def test_a_second_incident_is_held_to_the_same_peak(self):
        """The refused row's own 0 is not the baseline: the next quiet-day
        body would otherwise compare 0 with 0 and settle the day on it."""
        conn = _fresh_conn()
        self._stored(conn)

        self._sync(conn, self._storing(0))
        report = self._sync(conn, self._storing(0))

        assert len(report.errors) == 1
        assert self._row(conn)["status"] == "failed"
        assert self._row(conn)["peak_count"] == 105

    def test_the_source_recovering_settles_the_day(self):
        conn = _fresh_conn()
        self._stored(conn)
        self._sync(conn, self._storing(0))

        report = self._sync(conn, self._storing(110))

        assert report.errors == [] and report.notes == []
        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 110, 110)
        assert (
            _days_needing_fetch(
                conn, "biorxiv", date_from=self._DAY, date_to=self._DAY, settle_days=90
            )
            == []
        )

    def test_a_run_of_small_shrinks_is_held_to_the_peak(self):
        """The review's ratchet: each step above half of the one before, so a
        baseline that is the latest count lets 105 erode to 1 on notes."""
        conn = _fresh_conn()
        # Inside the settle period, where a revisit leaves the day unfinished;
        # at D+100 the first fetch would settle it and nothing would follow.
        day = date.today() - timedelta(days=40)
        self._stored(conn, day=day, downloaded_at=self._at(day, 10))

        first = self._sync(conn, self._storing(60), day=day)
        second = self._sync(conn, self._storing(50), day=day)

        assert first.errors == [] and len(first.notes) == 1
        assert self._row(conn)["status"] == "failed"  # 50 >= 30, but 50 < 52.5
        assert len(second.errors) == 1 and "stored 105" in second.errors[0]

    # -- the boundary of the floor ---------------------------------------------

    def test_a_shrink_to_exactly_half_completes_with_a_note(self, caplog):
        conn = _fresh_conn()
        self._stored(conn, 10)

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(conn, self._storing(5))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 5, 10)
        assert report.errors == []
        assert report.notes == [
            f"biorxiv/{self._DAY.isoformat()}: stored 5 record(s) where an earlier fetch"
            " stored 10; recording the lower count"
        ]
        assert [r.levelname for r in caplog.records if r.getMessage() == report.notes[0]] == [
            "WARNING"
        ]

    def test_a_shrink_just_below_half_fails(self):
        conn = _fresh_conn()
        self._stored(conn, 10)

        report = self._sync(conn, self._storing(4))

        assert self._row(conn)["status"] == "failed"
        assert len(report.errors) == 1 and "stored 4 record(s)" in report.errors[0]

    def test_one_record_going_to_none_fails(self):
        conn = _fresh_conn()
        self._stored(conn, 1)

        self._sync(conn, self._storing(0))

        assert self._row(conn)["status"] == "failed"

    def test_a_day_that_grew_raises_its_peak_and_carries_no_note(self):
        conn = _fresh_conn()
        self._stored(conn, 10)

        report = self._sync(conn, self._storing(20))

        assert report.errors == [] and report.notes == []
        assert self._row(conn)["peak_count"] == 20

    def test_an_unchanged_count_carries_no_note(self):
        conn = _fresh_conn()
        self._stored(conn, 10)

        report = self._sync(conn, self._storing(10))

        assert report.errors == [] and report.notes == []

    def test_a_day_stored_empty_has_nothing_to_shrink_from(self):
        conn = _fresh_conn()
        self._stored(conn, 0)

        report = self._sync(conn, self._storing(0))

        assert report.errors == [] and report.notes == []
        assert self._row(conn)["status"] == "completed"

    # -- the refusal window ------------------------------------------------------

    def test_past_its_window_an_unfinished_day_completes_with_a_note(self):
        """The window is what stops a genuine shrink being refused for ever,
        a failed preprint row being re-offered on every run."""
        conn = _fresh_conn()
        old = date.today() - timedelta(days=200)
        self._stored(conn, day=old, status="failed")

        report = self._sync(conn, self._storing(0), day=old)

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 0, 105)
        assert report.errors == []
        assert report.notes == [
            f"biorxiv/{old.isoformat()}: stored 0 record(s) where an earlier fetch stored"
            " 105; recording the lower count, the day being past its 120-day refusal"
            " window"
        ]

    @pytest.mark.parametrize(
        ("past_the_end", "refused"),
        [(timedelta(seconds=-1), True), (timedelta(0), False)],
        ids=["one-second-inside", "at-the-end"],
    )
    def test_the_window_ends_settle_plus_grace_after_the_day_ended(self, past_the_end, refused):
        day = date(2024, 6, 15)
        ended = datetime(2024, 6, 16, 12, tzinfo=UTC)
        now = ended + timedelta(days=90 + _REFUSAL_GRACE_DAYS) + past_the_end
        stored = {
            "status": "failed",
            "record_count": 0,
            "downloaded_at": ended.isoformat(),
            "peak_count": 105,
        }
        outcome = _DayOutcome(status="completed", errors=[], notes=[])

        held = _judge_against_peak("biorxiv", day, outcome, 0, stored, 90, now)

        assert (held.outcome.status == "failed") is refused

    def test_the_grace_is_thirty_days(self):
        assert _REFUSAL_GRACE_DAYS == 30

    # -- which stored rows are not yet final -----------------------------------

    def test_a_failed_row_is_not_final_however_late_it_was_fetched(self):
        """Its fetch time alone would call it settled; its status says the
        fetch did not finish."""
        conn = _fresh_conn()
        self._stored(conn, status="failed", downloaded_at=self._at(self._DAY, 95))

        report = self._sync(conn, self._storing(0))

        assert self._row(conn)["status"] == "failed"
        assert len(report.errors) == 1 and report.notes == []

    def test_a_stored_status_outside_the_vocabulary_is_not_final(self):
        """An allowlist, as everywhere `download_days.status` is read."""
        conn = _fresh_conn()
        self._stored(conn, status="weird", downloaded_at=self._at(self._DAY, 95))

        report = self._sync(conn, self._storing(0))

        assert self._row(conn)["status"] == "failed"
        assert len(report.errors) == 1

    def test_a_day_captured_before_it_was_over_is_not_final(self):
        """#95's boundary is the same transition for a source settling at once."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=5)
        self._stored(conn, source="test_source", day=day, downloaded_at=self._at(day, 0))

        report = self._sync(
            conn, self._storing(0, source="test_source"), source="test_source", day=day
        )

        assert self._row(conn, "test_source")["status"] == "failed"
        assert len(report.errors) == 1 and "up to 30 days" in report.errors[0]

    def test_a_recheck_of_a_final_day_records_the_lower_count_with_a_note(self, caplog):
        """A day already durable can genuinely shrink — a record deleted or
        merged upstream — so a recheck says so rather than retrying."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        self._stored(
            conn,
            source="test_source",
            day=day,
            downloaded_at=self._at(day, 2),
            last_verified_at=self._stale(),
        )

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(
                conn,
                self._storing(0, source="test_source"),
                source="test_source",
                day=day,
                recheck_days=7,
            )

        row = self._row(conn, "test_source")
        assert (row["status"], row["record_count"]) == ("completed", 0)
        assert report.errors == []
        assert report.notes == [
            f"test_source/{day.isoformat()}: stored 0 record(s) where an earlier fetch"
            " stored 105; recording the lower count, the day being already final"
        ]
        assert report.notes[0] in caplog.messages

    def test_the_settle_period_is_what_makes_a_row_unfinished(self):
        """One row, two sources: final for one settling at once, unfinished for
        a preprint source, so only the second refuses."""
        day = date.today() - timedelta(days=20)
        results = {}
        for source in ("test_source", "biorxiv"):
            conn = _fresh_conn()
            self._stored(
                conn,
                source=source,
                day=day,
                downloaded_at=self._at(day, 5),
                last_verified_at=self._stale(),
            )
            self._sync(
                conn, self._storing(0, source=source), source=source, day=day, recheck_days=7
            )
            results[source] = self._row(conn, source)["status"]

        assert results == {"test_source": "completed", "biorxiv": "failed"}

    def test_a_row_of_another_source_on_the_same_day_is_not_a_baseline(self):
        conn = _fresh_conn()
        self._stored(conn, 1000, source="pubmed")

        report = self._sync(conn, self._storing(0))

        assert report.errors == []
        assert self._row(conn)["status"] == "completed"

    # -- what a failed fetch writes ----------------------------------------------

    @pytest.mark.parametrize("raises", [False, True], ids=["returned", "raised"])
    def test_a_failed_fetch_writes_its_own_count_and_keeps_the_peak(self, raises):
        conn = _fresh_conn()
        self._stored(conn)

        report = self._sync(conn, self._storing(3, status="failed", raises=raises))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 3, 105)
        # The fetch's own failure only: a failed fetch is not judged as a shrink.
        assert len(report.errors) == 1 and "stored 3" not in report.errors[0]

    def test_a_failed_recheck_of_a_final_day_holds_the_next_fetch(self):
        """Once the row is ``failed`` it is no longer final."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        self._stored(
            conn,
            source="test_source",
            day=day,
            downloaded_at=self._at(day, 2),
            last_verified_at=self._stale(),
        )
        source = "test_source"

        self._sync(
            conn,
            self._storing(3, status="failed", source=source),
            source=source,
            day=day,
            recheck_days=7,
        )
        report = self._sync(conn, self._storing(0, source=source), source=source, day=day)

        row = self._row(conn, source)
        assert (row["status"], row["peak_count"]) == ("failed", 105)
        assert len(report.errors) == 1

    def test_a_failed_fetch_with_nothing_stored_before_starts_the_peak(self):
        conn = _fresh_conn()

        self._sync(conn, self._storing(3, status="failed"))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 3, 3)

    def test_a_failed_fetch_that_stored_more_raises_the_peak(self):
        conn = _fresh_conn()
        self._stored(conn, 2)

        self._sync(conn, self._storing(3, status="failed"))

        assert self._row(conn)["peak_count"] == 3

    # -- notes -----------------------------------------------------------------

    def test_a_refused_day_drops_the_fetchers_own_note(self):
        """A note on a failed day describes a walk about to be retried."""
        conn = _fresh_conn()
        self._stored(conn)

        report = self._sync(conn, self._storing(0, note="delivered 0 of 1 records"))

        assert self._row(conn)["status"] == "failed"
        assert report.notes == []

    def test_a_completed_shrink_keeps_the_fetchers_own_note(self):
        conn = _fresh_conn()
        self._stored(conn, 10)

        report = self._sync(conn, self._storing(6, note="delivered 6 of 7 records"))

        assert len(report.notes) == 2
        assert "delivered 6 of 7 records" in report.notes[0]
        assert "where an earlier fetch stored 10" in report.notes[1]

    # -- what a shrink is noted against -----------------------------------------

    def test_a_partial_recovery_after_a_refusal_is_noted_against_the_peak(self, caplog):
        """PR #445's review: the refused row stores its own 0, so judged against
        that a recovery to anything short of the peak completed with no line at
        any level, settling the day 45 below what bmlib had already seen."""
        conn = _fresh_conn()
        self._stored(conn)
        self._sync(conn, self._storing(0))

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(conn, self._storing(60))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 60, 105)
        assert report.errors == []
        assert report.notes == [
            f"biorxiv/{self._DAY.isoformat()}: stored 60 record(s) where an earlier fetch"
            " stored 105; recording the lower count"
        ]
        assert report.notes[0] in caplog.messages

    def test_a_partial_recovery_after_a_failed_fetch_is_noted_against_the_peak(self):
        """A failed fetch's count is a partial page, not what the day was
        recorded at, so it is no baseline either."""
        conn = _fresh_conn()
        self._stored(conn)
        self._sync(conn, self._storing(3, status="failed"))

        report = self._sync(conn, self._storing(70))

        assert report.notes == [
            f"biorxiv/{self._DAY.isoformat()}: stored 70 record(s) where an earlier fetch"
            " stored 105; recording the lower count"
        ]

    def test_a_recorded_shrink_is_noted_once(self):
        """A completed row's own count is the baseline, so a day recorded lower
        is not noted again by every later fetch at that count."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=40)  # unsettled, so every run revisits it
        self._stored(conn, day=day, downloaded_at=self._at(day, 10))

        first = self._sync(conn, self._storing(60), day=day)
        second = self._sync(conn, self._storing(60), day=day)

        assert len(first.notes) == 1
        assert second.errors == [] and second.notes == []
        assert self._row(conn)["peak_count"] == 105

    def test_a_note_below_the_floor_names_the_peak(self):
        """Below the floor the note explains why the count was not refused,
        and that is a statement about the peak, not about the count the day
        was last recorded at: 10 is below half of 105, not of 60."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        _insert_download_day(
            conn,
            "test_source",
            day,
            downloaded_at=self._at(day, 2),
            last_verified_at=self._stale(),
            record_count=60,
            peak_count=105,
        )

        report = self._sync(
            conn,
            self._storing(10, source="test_source"),
            source="test_source",
            day=day,
            recheck_days=7,
        )

        assert report.notes == [
            f"test_source/{day.isoformat()}: stored 10 record(s) where an earlier fetch"
            " stored 105; recording the lower count, the day being already final"
        ]

    def test_a_recheck_of_a_final_day_already_recorded_lower_carries_no_note(self):
        """Below the floor too: a final row recorded at 0 under a peak of 105
        was noted when it was recorded, and a recheck finding 0 again is no
        new shrink."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        _insert_download_day(
            conn,
            "test_source",
            day,
            downloaded_at=self._at(day, 2),
            last_verified_at=self._stale(),
            record_count=0,
            peak_count=105,
        )

        report = self._sync(
            conn,
            self._storing(0, source="test_source"),
            source="test_source",
            day=day,
            recheck_days=7,
        )

        assert report.errors == [] and report.notes == []
        row = self._row(conn, "test_source")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 0, 105)

    # -- a row with no usable peak -------------------------------------------------

    def test_a_row_an_earlier_bmlib_wrote_of_a_settling_source_is_held_to_nothing(self):
        """The upgrade the first cut broke: 0.10.0's bioRxiv counts are of
        ``/details``, which ``/pubs`` reaches 8% to 41% of, and rule
        5 revisits every such row. Measured live by PR review on 2026-10-06:
        2026-06-02 held 256 under ``/details`` and 104 under ``/pubs``."""
        conn = _fresh_conn()
        _insert_download_day(
            conn,
            "biorxiv",
            self._DAY,
            downloaded_at=self._at(self._DAY, 1),
            record_count=256,
        )

        report = self._sync(conn, self._storing(104))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 104, 104)
        assert report.errors == [] and report.notes == []

    # -- #446: a row an earlier bmlib wrote, of a source settling at once ---

    def _legacy(self, conn, count=4, *, source="pubmed", day=None, fetched_after=0, **kw):
        """A row 0.10.0 wrote: no peak. Captured before its day was over by default."""
        day = day or self._RECENT
        _insert_download_day(
            conn,
            source,
            day,
            downloaded_at=self._at(day, fetched_after),
            record_count=count,
            **kw,
        )

    _RECENT = date.today() - timedelta(days=5)  # inside a settle-0 source's 30-day window

    @pytest.mark.parametrize("status", ["completed", "failed"])
    def test_a_legacy_row_of_a_source_settling_at_once_is_held_to_its_count(self, status):
        """The issue's scenario: 0.10.0 captured a PubMed day before it was
        over, and the first run after upgrading reconciles a clean empty day.
        PubMed's old count counts what its new one counts, so it is the peak.
        A failed row's partial count is one too: a failed fetch raises the
        peak whenever it stored more, and these records are stored."""
        conn = _fresh_conn()
        self._legacy(conn, status=status)

        report = self._sync(
            conn, self._storing(0, source="pubmed"), source="pubmed", day=self._RECENT
        )

        row = self._row(conn, "pubmed")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 4)
        assert len(report.errors) == 1
        assert "where an earlier fetch of this unfinished day stored 4" in report.errors[0]

    def test_a_legacy_row_of_a_source_settling_at_once_that_grew_starts_its_peak(self):
        conn = _fresh_conn()
        self._legacy(conn)

        report = self._sync(
            conn, self._storing(6, source="pubmed"), source="pubmed", day=self._RECENT
        )

        row = self._row(conn, "pubmed")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 6, 6)
        assert report.errors == [] and report.notes == []

    def test_a_recheck_of_a_final_legacy_row_records_the_lower_count_with_a_note(self):
        """Seeded, the legacy count is held to exactly as a peak is: a final
        row completes on a genuine shrink, and says so."""
        conn = _fresh_conn()
        self._legacy(conn, source="test_source", fetched_after=2, last_verified_at=self._stale())

        report = self._sync(
            conn,
            self._storing(0, source="test_source"),
            source="test_source",
            day=self._RECENT,
            recheck_days=7,
        )

        row = self._row(conn, "test_source")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 0, 4)
        assert report.errors == []
        assert report.notes == [
            f"test_source/{self._RECENT.isoformat()}: stored 0 record(s) where an earlier"
            " fetch stored 4; recording the lower count, the day being already final"
        ]

    @pytest.mark.parametrize("stored", [None, "many", -1, 1.5], ids=repr)
    def test_an_unreadable_legacy_count_is_named_and_not_compared(self, stored, caplog):
        """No peak and no count bmlib could have written: nothing to hold to,
        and said so, as an unreadable peak is. ``NULL`` included — bmlib has
        never written one to ``record_count``."""
        conn = _fresh_conn()
        self._legacy(conn, count=stored)

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(
                conn, self._storing(0, source="pubmed"), source="pubmed", day=self._RECENT
            )

        row = self._row(conn, "pubmed")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 0, 0)
        message = (
            f"pubmed/{self._RECENT.isoformat()}: the stored record_count {stored!r} of a row"
            " with no peak_count cannot be read, so this fetch's 0 record(s) are not"
            " compared with it"
        )
        assert report.errors == [] and report.notes == [message]
        assert message in caplog.messages

    @pytest.mark.parametrize("source", ["biorxiv", "pubmed"])
    @pytest.mark.parametrize("stored", ["many", -1, 1.5], ids=repr)
    def test_an_unreadable_peak_is_named_and_not_compared(self, stored, source, caplog):
        """For a source settling at once too: #446 seeds a *missing* peak from
        the row's count, and an unreadable one must not take that route, or the
        day is refused against a count the WARNING says is not compared. Both
        rows are unfinished and inside their windows, where a seed would refuse."""
        conn = _fresh_conn()
        day, fetched_after = (self._DAY, 50) if source == "biorxiv" else (self._RECENT, 0)
        _insert_download_day(
            conn,
            source,
            day,
            downloaded_at=self._at(day, fetched_after),
            record_count=105,
            peak_count=stored,
        )

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(conn, self._storing(0, source=source), source=source, day=day)

        row = self._row(conn, source)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 0, 0)
        message = (
            f"{source}/{day.isoformat()}: the stored peak_count {stored!r} cannot be"
            " read, so this fetch's 0 record(s) are not compared with it"
        )
        assert report.errors == [] and report.notes == [message]
        assert message in caplog.messages

    def test_an_unreadable_peak_on_a_failed_fetch_leaves_no_note(self, caplog):
        """Notes are for completed days; the WARNING still names it."""
        conn = _fresh_conn()
        _insert_download_day(
            conn, "biorxiv", self._DAY, downloaded_at=self._at(self._DAY, 50), peak_count="x"
        )

        with caplog.at_level("WARNING", logger="bmlib.publications.sync"):
            report = self._sync(conn, self._storing(0, status="failed"))

        assert report.notes == []
        assert (
            f"biorxiv/{self._DAY.isoformat()}: the stored peak_count 'x' cannot be read,"
            " so this fetch's 0 record(s) are not compared with it"
        ) in caplog.messages

    def test_an_unreadable_latest_count_beside_a_readable_peak_is_judged_by_the_peak(self):
        """PR #445's review: it was passed over in silence, the one stored
        value the rule could not read and did not name. The peak is a count
        an earlier fetch did store, so the shrink is noted against it."""
        conn = _fresh_conn()
        _insert_download_day(
            conn,
            "biorxiv",
            self._DAY,
            downloaded_at=self._at(self._DAY, 50),
            record_count=None,
            peak_count=10,
        )

        report = self._sync(conn, self._storing(8))

        assert report.errors == []
        assert report.notes == [
            f"biorxiv/{self._DAY.isoformat()}: stored 8 record(s) where an earlier fetch"
            " stored 10; recording the lower count"
        ]
        assert self._row(conn)["status"] == "completed"

    def test_a_stored_fetch_time_in_the_future_is_not_final(self):
        """As day selection reads it: a fetch cannot have happened tomorrow."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        tomorrow = (datetime.now(tz=UTC) + timedelta(days=1)).isoformat()
        self._stored(conn, source="test_source", day=day, downloaded_at=tomorrow)

        report = self._sync(
            conn, self._storing(0, source="test_source"), source="test_source", day=day
        )

        assert self._row(conn, "test_source")["status"] == "failed"
        assert len(report.errors) == 1

    @pytest.mark.parametrize(
        "fetched_at",
        [b"\x00", "garbage", "2024-01-01T00:00:00"],
        ids=["not-a-string", "unparseable", "naive"],
    )
    def test_an_unreadable_fetch_time_on_a_completed_row_is_not_final(self, fetched_at):
        """PR #445's review: every unusable-timestamp test above this one
        stores no peak, so the guard was never reached. Read as final, the day
        settles at 0; compared unguarded, a naive or absent value raises out
        of ``sync()`` on every later run and costs each its report."""
        conn = _fresh_conn()
        self._stored(conn, downloaded_at=fetched_at)

        report = self._sync(conn, self._storing(0))

        row = self._row(conn)
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 105)
        assert len(report.errors) == 1 and "stored 0 record(s)" in report.errors[0]

    def test_a_fetch_time_within_the_clock_skew_tolerance_is_believed(self):
        """Two minutes ahead is host clock skew, as day selection reads it: the
        row is final, so a recheck finding fewer records notes them rather than
        refusing them."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=10)
        ahead = (datetime.now(tz=UTC) + timedelta(minutes=2)).isoformat()
        self._stored(
            conn,
            source="test_source",
            day=day,
            downloaded_at=ahead,
            last_verified_at=self._stale(),
        )

        report = self._sync(
            conn,
            self._storing(0, source="test_source"),
            source="test_source",
            day=day,
            recheck_days=7,
        )

        assert self._row(conn, "test_source")["status"] == "completed"
        assert report.errors == []
        assert len(report.notes) == 1 and report.notes[0].endswith("the day being already final")

    # -- the remedy the messages name -------------------------------------------

    def test_the_named_remedy_lets_a_day_that_really_shrank_complete(self):
        """The refusal and PubMed's zero-count guard both tell an operator to
        delete the day's row: deleting only the part rows leaves the peak, so
        the next fetch is refused again."""
        conn = _fresh_conn()
        self._stored(conn, status="failed")
        _record_day_part(
            conn, "biorxiv", self._DAY, PartCheckpoint("edat-range", "edat:a:b", 105, 105)
        )
        conn.commit()

        _clear_day_parts(conn, "biorxiv", self._DAY)
        conn.commit()
        self._sync(conn, self._storing(0))
        assert self._row(conn)["status"] == "failed"

        execute(conn, "DELETE FROM download_days WHERE source = 'biorxiv'")
        conn.commit()
        report = self._sync(conn, self._storing(0))

        assert report.errors == []
        assert self._row(conn)["status"] == "completed"

    # -- a partitioned day -----------------------------------------------------

    def test_a_refused_partitioned_day_keeps_its_parts_and_recovers(self):
        """The docstring's claim, exercised: refused with its parts kept,
        refused again with every part skipped, then re-walked once the
        source's counts move back."""
        conn = _fresh_conn()
        day = date.today() - timedelta(days=5)
        self._stored(conn, 120, source="pubmed", day=day, status="failed")
        fetch_parts = TestSyncResumesAPartitionedDay._fetcher

        def parts(size):
            return [(key, [_record(f"{key}{n}") for n in range(size)]) for key in ("a", "b")]

        walked: list[int] = []

        def counting(size):
            inner = fetch_parts(parts(size))

            def fetch(client, d, *, on_record, **kwargs):
                def record(r):
                    walked.append(1)
                    on_record(r)

                return inner(client, d, on_record=record, **kwargs)

            return fetch

        def run(size):
            return sync(
                conn,
                sources=["pubmed"],
                date_from=day,
                date_to=day,
                email="t@example.com",
                _fetcher_override={"pubmed": counting(size)},
            )

        first = run(10)
        assert self._row(conn, "pubmed")["status"] == "failed" and len(first.errors) == 1
        assert set(_load_day_parts(conn, "pubmed", day)) == {"a", "b"}

        walked.clear()
        second = run(10)
        assert walked == [] and len(second.errors) == 1

        third = run(60)
        row = self._row(conn, "pubmed")
        assert (row["status"], row["record_count"]) == ("completed", 120)
        assert third.errors == []
        assert _load_day_parts(conn, "pubmed", day) == {}
