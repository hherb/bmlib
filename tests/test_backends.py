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

"""Backend-parity tests — every one runs on SQLite and on PostgreSQL.

The publications layer used to be SQLite-only. These tests pin the behaviour
that must hold identically on both backends, plus the commit semantics other
projects depend on: a bare :func:`bmlib.db.transaction` block always commits,
and only nesting inside another block defers the commit.

PostgreSQL runs only when ``BMLIB_TEST_POSTGRESQL_DSN`` is set (see
``conftest.py``); otherwise the PostgreSQL half of each test skips.
"""

from __future__ import annotations

import io
import logging
import sys
import threading
from datetime import UTC, date, datetime, time, timedelta

import pytest

from bmlib.db import (
    TransactionModeError,
    create_tables,
    execute,
    fetch_all,
    fetch_one,
    fetch_scalar,
    is_sqlite,
    owns_commit,
    placeholder,
    table_exists,
    transaction,
    transaction_depth,
)
from bmlib.publications.models import (
    AuthorAffiliation,
    FetchedRecord,
    FetchResult,
    FullTextSource,
    Grant,
    PartCheckpoint,
    Publication,
    RetractionNature,
    RetractionNotice,
)
from bmlib.publications.retractions import (
    _UPSERT_CHUNK_ROWS,
    RetractionImport,
    _lock_retraction_notices,
    import_retraction_watch_export,
    is_retracted,
    lookup_retractions,
    store_retraction_notices,
)
from bmlib.publications.schema import ensure_schema
from bmlib.publications.storage import (
    add_fulltext_source,
    get_author_affiliations,
    get_grants,
    get_publication_by_doi,
    get_publication_by_pmid,
    store_publication,
)
from bmlib.publications.sync import (
    _day_was_over_when_fetched,
    _load_day_parts,
    _record_day_part,
    sync,
)


def _pub(**kwargs) -> Publication:
    """Build a Publication with sensible defaults for the required fields."""
    kwargs.setdefault("title", "A paper")
    kwargs.setdefault("sources", ["pubmed"])
    kwargs.setdefault("first_seen_source", "pubmed")
    return Publication(**kwargs)


def _count(conn, table: str) -> int:
    """Return the row count of *table*."""
    return fetch_scalar(conn, f"SELECT COUNT(*) FROM {table}")


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


class TestSchema:
    def test_ensure_schema_creates_all_tables(self, backend_conn):
        ensure_schema(backend_conn)

        for table in (
            "publications",
            "fulltext_sources",
            "download_days",
            "download_day_parts",
            "retraction_notices",
            "publication_grants",
            "publication_affiliations",
            "publication_record_ids",
        ):
            assert table_exists(backend_conn, table)

    def test_the_record_id_is_unique(self, backend_conn):
        # A full UNIQUE constraint, not the partial index publications uses
        # for doi/pmid: ON CONFLICT cannot infer a partial index without
        # repeating its predicate, and a retraction notice always has a
        # Record ID so there is no reason to accept a null.
        ensure_schema(backend_conn)
        ph = placeholder(backend_conn)
        columns = "(record_id, nature, reasons, created_at, updated_at)"
        values = f"({', '.join([ph] * 5)})"

        execute(
            backend_conn,
            f"INSERT INTO retraction_notices {columns} VALUES {values}",
            ("rw-1", "retraction", "[]", "2026-01-01", "2026-01-01"),
        )

        # The two drivers raise unrelated IntegrityError classes with no
        # shared base, so the expected class is selected per backend rather
        # than weakened to a bare Exception.
        if is_sqlite(backend_conn):
            import sqlite3

            expected: type[Exception] = sqlite3.IntegrityError
        else:
            import psycopg2

            expected = psycopg2.IntegrityError

        with pytest.raises(expected):
            execute(
                backend_conn,
                f"INSERT INTO retraction_notices {columns} VALUES {values}",
                ("rw-1", "retraction", "[]", "2026-01-01", "2026-01-01"),
            )

        # PostgreSQL leaves the transaction aborted after an integrity error,
        # so every later statement on this connection -- including the
        # fixture's teardown -- fails until it is rolled back.
        backend_conn.rollback()

    def test_ensure_schema_is_idempotent(self, backend_conn):
        ensure_schema(backend_conn)
        store_publication(backend_conn, _pub(doi="10.1234/a"))

        ensure_schema(backend_conn)

        assert _count(backend_conn, "publications") == 1

    def test_ensure_schema_adds_pmcid_to_an_older_database(self, backend_conn):
        """A database created before ``pmcid`` existed gains the column."""
        ensure_schema(backend_conn)
        with transaction(backend_conn):
            execute(backend_conn, "ALTER TABLE publications DROP COLUMN pmcid")

        ensure_schema(backend_conn)

        # The added column must be committed, not left pending on the
        # connection — otherwise it vanishes when the caller disconnects.
        backend_conn.rollback()
        store_publication(backend_conn, _pub(doi="10.1234/a", pmcid="PMC1"))
        assert get_publication_by_doi(backend_conn, "10.1234/a").pmcid == "PMC1"

    def test_ensure_schema_adds_the_record_id_table_to_an_older_database(self, backend_conn):
        """A 0.14.0 database gains #794's table, committed and usable."""
        ensure_schema(backend_conn)
        with transaction(backend_conn):
            execute(backend_conn, "DROP TABLE publication_record_ids")

        ensure_schema(backend_conn)

        backend_conn.rollback()
        for _ in range(2):
            store_publication(backend_conn, _pub(), record_id=("openalex", "W1"))
        assert _count(backend_conn, "publications") == 1

    def test_ensure_schema_adds_peak_count_to_an_older_database(self, backend_conn):
        """A 0.10.0 ``download_days`` gains #346's column, NULL on its rows."""
        ensure_schema(backend_conn)
        with transaction(backend_conn):
            execute(backend_conn, "ALTER TABLE download_days DROP COLUMN peak_count")
            execute(
                backend_conn,
                "INSERT INTO download_days (source, date, status, record_count, downloaded_at)"
                f" VALUES ({', '.join([placeholder(backend_conn)] * 5)})",
                ("biorxiv", "2026-06-02", "completed", 256, "2026-06-03T13:00:00+00:00"),
            )

        ensure_schema(backend_conn)

        backend_conn.rollback()
        assert fetch_scalar(backend_conn, "SELECT peak_count FROM download_days") is None

    def test_reads_survive_a_database_that_has_not_been_upgraded_yet(self, backend_conn):
        """Rows still load from a database missing a post-release column.

        Someone can upgrade bmlib and read before calling ``ensure_schema()``.
        Writes cannot survive that — the INSERT names every column — but reads
        must, or the upgrade breaks the consumer at import-and-query time.
        """
        ensure_schema(backend_conn)
        store_publication(backend_conn, _pub(doi="10.1234/a", pmcid="PMC1"))
        with transaction(backend_conn):
            execute(backend_conn, "ALTER TABLE publications DROP COLUMN pmcid")

        pub = get_publication_by_doi(backend_conn, "10.1234/a")

        assert pub is not None
        assert pub.title == "A paper"
        assert pub.pmcid is None

    def test_a_same_named_table_in_another_schema_is_not_mistaken_for_ours(self, backend_conn):
        """Regression guard: the column check must be schema-qualified.

        ``information_schema.columns`` spans every schema the user can see, so
        an unqualified lookup answers about another consumer's ``publications``
        table. One that already has ``pmcid`` would make ours look up-to-date,
        the ALTER would be skipped, and the next write would fail.
        """
        if is_sqlite(backend_conn):
            pytest.skip("SQLite has no schemas; PRAGMA is scoped to the database")

        ensure_schema(backend_conn)
        with transaction(backend_conn):
            execute(backend_conn, "ALTER TABLE publications DROP COLUMN pmcid")
            execute(backend_conn, "CREATE SCHEMA decoy")
            execute(backend_conn, "CREATE TABLE decoy.publications (id SERIAL, pmcid TEXT)")

        try:
            ensure_schema(backend_conn)
            store_publication(backend_conn, _pub(doi="10.1234/a", pmcid="PMC1"))
            assert get_publication_by_doi(backend_conn, "10.1234/a").pmcid == "PMC1"
        finally:
            with transaction(backend_conn):
                execute(backend_conn, "DROP SCHEMA IF EXISTS decoy CASCADE")


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------


class TestStorage:
    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def test_insert_then_lookup(self, backend_conn):
        result = store_publication(
            backend_conn,
            _pub(doi="10.1234/abc", pmid="111", pmcid="PMC9", abstract="Text."),
        )

        assert result == "added"
        pub = get_publication_by_doi(backend_conn, "10.1234/abc")
        assert pub.pmid == "111"
        assert pub.pmcid == "PMC9"
        assert pub.abstract == "Text."
        assert pub.id is not None

    def test_doi_is_normalised_on_store_and_lookup(self, backend_conn):
        store_publication(backend_conn, _pub(doi="https://doi.org/10.1234/AbC"))

        assert get_publication_by_doi(backend_conn, "10.1234/abc") is not None
        assert _count(backend_conn, "publications") == 1

    def test_second_source_merges_rather_than_duplicates(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1234/abc", sources=["pubmed"]))

        result = store_publication(
            backend_conn,
            _pub(doi="10.1234/abc", sources=["openalex"], first_seen_source="openalex"),
        )

        assert result == "merged"
        assert _count(backend_conn, "publications") == 1
        assert get_publication_by_doi(backend_conn, "10.1234/abc").sources == [
            "pubmed",
            "openalex",
        ]

    def test_merge_fills_nulls_without_overwriting(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1234/abc", title="First", abstract=None))

        store_publication(
            backend_conn,
            _pub(doi="10.1234/abc", title="Second", abstract="Filled in", journal="Nature"),
        )

        pub = get_publication_by_doi(backend_conn, "10.1234/abc")
        assert pub.title == "First"
        assert pub.abstract == "Filled in"
        assert pub.journal == "Nature"

    def test_open_access_latches_on(self, backend_conn):
        """Once any source reports open access, a later record cannot unset it."""
        store_publication(backend_conn, _pub(doi="10.1234/abc", is_open_access=True))

        store_publication(backend_conn, _pub(doi="10.1234/abc", is_open_access=False))

        assert get_publication_by_doi(backend_conn, "10.1234/abc").is_open_access is True

    def test_open_access_can_be_set_by_a_later_record(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1234/abc", is_open_access=False))

        store_publication(backend_conn, _pub(doi="10.1234/abc", is_open_access=True))

        assert get_publication_by_doi(backend_conn, "10.1234/abc").is_open_access is True

    def test_split_identity_is_consolidated(self, backend_conn):
        """A DOI row and a PMID row for one work collapse when a record links them."""
        store_publication(backend_conn, _pub(doi="10.1234/abc", title="By DOI"))
        store_publication(backend_conn, _pub(pmid="999", title="By PMID", journal="Cell"))
        assert _count(backend_conn, "publications") == 2

        store_publication(backend_conn, _pub(doi="10.1234/abc", pmid="999"))

        assert _count(backend_conn, "publications") == 1
        pub = get_publication_by_doi(backend_conn, "10.1234/abc")
        assert pub.pmid == "999"
        assert pub.title == "By DOI"
        assert pub.journal == "Cell"
        assert get_publication_by_pmid(backend_conn, "999").id == pub.id

    def test_consolidation_moves_fulltext_sources_and_drops_duplicates(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1234/abc"))
        store_publication(backend_conn, _pub(pmid="999"))
        keep_id = get_publication_by_doi(backend_conn, "10.1234/abc").id
        drop_id = get_publication_by_pmid(backend_conn, "999").id
        add_fulltext_source(backend_conn, keep_id, "epmc", "http://x/shared", "xml")
        add_fulltext_source(backend_conn, drop_id, "epmc", "http://x/shared", "xml")
        add_fulltext_source(backend_conn, drop_id, "epmc", "http://x/only-on-drop", "pdf")

        store_publication(backend_conn, _pub(doi="10.1234/abc", pmid="999"))

        ph = placeholder(backend_conn)
        urls = {
            row["url"]
            for row in fetch_all(
                backend_conn,
                f"SELECT url FROM fulltext_sources WHERE publication_id = {ph}",
                (keep_id,),
            )
        }
        assert urls == {"http://x/shared", "http://x/only-on-drop"}
        assert _count(backend_conn, "fulltext_sources") == 2

    def test_add_fulltext_source_reports_whether_it_inserted(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1234/abc"))
        pub_id = get_publication_by_doi(backend_conn, "10.1234/abc").id

        assert add_fulltext_source(backend_conn, pub_id, "epmc", "http://x/1", "xml") is True
        assert add_fulltext_source(backend_conn, pub_id, "epmc", "http://x/1", "xml") is False

    def test_a_version_labels_the_same_sources_unversioned_row_only(self, backend_conn):
        # /pubs stores bioRxiv's v1 PDF with no version; /details later sends
        # the same URL as version "1" (#341). Another source's row, or one
        # already labelled, is left as it stands.
        store_publication(backend_conn, _pub(doi="10.1234/abc"))
        pub_id = get_publication_by_doi(backend_conn, "10.1234/abc").id
        add_fulltext_source(backend_conn, pub_id, "medrxiv", "http://x/v1.pdf", "pdf")
        add_fulltext_source(backend_conn, pub_id, "openalex", "http://x/oa", "pdf")
        add_fulltext_source(backend_conn, pub_id, "medrxiv", "http://x/v2.pdf", "pdf", "2")

        # Each returns False: a label is not an insert.
        for url, version in [("v1.pdf", "1"), ("oa", "1"), ("v2.pdf", "3"), ("v1.pdf", None)]:
            assert not add_fulltext_source(
                backend_conn, pub_id, "medrxiv", f"http://x/{url}", "pdf", version
            )

        rows = fetch_all(
            backend_conn,
            "SELECT source, url, version FROM fulltext_sources ORDER BY url",
        )
        assert [(r["source"], r["url"], r["version"]) for r in rows] == [
            ("openalex", "http://x/oa", None),
            ("medrxiv", "http://x/v1.pdf", "1"),
            ("medrxiv", "http://x/v2.pdf", "2"),
        ]

    def test_store_publication_persists_fulltext_sources(self, backend_conn):
        store_publication(
            backend_conn,
            _pub(doi="10.1234/abc"),
            fulltext_sources=[
                FullTextSource(publication_id=0, source="epmc", url="http://x/1", format="xml")
            ],
        )

        assert _count(backend_conn, "fulltext_sources") == 1


# ---------------------------------------------------------------------------
# Transactions
# ---------------------------------------------------------------------------


class TestTransactions:
    def test_standalone_block_commits(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)

        with transaction(backend_conn):
            execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))

        backend_conn.rollback()  # a no-op if the commit really happened
        assert _count(backend_conn, "t") == 1

    def test_block_after_a_bare_query_still_commits(self, backend_conn):
        """Regression guard: a prior SELECT must not be mistaken for nesting.

        psycopg2 opens a transaction on the first statement of any kind, so
        reading the driver's transaction status here would classify this block
        as nested and silently skip its commit.
        """
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        fetch_all(backend_conn, "SELECT * FROM t")

        with transaction(backend_conn):
            execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))

        backend_conn.rollback()
        assert _count(backend_conn, "t") == 1

    def test_failure_rolls_back(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)

        with pytest.raises(RuntimeError):
            with transaction(backend_conn):
                execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))
                raise RuntimeError("boom")

        assert _count(backend_conn, "t") == 0

    def test_nested_block_defers_the_commit_to_the_outer_one(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)

        with pytest.raises(RuntimeError):
            with transaction(backend_conn):
                with transaction(backend_conn):
                    execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))
                raise RuntimeError("outer fails after the inner block finished")

        assert _count(backend_conn, "t") == 0

    def test_inner_failure_rolls_back_only_the_inner_writes(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)

        with transaction(backend_conn):
            execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("outer",))
            with pytest.raises(RuntimeError):
                with transaction(backend_conn):
                    execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("inner",))
                    raise RuntimeError("boom")

        backend_conn.rollback()
        rows = [r["v"] for r in fetch_all(backend_conn, "SELECT v FROM t")]
        assert rows == ["outer"]

    def test_depth_returns_to_zero(self, backend_conn):
        assert transaction_depth(backend_conn) == 0

        with transaction(backend_conn):
            assert transaction_depth(backend_conn) == 1
            with transaction(backend_conn):
                assert transaction_depth(backend_conn) == 2

        assert transaction_depth(backend_conn) == 0

    def test_depth_returns_to_zero_after_failure(self, backend_conn):
        with pytest.raises(RuntimeError):
            with transaction(backend_conn):
                raise RuntimeError("boom")

        assert transaction_depth(backend_conn) == 0

    def test_a_block_on_another_thread_does_not_look_like_nesting(self, backend_conn):
        """Regression guard: nesting is per call stack, not per connection.

        Counting opens by connection alone let one thread's open block make an
        unrelated outermost block on a second thread look nested — so the
        second thread opened a savepoint, never committed, and its write was
        lost with no error raised.
        """
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        started = threading.Event()
        release = threading.Event()

        def hold_a_block():
            with transaction(backend_conn):
                started.set()
                release.wait(timeout=5)

        holder = threading.Thread(target=hold_a_block)
        holder.start()
        try:
            started.wait(timeout=5)
            # This thread has no block of its own open, so it owns its commit.
            assert transaction_depth(backend_conn) == 0
            assert owns_commit(backend_conn) is True
            with transaction(backend_conn):
                execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("committed",))
        finally:
            release.set()
            holder.join(timeout=5)

        backend_conn.rollback()
        assert [r["v"] for r in fetch_all(backend_conn, "SELECT v FROM t")] == ["committed"]

    def test_owns_commit_tracks_the_block_depth(self, backend_conn):
        assert owns_commit(backend_conn) is True
        with transaction(backend_conn):
            assert owns_commit(backend_conn) is False
        assert owns_commit(backend_conn) is True

    def test_fetch_scalar_returns_the_first_column(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        with transaction(backend_conn):
            execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))

        assert fetch_scalar(backend_conn, "SELECT v FROM t") == "a"
        assert fetch_scalar(backend_conn, "SELECT v FROM t WHERE v = 'nope'") is None


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------


