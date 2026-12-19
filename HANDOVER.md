# HANDOVER — bmlib development

_Last updated: 2026-12-19 (**the documentation refresh, PR #934, merged**,
and this follow-up putting back two of `main`'s ROADMAP rows its last merge
dropped; before it PR #933, words in scripts without
spaces and #871's quote rule, and PR #929, #922, #925 and #928). **0.14.0
is on PyPI** (checked 2026-12-16) and tagged `v0.14.0` on `e7b7c98a`. **Owed,
the maintainer's: publish crate 0.5.0** (crates.io serves 0.4.0, checked
2026-12-18), from a clean worktree of `e7b7c98a` (`HANDOVER_RUST.md`,
*Publishing to crates.io*: remake the token link first, remove it after), or
decide to go straight to 0.6.0._

## PR #934 (merged): the documentation brought up to `main`

Docs only; no code, test or fixture changes. The overview documents had
fallen behind the module pages: the README had no `library` row and described
none of the full-text agents since PICO; `docs/manual/index.md` named an old
classifier model and none of the unreleased `quality` work;
`rust/bmlib/README.md` and the Rust manual's index lacked `library`,
`secrets`, `meca`, the `keyring` / `model-download` features and the newer
agents; `rust/README.md`'s status table ended in placeholder rows;
`CLAUDE.md`'s test map missed 33 test files; and this file still called #907
in progress. The README says what the next release moves (`RENDERER_VERSION`
12, `jats-6`) and that crates.io serves 0.4.0; `docs/manual/index.md` says the
first, the Rust manual's index the second.
ROADMAP gains rows for #907, #909 and #910. **The follow-up**: #934 merged at
its own merge of `main` (after PRs #929 and #933), which kept the branch's side
of ROADMAP and so dropped `main`'s row for words in scripts without spaces and
its revised #871 row, and left this file calling #929 open; both are put back
here.

## PR #933 (merged): words in scripts without spaces, and #871's quote rule

The maintainer's calls of 2026-12-18 on the two points PRs #920 and #923 left
to sign off (DECISIONS, *words in scripts without spaces*). In Han, kana,
Thai, Lao, Khmer and Myanmar (`UNSPACED_SCRIPT_RANGES`) each character is a
word, for `quote_is_too_short`, `count_words` and the ellipsis pieces of
`verify_quotes`; a Chinese quote was refused by #910's floor. And
`quote_holds_id` compares by `_normalise`, so a quote printing
`2023-507370-41` holds `2023-507370-41-00`. Kana and the Southeast Asian
scripts count high (a shortcut: ICU would segment them). **Filed**: #931 (the
PDF title's junk rule, a `pdf-8` call), #932 (the heading table is English
only, so a paper headed in another language is never full text) and #935
(`find_passage` reads a run of Han as one word at a match's edges, so most
quoted Chinese phrases are still not found). **The PR's review** (finalcheck,
2026-12-18): the quote floor read Han Extensions H and I through Python's
Unicode tables, which differ between 3.11, 3.12 and Rust, so above the BMP the
range alone now decides (the BMP ranges measured stable from Unicode 14 to
16); new fixture cases pin the piece floor for Han and U+001C, the letter test
inside the ranges, and the `2023-507370-4100` refusal, which is new for the
four-group ID. **PR #924 (merged)**: #907, the appraisal file read in linear
time and memory, and #912's fifth rule.

## PR #916 (merged): #885, a cell that spans rows is read

