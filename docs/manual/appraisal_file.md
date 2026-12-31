# bmlib.quality.appraisal_file — the appraisal file

One reviewer's RoB 2 appraisals and the machine runs they were paired with,
as a single JSON file: what a reviewer exports to share or to keep, and
what another app imports. The file holds identifiers, the SHA-256 of the
canonical text and spans into it, never the full text, a path or a URL.
Python (`bmlib.quality.appraisal_file`) and Rust
(`bmlib::quality::appraisal_file`) read and write it on par.
`tests/fixtures/appraisal_file.json`, built by
`scripts/make_appraisal_file.py`, holds the files both must read and the
refusals (with their exact messages) both must give.
Rust's contract suite runs with `cargo test --test appraisal_file_contract`
(a name filter such as `cargo test appraisal_file` skips it).

## The format (version 1)

Both readers follow it field by field. Types: *text* (a JSON string),
*text+* (non-empty text), *int* (a whole number, 0 to 2^53−1), *count* (an
int up to 2^32−1), *status* (an int from 100 to 599, an HTTP status), *num*
(a JSON number), *level* (a num above 0 and below 1: a confidence level as a
fraction, `0.95` for a 95% interval, never `95`), *bool*, *time*
(`YYYY-MM-DDTHH:MM:SSZ`, a real UTC calendar time), *uuid* (lower-case
`8-4-4-4-12` hex). `?` means `null` is allowed. Every object refuses unknown
fields.

The closed lists of values (export kind, expertise, version kind, run status,
run kind, step kind, step status, escalation state, answers, judgements,
domains, levels, scale) are the format's shape: a new value is a new
`format_version`. What the rules or the prompts name is data, carried as
text: a quote's `role`, `design`, `rct_layout`, a fact's `verdict`, so a
later prompt's new value never locks an older reader out.

### File

| field | type |
|---|---|
| `format` | `"bmlib.rob_appraisals"` |
| `format_version` | int, `1` |
| `export` | Export |
| `reviewer` | Reviewer |
| `appraisals` | list of Appraisal |
| `machine_runs` | list of MachineRun |

**Export**: `uuid` uuid; `kind` `incremental` \| `full`; `exported_at`
time; `producer` {`app` text+, `app_version` text+, `bmlib_version` text+}.