_SQLITE_HAS_AUTOCOMMIT = sys.version_info >= (3, 12)


def _set_autocommit(conn, mode: bool) -> None:
    """Put *conn* into the autocommit mode under test, or skip.

    psycopg2's ``autocommit`` is a plain attribute. ``sqlite3``'s is
    Python 3.12+, and setting it on a live connection is how a caller who
    opened one in legacy mode would reach the mode in the first place.
    """
    if is_sqlite(conn) and not _SQLITE_HAS_AUTOCOMMIT:
        pytest.skip("sqlite3.Connection.autocommit needs Python 3.12+")
    conn.autocommit = mode


def _restore_default_mode(conn) -> None:
    """Undo :func:`_set_autocommit`, for a test that goes on using *conn*.

    The fixture's teardown only closes the connection, so it does not need
    this; a test that writes again after a refusal does.
    """
    if is_sqlite(conn):
        import sqlite3

        conn.autocommit = sqlite3.LEGACY_TRANSACTION_CONTROL
    else:
        conn.autocommit = False


class TestAConnectionTransactionCannotHonourIsRefused:
    """#449: autocommit on is refused before the block runs, on both backends.

    On psycopg2 the block was not atomic, and ``_lock_day``'s advisory lock
    lasted one statement; on Python 3.12+ ``sqlite3`` the block never
    committed and held the write lock until the connection closed. Neither
    raised or logged anything.
    """

    _REFUSAL = {
        "sqlite": r"opened with autocommit=True: commit\(\) and rollback\(\)",
        "postgresql": r"Set conn\.autocommit = False\.",
    }

    def _refusal(self, conn) -> str:
        return self._REFUSAL["sqlite" if is_sqlite(conn) else "postgresql"]

    def test_the_block_never_runs(self, backend_conn):
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        _set_autocommit(backend_conn, True)
        ran = []
        try:
            with pytest.raises(TransactionModeError, match=self._refusal(backend_conn)):
                with transaction(backend_conn):
                    ran.append(True)
                    execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))
            assert ran == []
            assert transaction_depth(backend_conn) == 0
            assert _count(backend_conn, "t") == 0
        finally:
            _restore_default_mode(backend_conn)

    def test_the_connection_works_again_once_autocommit_is_off(self, backend_conn):
        """A refusal leaves nothing behind: no depth entry, no open block."""
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        _set_autocommit(backend_conn, True)
        try:
            with pytest.raises(TransactionModeError):
                with transaction(backend_conn):
                    pass
        finally:
            _restore_default_mode(backend_conn)

        with transaction(backend_conn):
            execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))

        backend_conn.rollback()  # a no-op if the commit really happened
        assert _count(backend_conn, "t") == 1

    def test_sync_refuses_before_the_schema_and_before_any_fetch(self, backend_conn):
        """The refusal comes at sync()'s entry, not at the first day's store.

        Left to transaction(), it would come after that day's fetch and escape
        sync() with the run's report.
        """
        _set_autocommit(backend_conn, True)
        fetched = []
        quiet_day = _fetcher_returning([])

        def fetcher(client, day, **kwargs):
            fetched.append(day)
            return quiet_day(client, day, **kwargs)

        try:
            with pytest.raises(TransactionModeError, match=self._refusal(backend_conn)):
                sync(
                    backend_conn,
                    sources=["testsource"],
                    date_from=date(2026, 1, 15),
                    date_to=date(2026, 1, 15),
                    _fetcher_override={"testsource": fetcher},
                )
            assert fetched == []
            assert not table_exists(backend_conn, "download_days")
        finally:
            _restore_default_mode(backend_conn)

    def test_create_tables_is_refused_before_any_ddl(self, backend_conn):
        """psycopg2's autocommit kept the DDL but not as one unit; refused like a block."""
        _set_autocommit(backend_conn, True)
        try:
            with pytest.raises(TransactionModeError, match=self._refusal(backend_conn)):
                create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
            assert not table_exists(backend_conn, "t")
        finally:
            _restore_default_mode(backend_conn)

    @pytest.mark.parametrize("fails", [False, True], ids=["returns", "raises"])
    def test_autocommit_switched_on_inside_a_block_is_reported_on_exit(self, backend_conn, fails):
        """#449's review: the entry check cannot see a change made inside the block.

        On psycopg2 the switch is allowed while no statement has run, which is
        the block's start, and every write after it commits on its own; on
        sqlite3 it commits the pending writes. Either way the ``rollback()``
        on the way out restores nothing, so the exit reports it rather than
        returning or re-raising as if the block had held.
        """
        create_tables(backend_conn, "CREATE TABLE t (v TEXT)")
        ph = placeholder(backend_conn)
        if is_sqlite(backend_conn) and not _SQLITE_HAS_AUTOCOMMIT:
            pytest.skip("sqlite3.Connection.autocommit needs Python 3.12+")
        match = "may not all have been rolled back" if fails else "not committed as one unit"
        try:
            with pytest.raises(RuntimeError, match=match) as err:
                with transaction(backend_conn):
                    backend_conn.autocommit = True
                    execute(backend_conn, f"INSERT INTO t (v) VALUES ({ph})", ("a",))
                    if fails:
                        raise KeyError("the block's own failure")
            assert "mode was changed inside it" in str(err.value)
            if fails:
                assert isinstance(err.value.__cause__, KeyError)
            assert transaction_depth(backend_conn) == 0
            assert _count(backend_conn, "t") == 1
        finally:
            _restore_default_mode(backend_conn)

    def test_sync_lets_it_leave_rather_than_blaming_the_fetcher(self, backend_conn, caplog):
        """A mode error inside a fetcher is the connection's, not the fetcher's.

        Reached in practice by a resumable fetcher's per-part flush after the
        mode changed mid-run; raised directly here.
        """

        def fetcher(client, day, **kwargs):
            raise TransactionModeError("the connection's, not the fetcher's")

        with caplog.at_level("ERROR", logger="bmlib.publications.sync"):
            with pytest.raises(TransactionModeError, match="the connection's, not the fetcher's"):
                sync(
                    backend_conn,
                    sources=["testsource"],
                    date_from=date(2026, 1, 15),
                    date_to=date(2026, 1, 15),
                    _fetcher_override={"testsource": fetcher},
                )
        assert not any("Fetcher for testsource" in r.getMessage() for r in caplog.records)


def _fetcher_returning(records: list[FetchedRecord], status: str = "completed"):
    """Build a fetcher stub that emits *records* for whatever day it is given."""

    def fetcher(client, day, *, on_record, on_progress=None, **config):
        for record in records:
            on_record(record)
        return FetchResult(
            source="testsource",
            date=day.isoformat(),
            record_count=len(records),
            status=status,
            error=None if status == "completed" else "fetch failed",
        )

    return fetcher


class TestAnUnsettledDayIsRevisitedOutsideTheWindow:
    """#325's rule 5 is SQL of its own, so it runs on both backends."""

    def test_a_biorxiv_day_the_window_left_behind_is_fetched_again(self, backend_conn):
        today = date.today()
        early = today - timedelta(days=10)
        fetched: list[date] = []

        def fetcher(client, day, *, on_record, on_progress=None, **config):
            fetched.append(day)
            return FetchResult(
                source="biorxiv", date=day.isoformat(), record_count=0, status="completed"
            )

        for window in (early, today):
            sync(
                backend_conn,
                sources=["biorxiv"],
                date_from=window,
                date_to=window,
                _fetcher_override={"biorxiv": fetcher},
            )

        # Fetched ten days after it ended, inside bioRxiv's ninety-day settle
        # period, so the second run revisits it although its window is today.
        assert fetched == [early, early, today]

    def test_a_revisit_that_failed_is_offered_again(self, backend_conn):
        """Rule 5 reads the status too (PR #343's review), on both backends."""
        today = date.today()
        early = today - timedelta(days=10)
        fetched: list[date] = []

        def fetcher(client, day, *, on_record, on_progress=None, **config):
            fetched.append(day)
            status = "failed" if fetched.count(early) == 2 else "completed"
            return FetchResult(
                source="biorxiv", date=day.isoformat(), record_count=0, status=status
            )

        for window in (early, today, today):
            sync(
                backend_conn,
                sources=["biorxiv"],
                date_from=window,
                date_to=window,
                _fetcher_override={"biorxiv": fetcher},
            )

        assert fetched == [early, early, today, early, today]


class TestASettledDayIsFetchedAgainAsItAges:
    """#858's rule reads rows outside the window, so it runs on both backends."""

    def test_a_settled_europe_pmc_day_the_window_left_behind_is_fetched_again(self, backend_conn):
        today = date.today()
        old = today - timedelta(days=100)
        fetched: list[date] = []

        def fetcher(client, day, *, on_record, on_progress=None, **config):
            fetched.append(day)
            return FetchResult(
                source="europepmc", date=day.isoformat(), record_count=0, status="completed"
            )

        def run(window):
            sync(
                backend_conn,
                sources=["europepmc"],
                date_from=window,
                date_to=window,
                source_configs={"europepmc": {"query": "OPEN_ACCESS:Y"}},
                _fetcher_override={"europepmc": fetcher},
            )

        run(old)
        fetched_at = datetime.combine(old + timedelta(days=11), time(12), tzinfo=UTC)
        ph = placeholder(backend_conn)
        execute(
            backend_conn,
            f"UPDATE download_days SET downloaded_at = {ph} WHERE date = {ph}",
            (fetched_at.isoformat(), old.isoformat()),
        )
        backend_conn.commit()
        run(today)
        run(today)

        assert fetched == [old, old, today, today]


