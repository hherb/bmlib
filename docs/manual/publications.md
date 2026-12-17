# bmlib.publications — Publication Ingestion and Sync

Publication ingestion, deduplication, storage, and multi-source sync for biomedical literature. Fetches records from PubMed, bioRxiv, medRxiv, OpenAlex and (opt-in, for a search you choose) Europe PMC, stores them in a unified schema with automatic deduplication by normalised DOI and PMID (and, for a record carrying neither, by the source's own record ID), and tracks which source/date combinations have already been downloaded.

## Installation

```bash
pip install bmlib[publications]
```

Requires `httpx` for HTTP requests to external APIs.

## Module layout

| Submodule | Contents | Role |
|-----------|----------|------|
| `models` | `Publication`, `FullTextSource`, `Grant`, `AuthorAffiliation`, `DownloadDay`, `PartCheckpoint`, `FetchResult`, `SyncProgress`, `SyncReport`, `FetchedRecord`, `SourceDescriptor`, `SourceParam`, `RetractionNature`, `RetractionNotice` | Data models |
| `schema` | `SCHEMA_SQL`, `ensure_schema()` | Table definitions |
| `storage` | `store_publication()`, `get_publication_by_doi()`, `get_publication_by_pmid()`, `get_grants()`, `get_author_affiliations()`, `add_fulltext_source()` | De-duplicating writes and lookups |
| `sync` | `sync()` | The sole orchestration entry point |
| `retractions` | `parse_retraction_watch_csv()`, `import_retraction_watch_export()`, `RetractionImport`, `store_retraction_notices()`, `lookup_retractions()`, `is_retracted()` | Retraction Watch notices — see [Retractions](#retractions) |
| `retraction_status` *(0.12.0)* | `retraction_status()`, `crossref_retraction_requests()`, `parse_crossref_retraction_response()`, `crossref_key()`, `evidence_from_notices()`, and their types (`RetractionEvidence`, `RetractionVerdict`, `CrossrefResult`, …) | One four-state verdict from Retraction Watch, Crossref and the PubMed label — see [Retraction status](#retraction-status-0120) |
| `fetchers.registry` | `register_source()`, `list_sources()`, `get_source()`, `get_fetcher()`, `source_names()` | Pluggable source registry |
| `lookup` *(0.12.0)* | `lookup_record()`, `RecordLookup`, `SourceReport`, `SourceOutcome`, `PublishedVersion` | One paper's record by PMID, DOI, PMC ID or PPR accession — see [Looking up one paper](#looking-up-one-paper-0120) |
| `fetchers.pubmed` / `.biorxiv` / `.openalex` | `fetch_pubmed()`, `fetch_biorxiv()`, `fetch_openalex()` | Built-in fetchers |
| `fetchers.europepmc` *(0.12.0)* | `normalize_europepmc()`, `fetch_europepmc()` *(0.14.0, PR #790)*, `EUROPEPMC_SETTLE_DAYS`, `EUROPEPMC_RECHECK_AGE_PERCENT` *(unreleased)* | One Europe PMC search hit as a `FetchedRecord` (used by `lookup_record`), and the opt-in `europepmc` sync source — see [`fetch_europepmc`](#fetch_europepmc-0.14.0) |

> **Breaking change in 0.4.0 — `on_record` now fires *before* storage.**
> `sync()` no longer stores each record as it arrives. Records are buffered for the duration of a source/day fetch and written in a **single transaction per day** once the fetch completes. Your `on_record` callback is invoked while the record is still only in memory, so it **must not** expect to read the record back from the database. See [Buffering and commit batching](#buffering-and-commit-batching).

> **`source_configs` supersedes `email` and `api_keys`.**
> Per-source configuration is now passed as `source_configs={"openalex": {"email": ...}}` and unpacked as `**kwargs` into the fetcher. The `email` and `api_keys` parameters still work and are still supported, but they are legacy and are ignored entirely when `source_configs` is supplied.

## Imports

```python
from bmlib.publications import (
    # Sync orchestration
    sync,

    # One paper by identifier (0.12.0)
    lookup_record,
    RecordLookup,
    SourceReport,
    SourceOutcome,
    PublishedVersion,

    SyncReport,
    SyncProgress,
    FetchResult,

    # Data models
    Publication,
    FetchedRecord,
    FullTextSource,
    Grant,
    AuthorAffiliation,
    DownloadDay,
    PartCheckpoint,

    # Source registry
    SourceDescriptor,
    SourceParam,
    register_source,
    list_sources,
    get_source,
    get_fetcher,
    source_names,

    # Storage operations
    store_publication,
    get_publication_by_doi,
    get_publication_by_pmid,
    add_fulltext_source,
    get_grants,
    get_author_affiliations,

    # Schema
    ensure_schema,

    # Retraction Watch notices
    RetractionNature,
    RetractionNotice,
    parse_retraction_watch_csv,
    import_retraction_watch_export,
    RetractionImport,
    store_retraction_notices,
    lookup_retractions,
    is_retracted,
)
```

The list above is the complete `bmlib.publications.__all__`. Nothing in `retraction_status` is re-exported either; import it from `bmlib.publications.retraction_status` (see [Retraction status](#retraction-status-0120)). The fetcher functions themselves are not re-exported at package level and must be imported from their submodules:

```python
from bmlib.publications.fetchers.biorxiv import fetch_biorxiv
from bmlib.publications.fetchers.openalex import fetch_openalex
from bmlib.publications.fetchers.pubmed import fetch_pubmed
from bmlib.publications.fetchers import ALL_SOURCES  # backward-compat constant
```

---

## Data Models

### `Publication`

A biomedical publication record — the stored form.

```python
@dataclass
class Publication:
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

    pmcid: str | None = None      # declared last on purpose — see below
```

> **`pmcid` is declared last, not next to `pmid` (0.6.0).** New fields are appended so that positional construction keeps working: inserting one in the middle silently shifts every later argument, and a caller's `abstract` would land in `pmcid` with nothing raised at any layer. If you add a field to this dataclass, append it.

| Field | Type | Description |
|-------|------|-------------|
| `title` | `str` | Paper title. *(required)* |
| `sources` | `list[str]` | List of source names that provided this record (e.g. `["pubmed", "openalex"]`). *(required)* |
| `first_seen_source` | `str` | The first source to provide this record. *(required)* |
| `doi` | `str \| None` | Digital Object Identifier. Normalised on store — see [Identifier normalisation](#identifier-normalisation). |
| `pmid` | `str \| None` | PubMed ID. Whitespace-stripped on store. |
| `pmcid` | `str \| None` | PubMed Central ID, e.g. `"PMC1234567"`. Populated from `FetchedRecord.pmc_id` during sync; useful for full-text retrieval. Not used for deduplication. *(new in 0.6.0)* |
| `abstract` | `str \| None` | Paper abstract. |
| `authors` | `list[str]` | List of author names. |
| `journal` | `str \| None` | Journal name. |
| `publication_date` | `str \| None` | Publication date string (YYYY, YYYY-MM, or YYYY-MM-DD). |
| `publication_types` | `list[str]` | PubMed publication type strings or OpenAlex work types. |
| `keywords` | `list[str]` | Keywords or MeSH headings. |
| `is_open_access` | `bool` | Whether the paper is open access. |
| `license` | `str \| None` | License identifier. |
| `created_at` | `datetime` | When the record was first stored (UTC). |
| `updated_at` | `datetime` | When the record was last updated (UTC). |
| `id` | `int \| None` | Database row ID (set after storage). |

#### Serialisation

| Method | Description |
|--------|-------------|
| `to_dict() -> dict[str, Any]` | Serialise to a JSON-safe dictionary. |
| `from_dict(data: dict) -> Publication` | Deserialise from a dictionary. |

---

### `FetchedRecord`

The canonical record format returned by **all** source fetchers — the wire format between a fetcher and `sync()`. Core fields are guaranteed present (though they may be `None` or empty); anything source-specific goes in `extras`.

```python
@dataclass
class FetchedRecord:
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

    # -- Declared last, for positional stability --
    grants: list[Grant] = field(default_factory=list)
    author_affiliations: list[AuthorAffiliation] = field(default_factory=list)
    source_record_id: str | None = None
```

| Field | Type | Description |
|-------|------|-------------|
| `title` | `str` | Paper title. *(required)* |
| `source` | `str` | Name of the source that produced the record. *(required)* |
| `doi` | `str \| None` | DOI as reported by the source (may carry a prefix or mixed case). |
| `pmid` | `str \| None` | PubMed ID. |
| `pmc_id` | `str \| None` | PubMed Central ID. Stored as `Publication.pmcid`. |
| `abstract` | `str \| None` | Abstract text. |
| `authors` | `list[str]` | Author names. |
| `journal` | `str \| None` | Journal or venue name. |
| `publication_date` | `str \| None` | Publication date string. |
| `keywords` | `list[str]` | Keywords or MeSH headings. |
| `publication_types` | `list[str]` | Publication / work types. |
| `is_open_access` | `bool` | Open-access flag. |
| `license` | `str \| None` | License identifier. |
| `fulltext_sources` | `list[FullTextSourceEntry]` | Known full-text URLs (see [`bmlib.fulltext`](fulltext.md)). Plain dicts with `url`/`source`/`format`/`version` keys are also accepted. |
| `extras` | `dict[str, Any]` | Source-specific data not covered by the core fields. |
| `grants` | `list[Grant]` | Funding awards. Only `fetch_pubmed` populates these. |
| `author_affiliations` | `list[AuthorAffiliation]` | Author affiliations. Only `fetch_pubmed` populates these. |
| `source_record_id` | `str \| None` | The source's own ID for the record: an OpenAlex work (`"W2741809807"`) or Europe PMC's `"{source}:{id}"` (`"PPR:PPR1325930"`, `"AGR:…"`, `"MED:…"`). `sync()` stores it as `record_id=(record.source, source_record_id)`, the key that finds a record with neither DOI nor PMID again (#794). PubMed and bioRxiv leave it `None`, since their records always carry a PMID or DOI. *(unreleased)* |

`sync()` maps `FetchedRecord` → `Publication` by copying the core fields and setting both `sources=[record.source]` and `first_seen_source=record.source`. `grants` and `author_affiliations` are persisted separately, into their own tables (see [`Grant` and `AuthorAffiliation`](#grant-and-authoraffiliation)), `pmc_id` is stored as `Publication.pmcid`, and `source_record_id` in `publication_record_ids`. `extras` is **not** persisted — if you need it, capture it in an `on_record` callback.

`to_dict()` / `from_dict()` *(0.12.0)* serialise a record with one key per field, in declaration order, nested entries through their own `to_dict()`; `from_dict()` raises `ValueError` for a dictionary carrying any other set of keys, or a field of the wrong type, naming the field — a nested entry must be exactly what its own `to_dict()` writes.

The last three fields are declared after `extras` rather than beside the content fields they read best beside, because downstream projects construct `FetchedRecord` positionally: inserting a field anywhere but the end shifts every later argument silently.

---

### `FullTextSource`

A full-text source for a publication (e.g. PMC XML, publisher PDF), as stored in the database.

```python
@dataclass
class FullTextSource:
    publication_id: int
    source: str
    url: str
    format: str

    version: str | None = None
    retrieved_at: datetime | None = None
    created_at: datetime = field(default_factory=_now_utc)
    id: int | None = None
```

| Field | Type | Description |
|-------|------|-------------|
| `publication_id` | `int` | Foreign key to the publications table. |
| `source` | `str` | Source name (e.g. `"pmc"`, `"publisher"`, `"biorxiv"`). |
| `url` | `str` | URL to the full text. |
| `format` | `str` | Format of the full text (e.g. `"html"`, `"pdf"`, `"xml"`). |
| `version` | `str \| None` | Version (e.g. `"published"`, `"accepted"`, `"preprint"`). |
| `retrieved_at` | `datetime \| None` | When the full text was last retrieved. |

Serialisable via `to_dict()` / `from_dict()`.

---

### `Grant` and `AuthorAffiliation`

Funding awards and author affiliations, parsed from PubMed's `<GrantList>` and `<AffiliationInfo>`. Like `FullTextSource`, these are **child rows** of a publication rather than columns on it, stored in `publication_grants` and `publication_affiliations`.

```python
@dataclass
class Grant:
    agency: str | None = None
    grant_id: str | None = None
    country: str | None = None
    source: str = ""            # which source asserted this; scopes storage
    publication_id: int = 0     # ignored on the way in; see below
    id: int | None = None

@dataclass
class AuthorAffiliation:
    author: str
    affiliation: str
    position: int = 0           # 0-based index in <AuthorList>
    source: str = ""
    publication_id: int = 0
    id: int | None = None
```

Every field of a `Grant` is optional because PubMed's own records are: an award may name an agency with no id, or an id with no country. A grant naming **neither** an agency nor an id is dropped at parse time — it identifies no award. Exact repeats are collapsed there too: PubMed really does emit a `<Grant>` block verbatim twice (31 of 575 entries measured across 200 NIH-funded records), and stored separately they inflate any count of a paper's funders.

`source` names the publication source that asserted the row, and it is what **scopes storage** — see [`store_publication`](#store_publication). `sync()` fills it in from the record's own source, so a fetcher cannot forget it; a caller reaching `store_publication()` directly must set it.

`AuthorAffiliation` is one row per *(author, affiliation)* pair, so an author listing three institutions produces three rows. `author` is formatted exactly as `Publication.authors` formats it (`"Last, Fore"`), so the two can be matched **by name**. `position` is the author's index in the `<AuthorList>`, carried because first-author and senior-author affiliations are the ones a conflict-of-interest check cares about and the name alone cannot recover the ordering.

`affiliation` is Markdown, read by the same walker as titles and abstracts (an `<Affiliation>` shares `<ArticleTitle>`'s content model and can carry a superscript footnote marker), so it is escaped like any other prose — see [Titles and abstracts are Markdown](#titles-and-abstracts-are-markdown). That matters more here than for a title, because this column is a join key: matching it against an institution name obtained elsewhere must compare against the escaped form. Only `publication_id` is indexed, so a search *by* institution is a table scan until you add an index suiting your backend.

> **`authors[a.position]` is the wrong way to resolve an affiliation's author.** `position` counts every `<Author>` element, while `authors` omits `<CollectiveName>` consortia, which have no personal name — so the two lists differ in length whenever a consortium is present. Match on `author` instead. (A consortium's own affiliation, if it states one, is not recorded.)

Neither model's `publication_id` is read on the way in: `store_publication()` takes the id from the publication being stored and does **not** write it back onto the object you passed, unlike its `pub` argument. Read the persisted form back with `get_grants()` / `get_author_affiliations()`, whose results carry `publication_id` and `id`.

Both are serialisable via `to_dict()` / `from_dict()`, and both are read back with [`get_grants()` / `get_author_affiliations()`](#get_grants-and-get_author_affiliations).

```python
from bmlib.publications import get_author_affiliations, get_grants

for grant in get_grants(conn, pub.id):
    print(grant.agency, grant.grant_id)

industry = [a for a in get_author_affiliations(conn, pub.id) if "Pfizer" in a.affiliation]
```

---

### `DownloadDay`

Tracks download status for a single source on a single date.

```python
@dataclass
class DownloadDay:
    source: str
    date: str
    status: str
    record_count: int

    downloaded_at: datetime = field(default_factory=_now_utc)
    last_verified_at: datetime | None = None
    id: int | None = None
    peak_count: int | None = None
```

| Field | Type | Description |
|-------|------|-------------|
| `source` | `str` | The name the day is recorded under: the source's (e.g. `"pubmed"`), or `"<name>?<param>=sha256:<hex>"` for a source with a [`ledger_param`](#sourcedescriptor-and-sourceparam) *(unreleased, #793)*. |
| `date` | `str` | Date string (YYYY-MM-DD). |
| `status` | `str` | `"completed"` or `"failed"`. |
| `record_count` | `int` | Number of records stored (added + merged). |
| `downloaded_at` | `datetime` | When the fetch was performed. |
| `last_verified_at` | `datetime \| None` | When the data was last verified/re-fetched. |
| `peak_count` | `int \| None` | *(0.11.0, #346)* The most records any fetch of this day has stored since the column was first written, or `None` for a row an earlier bmlib wrote. `from_dict()` refuses any other value that is not a non-negative integer, naming the field. `sync()` [holds a re-fetch to it](#a-re-fetch-is-held-to-the-days-peak). |

Serialisable via `to_dict()` / `from_dict()`.

> **Changed (0.10.0).** `from_dict()` raises `ValueError` when
> `downloaded_at` is absent or `None`, where it used to substitute **now**
> (#98). The column is `NOT NULL` in both DDLs, so a dict lacking it did not
> come from the database — and *now* is the most durable-looking value the
> [durability rule](#when-a-day-is-over) can be handed, so the old default
> failed **open**: the day would never be offered again. That is #95's own
> failure mode reached from the model side. The read path guards the same
> column in the opposite direction, failing closed on a value it cannot read
> or cannot believe, and the two must not disagree about what an absent value
> means.
>
> The dataclass **default** is deliberately unchanged: a freshly constructed
> `DownloadDay` describes a fetch that has just happened, so stamping now is
> right there. Only deserialisation of an already-stored row is affected.
>
> Nothing in bmlib reads `download_days` through this model — `sync()` uses
> raw SQL — so no behaviour changes today. The guard exists so that wiring
> the model onto the selection path later cannot inherit a fail-open default.

---

### `FetchResult`

Result of fetching records from a source for a given date. Returned by every fetcher.

```python
@dataclass
class FetchResult:
    source: str
    date: str
    record_count: int
    status: str          # "completed" or "failed"
    error: str | None = None
```

---

### `SyncProgress`

Progress report during a sync operation. Passed straight through from `sync()` to each fetcher, which invokes it after each page.

```python
@dataclass
class SyncProgress:
    source: str
    date: str
    records_processed: int
    records_total: int
    status: str
    message: str | None = None
```

> **On a day fetched in parts *(0.11.0, #105)*,** `records_total` stays the
> **day's** count and `records_processed` accumulates across parts, so a
> progress bar measures the day the caller asked for rather than restarting at
> each part; `message` names the part being walked. On a *resumed* day the
> counts read low, because a part an earlier run finished is skipped and never
> re-processed.

---

### `SyncReport`

Summary report after completing a sync operation.

```python
@dataclass
class SyncReport:
    sources_synced: list[str]
    days_processed: int
    records_added: int
    records_merged: int
    records_failed: int
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
```

| Field | Type | Description |
|-------|------|-------------|
| `sources_synced` | `list[str]` | Every source whose sync loop ran to completion. |
| `days_processed` | `int` | Number of source/day combinations processed. |
| `records_added` | `int` | Records inserted as new rows. |
| `records_merged` | `int` | Records merged into existing rows. |
| `records_failed` | `int` | Records that raised while being stored. |
| `errors` | `list[str]` | Per-day error strings, formatted `"{source}/{date}: {error}"`, plus one `"No fetcher found for source: {name}"` entry per unresolvable source and one `"{source}: no day selected: …"` entry for a source whose settle period cannot be read or whose config lacks the parameter its days are recorded under (`ledger_param`). A day's error almost always means it was recorded `"failed"` (a fetcher that returns an `error` beside a `"completed"` status is the exception), and a failed day is offered again: on every run for a source declaring [`settle_days`](#a-source-that-fills-its-days-late), otherwise while the window covers it. |
| `notes` | `list[str]` | What went imperfectly without failing. Per day, formatted `"{source}/{date}: {note}"`, for a day recorded `"completed"`: whatever note the fetcher returned — for the built-in fetchers, a walk short of its source's count but not below the failure floor, or a PubMed part whose count moved between planning and its session — and a re-fetch that stored fewer records than the day was last recorded at *(0.11.0, #346)*. Plus one unprefixed line when the window reaches into the future. Kept apart from `errors` because a completed day is offered again only while it is unfinished, under `recheck_days`, or as its source's `recheck_age_percent` says, so this is the only place such a day can be found after the fact. |

> **`sources_synced` is not a success list.**
> It contains every source whose loop ran to completion — **including** sources where individual days failed, because a fetcher error records a failed day and moves on rather than aborting. A source is absent only when no fetcher could be found for it, its settle period could not be read, or its config lacks the parameter its days are recorded under (`ledger_param`), and each adds an `errors` line. To detect failures, check `errors` and `records_failed`, not membership in `sources_synced`.

---

### `SourceDescriptor` and `SourceParam`

Metadata describing a registered publication source and its configurable parameters. Used by the registry and by UIs that need to prompt for credentials.

```python
@dataclass
class SourceParam:
    name: str
    description: str
    required: bool = False
    default: str | None = None
    secret: bool = False


@dataclass
class SourceDescriptor:
    name: str
    display_name: str
    description: str
    params: list[SourceParam] = field(default_factory=list)
    resumable: bool = False          # 0.11.0, #105
    settle_days: int = 0             # 0.11.0, #325
    opt_in: bool = False             # 0.14.0, PR #790
    ledger_param: str | None = None  # unreleased, #793
    recheck_age_percent: int = 0     # unreleased, #858
```

| Field | Type | Description |
|-------|------|-------------|
| `SourceParam.name` | `str` | Keyword-argument name passed to the fetcher. |
| `SourceParam.description` | `str` | Human-readable explanation. |
| `SourceParam.required` | `bool` | Whether the fetcher will fail without it. |
| `SourceParam.default` | `str \| None` | Suggested default value. |
| `SourceParam.secret` | `bool` | Whether the value is a credential (mask it in UIs and logs). |
| `SourceDescriptor.name` | `str` | Registry key, e.g. `"pubmed"`. |
| `SourceDescriptor.display_name` | `str` | Presentation name, e.g. `"PubMed"`. |
| `SourceDescriptor.description` | `str` | What the source covers. |
| `SourceDescriptor.params` | `list[SourceParam]` | Configurable parameters for this source. |
| `SourceDescriptor.resumable` | `bool` | Whether `sync()` may pass this fetcher the per-part resume keywords. Default `False`. *(0.11.0, #105)* |
| `SourceDescriptor.settle_days` | `int` | How many days after a day has ended the source may still add records to it. Default `0`; `biorxiv` and `medrxiv` declare `90`, `biorxiv-details` and `medrxiv-details` `7` *(0.14.0, #341)*, `europepmc` `3` *(0.14.0, PR #790)*. See [A source that fills its days late](#a-source-that-fills-its-days-late). *(0.11.0, #325)* |
| `SourceDescriptor.opt_in` | `bool` | Whether the source runs only when named. A `sync()` with `sources=None` leaves an opt-in source out. Default `False`; of the built-ins only `europepmc` sets it, since it needs a search you choose and without one every default run would skip it with an `errors` line. *(0.14.0, PR #790)* |
| `SourceDescriptor.ledger_param` | `str \| None` | The fetcher parameter whose value `sync()` records the days under. Default `None` (days recorded under `name`). Set, a day is recorded under `"<name>?<param>=sha256:<hex>"`, the SHA-256 of the configured value's exact UTF-8 bytes, in both `download_days` and `download_day_parts`; a `sync()` whose `source_configs` lacks the parameter, or holds a non-string, skips the source with one `errors` line and fetches nothing. `europepmc` sets `"query"`. *(unreleased, #793)* |
| `SourceDescriptor.recheck_age_percent` | `int` | How much older a settled day must grow before it is fetched again, as a percentage of the age it had at its last fetch. Default `0`: never. `europepmc` declares `50`. At most `1000`, and it needs `settle_days`; anything else is a `ValueError` at construction. See [A source whose settled days still grow](#a-source-whose-settled-days-still-grow). *(unreleased, #858)* |

> **`resumable` — new, and `False` on purpose *(0.11.0, #105)*.** A day too
> large for one history session is fetched in parts, and a fetcher that can
> report a finished part lets `sync()` checkpoint it so an interrupted run
> resumes. `sync()` passes `completed_parts`, `on_part_finished` and
> `on_part_skipped` **only** to a fetcher whose descriptor sets this. It
> defaults to `False` because [`register_source()`](#registry-functions) is
> public: a fetcher written against an earlier bmlib does not accept those
> keywords, and passing one would raise inside the per-day handler and record a
> working source's day as `failed`. Of the built-in sources only `pubmed` sets
> it. See [Writing a Custom Fetcher](#writing-a-custom-fetcher).

### `PartCheckpoint`

> **New *(0.11.0, #105)*.**

One finished partition of a day, as stored in
[`download_day_parts`](#download_day_parts).

```python
@dataclass
class PartCheckpoint:
    part_scheme: str
    part_key: str
    promised: int
    record_count: int
```

| Field | Type | Description |
|-------|------|-------------|
| `part_scheme` | `str` | Which partitioning scheme wrote `part_key`. `fetch_pubmed` writes `"edat-range"`. |
| `part_key` | `str` | The part's identity, opaque to storage. `fetch_pubmed` writes `"edat:<lo>:<hi>"`. |
| `promised` | `int` | What the source said this part held when it was walked. |
| `record_count` | `int` | What the walk parsed and stored — *not* what the server delivered, which also counts the `<PubmedBookArticle>` elements the fetcher skips. `promised` is on the delivered scale, so the two are deliberately not commensurable. |

`to_dict()` / `from_dict()` as elsewhere. You only construct one of these if
you are writing a resumable fetcher; `sync()` stores and reloads them for you.

`part_key` is opaque because the partitioning scheme belongs to the fetcher,
not to the schema — a second scheme needs no migration. The cost is that the
skip rule is a **string comparison**: a key format that changes between
releases matches nothing, resume silently degrades to re-fetching every
unfinished day in full, and nothing is raised. Build the key in exactly one
place and pin its output in a test, and change `part_scheme` when the format
changes, so stale rows are recognisable rather than merely unmatched.

---

## Schema

### `ensure_schema`

```python
def ensure_schema(conn: Any) -> None
```

Create all publications tables if they do not exist, delegating to `bmlib.db.create_tables`. Creates:

- **`publications`** — Core publication records, with unique **partial** indexes on `doi` and `pmid` (each `WHERE ... IS NOT NULL`, so any number of rows may have a `NULL` identifier) and a plain index on `publication_date`.
- **`fulltext_sources`** — Full-text source URLs linked to publications. Unique on `(publication_id, url)`.
- **`download_days`** — Tracks which source/date combinations have been fetched. Unique on `(source, date)`.
- **`download_day_parts`** *(0.11.0, #105)* — Which parts of an over-large day a previous run finished, so an interrupted fetch resumes. Unique on `(source, date, part_key)`. Rows exist only while a day is unfinished: `sync()` deletes the day's rows when it records the day `completed`.
- **`retraction_notices`** — Retraction Watch notices, unique on `record_id`. See [Retractions](#retractions).
- **`publication_grants`** and **`publication_affiliations`** — funding awards and author affiliations, each carrying a `source` column and indexed on `publication_id`.
- **`publication_record_ids`** *(unreleased, #794)* — each source's own ID for a record (`source`, `record_id`), unique on the pair and indexed on `publication_id`; a publication may hold several. It is the key [`store_publication`](#store_publication) finds a record with neither DOI nor PMID by. A database an older bmlib wrote gains the table, empty: rows it already duplicated stay duplicated, and since no stored row carries its ID yet, each such record gains one more row on its first re-fetch after the upgrade.

Neither `publication_grants` nor `publication_affiliations` carries a UNIQUE constraint on its natural key, and that is deliberate: every column of a grant proper is nullable, and both backends treat `NULL` as *distinct* in a unique index, so `UNIQUE(publication_id, source, agency, grant_id)` would let `(1, 'pubmed', NULL, 'R01')` insert twice — protecting nothing while appearing to. An expression index over `COALESCE`d columns would work on both backends, but there is nothing left for it to catch: repeats are collapsed at parse time and [`store_publication`](#store_publication) is idempotent per source, and both of those are reachable from a test in a way an index written around three nullable columns is not.

Called automatically by `sync()`. Call manually if you need the schema before syncing. The raw DDL is available as `bmlib.publications.schema.SCHEMA_SQL` (SQLite) and `SCHEMA_SQL_POSTGRESQL`; `ensure_schema()` picks the matching one. The two differ only where the dialects do — surrogate keys and booleans. Everything the storage layer leans on exists in both.

> **Call this once after upgrading bmlib to 0.6.0.** `CREATE TABLE IF NOT EXISTS` is a no-op against a database an earlier bmlib created, so a column added since then has to be applied explicitly. `ensure_schema()` reconciles against the live column list and adds what is missing — currently just `pmcid`.
>
> Reads tolerate a database that has not been through it: storage treats a post-release column as absent rather than raising. **Writes do not** — `store_publication()` names every column in its INSERT and will fail on one the database lacks. `sync()` calls `ensure_schema()` for you; code that goes straight to `store_publication()` must call it itself.

**Example:**

```python
from bmlib.db import connect_postgresql, connect_sqlite
from bmlib.publications import ensure_schema

conn = connect_sqlite("publications.db")
ensure_schema(conn)

# Or against PostgreSQL — same call, matching DDL chosen for you.
conn = connect_postgresql(dsn="host=localhost dbname=papers user=app")
ensure_schema(conn)
```

---

## Storage Operations

All storage functions take a DB-API connection as the first argument and operate on the publications schema.

> **Both backends are supported (0.6.0).**
> `schema.py`, `storage.py` and `sync.py` were SQLite-only until recently — `?` placeholders, `UPDATE OR IGNORE`, `cur.lastrowid`, `AUTOINCREMENT` — even though `bmlib.db` supported PostgreSQL all along. Every statement is now written for both, `ensure_schema()` picks the matching DDL, and `tests/test_backends.py` runs each of its cases against both. Pass either connection type.
>
> Beside the DDL itself, three needs are dialect-specific. Reading back an inserted row's id is `cur.lastrowid` on SQLite and `RETURNING id` on PostgreSQL; listing a table's columns for the schema upgrade is `PRAGMA table_info` against `information_schema.columns`; and locking a day before `sync()` reads its stored row is a no-op `UPDATE` (SQLite's one write lock) on SQLite and `pg_advisory_xact_lock` on PostgreSQL *(0.11.0, #447)*. Everything else is written in the intersection of the two dialects.

### Commit semantics

`store_publication()` and `add_fulltext_source()` each run their work inside a `bmlib.db.transaction` block:

- Called with **no transaction open**, they commit exactly once and return.
- Called when the connection is **already inside a transaction** — a caller-managed `transaction(conn)` block, or pending auto-begun writes from an earlier bare `execute()` — they join it via a `SAVEPOINT`, leaving the commit (and therefore the batch boundary) to the caller. A failure rolls back only that call's own writes.

This is what makes bulk ingestion cheap: `sync()` wraps a whole day of records in one outer `transaction(conn)` and pays a single commit. You can do the same in your own batch loops:

```python
from bmlib.db import transaction
from bmlib.publications import store_publication

with transaction(conn):              # one commit for the whole batch
    for pub in publications:
        store_publication(conn, pub)  # joins the open transaction
```

### Identifier normalisation

`store_publication()` normalises both identifiers before lookup and before storage, so the same work fetched from different sources resolves to a single row:

| Identifier | Normalisation |
|------------|---------------|
| `doi` | Strip whitespace, strip a leading `https://doi.org/`, `http://doi.org/`, `https://dx.doi.org/`, `http://dx.doi.org/`, or `doi:` prefix, then lower-case. Empty results become `None`. |
| `pmid` | Strip whitespace. Empty results become `None`. |

DOIs are case-insensitive per the DOI handbook, but sources disagree in practice — PubMed preserves the registered (often mixed-case) form while OpenAlex lower-cases everything and prefixes with `https://doi.org/`. Storing one canonical form is what makes cross-source deduplication work.

> **`store_publication()` mutates its `pub` argument in place.**
> `pub.doi` and `pub.pmid` are overwritten with their canonical forms before the write. If you need the source's original strings, keep a copy before calling.

`get_publication_by_doi()` and `get_publication_by_pmid()` apply the same normalisation to their arguments, so a lookup using any case or prefix variant matches the stored form.

### Split-identity consolidation

An incoming record's DOI, PMID and record ID can point at **different existing rows** — a "split identity" that arises when a work is indexed under one identifier before its cross-reference to the other exists (typically a preprint DOI ingested from bioRxiv, later cross-referenced by PubMed). Without handling, a DOI/PMID split makes the subsequent merge try to write the second row's identifier onto the first and hit the `UNIQUE` index, aborting the write and stranding the duplicates permanently; a keyless row the record ID finds apart would simply stay a duplicate forever.

**A DOI or PMID outranks a record ID.** The record ID's row joins only when its DOI and PMID are each missing or equal to the record's and to the rows its DOI and PMID found. A row holding a different one is another paper (OpenAlex moving a work's ID to its journal version, say): it is kept as it is, the record is stored by its DOI or PMID alone, the ID is re-pointed at the row the record lands on, and a WARNING names both rows. Merging them would delete one paper's DOI and title.

**A DOI and a PMID that name two papers are never merged** *(unreleased)*. When either the DOI row or the PMID row holds a different value of the other identifier (the DOI row has PMID 5, or the PMID row DOI `10.1/y`), the record's DOI-PMID link is wrong, and neither identifier outranks the other (#803). Both rows are kept as they are, the record merges into the DOI row without its PMID or PMCID (the PMCID came with the same link), and a WARNING names both rows and the record's source. A DOI row with no PMID beside a PMID row with no DOI is the ordinary split identity, consolidated below. The same holds when the DOI (or PMID) finds **one row only**, holding a different PMID (or DOI) *(unreleased)*: the record is stored apart from it, without the identifier that row holds (its PMCID left off with its PMID), and a WARNING names the row (#806). **Unless the record carries that row's title** *(unreleased)* (compared folded, with case, accents, punctuation and white space aside): then it describes that row's paper and its other identifier is the wrong one, so it merges into the row without the identifier the row contradicts, with a WARNING (#888). Kept apart, it would put this paper's title on a row keyed by another paper's identifier. The cost: a preprint DOI and a journal DOI on one PMID under one title keep only the first DOI. Once kept apart, a re-fetch finds both rows and the rule above merges it into the DOI row. Whenever this two-row rule fires (a bad link, or a re-fetch of a record kept apart), the record's grants, affiliations and full-text URLs go to the row holding no DOI or PMID that differs from the record's, which may be the PMID row, so a re-fetch returns them to the row its first fetch made; when both rows contradict the record, neither takes them, and the WARNING says which *(unreleased)* (#824). A row only the record ID finds is then not folded into the DOI row, which may be the other paper: it is kept as it is, and the ID moves to the DOI row with its own WARNING.

When `store_publication()` detects a split identity, it consolidates before merging:

1. The **DOI row is kept**, else the PMID row; every other row found is dropped, one at a time, in that order (the PMID row, then the record ID's, if it joins). A row two identifiers find is one row, and is never consolidated into itself.
2. The drop row's full-text sources are re-pointed at the keep row, skipping any `(publication_id, url)` pair the keep row already has (an anti-join, the same on both backends); leftover duplicates on the drop row are then deleted.
3. The drop row's record IDs all move to the keep row (the pair is unique, so the keep row holds none of them). Its grants and affiliations move to the keep row **per source**: a source the keep row already has wins and the drop row's rows for it are discarded, while a source only the drop row saw moves across. That is the same "fill, never overwrite" rule the field merge follows, at source granularity — merging two rows' accounts of what PubMed said would produce a set PubMed never asserted, while a source the keep row has never seen is real information it should gain.
4. The drop row's data is snapshotted, the drop row is deleted — freeing its unique identifier — and the snapshot is merged into the keep row.
5. The keep row is re-read, and the incoming record is merged into it as usual. The call returns `"merged"`.

Steps 2 and 3 must both complete before step 4: both backends enforce foreign keys, so any child row still pointing at the drop row makes its `DELETE` raise and aborts the entire store.

The whole consolidation runs inside `store_publication()`'s transaction, so a failure part-way through rolls back completely and cannot lose the drop row's data.

---

### `store_publication`

```python
def store_publication(
    conn: Any,
    pub: Publication,
    fulltext_sources: Sequence[FullTextSource] | None = None,
    *,
    grants: Sequence[Grant] | None = None,
    affiliations: Sequence[AuthorAffiliation] | None = None,
    record_id: tuple[str, str] | None = None,
) -> str
```

Store a publication, de-duplicating by DOI, then PMID, then record ID.

**Deduplication logic:**
1. Normalise `pub.doi` and `pub.pmid` in place.
2. Look up the existing row by DOI, by PMID and by `record_id` independently.
3. If they match **different rows**, [consolidate them](#split-identity-consolidation) first.
4. If a row was found, **merge** the incoming record into it.
5. Otherwise, **insert** as a new record.
6. Record `record_id` against the resulting row id, unless it is already there; an ID whose row did not join (above) is re-pointed. The insert is a plain one, so an ID another writer stored since the lookup fails the store rather than leaving this row unkeyed.
7. Insert any `fulltext_sources` against the resulting row id, except when [two papers' rows](#split-identity-consolidation) were found: then against the row agreeing with the record, or none.
8. Apply `grants` and `affiliations` against the same row as step 7.

**Merge behaviour:**
- Appends new source names to the existing `sources` list (no duplicates).
- Fills `NULL` fields from the incoming record via `COALESCE`; never overwrites an existing non-`NULL` value.
- `authors`, `publication_types`, `keywords`: keeps the existing list if non-empty, otherwise takes the incoming one.
- `is_open_access`: can only be upgraded from `0` to the incoming value, never downgraded.
- `updated_at` is set to now.

**Grants and affiliations are replace-per-source.** Supplying rows replaces the stored rows **for each source those rows name**, and leaves every other source's alone; supplying none leaves everything untouched. So re-syncing PubMed replaces PubMed's grants and does not disturb OpenAlex's.

This is the one rule to understand about these two tables, and it differs from `fulltext_sources`, which simply accumulates — a paper genuinely has several full-text URLs, whereas each source states that paper's funding completely and its statement should supersede its own previous one rather than pile up.

The design makes three things true at once:

| | |
|---|---|
| Re-syncing a day is **idempotent** | delete-then-insert within the source, so no duplicates accumulate |
| A corrected record is **self-correcting** | PubMed's new set supersedes PubMed's stale set |
| Sources **coexist** | scoping by source means the last sync no longer wins outright |

That last one was a real defect before the `source` column existed: with replacement scoped by publication alone, PubMed's grants replaced OpenAlex's and then OpenAlex's replaced PubMed's, flip-flopping on every sync with no error and no warning. OpenAlex's API does carry funder data, so this was not hypothetical.

The "supplying none leaves it alone" half is separate and still needed: an absent `<GrantList>` means the record did not carry the data, not that the funding was withdrawn — and with no rows there is no source to scope a delete to anyway.

**Transactions:** the whole store (row consolidation, insert/merge, full-text
sources, grants and affiliations) is one atomic transaction. Standalone calls
commit on return; calls made inside a caller's `transaction(conn)` block join
it via a savepoint, deferring the commit to the caller (this is how `sync()`
batches a whole day into one commit — see `bmlib.db.transaction`).

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `conn` | `Any` | *(required)* | A DB-API connection with the publications schema. |
| `pub` | `Publication` | *(required)* | The publication to store. **Mutated in place** to hold the normalised identifiers it was stored under: one left off its row (above) is `None` afterwards, so `pub.doi` or `pub.pmid` finds the row again *(unreleased)* (#888). |
| `fulltext_sources` | `Sequence[FullTextSource] \| None` | `None` | Optional full-text sources to associate with the publication. Their `publication_id` is ignored; the stored row's id is used. They accumulate across calls. When two papers' rows were found, they go to the row agreeing with the record, or to none (above). |
| `grants` | `Sequence[Grant] \| None` | `None` | Keyword-only. Funding awards. Replaces the stored rows for each `source` they name; leaves other sources', and everything, alone if empty. Every row **must** name a source — see below. |
| `affiliations` | `Sequence[AuthorAffiliation] \| None` | `None` | Keyword-only. Author affiliations, same replace-per-source rule. |
| `record_id` | `tuple[str, str] \| None` | `None` | Keyword-only. `(source, id)`, the source's own ID for the record. It finds the row again when the record has neither DOI nor PMID, and is kept beside the row. Anything but a tuple of two non-empty strings raises `ValueError` before anything is written. *(unreleased, #794)* |

**A row naming no source raises `ValueError`.** Scoping is the whole mechanism, so an unnamed row is not merely unlabelled — it is unreachable: no later sync can name it, so it can never be replaced, and each subsequent sync stacks a correctly-labelled duplicate beside it. `sync()` stamps the source for you from the record's own (`_stamp_source`), so this only concerns callers reaching `store_publication` directly. Note that `Grant.source` and `AuthorAffiliation.source` **default to `""`**, which is why the check lives in the storage layer rather than being left to the `NOT NULL` column — the column rejects `None`, but the value a forgetful caller actually produces is the empty string.

**Returns:** `"added"` for a new record, `"merged"` for an updated existing record.

**Example:**

```python
pub = Publication(
    title="A Novel Study",
    doi="https://doi.org/10.1234/EXAMPLE",   # prefix + case are normalised away
    pmid="12345678",
    abstract="We investigated...",
    authors=["Smith, John", "Doe, Jane"],
    journal="Nature",
    publication_date="2025-01-15",
    sources=["pubmed"],
    first_seen_source="pubmed",
)
result = store_publication(conn, pub)
print(result)    # "added" or "merged"
print(pub.doi)   # "10.1234/example" — mutated in place
```

---

### `get_publication_by_doi`

```python
def get_publication_by_doi(conn: Any, doi: str) -> Publication | None
```

Look up a publication by DOI. The argument is normalised before lookup, so any case or prefix variant matches. Returns `None` if not found.

---

### `get_publication_by_pmid`

```python
def get_publication_by_pmid(conn: Any, pmid: str) -> Publication | None
```

Look up a publication by PMID. The argument is whitespace-stripped before lookup. Returns `None` if not found.

---

### `get_grants` and `get_author_affiliations`

```python
def get_grants(conn: Any, publication_id: int) -> list[Grant]
def get_author_affiliations(conn: Any, publication_id: int) -> list[AuthorAffiliation]
```

Read back what [`store_publication`](#store_publication) persisted for one publication. Both return an empty list when nothing was stored. Affiliations come back ordered by `position`, so the first and senior authors are at the ends.

Rows from every source come back together — filter on `source` when you want one source's account of the paper.

```python
pub = get_publication_by_pmid(conn, "12345678")
funders = {g.agency for g in get_grants(conn, pub.id) if g.agency}
per_source = {g.source for g in get_grants(conn, pub.id)}   # e.g. {"pubmed"}

first_author_affiliations = [
    a.affiliation for a in get_author_affiliations(conn, pub.id) if a.position == 0
]
```

---

### `add_fulltext_source`

```python
def add_fulltext_source(
    conn: Any,
    publication_id: int,
    source: str,
    url: str,
    fmt: str,
    version: str | None = None,
) -> bool
```

Add a full-text source for a publication. Commits when called standalone; joins the caller's open transaction otherwise.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `conn` | `Any` | *(required)* | A DB-API connection. |
| `publication_id` | `int` | *(required)* | The publication's database ID. |
| `source` | `str` | *(required)* | Source name (e.g. `"pmc"`, `"publisher"`). |
| `url` | `str` | *(required)* | URL to the full text. |
| `fmt` | `str` | *(required)* | Format (e.g. `"html"`, `"pdf"`, `"xml"`). |
| `version` | `str \| None` | `None` | Version string. |

**Returns:** `True` if inserted, `False` if the `(publication_id, url)` pair already exists.

---

## Sync Orchestrator

### `sync`

```python
def sync(
    conn: Any,
    *,
    sources: list[str] | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    email: str = "",
    api_keys: dict[str, str] | None = None,
    source_configs: dict[str, dict[str, Any]] | None = None,
    on_record: Callable[[FetchedRecord], None] | None = None,
    on_progress: Callable[[SyncProgress], None] | None = None,
    recheck_days: int = 0,
    _fetcher_override: dict[str, Callable] | None = None,
) -> SyncReport
```

The sole public entry point for ingestion. Ensures the schema exists, determines which days need fetching per source, fetches records, deduplicates, and stores them one day per transaction.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `conn` | `Any` | *(required)* | A DB-API connection. |
| `sources` | `list[str] \| None` | `None` | Source names to sync. Defaults to **every registered source that is not opt-in** (`SourceDescriptor.opt_in`), which includes any you registered yourself; `europepmc` is opt-in, so name it to run it *(0.14.0, PR #790)*. |
| `date_from` | `date \| None` | `None` | Start date (inclusive). Defaults to yesterday (`today - 1 day`). |
| `date_to` | `date \| None` | `None` | End date (inclusive). Defaults to today. |
| `source_configs` | `dict[str, dict[str, Any]] \| None` | `None` | Per-source config. Each inner dict is unpacked as `**kwargs` into that source's fetcher. **Supersedes `email` and `api_keys` entirely when provided.** |
| `email` | `str` | `""` | *(legacy)* Contact email. Folded into `source_configs["openalex"]["email"]`. |
| `api_keys` | `dict[str, str] \| None` | `None` | *(legacy)* Source name → API key. Folded into `source_configs[source]["api_key"]`. |
| `on_record` | `Callable[[FetchedRecord], None] \| None` | `None` | Callback invoked with each `FetchedRecord` **as it is fetched, before it is stored**. See [the contract](#the-on_record-contract). |
| `on_progress` | `Callable[[SyncProgress], None] \| None` | `None` | Callback invoked with `SyncProgress` updates. Passed directly to each fetcher. |
| `recheck_days` | `int` | `0` | If > 0, re-fetch completed days last verified more than this many days ago. |
| `_fetcher_override` | `dict[str, Callable] \| None` | `None` | Private. Source name → callable, for testing. When set, no HTTP client is created and `client` is passed as `None`. |

**Returns:** `SyncReport`

**Raises:** `ValueError` *(0.10.0, #99)* — before any source is touched
and before the HTTP client is built — when either input would take day
selection outside the calendar:

| Rejected | Why |
|----------|-----|
| `date_from` or `date_to` that is not a `datetime.date` | A `str` — the type `DownloadDay.date` and `FetchResult.date` both use — escaped as `AttributeError` from `date_from.isoformat()`. |
| `date_from` or `date_to` that is a `datetime` | `datetime` subclasses `date`, so this satisfies every type checker and defeats every value check below (`datetime.max == date.max` is `False`). See the note after the table — it is the only one of these that could fail *silently*. |
| `date_to` equal to `date.max` | Day selection asks which day *follows* the last day of the window, and there is none. |
| `recheck_days` that is not an `int` | `float('nan')` slips both range checks below, since every comparison against it is false, and then silently disables rechecking. |
| `recheck_days` below `0` | Silently ignored until now (`recheck_days > 0` is simply false), so a caller who misread the parameter got the opposite of what they asked for, without a word. |
| `recheck_days` reaching back before `date.min` | `today - timedelta(days=recheck_days)` has to land on a real date. |

These fail in three different ways, and the table above is ordered by how
badly. **Two raised nothing at all.** A negative `recheck_days` was swallowed
by `recheck_days > 0`, and `nan` reached the same silence through both range
checks — neither is an arithmetic hazard, and both are rejected as caller
bugs of the same family. **A `datetime` on both ends is the worst case:** the
walk succeeds, the run reports success, and `download_days.date` is written
with a time component (`'2026-08-13T21:57:49.806663'`) that no later
date-keyed lookup can match — so the day is re-fetched for the life of the
installation and the table fills with rows nothing reads. **The rest raised**
`OverflowError` (the two range cases) or `TypeError` / `AttributeError` (a
`str`, or a `datetime` mixed with a `date`) from inside day selection.

`sync()`'s `try` carries only a `finally`, so anything raised there escaped
the whole multi-source run and lost the `SyncReport` with it — before a
single record was fetched, and for every source rather than for one day. The
validation is at the entry point on purpose: catching `OverflowError` around
the arithmetic instead would convert a caller bug into a day that quietly
looks like it needs no fetch, which is the failure mode [the whole
day-durability family](#which-days-get-fetched) exists to remove.

**It also raises `TransactionModeError` (a `ValueError`) for a connection
`transaction()` cannot honour** *(0.11.0, #449)*: psycopg2 with
`autocommit` on, or Python 3.12+ `sqlite3` opened with `autocommit=` either
way (see
[`require_transaction_control()`](database.md#require_transaction_control)).
On psycopg2 a day's records and its `download_days` row did not commit
together, and the per-day lock (#447) lasted one statement. On `sqlite3`
nothing committed at all. The check comes **first**, ahead of the schema DDL
and every request. Left to `transaction()` alone it would have come at the
first day's store, after that day's fetch, and been raised out of `sync()`,
losing the run's `SyncReport`. A mode changed on the connection *during* the
run raises it out of the day it reaches; the per-day handler lets it through
rather than recording it as that fetcher's failure.

An **empty** window — `date_from` after `date_to` — is *not* rejected. It is
what the ordinary incremental-sync idiom produces once it has caught up
(`date_from = last_synced + 1 day`, `date_to = today`), so raising would turn
a caller that is simply up to date into a crashing one. It writes no row and
claims no day. The report comes back with `days_processed == 0` and every
source for which a fetcher was found listed in `sources_synced`.

A window reaching into the **future** is not rejected either, and instead
returns a `SyncReport.notes` line and logs a WARNING *(0.10.0)*. A day
that has not ended cannot satisfy [the durability
rule](#when-a-day-is-over) — which requires a fetch at or after 12:00 UTC on
the following day — so each future day is stored `completed` and re-offered
on every subsequent run, forever. Rejecting the window was considered and
refused: the past half of a window ending tomorrow is perfectly fetchable and
raising would discard it too. Making the cost answerable from the return
value is what `notes` already exists for.

**HTTP client:** when `_fetcher_override` is `None`, `sync()` creates one `httpx.Client` for the whole run, with a 30 s timeout and a `User-Agent` of `bmlib/{version} (mailto:{email}) python-httpx/{httpx_version}`, where `{version}` is `bmlib.__version__` — the same header `bmlib.transparency` sends, from one shared helper *(0.11.0 — issue #196: it used to omit the `python-httpx` token, the shape ClinicalTrials.gov refused in #194)* — where the email is taken from `source_configs["openalex"]["email"]`, falling back to the `email` parameter, and finally to the literal `unknown`. The client is closed in a `finally` block.

### Which days get fetched

For each source, `sync()` walks `date_from`..`date_to` and selects a day when:

- There is **no `download_days` row** for that source/day.
- The row's `status` is anything other than `"completed"`.
- The row's `downloaded_at` shows the fetch happened **before the day was over everywhere on earth** — see below.
- `recheck_days > 0` **and** the row's `last_verified_at` is older than `today - recheck_days`, is `NULL`, or cannot be read.
- *(0.11.0, #325)* For a source declaring [`settle_days`](#a-source-that-fills-its-days-late): a row **outside** the window that is not final — a `"completed"` day that has not settled, or any other status.
- *(unreleased, #858)* For a source declaring [`recheck_age_percent`](#a-source-whose-settled-days-still-grow): a settled `"completed"` row, inside the window or out, whose day has aged by that much since it was last fetched.

Any other day with a `"completed"` row is skipped.

> **Changed (0.10.0).** The third rule replaces an unconditional *today is always re-fetched* branch (#95). That branch re-offered today and nothing else, so a day captured **as** today was stored `"completed"` and, being neither `today` nor `"failed"` tomorrow, was never offered again at the default `recheck_days=0`. A 09:00 cron durably lost whatever was indexed over the remaining 15 hours. No reconciliation rule can catch it: the source's own count agreed at 09:00, because the walk really did deliver everything that existed then.

#### When a day is over

A completed day counts as durable only once it was fetched at or after **12:00 UTC on the following day**. The hour is not a safety margin:

- Day *D* finishes last in UTC−12, whose midnight is noon UTC on *D+1*.
- That same instant is exactly the point beyond which "now" can no longer fall inside day *D* anywhere on earth — which is why this one rule *subsumes* the old `today` special case rather than approximating it, and why the wall clock no longer *decides* whether a completed day is done. It is still read, but only as the upper bound described below, which can move the answer towards a re-fetch and never away from one.

Both cheaper rules are unsafe, and not hypothetically. PubMed, bioRxiv/medRxiv and OpenAlex are US-based (UTC−5 to UTC−8): comparing UTC *dates* would call a fetch at 00:30 UTC on *D+1* durable while PubMed's own day *D* still had four and a half hours to run (US Eastern in winter; three and a half on daylight time, and longer for a Pacific-time source), and comparing *local* dates is up to 16 hours out for a machine in Sydney. Europe PMC is run by EMBL-EBI in the UK (UTC+0, UTC+1 in summer), so its day ends before theirs and the same boundary covers it.

**What it costs.** One extra day-fetch per run under the default window `[yesterday, today]` — two rather than one — because day *D* is offered again on *D+1*, which is the point of the fix. A caller passing a window of three days or more, whose run happens before 12:00 UTC, pays one more again (three); the cost does not grow with the window beyond that, and disappears entirely for a run at or after 12:00 UTC. `store_publication()` merges, so every re-fetch is idempotent.

**What it costs once, on upgrade.** Every `download_days` row written by the previous release was stored while its own day was still current, so none of them is durable under this rule and the whole window is re-fetched on the first run after upgrading — measured at 29 of 29 days for a 30-day window, per source. It is one-off and self-correcting, but a wide window across several sources will make that first run much longer than the ones after it, and may meet a source's rate limiter.

**When a day is never certified.** Under the default two-day window, a run that happens before 12:00 UTC never certifies anything: day *D* is fetched on *D*, offered once more on *D+1* at the same hour — still short of its own boundary — and then leaves the window. No records are lost, because that *D+1* fetch does happen after day *D* ended for every built-in source, US-based or in the UK; but the row stays permanently non-durable, so a caller who later widens the window will re-fetch it. **Run at or after 12:00 UTC, or pass a window of three days or more,** and every day settles.

**What it does not fix.** Late *indexing*. A record that appears for day *D* three days later is not covered by any rule about when *D* ended — `recheck_days` is what exists for that, and a source whose days are *routinely* filled late declares a settle period instead (next section), or that it must be fetched again as it ages ([below](#a-source-whose-settled-days-still-grow)).

#### A source that fills its days late

> **New *(0.11.0, #325)*.**

bioRxiv's `/pubs` endpoint files a record under the date its **journal publication** appeared, and bioRxiv learns of a publication weeks after it happens. Measured on 2026-09-27 as one snapshot of weekly totals, the bioRxiv week just ended held **1** record, the week before **3**, the weeks two to five weeks old 135-470, and every week from six to seventy-six weeks old a steady 450-580 — weeks of different ages, not one week watched filling. Under the 12:00 UTC rule alone such a day is durable the morning after it ends, when it is nearly empty, and the default window `[yesterday, today]` has moved past it by the next run, so it would never be fetched again.

A source declares this with `SourceDescriptor.settle_days` (`biorxiv` and `medrxiv`: **90**, roughly twice the measured plateau; whether anything is still added after that is not measured. `biorxiv-details` and `medrxiv-details`: **7** *(0.14.0, #341)*, a bound rather than a measurement: `/details` files a version under the day it was posted, and old days hold their counts, but how soon a day is whole after it ends is being measured (#759, `scripts/sample_biorxiv_details_days.py`). `europepmc`: **3** *(0.14.0, PR #790)*, fixed before measurement: Europe PMC loads index days and full-text days in batches, and no settle period makes a completed day whole, #858). For such a source:

- a completed day is durable only once it was fetched **at least `settle_days` after** 12:00 UTC on the following day;
- every row that is not yet final — a `"completed"` day not yet durable, or a day whose last fetch did not complete — is re-offered on **every run, whatever the window**, however old it is. A floor such as "the last 90 days" would strand the days of a cron stopped for a season, which are exactly the incomplete ones.

Only rows that exist are revisited, so the window still decides which days a caller asked for. A `"failed"` row is included because these revisits are what fail: one that does overwrites the completed row, and left to the window the day would never be offered again. A day that fails permanently retries on every run with an ERROR, as a failed day inside the window does. **The cost** is about one request per unfinished day per run: about `settle_days + c` completed days per source in steady state for a cron running every *c* days, mostly one page each — roughly ninety each for `biorxiv` and `medrxiv` on a daily cron, about eight each for `biorxiv-details` and `medrxiv-details`, at several 30-record pages a day, and about four for `europepmc`, at as many 1,000-hit pages as your query's day holds — all merged idempotently by `store_publication()`. On the first run after upgrading, every completed bioRxiv or medRxiv row fetched less than ninety days after its day ended is revisited on each run until it settles, which is most of a daily cron's history walked for the publication population for the first time, and **every failed row of those sources is retried**, which recovers the days the `/details` outage failed. A revisit is [held to the day's peak](#a-re-fetch-is-held-to-the-days-peak) where the row has one, which a row an earlier bmlib wrote does not: refused below half while the day is unfinished and inside its refusal window, and otherwise recorded with a note when it stores fewer than the day was last recorded at. `pubmed` and `openalex` declare `0` and are unchanged.

#### A source whose settled days still grow

> **New *(unreleased, #858)*.**

No settle period makes a Europe PMC day whole. Records start matching a search long after their days settled: open access is granted, a later indexing adds a publication type, a full text arrives dated on a day a year old (the counts are under [`fetch_europepmc`](#fetch_europepmc-0.14.0)). `recheck_days` does not help a daily job, because it looks only inside the window.

A source declares this with `SourceDescriptor.recheck_age_percent` (`europepmc`: **50**, `EUROPEPMC_RECHECK_AGE_PERCENT`; no other built-in). A completed, settled day is fetched again once the time since its last fetch reaches that percentage of the age it had then, **whatever the window**. Age counts from 12:00 UTC on the following day. At 50, with one run a day, a day is fetched at ages of about 3, 5, 8, 13, 20, 31, 47, 71, 107, 161, 242, 364, 547, … days.

- **The cost** is about 15 more days fetched per daily run over a ledger six years long, 16 over ten years, and about 80 per weekly run. A narrow query's day is one request; a broad one's is about 7 MB per 1,000 records.
- **What it leaves**: a late record can take up to half its day's age to arrive. It is delayed, not lost. 50 is a choice, not a measurement.
- Only days with a row are fetched again, so the window still decides which days a caller asked for. `recheck_days` still works, and adds to it.
- Such a day is already final, so a re-fetch that stores fewer records than before is recorded with a note (next section). No stored record is deleted.

#### A re-fetch is held to the day's peak

> **New *(0.11.0, #346)*.** Rule chosen by the maintainer on 2026-10-06.

Before writing a day's row, `sync()` compares the number of records this fetch stored with `download_days.peak_count`, the most records any fetch of that day has stored since the column was first written (for a day fetched in parts, the skipped parts credited at their checkpoints). It used to replace the stored count unasked, so a day could become durable on a count lower than one bmlib had already seen. Under a settle period a day is re-fetched on every run for ninety days, and if the fetch that settles it meets `/pubs` serving its quiet-day body (`collection: []`, no `total`), that body reconciles as a clean empty day: the row would go 105 → 0, become durable, and every record `/pubs` had paired to the day since the last good fetch would be lost without a line at any level. No `/pubs` incident of that shape has been observed; the path is real, and it exists for every source on a day captured before it was over.

| Stored row | This fetch | What is written |
|---|---|---|
| no row, or no `peak_count` on a source declaring `settle_days` | anything | this fetch's status and count, as before; the peak starts here |
| any | **failed** | `"failed"` and this fetch's count; the peak is kept, or raised if this fetch stored more |
| any | **completed**, at least half the peak | `"completed"`; a WARNING and a `notes` line if fewer than the day was last recorded at (below) |
| **not yet final**, inside the refusal window | **completed**, fewer than half the peak | `"failed"`, the peak kept; an ERROR and an `errors` line |
| final, or past the refusal window | **completed**, fewer than half the peak | `"completed"`; a WARNING and a `notes` line naming the peak and which of the two let it through, if fewer than the day was last recorded at |

- **A stored row is final** when it is `"completed"` and was fetched after the day ended everywhere and, for a source declaring `settle_days`, after the day settled — exactly the test that stops a day being offered again. A failed row is never final. So a final row is re-fetched only under `recheck_days` or its source's `recheck_age_percent` *(unreleased, #858)*, which is where a genuine upstream shrink lives (a record deleted or merged at the source), and it is recorded with a note rather than refused.
- **The refusal window** is `settle_days` + 30 days after the day ended: 120 days for `biorxiv` and `medrxiv`, 37 for `biorxiv-details` and `medrxiv-details`, 33 for `europepmc`, 30 for `pubmed` and `openalex`. It outlasts the fetch that settles a day, which is the one an incident would hit, and it ends, because a refused day is `"failed"` and a failed preprint day is offered on every run: without an end, a day that genuinely lost more than half its records would be an ERROR on every run for good. Past the window the lower count completes with a note. The 30 days is a margin measured against nothing, where the settle period doubles a measured plateau.
- **A refused day** is offered again on every run for a source declaring `settle_days`, and otherwise only while the caller's window covers it. A PubMed or OpenAlex day can therefore leave the default window `"failed"`, as any failed day can (#342); the row then says the day is incomplete, where before it said the day was complete.
- **The floor is `SHORTFALL_FAILURE_RATIO`**, the one the fetchers judge a walk by, and like it is a rule fixed before measurement (#92). It costs a genuine drop below half inside the window — most plausibly a tiny day losing its only record, 1 → 0 — an ERROR on every run it is offered until the window ends, or until you **delete the day's `download_days` row**, as the message says. That removes the peak; the next fetch stores whatever the source serves.
- **The peak, not the previous count**, is the baseline for a refusal, so a run of shrinks each above half of the one before (105 → 60 → 50) is refused once it falls below half of the peak, rather than eroding the day one note at a time.
- **A note is judged against what the day was last recorded at**: a completed row's own count, so a day recorded lower is noted once and not again on every later fetch at that count — but the peak where the stored row is `"failed"`, whose count is only what an unfinished fetch stored. A refusal stores 0, so judged against that a recovery to 60 of 105 completed with no line at all; it is noted against the 105.
- **A row written by an earlier bmlib has no peak**: the column is added empty by `ensure_schema()`. For `biorxiv` and `medrxiv` — any source declaring `settle_days` — such a row is held to nothing. This is deliberate. 0.10.0's `biorxiv` and `medrxiv` counts are of `/details`, preprints *posted* that day, which `/pubs` served 8% to 41% of on each of four probed days, and every such row fetched before its day settled is revisited after upgrading; held to those counts, such days would have been refused.
- **For a source settling at once — `pubmed`, `openalex`, and a third-party source not declaring `settle_days` — a row with no peak is held to its own `record_count`** *(0.11.0, #446)*. Their counts are of the population they still fetch, so a 0.10.0 PubMed day captured before it was over is not completed at 0 by an empty answer on the first run after upgrading. A `record_count` bmlib could not have written, `NULL` included, is named at WARNING (and in `notes`, if the fetch completed) and nothing is compared.
- **A refused day keeps its part checkpoints**, as any failed day does. A part is skipped only while its current count still matches the checkpoint, so an incident that persists is refused again without re-walking, and a recovered source re-walks the parts that moved.
- **A `peak_count` that cannot be read** — anything but `NULL` or a non-negative integer, which bmlib never writes — is named at WARNING (and in `notes`, if the fetch completed) and not compared; this fetch's count replaces it.

The lines read:

```
biorxiv/2024-03-20: stored 0 record(s) where an earlier fetch of this unfinished day stored 105 — below the 50% floor, so the day is recorded as failed, for up to 120 days after it ended. Delete this day's download_days row if the day really shrank
pubmed/2024-03-20: stored 98 record(s) where an earlier fetch stored 105; recording the lower count
pubmed/2024-03-20: stored 40 record(s) where an earlier fetch stored 105; recording the lower count, the day being past its 30-day refusal window
pubmed/2024-03-20: stored 40 record(s) where an earlier fetch stored 105; recording the lower count, the day being already final
```

**A `downloaded_at` that cannot be read fails closed** and logs a WARNING naming the source, the day and the value. The column is `NOT NULL TEXT` and bmlib has only ever written an aware UTC ISO timestamp, so a value that is naive, unparseable, or not a string at all came from somewhere else; reading it as durable would lose the day permanently, while the re-fetch it triggers rewrites the column, so the row heals itself. The naive case matters most: `aware >= naive` raises `TypeError`, which unguarded would abort the sync from inside day selection — for the first source in the list, before any of its records were fetched, and after any earlier source's days had already been committed.

**A `downloaded_at` that reads cleanly but cannot be true fails closed too.** A fetch cannot have happened in the future, so a value more than five minutes ahead of now — a restored backup, a host resuming with a bad RTC, an external writer — is rejected with a WARNING rather than believed. Without it the guard was loud about a value it could not parse and silent about one asserting the day was fetched tomorrow, which is #95's own failure mode: every such day reads durable forever. The five minutes absorbs ordinary host clock skew; it is deliberately small, because a value rejected wrongly costs one merged re-fetch while a value accepted wrongly loses the day.

**An unreadable `last_verified_at` rechecks rather than raising.** Only its calendar date is used, so a naive value is fine here — but a corrupt one read raw raises `ValueError` from inside day selection and takes the whole run with it, so it is guarded the same way and warns. A `NULL` is the documented "never verified" state, not a fault, and rechecks silently.

### Buffering and commit batching

This is the core of the 0.4.0 rewrite and the reason for the `on_record` contract change.

For each source/day, `sync()` runs two distinct phases:

1. **Fetch phase (no database writes).** The fetcher streams records into an internal `handle_record` callback, which appends each one to an in-memory list for the day and forwards it to your `on_record`. Nothing is written to the database.
2. **Store phase (one transaction).** After the fetch returns, a single `with transaction(conn):` block wraps the entire store loop *plus* the `download_days` status upsert.

Why it is built this way:

- **One commit per day, not one per record.** Each `store_publication()` call joins the open transaction via a savepoint rather than committing, so a day of several thousand records costs a single commit/fsync.
- **The write lock is never held across network I/O.** Because records are buffered during the fetch, SQLite's write lock is taken only for the store loop, not for the minutes-long, network-bound fetch. Concurrent readers and writers are not blocked while the fetcher is waiting on an API.
- **Two syncs of one day take turns** *(0.11.0, #447)*. Each transaction that writes a day — a part's flush and the closing block — takes a lock before it reads anything: SQLite's one write lock (through a no-op `UPDATE`), or on PostgreSQL an advisory lock on the source and day. The closing block reads the stored row to judge this fetch against the day's peak (below), and read unlocked, two syncs both judged the row as it stood before either wrote: PostgreSQL then wrote a peak lower than the one the other sync had just raised, and SQLite refused the second write and `database is locked` escaped `sync()`. A sync waits for the other's transaction to commit — on SQLite for up to the connection's busy timeout (5 seconds by default in `sqlite3`), and on SQLite any other writer of the database can cause that wait. A wait that times out in the closing block costs that day alone: nothing has been written, the day is left as an earlier run stored it with a line in `SyncReport.errors`, and the run goes on. Called inside a transaction of your own, a `sync()` on SQLite has read before it locks, so the two do not take turns and the later one's day fails that way instead.
- **A failed record does not lose the batch.** Per-record exceptions roll back to that record's own savepoint, increment `records_failed`, log (with the exception *type*, so a `TypeError` affecting every record does not read as bad data from the source), and continue.
- **The day status commits atomically with its records.** The `download_days` row lands in the same transaction, so the database can never claim a day is `"completed"` while its records are missing. If writing that status row itself fails, the whole day rolls back and the error propagates — the day is simply left unrecorded and retried on the next run.

> **Changed (0.10.0).** A day is recorded `"failed"` — and so retried — if **any** record failed to store, not only if the fetch itself failed (#90); and the fetcher's status is read against an allowlist, so anything that is not exactly `"completed"` or `"failed"` is logged and recorded as failed rather than coerced to success (#89). Both cases also append a line to `SyncReport.errors` naming the source and the day. Retrying is safe because `store_publication()` merges. The cost to know about: a record the storage layer will *never* accept pins its day into a retry on every run — loudly, with an ERROR and an `errors` line each time, rather than silently missing.

The trade-off is memory: the whole day is held at once. In practice this is a few thousand records and tens of megabytes with abstracts.

> **Changed (0.11.0, #105).** A source that declares [`SourceDescriptor.resumable`](#sourcedescriptor-and-sourceparam) drains that buffer **once per finished part** rather than once per day, which is what keeps a 242,000-record day out of memory. Every part the fetcher walked to its end drains it, including one that reconciled short — otherwise the bound would hold only while the source behaves. The part's records and its `download_day_parts` checkpoint commit in the same transaction, so a checkpoint can never attest to records a rollback discarded; a part that reconciled short, or one holding a record that would not store, is flushed without a checkpoint. Whatever the parts did not already flush is stored by the day's own transaction as before, so the two paths converge on the same `download_days` upsert.

**Failure isolation.** A fetcher exception — a misconfigured source (e.g. OpenAlex's required `email` missing), a network failure, or a bug inside the fetcher — is caught **per day**. It is logged, synthesised into a `FetchResult(status="failed", ...)`, appended to `SyncReport.errors`, and the run continues with the next day and the next source. One broken source never aborts a multi-source run or discards the report.

### The `on_record` contract

> **Changed in 0.4.0.** `on_record` is now invoked *before* the record is stored.

What a callback **may** assume:

- It receives a fully normalised `FetchedRecord` (not a raw dict, and not a `Publication`).
- It is called once per record, in fetch order, on the calling thread.
- The one field dropped during storage — `extras` — is still present here. This is the only place to capture it. (`pmc_id` is stored as `Publication.pmcid`; `grants` and `author_affiliations` *are* persisted, into their own tables.)

What a callback **must not** assume:

- That the record exists in the database. It does not yet; it is only buffered.
- That `Publication.id` is available, or that `get_publication_by_doi()` will find the record.
- That being called means the record will be stored — a later per-record failure, or a failure writing the day-status row, can roll it back.
- That raising is safe. An exception from `on_record` escapes into the fetcher's record loop and aborts the rest of that day's fetch — `fetch_biorxiv` and `fetch_europepmc` convert it into a failed `FetchResult` (europepmc's names it: "Handing on a Europe PMC record … failed"), while `fetch_pubmed` and `fetch_openalex` let it propagate to `sync()`'s per-day handler. Either way the day is marked `"failed"` (and retried next run), though whatever was buffered before the throw is still stored. Catch your own exceptions.

To act on records **after** they are durably stored, do the work between `sync()` calls (for example one call per day, then query the database), rather than in `on_record`.

**Write batching — changed in 0.3.0:**

Each day's records are buffered in memory during the fetch and stored in one
batch afterwards, inside a single per-day transaction. Consequences:

- Writes cost one commit per synced day instead of one per statement, and
  SQLite's write lock is never held across network I/O.
- `on_record` fires while the fetcher streams, **before** the record is
  stored — the callback must not expect to read the record back from the
  database. Use it for progress display, filtering statistics, or side
  channels, not for read-after-write.
- A day's records are held in memory for the duration of that day's fetch.
- The day's `download_days` status row commits atomically with the day's
  records: a crash mid-day leaves the day marked incomplete and it is
  re-fetched next run.

**Example:**

```python
from datetime import date
from bmlib.db import connect_sqlite
from bmlib.publications import sync

conn = connect_sqlite("publications.db")

# Modern configuration: one config dict per source, unpacked into the fetcher
report = sync(
    conn,
    sources=["pubmed", "biorxiv", "openalex"],
    date_from=date(2026, 6, 1),
    date_to=date(2026, 6, 7),
    source_configs={
        "pubmed": {"api_key": "your_ncbi_api_key"},
        "openalex": {"email": "researcher@example.com"},
    },
)

print(f"Sources: {report.sources_synced}")
print(f"Days processed: {report.days_processed}")
print(f"Added: {report.records_added}, merged: {report.records_merged}")
print(f"Failed: {report.records_failed}")
for err in report.errors:
    print(f"  ! {err}")
```

```python
# Progress reporting
def on_progress(progress):
    pct = (progress.records_processed / max(progress.records_total, 1)) * 100
    print(f"  {progress.source} {progress.date}: {pct:.0f}%"
          f" ({progress.records_processed}/{progress.records_total})")

report = sync(
    conn,
    sources=["pubmed"],
    date_from=date(2026, 6, 1),
    date_to=date(2026, 6, 1),
    on_progress=on_progress,
)
```

```python
# Capturing fields that storage drops, safely
pmc_ids: dict[str, str] = {}

def on_record(record):
    try:
        if record.pmc_id and record.doi:
            pmc_ids[record.doi] = record.pmc_id
    except Exception as exc:          # never let the callback fail the day
        print(f"callback error: {exc}")

report = sync(
    conn,
    sources=["pubmed"],
    # Not a first-of-month: that is a day of tens of thousands of records,
    # fetched in parts — see "A day over 9,999 records is fetched in parts".
    date_from=date(2026, 6, 3),
    date_to=date(2026, 6, 3),
    on_record=on_record,
)
# Records are queryable only now that sync() has returned and committed.
```

```python
# Legacy configuration — still supported, ignored if source_configs is given
report = sync(
    conn,
    # A six-month backfill: this window holds six first-of-month days, one of
    # them 1 January, and those six alone contribute roughly 600,000 records
    # and a few GB, fetched in parts on top of the ordinary days — see
    # "A day over 9,999 records is fetched in parts".
    date_from=date(2026, 1, 1),
    date_to=date(2026, 6, 30),
    email="researcher@example.com",
    api_keys={"pubmed": "your_ncbi_api_key"},
    recheck_days=30,
)
```

---

## Source Registry

Sources are looked up in a module-level registry. Built-ins are registered lazily on first access, guarded by a dedicated flag rather than registry truthiness — so a custom source registered *before* any lookup does not suppress the built-ins.

### Registry functions

```python
def register_source(descriptor: SourceDescriptor, fetcher: Callable[..., Any]) -> None
def list_sources() -> list[SourceDescriptor]
def get_source(name: str) -> tuple[SourceDescriptor, Callable[..., Any]]
def get_fetcher(name: str) -> Callable[..., Any]
def source_names() -> list[str]
```

| Function | Description |
|----------|-------------|
| `register_source(descriptor, fetcher)` | Register (or replace) a fetcher under `descriptor.name`. |
| `list_sources()` | Descriptors for all registered sources. |
| `get_source(name)` | The `(descriptor, fetcher)` tuple. Raises `ValueError(f"Unknown source {name!r}. Available: [...]")` if unregistered. |
| `get_fetcher(name)` | Just the fetcher callable. Same `ValueError` on an unknown name. |
| `source_names()` | Names of all registered sources. `sync()` defaults `sources` to those of them that are not opt-in. |

`bmlib.publications.fetchers` additionally exports `ALL_SOURCES = ["pubmed", "biorxiv", "biorxiv-details", "medrxiv", "medrxiv-details", "openalex", "europepmc"]` (the `*-details` names *0.14.0*, #341; `europepmc` *0.14.0*, PR #790), a backward-compatibility constant for code that reads the built-in list at module level. It lists every built-in, opt-in ones included, and does not reflect runtime registrations; use `source_names()` instead.

### Built-in sources

| Source | Display name | Fetcher | Parameters |
|--------|--------------|---------|------------|
| `pubmed` | PubMed | `fetch_pubmed` | `api_key` — NCBI API key for higher rate limits *(secret)* |
| `biorxiv` | bioRxiv | `fetch_biorxiv` (`server="biorxiv"`) | `api_key` — reserved, unused *(secret)* |
| `biorxiv-details` | bioRxiv (all postings) | `fetch_biorxiv` (`server="biorxiv"`, `endpoint="details"`) *(0.14.0, #341)* | `api_key` — reserved, unused *(secret)* |
| `medrxiv` | medRxiv | `fetch_biorxiv` (`server="medrxiv"`) | `api_key` — reserved, unused *(secret)* |
| `medrxiv-details` | medRxiv (all postings) | `fetch_biorxiv` (`server="medrxiv"`, `endpoint="details"`) *(0.14.0, #341)* | `api_key` — reserved, unused *(secret)* |
| `openalex` | OpenAlex | `fetch_openalex` | `email` — contact email for polite API access *(**required**)*; `api_key` — OpenAlex API key for premium access *(secret)* |
| `europepmc` | Europe PMC | `fetch_europepmc` *(0.14.0, PR #790; **opt-in**)* | `query` — Europe PMC search, without a date clause *(**required**)*; `email` — contact email sent to Europe PMC |

The four bioRxiv sources are thin wrappers that call `fetch_biorxiv` with their `server` and `endpoint`. **`biorxiv`/`medrxiv` and their `*-details` twins list different populations** — preprints by the day their journal version appeared, against every version by the day it was posted — and they are separate sources rather than one source with a setting because `download_days` is keyed by the source's name: a day completed under `/pubs` must not read as completed for `/details`. Sync both and the records meet on one row per DOI. `openalex` and `europepmc` have genuinely required parameters — omitting `openalex`'s `email` or `europepmc`'s `query` makes the fetcher raise `TypeError`, which `sync()` records as a failed day, and a blank `query` fails the day unsent. `europepmc` is opt-in, so a `sync()` that names no sources does not run it and so never fails for want of a query.

**Example:**

```python
from bmlib.publications import list_sources

for desc in list_sources():
    required = [p.name for p in desc.params if p.required]
    print(f"{desc.name:10s} {desc.display_name:10s} required={required or '-'}")
```

---

## Writing a Custom Fetcher

Every registered fetcher shares one calling convention:

```python
fetcher(client, target_date, *, on_record, on_progress=None, **config)
```

| Argument | Type | Description |
|----------|------|-------------|
| `client` | `Any` | The shared HTTP client (an `httpx.Client`), positional. `None` when `sync()` is driven with `_fetcher_override`. |
| `target_date` | `date` | The single day to fetch, positional. |
| `on_record` | `Callable[[FetchedRecord], None]` | Keyword-only. Call once per record. |
| `on_progress` | `Callable[[SyncProgress], None] \| None` | Keyword-only, may be `None`. Call after each page. |
| `**config` | `Any` | Whatever `source_configs[name]` contained, unpacked. Declare each key you accept as an explicit keyword parameter. |

Contract:

- Return a `FetchResult`, with `status` of **exactly** `"completed"` or `"failed"`. Any other spelling is logged and recorded as a failed day (changed, 0.10.0 — it used to be coerced to `"completed"`, which turned a third-party fetcher's failure into a durable success).
- Returning anything that is **not** a `FetchResult` is logged, named by type, and recorded as a failed day (changed, 0.10.0). A forgotten `return` used to reach `_resolve_day_status` outside the handler that wraps your fetcher, and the resulting `AttributeError` escaped `sync()` entirely — losing *every* source's `SyncReport`, not just your day's, while leaving earlier days committed.
- Emit `FetchedRecord` instances — always set `title` and `source`.
- Prefer catching your own HTTP errors and returning `FetchResult(status="failed", error=...)`; a raised exception is caught by `sync()` per day, but returning lets you report a partial `record_count`.
- **Reconcile before you report `"completed"`.** If your source tells you how many records the day holds, compare that against what it actually handed over, and return `"failed"` when the walk stopped short — see *Reconciling a walk against the source's own count* below. A `"completed"` day is durable: once it is in the past *and was fetched after the day was over* (see *When a day is over*), `_days_needing_fetch()` does not offer it again unless `recheck_days` is set, which is not the default. The one re-offer that rule guarantees is not a second chance you can rely on — it happens on *D+1* and only if the caller's window still reaches back that far.
- **Set `note` when the day completed imperfectly.** A day that came up short but not enough to fail is the case this exists for; `sync()` collects it into `SyncReport.notes`, which is the only place such a day is visible after the fact.
- **`"completed"` is your claim about this walk, not the day's final status.** `sync()` can still record the day `"failed"`: when a record will not store, and *(0.11.0, #346)* when this walk stored fewer than half of what an earlier fetch of an unfinished day stored, inside the day's refusal window (`settle_days` + 30 days after it ended) — see [A re-fetch is held to the day's peak](#a-re-fetch-is-held-to-the-days-peak). Report what your walk delivered and let `sync()` compare it.
- Rate-limit yourself. `sync()` does not throttle on your behalf.
- **You will not be passed anything you did not ask for** *(0.11.0, #105)*. `sync()` calls your fetcher with exactly `client`, `target_date`, `on_record`, `on_progress` and your own `source_configs` keys — nothing else — unless your `SourceDescriptor` sets `resumable=True`. That default exists because `register_source()` is public: a fetcher written against an earlier bmlib would raise on an unexpected keyword, and the raise is caught per day, so a working source would start recording `failed` days on upgrade.

#### Resuming a day fetched in parts *(0.11.0, #105)*

Set `resumable=True` on your `SourceDescriptor` only if your fetcher splits an over-large day into parts and can say when one is finished. `sync()` then adds three keyword arguments, which you must declare:

| Argument | Type | Description |
|----------|------|-------------|
| `completed_parts` | `Mapping[str, PartCheckpoint]` | Parts of this day a previous run finished, keyed by `part_key`. Empty on a first run. |
| `on_part_finished` | `Callable[[PartCheckpoint \| None], None]` | Call **after** every part you walked to its end without failing it: with a `PartCheckpoint` when it reconciled cleanly, and with `None` when it came up short but not far enough to fail. A part you *fail* ends the day and is not reported here — `sync()` stores its buffered records in the day's own closing transaction. `sync()` stores that part's records either way, in one transaction with the checkpoint where one is given. |
| `on_part_skipped` | `Callable[[str], None]` | Call with the `part_key` of every part you skipped because `completed_parts` still describes it. |

Three rules, each of which protects a guard rather than a feature:

- **Skip a part only if its key is checkpointed *and* its count still matches the stored `promised`.** Key alone is not enough: a part that has gained records since would be skipped for ever and those records would be permanently, silently absent. A count mismatch means re-walk, which is safe because `store_publication()` merges.
- **Count a skipped part as delivered when you reconcile the day**, or every resumed day fails its own day-total check — a resumed run never delivers those records, and the day's own count still includes them.
- **Report a skipped part through `on_part_skipped`, and only a skipped one.** That is what lets `sync()` credit its stored records to `download_days.record_count` without double-counting a part you actually re-walked.

- **Report every part you finished, and pass `None` for one that did not reconcile cleanly.** The callback is what empties `sync()`'s record buffer, so reporting only your clean parts makes the per-part memory bound conditional on the source behaving: a source that returns 37 short-but-not-failing parts of a 242,216-record day would have every one of those records held in memory at once.

Do not *checkpoint* a part that reconciled with a *note*, or one whose records you could not fully deliver — flush it with `None` instead. A later run would skip a checkpointed part and credit records that never arrived, and the note reporting them missing would not survive to that run.

**Example — registering a source backed by a local JSON dump:**

```python
import json
from datetime import date
from typing import Any

from bmlib.publications import (
    FetchedRecord,
    FetchResult,
    SourceDescriptor,
    SourceParam,
    register_source,
    sync,
)


def fetch_local_dump(
    client: Any,
    target_date: date,
    *,
    on_record,
    on_progress=None,
    dump_dir: str,
) -> FetchResult:
    """Emit records from {dump_dir}/{YYYY-MM-DD}.json."""
    path = f"{dump_dir}/{target_date.isoformat()}.json"
    try:
        with open(path) as fh:
            raw = json.load(fh)
    except FileNotFoundError:
        return FetchResult(
            source="local", date=target_date.isoformat(), record_count=0, status="completed"
        )
    except Exception as exc:
        return FetchResult(
            source="local",
            date=target_date.isoformat(),
            record_count=0,
            status="failed",
            error=str(exc),
        )

    for item in raw:
        on_record(
            FetchedRecord(
                title=item["title"],
                source="local",
                doi=item.get("doi"),
                abstract=item.get("abstract"),
                authors=item.get("authors", []),
                publication_date=target_date.isoformat(),
            )
        )

    return FetchResult(
        source="local", date=target_date.isoformat(), record_count=len(raw), status="completed"
    )


register_source(
    SourceDescriptor(
        name="local",
        display_name="Local dump",
        description="Reads pre-downloaded JSON files from disk",
        params=[SourceParam("dump_dir", "Directory holding YYYY-MM-DD.json files", required=True)],
    ),
    fetch_local_dump,
)

report = sync(
    conn,
    sources=["local"],
    date_from=date(2026, 6, 1),
    date_to=date(2026, 6, 3),
    source_configs={"local": {"dump_dir": "/data/dumps"}},
)
```

Registering under an existing name replaces that source's fetcher — useful for swapping in an instrumented or cached variant. Overriding a **built-in** name works directly, in any order:

```python
from bmlib.publications import register_source, get_fetcher

register_source(pubmed_descriptor, my_fetcher)
get_fetcher("pubmed") is my_fetcher   # True
```

`register_source()` registers the built-ins first, then writes your entry, so your override always wins. Before 0.4.0 it did not, and an override installed before the first lookup was silently reverted the moment lazy registration ran.

---

## Built-in Fetchers

Fetchers are used internally by `sync()` but can be called directly for advanced use cases. Each takes an HTTP client and one date.

All fetchers pass a `FetchedRecord` to `on_record`, matching `sync()`. (Before 0.4.0 the three built-ins annotated the parameter as `Callable[[dict], None]` while passing a `FetchedRecord`; the annotations were corrected, the behaviour never changed.)

### Reconciling a walk against the source's own count

> **New (0.10.0).** Issue #88.

Each built-in fetcher learns a record count before it walks pages — PubMed's `<Count>`, OpenAlex's `meta.count`, bioRxiv's `messages[0].total`, and *(0.14.0)* Europe PMC's `hitCount`, which [`fetch_europepmc`](#fetch_europepmc-0.14.0) holds to a stricter rule of its own (no shortfall floor). Before this change none of them compared that promise against what arrived, so a walk that stopped early returned `status="completed"`, `sync()` stored the day as done, and `_days_needing_fetch()` did not offer it again once it was in the past (with `recheck_days` at its default). The records were permanently absent, with nothing logged above INFO.

The comparison now happens in one shared place and applies three rules that differ in kind:

| Rule | Fires when | Threshold |
|------|-----------|-----------|
| **Stalled** | A page delivers no records while the source's own count says records remain. | None — broken outright, whatever the size of the gap. |
| **Unreconcilable** | Records arrived, but the source reported no count to judge them against, or *(0.14.0)* a count of 0, which the records contradict; or *(0.14.0)* the source reported a negative count, which is not a count (#795). | None — the walk cannot be shown to have finished. |
| **Shortfall** | The walk ended naturally but delivered less than half the promised count. | `SHORTFALL_FAILURE_RATIO = 0.5`, exclusive. |

Delivering nothing against no count, or against a count of 0, is the ordinary quiet day and passes silently. A shortfall too small to fail on completes, is logged at WARNING, and is returned as `FetchResult.note` — which `sync()` collects into `SyncReport.notes`, separately from `errors`, because that day will *not* be retried and is the one case where an operator has to be able to find it afterwards.

Three things worth knowing before relying on this:

- **The floor is a rule fixed before measurement**, unlike bmlib's other calibrated thresholds. It asserts only that no benign cause plausibly removes half a day's records. Issue #92 is the follow-up that measures the real distribution per source and tightens it — do not read `0.5` as a measured value.
- **Partitioning a PubMed day raised what that unmeasured floor exposes, by about 24×** *(0.11.0, #105)*. Before it, no PubMed day above 9,999 records was walked at all, so a `completed` day could be missing at most 4,999 records. Now every part of a partitioned day may come up to half short without failing, and the day's own total is judged against the same floor — so a 242,216-record day can be recorded `completed` while missing some 121,000 records, behind notes. Nothing about the rule changed; the population it applies to did. That is what makes #92 more urgent than when it was filed.
- **The floor exists because a failed day is retried forever.** `_days_needing_fetch()` re-offers a `failed` day on every later run, so treating a benign, permanent gap as a failure would re-fetch and re-merge that whole day for the rest of an installation's life. Sources are not exact: a record can be withdrawn between search and fetch, and an index can move under a long walk.
- **A count of `None` is not a count of `0`.** If you write a fetcher, pass `promised=None` when your source reported no count, never `0`. *(0.14.0)* Both now reach one verdict (only an empty delivery satisfies either, #795), but the failure names which one the source sent, and a `0` your source never sent misleads whoever reads it.

Each fetcher also refuses a malformed envelope rather than reading it through defaults, since an HTTP-200 error body is otherwise indistinguishable from a day with no publications: PubMed rejects an efetch response that is not a `PubmedArticleSet` (NCBI answers an evicted history session with `<eFetchResult><ERROR>…</ERROR>` at HTTP 200), and OpenAlex requires `results` to be a list and `meta` an object carrying a numeric `count`.

bioRxiv's check is deliberately weaker, and the difference matters if you touch it: it refuses a body carrying **neither** a `collection` key **nor** messages, rather than requiring a list `collection`. bioRxiv reports a quiet day by omitting `total`, and whether it also omits `collection` was never measured for the old `/details` endpoint; for `/pubs`, 6 of 6 quiet days sent `collection: []` (2026-09-27), which is six days rather than a guarantee — and requiring a key a quiet day may not send would fail that day on every later run for ever. One case therefore remains indistinguishable from a quiet day: an error body that carries messages and no collection. Issue #94 is the sampler that would measure bioRxiv's real quiet-day and error shapes and let the guard be tightened.

PubMed reconciles **delivered elements**, not parsed records: efetch delivers `<PubmedBookArticle>` elements that the fetcher deliberately does not parse, so counting parsed records would report a phantom shortfall on every day carrying a book chapter — and then re-fetch that day forever. It counts those two element names specifically rather than every child of the set, because `<DeleteCitation>` is also a legal child and counting it would both mask a real shortfall and stop an otherwise-empty page from registering as a stall.

### `fetch_pubmed`

```python
def fetch_pubmed(
    client: Any,
    target_date: date,
    *,
    on_record: Callable[[FetchedRecord], None],
    on_progress: Callable[[SyncProgress], None] | None = None,
    api_key: str | None = None,
    # 0.11.0, #105 — supplied by sync(); only used for a partitioned day
    completed_parts: Mapping[str, PartCheckpoint] | None = None,
    on_part_finished: Callable[[PartCheckpoint | None], None] | None = None,
    on_part_skipped: Callable[[str], None] | None = None,
) -> FetchResult
```

Fetch all PubMed articles published on `target_date` using NCBI E-utilities.

- ESearch (with `usehistory=y`) to count and stage PMIDs, then paged EFetch to retrieve XML.
- Pages through results in batches of 500 (`EFETCH_PAGE_SIZE`), advancing
  `retstart` by that fixed stride. `retstart` indexes the *session's UID list*,
  so page *k* covers the UIDs at `[k·500, (k+1)·500)` whether or not every one
  of them yields a record — measured, and the reason a page that comes back
  short is not re-requested (issue #96).
- Rate limits: `0.1 s` with an API key, `0.34 s` without — selected purely by whether `api_key` is truthy.
- Extracts: PMID, title, abstract, authors, journal, DOI, PMC ID, MeSH keywords, and full-text source URLs (PMC article page, DOI resolver). It also populates `publication_types` from `PublicationTypeList`, which is what the free Tier 1 quality filter classifies study design from (see [quality.md](quality.md)). Before 0.4.0 this field was left empty, so synced PubMed records skipped the free tier entirely.
- Populates `grants` from `<GrantList>` and `author_affiliations` from `<AffiliationInfo>`; `sync()` persists both (see [`Grant` and `AuthorAffiliation`](#grant-and-authoraffiliation)). It is the only built-in fetcher that produces either.
- Takes **no** `email` parameter.
- A response carrying a record count but **no history session** (`WebEnv` /
  `QueryKey`) returns `FetchResult(status="failed", ...)` naming what was
  missing, before any EFetch page is requested. Every page reads the session
  back, so without it each one would ask NCBI for `WebEnv=` — httpx encodes
  `None` as an empty parameter — and receive a document holding no
  `PubmedArticle`: on a 5,000-record day that is ten useless requests ending
  in `completed` with 0 records, which a caller cannot tell from a genuinely
  quiet day (fixed after 0.9.1).

#### A day over 9,999 records is fetched in parts *(0.11.0, #96, #105)*

NCBI's search backend serves only the **first 9,999 records** of a history
session: `retstart=9999` is HTTP 400 (*"For PubMed, ESearch can only retrieve
the first 9,999 records matching the query"*), and — more quietly — a page
whose window crosses that boundary is clamped to it without a word, so
`retstart=9500&retmax=500` comes back with 499 records at HTTP 200. So a day
larger than that cannot be walked in one session, and walking it as far as it
goes yields a last page indistinguishable from a day missing records.

**This is not rare, because `[Date - Publication]` is not `[EDAT]`.** A record
carrying only a year and a month is indexed at day 1 of that month, and one
carrying only a year at 1 January. Measured 2026-08-20: every first-of-month
day other than 1 January holds 49,543–90,571 records, and every 1 January
212,439–315,282, against a median ordinary day of 4,890. A backfill meets one
such day per month, plus a very large one per year.

`fetch_pubmed` splits such a day into **Entrez-date ranges that each fit**. It
counts the day inside the fixed root range `1900/01/01–2100/12/31`, halves any
range still over the cap, and stops halving a range as soon as it fits; each
resulting part is then walked exactly like an ordinary day — its own ESearch
session, the same 500-record page stride, the same stall rule, reconciled
against its own count — and the day's whole delivery is reconciled against the
day's own count afterwards. Nothing is fetched until the whole ladder is
planned, and the plan is logged at INFO before the first record arrives:

```
PubMed 2024-01-01 holds 242216 records, above the 9999 one history session
serves: fetching it as 37 Entrez-date parts
```

Four things to know:

- **The cost is real and it arrives without being asked for.** A
  242,216-record day is about **562 requests**, and it is worth knowing which
  half of that is measured. The measured half is the ladder — that day's
  count, its 37 parts and the 40 planning ESearches were all probed live on
  2026-08-21. Everything after planning is arithmetic and has never been
  confirmed by a full fetch: the 37 session ESearches are one per measured
  part and **no session ESearch was ever issued** (the sampler's `--partition`
  mode opens none), the ~**503** EFetch pages come from the record count over
  the 500-record page size **rounded up per part** — `_walk_session` pages one
  part at a time, so the day costs the sum of `ceil(nᵢ/500)` over its 37 parts,
  bounded 485–521, where 485 is what one single session would have cost — and
  ~**1 GB** from those at roughly 4 KB a record. A
  six-year backfill window holds some 72 such days, so roughly **6.2M
  records and ~25 GB**, and the run that meets them is long. It is a one-off:
  the day is then `completed` and never offered again, where the behaviour
  this replaces failed the day on every run for ever and stored nothing.
  There is no flag to turn it off — narrow the sync window if you do not want
  that trade for a given range.
- **A partitioned day resumes.** Each part's records are stored at its own
  boundary, in one transaction with its checkpoint where it earned one, so an
  interrupted run does not repeat the parts that finished — see
  [`download_day_parts`](#download_day_parts). A part is
  skipped on a later run only if its stored count still matches what this
  run's plan reports for it; a part that has gained records is re-walked,
  since skipping it would lose them permanently and silently.
  `store_publication()` merges, so a re-walk is idempotent.
- **`FetchResult.record_count` counts only what *this* run walked**, and so
  does `on_progress`: on a resumed day both read lower than the day's real
  size, because the skipped parts were delivered by an earlier run.
  `download_days.record_count` does *not* — `sync()` credits the skipped parts
  from their checkpoints, so the stored row covers the whole day rather than
  the last run's share.
- **`download_days.record_count` is still what has been *stored*, not a
  running total.** A day fetched successfully years ago that has since grown —
  1 January accrues year-only citations — is re-offered under `recheck_days`
  and re-fetched in full, and its row is rewritten with what that run stored,
  with a `notes` line if that is fewer than before and the row carries a peak
  *(0.11.0, #346)*. A
  day that fails is rewritten with whatever that run managed; the
  publications already stored are untouched, it is the row that stops
  describing them. The most any fetch stored is kept apart, in `peak_count`,
  which is what the next fetch is
  [held to](#a-re-fetch-is-held-to-the-days-peak).

##### When a partitioned day still fails

Every rule below fails the day rather than completing it short, and a failed
day is re-offered on the next run, so a transient stays recoverable.

- **A single Entrez date over the cap.** This is the one case the ladder
  cannot reach: a range narrowed to one date cannot be halved again. Usually
  it is caught at planning time, before any part is fetched; it can also
  surface mid-walk, when a part's own count has crossed the cap since planning
  and its range is already a single date. Either way the error names that date
  and its count:

  ```
  # FetchResult.error — the message's shape; no such day has been observed yet,
  # so the count and the date below are placeholders, not a measurement.
  "<count> records share the Entrez date <YYYY-MM-DD>, above the 9999 a history
   session serves, and an Entrez date cannot be split further; refusing the day"
  ```

  It is worded to be distinguishable from the blanket refusal it replaces, so
  a log tells "still broken" apart from "broken differently".
  `FetchResult.record_count` is what this run walked before giving up, which
  is 0 when the ladder is refused at planning time and may be higher when a
  part re-partitions mid-walk and cannot be split.

  Such a day is `failed` on every run, so it is an `errors` line every run.
  Nothing measured has produced one yet — six ladder walks over five real
  over-cap days found no stuck Entrez date — so unlike the blanket refusal
  this replaced, it is not a population you should expect to see. If you do
  see one, it is worth reporting: it means the ladder needs a second rung.

- **The root range does not cover the day.** Before descending, the count of
  the day inside `1900/01/01–2100/12/31` is compared against the day's own
  count. Coming up **short** means records of this day are indexed outside the
  ladder, so they are in no part's promise and every part would reconcile
  perfectly while the day is silently incomplete; the day is refused, naming
  the shortfall. Coming up **long** is fine and proceeds — a record indexed
  between the two ESearches is stamped with today's Entrez date, which is
  inside the range.

- **Any part fails to reconcile**, by the ordinary rules in *Reconciling a
  walk against the source's own count*, or the day's total delivery comes up
  short of the day's own count. The second catches a whole part going missing
  even when every part passed on its own.

- **A part's own count comes back below half what planning measured.** Two of
  bmlib's own measurements disagree, and the weaker one does not get to
  decide: the part is reconciled against the planned count with the same floor
  as every other comparison here, rather than being walked at the lower number.
  Walking it was silent, and silent at scale — such a part delivers its reduced
  count in full, reconciles that count against *itself*, and is checkpointed as
  clean, so eight of twenty parts collapsing 10 → 1 completed a day holding 128
  of 200 records. A part reporting **0** always fails, since no planned part
  promises fewer than one record. The floor rather than equality, because two
  requests at two instants routinely differ by a record and a day recorded
  `failed` is re-fetched for the life of the installation. The retry is cheap:
  the parts already walked are checkpointed, and a range that genuinely emptied
  yields no part at all when the next run plans the day.

- **The day's own count comes back 0 while this day has stored checkpoints.**
  The same rule one level up. An earlier run can leave a day `failed` with most
  of its parts stored, and `sync()` deletes a day's part rows the moment it
  completes — so a soft zero would complete the day at `record_count=0` and
  destroy, in the same transaction, the checkpoints that would have made
  re-fetching it cheap. The day is refused instead, and the error names how
  many parts and records contradict the zero. If the day really has been
  withdrawn wholesale, delete its `download_day_parts` rows **and its
  `download_days` row** and it will complete — the failed row keeps its
  `peak_count`, and inside the refusal window the next fetch is
  [held to it](#a-re-fetch-is-held-to-the-days-peak) *(0.11.0,
  #346)*. A quiet day with no stored parts is unaffected.

- **A planning ESearch fails.** The ladder's counting probes are ordinary
  ESearch requests, so a 500, a dropped connection or an NCBI `<ERROR>`
  document can end one — at first planning or at the re-plan a part triggers
  when its own count has crossed the cap. Either way `fetch_pubmed` returns
  `FetchResult(status="failed")` naming the exception, exactly as the
  under-cap path does for the same transient, rather than letting it escape
  for `sync()` to catch.

Before all this, the walk asked for record 10,000 anyway and the day failed on
the 400 with `Client error '400 Bad Request'` — the right verdict, twenty
requests later, naming neither cause nor remedy. With one exception: a day of
*exactly* 10,000 records never asked past `retstart=9500`, so it walked to its
end, was clamped to 9,999 delivered, cleared the shortfall floor and was
recorded `completed` — losing one record durably. That day is partitioned too
now, so the silent clamp that cost it a record can no longer reach it. (That
is a claim about the clamp, not a guarantee the day arrives whole: a walk that
comes up short while still clearing the shortfall floor completes on a note
here as it does anywhere else.)

#### Titles and abstracts are Markdown

Titles and abstracts preserve PubMed's inline markup, mapped to Markdown: `<b>`/`<bold>` → `**x**`, `<i>`/`<italic>` → `*x*`, `<sup>` → `^x^`, `<sub>` → `~x~`. An unrecognised tag contributes its text undecorated, and so does `<u>`/`<underline>` — see below.

Each `AbstractText` becomes one section, separated from the next by a blank line. Its label comes from the `Label` attribute, falling back to `NlmCategory` (except the placeholders `UNASSIGNED` and `UNLABELLED`), and renders as a bold upper-case heading:

```markdown
**BACKGROUND:** Levels of CO~2~ rose over 10 m^2^ plots.

**METHODS:** We conducted a randomised trial.
```

Four things to know:

- **`~x~` and `^x^` are Pandoc extensions, not CommonMark.** A renderer without them shows the tildes and carets literally. The alternative was worse: flattening the markup away renders both `CO<sub>2</sub>` and `CO<sup>2</sup>` as an ambiguous `CO2`.
- **The source text is escaped, so these are real Markdown, not Markdown-ish text.** `\`, `` ` ``, `*`, `~` and `^` taken from the document are backslash-escaped; the markers the fetcher inserts are not. Without this, declaring the field Markdown would corrupt values that were fine before — `CYP2C19 (*1, *2, *3, *17 alleles)`, the standard star-allele notation, renders as `(<em>1, </em>2, …)`, and the `~` of "AUC ~ 0.80" pairs with the next one to subscript half a sentence. The set is measured rather than assumed: across 3,403 real titles and abstract sections it alters 0.35% of them and removes every construct a CommonMark parser found in the unescaped text, whereas also escaping `_` and `[`/`]` churned 4.3% and fixed nothing further. Intraword `_` is inert in CommonMark, so gene names like `TP53_R175H` are safe unescaped, and a bare `[...]` — common in PubMed's `[This corrects the article …]` — is not a link.
- **`<u>` is dropped rather than mapped.** Markdown has no underline: `__x__` is *strong* emphasis, so mapping `<u>` to it would render underlined text identically to `<b>` while asserting the source said "bold". That is the ambiguity `~`/`^` exist to avoid, and underline — unlike a subscript — is presentational, so losing it costs nothing a reader needs.
- **Values are not comparable with those stored before this release.** Titles changed because they were previously truncated at their first markup tag — `"Effects of H<sub>2</sub>O and <i>E. coli</i> on outcomes"` was stored as `"Effects of H"`. Abstracts changed because they gain the recovered `NlmCategory` labels, the blank-line section breaks, and the sub/superscript notation. Re-sync, or accept a mix.

### `fetch_biorxiv`

```python
def fetch_biorxiv(
    client: Any,
    target_date: date,
    *,
    on_record: Callable[[FetchedRecord], None],
    on_progress: Callable[[SyncProgress], None] | None = None,
    server: str = "biorxiv",
    api_key: str | None = None,
    endpoint: str = "pubs",
) -> FetchResult
```

Fetch preprint records from the bioRxiv/medRxiv API for a single date.

- Uses `https://api.biorxiv.org/pubs/{server}/{date}/{date}/{cursor}` *(changed, 0.11.0, #325: it was `/details`)*, or with `endpoint="details"` *(0.14.0, #341)* `https://api.biorxiv.org/details/{server}/{date}/{date}/{cursor}`. Any other `endpoint` raises `ValueError`.
- `server` is `"biorxiv"` (default) or `"medrxiv"`; the registry supplies it, and the endpoint, through the four registered sources.
- Pages through results in batches of 100 (`PAGE_SIZE`) on `/pubs` and **30** (`DETAILS_PAGE_SIZE`, measured 2026-11-13) on `/details`, 0.5 s between pages. A page shorter than its endpoint's size ends the walk.
- Each full-text source carries the record's own `version` (`"2"` for a second posting), or `None` for a `/pubs` record, which names none *(0.14.0, #341)*. A v2 posting stored over its v1 row keeps both versions' sources, since each version's URLs differ.
- Extracts: DOI, title, authors (semicolon-separated), abstract, the preprint's own date as `publication_date`, category, and the PDF URL. `extras` carries `category`, `published` (the journal version's DOI), `published_journal`, `published_date` and `server`.
- Requires **no** credentials. `api_key` is accepted but unused — reserved for future API authentication.

> **Changed *(0.11.0, #325)*: a day now means the day a preprint's journal version appeared, and unpublished preprints are not collected.** `/details`, which lists the preprints *posted* on a day, answered HTTP 200 with a zero-byte body on every URL shape tried (medRxiv's date interval on 2026-09-26, every form `BASE_URL`'s docstring lists on 2026-09-27), so every bioRxiv day failed and the fetcher moved. `/details` came back later on 2026-09-27 and serves JSON again (re-probed 2026-10-01, *(0.11.0, #386)*), and #341 reads both: `/pubs` here, `/details` through the `*-details` sources below. `/pubs` serves only preprints bioRxiv has paired with a publication, filed under the publication's date: about 500 bioRxiv and 120 medRxiv records a week, a small fraction of what the servers post (#325 puts bioRxiv alone at several hundred postings a day; that figure is not re-measured here). A record's `publication_date` is therefore usually months before the day it was fetched for; that day is `extras["published_date"]`. `/pubs` carries neither a version nor a JATS path, so the PDF URL names `v1` and no XML source is produced. It also fills each day in late, which is what [`settle_days`](#a-source-that-fills-its-days-late) handles. Preprints that are never published are collected by the `*-details` sources *(0.14.0, #341)*, which read `/details`: one record per posted version, filed under its posting date, with its `jatsxml` (an `xml` source) and `version`; `extras["published"]` is then the journal DOI, or `""` where `/details` sends `"NA"`. A `/details` record that names no version fails its day, since it would take v1's URLs. A record carrying no DOI under either spelling fails its day, since it has no identity to deduplicate on. The reader accepts both endpoints' field names (`preprint_title` or `title`, and so on), with the `/pubs` name winning.

### `fetch_openalex`

```python
def fetch_openalex(
    client: Any,
    target_date: date,
    *,
    on_record: Callable[[FetchedRecord], None],
    on_progress: Callable[[SyncProgress], None] | None = None,
    email: str,
    api_key: str | None = None,
) -> FetchResult
```

Fetch all OpenAlex works published on `target_date`.

- `email` is a **required keyword-only argument with no default** — sent as the `mailto` query parameter for the polite pool. Omitting it raises `TypeError`, which `sync()` records as a failed day.
- Cursor-based pagination at `per_page=200`, 0.1 s between pages.
- Reconstructs abstracts from OpenAlex's inverted-index format.
- Strips the `https://doi.org/` and `https://pubmed.ncbi.nlm.nih.gov/` prefixes from identifiers.
- Extracts: DOI, PMID, PMC ID *(0.12.0: OpenAlex serves `ids.pmcid` as `…/pmc/articles/7745181`, read as `PMC7745181`; it used to be dropped)*, title, authors, journal, abstract, publication date, keywords (primary topic), open-access status, license, and full-text source URLs with versions.
- Reads every field type-checked *(0.12.0)*: a value of the wrong type (an `ids` list, a string `author`, an `is_oa` that is not a JSON boolean) is absent, costing that field and not the record, as Rust's port reads it. It used to raise `AttributeError` and fail the whole page, and so the day. A work that is not a JSON object still fails its page. An empty `publication_date` is `None`, and an absent or mistyped `is_oa` is `False` (`bool("no")` was `True`).

Core fields are guaranteed present (possibly `None`/empty); source-specific
data goes in `extras`.

### `fetch_europepmc` *(0.14.0)*

> **New (PR #790).** Opt-in: name `"europepmc"` in `sources` and give it a `query` in `source_configs`.

```python
def fetch_europepmc(
    client: Any,
    target_date: date,
    *,
    on_record: Callable[[FetchedRecord], None],
    on_progress: Callable[[SyncProgress], None] | None = None,
    query: str,
    email: str | None = None,
) -> FetchResult
```

Fetch the Europe PMC records matching `query` that belong to `target_date`: those Europe PMC **first indexed** that day, and those whose **full text arrived** that day.

- The search sent is `(<query>) AND (FIRST_IDATE:[<day> TO <day>] OR FT_CDATE:[<day> TO <day>])`. *(unreleased, #792; 0.14.0 sent the `FIRST_IDATE` clause alone)*
  - `FIRST_IDATE` is the day the record entered Europe PMC (`firstIndexDate`), not the day it was published. Walked by first-publication day, about a fifth of each day's records arrive more than 15 days later (2026-06-10: 1,530 of 6,243, live probe 2026-11-16), with a tail past 180 days; a record published earlier but indexed later still has an index day.
  - `FT_CDATE` is the day the record's full text arrived (`fullTextReceivedDate`). A search can start matching a record then, long after its index day has settled: `OPEN_ACCESS:Y` does (99.6% of open-access records carry a full-text date). Measured on 2026-12-06 over four index weeks: of the records that are open access now, 32% to 95% got their text more than four days after the index day, and 6% to 19% more than ninety days after. A daily walk by index day alone never fetched those.
  - For 2026-11-20 and `OPEN_ACCESS:Y AND TITLE:"sepsis"` the walk returns 67 records: 18 first indexed that day, and 49 whose text arrived that day (first indexed between April 2025 and the day before).
  - A record already stored is fetched again on its full-text day and merged. That is when it gains its `fullTextXML` source.
- `resultType=core`, `pageSize=1000`, `cursorMark` paging from `*`, one request a second (`email`, when given, is sent with each). Each hit goes through `normalize_europepmc()`: a record Europe PMC holds the text of (`inEPMC` `"Y"`, with a PMC ID or a `PPR` accession) carries an `xml` source for its `fullTextXML`, whatever `isOpenAccess` says.
- **The first page's `hitCount` is the promise, and any walk that ends short of it fails the day.** An empty page while records remain is the shared [stall rule](#reconciling-a-walk-against-the-sources-own-count); a cursor that stops (no, `null`, empty or repeated `nextCursorMark`) while short fails with europepmc's own message. The shared 50% shortfall floor is **not** applied: the count is computed from the same search the walk pages through. That is an argument, not a measurement that `hitCount` is exact.
- **An empty day is checked.** A `hitCount` of 0 completes the day only after a second request (`resultType=lite`, `pageSize=1`) asks the query without the date clause and finds something. Zero there means the query is broken — a misspelt field matches nothing, with HTTP 200 — so the day fails.
- **Also fail the day:** a `hitCount` that is not a count (missing, `null`, a boolean, a float, a string, negative); a `hitCount` of 0 with records on the first page; a `nextCursorMark` that is present but not a string; a hit that is not an object; a hit of which neither `firstIndexDate` nor `fullTextReceivedDate` is the day walked (Europe PMC drops the date clause of a query with an unbalanced bracket and still answers HTTP 200); an error body or a page with no result list; an HTTP or transport error; a blank `query` (ASCII whitespace only), which sends nothing; and an `on_record` that raises.
- `settle_days` is **3** (`EUROPEPMC_SETTLE_DAYS`), **fixed before measurement**. What is measured so far is thin. Index days are loaded in batches (none for 2026-11-16 on that day, 2,101 three weeks later), and two index days counted at one day and at a week old had not grown three weeks on but had lost a few (6,093 to 6,089, 446 to 439). Full-text days are loaded in bursts (none for 2026-12-02, 15,582 for the day after). `scripts/sample_europepmc_days.py` counts both again on each run (#833). Ages here count from the day's end, as `settle_days` does. Up to 2026-12-15 no index day grew after it was four days old, but two full-text days did: the count dated 2025-12-03 rose by 1,379 between ages 368 and 376, which no settle period covers (#858, below), and 2026-11-24 by 13 between ages 14 and 20.
- **`sync()` records the days under the query** (`ledger_param="query"`): change the query and every day in the window is fetched again under the new one, and two apps sharing a database with different queries each get their own days. The query is compared byte for byte, so even a changed space re-fetches (harmless: the records merge). Days a 0.14.0 `sync()` recorded under the plain name `europepmc` are no longer read; the first run after upgrading fetches its window again, and those rows can be deleted. *(unreleased, #793)*

Known limits:

- A record that starts matching your query for a reason other than its full text arriving, after both of its days have settled, is fetched late: a publication type or a MeSH term added by later indexing, or a correction. `sync()` fetches a settled day again each time it is [half as old again](#a-source-whose-settled-days-still-grow), so the record can take up to half the day's age to arrive; for one sooner pass `recheck_days` over the window. *(unreleased, #858; before, such a record was never fetched without `recheck_days`.)* Measured on 2026-12-09 (#858): a `PUB_TYPE:"randomized controlled trial"` search by index day grew on 21 of 40 days after they were four days old, by 1 to 7 records (up to about a sixth of a day), at ages up to 97 days; on 2026-12-15 one day had still grown between ages 182 and 188. Open access granted later is such a reason too: the search `OPEN_ACCESS:Y` by index day grew on 4 days aged 6 to 18 (+7) while the same days unfiltered did not, and by 2026-12-15 on 30 of 35 settled days (+1,415).
- **So is a full text dated on a day long settled** (#858): the count of full texts dated 2025-12-03 rose by 1,379 a year on. With the search `OPEN_ACCESS:Y` as the query, the fetcher's own search gained 15 records on 6 of 40 days after they were four days old, as counted on 2026-12-09. **Counted again on 2026-12-15 it had gained 2,611 more**, on 29 of the 34 days already settled at an earlier count: 1,321 on that full-text day, most of the rest open access granted later. Open access also arrives in bulk while a day settles: the index day 2026-12-06 held 20 open-access records two days after its end and 2,459 after eight, its unfiltered count steady at 4,102. A completed `europepmc` day therefore holds every record that matched at its last fetch, not every one that matches now.
- A record 0.14.0 missed is fetched once a window covering its index day or its full-text day is walked again. 0.14.0's days are no longer read (#793, above), so one `sync()` over the whole range after upgrading does it. A day recorded by an unreleased build after #793 and before #792 was walked by index day alone and is not fetched again; delete those `download_days` rows.

**Example:**

```python
sync(
    conn,
    sources=["europepmc"],
    source_configs={"europepmc": {"query": 'TITLE:"sepsis"', "email": "you@example.org"}},
)
```

---

## Looking up one paper *(0.12.0)*

StudyAnalyzer's item 5 (spec `docs/superpowers/specs/2026-10-30-record-lookup-design.md`). `lookup_record()` takes any of a PMID, a DOI, a PMC ID and a Europe PMC preprint accession and returns the paper's `FetchedRecord`, built to be handed straight to [`FullTextService.fetch_fulltext`](fulltext.md):

```python
import httpx
from bmlib.fulltext import FullTextService
from bmlib.publications import SourceOutcome, lookup_record

with httpx.Client(timeout=15.0) as client:
    found = lookup_record(client, doi="10.1056/NEJMoa2034577", email="you@example.org")

if found.record is None:
    retry = [r for r in (found.pubmed, found.openalex, found.europepmc)
             if r.outcome is SourceOutcome.REQUEST_FAILED]
    # retry → a source could not be reached; otherwise no source holds the paper
else:
    record = found.record
    text = FullTextService(email="you@example.org").fetch_fulltext(
        fulltext_sources=record.fulltext_sources,
        pmc_id=record.pmc_id, doi=record.doi, pmid=record.pmid,
    )
```

```python
def lookup_record(
    client: Any, *,
    pmid: str | None = None, doi: str | None = None,
    pmc_id: str | None = None, ppr_id: str | None = None,
    email: str,
    ncbi_api_key: str | None = None, openalex_api_key: str | None = None,
) -> RecordLookup
```

**Three sources, each asked for a reason** (the maintainer's decisions):

| Source | Asked when | What it gives |
|--------|------------|---------------|
| Europe PMC | a `ppr_id` is given — neither other source knows a `PPR` accession | its record (`source="europepmc"`, the accession in `extras["ppr_id"]`), the DOI the other two are asked by, and an `xml` source for the preprint's `fullTextXML` where Europe PMC holds the text — the only way `FullTextService` reaches it, its PMC tiers refusing a `PPR` |
| OpenAlex | always, by the first of PMID, PMC ID, DOI (`GET https://api.openalex.org/works/{pmid:…\|pmcid:…\|doi:…}`, `mailto` = *email*) | its work; where PubMed has the paper, only the identifiers PubMed's record lacks and its open-access locations, appended to `fulltext_sources` — every identifier the record misses is a tier of the full-text chain that never runs |
| PubMed | a PMID is known, the caller's or OpenAlex's (one `efetch`, `api_key` = *ncbi_api_key*) | the record, `source="pubmed"`, when it holds the paper — the `<PubmedArticle>` whose own PMID is the one sent (#474's rule) |

The record is PubMed's if found, else Europe PMC's, else OpenAlex's. Each empty identifier is then filled from the caller, then from the other sources, and every other source's full-text entry whose URL is not already there is appended; `is_open_access` is true if any source says so. **The lookup's identity is the first given of PMID, PMC ID, PPR, DOI**; the caller's other identifiers fill only empty fields, and one disagreeing with the record's is logged at WARNING and the record's kept.

**Identifiers are checked before any request**, raising `ValueError` naming the argument: a PMID is ASCII digits, not all zeros, sent without leading zeros (`transparency`'s caller rule, #470); a PMC ID is `PMC` + ASCII digits, the prefix optional and case-folded; a PPR is `PPR` + ASCII digits, case-folded; a DOI is prefix-stripped and lower-cased, its shape not checked (#475), but one holding a lone surrogate, which no URL can carry, is refused. A blank one is none, none at all is the same `ValueError`, and a value that is not text is a `TypeError`.

**A preprint OpenAlex merged with its journal version** (measured 2026-10-30: bioRxiv's `10.1101/2020.03.22.002386` carries the Nature paper's PMID and PMC ID) returns **the preprint's own record**: where the lookup's identity is a DOI or a PPR and the PubMed record reached through OpenAlex's PMID carries a different DOI, that PMID and OpenAlex's PMC ID are the published version's. The record is then Europe PMC's for a PPR, else OpenAlex's without its PMID and PMC ID and with only its `submittedVersion` locations, and the journal version's identifiers are returned as `RecordLookup.published_version`, never in the record. A PubMed record carrying no DOI is taken as the same paper — so a merged preprint whose journal record carries no DOI still returns the journal's record, the rule having nothing to compare.

**Unconfirmed, OpenAlex's PMID and PMC ID stay out of a DOI or PPR lookup's record.** Only PubMed's record, its DOI compared, can say whether they are this paper's or a merged journal version's, so where PubMed did not answer `found` — an outage, an empty set, another record, a Bookshelf chapter — the record carries neither, and an outage cannot decide which version it names. The DOI stays, so `FullTextService` still searches Europe PMC and Unpaywall by it, and the `pubmed` outcome says whether a retry may add the rest. OpenAlex's locations are kept, so a merged preprint looked up during a PubMed outage may list the journal version's links; whether to withhold them too is open (#581). A lookup by PMID or PMC ID is unaffected: OpenAlex was asked by that identifier, and its work carries it.

**`RecordLookup`** carries `record` (`None` when no source has the paper), `published_version` (a `PublishedVersion(pmid, doi, pmc_id)` or `None`) and one `SourceReport(outcome, message)` per source — `pubmed`, `openalex`, `europepmc` — with `to_dict()` / `from_dict()` (which refuses a dictionary `to_dict()` did not write). **One source failing still returns the others' record.** Nothing is retried.

| `SourceOutcome` | Means |
|-----------------|-------|
| `found` | the source answered with the paper |
| `not_found` | the source's own "not held": OpenAlex's 404, PubMed's empty `<PubmedArticleSet>`, Europe PMC's empty result list |
| `request_failed` | no answer — no connection, a timeout, any other non-200. **Worth a retry**; never read as "no such paper" |
| `unreadable` | a 200 whose body bmlib cannot read: not UTF-8 (a body is read as UTF-8 whatever charset it declares, in both languages), not JSON or XML, carrying an escaped lone surrogate, not an object, a root other than `<PubmedArticleSet>`, an envelope of the wrong shape |
| `other_record` | served, but not the paper asked about: efetch with no `<PubmedArticle>` carrying the PMID sent, or an OpenAlex work not carrying the identifier it was looked up by (whose PMID is then not followed) |
| `book_record` | the PMID is a Bookshelf chapter (`<PubmedBookArticle>`), which the PubMed parser reads nothing from; another source's record is used |
| `not_asked` | nothing to ask by: PubMed with no PMID, OpenAlex with no PMID, PMC ID or DOI, Europe PMC with no PPR |

A source that could not be used (`request_failed`, `unreadable`, `other_record`) is logged at WARNING on `bmlib.publications.lookup`; the other outcomes at DEBUG. A client raising a `TypeError`, `AttributeError`, `NameError`, `KeyError` or `IndexError` propagates — that can only mean bmlib, or the client, is wrong. Rust's `bmlib::publications::lookup::lookup_record(&dyn HttpClient, &LookupRequest)` gives the same results: `tests/fixtures/record_lookup.json`, written by `scripts/make_record_lookup_fixture.py`, holds both languages to every case's requests and outcomes.

---

## Retractions

A biomedical literature tool must not present a retracted paper as evidence.
`bmlib.publications.retractions` answers "is this paper retracted?" against
the Retraction Watch database, which Crossref distributes as a CC0 CSV at
`https://api.labs.crossref.org/data/retractionwatch?<mailto>`.

> **Not a registered source fetcher.** Every fetcher in this module produces
> `FetchedRecord`s for a single date, feeding `sync()`'s date-keyed loop. A
> Retraction Watch export is one bulk file with no date to iterate, and its
> rows are annotations about papers that are usually **not** in your
> `publications` table at all. `retractions.py` is deliberately a separate,
> standalone module — call its functions directly rather than through `sync()`.

> **Get the file yourself; give it minutes.** `parse_retraction_watch_csv()`
> takes a path or an already-open file — it does not download anything.
> Crossref's endpoint is CC0 but slow: the file is 65 MB (71,306 real rows,
> followed by 190 entirely empty ones), and it has been observed to take
> several minutes and to occasionally return a `504 Gateway Time-out`. Fetch
> it with a client that has a generous timeout, save it to disk, then hand
> the path to `parse_retraction_watch_csv()`.

### Two identifier pairs, named as such

A Retraction Watch row describes **two** papers — the paper that was
retracted, and the notice announcing it — and the export carries a column
pair for each. `RetractionNotice` keeps them apart by name:

| Attribute | Means |
|---|---|
| `doi`, `pmid` | The **retracted paper** (the export's `OriginalPaperDOI` / `OriginalPaperPubMedID`). This is what you look a paper up by. |
| `notice_doi`, `notice_pmid` | The **retraction notice itself** (`RetractionDOI` / `RetractionPubMedID`). Sometimes equal to the paper's own identifiers, sometimes not. |

### `RetractionNature`

```python
class RetractionNature(StrEnum):
    RETRACTION = "retraction"
    CORRECTION = "correction"
    EXPRESSION_OF_CONCERN = "expression_of_concern"
    REINSTATEMENT = "reinstatement"
    OTHER = "other"

    @classmethod
    def from_raw(cls, value: str | None) -> RetractionNature: ...
```

`from_raw()` maps the export's `RetractionNature` cell (e.g. `"Expression of
concern"`, lower-case `c` in the live file) case-insensitively onto the enum.
An unrecognised or empty value maps to `OTHER` rather than raising —
Retraction Watch's vocabulary can grow, and the current export exercises only
the first four values (Retraction 66,062 / Expression of concern 3,585 /
Correction 1,499 / Reinstatement 160, measured against the 2026-08-03 export;
no row falls outside them). The original string survives regardless, in
`RetractionNotice.raw_nature`.

**An unrecognised value is logged at `WARNING`, once per distinct value.**
`is_retracted()` treats `OTHER` as evidence of neither retraction nor
reinstatement, so if Retraction Watch ever reworded `"Retraction"`, an import
would succeed, store all 66,062 of them as `OTHER`, and answer "not
retracted" for every paper in the file. That is the worst failure this
feature can have, and the warning is what makes it visible. It is emitted per
distinct value rather than per row, so vocabulary drift costs a handful of
log lines rather than 66,000.

Note the asymmetry with the *read* path: `RetractionNotice.from_dict()` and
`lookup_retractions()` use the strict `RetractionNature(...)` constructor and
**raise** on a value they do not know. That is deliberate. A value in the CSV
comes from a vocabulary bmlib does not own, so an unknown one must cost a row
rather than the import; a value in the `nature` column was written by bmlib
itself, so an unknown one means the database was written by a newer version —
and mapping it to `OTHER` there would turn a loud, accurate error into a
silent "not retracted".

### `RetractionNotice`

```python
@dataclass
class RetractionNotice:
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
```

| Field | Type | Description |
|-------|------|-------------|
| `record_id` | `str` | Retraction Watch's own primary key (the export's `Record ID`). *(required)* |
| `nature` | `RetractionNature` | The typed kind of notice. *(required)* |
| `doi` / `pmid` | `str \| None` | The retracted paper's identifiers. |
| `notice_doi` / `notice_pmid` | `str \| None` | The notice's own identifiers. |
| `title` / `journal` | `str \| None` | The retracted paper's title and journal. |
| `retraction_date` / `original_paper_date` | `str \| None` | ISO `yyyy-mm-dd` strings, matching `Publication.publication_date`. |
| `reasons` | `list[str]` | Individual reasons from the `Reason` cell. |
| `raw_nature` | `str \| None` | The export's own wording for `nature`, unmodified. |

Serialisable via `to_dict()` / `from_dict()`, same convention as every other
model in this module.

### `parse_retraction_watch_csv`

```python
def parse_retraction_watch_csv(
    source: str | Path | IO[bytes],
    *,
    on_skip: Callable[[int, str], None] | None = None,
) -> Iterator[RetractionNotice]
```

Stream `RetractionNotice` records from a Retraction Watch CSV. The file is
read lazily — 71,306 rows is not worth materialising as dicts — and `source`
may be a path or an already-open **seekable binary** stream.

A text stream (`open(path)` without the `"b"`) or a non-seekable one raises
`ValueError` **at the call**, not at the first iteration:
`parse_retraction_watch_csv()` is deliberately not itself a generator, since
a consumer such as `store_retraction_notices()` iterates it inside an open
transaction, and a deferred raise would surface from inside that transaction rather than at the call that got the
argument wrong. Opening a *path* stays lazy, so that a caller who never
iterates does not leak a file handle.

**Encoding.** The encoding is not guessed from a leading sample. Choosing one
that way can decode a leading chunk cleanly and still hit a single bad byte
tens of megabytes later, which a streaming `TextIOWrapper` cannot retry once
rows have already been handed to the caller. Instead, `parse_retraction_watch_csv()`
scans the **whole file** once through an incremental decoder — in fixed-size
chunks, so memory use does not scale with file size — trying `utf-8-sig`,
then `cp1252`, and falling back to `latin-1` if neither decodes it
end-to-end. `latin-1` accepts every byte, so this fallback is guaranteed to
succeed: the whole-file scan means an encoding is committed to only once it
is known to decode every row, so the mid-stream `UnicodeDecodeError` failure
mode cannot occur. The scan costs one extra read pass (well under a second
for a 65 MB file).

Plain `utf-8` is deliberately **not** in that chain. `utf-8-sig` decodes a
BOM'd file by stripping the BOM and a non-BOM'd file identically to plain
`utf-8`, so as a yes/no decodability test the two are equivalent and trying
`utf-8` after it could only ever lose. The ordering matters because on a
BOM'd file plain `utf-8` does not fail — it *succeeds* and glues the BOM onto
the first field name, silently hiding `Record ID`.

**Any fallback off `utf-8-sig` is logged at `WARNING`.** Because `cp1252` and
`latin-1` decode bytes that are not valid UTF-8 rather than rejecting them, a
single corrupt byte in an otherwise-UTF-8 export causes the whole file to be
re-read under an encoding that mis-renders every non-ASCII character in
66,000 titles, journals and reasons — an import that looks completely
successful. The warning is the only thing that distinguishes it from one.

**Malformed CSV.** An unclosed quote makes the `csv` module read to EOF
hunting for its close and trip the field-size limit, tens of thousands of
rows in. This raises `ValueError` naming the last line read whole, rather
than a bare `csv.Error` whose "field larger than field limit" reads as a
bmlib bug rather than a corrupt download. *(0.12.0)* A row with **fewer
fields than the header** raises `ValueError` too, naming its line: it is what
a download cut part-way through a row leaves, and read through, its cut DOI
and missing nature replaced a good notice with one no lookup finds. 0 of the
69,318 rows of the 2026-03 copy and 0 of the 73,329 of 2026-10-21 are short.

**Skipped rows.** `on_skip`, if given, is called as `on_skip(line_number, reason)`
for every row that cannot be used: no `Record ID` (the export's 190 trailing
empty rows), or no usable identifier for the retracted paper. Skips are also
logged at `DEBUG`. Measured against the live 2026-08-03 export, 5,189 of
71,306 real rows (7.28%) carry no usable identifier and are skipped; 66,117
are usable. Two sentinel values are recognised and treated as absent rather
than as real identifiers, because neither is falsy and a plain truthiness
check would collapse tens of thousands of unrelated rows onto one key:
`OriginalPaperPubMedID` of `"0"` (46.04% of rows) and `OriginalPaperDOI` of
`Unavailable` / `unavailable` in either casing (4.80% of rows). **Any run of
zeros counts as the `"0"`** *(0.12.0)*: the export of 2026-10-21 writes
an absent PubMed ID as `"00000000"` (33,800 of 73,329 paper PMIDs), which was
stored as a PMID before this release. A padded real PMID (`"00069063"`, the
export's one) is kept.

**Example:**

```python
skipped = []
notices = list(
    parse_retraction_watch_csv(
        "retraction_watch.csv",
        on_skip=lambda line, reason: skipped.append((line, reason)),
    )
)
print(f"{len(notices)} usable notices, {len(skipped)} rows skipped")
```

### `store_retraction_notices`

```python
def store_retraction_notices(conn: Any, notices: Iterable[RetractionNotice]) -> int
```

Insert or refresh retraction notices, keyed by `record_id`. **Writing the
same notices again is idempotent**: `record_id` is Retraction Watch's own
primary key and carries a `UNIQUE` constraint, so writing the same file a
second time updates existing rows (`ON CONFLICT (record_id) DO UPDATE`)
rather than duplicating them — every column except `record_id` and
`created_at` is overwritten from the new file, since the CSV is the source of
truth. Identifiers are normalised with the same functions
`store_publication()` uses, so a DOI stored here matches any case or prefix
variant looked up later. *(0.12.0)* A PMID — the paper's and the
notice's own alike (#504, #523) — is stored as ASCII digits without leading
zeros (bmlib#470's rule), so `"00069063"` is stored as `"69063"` and a padded
PMID on either side matches. Re-store existing rows to canonicalise them. A
PMID that is not ASCII digits is stored whitespace-stripped and logged at
`WARNING` with a count: no lookup can find it.

Runs inside one `transaction(conn)`: called standalone it commits once;
called inside a caller's open `transaction(conn)` block it joins that block
via a savepoint, as every other write in this module does.

**Returns:** the number of notices processed (two sharing a `record_id`
count as two).

For a monthly re-import use `import_retraction_watch_export()` below, which
also removes what the new export dropped; this function never deletes, and
stays for a caller writing notices in batches.

### `import_retraction_watch_export`

*(0.12.0)*

```python
def import_retraction_watch_export(
    conn: Any,
    source: str | Path | IO[bytes],
    *,
    on_skip: Callable[[int, str], None] | None = None,
    allow_large_removal: bool = False,
) -> RetractionImport
```

Replace the stored notices with one whole export: parse it, store it with
`store_retraction_notices()`, and **delete every stored notice whose Record ID
is not among the export's usable rows** (bmlib#510, the maintainer's choice).
That is what the apps' `RetractionIndex` does, being rebuilt from each export,
so a paper gets the same verdict on the desktop and in an app. Between the
2026-03 copy and the export of 2026-10-21, 6 of 69,318 records left the
export: 4 re-keyed under a new Record ID (same paper, same nature) and 2
retractions dropped outright, which a store that never deletes kept flagging.
Replayed through this function the import removes 7: those 6, and record
2558, still in the export with its DOI and PMID blanked to sentinels, so its
row is skipped.

The function **owns the table**: a notice another caller stored with
`store_retraction_notices()` that the export does not carry is removed like
any other.

Everything is one transaction, and each refusal below raises `ValueError` and
writes nothing:

- **No usable row**, which would answer "no notices" for every paper.
- **A connection `transaction()` cannot make atomic** — `TransactionModeError`,
  a `ValueError` subclass (see
  [`require_transaction_control()`](database.md#require_transaction_control)).
- **A row shorter than the header**, which is what a download cut part-way
  through a row leaves (see [Malformed CSV](#parse_retraction_watch_csv)).
- **No notice carries a findable paper DOI, none a PMID, or no findable one a
  `RetractionNature` this version recognises** (bmlib#509): a renamed column,
  which would answer "no notices" for every lookup by the missing identifier,
  or "not retracted" for every paper, while reading as consulted. A notice no
  lookup can find answers nothing, so it does not count towards the third. The
  Rust index build refuses the same three (the third since bmlib#522).
- **The removal exceeds 1% of the stored notices a lookup can find**, unless
  `allow_large_removal=True`. The export is sorted by Record ID, newest first,
  so a download truncated on a row boundary loses the *oldest* records — the
  ones a replace would then delete. 1% is about 107 times the measured
  seven-month churn (6 of the 64,133 notices the March copy stores); it was
  fixed before a monthly series was measured. Pass the override for the one
  run after a refusal has been checked, not as a standing setting: a job that
  keeps it set has no guard against a truncated download.

A stored notice nothing could find — no DOI, and no PMID of ASCII digits — is
removed without counting toward that share. An older bmlib stored the export's
`"00000000"` as a PMID, and the first import over such a table removes those
notices (2,913 for the export of 2026-10-21) rather than refusing a complete
export as truncated.

Two imports are serialised by a lock taken before the table is read (SQLite's
write lock, a transaction-scoped advisory lock on PostgreSQL), so neither
replaces the table from a stale read of it.

`on_skip` is passed to the parser. **Returns** a `RetractionImport`:

| Field | Type | Description |
|-------|------|-------------|
| `stored` | `int` | Notices processed, counted as `store_retraction_notices()` counts them. |
| `removed` | `tuple[str, ...]` | Record IDs deleted because they are not among the export's usable rows, sorted as text. Those a lookup could find are logged at `WARNING`, naming the first 10; the rest at `INFO` with their count. |

### `lookup_retractions`

```python
def lookup_retractions(
    conn: Any,
    *,
    doi: str | None = None,
    pmid: str | None = None,
) -> list[RetractionNotice]
```

Return every stored notice about one paper, newest first (undated notices
last). A paper can have more than one notice — 2,354 papers do, in the live
export — so this returns a list; pass it to `is_retracted()` for the
boolean. Both `doi` and `pmid` are normalised before lookup, matching any
case or prefix variant, and supplying both matches a notice on **either**.

Raises `ValueError` if neither is given, **or if neither reduces to anything
usable**: blank, whitespace, a bare `https://doi.org/` prefix, or one of the
export's own "no identifier here" sentinels (`pmid="0"` or any run of zeros, `doi="Unavailable"`
— the values 46.04% and 4.80% of the file's own cells carry). A lookup with
no usable identifier is a programming error, not an empty result: returning
`[]` would let a caller whose PMID column stores `"0"` for "absent" read a
paper it knows nothing about as not retracted, which is the worst failure
this feature can have.

*(0.12.0, #504)* **A PMID is read by bmlib#470's rule**: it is looked up
as ASCII digits without leading zeros, so `pmid="000069063"` finds a notice
stored as `"69063"`. A `pmid` that is given, is not blank or a sentinel, and
is still not ASCII digits (`"PMC123"`, `"12a"`) raises `ValueError` **whatever
the DOI** — a DOI-only lookup misses a notice the export holds under the PMID
alone and would still read as consulted. A sentinel `pmid` beside a usable
`doi` is simply ignored, and the DOI decides.

### `is_retracted`

```python
def is_retracted(notices: Sequence[RetractionNotice]) -> bool
```

Decide whether a paper is currently retracted, from all its notices. Pure —
it takes notices, not a connection — so the rule is testable without a
database and re-derivable without re-importing 71,306 rows if it ever
changes.

**The rule:** scan the notices newest first; **only a Retraction or a
Reinstatement decides** — a Retraction makes the answer `True`, a
Reinstatement makes it `False`, and anything else (a Correction, an
Expression of Concern) is not evidence either way and is skipped over. No
decisive notice at all means not retracted.

This is deliberately *not* "the latest notice wins": a Correction issued
years after a Retraction does not undo it. In the live export, 52 papers are
retracted while carrying a later Correction or Expression of Concern as their
newest notice — a flat latest-wins reading would call every one of them
clean.

### Complete example

```python
from bmlib.db import connect_sqlite
from bmlib.publications import (
    ensure_schema,
    is_retracted,
    lookup_retractions,
    import_retraction_watch_export,
)

conn = connect_sqlite("literature.db")
ensure_schema(conn)

skipped = []
result = import_retraction_watch_export(
    conn, "retraction_watch.csv", on_skip=lambda n, why: skipped.append((n, why))
)
print(
    f"stored {result.stored} notices, removed {len(result.removed)},"
    f" skipped {len(skipped)} rows"
)

if is_retracted(lookup_retractions(conn, doi="10.1016/j.anbehav.2009.11.027")):
    print("retracted — do not cite as evidence")
```

---

## Retraction status *(0.12.0)*

`is_retracted()` answers from Retraction Watch alone, and Retraction Watch
alone misses retractions. Measured 2026-10-18 (issue #504): 77 of 197
sampled publisher-deposited retraction targets in Crossref are absent from
the 73,283-row export of that day, and 5,886 of that export's 67,845
retractions (8.7%) carry no DOI. So
`bmlib.publications.retraction_status` takes evidence from three sources and
returns one of four statuses:

| Status | Means | What to do |
|---|---|---|
| `retracted` | A retraction, withdrawal or removal stands, not undone by a later reinstatement | Leave the paper out of anything unattended, and say so |
| `concern` | An expression of concern or a partial retraction stands | Keep it, with a warning |
| `clear` | The export was consulted **and** Crossref served this DOI, and no retraction or concern stands (a reinstated paper is clear) | Use it |
| `unchecked` | No retraction or concern stands, but a lookup did not answer | Use it, marked as not checked. **Never treat it as clear** |

```python
from bmlib.publications.retractions import lookup_retractions
from bmlib.publications.retraction_status import (
    crossref_key, crossref_retraction_requests, evidence_from_notices,
    parse_crossref_retraction_response, retraction_status,
)

requests = crossref_retraction_requests(dois, mailto="you@example.org")
crossref = {}
for batch in requests.batches:
    response = client.get(batch.url)           # your transport and pacing
    crossref |= parse_crossref_retraction_response(
        response.status_code, response.content, batch.dois)

try:
    export = evidence_from_notices(lookup_retractions(conn, doi=doi, pmid=pmid))
except ValueError:                             # no usable identifier, or a PMID that is not one
    export = None                              # the export was not consulted
verdict = retraction_status(
    doi=doi, export=export,
    crossref=crossref.get(crossref_key(doi)),  # keys are normalised DOIs
    publication_types=record_publication_types)
```

`export=None` means **not consulted** and `export=[]` means **consulted,
nothing found**; the rule depends on the difference. **Pass the PMID as well as
the DOI** whenever you hold it: 8.7% of the export's retractions carry no
DOI, and a DOI-only lookup that misses one still counts as consulted. `verdict.unanswered`
lists the lookups that did not answer, beside any status — a concern found
while Crossref was down may yet be a retraction. `verdict.deciding` is the
evidence to show: the newest retraction, the newest concern, or otherwise
the newest reinstatement (for a label-only retraction it is the PubMed
label, which has no notice DOI).

**Crossref.** Requests are batched 50 DOIs at a time and cut before a URL
passes 4,000 characters (200 DOIs, 6,002 characters, were served on
2026-10-18). A DOI containing a comma cannot sit in the filter list and is
returned in `unsendable`. Each requested DOI comes back `served` (carrying
the record's normalised DOI: `retraction_status` reads a result served for
another DOI as Crossref not having answered, so a result filed under the
wrong paper leaves it `unchecked`, never `clear` — #508),
`not_known` (absent from a good answer: Crossref does not know it — a
DataCite DOI, say) or `unreachable`. **A failed batch makes every DOI in it
unreachable**: a non-200 (429 and 5xx included; your pacing decides the
retry), a body that is not UTF-8 JSON as `serde_json` reads it (an
out-of-range number, a lone surrogate escape or nesting past 127 levels is
not, so Python and Rust agree), one without a list of `items`, an item
without a `DOI`, or two items for one DOI. A DOI Crossref does not know leaves the paper
`unchecked`, not `clear` — the maintainer's choice; the export still decides
alone when it holds a notice.

**The PubMed label.** Pass the record's publication types; `Retracted
Publication` (or its MeSH UI `D016441`) settles retraction on its own, even
with every other source unreachable, unless a reinstatement *dated* later
undoes it.

**The rules**, each pinned by `tests/fixtures/retraction_status.json` (the
contract the Rust port asserts against too, and bmlibrarian_lite's apps are
to):

- Newest first over retractions, withdrawals, removals, reinstatements and
  the label, the first decides. Corrections, errata, corrigenda, addenda,
  clarifications, new versions and new editions are evidence of nothing.
  Undated entries (`None`, or `""`) are the oldest. Any other date that is
  not ISO `yyyy`, `yyyy-mm` or a real `yyyy-mm-dd` is refused with
  `ValueError` when the `RetractionEvidence` is built — by `from_dict`, by
  `evidence_from_notices` for a stored notice — *(0.12.0)*, since a
  `05/15/2020` would compare as older than every ISO date. Dates compare as ISO
  text, so a less precise date sorts before a more precise one in the same
  period: a retraction dated `2021` is older than a reinstatement dated
  `2021-01-05`. On equal dates a reinstatement wins over a retraction (it can
  only follow it), and the label wins over an undated reinstatement.
- A concern stands until a *dated* reinstatement on or after its date; an
  undated reinstatement lifts no concern.
- **A notice never flags itself.** A `publisher` relation saying the paper is
  retracted by X is ignored when the paper's own retraction `update-to`
  names X and X is not the paper itself: publishers deposit these relations
  both ways round. Retraction Watch's relations are never ignored, because
  the retracted paper lists its notices in its own `update-to` too
  (Surgisphere's Lancet paper does). Elsevier's self-referencing
  retraction — `updated-by` a retraction whose DOI is the paper's own —
  stays a retraction.
- The deciding entry does not depend on input order: on a tie the export's
  copy is shown, then Crossref's Retraction Watch copy, then the
  publisher's; past that the greater notice DOI, then the greater record ID.
- An unknown Crossref `type` is kept as `other` (the raw string in
  `raw_kind`) and logged at WARNING once per value per batch, and **the
  lookup that returned it has not answered**: the paper is never `clear` on
  it. Crossref's own data misspells decisive types — its `update-type` facet
  (2026-10-18) lists `retration`, `retracion` and `expression-of-concern`
  among 34 values — so an unread kind is not evidence of nothing. An export
  notice of a nature bmlib does not know is read the same way. An unknown
  relation `source` makes that DOI `unreachable` rather than being guessed,
  since the source decides whether the guard applies.

### API reference

All names below live in `bmlib.publications.retraction_status`; none is
re-exported from `bmlib.publications`. Every function is pure — no
connection, no network.

```python
def retraction_status(
    *,
    doi: str | None,
    export: Sequence[RetractionEvidence] | None,
    crossref: CrossrefResult | None,
    publication_types: Iterable[str] = (),
) -> RetractionVerdict

def evidence_from_notices(notices: Iterable[RetractionNotice]) -> list[RetractionEvidence]
def crossref_key(doi: str | None) -> str | None
def crossref_retraction_requests(
    dois: Iterable[str], mailto: str | None = None
) -> CrossrefRequests
def parse_crossref_retraction_response(
    status: int, body: bytes | str, requested_dois: Iterable[str]
) -> dict[str, CrossrefResult]
```

| Name | What it does |
|------|--------------|
| `retraction_status()` | The rule above. `doi=None` means Crossref cannot have answered, so the paper is never `clear`; `crossref=None` means Crossref was not asked. `publication_types` must be a sequence of strings — one joined string raises `TypeError`. |
| `evidence_from_notices()` | Maps stored `RetractionNotice`s onto `RetractionEvidence` (`source=RETRACTION_WATCH_EXPORT`, the notice DOI normalised, `raw_kind` = the export's wording). Raises `ValueError` for a `retraction_date` that is not ISO (#507). |
| `crossref_key()` | The key `parse_crossref_retraction_response()` files a DOI's result under: the DOI with its doi.org prefix and whitespace stripped, lower-cased. |
| `crossref_retraction_requests()` | Normalises and de-duplicates `dois`, then packs them in order into batches of at most `CROSSREF_BATCH_MAX_DOIS` (50) whose URL stays within `CROSSREF_URL_MAX_CHARS` (4,000; a single longer DOI gets a batch of its own). Each URL asks `CROSSREF_WORKS_URL` for `select=DOI,update-to,updated-by`, with `mailto` appended if given. |
| `parse_crossref_retraction_response()` | One batch's answer, keyed by `crossref_key()`, one `CrossrefResult` per requested DOI. Pass the HTTP status, the raw body and the batch's `dois`. |

**Types.** All are frozen dataclasses or `StrEnum`s; the dataclasses carry
`to_dict()` (the fixture's shape), and `RetractionEvidence` a `from_dict()`
that raises on an unknown source or kind.

| Type | Fields / members |
|------|------------------|
| `RetractionStatus` | `RETRACTED`, `CONCERN`, `CLEAR`, `UNCHECKED` |
| `RetractionVerdict` | `status`, `deciding: RetractionEvidence \| None`, `unanswered: tuple[RetractionLookup, ...]`. A verdict that contradicts itself (a `clear` with `unanswered`, a `retracted` resting on a concern) raises `ValueError` on construction. |
| `RetractionLookup` | `RETRACTION_WATCH_EXPORT`, `CROSSREF` — the lookups that must answer before a paper is `clear`. The PubMed label is not one. |
| `RetractionEvidence` | `source: RetractionSource`, `kind: RetractionKind`, `date`, `notice_doi`, `record_id`, `raw_kind` (all `str \| None`). `date` must be `None`, `""` (undated) or ISO `yyyy`, `yyyy-mm` or a real `yyyy-mm-dd`, of a real `str` type, else `ValueError` *(#507)*. |
| `RetractionSource` | `RETRACTION_WATCH_EXPORT`, `CROSSREF_RETRACTION_WATCH`, `CROSSREF_PUBLISHER`, `PUBMED_LABEL` |
| `RetractionKind` | Crossref's twelve `type` values (`RETRACTION`, `WITHDRAWAL`, `REMOVAL`, `PARTIAL_RETRACTION`, `EXPRESSION_OF_CONCERN`, `CORRECTION`, `ERRATUM`, `CORRIGENDUM`, `ADDENDUM`, `CLARIFICATION`, `NEW_VERSION`, `NEW_EDITION`), plus `REINSTATEMENT` and `OTHER` |
| `CrossrefResult` | `outcome: CrossrefOutcome`, `evidence`, `retraction_targets`, `reason`, `doi`. `doi`, `evidence` and `retraction_targets` only when `SERVED` (`doi` always then), `reason` exactly when `UNREACHABLE` (its wording is not part of the contract); anything else raises `ValueError`. |
| `CrossrefOutcome` | `SERVED`, `NOT_KNOWN`, `UNREACHABLE` |
| `CrossrefBatch` | `url`, `dois: tuple[str, ...]` (normalised) |
| `CrossrefRequests` | `batches: tuple[CrossrefBatch, ...]`, `unsendable: tuple[str, ...]` |

Module constants: `RETRACTION_FAMILY` (retraction, withdrawal, removal),
`CONCERN_KINDS` (expression of concern, partial retraction),
`NON_DECIDING_KINDS`, `PUBMED_RETRACTED_LABELS`
(`{"retracted publication", "d016441"}`, compared case-folded),
`CROSSREF_WORKS_URL`, `CROSSREF_BATCH_MAX_DOIS`, `CROSSREF_URL_MAX_CHARS`.

The phone apps reach the same functions through `bmlib-ffi`, and keep the
export as a Rust-built `RetractionIndex` file rather than in SQLite — see
`rust/bmlib-ffi/README.md`.

## Database Schema

The publications module creates four tables. Types are given for both backends where they differ; the constraints are identical.

### `publications`

| Column | Type (SQLite) | Type (PostgreSQL) | Constraints |
|--------|---------------|-------------------|-------------|
| `id` | `INTEGER` | `SERIAL` | `PRIMARY KEY` (`AUTOINCREMENT` on SQLite) |
| `doi` | `TEXT` | `TEXT` | `UNIQUE` (partial index, `WHERE doi IS NOT NULL`) |
| `pmid` | `TEXT` | `TEXT` | `UNIQUE` (partial index, `WHERE pmid IS NOT NULL`) |
| `pmcid` | `TEXT` | `TEXT` | *(new in 0.6.0 — added to existing databases by `ensure_schema()`)* |
| `title` | `TEXT` | `TEXT` | `NOT NULL` |
| `abstract` | `TEXT` | `TEXT` | |
| `authors` | `TEXT` | `TEXT` | JSON array, default `'[]'` |
| `journal` | `TEXT` | `TEXT` | |
| `publication_date` | `TEXT` | `TEXT` | Indexed |
| `publication_types` | `TEXT` | `TEXT` | JSON array, default `'[]'` |
| `keywords` | `TEXT` | `TEXT` | JSON array, default `'[]'` |
| `is_open_access` | `INTEGER` | `BOOLEAN` | Default `0` / `FALSE`. A one-way latch: once any source reports open access, a later record cannot unset it. |
| `license` | `TEXT` | `TEXT` | |
| `sources` | `TEXT` | `TEXT` | JSON array, `NOT NULL`, default `'[]'` |
| `first_seen_source` | `TEXT` | `TEXT` | `NOT NULL` |
| `created_at` | `TEXT` | `TEXT` | `NOT NULL` |
| `updated_at` | `TEXT` | `TEXT` | `NOT NULL` |

Indexes: `idx_publications_doi` (unique, partial), `idx_publications_pmid` (unique, partial), `idx_publications_publication_date`.

### `fulltext_sources`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `publication_id` | `INTEGER` | `NOT NULL REFERENCES publications(id)` |
| `source` | `TEXT` | `NOT NULL` |
| `url` | `TEXT` | `NOT NULL` |
| `format` | `TEXT` | `NOT NULL` |
| `version` | `TEXT` | |
| `retrieved_at` | `TEXT` | |
| `created_at` | `TEXT` | `NOT NULL` |
| | | `UNIQUE(publication_id, url)` |

### `download_days`

| Column | Type | Constraints |
|--------|------|-------------|
| `id` | `INTEGER` | `PRIMARY KEY AUTOINCREMENT` |
| `source` | `TEXT` | `NOT NULL` |
| `date` | `TEXT` | `NOT NULL` |
| `status` | `TEXT` | `NOT NULL` |
| `record_count` | `INTEGER` | Default `0` |
| `downloaded_at` | `TEXT` | `NOT NULL` |
| `last_verified_at` | `TEXT` | |
| `peak_count` | `INTEGER` | Nullable *(0.11.0, #346)*; added to an existing database by `ensure_schema()` |
| | | `UNIQUE(source, date)` |

`source` is the source's name, except for a source with a `ledger_param` (`europepmc`), whose rows here and in [`download_day_parts`](#download_day_parts) are named `<name>?<param>=sha256:<hex>`, the SHA-256 of the configured value's exact UTF-8 bytes *(unreleased, #793)*. An `errors` line still says `europepmc/<date>`; the one that asks for a row to be deleted names the row.

Rows are upserted by `sync()` inside the day's transaction, with `ON CONFLICT (source, date) DO UPDATE`. `record_count` records how many records were **stored** (added + merged), which can be lower than the number fetched if individual records failed. For a day fetched in parts across several runs it also includes the records earlier runs stored for the parts this run skipped — see [`download_day_parts`](#download_day_parts). `peak_count` *(0.11.0, #346)* is the most records any fetch of the day has stored — the baseline a re-fetch is [held to](#a-re-fetch-is-held-to-the-days-peak) — and is `NULL` on a row an earlier bmlib wrote.

### `download_day_parts`

> **New *(0.11.0, #105)*.** Created by `ensure_schema()` through `CREATE TABLE IF NOT EXISTS` on both backends, so an existing database gains it on the next call with no migration script.

| Column | Type (SQLite) | Type (PostgreSQL) | Constraints |
|--------|---------------|-------------------|-------------|
| `id` | `INTEGER` | `SERIAL` | `PRIMARY KEY` (`AUTOINCREMENT` on SQLite) |
| `source` | `TEXT` | `TEXT` | `NOT NULL` |
| `date` | `TEXT` | `TEXT` | `NOT NULL` |
| `part_scheme` | `TEXT` | `TEXT` | `NOT NULL` — which scheme wrote `part_key`; `fetch_pubmed` writes `"edat-range"` |
| `part_key` | `TEXT` | `TEXT` | `NOT NULL` — opaque to storage; `fetch_pubmed` writes `"edat:<lo>:<hi>"` |
| `promised` | `INTEGER` | `INTEGER` | `NOT NULL` — what the source said this part held |
| `record_count` | `INTEGER` | `INTEGER` | `NOT NULL` — what the walk parsed and stored, not what the server delivered |
| `completed_at` | `TEXT` | `TEXT` | `NOT NULL` |
| | | | `UNIQUE(source, date, part_key)` |

A row is written only after its part's walk reconciled cleanly, in the **same transaction as that part's records** — so a checkpoint can never attest to records a rollback discarded. A part that reconciled short, or that held a record which failed to store, is deliberately left un-checkpointed: the day is `failed` and re-offered, and a checkpoint beside the gap would make that retry skip the one part holding the missing records. Un-checkpointed is not un-stored, though: **every** part that finished walking has its records committed at its own boundary, checkpoint or no checkpoint, because that flush is also what keeps a 242,000-record day out of memory and a bound that only holds while the source behaves is not a bound.

**What an operator sees here is an unfinished day.** `sync()` deletes a day's rows in the same transaction that records the day `completed`, so a completed day leaves nothing behind and the rows that are here name the days a re-run will resume. A `(source, date)` whose rows never go away is worth looking at: it is a day that keeps failing partway, and it is being re-offered on every run. Keeping the rows past completion would both grow the table without bound and make a `recheck_days` re-fetch skip the parts it was explicitly asked to redo.

Only a source whose [`SourceDescriptor.resumable`](#sourcedescriptor-and-sourceparam) is `True` ever writes rows here — of the built-ins, `pubmed`. The delete on completion is *not* conditioned on that flag, so a source whose descriptor stops declaring `resumable` does not strand its rows.

### `retraction_notices`

| Column | Type (SQLite) | Type (PostgreSQL) | Constraints |
|--------|---------------|-------------------|-------------|
| `id` | `INTEGER` | `SERIAL` | `PRIMARY KEY` (`AUTOINCREMENT` on SQLite) |
| `record_id` | `TEXT` | `TEXT` | `NOT NULL UNIQUE` — Retraction Watch's own key, not partial like `publications.doi`/`.pmid` |
| `doi` | `TEXT` | `TEXT` | The retracted paper's DOI. Indexed, not unique — a paper can carry more than one notice. |
| `pmid` | `TEXT` | `TEXT` | The retracted paper's PMID. Indexed, not unique. |
| `notice_doi` | `TEXT` | `TEXT` | The notice's own DOI. |
| `notice_pmid` | `TEXT` | `TEXT` | The notice's own PMID, stored without leading zeros as `pmid` is (bmlib#523). |
| `nature` | `TEXT` | `TEXT` | `NOT NULL` — the `RetractionNature` value. |
| `raw_nature` | `TEXT` | `TEXT` | The export's original wording. |
| `title` | `TEXT` | `TEXT` | |
| `journal` | `TEXT` | `TEXT` | |
| `retraction_date` | `TEXT` | `TEXT` | |
| `original_paper_date` | `TEXT` | `TEXT` | |
| `reasons` | `TEXT` | `TEXT` | JSON array, `NOT NULL`, default `'[]'` |
| `created_at` | `TEXT` | `TEXT` | `NOT NULL` |
| `updated_at` | `TEXT` | `TEXT` | `NOT NULL` |

Indexes: `idx_retraction_notices_doi`, `idx_retraction_notices_pmid` (both plain,
non-unique). Rows are removed by `import_retraction_watch_export()` and upserted by `store_retraction_notices()` with
`ON CONFLICT (record_id) DO UPDATE`, the same full-`UNIQUE`-constraint
mechanism `download_days` uses — unlike `publications.doi`/`.pmid`, which are
nullable partial indexes and therefore looked up and merged by hand instead.
