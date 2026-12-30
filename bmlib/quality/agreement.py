# bmlib — shared library for biomedical literature tools
# Copyright (C) 2024-2026 Dr Horst Herb
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""How far raters of the same trials agree, from their appraisal files.

:func:`agreement_report` takes the records of several reviewers (an appraisal
file's, or an app's own) and tallies, for every two raters with a paper in
common, how often they gave the same signalling answers, domain verdicts and
overall verdicts, and in which direction they differ.  A rater is a reviewer or
a model under one RoB 2 prompt version; none is held to be right.  What is not
compared is listed with its reason (:class:`LeftOut`).

Pure functions: no database, no network, no model.  Rust's
``quality::agreement`` is the same module, held to the same fixture
(``tests/fixtures/agreement.json``); ``docs/manual/agreement.md`` is the method.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, is_dataclass
from enum import Enum
from functools import cache
from typing import Any

from bmlib.quality.appraisal_file import (
    Appraisal,
    AppraisalFile,
    AppraisalOutcome,
    DomainRecord,
    EscalationResult,
    MachineRun,
    OutcomeRecord,
    OutcomesResult,
    PaperRef,
)
from bmlib.quality.rob2_algorithm import (
    ROB2_ALGORITHM_VERSION,
    Answer,
    Domain,
    Judgement,
    Scope,
    applicable_questions,
    questions,
    risk_answer,
)

OVERALL = "overall"
"""The item of the overall verdict."""

LABEL_ID_LENGTH = 8
"""How much of a reviewer's ID stands in for a name the file does not carry."""

_VERDICTS = tuple(j.value for j in Judgement)
_ANSWERS = tuple(a.value for a in Answer)
_YES = (Answer.Y.value, Answer.PY.value)
_NO = (Answer.N.value, Answer.PN.value)


def _wire(v: Any) -> Any:
    """The JSON-ready form of any value of this module."""
    if is_dataclass(v) and not isinstance(v, type):
        return {f.name: _wire(getattr(v, f.name)) for f in fields(v)}
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, dict):
        return {k: _wire(x) for k, x in v.items()}
    if isinstance(v, tuple):
        return [_wire(x) for x in v]
    return v


# --- items and tallies --------------------------------------------------------


@cache
def agreement_items() -> tuple[str, ...]:
    """Every item compared, in the order to show them: the overall verdict, then
    each domain (``D1``) followed by its signalling questions (``1.1``)."""
    return (OVERALL, *(i for d in Domain for i in (d.value, *questions(d))))


def _is_question(item: str) -> bool:
    """Whether *item* is a signalling question, not a verdict; refuses an unknown item."""
    if item not in agreement_items():
        raise ValueError(f"{item} is not an item of the agreement report")
    return "." in item


def item_values(item: str) -> tuple[str, ...]:
    """The values *item* takes, in the order of a tally's rows and columns.

    Raises ``ValueError`` for an item not in :func:`agreement_items` (Rust panics).
    """
    return _ANSWERS if _is_question(item) else _VERDICTS


@dataclass(frozen=True)
class Tally:
    """One item's values from two raters, counted against each other.

    Attributes:
        papers: The papers with at least one comparison, as sorted indices into
            the report's ``papers``.
        counts: ``counts[i][j]`` is how often A gave value *i* and B value *j* of
            :func:`item_values`.
        only_a: How often only A gave a value.
        only_b: How often only B did.
        text_differs: How many of the comparisons rest on two different
            canonical texts of the paper (a PDF's and a JATS file's).
    """

    papers: tuple[int, ...]
    counts: tuple[tuple[int, ...], ...]
    only_a: int
    only_b: int
    text_differs: int


@dataclass(frozen=True)
class TallyReading:
    """The figures read off a tally; the caller divides by ``comparisons``.

    Attributes:
        comparisons: How often both gave a value.
        same: How often it was the same value.
        same_collapsed: For a question, how often the same with ``PY`` read as
            ``Y`` and ``PN`` as ``N``; ``None`` for a verdict.
        a_higher_risk: How often A's value points to more risk than B's.  For a
            question: A answered towards risk and B away from it.
        b_higher_risk: The same with B above A.
        ni_against_answer: For a question, how often exactly one said ``NI``;
            ``None`` for a verdict.
    """

    comparisons: int
    same: int
    same_collapsed: int | None
    a_higher_risk: int
    b_higher_risk: int
    ni_against_answer: int | None