class TestAReFetchIsJudgedAgainstThePeak:
    """#346 reads the stored row back before writing over it — SQL of its own."""

    def test_a_completed_row_captured_before_its_day_ended_is_read_as_unfinished(
        self, backend_conn
    ):
        """The other tests here start from a failed row, which is never final
        whatever its timestamp; this one has the rule parse the stored
        ``downloaded_at`` back on this backend."""
        day = date.today()  # not over everywhere until noon UTC tomorrow
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(4)
        ]
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning([])},
        )

        row = fetch_one(backend_conn, "SELECT status, record_count, peak_count FROM download_days")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 4)
        assert len(report.errors) == 1 and "unfinished day stored 4" in report.errors[0]

    def test_an_unfinished_day_that_shrinks_fails_and_keeps_its_peak(self, backend_conn):
        day = date.today() - timedelta(days=5)  # inside the 30-day refusal window
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(4)
        ]
        # A failed row is never final, so the next fetch is held to its count.
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records, status="failed")},
        )

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning([])},
        )

        row = fetch_one(backend_conn, "SELECT status, record_count, peak_count FROM download_days")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 4)
        assert len(report.errors) == 1 and "stored 0 record(s)" in report.errors[0]

    def test_a_day_that_grew_completes_on_its_new_count(self, backend_conn):
        day = date.today() - timedelta(days=5)
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(4)
        ]
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records[:2], status="failed")},
        )

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        row = fetch_one(backend_conn, "SELECT status, record_count, peak_count FROM download_days")
        assert (row["status"], row["record_count"], row["peak_count"]) == ("completed", 4, 4)
        assert report.errors == [] and report.notes == []


class TestTwoSyncsOfOneDay:
    """#447 — the stored row is read under a lock another sync of the day respects.

    #346 made the closing write a read, a judgement and an upsert. Read
    unlocked, two syncs of one day both judged the row as it stood before
    either wrote: on PostgreSQL the later upsert wrote the peak it computed
    from that stale read, lowering one the other had just raised, with no
    line; on SQLite the later one's write was refused, and ``database is
    locked`` escaped ``sync()`` with the whole run's report. The issue
    expected the first on SQLite; SQLite cannot lose the update, a
    transaction that read being refused the write.
    """

    @pytest.mark.parametrize("stored", ["a failed fetch of two", "no row"])
    def test_a_sync_reading_while_another_writes_waits_for_it(
        self, backend_conn_pair, monkeypatch, stored
    ):
        """Both with a row to lock and without one.

        Without one is the case each dialect's choice of lock is for: two
        first fetches of a day, where ``SELECT … FOR UPDATE`` would lock
        nothing and SQLite's no-op ``UPDATE`` matches no row.
        """
        first, second = backend_conn_pair
        day = date.today()  # not over until noon UTC tomorrow, so never final
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(4)
        ]
        if stored == "no row":
            ensure_schema(first)
        else:
            # The day is unfinished and holds a peak of 2.
            sync(
                first,
                sources=["testsource"],
                date_from=day,
                date_to=day,
                _fetcher_override={"testsource": _fetcher_returning(records[:2], status="failed")},
            )

        # The interleaving the issue describes, forced. The shrinker is past
        # `sync()`'s start-up (whose `ensure_schema` would otherwise wait for
        # the grower and serialise the whole run) and parked in its fetch
        # before the grower's closing block opens; the grower then reads and
        # holds its block open while the shrinker's block reads.
        shrinker_fetching = threading.Event()
        grower_has_read = threading.Event()
        release_grower = threading.Event()
        grower_done = threading.Event()
        shrinker_has_read = threading.Event()
        # The package re-exports the function `sync` under the module's name.
        sync_module = sys.modules["bmlib.publications.sync"]
        real_read = sync_module._read_stored_day

        def read(conn, source, read_day):
            row = real_read(conn, source, read_day)
            if threading.current_thread().name == "grower":
                grower_has_read.set()
                release_grower.wait(timeout=10)
            else:
                shrinker_has_read.set()
                grower_done.wait(timeout=10)
            return row

        def fetcher_after(event, fetched):
            inner = _fetcher_returning(fetched)

            def fetcher(client, fetch_day, **kwargs):
                if threading.current_thread().name == "shrinker":
                    shrinker_fetching.set()
                event.wait(timeout=10)
                return inner(client, fetch_day, **kwargs)

            return fetcher

        monkeypatch.setattr(sync_module, "_read_stored_day", read)
        raised: list[BaseException] = []

        def run(conn, fetcher, done=None):
            try:
                sync(
                    conn,
                    sources=["testsource"],
                    date_from=day,
                    date_to=day,
                    _fetcher_override={"testsource": fetcher},
                )
            except BaseException as exc:  # reported by the assertion below
                raised.append(exc)
            finally:
                if done is not None:
                    done.set()

        always = threading.Event()
        always.set()
        shrinker = threading.Thread(
            target=run, args=(second, fetcher_after(grower_has_read, [])), name="shrinker"
        )
        grower = threading.Thread(
            target=run, args=(first, fetcher_after(always, records), grower_done), name="grower"
        )
        shrinker.start()
        try:
            assert shrinker_fetching.wait(timeout=10)
            grower.start()
            assert grower_has_read.wait(timeout=10)
            # Unlocked, the shrinker reads the stale row here; locked, it waits
            # for the grower's commit, so this times out and is not asserted.
            shrinker_has_read.wait(timeout=1)
        finally:
            release_grower.set()
            grower.join(timeout=20)
            shrinker.join(timeout=20)

        assert raised == []
        assert shrinker_has_read.is_set()
        row = fetch_one(first, "SELECT status, record_count, peak_count FROM download_days")
        # The grower completed at 4; the shrinker, judged against that, is
        # refused and keeps it.
        assert (row["status"], row["record_count"], row["peak_count"]) == ("failed", 0, 4)

    def test_a_day_whose_lock_cannot_be_had_costs_the_day_and_not_the_report(
        self, backend_conn_pair, caplog
    ):
        """A lock wait that times out fails one day and leaves the run reporting.

        On SQLite the lock is the database's one write lock, so any other
        writer holding it past the busy timeout reaches here, not only a
        second sync of the day. It used to escape ``sync()`` and lose every
        source's report (#447's review); the lock being the closing block's
        first statement, nothing is written when it fails.
        """
        first, second = backend_conn_pair
        locked_day, next_day = date(2026, 1, 14), date(2026, 1, 15)
        ensure_schema(first)
        if is_sqlite(first):
            first.execute("PRAGMA busy_timeout = 100")
        else:
            execute(first, "SET lock_timeout = '100ms'")
            first.commit()
        sync_module = sys.modules["bmlib.publications.sync"]
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(2)
        ]

        def fetcher(client, fetch_day, *, on_record, on_progress=None, **config):
            if fetch_day == locked_day:
                # Held by `second` until its transaction ends: both drivers
                # open one implicitly for the lock's statement.
                sync_module._lock_day(second, "testsource", locked_day)
            else:
                second.rollback()
            on_record(records[0 if fetch_day == locked_day else 1])
            return FetchResult(
                source="testsource", date=fetch_day.isoformat(), record_count=1, status="completed"
            )

        try:
            with caplog.at_level("ERROR", logger="bmlib.publications.sync"):
                report = sync(
                    first,
                    sources=["testsource"],
                    date_from=locked_day,
                    date_to=next_day,
                    _fetcher_override={"testsource": fetcher},
                )
        finally:
            second.rollback()

        [error] = report.errors
        where = (
            f"testsource/{locked_day.isoformat()}: the day could not be locked to record"
            " this fetch ("
        )
        cause = (
            "OperationalError: database is locked"
            if is_sqlite(first)
            else "LockNotAvailable: canceling statement due to lock timeout"
        )
        assert error.startswith(where + cause)
        assert error.endswith(
            "), so its 1 unflushed record(s) were not stored and its download_days row is as an"
            " earlier run left it"
        )
        assert error in caplog.messages
        assert report.notes == []
        assert (report.days_processed, report.records_added) == (2, 1)
        rows = fetch_all(first, "SELECT date, status, record_count FROM download_days")
        assert [(r["date"], r["status"], r["record_count"]) for r in rows] == [
            (next_day.isoformat(), "completed", 1)
        ]
        assert fetch_scalar(first, "SELECT COUNT(*) FROM publications") == 1


class TestSync:
    def test_sync_stores_records_and_tracks_the_day(self, backend_conn):
        day = date(2026, 1, 15)
        records = [
            FetchedRecord(title="One", source="testsource", doi="10.1/one", pmc_id="PMC1"),
            FetchedRecord(title="Two", source="testsource", pmid="222"),
        ]

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        assert report.records_added == 2
        assert report.records_failed == 0
        assert report.errors == []
        assert _count(backend_conn, "publications") == 2
        # A PMID-only record is stored, not dropped.
        assert get_publication_by_pmid(backend_conn, "222") is not None
        # pmc_id survives the FetchedRecord → Publication conversion.
        assert get_publication_by_doi(backend_conn, "10.1/one").pmcid == "PMC1"

        days = fetch_all(
            backend_conn, "SELECT source, date, status, record_count FROM download_days"
        )
        assert len(days) == 1
        assert days[0]["status"] == "completed"
        assert days[0]["record_count"] == 2

    def test_a_keyed_sources_day_is_recorded_under_its_ledger_name(self, backend_conn):
        """#793 on both backends: the name is a bound value, `?` and all."""
        day = date(2026, 1, 15)
        calls: list[date] = []

        def fetcher(client, target, *, on_record, on_progress=None, query):
            calls.append(target)
            on_record(FetchedRecord(title="One", source="europepmc", doi="10.1/one"))
            return FetchResult(
                source="europepmc", date=target.isoformat(), record_count=1, status="completed"
            )

        for _ in range(2):
            report = sync(
                backend_conn,
                sources=["europepmc"],
                date_from=day,
                date_to=day,
                source_configs={"europepmc": {"query": "TITLE:x"}},
                _fetcher_override={"europepmc": fetcher},
            )
            assert report.errors == []

        assert calls == [day]
        days = fetch_all(backend_conn, "SELECT source, status, record_count FROM download_days")
        assert [(d["source"], d["status"], d["record_count"]) for d in days] == [
            (
                "europepmc?query=sha256:"
                "9d37c6ab71f1a3da70629a64e359df178659b54cb7325c40831b61bf578fb6f8",
                "completed",
                1,
            )
        ]

    def test_a_completed_day_is_not_refetched(self, backend_conn):
        day = date(2026, 1, 15)
        records = [FetchedRecord(title="One", source="testsource", doi="10.1/one")]
        override = {"testsource": _fetcher_returning(records)}
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override=override,
        )

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override=override,
        )

        assert report.days_processed == 0
        assert report.records_added == 0

    def test_the_durability_rule_can_read_what_each_backend_stores(self, backend_conn):
        """#95's rule reads ``downloaded_at`` back out of the row it wrote.

        The column is ``TEXT`` in both DDLs, so both backends hand back a
        parseable aware ISO string. Were the PostgreSQL side ever changed to a
        real timestamp type, psycopg2 would return a ``datetime`` object
        instead, ``_day_was_over_when_fetched`` would fail closed on every
        completed day, and the whole date range would be re-fetched on every
        run — loudly, but forever. Nothing else here would notice.

        **This is a CI-only guard.** The failure it describes is reachable
        only through psycopg2, so the SQLite half proves nothing the tests in
        ``test_sync.py`` do not already prove; a green local run, where the
        PostgreSQL half skips for want of a DSN, has not exercised it. CI sets
        ``BMLIB_REQUIRE_POSTGRESQL=1``, which turns that skip into a failure.
        """
        day = date(2026, 1, 15)
        records = [FetchedRecord(title="One", source="testsource", doi="10.1/one")]
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        stored = fetch_scalar(backend_conn, "SELECT downloaded_at FROM download_days")

        # Read at all, and read as an instant: the same stored value settles a
        # long-past day and leaves today open.
        assert _day_was_over_when_fetched("testsource", day, stored)
        assert not _day_was_over_when_fetched("testsource", date.today(), stored)

    def test_a_failed_day_is_recorded_and_refetched(self, backend_conn):
        day = date(2026, 1, 15)
        records = [FetchedRecord(title="One", source="testsource", doi="10.1/one")]
        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records, status="failed")},
        )
        assert fetch_scalar(backend_conn, "SELECT status FROM download_days") == "failed"

        report = sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        assert report.days_processed == 1
        assert fetch_scalar(backend_conn, "SELECT status FROM download_days") == "completed"

    def test_a_days_records_and_its_status_row_commit_together(self, backend_conn):
        """The whole day is one transaction, so a re-run sees all of it or none."""
        day = date(2026, 1, 15)
        records = [
            FetchedRecord(title=f"P{i}", source="testsource", doi=f"10.1/{i}") for i in range(5)
        ]

        sync(
            backend_conn,
            sources=["testsource"],
            date_from=day,
            date_to=day,
            _fetcher_override={"testsource": _fetcher_returning(records)},
        )

        backend_conn.rollback()
        assert _count(backend_conn, "publications") == 5
        assert _count(backend_conn, "download_days") == 1

    def test_day_part_checkpoints_round_trip(self, backend_conn):
        ensure_schema(backend_conn)
        cp = PartCheckpoint("edat-range", "edat:2023-04-10:2023-08-31", 9375, 9375)

        _record_day_part(backend_conn, "pubmed", date(2024, 1, 1), cp)
        _record_day_part(backend_conn, "pubmed", date(2024, 1, 1), cp)  # idempotent

        assert _load_day_parts(backend_conn, "pubmed", date(2024, 1, 1)) == {cp.part_key: cp}

    def test_a_day_split_into_several_parts_returns_every_one(self, backend_conn):
        """Multi-part days are the point of this table — cover both backends.

        Asserts each part comes back under its own key with its own
        ``promised``/``record_count``, not merely that the count of rows is
        right: a reader that collapsed every row onto one key would still
        pass a ``len()``-only check.
        """
        ensure_schema(backend_conn)
        day = date(2024, 1, 1)
        first = PartCheckpoint("edat-range", "edat:2023-01-01:2023-04-30", 8000, 8000)
        second = PartCheckpoint("edat-range", "edat:2023-05-01:2023-08-31", 9375, 9200)

        _record_day_part(backend_conn, "pubmed", day, first)
        _record_day_part(backend_conn, "pubmed", day, second)

        stored = _load_day_parts(backend_conn, "pubmed", day)

        assert stored == {first.part_key: first, second.part_key: second}


