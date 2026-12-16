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

"""Data models for the publications module.

Defines dataclasses for publications, full-text sources, download tracking,
and sync status reporting.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from bmlib.fulltext.models import FullTextSourceEntry


def _now_utc() -> datetime:
    """Return the current UTC datetime."""
    return datetime.now(tz=UTC)


def _parse_datetime(value: str | datetime | None) -> datetime:
    """Parse an ISO datetime string, or return UTC now if None."""
    if value is None:
        return _now_utc()
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _require_text(value: object, field_name: str) -> str:
    """Read a ``TEXT NOT NULL`` column a stored row must carry.

    The counterpart of :func:`_require_datetime` for the string columns of
    :class:`PartCheckpoint`, and it exists for the same reason: ``str(value)``
    accepts everything. A null ``part_key`` becomes the literal ``"None"``,
    which matches no planned part, so resume degrades to re-fetching every
    unfinished day in full — a cost with no error, which is the one outcome
    this family of rules is written to prevent.

    Raises
    ------
    ValueError
        If *value* is absent, ``None``, not a string, or blank.
    """
    if value is None:
        raise ValueError(
            f"{field_name} is required and must not be None;"
            " it is NOT NULL in the schema, so a row lacking it is malformed"
        )
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string, got {type(value).__name__}")
    if not value.strip():
        raise ValueError(f"{field_name} must not be blank")
    return value


def _require_count(value: object, field_name: str, *, minimum: int) -> int:
    """Read an ``INTEGER NOT NULL`` column a stored row must carry.

    ``int(value)`` reports neither the column nor the row on a bad value, and
    raises ``TypeError`` rather than ``ValueError`` on ``None`` — so a caller
    writing the documented ``except ValueError`` does not catch it (#99).
    SQLite enforces no column affinity, so a text value does reach an
    ``INTEGER NOT NULL`` column intact.

    ``bool`` is rejected rather than silently read as 0 or 1: it is an ``int``
    subclass, so nothing else here would catch it.

    Raises
    ------
    ValueError
        If *value* is absent, ``None``, not an integer, or below *minimum*.
    """
    if value is None:
        raise ValueError(
            f"{field_name} is required and must not be None;"
            " it is NOT NULL in the schema, so a row lacking it is malformed"
        )
    if isinstance(value, bool) or not isinstance(value, int | str):
        raise ValueError(f"{field_name} must be an integer, got {type(value).__name__}")
    try:
        number = int(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a readable integer: {value!r}") from exc
    if number < minimum:
        raise ValueError(f"{field_name} must be at least {minimum}, got {number}")
    return number


def _optional_count(value: object, field_name: str) -> int | None:
    """Read a nullable count column, refusing a value bmlib could not have written.

    ``None`` is a state, not a fault: for ``download_days.peak_count`` it is
    the row an earlier bmlib wrote (#346). Anything else must be a
    non-negative ``int`` — ``type(...) is int``, so a ``bool`` is refused, and
    a digit string too, which is where this differs from
    :func:`_require_count`: ``sync()`` reads the column with the same
    ``type(...) is int`` test, and a model that accepted ``"105"`` would hand
    back a peak the rule itself refuses to compare against.

    Raises
    ------
    ValueError
        If *value* is neither ``None`` nor a non-negative integer.
    """
    if value is None:
        return None
    if type(value) is not int or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer or None")
    return value


def _require_datetime(value: object, field_name: str) -> datetime:
    """Parse a timestamp a stored row must carry, rather than inventing one.

    The strict counterpart to :func:`_parse_datetime`, for a column that is
    ``NOT NULL`` in both DDLs *and* is read by a rule that decides whether
    work may be skipped. Substituting *now* there is not a neutral default:
    it is the single most durable-looking value
    :func:`~bmlib.publications.sync._day_was_over_when_fetched` can be handed,
    so the day is never fetched again (#98). The selection path guards the
    same column in the opposite direction — a value it cannot read, or one in
    the future, fails closed with a warning — and the model must not disagree
    with the rule about what an absent value means.

    A dict lacking the key did not come from the database, so this is
    malformed input rather than a state to paper over.

    Every rejection is a ``ValueError`` naming *field_name*, which is the
    whole contract this function offers. Delegating straight to
    :func:`_parse_datetime` did not deliver it: a non-string escaped as
    ``TypeError`` from ``fromisoformat``, so a caller writing the documented
    ``except ValueError`` got an uncaught crash, and an unreadable string
    raised ``Invalid isoformat string: ''`` — which names neither the column
    nor the row, leaving a bulk deserialiser nothing to report. A plain
    ``date`` is the trap worth naming: ``isinstance(datetime_value, date)``
    is true but the converse is not, so it looks accepted and is not.

    Parameters
    ----------
    value:
        The raw value from the dict. Typed ``object`` because refusing what
        it may turn out to be is this function's entire job.
    field_name:
        The column being read, interpolated into every message.

    Raises
    ------
    ValueError
        If *value* is absent, ``None``, not a timestamp, or unreadable.
    """
    if value is None:
        raise ValueError(
            f"{field_name} is required and must not be None;"
            " it is NOT NULL in the schema, so a row lacking it is malformed"
        )
    if not isinstance(value, str | datetime):
        raise ValueError(
            f"{field_name} must be an ISO 8601 string or a datetime, got {type(value).__name__}"
        )
    try:
        return _parse_datetime(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} is not a readable ISO 8601 timestamp: {value!r}") from exc


# ---------------------------------------------------------------------------
# Core publication model
# ---------------------------------------------------------------------------


@dataclass
class Publication:
    """A biomedical publication record."""

    title: str
    sources: list[str]
    first_seen_source: str

    doi: str | None = None
    pmid: str | None = None
    abstract: str | None = None
    authors: list[str] = field(default_factory=list)
    journal: str | None = None
    publication_date: str | None = None
    publication_types: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    is_open_access: bool = False
    license: str | None = None
    created_at: datetime = field(default_factory=_now_utc)
    updated_at: datetime = field(default_factory=_now_utc)
    id: int | None = None

    # New fields go last, never next to the field they read best beside.
    # Downstream projects construct this positionally; inserting ``pmcid``
    # after ``pmid`` — where it belongs on grounds of taste — silently shifts
    # every later argument, so a caller's abstract lands in ``pmcid``. Appending
    # cannot disturb an existing call.
    pmcid: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "title": self.title,
            "doi": self.doi,
            "pmid": self.pmid,
            "pmcid": self.pmcid,
            "abstract": self.abstract,
            "authors": self.authors,
            "journal": self.journal,
            "publication_date": self.publication_date,
            "publication_types": self.publication_types,
            "keywords": self.keywords,
            "is_open_access": self.is_open_access,
            "license": self.license,
            "sources": self.sources,
            "first_seen_source": self.first_seen_source,
            "created_at": self.created_at.isoformat(),
            "updated_at": self.updated_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Publication:
        """Deserialise from a dictionary produced by :meth:`to_dict`."""
        return cls(
            id=data.get("id"),
            title=data["title"],
            doi=data.get("doi"),
            pmid=data.get("pmid"),
            pmcid=data.get("pmcid"),
            abstract=data.get("abstract"),
            authors=data.get("authors", []),
            journal=data.get("journal"),
            publication_date=data.get("publication_date"),
            publication_types=data.get("publication_types", []),
            keywords=data.get("keywords", []),
            is_open_access=data.get("is_open_access", False),
            license=data.get("license"),
            sources=data["sources"],
            first_seen_source=data["first_seen_source"],
            created_at=_parse_datetime(data.get("created_at")),
            updated_at=_parse_datetime(data.get("updated_at")),
        )


# ---------------------------------------------------------------------------
# Full-text source
# ---------------------------------------------------------------------------


@dataclass
class FullTextSource:
    """A full-text source for a publication (e.g. PMC XML, publisher PDF)."""

    publication_id: int
    source: str
    url: str
    format: str

    version: str | None = None
    retrieved_at: datetime | None = None
    created_at: datetime = field(default_factory=_now_utc)
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "publication_id": self.publication_id,
            "source": self.source,
            "url": self.url,
            "format": self.format,
            "version": self.version,
            "retrieved_at": self.retrieved_at.isoformat() if self.retrieved_at else None,
            "created_at": self.created_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FullTextSource:
        """Deserialise from a dictionary produced by :meth:`to_dict`."""
        return cls(
            id=data.get("id"),
            publication_id=data["publication_id"],
            source=data["source"],
            url=data["url"],
            format=data["format"],
            version=data.get("version"),
            retrieved_at=(
                _parse_datetime(data["retrieved_at"]) if data.get("retrieved_at") else None
            ),
            created_at=_parse_datetime(data.get("created_at")),
        )


# ---------------------------------------------------------------------------
# Funding and affiliation (child rows of a publication)
# ---------------------------------------------------------------------------


@dataclass
class Grant:
    """A funding award backing a publication, from PubMed's ``<GrantList>``.

    Every field is optional because PubMed's own records are: a grant may name
    an agency with no award id, or an award id with no country. A grant naming
    neither an agency nor an id carries no information and is not stored.

    ``source`` names the publication source that asserted this grant (e.g.
    ``"pubmed"``). It is what scopes storage: re-storing a source's grants
    replaces that source's rows and leaves every other source's alone, so two
    sources' funding data coexist instead of overwriting each other on
    alternate syncs. :func:`~bmlib.publications.sync.sync` fills it in from the
    record's own source, so a fetcher cannot forget it; a caller reaching
    :func:`~bmlib.publications.storage.store_publication` directly must set it.

    ``publication_id`` defaults to 0 so a fetcher can build one before the
    publication has a row. On the way in it is **ignored** — the stored row
    takes its id from the publication, and the object you passed is *not*
    mutated (unlike ``store_publication``'s ``pub`` argument, which is). Read
    the persisted form back with
    :func:`~bmlib.publications.storage.get_grants`, whose results carry both
    ``publication_id`` and ``id``.
    """

    agency: str | None = None
    grant_id: str | None = None
    country: str | None = None
    source: str = ""
    publication_id: int = 0
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "publication_id": self.publication_id,
            "source": self.source,
            "agency": self.agency,
            "grant_id": self.grant_id,
            "country": self.country,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Grant:
        """Deserialise from a dictionary produced by :meth:`to_dict`."""
        return cls(
            id=data.get("id"),
            publication_id=data.get("publication_id", 0),
            source=data.get("source", ""),
            agency=data.get("agency"),
            grant_id=data.get("grant_id"),
            country=data.get("country"),
        )


@dataclass
class AuthorAffiliation:
    """One author's stated affiliation, from PubMed's ``<AffiliationInfo>``.

    One row per *(author, affiliation)* pair — an author listing three
    institutions produces three of these. That is the relational shape, and it
    makes "which papers have an author at this institution?" a single join
    rather than a scan through nested JSON.

    Only ``publication_id`` is indexed, which serves the read this module
    performs (a publication's own rows). A search *by* institution is a table
    scan until a consumer adds its own index — deliberately left to them,
    because an affiliation is long free text for which the useful index is
    trigram or full-text, and both are backend-specific and costly to maintain
    for callers who never run that query.

    ``position`` is the author's 0-based index in the ``<AuthorList>``. It is
    carried because first-author and senior-author affiliations are the ones a
    conflict-of-interest check cares about, and the name alone cannot recover
    the ordering.

    ``author`` is formatted exactly as
    :attr:`~bmlib.publications.models.Publication.authors` formats it
    (``"Last, Fore"``), so the two can be matched **by name**. Not by index:
    ``position`` counts every ``<Author>`` element, including the
    ``<CollectiveName>`` consortia that ``authors`` omits, so the two lists
    differ in length whenever one is present.

    ``affiliation`` is Markdown, read by the same walker as the title and
    abstract — an ``<Affiliation>`` shares ``<ArticleTitle>``'s content model
    and can carry a superscript footnote marker. It is therefore escaped like
    any other prose, which matters here in a way it does not for a title:
    matching this column against an institution name obtained elsewhere must
    compare against the escaped form.

    ``source`` and ``publication_id`` behave exactly as :class:`Grant`'s do —
    the first scopes storage to the source that asserted the row, the second is
    ignored on the way in. Read the persisted form back with
    :func:`~bmlib.publications.storage.get_author_affiliations`.
    """

    author: str
    affiliation: str
    position: int = 0
    source: str = ""
    publication_id: int = 0
    id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "publication_id": self.publication_id,
            "source": self.source,
            "author": self.author,
            "affiliation": self.affiliation,
            "position": self.position,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AuthorAffiliation:
        """Deserialise from a dictionary produced by :meth:`to_dict`."""
        return cls(
            id=data.get("id"),
            publication_id=data.get("publication_id", 0),
            source=data.get("source", ""),
            author=data["author"],
            affiliation=data["affiliation"],
            position=data.get("position", 0),
        )


# ---------------------------------------------------------------------------
# Download tracking
# ---------------------------------------------------------------------------


@dataclass
class DownloadDay:
    """Tracks download status for a single source on a single date."""

    source: str
    date: str
    status: str
    record_count: int

    downloaded_at: datetime = field(default_factory=_now_utc)
    last_verified_at: datetime | None = None
    id: int | None = None
    peak_count: int | None = None
    """The most records any fetch of this day has stored since the column was
    first written, or ``None`` for a row written before bmlib kept it (#346).
    ``sync()`` refuses a re-fetch of an unfinished day storing fewer than half
    of it while the day is inside its refusal window, ``settle_days`` + 30
    days after it ended. A ``None`` peak is held to nothing for a source
    declaring ``settle_days`` and to ``record_count`` otherwise (#446)."""

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "id": self.id,
            "source": self.source,
            "date": self.date,
            "status": self.status,
            "record_count": self.record_count,
            "downloaded_at": self.downloaded_at.isoformat(),
            "last_verified_at": (
                self.last_verified_at.isoformat() if self.last_verified_at else None
            ),
            "peak_count": self.peak_count,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DownloadDay:
        """Deserialise from a dictionary produced by :meth:`to_dict`.

        ``downloaded_at`` is required, unlike the dataclass default that
        stamps *now* for a freshly constructed row: that default describes a
        fetch which has just happened, whereas here the row was already
        stored, and inventing a timestamp for it fails open against the
        durability rule that reads the column (#98). See
        :func:`_require_datetime`.

        Raises
        ------
        KeyError
            If ``source``, ``date``, ``status`` or ``record_count`` is absent.
            ``last_verified_at`` cannot raise it — the read is guarded by
            ``.get()``, and an absent or unreadable value there means
            "recheck this day", which fails closed.
        ValueError
            If ``downloaded_at`` is absent, ``None``, not a timestamp, or
            unreadable, or ``peak_count`` is present and not a non-negative
            integer. Every rejection names the field; see
            :func:`_require_datetime` and :func:`_optional_count`. An absent
            ``peak_count`` reads as ``None``: a dict an earlier ``to_dict``
            produced carries no such key, and its row had no peak.
        """
        return cls(
            id=data.get("id"),
            source=data["source"],
            date=data["date"],
            status=data["status"],
            record_count=data["record_count"],
            downloaded_at=_require_datetime(data.get("downloaded_at"), "downloaded_at"),
            last_verified_at=(
                _parse_datetime(data["last_verified_at"]) if data.get("last_verified_at") else None
            ),
            peak_count=_optional_count(data.get("peak_count"), "peak_count"),
        )


# ---------------------------------------------------------------------------
# Simple status / result types (no to_dict needed)
# ---------------------------------------------------------------------------


DayStatus = Literal["completed", "failed"]
"""The two values ``download_days.status`` may hold.

Deliberately *not* the type of :attr:`FetchResult.status`. That field takes
whatever a fetcher returns, including a third-party one registered through
``register_source()``, so it stays a bare ``str`` and is validated at the
boundary; this alias types the value only after that validation, so that
writing an unrecognised status into the table is a type error. A status the
table does not recognise is not a cosmetic problem: ``_days_needing_fetch()``
treats anything that is not ``"completed"`` as needing a re-fetch, so an
unrecognised value silently changes which days are ever fetched again.
"""


@dataclass
class FetchResult:
    """Result of fetching records from a source for a given date."""

    source: str
    date: str
    record_count: int
    status: str
    error: str | None = None
    note: str | None = None
    """Something the caller should know about a day that still completed.

    A shortfall too small to fail on is the case this exists for: the day is
    recorded as done, and without a returned value the only trace was one log
    line, so no caller could answer "which of my completed days came up
    short?" afterwards. Declared last, for positional stability.
    """


@dataclass
class SyncProgress:
    """Progress report during a sync operation."""

    source: str
    date: str
    records_processed: int
    records_total: int
    status: str
    message: str | None = None


@dataclass
class SyncReport:
    """Summary report after completing a sync operation.

    ``sources_synced`` lists every source whose sync loop ran to completion —
    including sources where individual days failed (a fetcher error records a
    failed day and moves on). Check ``errors`` for per-day failures; a source
    is only absent from this list when no fetcher was found for it, its settle
    period could not be read, or its config does not hold the parameter its
    days are recorded under (``SourceDescriptor.ledger_param``), each of which
    also adds an ``errors`` line.

    ``notes`` carries what went imperfectly but did not fail: chiefly a walk
    that came up short of its source's count without falling below the
    failure floor, a re-fetch storing fewer records than the day was last
    recorded at (#346), and a window reaching into the future. It is kept apart from
    ``errors`` because the two call for different responses: an error almost
    always names a day recorded failed, which is offered again (on every run
    for a source declaring ``settle_days``, otherwise while the window covers
    it), where a note
    names a day recorded completed (or, unprefixed, the window), which is
    offered again only while unfinished, under ``recheck_days``, or as its
    source's ``recheck_age_percent`` says.
    """

    sources_synced: list[str]
    days_processed: int
    records_added: int
    records_merged: int
    records_failed: int
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Canonical fetcher output
# ---------------------------------------------------------------------------


@dataclass
class FetchedRecord:
    """Canonical record format returned by all source fetchers.

    Core fields are guaranteed present (may be None/empty).
    Source-specific data goes in ``extras``.
    """

    # -- Identifiers --
    title: str
    source: str
    doi: str | None = None
    pmid: str | None = None
    pmc_id: str | None = None

    # -- Content --
    abstract: str | None = None
    authors: list[str] = field(default_factory=list)
    journal: str | None = None
    publication_date: str | None = None
    keywords: list[str] = field(default_factory=list)
    publication_types: list[str] = field(default_factory=list)

    # -- Access --
    is_open_access: bool = False
    license: str | None = None
    fulltext_sources: list[FullTextSourceEntry] = field(default_factory=list)

    # -- Source-specific extras --
    extras: dict[str, Any] = field(default_factory=dict)

    # New fields go last — downstream projects construct this positionally, so
    # placing these beside the content fields they read best beside would shift
    # every later argument silently. See ``Publication.pmcid`` for the same
    # rule and the test that pins it.
    grants: list[Grant] = field(default_factory=list)
    author_affiliations: list[AuthorAffiliation] = field(default_factory=list)
    # The source's own ID for the record (an OpenAlex ``"W123"``, a Europe PMC
    # ``"PPR:PPR123"``): ``sync()`` stores it as the key that finds a record
    # with neither DOI nor PMID again (#794).
    source_record_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary, one key per field in order."""
        data: dict[str, Any] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name in ("fulltext_sources", "grants", "author_affiliations"):
                value = [item.to_dict() for item in value]
            elif isinstance(value, (list, dict)):
                value = copy.deepcopy(value)
            data[f.name] = value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FetchedRecord:
        """Deserialise from a dictionary produced by :meth:`to_dict`.

        Raises:
            ValueError: *data* does not carry exactly the fields ``to_dict``
                writes, each of its type, naming the first field that is not
                — a nested entry included, which must be what its own
                ``to_dict`` writes.
        """
        # Imported here, not at the top, where the module imports it for type
        # checking only.
        from bmlib.fulltext.models import FullTextSourceEntry

        if not isinstance(data, dict) or set(data) != {f.name for f in fields(cls)}:
            raise ValueError("not a FetchedRecord.to_dict() record")
        for name in ("title", "source"):
            _require(isinstance(data[name], str), name, "text")
        for name in _OPTIONAL_TEXT_FIELDS:
            _require(data[name] is None or isinstance(data[name], str), name, "text or None")
        for name in ("authors", "keywords", "publication_types"):
            value = data[name]
            ok = isinstance(value, list) and all(isinstance(v, str) for v in value)
            _require(ok, name, "a list of text")
        _require(isinstance(data["is_open_access"], bool), "is_open_access", "a boolean")
        _require(isinstance(data["extras"], dict), "extras", "an object")
        values = dict(data)
        for name, entry_cls in (
            ("fulltext_sources", FullTextSourceEntry),
            ("grants", Grant),
            ("author_affiliations", AuthorAffiliation),
        ):
            values[name] = _entries(entry_cls, data[name], name)
        return cls(**values)


_OPTIONAL_TEXT_FIELDS = (
    "doi",
    "pmid",
    "pmc_id",
    "abstract",
    "journal",
    "publication_date",
    "license",
    "source_record_id",
)


def _require(ok: bool, name: str, expected: str) -> None:
    """``ValueError`` naming *name* unless *ok*."""
    if not ok:
        raise ValueError(f"FetchedRecord.{name} is not {expected}")


def _entries(entry_cls: Any, items: Any, name: str) -> list[Any]:
    """Each of *items* through ``entry_cls.from_dict``, or ``ValueError`` naming it.

    Those ``from_dict`` default an absent key and raise ``KeyError`` or
    ``AttributeError`` on a malformed entry, so an entry is taken only when
    it is exactly what its ``to_dict`` writes back.
    """
    _require(isinstance(items, list), name, "a list")
    entries = []
    for index, item in enumerate(items):
        try:
            entry = entry_cls.from_dict(item) if isinstance(item, dict) else None
        except (KeyError, TypeError, AttributeError, ValueError):
            entry = None
        _require(entry is not None and entry.to_dict() == item, f"{name}[{index}]", "an entry")
        entries.append(entry)
    return entries


# ---------------------------------------------------------------------------
# Source registry metadata
# ---------------------------------------------------------------------------


MAX_SETTLE_DAYS = 3650
"""The largest :attr:`SourceDescriptor.settle_days` a source may declare: ten years.

A bound rather than a measurement. No source means a longer one, and day
selection builds a ``timedelta`` from the value, which raises
``OverflowError`` past 999,999,999 days — inside day selection, where it would
cost the whole run its report.
"""

MAX_RECHECK_AGE_PERCENT = 1000
"""The largest :attr:`SourceDescriptor.recheck_age_percent` a source may declare.

A bound rather than a measurement, for :data:`MAX_SETTLE_DAYS`'s reason: day
selection multiplies an age by it, and a ``timedelta`` overflows.
"""


@dataclass
class SourceParam:
    """Describes one configurable parameter for a source fetcher."""

    name: str
    description: str
    required: bool = False
    default: str | None = None
    secret: bool = False


@dataclass
class SourceDescriptor:
    """Metadata describing a registered publication source."""

    name: str
    display_name: str
    description: str
    params: list[SourceParam] = field(default_factory=list)
    resumable: bool = False
    """Whether ``sync()`` may pass this fetcher the per-part resume keywords.

    Defaults to ``False`` because :func:`register_source` is public: a fetcher
    written against an earlier bmlib does not accept them, and passing an
    unexpected keyword would raise inside the per-day handler and record a
    working source's day as failed.
    """
    settle_days: int = 0
    """How many days after a day has ended the source may still add to it.

    ``0`` for a source that declares no settle period, which is every
    built-in except bioRxiv, medRxiv and Europe PMC — not a claim that their
    days are complete once over (PubMed indexes late on a smaller scale,
    #342). The ``/pubs`` endpoint bioRxiv and medRxiv read files a record
    under the date its *publication* appeared and learns of the publication
    weeks later, so a day fetched as soon as it ends is nearly empty (#325).
    For a source declaring ``settle_days``, ``sync()`` counts a completed day
    as durable only once it was fetched at least that many days after the
    day ended, and re-offers every day of that source that is not yet
    durable — a completed day that has not settled, and a day whose last
    fetch failed — on every run *whatever the caller's window*, since a day
    that left the window unfinished would otherwise never be seen again.

    Checked by :meth:`check_settle_days` at construction, at registration and
    where ``sync()`` reads it, because the dataclass is mutable.
    """
    opt_in: bool = False
    """Whether the source runs only when named.

    A ``sync()`` with no sources named leaves an opt-in source out. ``europepmc``
    is one: it needs a search the caller chooses, and run without one every
    default run would skip it with an ``errors`` line.
    """
    ledger_param: str | None = None
    """The fetcher parameter whose value the day ledger is keyed by, if any.

    ``sync()`` records a day as done per source name, so a source whose result
    depends on a caller's choice would otherwise call a day done for every
    choice once it was done for one (#793). For such a source the ledger name is
    ``"<name>?<param>=sha256:<hex>"``, the SHA-256 of the value's UTF-8 bytes
    exactly as configured (no normalisation: a missed equivalence costs a
    re-fetch, a wrong one loses records). ``europepmc`` declares ``"query"``.
    """
    recheck_age_percent: int = 0
    """How much older a settled day must grow before it is fetched again.

    ``0``, the default, never fetches a settled day again (``recheck_days``
    still does). Otherwise ``sync()`` offers a completed, settled day once the
    time since its last fetch reaches this percentage of the age it had at that
    fetch, *whatever the caller's window*. At ``50``, which ``europepmc``
    declares, a day last fetched at age 10 days is due at age 15, then at 22.5:
    ever rarer, so a ledger of years costs a few days a run. For a source whose
    records can start matching at any age, which no ``settle_days`` covers
    (#858).

    Needs ``settle_days``: a day fetched as it ends has age 0 and would be due
    on every run. Checked by :meth:`check_settle_days`.
    """

    def __post_init__(self) -> None:
        self.check_settle_days()

    def check_settle_days(self) -> int:
        """Return :attr:`settle_days`, refusing values day selection cannot use.

        :attr:`recheck_age_percent` is checked with it, since it means nothing
        without a settle period.

        Day selection does date arithmetic with it, outside every per-day
        handler, so a raise there costs the whole run its report — and a
        negative value would raise nothing at all and move #95's boundary
        *earlier*, calling a day durable that was fetched while it was still
        running. A ``bool`` is refused although it is an ``int``: ``True``
        would read as a one-day settle period, which no source means.

        Returns
        -------
        int
            The validated ``settle_days``.

        Raises
        ------
        ValueError
            ``settle_days`` is not a whole number of days, is negative, or
            exceeds :data:`MAX_SETTLE_DAYS`; or ``recheck_age_percent`` is not a
            whole number from 0 to :data:`MAX_RECHECK_AGE_PERCENT`, or is set
            without ``settle_days``.
        """
        settle = self.settle_days
        if isinstance(settle, bool) or not isinstance(settle, int):
            raise ValueError(
                f"source {self.name!r} declares settle_days={settle!r};"
                " it must be a whole number of days"
            )
        if settle < 0:
            raise ValueError(
                f"source {self.name!r} declares settle_days={settle}; it must not be negative"
            )
        if settle > MAX_SETTLE_DAYS:
            raise ValueError(
                f"source {self.name!r} declares settle_days={settle}; the most day"
                f" selection accepts is {MAX_SETTLE_DAYS}"
            )
        percent = self.recheck_age_percent
        if type(percent) is not int or not 0 <= percent <= MAX_RECHECK_AGE_PERCENT:
            raise ValueError(
                f"source {self.name!r} declares recheck_age_percent={percent!r};"
                f" it must be a whole number from 0 to {MAX_RECHECK_AGE_PERCENT}"
            )
        if percent and not settle:
            raise ValueError(
                f"source {self.name!r} declares recheck_age_percent={percent},"
                " which needs settle_days"
            )
        return settle


@dataclass
class PartCheckpoint:
    """One completed partition of a day, so a re-run can skip it.

    A day too large for one history session is fetched as parts (see
    ``fetchers/pubmed.py``). Each part's records and its checkpoint are written
    in one transaction, so a checkpoint never attests to records a rollback
    discarded. Not every finished part produces one: a part that reconciled
    short of its own promise, or that held a record which would not store, has
    its records written with no checkpoint beside them, so nothing here ever
    describes a part that was not fully delivered.

    ``part_key`` is opaque to storage: the partitioning scheme belongs to the
    fetcher, so a second scheme needs no schema change. ``part_scheme`` names
    which scheme wrote the key, so a scheme that changes is visible in the data
    rather than silently matching nothing.
    """

    part_scheme: str
    """Which partitioning scheme wrote ``part_key``.

    Stored on every row and read back, but never branched on — that is what it
    is for. A scheme whose keys change spelling matches nothing rather than
    matching wrongly, and this column is how the stale rows are recognised and
    dropped deliberately. See ``docs/DECISIONS.md``.
    """

    part_key: str
    """This part's identity, opaque to storage and compared with ``==``.

    The partitioning scheme belongs to the fetcher, so a second scheme needs
    no schema change. A second spelling of the same range matches no
    checkpoint, so resume degrades to a full re-fetch with nothing raised —
    which is why the fetcher builds this through one constructor.
    """

    promised: int
    """The count the part's own session reported when it was walked.

    Compared for equality against a later run's *planning* count to decide
    whether the part may be skipped, and credited to the day's delivery
    reconcile when it is. On the same scale as ``delivered`` — record elements
    the server handed over — not as ``record_count``.
    """

    record_count: int
    """Records parsed and stored for this part; never the delivered count.

    Lower than ``promised`` by however many ``<PubmedBookArticle>`` elements
    the fetcher skipped, so the two are deliberately not commensurable.
    """

    def __post_init__(self) -> None:
        """Refuse a checkpoint that cannot describe a part that finished.

        Documented-but-unchecked is the failure mode this module spends the
        most words preventing, and the siblings that carry invariants
        (``ProcessingConfig``, ``TransparencyResult``) check theirs here. A
        planned part always promises at least one record, and a checkpointed
        one stored what it walked.

        There is deliberately no ``record_count <= promised`` rule: the two
        count different things (see the field docstrings), and
        ``reconcile_delivery`` treats delivery at or above the promise as
        clean, so the relation is normal but not guaranteed.

        Raises
        ------
        ValueError
            If either name is blank, ``promised`` is below 1, or
            ``record_count`` is negative.
        """
        _require_text(self.part_scheme, "part_scheme")
        _require_text(self.part_key, "part_key")
        _require_count(self.promised, "promised", minimum=1)
        _require_count(self.record_count, "record_count", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        """Return a plain-dict form of this checkpoint.

        The four columns that describe the part itself, not the whole row:
        ``source`` and ``date`` are the caller's context and ``completed_at``
        is stamped by the writer and never read back, so a round trip through
        this pair does not reproduce a ``download_day_parts`` row.
        """
        return {
            "part_scheme": self.part_scheme,
            "part_key": self.part_key,
            "promised": self.promised,
            "record_count": self.record_count,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PartCheckpoint:
        """Build a checkpoint from a stored row, refusing to guess a column.

        Read strictly, for the reason ``DownloadDay.from_dict`` is (#98, #99):
        this is the reader on the day-selection path, and it runs before
        ``sync()`` enters the handler that owns a day — so anything it raises
        that a caller cannot catch takes the whole multi-source run's report
        with it. Every rejection is a ``ValueError`` naming the column.

        Raises
        ------
        ValueError
            If any of the four columns is absent, ``None``, of the wrong type,
            or outside the range a finished part can have.
        """
        return cls(
            part_scheme=_require_text(data.get("part_scheme"), "part_scheme"),
            part_key=_require_text(data.get("part_key"), "part_key"),
            promised=_require_count(data.get("promised"), "promised", minimum=1),
            record_count=_require_count(data.get("record_count"), "record_count", minimum=0),
        )


# ---------------------------------------------------------------------------
# Retraction notices
# ---------------------------------------------------------------------------


class RetractionNature(StrEnum):
    """The kind of notice a Retraction Watch row records.

    ``OTHER`` is forward-compatibility, not a case the current export
    exercises: every one of the 71,306 real rows in the 2026-08-03 Crossref
    export carries one of the four named values. The vocabulary belongs to
    Retraction Watch, so a value this enum does not know must cost one row of
    fidelity rather than abort the import — the raw string is kept in
    :attr:`RetractionNotice.raw_nature`.
    """

    RETRACTION = "retraction"
    CORRECTION = "correction"
    EXPRESSION_OF_CONCERN = "expression_of_concern"
    REINSTATEMENT = "reinstatement"
    OTHER = "other"

    @classmethod
    def from_raw(cls, value: str | None) -> RetractionNature:
        """Map an export's ``RetractionNature`` cell onto this enum.

        Matching is case-insensitive on a stripped value: the export writes
        ``"Expression of concern"`` with a lower-case ``c``. An unrecognised
        or empty value maps to :attr:`OTHER`.
        """
        return _NATURE_BY_RAW.get((value or "").strip().lower(), cls.OTHER)


# Keyed by the *file's* wording (spaces, any case), which is a different
# vocabulary from the enum's own values (underscores). ``from_dict`` reads the
# latter, ``from_raw`` the former; conflating them silently maps every
# expression of concern to OTHER.
_NATURE_BY_RAW: dict[str, RetractionNature] = {
    "retraction": RetractionNature.RETRACTION,
    "correction": RetractionNature.CORRECTION,
    "expression of concern": RetractionNature.EXPRESSION_OF_CONCERN,
    "reinstatement": RetractionNature.REINSTATEMENT,
}


@dataclass
class RetractionNotice:
    """One Retraction Watch notice about one paper.

    A row of the export describes **two** papers, so both identifier pairs are
    carried under names that say which is which: :attr:`doi`/:attr:`pmid` are
    always the **retracted paper** (the export's ``OriginalPaper*`` columns),
    and :attr:`notice_doi`/:attr:`notice_pmid` are the retraction notice
    itself (its ``Retraction*`` columns). They are sometimes equal.

    Dates are ISO ``yyyy-mm-dd`` strings, matching
    :attr:`Publication.publication_date`.
    """

    record_id: str
    nature: RetractionNature

    doi: str | None = None
    pmid: str | None = None
    notice_doi: str | None = None
    notice_pmid: str | None = None
    title: str | None = None
    journal: str | None = None
    retraction_date: str | None = None
    original_paper_date: str | None = None
    reasons: list[str] = field(default_factory=list)
    raw_nature: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a JSON-safe dictionary."""
        return {
            "record_id": self.record_id,
            "nature": self.nature.value,
            "doi": self.doi,
            "pmid": self.pmid,
            "notice_doi": self.notice_doi,
            "notice_pmid": self.notice_pmid,
            "title": self.title,
            "journal": self.journal,
            "retraction_date": self.retraction_date,
            "original_paper_date": self.original_paper_date,
            "reasons": list(self.reasons),
            "raw_nature": self.raw_nature,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RetractionNotice:
        """Deserialise from a dictionary produced by :meth:`to_dict`."""
        return cls(
            record_id=data["record_id"],
            nature=RetractionNature(data["nature"]),
            doi=data.get("doi"),
            pmid=data.get("pmid"),
            notice_doi=data.get("notice_doi"),
            notice_pmid=data.get("notice_pmid"),
            title=data.get("title"),
            journal=data.get("journal"),
            retraction_date=data.get("retraction_date"),
            original_paper_date=data.get("original_paper_date"),
            reasons=list(data.get("reasons", [])),
            raw_nature=data.get("raw_nature"),
        )