def pool_tallies(item: str, tallies: Iterable[Tally]) -> Tally:
    """The sum of *item*'s *tallies*, all from one report; empty when there are none.

    A paper that several of them hold is counted once.  A and B keep their
    sides, so a direction read off a pool means something only where every A is
    of one class of rater and every B of the other.

    Raises ``ValueError`` when a tally is not of *item*'s shape (Rust panics).
    """
    size = len(item_values(item))
    counts = [[0] * size for _ in range(size)]
    papers: set[int] = set()
    only_a = only_b = text_differs = 0
    for t in tallies:
        if len(t.counts) != size or any(len(row) != size for row in t.counts):
            raise ValueError(f"a tally is not of the shape of {item}")
        for i, row in enumerate(t.counts):
            for j, n in enumerate(row):
                counts[i][j] += n
        papers.update(t.papers)
        only_a += t.only_a
        only_b += t.only_b
        text_differs += t.text_differs
    return Tally(
        tuple(sorted(papers)), tuple(tuple(row) for row in counts), only_a, only_b, text_differs
    )


def read_tally(item: str, tally: Tally) -> TallyReading:
    """Agreement and direction, read off *item*'s *tally*.

    Raises ``ValueError`` for a tally not of *item*'s shape (Rust panics).
    """
    counts = pool_tallies(item, [tally]).counts  # holds the tally to the item's shape
    question = _is_question(item)
    if question:
        towards, away = (_YES, _NO) if risk_answer(item) is Answer.Y else (_NO, _YES)
        level = {v: 1 for v in towards} | {v: 0 for v in away}
    else:
        level = {v: i for i, v in enumerate(_VERDICTS)}
    same = near = a_higher = b_higher = ni = 0
    values = item_values(item)
    for i, a in enumerate(values):
        for j, b in enumerate(values):
            n = counts[i][j]
            same += n if i == j else 0
            risk_a, risk_b = level.get(a), level.get(b)  # None: NI
            if risk_a == risk_b:
                near += n
            elif risk_a is None or risk_b is None:
                ni += n
            elif risk_a > risk_b:
                a_higher += n
            else:
                b_higher += n
    return TallyReading(
        comparisons=near + ni + a_higher + b_higher,
        same=same,
        same_collapsed=near if question else None,
        a_higher_risk=a_higher,
        b_higher_risk=b_higher,
        ni_against_answer=ni if question else None,
    )


# --- the same outcome, the same paper -----------------------------------------

_OUTCOME_SYMBOLS = "<>≤≥=+−±%"
"""The symbols an outcome's name keeps, each as a word of its own: they tell
apart *HbA1c <7%* and *HbA1c ≥7%*, or *CD4+* and *CD4−*."""


@dataclass(frozen=True, order=True)
class OutcomeKey:
    """An outcome's name and timepoint, normalised by :func:`outcome_key`; equal
    keys are the same outcome.  ``timepoint`` is empty when there is none."""

    name: str
    timepoint: str


def _normalise(text: str) -> str:
    """NFKC, lower case, each of ``_OUTCOME_SYMBOLS`` a word of its own, every other
    character that is no letter, digit or combining mark a space, spaces collapsed."""
    out: list[str] = []
    # Lowered one character at a time, as Rust does: ``str.lower`` reads a final sigma in context.
    for c in "".join(ch.lower() for ch in unicodedata.normalize("NFKC", text)):
        if c.isalnum() or unicodedata.category(c)[0] == "M":
            out.append(c)
        else:
            out.append(f" {c} " if c in _OUTCOME_SYMBOLS else " ")
    return " ".join("".join(out).split())


def outcome_key(name: str, timepoint: str | None) -> OutcomeKey:
    """The matching key of an outcome; a blank timepoint is the same as none.

    A name with nothing to normalise (``???``) is its own key, as written.
    """
    return OutcomeKey(_normalise(name) or name, _normalise(timepoint or ""))


def _identifiers(paper: PaperRef) -> list[tuple[str, str]]:
    """The identifiers *paper* has, each with its kind."""
    kinds = ("pmid", "ppr", "doi", "pmc_id")
    return [(k, v) for k in kinds if (v := getattr(paper, k)) is not None]


def same_paper(a: PaperRef, b: PaperRef) -> bool:
    """Whether *a* and *b* share an identifier or, where one has none, their text."""
    ids_a, ids_b = _identifiers(a), _identifiers(b)
    if ids_a and ids_b:
        return any(i in ids_b for i in ids_a)
    return a.text.sha256 == b.text.sha256


