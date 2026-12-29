// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

//! How far raters of the same trials agree, from their appraisal files.
//!
//! [`agreement_report`] takes the records of several reviewers (an appraisal
//! file's, or an app's own) and tallies, for every two raters with a paper in
//! common, how often they gave the same signalling answers, domain verdicts and
//! overall verdicts, and in which direction they differ. A rater is a reviewer
//! or a model under one RoB 2 prompt version; none is held to be right. What is
//! not compared is listed with its reason ([`LeftOut`]).
//!
//! Pure functions: no database, no network, no model. Python's
//! `bmlib.quality.agreement` is the same module, held to the same fixture
//! (`tests/fixtures/agreement.json`); `docs/manual/agreement.md` is the method.

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};

use serde::Serialize;
use unicode_normalization::UnicodeNormalization;

use super::appraisal_file::{
    wire_text, Appraisal, AppraisalFile, MachineRun, PaperRef, StepResult,
};
use super::rob2_algorithm::{
    applicable_questions, questions, risk_answer, Answer, Answers, Domain, Judgement, Scope,
    ROB2_ALGORITHM_VERSION,
};
use crate::citations::passage_match::is_word_char;

/// The item of the overall verdict.
pub const OVERALL: &str = "overall";

/// How much of a reviewer's ID stands in for a name the file does not carry.
pub const LABEL_ID_LENGTH: usize = 8;

/// The verdicts, in the order of a tally's rows and columns.
const VERDICTS: [&str; 3] = ["low", "some_concerns", "high"];
/// The answers, in the order of a tally's rows and columns.
const ANSWERS: [&str; 5] = ["Y", "PY", "PN", "N", "NI"];

// --- items and tallies -------------------------------------------------------

/// Every item compared, in the order to show them: the overall verdict, then
/// each domain (`D1`) followed by its signalling questions (`1.1`).
#[must_use]
pub fn agreement_items() -> Vec<&'static str> {
    let mut items = vec![OVERALL];
    for domain in Domain::ALL {
        items.push(wire_text(domain));
        items.extend(questions(domain));
    }
    items
}

/// Whether `item` is a signalling question, not a verdict.
///
/// # Panics
///
/// When it is neither.
fn is_question(item: &str) -> bool {
    assert!(
        agreement_items().contains(&item),
        "{item} is not an item of the agreement report"
    );
    item.contains('.')
}

/// The values `item` takes, in the order of a tally's rows and columns.
///
/// # Panics
///
/// When `item` is not one of [`agreement_items`] (Python raises `ValueError`).
#[must_use]
pub fn item_values(item: &str) -> &'static [&'static str] {
    if is_question(item) {
        &ANSWERS
    } else {
        &VERDICTS
    }
}

/// One item's values from two raters, counted against each other.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Tally {
    /// The papers with at least one comparison, as sorted indices into the
    /// report's `papers`.
    pub papers: Vec<usize>,
    /// `counts[i][j]` is how often A gave value *i* and B value *j* of
    /// [`item_values`].
    pub counts: Vec<Vec<u64>>,
    /// How often only A gave a value.
    pub only_a: u64,
    /// How often only B did.
    pub only_b: u64,
    /// How many of the comparisons rest on two different canonical texts of the
    /// paper (a PDF's and a JATS file's).
    pub text_differs: u64,
}

/// The figures read off a tally; the caller divides by `comparisons`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct TallyReading {
    /// How often both gave a value.
    pub comparisons: u64,
    /// How often it was the same value.
    pub same: u64,
    /// For a question, how often the same with `PY` read as `Y` and `PN` as `N`;
    /// `None` for a verdict.
    pub same_collapsed: Option<u64>,
    /// How often A's value points to more risk than B's. For a question: A
    /// answered towards risk and B away from it.
    pub a_higher_risk: u64,
    /// The same with B above A.
    pub b_higher_risk: u64,
    /// For a question, how often exactly one said `NI`; `None` for a verdict.
    pub ni_against_answer: Option<u64>,
}

/// The sum of `item`'s `tallies`, all from one report; empty when there are none.
///
/// A paper that several of them hold is counted once. A and B keep their sides,
/// so a direction read off a pool means something only where every A is of one
/// class of rater and every B of the other.
///
/// # Panics
///
/// When a tally is not of `item`'s shape (Python raises `ValueError`).
#[must_use]
pub fn pool_tallies<'t>(item: &str, tallies: impl IntoIterator<Item = &'t Tally>) -> Tally {
    let size = item_values(item).len();
    let mut out = Tally {
        papers: Vec::new(),
        counts: vec![vec![0; size]; size],
        only_a: 0,
        only_b: 0,
        text_differs: 0,
    };
    let mut papers = BTreeSet::new();
    for t in tallies {
        assert!(
            t.counts.len() == size && t.counts.iter().all(|row| row.len() == size),
            "a tally is not of the shape of {item}"
        );
        for (sum, row) in out.counts.iter_mut().zip(&t.counts) {
            for (total, n) in sum.iter_mut().zip(row) {
                *total += n;
            }
        }
        papers.extend(&t.papers);
        out.only_a += t.only_a;
        out.only_b += t.only_b;
        out.text_differs += t.text_differs;
    }
    out.papers = papers.into_iter().copied().collect();
    out
}

/// How much risk each value of `item` points to, by its place in
/// [`item_values`]; `None` for `NI`.
fn risk_levels(item: &str) -> Vec<Option<usize>> {
    if is_question(item) {
        let yes = usize::from(risk_answer(item) == Answer::Y);
        vec![Some(yes), Some(yes), Some(1 - yes), Some(1 - yes), None]
    } else {
        (0..VERDICTS.len()).map(Some).collect()
    }
}