def _partitioned_fetcher(parts, *, fail_after=None):
    """A fake resumable fetcher emitting *parts* as ``(key, [record, ...])``.

    Mirrors ``fetch_pubmed``'s part-level rules closely enough for the storage
    side: a part is skipped only while its stored checkpoint still promises
    what this run reports for it, and a skipped part is named through
    ``on_part_skipped`` so the day can credit it.
    """

    def fetcher(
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
                on_part_finished(PartCheckpoint("edat-range", key, len(records), len(records)))
        return FetchResult(
            source="pubmed", date=day.isoformat(), record_count=emitted, status="completed"
        )

    return fetcher


class TestSyncFlushesAPartitionedDayPerPart:
    """The resumable path writes ``download_day_parts`` from inside ``sync()``.

    ``pubmed`` is used because the descriptor is what decides resumability —
    the override only supplies the fetcher.
    """

    DAY = date(2026, 1, 15)
    PARTS = [
        ("edat:a:a", [FetchedRecord(title="One", source="pubmed", pmid="1")]),
        ("edat:b:b", [FetchedRecord(title="Two", source="pubmed", pmid="2")]),
    ]

    def test_a_resumed_day_walks_the_rest_and_credits_what_it_skipped(self, backend_conn):
        ensure_schema(backend_conn)
        _record_day_part(
            backend_conn, "pubmed", self.DAY, PartCheckpoint("edat-range", "edat:a:a", 1, 1)
        )

        sync(
            backend_conn,
            sources=["pubmed"],
            date_from=self.DAY,
            date_to=self.DAY,
            _fetcher_override={"pubmed": _partitioned_fetcher(self.PARTS)},
        )

        # Only the unfinished part was walked; the finished one is credited
        # from its checkpoint, so the day is recorded whole.
        assert _count(backend_conn, "publications") == 1
        rows = fetch_all(backend_conn, "SELECT status, record_count FROM download_days")
        assert rows[0]["status"] == "completed"
        assert rows[0]["record_count"] == 2
        # A completed day drops its part rows, so `recheck_days` re-fetches it
        # cleanly rather than skipping the parts it was asked to redo.
        assert _load_day_parts(backend_conn, "pubmed", self.DAY) == {}

    def test_a_failed_day_keeps_the_part_that_finished(self, backend_conn):
        sync(
            backend_conn,
            sources=["pubmed"],
            date_from=self.DAY,
            date_to=self.DAY,
            _fetcher_override={"pubmed": _partitioned_fetcher(self.PARTS, fail_after=1)},
        )

        backend_conn.rollback()
        assert fetch_scalar(backend_conn, "SELECT status FROM download_days") == "failed"
        assert set(_load_day_parts(backend_conn, "pubmed", self.DAY)) == {"edat:a:a"}
        # The finished part's record committed with its checkpoint; the failed
        # part's is stored too, by the day's own closing transaction.
        assert _count(backend_conn, "publications") == 2


# ---------------------------------------------------------------------------
# Retraction notices
# ---------------------------------------------------------------------------


def _notice(record_id, nature, date, doi="10.1/paper", pmid=None):
    """Build a RetractionNotice with the fields these tests care about."""
    return RetractionNotice(
        record_id=record_id,
        nature=nature,
        doi=doi,
        pmid=pmid,
        retraction_date=date,
        reasons=["Rogue Editor"],
    )


class TestRetractionStorage:
    def test_a_notice_round_trips(self, backend_conn):
        # Every field gets its own, distinct, recognisable value -- two
        # fields sharing a value cannot expose a transposition between them.
        # This test is mutation-tested: swapping notice_doi<->notice_pmid or
        # title<->journal in store_retraction_notices()'s values tuple must
        # make it fail (see CLAUDE.md / the retraction-watch design doc).
        ensure_schema(backend_conn)
        stored = RetractionNotice(
            record_id="rw-1",
            nature=RetractionNature.RETRACTION,
            doi="10.1111/original-paper-doi",
            pmid="10001001",
            notice_doi="10.2222/Notice-DOI",
            notice_pmid="20002002",
            title="Original Paper Title",
            journal="Original Paper Journal",
            retraction_date="2020-05-01",
            original_paper_date="2019-01-15",
            reasons=["Rogue Editor"],
            raw_nature="Retraction",
        )

        assert store_retraction_notices(backend_conn, [stored]) == 1

        (loaded,) = lookup_retractions(backend_conn, doi="10.1111/original-paper-doi")
        assert loaded.record_id == "rw-1"
        assert loaded.nature is RetractionNature.RETRACTION
        assert loaded.doi == "10.1111/original-paper-doi"
        assert loaded.pmid == "10001001"
        # _normalize_doi lower-cases, so notice_doi comes back lower-cased --
        # that transformation is intended, not a bug in this assertion.
        assert loaded.notice_doi == "10.2222/notice-doi"
        assert loaded.notice_pmid == "20002002"
        assert loaded.title == "Original Paper Title"
        assert loaded.journal == "Original Paper Journal"
        assert loaded.retraction_date == "2020-05-01"
        assert loaded.original_paper_date == "2019-01-15"
        assert loaded.reasons == ["Rogue Editor"]
        assert loaded.raw_nature == "Retraction"

    def test_reimporting_the_same_file_does_not_duplicate_notices(self, backend_conn):
        ensure_schema(backend_conn)
        notices = [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01")]

        store_retraction_notices(backend_conn, notices)
        store_retraction_notices(backend_conn, notices)

        assert _count(backend_conn, "retraction_notices") == 1

    def test_a_record_id_repeated_within_one_call_updates_rather_than_duplicating(
        self, backend_conn
    ):
        # The documented return contract -- notices *processed*, not rows left
        # behind -- and the guard on batching: both drivers run an executemany
        # statement once per parameter set, so ON CONFLICT still resolves row
        # by row inside a chunk. Collapsing the batch into one multi-row
        # VALUES instead would fail here on PostgreSQL with "ON CONFLICT DO
        # UPDATE command cannot affect row a second time".
        ensure_schema(backend_conn)

        processed = store_retraction_notices(
            backend_conn,
            [
                _notice("rw-1", RetractionNature.EXPRESSION_OF_CONCERN, "2020-05-01"),
                _notice("rw-1", RetractionNature.RETRACTION, "2021-06-02"),
            ],
        )

        assert processed == 2
        assert _count(backend_conn, "retraction_notices") == 1
        (loaded,) = lookup_retractions(backend_conn, doi="10.1/paper")
        assert loaded.nature is RetractionNature.RETRACTION

    def test_an_import_larger_than_one_chunk_stores_every_notice(self, backend_conn):
        # The real export is 66,117 notices against a 1,000-row chunk, so the
        # boundary is crossed 66 times on every import. One past the chunk
        # size exercises both a full flush and the remainder.
        ensure_schema(backend_conn)
        total = _UPSERT_CHUNK_ROWS + 1
        notices = [
            _notice(f"rw-{i}", RetractionNature.RETRACTION, "2020-05-01", doi=f"10.1/p{i}")
            for i in range(total)
        ]

        assert store_retraction_notices(backend_conn, notices) == total

        assert _count(backend_conn, "retraction_notices") == total
        # The last notice is in the remainder, the first in the opening chunk.
        assert lookup_retractions(backend_conn, doi=f"10.1/p{total - 1}")[0].record_id == (
            f"rw-{total - 1}"
        )
        assert lookup_retractions(backend_conn, doi="10.1/p0")[0].record_id == "rw-0"

    def test_a_chunk_is_written_before_the_rest_is_generated(self, backend_conn):
        # store_retraction_notices() takes an Iterable and every documented
        # caller hands it parse_retraction_watch_csv()'s generator, so
        # draining that into a list before writing would undo the streaming
        # the parser exists for. Reading the table from inside the generator
        # is what makes this falsifiable: the read runs on the same
        # connection, inside store's own transaction, so it sees the first
        # chunk's uncommitted rows -- and reports 0 if the implementation
        # materialised the input or deferred every write to the end.
        ensure_schema(backend_conn)
        rows_visible_at_boundary = None

        def _generate():
            nonlocal rows_visible_at_boundary
            for i in range(_UPSERT_CHUNK_ROWS + 1):
                if i == _UPSERT_CHUNK_ROWS:
                    rows_visible_at_boundary = _count(backend_conn, "retraction_notices")
                yield _notice(
                    f"rw-{i}", RetractionNature.RETRACTION, "2020-05-01", doi=f"10.1/p{i}"
                )

        assert store_retraction_notices(backend_conn, _generate()) == _UPSERT_CHUNK_ROWS + 1
        assert rows_visible_at_boundary == _UPSERT_CHUNK_ROWS

    def test_a_reimport_refreshes_a_changed_notice(self, backend_conn):
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn, [_notice("rw-1", RetractionNature.EXPRESSION_OF_CONCERN, "2020-05-01")]
        )

        store_retraction_notices(
            backend_conn, [_notice("rw-1", RetractionNature.RETRACTION, "2021-06-02")]
        )

        (loaded,) = lookup_retractions(backend_conn, doi="10.1/paper")
        assert loaded.nature is RetractionNature.RETRACTION
        assert loaded.retraction_date == "2021-06-02"

    def test_a_prefixed_uppercase_doi_matches_a_stored_notice(self, backend_conn):
        # Stored and looked up through the same normalisers store_publication
        # uses; a second normaliser that drifts is a lookup that silently
        # misses a paper that is in fact retracted.
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", doi="10.1016/J.ABC")],
        )

        found = lookup_retractions(backend_conn, doi="https://doi.org/10.1016/j.abc")

        assert len(found) == 1

    def test_notices_come_back_newest_first(self, backend_conn):
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [
                _notice("rw-old", RetractionNature.RETRACTION, "2011-09-08"),
                _notice("rw-new", RetractionNature.CORRECTION, "2017-12-14"),
            ],
        )

        found = lookup_retractions(backend_conn, doi="10.1/paper")

        assert [n.record_id for n in found] == ["rw-new", "rw-old"]
        assert is_retracted(found) is True

    def test_an_undated_notice_sorts_after_a_dated_one_on_both_backends(self, backend_conn):
        # SQLite and PostgreSQL disagree about where NULLs land in a DESC
        # sort, so the ORDER BY has to say explicitly. Without that, the
        # "newest" notice differs by backend and is_retracted() follows it.
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [
                _notice("rw-dated", RetractionNature.RETRACTION, "2020-01-01"),
                _notice("rw-undated", RetractionNature.REINSTATEMENT, None),
            ],
        )

        found = lookup_retractions(backend_conn, doi="10.1/paper")

        assert found[0].record_id == "rw-dated"
        assert is_retracted(found) is True

    def test_a_padded_notice_pmid_is_stored_as_the_paper_pmid_is(self, backend_conn):
        # bmlib#523: the export's paper column carries one padded real PMID
        # (00069063); the notice's own PMID is held to the same rule.
        ensure_schema(backend_conn)
        padded = _notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", pmid="0012345")
        padded.notice_pmid = "007654321"
        not_a_pmid = _notice("rw-2", RetractionNature.RETRACTION, "2020-05-01", pmid="0012345")
        not_a_pmid.notice_pmid = " PMC99 "
        store_retraction_notices(backend_conn, [padded, not_a_pmid])

        found = {n.record_id: n for n in lookup_retractions(backend_conn, pmid="12345")}

        assert (found["rw-1"].pmid, found["rw-1"].notice_pmid) == ("12345", "7654321")
        # Not a PMID: stripped and not canonicalised, as the paper's column keeps one.
        assert found["rw-2"].notice_pmid == "PMC99"

    def test_a_lookup_by_pmid_finds_a_notice_stored_without_a_doi(self, backend_conn):
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", doi=None, pmid="99")],
        )

        found = lookup_retractions(backend_conn, pmid="99")

        assert [n.record_id for n in found] == ["rw-1"]

    def test_a_lookup_with_no_identifier_is_a_programming_error(self, backend_conn):
        ensure_schema(backend_conn)

        with pytest.raises(ValueError):
            lookup_retractions(backend_conn)

    def test_a_lookup_by_a_sentinel_identifier_is_also_a_programming_error(self, backend_conn):
        # "0" and "Unavailable"/"unavailable" are what the export itself
        # writes for "there is no identifier here" -- 46.04% of its PubMed ID
        # cells and 4.80% of its DOI cells. The parse path already refuses to
        # store them; the lookup path must refuse to query for them, or a
        # caller whose own PMID column carries "0" for "absent" gets [] back
        # and reads a paper it knows nothing about as not retracted.
        ensure_schema(backend_conn)

        for kwargs in (
            {"pmid": "0"},
            {"doi": "Unavailable"},
            {"doi": "unavailable"},
            {"doi": "https://doi.org/Unavailable"},
        ):
            with pytest.raises(ValueError):
                lookup_retractions(backend_conn, **kwargs)

    def test_a_pmid_that_is_not_one_is_refused_beside_a_good_doi(self, backend_conn):
        # A DOI-only lookup would miss a notice held under the PMID alone (8.7%
        # of retractions carry no DOI) and still read as consulted (#504).
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", doi="10.1/a")],
        )

        with pytest.raises(ValueError, match="which is not a PMID"):
            lookup_retractions(backend_conn, doi="10.1/a", pmid="PMC12345")
        # A sentinel is "no PMID", not a wrong one: the DOI is looked up.
        assert [n.record_id for n in lookup_retractions(backend_conn, doi="10.1/a", pmid="0")] == [
            "rw-1"
        ]

    def test_a_notice_whose_pmid_is_not_one_is_stored_loudly(self, backend_conn, caplog):
        ensure_schema(backend_conn)
        with caplog.at_level(logging.WARNING, logger="bmlib.publications.retractions"):
            store_retraction_notices(
                backend_conn,
                [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", doi=None, pmid="PMC9")],
            )

        assert [r.getMessage() for r in caplog.records] == [
            "1 retraction notice(s) stored with a PMID that is not ASCII digits;"
            " a lookup by PMID cannot find them"
        ]

    def test_a_real_identifier_that_merely_contains_a_sentinel_still_works(self, backend_conn):
        # The negative control for the check above: rejecting anything
        # *containing* "0" would reject most real PMIDs.
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn,
            [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01", doi=None, pmid="30104061")],
        )

        assert len(lookup_retractions(backend_conn, pmid="30104061")) == 1

    def test_a_stored_nature_this_version_cannot_map_raises_rather_than_reads_as_clean(
        self, backend_conn
    ):
        # The deliberate asymmetry with the parse path, pinned. A nature in
        # the CSV comes from a vocabulary bmlib does not own, so an unknown
        # one costs a row rather than the import. A nature in this column was
        # written by bmlib, so an unknown one means a newer version wrote it
        # -- and mapping it to OTHER would make is_retracted() read it as
        # evidence of nothing and answer "not retracted".
        ensure_schema(backend_conn)
        store_retraction_notices(
            backend_conn, [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01")]
        )
        ph = placeholder(backend_conn)
        execute(
            backend_conn, f"UPDATE retraction_notices SET nature = {ph}", ("partial_retraction",)
        )

        with pytest.raises(ValueError):
            lookup_retractions(backend_conn, doi="10.1/paper")

    def test_a_lookup_with_only_unusable_identifiers_is_also_a_programming_error(
        self, backend_conn
    ):
        # doi="" / "   " / "https://doi.org/" and pmid="" all normalise away
        # to nothing -- the same "no usable identifier" situation as passing
        # None, and must raise rather than silently returning []. A caller
        # reading a TEXT column that stores "" instead of NULL hits exactly
        # this, and a silent [] there reads a retracted paper as clean.
        ensure_schema(backend_conn)

        with pytest.raises(ValueError):
            lookup_retractions(backend_conn, doi="")
        with pytest.raises(ValueError):
            lookup_retractions(backend_conn, doi="   ")
        with pytest.raises(ValueError):
            lookup_retractions(backend_conn, doi="https://doi.org/")
        with pytest.raises(ValueError):
            lookup_retractions(backend_conn, pmid="")

    def test_an_unknown_paper_has_no_notices(self, backend_conn):
        ensure_schema(backend_conn)

        assert lookup_retractions(backend_conn, doi="10.1/never-retracted") == []

    def test_a_caller_transaction_owns_the_commit(self, backend_conn):
        ensure_schema(backend_conn)

        with transaction(backend_conn):
            store_retraction_notices(
                backend_conn, [_notice("rw-1", RetractionNature.RETRACTION, "2020-05-01")]
            )
            assert not owns_commit(backend_conn)

        assert _count(backend_conn, "retraction_notices") == 1


_EXPORT_HEADER = (
    "Record ID,Title,Journal,RetractionDate,RetractionDOI,RetractionPubMedID,"
    "OriginalPaperDOI,OriginalPaperPubMedID,RetractionNature,Reason\n"
)


def _export(*record_ids, nature="Retraction", header=_EXPORT_HEADER, pmid=None, rows=""):
    """A Retraction Watch export with one notice per Record ID, newest first.

    Each paper PMID is real unless *pmid* gives every row one, and *rows* is
    appended after them, as the export's oldest records. ``"00000000"`` is the
    export's padded "no PMID", as of 2026-10-21.
    """
    body = "".join(
        f"{rid},A paper,J,3/9/2026 0:00,10.1/notice-{rid},00000000,10.1/paper-{rid},"
        f"{10_000_000 + int(rid) if pmid is None else pmid},{nature},Rogue Editor;\n"
        for rid in sorted(record_ids, key=int, reverse=True)
    )
    return io.BytesIO((header + body + rows).encode("utf-8"))


# Record ID 1 up to its paper DOI, for a row appended as the export's oldest.
_OLDEST_ROW_START = "1,A paper,J,3/9/2026 0:00,10.1/notice-1,00000000,"


def _stored_ids(conn) -> set[str]:
    return {row["record_id"] for row in fetch_all(conn, "SELECT record_id FROM retraction_notices")}


class TestImportingAWholeExport:
    """bmlib#509 and bmlib#510: one export replaces the stored table."""

    def test_a_first_import_stores_every_notice_and_removes_nothing(self, backend_conn):
        ensure_schema(backend_conn)

        result = import_retraction_watch_export(backend_conn, _export("1", "2", "3"))

        assert result == RetractionImport(stored=3, removed=())
        assert _stored_ids(backend_conn) == {"1", "2", "3"}

    def test_a_record_the_new_export_dropped_is_removed(self, backend_conn):
        # The shape measured for #510: a retraction that leaves the export
        # stops flagging its paper, as it does in the apps' rebuilt index.
        ensure_schema(backend_conn)
        import_retraction_watch_export(backend_conn, _export(*map(str, range(1, 201))))

        result = import_retraction_watch_export(
            backend_conn, _export(*map(str, range(2, 202)), nature="Reinstatement")
        )

        assert result == RetractionImport(stored=200, removed=("1",))
        assert lookup_retractions(backend_conn, doi="10.1/paper-1") == []
        assert _stored_ids(backend_conn) == set(map(str, range(2, 202)))
        # Kept records are refreshed, as store_retraction_notices refreshes them.
        assert [n.nature for n in lookup_retractions(backend_conn, doi="10.1/paper-2")] == [
            RetractionNature.REINSTATEMENT
        ]

    def test_removing_one_percent_is_allowed_and_more_is_refused(self, backend_conn):
        ensure_schema(backend_conn)
        everything = [str(i) for i in range(1, 101)]
        import_retraction_watch_export(backend_conn, _export(*everything))

        assert import_retraction_watch_export(backend_conn, _export(*everything[1:])).removed == (
            "1",
        )
        import_retraction_watch_export(backend_conn, _export(*everything[1:], "101"))
        with pytest.raises(ValueError, match="no longer carries 2 of the 100 stored notices"):
            import_retraction_watch_export(backend_conn, _export(*everything[3:], "101"))
        assert _stored_ids(backend_conn) == set(everything[1:]) | {"101"}

    def test_a_truncated_download_is_refused_and_writes_nothing(self, backend_conn):
        # The export is newest first, so a truncation loses the oldest records;
        # the newer ones it still holds must not be written either.
        ensure_schema(backend_conn)
        import_retraction_watch_export(backend_conn, _export(*map(str, range(1, 101))))

        with pytest.raises(ValueError, match="probably truncated"):
            import_retraction_watch_export(
                backend_conn, _export(*map(str, range(60, 121)), nature="Reinstatement")
            )

        assert _stored_ids(backend_conn) == set(map(str, range(1, 101)))
        assert is_retracted(lookup_retractions(backend_conn, doi="10.1/paper-60"))

    def test_a_large_removal_is_allowed_when_asked_for(self, backend_conn):
        ensure_schema(backend_conn)
        import_retraction_watch_export(backend_conn, _export("1", "2", "3"))

        result = import_retraction_watch_export(
            backend_conn, _export("3"), allow_large_removal=True
        )

        assert result == RetractionImport(stored=1, removed=("1", "2"))
        assert _stored_ids(backend_conn) == {"3"}

    @pytest.mark.parametrize(
        ("header", "pmid", "missing"),
        [
            (_EXPORT_HEADER.replace("OriginalPaperPubMedID", "PaperPMID"), None, "a paper PMID"),
            (_EXPORT_HEADER, "00000000", "a paper PMID"),
            # Not ASCII digits, so a lookup by PMID cannot find any of them.
            (_EXPORT_HEADER, "PMC12345", "a paper PMID"),
            (_EXPORT_HEADER.replace("OriginalPaperDOI", "PaperDOI"), None, "a paper DOI"),
            (
                _EXPORT_HEADER.replace("RetractionNature", "Retraction Nature"),
                None,
                "a RetractionNature this version recognises",
            ),
        ],
    )
    def test_an_export_with_nothing_usable_in_a_column_is_refused(
        self, backend_conn, header, pmid, missing
    ):
        ensure_schema(backend_conn)
        import_retraction_watch_export(backend_conn, _export("1"))

        with pytest.raises(ValueError, match=f"carries {missing}: a renamed column"):
            import_retraction_watch_export(
                backend_conn, _export("1", "2", header=header, pmid=pmid)
            )

        assert _stored_ids(backend_conn) == {"1"}

    @pytest.mark.parametrize(
        "oldest_row",
        [
            f"{_OLDEST_ROW_START}Unavailable,10000001,Retraction,R;\n",
            f"{_OLDEST_ROW_START}10.1/paper-1,00000000,Retraction,R;\n",
            f"{_OLDEST_ROW_START}10.1/paper-1,10000001,Withdrawn,R;\n",
        ],
        ids=["no-doi", "no-pmid", "unknown-nature"],
    )
    def test_a_column_is_judged_over_the_whole_export_not_its_last_row(
        self, backend_conn, oldest_row
    ):
        # The real export mixes rows lacking one identifier (about 46% carry no
        # PMID) and runs newest first, so its last row is often one of them.
        ensure_schema(backend_conn)

        result = import_retraction_watch_export(backend_conn, _export("2", "3", rows=oldest_row))

        assert result == RetractionImport(stored=3, removed=())

    def test_a_recognised_nature_only_a_lookup_cannot_find_is_refused(self, backend_conn):
        # bmlib#522: the one recognised nature is on a notice no lookup can
        # find, so every findable notice reads "not retracted"; Rust refuses it.
        ensure_schema(backend_conn)
        unfindable = f"{_OLDEST_ROW_START}Unavailable,PMC99,Retraction,R;\n"

        with pytest.raises(ValueError, match="carries a RetractionNature this version"):
            import_retraction_watch_export(
                backend_conn, _export("2", "3", nature="Withdrawn", rows=unfindable)
            )

        assert _stored_ids(backend_conn) == set()

    def test_an_export_with_no_usable_row_is_refused(self, backend_conn):
        ensure_schema(backend_conn)
        import_retraction_watch_export(backend_conn, _export("1"))
        skipped = []
        unusable = "2,A paper,J,3/9/2026 0:00,10.1/n,00000000,Unavailable,00000000,Retraction,R;\n"

        with pytest.raises(ValueError, match="holds no usable row"):
            import_retraction_watch_export(
                backend_conn,
                _export(rows=unusable),
                on_skip=lambda line, why: skipped.append((line, why)),
            )

        assert skipped == [(2, "no usable DOI or PMID for the retracted paper")]
        assert _stored_ids(backend_conn) == {"1"}

    def test_a_download_cut_part_way_through_a_row_writes_nothing(self, backend_conn):
        ensure_schema(backend_conn)
        full = _export("1", "2", "3").getvalue()
        import_retraction_watch_export(backend_conn, io.BytesIO(full))
        # The oldest row is last; cut inside its paper DOI.
        cut = full[: full.index(b"10.1/paper-1,") + len(b"10.1/pa")]

        with pytest.raises(ValueError, match="fewer fields than the header"):
            import_retraction_watch_export(backend_conn, io.BytesIO(cut))

        [notice] = lookup_retractions(backend_conn, doi="10.1/paper-1")
        assert notice.nature is RetractionNature.RETRACTION

    def test_a_removal_is_warned_naming_the_records_sorted_as_text(self, backend_conn, caplog):
        ensure_schema(backend_conn)
        kept = [str(i) for i in range(11, 400)]
        import_retraction_watch_export(backend_conn, _export("2", "3", "10", *kept))

        with caplog.at_level(logging.INFO, logger="bmlib.publications.retractions"):
            result = import_retraction_watch_export(backend_conn, _export(*kept))

        assert result.removed == ("10", "2", "3")
        assert caplog.record_tuples == [
            (
                "bmlib.publications.retractions",
                logging.WARNING,
                "Removed 3 retraction notice(s) the Retraction Watch export no longer carries"
                " usably: 10, 2, 3",
            )
        ]

    def test_notices_no_lookup_can_find_are_removed_without_counting(self, backend_conn, caplog):
        # An older bmlib stored the padded export's "00000000" as the PMID of
        # a notice carrying no DOI. The next import skips those rows, and
        # clearing them out is not a truncated download.
        ensure_schema(backend_conn)
        everything = [str(i) for i in range(1, 101)]
        import_retraction_watch_export(backend_conn, _export(*everything))
        unfindable = [str(i) for i in range(1001, 1011)]
        store_retraction_notices(
            backend_conn,
            [
                RetractionNotice(record_id=r, nature=RetractionNature.RETRACTION, pmid="00000000")
                for r in unfindable
            ],
        )

        with caplog.at_level(logging.INFO, logger="bmlib.publications.retractions"):
            result = import_retraction_watch_export(backend_conn, _export(*everything))

        assert result.removed == tuple(unfindable)
        assert caplog.messages == ["Removed 10 stored retraction notice(s) no lookup could find"]
        assert _stored_ids(backend_conn) == set(everything)

    def test_the_removal_share_is_of_the_notices_a_lookup_can_find(self, backend_conn):
        ensure_schema(backend_conn)
        everything = [str(i) for i in range(1, 101)]
        import_retraction_watch_export(backend_conn, _export(*everything))
        store_retraction_notices(
            backend_conn,
            [
                RetractionNotice(record_id=str(r), nature=RetractionNature.RETRACTION)
                for r in range(1001, 1101)
            ],
        )

        # 2 of 100 findable is over 1%, though it is 1% of the 200 stored.
        with pytest.raises(
            ValueError, match="no longer carries 2 of the 100 stored notices a lookup can find"
        ):
            import_retraction_watch_export(backend_conn, _export(*everything[2:]))

    def test_a_second_import_waits_for_the_lock(self, backend_conn_pair):
        # On PostgreSQL only the lock stops it: an advisory lock blocks no
        # write, so an import that skipped it would run beside the other.
        first, second = backend_conn_pair
        ensure_schema(first)
        if is_sqlite(first):
            first.execute("PRAGMA busy_timeout = 100")
        else:
            execute(first, "SET lock_timeout = '100ms'")
            first.commit()
        # Held by `second` until its transaction ends.
        _lock_retraction_notices(second)

        try:
            with pytest.raises(Exception, match="database is locked|due to lock timeout"):
                import_retraction_watch_export(first, _export("1"))
        finally:
            second.rollback()

        assert _stored_ids(first) == set()


# ---------------------------------------------------------------------------
# Grants and author affiliations
# ---------------------------------------------------------------------------


class TestGrantAndAffiliationStorage:
    """The PubMed metadata graft's child tables, on both backends."""

    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def test_grants_and_affiliations_round_trip(self, backend_conn):
        store_publication(
            backend_conn,
            _pub(pmid="1"),
            grants=[
                Grant(agency="NHLBI", grant_id="R01", country="United States", source="pubmed")
            ],
            affiliations=[
                AuthorAffiliation(
                    author="Smith, J", affiliation="St Elsewhere", position=0, source="pubmed"
                )
            ],
        )

        pub_id = get_publication_by_pmid(backend_conn, "1").id
        grants = get_grants(backend_conn, pub_id)
        assert [(g.agency, g.grant_id, g.country) for g in grants] == [
            ("NHLBI", "R01", "United States")
        ]
        affiliations = get_author_affiliations(backend_conn, pub_id)
        assert [(a.author, a.affiliation, a.position) for a in affiliations] == [
            ("Smith, J", "St Elsewhere", 0)
        ]

    def test_a_grant_with_null_columns_round_trips(self, backend_conn):
        store_publication(
            backend_conn, _pub(pmid="1"), grants=[Grant(agency="Wellcome Trust", source="pubmed")]
        )

        stored = get_grants(backend_conn, get_publication_by_pmid(backend_conn, "1").id)
        assert (stored[0].agency, stored[0].grant_id, stored[0].country) == (
            "Wellcome Trust",
            None,
            None,
        )

    def test_re_storing_does_not_duplicate(self, backend_conn):
        for _ in range(3):
            store_publication(
                backend_conn,
                _pub(pmid="1"),
                grants=[Grant(agency="NHLBI", grant_id="R01", source="pubmed")],
            )

        assert _count(backend_conn, "publication_grants") == 1

    def test_a_record_without_grants_does_not_erase_them(self, backend_conn):
        store_publication(
            backend_conn, _pub(pmid="1"), grants=[Grant(agency="NHLBI", source="pubmed")]
        )
        store_publication(backend_conn, _pub(pmid="1", sources=["biorxiv"]))

        assert _count(backend_conn, "publication_grants") == 1

    def test_a_split_identity_merge_relocates_child_rows(self, backend_conn):
        """Consolidation must move the child rows before deleting their parent.

        Both backends enforce foreign keys, so a grant left pointing at the
        dropped publication makes the DELETE raise and aborts the whole store —
        on PostgreSQL that also poisons the connection for everything after it.
        """
        store_publication(backend_conn, _pub(doi="10.1/x", sources=["openalex"]))
        store_publication(
            backend_conn,
            _pub(pmid="1"),
            grants=[Grant(agency="NHLBI", source="pubmed")],
            affiliations=[
                AuthorAffiliation(author="Smith, J", affiliation="St Elsewhere", source="pubmed")
            ],
        )

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="1"))

        assert _count(backend_conn, "publications") == 1
        kept = get_publication_by_doi(backend_conn, "10.1/x")
        assert [g.agency for g in get_grants(backend_conn, kept.id)] == ["NHLBI"]
        assert [a.author for a in get_author_affiliations(backend_conn, kept.id)] == ["Smith, J"]

    def test_the_kept_rows_children_win_a_merge(self, backend_conn):
        store_publication(
            backend_conn,
            _pub(doi="10.1/x", sources=["openalex"]),
            grants=[Grant(agency="Keep Foundation", source="pubmed")],
        )
        store_publication(
            backend_conn, _pub(pmid="1"), grants=[Grant(agency="Drop Foundation", source="pubmed")]
        )

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="1"))

        kept = get_publication_by_doi(backend_conn, "10.1/x")
        assert [g.agency for g in get_grants(backend_conn, kept.id)] == ["Keep Foundation"]
        assert _count(backend_conn, "publication_grants") == 1

    def test_two_sources_grants_coexist(self, backend_conn):
        """Scoping by publication alone made the last sync win, silently."""
        store_publication(
            backend_conn, _pub(pmid="1"), grants=[Grant(agency="NHLBI", source="pubmed")]
        )
        store_publication(
            backend_conn,
            _pub(pmid="1", sources=["openalex"]),
            grants=[Grant(agency="Wellcome Trust", source="openalex")],
        )

        stored = get_grants(backend_conn, get_publication_by_pmid(backend_conn, "1").id)
        assert sorted((g.source, g.agency) for g in stored) == [
            ("openalex", "Wellcome Trust"),
            ("pubmed", "NHLBI"),
        ]

    def test_re_syncing_one_source_leaves_the_other_alone(self, backend_conn):
        store_publication(
            backend_conn,
            _pub(pmid="1", sources=["openalex"]),
            grants=[Grant(agency="Wellcome Trust", source="openalex")],
        )
        for agency in ("Typo Foundation", "NHLBI"):
            store_publication(
                backend_conn, _pub(pmid="1"), grants=[Grant(agency=agency, source="pubmed")]
            )

        stored = get_grants(backend_conn, get_publication_by_pmid(backend_conn, "1").id)
        assert sorted(g.agency for g in stored) == ["NHLBI", "Wellcome Trust"]

    def test_consolidation_moves_only_sources_the_keep_row_lacks(self, backend_conn):
        store_publication(
            backend_conn,
            _pub(doi="10.1/x"),
            grants=[Grant(agency="Keep NHLBI", source="pubmed")],
        )
        store_publication(
            backend_conn,
            _pub(pmid="1"),
            grants=[
                Grant(agency="Drop NHLBI", source="pubmed"),
                Grant(agency="Wellcome Trust", source="openalex"),
            ],
        )

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="1"))

        kept = get_publication_by_doi(backend_conn, "10.1/x")
        assert sorted(g.agency for g in get_grants(backend_conn, kept.id)) == [
            "Keep NHLBI",
            "Wellcome Trust",
        ]
        assert _count(backend_conn, "publication_grants") == 2