# --- the report ---------------------------------------------------------------


@dataclass(frozen=True)
class RecordSet:
    """One reviewer's records: what an appraisal file holds, or an app's own.

    The records are as :func:`~bmlib.quality.appraisal_file.read_appraisal_file`
    accepts them.

    Attributes:
        reviewer: The reviewer's ID.
        label: Their name, or ``None`` when the file does not carry it.
        exported_at: When the set was written (UTC time text); ``None`` means
            now, for an app's own records, which count as the latest.
        appraisals: Their appraisals.
        machine_runs: The machine runs that came with them.
    """

    reviewer: str
    label: str | None
    exported_at: str | None
    appraisals: tuple[Appraisal, ...]
    machine_runs: tuple[MachineRun, ...]


def record_set(file: AppraisalFile) -> RecordSet:
    """The record set an appraisal file holds."""
    return RecordSet(
        file.reviewer.uuid,
        file.reviewer.name,
        file.export.exported_at,
        file.appraisals,
        file.machine_runs,
    )


class RaterKind(Enum):
    """The two classes of rater."""

    HUMAN = "human"
    MACHINE = "machine"


@dataclass(frozen=True)
class HumanRater:
    """A reviewer, by their ID; ``label`` is their name, or stands in for it."""

    reviewer: str
    label: str
    kind: RaterKind = field(default=RaterKind.HUMAN, init=False)


@dataclass(frozen=True)
class MachineRater:
    """A model under one version of the RoB 2 prompt."""

    model: str
    rob2_prompt: int
    kind: RaterKind = field(default=RaterKind.MACHINE, init=False)


Rater = HumanRater | MachineRater


@dataclass(frozen=True)
class Paper:
    """A paper the records are about.

    Each list of identifiers is sorted and holds one value at most, unless the
    records disagree (:attr:`LeftOutReason.CONFLICTING_IDENTIFIERS`).

    Attributes:
        title: The first title its records carry.
        texts: The SHA-256 of each canonical text its records rest on, sorted.
    """

    pmids: tuple[str, ...]
    pprs: tuple[str, ...]
    dois: tuple[str, ...]
    pmc_ids: tuple[str, ...]
    title: str | None
    texts: tuple[str, ...]


@dataclass(frozen=True)
class PairTally:
    """What two raters gave on the papers both rated.

    Attributes:
        a: Rater A, an index into the report's ``raters``.  In a mixed pair A is
            the machine.
        b: Rater B, not before A.  Equal to ``a`` for a machine against itself,
            where A is the older run of each two.
        items: A tally for each item of :func:`agreement_items` that either gave
            a value for.
    """

    a: int
    b: int
    items: dict[str, Tally]


@dataclass(frozen=True)
class Conformance:
    """How often a reviewer departed from the verdict RoB 2's rules derived.

    ``*_verdicts`` counts the verdicts with a derived one, ``*_departures`` those
    of them whose override differs from it.
    """

    rater: int
    domain_verdicts: int
    domain_departures: int
    overall_verdicts: int
    overall_departures: int


class LeftOutReason(Enum):
    """Why something was not compared."""

    NOT_BLIND = "not_blind"
    """The appraisal is not blind."""
    SET_ASIDE = "set_aside"
    """The appraisal was set aside."""
    NO_FIRST_RECORD = "no_first_record"
    """The appraisal has no frozen first record."""
    SECOND_APPRAISAL = "second_appraisal"
    """The reviewer has an earlier blind appraisal of the paper."""
    APPRAISAL_MISSING = "appraisal_missing"
    """The run is paired with an appraisal no set holds, so its outcomes have no names."""
    OUTCOMES_MISMATCH = "outcomes_mismatch"
    """A paired run names an outcome its appraisal does not have, or rests on
    another text than it.  (An appraisal that names an outcome it does not have is
    listed so too; no file the reader accepts holds one.)"""
    NO_OUTCOMES = "no_outcomes"
    """The run has no outcome to name: the paper was not covered, the run ended
    before that step, or it (or its appraisal) found none.  Its D1 is not used."""
    DUPLICATE_OUTCOME = "duplicate_outcome"
    """The outcome has the key of an earlier one of its record, which is used."""
    CONFLICTING_IDENTIFIERS = "conflicting_identifiers"
    """The paper's records share an identifier and disagree on another."""
    DIFFERENT_RULES = "different_rules"
    """The two raters have the paper only under different rules."""
    RULES_NOT_KNOWN = "rules_not_known"
    """The questions were not compared: this bmlib does not know the rules."""
    OUTCOME_UNMATCHED = "outcome_unmatched"
    """The outcome is none of the other rater's."""