/// Agreement and direction, read off `item`'s `tally`.
///
/// # Panics
///
/// When `tally` is not of `item`'s shape (Python raises `ValueError`).
#[must_use]
pub fn read_tally(item: &str, tally: &Tally) -> TallyReading {
    let counts = pool_tallies(item, [tally]).counts; // holds the tally to the item's shape
    let level = risk_levels(item);
    let (mut same, mut near, mut a_higher, mut b_higher, mut ni) = (0, 0, 0, 0, 0);
    for (i, row) in counts.iter().enumerate() {
        for (j, n) in row.iter().enumerate() {
            if i == j {
                same += n;
            }
            match (level[i], level[j]) {
                (a, b) if a == b => near += n,
                (Some(a), Some(b)) if a > b => a_higher += n,
                (Some(_), Some(_)) => b_higher += n,
                _ => ni += n,
            }
        }
    }
    let question = is_question(item);
    TallyReading {
        comparisons: near + ni + a_higher + b_higher,
        same,
        same_collapsed: question.then_some(near),
        a_higher_risk: a_higher,
        b_higher_risk: b_higher,
        ni_against_answer: question.then_some(ni),
    }
}

// --- the same outcome, the same paper ----------------------------------------

/// The symbols an outcome's name keeps, each as a word of its own: they tell
/// apart *HbA1c <7%* and *HbA1c ≥7%*, or *CD4+* and *CD4−*.
const OUTCOME_SYMBOLS: [char; 9] = ['<', '>', '≤', '≥', '=', '+', '−', '±', '%'];

/// An outcome's name and timepoint, normalised; equal keys are the same
/// outcome. Fields are private, so a key only comes from [`outcome_key`].
#[derive(Debug, Clone, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct OutcomeKey {
    name: String,
    /// Empty when there is none.
    timepoint: String,
}

/// NFKC, lower case, each of [`OUTCOME_SYMBOLS`] a word of its own, every other
/// character that is no letter, digit or combining mark a space, spaces
/// collapsed.
fn normalise(text: &str) -> String {
    let mut spaced = String::new();
    for c in text.nfkc().flat_map(char::to_lowercase) {
        if is_word_char(c) {
            spaced.push(c);
        } else if OUTCOME_SYMBOLS.contains(&c) {
            spaced.extend([' ', c, ' ']);
        } else {
            spaced.push(' ');
        }
    }
    spaced.split_whitespace().collect::<Vec<_>>().join(" ")
}

/// The matching key of an outcome; a blank timepoint is the same as none.
///
/// A name with nothing to normalise (`???`) is its own key, as written.
#[must_use]
pub fn outcome_key(name: &str, timepoint: Option<&str>) -> OutcomeKey {
    let normalised = normalise(name);
    OutcomeKey {
        name: if normalised.is_empty() {
            name.to_string()
        } else {
            normalised
        },
        timepoint: normalise(timepoint.unwrap_or_default()),
    }
}

/// The identifiers `paper` has, each with its kind.
fn identifiers(paper: &PaperRef) -> Vec<(&'static str, &str)> {
    [
        ("pmid", &paper.pmid),
        ("ppr", &paper.ppr),
        ("doi", &paper.doi),
        ("pmc_id", &paper.pmc_id),
    ]
    .into_iter()
    .filter_map(|(kind, id)| id.as_deref().map(|id| (kind, id)))
    .collect()
}

/// Whether `a` and `b` share an identifier or, where one has none, their text.
#[must_use]
pub fn same_paper(a: &PaperRef, b: &PaperRef) -> bool {
    let (ids_a, ids_b) = (identifiers(a), identifiers(b));
    if ids_a.is_empty() || ids_b.is_empty() {
        return a.text.sha256 == b.text.sha256;
    }
    ids_a.iter().any(|id| ids_b.contains(id))
}

// --- the report --------------------------------------------------------------

/// One reviewer's records: what an appraisal file holds, or an app's own.
///
/// The records are as
/// [`read_appraisal_file`](super::appraisal_file::read_appraisal_file) accepts
/// them.
#[derive(Debug, Clone, PartialEq)]
pub struct RecordSet {
    /// The reviewer's ID.
    pub reviewer: String,
    /// Their name, or `None` when the file does not carry it.
    pub label: Option<String>,
    /// When the set was written (UTC time text); `None` means now, for an app's
    /// own records, which count as the latest.
    pub exported_at: Option<String>,
    /// Their appraisals.
    pub appraisals: Vec<Appraisal>,
    /// The machine runs that came with them.
    pub machine_runs: Vec<MachineRun>,
}

/// The record set an appraisal file holds (Python's `record_set`).
impl From<AppraisalFile> for RecordSet {
    fn from(file: AppraisalFile) -> Self {
        RecordSet {
            reviewer: file.reviewer.uuid,
            label: file.reviewer.name,
            exported_at: Some(file.export.exported_at),
            appraisals: file.appraisals,
            machine_runs: file.machine_runs,
        }
    }
}

/// Someone or something whose answers are compared.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub enum Rater {
    /// A model under one version of the RoB 2 prompt.
    Machine {
        /// The model.
        model: String,
        /// The prompt version.
        rob2_prompt: u64,
    },
    /// A reviewer.
    Human {
        /// Their ID.
        reviewer: String,
        /// Their name, or what stands in for it.
        label: String,
    },
}

/// A paper the records are about.
///
/// Each list of identifiers is sorted and holds one value at most, unless the
/// records disagree ([`LeftOutReason::ConflictingIdentifiers`]).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct Paper {
    /// The PubMed ID.
    pub pmids: Vec<String>,
    /// The preprint accession.
    pub pprs: Vec<String>,
    /// The DOI.
    pub dois: Vec<String>,
    /// The PMC ID.
    pub pmc_ids: Vec<String>,
    /// The first title its records carry.
    pub title: Option<String>,
    /// The SHA-256 of each canonical text its records rest on, sorted.
    pub texts: Vec<String>,
}

