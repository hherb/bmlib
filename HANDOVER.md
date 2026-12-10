# HANDOVER — bmlib development

_Last updated: 2026-12-10 (**#872; branch
`fix/transparency-id-fold-872`**). **0.14.0 is tagged
and released on GitHub** (`v0.14.0` on `e7b7c98a`, PR #801); `release.yml`
run 44306259452 **still waits at the `pypi` gate for the maintainer**
(checked 2026-12-10), so PyPI still serves 0.13.0. **Crate 0.5.0 is not yet
on crates.io** (it serves 0.4.0, checked 2026-12-10): publish it once PyPI
has 0.14.0, from a clean worktree of `e7b7c98a` (`HANDOVER_RUST.md`,
*Publishing to crates.io*: remake the token link first, remove it after)._

## This branch: #872, an ID named in two spellings is one entry

`read_transparency_reply`, both languages: an accepted registry ID equal
to an earlier one by `registry_ids`' `normalise` is folded into it, the
first spelling kept with both quote lists (each span once). Shared fixture
cases `folded_ids`, `folded_results` (every result of the later spelling
added), `folded_prefix_words` (PROSPERO and EudraCT words in either order,
and two IDs that must not fold) and `refused_not_folded`, added by the
pre-merge review: the first case alone let a fold that lost the later
spelling's citations, contradicted quotes or not-found quotes pass in both
languages. The issue's two smaller points (a refused ID that `normalise`
equates; a kept ID not checked against its quote) need a call and are
#876. StudyAnalyzer's Transparency tab is the consumer.

## Merged on 2026-12-10: #867 and #869 (PR #870)

`bmlib.quality.registry_ids`, both languages: an OSF ID in capitals is found
(578 in the 97,909-article PMC package, where no other reading moves), an EU
CT number under the EudraCT word is read whole (3 articles there; the issue
had found none), and ANZCTR's `p` on a model-named ID is accepted and equals
the text's ID. Rust reads U+001C to U+001F as white space, as Python does.
What reads as a missed simplification is in DECISIONS (*quality*, #867).
**Left by #860's review**: #868 (a `<break/>` welds the words beside it;
PR #875 open). **Left by PR #870's review**: #871 (an EU CT number with and
without its last two digits is two IDs, though the digits only count
resubmissions of one trial; **the maintainer's call**: a model naming
`2023-507370-41` for a text's `EudraCT 2023-507370-41-00` has the text's
ID listed as unnamed).

## Merged on 2026-12-09 and 12-10

_Last updated: 2026-12-10 (**#868 and #874; branch `fix/jats-break-868`**). **0.14.0
is tagged and released on GitHub** (`v0.14.0` on `e7b7c98a`, PR #801);
`release.yml` run 44306259452 **still waits at the `pypi` gate for the
maintainer** (checked 2026-12-10), so PyPI still serves 0.13.0. **Crate 0.5.0
is not yet on crates.io** (it serves 0.4.0, checked 2026-12-10): publish it
once PyPI has 0.14.0, from a clean worktree of `e7b7c98a` (`HANDOVER_RUST.md`,
*Publishing to crates.io*: remake the token link first, remove it after)._

## This branch: #868 and #874, a `<break/>` is white space unless a word goes on

`bmlib.fulltext.jats_parser` and Rust's `jats_reader` (PR #875): the reader
had no arm for `<break/>`, so the words beside a line break were joined
(`RecruitingNCT04248998`). It is now one space. A word broken after a hyphen
or a slash goes on (`anti-<break/>inflammatory` stays `anti-inflammatory`),
and the minus sign on a marker keeps its space (`ER-<break/>42` beside an
`ER+`, `D+/R-<break/>(n = 151)`): a table cell is handed a mark and decides
when its table ends. Diffed against `main`, 1,054 of 8,118 served, 18,909 of
97,909 archive and 2,202 of 55,543 back-file articles move, nearly all in
table cells, every move spaces added. `RENDERER_VERSION` is 9 and the
canonical text `jats-3`, so cached full texts re-render and stored canonical
texts re-derive. What reads as an oversight, what the sign rule misses and
what it costs are in DECISIONS (*fulltext*, #868, #874).

- **Found here, filed**: #873 (a table row wider than its table's first row
  is cut from `html_content`, in 22 served and 201 archive articles), #877
  (**the next thing of this kind**: paragraphs or list items inside one
  table cell are joined with nothing between them, `(40%)2 CNO`, 69,427
  cells in 5,742 archive articles) and #879 (every element end normalises
  the whole open buffer, so 8,000 empty elements in one `<p>` take 6 s;
  synthetic; the pre-merge review added that the #874 rule's read of the
  buffer outside a cell triples it, 25.6 s against 8.7 s, issue comment).
- **Pre-merge review**: no Python/Rust divergence over 318 differential
  documents. It added tests for the word-character ranges' edges (`²`, `µ`,
  `÷`, `À`, a full-width parenthesis), for white space other than U+0020
  before a hyphen, and for the two outside-cell readings DECISIONS names,
  in both languages, and it corrected the wording of the docs. Other
  dashes before a break keep the space (none in the archive package):
  DECISIONS.
