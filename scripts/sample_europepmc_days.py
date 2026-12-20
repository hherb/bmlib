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

"""Re-count Europe PMC's days, to see how a day's count changes with its age.

The ``europepmc`` sync source walks a search one day at a time, the records
first indexed that day and those whose full text arrived that day, and stores
a day as done once it was fetched ``EUROPEPMC_SETTLE_DAYS`` after it ended.
That claim is false wherever a day gains records later (issue #792), so each
of :data:`DEFAULT_SEARCHES` is counted again and again:

* **the first-index day** (``FIRST_IDATE`` alone): does Europe PMC file more
  records under it after the day is over?
* **the full-text day** (``FT_CDATE``, the record's ``fullTextReceivedDate``):
  the same question for the other half of the walk;
* **open-access records by first-index day**: the defect #792 measured. A
  record gains ``OPEN_ACCESS:Y`` when its full text arrives, so an old index
  day's count goes on growing, and a walk by index day alone never saw those;
* **the fetcher's own day** for the search ``OPEN_ACCESS:Y``, the search the
  source was built for: is the day as walked whole once it has settled?

A single count cannot tell a day that grew from one that was always that
size, so this script keeps a corpus. Each run asks for the count of every day
the corpus already holds, and of each of the last ``--recent`` days, under
each search, and appends that as one snapshot. The summary then reads one
day's counts side by side, by the day's age when each was taken.

A settled day is fetched again as it ages (``EUROPEPMC_RECHECK_AGE_PERCENT``,
#858), so late growth is a delay and not a loss; the counts say how long one.

Run it on several days, before changing either constant or the day clause of
``fetch_europepmc``:

    uv run python scripts/sample_europepmc_days.py
    uv run python scripts/sample_europepmc_days.py --summary   # no requests

A count that could not be taken is never stored as a number; the snapshot
lists it under ``unmeasured`` with the reason, and the next run counts that
day again. Each search is its own population: when more than
``UNMEASURED_SHARE_ERROR_THRESHOLD`` of one search's counts could not be taken,
or one search counts the same on every day (a misspelt field matches nothing,
and an unbalanced bracket drops the date clause, both with HTTP 200), the
snapshot is written to ``*.<YYYYMMDDTHHMMSSZ>.unreportable.json`` instead of
the corpus and the exit code is 1.

What it does not measure: which records a day gained or lost (a day that lost
one record and gained another counts the same), and a search other than the
ones it is given.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from _sampling import (
    UNMEASURED_SHARE_ERROR_THRESHOLD,
    _make_pacer,
    days_to_count,
    get_with_retries,
    hold_refused,
    load_corpus,
    write_json,
)

# The request is the fetcher's own: its address, and its reading of `hitCount`.
from bmlib.publications.fetchers.europepmc import _SEARCH_URL, _hit_count

_REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = _REPO / "tests" / "data" / "europepmc_day_counts.json"
#: Each search with ``{day}`` where the day goes. The last is what
#: ``fetch_europepmc`` sends for the query ``OPEN_ACCESS:Y`` (a test holds it
#: to the fetcher).
DEFAULT_SEARCHES = (
    "FIRST_IDATE:[{day} TO {day}]",
    "FT_CDATE:[{day} TO {day}]",
    "(OPEN_ACCESS:Y) AND FIRST_IDATE:[{day} TO {day}]",
    "(OPEN_ACCESS:Y) AND (FIRST_IDATE:[{day} TO {day}] OR FT_CDATE:[{day} TO {day}])",
)
DEFAULT_RECENT_DAYS = 35
#: ``EUROPEPMC_SETTLE_DAYS`` as the fetcher has it (a test holds the two equal):
#: a day is settled this many days after it is over, at 12:00 UTC the next day.
SETTLE_DAYS = 3
# The fetcher's own pace.
REQUEST_INTERVAL_SECONDS = 1.0
HOW_TO_REDERIVE = (
    "uv run python scripts/sample_europepmc_days.py — each run appends one snapshot:"
    " the hitCount (resultType=idlist, pageSize=1) of each search under `counts`, with"
    " the day in place of {day}, for every day the corpus holds, each of the last"
    " --recent days (35 unless given) and each --day, under the default searches, every"
    " search an earlier snapshot holds and each --search, and every day an earlier"
    " snapshot lists under `unmeasured` (keyed '<search> <day>', with why it was not"
    " counted). The counts are Europe PMC's at `taken_at`; a later run cannot reproduce"
    " an earlier snapshot, only add to it."
)

Get = Callable[[dict[str, Any]], Any]


def count(get: Get, query: str) -> int | str:
    """Europe PMC's ``hitCount`` for *query*, or why it could not be read.

    A reason is not zero: an empty day is a finding, and a failed request or an
    answer carrying no count is not one.
    """
    try:
        data = get({"query": query, "resultType": "idlist", "format": "json", "pageSize": 1})
    # Broad on purpose: the remote's content can raise more than httpx's own
    # errors (SESSION-RULES, #460), and the type is kept in the reason.
    except Exception as exc:
        why = f"{type(exc).__name__}: {exc}"
    else:
        found = _hit_count(data) if isinstance(data, dict) else None
        if found is not None:
            return found
        why = "the answer carries no hitCount"
    print(f"  not counted: {query}: {why}", file=sys.stderr)
    return why


def take_snapshot(get: Get, days: list[str], searches: list[str], now: datetime) -> dict[str, Any]:
    """Count every day under every search. A count not taken is listed with why, never stored."""
    counts: dict[str, dict[str, int]] = {}
    unmeasured: dict[str, str] = {}
    for search in searches:
        counts[search] = {}
        for day in days:
            found = count(get, search.replace("{day}", day))
            if isinstance(found, str):
                unmeasured[f"{search} {day}"] = found
            else:
                counts[search][day] = found
    return {
        "taken_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "counts": counts,
        "unmeasured": unmeasured,
    }


def refusals(snapshot: dict[str, Any], days: list[str]) -> list[str]:
    """Why *snapshot* may not join the corpus: one line per search it did not measure.

    Each search is judged alone, so one search that failed on every day cannot
    hide among the others. A search that counts the same on two or more days
    and on every day is refused too: Europe PMC answers a search it cannot
    apply with HTTP 200, and a misspelt field (zero every day) or a dropped
    date clause (the whole index every day) looks like a count.
    """
    lines = []
    for search, per_day in snapshot["counts"].items():
        lost = len(days) - len(per_day)
        if lost / len(days) > UNMEASURED_SHARE_ERROR_THRESHOLD:
            lines.append(f"{lost} of {len(days)} counts of {search} could not be taken")
        elif len(per_day) > 1 and len(set(per_day.values())) == 1:
            [found] = set(per_day.values())
            lines.append(
                f"{search} counted {found} on every day, so it did not keep to the day"
                " (a misspelt field matches nothing; an unbalanced bracket drops the date"
                " clause)"
            )
    return lines


def summarise(corpus: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per search and day counted more than once: its count at each age.

    A day's age is the snapshot's UTC date less the day, in whole days. The
    counts are in the order they were taken, so two of one age (two runs on
    one day) keep theirs. Days counted once are left out: one count shows no
    change.
    """
    series: dict[tuple[str, str], list[tuple[int, int]]] = {}
    in_order = sorted(corpus["snapshots"], key=lambda s: datetime.fromisoformat(s["taken_at"]))
    for snapshot in in_order:
        taken = datetime.fromisoformat(snapshot["taken_at"]).astimezone(UTC).date()
        for search, per_day in snapshot["counts"].items():
            for day, found in per_day.items():
                age = (taken - date.fromisoformat(day)).days
                series.setdefault((search, day), []).append((age, found))
    rows = []
    for (search, day), points in sorted(series.items()):
        if len(points) < 2:
            continue
        rows.append(
            {
                "search": search,
                "day": day,
                "counts_by_age": points,
                "change": points[-1][1] - points[0][1],
            }
        )
    return rows