/// What two raters gave on the papers both rated.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct PairTally {
    /// Rater A, an index into the report's `raters`. In a mixed pair A is the
    /// machine.
    pub a: usize,
    /// Rater B, not before A. Equal to `a` for a machine against itself, where A
    /// is the older run of each two.
    pub b: usize,
    /// A tally for each item of [`agreement_items`] that either gave a value for.
    pub items: BTreeMap<&'static str, Tally>,
}

/// How often a reviewer departed from the verdict RoB 2's rules derived.
///
/// `*_verdicts` counts the verdicts with a derived one, `*_departures` those of
/// them whose override differs from it.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
pub struct Conformance {
    /// The reviewer, an index into the report's `raters`.
    pub rater: usize,
    /// Domain verdicts with a derived one.
    pub domain_verdicts: u64,
    /// Those that depart from it.
    pub domain_departures: u64,
    /// Overall verdicts with a derived one.
    pub overall_verdicts: u64,
    /// Those that depart from it.
    pub overall_departures: u64,
}

/// Why something was not compared.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum LeftOutReason {
    /// The appraisal is not blind.
    NotBlind,
    /// The appraisal was set aside.
    SetAside,
    /// The appraisal has no frozen first record.
    NoFirstRecord,
    /// The reviewer has an earlier blind appraisal of the paper.
    SecondAppraisal,
    /// The run is paired with an appraisal no set holds, so its outcomes have no
    /// names.
    AppraisalMissing,
    /// A paired run names an outcome its appraisal does not have, or rests on
    /// another text than it. (An appraisal that names an outcome it does not have
    /// is listed so too; no file the reader accepts holds one.)
    OutcomesMismatch,
    /// The run has no outcome to name: the paper was not covered, the run ended
    /// before that step, or it (or its appraisal) found none. Its D1 is not used.
    NoOutcomes,
    /// The outcome has the key of an earlier one of its record, which is used.
    DuplicateOutcome,
    /// The paper's records share an identifier and disagree on another.
    ConflictingIdentifiers,
    /// The two raters have the paper only under different rules.
    DifferentRules,
    /// The questions were not compared: this bmlib does not know the rules.
    RulesNotKnown,
    /// The outcome is none of the other rater's.
    OutcomeUnmatched,
}

/// An outcome as its record names it.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct OutcomeName {
    /// Its name.
    pub name: String,
    /// When it was measured.
    pub timepoint: Option<String>,
}

/// Something that was not compared.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct LeftOut {
    /// Why.
    pub reason: LeftOutReason,
    /// The paper, an index into the report's `papers`.
    pub paper: usize,
    /// Whose it is, as indices into `raters`: one rater for a record, the two of
    /// a pair (twice the same for a machine with itself), all the paper's for
    /// conflicting identifiers, those of records that would not have been compared
    /// included.
    pub raters: Vec<usize>,
    /// The UUIDs of the appraisals and runs concerned. For an unmatched outcome,
    /// the record that names it, then the other's; the raters stand in the same
    /// order.
    pub records: Vec<String>,
    /// The outcome, where the reason is about one.
    pub outcome: Option<OutcomeName>,
}

/// What [`agreement_report`] gives.
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct AgreementReport {
    /// The machines (by model and prompt), then the humans (by ID).
    pub raters: Vec<Rater>,
    /// Every paper a record is about.
    pub papers: Vec<Paper>,
    /// Every two raters with records used of one paper, in rater order.
    pub pairs: Vec<PairTally>,
    /// For each reviewer with a record used.
    pub conformance: Vec<Conformance>,
    /// What was not compared, records first, then paper by paper.
    pub left_out: Vec<LeftOut>,
}

// --- merging the sets --------------------------------------------------------

/// One copy of each record, by UUID, and each reviewer's label.
#[derive(Default)]
struct Merged<'s> {
    labels: BTreeMap<&'s str, String>,
    /// With the reviewer's ID.
    appraisals: BTreeMap<&'s str, (&'s str, &'s Appraisal)>,
    runs: BTreeMap<&'s str, &'s MachineRun>,
}

/// Keep the latest set's copy of each record; of two as late, the one given later.
fn merge(sets: &[RecordSet]) -> Merged<'_> {
    let mut merged = Merged::default();
    let mut ordered: Vec<&RecordSet> = sets.iter().collect();
    // A stable sort, so a later copy simply overwrites an earlier one.
    ordered.sort_by_key(|s| (s.exported_at.is_none(), s.exported_at.as_deref()));
    for s in ordered {
        let label = match s.label.as_deref() {
            Some(name) if !name.is_empty() => name.to_string(),
            _ => {
                let id: String = s.reviewer.chars().take(LABEL_ID_LENGTH).collect();
                format!("Reviewer {id}")
            }
        };
        merged.labels.insert(&s.reviewer, label);
        for a in &s.appraisals {
            merged.appraisals.insert(&a.uuid, (&s.reviewer, a));
        }
        for r in &s.machine_runs {
            merged.runs.insert(&r.uuid, r);
        }
    }
    merged
}

/// The first reference of `i`'s group, in [`group_papers`]' parent links.
fn root(parent: &mut [usize], mut i: usize) -> usize {
    while parent[i] != i {
        parent[i] = parent[parent[i]];
        i = parent[i];
    }
    i
}

