# A settled Europe PMC day is fetched again as it ages (#858)

_Approved by the maintainer on 2026-12-16 (approach A, half the day's age)._

## Why

`sync()` fetches a `europepmc` day until 3 days after it ended and then never
again. Records start matching a search long after that: open access granted
later, a publication type or MeSH term added by later indexing, a full text
dated on a day a year old (#833's runs, tallied on #858). They are never
fetched, with no line anywhere. `recheck_days` is not the remedy for a daily
job: it looks only inside the caller's window, and the default window is
`[yesterday, today]`. BMLibrarian's topic libraries, whose search asks for open
access *and* a publication type, are the known user.

## The rule

A completed, settled day is fetched again once the time since its last fetch
reaches **50%** of the age the day had at that fetch. Age counts from noon UTC
after the day (`_settled_by`'s boundary). With one run a day a day is fetched at
ages of about 3, 5, 8, 13, 20, 31, 47, 71, 107, 161, 242, 364, 547, … days.

- `SourceDescriptor.recheck_age_percent`, an int, `0` (never) by default.
  `europepmc` declares `EUROPEPMC_RECHECK_AGE_PERCENT = 50`. No other source
  changes.
- It applies **whatever the caller's window**, as the settle rule does, and only
  to days that have a row: the window still decides which days are asked for.
- A whole percentage, not a float, so Python and Rust compare exactly alike and
  the Rust descriptor keeps `Eq`. At most 1000. It needs a settle period: without
  one a day fetched as it ends has age 0 and would be due on every run.
- The age at the last fetch is read from `downloaded_at`, which the settle rule
  has just validated. `_upsert_download_day` writes `last_verified_at` from the
  same clock reading, so there is nothing to choose between them, and no schema
  change.
- `recheck_days` is unchanged and adds to it.

## Cost

One run a day over a ledger six years long re-fetches about 15 more days per
run; over ten years about 16. A weekly run re-fetches more per run (about 80).
For BMLibrarian's depression topic a day is one request (0 to 194 records, at
most 1.7 MB, on four days probed on 2026-12-16). For `OPEN_ACCESS:Y` alone it is
about 7 MB per 1,000 records, so a caller that broad pays for it.

## What it does not do

- A late record can take up to half the day's age to arrive. It is delayed, not
  lost.
- A re-fetch that comes back short of what the day held completes on the lower
  count with a note, because the day is already final (#346's rule, unchanged).
  Stored records are never deleted, and the next re-fetch is due as usual.
- 50 is a judgement, not a measurement: 25 finds records sooner for about 27
  days a run, 100 costs about 9 and is slower.

## Approaches

1. **Re-fetch at growing intervals.** Picked: catches a record that starts
   matching for any reason, refreshes the stored ones, and needs no new fetcher
   interface.
2. The same, asking for the `hitCount` first and walking only a changed day.
   Cheaper only for very broad searches; blind to one record added and one
   removed; a new fetcher hook in both languages.
3. Re-fetch every day younger than N days on every run. About N fetches a run,
   and it still misses the gains at age 376.

Ruled out before: a longer settle period (gains at age 376) and a walk by
`UPDATE_DATE` (misses 14,171 of 16,774 full texts, #792).