def settled_growth(corpus: dict[str, Any]) -> dict[str, tuple[int, int, int]]:
    """Per search: days counted once settled and again since, how many grew, by how much.

    A day's latest count is set against its highest count taken once it had
    settled (``SETTLE_DAYS`` past 12:00 UTC the day after it). A gain is a
    record ``sync()`` had already completed the day without.
    """
    in_order = sorted(corpus["snapshots"], key=lambda s: datetime.fromisoformat(s["taken_at"]))
    series: dict[tuple[str, str], list[tuple[datetime, int]]] = {}
    for snapshot in in_order:
        taken = datetime.fromisoformat(snapshot["taken_at"])
        for search, per_day in snapshot["counts"].items():
            for day, found in per_day.items():
                series.setdefault((search, day), []).append((taken, found))
    tally: dict[str, tuple[int, int, int]] = {}
    for (search, day), points in sorted(series.items()):
        over = datetime.combine(date.fromisoformat(day), datetime.min.time(), UTC)
        settled = over + timedelta(days=1 + SETTLE_DAYS, hours=12)
        earlier = [found for taken, found in points[:-1] if taken >= settled]
        if not earlier:
            continue
        gain = points[-1][1] - max(earlier)
        days, grew, total = tally.get(search, (0, 0, 0))
        tally[search] = (days + 1, grew + (gain > 0), total + max(gain, 0))
    return tally


