# HANDOVER — bmlib development

_Last updated: 2026-12-28 (**release 0.15.0 and crate 0.6.0, cut on
`release/0.15.0`**, stacked on PR #974; before it PRs #937 to #973, each
below or in the CHANGELOG). **0.15.0 is cut, not yet published**: 0.14.0 is
what PyPI serves (checked 2026-12-16, tagged `v0.14.0` on `e7b7c98a`).
**Crate 0.5.0 was never published** (crates.io serves 0.4.0, checked
2026-12-27): the maintainer's call of 2026-12-27 is to go straight to 0.6.0._

## Agreement between raters (`feat/agreement`, stacked on PR #980)

Step 1 of StudyAnalyzer's agreement view, both languages: `quality.agreement`
and `rob2_algorithm.risk_answer`. **Merge PR #980 first** (it caps markupever,
without which CI fails). The method is `docs/manual/agreement.md`; the choices
that read as oversights are in DECISIONS (*agreement between raters*).

- **Owed by the maintainer**: check the risk-direction table by hand
  (`RISK_ANSWERS` in `scripts/make_rob2_algorithm.py`) against the red answers
  of the RoB 2 guidance, pages 17, 28, 29, 45, 54, 63 and 64.
- **Compared once, not kept**: both languages on 3,000 random record sets
  (8,421 pairs, every reason for leaving out), all equal.
- **Owed downstream**: StudyAnalyzer re-pins and drops its own `outcome_key`.
  bmlib's keeps a combining mark in its word, which that one split on some.

## markupever 1.0.0 (#979; PR #980)

It dropped the `markupever.dom` module on 2026-12-28, so a fresh
`bmlib[html]` cannot convert HTML. PR #980 caps it below 1. **For the
maintainer**: 0.15.0 on PyPI has the open requirement, so it needs a 0.15.1.
Moving to 1.x goes with #558.

## This branch: release 0.15.0 and crate 0.6.0

`release/0.15.0`, **stacked on PR #974**: merge that first, and check
ancestry, not the PR's state (`git merge-base --is-ancestor
fix/library-display-trace-865 origin/main`).
_Last updated: 2026-12-28 (**0.15.0 and crate 0.6.0 are released**, from
PRs #974 and #975; before them PRs #937 to #973, each below or in the
CHANGELOG). **PyPI serves 0.15.0** (uploaded 2026-12-28T11:12Z, tagged
`v0.15.0` on `50355658`, the merge of PR #975) and **crates.io serves
0.6.0** (2026-12-28T11:10Z, from the same commit). **Crate 0.5.0 was never
published.** The FFI work has started: Swift and Kotlin libraries from
`bmlib-ffi`, the contract first (this branch)._

## This branch: bmlib-ffi's contract is settled (#496, #491, #493)

`feat/ffi-contract-496`, stacked on PR #976 (the handovers' release note).
The first of four steps towards Swift and Kotlin libraries built from the
Rust crate; only `rust/bmlib-ffi/`, the Kotlin binding check and the docs
change. The `bmlib` crate and the Python library are untouched.

- **The maintainer's calls of 2026-12-28**, each as recommended:
  1. **One record says which build this is**: `bmlib_build_info()` gives
     `version`, `commit`, `dirty` and `jats_output_version` (#493 and #496's
     point 1). A new `build.rs` reads the commit from git; `dirty` looks at
     `rust/` alone, since nothing else reaches the binary.
  2. **Every integer is signed** (point 2): `i64` for a count, a size or a
     version, `i32` for an HTTP status.
  3. **An absent argument is `None`** (point 3): `known_pmc_id`.
  4. **The Retraction Watch store's types are prefixed** (point 5).
- **Point 4 had no choice to make**: UniFFI 0.32.2 carries
  `#[non_exhaustive]` into its Rust scaffolding only (read in
  `uniffi_bindgen`'s templates), so a later error case breaks Swift and
  Kotlin whatever is done. `Encoding` therefore lands now, with #491's
  `parse_jats_bytes` and `parse_jats_audited_bytes`, which decode through
  the crate's own `jats_reader::decode`.