`rowspan` was never read, so the cells under a spanning cell stood one column
left, in 29% of served tables. Its text is now repeated in every row it covers
(the maintainer's call of 2026-12-17; DECISIONS *fulltext*), in both languages,
with no new field. `RENDERER_VERSION` 12, `jats-6`. Also bounded: the padding
of `html_content` (36 MB from a 44 kB table since #873).
**Owed downstream**: StudyAnalyzer re-pins (stored JATS texts re-derive);
bmlibrarian_lite's Swift parser does not have this rule either
(bmlibrarian_lite#162).

## The pre-release review of 2026-12-17: what merged, and what it left open

A full review of everything since 0.14.0 (both languages, the FFI, the docs).
The gates were green and no reviewer found a crash on ordinary input.

**Its thirteen PRs merged on 2026-12-17**, the last two (#917, #918) after
the maintainer chose on #906 and #908:

| PR | Issue | What it fixes |
|---|---|---|
| #889 | #888 | A record kept apart under #806 left its title under the other paper's PMID; a record with the found row's title now merges (the maintainer's call), and `pub` holds the identifiers it was stored under |
| #891 | #890 | Rust read a bioRxiv `"collection": null` as an empty day and completed it |
| #893 | #892 | The batch splitter could stop on an item it had room to cut (`content_chars`, a new hook) |
| #895 | #894 | The appraisal file accepted a result and a status its own models refuse; `ci_level` is 0.95, not 95 |
| #897 | #896 | `covered_start` is public: the step path had no way to get the `start` the pipeline uses |
| #899 | #898 | A record a peer had just replaced read as unreadable (the inode comparison is gone, DECISIONS) |
| #900 | (none) | This branch: #873's changelog entries, the crate's `JATSAuthorInfo::roles` line, `CLAUDE.md`'s file map and this file |
| #903 | #901 | `release` rewrote a record through a linked `records/` |
| #904 | #902 | `remove_unused` did not check the copy it is told to keep; the manuals say to check a download before `record_use` |
| #914 | #911, point 3 | `PartsError` could not be pickled |
| #915 | #912, four of five | Tests only: the conflicts-of-interest reader, a contradicted PRISMA quote, the export store's write-once `save`, Europe PMC's count of 0 beside records |
| #917 | #906 | The agents that condense once (RoB 2, design, outcome, transparency) refuse a `PARTIAL` digest, and a `Rob2Digests` no longer keeps one. PICO keeps one with its status and note; PRISMA already refused any status but `COMPLETED` (DECISIONS) |
| #918 | #908 | IRCT and jRCT IDs, a wider JPRN, an ID found with one white space between its registry's letters and its number (ten registries; the maintainer agreed to `NCT` and accepted the other nine on 2026-12-18), and `is_registry_id` closing up one such space |

**Filed, each a decision or blocked when open** (the review's should-fix
findings that had no PR; closed ones are marked):

- **#905** A small table rendering to tens of megabytes: **answered by PR
  #916** (a padding budget of 100,000 empty cells; the issue's three documents
  render to under 80,000 characters). **The issue is still open and can be
  closed** (the maintainer's to close).
- **#907**: closed by PR #924.
- **#909** `TransparencyAgent.recheck` refused an empty digest though the
  condense prompt asks for nothing where the statement is absent. The
  maintainer chose `not_reported`, and PR #921 does that. It left two open:
  #922 (Python's `assess` sent an empty digest from a caller's condenser,
  where Rust refused it) and #925 (`condense_text`'s WARNING for an empty
  digest also fired for a re-check's answer), both closed by PR #929 with
  #928.
- **#910**: closed by PR #923; its CJK limit lifted by PR #933.
- **#911** Names that freeze with the release: PRISMA's `Judgement` shares its
  name with RoB 2's; the FFI's `Export*` types are unprefixed (#496).
- **#912**: closed by PR #924 (four rules by PR #915, the fifth there).
- **#913** Most of bmlib's own exception classes cannot be pickled
  (`Rob2RunError`, `ProposalError`, most of `bmlib.library`'s). Not a blocker.
- **#926** (an `EU CT` word before a three-group number is not read) and
  **#927** (an ID printed with typographic hyphens is not found): each needs a
  measurement of how papers print it before the patterns move.
- **#930** Rust's Cochrane assessor logs a host's stop as a condensation
  refusal, and refuses silently when it has no condenser (PR 929's review).

**Smaller, about twenty, none filed** (the quadratic appraisal read since
fixed, by #924), among them: a 1-second stop delay in the full-text agents, a
Rust panic on a hand-edited ledger date, 0.14.0's `europepmc` ledger rows
orphaned without a report note, wording differences between Python's and
Rust's errors, two manual examples that do not run.

**For the release PR**: both languages break, so 0.15.0 and crate 0.6.0. Six
version places (Rust's `BMLIB_VERSION` and its oracle corpus among them), about
93 "unreleased" markers outside the changelogs, and Unreleased's two Added and
two Fixed headings to merge. The day samplers for #833 and #759 are due on
2026-12-20 and 2027-01-05; until then the settle constants are bounds, and the
notes must not call them measured. #865 and #861 are open on unreleased
surface.

**Not checked by the review**: Windows and Linux branches of `library/`, a live
model, an iCloud folder, the crate's publish rehearsal, and code unchanged
since 0.14.0 beyond where the new code calls it.

## Merged 2026-12-07 to 12-16: what is still owed or open

Each is a CHANGELOG entry and a PR body; only what a session must not forget:

- **#858** (PR #887; DECISIONS *publications*): `recheck_age_percent`, 50 for
  `europepmc`, re-offers a settled day each time it is half as old again.
  **Owed downstream (BMLibrarian)**: bmlib offers the due older days to its
  topic update's *first* round, which was meant to be quick.
- **#873** (PR #886, `RENDERER_VERSION` 11): a table's panels are `<table>`s
  of their own. **The maintainer may weigh**: a later panel without a header
  (53 in 31 archive articles) no longer stands under the first one's.
  **After resolving a CHANGELOG conflict, check that both sides' entries are
  still there**: merging `main` into #858's branch once dropped #873's notes.
- **#876** (PR #882): **owed downstream**, StudyAnalyzer marks an ID not in
  its quote in the Transparency tab. **#879** (PR #881): the marker check is
  still one scan per break (`shortcut:` in `_prints_signed`).
- **#868, #874, #877, #873, #885**: **owed downstream**, bmlibrarian_lite's
  Swift parser has none of these rules (hherb/bmlibrarian_lite#855, its issues
  856 and 162).
- **The maintainer's calls**: #860's cost (54 PMC-package IDs with a
  superscript reference number set against them are not found).
- **The transparency agent** (PR #863) left #861 and #862; **#755 item 4**
  (PR #864) left #865. **#855/#778** (PRs #856, #854): Windows still follows a
  swapped-in link (`shortcut:`). **The Retraction Watch export in a library**
  (PR #852): **owed**, bmlibrarian_lite reads and writes the shared copy.
  **#762** (PR #848) left #843, #844, and #467 (Europe PMC bodies decoded by
  HTTP charset).

## Left open by #759 (PR #842, merged)

- **Owed: run `scripts/sample_biorxiv_details_days.py` again**, ideally on
  #833's days (2026-12-20, 2027-01-05), about fifteen minutes a
  run, **at several times of day**, and read `--summary`. Its ages run from
  midnight UTC at the day's end; `sync()` counts a day over at age 0.5, and a
  day is final from the first fetch at age 0.5 + `DETAILS_SETTLE_DAYS`, so the
  summary's change and tally count only from age 0.5. Then set
  `DETAILS_SETTLE_DAYS` (7, a bound) to the plateau's age less 0.5, plus a
  margin, in both languages; #759 is then done.
- **Runs 1-6** (2026-12-07 08:10 to 12-15 12:01 UTC; corpus
  `tests/data/biorxiv_details_day_counts.json`): of 38 days per server counted
  twice from age 0.5 **none changed** (2026-12-07 up to age 7.5). **Next**: 12-20.

## Left open by #838 (PR #839) and #830 (PR #840), both merged

- **Owed downstream (StudyAnalyzer, on re-pinning)**: its plan 4a and
  DECISIONS list "a run's `appraisal` and an appraisal's `paired_runs` are
  not cross-checked" as a known limit, which #829 and #838 remove;
  `appraisal_export.rs:231` builds `AppraisalFile { format_version, .. }`
  and must drop `format` and `format_version`; any `.message`, `.path` or
  `.reason` on `AppraisalFileError` becomes `to_string()`, `path()`,
  `reason()`.

## Left open by #792 (PR #834, merged)

- **What #858 is for (run 5, 2026-12-15)**: on days already settled at an
  earlier count, the fetcher's own open-access search gained 2,611 records on 29
  of 34 days, 1,321 of them on 2025-12-03 (1,372 full texts stamped with a day a
  year old). No settle period covers a gain at age 376, so do not raise the
  constant for it; this branch re-fetches the days. The bulk gains of 2026-12-05
  and 12-06 (20 → 2,459 open access) came on days not yet settled when last
  counted, so they prove no loss.
- **Owed, #833: run `scripts/sample_europepmc_days.py` on 2026-12-20 and
  2027-01-05** (20 to 90 minutes) and read each day's growth over its highest
  count taken once settled (3 days past 12:00 UTC after the day): it says how
  late records come, so whether 50 in `EUROPEPMC_RECHECK_AGE_PERCENT` fits.
- StudyAnalyzer re-pins on #817/#820/#821 and writes plan 2 (Evidence weight).

## Left open by the four sessions before (PRs #825, #826, #827, #832, all merged)

- **The appraisal file** (PR #827, format `bmlib.rob_appraisals` version 1,
  unreleased, so free to change; StudyAnalyzer's plans 4b and 4c consume it).
  A repeated member name is refused (#828, PR #832); StudyAnalyzer's design
  (the plan's R7) still says the last copy wins. Not done: Rust parses the
  text twice on every read (matters only if a 128 MB file's read shows).
- **#824** (PR #825), left as decided, worth a look: the record ID still
  follows the record to the DOI row (#803's DECISIONS item), so in #806's DOI
  case it moves to the other paper's row on the first re-fetch, apart from
  the record's child rows. Not filed; the maintainer's call.

## Merged since the 0.14.0 release (all Unreleased; detail in the CHANGELOGs)

Each is a CHANGELOG entry and a PR body. What a session must not forget:

- **A Europe PMC day includes the full texts that arrived on it** (#792,
  PR #834): after upgrading, one `sync()` over the whole range fetches what
  0.14.0 missed (owed by BMLibrarian's topic libraries once they re-pin).
- **A source's days recorded per query** (#793, PR #826; #831, PR #836): `europepmc`'s
  days are recorded under `europepmc?query=sha256:<hex>`; Rust's
  `sync_source` takes the source's descriptor and names the ledger itself
  (breaking). Days a 0.14.0 sync recorded under plain `europepmc` are no
  longer read (the first run re-fetches its window).
- **Two-paper merges** (#803 PR #804, #806 PR #823, #824 PR #825): a DOI and
  a PMID naming two papers never merge them; a record's child rows go to the
  row that agrees with it. Papers already merged away stay merged. **#888**:
  a record with the found row's title merges into it, and `pub` holds what it
  was stored under. **Owed downstream**: BioMedicalNews's lookup by `pub.doi`
  is right again once it re-pins.
- **A record with neither DOI nor PMID is stored once** (#794, PR #802,
  `publication_record_ids`); each gains one more row on its first re-fetch.
  **Not pinned**: Rust has no test of the concurrent-writer insert (Python's
  `test_an_id_stored_meanwhile_by_another_writer_fails_the_store`).
- **RoB 2 a step at a time** (PRs #815, #817, #820, #821): `plan_rob2`,
  `assess_domain`, `escalate_outcome`, `combine_outcome`, `assess_outcome`;
  a stored evidence weight is rebuilt on read (#813); invalid Rust
  `LadderSettings` are `InvalidSettings` (#818).

## What 0.14.0 costs StudyAnalyzer (and any downstream)

Read the CHANGELOG's `[0.14.0]` summary, *Changed — breaking*, and the
crate's `[0.5.0]`. **Nothing stored goes stale.** An app must act on:

- **Rust struct literals and exhaustive matches**: `SourceDescriptor` names
  `opt_in`; `JatsReport` names `debug` (#782), as does bmlib-ffi's
  `JatsParseReport`; `HttpPageSource` and `BiorxivFetcher` name `endpoint`;
  `HtmlError::TooLarge { tags }` replaces `{ length }` (two StudyAnalyzer
  tests); `TooManyElements` gains `tags`; `ChatJsonError::WrongShape` gains
  `short_reply`.
- **The library** is new since 0.13.0. A `match` / `switch` / `when` on
  `Problem` / `LibraryProblem` needs `BadFolderName` and `UndecodableName`, and
  one on `LibraryError` needs `ForeignJats`. Once StudyAnalyzer re-pins, it can
  drop its `foreign_jats` check, its `stored_name` shortcut and its U+FFFD
  refusal (its #141). MedicalFactChecker re-pins the xcframework (step 3).
- **Python**: `ALL_SOURCES` lists the opt-in `europepmc`, which fails without
  a `query`; `sync(sources=None)` fetches `*-details`; a caller's `pdf` source
  no longer ends the full-text chain; Tier 1c adds one scripted request.
- **BMLibrarian** bumps its pin for `/details`; MECA bulk is next (#776).

## Open since the merges of 2026-11-14 to 11-17 (#778, #789, #790, #795, #796)

Each is a CHANGELOG entry and a PR body; the library's reasoning is in
`docs/DECISIONS.md` (*library*). What is still open:

- **Europe PMC** (PR #790) and **`/details`** (#341, PR #760): #833 and #759
  measure their settle periods (above); neither constant, nor `hitCount`'s
  exactness, is measured yet, so cite none as measured. `/details` full-text
  tests script `content`, not `json()`; #835 was closed by the maintainer.
- **The library's save-fork guard** (#778 item 1, PR #798) has a **known miss**:
  a DOI-only save beside a PMID-named folder still forks, as do renamed and
  cut-short names. #755 item 1 is open (it needs the maintainer's design
  call), with #755 item 2's own example and item 6's noise.
- **Linux-only pins**: #796's data-loss tests (a real `x\ufffd.pdf`) run only
  in CI (ubuntu); macOS cannot hold such names. #787's `NotDownloaded` half is
  pinned in Rust only by the opt-in iCloud test, which was not run. A dataless
  *folder* is unmeasured.
- MECA over requester-pays S3 (#775) reads no `.meca` package yet (the IAM user
  gets `AccessDenied` on both buckets): **#776**.

## The shared paper library (1a #754, 1b #763, 1c #764, all merged)

`bmlib/library/` and `rust/bmlib/src/library/`, held together by
`tests/fixtures/library_cases.json` and `tests/fixtures/library/sample/`;
manuals `docs/manual/library.md` and the doc-tested Rust one; the FFI's
`PaperLibrary`/`LibraryScan` (its `find_digest`, `used_by` and `release`
differ on purpose: DECISIONS, *step 1c*; Swift needs
`extension LibraryError: CustomStringConvertible {}`). `FullTextService`'s
library use is not exposed through the FFI. **Next**: StudyAnalyzer's step 2
and MedicalFactChecker's step 3 (re-pin the xcframework). Unreleased.

- `save` still rescans per call (0.5 s at 4,000 papers in Python); its
  `shortcut:` says to pass a `Scan` when a scan's cost shows in a lookup.
- **Parked, from the #755-7 decision**: byte-identical files of two different
  papers (a stub PDF, say) still put both papers' records into one folder,
  though the service no longer serves the second paper a file only the
  first's records list. A library holding only a PDF still runs the JATS
  tiers on every lookup, until a JATS is kept in the library.
- **Owed before the Windows build gets the Library setting**: (1) renaming
  over an open file fails on Windows; retry with backoff, and stop mapping a
  rename's `PermissionDenied` to `ReadOnly` (review item I5); (2) the long-path
  limit: a 150-byte folder name plus `records/` and an atomic write's temporary
  name can pass 260 characters; (3) a lone surrogate in a Windows name reads
  as three U+FFFD in Python, one in Rust (`files._entries`' `shortcut:`);
  (4) a directory sync: `sync_dir` is a no-op there (#768), so a save
  is not yet durable on Windows; use `MoveFileEx`'s write-through; (5) a scan
  joins each name in `papers/` to a path before `component()` judges it, so
  on Windows a `con` folder may read as the device (a `stray_entry`, out of
  `folders`, which re-opens #789's fork) and an `x.` folder as its sibling
  `x`; judge the name before the path there, and plant #789's
  `save_scenarios` case under another refused name (PR #791's review);
  (6) `read_bytes` follows a link swapped in after its `lstat` and has no
  file identity to compare (the `shortcut:`, #778).
- **Owed by Android (phase 4)**: the file operations are free functions on
  `&Path` in `files.rs` (and a few in `scan.rs`); Kotlin's storage access needs
  them behind a trait passed into `Library`. Measured by bmlibrarian_lite's
  spike (`doc/cross_platform/library_android_spike.md`, API 36): a picked
  folder gives no path access to another app's files, and the provider's
  rename onto an existing name suffixes it (`rec (1).json`) instead of
  replacing, so `atomic_write` has no equivalent there. Record replacement
  is a decision owed before the trait is designed.
- **Open library issues**: #755 (items 1 and 6's noise; item 2 fixed above
  except its DOI-only example, the known miss); #865 (the display-text
  review's three decisions, above). #778 is done.

## Left open past 0.13.0 / crate 0.4.0 (released 2026-11-10, PR #736)

#694, #495, #722, #733, #734, #730/#731, #716, #718, #725, the PDF path's
#605, #623, #628, and **Mistral's default** (`mistral-large-latest` 403s on
the probed key; re-probe with a paid-tier key). Whether a misreported PICO
part's confidence lifts `overall_confidence` is the maintainer's to revisit
(DECISIONS). The title corpus's next top-up bumps `ROW_DEFINITIONS_VERSION`.

## Rules carried forward, and previous sessions

**Rules are in [`docs/SESSION-RULES.md`](docs/SESSION-RULES.md)**; read
[`docs/DECISIONS.md`](docs/DECISIONS.md) before "fixing" anything. **Each
session has a ROADMAP row and a `CHANGELOG.md` entry**; **a PR body is the
record**. **Read PR #285 before the next front-matter change.**

**Earlier sessions** are each a `CHANGELOG.md` entry, a ROADMAP row and a PR
body; read those, not a list here. Rules from them that are not yet in
`docs/SESSION-RULES.md`: only a `ValueError` or a declared non-text codec is
the remote's bytes (#466); record/replay a sampler refactor (#458); **every
JATS PR trips `tests/test_renderer_version.py`** (#437): bump
`RENDERER_VERSION` if `to_html()` can move, then re-pin. **Worktree recipe**:
`git worktree add ../bmlib-x origin/main -b <branch>`, then `uv venv .venv`,
`uv pip install --python .venv/bin/python -e ".[all,dev]"`, and run
`env -u VIRTUAL_ENV uv run …`.

## Older StudyAnalyzer items: guidance still owed downstream

Items 8 (PR #586, `bmlib.embed.store`, imported as that and not re-exported),
5 (PRs #580/#584, `lookup_record`), 7 (PR #575, `PicoAgent`), 11 and 6
(PRs #568/#562, context windows, streamed chat); the CHANGELOG entries are
the argument. **Bump `EMBEDDING_RECIPE_VERSION` with any change that can move
a vector.** Filed from their reviews and open: #581, #582, #585, #577 (its point 3 left open by PR #696; #583, #572 and #618 since fixed), **#566** (Python's `get_model_metadata()` guesses), **#561** (Rust's
`chat()` retries nothing).

**Earlier StudyAnalyzer sessions** (PRs #524-#559; argument in
`CHANGELOG.md`). Still open from them: **#537** (#507's Rust/FFI half),
**#520** (the Rust store's import owes `RetractionIndex::build`'s all-`Other`
refusal), **#552**, **#553**, **#557**, **#558**, **#560**; adding `Review` to
the extractor strata is the maintainer's decision (#540).

## The Rust port

A separate process ports bmlib to Rust under `rust/` (see `HANDOVER_RUST.md`).
**It does not touch the Python library** and may have uncommitted work in the
main checkout, so **work in a `git worktree`** there, never `checkout`/`stash`.
Its audit's #294-#325 are all done in Python (**after a merge, check the issues
a PR names were fixed in *Python***, #295 having been closed with only Rust
fixed). Open: the Rust side's #332, and **#314** (a `<mixed-citation>`
deposit glues name parts; #390's per-deposit rule is one answer). **A Python
change that adds an enum member or reads a new input field reaches the
oracle**: add the field to both case copies rather than regenerating
expectations the port cannot yet meet, and add the enum's wire name in Rust.

## Current state

- **Version 0.14.0, on PyPI and tagged**. The version lives in **five** places
  (`pyproject.toml`, `bmlib/__init__.py`, the README version line, `CLAUDE.md`'s
  header, `docs/manual/index.md`'s header line) and all five agree; only
  `bmlib/__init__.py` is guarded by anything but this list.
- **What each release shipped, and which stored values it moves, is in
  `CHANGELOG.md`**; do not re-narrate it here. The version number says nothing
  about the data: 0.6.0 to 0.8.0, 0.9.1 and 0.11.0 to 0.13.0 moved stored
  values, 0.9.0 and 0.14.0 none, and 0.10.0 re-fetches the sync window once
  (#95). **The next release moves stored full text** (`RENDERER_VERSION` 12,
  `jats-6`).
- **Tests on branch `fix/cjk-words-eu-ct-quote`**, the last measured
  (2026-12-18, PostgreSQL 18 required; the documentation PRs after it
  changes no code): Python 12,365 passed + 23 skipped (environmental); Rust
  workspace 2,124 passed; the oracle 46 of 46
  clean; clippy `-D warnings`, `cargo fmt`, ruff 0.15.20 and mypy clean.
  Other recipes: `postgres_live.rs` with
  `BMLIB_PG_TESTS=1 BMLIB_PG_PORT=5532 BMLIB_PG_USER=postgres`;
  `--features embed` and the embedder's live tests need `BMLIB_EMBED_MODEL`
  (the GGUFs are in `~/.cache/bmlib/models/`; the Python live tests need
  `.[all,dev,embed]`). Measure `main` with `pytest --collect-only` and never
  subtract from a previous handover's number. The default skips are the
  PostgreSQL parameterisations, a PostgreSQL-only schema test, three non-UTF-8
  name tests (APFS) and `test_pymupdf_requires_dependency`.
- **Run the PostgreSQL half locally — it finds real bugs**: `BMLIB_TEST_POSTGRESQL_DSN="host=localhost
  port=5532 dbname=bmlib_test user=postgres" BMLIB_REQUIRE_POSTGRESQL=1` (v18; v16 on 5432 is CI's).
- **Documentation is kept current; treat drift as a regression.** New
  markers are written bare (`*(unreleased)*`, never a guessed version) and
  promoted at release, with the `#…-unreleased` anchor links rewritten. Grep
  case-insensitively for the bare word, reword a *prose* use, and leave the
  ones in `docs/superpowers/plans/` alone.
- **`main` is protected by the `protect_main` ruleset**: no deletion, no
  non-fast-forward push, CodeQL code scanning plus code quality required to
  merge. CodeQL comes from GitHub's *default setup* (no workflow file), ignores
  a PR's `reopened` action, and does not constrain the merge strategy (#78).

## Next up

### Open GitHub issues

**132 open** on 2026-12-19 (`gh api repos/hherb/bmlib/issues?state=open`,
pull requests excluded, paged; re-count against `gh`). The newest (#755 to
#935) are in the sections above; #556–#734 are not yet sorted into the lists
below, #577 stays open for its point 3, and #651 is #632's residual.

- **PDF path**: #623 (pdf-4's review residuals), #605 (a truncated page more
  than a warning? the maintainer's call), #595 (`render_html`'s weaker
  furniture rule; diff before choosing), #628's remaining causes.
- **`find_passage` decisions**: #528 (`10³` matches `103`), #529 (a quote of
  only common seeds is rejected at 0.0).
- **Rust and FFI**: #537 (#507's half; needs `retraction_status` to return a
  `Result`), #520 (the store's import, owing #522's nature rule), the FFI
  spike's #491, #492, #493, #496, the reader's #495 (deep nesting), #314 (a
  decision), #332, and the port-parity follow-ups #467, #468, #471, #476,
  #483, #409, #411, #416, #421, #426, #432 (with #145's five Python-only
  fixtures), #436.
- **Python decisions**: #465 (three transport classes stay `transport-`),
  #480 and #481 (affiliations in the cached HTML; their trailing `;`/`,`), and
  the older list #92, #94, #128 … #342 sorted in the JATS backlog below.
- **Open by decision, not filed** (`docs/DECISIONS.md`, since PR #479): a
  malformed `pmc_id` at WARN rather than DEBUG (#304's level), #456, #451,
  #454, #393, #396, #424, #434, #435, #441, #442.

**The JATS backlog: decisions, not effort.** Each issue holds its own
measurements (served / archive counts); read them there before choosing.

- **Presentation**: #279 (front-matter prose under `<h2>Abstract</h2>`; the
  obvious fix moves every article's `html_content`), #281 (a `<ref-list>`'s
  own heading), #282 with #240 (one nesting decision), #283 (an `<xref>` in a
  `<sec>` title), #137 (supplementary and media legends without their title,
  8.7% to ~40% of served articles).
- **Wrong values**: #419, #420 ("count it?"), #430, #431 (a role decision),
  #273 (which publication date is `year`), #275 (the one *silent* one, 0
  instances; it pins a direction).
- **Funding**: #288 (`<principal-award-recipient>`, with `<award-name>` and
  `<issue-sponsor>`), #260 (`<custom-meta>`, `<subtitle>`: the largest
  front-matter loss), and four measuring 0 (#286, #287, #290, #291).
- **Content lost**: #439, #253, #249, #242, #251, #252, #244, #233, #150
  (re-measure first), #235's `<sec>` half, #128 (downgrade rather than shut),
  #175, #245 and #247 (the `<array>` pair).
- **Measured empty, want closing**: #204, #207; #212 is why
  `sample_api_failures.py` exits 1 on a clean run. **Instrument leavings**:
  #222, #197, #201, #179.
- **Contributors and references**: #142, #143, #144. **Formulae**: #178, #177,
  #174, #173. **#154, #156 and #157 are one job, the funder corpus**: any
  session extending a funder list (or the ROADMAP's brand-layer row) owes #154
  first. **#94 and #92** may not be tightened without their samplers.


**The instrument debt is real**: most sessions measure from scratch scripts
(the two-checkout comparator, the instrumented `_JATSHandler`,
#458's record/replay harness). The extractor draw has a committed one since #368;
#453 used it (record-level texts cached in a scratch directory for the
counterfactuals, since the corpus holds hashes only).

**Worth doing, not yet an issue**: widen bmlibrarian's `<0.6.0` pin; wire in the segmenter and extractors (abstracts only, until #454); feed the stored grants to `transparency/` (moves stored values).

### bmlibrarian → bmlib porting (Phase 3 is next)

Read [`docs/plans/2026-07-17-bmlibrarian-porting-analysis.md`](docs/plans/2026-07-17-bmlibrarian-porting-analysis.md)
first. Phase 3 is discovery (#12), `pubmed_search` (#13), MeSH (#21) and
ClinicalTrials.gov (#14), each a design conversation. **Port recipe**: TDD
against upstream, modernise, sever app coupling, export (PEP 562 for an extra),
verify, record in `CHANGELOG.md`; for a JATS rule read the Swift port's
`doc/cross_platform/jats_parsing.md`.

## Conventions and gotchas for the next session

- Coding rules live in `CLAUDE.md` under *Coding Conventions*; the standing
  rules a session gets wrong again live in
  [`docs/SESSION-RULES.md`](docs/SESSION-RULES.md), and a rule a review
  teaches is added there rather than here.
- `uv` only (never pip). Tests: `uv run pytest tests/ -v`.
- **Lint with the CI-pinned ruff, not the one in `.venv`** — CI pins
  **0.15.20**: `uvx ruff@0.15.20 check . && uvx ruff@0.15.20 format --check .`
- **`uv run mypy` is a gate too** (#81), pinned to **2.4.1** in the `dev`
  extra with its settings in `pyproject.toml`. Give it no arguments and run it
  in the dev venv; anything deliberately unchecked is an inline
  `# type: ignore[code]` with its reason, never a per-module
  `ignore_missing_imports`.
- Tests use in-memory SQLite and mocked HTTP; no external services.
  `BMLIB_TEST_POSTGRESQL_DSN` must point at a database the tests may drop
  every table in (recipe under *Current state*).
- Session workflow: the `nextsession` skill; post-review fix-up: `fixall`.
- **Cutting a release** (0.4.0 through 0.11.0 were all cut this way): bump the
  version in the **five** places, promote the CHANGELOG's `[Unreleased]` body
  under a dated heading with a prose summary (merging repeated sub-headings,
  which sessions add at the top, with a check that every line survives, and
  gathering any API break under *Changed — breaking*), promote the
  `unreleased` markers in `docs/manual/` and `ROADMAP.md`, add the release's own `ROADMAP.md` row,
  bump the Rust port's `BMLIB_VERSION` and re-run
  `scripts/rerun_rust_oracle.py --write` (the `User-Agent` corpus carries the
  version), commit on a `release/X.Y.Z` branch and open a PR. **The number is a claim
  about the API, not about the data**, so state the data answer in prose every
  time. After CI **and CodeQL** are green, merge with any button, then **tag
  `main`'s tip rather than a particular commit** (#78):

  ```bash
  git checkout main && git pull --ff-only
  test "$(git rev-parse HEAD)" = "$(git rev-parse origin/main)" || exit 1
  grep -q '__version__ = "X.Y.Z"' bmlib/__init__.py || exit 1
  git tag -a vX.Y.Z -m "bmlib X.Y.Z" && git push origin vX.Y.Z
  ```

  These are **annotated** tags (`git rev-parse 'vX.Y.Z^{commit}'`). Then create
  the GitHub release, which is **what publishes** — `release.yml` refuses to go
  on unless the tag matches `bmlib.__version__`, runs `twine check --strict`,
  asserts `py.typed` survived packaging, and uploads via Trusted Publishing.
  **Hand the `pypi` environment gate over rather than approving it** — an
  upload is irreversible. Verify against `https://pypi.org/simple/bmlib/`, not
  the JSON API. Rehearse with a `workflow_dispatch` run (TestPyPI only).
- **Rehearse the release gates locally before opening the PR** — `uv build`,
  `twine check --strict`, a clean-venv install asserting `py.typed` survived,
  the wheel probed **one fresh interpreter per module** (#64). **Do not
  upload by hand**: the publish job has no `skip-existing`.
