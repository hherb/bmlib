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

"""Re-count bioRxiv's and medRxiv's ``/details`` days, to see when a day is whole.

The ``biorxiv-details`` and ``medrxiv-details`` sync sources walk ``/details``
one posting day at a time and store a day as final once it was fetched
``DETAILS_SETTLE_DAYS`` after ``sync()`` counts it over (12:00 UTC the next
day). That number is a bound, not a measurement (issue #759): a day that
gains postings after it was stored as final is never offered again.

A single count cannot tell a day that grew from one that was always that
size, so this script keeps a corpus. Each run reads the ``total`` that the
first page declares of every day the corpus already holds, of each of the
last ``--recent`` days and of each ``--day``, on both servers, and appends
that as one snapshot. The summary then reads one day's totals side by side,
by the day's age when each was taken: the days since midnight UTC at the
day's end. The instant ``sync()`` counts the day over is age 0.5, so a day is
final from the first fetch at age 0.5 + ``DETAILS_SETTLE_DAYS``, and only a
change after age 0.5 is a late filling.

Run it on several days, at several times of day, before changing
``DETAILS_SETTLE_DAYS``:

    uv run python scripts/sample_biorxiv_details_days.py
    uv run python scripts/sample_biorxiv_details_days.py --summary   # no requests

A total that could not be read is never stored as a number; the snapshot
lists it under ``unmeasured`` with the reason, and the next run counts that
day again. A day with no postings answers ``"no posts found"`` with an empty
collection and no total, and is stored as 0, since an unfilled day is the
finding. Each server is its own population: when more than
``UNMEASURED_SHARE_ERROR_THRESHOLD`` of one server's totals could not be read,
or one server declares the same total on every day, the snapshot is written
to ``*.unreportable.json`` instead of the corpus and the exit code is 1.

What it does not measure: which postings a day gained or lost (a day that lost
one and gained another counts the same), and whether a page walk delivers the
total it declares.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from _sampling import (
    MAX_PROBE_ATTEMPTS,
    UNMEASURED_SHARE_ERROR_THRESHOLD,
    _make_pacer,
    _sleep_for,
    _throttle_delay,
)

from bmlib._atomic import atomic_write

# The request is the fetcher's own: its address, its pace and its reading of `total`.
from bmlib.publications.fetchers.biorxiv import (
    DETAILS_BASE_URL,
    RATE_LIMIT_SECONDS,
    _declared_total,
)

# The instant sync() counts a day over, as an age: the start of the settle period.
from bmlib.publications.sync import _DAY_ENDS_EVERYWHERE_AT_UTC_HOUR

_REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUT = _REPO / "tests" / "data" / "biorxiv_details_day_counts.json"
SERVERS = ("biorxiv", "medrxiv")
DEFAULT_RECENT_DAYS = 35
#: What ``/details`` answers for a day with no postings, in place of a total.
NO_POSTS = "no posts found"
#: The age at which ``sync()`` counts a day over: a change after it is a late filling.
DAY_OVER_AGE = _DAY_ENDS_EVERYWHERE_AT_UTC_HOUR / 24
HOW_TO_REDERIVE = (
    "uv run python scripts/sample_biorxiv_details_days.py — each run appends one snapshot:"
    " under `counts`, the `total` in `messages[0]` of"
    " https://api.biorxiv.org/details/{server}/{day}/{day}/0 for each server and every"
    " day the corpus holds, each of the last --recent days (35 unless given) and each"
    " --day, and every day an earlier snapshot lists under `unmeasured` (with why it"
    " was not read); of answers with no total, only 'no posts found' with an empty"
    " collection is stored, as 0. The totals are read in the minutes after `taken_at`"
    " (about 12 s a request); a later run cannot reproduce an earlier snapshot, only"
    " add to it."
)

Get = Callable[[str, str], Any]


def count(get: Get, server: str, day: str) -> int | str:
    """The total *server* declares for *day*, or why it could not be read.

    A reason is not zero: a day with no postings is a finding, and a failed
    request or an answer carrying no total is not one.
    """
    try:
        data = get(server, day)
        if not isinstance(data, dict):
            raise ValueError(f"the answer is a {type(data).__name__}, not an object")
        messages = data.get("messages")
        if not isinstance(messages, list):
            raise ValueError("the answer carries no messages")
        found = _declared_total(messages, server, day)
        # The walk fails such a day (`_reconcile`), so it is not a count.
        if found is not None and found < 0:
            raise ValueError(f"a negative total {found}")
    # Broad on purpose: the remote's content can raise more than httpx's own
    # errors (SESSION-RULES, #460), and the type is kept in the reason.
    except Exception as exc:
        why = f"{type(exc).__name__}: {exc}"
    else:
        if found is not None:
            return found
        first = messages[0] if messages else None
        if (
            isinstance(first, dict)
            and first.get("status") == NO_POSTS
            and data.get("collection") == []
        ):
            return 0
        why = "the answer carries no total"
    print(f"  not counted: {server} {day}: {why}", file=sys.stderr)
    return why


def days_to_count(corpus: dict[str, Any], today: date, recent: int, extra: list[date]) -> list[str]:
    """Every day a snapshot counted or could not count, the last *recent* days, and *extra*.

    In order. A day not counted is asked again, so a ``--day`` lost on both
    servers is not dropped.
    """
    days = {(today - timedelta(days=age)).isoformat() for age in range(recent)}
    days.update(day.isoformat() for day in extra)
    for snapshot in corpus["snapshots"]:
        for per_day in snapshot["counts"].values():
            days.update(per_day)
        days.update(key.split(" ", 1)[1] for key in snapshot["unmeasured"])
    return sorted(days)


def take_snapshot(get: Get, days: list[str], now: datetime) -> dict[str, Any]:
    """Count every day on both servers. A total not read is listed with why, never stored."""
    counts: dict[str, dict[str, int]] = {}
    unmeasured: dict[str, str] = {}
    for server in SERVERS:
        counts[server] = {}
        for day in days:
            found = count(get, server, day)
            if isinstance(found, str):
                unmeasured[f"{server} {day}"] = found
            else:
                counts[server][day] = found
    return {
        "taken_at": now.astimezone(UTC).isoformat(timespec="seconds"),
        "counts": counts,
        "unmeasured": unmeasured,
    }


def refusals(snapshot: dict[str, Any], days: list[str]) -> list[str]:
    """Why *snapshot* may not join the corpus: one line per server it did not measure.

    Each server is judged alone, so one server that failed on every day cannot
    hide behind the other. A server that declares the same total on two or
    more days and on every day is refused too: posting volume varies from day
    to day, so that is an answer that does not keep to the day.
    """
    lines = []
    for server, per_day in snapshot["counts"].items():
        lost = len(days) - len(per_day)
        if lost / len(days) > UNMEASURED_SHARE_ERROR_THRESHOLD:
            lines.append(f"{lost} of {len(days)} totals of {server} could not be read")
        elif len(per_day) > 1 and len(set(per_day.values())) == 1:
            [found] = set(per_day.values())
            lines.append(f"{server} declared {found} on every day, so it did not keep to the day")
    return lines


def age_in_days(day: str, taken_at: datetime) -> float:
    """Days from the end of *day* (midnight UTC after it) to *taken_at*, to one decimal."""
    end = datetime.combine(date.fromisoformat(day) + timedelta(days=1), time(), tzinfo=UTC)
    return round((taken_at - end) / timedelta(days=1), 1)


def _write_json(path: Path, value: Any) -> None:
    """Publish *value* at *path*: the corpus cannot be re-derived, so never half written."""
    atomic_write(path, (json.dumps(value, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))


def summarise(corpus: dict[str, Any]) -> list[dict[str, Any]]:
    """One row per server and day counted more than once: its total at each age.

    The totals are in the order they were taken. A negative age is a day not
    yet over. Days counted once are left out: one count shows no change.
    ``change`` is the change from the first total taken at ``DAY_OVER_AGE`` or
    later to the last, since a day still filling before ``sync()`` counts it
    over is not late; ``None`` until two totals were taken that late.
    """
    series: dict[tuple[str, str], list[tuple[float, int]]] = {}
    in_order = sorted(corpus["snapshots"], key=lambda s: datetime.fromisoformat(s["taken_at"]))
    for snapshot in in_order:
        taken = datetime.fromisoformat(snapshot["taken_at"])
        for server, per_day in snapshot["counts"].items():
            for day, found in per_day.items():
                series.setdefault((server, day), []).append((age_in_days(day, taken), found))
    rows = []
    for (server, day), points in sorted(series.items()):
        if len(points) < 2:
            continue
        over = [found for age, found in points if age >= DAY_OVER_AGE]
        change = over[-1] - over[0] if len(over) > 1 else None
        rows.append({"server": server, "day": day, "counts_by_age": points, "change": change})
    return rows


def print_summary(corpus: dict[str, Any]) -> None:
    """Print each re-counted day's series, and how many days on each server moved once over."""
    rows = summarise(corpus)
    for row in rows:
        series = "  ".join(f"age {age}: {found}" for age, found in row["counts_by_age"])
        moved = "still filling" if row["change"] is None else f"{row['change']:+d}"
        print(f"{row['server']}  {row['day']}  {series}  ({moved})")
    for server in sorted({row["server"] for row in rows}):
        mine = [row for row in rows if row["server"] == server]
        over = [row["change"] for row in mine if row["change"] is not None]
        grew = sum(change > 0 for change in over)
        shrank = sum(change < 0 for change in over)
        print(
            f"{server}: {len(mine)} days counted more than once, {len(over)} of them twice"
            f" from age {DAY_OVER_AGE}: {grew} grew, {shrank} shrank"
        )
    if not rows:
        print("no day has been counted twice yet: run again later")


