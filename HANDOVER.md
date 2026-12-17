# HANDOVER — bmlib development

_Last updated: 2026-12-17 (**#885, PR #916; the pre-release review before
it**). **0.14.0 is on PyPI** (checked 2026-12-16) and
tagged `v0.14.0` on `e7b7c98a`. **Owed, the maintainer's: publish crate 0.5.0**
(crates.io serves 0.4.0, checked 2026-12-16), from a clean worktree of
`e7b7c98a` (`HANDOVER_RUST.md`, *Publishing to crates.io*: remake the token
link first, remove it after), or decide to go straight to 0.6.0._

## PR #916 (open): #885, a cell that spans rows is read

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

**Its eleven PRs merged on 2026-12-17**, and `main` is merged into PR #916's
branch (three conflicts, all in the changelogs and this file; no entry lost):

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

**Filed and open, each a decision or blocked** (the review's should-fix
findings that have no PR):

- **#905** A small table can render to tens of megabytes: rows are padded to
  the widest row. The review called it new with #873 and proposed a width cap;
  both were wrong. **0.14.0 does the same** when the wide row comes first, and
  a cap at `_MAX_COLSPAN` still gives 24 MB. **PR #916 answers it** with a
  padding budget of 100,000 empty cells: the issue's three documents render to
  under 80,000 characters there. Close it when #916 merges.
- **#906** `Rob2Digests` kept a digest whose condensation lost a batch, so a
  retry sent nothing. **Answered on the branch `fix/partial-digest-906`** (the
  maintainer's choice, 2026-12-17): the agents that go through
  `_condense_once` (RoB 2, design, outcome, transparency) refuse a `PARTIAL`
  digest. PICO keeps one with its status and note, and PRISMA already refused
  any status but `COMPLETED` (DECISIONS).
- **#907** Python's appraisal reader takes 453 MB to refuse a 60 KB file (a
  path string per child). PR #895, which changed the same file, has merged, so
  it can start.
- **#908** Registry IDs: no IRCT or jRCT, and `NCT 05167019` as printed was
  refused. **Answered on the branch `fix/registry-ids-908`** (the
  maintainer's choice, 2026-12-17): both registries, a wider JPRN, an ID
  found with one white space between its registry's letters and its number,
  and `is_registry_id` closing up one white space between a letter and a
  digit. The maintainer agreed to the space for `NCT`; the other nine
  registries were added on the corpus's figures and are a commit of their
  own (DECISIONS). #871 (EU CT numbers) is not answered by it and stays open.
- **#909** `TransparencyAgent.recheck` refuses an empty digest though the
  condense prompt asks for nothing where the statement is absent. **The
  maintainer's call**: `not_reported`, or an error kind of its own.
- **#910** PRISMA: one unreadable judgement discards a whole part (proposed:
  that item `missing`, with a WARNING), and a one-character quote backs any
  claim (a floor, or the limit stated).
