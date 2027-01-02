# HANDOVER — bmlib development

_Last updated: 2027-01-02 (**0.16.0 is on PyPI and tagged `v0.16.0`, crate 0.7.0 on
crates.io**, both from `5bb6a6f0`)._

**StudyAnalyzer pins `7212a9cb` (PR #998, read 2027-01-01)**, so it has every PR up
to there; what it still owes below is the work a pin does not do.

## OpenAI after 2027-01-14 (#999, #730)

OpenAI ends `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` that day, and 0.15.1
can talk to none of their successors, nor can crate 0.6.0 unless the app adds them to
`reasoning_model_prefixes`.

- **Released in 0.16.0.** The Swift and Android files are on the GitHub release, the
  packages not published: they need the maintainer's set-up (below, *bmlib-ffi as
  packages*), then `gh workflow run release-ffi.yml --ref v0.16.0`. The run made
  both environments itself, **`maven-central` without a required reviewer**.
- **The OpenAI account had no credits left** on 2027-01-02: top up before a live run.
- **The default was measured** (2027-01-02, `spikes/openai-models/FINDINGS.md`):
  on 48 trials `gpt-6-luna` was not beaten by `gpt-6.1-terra` or `gpt-6.2-sol`.
  **To watch**: its longest PICO replies were 3,031 and 3,318 tokens, of a ceiling
  of 4,096.
- **Owed downstream**: re-pin before that day. An app that stores `gpt-4o` as its
  user's choice moves it to another model. bmlibrarian_lite's phone apps build
  their own requests (hherb/bmlibrarian_lite#865).
- After 2027-01-14: drop the `gpt-4o` rows from both price tables and
  `gpt-4o-mini` from both context-window tables.

## What a call costs (#996, #733)

Both languages; the manual's *What a call costs*, DECISIONS *llm — what a call
costs*. An app calls `refresh_prices(provider, path)` and gets that provider's
prices from OpenRouter; an unknown price is `None`, never a guess.

- **Owed by the maintainer**, and no longer before a release (the call of
  2027-01-02): ask OpenRouter whether apps may read its list. Its terms forbid
  automated tools "to scrape or copy any information on the Site or the
  Services"; the address is its documented, public API. Without a yes, the
  built-in prices still work.
- **Before each release**: run `scripts/check_llm_prices.py` (it agreed on
  2027-01-01) and settle a difference on the provider's own page.
- **Not measured**: Mistral's usage counts (the key answers 402), and whether
  Anthropic's prices hold for its regional addresses.
- **Owed downstream**, at the next re-pin: call `refresh_prices` once when a key
  is saved and once at each start, off the UI thread, with a path; read
  `unpriced_calls` beside every total; take a cost that may be `None`. Costs
  stored before were guesses for any model not in the old tables.
- **Small leftovers of the review**: #1000.

## The embedder's memory (#990)

Rust caps a batch at 512 tokens (`MAX_BATCH_TOKENS`); Python instead needs
llama-cpp-python 0.3.37, whose llama.cpp has the cause fixed. **When the
`llama-cpp-2` pin moves** to a llama.cpp with that fix (`output_reserve`:
`has_logits` is no longer always true; 0.1.161 lacks it), measure whether the cap
is still worth having.

## A quote passed over many times (#972; PR #978, by Anand0295)

Both languages, `CONTRADICTION_RULES_VERSION` 9; the rule and its measurement are
in DECISIONS (*A seed inside a place passed over does not vote*). **For the
maintainer to confirm**: below a threshold of about 0.85 a clean place directly
beside an occurrence passed over can be lost, which rejects. **Left open**: 64
repeats and more (#529).

## DeepSeek thinks, and its default is `deepseek-flash` (#995)

Both languages. The maintainer's calls of 2027-01-01: the default model, and
thinking at effort `high`, which is what DeepSeek does when nothing is sent, by
the spike in `spikes/deepseek-thinking/FINDINGS.md`. Since #731 (PR #993, by
Anand0295) `honours_temperature` is `False` for all of them but `deepseek-chat`.
**Left open**: it reads the model's name alone, so with `think=False`, where
DeepSeek does not say the temperature is ignored, a truncated reply at
temperature 0 is retried, perhaps for nothing. **Not measured**: PRISMA,
transparency, RoB 2 D5 and `deepseek-v4-pro`. **Owed downstream**: an app that
names no DeepSeek model gets a slower and dearer one with its next re-pin.

## Rust logs what the harness and the tier manager do (#958; PR #986)

**A Python change to a log line of `context_processor` or `quality` needs
`rerun_rust_oracle.py --write`** and the same change in Rust.

- **Still open in #958**: `chat_json`'s retry lines (Python's carry the whole
  reply, a decision), `LlmContextModel`'s retry line (it does not know the batch
  Python names), and a refused first reply followed by a failed request (a
  decision). A stored `created_at` that is a string but no date is kept by Rust,
  where Python reads it as absent.