@dataclass(frozen=True)
class OutcomeName:
    """An outcome as its record names it."""

    name: str
    timepoint: str | None


@dataclass(frozen=True)
class LeftOut:
    """Something that was not compared.

    Attributes:
        reason: Why.
        paper: The paper, an index into the report's ``papers``.
        raters: Whose it is, as indices into ``raters``: one rater for a record,
            the two of a pair (twice the same for a machine with itself), all the
            paper's for conflicting identifiers, those of records that would not
            have been compared included.
        records: The UUIDs of the appraisals and runs concerned.  For an
            unmatched outcome, the record that names it, then the other's; the
            raters stand in the same order.
        outcome: The outcome, where the reason is about one.
    """

    reason: LeftOutReason
    paper: int
    raters: tuple[int, ...]
    records: tuple[str, ...]
    outcome: OutcomeName | None = None


@dataclass(frozen=True)
class AgreementReport:
    """What :func:`agreement_report` gives.

    Attributes:
        raters: The machines (by model and prompt), then the humans (by ID).
        papers: Every paper a record is about.
        pairs: Every two raters with records used of one paper, in rater order.
        conformance: For each reviewer with a record used.
        left_out: What was not compared, records first, then paper by paper.
    """

    raters: tuple[Rater, ...]
    papers: tuple[Paper, ...]
    pairs: tuple[PairTally, ...]
    conformance: tuple[Conformance, ...]
    left_out: tuple[LeftOut, ...]

    def to_dict(self) -> dict[str, Any]:
        """The JSON-ready form, the same as Rust's."""
        out: dict[str, Any] = _wire(self)
        return out


# --- merging the sets ---------------------------------------------------------


@dataclass
class _Merged:
    """One copy of each record, by UUID (sorted), and each reviewer's label."""

    labels: dict[str, str]
    appraisals: dict[str, tuple[str, Appraisal]]  # with the reviewer's ID
    runs: dict[str, MachineRun]


def _merge(sets: Sequence[RecordSet]) -> _Merged:
    """Keep the latest set's copy of each record; of two as late, the one given later."""
    labels: dict[str, str] = {}
    appraisals: dict[str, tuple[str, Appraisal]] = {}
    runs: dict[str, MachineRun] = {}
    # A stable sort, so a later copy simply overwrites an earlier one.
    for s in sorted(sets, key=lambda s: (s.exported_at is None, s.exported_at or "")):
        labels[s.reviewer] = s.label or f"Reviewer {s.reviewer[:LABEL_ID_LENGTH]}"
        for a in s.appraisals:
            appraisals[a.uuid] = (s.reviewer, a)
        for r in s.machine_runs:
            runs[r.uuid] = r
    return _Merged(labels, dict(sorted(appraisals.items())), dict(sorted(runs.items())))


def _group_papers(refs: Sequence[PaperRef]) -> tuple[list[int], list[Paper]]:
    """The paper each of *refs* is about, and the papers in order of first mention.

    References that share an identifier are one paper, and so on along the chain;
    one without any identifier is one paper with every reference of its text.
    """
    parent = list(range(len(refs)))

    def root(i: int) -> int:
        """The first reference of *i*'s group."""
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    bare = {r.text.sha256 for r in refs if not _identifiers(r)}
    first: dict[tuple[str, str], int] = {}
    for i, ref in enumerate(refs):
        keys = _identifiers(ref)
        if ref.text.sha256 in bare:
            keys.append(("text", ref.text.sha256))
        for key in keys:
            x, y = root(i), root(first.setdefault(key, i))
            parent[max(x, y)] = min(x, y)
    members: dict[int, list[PaperRef]] = {}
    for i, ref in enumerate(refs):
        members.setdefault(root(i), []).append(ref)
    number = {r: n for n, r in enumerate(members)}

    def values(group: list[PaperRef], kind: str) -> tuple[str, ...]:
        """The distinct identifiers of one kind in *group*, sorted."""
        return tuple(sorted({v for r in group if (v := getattr(r, kind)) is not None}))

    papers = [
        Paper(
            pmids=values(group, "pmid"),
            pprs=values(group, "ppr"),
            dois=values(group, "doi"),
            pmc_ids=values(group, "pmc_id"),
            title=next((r.title for r in group if r.title), None),
            texts=tuple(sorted({r.text.sha256 for r in group})),
        )
        for group in members.values()
    ]
    return [number[root(i)] for i in range(len(refs))], papers


