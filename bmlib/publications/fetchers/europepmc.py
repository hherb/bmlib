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

"""Europe PMC search records as :class:`FetchedRecord`, and the ``europepmc`` sync source.

:func:`normalize_europepmc` reads one ``resultType=core`` hit. Every field is
read type-checked, so a value of the wrong type costs that field and not the
record (the OpenAlex normaliser's rule; Rust's port reads alike). Two callers
use it: :func:`bmlib.publications.lookup.lookup_record`, which asks Europe PMC
for a preprint accession (``PPR`` + digits) neither PubMed nor OpenAlex knows,
and :func:`fetch_europepmc`, the opt-in sync source that walks a caller's
search one day at a time: the records first indexed that day, and those whose
full text arrived that day.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from datetime import date
from typing import Any

from bmlib.fulltext.models import FullTextSourceEntry
from bmlib.publications.fetchers._reconcile import reconcile_delivery
from bmlib.publications.fetchers.pubmed import _escape_markdown
from bmlib.publications.models import FetchedRecord, FetchResult, SyncProgress

logger = logging.getLogger(__name__)

#: Restated, as ``transparency`` and ``fulltext`` each keep their own literal.
EUROPEPMC_REST_BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"

# The day-by-day sync source (`fetch_europepmc`).
_SOURCE = "europepmc"
_SEARCH_URL = f"{EUROPEPMC_REST_BASE}/search"
# The API's largest page.
_PAGE_SIZE = 1000
# Europe PMC publishes no hard limit; one request a second is polite.
_RATE_LIMIT_SECONDS = 1.0
#: Fixed before measurement: a day is re-fetched for three days past its end. What is
#: measured so far (#792) is thin. Index days are loaded in batches (none for 2026-11-16 on
#: that day, 2,101 three weeks later), and two days counted at one day and at a week old
#: had not grown three weeks on but had lost a few (6,093 to 6,089, 446 to 439). Full-text
#: days are loaded in bursts (none for 2026-12-02, 15,582 for the day after).
#: ``scripts/sample_europepmc_days.py`` counts both again on each run (#833). **No settle
#: period makes a completed day whole** (#858). Counted up to 2026-12-15, ages from the day's
#: end: no index day grew after age 4, but two full-text days did (2025-12-03 by 1,379 between
#: ages 368 and 376); open-access index days grew while the same days unfiltered did not
#: (records that became open access later), by 1,415 records on 30 of 35 settled days; and a
#: search on later indexing (a publication type) still grew between ages 182 and 188.
#: ``EUROPEPMC_RECHECK_AGE_PERCENT`` is what fetches such records. Open access also arrives in
#: bulk: 2026-12-06, 4,102 records in all, held 20 such at age 2, not yet settled, and 2,459 at
#: age 8.
EUROPEPMC_SETTLE_DAYS = 3
#: A settled day is fetched again each time it is half as old again as at its last fetch (#858):
#: with a run a day, at ages of about 3, 5, 8, 12, 18, 27, ... 315, 473 days. A choice, not a
#: measurement: 25 would find a late record sooner for about twice the fetches.
EUROPEPMC_RECHECK_AGE_PERCENT = 50
_FIRST_CURSOR = "*"

# `fullTextXML` addresses a PMC or PPR accession, never a PMID (#188).
_PPR_ID = re.compile(r"PPR[0-9]+")
_PMC_ID = re.compile(r"PMC[0-9]+")

_PMID = re.compile(r"[0-9]+")

# The abstract is JATS-like markup that is not XML — the measured record
# carries a raw `&` — so tags are stripped by rule rather than parsed.
_BLOCK_TAG = re.compile(r"</?(?:title|p)\b[^>]*>")
_ANY_TAG = re.compile(r"<[^>]*>")
_ENTITY = re.compile(r"&(lt|gt|amp|quot|apos|#[0-9]+|#x[0-9A-Fa-f]+);")
_NAMED = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}
# ASCII whitespace only: Python's `\s` and `str.strip` also take U+001C-U+001F,
# which Rust's do not (#557's divergence), and the two must agree.
_ASCII_SPACE = " \t\n\r\f\v"
_SPACE = re.compile(f"[{_ASCII_SPACE}]+")


def _object(value: Any, key: str) -> dict[str, Any]:
    """``value[key]`` when both are JSON objects, else ``{}``."""
    if not isinstance(value, dict):
        return {}
    found = value.get(key)
    return found if isinstance(found, dict) else {}


def _string(value: Any, key: str) -> str | None:
    """``value[key]`` when it is a non-empty string, else ``None``."""
    if not isinstance(value, dict):
        return None
    found = value.get(key)
    return found if isinstance(found, str) and found else None


def _pmid(raw: Any) -> str | None:
    """``raw["pmid"]`` as a PMID: ASCII digits less leading zeros, else ``None``.

    It enters a lookup's record whenever PubMed supplied none, so it is held to
    the rule a caller's PMID is (#470).
    """
    found = _string(raw, "pmid")
    return (found.lstrip("0") or None) if found and _PMID.fullmatch(found) else None


def _list(value: Any, key: str) -> list[Any]:
    """``value[key]`` when it is a JSON array, else ``[]``."""
    if not isinstance(value, dict):
        return []
    found = value.get(key)
    return found if isinstance(found, list) else []


def _entity(match: re.Match[str]) -> str:
    """One XML entity or character reference, decoded; an unusable one kept."""
    name = match.group(1)
    if name in _NAMED:
        return _NAMED[name]
    code = int(name[2:], 16) if name.startswith("#x") else int(name[1:])
    # A surrogate or a value past U+10FFFF names no character (Rust's
    # `char::from_u32` refuses both), so it is kept as written.
    if code > 0x10FFFF or 0xD800 <= code <= 0xDFFF:
        return match.group(0)
    return chr(code)


def _abstract(text: str | None) -> str | None:
    """Europe PMC's ``abstractText`` as Markdown paragraphs, or ``None``.

    Each ``<title>`` and ``<p>`` is a paragraph; every other tag is removed,
    the five XML entities and numeric references decoded (any other entity is
    kept as written), whitespace collapsed, and the prose escaped as the PubMed
    parser escapes it.
    """
    if text is None:
        return None
    blocks = []
    for block in _BLOCK_TAG.split(text):
        plain = _SPACE.sub(" ", _ENTITY.sub(_entity, _ANY_TAG.sub("", block))).strip(_ASCII_SPACE)
        if plain:
            blocks.append(_escape_markdown(plain))
    return "\n\n".join(blocks) or None


def _author(author: Any) -> str | None:
    """``"Last, First"`` as the PubMed parser writes it, else the full name."""
    last = _string(author, "lastName")
    first = _string(author, "firstName")
    if last and first:
        return f"{last}, {first}"
    return _string(author, "fullName") or last


def _record_id(raw: Any) -> str | None:
    """Europe PMC's own key for a hit, ``"{source}:{id}"`` (``"PPR:PPR123"``).

    Unique across Europe PMC's sources, and the one key an AGR, CBA or patent
    record, or a preprint with no DOI, carries (#794).
    """
    source = _string(raw, "source")
    record_id = _string(raw, "id")
    return f"{source}:{record_id}" if source and record_id else None


def normalize_europepmc(raw: dict[str, Any]) -> FetchedRecord:
    """Convert one Europe PMC ``resultType=core`` search hit to a record.

    ``source="europepmc"``. The hit's ``source`` and ``id`` are its
    ``source_record_id``, a ``PPR`` accession is kept in
    ``extras["ppr_id"]``, and a record Europe PMC holds the text of
    (``inEPMC`` ``"Y"``) gains an ``xml`` source for its ``fullTextXML``,
    addressed by its PMC ID, else its ``PPR`` accession — the only way
    :class:`~bmlib.fulltext.service.FullTextService` reaches a preprint's text,
    since its PMC tiers refuse a ``PPR``.
    """
    record_id = _string(raw, "id")
    ppr_id = record_id if record_id and _PPR_ID.fullmatch(record_id) else None
    pmcid = _string(raw, "pmcid")
    pmc_id = pmcid if pmcid and _PMC_ID.fullmatch(pmcid) else None
    is_open_access = _string(raw, "isOpenAccess") == "Y"

    fulltext_sources: list[FullTextSourceEntry] = []
    address = pmc_id or ppr_id
    if address and _string(raw, "inEPMC") == "Y":
        fulltext_sources.append(
            FullTextSourceEntry(
                url=f"{EUROPEPMC_REST_BASE}/{address}/fullTextXML",
                format="xml",
                source="europepmc",
                open_access=is_open_access,
            )
        )

    authors = [
        name for name in (_author(a) for a in _list(_object(raw, "authorList"), "author")) if name
    ]
    journal = _string(_object(_object(raw, "journalInfo"), "journal"), "title") or _string(
        _object(raw, "bookOrReportDetails"), "publisher"
    )
    publication_types = [
        t for t in _list(_object(raw, "pubTypeList"), "pubType") if isinstance(t, str) and t
    ]
    abstract_raw = raw.get("abstractText") if isinstance(raw, dict) else None

    return FetchedRecord(
        title=_string(raw, "title") or "",
        source="europepmc",
        doi=_string(raw, "doi"),
        pmid=_pmid(raw),
        pmc_id=pmc_id,
        abstract=_abstract(abstract_raw if isinstance(abstract_raw, str) else None),
        authors=authors,
        journal=journal,
        publication_date=_string(raw, "firstPublicationDate"),
        publication_types=publication_types,
        is_open_access=is_open_access,
        license=_string(raw, "license"),
        fulltext_sources=fulltext_sources,
        extras={"ppr_id": ppr_id} if ppr_id else {},
        source_record_id=_record_id(raw),
    )


# ---------------------------------------------------------------------------
# Day-by-day sync source
# ---------------------------------------------------------------------------


def _failed(date_str: str, records_processed: int, message: str) -> FetchResult:
    """A failed :class:`FetchResult` that keeps what the walk delivered.

    The records already handed to ``on_record`` are stored, and the day is
    fetched again regardless.
    """
    return FetchResult(
        source=_SOURCE,
        date=date_str,
        record_count=records_processed,
        status="failed",
        error=message,
    )


def _get_page(
    client: Any, params: dict[str, Any], date_str: str, records_processed: int
) -> tuple[dict[str, Any], list[Any]] | FetchResult:
    """One search page and its result list, or the failed day when either is unusable."""
    try:
        response = client.get(_SEARCH_URL, params=params)
        response.raise_for_status()
        # Decoded inside the guard: a malformed body is this call failing
        # (the OpenAlex fetcher's #91).
        data = response.json()
    except Exception as exc:
        logger.error("Europe PMC fetch failed for %s: %s: %s", date_str, type(exc).__name__, exc)
        return _failed(date_str, records_processed, f"{type(exc).__name__}: {exc}")
    # An error answer still arrives as an object, so the envelope is checked,
    # never defaulted (OpenAlex's #88).
    if not isinstance(data, dict):
        return _failed(
            date_str,
            records_processed,
            f"Europe PMC returned a {type(data).__name__} payload, not an object, for {date_str}",
        )
    result_list = data.get("resultList")
    results = result_list.get("result") if isinstance(result_list, dict) else None
    if not isinstance(results, list):
        return _failed(
            date_str,
            records_processed,
            f"Europe PMC returned a page carrying no result list for {date_str}",
        )
    return data, results


def _hit_count(data: dict[str, Any]) -> int | None:
    """The page's ``hitCount`` if it is a count: an int, not a ``bool`` (#313), not negative."""
    count = data.get("hitCount")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        return None
    return count


def fetch_europepmc(
    client: Any,
    target_date: date,
    *,
    on_record: Callable[[FetchedRecord], None],
    on_progress: Callable[[SyncProgress], None] | None = None,
    query: str,
    email: str | None = None,
) -> FetchResult:
    """Fetch the Europe PMC records matching *query* that belong to *target_date*.

    A record belongs to the day Europe PMC first indexed it and to the day its
    full text arrived, so the day is added to the caller's search as
    ``(<query>) AND (FIRST_IDATE:[<day> TO <day>] OR FT_CDATE:[<day> TO <day>])``.

    The first-index day is the day a record entered Europe PMC, which a record
    that is published earlier but indexed later still has (a walk by first
    publication date missed about a fifth of each day that way). The full-text
    day (``fullTextReceivedDate``) is there because a search can start matching
    a record when its text arrives, long after its index day has settled, as
    ``OPEN_ACCESS:Y`` does. Of the records of four index weeks that are open
    access now, between 32% and 95% got their text more than four days after
    the index day, and 6% to 19% more than ninety days after (#792, measured
    2026-12-06). Such a record is fetched on its full-text day; one already
    stored is fetched again and merged, gaining its full-text source.

    A record that starts matching for another reason after both days have
    settled (open access granted or a publication type added later, a text
    dated on a long-settled day) is fetched when ``sync()`` next takes the day
    up again, which it does each time the day is half as old again
    (:data:`EUROPEPMC_RECHECK_AGE_PERCENT`, #858).

    The walk follows ``cursorMark`` until a page is empty or the cursor stops
    moving. The first page's ``hitCount`` is the promise, and Europe PMC
    computes it from the same search, so **any** walk that ends short of it
    fails the day, which is fetched again.

    A search Europe PMC cannot apply is answered with HTTP 200, so it is
    caught here: a record of another day (neither date is the day) means the
    date clause was dropped (an unbalanced bracket does that), and an empty day
    is checked against the query without the date clause, where no hit at all
    means a broken query (a misspelt field matches nothing), not a quiet day.

    ``sync()`` records the days under the query (``SourceDescriptor.ledger_param``,
    #793), so a day completed under one query is fetched again under another.

    Parameters
    ----------
    client:
        An httpx-compatible client with a ``.get()`` method.
    target_date:
        The day to query: a first-index day and a full-text day.
    on_record:
        Called once per normalised :class:`FetchedRecord`.
    on_progress:
        Optional callback receiving :class:`SyncProgress` updates.
    query:
        The Europe PMC search, without a date clause.
    email:
        Optional contact address, sent as Europe PMC asks polite clients to.

    Returns
    -------
    FetchResult
        Summary of the fetch operation.
    """
    date_str = target_date.isoformat()
    if not query.strip(_ASCII_SPACE):
        return _failed(date_str, 0, "Europe PMC needs a search: the query parameter is empty")

    cursor = _FIRST_CURSOR
    records_processed = 0
    records_total = 0
    is_first_page = True
    stalled = False

    while True:
        params: dict[str, Any] = {
            "query": f"({query}) AND (FIRST_IDATE:[{date_str} TO {date_str}]"
            f" OR FT_CDATE:[{date_str} TO {date_str}])",
            "resultType": "core",
            "format": "json",
            "pageSize": _PAGE_SIZE,
            "cursorMark": cursor,
        }
        if email:
            params["email"] = email
        page = _get_page(client, params, date_str, records_processed)
        if isinstance(page, FetchResult):
            return page
        data, results = page

        if is_first_page:
            count = _hit_count(data)
            if count is None:
                return _failed(
                    date_str,
                    records_processed,
                    f"Europe PMC returned a page with no hitCount that is a count for {date_str}",
                )
            if count == 0 and results:
                return _failed(
                    date_str,
                    records_processed,
                    f"Europe PMC promised no records for {date_str} but its first page"
                    f" carried {len(results)}",
                )
            records_total = count
            is_first_page = False

        for raw in results:
            # `normalize_europepmc` reads a non-object as an empty record; a
            # walk refuses it, as Rust's `normalize` returns `None`.
            if not isinstance(raw, dict):
                return _failed(
                    date_str,
                    records_processed,
                    f"Europe PMC returned a page bmlib could not normalise for {date_str}:"
                    f" TypeError: a result that is a {type(raw).__name__}, not an object",
                )
            if date_str not in (raw.get("firstIndexDate"), raw.get("fullTextReceivedDate")):
                return _failed(
                    date_str,
                    records_processed,
                    f"Europe PMC returned a record neither first indexed on {date_str} nor"
                    " given its full text then, so the search did not keep to the day (an"
                    " unbalanced bracket in the query drops its date clause)",
                )
            record = normalize_europepmc(raw)
            try:
                on_record(record)
            except Exception as exc:
                return _failed(
                    date_str,
                    records_processed,
                    f"Handing on a Europe PMC record for {date_str} failed:"
                    f" {type(exc).__name__}: {exc}",
                )
            records_processed += 1

        if not results:
            # An empty page also bounds the loop; it is a stall while the
            # promise is unmet.
            stalled = records_processed < records_total
            break

        if on_progress is not None:
            on_progress(
                SyncProgress(
                    source=_SOURCE,
                    date=date_str,
                    records_processed=records_processed,
                    records_total=records_total,
                    status="in_progress",
                )
            )

        next_cursor = data.get("nextCursorMark")
        if next_cursor is not None and not isinstance(next_cursor, str):
            return _failed(
                date_str,
                records_processed,
                f"Europe PMC returned a nextCursorMark that is not a string for {date_str}",
            )
        # Europe PMC sends no cursor with the last page; a repeated or empty
        # one ends the walk too, and what it left unmet is judged below.
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
        time.sleep(_RATE_LIMIT_SECONDS)

    if records_total == 0:
        return _check_empty_day(client, date_str, query, email)

    if not stalled and records_processed < records_total:
        # The count is the search's own, so no shortfall is benign here, unlike
        # the shared floor `reconcile_delivery` applies.
        message = (
            f"{_SOURCE} delivered {records_processed} of {records_total} records for"
            f" {date_str} and then sent no new cursor, so the walk stopped short"
        )
        logger.error("%s", message)
        return _failed(date_str, records_processed, message)

    # Every member of a page is normalised (none are skipped), so what arrived
    # is `records_processed`.
    verdict = reconcile_delivery(
        _SOURCE,
        date_str,
        delivered=records_processed,
        promised=records_total,
        stalled=stalled,
    )
    if verdict.failure is not None:
        return _failed(date_str, records_processed, verdict.failure)
    return FetchResult(
        source=_SOURCE,
        date=date_str,
        record_count=records_processed,
        status="completed",
        note=verdict.note,
    )


def _check_empty_day(client: Any, date_str: str, query: str, email: str | None) -> FetchResult:
    """Complete an empty day only if the query, without its date clause, finds anything."""
    params: dict[str, Any] = {
        "query": f"({query})",
        "resultType": "lite",
        "format": "json",
        "pageSize": 1,
    }
    if email:
        params["email"] = email
    time.sleep(_RATE_LIMIT_SECONDS)
    page = _get_page(client, params, date_str, 0)
    if isinstance(page, FetchResult):
        return page
    count = _hit_count(page[0])
    if count is None:
        return _failed(
            date_str,
            0,
            f"Europe PMC returned a page with no hitCount that is a count for {date_str}",
        )
    if count == 0:
        return _failed(
            date_str,
            0,
            f"Europe PMC finds nothing for the query on any day, so {date_str} is not taken as"
            " empty: the query is broken (a misspelt field matches nothing, with no error)",
        )
    return FetchResult(source=_SOURCE, date=date_str, record_count=0, status="completed")
