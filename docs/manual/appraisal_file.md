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

## The format (version 1)

Both readers follow it field by field. Types: *text* (a JSON string),
*text+* (non-empty text), *int* (a whole number, 0 to 2^53−1), *num* (a
JSON number), *bool*, *time* (`YYYY-MM-DDTHH:MM:SSZ`, a real UTC calendar
time), *uuid* (lower-case `8-4-4-4-12` hex). `?` means `null` is allowed.
Every object refuses unknown fields.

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

**Reviewer**: `uuid` uuid; `name` text+?; `expertise` `student` \|
`trainee` \| `specialist` \| `methodologist`; `consent` {`version` int ≥ 1,
`given_at` time, `name_included` bool}. `name` is text exactly when
`name_included` is true.

**Paper** (in Appraisal and MachineRun): `pmid` text? (`^[1-9][0-9]*$`),
`ppr` text? (`^PPR[0-9]+$`), `doi` text? (`^10\.[0-9]{4,9}/\S+$` and equal
to its lower case), `pmc_id` text? (`^PMC[0-9]+$`), `title` text?, `text`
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
`ci_high`, `ci_level` num?; `n_analysed` int?; `from_proposed` int? (the
index in the first paired run's outcome proposals).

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
`text` text+}?; `used` {`protocol`, `registry`, `supplement` bool}.

**ReaderOverall**: `outcome` int (an index into `outcomes`, no repeats);
`escalate` bool?; `derived`, `override` judgement?; `ladder` Ladder?.

**Ladder**: `start`, `level` level?; `weight` num?; `error` text+?;
`steps` list of {`reason` text+, `judgement` judgement?, `n` int?,
`threshold` int?, `levels` int}. *judgement* is `low` \| `some_concerns` \|
`high`; *level* is `high` \| `moderate` \| `low` \| `very_low`.

**MachineRun**: `uuid` uuid; `paper` Paper; `model` text+; `created_at`
time; `status` `incomplete` \| `complete`; `kind` `not_covered` \|
`no_primary_outcome` \| `assessed`?; `too_long` bool; `versions`
{`design_prompt`, `outcome_prompt`, `rob2_prompt` int; `algorithm`,
`ladder` text+; `ladder_settings` an object, carried as data, its members
unchecked}; `appraisal` uuid? (the appraisal it is paired with); `steps`
list of Step.

**Step**: `kind` `design` \| `outcomes` \| `domain` \| `escalation`;
`domain` domain?; `outcome` int?; `status` `pending` \| `done` \|
`failed`; `condensed` bool?; `failure` {`message` text+, `retryable` bool,
`status` int?}?; `result` object?. Valid (kind, domain, outcome): design
and outcomes with neither; domain with `D1` and no outcome, or `D2`–`D5`
with one; escalation with an outcome and no domain. `failure` is present
on every failed step (a pending one may keep it). `result` is present
exactly when `status` is `done`, and its shape follows `kind`:

- design: `design` text+, `rct_layout` text+?, `reasoning` text, and Lost.
- outcomes: `outcomes` list of {`name` text+, `timepoint`, `measure`
  text?, `scale` scale?, `estimate`, `ci_low`, `ci_high`, `ci_level` num?,
  `n_analysed` int?, `result_error` text+?, and Lost}.
- domain: `judgement` judgement; `ignored` list of question ids;
  `facts_outcome` text+?; `answers` list of {`question`, `answer`
  answer (not null), `reasoning` text, and Lost}; `d5` {`facts` list of
  {`fact` text+, `claimed` bool, `verdict` text+, and Lost},
  `measurements` list of {`label` text+, `second_look` {`asked`,
  `retryable` bool, `error` text+?, `status` int?}, and Lost}, `analysis`
  {`differs` bool, and Lost}?}? (only on D5).
- escalation: `escalation` `not_needed` \| `asked` \| `failed`;
  `escalate` bool?; `reasoning` text?; `overall` judgement?; `ladder`
  Ladder?.

**Lost** (fields merged into the object that has them): `quotes` list of
Quote; `quotes_not_found` list of text+; `quotes_contradicted` list of
{`quote` text+, `contradiction` text+}; `quotes_dropped` int.
**Quote**: `role` `quote` \| `named` \| `result` \| `second_look` \|
`planned` \| `reported`; `text` text+; `start`, `end` int (`end` > `start`);
`similarity` num in [0, 1]; `exact` bool.

**Across the file**: no two appraisals, and no two machine runs, share a
`uuid`. A run's `appraisal` and an appraisal's `paired_runs` may name a
record not in the file (an incremental export sends each once). A later
file's copy of a record (same uuid, later `export.exported_at`) replaces
an earlier one's.

**Rules** (only for a version or run whose algorithm version is
`ROB2_ALGORITHM_VERSION`): each answer's `question` is one of
`questions(domain)`, and a non-null `answer` is in
`allowed_answers(question)`.

## Messages

`<path>: <reason>`. A path is the field's place from the top, members by
name and list items by index: `appraisals[0].versions[1].domains[2].answers[0].answer`.
Faults of the file as a whole, and an unknown field at the top level, use
the path `file`. At the top level the reader checks `format`, then
`format_version`, before anything else (so a newer file always says to
update bmlib, even when it adds fields). Elsewhere the reader checks an
object's unknown fields first (reporting the one that sorts first by code
point), then its fields in the table's order, then its cross-field rules;
list items in order; the first fault ends the read. Reasons, exactly:

| fault | reason |
|---|---|
| bytes over the cap | `is larger than 134217728 bytes` (path `file`) |
| not UTF-8 / not JSON / NaN or Infinity | `is not UTF-8` / `is not JSON` (path `file`) |
| top level not an object | `is not an object` (path `file`) |
| field absent | `is missing` |
| unknown member | `has an unknown field <name>` (path: the object) |
| wrong JSON type | `is not text` / `is not a whole number` / `is not a number` / `is not true or false` / `is not a list` / `is not an object` |
| empty text+ | `is empty` |
| int below 0 / above 2^53−1 | `is negative` / `is out of range` |
| enum value | `is not one of <a>, <b>, …` (the table's values, in its order) |
| `format` | `is not bmlib.rob_appraisals` |
| `format_version` > 1 | `<n> is newer than this reader's 1; update bmlib` |
| `format_version` < 1 | `is not a known version` |
| uuid / time / sha256 | `is not a UUID` / `is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)` / `is not a lower-case SHA-256` |
| pmid / ppr / doi / pmc_id | `is not a PMID` / `is not a preprint accession` / `is not a lower-case DOI` / `is not a PMC ID` |
| question id | `is not a question id` |
| a repeat (uuid, paired run, domain+outcome, question, overall outcome) | `repeats <path of the first>` |
| `name` vs `name_included` | `must be text exactly when consent.name_included is true` (path `reviewer.name`) |
| `compared_run` | `is not one of paired_runs` |
| version `number` / `kind` | `is not <i>` / `must be first_record` or `must be after_reveal` |
| ReaderDomain `outcome` | `must be null for D1` / `must be an outcome index` / `is not an index into outcomes` (a Step's outcome faults are the combination row's) |
| Step combination | `is not a valid step (kind, domain, outcome)` (path: the step) |
| Step `result` / `failure` | `must be present exactly when status is done` / `is missing on a failed step` |
| `d5` on a domain other than D5 | `is only for D5` |
| mark / quote `end` | `is not after start` |
| `similarity` | `is not between 0 and 1` |
| rules: question / answer | `is not a question of <D>` / `is not allowed for <question>` |

Path conventions: a repeat of a scalar (a uuid, a question, an overall's
`outcome`) is reported at the repeating field's path, a paired run at its
list item, and a repeated domain and outcome at the ReaderDomain item
(`...domains[4]: repeats ...domains[1]`); each names the first's place the
same way. A Step's faults on `outcome`, `domain` or `kind` are the step's
(the combination row); a `failure` fault is at the field's path
(`machine_runs[1].steps[2].failure`).

## The API (both languages, same names)

- `read_appraisal_file(data: bytes) -> AppraisalFileRead`; Python raises
  `AppraisalFileError(message)`, Rust returns `Result<AppraisalFileRead,
  AppraisalFileError>` (`Display` is the message).
- `AppraisalFileRead`: `file: AppraisalFile`, `rules_not_checked: list of
  uuid` (appraisals with any version, and runs, under unknown rules; file
  order, appraisals first).
- `write_appraisal_file(file: AppraisalFile) -> bytes`: builds the wire
  form, runs the reader's checks on it (the same error on a fault), and
  returns UTF-8 JSON (Python `json.dumps(..., ensure_ascii=False,
  indent=2)`; Rust `serde_json::to_vec_pretty`). Byte equality between the
  languages is not promised; equality of the decoded value is.
- Types, one per table above, fields as named there:
  `AppraisalFile`, `ExportInfo`, `Producer`, `Reviewer`, `Consent`,
  `PaperRef`, `TextRef`, `Appraisal`, `AppraisalOutcome`, `AppraisalVersion`,
  `ReaderDomain`, `ReaderAnswer`, `Mark`, `SourcesUsed`, `ReaderOverall`,
  `LadderRecord`, `LadderStepRecord`, `MachineRun`, `RunVersions`, `RunStep`,
  `StepFailure`, `StepResult` (a tagged union by step kind:
  `DesignResult`; `OutcomesResult` with `OutcomeRecord`; `DomainRecord`
  with `MachineAnswerRecord` and `D5Record`, which holds `FactRecord`,
  `MeasurementRecord` with `SecondLook`, and `AnalysisRecord`;
  `EscalationResult`), `Lost`, `QuoteRecord`, `ContradictedRecord`; new
  enums `ExportKind`, `Expertise`, `VersionKind`, `RunStatus`, `RunKind`,
  `StepKind`, `StepStatus`, `EscalationState`, `QuoteRole`. Reuse bmlib's
  `Answer`, `Judgement`, `Domain` (`rob2_algorithm`), `Level` and
  `EffectScale` (`evidence_ladder`). `ladder_settings` is a JSON object
  (`dict[str, Any]` / `serde_json::Map<String, Value>`); times, uuids and
  identifiers stay text, validated.
- Python: `from_dict` / `to_dict` on each type, as `evidence_weight.py`.
  Rust: `from_json(&Value, path)` / `to_json()` as `evidence_weight.rs`.

## Example: the latest copy of each record in a folder

A folder of exports holds each record once per file: an incremental export
sends it once, a full export sends everything. A later file's copy of a
record (same uuid, later `export.exported_at`) replaces an earlier one's.
This keeps the latest copy of each record:

```python
from pathlib import Path

from bmlib.quality.appraisal_file import AppraisalFileError, read_appraisal_file

latest = {}  # (kind, uuid) -> (exported_at, record)
for path in sorted(Path("exports").glob("*.json")):
    try:
        file = read_appraisal_file(path.read_bytes()).file
    except AppraisalFileError as exc:
        print(f"{path.name}: {exc}")
        continue
    for kind, records in (("appraisal", file.appraisals), ("run", file.machine_runs)):
        for r in records:  # exported_at is fixed-width UTC text, so it sorts as time
            if latest.get((kind, r.uuid), ("",))[0] <= file.export.exported_at:
                latest[(kind, r.uuid)] = (file.export.exported_at, r)
```