# --- one record's values ------------------------------------------------------


@dataclass
class _Record:
    """A record that is compared, as plain values by item and outcome key.

    The key is ``None`` for D1, which is judged per paper.  ``answers`` holds the
    applicable answers of each domain assessed, none of them under rules this bmlib
    does not know.
    ``made`` orders a machine's runs (empty for an appraisal, a rater's only one),
    and ``conformance`` holds a reviewer's four counts of :class:`Conformance`.
    """

    uuid: str
    rater: int
    paper: int
    rules: str
    text: str
    made: str = ""
    conformance: list[int] = field(default_factory=lambda: [0, 0, 0, 0])
    outcomes: dict[OutcomeKey, OutcomeName] = field(default_factory=dict)
    verdicts: dict[tuple[str, OutcomeKey | None], str] = field(default_factory=dict)
    answers: dict[tuple[Domain, OutcomeKey | None], dict[str, str]] = field(default_factory=dict)

    def give(
        self,
        domain: Domain,
        key: OutcomeKey | None,
        verdict: Judgement | None,
        given: Mapping[str, Answer],
    ) -> None:
        """Take in one domain's verdict and answers; an answer to a question that the
        others make not applicable is no value."""
        if verdict is not None:
            self.verdicts[domain.value, key] = verdict.value
        if self.rules != ROB2_ALGORITHM_VERSION:
            if given:
                self.answers[domain, key] = {}
            return
        asked = applicable_questions(domain, given)
        if values := {q: given[q].value for q in asked if q in given}:
            self.answers[domain, key] = values


def _name_outcomes(
    record: _Record, outcomes: Sequence[AppraisalOutcome | OutcomeRecord]
) -> tuple[list[OutcomeKey | None], list[OutcomeName]]:
    """Enter *outcomes* in *record*.

    Returns the key of each by index (``None`` for a repeat, which is not used),
    and the repeats.
    """
    keys: list[OutcomeKey | None] = []
    repeats: list[OutcomeName] = []
    for o in outcomes:
        key, name = outcome_key(o.name, o.timepoint), OutcomeName(o.name, o.timepoint)
        if key in record.outcomes:
            keys.append(None)
            repeats.append(name)
        else:
            keys.append(key)
            record.outcomes[key] = name
    return keys, repeats


def _departs(derived: Judgement | None, override: Judgement | None) -> bool:
    """Whether *override* departs from what the rules derived; from nothing, nothing departs."""
    return derived is not None and override is not None and override is not derived


def _fits(indexes: Iterable[int | None], count: int) -> bool:
    """Whether every outcome index is below *count*.

    The reader checks this only within one file: a run's appraisal may come from
    another, and an app's own records never went through it.
    """
    return all(i is None or i < count for i in indexes)


def _run_outcomes(run: MachineRun, appraisal: Appraisal | None) -> Sequence[Any]:
    """The outcomes *run*'s steps index: its appraisal's, or its own outcomes step's."""
    if appraisal is not None:
        return appraisal.outcomes
    return next((s.result.outcomes for s in run.steps if isinstance(s.result, OutcomesResult)), ())


# --- counting -----------------------------------------------------------------


@dataclass
class _Count:
    """A tally being counted."""

    counts: list[list[int]]
    papers: set[int] = field(default_factory=set)
    only_a: int = 0
    only_b: int = 0
    text_differs: int = 0

    def finish(self) -> Tally:
        """The tally counted."""
        return Tally(
            tuple(sorted(self.papers)),
            tuple(tuple(row) for row in self.counts),
            self.only_a,
            self.only_b,
            self.text_differs,
        )


