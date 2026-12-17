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

"""Storage layer for publications — pure functions over DB-API connections.

Provides de-duplicating insert, lookup by DOI/PMID, and full-text source
management.  Merging fills NULL fields from incoming records and appends
new sources, but never overwrites existing non-NULL values.

Works on both backends :mod:`bmlib.db` supports.  Placeholders come from
:func:`bmlib.db.placeholder`, and the one genuinely dialect-specific need —
reading back the id of a freshly inserted row — is handled by
:func:`_insert_publication` (``cur.lastrowid`` on SQLite, ``RETURNING id`` on
PostgreSQL).  All other SQL here is written in the intersection of the two
dialects.

Commit semantics: the public write functions (:func:`store_publication`,
:func:`add_fulltext_source`) each run inside a :func:`bmlib.db.transaction`
block. Called with no transaction open on the connection they commit exactly
once; when the connection is already inside a transaction — a caller-managed
``transaction(conn)`` block, or pending auto-begun writes from an earlier
bare ``execute()`` — they join it, leaving the commit (and the batch
boundary) to the caller. Bulk ingestion (see :mod:`bmlib.publications.sync`)
relies on this to batch a whole day of records into a single commit.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import string
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from bmlib.citations.passage_match import normalize_with_offsets
from bmlib.db import (
    execute,
    executemany,
    fetch_all,
    fetch_one,
    is_sqlite,
    placeholder,
    placeholders,
    transaction,
)
from bmlib.publications.models import AuthorAffiliation, FullTextSource, Grant, Publication

logger = logging.getLogger(__name__)

# What two spellings of one title differ by, beside what the fold removes (see `_title_key`).
_TITLE_KEY_DROPPED = frozenset(string.punctuation + " ")


def _now_iso() -> str:
    """Return the current UTC datetime as an ISO string."""
    return datetime.now(tz=UTC).isoformat()


# ---------------------------------------------------------------------------
# Identifier normalization
# ---------------------------------------------------------------------------

# Prefixes that sources sometimes prepend to a DOI. Stripped so the same
# work fetched from different sources dedups to a single canonical key.
_DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)


def _normalize_doi(doi: str | None) -> str | None:
    """Return a canonical, case-folded DOI, or ``None``.

    DOIs are case-insensitive (per the DOI handbook), but different sources
    disagree on case: PubMed preserves the registered form (often mixed
    case), while OpenAlex lower-cases everything. Storing and looking up a
    single canonical form (lower-case, prefix- and whitespace-stripped) is
    what makes cross-source deduplication actually work.
    """
    if not doi:
        return None
    d = doi.strip()
    lowered = d.lower()
    for prefix in _DOI_PREFIXES:
        if lowered.startswith(prefix):
            d = d[len(prefix) :]
            break
    d = d.strip().lower()
    return d or None


def _normalize_pmid(pmid: str | None) -> str | None:
    """Return a whitespace-stripped PMID, or ``None`` for an empty value."""
    if not pmid:
        return None
    return pmid.strip() or None


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _optional_column(row: Any, name: str) -> Any:
    """Read a column that may be absent, returning None if it is.

    Columns added after a release only reach an existing database via
    :func:`~bmlib.publications.schema.ensure_schema`. Reads should not fall
    over on a database whose owner has upgraded bmlib but not yet re-run it —
    sqlite3.Row raises IndexError for an unknown key, dicts raise KeyError.
    """
    try:
        return row[name]
    except (IndexError, KeyError):
        return None


def _row_to_publication(row: Any) -> Publication:
    """Convert a DB row (sqlite3.Row or dict-like) to a Publication."""
    return Publication(
        id=row["id"],
        title=row["title"],
        doi=row["doi"],
        pmid=row["pmid"],
        pmcid=_optional_column(row, "pmcid"),
        abstract=row["abstract"],
        authors=json.loads(row["authors"]) if row["authors"] else [],
        journal=row["journal"],
        publication_date=row["publication_date"],
        publication_types=json.loads(row["publication_types"]) if row["publication_types"] else [],
        keywords=json.loads(row["keywords"]) if row["keywords"] else [],
        is_open_access=bool(row["is_open_access"]),
        license=row["license"],
        sources=json.loads(row["sources"]) if row["sources"] else [],
        first_seen_source=row["first_seen_source"],
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
    )


def _insert_publication(conn: Any, pub: Publication, now: str) -> int:
    """Insert a new publication and return the row id.

    SQLite reports the new id on the cursor; PostgreSQL has no ``lastrowid``,
    so the id is asked for with ``RETURNING`` instead.
    """
    # One mapping, so the column list and the values cannot drift apart — a
    # hand-counted placeholder run has to be edited in three places whenever a
    # column is added, and only the database notices when it isn't.
    values = {
        "doi": pub.doi,
        "pmid": pub.pmid,
        "pmcid": pub.pmcid,
        "title": pub.title,
        "abstract": pub.abstract,
        "authors": json.dumps(pub.authors),
        "journal": pub.journal,
        "publication_date": pub.publication_date,
        "publication_types": json.dumps(pub.publication_types),
        "keywords": json.dumps(pub.keywords),
        "is_open_access": bool(pub.is_open_access),
        "license": pub.license,
        "sources": json.dumps(pub.sources),
        "first_seen_source": pub.first_seen_source,
        "created_at": now,
        "updated_at": now,
    }
    sqlite = is_sqlite(conn)
    columns = ", ".join(values)
    sql = f"INSERT INTO publications ({columns}) VALUES ({placeholders(conn, len(values))})"
    if not sqlite:
        sql += " RETURNING id"

    cur = execute(conn, sql, tuple(values.values()))
    if sqlite:
        return cur.lastrowid
    row = cur.fetchone()
    return row["id"] if isinstance(row, dict) else row[0]


def _merge_publication(
    conn: Any,
    existing: Any,
    incoming: Publication,
    now: str,
) -> None:
    """Merge an incoming publication into an existing DB row.

    - Appends new sources from incoming to existing sources list.
    - Fills NULL fields from incoming via COALESCE-style logic.
    - Never overwrites existing non-NULL fields.
    """
    ph = placeholder(conn)

    # Merge sources lists
    existing_sources = json.loads(existing["sources"]) if existing["sources"] else []
    for src in incoming.sources:
        if src not in existing_sources:
            existing_sources.append(src)
    merged_sources = json.dumps(existing_sources)

    # Merge authors: keep existing if non-empty, else take incoming
    existing_authors = existing["authors"]
    if not existing_authors or existing_authors == "[]":
        merged_authors = json.dumps(incoming.authors)
    else:
        merged_authors = existing_authors

    # Merge publication_types: keep existing if non-empty
    existing_pub_types = existing["publication_types"]
    if not existing_pub_types or existing_pub_types == "[]":
        merged_pub_types = json.dumps(incoming.publication_types)
    else:
        merged_pub_types = existing_pub_types

    # Merge keywords: keep existing if non-empty
    existing_keywords = existing["keywords"]
    if not existing_keywords or existing_keywords == "[]":
        merged_keywords = json.dumps(incoming.keywords)
    else:
        merged_keywords = existing_keywords

    execute(
        conn,
        "UPDATE publications SET"
        f"  doi = COALESCE(doi, {ph}),"
        f"  pmid = COALESCE(pmid, {ph}),"
        f"  pmcid = COALESCE(pmcid, {ph}),"
        f"  abstract = COALESCE(abstract, {ph}),"
        f"  authors = {ph},"
        f"  journal = COALESCE(journal, {ph}),"
        f"  publication_date = COALESCE(publication_date, {ph}),"
        f"  publication_types = {ph},"
        f"  keywords = {ph},"
        # Open access is a one-way latch: once any source reports it, keep it.
        # Written as OR rather than a CASE on ``= 0`` because PostgreSQL stores
        # this as a real BOOLEAN, which does not compare against an integer.
        f"  is_open_access = (is_open_access OR {ph}),"
        f"  license = COALESCE(license, {ph}),"
        f"  sources = {ph},"
        f"  updated_at = {ph}"
        f" WHERE id = {ph}",
        (
            incoming.doi,
            incoming.pmid,
            incoming.pmcid,
            incoming.abstract,
            merged_authors,
            incoming.journal,
            incoming.publication_date,
            merged_pub_types,
            merged_keywords,
            bool(incoming.is_open_access),
            incoming.license,
            merged_sources,
            now,
            existing["id"],
        ),
    )


# ---------------------------------------------------------------------------
# Grants and affiliations
# ---------------------------------------------------------------------------

# The two child tables carry no UNIQUE constraint on their natural key, and
# that is deliberate. ``UNIQUE(publication_id, source, agency, grant_id)``
# looks like the obvious guard against a re-sync duplicating rows, but every
# column of a grant proper is nullable and both backends treat NULL as
# *distinct* in a unique index — so ``(1, 'pubmed', NULL, 'R01')`` inserts
# twice and the constraint protects nothing while appearing to. An expression
# index over ``COALESCE``d columns would work on both backends, but there is
# nothing left for it to catch: the fetcher collapses PubMed's verbatim repeats
# at parse time, and :func:`_replace_child_rows` below is idempotent per
# source. Both of those are reachable from a test; a unique index that has to
# be written around three nullable columns is not obviously correct at a
# glance, which is how the original trap looked too.


def _replace_child_rows(
    conn: Any,
    table: str,
    publication_id: int,
    columns: Sequence[str],
    rows: Sequence[tuple[Any, ...]],
    now: str,
) -> None:
    """Replace rows in *table* for each source present in *rows*.

    Each element of *rows* is ``(source, *values)``, with *values* matching
    *columns*. Rows are grouped by source, and each group replaces only that
    source's existing rows — every other source's are left alone. This is what
    lets PubMed's grants and OpenAlex's coexist; scoping by publication alone
    made the stored set depend on whichever source synced last, flip-flopping
    on every sync with no error and no warning.

    Delete-then-insert rather than insert-if-absent, so re-syncing one source
    is both idempotent and self-correcting: a corrected grant supersedes the
    stale one instead of accumulating beside it.

    Does nothing when *rows* is empty — there is no source to scope the delete
    to, and an absent ``<GrantList>`` means the record did not carry the data
    rather than that the funding was withdrawn.

    Raises:
        ValueError: If any row names no source. Every row must say who
            asserted it; :func:`_group_by_source` says why this is raised
            rather than stored.
    """
    if not rows:
        return
    by_source = _group_by_source(table, rows)

    ph = placeholder(conn)
    named = ("publication_id", "source", *columns, "created_at")
    sql = f"INSERT INTO {table} ({', '.join(named)}) VALUES ({placeholders(conn, len(named))})"

    for source, group in by_source.items():
        execute(
            conn,
            f"DELETE FROM {table} WHERE publication_id = {ph} AND source = {ph}",
            (publication_id, source),
        )
        # One round trip for the group rather than one per row: a PubMed day is
        # thousands of records each carrying an affiliation per author, and on
        # PostgreSQL every ``execute`` is a network round trip.
        executemany(conn, sql, [(publication_id, source, *row, now) for row in group])


def _group_by_source(
    table: str, rows: Sequence[tuple[Any, ...]]
) -> dict[Any, list[tuple[Any, ...]]]:
    """Group *rows*, each ``(source, *values)``, by source.

    Raises:
        ValueError: If any row names no source.
    """
    # A row whose source is missing has nowhere to live. Scoping is the whole
    # mechanism here, so an unnamed row is one no later sync can ever replace:
    # it is not merely unlabelled, it is permanently stuck, accumulating a
    # duplicate beside the correctly-labelled row on every subsequent sync.
    #
    # ``None`` would be caught by the NOT NULL column, but ``""`` is what the
    # dataclass defaults to and the column accepts it happily — so the check
    # lives here, where both fail the same way and the message can say what to
    # do. ``sync()`` stamps the source for every fetcher (see
    # ``sync._stamp_source``); a caller reaching this function directly is the
    # one who has to set it.
    by_source: dict[Any, list[tuple[Any, ...]]] = {}
    for source, *values in rows:
        if not source:
            raise ValueError(
                f"{table}: every row must name the source that asserted it, got {source!r}. "
                "Set Grant.source / AuthorAffiliation.source, or let sync() stamp it."
            )
        by_source.setdefault(source, []).append(tuple(values))
    return by_source


def _relocate_child_rows(conn: Any, table: str, keep_id: int, drop_id: int) -> None:
    """Move *drop_id*'s rows in *table* onto *keep_id*, per source.

    Called before the drop row is deleted. Both backends enforce foreign keys
    (:func:`~bmlib.db.connect_sqlite` sets ``PRAGMA foreign_keys=ON``), so a row
    still pointing at the doomed publication makes the ``DELETE`` raise and
    aborts the whole store — every child must be off the drop row first.

    A source the keep row already has wins, so the drop row's rows for that
    source are discarded; sources the keep row lacks move across. That is
    :func:`_merge_publication`'s "fill, never overwrite" rule at source
    granularity — merging two rows' accounts of what PubMed said would produce
    a set PubMed never asserted, while a source only the drop row saw is real
    information the keep row should gain.

    Returns immediately when the two ids are equal. The caller only reaches
    here having established they differ, but the whole method rests on that:
    the DELETE's subquery reads the keep row's sources while the DELETE itself
    removes the drop row's, and those sets are disjoint *only* because the ids
    are. Were they ever the same, the subquery would match every row it is
    about to delete, the DELETE would wipe the publication's entire set and the
    UPDATE would find nothing left to move — total loss, silently. Two lines to
    make that unreachable by construction rather than by a caller's invariant.
    """
    if keep_id == drop_id:
        return

    ph = placeholder(conn)
    # Discard first, so the surviving rows can move in one unconditional
    # statement. (An anti-join UPDATE would work too, but "delete what loses,
    # move what is left" needs no correlated subquery on either backend.)
    execute(
        conn,
        f"DELETE FROM {table} WHERE publication_id = {ph}"
        f" AND source IN (SELECT source FROM {table} WHERE publication_id = {ph})",
        (drop_id, keep_id),
    )
    execute(
        conn,
        f"UPDATE {table} SET publication_id = {ph} WHERE publication_id = {ph}",
        (keep_id, drop_id),
    )


def get_grants(conn: Any, publication_id: int) -> list[Grant]:
    """Return the funding awards stored for a publication.

    Args:
        conn: An open DB-API connection.
        publication_id: The publication's row id.

    Returns:
        Every :class:`~bmlib.publications.models.Grant` on record, in insertion
        order; an empty list when none were stored.
    """
    ph = placeholder(conn)
    rows = fetch_all(
        conn,
        "SELECT id, publication_id, source, agency, grant_id, country FROM publication_grants"
        f" WHERE publication_id = {ph} ORDER BY id",
        (publication_id,),
    )
    return [
        Grant(
            id=row["id"],
            publication_id=row["publication_id"],
            source=row["source"],
            agency=row["agency"],
            grant_id=row["grant_id"],
            country=row["country"],
        )
        for row in rows
    ]


def get_author_affiliations(conn: Any, publication_id: int) -> list[AuthorAffiliation]:
    """Return the author affiliations stored for a publication.

    Args:
        conn: An open DB-API connection.
        publication_id: The publication's row id.

    Returns:
        Every :class:`~bmlib.publications.models.AuthorAffiliation` on record,
        ordered by author position so the first and senior authors are found at
        the ends; an empty list when none were stored.
    """
    ph = placeholder(conn)
    rows = fetch_all(
        conn,
        "SELECT id, publication_id, source, author, affiliation, position"
        f" FROM publication_affiliations WHERE publication_id = {ph} ORDER BY position, id",
        (publication_id,),
    )
    return [
        AuthorAffiliation(
            id=row["id"],
            publication_id=row["publication_id"],
            source=row["source"],
            author=row["author"],
            affiliation=row["affiliation"],
            position=row["position"],
        )
        for row in rows
    ]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _consolidate_rows(conn: Any, keep: Any, drop: Any, now: str) -> None:
    """Merge the *drop* row into the *keep* row, then delete *drop*.

    Used when an incoming record carries identifiers (DOI, PMID, record ID)
    that currently point at different existing rows (a "split identity" that
    arises when a work is indexed by one identifier before its cross-reference
    to the other exists). Without this, a DOI/PMID split makes the subsequent
    ``COALESCE`` merge write the drop row's identifier onto the keep row and hit
    the UNIQUE constraint, aborting the write and leaving the duplicates
    stranded forever; a keyless row the record ID finds would stay a duplicate.

    Ordering matters: the drop row is deleted *before* its identifier is merged
    onto the keep row, so the unique index is free when the merge runs (both
    backends enforce UNIQUE per statement, so no intermediate commit is
    needed). The whole consolidation runs inside :func:`store_publication`'s
    transaction, so a failure part-way through is fully rollback-able and
    cannot lose the drop row's data.
    """
    ph = placeholder(conn)
    keep_id = keep["id"]
    drop_id = drop["id"]

    # Move the drop row's full-text sources onto the keep row, skipping any URL
    # the keep row already has — moving those would violate
    # UNIQUE(publication_id, url). The leftovers on the drop row are then
    # removed. (SQLite could say this as UPDATE OR IGNORE, but PostgreSQL has
    # no such form and the explicit anti-join reads the same on both.)
    execute(
        conn,
        f"UPDATE fulltext_sources SET publication_id = {ph}"
        f" WHERE publication_id = {ph}"
        f"   AND url NOT IN (SELECT url FROM fulltext_sources WHERE publication_id = {ph})",
        (keep_id, drop_id, keep_id),
    )
    execute(conn, f"DELETE FROM fulltext_sources WHERE publication_id = {ph}", (drop_id,))

    # Same for the grant and affiliation rows — every child must be off the drop
    # row before it is deleted, or the foreign key stops the DELETE.
    _relocate_child_rows(conn, "publication_grants", keep_id, drop_id)
    _relocate_child_rows(conn, "publication_affiliations", keep_id, drop_id)
    # Record IDs all move: UNIQUE(source, record_id) means the keep row holds
    # none of the drop row's, and a row may hold several of one source's.
    execute(
        conn,
        f"UPDATE publication_record_ids SET publication_id = {ph} WHERE publication_id = {ph}",
        (keep_id, drop_id),
    )

    # Snapshot the drop row's data, delete the row (freeing its unique
    # identifier), then fold its data into the keep row.
    drop_pub = _row_to_publication(drop)
    execute(conn, f"DELETE FROM publications WHERE id = {ph}", (drop_id,))
    _merge_publication(conn, keep, drop_pub, now)


def _identifiers_conflict(row: Any, others: Sequence[Any]) -> bool:
    """Whether *row* holds a DOI or PMID that differs from one of *others*'.

    *others* are the incoming :class:`Publication` and the rows its DOI and
    PMID found; a missing value on either side is no conflict.
    """

    def value(item: Any, key: str) -> Any:
        return getattr(item, key) if isinstance(item, Publication) else item[key]

    return any(
        row[key] is not None
        and any(value(o, key) is not None and value(o, key) != row[key] for o in others)
        for key in ("doi", "pmid")
    )


def _title_key(title: str | None) -> str:
    """*title* as two sources' spellings of one title compare equal: folded as a quoted
    passage is (case, accents, typographic dashes and quotes), with ASCII punctuation and
    white space dropped, so PubMed's closing full stop and its Markdown marks do not count.
    Empty for a title that says nothing."""
    folded, _ = normalize_with_offsets(title or "")
    return "".join(c for c in folded if c not in _TITLE_KEY_DROPPED)


def store_publication(
    conn: Any,
    pub: Publication,
    fulltext_sources: Sequence[FullTextSource] | None = None,
    *,
    grants: Sequence[Grant] | None = None,
    affiliations: Sequence[AuthorAffiliation] | None = None,
    record_id: tuple[str, str] | None = None,
) -> str:
    """Store a publication, de-duplicating by DOI, then PMID, then record ID.

    DOIs and PMIDs are normalized (see :func:`_normalize_doi` /
    :func:`_normalize_pmid`) before lookup and storage so the same work fetched
    from different sources — which disagree on DOI case and prefixes — resolves
    to a single row. ``pub`` is mutated in place to hold the canonical forms of
    the identifiers it was stored under: one left off its row (below) is
    ``None`` afterwards, so its DOI or PMID finds the row again (#888).

    A DOI row and a PMID row found apart are consolidated into the DOI's,
    unless either holds a different value of the other identifier: then they
    are two papers and the record's link is wrong (#803). Both are kept, the
    record merges into the DOI's row without its PMID or PMCID, and a WARNING
    names both rows and the record's source. Its full-text URLs, grants and
    affiliations go to the row holding no DOI or PMID that differs from the
    record's, which may be the PMID's row, and to neither row when both
    contradict it (#824). When the DOI (or PMID) finds one row only, and that
    row holds a different PMID (or DOI), the record is stored apart from it
    without the identifier that row holds (#806); a PMCID is left off with its
    PMID, and a WARNING names that row. Unless the record carries that row's
    title (:func:`_title_key`): then it is that row's paper, and merges into
    it without the identifier the row contradicts (#888). A row only the
    record ID finds beside two papers' rows is kept apart too, and the ID
    moves to the DOI row.

    The whole store (row consolidation, insert/merge, full-text sources, grants
    and affiliations) is one atomic transaction. Standalone calls commit on
    return; calls made inside a caller's ``transaction(conn)`` block join it,
    deferring the commit to the caller (see the module docstring).

    Args:
        conn: An open DB-API connection.
        pub: The publication to store; mutated in place to hold the canonical
            identifiers it was stored under.
        fulltext_sources: Full-text locations to record alongside it. These
            accumulate — every source's URLs are kept. Like ``grants`` and
            ``affiliations``, they go to the row agreeing with the record, or
            nowhere, when two papers' rows were found (above).
        grants: Funding awards. Supplying any **replaces** the stored rows for
            each ``source`` those rows name, leaving every other source's
            alone; supplying none leaves everything untouched (see
            :func:`_replace_child_rows`). Every row must name its source.
        affiliations: Author affiliations, with the same replace-per-source
            rule.
        record_id: ``(source, id)``, the source's own ID for the record (an
            OpenAlex work ``"W123"``, a Europe PMC ``"PPR:PPR123"``). It finds
            the row again when the record carries neither DOI nor PMID (#794),
            and is kept beside the row; a row may hold several. Rows the DOI,
            the PMID and the record ID find apart are consolidated into one,
            the DOI's row kept first, then the PMID's, except a DOI row and a
            PMID row that name two papers (above). A DOI or PMID outranks
            it: a row the ID finds holding a different DOI or PMID is another
            paper, kept apart, and the ID moves to this record's row with a
            WARNING. An ID another writer stored since the lookup raises the
            driver's integrity error, rolling the store back.

    Returns:
        ``"added"`` for a new record, or ``"merged"`` if an existing record was
        found and updated.

    Raises:
        ValueError: If a grant or affiliation names no source, or *record_id*
            is not a tuple of two non-empty strings.
    """
    if record_id is not None and not (
        isinstance(record_id, tuple)
        and len(record_id) == 2
        and all(isinstance(part, str) and part for part in record_id)
    ):
        raise ValueError(f"record_id must be (source, id), two non-empty strings: {record_id!r}")
    now = _now_iso()
    ph = placeholder(conn)

    pub.doi = _normalize_doi(pub.doi)
    pub.pmid = _normalize_pmid(pub.pmid)

    with transaction(conn):
        # Look up by each identifier independently so we can detect a split
        # identity (two or three identifiers pointing at different rows).
        found = [
            fetch_one(conn, f"SELECT * FROM publications WHERE doi = {ph}", (pub.doi,))
            if pub.doi
            else None,
            fetch_one(conn, f"SELECT * FROM publications WHERE pmid = {ph}", (pub.pmid,))
            if pub.pmid
            else None,
            fetch_one(
                conn,
                "SELECT p.* FROM publications p JOIN publication_record_ids r"
                f" ON r.publication_id = p.id WHERE r.source = {ph} AND r.record_id = {ph}",
                record_id,
            )
            if record_id
            else None,
        ]
        # One entry per row, in priority order: a row two lookups find (every
        # re-fetch of a keyed record) would be deleted if consolidated into
        # itself, so each row appears once.
        rows: list[Any] = []
        for row in found[:2]:
            if row is not None and all(row["id"] != kept["id"] for kept in rows):
                rows.append(row)
        # A DOI row and a PMID row, either of which holds a different value of
        # the other identifier, are two papers, and the record's link between
        # them is wrong (#803): neither outranks the other, so the PMID row is
        # kept apart and the record merges into the DOI row without its PMID,
        # and without its PMCID, which came with the same link.
        incoming = pub
        # Where the record's grants, affiliations and full-text URLs go: its own
        # row, unless two papers' rows were found (below).
        to_own_row = True
        children_to = None
        if len(rows) == 2 and _identifiers_conflict(rows[1], [pub, rows[0]]):
            doi_row, pmid_row = rows
            rows = [doi_row]
            # Those belong to the record's paper, which may not be the DOI row
            # (#824): they go to the row agreeing with the record (at most one
            # can), so a re-fetch returns them to where its first fetch put
            # them, and nowhere when both rows contradict it.
            to_own_row = False
            agreeing = [r for r in (doi_row, pmid_row) if not _identifiers_conflict(r, [pub])]
            if agreeing:
                children_to = agreeing[0]["id"]
            logger.warning(
                "DOI %s and PMID %s from %s name two papers; the record merges into"
                " publication %s (doi %s, pmid %s) without its PMID or PMCID, and"
                " publication %s (doi %s, pmid %s) is kept apart; %s",
                pub.doi,
                pub.pmid,
                pub.first_seen_source,
                doi_row["id"],
                doi_row["doi"],
                doi_row["pmid"],
                pmid_row["id"],
                pmid_row["doi"],
                pmid_row["pmid"],
                f"its grants, affiliations and full-text URLs go to publication {children_to}"
                if agreeing
                else "both contradict it, so neither takes its grants, affiliations or"
                " full-text URLs",
            )
            incoming = dataclasses.replace(pub, pmid=None, pmcid=None)
        elif len(rows) == 1 and _identifiers_conflict(rows[0], [pub]):
            # The one row the DOI (or PMID) found holds a different PMID (or
            # DOI): the same wrong link with the second paper not yet stored
            # (#806). Merging would drop the record's other identifier, so the
            # record is stored apart, without the identifier that row holds
            # under UNIQUE (a PMCID goes with its PMID).
            (other,) = rows
            by_doi = found[0] is not None
            without_doi = dataclasses.replace(pub, doi=None)
            without_pmid = dataclasses.replace(pub, pmid=None, pmcid=None)
            # Unless the record carries that row's title: then it describes that
            # row's paper and its other identifier is the wrong one. Kept apart,
            # it would put this title on a row keyed by another paper's
            # identifier, which that paper's own record later merges into (#888).
            same_paper = _title_key(pub.title) != "" and _title_key(pub.title) == _title_key(
                other["title"]
            )
            if same_paper:
                incoming = without_pmid if by_doi else without_doi
            else:
                rows = []
                incoming = without_doi if by_doi else without_pmid
            logger.warning(
                "DOI %s and PMID %s from %s name two papers; publication %s (doi %s,"
                " pmid %s) holds the %s%s",
                pub.doi,
                pub.pmid,
                pub.first_seen_source,
                other["id"],
                other["doi"],
                other["pmid"],
                "DOI" if by_doi else "PMID",
                " and the record's title, so the record merges into it without "
                + ("its PMID or PMCID" if by_doi else "its DOI")
                if same_paper
                else ", so the record is stored apart without "
                + ("it" if by_doi else "its PMID or PMCID"),
            )
        by_record_id = found[2]
        moved_from = None
        if by_record_id is not None and all(by_record_id["id"] != kept["id"] for kept in rows):
            # A DOI or PMID outranks a source's ID: the row the ID named is
            # another paper, kept as it is, and the ID moves to the record. So is
            # any row it named beside two papers' rows: folded into the DOI row,
            # which may be the other paper, its child rows would go there (#824).
            if not to_own_row or _identifiers_conflict(by_record_id, [pub, *rows]):
                moved_from = by_record_id
            else:
                rows.append(by_record_id)

        existing = rows[0] if rows else None
        for drop in rows[1:]:
            # Split identity: consolidate into the first row found, then re-read
            # it, since the merge reads the keep row's current lists.
            _consolidate_rows(conn, existing, drop, now)
            existing = fetch_one(
                conn, f"SELECT * FROM publications WHERE id = {ph}", (rows[0]["id"],)
            )

        if existing is not None:
            _merge_publication(conn, existing, incoming, now)
            pub_id = existing["id"]
            result = "merged"
        else:
            pub_id = _insert_publication(conn, incoming, now)
            result = "added"
        # The row is found again by the record's identifiers, so the record
        # holds the ones it was stored under: one left off the row names
        # another paper's row (#888).
        pub.doi, pub.pmid, pub.pmcid = incoming.doi, incoming.pmid, incoming.pmcid

        if record_id and moved_from is not None:
            # The row as stored: the record's own DOI or PMID may not be on it.
            dest = fetch_one(conn, f"SELECT doi, pmid FROM publications WHERE id = {ph}", (pub_id,))
            logger.warning(
                "Record ID %s:%s moves from publication %s (doi %s, pmid %s) to %s"
                " (doi %s, pmid %s); the two are kept apart",
                *record_id,
                moved_from["id"],
                moved_from["doi"],
                moved_from["pmid"],
                pub_id,
                dest["doi"],
                dest["pmid"],
            )
            execute(
                conn,
                f"UPDATE publication_record_ids SET publication_id = {ph}"
                f" WHERE source = {ph} AND record_id = {ph}",
                (pub_id, *record_id),
            )
        elif record_id and by_record_id is None:
            # A plain INSERT: an ID another writer stored since the lookup must
            # fail this store, not leave its row unkeyed. A found ID is already
            # on this row, or consolidation moved it here.
            execute(
                conn,
                "INSERT INTO publication_record_ids"
                " (publication_id, source, record_id, created_at)"
                f" VALUES ({placeholders(conn, 4)})",
                (pub_id, *record_id, now),
            )

        grant_rows = [(g.source, g.agency, g.grant_id, g.country) for g in grants or ()]
        affiliation_rows = [
            (a.source, a.author, a.affiliation, a.position) for a in affiliations or ()
        ]
        if to_own_row:
            children_to = pub_id
        if children_to is None:
            # Stored nowhere, but a row naming no source is still refused.
            _group_by_source("publication_grants", grant_rows)
            _group_by_source("publication_affiliations", affiliation_rows)
        else:
            for fts in fulltext_sources or ():
                add_fulltext_source(conn, children_to, fts.source, fts.url, fts.format, fts.version)
            _replace_child_rows(
                conn,
                "publication_grants",
                children_to,
                ("agency", "grant_id", "country"),
                grant_rows,
                now,
            )
            _replace_child_rows(
                conn,
                "publication_affiliations",
                children_to,
                ("author", "affiliation", "position"),
                affiliation_rows,
                now,
            )

    return result


def get_publication_by_doi(conn: Any, doi: str) -> Publication | None:
    """Look up a publication by DOI, or return None.

    The DOI is normalized before lookup so a query using any case or prefix
    variant matches the canonical stored form.
    """
    ph = placeholder(conn)
    row = fetch_one(conn, f"SELECT * FROM publications WHERE doi = {ph}", (_normalize_doi(doi),))
    if row is None:
        return None
    return _row_to_publication(row)


def get_publication_by_pmid(conn: Any, pmid: str) -> Publication | None:
    """Look up a publication by PMID, or return None."""
    ph = placeholder(conn)
    row = fetch_one(conn, f"SELECT * FROM publications WHERE pmid = {ph}", (_normalize_pmid(pmid),))
    if row is None:
        return None
    return _row_to_publication(row)


def add_fulltext_source(
    conn: Any,
    publication_id: int,
    source: str,
    url: str,
    fmt: str,
    version: str | None = None,
) -> bool:
    """Add a full-text source for a publication.

    Commits when called standalone; joins the caller's open transaction
    otherwise (see the module docstring).

    Returns ``True`` if the record was inserted, ``False`` if the
    (publication_id, url) pair already exists. An existing row of the same
    *source* that names no version takes *version*: bioRxiv's ``/pubs`` stores
    a v1 PDF unversioned, and ``/details`` later sends the same URL as ``"1"``
    (#341). A row already labelled keeps its label.
    """
    now = _now_iso()
    params = (publication_id, source, url, fmt, version, now)
    ph = placeholder(conn)
    with transaction(conn):
        cur = execute(
            conn,
            "INSERT INTO fulltext_sources"
            " (publication_id, source, url, format, version, created_at)"
            f" VALUES ({placeholders(conn, len(params))})"
            " ON CONFLICT (publication_id, url) DO NOTHING",
            params,
        )
        inserted = cur.rowcount > 0
        if not inserted and version is not None:
            execute(
                conn,
                f"UPDATE fulltext_sources SET version = {ph}"
                f" WHERE publication_id = {ph} AND url = {ph} AND source = {ph}"
                " AND version IS NULL",
                (version, publication_id, url, source),
            )
    return inserted
