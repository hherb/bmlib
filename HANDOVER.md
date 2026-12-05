# HANDOVER — bmlib development

_Last updated: 2026-12-05 (**the appraisal file; branch
`feat/appraisal-file`**). **0.14.0 is tagged and released on GitHub** (`v0.14.0`
on `e7b7c98a`, PR #801); `release.yml` run 44306259452 **still waits at the
`pypi` gate for the maintainer** (checked 2026-12-02), so PyPI still serves
0.13.0. **Crate 0.5.0 is not yet on crates.io** (it serves 0.4.0, checked
2026-12-02): publish it once PyPI has 0.14.0, from a clean worktree of
`e7b7c98a` (`HANDOVER_RUST.md`, *Publishing to crates.io*: remake the token link
first, remove it after)._

## This session: the appraisal file (branch `feat/appraisal-file`)

EW §9 piece 6 landed: `bmlib.quality.appraisal_file` /
`bmlib::quality::appraisal_file` (format `bmlib.rob_appraisals`, version 1),
the manual page and the shared fixture `tests/fixtures/appraisal_file.json`
(3 cases, 107 refusals, 12 raw refusals). StudyAnalyzer design
`2026-12-04-evidence-reviewers-export-design.md`; its plans 4b (reviewers)
and 4c (export) consume it. Rust's contract suite:
`cargo test --test appraisal_file_contract`. `serde_json`'s
`float_roundtrip` is now on for the library's main dependency.

The finalcheck review made DOI case ASCII-only (U+A7CB split Python 3.13
from Rust 1.98), made `AppraisalFileError` picklable, and filled fixture
gaps. Left for later: duplicate keys (#828), cross-record rules (#829),
refusal detail and lossless numbers (#830).

## Before that: #824 (branch `fix/two-paper-child-rows-824`, PR #825, merged)

The maintainer chose #824's option 2 ("send them to the PMID row"), then,
shown that it breaks #806's PMID case (there the PMID row is the old row,
another paper), its refinement: when #803's rule fires, `store_publication`
(both languages) writes the record's full-text URLs, grants and affiliations
to **the row holding no DOI or PMID that differs from the record's** (at most
one can), and to neither when both contradict it; a sourceless grant or
affiliation is still refused there. #803's WARNING ends with where they went.
Each re-fetch of a record #806 kept apart now returns them to the row its
first fetch made. The scalar merge and the record ID are unchanged (the DOI
row still takes both). Three new tests per language (both backends in
Python); each language's two mutations (the rule off, the refusal off) are
caught. `docs/DECISIONS.md` (#806's section) says why not "always PMID" and
not "always none".

**PR #825's review** (/finalcheck) found a row only the record ID finds (the
record's own earlier keyless copy, #794) still folded into the DOI row when
#803's rule fired, so its URLs and grants went to the other paper while this
fetch's went to the agreeing row, and the WARNING said otherwise. Fixed in
both languages: such a row is kept apart and the ID moves to the DOI row with
#794's WARNING (not folded into the agreeing row, which would bounce the ID;
`docs/DECISIONS.md` says why). One new test per language; the re-fetch test
now carries new children (storing them nowhere had survived), and the
sourceless-refusal test checks the rollback by a journal the merge would
write.

- **Left as decided, worth a look**: the record ID still follows the record
  to the DOI row (#803's DECISIONS item), so in #806's DOI case it moves to
  the other paper's row on the first re-fetch, apart from the record's child
  rows. Not filed; the maintainer's call whether it should follow them.
- **Next:** StudyAnalyzer re-pins on #817/#820/#821 and writes plan 2 (the
  Evidence weight tab); bmlib work is the maintainer's pick from *Next up*.
_Last updated: 2026-12-05 (**#793, a source's days recorded per query;
branch `fix/europepmc-query-ledger-793`**).
**0.14.0 is tagged and released on GitHub** (`v0.14.0` on `e7b7c98a`, PR
#801); `release.yml` run 44306259452 **still waits at the `pypi` gate for the
maintainer** (checked 2026-12-05), so PyPI still serves 0.13.0. **Crate 0.5.0
is not yet on crates.io** (it serves 0.4.0, checked 2026-12-05): publish it
once PyPI has 0.14.0, from a clean worktree of `e7b7c98a` (`HANDOVER_RUST.md`,
*Publishing to crates.io*: remake the token link first, remove it after)._

## This session: #793 (branch `fix/europepmc-query-ledger-793`)

The maintainer picked #793. Fixed by the issue's first option, both languages:
`SourceDescriptor.ledger_param` (`europepmc`: `"query"`) makes `sync()` record
`download_days` and `download_day_parts` under
`europepmc?query=sha256:<hex>` over the query's exact bytes, so a changed
query fetches its days again and two apps with different queries share one
database. A config without the query skips the source with one error line.
Rust: `sync::ledger_name`, and `sync_source` takes the ledger name as its third
argument (breaking). Days a 0.14.0 sync recorded under plain `europepmc` are
left alone and no longer read (the first run re-fetches its window).
`docs/DECISIONS.md` says why the query is not normalised and why the
store-and-refuse option was not taken. Each ledger call site's mutation (rows
read and written, parts read, written and cleared, the stored row #346 reads,
and in Python both day locks) is caught in both languages, and both suites
pin the same ledger-name literals (empty, outer spaces, precomposed and
decomposed "é").

**The review of the PR changed three things.** A source config that is not a
mapping skips the source with an error line (the first commit let its
`TypeError` out of `sync()`; on `main` it failed each day). #346's refusal
names the row to delete for a keyed source, which is not under the source's
name: Python's `_judge_against_peak(..., ledger)`, Rust's `StoredDay.source`,
held together by the oracle case `peak/refusal-names-the-ledger-row`. A query
UTF-8 cannot encode and a `ledger_param` that is not a string are refused by
name.

**Found on the way and fixed**: Rust's `store_records` stamped grants and
affiliations with the name the sync ran under, Python with `record.source`
(`biorxiv-details` vs `biorxiv`; no bioRxiv record carries either yet, so
nothing stored moves). The manual's stale #794 "known limit" is gone.

- **Left as it is, worth a look** (the PR's review): Rust's `sync_source` takes
  `source` and `ledger` and checks neither against the other, so a direct
  caller that passes the source name for a keyed source reads the plain-name
  rows, 0.14.0's included. `sync()` cannot, and the doc comment says so.
  Filed as #831 with the options (a ledger-name type, or the descriptor as the
  argument); it changes a signature this PR already breaks, so it is cheapest
  before the next Rust release.
- **Left as decided, worth a look** (from #824): the record ID still follows
  the record to the DOI row (#803's DECISIONS item), so in #806's DOI case it
  moves to the other paper's row on the first re-fetch, apart from the
  record's child rows. Not filed; the maintainer's call.
- **Next:** #792 (late-matching Europe PMC records; measure first) is the
  natural follow-on; otherwise the maintainer's pick from *Next up*.

## Merged since the 0.14.0 release (all Unreleased; detail in the CHANGELOGs)

- **A two-paper merge's child rows go to the row agreeing with the record**
  (#824, PR #825): the row holding no DOI or PMID that differs from the
  record's, neither when both contradict it; a row only the record ID finds
  is kept apart there.
- **A record kept apart from one row whose other identifier contradicts it**
  (#806, PR #823): stored without the identifier that row holds, with a
  WARNING; a re-fetch follows #803's two-row rule.
- **Rust's multicenter test bounds work, not wall time** (#819, PR #822):
  each `rct` pattern under `fancy-regex`'s 1,000,000-step budget. Test-only.
- **`allowed_answers(question)`** (PR #821): RoB 2's answers per question
  (no NI on 3.2) for a reader's form; `domain_judgement` refuses through it.
- **A stored evidence weight is rebuilt on read** (#813, PR #820): every
  outcome's ladder re-derived and every status held to what
  `assess_unattended` writes; Rust's invalid `LadderSettings` are
  `InvalidSettings` before any request (#818) and `assess_outcome` returns a
  `Result`; Python raises `TypeError` for non-`LadderSettings`.
- **The RoB 2 steps' gaps** (#816, PR #817): `assess_outcome`; a failed D5
  second look keeps `second_look_retryable`/`second_look_status`; Rust
  `escalate_outcome` returns `InvalidDomains` instead of panicking.
- **RoB 2 a step at a time** (PR #815; StudyAnalyzer's Evidence weight tab,
  design §4): `plan_rob2` and `Rob2Step` (`from_dict`/`from_json`),
  `Rob2Agent.assess_domain` with a caller-held `Rob2Digests` (a failed
  condensation is not kept), `escalate_outcome`, `combine_outcome` (a stale
  escalation is refused where its need changed; otherwise the caller re-runs
  it), and `design_/outcome_/domain_prompt_chars`; `assess` is a loop over
  the steps, its fixtures unchanged. `tests/fixtures/rob2_steps.json`.
- **The PRISMA 2020 agent** (PR #805) and its follow-ups: `unasked` items
  (#807, PR #808; a Rust `PartAssessment` literal names the field),
  `suitability_prompt_chars` (PR #809); **an `omlx` provider** (PR #810,
  keyless, not in the tool-calling allowlist); manuals for the evidence
  weight (PR #814) and for the PRISMA agent and `omlx` (PR #812).
- **A DOI and a PMID naming two papers never merge them** (#803, PR #804):
  both rows are kept, the record merges into the DOI row without its PMID or
  PMCID, and a WARNING names both. Papers already merged away stay merged.
  The one-row case is #806.
- **A record with neither DOI nor PMID is stored once** (#794, PR #802): the
  `publication_record_ids` table, `FetchedRecord.source_record_id`,
  `store_publication(..., record_id=)` (Rust
  `store_publication_with_record_id`); a DOI or PMID outranks a record ID.
  The table arrives empty, so rows already duplicated stay, and each such
  record gains one more row on its first re-fetch after the upgrade. **Not
  pinned**: Rust has no test of the concurrent-writer insert (Python's
  `test_an_id_stored_meanwhile_by_another_writer_fails_the_store`).

## What 0.14.0 costs StudyAnalyzer (and any downstream)

Read the CHANGELOG's `[0.14.0]` summary and *Changed — breaking*, and the
crate's `[0.5.0]`. **Nothing stored goes stale.** The points an app must act
on:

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
- **BMLibrarian** bumps its pin for `/details`; MECA bulk is its expected
  next request (#776).

## Open since the merges of 2026-11-14 to 11-17 (#778, #789, #790, #795, #796)

Each is a CHANGELOG entry and a PR body; the library's reasoning is in
`docs/DECISIONS.md` (*library*). What is still open:

- **Europe PMC** (PR #790): **#792** (a record that starts matching after its
  index day settled is never fetched; and measure the settle period:
  `EUROPEPMC_SETTLE_DAYS` = 3 is fixed before measurement, as is
  `hitCount`'s exactness, so cite neither as measured); #793 and #794 are
  fixed.
- **The library's save-fork guard** (#778 item 1, PR #798) has a **known miss**:
  a DOI-only save beside a PMID-named folder still forks, as do renamed and
  cut-short names. #778 items 2-4 and #755 items 1 and 4 come after 0.14
  (the maintainer's call), with #755 item 2's own example and item 6's noise.
- **Linux-only pins**: #796's data-loss tests (a real `x\ufffd.pdf`) run only
  in CI (ubuntu); macOS cannot hold such names. #787's `NotDownloaded` half is
  pinned in Rust only by the opt-in iCloud test, which was not run. A dataless
  *folder* is unmeasured.
- MECA over requester-pays S3 (#775) reads no `.meca` package yet (the IAM user
  gets `AccessDenied` on both buckets): **#776**.

## The shared paper library (1a #754, 1b #763, 1c #764, all merged)

StudyAnalyzer's design
(`docs/superpowers/specs/2026-11-13-shared-paper-library-design.md`): one
folder of papers shared by several apps, `bmlib/library/` and
`rust/bmlib/src/library/`, held together by `tests/fixtures/library_cases.json`
and `tests/fixtures/library/sample/`; manuals `docs/manual/library.md` and the
doc-tested `rust/bmlib/docs/manual/library.md`. 1b: `FullTextService` reads
and fills a library (`library=`/`installation=`, Rust `with_library`; source
`"library"`). 1c: bmlib-ffi's `PaperLibrary`/`LibraryScan`
(`rust/bmlib-ffi/src/library.rs`); Swift needs
`extension LibraryError: CustomStringConvertible {}` (UniFFI 0.32.2); the
FFI's `find_digest`, `used_by` and `release` differ from bmlib on purpose
(DECISIONS, *step 1c*). Not exposed: `FullTextService`'s library use
through the FFI (MedicalFactChecker fetches in Swift; the FFI's service is
the #492 sketch). **Next**: StudyAnalyzer's step 2 and
MedicalFactChecker's step 3 (re-pin the xcframework). Unreleased.

- **Rules to keep** (the reasoning is in `docs/DECISIONS.md`, "library"):
  files are write-once; one record per installation; **nothing is deleted
  automatically** (only the user's `remove_*`); no database; name clashes
  judged under case folding; a folder of only newer records fails the save
  with `NewerRecord`; iCloud placeholders count as user files on open; record
  updates are serialised in one process only.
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
  `save_scenarios` case under another refused name (PR #791's review).
- **Owed by Android (phase 4)**: the file operations are free functions on
  `&Path` in `files.rs` (and a few in `scan.rs`); Kotlin's storage access needs
  them behind a trait passed into `Library`. Measured by bmlibrarian_lite's
  spike (`doc/cross_platform/library_android_spike.md`, API 36): a picked
  folder gives no path access to another app's files, and the provider's
  rename onto an existing name suffixes it (`rec (1).json`) instead of
  replacing, so `atomic_write` has no equivalent there. Record replacement
  is a decision owed before the trait is designed.
- **Open library issues**: #778 (PR #777's deferrals; items 2-4 left, item 1
  fixed above), #762 (a non-UTF-8 library JATS, Python serves it, Rust
  refuses; the #766 check inherits the gap), #755 (items 1, 4 and 6's noise;
  item 2 fixed above except its DOI-only example, the known miss).
- **Left open on purpose**: separate processes of one installation writing one
  record (out of scope; an app has one process per installation).

## Earlier: bioRxiv/medRxiv `/details` (#341, PR #760)

In `sync(sources=None)`; one row per DOI, newest by `version`.
**`DETAILS_SETTLE_DAYS` = 7 is a bound; measuring it is #759.** Full-text tests script `content`, not `json()`.

## Release 0.13.0 / Rust crate 0.4.0 (released 2026-11-10)

PR #736, on PyPI and crates.io; its downstream cost is the CHANGELOG's
`[0.13.0]` *Changed — breaking*. Left open past it: #694, #495, #722, #733,
#734, #730/#731, #716, #718, #725, the PDF path's #605, #623, #628, and
**Mistral's default** (`mistral-large-latest` 403s on the probed key;
re-probe with a paid-tier key). Whether a misreported PICO part's confidence
lifts `overall_confidence` is the maintainer's to revisit
(`docs/DECISIONS.md`). The title corpus's next top-up bumps
`ROW_DEFINITIONS_VERSION` (its `median_font_size` rows are line medians).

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

- **Version 0.14.0, tagged and released on GitHub, its PyPI upload at the
  `pypi` gate**; 0.13.0 is on PyPI (released 2026-11-10; 0.12.0 on 2026-10-31). The version lives
  in **five** places — `pyproject.toml`, `bmlib/__init__.py`, the README
  version line, `CLAUDE.md`'s header, `docs/manual/index.md`'s header line —
  and all five agree; only `bmlib/__init__.py` is guarded by anything but this
  list.
- **What each release shipped is in `CHANGELOG.md`** — do not re-narrate it
  here. 0.6.0, 0.7.0 and 0.8.0 each moved stored values, none behind a flag;
  **0.9.0 moves nothing stored**; **0.9.1 moves stored full text** (#79);
  **0.10.0 moves nothing stored but re-fetches the whole sync window once**
  (#95); **0.11.0 moves stored values broadly** (see above); **0.12.0 re-renders cached full text by itself** (`RENDERER_VERSION` 7) and moves OpenAlex `pmcid` and extractor `study_type` (its CHANGELOG summary); **0.13.0 makes stored PDF and Markdown canonical texts stale** (pdf-7, markdown-2) and keeps the full-text cache; **0.14.0 makes nothing stored stale** and labels bioRxiv and
  medRxiv full-text sources with their version on a re-fetch. The two questions are independent, and a downstream reading only the
  number must still read this list.
- **Tests on `fix/europepmc-query-ledger-793`** (2026-12-05, PostgreSQL 18
  required): Python 11,454 passed + 24 skipped; ruff 0.15.20, ruff format and
  mypy clean; the Rust oracle 46 of 46 clean; Rust `cargo test -p bmlib`
  1,983 passed, `postgres_live` 15 passed, clippy (default, `postgres` and
  `--no-default-features`), `cargo doc` and `cargo fmt --check` clean.
  At the release (2026-11-17) the release gates were rehearsed: `uv build`,
  `twine check --strict`, `py.typed` in the wheel, and 126 of 126 modules
  imported, one fresh interpreter each, in a core-only venv. On `main` before
  the release PR, `-p bmlib --no-default-features` passed 1,464 and clippy was
  clean. Other recipes: `postgres_live.rs` with
  `BMLIB_PG_TESTS=1 BMLIB_PG_PORT=5532 BMLIB_PG_USER=postgres`;
  `--features embed` and the embedder's live tests need `BMLIB_EMBED_MODEL`
  (the GGUFs are in `~/.cache/bmlib/models/`; the Python live tests need
  `.[all,dev,embed]`). Measure `main` with `pytest --collect-only` and never
  subtract from a previous handover's number. The default skips are the
  PostgreSQL parameterisations, a PostgreSQL-only schema test, three non-UTF-8
  name tests (APFS) and `test_pymupdf_requires_dependency`.
- **Run the PostgreSQL half locally — it finds real bugs**: `BMLIB_TEST_POSTGRESQL_DSN="host=localhost
  port=5532 dbname=bmlib_test user=postgres" BMLIB_REQUIRE_POSTGRESQL=1` (v18; v16 on 5432 is CI's).
- **Documentation is kept current; treat drift as a regression.** The
  `unreleased` markers in `docs/manual/` and `ROADMAP.md` are promoted at
  release; 0.11.0 promoted all 354, 0.12.0 all 189, 0.13.0 206 and 0.14.0 76 (rewriting the `#…-unreleased` anchor links to `#…-0120` with them), and new ones are written bare again
  (`*(unreleased)*`). Grep case-insensitively for the bare word, since the markers take
  several spellings, and reword a *prose* use ("is itself unreleased") rather
  than promote it. Write the marker bare, never with a guessed version, and leave the ones in
  `docs/superpowers/plans/` alone.
- **`main` is protected by the `protect_main` ruleset**: no deletion, no
  non-fast-forward push, CodeQL code scanning plus code quality required to
  merge. CodeQL comes from GitHub's *default setup* (no workflow file), ignores
  a PR's `reopened` action, and does not constrain the merge strategy (#78).

## Next up

### Open GitHub issues

**126 open once this PR merges** (2026-12-05; #793 closes with it):
the Rust port's **#831** (`sync_source`'s unchecked ledger name, above),
Europe PMC's **#792** (PR #790's review, above),
the library's #755, #762 and **#778** (PR #777's review follow-ups, above),
**#776** (PR #775's MECA follow-ups) and **#759** (measure the `/details`
settle period) are the newest; #734, #733, #731, #730, #726, #725, #722, #718,
#716 and #694 come before them; #577 stays open for its point 3, which PR #696
left open (`gh issue list --state open --limit 400 --json number`,
2026-11-17). #651 is #632's residual; #556–#734 are not yet sorted into the
lists below. **PR #615's review filed** **#617** (both halves done, PRs #620
and #692) and #618 (a part not reported may now have a blank description;
fixed with #577 in PR #696, the maintainer's call of 2026-11-07). **#623**
(pdf-4's review residuals: indent misses, a numbered quantity read as a
subsection, the Rust failed-`/Title` test), **#605** (whether a truncated page
is more than a warning; the maintainer's call) and **#595** (`render_html`'s
weaker furniture rule; measure the move by diffing before choosing) and
**#628**'s remaining causes are the PDF path's open work. **#528** and
**#529** are PR #526's review's, both `find_passage` decisions: a superscript
digit makes different numbers match exactly (`10³` vs `103`), and a quote
whose seeds are all too common is rejected at 0.0. **#537** is #507's Rust/FFI
half (refusing a non-ISO evidence date needs `retraction_status` to return a
`Result`, an app API change); **#520** is the Rust store's import, which owes
#522's nature rule too. **Five more filed on 2026-10-17 are in no list below
yet**: the FFI spike's #491, #492, #493 and #496; and the Rust reader's #495
(per-element recursion aborts on deep nesting). They are: the Rust audit's
#314 (a decision), the Rust side's #332, **#467** (follow #463's port parity),
**#468** (follow #227), **#471** (follow #470), **#476** (follow #474),
**#483** (follow #475), #409 (follow #406), #411 (follow #407), #416 (follow
#413/#415), #421 (follow #414), #426 (follow #423), #432 (follow #425/#429;
now also #145's five Python-only fixtures) and #436 (follow #172), and the
Python list: #92, #94, #128, #137, #142, #143, #144, #150, #154, #156, #157,
#173, #174, #175, #177, #178, #179, #197, #201, #204, #207, #209, #212, #222,
#233, #235, #240, #242, #244, #245, #247, #249, #251, #252, #253, #260, #273,
#275, #278, #279, #281, #282, #283, #286, #287, #288, #290, #291, #342, #465
(three local transport classes stay `transport-`; a decision), **#480**
(render affiliations in the cached HTML? a decision), **#481** (strip an
affiliation's trailing `;`/`,`? a decision), and — **not filed**, open by
decision since PR #479 and recorded only in `docs/DECISIONS.md` — whether a
malformed `pmc_id` should WARN rather than DEBUG (#304's level), #456 (a Rust
regex-engine error still yields a determinate answer; a design decision), #451
(label the phrase-search strata's protocols and phase-specific trials, a
decision), #454 (full-text study typing reads a cited trial; a design
question), #393 (an element-only citation whose text sits only in unread
children renders blank), #396 (those children's text reaches no field and no
counter), #419 and #420 (PR #418's review: count a replaced first page, count
a partly tagged `<string-name>`'s bare text — both "count it?" decisions),
#424 (#224's WARNING calls a citation note's `<p>` missing; measured 0), #430
(a `<collab>`'s directly held `<email>`/`<ext-link>`/`<on-behalf-of>` welds
into its name; a per-element decision), #431 (a `contrib-type="collab"`
contributor, a consortium or its members, is not an author; a role decision),
#434 (a cited roster's members become cited authors ahead of the group, and
the `citation` string carries one spelling of a member and not the other),
#435 (a double space where a roster sits mid-name), **#439** (an element-only
citation printed in prose — every one an eLife dataset citation — is counted
but its DOI reaches no field; a decision), #441 (a `<citation-alternatives>`
group of two typeset renditions prints both) and #442 (an element-only
citation inside a related work in prose prints its fields run together;
invalid JATS), both decisions from PR #440's review. Re-count against `gh`.

**Presentation decisions left**: **#279**, the half #231 could not reach —
front matter rarely deposits a heading (`<author-notes>` 25 of 2,444 served
blocks), so its prose still renders under `<h2>Abstract</h2>` in **2,899
served and 43,282 archive** articles. It needs a *rendering* answer, and the obvious one (closing
the abstract in `_build_html`) moves `html_content` for every article carrying
an abstract rather than only the affected ones. **#281** is the same kind of
question for the bibliography: a `<ref-list>`'s own heading reaches nothing
and a fixed *References* is printed. **#282** and **#240** are one *nesting*
decision — an umbrella heading shadowed by an inner container's, and a
sectioned container's heading (206 served / 1,691 archive, still dropped
uncounted, `<fn-group>` 85-87% of it) — and may want deciding together.
**#283** is a heading-*content* question beside them: an `<xref>` inside a
`<sec>` title reaches the cached `<h2>` as literal Markdown (`fig`/`table`, 51
xrefs) or a welded footnote marker — 134 titles in 51 of 8,118 served
articles, older than #231, 0 among the container headings it recovers.

**Wrong values left**: in the reference arms, **#419** and **#420**, each a
"count it?" decision. In names, **#430** (19 archive `<collab>` children)
and **#431** (a role decision, 644 contributors in 12 archive articles).
**#273** is a decision rather than a wrong value: which *publication* date
`year` should be, the electronic one or the issue's, sized at 255 of 8,118
served and 742 of 97,909 archive articles for the first and 364 / 2,566 for
the second. **#275** is the one *silent* wrong value left — four single slots
set at a start tag and cleared at the matching close, so a nested element
defeats them with the accept branch firing; 0 instances in the four artifacts,
so it pins a direction.
**The funding field's leftovers** (#257 and #284 are done, PRs #285 and
#289): **#288**, an award's `<principal-award-recipient>` (968 served / 9,445
archive articles), needs a shape decision, and `<award-name>` and
`<issue-sponsor>` ride on it. **#260** (`<custom-meta>` statements,
`<subtitle>`) is the largest front-matter loss left. Four more measure **0 on
both artifacts** and are prospective: **#286** (an `<index-term>`'s `<term>`
counted as a definition drop), **#287** (a statement's own `<fn>` detached
into front matter), **#290** (two `<institution-wrap>` welded into one
invented funder, which wants the wrap to become the funder unit) and **#291**
(two spellings of a Funder Registry id; the property is deferred to the first
consumer).

**What still loses content the document carries**: **#439** (an eLife
dataset citation in a data-availability `<p>`, counted since #391 but
printed nowhere: 455 archive / 66 served). **#253** (a `<floats-group>`'s `<boxed-text>` panel reaches nothing —
925 runs in 192 archive articles — and its `<sec>` is an empty heading after the
body; a position decision). **#249** (an exhibit's second-language caption;
its latent abstract-erasing half is done with #266). **#242** (`<inline-graphic>` has no handler). **#251**
(declined metadata that is real content) and **#252** (a nested block
reordering a caption or abstract string). **#240** (a sectioned `<fn-group>`'s
heading, dropped uncounted), **#244** (a `<graphic>` owned by neither an
exhibit nor its footnote matter), **#233** (a formula merged into a dropped
`<p>` — narrowed by #230 to floats and `<floats-group>`), **#150** (a note-only
`<ref>` as an empty `<li>` — re-measure on the two artifacts first), **#235**'s
`<sec>` half, **#128** (all 13,624 hrefs measured use `xlink`, so downgrade it
rather than shut it), and **#175** (a formula deposited as an image). **#137 is
measured and larger than its title suggests** — every supplementary-material
and media legend reaches the prose without its title, in between 8.7% and about
40% of served articles — so it is a presentation decision about a big
population. **#245** and **#247** are the `<array>` pair. Every one is a
decision rather than effort.

**Measured-empty, want closing rather than building**: #204 and #207 (0 of
124). **#212** is why `sample_api_failures.py` exits 1 on a clean run.
**Instrument-side leavings**: #222, #197 (which members are transient), #201,
#179.

**JATS contributor and reference half**: #142, #143, #144. Formula family: #178 (the open
question), #177 (a float shape measuring 0), #174 (MathML flattening), #173
(a figure's `alt` duplicating its `figcaption`). **#154, #156 and #157 are one job, the
funder corpus** — any session extending a funder list owes #154 first.
#292's leftover, the ROADMAP's brand-layer
row, owes #154 too. **#94 and #92** may not be tightened without their
samplers.

**The instrument debt is real**: most sessions measure from scratch scripts
(the two-checkout comparator, the instrumented `_JATSHandler`,
#458's record/replay harness). The extractor draw has a committed one since #368;
#453 used it (record-level texts cached in a scratch directory for the
counterfactuals, since the corpus holds hashes only).

### Worth doing, not yet an issue

- Widen bmlibrarian's `<0.6.0` pin; wire in the segmenter and extractors (abstracts only, until #454); feed the stored grants to `transparency/` (moves stored values).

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