def load_corpus(path: Path) -> dict[str, Any]:
    """The corpus at *path*, or an empty one when the file does not exist."""
    if not path.exists():
        return {"how_to_rederive": HOW_TO_REDERIVE, "snapshots": []}
    corpus: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return corpus


def live_get(email: str | None, transport: Any = None) -> Get:
    """A paced, throttle-aware GET of a day's first ``/details`` page, headed as ``sync()`` is.

    *transport* is httpx's, for a test to answer the requests offline.
    """
    import httpx

    from bmlib._user_agent import user_agent

    # sync()'s own header: the address, or "unknown" when none is given.
    agent = user_agent(email or "unknown", httpx.__version__)
    client = httpx.Client(headers={"User-Agent": agent}, timeout=90.0, transport=transport)
    pace = _make_pacer(RATE_LIMIT_SECONDS)

    def get(server: str, day: str) -> Any:
        url = f"{DETAILS_BASE_URL}/{server}/{day}/{day}/0"
        # A total lost now cannot be taken at this age again, so a dropped
        # connection or a server error is asked again, as a throttle is.
        for attempt in range(1, MAX_PROBE_ATTEMPTS + 1):
            pace(url)
            try:
                response = client.get(url)
            except httpx.TransportError:
                if attempt == MAX_PROBE_ATTEMPTS:
                    raise
                _sleep_for(_throttle_delay(None, attempt))
                continue
            retry = response.status_code == 429 or response.status_code >= 500
            if retry and attempt < MAX_PROBE_ATTEMPTS:
                _sleep_for(_throttle_delay(response, attempt))
                continue
            break
        response.raise_for_status()
        return response.json()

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
    parser.add_argument("--email", default=None, help="Contact address, sent as sync() sends it.")
    args = parser.parse_args(argv)

    if args.summary and not args.out.exists():
        parser.error(f"no corpus at {args.out}")
    corpus = load_corpus(args.out)
    if args.summary:
        print_summary(corpus)
        return 0

    now = datetime.now(tz=UTC)
    days = days_to_count(corpus, now.date(), args.recent, args.day)
    if not days:
        parser.error("no day to count: give --recent or --day")
    snapshot = take_snapshot(live_get(args.email), days, now)

    problems = refusals(snapshot, days)
    if problems:
        unreportable = args.out.with_suffix(".unreportable.json")
        _write_json(unreportable, snapshot)
        for problem in problems:
            print(f"ERROR: {problem}", file=sys.stderr)
        print(f"ERROR: the snapshot is in {unreportable}, not the corpus", file=sys.stderr)
        return 1

    corpus["snapshots"].append(snapshot)
    _write_json(args.out, corpus)
    print_summary(corpus)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