**Reviewer**: `uuid` uuid; `name` text+? of at most 80 characters (code
points; issue #984); `expertise` `student` \| `trainee` \| `specialist` \|
`methodologist`; `consent` {`version` int ≥ 1, `given_at` time,
`name_included` bool}. `name` is text exactly when `name_included` is true.

**Paper** (in Appraisal and MachineRun): `pmid` text? (`^[1-9][0-9]*$`),
`ppr` text? (`^PPR[0-9]+$`), `doi` text? (`10.` and 4–9 digits, `/`, a
suffix as *DOI suffix* below says, no A–Z), `pmc_id` text? (`^PMC[0-9]+$`), `title` text?, `text`
{`converter_version` text+, `sha256` (`^[0-9a-f]{64}$`, the SHA-256 of
`CanonicalText.text` as UTF-8)}. A paper may have no identifier (a pasted
text); `text.sha256` still lines it up.

**Appraisal**: `uuid` uuid; `paper` Paper; `blind` bool;
`expertise_at_start` expertise?; `started_at` time; `confirmed_at`,
`revealed_at`, `saved_at`, `set_aside_at` time?; `design` text+?;
`rct_layout` text+?; `outcomes` list of Outcome; `paired_runs` list of uuid
(oldest first, no repeats); `compared_run` uuid? (one of `paired_runs`);
`versions` list of Version (may be empty for a draft not yet answered).

**Outcome** (an appraisal's confirmed one): `name` text+; `timepoint`,
`measure` text?; `scale` `ratio` \| `difference`?; `estimate`, `ci_low`,
`ci_high` num?; `ci_level` level?; `n_analysed` count?; `from_proposed` int?
(the index in the first paired run's outcome proposals; no two outcomes of an
appraisal share one).

**An outcome's result** is `measure`, `scale`, `estimate`, `ci_low`,
`ci_high`, `ci_level` and `n_analysed`, for a confirmed outcome and a
proposed one alike, and the file holds it to what `ReportedResult.validate()`
accepts (#894), so a result read from a file always loads into the model. It
is wholly `null`, or it has its `measure`, `scale` and `estimate`. Then
`ci_low` and `ci_high` are given together or not at all; on the `ratio` scale
the estimate and both bounds are above 0; and `ci_low` ≤ `estimate` ≤
`ci_high`.

**Version**: `number` int (equal to its position); `kind` `first_record`
(number 0) \| `after_reveal` (the rest); `algorithm_version` text+;
`ladder_version` text+; `created_at` time; `frozen_at`, `closed_at` time?;
`domains` list of ReaderDomain; `overalls` list of ReaderOverall.

**ReaderDomain**: `domain` `D1`…`D5`; `outcome` int? (null for D1, an index
into `outcomes` for D2–D5; no two entries share `domain` and `outcome`);
`answers` list of ReaderAnswer (no two share `question`); `derived`,
`override` judgement?; `note` text?.

**ReaderAnswer**: `question` (`^[1-9]\.[1-9][0-9]*$`); `answer` `Y` \| `PY`
\| `PN` \| `N` \| `NI`?; `mark` {`start` int, `end` int (> `start`),
`text` text+ (the paper's text at the span: `end − start` code points)}?;
`used` {`protocol`, `registry`, `supplement` bool}.

**ReaderOverall**: `outcome` int (an index into `outcomes`, no repeats);
`escalate` bool?; `derived`, `override` judgement?; `ladder` Ladder?.

**Ladder**: `start`, `level` level?; `weight` num?; `error` text+?;
`steps` list of {`reason` text+, `judgement` judgement?, `n` int?,
`threshold` int?, `levels` int}. *judgement* is `low` \| `some_concerns` \|
`high`; *level* is `high` \| `moderate` \| `low` \| `very_low`.

**MachineRun**: `uuid` uuid; `paper` Paper; `model` text+; `created_at`
time; `status` `incomplete` \| `complete`; `kind` `not_covered` \|
`no_primary_outcome` \| `assessed`? (how far the run got, set as soon as it
is known whatever the `status`: a run with every step done stays
`incomplete` after a failed second look, and is `assessed`); `too_long`
bool; `versions` {`design_prompt`, `outcome_prompt`, `rob2_prompt` int;
`algorithm`, `ladder` text+; `ladder_settings` an object, carried as data,
its members unchecked}; `appraisal` uuid? (the appraisal it is paired
with); `steps` list of Step (no two share `kind`, `domain` and `outcome`).

**Step**: `kind` `design` \| `outcomes` \| `domain` \| `escalation`;
`domain` domain?; `outcome` int?; `status` `pending` \| `done` \|
`failed`; `condensed` bool?; `failure` {`message` text+, `retryable` bool,
`status` status?}?; `result` object?. Valid (kind, domain, outcome): design
and outcomes with neither; domain with `D1` and no outcome, or `D2`–`D5`
with one; escalation with an outcome and no domain. A step's `outcome` is
an index into the confirmed `outcomes` of the appraisal the run is paired
with (StudyAnalyzer's paired runs assess the confirmed outcomes, and a
re-paired run has no outcomes step), or, for an unpaired run (`appraisal`
null), into its own outcomes step's `outcomes`. The reader checks the first
when the appraisal is in the file, and the second once that step is done;
an unpaired run whose outcomes step is pending, failed or absent has no
outcomes to check against.
`failure` is present on every failed step (a pending one may keep it).
`result` is present exactly when `status` is `done`, and its shape follows
`kind`:

- design: `design` text+, `rct_layout` text+?, `reasoning` text, and Lost.
- outcomes: `outcomes` list of {`name` text+, `timepoint`, `measure`
  text?, `scale` scale?, `estimate`, `ci_low`, `ci_high` num?, `ci_level`
  level?, `n_analysed` count?, `result_error` text+?, and Lost} (the result
  as *An outcome's result* above says; `result_error` only where there is no
  result).
- domain: `judgement` judgement; `ignored` list of question ids;
  `facts_outcome` text+?; `answers` list of {`question`, `answer`
  answer (not null), `reasoning` text, and Lost} (no two share
  `question`); `d5` {`facts` list of
  {`fact` text+, `claimed` bool, `verdict` text+, and Lost},
  `measurements` list of {`label` text+, `second_look` {`asked`,
  `retryable` bool, `error` text+?, `status` status?} (`retryable` true
  or a `status` only with an `error`), and Lost}, `analysis`
  {`differs` bool, and Lost}?}? (only on D5).
- escalation: `escalation` `not_needed` \| `asked` \| `failed`;
  `escalate` bool?; `reasoning` text?; `overall` judgement?; `ladder`
  Ladder?.

**Lost** (fields merged into the object that has them): `quotes` list of
Quote; `quotes_not_found` list of text+; `quotes_contradicted` list of
{`quote` text+, `contradiction` text+}; `quotes_dropped` int.
**Quote**: `role` text+ (what the quote was for; StudyAnalyzer writes
`quote`, `named`, `result`, `second_look`, `planned` and `reported`); `text`
text+ (the paper's text at the span: `end − start` code points); `start`,
`end` int (`end` > `start`); `similarity` num in [0, 1];
`exact` bool.

**Across the file**: no two appraisals, and no two machine runs, share a
`uuid`. A run's `appraisal` and an appraisal's `paired_runs` may name a
record not in the file (an incremental export sends each once). Where both
records are in the file, the pairing holds both ways: the appraisal a run
names lists the run in `paired_runs`, an appraisal that lists a run is the
one the run names, and the two are on one text (`paper.text.sha256`; issue
#829). Where an appraisal's first paired run is in the file with its
outcomes step done, each outcome's `from_proposed` is below that step's
outcome count (issue #838). A later file's copy of a record (same uuid, later
`export.exported_at`) replaces an earlier one's.

**Rules** (only for a version or run whose algorithm version is
`ROB2_ALGORITHM_VERSION`): each answer's `question` is one of
`questions(domain)`, and a non-null `answer` is in
`allowed_answers(question)`.

## Reading JSON (as serde_json does)

- Numbers: a JSON integer in 0..=2^64−1 or −2^63..−1 is an integer; `-0`
  and every other integer is a float (so `is not a whole number` where a
  whole number is expected); a number that is not finite as a float
  (`1e999`, a 400-digit integer) makes the file `is not JSON`.
- Text: a lone surrogate escape (`"\ud800"`) makes the file `is not JSON`.
- Nesting: arrays and objects nested 128 deep or more (the top-level object
  counts as 1) make the file `is not JSON` (serde_json's recursion limit;
  both languages pin the boundary with a raw refusal at the limit).
- Repeated member names: an object that gives a member name twice is
  refused with `has a repeated field "<name>"` at the object's path, even
  when both copies hold the same value (issue #828; a reader that kept the
  first copy and one that kept the last would show two different files).
  This is the one rule here that serde_json does not apply by itself: its
  `Value` keeps the last copy, so the Rust reader walks the text a second
  time. Names are compared after their escapes are read, so `"a"` and
  `"\u0061"` are one name; nothing else is folded, so `"a"` and `"A"` are
  two. Every copy is still held to the rules above, so a file that is not
  JSON in any copy is `is not JSON`, and that is said first. Of several
  repeated names the one reported is the one whose second copy comes first
  in the text, in one object or across objects.
- DOI suffix: one or more characters, none of them whitespace or a control
  character (Python: `not c.isspace() and unicodedata.category(c) != "Cc"`;
  Rust: `!c.is_whitespace() && !c.is_control()`), after the prefix
  `^10\.[0-9]{4,9}/`. *Lower case* means no ASCII capital (A–Z) anywhere;
  a capital outside ASCII is not checked, since each runtime's case
  mapping follows its own Unicode version.
- Times: year 0001 or later; second 00–59 (no leap second).
- Precision: a number is held as serde_json holds it, and both languages
  lose the same digits (issue #830). An integer outside 0..=2^64−1 and
  −2^63..−1 becomes a float, so in `ladder_settings`, carried as data,
  `18446744073709551616123` becomes the float 1.8446744073709552 × 10²²;
  every `num` is a float, so one past 2^53 is rounded to the nearest float.
  A writer that needs such a number exactly should write it as text.

## Messages

`<path>: <reason>`. A path is the field's place from the top, members by name
and list items by index:
`appraisals[0].versions[1].domains[2].answers[0].answer`. Faults of the file
as a whole, and an unknown field or a repeated name at the top level, use the
path `file`. A refusal also carries an optional `detail`, never part of the
message, saying where in the bytes: `byte <n>` (counted from 0) for
`is not UTF-8`, the same in both languages, and `line <l>, column <c>` for
`is not JSON` where the parser gives a position. The JSON position is not
promised equal across languages (Python counts a column in code points,
serde_json in bytes, and the two parsers can stop at different points), and
Python gives none for NaN, a number too large, nesting too deep or a lone
surrogate (issue #830). A repeated name is looked for in every object, the
format's own or not, so its path can hold any member name; the dot before a
member is left out where the path so far is empty: `{"": {"a": 1, "a": 2}}` is
`file`, and a list at the top starts its path with `[0]`.

A member name the file made up, in a path or a reason, is shown as the inside
of its JSON string (`json.dumps(name, ensure_ascii=False)`,
`serde_json::to_string`), with the characters JSON leaves as they are but which
can break or garble a line escaped too: U+007F to U+009F, U+2028 and U+2029, as
`\u` and four lower-case hexadecimal digits. So no name can forge a line in a
log. Past 80 code points (counted before escaping) it is cut there and ends in
`…`; a name shown without a cut is never longer than 80, so the two cannot be
confused (issue #984).

Once the file is JSON and repeats no member
name, the reader checks `format`, then `format_version`, at the top level
before anything else (so a newer file that repeats no name always says to
update bmlib, even when it adds fields). Elsewhere the reader checks an
object's unknown fields first (reporting the one that sorts first by code
point), then its fields in the table's order, then its cross-field rules; list
items in order; the first fault ends the read. Reasons, exactly:

| fault | reason |
|---|---|
| bytes over the cap | `is larger than 134217728 bytes` (path `file`) |
| not UTF-8 / not JSON / NaN or Infinity | `is not UTF-8` / `is not JSON` (path `file`) |
| a member name given twice | `has a repeated field "<name>"` (path: the object; the name as shown above) |
| top level not an object | `is not an object` (path `file`) |
| field absent | `is missing` |
| unknown member | `has an unknown field "<name>"` (path: the object; the name as shown above) |
| wrong JSON type | `is not text` / `is not a whole number` / `is not a number` / `is not true or false` / `is not a list` / `is not an object` |
| empty text+ | `is empty` |
| `reviewer.name` of more than 80 code points | `is longer than 80 characters` |
| int below 0 / above 2^53−1 | `is negative` / `is out of range` |
| enum value | `is not one of <a>, <b>, …` (the table's values, in its order) |
| `format` | `is not bmlib.rob_appraisals` |
| `format_version` > 1 | `<n> is newer than this reader's 1; update bmlib` |
| `format_version` < 1 | `is not a known version` |
| uuid / time / sha256 | `is not a UUID` / `is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)` / `is not a lower-case SHA-256` |
| pmid / ppr / doi / pmc_id | `is not a PMID` / `is not a preprint accession` / `is not a lower-case DOI` / `is not a PMC ID` |
| question id | `is not a question id` |
| a repeat (uuid, paired run, domain+outcome, question, overall outcome, step, an outcome's `from_proposed`) | `repeats <path of the first>` |
| `name` vs `name_included` | `must be text exactly when consent.name_included is true` (path `reviewer.name`) |
| `compared_run` | `is not one of paired_runs` |
| version `number` / `kind` | `is not <i>` / `must be first_record` or `must be after_reveal` |
| ReaderDomain `outcome` | `must be null for D1` / `must be an outcome index` / `is not an index into outcomes` (a Step's outcome faults are the combination row's) |
| Step combination | `is not a valid step (kind, domain, outcome)` (path: the step) |
| Step `result` / `failure` | `must be present exactly when status is done` / `is missing on a failed step` |
| `d5` on a domain other than D5 | `is only for D5` |
| `failure` on a done step | `is only for a pending or failed step` |
| `consent.version` below 1 | `is not a known version` |
| ReaderOverall `outcome` past `outcomes`; an unpaired run's step `outcome` past its outcomes step's; a paired run's past its appraisal's in the file | `is not an index into outcomes` |
| mark / quote `end` | `is not after start` |
| mark / quote `text` not `end − start` code points | `is not end - start code points long` |
| a run's `appraisal` in the file, whose `paired_runs` leaves the run out | `names appraisals[<k>], whose paired_runs leaves this run out` (path: the run's `appraisal`) |
| an appraisal in the file lists a run that names another, or none | `is not appraisals[<k>].uuid, whose paired_runs names this run` (path: the run's `appraisal`) |
| a paired run's `paper.text.sha256` against its appraisal's | `differs from appraisals[<k>].paper.text.sha256` |
| an outcome's `from_proposed` past its first paired run's proposals | `is not an index into machine_runs[<i>].steps[<j>].result.outcomes` (path: the appraisal's `from_proposed`) |
| `similarity` | `is not between 0 and 1` |
| `ci_level` not above 0 and below 1 | `is not above 0 and below 1` |
| `n_analysed` above 2^32−1 | `is out of range` |
| a failure's or a second look's `status` outside 100 to 599 | `is not an HTTP status` |
| part of a result with `measure`, `scale` or `estimate` null | `has a result without its measure, scale or estimate` (path: the outcome) |
| one bound without the other | `is given without ci_high` (path: `ci_low`) / `is given without ci_low` (path: `ci_high`) |
| `estimate`, `ci_low` or `ci_high` not above 0 on the `ratio` scale | `is not above 0 on the ratio scale` (path: the field, the first of the three) |
| `ci_low` above, or `ci_high` below, `estimate` | `is above estimate` / `is below estimate` |
| `result_error` on a proposed outcome that has a result | `is given with a result` |
| a second look `retryable` or with a `status`, and no `error` | `is retryable or has a status without an error` (path: the `second_look`) |
| rules: question / answer | `is not a question of <D>` / `is not allowed for <question>` |

Path conventions: a repeat of a scalar (a uuid, a question, an overall's
`outcome`, an outcome's `from_proposed`) is reported at the repeating field's
path, a paired run at its list item, and a repeated domain and outcome, or a
repeated step, at the item (`...domains[4]: repeats ...domains[1]`,
`machine_runs[1].steps[3]: repeats machine_runs[1].steps[2]`); each names the
first's place the same way. A Step's faults on `outcome`, `domain` or `kind`
are the step's (the combination row), but for a run's outcome index (paired or
unpaired), which is at the field's path (`machine_runs[1].steps[3].outcome`);
a `failure` fault is at the field's path (`machine_runs[1].steps[2].failure`).

## Check order

Most of the fixture's refusals hold one fault, so these calls, which decide
which of two faults is reported, are fixed here for both readers (a few
refusals with two faults pin some of them):

1. File: size cap, UTF-8, JSON (with the rules above), a repeated member
   name anywhere in the file, object, `format`, `format_version`, unknown
   fields, then the members in table order.
2. Cross-field rules run after the object's own members, in this order:
   `reviewer.name` against `consent.name_included` (after `consent`);
   a version's `number`, then `kind` (after its `domains` and `overalls`);
   a ReaderDomain's `outcome` rules (after `answers`, `derived`, `override`
   and `note`); an overall's `outcome` range (after its other members);
   an appraisal's `compared_run` (after `versions`); a mark's or quote's
   `end` (after its other members), then its `text` length. `similarity`'s
   range is checked at the field itself, as are `ci_level`'s, `n_analysed`'s
   and a `status`'s. An outcome's result (after its other members, Lost
   included): its `measure`, `scale` and `estimate`, then the bounds
   together (`ci_low` first), the ratio scale (`estimate`, `ci_low`,
   `ci_high`), `ci_low` against `estimate`, `ci_high` against it, and last a
   proposed outcome's `result_error`. A second look's `error` rule comes
   after its members.
3. An answer's rules (question, then answer) come after its own members, and
   before its repeat check (a reader's answer and a machine's alike); a
   repeat is found once the later item has been read whole (so an outcome's
   repeated `from_proposed` before the appraisal's `paired_runs`).
4. A domain result's `d5` "is only for D5" is checked before `d5` is read.
5. A Step's (kind, domain, outcome) combination is checked right after those
   three members, then `status`, `condensed`, `failure`; then `failure` on
   a failed step, `failure` on a done step, `result` presence, and last the
   `result` itself, read by `kind`.
6. Consent `version` below 1 is checked as soon as it is read.
7. A run's steps: each step is read whole, then checked for a repeat of an
   earlier one; after the whole list (the run's last member), an unpaired
   run whose outcomes step is done has each step's `outcome` checked
   against that step's `outcomes`, steps in order.
8. A run against the appraisals in the file, after its `uuid`'s repeat
   check: the appraisal it names lists it (that appraisal's place is
   named); then the first appraisal, in file order, that lists it without
   being named; then the named appraisal's text; then each step's `outcome`
   against the named appraisal's `outcomes`, steps in order; then, if the run
   is that appraisal's first paired run and its outcomes step is done, each
   outcome's `from_proposed` against the step's `outcomes`, outcomes in
   order.

## The API (both languages, same names)

- `read_appraisal_file(data: bytes) -> AppraisalFileRead`; Python raises
  `AppraisalFileError` (attributes `path`, `reason`, `detail`; `str()` is
  the message), Rust returns `Result<AppraisalFileRead, AppraisalFileError>`
  (methods `path()`, `reason()`, `detail()`; `Display` is the message).
- `AppraisalFileRead`: `file: AppraisalFile`, `rules_not_checked: list of
  uuid` (appraisals with any version, and runs, under unknown rules; file
  order, appraisals first).
- `write_appraisal_file(file: AppraisalFile) -> bytes`: builds the wire form,
  runs the reader's checks on it (the same error on a fault; a `num` that is
  not finite is `<its path>: is not a number`), and returns UTF-8 JSON (Python
  `json.dumps(..., ensure_ascii=False, indent=2)`; Rust
  `serde_json::to_vec_pretty`). Byte equality between the languages is not
  promised; equality of the decoded value is.
- Types, one per table above, fields as named there, but for
  `AppraisalFile`, which has no `format` or `format_version`: the writer
  writes `FORMAT` and `FORMAT_VERSION`, the only ones the reader accepts.
  `AppraisalFile`, `ExportInfo`, `Producer`, `Reviewer`, `Consent`,
  `PaperRef`, `TextRef`, `Appraisal`, `AppraisalOutcome`, `AppraisalVersion`,
  `ReaderDomain`, `ReaderAnswer`, `Mark`, `SourcesUsed`, `ReaderOverall`,
  `LadderRecord`, `LadderStepRecord`, `MachineRun`, `RunVersions`, `RunStep`,
  `StepFailure`, `StepResult` (one of, chosen by the step's `kind`; the
  JSON carries no tag, and the writer refuses a result that does not match:
  `DesignResult`; `OutcomesResult` with `OutcomeRecord`; `DomainRecord`
  with `MachineAnswerRecord` and `D5Record`, which holds `FactRecord`,
  `MeasurementRecord` with `SecondLook`, and `AnalysisRecord`;
  `EscalationResult`), `Lost`, `QuoteRecord` (`role` text),
  `ContradictedRecord`; new enums `ExportKind`, `Expertise`,
  `VersionKind`, `RunStatus`, `RunKind`, `StepKind`, `StepStatus`,
  `EscalationState`. Reuse bmlib's `Answer`, `Judgement`, `Domain`
  (`rob2_algorithm`), `Level` and `EffectScale` (`evidence_ladder`).
  `ladder_settings` is a JSON object (`dict[str, Any]` /
  `serde_json::Map<String, Value>`); times, uuids and identifiers stay
  text, validated.
- Python: `from_dict` / `to_dict` on each type, as `evidence_weight.py`.
  `from_dict` expects JSON `read_appraisal_file` has already checked (it
  makes no JSON-level checks, and `ReaderAnswer.from_dict` on its own checks
  no RoB 2 rules): read a file with `read_appraisal_file`.
  `bmlib.quality` re-exports the types and functions; `FORMAT` and
  `FORMAT_VERSION`, names too bare for the package, come from
  `bmlib.quality.appraisal_file`.
  Rust: a private path-carrying reader reads the types and serde derives
  write them; the public API is `read_appraisal_file`,
  `write_appraisal_file`, the types and the constants (`FORMAT`,
  `FORMAT_VERSION`, `MAX_APPRAISAL_FILE_BYTES`, `MAX_WHOLE_NUMBER`,
  `MIN_SIMILARITY`, `MAX_SIMILARITY`, `MIN_CONSENT_VERSION`,
  `MAX_REVIEWER_NAME_CHARS`, `MAX_SHOWN_NAME_CHARS`).

## Example: the latest copy of each record in a folder

A folder of exports holds each record once per file: an incremental export
sends it once, a full export sends everything. A later file's copy of a
record (same uuid, later `export.exported_at`) replaces an earlier one's.
This keeps the latest copy of each record, with the reviewer of the file
it came from (a record does not name its reviewer), and looks at a file's
size before reading it:

```python
from pathlib import Path

from bmlib.quality.appraisal_file import (
    MAX_APPRAISAL_FILE_BYTES,
    AppraisalFileError,
    read_appraisal_file,
)

latest = {}  # (kind, uuid) -> (exported_at, reviewer, record)
for path in sorted(Path("exports").glob("*.json")):
    if path.stat().st_size > MAX_APPRAISAL_FILE_BYTES:
        print(f"{path.name}: is larger than {MAX_APPRAISAL_FILE_BYTES} bytes")
        continue
    try:
        file = read_appraisal_file(path.read_bytes()).file
    except AppraisalFileError as exc:
        print(f"{path.name}: {exc}")
        continue
    when = file.export.exported_at  # fixed-width UTC text, so it sorts as time
    for kind, records in (("appraisal", file.appraisals), ("run", file.machine_runs)):
        for r in records:
            key = (kind, r.uuid)
            if key not in latest or latest[key][0] <= when:
                latest[key] = (when, file.reviewer, r)
```

`exported_at` has one-second resolution, so two exports can tie. The
example then keeps the copy from the file it reads later (`sorted` file
names); that is the example's choice, not the format's, and a reader should
not rely on which copy a tie keeps.