class _Tallies:
    """The tallies of one pair of raters, being counted."""

    def __init__(self) -> None:
        self.items: dict[str, _Count] = {}

    def _add(self, item: str, a: _Record, b: _Record, va: str | None, vb: str | None) -> None:
        """Count one item's two values."""
        if va is None and vb is None:
            return
        values = item_values(item)
        t = self.items.setdefault(item, _Count([[0] * len(values) for _ in values]))
        if vb is None:
            t.only_a += 1
        elif va is None:
            t.only_b += 1
        else:
            t.counts[values.index(va)][values.index(vb)] += 1
            t.papers.add(a.paper)
            t.text_differs += a.text != b.text

    def compare(self, a: _Record, b: _Record, key: OutcomeKey | None) -> bool:
        """Count every item of one outcome, or of the paper when *key* is ``None``.

        Returns whether both answered questions of one domain.
        """
        both_answered = False
        if key is not None:
            self._add(OVERALL, a, b, a.verdicts.get((OVERALL, key)), b.verdicts.get((OVERALL, key)))
        for domain in Domain:
            if (domain.scope() is Scope.STUDY) != (key is None):
                continue
            at = (domain.value, key)
            self._add(domain.value, a, b, a.verdicts.get(at), b.verdicts.get(at))
            qa, qb = a.answers.get((domain, key)), b.answers.get((domain, key))
            if qa is None or qb is None:
                continue  # one did not assess the domain: a gap, not 'not applicable'
            both_answered = True
            for q in questions(domain):
                self._add(q, a, b, qa.get(q), qb.get(q))
        return both_answered