# ---------------------------------------------------------------------------
# A record with neither DOI nor PMID (#794)
# ---------------------------------------------------------------------------


class TestARecordIdDeduplicates:
    """A source's own record ID finds the row a DOI or PMID cannot (#794)."""

    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def test_a_keyless_record_is_stored_once(self, backend_conn):
        for _ in range(3):
            store_publication(
                backend_conn,
                _pub(title="A preprint", sources=["europepmc"]),
                record_id=("europepmc", "PPR:PPR123"),
            )

        assert _count(backend_conn, "publications") == 1
        assert _count(backend_conn, "publication_record_ids") == 1

    def test_the_second_store_is_a_merge(self, backend_conn):
        first = store_publication(backend_conn, _pub(), record_id=("openalex", "W1"))
        second = store_publication(backend_conn, _pub(journal="Cell"), record_id=("openalex", "W1"))

        assert (first, second) == ("added", "merged")

    def test_one_id_in_two_sources_names_two_records(self, backend_conn):
        store_publication(backend_conn, _pub(), record_id=("openalex", "W1"))
        store_publication(backend_conn, _pub(), record_id=("europepmc", "W1"))

        assert _count(backend_conn, "publications") == 2
        assert _count(backend_conn, "publication_record_ids") == 2

    def test_a_keyless_row_joins_the_doi_row_once_the_record_gains_a_doi(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1/x", title="By DOI"))
        store_publication(
            backend_conn, _pub(title="Keyless", journal="Cell"), record_id=("openalex", "W1")
        )
        assert _count(backend_conn, "publications") == 2

        store_publication(backend_conn, _pub(doi="10.1/x"), record_id=("openalex", "W1"))

        assert _count(backend_conn, "publications") == 1
        kept = get_publication_by_doi(backend_conn, "10.1/x")
        assert (kept.title, kept.journal) == ("By DOI", "Cell")
        ph = placeholder(backend_conn)
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            ("W1",),
        )
        assert owner == kept.id

    def test_three_rows_one_work_become_one(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1/x", title="By DOI"))
        store_publication(backend_conn, _pub(pmid="9", title="By PMID"))
        store_publication(backend_conn, _pub(title="Keyless"), record_id=("openalex", "W1"))
        assert _count(backend_conn, "publications") == 3

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"), record_id=("openalex", "W1"))

        assert _count(backend_conn, "publications") == 1
        kept = get_publication_by_doi(backend_conn, "10.1/x")
        assert (kept.title, kept.pmid) == ("By DOI", "9")

    def test_the_pmid_row_is_kept_before_the_record_id_row(self, backend_conn):
        store_publication(backend_conn, _pub(pmid="9", title="By PMID"))
        store_publication(backend_conn, _pub(title="Keyless"), record_id=("openalex", "W1"))

        store_publication(backend_conn, _pub(pmid="9"), record_id=("openalex", "W1"))

        assert _count(backend_conn, "publications") == 1
        assert get_publication_by_pmid(backend_conn, "9").title == "By PMID"

    def test_the_pmid_row_holding_the_id_is_consolidated_once(self, backend_conn):
        # The PMID lookup and the record-ID lookup find the same row, which is
        # folded into the DOI row. A second fold of the gone row would change
        # nothing visible; the re-fetch test below pins the dedupe itself.
        store_publication(backend_conn, _pub(doi="10.1/x"))
        store_publication(backend_conn, _pub(pmid="9"), record_id=("openalex", "W1"))

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"), record_id=("openalex", "W1"))

        assert _count(backend_conn, "publications") == 1
        assert _count(backend_conn, "publication_record_ids") == 1

    def test_a_re_fetch_of_a_keyed_record_keeps_its_row_and_children(self, backend_conn):
        # The DOI and the record ID find the same row: it must not be
        # consolidated into itself, which would delete it.
        store_publication(
            backend_conn,
            _pub(doi="10.1/x"),
            [FullTextSource(publication_id=0, source="oa", url="http://x/1", format="pdf")],
            record_id=("openalex", "W1"),
        )

        result = store_publication(backend_conn, _pub(doi="10.1/x"), record_id=("openalex", "W1"))

        assert result == "merged"
        assert _count(backend_conn, "publications") == 1
        assert _count(backend_conn, "fulltext_sources") == 1
        assert _count(backend_conn, "publication_record_ids") == 1

    def test_a_row_keeps_every_id_it_was_given(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1/x"), record_id=("openalex", "W1"))
        store_publication(backend_conn, _pub(doi="10.1/x"), record_id=("europepmc", "PPR:PPR1"))

        store_publication(backend_conn, _pub(title="Again"), record_id=("openalex", "W1"))
        store_publication(backend_conn, _pub(title="Again"), record_id=("europepmc", "PPR:PPR1"))

        assert _count(backend_conn, "publications") == 1
        assert _count(backend_conn, "publication_record_ids") == 2

    def _owner(self, conn, record_id: str) -> int:
        ph = placeholder(conn)
        return fetch_scalar(
            conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            (record_id,),
        )

    def _rows(self, conn) -> list[tuple]:
        return [
            (r["title"], r["doi"], r["pmid"])
            for r in fetch_all(conn, "SELECT title, doi, pmid FROM publications ORDER BY id")
        ]

    def test_an_id_now_naming_another_doi_never_merges_two_papers(self, backend_conn, caplog):
        # The source moves its ID to a work whose DOI already has its own row
        # (OpenAlex merging a preprint into its journal version). The row the
        # ID first named keeps its DOI; the ID follows the record's DOI.
        store_publication(backend_conn, _pub(doi="10.1/x", title="Preprint"))
        store_publication(backend_conn, _pub(doi="10.1/x"), record_id=("openalex", "W1"))
        store_publication(backend_conn, _pub(doi="10.1/y", title="Journal"))

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(
                backend_conn, _pub(doi="10.1/y"), record_id=("openalex", "W1")
            )

        assert result == "merged"
        assert self._rows(backend_conn) == [
            ("Preprint", "10.1/x", None),
            ("Journal", "10.1/y", None),
        ]
        assert self._owner(backend_conn, "W1") == get_publication_by_doi(backend_conn, "10.1/y").id
        assert "openalex:W1 moves from publication" in caplog.text

    def test_an_id_now_naming_a_new_doi_adds_the_paper(self, backend_conn):
        store_publication(
            backend_conn, _pub(doi="10.1/x", title="Preprint"), record_id=("openalex", "W1")
        )

        result = store_publication(
            backend_conn, _pub(doi="10.1/y", title="Journal"), record_id=("openalex", "W1")
        )

        assert result == "added"
        assert self._rows(backend_conn) == [
            ("Preprint", "10.1/x", None),
            ("Journal", "10.1/y", None),
        ]
        assert self._owner(backend_conn, "W1") == get_publication_by_doi(backend_conn, "10.1/y").id

    def test_an_id_now_naming_another_pmid_never_merges_two_papers(self, backend_conn):
        store_publication(backend_conn, _pub(pmid="1", title="First"), record_id=("openalex", "W1"))
        store_publication(backend_conn, _pub(pmid="2", title="Second"))

        store_publication(backend_conn, _pub(pmid="2"), record_id=("openalex", "W1"))

        assert self._rows(backend_conn) == [("First", None, "1"), ("Second", None, "2")]
        assert self._owner(backend_conn, "W1") == get_publication_by_pmid(backend_conn, "2").id

    def test_an_id_row_conflicting_with_the_pmid_rows_doi_is_kept(self, backend_conn):
        # The record names no DOI, but the PMID row it joins has one, and the
        # ID's row has another: folding them would lose one DOI.
        store_publication(
            backend_conn, _pub(doi="10.1/x", title="ID row"), record_id=("openalex", "W1")
        )
        store_publication(backend_conn, _pub(doi="10.1/y", pmid="2", title="PMID row"))

        store_publication(backend_conn, _pub(pmid="2"), record_id=("openalex", "W1"))

        assert self._rows(backend_conn) == [("ID row", "10.1/x", None), ("PMID row", "10.1/y", "2")]
        assert self._owner(backend_conn, "W1") == get_publication_by_pmid(backend_conn, "2").id

    def test_an_id_row_with_the_same_or_no_doi_still_joins(self, backend_conn):
        store_publication(backend_conn, _pub(doi="10.1/x", title="By DOI"))
        store_publication(
            backend_conn, _pub(pmid="9", title="ID row"), record_id=("openalex", "W1")
        )

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"), record_id=("openalex", "W1"))

        assert self._rows(backend_conn) == [("By DOI", "10.1/x", "9")]

    def test_an_id_stored_meanwhile_by_another_writer_fails_the_store(
        self, backend_conn, monkeypatch
    ):
        # Another connection commits the ID between this store's lookup and
        # its insert. Ignoring the conflict would leave this row unkeyed, a
        # duplicate for good (#794 again); failing rolls the store back.
        store_publication(backend_conn, _pub(title="Theirs"), record_id=("openalex", "W1"))
        storage = sys.modules["bmlib.publications.storage"]
        real = storage.fetch_one

        def blind(conn, sql, params=()):
            return None if "publication_record_ids" in sql else real(conn, sql, params)

        monkeypatch.setattr(storage, "fetch_one", blind)

        with pytest.raises(Exception, match="(?i)unique"):
            store_publication(backend_conn, _pub(title="Ours"), record_id=("openalex", "W1"))

        monkeypatch.undo()
        assert [r[0] for r in self._rows(backend_conn)] == ["Theirs"]

    @pytest.mark.parametrize(
        "record_id", [("", "W1"), ("openalex", ""), ("openalex", None), ("openalex",)]
    )
    def test_an_unusable_record_id_is_refused_before_anything_is_written(
        self, backend_conn, record_id
    ):
        with pytest.raises(ValueError, match="record_id"):
            store_publication(backend_conn, _pub(), record_id=record_id)

        assert _count(backend_conn, "publications") == 0


class TestADoiAndAPmidNamingTwoPapersNeverMergeThem:
    """A record whose DOI and PMID find two rows, either of which holds a
    different value of the other identifier, names two papers (#803): neither
    row is folded into the other, and the record merges into the DOI's row
    without its PMID or PMCID."""

    _WARNING = "name two papers; the record merges into publication"

    @staticmethod
    def _warning(
        conn, doi_row: tuple, pmid_row: tuple, record: str, children_to: tuple | None
    ) -> str:
        """The #803 line for rows given as (doi, pmid), the record as text, and
        the row taking its child rows given as (doi, pmid), or None for neither."""

        def row_id(row: tuple) -> int:
            found = get_publication_by_doi(conn, row[0]) if row[0] else None
            return (found or get_publication_by_pmid(conn, row[1])).id

        ids = [row_id(row) for row in (doi_row, pmid_row)]
        children = (
            f"its grants, affiliations and full-text URLs go to publication {row_id(children_to)}"
            if children_to
            else "both contradict it, so neither takes its grants, affiliations or full-text URLs"
        )
        return (
            f"{record} name two papers; the record merges into publication {ids[0]}"
            f" (doi {doi_row[0]}, pmid {doi_row[1]}) without its PMID or PMCID, and"
            f" publication {ids[1]} (doi {pmid_row[0]}, pmid {pmid_row[1]}) is kept apart;"
            f" {children}"
        )

    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def _rows(self, conn) -> list[tuple]:
        return [
            (r["title"], r["doi"], r["pmid"], r["journal"])
            for r in fetch_all(
                conn, "SELECT title, doi, pmid, journal FROM publications ORDER BY id"
            )
        ]

    def test_two_fully_keyed_papers_stay_apart(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x", pmid="5"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/y", pmid="9"))
        bad = _pub(title="Bad link", doi="10.1/x", pmid="9", pmcid="PMC9", journal="Cell")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(
                backend_conn,
                bad,
                [FullTextSource(publication_id=0, source="oa", url="http://x/1", format="pdf")],
            )

        assert result == "merged"
        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/x", "5", "Cell"),
            ("Paper B", "10.1/y", "9", None),
        ]
        ph = placeholder(backend_conn)
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM fulltext_sources WHERE url = {ph}",
            ("http://x/1",),
        )
        # Both rows contradict the record, so neither takes its full-text URL
        # (#824).
        assert owner is None
        # The PMCID came with the wrong link, so it is not given to Paper A.
        assert get_publication_by_doi(backend_conn, "10.1/x").pmcid is None
        # The caller's record holds what it was stored under, so its DOI finds
        # the row and nothing on it finds Paper B's (#888).
        assert (bad.doi, bad.pmid, bad.pmcid) == ("10.1/x", None, None)
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/x", "5"),
                ("10.1/y", "9"),
                "DOI 10.1/x and PMID 9 from pubmed",
                None,
            )
        ]

    def test_a_doi_row_without_a_pmid_does_not_take_the_other_paper_s(self, backend_conn, caplog):
        # The plain merge would write PMID 9 onto the DOI row, which the PMID
        # row already holds.
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/y", pmid="9"))

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"))

        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/x", None, None),
            ("Paper B", "10.1/y", "9", None),
        ]
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/x", None),
                ("10.1/y", "9"),
                "DOI 10.1/x and PMID 9 from pubmed",
                ("10.1/x", None),
            )
        ]

    def test_a_pmid_row_without_a_doi_is_kept_when_the_doi_row_has_a_pmid(self, backend_conn):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x", pmid="5"))
        store_publication(backend_conn, _pub(title="Paper B", pmid="9"))

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"))

        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/x", "5", None),
            ("Paper B", None, "9", None),
        ]

    def test_rows_with_no_conflicting_identifier_are_still_consolidated(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="By DOI", doi="10.1/x"))
        store_publication(backend_conn, _pub(title="By PMID", pmid="9"))

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"))

        assert self._rows(backend_conn) == [("By DOI", "10.1/x", "9", None)]
        assert self._WARNING not in caplog.text

    def test_the_record_id_follows_the_record_to_the_doi_row(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x", pmid="5"))
        store_publication(
            backend_conn,
            _pub(title="Paper B", doi="10.1/y", pmid="9"),
            record_id=("openalex", "W1"),
        )

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(
                backend_conn, _pub(doi="10.1/x", pmid="9"), record_id=("openalex", "W1")
            )

        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/x", "5", None),
            ("Paper B", "10.1/y", "9", None),
        ]
        a_id = get_publication_by_doi(backend_conn, "10.1/x").id
        b_id = get_publication_by_doi(backend_conn, "10.1/y").id
        # The move names the identifiers the DOI row holds, not the record's.
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/x", "5"),
                ("10.1/y", "9"),
                "DOI 10.1/x and PMID 9 from pubmed",
                None,
            ),
            f"Record ID openalex:W1 moves from publication {b_id} (doi 10.1/y, pmid 9)"
            f" to {a_id} (doi 10.1/x, pmid 5); the two are kept apart",
        ]
        ph = placeholder(backend_conn)
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            ("W1",),
        )
        assert owner == get_publication_by_doi(backend_conn, "10.1/x").id

    def test_a_row_only_the_record_id_finds_is_not_folded_into_the_doi_row(
        self, backend_conn, caplog
    ):
        # The keyless row is the record's own earlier copy (#794). Folded into
        # the DOI row, its URL and grants went to another paper, while this
        # fetch's went to the PMID row (#824 review).
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x", pmid="5"))
        store_publication(backend_conn, _pub(title="Paper B", pmid="9"))
        store_publication(
            backend_conn,
            _pub(title="Keyless"),
            [FullTextSource(publication_id=0, source="oa", url="http://x/early", format="pdf")],
            grants=[Grant(source="openalex", agency="NIH-early")],
            record_id=("openalex", "W1"),
        )

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(
                backend_conn,
                _pub(doi="10.1/x", pmid="9"),
                [FullTextSource(publication_id=0, source="oa", url="http://x/now", format="pdf")],
                grants=[Grant(source="openalex", agency="NIH-now")],
                record_id=("openalex", "W1"),
            )

        ph = placeholder(backend_conn)
        by_title = {
            r["title"]: (
                [g.agency for g in get_grants(backend_conn, r["id"])],
                [
                    u["url"]
                    for u in fetch_all(
                        backend_conn,
                        f"SELECT url FROM fulltext_sources WHERE publication_id = {ph}",
                        (r["id"],),
                    )
                ],
            )
            for r in fetch_all(backend_conn, "SELECT id, title FROM publications")
        }
        assert by_title == {
            "Paper A": ([], []),
            "Paper B": (["NIH-now"], ["http://x/now"]),
            "Keyless": (["NIH-early"], ["http://x/early"]),
        }
        a_id = get_publication_by_doi(backend_conn, "10.1/x").id
        keyless_id = fetch_scalar(
            backend_conn, f"SELECT id FROM publications WHERE title = {ph}", ("Keyless",)
        )
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/x", "5"),
                (None, "9"),
                "DOI 10.1/x and PMID 9 from pubmed",
                (None, "9"),
            ),
            f"Record ID openalex:W1 moves from publication {keyless_id} (doi None, pmid None)"
            f" to {a_id} (doi 10.1/x, pmid 5); the two are kept apart",
        ]
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            ("W1",),
        )
        assert owner == a_id

    def test_a_re_fetch_of_the_bad_link_changes_nothing_more(self, backend_conn):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/x", pmid="5"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/y", pmid="9"))
        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"))
        before = self._rows(backend_conn)

        store_publication(backend_conn, _pub(doi="10.1/x", pmid="9"))

        assert self._rows(backend_conn) == before