def print_summary(corpus: dict[str, Any]) -> None:
    """Print each re-counted day's series, and how many days moved under each search."""
    rows = summarise(corpus)
    for row in rows:
        series = "  ".join(f"age {age}: {found}" for age, found in row["counts_by_age"])
        print(f"{row['search']}  {row['day']}  {series}  ({row['change']:+d})")
    for search in sorted({row["search"] for row in rows}):
        mine = [row for row in rows if row["search"] == search]
        grew = sum(row["change"] > 0 for row in mine)
        shrank = sum(row["change"] < 0 for row in mine)
        print(f"{search}: {len(mine)} days counted more than once, {grew} grew, {shrank} shrank")
    for search, (days, grew, gain) in settled_growth(corpus).items():
        print(f"{search}: {days} days counted once settled and again since, {grew} grew (+{gain})")
    if not rows:
        print("no day has been counted twice yet: run again on a later day")


def live_get(email: str | None, transport: Any = None) -> Get:
    """A paced, retrying GET of the fetcher's search URL, headed as ``sync()`` heads it.

    *transport* is httpx's, for a test to answer the requests offline.
    """
    import httpx

    from bmlib._user_agent import user_agent

    # sync()'s own header: the address, or "unknown" when none is given.
    agent = user_agent(email or "unknown", httpx.__version__)
    client = httpx.Client(headers={"User-Agent": agent}, timeout=90.0, transport=transport)
    pace = _make_pacer(REQUEST_INTERVAL_SECONDS)

    def get(params: dict[str, Any]) -> Any:
        if email:
            params = params | {"email": email}
        try:
            return get_with_retries(client, _SEARCH_URL, pace, params=params).json()
        except httpx.HTTPStatusError as exc:
            # httpx's message quotes the URL, address and all, and the reason is committed.
            raise httpx.HTTPStatusError(
                f"HTTP {exc.response.status_code}", request=exc.request, response=exc.response
            ) from None

    return get


def main(argv: list[str] | None = None) -> int:
    """Append one snapshot to the corpus, or print the corpus's summary."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="The corpus file.")
    parser.add_argument("--summary", action="store_true", help="Print the summary; no requests.")
    parser.add_argument("--recent", type=int, default=DEFAULT_RECENT_DAYS, help="Days back to add.")
    parser.add_argument(
        "--day", type=date.fromisoformat, action="append", default=[], help="An older day to add."
    )
    parser.add_argument(
        "--search", action="append", help="A search to add, with {day} where the day goes."
    )
    parser.add_argument("--email", default=None, help="Contact address, sent as sync() sends it.")
    args = parser.parse_args(argv)

    if args.summary and not args.out.exists():
        parser.error(f"no corpus at {args.out}")
    corpus = load_corpus(args.out, HOW_TO_REDERIVE)
    if args.summary:
        print_summary(corpus)
        return 0

    now = datetime.now(tz=UTC)
    days = days_to_count(corpus, now.date(), args.recent, args.day)
    searches = [*DEFAULT_SEARCHES, *(args.search or [])]
    for snapshot in corpus["snapshots"]:
        searches.extend(search for search in snapshot["counts"] if search not in searches)
    unusable = [search for search in searches if "{day}" not in search]
    if unusable:
        parser.error(f"a search needs {{day}} where the day goes: {unusable}")
    if not days:
        parser.error("no day to count: give --recent or --day")
    snapshot = take_snapshot(live_get(args.email), days, searches, now)

    problems = refusals(snapshot, days)
    if problems:
        return hold_refused(args.out, snapshot, problems)

    corpus["snapshots"].append(snapshot)
    write_json(args.out, corpus)
    print_summary(corpus)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
