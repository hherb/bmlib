# HANDOVER — bmlib development

_Last updated: 2026-12-26 (**#963, branch `fix/rust-chat-stop-963`**; before it
PRs #962 (#958's first option), #961 (#957), #959 (#956), #955 (#952), #953
(#528), #951 (#950), #948 (#946), #947 (#651), #943 (#940), #942 (#861, #930),
#941 (#931, #932), #939 (the day samplers' 2026-12-20 runs), #938 (#926, #927,
#935) and #937 (#913)). **0.14.0 is on PyPI** (checked 2026-12-16) and tagged
`v0.14.0` on `e7b7c98a`. **Owed, the maintainer's: publish crate 0.5.0**
(crates.io serves 0.4.0, checked 2026-12-18), from a clean worktree of
`e7b7c98a` (`HANDOVER_RUST.md`, *Publishing to crates.io*: remake the token
link first, remove it after), or decide to go straight to 0.6.0._

## This branch: a stop only the chat or the condenser holds ends the run (#963)

PR 964, Rust only. A host can give its stop flag to the chat
(`LlmChat::with_stop`), to the condenser's model (`LlmContextModel::with_stop`)
and to the agent. Given to the first or the second alone, the refusal came back
as a failed request or a failed condensation, so a RoB 2 run went on and logged
every remaining call. Python's agent is its own chat and has one flag.

- **The chat**: `JsonChat` gains `stop_requested()` (default `false`),
  answered by `LlmChat`; both retry loops (`full_text_agent::ask_until_readable`,
  `pico_agent::ask_json`) read any failure while it is set as the stop, as
  Python does. A `ChatJsonError::Transport` whose whole message is
  `STOPPED_MESSAGE` is the stop too (`agent_chat::refused_by_stop`), for a
  chat that wraps another and does not forward the method.
- **The condenser**: `QueryCondenser` gains `stop_requested()` (default
  `false`), answered by `LlmQueryCondenser` and `PrismaCondenser` from their
  model; `condense_once_or_empty` and `pico_agent::prepare_text` ask it.
- **RoB 2** asks both before each domain, since a kept digest or a short
  paper asks the condenser nothing.
- **For the maintainer to confirm: neither of the issue's options alone.** The
  message match is its option 1. PR 964's review found it missed a request
  that failed for a reason of its own while the chat's flag was set (a RoB 2
  run whose last request it was ended `Ok`), so the trait method was added.
  Option 2 (a variant of its own on `ChatJsonError`) would grow a public enum
  and need a new `ChatSource` method.
- **Tests**: seven in `tests/pico_stop_contract.rs`, over a real `LlmChat`,
  and one in `rob2_agent`.
- **Not changed**: `CochraneAssessor`, `QualityAgent` and `StudyClassifier`
  hold no stop. The condenser's flag alone is not read once a condensation is
  over (RoB 2: until the next domain), nor the chat's alone during one: the
  manual says to give the flag to all three. The design, outcome, transparency
  and RoB 2 stopped errors carry no message, so a real failure under a set
  stop is not named there (PICO and PRISMA 2020 name it).
- **After merging `main` into a branch, diff HANDOVER.md against `main`'s**:
  PR 962's merge kept its own copy, and PR 961's section and pruning were
  lost until this branch rebuilt the file from PR 961's.

## Merged 2026-12-17 to 12-25: what is still owed

Each is a CHANGELOG entry, a PR body and, for the rule, DECISIONS (*citations —
`find_passage`'s contradiction guard*, and the sections for #952 and #957).

- **PR #962** (#958's first option, Rust only): each reply a reader refuses, a
  failed RoB 2 domain, D5 facts call, second look or escalation (WARNING) and
  a `quotes` that is not a list (DEBUG) are logged under Python's logger
  names; PRISMA 2020's refusals under `bmlib.quality._full_text_agent`. The
  crate's unit tests read the log through `crate::log_capture`
  (`tests/common/log_capture.rs`, under `cfg(test)`). **Not done, noted on
  #958**: a refused condensation is unlogged in `condense_once` and
  `prepare_text` (a stop must stay unlogged there, #930), Python's DEBUG lines
  in `_json_fields` have no Rust counterpart, nor has a retry inside
  `chat_json` that the next reply makes good (Python's ERROR lines carry the
  whole reply, so porting them is a decision). Python tests none of the four
  lines ported, so nothing holds the two wordings together. #958 stays open
  for its options 2 and 3, a decision.
- **PR #961** (#957, both languages; DECISIONS, *quality — a citation mark
  hides no phrase*): a run of raised digits that no letter, digit or
  underscore follows reads as spaces in `quality.extractors` and
  `rob2_d5_checks` (`bmlib.quality._words.without_marks`). A lowered digit
  (`N₅₀`) and a raised one before a letter (`¹⁵N`) are left, a marked count is
  a count, and `n = 10³` is none. **The cost**: a cited paper's design beside
  its mark is read too, which #454's first-match rule may take for the
  paper's own. **The extractor sampler could hardly show the change** (its
  texts are stripped of their tags); the measurement was a diff of canonical
  texts over 6,120 `PMC012xxxxxx` articles (2 move), a scratch script, not
  committed. **Owed downstream**: StudyAnalyzer re-pins; its D5 verdicts may
  gain facts whose only quote ends a date or a planning word on a mark.
- **PR #959** (#956, both languages): RoB 2 D5's `read_second_look` returns
  `verify_quotes`'s four (found, not found, contradicted, dropped), and the
  agent keeps the last three on the measurement, a `found: false` reply's too.
  **Breaking** for a caller of the function; none is known. **Filed, #960, a
  decision**: a quote of a `found: false` reply that *is* in the paper is not
  counted, so the measurement reads missing (5.2 PY, High). **Filed, #958**:
  a reply asked for twice carries only its last refusal (PR #962, above, is
  its option 1). **Owed downstream**: StudyAnalyzer re-pins.
- **PR #955** (#952, `RENDERER_VERSION` 13, `jats-8`, `html-2`): every `<sup>`
  and `<sub>` of digits is printed in Unicode's characters (`10³`, `H₂O`,
  `mortality.¹²`). **For the maintainer to confirm: one sign counts as part
  of the digits**, before them (`10⁻⁵`) or after them (`Ca²⁺`, my addition).
  Left as they were: lists (`1,2`), letters, decimals, MathML's `<msup>`
  (#174), a PDF's raised glyphs. **Filed, #954, a decision**: a superscript
  citation mark a quote leaves out is rejected as a number. Any app matching
  `CO2` or `m2` in a JATS or HTML text must fold it first.
- **`find_passage`'s guard, PRs #953, #951, #948 and #947**
  (`CONTRADICTION_RULES_VERSION` 5; StudyAnalyzer has taken all four). `103`
  for a source's `10³` is `NUMBER`, and the reverse is accepted. A quote that
  reads as a whole sentence directly after a negation is `NEGATION`: **the
  cost** is that `did not <q>differ between the groups.</q>` is rejected (not
  without the full stop, nor ending on an ellipsis). Any replaced or moved
  word is `WORD`. Chinese and Japanese have word lists; Thai, Lao, Khmer and
  Myanmar reject any changed letter; a 2,000-character Chinese quote takes 4
  to 25 s. **Not measured**: how often a real answer quotes a clause after a
  negation, and the lists on real Chinese or Japanese papers.
  bmlibrarian_lite's desktop (`CITATION_HIGHLIGHT_MIN_SIMILARITY`, 0.9)
  highlights fewer near matches once it takes 0.15.0.
- **PR #943** (#940, `pdf-9`): a PDF title's token may hold Cyrillic and
  Hangul letters, and Greek letters three or more together. **Not measured,
  filed as #944**: the title corpus holds no row in these scripts, and the
  sampler's labeller keeps `[a-z0-9]+` only.
- **PR #942** (#861, `jats-7`; #930, Rust only): a marker inside a `<role>` is
  cut as from a name, and a `<role>` in the contributor's `<bio>` or
  `<author-comment>` is not theirs (nothing moved in 106,027 articles).
  **Owed downstream**: StudyAnalyzer re-pins (stored JATS texts re-derive).
- **PR #941** (#931, #932; `pdf-8`): `SECTION_PATTERNS` holds 112 headings in
  ten languages, each counted by `scripts/measure_heading_languages.py` over
  the 13 local `oa_comm` packages (`~/pmc_archive/packages`, ~6 minutes). A
  `/Title` cut inside a run of Han is accepted (a `shortcut:` note).
- **PR #939**, data and docs only. **#759, `/details` run 7**: in seven runs
  no total has moved after age 0.5. **The maintainer's call of 2026-12-20:
  `DETAILS_SETTLE_DAYS` stays 7 until the run due 2027-01-05** (the recipe is
  under *Left open by #759*). **#833, Europe PMC run 6**: the fetcher's own
  search grew on 34 of 43 settled days (+1,317), which is #858's case.
- **PR #938** (#926, #927, #935; no corpus measured first, the maintainer's
  call): EU CT numbers under their own word, typographic dashes read as `-`,
  an exact quote's edge in a script without spaces. **Owed downstream**:
  StudyAnalyzer re-pins.
- **PR #916** (#885, `rowspan` read; `RENDERER_VERSION` 12, `jats-6`): **owed
  downstream**, StudyAnalyzer re-pins, and bmlibrarian_lite's Swift parser
  lacks the rule (bmlibrarian_lite#162).

**Decisions the maintainer owes before 0.15.0**: #911 (rename PRISMA's
`Judgement` to `PrismaJudgement` and export it; the FFI's `Export*` names
under #496), #865 (three, on the library's display text), and shutting #905
(answered by PR #916's padding budget of 100,000 empty cells).

## The pre-release review of 2026-12-17: what it left open

A full review of everything since 0.14.0 (both languages, the FFI, the docs);
its thirteen PRs merged the same day. Two rules a session should know: the
agents that condense once refuse a `PARTIAL` digest (#906; PICO keeps one with
its status, PRISMA refuses any status but `COMPLETED`), and a registry ID may
have one white space between its registry's letters and its number (#908).

- **Still open of what it filed**: #905 and #911 (above).
- **Smaller, about twenty, none filed**, among them: a 1-second stop delay in
  the full-text agents, a Rust panic on a hand-edited ledger date, 0.14.0's
  `europepmc` ledger rows orphaned without a report note, wording differences
  between Python's and Rust's errors, two manual examples that do not run.
- **For the release PR**: both languages break, so 0.15.0 and crate 0.6.0.
  Six version places (Rust's `BMLIB_VERSION` and its oracle corpus among
  them), about 93 "unreleased" markers outside the changelogs, and
  Unreleased's two Added and two Fixed headings to merge. The day samplers
  for #833 and #759 are due again on 2027-01-05; until then the settle
  constants are bounds, and the notes must not call them measured. #865 is
  open on unreleased surface.
- **Not checked by the review**: Windows and Linux branches of `library/`, a
  live model, an iCloud folder, the crate's publish rehearsal, and code
  unchanged since 0.14.0 beyond where the new code calls it.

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

## Left open by #838 (PR #839) and #830 (PR #840), both merged

- **Owed downstream (StudyAnalyzer, on re-pinning)**: its plan 4a and
  DECISIONS list "a run's `appraisal` and an appraisal's `paired_runs` are
  not cross-checked" as a known limit, which #829 and #838 remove;
  `appraisal_export.rs:231` builds `AppraisalFile { format_version, .. }`
  and must drop `format` and `format_version`; any `.message`, `.path` or
  `.reason` on `AppraisalFileError` becomes `to_string()`, `path()`,
  `reason()`.

## Left open by #792 (PR #834, merged)

- **What #858 is for**: settled days gain open-access records as late as age
  376 (run 5, 2026-12-15: 2,611 on 29 of 34 days). No settle period covers
  that, so do not raise the constant for it; #858 (PR #887) re-fetches the
  days.
- **Owed, #833: run `scripts/sample_europepmc_days.py` on 2027-01-05** (20 to
  90 minutes; run 6 was 2026-12-20, above) and read `--summary`'s growth once
  settled: it says how late records come, so whether 50 in
  `EUROPEPMC_RECHECK_AGE_PERCENT` fits.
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

What is still owed from them (the release notes must say the rest):

- **After upgrading, one `sync()` over the whole range** fetches the Europe
  PMC full texts 0.14.0 missed (#792), and days recorded under plain
  `europepmc` are no longer read (#793, #831: the first run re-fetches its
  window). Owed by BMLibrarian's topic libraries once they re-pin.
- **Two-paper merges** (#803, #806, #824, #888): BioMedicalNews's lookup by
  `pub.doi` is right again once it re-pins.
- **Not pinned**: Rust has no test of #794's concurrent-writer insert
  (Python's `test_an_id_stored_meanwhile_by_another_writer_fails_the_store`).

## What 0.14.0 costs StudyAnalyzer (and any downstream)

The CHANGELOG's `[0.14.0]` summary and *Changed — breaking*, and the crate's
`[0.5.0]`, list what an app must act on; nothing stored goes stale. Still
owed downstream: StudyAnalyzer's re-pin (drop its `foreign_jats` check,
`stored_name` shortcut and U+FFFD refusal, its #141), MedicalFactChecker's
xcframework (step 3), BMLibrarian's `/details` pin, then MECA bulk (#776).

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
  (#95). **The next release moves stored full text** (`RENDERER_VERSION` 13,
  `jats-8`, `html-2`, `pdf-9`).
- **Tests on branch `fix/rust-chat-stop-963`**, the last measured
  (2026-12-26): Python 12,816 passed + 23 skipped with PostgreSQL 18 (no
  Python file changed); the oracle 46 of 46 clean; ruff 0.15.20 and mypy
  clean. Rust: workspace 2,145 passed and 14 ignored (eight tests more than
  `main`), and 2,232 and 15 with `pdf,html,keyring,meca` (**the default
  features skip every HTML contract case**), clippy `-D warnings`, `cargo
  fmt` and `cargo doc -D warnings` clean. **On a loaded machine
  `jats_reader.rs`'s two wall-clock tests (#879, a 5 s bound) fail**: three
  full runs took 5.2 to 16 s beside other sessions' builds, and the file
  alone passes in 3 s. Run it alone before reading a failure as a regression.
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

**126 open** once this branch merges, on 2026-12-26 (`gh issue list --state
open --limit 500`; re-count against `gh`). The newest (#755 to #963) are in
the sections above; #556–#734 are not yet sorted into the lists below, and
#577 stays open for its point 3. **Newest that need no decision**: #944 (the
title corpus in Cyrillic, Hangul and Greek) and the refused-condensation and
`_json_fields` log lines #958 still lacks (above, under PR #962); #960, #954
and #958's options 2 and 3 are the maintainer's, as are its `chat_json` lines.

- **PDF path**: #623 (pdf-4's review residuals), #605 (a truncated page more
  than a warning? the maintainer's call), #595 (`render_html`'s weaker
  furniture rule; diff before choosing), #628's remaining causes.
- **`find_passage` decision**: #529 (a quote of only common seeds is rejected
  at 0.0).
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