## `KeyringVault` on iOS (StudyAnalyzer #74, PR #998)

Rust only: the `keyring` feature keeps the item in the app's own Keychain.
Checked in an iOS 26.1 simulator. **Not checked**: a real device.
**For the maintainer to confirm**: readable *when unlocked*, so an encrypted
backup carries the keys to a new phone; not synced to iCloud.

## Released in 0.15.1: what is still owed

- **Agreement between raters** (PR #981; `docs/manual/agreement.md`, DECISIONS
  *agreement between raters*). **Owed by the maintainer**: check the
  risk-direction table by hand (`RISK_ANSWERS` in
  `scripts/make_rob2_algorithm.py`) against the red answers of the RoB 2
  guidance, pages 17, 28, 29, 45, 54, 63 and 64.
- **markupever is capped below 1** (PR #980): 1.0.0 dropped `markupever.dom`.
  #979 stays open for the 1.x API, which goes with #558.
- **bmlib-ffi as packages** (PR #982; `rust/bmlib-ffi/README.md`, design
  `docs/superpowers/specs/2026-12-29-ffi-distribution-design.md`): files on the
  release, `hherb/bmlib-swift` and `org.bmlib:bmlib-android` on Maven Central
  (`bmlib.org` has to stay registered), AGPL with no exception.
  - **Crate 0.7.0, with bmlib 0.16.0, is the first it can go out with.**
  - **Owed by the maintainer first** (the README's *Publishing*, steps 1 to 5):
    the namespace, a token, a signing key, the deploy key, the two environments,
    then a `maven_trial` run. **Never run**: the three publishing jobs.
  - **Owed downstream**: bmlibrarian_lite drops its xcframework workflow and
    Gradle cargo tasks. Its Xcode Cloud guard refuses a package by URL, so it
    takes `BmlibSwift-<v>.zip`, and removes its own
    `LibraryError: CustomStringConvertible`. Try the release PR's artifacts there
    first.
  - **Next**: widen the interface as an app asks; the HTTP transport (#492); log
    forwarding (#694, adds only).
- **bmlib-ffi's contract** (PR #977). **For the maintainer to confirm**: a list
  index is an `i32`; `JATS_OUTPUT_VERSION` starts at 1 and its digest covers
  `jats_reader.rs`, `jats_text.rs` and `models.rs`; an impossible value from the
  app fails closed. **Owed downstream**: bmlibrarian_lite regenerates its
  bindings, renames the seven `RetractionWatch*` types, passes `nil` / `null` for
  no `known_pmc_id`, reads integers as `Int64` / `Long`, gives `Encoding` a case.

## Merged 2026-12-27 and 12-28: what is still owed

Each is a CHANGELOG entry, a PR body and, for the rule, DECISIONS.

- **Release 0.15.0** (PR #975): the marker sweep reflowed no paragraph. The
  breaks of enums and signatures were read from the changelog, not diffed.
- **PR #974** (#865 points 2 and 3). **For the maintainer to confirm**: a record
  the scan does not use is not reported; blank is `str.strip()` leaving nothing;
  `parse_record` and `Record` are unchanged. **Owed downstream**:
  bmlibrarian_lite gives `BidiControl` a case.
- **PR #973** (#971, `CONTRADICTION_RULES_VERSION` 8). **For the maintainer to
  confirm**: the rule is confined to a window that left the quote's article out;
  a quote that leaves the article out altogether is still accepted (not filed).
  Measured on generated text only.
- **PR #970** (#968). **For the maintainer to confirm**: a lost exponent (#528)
  follows the same rule (the PR body says how to take it back); a window
  overlapping an occurrence passed over is no candidate; with nothing accepted
  the verdict is the occurrences'.
- **PR #969** (#865 point 1): a record whose installation's label holds U+061C,
  U+2028 or U+2029 is no longer read.

## Merged 2026-12-17 to 12-27: what is still owed

Each is a CHANGELOG entry, a PR body and, for the rule, DECISIONS (*citations —
`find_passage`'s contradiction guard*, and the sections for #952 and #957).

- **PR #967** (#960 and #958's option 2, both languages; DECISIONS, *quality
  — a reply that contradicts itself is asked for again*). **For the maintainer
  to confirm**: the same reason twice is named once, and a refused reply's
  passage is named in the paper's wording. **Not measured**: how often a real
  model answers so.
- **PR #966** (#954, both languages): a quote may leave out a superscript
  citation mark. **For the maintainer to confirm**: a lone `²` or `³` after any
  word is still refused (`mortality²` cannot be told from `height²`), and so is
  one after a short word's full stop (`et al.²`; `lbs/in.²`).
- **PR #965** (#958's log lines, Rust only). **For the maintainer to confirm**:
  Tiers 2 to 4 do not log a request the host's stop refused, nor one that failed
  for its own reason while the stop was set. Only PICO's agent has an oracle
  that records its log lines.
- **PR #964** (#963, Rust only): a stop that only the chat or the condenser
  holds ends the run. **For the maintainer to confirm: neither of the issue's
  options alone** (the PR body says why).
- **After merging `main` into a branch, diff HANDOVER.md and the CHANGELOGs
  against `main`'s**: such merges lost the other side's handover section three
  times.
- **PR #961** (#957, both languages; DECISIONS, *quality — a citation mark
  hides no phrase*). **The cost**: a cited paper's design beside its mark is
  read too, which #454's first-match rule may take for the paper's own.
- **PR #955** (#952, `RENDERER_VERSION` 13, `jats-8`, `html-2`): digits in
  `<sup>` and `<sub>` are printed in Unicode's characters (`10³`, `H₂O`). **For
  the maintainer to confirm: one sign counts as part of the digits**, before
  them (`10⁻⁵`) or after them (`Ca²⁺`, my addition). Any app matching `CO2` or
  `m2` in a JATS or HTML text must fold it first.
- **`find_passage`'s guard, PRs #953, #951, #948 and #947** (StudyAnalyzer has
  taken all four; the rules are in DECISIONS). **The cost**: `did not <q>differ
  between the groups.</q>` is rejected. **Not measured**: how often a real answer
  quotes a clause after a negation, and the Chinese and Japanese word lists on
  real papers (a 2,000-character Chinese quote takes 4 to 25 s).
  bmlibrarian_lite's desktop (`CITATION_HIGHLIGHT_MIN_SIMILARITY`, 0.9)
  highlights fewer near matches once it takes 0.15.0.
- **PRs #943 and #916** (rules in the CHANGELOG): bmlibrarian_lite's Swift
  parser lacks #916's `rowspan` rule (bmlibrarian_lite#162). #943's Cyrillic,
  Hangul and Greek titles are **not measured** (#944).
- **PR #939** (day samplers' data): **the maintainer's call of 2026-12-20:
  `DETAILS_SETTLE_DAYS` stays 7 until the run due 2027-01-05** (*Left open by
  #759*); no `/details` total has moved after age 0.5 in seven runs.

## The pre-release review of 2026-12-17: what it left open

About twenty small points, none filed, among them: a 1-second stop delay in the
full-text agents, a Rust panic on a hand-edited ledger date, 0.14.0's `europepmc`
ledger rows orphaned without a report note, and two manual examples that do not
run. **Not checked by it**: Windows and Linux branches of `library/`, a live
model, an iCloud folder, and code unchanged since 0.14.0.

## Merged 2026-12-07 to 12-16: what is still owed or open

Each is a CHANGELOG entry and a PR body; only what a session must not forget:

- **#858** (PR #887; DECISIONS *publications*): `recheck_age_percent`, 50 for
  `europepmc`, re-offers a settled day each time it is half as old again.
  **Owed downstream (BMLibrarian)**: bmlib offers the due older days to its
  topic update's *first* round, which was meant to be quick.
- **#873** (PR #886, `RENDERER_VERSION` 11): a table's panels are `<table>`s
  of their own. **The maintainer may weigh**: a later panel without a header
  (53 in 31 archive articles) no longer stands under the first one's.
- **#876** (PR #882): **owed downstream**, StudyAnalyzer marks an ID not in
  its quote in the Transparency tab. **#879** (PR #881): the marker check is
  still one scan per break (`shortcut:` in `_prints_signed`).
- **#868, #874, #877, #873, #885**: **owed downstream**, bmlibrarian_lite's
  Swift parser has none of these rules (hherb/bmlibrarian_lite#855, its issues
  856 and 162).
- **The maintainer's calls**: #860's cost (54 PMC-package IDs with a
  superscript reference number set against them are not found).
- **The transparency agent** (PR #863) left #862 (#861 is fixed, above); **#755 item 4**
  (PR #864) left #865. **#855/#778** (PRs #856, #854): Windows still follows a
  swapped-in link (`shortcut:`). **The Retraction Watch export in a library**
  (PR #852): **owed**, bmlibrarian_lite reads and writes the shared copy.
  **#762** (PR #848) left #843, #844, and #467 (Europe PMC bodies decoded by
  HTTP charset).

## Left open by #759 (PR #842, merged)

- **Owed: run `scripts/sample_biorxiv_details_days.py` again** on
  2027-01-05 (with #833's run), about fifteen minutes a
  run, **at several times of day**, and read `--summary`. Its ages run from
  midnight UTC at the day's end; `sync()` counts a day over at age 0.5, and a
  day is final from the first fetch at age 0.5 + `DETAILS_SETTLE_DAYS`, so the
  summary's change and tally count only from age 0.5. Then set
  `DETAILS_SETTLE_DAYS` (7, a bound) to the plateau's age less 0.5, plus a
  margin, in both languages; #759 is then done.

## Left open by #792 (PR #834, merged)

- **What #858 is for**: settled days gain open-access records as late as age
  376 (run 5, 2026-12-15: 2,611 on 29 of 34 days). No settle period covers
  that, so do not raise the constant for it; #858 (PR #887) re-fetches the
  days.
- **Owed, #833: run `scripts/sample_europepmc_days.py` on 2027-01-05** (20 to
  90 minutes; run 6 was 2026-12-20, above) and read `--summary`'s growth once
  settled: it says how late records come, so whether 50 in
  `EUROPEPMC_RECHECK_AGE_PERCENT` fits.

## Left open by the four sessions before (PRs #825, #826, #827, #832, all merged)

- **The appraisal file** (PR #827, format `bmlib.rob_appraisals` version 1,
  released in 0.15.0, so a change to it now needs a new format version;
  StudyAnalyzer's plans 4b and 4c consume it).
  A repeated member name is refused (#828, PR #832); StudyAnalyzer's design
  (the plan's R7) still says the last copy wins. Not done: Rust parses the
  text twice on every read (matters only if a 128 MB file's read shows).
- **#824** (PR #825), left as decided, worth a look: the record ID still
  follows the record to the DOI row (#803's DECISIONS item), so in #806's DOI
  case it moves to the other paper's row on the first re-fetch, apart from
  the record's child rows. Not filed; the maintainer's call.

## Merged since the 0.14.0 release (all in 0.15.0; detail in the CHANGELOGs)

What is still owed from them (the release notes must say the rest):

- **After upgrading, one `sync()` over the whole range** fetches the Europe
  PMC full texts 0.14.0 missed (#792), and days recorded under plain
  `europepmc` are no longer read (#793, #831: the first run re-fetches its
  window). Owed by BMLibrarian's topic libraries once they re-pin.
- **Two-paper merges** (#803, #806, #824, #888): BioMedicalNews's lookup by
  `pub.doi` is right again once it re-pins.
- **Not pinned**: #794's concurrent-writer insert in Rust.

## What 0.14.0 costs downstream

Still owed: MedicalFactChecker's xcframework (step 3), BMLibrarian's `/details`
pin, then MECA bulk (#776).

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
library use is not exposed through the FFI.

**A folder picked on a phone (#1009)**: `Library::open_in` / `open_library_in`
(the folder, else its `Paper library`, else that made) and `find_in` /
`find_library_in` (never makes one); `library_open_in` and
`PaperLibrary::find_in` in bmlib-ffi; DECISIONS, *A folder picked on a phone*.
**Not checked on a device**: that iOS hides the folders above a picked one,
which is why a folder inside another app's library with no readable record in
it (an empty one) is not refused there. **Owed downstream**: both apps'
library on iOS (re-pin, xcframework).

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
  except its DOI-only example, the known miss). #778 and #865 are done.

## Left open past 0.13.0 / crate 0.4.0 (released 2026-11-10, PR #736)

#694, #495, #722, #734, #716, #718, #725, the PDF path's #605, #623, #628, and
**Mistral's default** (`mistral-large-latest` 403s on the probed key; re-probe
with a paid-tier key). Whether a misreported PICO
part's confidence lifts `overall_confidence` is the maintainer's to revisit
(DECISIONS). The title corpus's next top-up bumps `ROW_DEFINITIONS_VERSION`.

## Rules carried forward, and previous sessions

**Rules are in [`docs/SESSION-RULES.md`](docs/SESSION-RULES.md)**; read
[`docs/DECISIONS.md`](docs/DECISIONS.md) before "fixing" anything. **Each
session has a ROADMAP row and a `CHANGELOG.md` entry**; **a PR body is the
record**. **Read PR #285 before the next front-matter change.**

Rules from earlier sessions that are not yet in `docs/SESSION-RULES.md`: only a
`ValueError` or a declared non-text codec is the remote's bytes (#466);
record/replay a sampler refactor (#458); **every JATS PR trips
`tests/test_renderer_version.py`** (#437): bump `RENDERER_VERSION` if
`to_html()` can move, then re-pin. **Worktree recipe**:
`git worktree add ../bmlib-x origin/main -b <branch>`, then `uv venv .venv`,
`uv pip install --python .venv/bin/python -e ".[all,dev]"`, and run
`env -u VIRTUAL_ENV uv run …`.

## Older StudyAnalyzer items: guidance still owed downstream

Filed from their reviews and open: #581, #582, #585, #577 (its point 3), **#566**
(Python's `get_model_metadata()` guesses), **#561** (Rust's `chat()` retries
nothing).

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

- **Version 0.16.0, on PyPI and tagged (2027-01-02).**
  The version lives in **five** places
  (`pyproject.toml`, `bmlib/__init__.py`, the README version line, `CLAUDE.md`'s
  header, `docs/manual/index.md`'s header line) and all five agree; only
  `bmlib/__init__.py` is guarded by anything but this list.
- **What each release shipped, and which stored values it moves, is in
  `CHANGELOG.md`**. The version number says nothing about the data; 0.15.0 moved
  stored full text, 0.16.0 none (its data answer lists what else moves).
- **Tests on branch `release/0.16.0`**, the last measured (2027-01-02): Python
  13,356 passed + 23 skipped with PostgreSQL 18; the oracle 46 of 46 clean; ruff
  0.15.20 and mypy clean. Rust: workspace 2,197 passed and 14 ignored, the crate
  with `pdf,html,keyring,meca` 2,238 and 15 (**the default features skip every
  HTML contract case**); clippy `-D warnings`, `cargo fmt` and `cargo doc -D
  warnings` clean. **On a loaded machine
  `jats_reader.rs`'s two wall-clock tests (#879, a 5 s bound) fail**: three
  full runs took 5.2 to 16 s beside other sessions' builds, and the file
  alone passes in 3 s. Run it alone before reading a failure as a regression.
  Other recipes: `postgres_live.rs` with
  `BMLIB_PG_TESTS=1 BMLIB_PG_PORT=5532 BMLIB_PG_USER=postgres`;
  `--features embed` and the embedder's live tests need `BMLIB_EMBED_MODEL` (the
  GGUFs are in `~/.cache/bmlib/models/`; the Python live tests need
  `.[all,dev,embed]`). Measure `main` with `pytest --collect-only` and never
  subtract from a previous handover's number. The default skips are the
  PostgreSQL parameterisations, a PostgreSQL-only schema test, three non-UTF-8
  name tests (APFS) and `test_pymupdf_requires_dependency`.
- **Run the PostgreSQL half locally — it finds real bugs** (`test_backends.py`
  and `test_embed_store.py`, which share a database, so never run the two at the
  same time): `BMLIB_TEST_POSTGRESQL_DSN="host=localhost
  port=5532 dbname=bmlib_test user=postgres" BMLIB_REQUIRE_POSTGRESQL=1` (v18; v16 on 5432 is CI's).
- **Documentation is kept current; treat drift as a regression.** New markers
  are written bare (`*(unreleased)*`, never a guessed version) and promoted at
  release, with the `#…-unreleased` anchor links rewritten.

## Next up

### Open GitHub issues

Re-count with `gh issue list --state open --limit 500`. The newest (#755 to
#984) are in the sections above; #556–#734 are not yet sorted into the lists
below, and #577 stays open for its point 3. **Newest that needs no decision**:
#944 (the title corpus in Cyrillic, Hangul and Greek: the sampler labels such a
title since PR #992, by Anand0295; what is left is a population to draw from).

- **PDF path**: #623 (pdf-4's review residuals), #605 (a truncated page more
  than a warning? the maintainer's call), #595 (`render_html`'s weaker
  furniture rule; diff before choosing), #628's remaining causes.
- **`find_passage` decision**: #529 (a quote of only common seeds is rejected
  at 0.0).
- **Rust and FFI**: #537 (#507's half; needs `retraction_status` to return a
  `Result`), #520 (the store's import, owing #522's nature rule), the FFI
  spike's #492 and #694 (#491, #493 and #496 are done, above), the reader's
  #495 (deep nesting), #314 (a decision), #332, and the port-parity
  follow-ups #467, #468, #471, #476, #483, #409, #411, #416, #421, #426, #432
  (with #145's five Python-only fixtures), #436.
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
- Session workflow: the `nextsession` skill; post-review fix-up: `fixall`.
- **Cutting a release**: [`docs/RELEASING.md`](docs/RELEASING.md).