/// The paper each of `refs` is about, and the papers in order of first mention.
///
/// References that share an identifier are one paper, and so on along the chain;
/// one without any identifier is one paper with every reference of its text.
fn group_papers(refs: &[&PaperRef]) -> (Vec<usize>, Vec<Paper>) {
    let mut parent: Vec<usize> = (0..refs.len()).collect();
    let bare: HashSet<&str> = refs
        .iter()
        .filter(|r| identifiers(r).is_empty())
        .map(|r| r.text.sha256.as_str())
        .collect();
    let mut first: HashMap<(&str, &str), usize> = HashMap::new();
    for (i, r) in refs.iter().enumerate() {
        let mut keys = identifiers(r);
        if bare.contains(r.text.sha256.as_str()) {
            keys.push(("text", &r.text.sha256));
        }
        for key in keys {
            let earlier = *first.entry(key).or_insert(i);
            let (x, y) = (root(&mut parent, i), root(&mut parent, earlier));
            parent[x.max(y)] = x.min(y);
        }
    }
    let mut members: BTreeMap<usize, Vec<&PaperRef>> = BTreeMap::new();
    let mut roots = Vec::with_capacity(refs.len());
    for (i, r) in refs.iter().enumerate() {
        let at = root(&mut parent, i);
        roots.push(at);
        members.entry(at).or_default().push(r);
    }
    let number: HashMap<usize, usize> = members.keys().zip(0..).map(|(r, n)| (*r, n)).collect();
    // The distinct identifiers of one kind in a group, sorted.
    let values = |group: &[&PaperRef], kind: fn(&PaperRef) -> &Option<String>| -> Vec<String> {
        let distinct: BTreeSet<&String> = group.iter().filter_map(|r| kind(r).as_ref()).collect();
        distinct.into_iter().cloned().collect()
    };
    let papers = members
        .values()
        .map(|group| Paper {
            pmids: values(group, |r| &r.pmid),
            pprs: values(group, |r| &r.ppr),
            dois: values(group, |r| &r.doi),
            pmc_ids: values(group, |r| &r.pmc_id),
            title: group
                .iter()
                .find_map(|r| r.title.clone().filter(|t| !t.is_empty())),
            texts: group
                .iter()
                .map(|r| r.text.sha256.clone())
                .collect::<BTreeSet<_>>()
                .into_iter()
                .collect(),
        })
        .collect();
    (roots.iter().map(|r| number[r]).collect(), papers)
}

// --- one record's values -----------------------------------------------------

/// A record that is compared, as plain values by item and outcome key.
///
/// The key is `None` for D1, which is judged per paper. A value is its place in
/// [`item_values`]. `answers` holds the applicable answers of each domain
/// assessed, none of them under rules this bmlib does not know. `made` orders a machine's runs (empty
/// for an appraisal, a rater's only one), and `conformance` holds a reviewer's
/// four counts of [`Conformance`].
#[derive(Default)]
struct Record<'s> {
    uuid: &'s str,
    rater: usize,
    paper: usize,
    rules: &'s str,
    text: &'s str,
    made: &'s str,
    conformance: [u64; 4],
    outcomes: BTreeMap<OutcomeKey, OutcomeName>,
    verdicts: HashMap<(&'static str, Option<OutcomeKey>), usize>,
    answers: BTreeMap<(Domain, Option<OutcomeKey>), HashMap<&'static str, usize>>,
}

impl Record<'_> {
    /// Take in one domain's verdict and answers; an answer to a question that the
    /// others make not applicable is no value.
    fn give(
        &mut self,
        domain: Domain,
        key: Option<&OutcomeKey>,
        verdict: Option<Judgement>,
        given: &Answers,
    ) {
        if let Some(verdict) = verdict {
            self.verdicts
                .insert((wire_text(domain), key.cloned()), verdict as usize);
        }
        let at = (domain, key.cloned());
        if self.rules != ROB2_ALGORITHM_VERSION {
            if !given.is_empty() {
                self.answers.insert(at, HashMap::new());
            }
            return;
        }
        let values: HashMap<_, _> = applicable_questions(domain, given)
            .into_iter()
            .filter_map(|q| given.get(q).map(|a| (q, *a as usize)))
            .collect();
        if !values.is_empty() {
            self.answers.insert(at, values);
        }
    }

    /// Enter the outcomes. Returns the key of each by index (`None` for a repeat,
    /// which is not used), and the repeats.
    fn name_outcomes(
        &mut self,
        outcomes: &[OutcomeName],
    ) -> (Vec<Option<OutcomeKey>>, Vec<OutcomeName>) {
        let mut keys = Vec::with_capacity(outcomes.len());
        let mut repeats = Vec::new();
        for o in outcomes {
            let key = outcome_key(&o.name, o.timepoint.as_deref());
            if self.outcomes.contains_key(&key) {
                keys.push(None);
                repeats.push(o.clone());
            } else {
                self.outcomes.insert(key.clone(), o.clone());
                keys.push(Some(key));
            }
        }
        (keys, repeats)
    }
}

/// Whether `override_` departs from what the rules derived; from nothing,
/// nothing departs.
fn departs(derived: Option<Judgement>, override_: Option<Judgement>) -> bool {
    matches!((derived, override_), (Some(d), Some(o)) if d != o)
}

/// Whether every outcome index is below `count`.
///
/// The reader checks this only within one file: a run's appraisal may come from
/// another, and an app's own records never went through it.
fn fits(mut indexes: impl Iterator<Item = Option<u64>>, count: usize) -> bool {
    indexes.all(|i| i.is_none_or(|i| i < count as u64))
}

/// The key of the outcome at `index` (`None` for D1), or nothing at all when that
/// outcome is a repeat. The index is one [`fits`] has passed.
fn key_at(keys: &[Option<OutcomeKey>], index: Option<u64>) -> Option<Option<&OutcomeKey>> {
    match index {
        None => Some(None),
        Some(i) => keys[usize::try_from(i).ok()?].as_ref().map(Some),
    }
}