class _Builder:
    """Builds one report; the steps are in the order :func:`agreement_report` calls them."""

    def __init__(self, merged: _Merged) -> None:
        self.merged = merged
        machines = sorted({(r.model, r.versions.rob2_prompt) for r in merged.runs.values()})
        self.raters: list[Rater] = [MachineRater(*m) for m in machines]
        self.raters += [HumanRater(u, label) for u, label in sorted(merged.labels.items())]
        self.machine = {m: i for i, m in enumerate(machines)}
        self.human = {u: len(machines) + i for i, u in enumerate(sorted(merged.labels))}
        # Apart, since nothing stops an appraisal and a run from having one UUID.
        appraisals, runs = merged.appraisals.values(), merged.runs.values()
        refs = [a.paper for _, a in appraisals] + [r.paper for r in runs]
        places, self.papers = _group_papers(refs)
        self.appraisal_paper = dict(zip(merged.appraisals, places, strict=False))
        self.run_paper = dict(zip(merged.runs, places[len(appraisals) :], strict=True))
        # Whose each record of a paper is, used or not.
        self.owners: dict[int, list[tuple[int, str]]] = {}
        for uuid, (reviewer, _) in merged.appraisals.items():
            self.owners.setdefault(self.appraisal_paper[uuid], []).append(
                (self.human[reviewer], uuid)
            )
        for uuid, r in merged.runs.items():
            machine = self.machine[r.model, r.versions.rob2_prompt]
            self.owners.setdefault(self.run_paper[uuid], []).append((machine, uuid))
        self.left: list[LeftOut] = []
        # Newest first within a rater; a human has one.
        self.used: dict[int, dict[int, list[_Record]]] = {}
        self.pairs: dict[tuple[int, int], _Tallies] = {}

    def _leave(self, reason: LeftOutReason, record: _Record, name: OutcomeName | None) -> None:
        """List one record, or one outcome of it, as left out."""
        self.left.append(LeftOut(reason, record.paper, (record.rater,), (record.uuid,), name))

    def _use(self, record: _Record) -> None:
        """Take *record* into the comparisons."""
        self.used.setdefault(record.paper, {}).setdefault(record.rater, []).append(record)

    def add_appraisals(self) -> None:
        """Turn each reviewer's one record of a paper into values; list the others."""
        out: dict[str, LeftOutReason] = {}
        first: dict[tuple[str, int], tuple[str, str, str]] = {}
        for uuid, (reviewer, a) in self.merged.appraisals.items():
            if not a.blind:
                out[uuid] = LeftOutReason.NOT_BLIND
            elif a.set_aside_at is not None:
                out[uuid] = LeftOutReason.SET_ASIDE
            elif not a.versions or a.versions[0].frozen_at is None:
                out[uuid] = LeftOutReason.NO_FIRST_RECORD
            else:
                rank = (a.versions[0].frozen_at, a.started_at, uuid)
                place = (reviewer, self.appraisal_paper[uuid])
                first[place] = min(first.get(place, rank), rank)
        chosen = {uuid for _, _, uuid in first.values()}
        for uuid, (reviewer, a) in self.merged.appraisals.items():
            reason = out.get(uuid)
            if reason is None and uuid not in chosen:
                reason = LeftOutReason.SECOND_APPRAISAL
            rules = a.versions[0].algorithm_version if a.versions else ""
            record = _Record(
                uuid, self.human[reviewer], self.appraisal_paper[uuid], rules, a.paper.text.sha256
            )
            if reason is None:
                v = a.versions[0]
                indexes = [d.outcome for d in v.domains] + [o.outcome for o in v.overalls]
                if not _fits(indexes, len(a.outcomes)):
                    reason = LeftOutReason.OUTCOMES_MISMATCH
            if reason is not None:
                self._leave(reason, record, None)
                continue
            self._read_appraisal(record, a)
            self._use(record)

    def _read_appraisal(self, record: _Record, a: Appraisal) -> None:
        """Enter the values of *a*'s first record."""
        keys, repeats = _name_outcomes(record, a.outcomes)
        for name in repeats:
            self._leave(LeftOutReason.DUPLICATE_OUTCOME, record, name)
        for d in a.versions[0].domains:
            key = None if d.outcome is None else keys[d.outcome]
            if d.outcome is not None and key is None:
                continue
            given = {x.question: x.answer for x in d.answers if x.answer is not None}
            record.give(d.domain, key, d.override or d.derived, given)
            record.conformance[0] += d.derived is not None
            record.conformance[1] += _departs(d.derived, d.override)
        for o in a.versions[0].overalls:
            if (key := keys[o.outcome]) is None:
                continue
            if (verdict := o.override or o.derived) is not None:
                record.verdicts[OVERALL, key] = verdict.value
            record.conformance[2] += o.derived is not None
            record.conformance[3] += _departs(o.derived, o.override)

    def add_runs(self) -> None:
        """Turn each machine run into values, newest first; list those not used."""
        for run in self.merged.runs.values():
            record = _Record(
                run.uuid,
                self.machine[run.model, run.versions.rob2_prompt],
                self.run_paper[run.uuid],
                run.versions.algorithm,
                run.paper.text.sha256,
                run.created_at,
            )
            appraisal: Appraisal | None = None
            if run.appraisal is not None:
                _, appraisal = self.merged.appraisals.get(run.appraisal, (None, None))
                if appraisal is None:
                    self._leave(LeftOutReason.APPRAISAL_MISSING, record, None)
                    continue
            outcomes = _run_outcomes(run, appraisal)
            if not outcomes:
                self._leave(LeftOutReason.NO_OUTCOMES, record, None)
                continue
            other_text = appraisal is not None and appraisal.paper.text.sha256 != record.text
            if other_text or not _fits((s.outcome for s in run.steps), len(outcomes)):
                self._leave(LeftOutReason.OUTCOMES_MISMATCH, record, None)
                continue
            keys, repeats = _name_outcomes(record, outcomes)
            for name in repeats:
                self._leave(LeftOutReason.DUPLICATE_OUTCOME, record, name)
            for s in run.steps:
                key = None if s.outcome is None else keys[s.outcome]
                if s.outcome is not None and key is None:
                    continue
                if isinstance(s.result, DomainRecord) and s.domain is not None:
                    given = {x.question: x.answer for x in s.result.answers}
                    record.give(s.domain, key, s.result.judgement, given)
                elif isinstance(s.result, EscalationResult) and s.result.overall is not None:
                    record.verdicts[OVERALL, key] = s.result.overall.value
            self._use(record)
        for raters in self.used.values():
            for records in raters.values():
                records.sort(key=lambda r: (r.made, r.uuid), reverse=True)

    def compare(self) -> None:
        """Tally every pair of raters on every paper."""
        for p, paper in enumerate(self.papers):
            raters = self.used.get(p, {})
            if not raters:
                continue
            if any(len(ids) > 1 for ids in (paper.pmids, paper.pprs, paper.dois, paper.pmc_ids)):
                whose = tuple(sorted({rater for rater, _ in self.owners[p]}))
                uuids = _distinct(uuid for _, uuid in self.owners[p])
                self.left.append(LeftOut(LeftOutReason.CONFLICTING_IDENTIFIERS, p, whose, uuids))
                del self.used[p]
                continue
            for a in sorted(raters):
                for b in sorted(raters):
                    if a < b:
                        self._meet(p, a, b, raters[a], raters[b])
                    elif a == b and len(raters[a]) > 1:
                        self._repeat(p, a, raters[a])

    def _meet(self, p: int, a: int, b: int, all_a: list[_Record], all_b: list[_Record]) -> None:
        """Two different raters on one paper, under each version of the rules both have."""
        tallies = self.pairs.setdefault((a, b), _Tallies())
        shared = sorted({r.rules for r in all_a} & {r.rules for r in all_b})
        if not shared:
            uuids = _distinct(r.uuid for r in (*all_a, *all_b))
            self.left.append(LeftOut(LeftOutReason.DIFFERENT_RULES, p, (a, b), uuids))
        for rules in shared:
            of_a = [r for r in all_a if r.rules == rules]
            of_b = [r for r in all_b if r.rules == rules]
            self._tally(tallies, of_a, of_b)

    def _repeat(self, p: int, a: int, runs: list[_Record]) -> None:
        """One machine's runs on one paper, each two of them under the same rules."""
        tallies = self.pairs.setdefault((a, a), _Tallies())
        older_first = runs[::-1]
        met = False
        for i, older in enumerate(older_first):
            for newer in older_first[i + 1 :]:
                if older.rules == newer.rules:
                    met = True
                    self._tally(tallies, [older], [newer])
        if not met:
            uuids = _distinct(r.uuid for r in runs)
            self.left.append(LeftOut(LeftOutReason.DIFFERENT_RULES, p, (a, a), uuids))

    def _tally(self, tallies: _Tallies, of_a: list[_Record], of_b: list[_Record]) -> None:
        """Compare two raters' records under one version of the rules, newest first:
        D1 from the newest of each, an outcome from the newest that names it."""
        a, b = of_a[0], of_b[0]
        answered = [a.uuid, b.uuid] if tallies.compare(a, b, None) else []
        named_a, named_b = _newest_naming(of_a), _newest_naming(of_b)
        for key in sorted(named_a.keys() & named_b.keys()):
            if tallies.compare(named_a[key], named_b[key], key):
                answered += [named_a[key].uuid, named_b[key].uuid]
        for named, others, other in ((named_a, named_b, b), (named_b, named_a, a)):
            for key in sorted(named.keys() - others.keys()):
                r = named[key]
                self.left.append(
                    LeftOut(
                        LeftOutReason.OUTCOME_UNMATCHED,
                        r.paper,
                        (r.rater, other.rater),
                        (r.uuid, other.uuid),
                        r.outcomes[key],
                    )
                )
        if answered and a.rules != ROB2_ALGORITHM_VERSION:
            self.left.append(
                LeftOut(
                    LeftOutReason.RULES_NOT_KNOWN,
                    a.paper,
                    (a.rater, b.rater),
                    _distinct(answered),
                )
            )

    def conformance(self) -> Iterator[Conformance]:
        """Each reviewer's departures from the derived verdicts, over their records used."""
        totals: dict[int, list[int]] = {}
        for raters in self.used.values():
            for rater, records in raters.items():
                if isinstance(self.raters[rater], HumanRater):
                    before = totals.get(rater, [0, 0, 0, 0])
                    counts = zip(before, records[0].conformance, strict=True)
                    totals[rater] = [x + y for x, y in counts]
        for rater, total in sorted(totals.items()):
            yield Conformance(rater, *total)


def _distinct(uuids: Iterable[str]) -> tuple[str, ...]:
    """*uuids* sorted, each once."""
    return tuple(sorted(set(uuids)))


def _newest_naming(records: list[_Record]) -> dict[OutcomeKey, _Record]:
    """For each outcome, the newest of *records* (newest first) that names it."""
    out: dict[OutcomeKey, _Record] = {}
    for r in records:
        for key in r.outcomes:
            out.setdefault(key, r)
    return out


def agreement_report(sets: Sequence[RecordSet]) -> AgreementReport:
    """How far the raters of *sets* agree.

    A record is one record in every set that holds its UUID, and the latest
    set's copy is used.  ``docs/manual/agreement.md`` says which records are
    compared and how.
    """
    b = _Builder(_merge(sets))
    b.add_appraisals()
    b.add_runs()
    b.compare()
    return AgreementReport(
        raters=tuple(b.raters),
        papers=tuple(b.papers),
        pairs=tuple(
            PairTally(a, c, {i: t.items[i].finish() for i in agreement_items() if i in t.items})
            for (a, c), t in sorted(b.pairs.items())
        ),
        conformance=tuple(b.conformance()),
        left_out=tuple(b.left),
    )