- **Owed downstream**: bmlibrarian_lite's Swift parser has no arm for
  `<break/>` either (read, not run): hherb/bmlibrarian_lite#855. It needs
  the hyphen and marker rules too.

## Merged 2026-12-07 to 12-10

- **#867 and #869** (PR #870): an OSF ID in capitals, an EU CT number under
  the EudraCT word and ANZCTR's `p` are read (`registry_ids`, DECISIONS,
  *quality*, #867). **Left by its review**: #871 (an EU CT number with and
  without its last two digits is two IDs, though they name one trial; **the
  maintainer's to weigh**) and #872 (the reply reader keeps an ID the model
  names in two spellings twice).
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
  #833's days (2026-12-13, 12-20, 2027-01-05), about fifteen minutes a
  run, **at several times of day**, and read `--summary`. Its ages run from
  midnight UTC at the day's end; `sync()` counts a day over at age 0.5, and a
  day is final from the first fetch at age 0.5 + `DETAILS_SETTLE_DAYS`, so the
  summary's change and tally count only from age 0.5. Then set
  `DETAILS_SETTLE_DAYS` (7, a bound) to the plateau's age less 0.5, plus a
  margin, in both languages; #759 is then done.
- **Runs 1-5** (2026-12-07 08:10 to 12-09 12:58 UTC; corpus
  `tests/data/biorxiv_details_day_counts.json`): of 37 days per server counted
  twice from age 0.5 **none changed**; run 5 read 2026-12-08 at age 0.5 (299
  and 125). **Next**: 12-13 and 12-20, one of them near 12:00 UTC.

## Left open by #838 (PR #839) and #830 (PR #840), both merged

- **Owed downstream (StudyAnalyzer, on re-pinning)**: its plan 4a and
  DECISIONS list "a run's `appraisal` and an appraisal's `paired_runs` are
  not cross-checked" as a known limit, which #829 and #838 remove;
  `appraisal_export.rs:231` builds `AppraisalFile { format_version, .. }`
  and must drop `format` and `format_version`; any `.message`, `.path` or
  `.reason` on `AppraisalFileError` becomes `to_string()`, `path()`,
  `reason()`.

## Left open by #792 (PR #834, merged)

- **Owed, #833: run `scripts/sample_europepmc_days.py` on 2026-12-13, 12-20
  and 2027-01-05** (about twenty minutes each) and add its growth-after-age-4
  tally to #858. Run 4 (2026-12-09) showed raising the constant cannot help;
  do not raise it without the maintainer's answer on #858.
- **Next:** #858's design answer; the later sampler runs; StudyAnalyzer re-pins
  on #817/#820/#821 and writes plan 2 (the Evidence weight tab); otherwise the
  maintainer's pick from *Next up*.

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
  row that agrees with it. Papers already merged away stay merged.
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
- **Left open on purpose**: separate processes of one installation writing one
  record (out of scope; an app has one process per installation).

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
- **Tests on `fix/jats-break-868`** (2026-12-10, PostgreSQL 18 required):
  Python 12,054 passed + 23 skipped (environmental); Rust workspace 2,090
  passed, clippy `-D warnings` clean; the oracle 46 of 46 clean; ruff
  0.15.20, mypy clean.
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

**132 open** (2026-12-10, `gh issue list --state open --limit 400
--json number`; 131 once this branch's PR merges, #872 with it). The
newest are #879, #877, #874 and #873 (JATS, from PR #875's work, which
fixes #874 with #868), #876, #871 and #868 (above), #865, #861, #862 and #858 (above), #833, #776, #759 and #755 (above); #556–#734 are not yet sorted into the lists
below, and #577 stays open for its point 3. #651 is #632's residual. **#623**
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