/// The names of an appraisal's confirmed outcomes.
fn appraisal_outcomes(a: &Appraisal) -> Vec<OutcomeName> {
    a.outcomes
        .iter()
        .map(|o| OutcomeName {
            name: o.name.clone(),
            timepoint: o.timepoint.clone(),
        })
        .collect()
}

/// The outcomes `run`'s steps index: its appraisal's, or its own outcomes step's.
fn run_outcomes(run: &MachineRun, appraisal: Option<&Appraisal>) -> Vec<OutcomeName> {
    if let Some(a) = appraisal {
        return appraisal_outcomes(a);
    }
    run.steps
        .iter()
        .find_map(|s| match &s.result {
            Some(StepResult::Outcomes(r)) => Some(&r.outcomes),
            _ => None,
        })
        .into_iter()
        .flatten()
        .map(|o| OutcomeName {
            name: o.name.clone(),
            timepoint: o.timepoint.clone(),
        })
        .collect()
}

// --- counting ----------------------------------------------------------------

/// The tallies of one pair of raters, being counted; `papers` may repeat until
/// [`finish`](Tallies::finish).
#[derive(Default)]
struct Tallies(BTreeMap<&'static str, Tally>);

impl Tallies {
    /// Count one item's two values.
    fn add(
        &mut self,
        item: &'static str,
        (a, b): (&Record, &Record),
        (va, vb): (Option<&usize>, Option<&usize>),
    ) {
        if va.is_none() && vb.is_none() {
            return;
        }
        let t = self.0.entry(item).or_insert_with(|| pool_tallies(item, []));
        match (va, vb) {
            (Some(i), Some(j)) => {
                t.counts[*i][*j] += 1;
                t.papers.push(a.paper);
                t.text_differs += u64::from(a.text != b.text);
            }
            (Some(_), None) => t.only_a += 1,
            _ => t.only_b += 1,
        }
    }

    /// Count every item of one outcome, or of the paper when `key` is `None`.
    /// Returns whether both answered questions of one domain.
    fn compare(&mut self, a: &Record, b: &Record, key: Option<&OutcomeKey>) -> bool {
        let mut both_answered = false;
        let both = (a, b);
        let verdict = |tallies: &mut Self, item: &'static str| {
            let at = (item, key.cloned());
            tallies.add(item, both, (a.verdicts.get(&at), b.verdicts.get(&at)));
        };
        if key.is_some() {
            verdict(self, OVERALL);
        }
        for domain in Domain::ALL {
            if (domain.scope() == Scope::Study) != key.is_none() {
                continue;
            }
            verdict(self, wire_text(domain));
            let at = (domain, key.cloned());
            // When one did not assess the domain, that is a gap, not 'not applicable'.
            if let (Some(qa), Some(qb)) = (a.answers.get(&at), b.answers.get(&at)) {
                both_answered = true;
                for q in questions(domain) {
                    self.add(q, both, (qa.get(q), qb.get(q)));
                }
            }
        }
        both_answered
    }

    /// The tallies counted, each paper once.
    fn finish(mut self) -> BTreeMap<&'static str, Tally> {
        for t in self.0.values_mut() {
            t.papers.sort_unstable();
            t.papers.dedup();
        }
        self.0
    }
}

/// Builds one report; the steps are in the order [`agreement_report`] calls them.
struct Builder<'s> {
    merged: Merged<'s>,
    raters: Vec<Rater>,
    machine: HashMap<(&'s str, u64), usize>,
    human: HashMap<&'s str, usize>,
    papers: Vec<Paper>,
    /// Apart from `run_paper`, since nothing stops an appraisal and a run from
    /// having one UUID.
    appraisal_paper: HashMap<&'s str, usize>,
    run_paper: HashMap<&'s str, usize>,
    /// By paper, whose each of its records is, used or not.
    owners: HashMap<usize, Vec<(usize, &'s str)>>,
    left: Vec<LeftOut>,
    /// By paper and rater, newest first; a human has one.
    used: BTreeMap<usize, BTreeMap<usize, Vec<Record<'s>>>>,
    pairs: BTreeMap<(usize, usize), Tallies>,
}

/// One record, or one outcome of it, as left out.
fn leave(reason: LeftOutReason, record: &Record, outcome: Option<OutcomeName>) -> LeftOut {
    LeftOut {
        reason,
        paper: record.paper,
        raters: vec![record.rater],
        records: vec![record.uuid.to_string()],
        outcome,
    }
}

/// `uuids` sorted, each once.
fn distinct<'r>(uuids: impl IntoIterator<Item = &'r str>) -> Vec<String> {
    let distinct: BTreeSet<&str> = uuids.into_iter().collect();
    distinct.into_iter().map(str::to_string).collect()
}