- **#911** Names that freeze with the release: PRISMA's `Judgement` shares its
  name with RoB 2's; the FFI's `Export*` types are unprefixed (#496).
- **#912**'s fifth rule: no appraisal fixture case has two outcomes. PR #895
  has merged, so it can start.
- **#913** Most of bmlib's own exception classes cannot be pickled
  (`Rob2RunError`, `ProposalError`, most of `bmlib.library`'s); found while
  fixing `PartsError`. Not a blocker.

**Smaller, about twenty, none filed**: a quadratic appraisal read (111 s at
41 MB), a 1-second stop delay in the full-text agents, a Rust panic on a
hand-edited ledger date, 0.14.0's `europepmc` ledger rows orphaned without a
report note, wording differences between Python's and Rust's errors, two
manual examples that do not run.

**For the release PR**: both languages break, so 0.15.0 and crate 0.6.0. Six
version places (Rust's `BMLIB_VERSION` and its oracle corpus among them), about
93 "unreleased" markers outside the changelogs, and Unreleased's two Added and
two Fixed headings to merge. The day samplers for #833 and #759 are due on
2026-12-20 and 2027-01-05; until then the settle constants are bounds, and the
notes must not call them measured. #871, #865 and #861 are open on unreleased
surface.

**Not checked by the review**: Windows and Linux branches of `library/`, a live
model, an iCloud folder, the crate's publish rehearsal, and code unchanged
since 0.14.0 beyond where the new code calls it.

## Merged 2026-12-16: #858, a settled Europe PMC day is fetched again as it ages (PR #887)

The maintainer's call of 2026-12-16 (design
`docs/superpowers/specs/2026-12-16-europepmc-recheck-design.md`, DECISIONS
*publications*): `SourceDescriptor.recheck_age_percent`, 50 for `europepmc`,
re-offers a settled day whatever the window each time it is half as old again
as at its last fetch. Both languages, thirteen shared oracle cases, no schema change.
**Breaking in Rust**: the descriptor's literal, `days_needing_fetch`'s last
argument, `SettleDaysError`'s two new variants.
**Owed downstream (BMLibrarian, on re-pinning)**: nothing to call, but its topic
update runs in rounds, newest first, and bmlib offers the due older days to the
*first* round, which was meant to be quick; its report's `days` counts them.

## Merged 2026-12-16: #883, many markers in one `<aff>` are read once (PR #884)

Python's `_affiliation_is_blank_so_far` and `_file_affiliation`, and Rust's
twins: a `<sup>` re-read its whole segment, and a `<target>`'s segment was
held against every cut. Two shapes the issue did not list (runs of leading
markers, an `<xref>` before them) were quadratic too. Diffed against `main`,
no article of either corpus moves, so the digests are re-pinned without a
bump. It also carried the day samplers' 2026-12-15 runs (below).

## Merged 2026-12-16: #873, the `<table>`s of one `<table-wrap>` are panels (PR #886)

Rows wider than a table's first rows were cut from `html_content`, and the
panels of one table were pooled, all headers before all rows. Each panel is now
a `<table>` of its own, no cell with text cut; a later panel's header rows
stand in `body_rows`, above their rows (the maintainer's decision: no API
break). `RENDERER_VERSION` 11, `jats-5`: DECISIONS, *fulltext*. **The
maintainer may weigh**: a later panel without a header (53 in 31 archive
articles) no longer stands under the first one's, though some are that table
continued. **Its notes were lost once**: merging `main` into #858's branch
dropped this entry from both CHANGELOGs and from here; after resolving a
CHANGELOG conflict, check that both sides' entries are still there.

**#885**, found there, is PR #916 (above).

## Merged 2026-12-10 to 12-16 (PRs #870, #875, #878, #880, #881, #882, #884)

- **#873** (PR #886, above) and **#883** (PR #884): the markers of one `<aff>`
  are read once.
- **#876** (PR #882): `RegistryId.id_in_quotes()` says whether a located quote
  prints the ID. **Owed downstream**: StudyAnalyzer re-pins and marks one that
  is not in its quote in the Transparency tab.
- **#879** (PR #881): empty elements no longer re-read their parent's buffer;
  the marker check is still one scan per break (`shortcut:` in `_prints_signed`).
- **#868 and #874** (PR #875) and **#877** (PR #880, a cell's blocks parted):
  DECISIONS, *fulltext*. **Owed downstream**: bmlibrarian_lite's Swift parser
  has none of these rules (hherb/bmlibrarian_lite#855), nor #873's (its issue 856).
- **#872** (PR #878): an ID the model names in two spellings is one entry.
- **#867 and #869** (PR #870): three printed forms of a registry ID are read.
  **The maintainer's call**: #871 (an EU CT number with and without its last
  two digits is two IDs, though they name one trial, so a model naming
  `2023-507370-41` for a text's `EudraCT 2023-507370-41-00` has the text's ID
  listed as unnamed).

## Merged 2026-12-07 to 12-09

- **#860** (PR #866): a registry ID is refused when the same kind of ASCII
  character runs on past it, **not at a word boundary** (DECISIONS,
  *quality*). **The maintainer may weigh the cost**: 54 IDs in the PMC
  package, a superscript reference number set against them, are not found.
- **#755 item 4** (PR #864, review decisions in #865) and **the transparency
  agent** (PR #863; `transparency_agent`, `transparency_models`,
  `registry_ids`, both languages; left by its review: #861, #862).
- **#855** (PR #856), **#778 items 2-4** (PR #854): `stray_folder` and
  `special_file`, **breaking** for Rust's `Problem` and the FFI's
  `LibraryProblem`. Windows still follows a swapped-in link (`shortcut:`).
- **The Retraction Watch export in a library** (PR #852): **owed**,
  bmlibrarian_lite reads and writes the shared copy. **#762** (PR #848):
  both languages read exactly expat's six encodings; `transparency/` still
  decodes Europe PMC bodies by HTTP charset (#467); left open: #843, #844.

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
- **Tests on `fix/jats-rowspan-885` with `main` at `8f5c127f` merged in**
  (2026-12-17, PostgreSQL 18 required): Python 12,310 passed + 23 skipped
  (environmental); Rust workspace 2,112 passed, clippy `-D warnings`
  clean; the oracle 46 of 46 clean; ruff 0.15.20, mypy clean.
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

**134 open** on 2026-12-17
(`gh issue list --state open --limit 500 --json number`). The newest are #888
to #913 (the review's issues, above; its PRs share the range), #885
(JATS, above), #871 (above), #865, #861 and #862 (above), #833, #776, #759 and
#755 (above); #556–#734 are not yet sorted into
the lists below, and #577 stays open for its point 3. #651 is #632's residual.
**#623** (pdf-4's review residuals: indent misses, a numbered quantity read as a
subsection, the Rust failed-`/Title` test), **#605** (whether a truncated page
is more than a warning; the maintainer's call) and **#595** (`render_html`'s
weaker furniture rule; measure the move by diffing before choosing) and
**#628**'s remaining causes are the PDF path's open work. **#528** and **#529**
are PR #526's review's, both `find_passage` decisions: a superscript digit makes
different numbers match exactly (`10³` vs `103`), and a quote whose seeds are
all too common is rejected at 0.0. **#537** is #507's Rust/FFI half (refusing a
non-ISO evidence date needs `retraction_status` to return a `Result`, an app API
change); **#520** is the Rust store's import, which owes #522's nature rule too.
**Five more filed on 2026-10-17 are in no list below yet**: the FFI spike's
#491, #492, #493 and #496; and the Rust reader's #495 (per-element recursion
aborts on deep nesting). They are: the Rust audit's #314 (a decision), the Rust
side's #332, **#467** (follow #463's port parity), **#468** (follow #227),
**#471** (follow #470), **#476** (follow #474), **#483** (follow #475), #409
(follow #406), #411 (follow #407), #416 (follow #413/#415), #421 (follow #414),
#426 (follow #423), #432 (follow #425/#429; now also #145's five Python-only
fixtures) and #436 (follow #172), and the Python list: #92, #94, #128, #137,
#142, #143, #144, #150, #154, #156, #157, #173, #174, #175, #177, #178, #179,
#197, #201, #204, #207, #209, #212, #222, #233, #235, #240, #242, #244, #245,
#247, #249, #251, #252, #253, #260, #273, #275, #278, #279, #281, #282, #283,
#286, #287, #288, #290, #291, #342, #465 (three local transport classes stay
`transport-`; a decision), **#480** (render affiliations in the cached HTML? a
decision), **#481** (strip an affiliation's trailing `;`/`,`? a decision), and —
**not filed**, open by decision since PR #479 and recorded only in
`docs/DECISIONS.md` — whether a malformed `pmc_id` should WARN rather than DEBUG
(#304's level), #456 (a Rust regex-engine error still yields a determinate
answer; a design decision), #451 (label the phrase-search strata's protocols and
phase-specific trials, a decision), #454 (full-text study typing reads a cited
trial; a design question), #393 (an element-only citation whose text sits only
in unread children renders blank), #396 (those children's text reaches no field
and no counter), #419 and #420 (PR #418's review: count a replaced first page,
count a partly tagged `<string-name>`'s bare text — both "count it?" decisions),
#424 (#224's WARNING calls a citation note's `<p>` missing; measured 0), #430 (a
`<collab>`'s directly held `<email>`/`<ext-link>`/`<on-behalf-of>` welds into
its name; a per-element decision), #431 (a `contrib-type="collab"` contributor,
a consortium or its members, is not an author; a role decision), #434 (a cited
roster's members become cited authors ahead of the group, and the `citation`
string carries one spelling of a member and not the other), #435 (a double space
where a roster sits mid-name), **#439** (an element-only citation printed in
prose — every one an eLife dataset citation — is counted but its DOI reaches no
field; a decision), #441 (a `<citation-alternatives>` group of two typeset
renditions prints both) and #442 (an element-only citation inside a related work
in prose prints its fields run together; invalid JATS), both decisions from PR
#440's review. Re-count against `gh`.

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
