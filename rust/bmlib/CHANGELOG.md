# Changelog

All notable changes to the `bmlib` **Rust crate** are documented here. The format
is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this
crate follows [Semantic Versioning](https://semver.org/).

The Python library is documented separately, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md).

## [Unreleased]

### Changed

- **A download that broke off is continued** (#1006). `embed::download_model`,
  `download_model_from` and `download_verified` keep their temporary file after
  an error whose `is_retryable()` is true, and the next call asks for the rest
  with a `Range` request. The size and sha256 are still checked over the whole
  file, and bytes that prove unusable are downloaded again from the start
  within the same call. A cancel, a panic in `progress` and any other error
  remove the file, as before. `progress` counts the bytes an earlier call
  fetched. The request now asks for the file uncompressed.

### Fixed

- **A download ended with its process no longer leaves its `.part` file for
  good** (#1008). The next call continues it, or removes it if the file is
  already there. Temporary files left by crate 0.7.0 and older are removed once
  they are a day old.

## [0.7.0] - 2027-01-02

Released with the Python library's 0.16.0, from the same merge commit. **OpenAI's
GPT-5 and GPT-6 models work, and a call's cost is a price or not known.** OpenAI
ends `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` on 2027-01-14, and crate
0.6.0 can talk to their successors only if an app adds them to
`reasoning_model_prefixes`, which this release removes. So an app that uses OpenAI
needs this release before that day. New beside them: agreement between raters, a
keychain on iOS, and the log lines of the condensation harness and the tier
manager.

A minor bump because public APIs break, gathered under *Changed — breaking*. The
data answer is the Python CHANGELOG's `[0.16.0]`: no stored text, embedding or
cached full text goes stale; a stored `find_passage` verdict may no longer hold
(`CONTRADICTION_RULES_VERSION` is 9).

The entries below that name bmlib-ffi concern the Swift and Kotlin bindings, which
are not on crates.io: from this version on they are published as a Swift package
and an Android library, under the crate's version, which may appear some time after
it. The rest are the crate's.

One Rust change is written up once, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md) under `[0.16.0]`: `find_passage` finds a
near-verbatim place past any number of verbatim ones it passed over (#972).

### Changed — breaking

- **Which models are reasoning models is decided by name, for the `openai`
  provider alone** (#730, #999), as in Python. `is_reasoning_model(provider,
  model)` replaces `LlmClient::is_reasoning_model` and the field
  `reasoning_model_prefixes`; `chat_body` and `chat_stream_body` ask it
  themselves, so their `is_reasoning` argument is gone. An `o3…` model of another
  provider is now sent `max_tokens` and `temperature`.
- **OpenAI's default model is `gpt-6-luna`** (#999), where it was `gpt-4o-mini`.
  **OpenAI ends `gpt-4o`, `gpt-4o-mini`, `gpt-4.1` and `gpt-4.1-mini` on
  2027-01-14**, so an app that names one of them must name another by then. Luna
  reasons before it answers, which counts against `max_tokens`; `think` set to
  `"none"` turns that off.
- **DeepSeek's default model is `deepseek-flash`, which thinks** (#995), as in
  Python. `deepseek-chat`, the default before, is an old name DeepSeek still
  answers with the same model, thinking off. A request that names no model now
  takes longer and writes more, for better answers
  (`spikes/deepseek-thinking/FINDINGS.md` in the repository); `think` set to
  `"false"` turns it off.
- **bmlib-ffi's contract is settled before an app pins a release** (#496; the
  maintainer's calls of 2026-12-28). A Swift or Kotlin app regenerates its
  bindings and changes its calls once:
  - **Every integer is signed.** A count, a size or a version is an `i64`
    (`Int64`, `Long`): `JatsArticle.suppressed_nested_articles`,
    `JatsError::NestingTooDeep`'s `depth` and `limit`, `FileEntry.size`, the
    copy's and the record's `size` in the Retraction Watch store, every
    `version` of `LibraryProblem`, `LibraryError` and the store's problem,
    `RetractionIndexBuild.skipped_rows` and `RetractionIndex::notice_count`.
    An HTTP status (`parse_crossref_retraction_response`, and the sketch's
    `ForeignHttpResponse.status` and `fetch_status`) and an index
    (`LibraryScan::group`) are an `i32` (`Int32`, `Int`). A status that is no
    HTTP status reaches bmlib as 0, so it is never read as a success, and a
    copy passed back with a negative size is refused as `BadName`.
    `scripts/check_kotlin_binding_names.py`, which CI's `ffi` job runs,
    fails on a binding that exports an unsigned type.
  - **`parse_jats_audited` takes `known_pmc_id` as an `Option`**, `None` for
    no id. An empty string still means none.
  - **The Retraction Watch store's types carry its name**: `ExportCopy`,
    `ExportRecord`, `ExportProblem`, `ExportListing`, `ExportRead`,
    `ExportRemoval` and `FailedRemoval` are `RetractionWatchCopy`,
    `RetractionWatchRecord`, `RetractionWatchProblem`,
    `RetractionWatchListing`, `RetractionWatchRead`, `RetractionWatchRemoval`
    and `RetractionWatchFailedRemoval`. `bmlib::library`'s own types keep
    their names.
  - **`JatsError` gains `Encoding`**, below. UniFFI 0.32.2 carries
    `#[non_exhaustive]` into its Rust scaffolding only, so a case added
    later is a breaking change for Swift and Kotlin too.

- **A call whose price bmlib does not know has no cost** (#996, #733, as in
  Python; the argument is the root `CHANGELOG.md`'s). `pricing::model_pricing`
  and `calculate_cost` answer an `Option`, and `fallback_pricing` is gone.
  `ModelPricing` is no longer `Copy` and gains `cached_input_cost`,
  `cache_write_cost` and `rules`, so one built field by field needs
  `..Default::default()`. `TokenUsageRecord::cost_usd` and
  `TokenTracker::record_usage`'s cost are an `Option<f64>`; `TokenUsageSummary`
  and `ModelUsage` gain `unpriced_calls`; `LLMResponse` gains
  `cached_input_tokens` and `cache_write_tokens`.

- **`quality::appraisal_file` refuses a reviewer's name of more than 80 code
  points** (#984, as in Python; the argument is the root `CHANGELOG.md`'s), in
  `read_appraisal_file` and `write_appraisal_file`. No signature changes. New
  constants `MAX_REVIEWER_NAME_CHARS` and `MAX_SHOWN_NAME_CHARS`.

### Added

- **`llm::refresh_prices`** (#996, as in Python): one provider's prices from
  OpenRouter's public list, over the `HttpClient` you give it, kept in a file
  Python reads too. Call it once when a key is saved and once at each start.
  `pricing::cost_of` and `call_cost` count cached input, cache writes, peak
  hours and long prompts; the built-in prices are the ones of 2027-01-01.
- **`secrets::KeyringVault` works on iOS** (StudyAnalyzer #74). The `keyring`
  feature did not compile there, and the `keyring` crate's `v1`, which the other
  platforms go through, refuses every entry on iOS, so the item is kept in the
  protected-data store directly: the app's own, not synced to iCloud, readable
  while the device is unlocked. The app needs an application identifier or a
  keychain access group in its entitlements. On Android there is still no store.
- **`quality::agreement`** (as in Python; the argument is the root
  `CHANGELOG.md`'s): `agreement_report` over `RecordSet`s (one per appraisal
  file, `RecordSet::from(file)`), `pool_tallies`, `read_tally`, `outcome_key`
  and `same_paper`. An unknown item, or a tally of another item's shape, panics
  where Python raises. Held to Python by `tests/fixtures/agreement.json`.
- **`quality::rob2_algorithm::risk_answer`**: which side of a signalling
  question points to a risk of bias.
- **bmlib-ffi as packages**: `hherb/bmlib-swift` (product `Bmlib`),
  `org.bmlib:bmlib-android` on Maven Central, and their files on the bmlib
  release (`.github/workflows/release-ffi.yml`). Each carries the third-party
  notices, the Apple slices a privacy manifest and the AAR its R8 keep rules.
  The Swift package declares `LibraryError: CustomStringConvertible`, so an app
  that moves to it removes its own.
- `build-xcframework.sh` builds its five targets in one cargo run; the binaries
  are byte-identical to the sequential build's.
- **bmlib-ffi parses a JATS document's bytes** (#491): `parse_jats_bytes` and
  `parse_jats_audited_bytes` decode as the crate's own tiers do
  (`jats_reader::decode`, which follows expat), so no app decodes a document
  itself. Bytes that are not text in one of expat's own encodings are
  `JatsError::Encoding`, not `Xml`.
- **bmlib-ffi says which build it is** (#493, #496): `bmlib_build_info()`
  returns the workspace version, the commit the binary was built from
  (`unknown` outside a git checkout), whether the Rust workspace held changes
  the commit does not, and `JATS_OUTPUT_VERSION`. That version is bumped with
  every change that can move what `parse_jats` returns, so an app that keeps
  parsed articles knows when to parse again; a test pins it to a digest of
  the reader's code (`jats_reader.rs`, `jats_text.rs`, `models.rs`, comment
  lines and blank lines aside). A new `build.rs` reads the commit from git.
- **The condensation harness and the tier manager log what Python logs**
  (#958), under Python's logger names, words and levels:
  - `context_processor::base`: a failed batch, a dropped item and a run that
    failed (ERROR); an oversized item skipped or truncated and the recursion
    ceiling (WARNING); a split, a partial result and too few results to
    consolidate (INFO); the batches made (DEBUG). An agent that refuses a digest
    for having lost part of the text (#906) now has the lost batch or item
    named in the log.
  - `context_processor::llm_processor`: extracted content that is not text, a
    confidence that cannot be read and an item of an unexpected type (WARNING);
    each extraction's length (DEBUG).
  - `quality`: which tier ran and what it gave, publication types that match no
    design, and a stored `created_at` that is not a string (DEBUG); a
    `RiskOfBiasItem` built or read with an unknown judgement (WARNING);
    `assess_batch`'s closing count (INFO).

  The `context`, `llm_processor`, `tiering` and `cochrane` oracles compare
  these lines with Python's.

### Changed

- **`ChatRequest::think` reaches DeepSeek** (#995), where it was ignored: an
  effort level as `reasoning_effort`, `"true"`, `"false"` and an integer as
  `thinking`.
- **Two agents' `DEFAULT_MAX_TOKENS` is higher** (#995), since a model's thinking
  counts against it: `quality_agent`'s 4,096 (1,024 before) and
  `cochrane_assessor`'s 16,384 (4,096 before). A model that allows less may
  refuse the request. `PicoAgent` keeps 4,096, no longer by way of the latter.

### Fixed

- **GPT-5 and GPT-6 models answer** (#999, as in Python). Every chat with one
  failed with a 400. They are sent `max_completion_tokens` and no `temperature`
  or `top_p`, and given tools, `reasoning_effort: "none"`. GPT-6 Astra, GPT-6.1
  Sol and their successors take no tools through this crate at all.
- **`think` set to `"true"`, `"false"` or a number is not sent to an OpenAI
  reasoning model** (#999, as in Python). It went out as
  `reasoning_effort: "true"`, which OpenAI refuses.
- **Gemini's thinking is counted as output** (#996, as in Python), and a
  streamed Gemini answer has its token counts.
- **`Embedder` packs at most 512 tokens into a batch**, where it packed 8192
  (#990); a longer text goes in a batch of its own. llama.cpp reserves the
  logits of every token in a batch, about 1 MB each, which an embedding never
  reads: 16 table-like chunks of 1,000 characters peaked at 8.1 GB on a Mac and
  failed on an iPhone 13 Pro Max. They take 0.8 GB on the Mac now, in half the
  time. A vector moves only by rounding (cosine 0.999999 or more), and
  `EMBEDDING_RECIPE_VERSION` stays 1. `llama-cpp-2` 0.1.161 still has the
  cause, so the pin does not move.
- **An appraisal file's refusal shows a member name to 80 code points, its
  control characters and line breaks escaped** (#984, as in Python), in
  `AppraisalFileError::path()` as in `reason()`.
- **A model confidence of `"nan"` is 0.0, as in Python**, where
  `context_processor::llm_processor::read_confidence` returned a NaN. A NaN
  passes no `min_confidence_threshold`, not even 0, so that batch's text was
  left out of the result.
- An empty stored `created_at` reads as `None`, as in Python.
- **`chat_json` retries a DeepSeek model's truncated or wrong-shape reply at
  temperature 0** (#731, PR #993 by @Anand0295, as in Python):
  `LlmClient::honours_temperature` is `false` for every DeepSeek model but
  `deepseek-chat`, since they ignore the temperature they are sent while they
  think, and they think by default. The request body is unchanged.

## [0.6.0] - 2026-12-28

Released with the Python library's 0.15.0, from the same merge commit.
**0.5.0 was never published**: it was cut with Python's 0.14.0, but crates.io
goes from 0.4.0 to this release, so a reader coming from 0.4.0 needs the
`[0.5.0]` section below as well as this one. **The full-text agents, and a
quote guard that reads what a quote says**, both languages built together
against shared fixtures: `quality` gains the PRISMA 2020 reporting agent, the
transparency agent with its registry-ID finder, RoB 2 a step at a time and
the appraisal file. `citations::find_passage` rejects a near match that
changes what the source says and locates quotes in scripts written without
spaces (`CONTRADICTION_RULES_VERSION` 8). The JATS reader reads tables whole,
a `<break/>` as white space, a contributor's roles and a script's digits in
Unicode's characters. `library` keeps the Retraction Watch export and reports
more of what a scan finds. `publications` fetches a Europe PMC record on the
day its full text arrives and again as its day ages. The crate also logs what
Python logs when a reply is refused or a tier gives nothing (#958).

A minor bump because public APIs break, gathered under *Changed — breaking*;
each entry carries the argument. The data answer is the Python CHANGELOG's
`[0.15.0]`: `RENDERER_VERSION` is 13 and the JATS, HTML and PDF canonical
versions are 8, 2 and 9, so cached full texts re-render and stored canonical
texts, with the chunks and quotes that point into them, re-derive; a stored
`find_passage` verdict may no longer hold; and a `europepmc` sync fetches its
days again.

These Rust changes are written up once, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md) under `[0.15.0]`, which carries the
argument:

- **The transparency agent**: `quality::transparency_agent`,
  `transparency_models` and `registry_ids`, with the wider registry-ID
  patterns and `WHOLE_ONLY_PATTERNS`.
- **The `omlx` provider** (`provider_specs()`).
- **`fold_char` keeps the kana voicing marks** (#946).
- **`EvidenceWeight::from_json` rebuilds each assessed outcome's ladder**
  (#813).

### Changed — breaking

- **PRISMA's `Judgement` is `PrismaJudgement`, and `bmlib::quality` exports
  it** (#911, as in Python; the maintainer's call of 2026-12-27). It shared
  its name with RoB 2's `Judgement`, which `bmlib::quality` exports, and was
  reached as `quality::prisma2020_models::Judgement` only. It is PRISMA's
  alone: the transparency agent's `StatementAssessment`, which held the same
  type, holds `transparency_models::StatementJudgement`, without
  `ReportedElsewhere`. The JSON of both is unchanged; a transparency reply
  saying `reported_elsewhere` is still refused, as an unknown judgement.
  Neither was in a release, so only an app pinned to a commit renames them.

- **A `label` holding U+061C, U+2028 or U+2029 is refused, and a folder name
  and a record's display text show each as a space** (#865 point 1, as in
  Python; the maintainer's call of 2026-12-27). The Arabic letter mark is
  one of Unicode's bidi controls, as U+200F is, and most renderers break the
  line at the line and paragraph separators, as at the newline already
  replaced. (In a folder name only U+061C is new: the two separators were
  already a space there, as whitespace.) One set serves all three uses, as
  before. **The cost**: a record whose installation's label holds one of the
  three, which 0.5.0 accepted, is no longer read. It is an
  `UnreadableRecord` problem, and the installation's next save, which needs
  another label, puts it aside as `.corrupt` and writes a record that does
  not list the paper's earlier files. Six cases in `library_cases.json`.

- **`library::Problem` gains `BidiControl { folder, file, field }`** (#865
  point 2, as in Python; the maintainer's call of 2026-12-28), as does
  bmlib-ffi's `LibraryProblem`: an exhaustive `match` needs the arm. A scan
  reports it once per record and field when a `title`, `first_author` or a
  file's `origin` held a bidirectional control as stored. The record is
  still used, with a space there; a plain control is not reported. It does
  not set bmlib-ffi's `FileUsers::complete` to `false`, and it does not
  refuse a save beside its folder. `parse_record` and `Record` are
  unchanged.

- **`library::Problem` gains `StrayFolder { folder, name }`** (#855, as in
  Python), as does bmlib-ffi's `LibraryProblem`: an exhaustive `match` needs
  the arm. A real folder in a paper folder, or in its `records/` (`name` is
  then `records/<name>`), was dropped by a scan with no problem; it is now
  reported, its contents still unread (a name starting with `.` is still
  ignored, as a file's is). It does not set bmlib-ffi's `FileUsers::complete`
  to `false`, and it does not refuse a save beside its folder. Where the
  file system folds case (macOS, Windows), a `Records/` folder is `records/`
  itself, whose records the scan reads, and not a stray folder.

- **`library::Problem` gains `SpecialFile { folder, name }`** (#778, as in
  Python), as does bmlib-ffi's `LibraryProblem`: an exhaustive `match` needs
  the arm. A link, FIFO, device or socket in a paper folder is reported as
  one and left out of `files_on_disk` (so `find_digest` no longer finds it),
  matching `read`, which refuses it. The library's file reads open with
  `O_NOFOLLOW | O_NONBLOCK` on Unix, so a link or FIFO swapped in after the
  `lstat` is refused, not followed or waited on; `libc` becomes a Unix
  dependency (it was already in the default build's tree, through `ureq`).

Breaks recorded under *Added* and *Fixed* below, each with its argument
there:

- **Four structs gain public fields**, so a struct literal must name them:
  `JATSAuthorInfo` (`roles`, #861), `FetchedRecord` (`source_record_id`,
  #794), `SourceDescriptor` (`ledger_param`, #793, and `recheck_age_percent`,
  #858) and `OtherMeasurement` (`second_look_retryable` and
  `second_look_status`, #816).
- **Three enums gain variants**, so an exhaustive `match` needs the arms:
  `Rob2RunError` (`WrongOutcome`, `InvalidDomains`, #816), `SettleDaysError`
  (`RecheckTooLarge`, `RecheckWithoutSettle`, #858) and `FetchReason`
  (`RecheckDue`, #858).
- **`rob2_d5_facts::read_second_look` returns
  `Result<pico_agent::QuoteCheck, String>`** (#956), not the found passages
  alone.
- **`days_needing_fetch` takes `recheck_age_percent` as its last argument**
  (#858).

### Added

- **CRediT roles in the JATS canonical text** (`jats-2`, as in Python; the
  argument is the root `CHANGELOG.md`'s). `JATSAuthorInfo` gains `roles`, the
  text of each `<role>` in an author's own `<contrib>` (**Breaking** for a
  struct literal), and bmlib-ffi's `JatsAuthor` the same field (a Swift or
  Kotlin memberwise constructor needs it). `canonical_from_jats` lays them
  out under `Author contributions`, after `Funding`. `JATS_CANONICAL_VERSION`
  went to 2 here, on its way to 5 (below). The reader now cuts a marker, an
  affiliation, a roster and a role from a contributor's own name as Python
  does.
- **A registry ID is checked against the quote given for it** (#876, as in
  Python; the argument is the root `CHANGELOG.md`'s).
  `RegistryId::id_in_quotes` is true when a located quote prints the ID, by
  `registry_ids::quote_holds_id`, which compares letters and digits only. An
  ID the model got wrong beside a real quote is kept, and reads false. The
  reply's JSON is unchanged.
- **IRCT and jRCT IDs, and an ID printed with a space** (#908, as in Python;
  the argument is the root `CHANGELOG.md`'s). `REGISTRY_PATTERNS` has 21
  entries (the module is unreleased): IRCT and jRCT are new, JPRN takes its
  registries' prefixes, and ten registries one white space between their
  letters and the number (`NCT 05167019`, `CRD 42020123456`).
  `is_registry_id` closes up one white space between a letter and a digit
  first.
- **An EU CT number is one ID with and without its fourth group** (#871, as
  in Python; the argument is the root `CHANGELOG.md`'s). IDs are compared
  without the last two digits, which count resubmissions; `quote_holds_id`
  compares the same way.
- **A word per character in scripts written without spaces** (as in Python;
  the argument is the root `CHANGELOG.md`'s). New:
  `fulltext::canonical::UNSPACED_SCRIPT_RANGES` and `is_unspaced_script`.
  `count_words`, `quality::quote_is_too_short` and the ellipsis pieces of
  `verify_quotes`, now counted by `count_words`, count each character of Han,
  kana, Thai, Lao, Khmer and Myanmar as a word.
- **An EU CT number under its own word, and an ID printed with a
  typographic dash** (#926, #927, as in Python; the argument is the root
  `CHANGELOG.md`'s). `REGISTRY_PATTERNS` has 23 entries; the new public
  `quality::registry_ids::DASHES` are read as `-` before any pattern is tried,
  so a found ID's `id` reads with `-` at the text's code-point offsets.
  ChiCTR's pattern is narrowed with it, so an ID stops at a dash before a
  word or a second ID.
- **`find_passage` takes a quoted phrase inside a run of Han** (#935, as in
  Python): an exact match's edge beside a character of a script written
  without spaces cuts nothing.

- **The Retraction Watch export in a library** (StudyAnalyzer's design
  `2026-12-08-overview-retraction-design.md` §4), both languages and the FFI:
  `Library.retraction_watch()` and `ExportStore` (a library's
  `retraction-watch/` or an app's own folder) with `list`, `save` (written
  once as `export-YYYY-MM-DD-<12 hex>.csv`), `read` (digest-checked),
  `record_use` (one `bmlib-retraction-watch-record` per installation) and
  `remove_unused`, which removes copies older than the one kept that no
  record names, and nothing while a record cannot be accounted for; `export_name`, `parse_export_name`,
  `parse_export_record`, `render_export_record`. Held together by
  `tests/fixtures/library_retraction_watch.json`. bmlib-ffi:
  `RetractionWatchStore`, `PaperLibrary.retraction_watch()`.

- **`quality::appraisal_file`** (as in Python; the argument is the root
  `CHANGELOG.md`'s): `read_appraisal_file` returning
  `Result<AppraisalFileRead, AppraisalFileError>`, `write_appraisal_file`, the
  types and the constants (format `bmlib.rob_appraisals`, version 1). A
  quote's `role` is a `String`, not an enum, and an unknown field is named as
  a JSON string. An object that gives a member name twice is refused with
  `has a repeated field "<name>"` at the object's path (#828; `Value` keeps
  the last copy only, so the reader walks the text a second time, building no
  values). A mark's or quote's text must be its span's length in code points,
  and a run is held to the appraisal it names when both are in the file
  (#829), as is an outcome's `from_proposed` to its first paired run's
  proposals, never repeated (#838). `AppraisalFileError`'s fields are private:
  `path()`, `reason()` and the new `detail()` (where in the bytes; `Display`
  is the message, and the `message` field is gone), and `AppraisalFile` has no
  `format` or `format_version` (the writer writes the constants; #830). The
  writer names a `num` that is not finite at its path. The shared
  `tests/fixtures/appraisal_file.json` (5 cases, 159 refusals, 36 raw
  refusals) runs as `cargo test --test appraisal_file_contract`. An outcome's
  result, a failure's `status` and a second look are held to what the models
  accept (#894; the rules and messages are the manual's): `ci_level` is a
  fraction, `n_analysed` fits 32 bits and a `status` is 100 to 599, with the
  fields still `Option<f64>` and `Option<u64>`. `MIN_HTTP_STATUS` and
  `MAX_HTTP_STATUS` are new constants.
  `serde_json`'s `float_roundtrip` feature is now on for the library's main
  dependency, so a float reads back exactly as Python reads it. Manual:
  `docs/manual/appraisal_file.md`.
- **`quality::allowed_answers(question)`** (as in Python; the argument is the
  root `CHANGELOG.md`'s): returns `&'static [Answer]`, all five in `Answer`'s
  order except `[Y, PY, PN, N]` for 3.2. It panics on an id that is not one of
  the 22 (a defect of the caller, as `question_text` does; Python raises
  `Rob2Error` of kind `UnknownQuestion`).
- **RoB 2 a step at a time** (as in Python; the argument is the root
  `CHANGELOG.md`'s). `quality::plan_rob2` and `Rob2Step`,
  `Rob2Step::from_json`, `Rob2Agent::assess_domain` with `Rob2Digests`,
  `Rob2Agent::escalate_outcome` returning `Rob2Escalation` (`NotNeeded`,
  `Asked`, `Failed`; a study that is not D1 or domains not in D2 to D5
  order are `Err(Rob2RunError::InvalidDomains)`, Python's `ValueError`,
  #816), `combine_outcome` (returning `Result<OutcomeRob2, String>`: those,
  and an escalation the domains do not fit, are an `Err`) and
  `Rob2RunError::WrongOutcome` and `InvalidDomains` (**Breaking** for an
  exhaustive `match` on `Rob2RunError`, which is not `#[non_exhaustive]`).
  `design_prompt_chars`, `outcome_prompt_chars` and `domain_prompt_chars`
  (`Result<usize, String>`) measure each step's prompt without the paper.
  `LlmQueryCondenser` gains `with_progress(callback)`, as Python's takes
  `progress`. As in Python (#816): `evidence_weight::assess_outcome`
  (re-exported from `quality`), the step after `combine_outcome`, and
  `OtherMeasurement`'s `second_look_retryable` and `second_look_status`
  (**Breaking** for a struct literal).
- **A PRISMA 2020 reporting agent** (as in Python; the argument is the root
  `CHANGELOG.md`'s). `quality::prisma2020_checklist` (`CHECKLIST`, `item`,
  `KEY_ITEMS`, `ChecklistItem`, `ChecklistSection`), `prisma2020_parts`
  (`plan_parts`, `PartPlan`, `PartsError`, `part_query`,
  `PART_OVERHEAD_CHARS`), `prisma2020_models` (`read_part_reply`,
  `shown_judgement`, `ItemAssessment`, `PartAssessment`, `PrismaJudgement`,
  `Suitability`, and, by module path only since PICO's shares the name,
  `read_suitability`) and `prisma2020_agent`: `Prisma2020Agent::new(chat)`
  with `PicoAgent`'s builders (`with_condenser`, taking the existing
  `QueryCondenser` seam, `with_stop`, `with_temperature`, `with_max_tokens`,
  `with_max_retries`, `with_condense_config`), `check_suitability`,
  `prepare_part` and `assess_part` (a digest condensed for other items is
  `InvalidItems`); `PrismaPrepared` (with `condensed_for`);
  `PrismaCondenser::new(model, temperature, max_tokens)` with
  `with_progress`; `part_prompt_chars` and `suitability_prompt_chars`, which
  count the `JSON_CORRECTION_NOTE` a retry adds; the prompt constants
  (`SUITABILITY_TASK_PROMPT` and `SUITABILITY_RESPONSE_FORMAT` by module path
  only). `PrismaError` has `PicoError`'s variants and kinds,
  plus `InvalidItems` (`"invalid_items"`, Python's `ValueError`) and `Parts`
  (`"parts"`, `From<PartsError>`). The default `max_tokens` is
  `full_text_agent::DEFAULT_MAX_TOKENS` (16384), a part's reply being long.
  `PartAssessment::unasked` lists the ids a reply answered that were not
  asked, in the reply's order (#807). A negative-zero id reads as `"0"`, as
  in Python.

### Changed

- `Rob2Agent::assess` now reads the stop before every domain, so a stop set
  mid-run ends the run as `Stopped` even when its remaining steps would
  send no request (a cached failed digest); before, such a run came back
  complete although the stop was set. Nothing else about its results
  changes.

### Fixed

- **`find_passage` finds a near-verbatim place past any number of verbatim ones
  it passed over** (#972, as in Python; the argument is the root
  `CHANGELOG.md`'s). Five occurrences passed over took every place the search
  tries; a seed found inside one no longer votes. A stored verdict can move both
  ways: `CONTRADICTION_RULES_VERSION` is 9.
- **A blank title or first author in a record is a gap a save fills** (#865
  point 3, as in Python; the argument is the root `CHANGELOG.md`'s). One
  made only of replaced characters was stored as a space and kept a real
  value out for good. Blank is Python's `str.strip()` leaving nothing; with
  no value given the blank stays.
- **`find_passage` looks past an opening article the window left out** (#971,
  as in Python; the argument is the root `CHANGELOG.md`'s). A passage that
  opens with an article was located one word in where the source joins a
  negation to that article (`Non-a priori …`), and so was cited for the
  opposite claim. It is now rejected with `PassageContradiction::Negation`
  and the window's similarity. `CONTRADICTION_RULES_VERSION` is 8.
- **`find_passage` looks for a near-verbatim place when every verbatim one is
  passed over** (#968, as in Python; the argument is the root
  `CHANGELOG.md`'s). A passage whose every exact occurrence starts just past a
  negation (#950) or loses an exponent (#528) is no longer rejected there: the
  fuzzy search runs for another place, where a window that overlaps one of
  those occurrences is no candidate, and a place it accepts is the match.
  When it accepts none the result is as before, similarity 1.0 with
  `PassageContradiction::Negation` or `Number`. `CONTRADICTION_RULES_VERSION`
  is 7.
- **RoB 2 D5: `found: false` beside a quote that is in the paper is asked for
  again** (#960, as in Python; the argument is the root `CHANGELOG.md`'s).
  `rob2_d5_facts::read_second_look` refuses such a reply, naming the passage
  found before the quotes lost; refused twice, the measurement is undecided
  where it read missing.
- **When every reply is refused, the error names each refusal** (#958's second
  option, as in Python). `full_text_agent::ask_until_readable` and
  `pico_agent`'s retry carried only the last refusal's message; it now reads
  `…: 2 replies could not be read: reply 1: …; reply 2: …`, and two replies
  refused for the same reason name it once, as before.
- **What a model's reply lost, and why a condensation or a tier gave
  nothing, is logged as Python logs it** (#958). Only log lines change; no
  result does.
  - A field of a reply that is present and of the wrong type is logged at
    DEBUG, naming the field (`Reading sample_size as unstated: the answer was
    a bool`), as are dropped list members, dropped `group_sizes` entries and a
    design outside the vocabulary, under `bmlib.quality._json_fields`: Tiers 2
    to 4 and PICO. An unusable confidence stays a WARNING, and a blinding value
    outside the vocabulary is not logged, as in Python.
  - A refused condensation is logged at WARNING (`Could not condense the text
    of …: …`) by the full-text agents, PICO and PRISMA 2020, under
    `bmlib.quality._condense`. The Cochrane assessor's own line (#928) moves
    to that target, except for an empty digest and a missing condenser. The
    agents do not log an empty digest, as in Python (#925), nor a stop (#930).
  - `StudyClassifier` logs a failed request and an empty paper, and
    `CochraneAssessor` those, each unusable reply, and an assessment discarded
    for its confidence (INFO); both returned nothing in silence. A judgement
    outside the vocabulary is a WARNING under `bmlib.quality.cochrane_models`.
    Neither they nor `QualityAgent` log a request the host's stop refused, nor
    one that failed while the stop was set.
  - `manager::assess` logs at INFO a Tier 3 answer it discards because it
    names no study design, and what it falls back to.
  - An unusable confidence, a quote too short to search and PRISMA's unasked
    or unreadable items are printed as Python's `repr` prints them, where they
    were JSON and Rust's `Debug`.
  - The `quality_llm`, `cochrane_assessor` and `pico_agent` oracles compare
    every `bmlib.quality` log line their cases reach. No case reaches a failed
    request, an empty paper, an unusable Cochrane reply or an assessment
    discarded for its confidence: `tests/quality_agents.rs` pins those lines
    in Rust alone.
- **Text shown as Python's `repr` is quoted and escaped as Python does it**
  (found by #958's review). It was put between single quotes and never
  escaped, so a line break in a title or a model's reply broke a log line or
  an error message in two, and `it's` read `'it's'`. It is now `"it's"`, and
  line breaks and other unprintable characters are escaped (`\n`, `\x1b`).
  The same text inside a list or an object, which a template can render into a
  prompt, follows.
- **A stop that only the chat or the condenser holds ends the run** (#963).
  A host can give its stop flag to the chat (`LlmChat::with_stop`), to the
  condenser's model (`LlmContextModel::with_stop`) and to the agent. Given to
  the chat alone, the refused request came back as `RequestFailed` (`failed
  after 1 attempt(s): stopped before the next request was sent`); given to the
  condenser's model alone, the refused condensation came back as
  `CondensationFailed`. A RoB 2 run then went on to its next domain, and since
  #958's log lines logged each one at WARNING. `JsonChat` and
  `QueryCondenser` gain `stop_requested()` (default `false`, so no
  implementation breaks), which `LlmChat`, `LlmQueryCondenser` and
  `PrismaCondenser` answer from their flag. Both retry loops
  (`full_text_agent::ask_until_readable`, `pico_agent`'s) read any failure
  while the chat's is set as the stop, and both condense steps ask the
  condenser; RoB 2 asks both before each domain. A chat that wraps another and
  forwards no `stop_requested()` still stops on a refusal, a
  `ChatJsonError::Transport` whose whole message is `STOPPED_MESSAGE`. Each of
  the six full-text agents ends in its own stopped error (`PicoError::Stopped`,
  `PrismaError::Stopped`, `ProposalError::Stopped`, `Rob2RunError::Stopped`)
  and logs nothing. **For a host that gave the flag to the chat alone**,
  `Rob2Agent::assess` and `assess_unattended` now return that error where they
  returned `Ok` with the remaining domains failed. Python's agent is its own
  chat, so it has one flag and needed no change. Not changed:
  `CochraneAssessor`, `QualityAgent` and `StudyClassifier` hold no stop, and
  a refused request is a failed assessment to the first and an unclassified
  one to the other two.
- **A citation mark hides no phrase from the extractors or the RoB 2 D5
  checks** (#957, as in Python; the argument is the root `CHANGELOG.md`'s).
  A run of raised digits that no letter, digit or underscore follows
  (`trial¹²`, `2019³`) reads as spaces in `quality::extractors` and
  `quality::rob2_d5_checks`, so `randomized controlled trial¹²` is an RCT and
  `power calculation¹² was not performed` is denied. A raised digit before a
  letter (`¹⁵N`) and a lowered one (`N₅₀`) are left. `find_sample_size` reads
  a marked count (`N = 1,457¹`) and refuses a `10` with a raised digit or
  sign on it (`n = 10³`). No signature changes, and the evidence a signal
  records is the text's own.

- **`iter_keyword_positions` no longer panics on a keyword that holds a
  backslash before a `b` or a `w`** (found beside #957; Rust only). The
  escaped keyword went through the rewriting of `\b` and `\w` that the
  module's own patterns need, which cut `a\\b` into a pattern that does not
  compile. A keyword is now compiled as escaped: `a\b` is found at 4 in
  `see a\b here`, as Python finds it.

- **RoB 2 D5: a quote the second look lost is kept, with its reason** (#956,
  as in Python; the argument is the root `CHANGELOG.md`'s). **Breaking**:
  `rob2_d5_facts::read_second_look` returns
  `Result<pico_agent::QuoteCheck, String>` (found, not found, contradicted,
  dropped), not the found passages alone. The agent adds the last three to the
  `OtherMeasurement`'s own lists, and the error for a `found: true` reply with
  no quote found names each quote and why. A `found: false` reply's quotes are
  checked too and those lost are kept; one found in the paper makes the reply
  refused (#960, above).
- **A refused reply and a failed RoB 2 call are logged, as Python logs them**
  (#958's first option). `full_text_agent::ask_until_readable` and
  `pico_agent`'s retry log each reply the reader refuses at WARNING
  (`Unusable reply for … (attempt 1/2): …`); they logged nothing, so a refusal
  that the next reply made good left no trace. The target is
  `bmlib.quality.pico_agent` for PICO and `bmlib.quality._full_text_agent` for
  every other agent, PRISMA 2020 included: it shares PICO's retry here, and
  Python's asks through the shared base. `Rob2Agent` logs a failed domain or D5
  facts call (`… not assessed: …`) and a failed second look or escalation
  (`… not had: …`) at WARNING under `bmlib.quality.rob2_agent`; a stop is not
  logged. `verify_quotes` logs a `quotes` that is not a list at DEBUG under
  `bmlib.quality.pico_agent`. No result changes. The unit tests read the
  records with `tests/common/log_capture.rs`.
- **`find_passage` lets a quote leave out a superscript citation mark** (#954,
  as in Python; the argument is the root `CHANGELOG.md`'s): `mortality.` for a
  source's `mortality.¹²`, but not `2010` for `2010¹²`, `m` for `m²` or `height`
  for `height²`. `MARKED_WORD_MIN_LETTERS` is new, and
  `CONTRADICTION_RULES_VERSION` is 6.
- **`find_passage` rejects a quote that runs an exponent into its number**
  (#528, as in Python; the argument is the root `CHANGELOG.md`'s). `103` for a
  source's `10³` comes back with `PassageContradiction::Number`, at similarity
  1.0 when the rest is verbatim. `10³` for a source's `103` is still accepted.
  `CONTRADICTION_RULES_VERSION` is 5.
- **`find_passage` rejects a quote that starts just past a negation and reads
  as a whole sentence** (#950, as in Python; the argument is the root
  `CHANGELOG.md`'s). `Adverse events were observed.` from a source saying `No
  adverse events were observed.` comes back with
  `PassageContradiction::Negation`, at similarity 1.0 when it is verbatim. A
  clause quoted without a closing full stop or a capital of its own is still
  accepted. `CONTRADICTION_RULES_VERSION` is 4.
- **`find_passage` locates a near-verbatim quote in a script written without
  spaces, and rejects a word replaced at the quote's very start or end** (#946,
  as in Python; the argument is the root `CHANGELOG.md`'s). `NUMBER_WORDS`,
  `NEGATION_WORDS` and `DIRECTION_WORDS` hold Chinese and Japanese characters,
  `UNSPACED_NEGATIONS` is new, and `CONTRADICTION_RULES_VERSION` is 3.
  `fold_char` keeps the kana voicing marks, so `がん` no longer matches `かん`.
- **`find_passage` rejects a quote that replaces or moves a word, or changes a
  spelled-out number** (#651, as in Python; the argument is the root
  `CHANGELOG.md`'s). `PassageContradiction::Word` (`"word"`) is new
  (`#[non_exhaustive]`, so no match breaks, but a caller that reads a stored
  name back must add it), `Number` covers the new `NUMBER_WORDS`, and
  `ARTICLES` is public beside it.
- **A PDF title in Cyrillic, Greek or Korean is read** (#940, as in Python;
  `"pdf-9"`; the argument and the measurements are the root `CHANGELOG.md`'s).
  `titles::normalise` lets a token hold Cyrillic and Hangul letters beside
  ASCII's, and Greek letters `GREEK_WORD_MIN_LETTERS` (3, new) or more
  together; a final `ς` reads as `σ`, U+2206 as `Δ` and U+318D as a
  separator. **`titles::is_combining_mark` changes**: a combining mark is
  now any character with a canonical combining class, which is what Python
  asks. The four named blocks it was differed both ways: a Cyrillic titlo
  (U+0483) or a mark of the Combining Diacritical Marks Supplement split the
  word it sat in, and an enclosing circle (U+20DD) joined two. The oracle
  now holds every code point of the Greek, Cyrillic and Hangul jamo blocks
  to Python's answer. **`titles::close_line_break_hyphens` changes** too: it
  takes the whole run of whitespace around the break, as Python does, where a
  line number inside a hyphenated break or a no-break space beside it kept the
  word split in Rust alone.
- **An exponent is no longer run into its number** (#952, as in Python; the
  argument is the root `CHANGELOG.md`'s). The JATS reader and
  `canonical_from_html` print the digits of a `<sup>` or `<sub>`, with at most
  one sign, as Unicode's superscript or subscript characters: `10³` for
  `10<sup>3</sup>`, which read `103`. `jats_text::script_digits` is the rule.
  `JATS_CANONICAL_VERSION` is 8 and `HTML_CANONICAL_VERSION` 2, so stored
  canonical texts of either format are stale.
- **A `<role>` is read as a name is** (#861, as in Python; `"jats-7"`; the
  argument is the root `CHANGELOG.md`'s). A marker inside a `<role>` is cut
  from it, and a `<role>` inside the contributor's `<bio>` or
  `<author-comment>` is not read as theirs. Rust alone: the link a figure or
  table `<xref>` leaves in a contributor's own name is cut too, as Python
  always did (`The ABC[Fig 1](#f1) Group` was the name).
- **The Cochrane assessor does not log a host's stop as a failure, and says
  when it has no condenser** (#930, Rust only; Python's assessor has neither
  path). `Condenser` gains `stop_requested()`, false by default, and
  `LlmCondenser` answers with its model's: a condensation refused while it
  is true logs no WARNING (the stop rule of #642). An oversized text and no
  condenser configured now logs `Could not condense the text of <label>: no
  condenser configured`, where it returned `None` in silence.
- **A PDF title in a script without spaces is read, and section headings in
  ten other languages** (#931, #932, as in Python; `"pdf-8"`).
  `titles::normalise` makes each letter of a script written without spaces a
  token of its own, and `SECTION_PATTERNS` gains the 112 non-English
  headings Python's table has, in its order; `match_section_type` reads a
  heading in NFC and drops a trailing full-width colon. The Python CHANGELOG
  has the survey's numbers.
- **`match_section_type` reads a heading as Python does** (found by #932's
  review, older than it). The word-bounded fallback used `regex`'s Unicode
  `\b`, for which `①` and `¹` are not word characters and a combining mark
  is; Python's `\b` is the reverse, so `"①方法"` and `"Résultats¹"` were
  found at 0.7 in Rust alone. And Python's case-insensitive match equates
  `ı` with `i`, which `regex` does not. Both now follow Python, pinned by
  the oracle.
- **The Cochrane assessor says why it refused a condensation** (#928, as in
  Python). `assess` returned `None` for a refused condensation and logged
  nothing; it now logs one WARNING, `Could not condense the text of <label>:
  <reason>`: a failed run or a digest over the budget under the target
  `bmlib.quality._condense`, an empty digest under
  `bmlib.quality.cochrane_assessor`.

- **An appraisal file of many paired records is read in linear time** (#907),
  as in Python (the argument is the root `CHANGELOG.md`'s). `check_pairing`
  looks each run's appraisal up by uuid instead of scanning every appraisal
  for every run. Refusals and messages are unchanged. The shared fixture gains
  an appraisal with domains and overalls for two outcomes (#912).

- **An oversized item cut at a sentence break is no longer skipped** (#892), as
  in Python (the argument is the root `CHANGELOG.md`'s). `Item` gains
  `content_chars()`, the length `split` cuts against, with a default that says
  nothing; `TextItem`, `ConsolidatedItemRef` and `ChunkItem` implement it, and
  `split_to_fit` takes the measured overflow off the longest piece cut. An
  `Item` of your own that splits at a text boundary should implement it too.

- **A `europepmc` record that starts matching after its day settled is fetched**
  (#858), as in Python (the argument is the root `CHANGELOG.md`'s).
  `SourceDescriptor` gains `recheck_age_percent` (**Breaking** for a struct
  literal; `0` from `SourceDescriptor::new`), which `europepmc` declares as
  `EUROPEPMC_RECHECK_AGE_PERCENT` (50), and `days_needing_fetch` takes it as its
  last argument (**Breaking**). A day offered by it carries
  `FetchReason::RecheckDue`. `check_settle_days` refuses one above
  `MAX_RECHECK_AGE_PERCENT` (1000) or without a settle period:
  `SettleDaysError` gains `RecheckTooLarge` and `RecheckWithoutSettle`
  (**Breaking** for an exhaustive match).
- **A cell that spans rows is read** (#885, as in Python; the rules and the
  figures are in the root `CHANGELOG.md`). `rowspan` was ignored, so the cells
  after a spanned column stood one column to the left. The spanning cell's text
  now stands in every row it covers, in `header_rows`, `body_rows`,
  `html_content` and the canonical text, here and in bmlib-ffi. No field is
  added. `JatsReport::warnings` gains a line for spans that contradict the row
  under them and one for spans dropped at the bound, and the line for a refused
  span is reworded. `JATS_CANONICAL_VERSION` is 6, so stored canonical texts of
  an earlier version, and the chunks, embeddings and citations pointing into
  them, re-derive.
- **The `<table>`s of one `<table-wrap>` are read whole and kept apart**
  (#873, as in Python; the figures are in the root `CHANGELOG.md`).
  `html_content` cut every row wider than the table's first rows, and several
  `<table>`s in one `<table-wrap>` (the panels of one table) were pooled, all
  their header rows before all their body rows. No cell with text is cut now,
  and `html_content` holds one `<table>` per deposited one.
  `header_rows` is the first one's header; `body_rows` holds the rest in the
  document's order, a later panel's header rows directly above the rows they
  head. A panel without a header prints without one, and only a table's first
  row can head it where there is no `<thead>`. No field is added, in the crate or in bmlib-ffi.
  `JATS_CANONICAL_VERSION` is 5, so stored `jats-1` to `jats-4` canonical
  texts, and the chunks, embeddings and citations pointing into them,
  re-derive.
- **Many markers in one `<aff>` no longer slow the JATS reader to a crawl**
  (#883, as in Python; the argument is the root `CHANGELOG.md`'s): a `<sup>`
  no longer reads the affiliation's whole segment again, and its cuts are
  made once. Nothing a document reads moves.
- **Many empty elements in one paragraph no longer slow the JATS reader to a
  crawl** (#879, as in Python; the argument is the root `CHANGELOG.md`'s): the
  close of an element without a text buffer of its own copied and normalised
  its parent's whole buffer. 8,000 in one `<p>` took 0.7 to 3.3 s, now 2 to
  142 ms. Nothing a document reads moves.
- **A record a peer has just replaced is read, not called unreadable** (#898),
  as in Python (the argument is the root `CHANGELOG.md`'s): `library`'s
  reader no longer compares the open file's device and inode with the ones
  its `lstat` saw.

- **The paragraphs and list items of one table cell are parted** (#877, as in
  Python; the figures are in the root `CHANGELOG.md`). A cell collected its
  text with nothing between one block and the next, so
  `<p>64 (8.5)</p><p>67 (9.6)</p>` read `64 (8.5)67 (9.6)` and a list read
  `onetwo`. A `<p>`'s edge is read as a `<break/>` is, so a word broken over
  two paragraphs goes on (`leuke-` / `mia` reads `leuke-mia`); the edge of a
  `<list-item>`, a `<label>`, a `<title>` or another line of its own is
  always white space. `JATS_CANONICAL_VERSION` is 4, so stored `jats-1` to
  `jats-3` canonical texts, and the chunks, embeddings and citations
  pointing into them, re-derive.
- **`quality::covered_start(&design)` is public** (#896), as in Python: the
  rule `assess_unattended` returns `NotCovered` on, and the `start` a step
  caller passes to `assess_outcome`. `start_level` alone ignores the layout
  and starts a cluster or crossover trial at `High`.

- **A registry ID the model names in two spellings is one entry** (#872,
  as in Python; `read_transparency_reply`). An accepted ID equal to an
  earlier one by `registry_ids`' rules (case, white space, a PROSPERO
  word, EudraCT and its connectors, ANZCTR's `p`) is folded into it: the
  first spelling is kept, with the quotes of both (each span once).
  `NCT01234567` named twice, or `ACTRN12620000034932p` and
  `ACTRN12620000034932`, were two entries. Shared fixture cases
  `folded_ids`, `folded_results`, `folded_prefix_words` and
  `refused_not_folded`.
- **A `<break/>` is white space between the words beside it** (#868, #874,
  as in Python; the figures are in the root `CHANGELOG.md`). The reader had
  no arm for the element, so `Recruiting<break/>NCT04248998` in a table cell
  read `RecruitingNCT04248998`; it is now one space, in a cell, a title, a
  heading, an affiliation, a caption and a cited field alike. A word broken
  after a hyphen or a slash goes on (`anti-<break/>inflammatory` still reads
  `anti-inflammatory`), and the minus sign on a marker keeps its space
  (`47 ER+; 25 ER-<break/>42 PR+` reads `ER- 42`): a table cell's breaks
  are settled when its table ends. `JATS_CANONICAL_VERSION` is 3, so stored
  `jats-1` and `jats-2` canonical texts, and the chunks, embeddings and
  citations pointing into them, re-derive.

- **Three printed forms of a registry ID are read** (#867, #869, as in
  Python; the figures are in the root `CHANGELOG.md`). An OSF ID in capitals
  (`10.17605/OSF.IO/ABC12`) is found. An EU CT number under the EudraCT word
  (`EudraCT 2023-507370-41-00`) is read whole, where it was read as the
  EudraCT number `2023-507370-41`. `is_registry_id` accepts ANZCTR's
  `ACTRN12620000034932p`, and the `p` no longer makes it a different ID from
  the text's. `REGISTRY_PATTERNS` holds 19 patterns and `WHOLE_ONLY_PATTERNS`
  2.
  - **Rust only**: U+001C to U+001F between a registry word and its number,
    or inside a named ID, are white space as in Python. `EudraCT`, U+001C
    and a number held no ID in Rust and one in Python.
- **A registry ID is not cut out of a longer number or path** (#860, both
  languages). `find_registry_ids` and `registry_ids_found` took the first
  eight digits of `NCT123456789` as an ID, an EU CT number out of a longer
  run of digits, and `osf.io/prepr` out of `osf.io/preprints`. A match is
  now refused when the same kind of ASCII character runs on past it: a digit
  directly before its first digit or after its last, or a letter directly
  after its last letter. The checks are ASCII, so an ID set against CJK text
  or a superscript note marker (`NCT12345678¹`) is still found.
  - **Not a word boundary**, which the issue asked for and which was
    measured. A letter set against an ID is, in real papers, a lost space, a
    neighbouring ID or a suffix (`RecruitingNCT04248998`,
    `NCT03785964NCT04871282`, `ACTRN12620000034932p`). Over the canonical
    text of the 97,909 articles of PMC's
    `oa_comm_xml.PMC012xxxxxx.baseline.2025-06-26`, `main` finds 32,115
    matches in 8,986 articles. A word boundary on both sides loses 964 of
    them in 331 articles and gains none, and 632 of those are IDs this rule
    keeps (544 `NCT`, 49 OSF, 24 `ACTRN`, 15 others). This rule refuses 144:
    39 OSF site paths, 2 runs of dates and 103 with a digit directly after.
    On the 8,118 articles of the served Europe PMC bundle
    `PMC10030002_PMC10040000` the two lose 40 and 6 of 2,303.
  - **PROSPERO's number is 11 or 12 digits** (`CRD420251058284`, as issued
    since 2025), in running text and in `is_registry_id`. The 11-digit
    pattern read a false ID out of each: 188 in that package are now read
    in full.
  - **A `ChiCTR` ID ends at an ASCII letter or digit**: it keeps no trailing
    hyphen and no CJK word set against it, a bare `ChiCTR-` is no ID
    (`is_registry_id` refuses both too), and Python and Rust no longer
    differ on `ChiCTR2100000001¹`.
  - **The cost**: an ID with a plain digit set directly against it is not
    found, since nothing tells it from a longer number. That is 54 of the
    package's 32,115 matches, most of them a reference number printed as a
    superscript (`NCT01626495` and note 57 read `NCT0162649557`).
  - #868 (a `<break/>` welds the words on either side, which is where most
    of those welded IDs come from), #867 and #869 are in the entries above.
- **A record's title, first author and origin carry no control or bidi
  characters** (#755 item 4, both languages). They are shown to people, the
  manual clear among other places, and another app may have written them: a
  right-to-left override in a title could make a "remove this folder?"
  prompt read as another paper. Each such character (Unicode Cc, U+061C,
  U+200E, U+200F, U+2028, U+2029, U+202A-202E and U+2066-2069: the ones a
  folder name turns into a space) is now a space when a record is written
  and when it is read, so none of the three fields makes a save refused or a
  record unreadable. Nothing else is normalised: runs are not collapsed and
  edges are not trimmed. A record holding such a character is rewritten
  clean the next time its installation saves, records or releases a file of
  that paper. The installation's `label` is still refused. U+061C, U+2028
  and U+2029 are in the set since #865 point 1 (the maintainer's call of
  2026-12-27), which does make a record whose label holds one unreadable
  (under *Changed — breaking* above).
- **Removing a folder that sits at a source file's name is an `Io` error,
  not `ReadOnly`** (#857, both languages and the FFI). `remove_file` on a
  `FileRef` whose file had been replaced by a folder unlinked it, which macOS
  refuses with `EPERM`, so the library was reported read-only; Linux said
  `Io`. It now checks first and refuses with `Io` "not a regular file", as
  `read` does, on every system. Nothing was ever deleted. The shared
  `special_entries` cases now also pin that a folder at a source file's name
  fails `save` and `record_use`, that a folder at the installation's own
  record name fails `save` and `release` and is kept, that a link to a folder
  at a source file's name is removed and not followed, and the order of
  several problem kinds in one folder; `library_retraction_watch.json` pins
  that a folder in the store's `records/` withholds `remove_unused`, now
  through the FFI too.

- **`Library::release` no longer rewrites a record through a linked `records/`**
  (#901, both languages). `save` and `record_use` refused a paper folder
  whose `records/` is a symbolic link; `release` read the installation's
  record through it and wrote the changed record back, outside the library.
  It now returns `LibraryError::Io` "not a folder" and writes nothing. Pinned
  by a new `special_entries` case.

- `Library::release` gives an own record it cannot read for an OS reason
  (one that is a link, say) the same `the record is not readable: ` prefix
  as Python, as it already did for a record that is not UTF-8 or does not
  parse. The shared `special_entries` case now matches that reason exactly.

- **One unreadable PRISMA judgement no longer discards its part, and a quote
  too short to back a claim is not searched** (#910, as in Python; the
  argument is the root `CHANGELOG.md`'s). `read_part_reply` lists the item in
  `PartAssessment::missing` with a WARN; `verify_quotes` lists a quote
  `quote_is_too_short` refuses in its not-found list. New:
  `quality::QUOTE_MIN_WORDS` and `quality::quote_is_too_short`.

- **A digest that lost part of the paper is refused by the agents that cannot
  say so** (#906, as in Python; the argument is the root `CHANGELOG.md`'s).
  `condense_once`, shared by the RoB 2, design, outcome and transparency
  agents, gives the condenser `continue_on_error: false`, and returns
  `Failure::CondensationFailed` for a digest whose status is still
  `ProcessingStatus::Partial`. A `Rob2Digests` does not keep the failure, so
  a retry condenses again.

- **A transparency re-check that finds nothing reads `not_reported`** (#909,
  as in Python; the argument is the root `CHANGELOG.md`'s).
  `TransparencyAgent::recheck` answers a statement `not_reported` (no quote,
  `EMPTY_DIGEST_EXPLANATION`) when the condensation read every batch and kept
  nothing, without a request; `assess` and every other caller of
  `condense_once` still refuse that digest as `CondensationFailed`.

- **`remove_unused` refuses a copy to keep that is not what it says** (#902,
  both languages and the FFI; the store is unreleased). `ExportStore`'s one
  delete did not check `keep` as `read` and `record_use` do, and compares days
  as text, so a `keep` whose day carried a time removed a copy of the same
  day. It now returns `LibraryError::BadName` before it lists anything. The manuals tell
  an app to check a download before `record_use`: `read` cannot tell a
  download cut short, and `remove_unused` would then remove the last good
  copy. One new scenario in `library_retraction_watch.json`.

- **A library save beside a JATS in an encoding bmlib does not read fails
  closed** (#849, both languages; the argument is the root `CHANGELOG.md`'s).
  `Library::save` and `record_use` return `LibraryError::Io` when the JATS
  being saved, or one a record in the folder lists, declares a name outside
  expat's six, where they warned and passed over it; nothing is written.
  The new `fulltext::jats_reader::refused_encoding` gives that name, held to
  Python's `_refused_encoding` by `jats_encodings.json`.

- **A processing instruction named `xml` in any case is refused** (#850):
  roxmltree read `<?XML …?>` (and `<?XmL x?>` anywhere) as an ordinary
  processing instruction, so the reader parsed a document Python's expat
  refuses. The reader now refuses one wherever it stands (XML 1.0, section
  2.6); `xml-stylesheet` and the like are unchanged. A declaration with a
  tab or line break after `<?xml`, which roxmltree reads as such an
  instruction too, is still read as the declaration. Six
  `jats_encodings.json` cases and `a_processing_instruction_named_xml_is_refused_anywhere`
  pin it.

- **A JATS document's bytes are decoded as Python's expat decodes them**
  (#762): the new `fulltext::jats_reader::decode` reads UTF-8, UTF-16 (by
  byte-order mark, or a zero first or second byte; LE and BE), ISO-8859-1
  and US-ASCII by the byte-order mark and the XML declaration, and refuses
  any other declared name, as Python's `JATSParser` now does (the argument
  is the root `CHANGELOG.md`'s). Before, every JATS was read as strict UTF-8, so a
  library JATS in Latin-1 was refused here and served by Python. It is used
  by `FullTextService`'s library read (`usable_library_jats`), its re-read
  of a fetched JATS to file it (`keep_jats`), the library's foreign-JATS
  check, and the four JATS tiers. A body those tiers cannot
  decode is now the `SAXParseException` fault Python records, not
  `TransportError`. The shared `tests/fixtures/jats_encodings.json` holds
  both languages to it (`tests/jats_encoding_contract.rs`).

- **A Europe PMC record is fetched on the day its full text arrives**
  (#792), as in Python (the measurement and the argument are the root
  `CHANGELOG.md`'s). `europepmc::page_params` asks
  `(<query>) AND (FIRST_IDATE:[<day> TO <day>] OR FT_CDATE:[<day> TO <day>])`,
  and `walk` fails the day for a hit only when neither its `firstIndexDate`
  nor its `fullTextReceivedDate` is the day. A record that became open
  access after its index day settled was never fetched before. Five new
  shared oracle cases (36 in all). `EUROPEPMC_SETTLE_DAYS` stays 3, fixed
  before measurement (#833).
- **A changed Europe PMC query fetches its days again** (#793), as in Python
  (the argument is the root `CHANGELOG.md`'s). `sync::ledger_name(descriptor,
  config)` names the rows a source's days are recorded under.
  `sync_source(db, &descriptor, fetcher, request, clock, report)` takes the
  source's `SourceDescriptor` in place of its name and its `settle_days`
  (**Breaking**), and works the ledger name and the settle period out itself,
  from the descriptor and `request.configs`; where either cannot be had it
  skips the source with `sync()`'s `"<source>: no day selected: …"` line,
  logged at ERROR as Python logs it. A direct caller therefore no longer
  passes a ledger name, so it cannot pass `europepmc`'s plain name and read or
  write the days of every query (#831). The descriptor is taken as given:
  pass the one the registry holds, since a hand-built `europepmc` descriptor
  without its `ledger_param` brings the plain name back. `StoredDay` gains
  `source`, the name its row was read under (**Breaking** for a struct
  literal), and
  `judge_against_peak`'s refusal names that row, the one to delete, where it
  is not under the source's name. `SourceDescriptor` gains `ledger_param:
  Option<String>` (**Breaking** for a struct literal; `SourceDescriptor::new`
  sets `None`); `europepmc` declares `query`. The ledger name is Python's byte
  for byte, so the two find each other's days in one database.
- **A record's grants and affiliations are stamped with the record's own
  source**, as Python's `_stamp_source(rows, record.source)`; `store_records`
  stamped them with the name the sync ran under, so a `biorxiv-details` sync
  would have stamped `biorxiv-details` where Python stamps `biorxiv` (no
  built-in bioRxiv record carries either yet, so nothing stored moves).
- **A record linking two papers' rows no longer gives its grants,
  affiliations and full-text URLs to whichever is the DOI row** (#824), as in
  Python: they go to the row holding no DOI or PMID that differs from the
  record's, and to neither when both contradict it; #803's WARNING ends with
  where they went. A row only the record ID finds is kept apart there, not
  folded into the DOI row, and the ID moves to the DOI row.

- **A record whose DOI (or PMID) finds a row holding a different PMID (or
  DOI) is no longer merged into it** (#806), as in Python. It is stored apart,
  without the identifier that row holds (its PMCID is left off with its PMID),
  and a WARNING names the row and the record's source; before,
  `store_publication` merged it in and dropped its other identifier silently.

- **A record kept apart no longer puts its title on another paper's row, and
  its caller can find the row it wrote** (#888), as in Python. A record whose
  title is the found row's (case, accents, punctuation and white space aside)
  merges into that row without the identifier the row contradicts, with a
  WARNING; a different or an empty title keeps it apart. After any store,
  `pub_` holds the identifiers it was stored under: one left off its row is
  `None`, the PMCID with the PMID.

- **The multicenter test bounds work, not wall time** (#819, as #533 did for
  `find_passage`). `a_run_of_multicenter_neither_hangs_nor_hides_a_later_match`
  asserted a 2 s wall-clock bound and failed once under a loaded `cargo test
  --workspace`. It now compiles each `rct` pattern of `STUDY_TYPE_PATTERNS`
  with `fancy-regex`'s default budget of 1,000,000 backtracking steps and
  requires that no search gives up. On its text the design-name pattern needs
  2,670 steps and the others under 600; with Python #367's defect put back
  (`multi` among the counts before `centre`) the budget runs out from 13
  repeats on, and the test fails in 0.1 s instead of the 89 s the extractor's
  own 10⁹-step budget takes. Test-only; the extractor is unchanged.
- **A bioRxiv or medRxiv `"collection": null` fails the day** (#890, the
  pre-release review; Rust only). The reader took a null for an empty list,
  so a reply making no usable claim about the day completed it with no
  records, and a completed day is not offered again. Python has always
  refused it ("returned a collection that is not a list"), and Rust now says
  the same. Oracle cases `fetch/collection-null` and
  `fetch/collection-null-alone`.
- **Invalid `LadderSettings` are the call's error, before any request**
  (#818). Settings built in code (a struct literal or a field assignment) can
  fail `validate()`, which only deserialising runs; `assess_unattended` paid
  for every request and then reported them as the `ladder_error` of every
  outcome that would otherwise have had a ladder. It now returns
  `Err(EvidenceWeightError::InvalidSettings(message))` first, and
  `assess_outcome` returns `Result<AssessedOutcome, EvidenceWeightError>`
  with the same error, never an outcome's `ladder_error`. Python's frozen
  `LadderSettings` refuses such values at construction; its
  `assess_unattended` now raises `TypeError` before any request for settings
  that are not a `LadderSettings`.
  **Breaking**: `assess_outcome`'s return type, and `EvidenceWeightError` is
  now `#[non_exhaustive]` (neither is on crates.io yet).
- **A record whose DOI and PMID name two stored papers no longer merges one
  into the other** (#803), as in Python. When the DOI row or the PMID row
  holds a different value of the other identifier, both are kept, the record
  merges into the DOI's row without its PMID or PMCID, and a WARNING names
  both rows and the record's source; before, `store_publication` folded one
  paper into the other. The record-ID move WARNING names the identifiers its
  destination row holds, not the record's.
- **A record with neither DOI nor PMID is stored once, not again on every
  re-fetch** (#794), as in Python. `FetchedRecord::source_record_id` (filled
  by the OpenAlex and Europe PMC normalisers) is stored by `sync()` through the
  new `store_publication_with_record_id`, in the new `publication_record_ids`
  table, and consolidates a keyless row into the DOI or PMID row once a record
  links them, never a row whose DOI or PMID differs from the record's (the ID
  moves instead, with a WARNING). An ID another writer stored since the lookup
  fails the store, `store_records` logs each record it fails or stores with no
  key, and a database an older bmlib wrote gains the table empty (each record
  it already duplicated gains one more row on its first re-fetch after the
  upgrade). `store_publication` keeps its signature. **Breaking** for a
  struct literal of `FetchedRecord` (use `FetchedRecord::new`) and an
  exhaustive `match` on `ReplaceError`, which gains `EmptyRecordId`.

### Documentation

- The crate's README and the manual's index describe the crate as it is on
  `main`: ten features, not seven (`meca`, `model-download` and `keyring` were
  missing from one table or the other), the `library` and `secrets` modules,
  `fulltext::meca`, the full-text agents (PICO, PRISMA 2020, the transparency
  agent, the evidence weight) and the appraisal file, whose pages for both
  languages are the Python manual's. The index says that crates.io still
  serves 0.4.0. Docs only; no item changed.

## [0.5.0] - 2026-11-17

Tagged with the Python library's 0.14.0, from the same merge commit, and
**never published to crates.io**, which went from 0.4.0 to 0.6.0 (the
maintainer's call of 2026-12-27). **The shared
paper library and the evidence weight**, both languages built
together against shared fixtures: `bmlib::library` keeps several apps' papers
in one folder of plain files (bmlib-ffi's `PaperLibrary` and `LibraryScan`
for Swift and Kotlin), and `FullTextService::with_library` reads and fills it.
The full-text chain also asks PMC's AWS Open Data bucket (#750, #751) and,
with `with_fetch_pdf_with_jats(true)`, retries the PDF beside a JATS and seeks
it again later (#739, #744, #746, #748). `quality` gains the unattended
evidence weight (`evidence_weight`, over the design and outcome proposals,
RoB 2 with D5 from facts, and the evidence ladder). `publications` gains the
`*-details` and opt-in `europepmc` sources, and a count the delivery
contradicts fails its day (#795). `fulltext::meca` (feature `meca`) reads
requester-pays S3. `canonical_from_html` caps a page's `<` count instead of its
length (#656). The `pdf` feature builds on Windows.

A minor bump because public APIs break, gathered under *Changed — breaking*;
each entry carries the argument. The `library` entries there (`Problem`'s new
cases, `ForeignJats`) break only a caller of `main` between releases, since
`bmlib::library` is new since 0.4.0; one more break is recorded only in the
root CHANGELOG and listed below. The data answer is the Python CHANGELOG's
`[0.14.0]`: nothing stored goes stale, and a re-fetch labels bioRxiv and
medRxiv full-text sources with their version. One more is the crate's own:
`publications` now stores a DOI or PMID edged by U+001C-U+001F stripped, as
Python does (see *Fixed*).

These Rust changes are written up once, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md) under `[0.14.0]`, which carries the
argument:

- **`bmlib::library`** (#754) and its hardening (#761, #767, #768, #769,
  #755 item 7), **`FullTextService::with_library`** (#763) and **bmlib-ffi's
  `PaperLibrary`** (#764).
- **`fulltext::meca`** (feature `meca`) and
  **`HttpClient::get_with_headers_stream`**, whose default refuses; ureq is
  now `>=3.5`.
- **`FullTextService::with_fetch_pdf_with_jats`** (#739) and the failure it
  reports (#746).
- **The evidence weight**: `quality::design_agent`, `outcome_agent`,
  `rob2_algorithm`, `rob2_questions`, `rob2_agent`, `rob2_d5_checks`,
  `rob2_d5_facts`, `evidence_ladder`, `evidence_weight` and
  `full_text_agent`, with the `QueryCondenser` seam (`LlmQueryCondenser`;
  `LlmCondenser::with_prompts` takes the query as `&str`).
- **`verify_quotes` locates a quote cut with an ellipsis piece by piece**,
  through `citations::split_at_ellipses`.
- **`ChatJsonError::WrongShape` gains `short_reply: Option<String>`**, so an
  exhaustive destructuring or a construction of it must name the field.
- **A body that is not UTF-8 is a `UnicodeDecodeError` fault** in the three
  JSON reads of `FullTextService`, where it was `TransportError` (#753).
- **The `pdf` feature builds on Windows**: `mupdf::Document::open` takes a
  `&str` there, so a path that is not valid Unicode is an engine failure.

### Changed — breaking

- **`library::Problem` gains `UndecodableName { folder, name }`** (#796, as
  in Python), and bmlib-ffi's `LibraryProblem` the same case, so an
  exhaustive `match`, Swift `switch` or Kotlin `when` needs it. A file or
  folder in a paper folder whose name is not UTF-8 is reported so, and is no
  longer in `PaperFolder::files_on_disk` (nor an `UnrecordedFile`): its lossy
  name could be handed back to `read` or `remove_file`, which joined it and
  reached nothing, or a real sibling holding that spelling.
- **`library::Problem` gains `BadFolderName { folder }`** (#789, as in
  Python), so an exhaustive `match` on it needs the arm, and bmlib-ffi's
  `LibraryProblem` gains the same case for a Swift `switch` or a Kotlin `when`.
  A scan reports a paper folder whose name bmlib's `component()` refuses (one
  named under the device rule before #788, `Con .x (PMID 1)`, or a user's
  `papers/con`). The folder stays in `folders`, so `find` sees the paper and
  `save` of it fails with `BadName` rather than making a second folder; the
  user renames it.
- **`SourceDescriptor` gains `pub opt_in: bool`** (as in Python's `opt_in`),
  so a struct literal of it must name the field; `SourceDescriptor::new` sets
  `false`. Only `europepmc` sets it among the built-ins. Python's `sync()`
  leaves an opt-in source out when no sources are named; Rust's sync takes its
  sources explicitly, so a caller choosing the sources to offer by default
  should leave such a source out too. `fetcher_expected.json` now carries
  `opt_in`.
- **`JatsReport` gains `debug: Vec<String>`** (#782), so a struct literal or an
  exhaustive destructuring of it must name the field. It holds the lines
  Python logs at DEBUG, logged at DEBUG by `parse_audited` (and so by `parse`
  and `parse_with_pmc_id`). Today that is only the zero-author line for an
  article whose contributor list names nobody, which moved there from
  `warnings` (see Fixed). bmlib-ffi's `JatsParseReport` gains the same
  `debug` field, so a Swift or Kotlin memberwise construction of it must name
  it.
- **`LibraryError` gains `ForeignJats { folder, name, field, theirs, ours }`**
  (#766, as in Python), so an exhaustive `match` on it needs the arm.
  `Library::save` and `Library::record_use` return it when the folder they
  would write to holds a JATS whose own identifiers contradict the paper's,
  and `save` when the bytes being saved are such a JATS (`folder: None`);
  nothing is written. A JATS there that is only a placeholder is
  `NotDownloaded`, a changed one `DigestMismatch`; one that is missing (as
  after the manual clear) is passed over, and one that is not UTF-8 or does not
  parse names no paper and is warned of. The same bytes saved as another kind
  are checked too. `FullTextService` no longer keeps a fetched JATS naming another paper
  (it sets `library_failure`). bmlib-ffi's `LibraryError` has the same variant
  (`field` a `String`), so Swift and Kotlin `switch`es need the case.
  StudyAnalyzer's `library::foreign_jats` can go once it re-pins.
- **`HttpPageSource` and `BiorxivFetcher` gain a public `endpoint` field**
  (#341), so a struct literal of either must name it (`Endpoint::Pubs` keeps
  the old behaviour); `BiorxivFetcher::new` sets it. `builtin_registry` includes
  the `*-details` sources (see Added); a `SyncRequest` still names its own.
- **`canonical_from_html` caps a page's `<` count, not its length** (#656, as
  in Python): `HTML_MAX_TAGS` (666,666) replaces `HTML_MAX_CHARS`, and
  `HtmlError::TooLarge { tags }` replaces `{ length }`. A page saved with its
  images inline as `data:` URIs is no longer refused for its length: 6 of 81
  saved article pages were, up to 13.3 million code points, and each now
  converts in at most 41 ms (a release build).
- **The element budget is `max_elements(tags)`**, `ELEMENTS_PER_TAG` (3, new)
  per `<` plus `HTML_ELEMENT_ALLOWANCE`, where it was one per code point, so
  padding a page buys it no budget; `HtmlError::TooManyElements` gains
  `tags`. `rebuilding(40)` is now refused here and converted in Python. The
  argument is the root `CHANGELOG.md`'s.

### Added

- **A `europepmc` day-by-day sync source** (as in Python; the argument is the
  root `CHANGELOG.md`'s). `publications::fetchers::europepmc::{walk,
  page_params, SearchPages, HttpSearchPages, EuropePmcFetcher}` walk a Europe
  PMC search one first-index day at a time, `(<query>) AND
  FIRST_IDATE:[<day> TO <day>]` (the day Europe PMC first indexed a record,
  not its publication day), with `resultType=core`, 1,000-hit pages and
  `cursorMark` paging, the parameters percent-encoded. Constants:
  `SEARCH_URL`, `PAGE_SIZE` (1000), `FIRST_CURSOR` (`"*"`),
  `EUROPEPMC_SETTLE_DAYS` (3, fixed before measurement, #792) and
  `RATE_LIMIT_SECONDS` (1.0). The first page's `hitCount` is the promise, and
  any walk ending short of it fails the day (the stall through
  `reconcile_delivery`, a stopped cursor with its own message; no shortfall
  floor). A count that is not a count, a zero count with records, a
  `nextCursorMark` that is not a string, a hit that is not an object or not
  first indexed on the day, an error body, an HTTP or transport error and a
  blank query (ASCII whitespace only, #557) each fail the day; an empty day
  completes only if the query without its date clause finds something.
  `builtin_descriptors` and `builtin_registry` gain `europepmc` (config
  `query` required, `email` optional, `opt_in: true`). Like the other fetchers
  it does not sleep: `RATE_LIMIT_SECONDS` is for the caller's transport. 31
  oracle cases (`rust/oracle/europepmc_sync_cases.json`, expected output from
  `rust/oracle/dump_europepmc_sync.py`) plus named tests in
  `tests/europepmc_sync.rs`.
- **`fulltext::newest_source`, `fulltext::lists_use`, and `contradiction`
  made public** (#784, as in Python): the file `LibraryStore::find_source_in`
  reads, and the check `note_use_in` makes before it writes, for a caller
  with its own read and write; both methods call them, unchanged. bmlib-ffi
  exposes them with `library_ids` (`LibraryScan::newest_source`,
  `LibraryScan::lists_use`, `library_ids`, `paper_ids_contradiction`).

- **`/details`: every bioRxiv and medRxiv posting** (#341, as in Python; the
  argument is the root `CHANGELOG.md`'s). `builtin_registry` gains
  `biorxiv-details` and `medrxiv-details` (`DETAILS_SETTLE_DAYS`, 7);
  `Endpoint` (`Pubs`, the default, and `Details`), `DETAILS_BASE_URL`,
  `DETAILS_PAGE_SIZE` (30) and `BiorxivFetcher::with_endpoint`.
  `PageSource::endpoint` has a default of `Pubs`, so an existing
  implementation compiles unchanged. A full-text source carries the record's
  `version` (`None` where it named none), and `add_fulltext_source` labels an
  unversioned row of the same source with it. A page longer than the walk's
  step fails its day, as does a `/details` record naming no version.

- **PMC Open Data's record and JATS** (#750, #751, as in Python; the argument
  is the root `CHANGELOG.md`'s): `FullTextService::pmc_open_data_record`,
  `PmcOpenDataRecord`, `PDF_CHECKSUM_MISMATCH`; Tier 1c asks the bucket for the
  JATS after NCBI (`source` `"pmc_open_data"`), and the PDF beside JATS is
  checked against the record's md5. New dependency `md-5` 0.10 (RustCrypto,
  `sha1`'s and `sha2`'s family).

- **The PDF beside JATS is retried and sought again** (#744, as in Python; the
  argument is the root `CHANGELOG.md`'s): `FullTextService::with_pdf_retry_delay`,
  `PDF_BESIDE_JATS_ATTEMPTS`, `PDF_RETRY_DELAY`, `PDF_SEEK_AGAIN_LIMIT`,
  `FullTextResult::pdf_failure_may_pass`, `PDF_SEARCH_FAILED`, and
  `FullTextCache::save_pdf_retry`, `get_pdf_retry` and `delete_pdf_retry`
  (`PDF_RETRY_SUFFIX`); `delete` removes the mark too.

### Fixed

- **`Library::save` no longer forks a paper beside a folder it cannot read**
  (#778 item 1, #755 item 2 in part, as in Python). When the save would make a
  new folder and a folder with an `UnreadableFolder`, `UnreadableRecord`,
  `RecordNotDownloaded` or `MisnamedRecord` problem has a name ending in one
  of the paper's identifiers, `save` returns `LibraryError::Io` naming that
  folder, or `LibraryError::NewerRecord` for a `NewerRecord` problem, and
  writes nothing. A folder the save joins, the paper's own name numbered or
  not, is never refused.

- **A count the delivery contradicts fails the day** (#795, as in Python).
  `reconcile_delivery` returned clean for any `promised <= 0`: records against
  `Some(0)` and any negative count now fail the day, and the test that
  recorded the `promised <= 0` guard as subsumed is replaced by one holding
  the new rule over the same inputs.

- **Whitespace is Python's `str.strip()` in the library and in
  `normalize_doi` / `normalize_pmid`** (#755, as in Python). `str::trim` kept
  U+001C-U+001F, so a PMID, PMCID or DOI edged by one was refused or stored
  differently from Python, and a folder name's 40-character author cut could
  fall one character short. They now go through `pyvalue::python_strip`.
  `publications` stores such a DOI or PMID stripped, as Python does.
- **More Windows device names are reserved** (#755, as in Python): `CON .txt`
  (spaces before the dot), `COM¹`-`COM³`, `LPT¹`-`LPT³`, `CONIN$` and
  `CONOUT$`, refused by `component` and prefixed by `folder_name` (the
  device-name clause of CPython 3.13's `ntpath.isreserved`). A corrupt record
  set aside keeps a non-UTF-8 path intact (`keep_aside` built it through
  `Path::display`).
- **A name that is not UTF-8 is reported, never joined to a path** (#788's
  review, as in Python). Its lossy spelling can be a real sibling's: joined to
  a path, a `caf\xe9` folder's name reached a real `caf\ufffd` beside it,
  which the scan listed twice while the other was dropped unreported. Such a
  name is a `StrayEntry` in `papers/`, an `UnreadableRecord` in `records/` and
  an `UndecodableName` beside them (#796), and `save` no longer counts it as a name
  clash.
- **`LibraryError::FileClash`'s `folder` is the paper folder's bare name**
  (#755, as in Python). It held the folder's full path, unlike `Missing`,
  `DigestMismatch` and the record errors, so it never matched
  `FileRef::folder`. bmlib-ffi's `FileClash` carries the same value. Pinned by
  a new `save_scenarios` case in `tests/fixtures/library_cases.json`. The same
  `save`'s `NotDownloaded`, when the file already there is evicted, now names
  the folder too (pinned by the opt-in `tests/library_dataless.rs`).
- **An author-less article is logged at DEBUG, as in Python** (#782). The
  reader warned on every article that parsed to no authors, since the port.
  It now warns only when the article's contributor list names people and none
  became an author (they were most likely routed elsewhere). Where the list
  names nobody, as in a correction or a notice, the line is in
  `JatsReport::debug` and is logged at DEBUG, as Python's
  `_report_zero_authors` logs it. In bmlib-ffi's report it moved from
  `warnings` to `debug` likewise.
- **A library save no longer repeats a JATS's parse warnings** (#780, as in
  Python). `Library::save` and `Library::record_use` read the identifiers of
  the JATS being saved and of each folder JATS through `jats_reader::parse`,
  which logs the audit, so an article's warnings came again on every save
  beside it. They now read through the crate-private `parse_unwarned`, which
  still logs the audit's diagnostics at ERROR; the identifiers are unchanged.

## [0.4.0] - 2026-11-10

Published with the Python library's 0.13.0, from the same merge commit. **The
hardening release**, the port following Python item by item: the LLM client
speaks to current models (Anthropic thinking in the model's own shape,
#707/#710; no Anthropic sampling parameters, #705; the retired Anthropic and
Gemini defaults replaced; Gemini's documented chat URL, #681), lists a
provider's models (#680), reads a model's output limit, and gives a
cancelled stream up at the socket (#635, #649/#652); a non-streamed chat
waits for its answer as a stream does (#702). **Failures are typed**: an
HTTP status is `ChatError::Http` (#646), a PICO or condensation failure says
whether a retry may cure it and its status (#659, #662, #616), a
context-window lookup its status (#664). `sync()` validates its window,
locks each day and holds a re-fetch to the day's peak, as Python's does
(#607, #444). API keys live in the OS keychain (`secrets`, the `keyring`
feature; #634, #686), and warnings are `log` records rather than stderr
lines (#688). `canonical_from_html` is bounded in time, length and elements
created (#563, #654, #723), and the PDF segmenter reaches pdf-7 with Python
(#628, #636).

A minor bump because public APIs break, gathered under *Changed — breaking*;
each entry carries the argument. The data answer is the Python CHANGELOG's
`[0.13.0]`: stored PDF and Markdown canonical texts are stale
(`PDF_CANONICAL_VERSION` 7, `MARKDOWN_VERSION` 2). Two more are the crate's
own: a re-run stores a closed-access 500's `full_text_status` as `NotServed`,
with its provenance line (#608), and `record_to_fulltext_sources` no longer
stores a source whose `url` is empty (#624). Nothing else stored moves.

These Rust changes are written up once, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md) under `[0.13.0]`, which carries the
argument:

- **`LlmClient::list_models(provider)`** and `ListModelsError` (#680).
- **`UreqClient::post_json` waits as a stream does** (#702): a timeout is a
  `FetchError::Transport` naming the limit.
- **`HttpClient::post_json_stream_with_cancel`** (#649, #652), whose default
  ignores the flag: a wrapping client must forward it to keep the interrupt.
- **`LlmCondenser::with_progress`, `LlmChunkProcessor::with_progress`** and
  `ContextModel::stop_requested()` (#609); a split item's progress counts
  once (#673).

### Changed — breaking

- **A PICO quote the paper contradicts keeps its reason** (#647, with
  Python): `PicoPart::quotes_contradicted` holds each quote
  `find_passage` rejected as a contradiction as a `PicoContradictedQuote {
  quote, contradiction }` (no longer in `quotes_not_found`), and a reported
  part with no citation and at least one is the new
  `PicoPartState::Contradicted`. `QuoteCheck` is `(citations, not_found,
  contradicted, dropped)`. An exhaustive `match` on `PicoPartState` needs the
  new arm.

- **`HtmlError` is `#[non_exhaustive]` and gains `TooManyElements`** (#723,
  with the Python library). html5ever rebuilds every formatting element a
  closed block left open each time text follows, so N distinct `<b id=k>` left open in a
  closed `<div>` and then N `<div>x</div>` make it create about N² elements:
  91 KB of page held 2.8 GB (186 MB at a quarter of it), and the deadline,
  read between chunks, came only after an estimated 18 GB. The parse now runs
  through a sink wrapping scraper's that counts the elements created, the
  page is fed in pieces of 64 code points (the clock still read every
  `HTML_PARSE_CHUNK`), and past `max_elements(length)`, one per code point
  and `HTML_ELEMENT_ALLOWANCE` (1,000, unmeasured on real pages), the parse
  stops with `HtmlError::TooManyElements { created, parsed, length }`: that
  page is refused in 0.4 s at 28 MB. Pieces of 64 cost 5.6 ms against 4.4 ms
  on a 486 KB article-shaped page and nothing on 40,000 nested `<div>`. A
  page that converts converts exactly as before.
- **`chat_body` no longer carries an Anthropic `thinking`** (#707): its shape
  needs the model's metadata, which `LlmClient` fetches and adds (see
  *Changed*), so a caller building a body with `chat_body` and sending it
  itself gets no thinking.

- **A failed context-window lookup carries the HTTP status** (#664, with the
  Python library, filed by StudyAnalyzer's review):
  `ContextWindowError::Transport(String)` is now `Transport { message,
  status: Option<u16> }`, the status of the provider's answer (`None` where
  no HTTP answer came), so an app can tell a refused key (401, 403) from an
  outage before its first chat or PICO call to a model, as #662 let it for
  PICO. A pattern `Transport(_)` breaks. The shared
  `tests/fixtures/context_window.json` gains `refusals`, run over the
  scripted transport.
- **A long paper's failed condensation request is `RequestFailed`** (#616,
  with the Python library). The condenser's model reported a failure as a
  `String`, so on a long paper a 401, a 404 and an outage were all
  `PicoError::CondensationFailed` with no `retryable` or `status`.
  `ContextModel::last_request_failure()` (default `None`) says what the last
  call's failure says of its request, a `RequestFailure { retryable, status }`
  or `None` for a truncated pass, a non-object reply or a stop;
  `LlmContextModel` keeps it per call. `LlmChunkProcessor` then returns the
  batch's failure as `ModelCallError { message, request }`, and
  `ProcessingResult` gains `batch_exceptions`, what each failed batch
  returned, and `error: Option<Arc<dyn Error + Send + Sync>>`, what a `Failed`
  run failed on (the failed batch's own error, never the fail-fast wrapper, or
  the last its last level returned). `PicoAgent` reads the worst request
  among them, one no retry cures over one a retry may (PR #666's review): it
  is `RequestFailed { message, retryable, status }`, the message naming the
  map-reduce; with none it stays `CondensationFailed`. As in Python, a run
  whose every consolidation batch failed is now `Failed`, not `Partial` with
  an empty result. **Breaking for a `ProcessingResult` struct literal** (add
  `batch_exceptions: Vec::new()` and `error: None`); a `ContextModel`
  implementation needs no change, but one that does not override
  `last_request_failure` keeps its failures `CondensationFailed`.

- **A PICO request failure carries the HTTP status** (#662, with the Python
  library): `PicoError::RequestFailed` gains `status: Option<u16>` and
  `ChatJsonError::Transport` gains `status`, `ChatError::Http`'s status of
  the failed call (`None` for no HTTP answer), so an app can tell a refused
  key (401, 403) from no such model (404) as it does for a chat failure; a
  struct literal or a pattern without `..` breaks. `ChatSource` gains
  `last_failure_status()` (default `None`), read beside
  `last_failure_retryable()`; the client's source keeps the failed
  `ChatError` and answers both from it.

- **A PICO request failure says whether a retry may cure it** (#659, with the
  Python library, left by #646's fix): `PicoError::RequestFailed(String)` is
  now `RequestFailed { message, retryable }`, and `ChatJsonError::Transport`
  gains `retryable` (both are matched by name, so a pattern without `..`
  breaks). `retryable` is `ChatError::is_retryable` of the failed call: `false`
  for a 401, a 404, a 400, a malformed answer, a missing key and an unknown
  provider. `LlmChat` used to drop it at `ChatSource::chat`'s `String`, so
  every one read as an outage. `ChatSource` gains `last_failure_retryable()`,
  which `chat_json` reads after a failed call; its default, `true`, is the old
  reading, and the client's source answers it. `LlmContextModel`'s structured
  call retries on the error's own field (its private `JsonFailure` is gone).
  The shared `tests/fixtures/pico_stop_num_ctx.json` gains six cases on a
  PICO request and `expected.retryable`.

- **`ProcessingResult` gains `pub batch_errors: Vec<String>`** (#658, #576,
  with the Python library), one message per entry of `failed_batches`, so a
  struct literal needs the field. `summarise_batch_errors` names the distinct
  causes; a `Failed` run's `error_message` and the condensation note
  (`condense_text`, carried by `PicoAgent` and `CochraneAssessor`) now end with
  them in parentheses.

- **An HTTP error status is `ChatError::Http { status, message }`**, no
  longer a `ChatError::Transport` (#646). `chat` and `chat_stream` used to
  report every non-2xx as `Transport(String)`, the status only in the
  message, so nothing could tell a 401 (bad key), a 404 (no such model) or a
  400 (a bad request) from a connection reset, and `LlmContextModel`
  retried each of them three times. `message` and `Display` are unchanged.
  `ChatError` is `#[non_exhaustive]`, so every `match` still compiles, and
  that is the hazard: an HTTP error status no longer reaches a `Transport`
  arm and falls to the wildcard in silence, so an arm meant as "the request
  failed" needs an `Http` arm beside it (or `is_retryable()`).
  `ChatError::is_retryable()` answers "may sending it again succeed?" (a
  transport failure, or a status in `RETRYABLE_STATUSES`), and
  `RETRYABLE_STATUSES` gains 408, which opening a stream and a context-window
  lookup now retry too.
- **`canonical_from_html` returns `Result<CanonicalText, HtmlError>`** (#563,
  #654, with the Python library). html5ever's parse
  is quadratic in nesting depth, so the page is fed to it `HTML_PARSE_CHUNK`
  (16,384) code points at a time through html5ever's incremental `driver`
  (now a direct dependency, at scraper's 0.39), and a page still being parsed
  after `HTML_PARSE_SECONDS` (30) is refused (`HtmlError::TimedOut`). The
  deadline is read between chunks, and one chunk's time grows with the depth
  already open, so a page longer than `HTML_MAX_CHARS` (2,000,000 code points)
  is refused unparsed (`HtmlError::TooLarge`, #654): the worst page measured
  at 4 million ran 95 s here and was never refused, while at 2 million it is
  refused within about twice the budget (41 s and 60 s, a release build on a
  loaded machine, about twice Python's time). The page's
  leading byte-order mark is dropped by bmlib, since html5ever would discard
  one at the start of every chunk. A page that parses converts exactly as
  before.
- **`LlmChat` is `#[non_exhaustive]`** (#640, #642), with two new public
  fields, `num_ctx` and `stop`: build it with `LlmChat::new` and the `with_`
  methods, so a later field breaks no caller again. `LlmContextModel` is too.
- **`ModelError::Http` is split** into **`ModelError::Transport(String)`** (no
  connection, a timeout, a stall, a read that failed or a body that broke off)
  and **`ModelError::Status { status, message }`** (a refused request), and
  the new **`ModelError::is_retryable`** is `true` for a transport fault and
  for a 408, 429 or 5xx (#633, with the Python library's `ModelTransportError`
  and `ModelStatusError`). A caller retrying a download no longer retries a
  404. A read error on the response body, which included a body ending short
  of its `Content-Length`, was `ModelError::Io` and is now `Transport`; `Io`
  is the file system's alone. Held by the shared contract's new
  `download_errors` section.
- **`PdfExtractError::Conversion` carries the `PdfError`**, not a `String`
  (#604), so its kind reaches the result; `MupdfPdfExtractor` passes the
  extractor's error through. A third-party `PdfExtractor` builds one with
  `PdfError::unreadable(..)`, `PdfError::engine(..)` and so on.
- **`FullTextResult` has a new field**, `pdf_extraction_failure`; a struct
  literal must name it.
- **`FullTextResult` has a new field**, `tier_faults` (#603); a struct literal
  must name it (`Vec::new()`).
- **`FullTextError` has a new variant**, `Exhausted` (#565), which an exhaustive
  `match` must handle; the chain's exhaustion is no longer `Other`.
- **`SectionType` has a new variant**, `Other` (`"other"`, #628), which an
  exhaustive `match` must handle: a numbered top-level heading that names no
  section, kept when the next heading found numbers from it.

Recorded under other headings, each **breaking** for the caller named:

- **`sync()` returns `Result<SyncReport, SyncError>` and `sync` /
  `sync_source` take a clock** (`&Utc::now`), and `upsert_download_day`
  takes a `peak_count` (#607, #444; under *Changed*).
- **`publications::FullTextSourceEntry` is a re-export of the typed
  `fulltext::FullTextSourceEntry`** (#624; under *Fixed*): code indexing an
  entry as JSON reads the field.
- **`PdfError` and `PdfBlocks` gain `engine_messages`, and the service's
  `PdfText.warnings` is renamed `engine_messages`** (#619; under *Fixed*).
- **A host with no logger sees no warnings** (#688; under *Changed*), where
  it saw stderr lines.

### Added

- **`model-download` feature and `embed::download_verified`**: the pinned,
  sha256-verified file download (`verify_model`, `ModelError`,
  `download_model`, `download_model_from`) no longer needs llama.cpp: it is
  gated on the new `model-download` feature (which `embed` implies; the
  download also needs `http-ureq`). `download_verified(url, file, size,
  sha256, directory, progress)` fetches any file the same way, with no
  Hugging Face `revision` rule; `download_model_from` now calls it.

- **A model's output limit beside its window**: `read_output_limit`,
  `ModelLimits { window, max_output }`, `read_model_limits` and
  `LlmClient::model_limits(model)`, which reads both from the one request
  `context_window` makes (`context_window` is now its `window`). Anthropic's
  `max_tokens`, Gemini's `outputTokenLimit` and DeepSeek's `max_output_tokens`
  are read; Mistral, Ollama and OpenAI (answered from the table) give `None`.
  As Python's; the contract is `output_limits` in
  `tests/fixtures/context_window.json`.

- **A live check that ClinicalTrials.gov answers a default `UreqClient`**
  (#606). `clinicaltrials_gov_answers_a_default_client` in
  `tests/live_network.rs` (gated on `BMLIB_LIVE_TESTS`) requests a trial with
  the default `bmlib/{version}` and runs `analyze()` on its paper, asserting
  the posted-results check was answered. The issue's premise is refuted: the
  edge that refused any header without `python-httpx` on 2026-09-06 served
  the default 6 of 6 on 2026-11-07, so no code changes and the manual no
  longer tells a caller to set the analyzer's header. The test is what sees
  the rule come back; a mutant breaking the analyzer's request fails it.

- **API keys in the OS keychain** (`secrets`, #634, with Python's
  `bmlib.secrets`). A `SecretStore` (`get`, `set`, `delete`) over one
  keychain item holding `{provider: key}`: `KeyBundle` reads it once for
  every `get` and caches it (macOS asks the user on every read), and reads it
  again before a `set` or `delete` rewrites it, so another writer's key is
  kept. `set` replaces an item that is not a key list (or not UTF-8); a
  `SecretError` (`new`, `with_kind`, `kind`, `message`) never holds a key,
  and its `SecretErrorKind` (#689) says whether saving a key will help:
  `UnreadableItem` (it replaces the item), `AmbiguousItem` (the keyring
  crate's `Ambiguous`, on a read or a write; `set` does not replace it) or
  `Store` (locked, denied, no keychain). The OS keychain is
  `KeyringVault`, behind the new `keyring` feature (the `keyring` crate's v1
  stores), off by default so a mobile build brings its own `Vault`. Held to
  Python by `tests/fixtures/secret_key_list.json`; it addresses the same item
  as Python on macOS, Windows, Linux and the BSDs (#686; on Windows the
  credential is named by the service alone, through `keyring-core`'s
  `target` modifier, and one of that name another account holds is refused
  as `Store` rather than overwritten), checked on Windows and Linux by CI's
  `keychain-interop` job.

- **`LlmClient::chat_stream_with_cancel(request, &AtomicBool, on_delta)`**
  (#635, with the Python library): `chat_stream`, which the flag stops at once,
  even before the first event, while a local server is still reading the
  prompt. The request is opened (with its retries) and read on a worker thread
  holding a clone of the client's `Arc`, the caller's thread polling the flag
  every `CANCEL_POLL_INTERVAL` (50 ms); `on_delta` still runs on the caller's
  thread. A cancelled call returns what arrived with `stop_reason`
  `"cancelled"`; a flag already set sends nothing and records no usage. The worker is abandoned: it
  sends no further retry, and drops the body (closing the connection) when the
  read it is blocked in returns. A panic in the transport is resumed on the
  caller's thread, unless a cancel returned first. `chat_stream` is unchanged. `run_stream_until` is
  `run_stream` with a `cancelled` check at the end of the events; the stream
  contract test reads the fixture's five new `cancel_after` cases (29).

- **`find_passage`'s contradiction guard** (#632, with the Python library): a
  fuzzy match whose best window reaches the threshold is rejected when a token
  the alignment leaves unmatched holds a digit, negates or states a direction;
  the new `PassageMatch::contradiction: Option<PassageContradiction>`
  (`Number`, `Negation`, `Direction`, `#[non_exhaustive]`) says which. The
  word lists (`NEGATION_WORDS`, `NEGATING_PREFIXES`, `DIRECTION_WORDS`) and
  `CONTRADICTION_RULES_VERSION` are public `const`s. `PassageMatch` is
  `#[non_exhaustive]`, so the new field breaks no caller. The crate-private
  `SequenceMatcher` is generic over its element type for the token
  alignment. The oracle compares the tokens and the lists with Python's. A
  comma parts a number (`3,4` and `3, 4` cut alike), and a bracketed
  citation marker left out whole (`[12]`, `[3, 4]`) is not tested.

- **`quality::LlmContextModel`** (#641): the first production `ContextModel`,
  over an `LlmClient`, so `PicoAgent::pico_condenser` and `LlmCondenser` can
  run against a real model. `complete` is a plain chat whose output-ceiling
  stop reason is an error; `complete_json` reads through `agents::chat_json`
  (`CONTEXT_MODEL_JSON_RETRIES`, Python's default). Each call retries what
  `ChatError::is_retryable` says a retry may cure (#646: a transport failure,
  or an HTTP status in `RETRYABLE_STATUSES`; never a 401, 404 or 400) up to
  `CONTEXT_MODEL_ATTEMPTS` (3) tries from `LlmClient::retry_base_delay`,
  doubling, never once its stop is set: the attempts, backoff and statuses of
  Python's `LLMChunkProcessor`, which also retries some other failures. A
  call whose tries ran out says `after 3 attempts:`.
- **`num_ctx` and a stop for the PICO agent** (#640, #642, with the Python
  library): `LlmChat::with_num_ctx`/`with_stop` and
  `LlmContextModel::with_num_ctx`/`with_stop` send the window with every
  request and refuse to send once the flag is set (`STOPPED_MESSAGE`), so
  `chat_json`'s re-asks stop too; `PicoAgent::with_stop` turns any error while
  the flag is set, and a condensation that finished while it was set, into the
  new `PicoError::Stopped(Option<String>)` (`"stopped"`; the enum is
  `#[non_exhaustive]`), carrying the message of the failure it replaces, where
  that was more than the stop's own refusal.
  `tests/pico_stop_contract.rs` reads the shared fixture
  `tests/fixtures/pico_stop_num_ctx.json`.

- **`PicoAgent::prepare`, `check_suitability_prepared` and `extract_prepared`**
  (#638, with the Python library): condense a long paper once and hand the
  `PicoPrepared` to both calls and to every retry, where each call condensed
  again. `PicoPrepared` reads through accessors (`title`, `text`, `digest`,
  `condensation_status`, `notes`, `sent`, `condensed_from_chars`) and is
  stored with `to_json`/`from_json`, which refuses what Python's `from_dict`
  refuses, word for word. A prepared paper made for another budget is refused
  before any request: one sending more than the agent's budget is the new
  `PicoError::PreparedOverBudget { chars, budget }` (`"prepared_over_budget"`),
  and one condensed though its text fits the agent's budget whole is
  `PicoError::PreparedUnderBudget { chars, budget }`
  (`"prepared_under_budget"`); the enum is `#[non_exhaustive]`, so neither
  breaks a `match`.

- **`FullTextError::Exhausted { message, faults, absences }`** (#565, with the
  Python library's `FullTextExhaustedError`): `fetch_fulltext`'s error when
  the chain retrieved nothing and has no link to fall back on, which was
  `Other`. Empty `faults` means nothing the chain asked failed, so a retry now
  would get the same answers (`absences` is 0 where nothing could be asked);
  `Display` is the old message. `"No identifiers provided"` stays `Other`.

- **`FullTextResult::tier_faults`** (#603, with the Python library): the type
  names of the faults the tier chain swallowed before the result it returned,
  in order, so a PDF or a link returned while the structured sources failed
  says so (a non-200 is `"FullTextError"`, a transport failure
  `"TransportError"`); a malformed caller PMC ID, which no retry changes, is
  not listed. Empty on a cache hit. Breaking for a `FullTextResult`
  struct literal, which must name it (`Vec::new()`).

- **`FullTextResult::pdf_extraction_failure`** (#604, with the Python
  library): the `PdfErrorKind` wire name of a failed extraction of the cached
  PDF (`"encrypted"`, `"unreadable"`, `"engine"`, `"cancelled"`,
  `"timed-out"`), so a service caller can tell a damaged file from an engine
  fault. A `PdfText` with `success` false names no kind and is `"engine"`.
  `None` when the text extracted, nothing was tried, or a scan yielded none.

- **What MuPDF reads past is reported** (#599). `mupdf-sys` sets MuPDF's
  warning and error callbacks to nothing, and MuPDF repairs a broken xref or
  stops a page after too many syntax errors (#605's case) with only a message,
  so a damaged PDF extracted whole with text missing. While one PDF is read,
  the thread's MuPDF context now sends both kinds of message to bmlib, and the
  callbacks found are put back after. `PdfTextExtractor::extract_blocks_with_warnings`
  returns a `PdfBlocks` (the blocks and the messages, the path replaced by
  "the file"); its default reports nothing, so another backend compiles
  unchanged. `MupdfExtractor::page_texts_with_warnings` does the same for page
  texts, `MupdfPdfExtractor` fills `PdfText.warnings`, and `FullTextService`
  logs them as one WARNING line; when no text came out it lists every message
  in place of *likely a scan*, which it used to say with the first three. On a failure they are dropped, the error
  saying what failed. The capture starts with `fz_flush_warnings`, since a
  warning MuPDF left counted would swallow the next read's first identical
  one. `is_about_the_file` sets aside MuPDF's store race (`found duplicate
  fz_icc_link in the store`), which appeared when the contract's tests ran on
  parallel threads and costs no text. Python's `PDFBlocks`, held together by
  `tests/fixtures/pdf_warnings.json`: the crate's MuPDF 1.27.2 words those
  messages exactly as PyMuPDF 1.28.5 does. Over 128 journal PDFs held locally
  (no list committed, so not re-derivable from the repo) 118 give
  identical lists; the other 10 are the version gap (1.28 adds the font's name
  to `bogus font ... ascent/descent values`, capitalises `ActualText`, and on
  one PDF no longer reports a bogus font).

### Changed

- **Gemini chats go to Google's documented URL** (#681, the maintainer's
  choice): `chat_url` posts to `…/v1beta/openai/chat/completions`, as
  Python's SDK does, where it appended the OpenAI protocol's
  `/v1/chat/completions`. Google answered both with 200 on 2026-11-10, so the
  old path worked undocumented; a test pins every provider's chat URL.
- **The Anthropic and Gemini default models answer again** (with the Python
  package): `claude-sonnet-5-5` and `gemini-flash-lite-latest`, where
  `claude-sonnet-4-20250514` and `gemini-2.0-flash` answer 404.

- **`chat_json` retries at temperature 0 where the request is sent no
  temperature** (#708, with the Python package). New defaulted
  `ChatSource::honours_temperature` (`true`) and
  `LlmClient::honours_temperature(&ChatRequest)`, `false` for the Anthropic
  protocol and a reasoning model, the two `chat_body` sends none; the
  quality agents' and the condenser's source asks it. A truncation or a
  wrong shape at temperature 0 from such a source takes the normal retries.
- **`sync()` validates its window, locks each day and holds a re-fetch to the
  day's peak** (#607, #444, as Python's #99, #447, #346, #446). **Breaking**:
  `sync()` returns `Result<SyncReport, SyncError>` (`Window(WindowError)`,
  refused at the entry before anything is read, or `Db(DbError)`; `From<DbError>`,
  so `?` still works); `sync` and `sync_source` take a clock
  (`&dyn Fn() -> DateTime<Utc>`, pass `&Utc::now`) instead of an instant, read
  for day selection and again at every write: a part's checkpoint and a day's
  row are stamped when written, as Python stamps them, and the close judges the
  stored row as it stands then (a row another sync completed during this one's
  fetch is judged as it stands, not as a fetch in the future); `sync_source`
  returns `Result<(), SyncError>` and refuses a window `sync()` would refuse;
  `SyncError`'s `source()` is its inner error's own, its `Display` being the
  inner error's; and `upsert_download_day` takes a `peak_count`. Every
  write transaction of a day starts with the new `lock_day` (SQLite's write
  lock through a no-op `UPDATE`; on PostgreSQL Python's advisory-lock key, so a
  Python and a Rust sync of one database wait for each other); a lock the
  day's close cannot have costs that day an `errors` line and not the run. The
  close reads the stored row (`read_stored_day`) and `judge_against_peak`
  decides what to write: `download_days.peak_count`, never written before, is
  the most any fetch stored, and a completed re-fetch under half of it is
  recorded `failed` while the stored row is not final and the day is within
  `settle_days` + `REFUSAL_GRACE_DAYS` (30) of ending; any other shrink below
  the recorded count completes with a `notes` line. Held to Python by 45
  `judge_peak` cases in `sync_cases.json`. A day whose `download_day_parts`
  cannot be read now goes through the same close (it wrote its row directly),
  and is logged at ERROR. The rule's lines are `log` records under
  `bmlib.publications.sync`.

- **An unparseable reply is retried with a correction** (#717, as Python's).
  After the first unparseable reply in a call, `chat_json` calls the new
  `ChatSource::correct_json`, and the source behind `LlmChat` and
  `LlmContextModel::complete_json` puts
  `JSON_CORRECTION_NOTE` on its request's last user turn
  (`with_json_correction`) for the attempts that follow; the method's default
  does nothing, so a third-party source re-sends its request unchanged, as
  before. The Tier 2, Tier 3, Cochrane and PICO system prompts ask for `null`,
  never `NaN` or `Infinity`. The PICO oracle now compares the messages of every
  model call rather than one per `chat_json` call (`ScriptedChat::sent`).

- **`safe_json_loads` wraps an unrepairable input as Python does** (found by
  #572's new oracle case). With `repair` on, a failed repair returned the
  repairer's error bare (`Cannot repair JSON after 3 attempts: …`) where
  Python's reads `Cannot parse JSON even after repair: Cannot repair JSON …`;
  only `Unrepairable` is wrapped, `TooLarge` passing through as Python's
  `ValueError` does. The oracle now holds thirteen more JSON cases: eight
  refusals `serde_json` always made (`NaN`, `NaN` after repair, a
  single-quoted `NaN` through `repair_json`, `Infinity`, `1e999`, an integer
  past binary64, a lone surrogate escape, nesting 128 deep), one underflow read
  as `0.0`, and four where a refused candidate or field is skipped (a `NaN`
  object through each extractor, a 5,000-digit integer, a `NaN` field). And seven PICO replies, each
  `UnusableReply` in both languages: four carrying a refused number, and three
  where Python's `parse_json` used to answer with the object beside one.

- **Anthropic adaptive thinking asks for the summarized trace** (#710, with
  Python). Claude Opus 4.7 and later, Sonnet 5+, Haiku 5.5 and
  Fable default thinking's `display` to omitted, so their thinking blocks
  arrive with empty text: since #707 sent them `{"type": "adaptive"}`,
  `LLMResponse.thinking` was `None` and `chat_stream` delivered no thinking
  delta, though the model thought and was billed for it. Every adaptive
  request is now sent `{"type": "adaptive", "display": "summarized"}` (Opus
  4.6 and Sonnet 4.6 already default to it); a budget request is unchanged.
  The display changes what comes back, not what is billed. Held by
  `tests/fixtures/anthropic_thinking.json` in both languages; not probed live.

- **Anthropic thinking takes the shape the model reports** (#707, with
  Python). A `think` holding an integer was sent as `budget_tokens`, which
  Claude Opus 4.7 and later, Sonnet 5+, Haiku 5.5 and Fable refuse with a 400,
  and any other `think` (`true`, an effort level) was dropped for Anthropic. `LlmClient::chat`,
  `chat_stream` and `chat_stream_with_cancel` now fetch the model's
  `GET /v1/models/{id}` (on every such call: `LlmClient` holds no cache) when
  `think` is on (`think_is_on`: not `""`, `"false"` or 0) and add the fields
  `anthropic_thinking(think, max_tokens, model_body)` reads off it: adaptive
  plus `output_config.effort` where the model reports them, a budget only for
  a model reporting budgets. `extra_body` wins: a `thinking` it sets is left
  whole, and an `output_config` it sets gains only the keys it lacks (its
  `format` and the looked-up `effort` are both sent). A refusal is the new
  `ChatError::Thinking(ThinkingRefusal)` (not retryable), before the chat is
  sent; a failed lookup names the models URL and is `ChatError::Http`,
  `Transport` (retried as opening a stream is, and retryable) or `Malformed`
  (not retryable, which includes a client that cannot make the lookup at all:
  `get_with_headers`' default is a `FetchError::Config`). A budget is held below
  the `max_tokens` the body sends, `extra_body`'s if it set one; an
  `output_config` there that is not an object wins whole; an off `think` is
  no fields from `anthropic_thinking`; a body naming no model is refused
  naming the model asked for. In
  `chat_stream_with_cancel` the lookup runs on the worker, so a cancel stops
  it at once, and a cancel already set makes none. Shared fixture
  `tests/fixtures/anthropic_thinking.json`. `chat_body`'s change is under
  *Changed — breaking*.

- **A PICO part loses no quote the model gave, and a part the paper omits
  may have no description** (#577, #618), as in Python: `verify_quotes`
  reads a bare string as a list of one, and `read_part` checks quotes given
  beside `reported: false` (one found makes the part `Verified`; the rest
  are kept) and accepts a blank, `null` or absent description on a part
  that stays `NotReported`. The oracle gains a case and one moves.

- **Warnings are `log` records, not stderr lines** (#688, and #685's option
  (b)). The crate depends on the [`log`](https://docs.rs/log) facade
  (MIT/Apache-2.0); every `eprintln!` in the library is now a record whose
  target is the Python module's logger name (`bmlib.secrets`,
  `bmlib.embed.model`, `bmlib.fulltext.service`, `bmlib.fulltext.jats_parser`,
  `bmlib.transparency.analyzer`, …) at Python's level, the message without
  the old `bmlib.x WARNING:` prefix. A packaged app keeps no stderr, so its
  logger (`env_logger`, `tauri-plugin-log`) now receives them: `KeyBundle::set`
  replacing an unreadable item, a model file deleted and fetched again, a
  disabled full-text cache. **A host with no logger now sees nothing**, where
  it saw stderr. `FullTextService` still keeps its `LogLine`s. Tests read the
  records with `tests/common/log_capture.rs` (per thread, as `caplog`): the
  secrets warning mirrors Python's `test_saving_over_an_unreadable_item_says_so_once`,
  and `a_500_is_not_served_only_for_a_closed_access_record` pins each
  full-text line's level (DEBUG not served, WARN no answer, a new 404 case),
  so #685's two mutants now fail.

### Fixed

- **A full-text 500 for a closed-access record is not served** (#608,
  following Python's #457). Europe PMC's `fullTextXML` answers HTTP 500 where
  it answered 404 for an article it holds and does not serve, so every Rust
  analysis that requested a closed-access paper's full text WARNed and stored
  `RequestFailed`. A 500
  for a record whose `isOpenAccess` is exactly `"N"` now stores `NotServed`
  at DEBUG, as Python does; any other 500 stays `RequestFailed` at WARNING.
  The flag interprets the answer and gates no request. No score moves; for
  those analyses the stored `full_text_status` does, and so does its
  provenance line in `risk_indicators` (*"the request to EuropePMC produced no
  answer"* becomes *"EuropePMC served none for this article"*).

- **A PMC ID or a full-text accession in non-ASCII digits is refused**
  (#564, the accession half of #471). The `regex` crate's `\d` is every
  Unicode decimal digit, so `normalise_pmc_id("٣٤٥")` returned
  `Ok("PMC٣٤٥")` and `EUROPEPMC_ACCESSION_RE` passed `PMC١٢٣`, each then built
  into a URL path, where Python's two patterns are `re.ASCII`. Both now read
  `[0-9]`. Three `normalise_pmc_id` oracle cases (Arabic-Indic and fullwidth
  digits); no draw has seen such an identifier, so this pins a direction.

- **A fence inside a blockquote closes, a backtick in a backtick fence's
  info string opens none, and no unclosed opener costs quadratic time**
  (#548, #549, with the Python library). `canonical_from_markdown` strips a
  quoted fence's `>` markers and ends the fence at a line carrying fewer; a
  backtick fence whose info string holds a backtick is read as inline text;
  and `strip_inline` no longer rescans the text per unclosed emphasis
  opener, `[`, autolink `<` or backtick run (`InlineIndex`).
  `MARKDOWN_VERSION` is 2 (`"markdown-2"`); the Python CHANGELOG has the
  measurement.

- **A fetched record's full-text sources are typed** (#624, found wiring
  StudyAnalyzer's lookup). `FetchedRecord.fulltext_sources` held
  `serde_json::Value`s under the name `publications::FullTextSourceEntry`,
  while `FullTextRequest.fulltext_sources` takes `fulltext`'s struct, so a
  caller handing `lookup_record`'s record to `fetch_fulltext` had to
  deserialise each entry and decide what to do with one that did not read.
  Python's fetchers already build `bmlib.fulltext.models.FullTextSourceEntry`.
  **Breaking**: `publications::FullTextSourceEntry` is now a re-export of
  `fulltext::FullTextSourceEntry`; the PubMed, bioRxiv, Europe PMC and OpenAlex
  fetchers build it, and `lookup_record`'s merge and `record_to_fulltext_sources`
  read its fields. Code indexing an entry as JSON (`entry["url"]`) reads the
  field. The struct leaves `version` out of its JSON when unset or empty, as
  Python's `to_dict` does, so a record serialises as before. `record_to_fulltext_sources`
  skips an entry whose `url` is empty, as Python's does (a missing `url` was
  skipped before; an empty one was stored). Shared fixture:
  `tests/fixtures/fulltext_source_entry.json` (an entry read and written back,
  and one without `url`, `format` or `source` refused), run by
  `tests/fulltext_source_entry_contract.rs` and Python's
  `tests/test_fulltext_source_entry_contract.py`.

- **"Method", "Result", "Discussions" and "Experimental" are section
  headings** (#636, with the Python library). `segmenter::VARIANT_PATTERNS`
  (exported) holds them, matched by `match_section_type` only as the whole
  heading and at `PARTIAL_MATCH_CONFIDENCE`, after the anchored table and
  before the partial search, so a numbered "2. Method" is `Methods` with its
  subsections where it was `Other`. `PDF_CANONICAL_VERSION` is 7
  (`"pdf-7"`); the Python CHANGELOG has the measurement and why the names
  are not searched within a line.

- **What MuPDF said is kept apart, and a failed read keeps it** (#619, with
  the Python library). `MupdfExtractor::extract_blocks_with_warnings` and
  `page_texts_with_warnings` returned early on a failure, dropping MuPDF's
  captured messages, so a read that repaired a broken xref and then failed
  left no trace of it. **Breaking**:
  - `PdfError` gains `engine_messages: Vec<String>`, filled by every MuPDF
    read that fails (a limit reached mid-read included), and
    `PdfError::with_engine_messages`. A struct literal adds the field; the
    constructors leave it empty. `Display` is still the message alone.
  - `PdfBlocks` gains `engine_messages`, which now holds MuPDF's messages;
    `warnings` holds bmlib's own note (a `/Title` that could not be read)
    alone. `ConversionResult` gains `engine_messages` (declared last), which
    `ConversionResult::failure` fills from the error.
  - The service's `PdfText.warnings` is renamed `engine_messages`, and
    `FullTextService` ends a failed extraction's line with what the engine
    said before it.

  The shared `tests/fixtures/pdf_warnings.json` gains a failed read; see
  the root CHANGELOG.

- **An unnamed numbered parent keeps its subsections** (#628, with the Python
  library): `identify_section_markers` keeps a numbered top-level heading that
  names no section as `SectionType::Other` when the next heading found numbers
  from it, unless it repeats the number of the outermost heading still open.
  The Python CHANGELOG has the measurement; the port agrees with Python on all
  1,114 local papers' blocks, and on thirteen new `segment_document` oracle
  cases and a canonical-text contract case. `PDF_CANONICAL_VERSION` is 6
  (`"pdf-6"`; the Python CHANGELOG says why, pdf-5 being unreleased).

- **A face named bold or italic is read as one** (#628, with the Python
  library): `TextBlock::is_bold` and `is_italic`, from both `MupdfExtractor`
  and `line_to_block`, are the dominant span's flag **or** its font's name
  (`named_bold`, `named_italic`, new in `fulltext::pdf_text`), since MuPDF
  leaves Advent 3B2's `AdvOT….B`/`.I`/`.BI` faces, `Heavy`, `Black`,
  `Extrabold`, `Demi` and a run-together `…It` unflagged (`DemiLight`, a
  weight lighter than regular, is not bold; an `…Ita` suffix is read as italic
  since a later #628 change, `MetaSerifOT-BookIta` being the one such face MuPDF
  leaves unflagged). A
  span keeps MuPDF's flags. Held by twenty-five new `pdf_text` oracle cases and by the
  shared `pdf_extraction` fixture, which gains a heading set in
  `AdvOTtest.B` at body size and an italic run in `AdvOTtest.I`.

- **A line set in a paper's own heading face counts as bold** (#628, with the
  Python library). `identify_section_markers` learns the faces of the lines
  that are headings naming a section exactly, less the body's face (most
  characters, first seen on a tie) and an unnamed one, and holds a line in
  one of them to the bold rules, so Frontiers' unflagged numbered
  subsections at the body size are headings. `PDF_CANONICAL_VERSION` stays 5.
- **The body size is the median of the lines' characters, not of the lines**
  (pdf-5, with the Python library). `fulltext::median_font_size` counts each
  line by its code points, averages the sizes either side of an exact half,
  and leaves out a line with no text, so a long table set small, one short
  cell per line, no longer makes every body line heading-sized.
  `PDF_CANONICAL_VERSION` is 5. With the body size right, a line matching a
  section pattern exactly is a heading over the body at any size, or bold or
  italic down to `EXACT_HEADING_FLOOR_RATIO` (0.9) of it (#628), since real
  headings set just over the body or bold just under it missed the 1.2 ratio
  or the floor; `FONT_SIZE_TOLERANCE` is the slack those comparisons take.
- **A PDF set the way Elsevier sets it segments** (pdf-4, #622, with the
  Python library): the heading floor is capped at the body median, numbered
  headings nest, a first-line indent starts a paragraph, and TeX spacing
  accents are joined to their letters. `PDF_CANONICAL_VERSION` was 4.
- **PICO: an integer `sample_size` is kept as its digits, and a blank part
  `description` is refused and re-asked** (#578, with the Python library). A
  float `sample_size` is still unstated, as in Python.
- **A structured extraction whose `extracted_content` is not a string is no
  content** (#570, with the Python library). `extract_from_batch` stored a
  JSON `null` as the text `"null"` at the model's confidence, and an object
  or a list as its JSON; it now reads as `""` at confidence 0.0 with no
  findings, which `is_valid` drops before consolidation.

- **Anthropic requests carry no `temperature` or `top_p`** (#705, as
  Python's): Claude Opus 4.7 and later refuse any sampling parameter on API
  version `2023-06-01`, which the crate sends, so the default `0.7` made
  every chat with a current Opus model a 400. `ChatRequest.temperature` and
  `top_p` still reach the OpenAI-compatible and Ollama protocols (as before,
  a reasoning model gets no `temperature`); `extra_body` can still set them.

## [0.3.0] - 2026-10-31

Published with the Python library's 0.12.0, from the same merge commit. **The
StudyAnalyzer release**, the port following Python item by item: canonical
text from JATS, Markdown, plain text, a segmented PDF and HTML (the `html`
feature), its retrieval chunks and the whole-paper check; in-process
embedding (the `embed` feature) and a per-paper chunk store; `find_passage`;
the PICO agent; `lookup_record`; the four-state retraction status and
`RetractionIndex`; streamed chat and context windows. **The `pdf` feature now
extracts with MuPDF** (#590), with typed errors (#598) and a cancellable,
time-bounded extraction (#600). Two defects the manual found are fixed:
`sync()` re-fetched every completed day, and a failed `atomic_write` left its
temporary behind. **Every module now has a manual page**
(`docs/manual/`), each example compiled as a doctest.

A minor bump because public APIs break, gathered here; each entry below
carries the argument.

### Changed — breaking (gathered)

- **`publications::fetchers::Fetcher::fetch` takes a `&mut dyn FetchSink`**
  and `FetchOutcome::records` is now `record_count` (the walk streams its
  records); `PartDisposition::Completed` carries an `Option<PartCheckpoint>`.
- **The quality extractors' surface is Python's**: `is_negated`,
  `NEGATION_WORDS`, `NEGATION_CONTEXT_WINDOW` and `NUMBER` are removed;
  `is_denied`, `COUNT` and the rule tables are added.
- **`PdfTextExtractor`** returns `PdfError` rather than `String` (#598), and
  an implementor must implement `extract_blocks_within` / `page_texts_within`
  (#600); the `pdf` feature builds MuPDF, not PDFium (#590).
- **The LLM client**: `ChatRequest` gains `num_ctx`, `Protocol` an `Ollama`
  variant, `ProtocolError` a `Malformed` variant, `parse_response` takes the
  request's messages, the `ollama` provider speaks `/api/chat` rather than
  `/v1/chat/completions`, and `ChatError` is `#[non_exhaustive]` (see
  *Recorded in the Python CHANGELOG* below).
- **Struct literals**: `FullTextResult` gains `pdf_download_failure` (#594),
  and `JATSTableInfo` (with the FFI's `JatsTable`) `header_rows` and
  `body_rows`.
- **`publications::sync::sync()` returns `Result<SyncReport, DbError>`**
  (was `Result<SyncOutcome, DbError>`; `SyncOutcome` is gone, and the source
  list is `SyncReport::sources_synced`).
- **`quality::next_tier()` takes a fifth argument, `deep_attempted: bool`**
  (Python's #489: a Tier 3 result naming no design leaves a conclusive Tier 1
  standing).
- **`atomic::TEMP_SUFFIX_LEN`** is 61 (was 18), the exact length a temporary
  name adds.

### Recorded in the Python CHANGELOG

These Rust changes were written up once, in the repository's
[`CHANGELOG.md`](../../CHANGELOG.md) under `[0.12.0]`, which carries the
argument:

- **Streamed chat**: `LlmClient::chat_stream` with `StreamDelta`, cancelled
  by `ControlFlow::Break`.
- **Context windows and Ollama's `num_ctx`**: `LlmClient::context_window`,
  `ContextWindowError::NoSuchModel`; the breaking `/api/chat` move above.
- **`ChatError` is `#[non_exhaustive]`** and gains `Stream` and
  `StreamingToolsUnsupported`; Anthropic's extended thinking drops
  `temperature` and `top_p`, and every thinking block is kept.
- **`publications::lookup::lookup_record`**: one paper's record by PMID, DOI,
  PMC ID or PPR accession.
- **A Tier 3 result naming no study design no longer replaces a conclusive
  Tier 1** (#489): `assess` goes on as if Tier 3 had not been asked, and
  `next_tier` takes `deep_attempted` (the break above).
- **A caller's `html` source no longer ends `FullTextService`'s chain**
  (#579), and the OpenAlex normaliser reads `ids.pmcid`.
- **A fresh `FullTextCache` saves its PDFs and HTML** (#592).
- **The chunk store refuses a stored span that is not the chunker's** (#587),
  and its tests run on PostgreSQL too (#588).
- **`RetractionIndex::build` refuses an export with no recognised nature**
  (#522); a notice's own PMID is stored unpadded (#523).
- **`bmlib-ffi` builds no longer embed the builder's paths** (#490).

### Fixed — a day `sync()` completed is durable, not re-fetched on every run
`sync_source` stored `download_days.downloaded_at` (and each part's
`completed_at`) as chrono's `Display` form, `2024-06-11 12:00:00 UTC`, which
`read_aware_timestamp` (RFC 3339) cannot read, so the durability rule judged
every completed day unfinished and re-fetched it on every run: no record lost,
but nothing ever done. It now writes Python's `isoformat()` shape,
`2024-06-11T12:00:00.000000+00:00`, which Python's `fromisoformat` reads as
well. A row written by an earlier version is re-fetched once more and then
rewritten. `tests/sync_source.rs` gains `a_completed_day_is_not_fetched_again`
(mutation-checked), and the manual's `sync` example asserts the second run.
Found writing the Rust manual's `publications` page.

### Fixed — a failed `atomic_write` leaves no temporary file behind
`atomic::atomic_write` documented removing its temporary file on every path
and no longer did, so a write failing after the temporary was created (a full
disk at `sync_all`, a rename refused) left `<name>.bmlib-tmp-uuid4hex…` beside
the target, in the full-text cache or a template directory. It is removed
again, as Python's helper does, and `tests/cache.rs` gains a failing-rename
test (mutation-checked). The unique token is now fixed-width, so
`TEMP_SUFFIX_LEN` (now 61, was 18) is exactly the length a temporary name adds,
where it had understated it. `TemplateEngine::install_defaults`' rustdoc no
longer claims a WARNING for a skipped dangling symlink: the crate has no
logger. Found writing the Rust manual's `atomic` page.

### Added — a PDF extraction can be cancelled or bounded in time (#600)
`PdfLimit { cancel: Option<Arc<AtomicBool>>, deadline: Option<Instant> }`
(`fulltext::pdf_text`, re-exported) and `PdfTextExtractor::extract_blocks_within`
/ `page_texts_within`; `extract_blocks` and `page_texts` are now provided
methods passing `PdfLimit::default()`, which stops never (an implementor of the
trait must implement the two `_within` methods instead — breaking for one).
`MupdfExtractor` runs every page with one MuPDF cookie, and while a limit is
set a scoped watcher thread checks it every `LIMIT_WATCH_INTERVAL` (10 ms) and
sets the cookie's `abort`, so **one pathological page stops while it runs**:
measured once in a debug build, a page taking 4.6 s unlimited stops about 60 ms
after the extraction starts, given a 50 ms deadline or a cancel at 50 ms (the
test asserts under 1 s). MuPDF ends an aborted page silently, so the flag is read
back after each page and a page cut short is `PdfErrorKind::Cancelled` or
`TimedOut`, never a short page. Passing a cookie changes nothing else MuPDF does
but count: the PDF-bytes contract is unchanged. `MupdfPdfExtractor` (the
service's adapter) takes no limit.

### Changed — breaking: a PDF extraction error is typed (#598)
`PdfTextExtractor::extract_blocks` and `page_texts` return
`Result<_, PdfError>` rather than `Result<_, String>`. `PdfError { kind,
message }` (in `fulltext::pdf_text`, re-exported from `fulltext`) says whose
fault a failure is: `PdfErrorKind::Encrypted` (the message says to remove the
password), `Unreadable` (MuPDF's `FORMAT`, `SYNTAX` or `UNSUPPORTED`) or
`Engine` (every other MuPDF code, the crate's own errors, and anything
unplaced). The message never names the path; MuPDF's own open messages did,
and the path is removed. `PdfErrorKind` is `#[non_exhaustive]`, and its
`as_str()` is Python's `PDFErrorKind` value; `is_the_files()` is the split, and
`tests/fixtures/pdf_error_kinds.json` holds both languages to it.
`ConversionResult::failure` takes a `PdfError` rather than a string and sets
`error_kind` with the message. `ConversionResult` gains
`error_kind: Option<PdfErrorKind>` (a struct literal must name it, or use
`..ConversionResult::default()`). `MupdfPdfExtractor` still reports a failure
as `PdfExtractError::Conversion(String)`, now the `PdfError`'s message.

### Fixed, breaking for a struct literal — follows Python's failed PDF download (#594)
`FullTextResult::pdf_download_failure: Option<String>` (`#[serde(default)]`)
names why a PDF tier's download left no `file_path`: `"http-<status>"`,
`"not-a-pdf"`, `"request-failed"` or `"write-failed"`; `None` when the PDF was
cached or no download was attempted. A struct literal of `FullTextResult` must
now name the field. `tests/fulltext_source_contract.rs` checks it in every case
of the shared fixture.

### Changed — follows Python's page furniture (#591)
`fulltext::segmenter::page_furniture` and `drop_page_furniture`, with
`FURNITURE_PAGE_RATIO`, `FURNITURE_MIN_PAGES`, `FURNITURE_Y_TOLERANCE` and
`FURNITURE_MAX_EDGE_LINES` (a candidate is furniture only at its page's edge);
`segment_document` sets furniture aside first. `PDF_CANONICAL_VERSION` is 3.
Over 231 PDFs' Python blocks the two segmenters give the same canonical text
in every one.

### Changed — breaking: the `pdf` feature extracts with MuPDF (#590)
`fulltext::pdfium_backend` (`PdfiumExtractor`, `PdfiumPdfExtractor`, the
font-name guesses `font_name_is_bold`/`font_name_is_italic` and their
constants) is gone; `fulltext::mupdf_backend` has `MupdfExtractor` and
`MupdfPdfExtractor` (both `new()`, holding nothing), over the `mupdf` crate
(`=0.8.0`, MuPDF 1.27.2, `default-features = false` with `base14-fonts`) — the
engine Python's PyMuPDF binds, compiled from source and linked statically, so
`pdfium-bundled`'s download and `PDFIUM_BUNDLED_CACHE_DIR` are gone too, and a
sandboxed app loads nothing at run time. PDFium reported every line-end hyphen
as U+0002 (4,282 in 143 of 151 corpus PDFs) and duplicated characters where
its text segments overlapped (`ther\x02 r\x02 apy`); MuPDF reports neither.
The backend reads a line as `get_text("dict")` does: PyMuPDF's flags (199,
and 195 for page text, both clipping to the clip path within the mediabox),
its span grouping (size, font flags with the superscript bit, character flags
less `SYNTHETIC`, colour, font name) and dominant-span rule, bold and italic
from MuPDF's own font flags, the font name as its bytes in Latin-1 less a
subset tag (`Font::name` panics on a name that is not UTF-8, and a corpus PDF
carries an EUC-KR one; `pymupdf_font_name`), characters whose box misses the
page dropped, the line's box the kept characters' union, and the whole page — contents, then annotations and widgets — run into one device
over an empty text page bounded by the page, as PyMuPDF does
(`Page::to_text_page` runs the contents alone, three figure labels in one
corpus PDF are `FreeText` annotations, and a second device would close the
page twice, reversing a right-to-left line again). `page_texts` is written as
PyMuPDF's `get_text()` writes it, not by MuPDF's text writer, which adds a
blank line per block and can emit bytes that are not UTF-8. Over that 151-PDF
corpus 143 PDFs give PyMuPDF 1.28.5's lines exactly, with every font, size,
bold and italic identical, and 149 give PyMuPDF 1.27.2's (the same MuPDF
release); page texts are 130 and 151 of 151, and the canonical text through
the segmenter 140 against 1.28.5. The rest are combining accents placed
either side of a space and the boxes of a subset-tagged base-14 face (both the
version gap, PyMuPDF 1.27.2 agreeing with the crate), glyphs with no Unicode
in two PDFs, and line boxes round maths fonts. Not read: the bidirectional
level, `JM_char_quad`'s box correction (both need fields the crate does not
expose) and PyMuPDF's rotation reset, so a rotated page's boxes are in the
rotated frame.
`tests/pdf_extraction_contract.rs` holds it to Python from a committed PDF's
bytes. The `pdf` feature now needs a C compiler and libclang (bindgen), and
CI lints it.

### Changed — follows Python's soft-hyphen join (#590)
`fulltext::canonical::join_soft_hyphens`, applied to every paragraph by
`canonical_from_segmented`; `PDF_CANONICAL_VERSION` is 2.

### Added — follows Python's chunk store (StudyAnalyzer item 8)
`embed::store` (`ensure_schema`, `index_paper`, `search`, `delete_paper`, the
`ChunkEmbedder` trait, `ChunkHit`, `ChunkSetLabel`, `LabelField`, `StoreError`
— `#[non_exhaustive]`, one variant per Python error class — and the pure
`encode_vector`, `decode_vector`, `score`, `rank`), generic over `dyn Db` and
needing no feature; `Embedder` implements `ChunkEmbedder` under `embed`.
`Embedder::load_model` and `Embedder::model()` carry the `ModelFile`;
`EMBEDDING_RECIPE_VERSION`. Held to Python bit for bit by
`tests/fixtures/vector_store.json`; 37 SQLite tests, a PostgreSQL round trip in
`postgres_live`, and a live test with the real embedder. Since PR #586's
review, `decode_vector` refuses a stored vector that is not unit length (one
bad exponent had ranked its chunk first), a corrupt chunk count is compared by
length before an index list is collected (10^12 would have aborted), and
`load_model` refuses a file that is not `model.size` bytes before loading it. **`sha2` is no longer
optional** (the store's text digest needs it without `embed`), so a
`--no-default-features` build now compiles it.

### Added — follows Python's PICO agent (StudyAnalyzer item 7)
`quality::PicoAgent` (`check_suitability`, `extract(title, text,
min_similarity)`, `pico_condenser`), `quality::pico_models` (`PicoExtraction`,
`PicoPart`, `PicoPartState`, `PicoCitation`, `PicoSuitability`, and `PicoError`,
`#[non_exhaustive]`, whose `kind()` is Python's `PicoErrorKind` value), the
pure readers `verify_quotes`, `read_part`, `read_extraction` and
`read_suitability`, and the eight prompt constants. Citation offsets are
`char` indices into `text` as passed. `LlmCondenser::with_prompts` builds the
Cochrane map-reduce over another agent's prompts and query. Held to Python by
`tests/pico_oracle.rs` over `rust/oracle/dump_pico_agent.py`: whole agent runs
on scripted replies, comparing results, the messages sent, the model-call count
and every prompt constant.

### Changed (item 7)
`cochrane_assessor`'s refusal rules for a digest are `condense_checked`, shared
with the PICO agent; the Cochrane assessor's behaviour and note are unchanged.
A refusal returns its reason, which `PicoError::CondensationFailed` carries, as
Python's message does. The digest is stripped as Python's `str.strip()` strips
it (`pyvalue::python_strip`): `str::trim` kept U+001C–U+001F, so a digest of
those alone was sent to the model where Python refused it.
`ContextModel::complete` documents that a completion stopped at the output
ceiling is an `Err`, as Python's processor now fails such a batch. The PICO
oracle has 34 cases.

### Added — follows Python's canonical text from HTML and the full-text check (StudyAnalyzer item 4c)
`fulltext::canonical::canonical_from_html` and `HTML_CANONICAL_VERSION`
(`html::PRUNED` and `html::BLOCKS` name the rules), behind the new `html`
feature, which pulls in `scraper` 0.27 over html5ever 0.39 and `ego-tree` 0.11
(scraper and ego-tree ISC, html5ever MIT/Apache-2.0; `selectors` and
`cssparser`, MPL-2.0, come with scraper); `html::MIN_ARTICLE_SHARE`; every walk is iterative over ego-tree's edges, so deep nesting costs
no stack; html5ever is 0.39 here and 0.40 in Python's markupever until #558; `SourceFormat::Html`
(`"html"`). `fulltext::canonical::assess_full_text`, which validates its input and
returns `Result<FullTextAssessment, CanonicalError>` (a stored text that
fails validation is an error, not a panic), `FullTextAssessment`
(`#[non_exhaustive]`, built only by `assess_full_text`), `count_words` and
`MIN_BODY_WORDS`, compiled without the feature. Held to
Python's by the `html` cases of `tests/fixtures/canonical_text.json` (run only
with `html`; CI's `pdf` test row now enables it) and by
`tests/fixtures/full_text_assessment.json`.

### Changed (item 4c)
`SourceFormat` gains `Html` and is now `#[non_exhaustive]`, so a `match` on it
needs a wildcard arm; a format added later is then not a breaking change. The
enum is new in this release (item 4a), so no released `match` breaks.

### Added — follows Python's canonical text from a PDF (StudyAnalyzer item 4b)
`fulltext::canonical::canonical_from_segmented` and `PDF_CANONICAL_VERSION`,
`SourceFormat::Pdf` (`"pdf"`), and `split_paragraphs`, which
`canonical_from_plain_text` now calls, held to Python's by the `pdf` cases of
`tests/fixtures/canonical_text.json`. Compiled without the `pdf` feature: it
reads the segmenter's `SegmentedDocument`.

### Changed (item 4b)
`SourceFormat` gains `Pdf`. The enum is new in this release (item 4a), so no
released `match` breaks.

### Added — follows Python's canonical-text chunker (StudyAnalyzer item 3)
`fulltext::canonical::chunk_canonical`, `Chunk`, `ChunkError`,
`sentence_spans`, `is_abbreviation`, `ABBREVIATIONS`, `CHUNKER_VERSION`,
`DEFAULT_MAX_CHARS` and `DEFAULT_OVERLAP_CHARS` (PR #554), held to Python's by
the shared `tests/fixtures/canonical_chunks.json`. Rust's `regex` has no
lookbehind, so the abbreviation rule is a whole-token check in both languages.

### Added — follows Python's canonical text (StudyAnalyzer item 4a)
`fulltext::canonical`: `CanonicalText`, `TextSpan` (code points),
`CanonicalSection`, `CanonicalBlock`, `BlockKind`, `SourceFormat`,
`CanonicalError`, `assemble` (which panics on a level below `TOP_LEVEL`, as
Python's raises), and the three converters `canonical_from_jats`,
`canonical_from_markdown` and `canonical_from_plain_text`, held to Python's by
the shared `tests/fixtures/canonical_text.json`, cases and refusals alike.
`CanonicalText::from_value` validates; a plain serde `Deserialize` does not,
though it too requires the `title_span` and `heading_span` keys.
`JATSReferenceInfo::formatted_citation()`, the port of Python's property,
moved out of the JATS oracle test into the library.

### Changed — breaking
`JATSTableInfo` gains `header_rows` and `body_rows` (`#[serde(default)]`), and
the FFI's `JatsTable` the same two fields, so a struct literal of either must
name them.

### Changed — follows Python's review wording (#453)
`quality::extractors`: `systematic_review` gains four keywords ("systematically
searched", "systematically reviewed", "systematic search", "systematic
literature search"), a `STUDY_TYPE_PATTERNS` entry of two patterns reading a
search of a named database (`review_database!`), and a `STUDY_TYPE_EXCLUSIONS`
entry ("non-systematic", "not systematic", "evidence before this study", …).
The patterns are transcribed byte for byte from Python's, and Python's
transcription tests hold the patterns, the keywords and the exclusions to its
own. The quality oracle's review-search case now reads `systematic_review`,
and three new cases cover a search keyword, a non-systematic search and a
trial's "Research in context" panel.

### Added — follows Python's embedder
`embed`: the embedding constants (`EMBEDDING_DIM`, `QUERY_PREFIX`, `MAX_TOKENS`),
the vector rules (`truncate_and_normalize`, which refuses a NaN or infinite
kept value, or a norm below `1e-12`, with `VectorError::NotScalable` (#530), `query_text`,
`check_texts`) and the
pinned model files (`ModelFile`, `ARCTIC_EMBED_L_V2_F16`, `ARCTIC_EMBED_L_V2_Q8_0`),
held to Python's by the shared `tests/fixtures/embedding_contract.json`. With the
new `embed` feature (and `embed-metal`): `verify_model` and `ModelError`, and with
`http-ureq` too `download_model`, which streams to a temporary file of its own
(so concurrent calls are safe), stops at the first byte past the pinned size,
checks size and sha256, and renames only on a match. Its `progress` callback is
`FnMut(u64, u64) -> bool`: returning `false` cancels the download, removes the
temporary file and returns `ModelError::Cancelled`. `ModelFile::check` refuses
a file that cannot be pinned (`ModelError::Invalid`).
`Embedder` (feature `embed`), over llama-cpp-2: `load`, `embed_documents` and
`embed_query`, with `EmbedError` (`EmptyText`, `TooLong`, `Vector`, `Load`, `Decode`; #532 split
`Llama` into the last two, a load failure and an embedding one, and Python raises a subclass per variant). CLS pooling,
texts length-sorted and packed up to 8192 tokens and 16 per batch, results in
input order. A text over `MAX_TOKENS` is refused, never cut short; a missing or
unloadable model is an `EmbedError` too. Held to the reference vectors by
`tests/embed_live.rs` (Python's live tests, same names and floors) when
`BMLIB_EMBED_MODEL` is set; CI runs a `Rust test (embed)` job without a model.

### Added — follows Python's find_passage
`citations::passage_match`: `find_passage`, which locates an (LLM-copied)
quote in its source and returns the source's own wording for the span, with
`PassageMatch`, `PassageSpan` (both `#[non_exhaustive]`, so only
`find_passage` builds them) and `InvalidSimilarity`, beside the normalisation
(`fold_char`, `normalize_with_offsets`, `occurs_once`). A port of Python's,
operation for operation — the same span and the same `f64` similarity — held
to it by the shared `tests/fixtures/passage_match.json` and a differential
oracle, with a crate-private port of `difflib.SequenceMatcher` held to CPython
by an oracle of its own. Spans are `char` (code-point) indices, as in Python;
a threshold outside `(0, 1]`, or NaN, is an `Err`. An exact match never starts
or ends inside a word or one source character, as in Python.

### Added — follows Python's #504 (retraction status)
`publications::retraction_status`: `retraction_status`, the Crossref request
builder and response parser, and the evidence and verdict types, held to
Python by the shared `tests/fixtures/retraction_status.json`. Beside them,
`RetractionIndex`, which only Rust has: the export parsed by the existing
CSV reader into a versioned file (`to_bytes` / `from_bytes`), looked up by
DOI or canonical PMID, whose `lookup` returns `None` — "not consulted" —
when neither identifier is usable, or a PMID is given that is not one. An
index of another version, one holding no notice or an entry no lookup could
find, and an export in which no notice carries a paper DOI (or none a PMID),
are refused.

### Fixed — follows Python's #504 (a PMID's shape)
`lookup_retractions` and `store_retraction_notices` read a PMID by
`retractions::canonical_pmid` (ASCII digits, no leading zeros), so a padded PMID
on either side matches, and a lookup given a non-digit PMID is refused,
whatever the DOI.

### Fixed — follows Python's #485 (a blank cache key)
`FullTextService::fetch_fulltext` keyed the cache on any non-empty
`identifier`, so a whitespace-only one was shared by every call spelling it
the same way and served one article for another as `cached`. A key that is
all whitespace by Python's `str.isspace` is now no key — `char::is_whitespace`
plus U+001C-U+001F, which Unicode's `White_Space` and so `str::trim` leave out;
a padded key stays the caller's own.
Python's other half, a key that is not text or carries a lone surrogate, has
no Rust counterpart: `Option<String>` admits neither.

### Changed — follows Python's #145 (`JATSAuthorInfo.affiliations`)
The JATS reader reads `<aff>`: an `<aff>` takes a text buffer and merges back
where it stands, an `OpenAffiliation` frame (an `<aff>`'s markers — a leading
`<sup>`, a `<target>`'s content — and `<target>` anchors, or an
`<aff-alternatives>`' shared record) is pushed per element, a contributor's
`<xref rid>` IDREFs and own `<aff>` are kept on its builder as
`AffiliationLink::Xref` / `AffiliationLink::Held`, and `resolve_affiliations`
gives each author its explicit links or, failing those, the unlinked `<aff>`
of its own group (only where no author in that group links one) and then
(only where no author in the article links anything) of `<article-meta>` —
Python's rules, the group-level guard PR #482's review. A declared link naming
nothing and one resolving to empty text are still links, so neither inherits.
An `<aff-alternatives>` reads its first version to carry text.
`ContribGroupFrame` replaces the bare role on `contrib_group_stack`,
`AffiliationPlacement::Group` carries its group's serial, and `author_slots`
holds a `BuiltAuthor` carrying the links. Three WARNING lines follow Python's:
a declared aff link naming nothing, a link whose `<aff>` carried text bmlib read
as empty, and an affiliation (a whole `<aff>`, or one part of a `<target>`
block) nobody receives. `ParseUnwindState` gains `open_affiliations`.

Port gap, tracked by #432 and #426: the reader has no marked spans yet (#423,
#425, #429), so where Python cuts a span the port keeps it:
- an `<aff>` inside a `<collab>` (plain, in `<collab-alternatives>`, or a
  roster's own group `<aff>` inside the `<collab>`) still welds into the
  consortium's name, own or cited — `<collab>WHO<aff>Geneva</aff></collab>`
  is the cited author `'WHOGeneva'` in `references[].authors`, Python's
  `'WHO'`;
- an `<xref>` inside an `<aff>` stays in its text;
- `affiliation_is_blank_so_far` sees no note spans, so in
  `<aff><xref ref-type="fn">*</xref><sup>1</sup>Univ</aff>` the `1` is kept as
  text where Python cuts it as a marker.

Those five fixtures stay Python-only. A `<target>` wrapped in a marker
(`<sup>`, `<label>`, emphasis) or deposited right after its `<sup>` splits as
Python's does (PR review).

Cases and tests:
- The JATS corpus gains fifty-four `inline/aff-145/*` cases (85 → 139), and
  the two Bentham notices' authors gain their affiliations.
- The audit corpus gains `only-open_affiliations` and
  `only-open_affiliations-many`.

### Changed — follows Python's #367 (RCT recall in `extract_study_type`)
`STUDY_TYPE_PATTERNS` is Python's table, transcribed through `concat!` pieces
named after Python's (`rct_design_modifier!`, `not_a_participant!`,
`auxiliary!`, `subject!`, `before!`, `split_first!`, `split_second!`,
`split_end!`, `not_a_data_split!`, `participants!`).
Python's `TestTheRustPortTranscribesThePatterns` expands them and holds the
seven patterns byte-identical to its own, since the oracle replays behaviour
cases only; since PR #455's review it also refuses a table element outside
any `concat!`, and a second test holds the `rct` exclusions and the singular
rule to Python's. A type tries the patterns after its keywords, refused by
the same exclusions, which gain `non-random`, `not random` and the named
non-random designs (`non random`, `quasi-random`, `quasi random`,
`quasirandom`, `pseudo-randomi`, `pseudo randomi`, `pseudorandomi`).
`SINGULAR_ONLY_STUDY_TYPES` (`["rct"]`) stops the `rct` keywords matching a
plural. `iter_keyword_positions` keeps its signature and its plural.

Cases and tests:
- The corpus gains sixty-one `367/*` cases (575 → 636).
- `study/rcts-plural-matches` is renamed `study/rcts-plural-does-not-match`,
  and it and `st/rct-plural` now expect `unknown`.
- `cw/combining-mark-before-keyword` reads `"éRCT was included."` instead of
  `"éRCTs …"`. Python now reads the plural as `unknown` too, so the
  correction would have been stale. The character-class divergence it pins
  is unchanged.
- `keywords_match_on_word_boundaries` reads `"Two RCTs were included."` as
  `unknown`.

### Fixed — the regex engine gave up on long full text, and the port said nothing
`fancy-regex`'s default backtrack limit (1,000,000 steps a search) was reached
by ordinary prose:
- the new allocation pattern, before it gained its literal-first lookahead,
  at 73k characters;
- the sample-size, power and CI patterns by 219k.

`.flatten()` then discarded the error, so the search stopped and every later
match was lost, where Python's `re`, which has no limit, read on. Every
pattern in `quality/extractors.rs` is now compiled with `BACKTRACK_LIMIT`
(10⁹). Every search goes through `find_all` / `captures_all` / `is_match`,
which report an engine error at ERROR rather than dropping it. Pinned by
`a_long_article_still_reads_its_allocation` and
`a_run_of_multicenter_neither_hangs_nor_hides_a_later_match`.

PR #455's review tightened it:
- the ERROR names the signal and the text's length;
- `is_match` takes the caller's answer for an engine error, so the denial
  and not-a-study-power checks refuse a credit rather than grant it;
- `extract_study_type` matches lazily, as Python's generator does, and
  searches no further than Python would;
- `keyword_positions` compiles through `build`, where a pattern that did
  not compile used to read as no matches.

Four unit tests drive a search the engine gives up on. That the signal then
still returns a determinate answer is filed as #456.

### Known divergence — Python's #346 (`peak_count`) is carried but not applied
Python holds a re-fetch of an unfinished day to `download_days.peak_count` and
refuses a shrink below half of it inside `settle_days` + 30 days. The Python PR
changed the DDL, `_ADDED_COLUMNS` and `DownloadDay`, so the schema and pubmodels
corpora went stale and the port gained the column (in both DDLs and
`ADDED_COLUMNS`) and `DownloadDay::peak_count`, serialised as Python does;
`DownloadDay::from_json` refuses a `peak_count` that is neither null nor a
non-negative integer, as Python's `from_dict` does (five pubmodels cases). The
port's `upsert_download_day` does not yet write it, and its sync applies no
hold; tracked as #444. A row the port inserts carries a NULL peak, which Python
reads as "nothing to hold to"; a row the port *updates* keeps the peak Python
wrote while its `record_count` moves, so it can read below the count. That only
ever understates the peak — Python refuses later than it should, never wrongly
— so a database the port writes is safe for Python to read, if less protected.

### Known divergence — Python's #406 (`authors_truncated`) is not ported yet
The Rust renderers still print `et al.` only beyond three names; tracked as #409.

### Known divergence — Python's #407 (`<citation-alternatives>`) is not ported yet
The Rust reference builder still reads a group's later alternatives first-wins; tracked as #411.

### Fixed — the port follows Python's #391 and #255 decision

#391 was pinned as a reproduction (`prose/391-*`, `a_citation_in_prose_is_cut_out`);
#255 had no case until this change added one. The Python PR that decided them
ported them in the same change, the Python CI's oracle step failing on the stale
corpus otherwise.

- A citation printed outside any `<ref>` stays in its sentence where a `<ref>`'s
  citation would write its string — a `<mixed-citation>`, or a `<citation>`
  carrying text of its own — and an element-only one (`<element-citation>`,
  `<nlm-citation>`, an untypeset `<citation>`) is cut out and counted, with one
  warning per article — an `<element-citation>` as before, an untypeset
  `<citation>` where it used to be merged whole. `ProseCitationFrame` carries the typeset test
  outside a `<ref>`; a nested citation that merges passes its text to the one
  around it, so one loss is one count. The `QUIRK:` at the preamble is gone, and
  an element-only `<citation>` in prose no longer runs its parts together.
- A `<p>` inside a prose citation's `<annotation>` or `<fn>` is the citation's
  text and is no longer routed as a paragraph as well — printed once inside the
  sentence with a typeset citation, and lost and counted with an element-only
  one, where it used to stand as a paragraph. Whether a `<p>` is a citation's is
  asked of `element_stack` (`paragraph_is_a_prose_citations`), ending at a
  `<fig>`/`<table-wrap>`, so a stranded frame cannot withhold every later
  paragraph and an exhibit in a citation's note keeps its caption.
- PR #440's review, ported with the Python: a group rendition counts as printed
  only where it carried text; `owning_exhibit_footnote` stops at a citation
  element, so a citation's own `<fn>` marker is not counted missing; an
  element-only citation in an `<array>` cell, which no table collects, is
  counted; the warning says "deposited outside any `<ref>`"; and
  `ProseCitationFrame` carries its `element`, from which `is_group()` and
  `prints()` are read.
- A `<citation-alternatives>` group printed in prose is one work: an
  element-only rendition beside a printed one is no loss, and the group counts
  once. The port gains a prose-only arm for the element; inside a `<ref>` the
  group is still #411.
- `ParseUnwindState` gains `open_prose_citations`, with a message naming what a
  stranded frame costs — that one citation's accounting — and `open_elements`'
  message adds that a stranded citation element takes every later `<p>`.
- The two cases are renamed for what they now pin
  (`prose/391-a-mixed-citation-in-a-paragraph-stays-in-it`,
  `prose/391-an-element-citation-in-a-paragraph-is-cut-out-and-counted`), and
  eleven are added — #255's front-matter self-citation, a note in a prose
  citation, an element citation of fields alone, and eight from the review:
  a figure in a citation's note, a nested typeset citation, an indented
  element-only `<citation>`, an `<x>` in an `<element-citation>`, a citation in
  an abstract, in a figure caption and in a table footnote, and a group of two
  typeset renditions (JATS corpus 74 → 85) — with
  two `only-open_prose_citations*` audit cases. The reproduction test is now
  `a_citation_in_prose_stays_where_it_is_typeset`.

### Fixed — the port follows Python's #385 and #397 fixes

Both reproductions were pinned so that a Python fix would force the port to
follow, and the Python PR that fixed them ported them in the same change
(the Python CI's oracle step would otherwise have failed on the stale corpus).

- **#385** — `models::join_citation_parts`, one function for the harness's
  `formatted_citation` and `service::format_ref_html`, follows a component
  already ending in `.`, `?` or `!` with a bare space instead of `". "`. The
  HTML side reads past a trailing closing tag. A deposited `,`/`;`/`:` is left
  as deposited. The `QUIRK:` in `format_ref_html` is gone.
- **#397** — `classify_cited_pub_id` reads a cited `<pub-id>`'s declared
  type first. `pmid`/`pubmed` is the PMID at any length (ASCII digits only), a
  number under any other type is never a PMID, a DOI shape is the DOI whatever
  it declares but never over a declared one, and a `medline` number fills only
  an empty PMID. `ReferenceBuilder` gains `doi_is_typed`/`pmid_is_typed`, and
  the reader gains a `current_pub_id_type` slot, which is in the audit's
  routing flags. `is_digit_text` and the arm's `QUIRK:` are gone.
- The corpus cases are renamed for the behaviour they now pin
  (`cited/385-a-fourth-author-takes-one-period`,
  `build_html/ref_four_authors_take_one_period`,
  `cited/397-a-declared-six-digit-pmid-is-read`,
  `cited/397-a-mixed-citations-declared-six-digit-pmid-is-read`). Three are
  added: a sentence-ending source or title, the `medline` precedence, and
  numbers under other types. The JATS corpus is 71 → 74 documents. The two
  reproduction tests became `a_sentence_ending_takes_no_second_mark`,
  `the_joiner_reads_past_a_closing_tag_only_in_markup` and
  `a_cited_pub_id_is_read_by_its_declared_type`.

### Fixed — three exhaustion-report names Python does not have

`fulltext/service.rs`'s `fetch_error_name` reported a malformed body as
`MalformedError`, a bad configuration as `ConfigError` and an unreadable
checkpoint as `ResumeUnreadableError`. Python has none of those classes: its
exhaustion report renders `f"{type(exc).__name__}"`, and the fetcher layer
measures `ValueError` for all three (the corpus's `fetch/http-error` case pins
it for a malformed body). The arms are unreachable from that module — its
`HttpClient` has one method and this module reads the JSON itself — so nothing
called the invented names out. They are `ValueError` now, and a unit test states
the whole table, which is the only place it can be pinned: no behaviour reaches
those arms.

### Tests — the three `ValueError`-shaped fetcher failures are pinned

`sync.rs`'s `error_type_name` mapped `Malformed`, `Config` and
`ResumeUnreadable` to `ValueError` with **no test anywhere** — the only names the
suite pinned were `TransportError` and `HTTPStatusError`, so a mutant could
rename any of the three and stay green. A named test drives each through a real
failed day and asserts the day error line; all three mutants are killed.
### Tests — three more open JATS defects are pinned as reproductions

Each was measured against the live library before it entered the corpus:

- **#314** — a `<mixed-citation>`'s deposit glues a `<name>`'s `<surname>` and
  `<given-names>` together (`KalahastyR, MotatiL`), because the printed string
  is every descendant concatenated; the reference's structured `authors` are
  right. `cited/314-a-names-parts-glue-in-a-mixed-citation` and
  `build_html/ref_a_glued_mixed_citation` pin both renderers.
- **#288** — an `<award-group>`'s `<principal-award-recipient>` reaches no
  field: the funder and the award number are modelled, the recipient is
  nowhere, and its `<name>` does not become an article author.
  `cited/288-a-principal-award-recipient-reaches-no-field` pins it.
- **#150** — a `<ref>` carrying only a `<note>` renders as an empty `<li>`
  (`cited/150-a-ref-of-only-a-note-renders-nothing` and
  `build_html/ref_a_note_only_reference_renders_an_empty_li`).

The JATS corpus grows 68 → 71 documents and the service corpus 71 → 73 cases;
three named tests state the rules and one more pins the two HTML shapes.

### Changed — one shape for a declared divergence, and a net over it

A `corrected` block took **four shapes** across the corpora: the documented
object (`{ok, value, why, issue}`), a bare `true`, a bare string, and — in
`quality_llm` — a `divergence` note with **no** correction beside it. The last
was stale: `parse_assessment/flag-string` described a divergence Python had
already adopted away in the quality-narrowing batch, so the note claimed a
difference the corpus's own regenerated expectation contradicts, and no test
read it.

`llm_processor`'s three cases and `result_dict`'s one now carry the object — their
expected values move out of Rust code and into the corpus, where every other
corpus keeps them — and the stale note is retired.
`scripts/rerun_rust_oracle.py`'s new `marker_problems()` refuses any other shape:
an object with a non-empty `why`, an outcome (`value`, or `ok: false` with an
`error`), and no `divergence` key. Both `the_port_agrees_with_python_on_every_case`
tests now compare the corpus's value and assert it **still differs** from Python's,
so a correction that has become Python's answer fails rather than passing
quietly.

### Fixed — `sync()` returned a wrapper whose source list was never written

`sync()` returned a `SyncOutcome` wrapping the `SyncReport` **and** carrying a
second `sources_synced`, documented as *"every source whose sync loop ran to
completion"* and **never assigned**: a caller read `[]` for every run, and
`a_source_with_no_fetcher_is_not_synced` — the only test that called `sync()` —
asserted that emptiness, so it passed for a reason unrelated to its name.

Both are gone: **`sync()` returns `Result<SyncReport, DbError>`**, which is
Python's `SyncReport`, and the source list is `SyncReport::sources_synced`. The
wrapper had no other field and no non-test caller, so it was a gratuitous
difference in the return *shape* as well as the home of the dead field.
Breaking: `sync(..)?.report` becomes `sync(..)?`, and in 0.2.0 a caller reading
`outcome.sources_synced` reads `sync(..)?.sources_synced`. Both halves of the
list are pinned now — `a_source_with_a_fetcher_is_named_in_the_source_list` and the
no-fetcher case.

### Added — a live end-to-end `sync()`

`tests/live_sync.rs` runs the whole pipeline — `builtin_registry` → fetcher →
walk → storage → day bookkeeping — against one settled bioRxiv day into an
**in-memory** database, gated on `BMLIB_LIVE_TESTS` exactly as
`live_network.rs` is. It found the field above on its first run. It asserts
shape rather than content: the run completes with no day errors, the stored day
row's count is the report's, and every stored record carries the DOI #343 makes
mandatory. Measured on 2024-01-15: 34 records.


### Tests — four open JATS defects are pinned as reproductions

The corpus now pins Python's current behaviour for four filed defects, so the
port follows Python the moment it fixes them rather than silently disagreeing
with a stale fixture. Each has a `QUIRK:` comment at the site that causes it and
a named test stating the rule:

- **#385** — a reference with a fourth author renders `et al..`, the period
  doubled, because `et al.` already ends in one and the parts are joined with
  `". "`. `cited/385-a-fourth-author-doubles-the-period` and
  `build_html/ref_four_authors_double_the_period` pin both renderers, and
  `cited/385-exactly-three-authors-do-not` pins the arm boundary.
- **#397** — a cited `pub-id` is classified by its shape, not the declared
  `pub-id-type`, so a declared six-digit PMID is refused.
  `cited/397-a-declared-six-digit-pmid-is-refused` carries a refused one beside a
  seven-digit one that is read, and
  `cited/397-a-mixed-citations-declared-six-digit-pmid-is-refused` pins the
  `<mixed-citation>` spelling, where the number survives inside the typeset
  string the field refused.
- **#393** — an element-only citation whose every child is one no field reads
  renders nothing, and the HTML reference list gets an empty `<li>`. All three
  shapes the issue names are pinned: the web reference, the conference deposit
  (`cited/393-a-conference-citation-no-field-reads-renders-nothing`) and the
  `<comment>` holding the whole reference, in
  `cited/393-a-citation-no-field-reads-renders-nothing`,
  `cited/393-a-comment-holding-the-reference-renders-nothing` and
  `build_html/ref_no_field_reads_renders_an_empty_li`.
- **#396** — an element-only citation's edition, publisher and comment reach no
  field and no counter. `cited/396-a-books-edition-publisher-and-comment-reach-no-field`
  pins the rendered loss.

The JATS corpus grows 60 → 68 documents and the service corpus 69 → 71 cases.


### Changed — the `fulltext` module follows Python's PR #355 decisions

**A caller's PMC ID is validated before it is used, and superseded when it
fails** (Python #304). A malformed id is recorded once as a fault and treated
as absent, so discovery runs in full — the ID Converter included — exactly as
with no id at all, where supplying one used to return strictly less than
omitting it. A well-formed id that neither Europe PMC nor NCBI serves is
**superseded by the Europe PMC search hit's id**, the hit whose free-PDF URL the
tier already trusted as the article; a usable caller id keeps the converter out,
because an ID Converter answer would make an identity claim that recovery never
made. A `pmcid` in the search response is validated where it is read — a bare
numeric one is normalised so it compares equal to the caller's prefixed
spelling, and a malformed or non-string one is a WARNING, a recorded fault, and
`None` so the converter is asked instead.

**A cached PDF keeps the abstract its retrieval returned** (Python #305), in an
`abstracts/` sidecar. It is written whenever a PDF is cached with a body-less
JATS rendering held back, whether or not that PDF yielded text, and read only on
a PDF hit that yields no text — alone, without a PDF, it is never a hit. The
directory is created by the first save, so a cache an earlier version built —
possibly read-only — still constructs. **This also reverts the previous
behaviour**, which treated a text-less PDF hit as a miss and re-ran the chain:
Python's decision was the sidecar alone, because for a `convert_pdfs = false`
caller every PDF hit became a network re-fetch. `FullTextCache` gains
`abstract_dir`, `save_abstract` and `get_abstract`; `delete`, `quarantine`
(HTML, then PDF, then abstract) and `clear` cover the new directory, and `clear`
skips one that is absent.

**The cache key is never hashed twice** (Python #309 part 1). `safe_filename`'s
pass-through bound is the new `MAX_KEY_CHARS` (171 — a 160-character prefix, `_`
and a ten-character digest, the longest key `sanitize_identifier` returns),
where it was `MAX_PREFIX_CHARS` (160). Below the bound the identifier passes
through unchanged; above it, it is sanitised. The cache corpus's last
`corrected` block is retired: `safe_filename/160`, `/161`, `/171` and `/172`
now agree with Python.

### Changed — the JATS reader follows Python's cited-name and NLM-citation decisions

**A cited `<name>` outside a `<person-group>` is an author** (Python PR #387,
Rust #388). JATS 1.3 admits `<name>` directly in both citation elements, and
the `<surname>`/`<given-names>` arms were gated on `in_ref_person_group` alone,
so such a reference stored no authors and the rendered bibliography printed
none. The widened gate is a **parent** test — inside the reference's
`person-group`, or a `<name>` directly in the citation — so a bare
`<string-name>` keeps the verbatim reading its own arm gives it.

**A `<name>` carrying `<given-names>` alone is a mononym** and its own author.
It used to be dropped, its given names left pending for the next cited surname
(`Madonna Smith` for two cited people). The flush happens at `</name>` only:
Wiley deposits some editors split across two `<person-group>`, given names in
the first and surname in the second, and the pending given names reassemble
them.

**A reference naming no work prints its deposit, however many components**
(Python #276). `R Core Team. (2019)` for a whole software citation is a pair the
component count let through; where there is a deposit and none of
`article_title`, `source` or `doi` is populated, the deposit is printed. This
reaches the reader's own `defers_to_the_deposit` in `fulltext::service` as well
as the structured model.

**The zero-author detector counts only the article's own contributor list**
(Python #264). It counted every name spelling anywhere in `<front>`, so a
journal's editors or a retraction notice's byline made an author-less notice
read as a routing failure (168 of 169 WARNINGs over the 97,909-article archive
artifact). The scope is structural, never the role.

**An NLM 2.x `<citation>` is a reference** (Python PR #394, Rust #395).
`<citation>` joins the mixed-content spellings and `<nlm-citation>` the
element-only ones. The DTD makes `<citation>` mixed content, but PMC deposits
it element-only (1,124,468 of 1,155,505 served carry no character data of their
own), so it writes the citation string only where it carries typeset text of
its own — directly or in an `<x>` — and reads as an `<element-citation>`
otherwise. A `<citation>` printed outside a `<ref>` merges back into its
sentence; a later `citation-type="display-unstructured"` part fills an
identifier the first part left empty; and a locator join made across whitespace
while the deposit looked element-only is undone if typeset text arrives before
the close.

The JATS oracle corpus grows from 43 to 60 documents — 9 that move on the
change, 6 pinning the direction it must not, and two reproducing the open
Python defect #391 (a `<mixed-citation>` or `<element-citation>` printed in
prose is cut out of the sentence, which the port mirrors) — the service corpus
by two, and five named tests state the rules.

### Changed — breaking
**The `Fetcher` trait, and where a walk's records go.** `fetch` takes one sink rather
than an `on_progress` closure, and the records reach the caller through it as they are
read instead of coming back in `FetchOutcome`:

- **`Fetcher::fetch(&self, request, sink: &mut dyn FetchSink)`**, where it took
  `on_progress: &mut dyn FnMut(Progress)` and returned the records in `FetchOutcome`.
- **`FetchOutcome::records: Vec<FetchedRecord>` is now `record_count: i64`**, and
  `FetchOutcome::completed` takes that count. A record belongs to the caller as soon as
  it is read; carrying it here as well would be a second copy, and the second copy is
  the peak the sink exists to remove.
- **`FetchSink`** (new) — `record` and `progress`: Python's `on_record` and
  `on_progress` as one object, because `sync`'s per-part flush needs the day's buffer
  *and* its connection at the same moment.
- **`CountingSink`** (new) — how a walk keeps the count it reports equal to what its
  caller received, which `FetchOutcome::records.len()` used to guarantee by
  construction.
- **`PartDisposition::Completed { checkpoint: Option<PartCheckpoint> }`**, where the
  checkpoint was bare: a part that came up short can now say *finished, no checkpoint*
  rather than claim one it did not earn or report no boundary at all.

**The quality extractors' public surface.** The module is now a transcription of
Python's own rule tables rather than a hand-rolled matcher, so the names follow
Python's:

- **Removed: `is_negated`, `NEGATION_WORDS`, `NEGATION_CONTEXT_WINDOW`.** Python
  replaced its negation-window model with `is_denied(text, start, end)`, which
  searches Python's `_DENIED_BEFORE`/`_DENIED_AFTER` — a negation at most three
  words before a mention with no preposition in between, or a negated verb of
  reporting straight after it. The window the port had refused **16 genuine
  confidence-interval reports** over a 5,976-abstract draw and found no real
  denial, because a CI is reported next to exactly that vocabulary.
- **Removed: `NUMBER`**, whose value is now Python's `_COUNT` under the name
  `COUNT` — the same pattern, with the lookarounds that refuse a fragment.
- **Added: `is_denied`, `COUNT`, `CI_PATTERNS`, `POWER_CALCULATION_KEYWORDS`,
  `POWER_CALCULATION_PATTERNS`, `DENIAL_LOOKAROUND`, `find_ci_context`**.
- **`parse_number` now strips every non-digit**, as Python's `int(re.sub(r"\D",
  "", raw))` does, rather than only commas; a count deposited in a non-ASCII
  decimal script reads as itself.
- **`find_sample_size`, `has_power_calculation`, `has_ci_reporting` and
  `extract_text_context` keep their signatures**; `has_exclusion_pattern`'s
  `exclusion_patterns` is now the only length it takes, unchanged.

**`strip_nested_articles` names the region it refuses** (following Python's
issue #186). It returned `Result<Option<String>, UnterminatedMarkupError>`, with
`Ok(None)` for a region left open. It now returns `Result<String,
StripNestedArticlesError>`, with two variants:

- `StripNestedArticlesError::Unterminated(UnterminatedMarkupError)`: the refusal
  that was already there, unchanged.
- `StripNestedArticlesError::UnclosedRegion(UnclosedRegionError)` (new): the
  regions still open, outermost first. Its `Display` is Python's `str(exc)`, for
  example `<response> inside <sub-article> left open`.

The analyzer's WARNING now includes that text, as Python's does. The stored
`FullTextStatus::UnclosedRegion` does not change. The oracle corpus gains
`strip_nested_articles/unclosed-nested-regions`, so the order of the names is
checked against Python.

### Changed

- **The study-type exclusions are Python's again, and the contrastive veto is
  gone (#298).** The port vetoed a higher-priority study type whose mention sat
  in a contrastive clause, so an RCT comparing itself with quasi-experimental
  work classified as `rct`. Python measured the veto over the draw and refused
  it: it moved **55 study-type answers and none for the better**, and the shape
  it was written for occurs in **0 of 914** RCT abstracts. `rct`'s exclusion list
  holds `quasi-experimental` and `quasi experimental` again, as Python's does.
- **The sample-size dimension's evidence keeps the paper's capitalisation.**
  `extract_sample_size_dimension` no longer lower-cases its search text, because
  Python does not; `extract_study_type` still does. A power-calculation or CI
  excerpt in the audit trail moves for every abstract that reports one.
- **The CI bonus records its mention's excerpt**, where it carried none.

### Added

- **`fancy-regex`, for the extractor rule tables only.** They use lookbehind,
  lookahead, scoped case folding and possessive quantifiers, and Python runs the
  same patterns on the same bytes through `re` — also a backtracking engine. The
  port plan's §2 allows it for exactly these sites and refuses it for the ones a
  network reaches.
- **`PubMedFetcher`, and `builtin_registry(client)`.** `fetch_pubmed` was reachable
  only by calling it directly: nothing implemented `Fetcher` over it, and nothing wired
  the built-in sources into a registry, so `sync()` over `"pubmed"` recorded
  `No fetcher found for source: pubmed` and a caller had to register the two fetchers
  by hand. `PubMedFetcher::http(client)` / `PubMedFetcher::new(transport)` puts the
  day's records and part boundaries through a [`FetchSink`], and
  `builtin_registry(client)` registers all four built-in sources — `pubmed`,
  `biorxiv`, `medrxiv` and `openalex` — from [`builtin_descriptors`], so the
  described set and the fetchable set cannot drift apart without a test failing.
  `descriptors_only()` keeps its use: metadata without a network client.

### Fixed

- **The JATS reader follows Python's owner-test fixes, so a related work's
  parts are never read as this work's** (Python PR #381, issues #270, #267,
  #271, #258, #266 and the latent half of #249). Four predicates answer *who
  owns a value*, and each arm that used an ambient flag now asks one of them:
  - **`cited_reference`** replaces the `in_ref_citation` gate on every
    reference structured-field arm — `article-title`, `source`, `year`,
    `volume`, `issue`, `fpage`, `lpage`, `pub-id` and the byline arms. The old
    gate was true anywhere under the citation, so a `<related-object>`,
    `<related-article>` or `<product>` nested there wrote *its* title, journal,
    year, volume, pages and DOI onto the reference — an erratum's `99:7` in
    place of the cited work's `1:2`, last writer winning. The walk refuses a
    related work between the element and the nearest citation element.
  - **`inside_related_work`** joins the text-merge rule, so a related work's
    accumulating children merge back into the buffer it sits in. Unmerged,
    `<article-title>` was cut out of the sentence printing it: a retraction
    notice read `titled “,”`, and a reply typing the work it answers inside its
    own title stored `Reply to , a comment`.
  - **`contrib_owns_name`** gates all four contributor-name arms and the
    undivided-name merge refusal, so a `<name>`, `<string-name>` or `<collab>`
    in a contributor's `<bio>` or `<author-comment>` is prose about them, not
    their name (which the old code let replace it), and merges into the
    paragraph rather than being cut out.
  - **`is_articles_abstract`** and **`in_articles_contributor_list`** restrict
    the abstract and author arms to a direct child of `front > article-meta`.
    An object's `<abstract>` (a `<supplementary-material>`'s, a `<fig>`'s) no
    longer joins `abstract_sections` — which also ends a figure's abstract
    erasing the article's own — and a `<contrib>` with no declared role in
    `<journal-meta>`, a `<supplement>` or a `<sec-meta>` is no longer an author.
  **The oracle corpus gains 24 documents** (18 → 42) that reach each path — the
  22 shapes Python's own tests use, plus the archive's two real retraction and
  correction notices (`PMC12105076`, `PMC12180358`); without the port **18 of
  the 42 diverged**, so the corpus that already existed had been green and
  hollow for this change. The `jats_reader` suite gains four named tests pinning
  the same conclusions. **The blast radius is now measured**, which Python's PR
  could not do: over 8,118 served articles and the 3,028 / 27,515 / 97,909-article
  `PMC000` / `PMC001` / `PMC012` archives, **0 / 0 / 0 / 2** articles change,
  the two being #271's own retraction and correction notices — the population
  the issue had measured and the PR shipped without diffing.
- **The exclusion window ends *after* the keyword, which is Python's shape
  (#366).** `has_exclusion_pattern` scanned `text[start..keyword_pos]`, so it
  ended **before** the keyword, where Python scans `text[start_pos :
  keyword_pos + len(keyword)]` and includes it. That is the whole of the rule
  for `"non-randomised controlled trial"`: `randomized controlled trial` is
  found *inside* the negation (the hyphen is a word boundary), so the exclusion
  that has to fire is the one containing the keyword itself. Measured over a
  5,976-abstract draw, **27 `Controlled Clinical Trial` abstracts moved
  `unknown` → `rct`** — the design the paper explicitly says it is not.
- **The port's #294/#297/#298 corrections are retired, because Python decided
  all three.** #294 (a digit-grouped sample size) was adopted outright; #297
  (negation-blind power/CI bonuses) was replaced by the narrower `is_denied`,
  which the port now implements; #298 (priority over evidence) was **refused**
  on the same measurement that retired the veto. The quality corpus's thirteen
  `corrected` blocks are gone, three measured character-class divergences take
  their place, and the corpus's 575 cases diff against Python.
- **The PubMed transport names its failures, which is what Python stores.** Every
  PubMed handler writes `f"{type(exc).__name__}: {exc}"`, and the part-level one is
  explicit about why: without the type a day fails reporting `part edat:a:b: ` and no
  cause at all. `Eutils` returns a `String` where Python raises, so `HttpEutils` now
  puts the name back through the same table its three sibling modules keep: a 4xx/5xx
  as `HTTPStatusError: {url} returned HTTP {status}`, a request that never arrived as
  `RemoteProtocolError: …`, and an unreadable `<Count>` or EFetch document as
  `ValueError: …` (#354). This **moves the stored error string** for every failed
  PubMed day; `read_esearch` and `count_delivered` keep their bare messages, which the
  oracle compares directly.
- **A planning probe that fails is no longer reported as a refusal.** `plan_partitions`
  could not carry a `count_fn` error, so all **four** probe sites fabricated a
  structural refusal: a 500 or a dropped connection was stored as *"the Entrez-date
  range … holds 0 of this day's N records, so N of them lie outside the ladder and would
  be silently absent; refusing the day"* — a claim about PubMed's index that nothing
  measured, and one that sends the reader to look at Entrez dates rather than at NCBI
  (#359). `PlanError::CountFailed` carries the failure, and the two call sites report it
  under Python's two arms: the structural refusals verbatim, everything else as
  `planning the Entrez-date parts failed: {type}: {exc}` and `re-partitioning part {key}
  failed: {type}: {exc}`. As part of it, the corpus's `plan/unsplittable-measured` case
  — which keyed the wide range while asking for a narrow one, so it reached
  `RootNotCovering` ("holds 0") instead of the measured descent it is named for — has a
  fixture that matches, and four `probe-fails-*` cases cover the sites, one per probe.
- **A transport failure is named `TransportError`, which is true whatever happened.**
  Python's `httpx` raises `ConnectError` for a refused connection and for a DNS failure,
  `ReadTimeout` for a server that accepts and never answers, and `ReadError` for a
  connection reset — all subclasses of `httpx.TransportError` (measured 2026-09-27).
  `FetchError::Transport` is one variant for all of them, so the base name is the only
  one that is true whichever it was; `biorxiv.rs`, `openalex.rs`, `pubmed.rs` and
  `sync.rs` said `RemoteProtocolError` — the *narrowest* of the four, and a false claim
  about the peer for three of them — until #361, and `fulltext/service.rs` already said
  `TransportError`. **This moves the stored error string** for every failed day whose
  request never arrived; the residual divergence (Python names the subclass) is in the
  port plan's §9, and the bioRxiv and OpenAlex corpora now carry a `fetch/transport-error`
  case with a `corrected` block recording it — the channel those tables had no coverage
  for at all.
- **One home for Python's `repr()` and `type(value).__name__`.** `pyvalue` now holds
  `python_repr`, `repr_str` and `json_type_name`; the crate's three other `repr()` copies
  (`publications::models`, `publications::fetchers::biorxiv`, `publications::sync`) and its
  **five** `json_type_name`s are replaced by them, and the three public names
  (`publications::models::{python_repr, json_type_name}`, `agents::base::json_type_name`)
  keep their signatures and delegate (#365). **A container now renders as Python's repr** —
  `[1, 2]`, `{'a': 1}` — where `publications::models::python_repr` wrote JSON text
  (`[1,2]`, `{"a":1}`), which is the spelling Python's `%r`/`{value!r}` messages carry.
  No message the oracle compares moved: three of that function's call sites narrow to a
  string first, and the one site a container *can* reach — `biorxiv`'s non-numeric-`total`
  refusal — had no case. **Two were added with the change**
  (`fetch/non-numeric-total-object`, `fetch/non-numeric-total-list`), so the spelling is
  pinned by the oracle and not by a comment. An integer outside `i64`/`u64` is the one type
  name that still differs from Python; it is a §9 row, since `serde_json` cannot hold the
  literal without `arbitrary_precision`.
- **`execute` no longer reports the previous statement's row count.** It returned
  `sqlite3_changes()`, which is the most recent INSERT/UPDATE/DELETE's count and is
  **not reset** by a statement that changes nothing — so `CREATE TABLE b` after an
  `UPDATE` of two rows reported **two**. It now asks `total_changes()` whether the
  statement changed anything at all and reads `changes()` for the count, which keeps
  a trigger's rows out of it as Python's `cursor.rowcount` does. Found by the new
  `db/` corpus, the first place this was diffed against Python. One divergence
  remains and is §9's: Python's cursor answers `-1` where the port answers `0`.
- **`sync` stores a day one part at a time, and a finished part is checkpointed.** Python
  drains its buffer at every part boundary (`flush_part`); the port returned the day's
  records from `Fetcher::fetch` and stored them once at the end — and, worse, it dropped
  the checkpoint each finished part carried, so **no sync ever wrote a
  `download_day_parts` row** and an interrupted partitioned day could not resume at all.
  Both are one object now: the day's buffer drains *and* checkpoints a part in a single
  transaction, which is what makes a checkpoint unable to attest to records a rollback
  discarded. The buffer also stops being fed by a `Vec` of every `Progress` event the walk
  emitted, which was a second unbounded step in the same place. The day's own store and
  its status row are one transaction as well — which the storage helpers already
  documented ("the caller's per-day transaction") and nothing opened.
- **A failed day keeps the records it delivered, and counts them once.** A hard `Err` from
  a fetcher threw away everything delivered before it, where Python's closing store keeps
  it; and the day's row was written from the *failure's* count — the parts already flushed
  plus the records still buffered — which double-counts once the closing store has folded
  the buffer in. `resolve_day_status` now runs on every path, as Python's does, so a day
  whose records failed to store also carries its `record(s) failed to store` line.

## [0.2.0] - 2026-09-28

The first release after 0.1.0, published from `0efd488`. **0.1.1 was prepared and never
published** — it was to hold the quality-reader fixes on their own, and they are folded in
here rather than left under a version nobody could install.

**What this version carries is what `main` held when it was published**, which is the
round-43 quality-reader defects that are why 0.2.0 exists at all, the three changed
`fulltext::cache` signatures, the round-46 rendering hooks, and rounds 47-49's #349 (a
non-2xx is a status error) and #350 (`pyvalue`). **Everything after that is under
[Unreleased]**, below: the stack that builds the rest of rounds 49-55 merged into its own
base branches rather than into `main`, so the crate published here does not carry it. The
[crate's own copy of this file](https://crates.io/crates/bmlib/0.2.0) says `2026-09-27`
because the release was prepared that day and published the next morning.

### Changed — breaking

**The full-text cache.** Three public signatures, for one defect: `default_cache_dir`
read `HOME` on every platform and fell back to `PathBuf::from(".")`, so a process
with no home directory wrote its cache into whatever directory it happened to be
started in. Python reads `HOME` only on POSIX — on Windows `Path.home()` consults
`USERPROFILE`, then `HOMEDRIVE` + `HOMEPATH`, and **never `HOME`** — and where no
home can be determined it raises, which `FullTextService` catches and degrades to
no caching. `None` now travels the whole chain instead of a fabricated directory.

- **`default_cache_dir() -> Option<PathBuf>`,** where it returned `PathBuf`. The
  `Option` is what makes the relocation unrepresentable rather than merely fixed:
  there is no value left for the no-home case to take.
- **`FullTextCache::new(Option<PathBuf>) -> Option<Self>`,** where it returned
  `Self`. `None` returned is Python's `RuntimeError` from `FullTextCache()`; a
  `Some` argument still cannot fail, because this cache creates no directory on
  construction.
- **`sync_source` takes the source's `settle_days`,** where nothing carried it.
  Breaking for a caller who calls it directly; `sync` resolves the period from the
  registry for them.
- **`Registry::register` returns `Result<(), SettleDaysError>`,** where it returned
  `()`. It re-checks the descriptor's `settle_days` although the value was checked
  where it was set, because the field is public and mutable — day selection does
  date arithmetic with it, outside every per-day handler, so an unusable value
  costs the whole run its report rather than one day's. Python re-checks at the
  same point for the same reason.
- **`impl Default for FullTextCache` is removed.** Python's `FullTextCache()`
  raises where there is no home, and `Default` has no way to report that — an
  infallible default could only panic on such a machine or invent a directory,
  and inventing one is the defect. `FullTextCache::new(None)` is the
  replacement, and the `cache_dir` field is public, so a caller with a directory
  already had one.
- **`FetchError` gained `HttpStatus { url, status }`,** so a non-success status is
  no longer an `FetchError::Transport`. Python's `raise_for_status()` raises
  `httpx.HTTPStatusError` for a 4xx/5xx and a `httpx.TransportError` subclass when
  no request arrived, and the walkers store `f"{type(exc).__name__}: {exc}"`, so
  the two reach a caller under different names. Exhaustive matches on `FetchError`
  need the new arm.

### Added

- **`SourceDescriptor::settle_days`** — how many days after a day has ended a source
  may still add to it, with `MAX_SETTLE_DAYS`, `check_settle_days` and a validating
  `with_settle_days`. `BIORXIV_SETTLE_DAYS = 90` is declared on the bioRxiv and
  medRxiv descriptors: `/pubs` files a record under its *publication's* date and
  learns of the publication weeks later, so a day fetched as soon as it ends is
  nearly empty. Python refuses a boolean, a non-integer and a negative as well; a
  `u32` cannot hold them, and the port plan's §9 records that.
- **`extras["published_journal"]` and `["published_date"]`** on a bioRxiv record.

### Fixed

- **A bioRxiv record with no DOI fails the day**, naming the day, the source and
  both spellings. `/pubs` renamed `doi` to `preprint_doi`, so a reader that was only
  re-pointed finds every DOI absent — and a stored record then has no identity to
  deduplicate on.
- **A bioRxiv record's extras are Python's expressions, not readings of them.** Two
  divergences this exposed were pre-existing: a *present* `null` in `server` was
  replaced by the server name, which is a claim the source never made, and a truthy
  non-string in `category`/`published` was coerced to `""` where Python's `_field`
  passes it through.
- **A non-success status now reports itself as `HTTPStatusError`,** which is the name
  Python's handler writes. It was rendered `RemoteProtocolError` — a protocol
  violation, which is not what a 500 is — and **no test could see it**: both corpora's
  `fetch/http-error` case encoded its page as `[body, 500]`, and the Python dumper
  recognised that pair only as a *tuple*, which JSON cannot express, so on both sides
  the case was served a list body and duplicated `fetch/non-object-payload` (#349).
  The corpus now marks a response as `{"http_status": N, "body": B}`, two cases per
  source reach the status path (one with a page of records already delivered), and the
  message wording — the port's own, where Python's is httpx's — is a `corrected` block
  recorded in the port plan's §9.
- **The PubMed transport names its failures, which is what Python stores.** Every
  PubMed handler writes `f"{type(exc).__name__}: {exc}"`, and the part-level one is
  explicit about why: without the type a day fails reporting `part edat:a:b: ` and no
  cause at all. `Eutils` returns a `String` where Python raises, so `HttpEutils` now
  puts the name back through the same table its three sibling modules keep: a 4xx/5xx
  as `HTTPStatusError: {url} returned HTTP {status}`, a request that never arrived as
  `RemoteProtocolError: …`, and an unreadable `<Count>` or EFetch document as
  `ValueError: …` (#354). This **moves the stored error string** for every failed
  PubMed day; `read_esearch` and `count_delivered` keep their bare messages, which the
  oracle compares directly.
- **A planning probe that fails is no longer reported as a refusal.** `plan_partitions`
  could not carry a `count_fn` error, so all **four** probe sites fabricated a
  structural refusal: a 500 or a dropped connection was stored as *"the Entrez-date
  range … holds 0 of this day's N records, so N of them lie outside the ladder and would
  be silently absent; refusing the day"* — a claim about PubMed's index that nothing
  measured, and one that sends the reader to look at Entrez dates rather than at NCBI
  (#359). `PlanError::CountFailed` carries the failure, and the two call sites report it
  under Python's two arms: the structural refusals verbatim, everything else as
  `planning the Entrez-date parts failed: {type}: {exc}` and `re-partitioning part {key}
  failed: {type}: {exc}`. As part of it, the corpus's `plan/unsplittable-measured` case
  — which keyed the wide range while asking for a narrow one, so it reached
  `RootNotCovering` ("holds 0") instead of the measured descent it is named for — has a
  fixture that matches, and four `probe-fails-*` cases cover the sites, one per probe.
- **A transport failure is named `TransportError`, which is true whatever happened.**
  Python's `httpx` raises `ConnectError` for a refused connection and for a DNS failure,
  `ReadTimeout` for a server that accepts and never answers, and `ReadError` for a
  connection reset — all subclasses of `httpx.TransportError` (measured 2026-09-27).
  `FetchError::Transport` is one variant for all of them, so the base name is the only
  one that is true whichever it was; `biorxiv.rs`, `openalex.rs`, `pubmed.rs` and
  `sync.rs` said `RemoteProtocolError` — the *narrowest* of the four, and a false claim
  about the peer for three of them — until #361, and `fulltext/service.rs` already said
  `TransportError`. **This moves the stored error string** for every failed day whose
  request never arrived; the residual divergence (Python names the subclass) is in the
  port plan's §9, and the bioRxiv and OpenAlex corpora now carry a `fetch/transport-error`
  case with a `corrected` block recording it — the channel those tables had no coverage
  for at all.
- **One home for Python's `repr()` and `type(value).__name__`.** `pyvalue` now holds
  `python_repr`, `repr_str` and `json_type_name`; the crate's three other `repr()` copies
  (`publications::models`, `publications::fetchers::biorxiv`, `publications::sync`) and its
  **five** `json_type_name`s are replaced by them, and the three public names
  (`publications::models::{python_repr, json_type_name}`, `agents::base::json_type_name`)
  keep their signatures and delegate (#365). **A container now renders as Python's repr** —
  `[1, 2]`, `{'a': 1}` — where `publications::models::python_repr` wrote JSON text
  (`[1,2]`, `{"a":1}`), which is the spelling Python's `%r`/`{value!r}` messages carry.
  No message the oracle compares moved: three of that function's call sites narrow to a
  string first, and the one site a container *can* reach — `biorxiv`'s non-numeric-`total`
  refusal — had no case. **Two were added with the change**
  (`fetch/non-numeric-total-object`, `fetch/non-numeric-total-list`), so the spelling is
  pinned by the oracle and not by a comment. An integer outside `i64`/`u64` is the one type
  name that still differs from Python; it is a §9 row, since `serde_json` cannot hold the
  literal without `arbitrary_precision`.

**Day durability for a source that settles late.** A completed day is durable only
once it was fetched at least `settle_days` after the day ended, and every day of such
a source that is not yet final is re-offered on every run **whatever the caller's
window** — a *failed* row included, since a revisit that fails turns a completed row
`failed` and a rule offering only completed rows would drop the day after its first
transient error. Without this the port recorded nearly-empty bioRxiv days as complete
as soon as they ended (#325). The boundary comparison is a **difference**
(`fetched_at - day_over_everywhere >= settle_days`), never `boundary + settle_days`:
rule 5 reads rows of any date, and adding the period to a day near the end of the
calendar overflows outside every per-day handler, where it costs the whole run its
report.

**The full-text cache**, which is what the breaking change above is for:

- **A machine with no home directory caches nothing instead of writing into the
  current working directory.** `FullTextService::with_default_cache` degrades
  with a warning that names the cause — a caller who cannot determine a home is
  not helped by being told to choose a writable location — where the port used to
  report nothing and silently relocate.
- **A Windows home directory is found the way Windows defines one.**
  `USERPROFILE`, then `HOMEDRIVE` + `HOMEPATH` concatenated (so a rooted
  `HOMEPATH` keeps the drive), and `HOME` is never consulted. Reading `HOME`
  there found a different directory whenever a POSIX-flavoured shell had set it.
- The platform table — macOS `~/Library/Caches`, Windows `~/AppData/Local` with a
  `~/.cache` fallback when that directory does not exist, and `~/.cache`
  elsewhere — is now exercised for all three platforms from one machine, by
  taking the environment lookup and the home directory as arguments rather than
  reading process-global state.

**The quality readers**, and everything from here down: the rules that read a model's
JSON reply back into a Cochrane assessment or a Tier 2/3 answer. All of them move toward
Python's behaviour, and `src/quality/json_fields.rs` now states the numeric half of those
rules once rather than at each site.

- **An absent `risk_of_bias` no longer fabricates a risk-of-bias table.**
  `parse_cochrane_assessment` filled a missing section with nine `"Unclear risk"`
  domains — a judgement the model never made — and `COCHRANE_RESPONSE_FORMAT`
  explicitly sanctions `null` for a field the text does not report, so a
  *compliant* model reached it. The section is now refused, in Python's wording:
  `the response carries no risk_of_bias section`.
- **A boolean is not a number.** `bool` is an `int` in Python, and a `true` read
  as `1` / `1.0` is the most confident answer there is. Every numeric reader
  refuses it now.
- **A non-finite float is not a measurement.** `"nan"`, `"inf"`, `"-inf"`,
  `"Infinity"` and `"1e400"` were accepted by the Tier 2/3 float reader and by
  `clamped_confidence`; a confidence of `"nan"` was stored as `0.0`, which is a
  claim about the paper rather than a missing value. All are refused, and a
  refused `overall_confidence` is logged at WARNING as Python logs it — that line
  is the only trace the model answered one, an unstated confidence being kept
  under any `min_confidence` bar.
- **A count that is not an integer is no longer truncated into one.** `"45.5"`
  read as `45` and `"nan"` as `0`. `as_int` now follows `int()`: a numeric string
  is parsed (`"120"`, `"  +45  "`, `"1_000"`), a finite float truncates toward
  zero (`100.5` → `100`), and a malformed or non-finite one is unstated. A count
  beyond `i64` is refused rather than saturated at `i64::MAX`, which would record
  a number nobody reported.
- **`clamped_confidence` keeps Python's signed zero.** `(-0.0).clamp(0.0, 1.0)`
  is `-0.0` and a formatter renders it as `-0%`; Python's two-argument `max`
  returns `0.0`.
- **The risk-of-bias refusals use Python's wording**, so a caller matching on the
  message sees the same sentence: `the risk of bias has no '<domain>' domain` and
  `the risk of bias item has no '<key>'`. A domain that is not an object is
  refused rather than read.
- **A section is read leniently, a field is not.** `methods` and
  `support_for_judgement` are annotated as text, so a number or an object for one
  reads as unstated rather than being stringified; `group_sizes` goes through the
  same integer-map rule as its siblings.
- **The ID Converter's log lines use Python's wording** (#350), reaching a caller
  through `FullTextService::log_lines()` and `warnings()`. An unusable `pmcid` is
  printed as Python's `%r` prints it — `'garbage'` quoted, where the port wrote
  `garbage` — in the WARNING; an error record carrying no `errmsg` logs `None`
  rather than an empty string; and a list or object in either renders as its
  Python `repr` (`['x']`) rather than JSON text (`["x"]`). Wording only: which
  records are absences and which are faults is unchanged, and is now pinned for
  each typing of `live` and `pmcid`: dropping the flag's lowercasing, or reading a
  `pmcid` by presence rather than by Python's truth, each survived the whole suite
  before.

## [0.1.0] - 2026-09-27

The first release — the whole port, as [`rust/README.md`](../README.md) lays it
out: `db/`, `citations/`, `context_processor/`, `fulltext/`, `transparency/`,
`publications/`, `quality/`, `llm/`, `agents/` and `templates/`.