impl<'s> Builder<'s> {
    /// Number the raters and the papers.
    fn new(merged: Merged<'s>) -> Self {
        let machines: BTreeSet<(&str, u64)> = merged
            .runs
            .values()
            .map(|r| (r.model.as_str(), r.versions.rob2_prompt))
            .collect();
        let mut raters = Vec::new();
        let mut machine = HashMap::new();
        for (model, rob2_prompt) in machines {
            machine.insert((model, rob2_prompt), raters.len());
            raters.push(Rater::Machine {
                model: model.to_string(),
                rob2_prompt,
            });
        }
        let mut human = HashMap::new();
        for (reviewer, label) in &merged.labels {
            human.insert(*reviewer, raters.len());
            raters.push(Rater::Human {
                reviewer: (*reviewer).to_string(),
                label: label.clone(),
            });
        }
        let refs: Vec<&PaperRef> = merged
            .appraisals
            .values()
            .map(|(_, a)| &a.paper)
            .chain(merged.runs.values().map(|r| &r.paper))
            .collect();
        let (places, papers) = group_papers(&refs);
        let (of_appraisals, of_runs) = places.split_at(merged.appraisals.len());
        let mut owners: HashMap<usize, Vec<(usize, &str)>> = HashMap::new();
        let mut appraisal_paper = HashMap::new();
        for ((uuid, (reviewer, _)), &p) in merged.appraisals.iter().zip(of_appraisals) {
            appraisal_paper.insert(*uuid, p);
            owners.entry(p).or_default().push((human[reviewer], uuid));
        }
        let mut run_paper = HashMap::new();
        for ((uuid, r), &p) in merged.runs.iter().zip(of_runs) {
            run_paper.insert(*uuid, p);
            let rater = machine[&(r.model.as_str(), r.versions.rob2_prompt)];
            owners.entry(p).or_default().push((rater, uuid));
        }
        Builder {
            merged,
            raters,
            machine,
            human,
            papers,
            appraisal_paper,
            run_paper,
            owners,
            left: Vec::new(),
            used: BTreeMap::new(),
            pairs: BTreeMap::new(),
        }
    }

    /// Take `record` into the comparisons.
    fn take(&mut self, record: Record<'s>) {
        let raters = self.used.entry(record.paper).or_default();
        raters.entry(record.rater).or_default().push(record);
    }

    /// Turn each reviewer's one record of a paper into values; list the others.
    fn add_appraisals(&mut self) {
        let mut out: HashMap<&str, LeftOutReason> = HashMap::new();
        let mut first: HashMap<(&str, usize), (&str, &str, &str)> = HashMap::new();
        for (uuid, (reviewer, a)) in &self.merged.appraisals {
            let frozen = a.versions.first().and_then(|v| v.frozen_at.as_deref());
            if !a.blind {
                out.insert(uuid, LeftOutReason::NotBlind);
            } else if a.set_aside_at.is_some() {
                out.insert(uuid, LeftOutReason::SetAside);
            } else if let Some(frozen) = frozen {
                let rank = (frozen, a.started_at.as_str(), *uuid);
                let place = first
                    .entry((reviewer, self.appraisal_paper[uuid]))
                    .or_insert(rank);
                *place = rank.min(*place);
            } else {
                out.insert(uuid, LeftOutReason::NoFirstRecord);
            }
        }
        let chosen: HashSet<&str> = first.values().map(|(_, _, uuid)| *uuid).collect();
        let appraisals: Vec<_> = self.merged.appraisals.values().copied().collect();
        for (reviewer, a) in appraisals {
            let uuid = a.uuid.as_str();
            let mut record = Record {
                uuid,
                rater: self.human[reviewer],
                paper: self.appraisal_paper[uuid],
                rules: a.versions.first().map_or("", |v| &v.algorithm_version),
                text: &a.paper.text.sha256,
                ..Record::default()
            };
            let reason = out.get(uuid).copied().or_else(|| {
                if !chosen.contains(uuid) {
                    return Some(LeftOutReason::SecondAppraisal);
                }
                let v = a.versions.first()?;
                let domains = v.domains.iter().map(|d| d.outcome);
                let overalls = v.overalls.iter().map(|o| Some(o.outcome));
                (!fits(domains.chain(overalls), a.outcomes.len()))
                    .then_some(LeftOutReason::OutcomesMismatch)
            });
            if let Some(reason) = reason {
                self.left.push(leave(reason, &record, None));
                continue;
            }
            let repeats = read_appraisal(&mut record, a);
            self.leave_repeats(&record, repeats);
            self.take(record);
        }
    }

    /// List the outcomes of `record` that repeat an earlier one's key.
    fn leave_repeats(&mut self, record: &Record, repeats: Vec<OutcomeName>) {
        let reason = LeftOutReason::DuplicateOutcome;
        self.left
            .extend(repeats.into_iter().map(|o| leave(reason, record, Some(o))));
    }

    /// Turn each machine run into values, newest first; list those not used.
    fn add_runs(&mut self) {
        let runs: Vec<&MachineRun> = self.merged.runs.values().copied().collect();
        for run in runs {
            let mut record = Record {
                uuid: &run.uuid,
                rater: self.machine[&(run.model.as_str(), run.versions.rob2_prompt)],
                paper: self.run_paper[run.uuid.as_str()],
                rules: &run.versions.algorithm,
                text: &run.paper.text.sha256,
                made: &run.created_at,
                ..Record::default()
            };
            let mut appraisal = None;
            if let Some(uuid) = &run.appraisal {
                appraisal = self.merged.appraisals.get(uuid.as_str()).map(|(_, a)| *a);
                if appraisal.is_none() {
                    let missing = LeftOutReason::AppraisalMissing;
                    self.left.push(leave(missing, &record, None));
                    continue;
                }
            }
            let outcomes = run_outcomes(run, appraisal);
            if outcomes.is_empty() {
                let none = LeftOutReason::NoOutcomes;
                self.left.push(leave(none, &record, None));
                continue;
            }
            if appraisal.is_some_and(|a| a.paper.text.sha256 != record.text)
                || !fits(run.steps.iter().map(|s| s.outcome), outcomes.len())
            {
                let mismatch = LeftOutReason::OutcomesMismatch;
                self.left.push(leave(mismatch, &record, None));
                continue;
            }
            let (keys, repeats) = record.name_outcomes(&outcomes);
            self.leave_repeats(&record, repeats);
            for s in &run.steps {
                let Some(key) = key_at(&keys, s.outcome) else {
                    continue;
                };
                match (&s.result, s.domain) {
                    (Some(StepResult::Domain(d)), Some(domain)) => {
                        let given = d.answers.iter().map(|x| (x.question.clone(), x.answer));
                        record.give(domain, key, Some(d.judgement), &given.collect());
                    }
                    (Some(StepResult::Escalation(e)), _) => {
                        if let Some(overall) = e.overall {
                            let at = (OVERALL, key.cloned());
                            record.verdicts.insert(at, overall as usize);
                        }
                    }
                    _ => {}
                }
            }
            self.take(record);
        }
        for raters in self.used.values_mut() {
            for records in raters.values_mut() {
                records.sort_by(|x, y| (y.made, y.uuid).cmp(&(x.made, x.uuid)));
            }
        }
    }

