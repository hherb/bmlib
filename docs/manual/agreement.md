# bmlib.quality.agreement — how far raters agree

*(0.15.1; in Rust from the crate version after 0.6.0)* Several people and
models judge the same trials by RoB 2, and their judgements travel as
[appraisal files](appraisal_file.md). This module takes those files and counts,
for every two raters with a paper in common, how often they gave the same
signalling answers, domain verdicts and overall verdicts, and which of the two
saw more risk. It is for finding *systematic* differences: a model that reads
one domain more strictly than every human, a question two humans never agree
on.

No rater is held to be right. The report holds counts, not percentages or a
chance-corrected figure such as kappa, and lists everything it did not compare.
Python (`bmlib.quality.agreement`) and Rust (`bmlib::quality::agreement`) give
the same report. Both are pure functions, with no database, network or model.

```python
from pathlib import Path

from bmlib.quality import agreement_report, pool_tallies, read_appraisal_file, read_tally, record_set

files = [read_appraisal_file(p.read_bytes()).file for p in Path("exports").glob("*.json")]
report = agreement_report([record_set(f) for f in files])

# Every machine against every human, domain 2:
kind = [r.kind.value for r in report.raters]
mixed = [p for p in report.pairs if kind[p.a] != kind[p.b]]
tally = pool_tallies("D2", [p.items["D2"] for p in mixed if "D2" in p.items])
r = read_tally("D2", tally)
print(f"{len(tally.papers)} papers, {r.same} of {r.comparisons} the same")
print(f"machine stricter {r.a_higher_risk}, human stricter {r.b_higher_risk}")
```

## What is compared

**Raters.** A human is a reviewer, by the file's ID. The label is the name in
their latest file, or `Reviewer` and the first eight characters of the ID when
that file carries none. A machine is a model under one RoB 2 prompt version, so
a new prompt is a new rater.

**Records.** A record in several files is one record, and the copy of the latest
file (`exported_at`) counts; of two files as late, the one given later. A
`RecordSet` with `exported_at` `None` is later than any file: an app uses it for
its own records, which it never wrote to one.

- A human's record of a paper is the frozen first record of an appraisal that is
  blind and not set aside. Of two such appraisals the one frozen first counts.
  Later revisions are never read.
- A machine's record is a run. Its outcomes are those of its own outcomes step,
  or, for a run paired with an appraisal, the appraisal's.

**The same paper.** Records that share a PMID, DOI, PMC ID or preprint ID are one
paper, and so on along the chain. A record without any identifier is one paper
with every record of the same text (SHA-256). `same_paper(a, b)` is the rule for
two references.

**The same outcome.** Name and timepoint are compared by `outcome_key`: NFKC,
lower case, punctuation and spacing ignored, but `< > ≤ ≥ = + − ± %` kept, so
*HbA1c <7%* is not *HbA1c ≥7%*. A typed hyphen is punctuation, not a minus: *CD4-*
is *CD4*. A blank timepoint is the same as none.

**Which records meet.** For two different raters: the human's one record, and
the machine's newest run under the same rules, for an outcome the newest that
names it. What that run did not assess is a gap and is not filled from an older
one. A machine is also compared with itself, each two of its runs on a paper.
Records meet only under the same version of the RoB 2 algorithm; two machines
that both have runs under two versions meet once under each.

**Values.** A human's verdict is the override where there is one, otherwise the
derived verdict. An answer to a question that the rater's other answers make not
applicable is no value. Under rules this bmlib does not know, it cannot tell
which questions applied, so only verdicts are compared.

## The report

`agreement_report(sets)` gives an `AgreementReport`; `to_dict()` is its JSON
form, the same as Rust's `serde_json::to_value`. Raters and papers are named by
their index in these lists.

| field | what it holds |
|---|---|
| `raters` | `MachineRater(model, rob2_prompt)`, then `HumanRater(reviewer, label)`; in Rust the enum `Rater` |
| `papers` | `Paper`: the identifiers of its records (one of each kind, unless they disagree), a title and the texts |
| `pairs` | `PairTally(a, b, items)` for every two raters with records used of one paper; `items` maps an item to its `Tally` and leaves out an item neither gave a value for |
| `conformance` | per human, how many domain and overall verdicts had a derived verdict, and how many of those the override changed |
| `left_out` | `LeftOut(reason, paper, raters, records, outcome)`, below |

In a pair of a machine and a human, A is the machine. In a machine's pair with
itself (`a == b`), A is the older run.

An **item** is `overall`, a domain (`D1`) or a signalling question (`1.1`);
`agreement_items()` lists all 28 in the order to show them. A **`Tally`** holds:

- `counts[i][j]`: how often A gave value *i* and B value *j*, in the order of
  `item_values(item)` (`low`, `some_concerns`, `high`, or `Y`, `PY`, `PN`, `N`,
  `NI`);
- `papers`: which papers had a comparison;
- `only_a`, `only_b`: how often only one gave a value. For a question this
  counts only where both assessed the domain, so it means *not applicable to
  the other*, not *the other's step failed*;
- `text_differs`: how many comparisons rest on two texts of the paper, such as a
  PDF's and a JATS file's.

`pool_tallies(item, tallies)` adds tallies of one report up; a paper in several
counts once. `read_tally(item, tally)` gives a `TallyReading`: `comparisons`,
`same`, `a_higher_risk` and `b_higher_risk`, and for a question also
`same_collapsed` (`PY` read as `Y`, `PN` as `N`) and `ni_against_answer`. The
direction of a question comes from `risk_answer(question)`, which side of it
points to a risk of bias: the answers the RoB 2 guidance prints in red. Do not
read a direction off tallies pooled over two raters of one class: which of them
is A is arbitrary.

### What is left out

| `reason` | what it means |
|---|---|
| `not_blind`, `set_aside`, `no_first_record` | the appraisal does not count (the first that applies is given) |
| `second_appraisal` | the reviewer has an earlier blind appraisal of the paper |
| `appraisal_missing` | the run is paired with an appraisal in none of the sets, so its outcomes have no names |
| `outcomes_mismatch` | a paired run names an outcome its appraisal does not have, or rests on another text than it |
| `no_outcomes` | the run has no outcome to name: the paper was not covered, the run ended first, or it (or its appraisal) found none. Its D1 is not used either |
| `duplicate_outcome` | two outcomes of one record are the same outcome; the first is used |
| `conflicting_identifiers` | records share one identifier and disagree on another, so they may be two papers; none of the paper's records is used. `records` and `raters` name all of them, those left out for another reason included |
| `different_rules` | two raters have the paper only under different rules |
| `rules_not_known` | both answered questions of one domain, which were not compared; their verdicts were |
| `outcome_unmatched` | the outcome is none of the other rater's; `records` holds the record that names it, then the other's |

A run that is not a rater's newest is not listed: it is compared with the
rater's other runs.

## Rust

The names are the same, but for `RecordSet::from(file)` in place of `record_set`
and the enum `Rater`. Where Python raises `ValueError` (an unknown item, a tally
of another item's shape), Rust panics. The contract is
`tests/fixtures/agreement.json`, which `scripts/make_agreement.py` writes.