- **For the maintainer to confirm, three choices the calls did not name**:
  1. **A list index is an `i32`**, not an `i64` (`LibraryScan::group`): it is
     what Kotlin indexes a list with.
  2. **`JATS_OUTPUT_VERSION` starts at 1 and its digest covers
     `jats_reader.rs`, `jats_text.rs` and `models.rs`**, with comment lines
     and blank lines left out. A comment after code, or re-wrapped code,
     still moves the digest and is re-pinned without a bump. bmlib-ffi's own
     conversions are not in it: a change there changes a record's shape,
     which UniFFI's checksums catch.
  3. **A value from the app that cannot be right fails closed**: a status
     that is no HTTP status reaches bmlib as 0, and a copy passed back with a
     negative size is refused as `BadName`.
- **Found by generating the bindings, not by reading the source**: two
  unsigned return types (`group()`, `notice_count()`) a search for field
  declarations had missed. `scripts/check_kotlin_binding_names.py` now fails
  on a Kotlin binding that exports an unsigned type, and CI's `ffi` job runs
  it.
- **Checked**: bmlib-ffi's 52 tests with `http-sketch` and 46 without,
  clippy, `cargo fmt`, both bindings generated; seven mutants (the encoding
  error reported as `Xml`, `known_pmc_id` ignored or dropped, a wrapping
  status in each place, a negative size read as 0, the version moved without
  a re-pin) each failed a test. `build.rs` was watched over a commit, a
  source edit and its undoing, and an edit outside `rust/`. The workspace's
  `cargo test`, `cargo doc` and the Python suite with PostgreSQL required
  (12,885 passed, 24 skipped: five new cases for the binding check) pass.
- **Not done**: #694 (log forwarding) stays open. It adds a function and a
  callback interface, so it breaks nothing whenever it lands. #492 (the HTTP
  transport) is step 4.
- **Owed downstream**: bmlibrarian_lite regenerates its bindings, renames the
  seven store types, passes `nil` / `null` for no `known_pmc_id`, reads the
  integers as `Int64` / `Long`, gives `Encoding` a case, and can replace its
  own UTF-8 decoding with `parseJatsBytes`.
- **Next**: distribution. A release job on a macOS runner that attaches the
  zipped xcframework and a `Package.swift` (a SwiftPM binary target), and an
  AAR for Android. Then the pure surface is widened as an app asks.

## Release 0.15.0 and crate 0.6.0 (PR #975, merged and published)

`release/0.15.0` was stacked on PR #974 and merged after it.