    /// Tally every pair of raters on every paper.
    fn compare(&mut self) {
        let papers = &self.papers;
        let owners = &self.owners;
        let left = &mut self.left;
        let pairs = &mut self.pairs;
        self.used.retain(|&p, raters| {
            let paper = &papers[p];
            let ids = [&paper.pmids, &paper.pprs, &paper.dois, &paper.pmc_ids];
            if ids.iter().any(|values| values.len() > 1) {
                let whose: BTreeSet<usize> = owners[&p].iter().map(|(rater, _)| *rater).collect();
                left.push(LeftOut {
                    reason: LeftOutReason::ConflictingIdentifiers,
                    paper: p,
                    raters: whose.into_iter().collect(),
                    records: distinct(owners[&p].iter().map(|(_, uuid)| *uuid)),
                    outcome: None,
                });
                return false;
            }
            for (&a, of_a) in &*raters {
                if of_a.len() > 1 {
                    let tallies = pairs.entry((a, a)).or_default();
                    repeat(tallies, left, of_a);
                }
                for (&b, of_b) in raters.range(a + 1..) {
                    let tallies = pairs.entry((a, b)).or_default();
                    meet(tallies, left, of_a, of_b);
                }
            }
            true
        });
    }

    /// Each reviewer's departures from the derived verdicts, over their records
    /// used.
    fn conformance(&self) -> Vec<Conformance> {
        let mut totals: BTreeMap<usize, [u64; 4]> = BTreeMap::new();
        for (&rater, records) in self.used.values().flatten() {
            if matches!(self.raters[rater], Rater::Human { .. }) {
                let total = totals.entry(rater).or_default();
                for (sum, n) in total.iter_mut().zip(records[0].conformance) {
                    *sum += n;
                }
            }
        }
        totals
            .into_iter()
            .map(|(rater, [dv, dd, ov, od])| Conformance {
                rater,
                domain_verdicts: dv,
                domain_departures: dd,
                overall_verdicts: ov,
                overall_departures: od,
            })
            .collect()
    }
}

