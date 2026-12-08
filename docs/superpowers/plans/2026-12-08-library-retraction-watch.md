# The Retraction Watch export in the library: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `retraction-watch/` folder in a paper library (or any folder an
app picks) holding write-once copies of the Retraction Watch CSV, one record
per installation naming the copy it uses, and the removal of copies no
record names, in Rust and Python on par.

**Architecture:** A new `library::retraction_watch` module beside the paper
functions, reusing `files` (write-once, atomic replace, listing, digest).
`ExportStore` is rooted at a folder: `Library::retraction_watch()` gives the
library's, `ExportStore::at(dir)` an app's own. Pure name and record
functions are separated from the file-system operations. One shared contract
fixture drives both languages' tests.

**Tech Stack:** Rust (`rust/bmlib`), Python (`bmlib/library`), serde_json,
the existing `library::files` helpers.

**Spec:** StudyAnalyzer's
`docs/superpowers/specs/2026-12-08-overview-retraction-design.md` §4
(approved 2026-12-08), on the shared library design
`2026-11-13-shared-paper-library-design.md` (same folder).

## Global Constraints

- Rust and Python on par in this one PR; `tests/fixtures/library_retraction_watch.json` holds both to each other.
- Folder name `retraction-watch`; copy name `export-YYYY-MM-DD-<first 12 hex of SHA-256>.csv`; records in `retraction-watch/records/<app>-<installation id>.json`.
- Record `format` `"bmlib-retraction-watch-record"`, `version` 1.
- A copy is written once (`files::write_once`); a record only by its own installation (`files::write_replace`).
- Copies listed newest first: by `downloaded_on` descending, a tie by name descending.
- `remove_unused` removes nothing when any record cannot be read or is newer; never removes the copy it is told to keep.
- No feature gate (bmlib-ffi builds the library with `default-features = false`). The FFI exports it in this PR (MedicalFactChecker's next build needs it): error and problem fields are named `reason`, never `message`, and no exported type is named `Library`, `Pointer`, `Structure`, `List` or `String` (`scripts/check_kotlin_binding_names.py`).
- Gates (bmlib CLAUDE.md, and mypy): `uv run pytest tests/ -v`, `uvx ruff@0.15.20 check .`, `uvx ruff@0.15.20 format --check .`, `uv run mypy`; from `rust/`: `cargo test`, `cargo clippy --all-targets --all-features -- -D warnings`, `cargo fmt --check`, `RUSTDOCFLAGS="-D warnings" cargo doc --no-deps --all-features`. Use `set -o pipefail` in chains.

## Review Focus

- A copy's bytes changed on disk (or a partial file under the final name): `read` returns `DigestMismatch`, never the bytes.
- A synced folder that has not caught up: the copy just recorded is kept even when the listing misses this installation's record.
- An iCloud placeholder for a copy or a record (`.name.icloud`): the copy is listed as not downloaded rather than stray; a placeholder record withholds removal like an unreadable one.
- Two apps saving the same bytes on the same day: the second gets `AlreadyThere` and the same `ExportCopy`.
- A user's own file dropped in `retraction-watch/` (`notes.txt`): a `StrayEntry` problem; `remove_unused` never deletes it.

---

## File structure

- Create `rust/bmlib/src/library/retraction_watch.rs`: constants, `ExportCopy`, `ExportRecord`, `ExportProblem`, `ExportListing`, `ExportRead`, `ExportRemoval`, `ExportStore`, the pure name and record functions.
- Modify `rust/bmlib/src/library/mod.rs`: `mod retraction_watch;` and its `pub use`s.
- Modify `rust/bmlib/src/library/open.rs`: `Library::retraction_watch()`.
- Create `rust/bmlib/tests/library_retraction_watch.rs`: runs the fixture.
- Create `bmlib/library/retraction_watch.py`; modify `bmlib/library/__init__.py`, `bmlib/library/library.py`, `bmlib/library/constants.py`.
- Create `tests/test_library_retraction_watch.py`: runs the fixture.
- Create `tests/fixtures/library_retraction_watch.json`.
- Create `rust/bmlib-ffi/src/retraction_watch.rs` and `rust/bmlib-ffi/src/retraction_watch_tests.rs`; modify `rust/bmlib-ffi/src/lib.rs`, `src/library.rs` (`PaperLibrary::retraction_watch`), `rust/bmlib-ffi/README.md`.
- Docs: `docs/manual/library.md`, `rust/bmlib/docs/manual/library.md`, both CHANGELOGs, `HANDOVER.md`, `ROADMAP.md`.

## Interfaces (Rust; Python mirrors them in snake_case, dataclasses frozen)

```rust
pub const RETRACTION_WATCH_DIR: &str = "retraction-watch";
pub const EXPORT_RECORD_FORMAT: &str = "bmlib-retraction-watch-record";
pub const EXPORT_RECORD_VERSION: u32 = 1;

pub struct ExportCopy { pub name: String, pub downloaded_on: String, pub digest_prefix: String, pub size: u64, pub not_downloaded: bool }
pub struct ExportRecord { pub installation: Installation, pub name: String, pub sha256: String,
                          pub size: u64, pub downloaded_on: String, pub recorded_at: String }
pub enum ExportProblem { StrayEntry { name: String }, LeftoverTemp { name: String },
                         UnreadableRecord { file: String, reason: String }, NewerRecord { file: String, version: u32 },
                         MisnamedRecord { file: String }, RecordNotDownloaded { file: String } }
pub struct ExportListing { pub copies: Vec<ExportCopy>, pub records: Vec<ExportRecord>, pub problems: Vec<ExportProblem> }
pub struct ExportRead { pub bytes: Vec<u8>, pub sha256: String }
pub struct ExportRemoval { pub removed: Vec<String>, pub failed: Vec<(String, String)>, pub withheld: Option<String> }

pub fn export_name(downloaded_on: &str, sha256: &str) -> Result<String, LibraryError>;
pub fn parse_export_name(name: &str) -> Option<(String, String)>; // (downloaded_on, digest_prefix)
pub fn parse_export_record(text: &str) -> Result<ExportRecord, RecordProblem>;
pub fn render_export_record(record: &ExportRecord) -> String;

impl ExportStore {
    pub fn at(dir: &Path) -> ExportStore;
    pub fn dir(&self) -> &Path;
    pub fn list(&self) -> Result<ExportListing, LibraryError>;
    pub fn save(&self, bytes: &[u8], downloaded_on: &str) -> Result<ExportCopy, LibraryError>;
    pub fn read(&self, copy: &ExportCopy) -> Result<ExportRead, LibraryError>;
    pub fn record_use(&self, who: &Installation, copy: &ExportCopy, sha256: &str) -> Result<(), LibraryError>;
    pub fn remove_unused(&self, keep: &ExportCopy) -> Result<ExportRemoval, LibraryError>;
}
impl Library { pub fn retraction_watch(&self) -> ExportStore; }
```

Python: `ExportStore(dir: Path)`, `Library.retraction_watch() -> ExportStore`,
`export_name`, `parse_export_name -> tuple[str, str] | None`,
`parse_export_record -> ExportRecord` (raises `RecordError`, the type
`records.py` raises, with `newer_version` for a newer one),
`render_export_record`; `ExportRemoval.failed: list[tuple[str, str]]`,
`withheld: str | None`.

---

### Task 1: Names and records (pure), Rust and Python

**Files:** Create `rust/bmlib/src/library/retraction_watch.rs` (pure half),
`bmlib/library/retraction_watch.py` (pure half),
`tests/fixtures/library_retraction_watch.json` (`export_names`,
`export_records` sections), `rust/bmlib/tests/library_retraction_watch.rs`,
`tests/test_library_retraction_watch.py`; modify `mod.rs`, `__init__.py`,
`constants.py`.

**Interfaces:** Produces `export_name`, `parse_export_name`,
`parse_export_record`, `render_export_record`, `ExportRecord`, the constants.

- [ ] **Step 1: Write the fixture's two sections.** `export_names` cases, each `{name, downloaded_on, sha256, expect}` where `expect` is the name or `"bad_name"`:
  - `2026-12-08` + `"3f9a1c2e7b40" + 52×"0"` → `"export-2026-12-08-3f9a1c2e7b40.csv"`;
  - `2026-2-8`, `2026-12-08T00:00Z`, `２０２６-12-08` (full-width digits), `""` → `bad_name`;
  - an upper-case or 63-digit SHA-256 → `bad_name`.
  And parse cases `{name, parse}`: the name above → `["2026-12-08", "3f9a1c2e7b40"]`; `export-2026-12-08-3f9a1c2e7b40.CSV`, `export-2026-12-08-3f9a1c2e7b4.csv`, `notes.txt`, `export-2026-13-40-3f9a1c2e7b40.csv` → `null` (month 01–12, day 01–31; no calendar check beyond that).
  `export_records` cases `{name, text, expect, rendered?}` with `expect` `"ok"`, `"unreadable"` or `{"newer": 2}`: a valid record (installation `studyanalyzer`/`7c1e0b2a`/label with `é`, the name above, a full 64-hex `sha256` starting with the name's prefix, `size` 68000000, `downloaded_on` `2026-12-08`, `recorded_at` `2026-12-08T10:00:00Z`) round-trips to the same `rendered` text (two-space indent, trailing newline, keys in this order: `format`, `version`, `installation{app,id,label}`, `name`, `sha256`, `size`, `downloaded_on`, `recorded_at`); unreadable: not JSON, wrong `format`, `version` 0, `sha256` not matching the name's prefix, `name` not a copy name, `downloaded_on` differing from the name's date, `size` -1, a bad installation; `version` 2 → `{"newer": 2}`.
- [ ] **Step 2: Write both runners** (Rust as `library_contract.rs` loads `library_cases.json` with `include_str!`; Python as `test_library_contract.py`), one test per section per language: `export_names_match_the_fixture`, `export_records_match_the_fixture`. Run: `cargo test --test library_retraction_watch` and `uv run pytest tests/test_library_retraction_watch.py -v`. Expected: FAIL (not defined).
- [ ] **Step 3: Implement** the four functions and `ExportRecord` in both languages. `export_name` returns `LibraryError::BadName` (Python: the same error class `component` raises). Reuse `record.rs`'s `string`/`whole` style for the JSON reading; `Installation::new` validates the installation.
- [ ] **Step 4: Run both runners.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(library): Retraction Watch copy names and records (Rust and Python)`.

### Task 2: The store on disk, Rust

**Files:** Modify `rust/bmlib/src/library/retraction_watch.rs`,
`rust/bmlib/src/library/open.rs`, `mod.rs`; fixture section `scenarios`;
`rust/bmlib/tests/library_retraction_watch.rs`.

**Interfaces:** Consumes Task 1. Produces `ExportStore` and
`Library::retraction_watch` as above.

- [ ] **Step 1: Write the `scenarios` section.** Each `{name, setup?, steps, expect}`; a step is `{"op": "save", "text", "downloaded_on"}`, `{"op": "record_use", "app", "id", "copy": <index into the last list's copies, or "last_saved">}`, `{"op": "remove_unused", "keep": "last_saved"}`, `{"op": "list"}`, `{"op": "read", "copy": 0}`, `{"op": "write_raw", "path", "text"}` (setup: a stray file, a broken record, a changed copy, a placeholder `.name.icloud`). Expect per step: the `ExportCopy` names, the listing's copy names in order, problems as `{kind, ...}`, the removal's `removed`/`withheld`, or `{"error": "digest_mismatch"}`; and at the end `paths` (the tree, as `save_scenarios` lists it) and the records' JSON without `recorded_at`. Cases:
  - first save into an empty folder creates `retraction-watch/` and `records/`, the copy, no record;
  - the same bytes saved twice the same day → one file, the same `ExportCopy`;
  - order: copies of `2026-11-01`, `2026-12-08`, and two of `2026-12-08` → listed `2026-12-08` (higher name first, then the other), then `2026-11-01`;
  - A records the new copy while B's record names the old → `remove_unused(new)` removes nothing; B records the new → `remove_unused(new)` removes the old;
  - a broken record (`{`) → `withheld` set, nothing removed, problem `unreadable_record`;
  - a newer record (`version` 2) → withheld, problem `newer_record`;
  - a record placeholder `.studyanalyzer-x.json.icloud` → withheld, problem `record_not_downloaded`;
  - `keep` named in no record (sync lag) → kept; every other unlisted copy removed;
  - `notes.txt` and a temp file in the folder → problems `stray_entry`, `leftover_temp`; never removed;
  - a copy whose bytes were changed → `read` errors `digest_mismatch`; `list` still lists it;
  - a copy placeholder `.export-2026-12-08-….csv.icloud` → listed with `not_downloaded: true`;
  - a missing `retraction-watch/` → `list` returns empty, no error, and creates nothing.
- [ ] **Step 2: Write the Rust runner** `scenarios_match_the_fixture` (temp dir per case, as `save_scenarios_match_the_fixture`). Run: `cargo test --test library_retraction_watch`. Expected: FAIL.
- [ ] **Step 3: Implement `ExportStore`.** `save`: `export_name` from `sha256_hex(bytes)`, create the folder and `records/` if absent (`create_dir_new`), `write_once`, return the copy. `list`: `files::listing` of the folder (temps → `LeftoverTemp`, placeholders → a copy with `not_downloaded`, its size 0; other names that do not parse and are not `records`, and undecodable names → `StrayEntry`), then each `records/*.json` through `parse_export_record`, a record whose file name is not `<app>-<id>.json` of its own installation → `MisnamedRecord`. `read`: `files::read_bytes`, then the digest prefix check → `LibraryError::DigestMismatch { folder: "retraction-watch", name, expected: prefix, found: full }`. `record_use`: render and `write_replace` at `records/<app>-<id>.json` (`recorded_at` from `save.rs`'s `now()`, made `pub(super)`). `remove_unused`: `list`; any `UnreadableRecord`, `NewerRecord`, `MisnamedRecord` or `RecordNotDownloaded` → `withheld: Some(reason)`, nothing removed; else remove each copy whose name no record holds and that is not `keep`, a failure going into `failed`, never an `Err`. `Err` only when the folder itself cannot be listed.
- [ ] **Step 4: Run** `cargo test --test library_retraction_watch`. Expected: PASS. Then the whole crate's gates (Global Constraints). Expected: all pass.
- [ ] **Step 5: Commit** `feat(library): the Retraction Watch export's folder: save, list, read, record, remove unused`.

### Task 3: The store on disk, Python

**Files:** Modify `bmlib/library/retraction_watch.py`, `library.py`,
`__init__.py`; `tests/test_library_retraction_watch.py`.

**Interfaces:** Consumes Tasks 1–2's fixture. Produces the Python twin.

- [ ] **Step 1: Write the Python runner** `test_scenarios_match_the_fixture`, parametrised by case name. Run: `uv run pytest tests/test_library_retraction_watch.py -v`. Expected: FAIL.
- [ ] **Step 2: Implement** with `bmlib/library/files.py`'s twins of the same helpers, as Task 2 Step 3.
- [ ] **Step 3: Run** the runner, then the Python gates. Expected: all pass.
- [ ] **Step 4: Commit** `feat(library): the Retraction Watch export's folder in Python`.

### Task 4: The FFI

**Files:** Create `rust/bmlib-ffi/src/retraction_watch.rs`,
`rust/bmlib-ffi/src/retraction_watch_tests.rs`; modify `lib.rs`,
`library.rs`, `README.md` (a section *The Retraction Watch export* beside
*The shared paper library*).

**Interfaces:** Consumes Task 2. Produces, in the style of `library.rs`:
`#[uniffi::Object] RetractionWatchStore` with `#[uniffi::constructor] at(dir: String)`,
`dir() -> String`, `list() -> Result<ExportListing, LibraryError>`,
`save(bytes: Vec<u8>, downloaded_on: String) -> Result<ExportCopy, LibraryError>`,
`read(copy: ExportCopy) -> Result<ExportRead, LibraryError>`,
`record_use(who: Installation, copy: ExportCopy, sha256: String) -> Result<(), LibraryError>`,
`remove_unused(keep: ExportCopy) -> Result<ExportRemoval, LibraryError>`;
`PaperLibrary::retraction_watch() -> Arc<RetractionWatchStore>`;
`uniffi::Record`s `ExportCopy`, `ExportRecord`, `ExportListing`, `ExportRead`,
`ExportRemoval { removed: Vec<String>, failed: Vec<FailedRemoval>, withheld: Option<String> }`,
`FailedRemoval { name: String, reason: String }`; `uniffi::Enum ExportProblem`
with every core variant and field; the existing FFI `LibraryError`.

- [ ] **Step 1: Write the tests** in `retraction_watch_tests.rs`: `scenarios_match_the_fixture_through_the_ffi` (the fixture's `scenarios`, as `library_tests.rs` runs `save_scenarios`), and `every_export_problem_keeps_its_fields` (each core variant converts with every field, as `problems_keep_every_field`). Run: `cargo test -p bmlib-ffi retraction_watch`. Expected: FAIL.
- [ ] **Step 2: Implement** the conversions and the object.
- [ ] **Step 3: Run** the tests, then generate the Kotlin binding (README's *Android* commands) and `python3 rust/bmlib-ffi/scripts/check_kotlin_binding_names.py <the generated .kt>`. Expected: PASS, no name reported.
- [ ] **Step 4: Commit** `feat(ffi): the Retraction Watch export's folder`.

### Task 5: Docs and the PR

**Files:** `docs/manual/library.md`, `rust/bmlib/docs/manual/library.md` (a
section *The Retraction Watch export* naming the layout, the functions and
the removal rule with its safeguards), `CHANGELOG.md` and
`rust/bmlib/CHANGELOG.md` (*Added*, Unreleased), `HANDOVER.md`, `ROADMAP.md`.

- [ ] **Step 1: Write the docs**, reflowed to each file's width.
- [ ] **Step 2: Run every gate** (both languages, `set -o pipefail`). Expected: all pass.
- [ ] **Step 3: Commit, push, open the PR** against bmlib `main`, linking the bmlib issue filed for this work and StudyAnalyzer's design.