class TestARecordWhoseOtherIdentifierAnotherRowContradictsIsKeptApart:
    """A record whose DOI (or PMID) finds one row only, holding a different
    PMID (or DOI), names two papers with the second not yet stored (#806): it
    is stored apart, without the identifier that row holds, never merged into
    it with its other identifier dropped. Where its child rows go once a
    re-fetch, or a bad link, finds two papers' rows (#824) is pinned here too."""

    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def _rows(self, conn) -> list[tuple]:
        return [
            (r["title"], r["doi"], r["pmid"], r["pmcid"])
            for r in fetch_all(conn, "SELECT title, doi, pmid, pmcid FROM publications ORDER BY id")
        ]

    @staticmethod
    def _warning(conn, row: tuple, record: str, held: str, left_off: str) -> str:
        """The #806 line for the found row given as (doi, pmid)."""
        found = get_publication_by_pmid(conn, row[1])
        return (
            f"{record} name two papers; publication {found.id} (doi {row[0]}, pmid {row[1]})"
            f" holds the {held}, so the record is stored apart without {left_off}"
        )

    def test_a_doi_row_with_another_pmid_keeps_the_record_s_pmid_apart(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        bad = _pub(title="Paper B", doi="10.1/a", pmid="222", pmcid="PMC2")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(
                backend_conn,
                bad,
                [FullTextSource(publication_id=0, source="oa", url="http://x/b", format="pdf")],
            )

        assert result == "added"
        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/a", "111", None),
            ("Paper B", None, "222", "PMC2"),
        ]
        ph = placeholder(backend_conn)
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM fulltext_sources WHERE url = {ph}",
            ("http://x/b",),
        )
        assert owner == get_publication_by_pmid(backend_conn, "222").id
        # The caller's record holds what it was stored under: its DOI would
        # find Paper A's row (#888).
        assert (bad.doi, bad.pmid, bad.pmcid) == (None, "222", "PMC2")
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/a", "111"),
                "DOI 10.1/a and PMID 222 from pubmed",
                "DOI",
                "it",
            )
        ]

    def test_a_pmid_row_with_another_doi_keeps_the_record_s_doi_apart(self, backend_conn, caplog):
        # A preprint DOI on the PMID row, the journal DOI on the record: one
        # paper, perhaps, but merging would lose a DOI either way.
        store_publication(
            backend_conn, _pub(title="Preprint", doi="10.1101/a", pmid="111", pmcid="PMC1")
        )

        journal = _pub(title="Journal", doi="10.1/b", pmid="111", pmcid="PMC1")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(backend_conn, journal)

        assert result == "added"
        # The caller's record holds what it was stored under (#888).
        assert (journal.doi, journal.pmid, journal.pmcid) == ("10.1/b", None, None)
        # The PMCID goes with the PMID, which the first row holds.
        assert self._rows(backend_conn) == [
            ("Preprint", "10.1101/a", "111", "PMC1"),
            ("Journal", "10.1/b", None, None),
        ]
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1101/a", "111"),
                "DOI 10.1/b and PMID 111 from pubmed",
                "PMID",
                "its PMID or PMCID",
            )
        ]

    def test_a_pmcid_the_pmid_row_lacks_is_left_off_too(self, backend_conn):
        # The PMCID came with the PMID, which names the found row's paper, so
        # the row kept apart does not take it, and the found row is not
        # merged into (the rule #803 follows for the DOI row).
        store_publication(backend_conn, _pub(title="Preprint", doi="10.1101/a", pmid="111"))

        store_publication(
            backend_conn, _pub(title="Journal", doi="10.1/b", pmid="111", pmcid="PMC9")
        )

        assert self._rows(backend_conn) == [
            ("Preprint", "10.1101/a", "111", None),
            ("Journal", "10.1/b", None, None),
        ]

    def test_a_missing_or_equal_other_identifier_still_merges(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a"))
        store_publication(backend_conn, _pub(title="Paper C", pmid="333"))

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            results = [
                store_publication(backend_conn, _pub(doi="10.1/a", pmid="111")),
                store_publication(backend_conn, _pub(doi="10.1/a", pmid="111")),
                store_publication(backend_conn, _pub(pmid="111")),
                store_publication(backend_conn, _pub(doi="10.1/c", pmid="333")),
            ]

        assert results == ["merged"] * 4
        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/a", "111", None),
            ("Paper C", "10.1/c", "333", None),
        ]
        assert caplog.records == []

    def test_a_re_fetch_finds_both_rows_and_merges_by_the_two_row_rule(self, backend_conn, caplog):
        # Once kept apart, the record's DOI and PMID find two rows, so #803's
        # rule decides: the DOI row takes it, and no row is merged away.
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/a", pmid="222"))
        store_publication(backend_conn, _pub(title="Preprint", doi="10.1101/c", pmid="333"))
        store_publication(backend_conn, _pub(title="Journal", doi="10.1/d", pmid="333"))
        before = self._rows(backend_conn)
        caplog.clear()

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            results = [
                store_publication(backend_conn, _pub(doi="10.1/a", pmid="222")),
                store_publication(backend_conn, _pub(doi="10.1/d", pmid="333")),
            ]

        assert results == ["merged", "merged"]
        assert self._rows(backend_conn) == before
        a, b, preprint, journal = (
            r["id"] for r in fetch_all(backend_conn, "SELECT id FROM publications ORDER BY id")
        )
        # The found row held the DOI: the re-fetch goes back to it, not to the
        # row kept apart. It held the PMID: the re-fetch goes to the row kept
        # apart.
        assert [r.getMessage() for r in caplog.records] == [
            "DOI 10.1/a and PMID 222 from pubmed name two papers; the record merges into"
            f" publication {a} (doi 10.1/a, pmid 111) without its PMID or PMCID, and"
            f" publication {b} (doi None, pmid 222) is kept apart; its grants, affiliations"
            f" and full-text URLs go to publication {b}",
            "DOI 10.1/d and PMID 333 from pubmed name two papers; the record merges into"
            f" publication {journal} (doi 10.1/d, pmid None) without its PMID or PMCID, and"
            f" publication {preprint} (doi 10.1101/c, pmid 333) is kept apart; its grants,"
            f" affiliations and full-text URLs go to publication {journal}",
        ]

    @staticmethod
    def _children(conn) -> list[tuple]:
        """Each row's title with its grants, affiliations and full-text URLs."""
        out = []
        for r in fetch_all(conn, "SELECT id, title FROM publications ORDER BY id"):
            ph = placeholder(conn)
            out.append(
                (
                    r["title"],
                    [
                        (g.source, g.agency)
                        for g in get_grants(conn, r["id"])  # ordered by the helper
                    ],
                    [(a.source, a.author) for a in get_author_affiliations(conn, r["id"])],
                    [
                        f["url"]
                        for f in fetch_all(
                            conn,
                            f"SELECT url FROM fulltext_sources WHERE publication_id = {ph}"
                            " ORDER BY url",
                            (r["id"],),
                        )
                    ],
                )
            )
        return out

    @staticmethod
    def _store_with_children(conn, pub: Publication, tag: str) -> str:
        """Store *pub* with one PubMed grant, affiliation and URL named *tag*."""
        return store_publication(
            conn,
            pub,
            [FullTextSource(publication_id=0, source="oa", url=f"http://x/{tag}", format="pdf")],
            grants=[Grant(source="pubmed", agency=f"NIH-{tag}")],
            affiliations=[
                AuthorAffiliation(
                    source="pubmed", author=f"Au {tag}", affiliation="Uni", position=0
                )
            ],
        )

    def test_a_re_fetch_s_child_rows_go_to_the_row_its_first_fetch_made(self, backend_conn):
        # #824: by #803's rule the re-fetch merges into the DOI row, which in
        # the first case is Paper A. Before #824 that replaced Paper A's
        # same-source grants and affiliations with Paper B's and added B's
        # full-text URL to it; now each paper keeps its own. The re-fetch
        # carries new children, so storing them nowhere would fail too.
        store = self._store_with_children
        store(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"), "A")
        store(backend_conn, _pub(title="Preprint", doi="10.1101/c", pmid="333"), "P")
        for n in ("", "2"):  # the first fetch keeps each apart (#806), then a re-fetch
            store(backend_conn, _pub(title="Paper B", doi="10.1/a", pmid="222"), "B" + n)
            store(backend_conn, _pub(title="Journal", doi="10.1/d", pmid="333"), "J" + n)

        assert self._children(backend_conn) == [
            ("Paper A", [("pubmed", "NIH-A")], [("pubmed", "Au A")], ["http://x/A"]),
            ("Preprint", [("pubmed", "NIH-P")], [("pubmed", "Au P")], ["http://x/P"]),
            (
                "Paper B",
                [("pubmed", "NIH-B2")],
                [("pubmed", "Au B2")],
                ["http://x/B", "http://x/B2"],
            ),
            (
                "Journal",
                [("pubmed", "NIH-J2")],
                [("pubmed", "Au J2")],
                ["http://x/J", "http://x/J2"],
            ),
        ]

    def test_when_both_rows_contradict_it_neither_takes_its_child_rows(self, backend_conn):
        store = self._store_with_children
        store(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"), "A")
        store(backend_conn, _pub(title="Paper B", doi="10.1/b", pmid="222"), "B")

        assert store(backend_conn, _pub(doi="10.1/a", pmid="222"), "X") == "merged"

        assert self._children(backend_conn) == [
            ("Paper A", [("pubmed", "NIH-A")], [("pubmed", "Au A")], ["http://x/A"]),
            ("Paper B", [("pubmed", "NIH-B")], [("pubmed", "Au B")], ["http://x/B"]),
        ]

    @pytest.mark.parametrize("kind", ["grants", "affiliations"])
    def test_a_child_row_naming_no_source_is_refused_though_none_is_stored(
        self, backend_conn, kind
    ):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/b", pmid="222"))
        before = self._rows(backend_conn)
        child = {
            "grants": [Grant(source="", agency="NIH")],
            "affiliations": [
                AuthorAffiliation(source="", author="Au", affiliation="Uni", position=0)
            ],
        }

        # The journal is one the merge would write: unchanged, so it rolled back.
        record = _pub(title="X", doi="10.1/a", pmid="222", journal="Cell")
        with pytest.raises(ValueError, match="every row must name the source"):
            store_publication(backend_conn, record, **{kind: child[kind]})

        assert self._rows(backend_conn) == before
        assert get_publication_by_doi(backend_conn, "10.1/a").journal is None

    def test_the_record_id_moves_to_the_row_kept_apart(self, backend_conn, caplog):
        store_publication(
            backend_conn,
            _pub(title="Paper A", doi="10.1/a", pmid="111"),
            record_id=("openalex", "W1"),
        )

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(
                backend_conn,
                _pub(title="Paper B", doi="10.1/a", pmid="222"),
                record_id=("openalex", "W1"),
            )

        a_id = get_publication_by_doi(backend_conn, "10.1/a").id
        b_id = get_publication_by_pmid(backend_conn, "222").id
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/a", "111"),
                "DOI 10.1/a and PMID 222 from pubmed",
                "DOI",
                "it",
            ),
            f"Record ID openalex:W1 moves from publication {a_id} (doi 10.1/a, pmid 111)"
            f" to {b_id} (doi None, pmid 222); the two are kept apart",
        ]
        ph = placeholder(backend_conn)
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            ("W1",),
        )
        assert owner == b_id

        # A re-fetch finds both rows, so #803's rule takes the record, and its
        # record ID, back to the DOI row.
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            store_publication(
                backend_conn,
                _pub(title="Paper B", doi="10.1/a", pmid="222"),
                record_id=("openalex", "W1"),
            )

        assert caplog.records[-1].getMessage() == (
            f"Record ID openalex:W1 moves from publication {b_id} (doi None, pmid 222)"
            f" to {a_id} (doi 10.1/a, pmid 111); the two are kept apart"
        )
        owner = fetch_scalar(
            backend_conn,
            f"SELECT publication_id FROM publication_record_ids WHERE record_id = {ph}",
            ("W1",),
        )
        assert owner == a_id

    def test_a_keyless_row_the_record_id_finds_takes_the_record(self, backend_conn, caplog):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        store_publication(
            backend_conn, _pub(title="Keyless", sources=["openalex"]), record_id=("openalex", "W2")
        )

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(
                backend_conn, _pub(doi="10.1/a", pmid="222"), record_id=("openalex", "W2")
            )

        assert result == "merged"
        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/a", "111", None),
            ("Keyless", None, "222", None),
        ]
        # The keyless row does not conflict, so no record ID moves.
        assert [r.getMessage() for r in caplog.records] == [
            self._warning(
                backend_conn,
                ("10.1/a", "111"),
                "DOI 10.1/a and PMID 222 from pubmed",
                "DOI",
                "it",
            )
        ]