/// Enter the values of `a`'s first record; returns the outcomes not used, which
/// repeat an earlier one's key.
fn read_appraisal(record: &mut Record, a: &Appraisal) -> Vec<OutcomeName> {
    let (keys, repeats) = record.name_outcomes(&appraisal_outcomes(a));
    let Some(v) = a.versions.first() else {
        return repeats;
    };
    for d in &v.domains {
        let Some(key) = key_at(&keys, d.outcome) else {
            continue;
        };
        let given = d
            .answers
            .iter()
            .filter_map(|x| x.answer.map(|answer| (x.question.clone(), answer)));
        record.give(d.domain, key, d.r#override.or(d.derived), &given.collect());
        record.conformance[0] += u64::from(d.derived.is_some());
        record.conformance[1] += u64::from(departs(d.derived, d.r#override));
    }
    for o in &v.overalls {
        let Some(key) = key_at(&keys, Some(o.outcome)) else {
            continue;
        };
        if let Some(verdict) = o.r#override.or(o.derived) {
            record
                .verdicts
                .insert((OVERALL, key.cloned()), verdict as usize);
        }
        record.conformance[2] += u64::from(o.derived.is_some());
        record.conformance[3] += u64::from(departs(o.derived, o.r#override));
    }
    repeats
}

/// The entry for two raters' records that meet only under different rules.
fn different_rules(all_a: &[Record], all_b: &[Record]) -> LeftOut {
    LeftOut {
        reason: LeftOutReason::DifferentRules,
        paper: all_a[0].paper,
        raters: vec![all_a[0].rater, all_b[0].rater],
        records: distinct(all_a.iter().chain(all_b).map(|r| r.uuid)),
        outcome: None,
    }
}

/// Two different raters on one paper, under each version of the rules both have.
fn meet(tallies: &mut Tallies, left: &mut Vec<LeftOut>, all_a: &[Record], all_b: &[Record]) {
    let rules_b: BTreeSet<&str> = all_b.iter().map(|r| r.rules).collect();
    let mut shared: BTreeSet<&str> = all_a.iter().map(|r| r.rules).collect();
    shared.retain(|rules| rules_b.contains(rules));
    if shared.is_empty() {
        left.push(different_rules(all_a, all_b));
    }
    for rules in shared {
        let of_a: Vec<&Record> = all_a.iter().filter(|r| r.rules == rules).collect();
        let of_b: Vec<&Record> = all_b.iter().filter(|r| r.rules == rules).collect();
        tally(tallies, left, &of_a, &of_b);
    }
}

/// One machine's runs on one paper (newest first), each two of them under the
/// same rules.
fn repeat(tallies: &mut Tallies, left: &mut Vec<LeftOut>, runs: &[Record]) {
    let mut met = false;
    for (i, older) in runs.iter().enumerate().rev() {
        for newer in runs[..i].iter().rev() {
            if older.rules == newer.rules {
                met = true;
                tally(tallies, left, &[older], &[newer]);
            }
        }
    }
    if !met {
        left.push(different_rules(runs, runs));
    }
}

/// Compare two raters' records under one version of the rules, newest first: D1
/// from the newest of each, an outcome from the newest that names it.
fn tally(tallies: &mut Tallies, left: &mut Vec<LeftOut>, of_a: &[&Record], of_b: &[&Record]) {
    let (a, b) = (of_a[0], of_b[0]);
    let mut answered = Vec::new();
    if tallies.compare(a, b, None) {
        answered.extend([a.uuid, b.uuid]);
    }
    let (named_a, named_b) = (newest_naming(of_a), newest_naming(of_b));
    for (key, ra) in &named_a {
        if let Some(rb) = named_b.get(key) {
            if tallies.compare(ra, rb, Some(key)) {
                answered.extend([ra.uuid, rb.uuid]);
            }
        }
    }
    for (named, others, other) in [(&named_a, &named_b, b), (&named_b, &named_a, a)] {
        for (key, r) in named {
            if !others.contains_key(key) {
                left.push(LeftOut {
                    reason: LeftOutReason::OutcomeUnmatched,
                    paper: r.paper,
                    raters: vec![r.rater, other.rater],
                    records: vec![r.uuid.to_string(), other.uuid.to_string()],
                    outcome: Some(r.outcomes[*key].clone()),
                });
            }
        }
    }
    if !answered.is_empty() && a.rules != ROB2_ALGORITHM_VERSION {
        left.push(LeftOut {
            reason: LeftOutReason::RulesNotKnown,
            paper: a.paper,
            raters: vec![a.rater, b.rater],
            records: distinct(answered),
            outcome: None,
        });
    }
}

/// For each outcome, the newest of `records` (newest first) that names it.
fn newest_naming<'r, 's>(records: &[&'r Record<'s>]) -> BTreeMap<&'r OutcomeKey, &'r Record<'s>> {
    let mut out = BTreeMap::new();
    for r in records {
        for key in r.outcomes.keys() {
            out.entry(key).or_insert(*r);
        }
    }
    out
}

/// How far the raters of `sets` agree.
///
/// A record is one record in every set that holds its UUID, and the latest set's
/// copy is used. `docs/manual/agreement.md` says which records are compared and
/// how.
#[must_use]
pub fn agreement_report(sets: &[RecordSet]) -> AgreementReport {
    let mut b = Builder::new(merge(sets));
    b.add_appraisals();
    b.add_runs();
    b.compare();
    AgreementReport {
        conformance: b.conformance(),
        raters: b.raters,
        papers: b.papers,
        pairs: b
            .pairs
            .into_iter()
            .map(|((a, c), tallies)| PairTally {
                a,
                b: c,
                items: tallies.finish(),
            })
            .collect(),
        left_out: b.left,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The rows and columns of a tally are the enums' own order and words.
    #[test]
    fn a_value_is_its_place_in_the_enum() {
        for (i, text) in VERDICTS.iter().enumerate() {
            let all = [Judgement::Low, Judgement::SomeConcerns, Judgement::High];
            assert_eq!((all[i] as usize, wire_text(all[i])), (i, *text));
        }
        for (i, text) in ANSWERS.iter().enumerate() {
            let all = [Answer::Y, Answer::Py, Answer::Pn, Answer::N, Answer::Ni];
            assert_eq!((all[i] as usize, wire_text(all[i])), (i, *text));
        }
    }

    /// Case, NFKC, punctuation and spacing do not matter; symbols that change
    /// the meaning, vowel signs, and the timepoint, do.
    #[test]
    fn outcome_keys() {
        let key = |name| outcome_key(name, None);
        assert_eq!(
            outcome_key("HbA1c, change", Some("12 Weeks")),
            outcome_key("hba1c change", Some("12 weeks"))
        );
        assert_eq!(key("ﬁbrosis"), key("fibrosis"));
        assert_eq!(key("HbA₁c"), key("HbA1c"));
        assert_ne!(key("IL-6"), key("IL-β"));
        assert_eq!(key("x"), outcome_key("x", Some("  ")));
        assert_ne!(key("x"), outcome_key("x", Some("6 months")));
        assert_ne!(key("HbA1c <7%"), key("HbA1c ≥7%"));
        assert_ne!(key("CD4+ count"), key("CD4− count"));
        assert_ne!(key("???"), key("---"));
        assert_eq!(key("HbA1c<7 %"), key("hba1c < 7%"));
        assert_ne!(key("कि"), key("की"));
        assert_eq!(key("ΝΟΣΟΣ"), key("νοσοσ"));
    }

    /// Two references are one paper by an identifier, or by text where one has none.
    #[test]
    fn same_paper_is_the_rule_for_two() {
        let paper = |pmid: Option<&str>, doi: Option<&str>, sha: &str| PaperRef {
            pmid: pmid.map(str::to_string),
            ppr: None,
            doi: doi.map(str::to_string),
            pmc_id: None,
            title: None,
            text: super::super::appraisal_file::TextRef {
                converter_version: "1".to_string(),
                sha256: sha.to_string(),
            },
        };
        let (doi, pmid) = (Some("10.1000/x"), Some("1"));
        assert!(same_paper(&paper(pmid, doi, "a"), &paper(None, doi, "b")));
        assert!(!same_paper(&paper(pmid, None, "a"), &paper(None, doi, "a")));
        assert!(same_paper(&paper(pmid, None, "a"), &paper(None, None, "a")));
        assert!(!same_paper(
            &paper(pmid, None, "a"),
            &paper(None, None, "b")
        ));
    }

    #[test]
    #[should_panic(expected = "a tally is not of the shape of 1.1")]
    fn a_tally_of_another_item_is_refused() {
        let _ = read_tally("1.1", &pool_tallies("D1", []));
    }

    #[test]
    #[should_panic(expected = "9.9 is not an item of the agreement report")]
    fn an_unknown_item_is_refused() {
        let _ = item_values("9.9");
    }
}