- **What the PR holds**: the version in its places (the five Python ones;
  the workspace `Cargo.toml`, `Cargo.lock`, the FFI's README and
  `bmlib_version()` doc, the crate manual's header; Rust's `BMLIB_VERSION`
  with `analyzer_expected.json` regenerated), both changelogs promoted with
  their repeated headings merged (a script checked that every line
  survived), 203 `unreleased` markers promoted in the manuals and ROADMAP
  (0.15.0, and 0.6.0 in the crate's manual), the README's *Upgrading to
  0.15*, and ROADMAP's release row.
- **The data answer was checked, not copied**: every version constant and
  the modules named in the CHANGELOG's summary were diffed against
  `v0.14.0`. `RENDERER_VERSION` 7 to 13, JATS canonical 1 to 8, HTML 1 to 2,
  PDF 7 to 9, `CONTRADICTION_RULES_VERSION` 1 to 8, one new table; no
  commit touched `bmlib.embed` or `bmlib.db`.
- **`Cargo.lock` moved off four yanked versions**, which the crate's
  packaging dry run reported: serde, serde_core and serde_derive 1.0.229 to
  1.0.230, pin-project-lite 0.2.17 to 0.2.19. Nothing else in the lock
  moved but the two workspace versions.
- **Breaks the crate's changelog recorded only under *Added* or *Fixed***
  are now listed under *Changed — breaking* too: four structs' new fields,
  three enums' new variants, `read_second_look`'s return type and
  `days_needing_fetch`'s new argument. Found by diffing `rust/bmlib/src`
  against `v0.14.0` for public fields added to existing structs; enums and
  signatures were read from the changelog only, not diffed.
- **Rehearsed on the branch**: the suite with PostgreSQL required (12,880
  passed, 24 skipped), ruff 0.15.20, mypy, the oracle check (46 clean),
  `cargo fmt`, clippy, `cargo test` in CI's four configurations, `cargo
  doc`, and the crate's publish dry run; then `release.yml`'s own gates on
  the built artefacts (`uv build`, `twine check --strict`, `py.typed` in the
  wheel) and the wheel installed with core dependencies only, one fresh
  interpreter per module: 140 importable, 0 not.
- **Published 2026-12-28**: `main`'s tip `50355658` is tagged `v0.15.0`
  (its tree is the release PR's head, which passed all 21 checks), the
  GitHub release ran `release.yml` to the end with the maintainer approving
  the `pypi` gate, and crate 0.6.0 went out from a clean worktree of the
  tag (HANDOVER_RUST, *Publishing to crates.io*). Checked afterwards:
  `bmlib==0.15.0` installed from PyPI into a fresh environment imports with
  `py.typed` beside it, and a throwaway crate built against the registry's
  0.6.0. The token link is removed.
- **Not done here**: the marker sweep did not reflow the paragraphs it
  shortened (as 0.14.0's did not); the specs under `docs/superpowers/` keep
  their markers, as historical records.
- **Still owed after the release**: the day samplers on 2027-01-05 (#759,
  #833; the settle periods are bounds until then, and the notes say so) and
  the downstream re-pins listed below.

## PR #974: a record that held a bidi control is reported, a blank title is a gap (#865)

Python, Rust and the FFI; the maintainer's calls of 2026-12-28. DECISIONS,
*A record's display text is cleaned, its label refused*.

- **Point 2**: a scan reports `bidi_control` (`folder`, `file`, `field`),
  once per record and field, when a `title`, `first_author` or a file's
  `origin` held a bidirectional control as stored (Rust
  `Problem::BidiControl`, the FFI's `LibraryProblem.BidiControl`). The
  record is used; a plain control such as a newline is not reported. The
  kind hides no record: it refuses no save and leaves `usedBy`'s `complete`
  true. A record 0.14.0 wrote with such a character is reported until its
  installation next writes it.
- **Point 3**: a save fills a recorded title or first author that is blank
  when it gives one. With none given the blank stays.
- **For the maintainer to confirm, three choices the calls did not name**:
  1. **A record the scan does not use is not reported** (a misnamed one).
  2. **Blank is `str.strip()` leaving nothing** (Rust's `python_strip`), so
     a title of spaces alone is a gap too, not only one made of replaced
     characters.
  3. **`parse_record` and `Record` are unchanged.** The scan reads through
     `read_record`, which `bmlib.library` does not export and Rust keeps
     `pub(super)`, so no caller of the parser can ask which fields held one.
- **Owed downstream**: bmlibrarian_lite regenerates its bindings and gives
  `BidiControl` a case in each exhaustive `switch` / `when`; an exhaustive
  Rust `match` on `library::Problem` needs the arm.
- **The other calls of 2026-12-28**: #496 is settled with the FFI work that
  follows the release (Swift and Kotlin libraries from `bmlib-ffi`), not
  before 0.15.0; #905 is shut (PR #916's padding budget).

## PR #973 (merged): a near-verbatim quote is tested past an opening article (#971)

Python and Rust; found by PR 970's review, and on `main` before it. DECISIONS,
*citations — `find_passage`'s contradiction guard* (under #950, *A fuzzy
match's window*).

- **#971**: `Non-a priori analyses were reported in …` was cited at 0.98 for
  `A priori analyses were reported, in …`. A fuzzy window starts after a
  space, so it began at `priori`, and #950's test saw the article before it.
  Where the quote opens with an article that the window left out, the
  source's article is now looked past and the word before it tested.
  `CONTRADICTION_RULES_VERSION` is 8.
- **For the maintainer to confirm, two choices the issue did not name**:
  1. **The rule is confined to a window that left the quote's article out.**
     A window that kept its article is tested as before, so
     `The results were reported, in …` is still cited from
     `In hepatitis non-A the results were reported in …`, where the `A` is a
     name. A quote that opens with no article is tested as before too.
  2. **A quote that leaves the article out altogether is still accepted**
     (`Priori analyses were reported, in …` from `Non-a priori …`). The
     negation is then a word further off, which #950 never saw (`No such
     …`). Catching it would also reject `Results were reported, in …` from
     `non-A results were reported in …`, unless the source's case tells the
     article from the name. Not filed.
- **Only an accepted near match can move, and only to a rejection.**
- **Measured on generated text only** (40,000 pairs, the script not
  committed; DECISIONS has the counts): the 3,561 that move each have a
  negation joined to an article before `main`'s window. No real quote of this
  shape has been met.
- **Owed downstream**: StudyAnalyzer re-pins; a quote stored as a near match
  may now be rejected as `NEGATION`.

## PR #970 (merged): a near-verbatim place past those passed over (#968)

Python and Rust, the maintainer's call of 2026-12-27; DECISIONS, the same
section (under #950, *An exact occurrence*). When every exact occurrence of a
quote is passed over as a negation (#950), the fuzzy search runs for another
place, and a place it accepts is the match. With none accepted the result is
as before (similarity 1.0, `NEGATION`).

- **For the maintainer to confirm, three choices the call did not name**:
  1. **A lost exponent (#528) follows the same rule.**
     `Counts of 103 cells fell`, found before PR #966 at a later
     `counts of 103 cells, fell`, was rejected for the `10³ cells fell¹²`
     before it. To take it back, restore the early `NUMBER` return in both
     languages, drop or re-expect the contract cases named
     `exponent-lost-then-near*` and
     `exponent-lost-and-past-a-negation-then-near*`, and re-dump the oracle's
     `issue_968_exponent_lost_*` cases.
  2. **A window that overlaps an occurrence passed over is no candidate**:
     the fuzzy search finds that place again, a symbol before it, a word into
     it or on over a citation mark.
  3. **With nothing accepted the verdict is the occurrences'** (1.0), not the
     fuzzy search's own similarity or reason.
- **Open from its review**: #972 (the places passed over still vote, so five
  of them take every candidate and the near place is not tried; it rejects as
  `main` did before, and two oracle cases hold it). It needs no decision; the
  harder part is a clean place within the clustering radius of one passed
  over.
- **Not changed**: only the best remaining window is judged, so a second near
  place past a negation that outscores a clean one still rejects; the issue's
  quote without its capital is still cited, exact, from the sentence after
  `No` (#950's limit).
- **Owed downstream**: StudyAnalyzer re-pins; a quote stored as rejected at
  1.0 may now be a near match.

## PR #969 (merged): the maintainer's calls of 2026-12-27 (#911, #865 point 1)

- **#911**: PRISMA's `Judgement` is `PrismaJudgement`, exported from
  `bmlib.quality` / `bmlib::quality`; the transparency agent has its own
  `transparency_models.StatementJudgement`. The FFI's `Export*` names are
  carried over to #496. **Owed downstream**: StudyAnalyzer renames both.
- **#865 point 1**: U+061C, U+2028 and U+2029 are in the one set
  (`disguises_text`). **The cost**: a record whose installation's label holds
  one, which 0.14.0 accepted, is no longer read (DECISIONS, *A record's
  display text is cleaned, its label refused*). Its points 2 and 3 are this
  branch's (above).
- **Crate 0.5.0 is skipped** (the same day's call). **For the release PR**:
  the crate's CHANGELOG keeps its `[0.5.0]` section, so the notes for 0.6.0
  must say that 0.5.0 was never on crates.io and that a reader coming from
  0.4.0 needs both sections.

## Merged 2026-12-17 to 12-27: what is still owed

Each is a CHANGELOG entry, a PR body and, for the rule, DECISIONS (*citations —
`find_passage`'s contradiction guard*, and the sections for #952 and #957).

- **PR #967** (#960 and #958's option 2, both languages; DECISIONS, *quality
  — a reply that contradicts itself is asked for again*): a D5 second look
  saying `found: false` beside a quote that is in the paper is refused, asked
  for once more, then the measurement is undecided (5.2 PY, High). When every
  reply is refused the error names each refusal, once where the reasons
  agree. **For the maintainer to confirm**: the same reason twice is named
  once, and a refused reply's passage is named in the paper's wording. **Not
  measured**: how often a real model answers so. **Owed downstream**:
  StudyAnalyzer re-pins; a comparison of a whole error message must expect
  the new form. **#958 stays open** for a refused first reply followed by a
  failed request (the refusal stays in the WARNING only; a decision, recorded
  on the issue), for `chat_json`'s own retry lines (a decision), and for the
  unported log lines that need none (the issue's comment of 2026-12-26;
  `context_processor/base.py`'s failed batch and skipped item matter most).
- **PR #966** (#954, both languages, `CONTRADICTION_RULES_VERSION` 6): a quote
  may leave out a superscript citation mark, after a word or punctuation,
  never directly after a digit, never a unit. **For the maintainer to
  confirm**: a lone `²` or `³` after any word is still refused (`mortality²`
  cannot be told from `height²`), and so is one after a short word's full
  stop (`et al.²`; `lbs/in.²`). The two measuring scripts were not committed.
  **Owed downstream**: StudyAnalyzer re-pins. Its #968 is fixed (above).
- **PR #965** (#958's log lines, Rust only; its handover section was lost in
  PR #966's merge and is restored here): `_json_fields`' DEBUG lines, a
  refused condensation's WARNING and what Tiers 2 and 4 say when they return
  nothing are ported. The `quality_llm`, `cochrane_assessor` and `pico_agent`
  oracles record every `bmlib.quality` log line beside each case's result, so
  **a Python change to such a line needs `rerun_rust_oracle.py --write`** and
  the same change in Rust. The other full-text agents' oracles do not record
  them yet, and no case reaches Tiers 2 to 4's failure lines, which
  `quality_agents.rs` and `tiering.rs` pin in Rust alone. `pyvalue::repr_str`
  is CPython's `repr` now. **For the maintainer to confirm**: Tiers 2 to 4 do
  not log a request the host's stop refused, nor one that failed for its own
  reason while the stop was set.
- **PR #964** (#963, Rust only): a stop that only the chat or the condenser
  holds ends the run (`JsonChat` and `QueryCondenser` gain
  `stop_requested()`). **For the maintainer to confirm: neither of the issue's
  options alone** (the message match misses a request that failed for a reason
  of its own under a set flag; a variant on `ChatJsonError` would grow a public
  enum). **Not changed**: `CochraneAssessor`, `QualityAgent` and
  `StudyClassifier` hold no stop, and the condenser's flag alone is not read
  once a condensation is over; the manual says to give the flag to all three.
- **After merging `main` into a branch, diff HANDOVER.md and the CHANGELOGs
  against `main`'s**: such merges lost the other side's handover section
  three times (PRs #961's, #965's, the last in PR #966's merge).
- **PR #962** (#958's first option, Rust only): each reply a reader refuses, a
  failed RoB 2 domain, D5 facts call, second look or escalation (WARNING) and
  a `quotes` that is not a list (DEBUG) are logged under Python's logger
  names; PRISMA 2020's refusals under `bmlib.quality._full_text_agent`. The
  crate's unit tests read the log through `crate::log_capture`
  (`tests/common/log_capture.rs`, under `cfg(test)`). Python tests none of
  the four lines ported, so nothing holds those wordings together.
- **PR #961** (#957, both languages; DECISIONS, *quality — a citation mark
  hides no phrase*): a run of raised digits that no letter, digit or
  underscore follows reads as spaces in `quality.extractors` and
  `rob2_d5_checks` (`bmlib.quality._words.without_marks`). A lowered digit
  (`N₅₀`) and a raised one before a letter (`¹⁵N`) are left, a marked count is
  a count, and `n = 10³` is none. **The cost**: a cited paper's design beside
  its mark is read too, which #454's first-match rule may take for the
  paper's own. **Owed downstream**: StudyAnalyzer re-pins; its D5 verdicts may
  gain facts whose only quote ends a date or a planning word on a mark.
- **PR #959** (#956, both languages): RoB 2 D5's `read_second_look` returns
  `verify_quotes`'s four (found, not found, contradicted, dropped), and the
  agent keeps the last three on the measurement, a `found: false` reply's too.
  **Breaking** for a caller of the function; none is known. **Owed
  downstream**: StudyAnalyzer re-pins.
- **PR #955** (#952, `RENDERER_VERSION` 13, `jats-8`, `html-2`): every `<sup>`
  and `<sub>` of digits is printed in Unicode's characters (`10³`, `H₂O`,
  `mortality.¹²`). **For the maintainer to confirm: one sign counts as part
  of the digits**, before them (`10⁻⁵`) or after them (`Ca²⁺`, my addition).
  Left as they were: lists (`1,2`), letters, decimals, MathML's `<msup>`
  (#174), a PDF's raised glyphs. Any app matching `CO2` or `m2` in a JATS or
  HTML text must fold it first.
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
- **PRs #943, #942, #941, #938, #916** (`pdf-9`, `jats-7`, `pdf-8`,
  `jats-6`; their rules are in the CHANGELOG): **owed downstream**,
  StudyAnalyzer re-pins (stored JATS texts re-derive), and bmlibrarian_lite's
  Swift parser lacks #916's `rowspan` rule (bmlibrarian_lite#162). #943's
  Cyrillic, Hangul and Greek titles are **not measured** (#944).
- **PR #939** (day samplers' data): **the maintainer's call of 2026-12-20:
  `DETAILS_SETTLE_DAYS` stays 7 until the run due 2027-01-05** (*Left open by
  #759*); no `/details` total has moved after age 0.5 in seven runs.

**Decisions owed before 0.15.0: none.** Made 2026-12-28 (above): #496 (the
FFI's four stability choices, and the `Export*` names carried over from
#911) moves to the FFI work after the release, #865's points 2 and 3 are
done, and #905 is shut.

## The pre-release review of 2026-12-17: what it left open

A full review of everything since 0.14.0 (both languages, the FFI, the docs);
its thirteen PRs merged the same day. Two rules a session should know: the
agents that condense once refuse a `PARTIAL` digest (#906; PICO keeps one with
its status, PRISMA refuses any status but `COMPLETED`), and a registry ID may
have one white space between its registry's letters and its number (#908).

- **Still open of what it filed**: nothing (#905 was shut 2026-12-28).
- **Smaller, about twenty, none filed**, among them: a 1-second stop delay in
  the full-text agents, a Rust panic on a hand-edited ledger date, 0.14.0's
  `europepmc` ledger rows orphaned without a report note, wording differences
  between Python's and Rust's errors, two manual examples that do not run.
- **For the release PR** (done, above): both languages break, so 0.15.0 and
  crate 0.6.0. The day samplers for #833 and #759 are due again on
  2027-01-05; until then the settle constants are bounds, and the notes do
  not call them measured.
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
  except its DOI-only example, the known miss). #778 and #865 are done.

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

Rules from earlier sessions that are not yet in `docs/SESSION-RULES.md`: only a
`ValueError` or a declared non-text codec is the remote's bytes (#466);
record/replay a sampler refactor (#458); **every JATS PR trips
`tests/test_renderer_version.py`** (#437): bump `RENDERER_VERSION` if
`to_html()` can move, then re-pin. **Worktree recipe**:
`git worktree add ../bmlib-x origin/main -b <branch>`, then `uv venv .venv`,
`uv pip install --python .venv/bin/python -e ".[all,dev]"`, and run
`env -u VIRTUAL_ENV uv run …`.

## Older StudyAnalyzer items: guidance still owed downstream

Items 8 (PR #586, `bmlib.embed.store`, imported as that and not re-exported), 5
(PRs #580/#584, `lookup_record`), 7 (PR #575, `PicoAgent`), 11 and 6 (PRs
#568/#562, context windows, streamed chat); the CHANGELOG entries are the
argument. **Bump `EMBEDDING_RECIPE_VERSION` with any change that can move a
vector.** Filed from their reviews and open: #581, #582, #585, #577 (its point
3), **#566** (Python's `get_model_metadata()` guesses), **#561** (Rust's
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

- **Version 0.15.1, cut on `release/0.15.1` (the markupever cap, #979); 0.15.0
  is on PyPI and tagged**.
  The version lives in **five** places
  (`pyproject.toml`, `bmlib/__init__.py`, the README version line, `CLAUDE.md`'s
  header, `docs/manual/index.md`'s header line) and all five agree; only
  `bmlib/__init__.py` is guarded by anything but this list.
- **What each release shipped, and which stored values it moves, is in
  `CHANGELOG.md`**; do not re-narrate it here. The version number says nothing
  about the data: 0.6.0 to 0.8.0, 0.9.1 and 0.11.0 to 0.13.0 moved stored
  values, 0.9.0 and 0.14.0 none, and 0.10.0 re-fetches the sync window once
  (#95). **The next release moves stored full text** (`RENDERER_VERSION` 13,
  `jats-8`, `html-2`, `pdf-9`).
- **Tests on branch `fix/negation-past-article-971`**, the last measured
  (2026-12-28): Python 12,877 passed + 23 skipped with PostgreSQL 18; the
  oracle 46 of 46 clean; ruff 0.15.20 and mypy clean. Rust: workspace 2,151
  passed and 14 ignored; not run here with `pdf,html,keyring,meca` (**the
  default features skip every HTML contract case**), clippy `-D warnings`,
  `cargo fmt` and `cargo doc -D warnings` clean. **On a loaded machine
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

**125 open** on 2026-12-28, 124 once this branch's PR shuts #971
(`gh issue list --state open --limit 500`; re-count against `gh`). The newest
(#755 to #972) are in the sections above; #556–#734 are not yet sorted into
the lists below, and #577 stays open for its point 3. **Newest that need no
decision**: #972 (above), #944 (the title corpus in Cyrillic, Hangul and
Greek) and #958's unported log lines (above); the rest of #958 is the
maintainer's.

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
- **Lint with the CI-pinned ruff, not the one in `.venv`** — CI pins
  **0.15.20**: `uvx ruff@0.15.20 check . && uvx ruff@0.15.20 format --check .`
- **`uv run mypy` is a gate too** (#81), pinned to **2.4.1** in the `dev`
  extra with its settings in `pyproject.toml`. Give it no arguments and run it
  in the dev venv; anything deliberately unchecked is an inline
  `# type: ignore[code]` with its reason, never a per-module
  `ignore_missing_imports`.
- Session workflow: the `nextsession` skill; post-review fix-up: `fixall`.
- **Cutting a release** (0.4.0 through 0.15.0 were all cut this way; run
  `cargo publish -p bmlib --dry-run` first, since it names yanked versions in
  `Cargo.lock`, and count the markers with `git ls-files`, since a grep of
  the tree also counts scratch files): bump the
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