class TestARecordWithTheFoundRowsTitleIsThatRowsPaper:
    """#888: a record kept apart (#806) took its own title to a row keyed by
    the other identifier, so the paper that identifier names later merged into
    a row with another paper's title. A record whose title is the found row's
    describes that row's paper and merges into it without the identifier the
    row contradicts; only a different or an empty title keeps it apart."""

    @pytest.fixture(autouse=True)
    def _schema(self, backend_conn):
        ensure_schema(backend_conn)

    def _rows(self, conn) -> list[tuple]:
        return [
            (r["title"], r["doi"], r["pmid"], r["pmcid"])
            for r in fetch_all(conn, "SELECT title, doi, pmid, pmcid FROM publications ORDER BY id")
        ]

    def test_a_doi_row_with_the_record_s_title_takes_it_without_its_pmid(
        self, backend_conn, caplog
    ):
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        linked = _pub(title="Paper A", doi="10.1/a", pmid="222", pmcid="PMC2", abstract="A's")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(
                backend_conn,
                linked,
                [FullTextSource(publication_id=0, source="oa", url="http://x/a", format="pdf")],
            )

        assert result == "merged"
        assert self._rows(backend_conn) == [("Paper A", "10.1/a", "111", None)]
        a = get_publication_by_doi(backend_conn, "10.1/a")
        assert a.abstract == "A's"  # the record's fields fill the row it describes
        assert fetch_scalar(backend_conn, "SELECT publication_id FROM fulltext_sources") == a.id
        assert [r.getMessage() for r in caplog.records] == [
            f"DOI 10.1/a and PMID 222 from pubmed name two papers; publication {a.id} (doi"
            " 10.1/a, pmid 111) holds the DOI and the record's title, so the record merges"
            " into it without its PMID or PMCID"
        ]

        # The paper PMID 222 names arrives as its own record, under its own title.
        assert store_publication(backend_conn, _pub(title="Paper B", doi="10.1/b", pmid="222")) == (
            "added"
        )
        assert self._rows(backend_conn) == [
            ("Paper A", "10.1/a", "111", None),
            ("Paper B", "10.1/b", "222", None),
        ]

    def test_a_pmid_row_with_the_record_s_title_takes_it_without_its_doi(
        self, backend_conn, caplog
    ):
        store_publication(backend_conn, _pub(title="One trial", doi="10.1101/a", pmid="111"))
        journal = _pub(title="One trial", doi="10.1/b", pmid="111", pmcid="PMC1")

        with caplog.at_level(logging.WARNING, logger="bmlib.publications.storage"):
            result = store_publication(backend_conn, journal)

        assert result == "merged"
        # The PMCID came with the PMID, which is the row's own.
        assert self._rows(backend_conn) == [("One trial", "10.1101/a", "111", "PMC1")]
        found = get_publication_by_pmid(backend_conn, "111")
        assert [r.getMessage() for r in caplog.records] == [
            f"DOI 10.1/b and PMID 111 from pubmed name two papers; publication {found.id} (doi"
            " 10.1101/a, pmid 111) holds the PMID and the record's title, so the record merges"
            " into it without its DOI"
        ]

    @pytest.mark.parametrize(
        ("stored", "incoming"),
        [
            ("Paper A.", "paper  a"),  # PubMed's full stop, case, a doubled space
            ("*In vivo* imaging of β-cells", "In vivo imaging of β‐cells"),  # Markdown, a hyphen
            ("Café ﬁndings: a review", "Café findings — a review"),  # NFD, a ligature
        ],
    )
    def test_the_titles_are_compared_folded(self, backend_conn, stored, incoming):
        store_publication(backend_conn, _pub(title=stored, doi="10.1/a", pmid="111"))

        assert store_publication(backend_conn, _pub(title=incoming, doi="10.1/a", pmid="222")) == (
            "merged"
        )
        assert self._rows(backend_conn) == [(stored, "10.1/a", "111", None)]

    @pytest.mark.parametrize(
        ("stored", "incoming"),
        [
            ("Paper A", "Paper B"),
            ("Paper A", "Paper A: a correction"),
            ("", ""),  # no title says nothing about whose paper it is
            ("...", "?!"),  # nor does one that folds to nothing
        ],
    )
    def test_a_different_or_an_empty_title_still_keeps_the_record_apart(
        self, backend_conn, stored, incoming
    ):
        store_publication(backend_conn, _pub(title=stored, doi="10.1/a", pmid="111"))

        assert store_publication(backend_conn, _pub(title=incoming, doi="10.1/a", pmid="222")) == (
            "added"
        )
        assert self._rows(backend_conn) == [
            (stored, "10.1/a", "111", None),
            (incoming, None, "222", None),
        ]

    @pytest.mark.parametrize(
        ("title", "record", "stored_as"),
        [
            # Kept apart by the DOI row: the row has no DOI.
            ("Paper B", ("10.1/A", "222", "PMC2"), (None, "222", "PMC2")),
            # Kept apart by the PMID row: the row has no PMID or PMCID.
            ("Paper B", ("10.1/b", "111", "PMC2"), ("10.1/b", None, None)),
            # Merged by its title: the found row's own identifiers aside, as stored.
            ("Paper A", ("10.1/A", "222", "PMC2"), ("10.1/a", None, None)),
            ("Paper A", ("10.1/b", "111", "PMC2"), (None, "111", "PMC2")),
        ],
    )
    def test_the_caller_s_record_holds_the_identifiers_it_was_stored_under(
        self, backend_conn, title, record, stored_as
    ):
        # The store returns no id, so a caller finds the row by the record's
        # identifiers. One left off the row found another paper's row (#888).
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        doi, pmid, pmcid = record
        pub = _pub(title=title, doi=doi, pmid=pmid, pmcid=pmcid, abstract="the record's")

        store_publication(backend_conn, pub)

        assert (pub.doi, pub.pmid, pub.pmcid) == stored_as
        found = [
            get_publication_by_doi(backend_conn, pub.doi) if pub.doi else None,
            get_publication_by_pmid(backend_conn, pub.pmid) if pub.pmid else None,
        ]
        assert [p.abstract for p in found if p is not None] == ["the record's"]

    def test_a_record_merged_beside_two_papers_rows_holds_the_doi_row_s_identifiers(
        self, backend_conn
    ):
        # #803: the record merges into the DOI row without its PMID or PMCID.
        store_publication(backend_conn, _pub(title="Paper A", doi="10.1/a", pmid="111"))
        store_publication(backend_conn, _pub(title="Paper B", doi="10.1/b", pmid="222"))
        pub = _pub(doi="10.1/a", pmid="222", pmcid="PMC2")

        store_publication(backend_conn, pub)

        assert (pub.doi, pub.pmid, pub.pmcid) == ("10.1/a", None, None)
