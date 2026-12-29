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

"""Agreement between raters: figures counted by hand, one rule of the method at a time."""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from bmlib.quality.agreement import (
    AgreementReport,
    HumanRater,
    LeftOutReason,
    MachineRater,
    OutcomeName,
    RecordSet,
    Tally,
    agreement_items,
    agreement_report,
    item_values,
    outcome_key,
    pool_tallies,
    read_tally,
    record_set,
    same_paper,
)
from bmlib.quality.appraisal_file import PaperRef, read_appraisal_file
from scripts.make_agreement import (
    EARLIER_RULES,
    MODEL,
    appraisal,
    domain,
    file,
    paper,
    run,
    uid,
)

ANN, BEN = 0xA0, 0xB0  # two reviewers


def report(*files: dict[str, Any]) -> AgreementReport:
    """The report over *files*, each read by the file's own reader."""
    return agreement_report([_set(f) for f in files])


def _set(wire: dict[str, Any]) -> RecordSet:
    return record_set(read_appraisal_file(json.dumps(wire).encode()).file)


def cell(rep: AgreementReport, item: str, a: str, b: str, pair: int = 0) -> int:
    """How often A gave *a* and B gave *b*."""
    values = item_values(item)
    return rep.pairs[pair].items[item].counts[values.index(a)][values.index(b)]


def comparisons(rep: AgreementReport, item: str, pair: int = 0) -> int:
    tally = rep.pairs[pair].items.get(item)
    return 0 if tally is None else read_tally(item, tally).comparisons


def left(rep: AgreementReport) -> list[tuple[LeftOutReason, tuple[str, ...]]]:
    return [(x.reason, x.records) for x in rep.left_out]


D1_LOW = domain("D1", {"1.1": "Y", "1.2": "Y", "1.3": "N"}, "low")
D1_HIGH = domain("D1", {"1.1": "PY", "1.2": "N", "1.3": "N"}, "high")


# --- raters -------------------------------------------------------------------


def test_machines_come_first_and_a_prompt_change_is_a_new_rater() -> None:
    rep = report(
        file(BEN, runs=[run(1, prompt=5), run(2, prompt=4), run(3, prompt=4)]),
        file(ANN, name="Ann"),
    )
    assert rep.raters == (
        MachineRater(MODEL, 4),
        MachineRater(MODEL, 5),
        HumanRater(uid(ANN), "Ann"),
        HumanRater(uid(BEN), "Reviewer 000000b0"),
    )


def test_a_name_withdrawn_from_the_latest_file_is_not_shown() -> None:
    old, new = file(ANN, name="Ann", day=1), file(ANN, day=2)
    for files in ((old, new), (new, old)):
        assert report(*files).raters == (HumanRater(uid(ANN), "Reviewer 000000a0"),)


# --- two humans ---------------------------------------------------------------


def test_two_humans_verdicts_and_questions_are_counted() -> None:
    rep = report(
        file(ANN, [appraisal(1, [D1_LOW])]),
        file(BEN, [appraisal(2, [D1_HIGH])]),
    )
    assert [(p.a, p.b) for p in rep.pairs] == [(0, 1)]
    assert cell(rep, "D1", "low", "high") == 1
    assert cell(rep, "1.1", "Y", "PY") == 1
    assert cell(rep, "1.2", "Y", "N") == 1
    assert cell(rep, "1.3", "N", "N") == 1
    verdict = read_tally("D1", rep.pairs[0].items["D1"])
    assert (verdict.comparisons, verdict.same) == (1, 0)
    assert (verdict.a_higher_risk, verdict.b_higher_risk) == (0, 1)
    assert (verdict.same_collapsed, verdict.ni_against_answer) == (None, None)
    near = read_tally("1.1", rep.pairs[0].items["1.1"])
    assert (near.same, near.same_collapsed) == (0, 1)
    concealment = read_tally("1.2", rep.pairs[0].items["1.2"])  # N points to risk
    assert (concealment.a_higher_risk, concealment.b_higher_risk) == (0, 1)


def test_an_override_is_the_verdict_and_a_departure() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0, override="high")
    same = domain("D3", {"3.1": "Y"}, "low", 0, override="low")
    underived = domain("D4", {}, None, 0, override="high")
    rep = report(
        file(
            ANN,
            [appraisal(1, [D1_LOW, d2, same, underived], overalls=[("some_concerns", "high")])],
        ),
        file(BEN, [appraisal(2, [domain("D2", {"2.1": "N"}, "low", 0)])]),
    )
    assert cell(rep, "D2", "high", "low") == 1
    assert rep.pairs[0].items["overall"].only_a == 1
    assert rep.pairs[0].items["D4"].only_a == 1
    ann, ben = rep.conformance
    # D1, D2 and D3 have a derived verdict; only D2's override differs from it.
    assert (ann.domain_verdicts, ann.domain_departures) == (3, 1)
    assert (ann.overall_verdicts, ann.overall_departures) == (1, 1)
    assert (ben.domain_verdicts, ben.domain_departures) == (1, 0)


def test_an_overall_override_where_nothing_was_derived_departs_from_nothing() -> None:
    rep = report(file(ANN, [appraisal(1, [D1_LOW], overalls=[(None, "high")])]))
    assert (rep.conformance[0].overall_verdicts, rep.conformance[0].overall_departures) == (0, 0)


def test_an_answer_to_a_question_no_longer_applicable_is_no_value() -> None:
    # Ann first answered 3.1 with N and went on, then changed it to Y: 3.2 no longer applies.
    leftover = domain("D3", {"3.1": "Y", "3.2": "N"}, "low", 0)
    asked = domain("D3", {"3.1": "N", "3.2": "N"}, "low", 0)
    rep = report(file(ANN, [appraisal(1, [leftover])]), file(BEN, [appraisal(2, [asked])]))
    assert cell(rep, "3.1", "Y", "N") == 1
    t = rep.pairs[0].items["3.2"]
    assert (comparisons(rep, "3.2"), t.only_a, t.only_b, t.papers) == (0, 0, 1, ())


def test_a_domain_one_did_not_assess_leaves_its_questions_out() -> None:
    rep = report(
        file(ANN, [appraisal(1, [D1_LOW])]),
        file(BEN, runs=[run(2, [domain("D2", {"2.1": "N"}, "low", 0)])]),
    )
    assert rep.pairs[0].items["D1"].only_b == 1  # A is the machine
    assert "1.1" not in rep.pairs[0].items


def test_a_question_not_answered_is_no_value() -> None:
    part = domain("D1", {"1.1": "Y", "1.2": None, "1.3": None}, None)
    rep = report(file(ANN, [appraisal(1, [part])]), file(BEN, [appraisal(2, [D1_LOW])]))
    assert cell(rep, "1.1", "Y", "Y") == 1
    assert rep.pairs[0].items["1.2"].only_b == 1


def test_a_gap_is_no_comparison_of_two_texts() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0)
    other = {"paper": paper(text="other")}
    rep = report(file(ANN, [appraisal(1, [D1_LOW, d2])]), file(BEN, [appraisal(2, [d2]) | other]))
    d1 = rep.pairs[0].items["D1"]
    assert (d1.only_a, d1.papers, d1.text_differs) == (1, (), 0)
    assert rep.pairs[0].items["D2"].text_differs == 1


# --- which appraisal counts ---------------------------------------------------


def test_only_a_blind_frozen_appraisal_not_set_aside_counts() -> None:
    rep = report(
        file(
            ANN,
            [
                appraisal(1, [D1_LOW], blind=False),
                appraisal(2, [D1_LOW], set_aside=True),
                appraisal(3, [D1_LOW], frozen=False),
                appraisal(4, []) | {"versions": []},
            ],
        ),
        file(BEN, [appraisal(5, [D1_LOW])]),
    )
    assert left(rep) == [
        (LeftOutReason.NOT_BLIND, (uid(1),)),
        (LeftOutReason.SET_ASIDE, (uid(2),)),
        (LeftOutReason.NO_FIRST_RECORD, (uid(3),)),
        (LeftOutReason.NO_FIRST_RECORD, (uid(4),)),
    ]
    assert rep.pairs == ()
    assert [c.rater for c in rep.conformance] == [1]


def test_the_earliest_of_two_blind_appraisals_counts() -> None:
    rep = report(
        file(ANN, [appraisal(1, [D1_HIGH], day=2), appraisal(2, [D1_LOW], day=1)]),
        file(BEN, [appraisal(3, [D1_LOW])]),
    )
    assert left(rep) == [(LeftOutReason.SECOND_APPRAISAL, (uid(1),))]
    assert cell(rep, "D1", "low", "low") == 1


def test_a_revision_after_the_reveal_is_not_read() -> None:
    a = appraisal(1, [D1_LOW])
    revised = appraisal(1, [D1_HIGH])["versions"][0] | {"number": 1, "kind": "after_reveal"}
    a["versions"].append(revised)
    rep = report(file(ANN, [a]), file(BEN, [appraisal(2, [D1_LOW])]))
    assert cell(rep, "D1", "low", "low") == 1


def test_the_earliest_is_by_freezing_then_by_starting() -> None:
    ben = file(BEN, [appraisal(3, [D1_LOW])])
    # 1 was started first and frozen last.
    late = [appraisal(1, [D1_HIGH], day=1, frozen_day=3), appraisal(2, [D1_LOW], day=2)]
    assert left(report(file(ANN, late), ben)) == [(LeftOutReason.SECOND_APPRAISAL, (uid(1),))]
    tied = [appraisal(1, [D1_HIGH], day=2, frozen_day=3), appraisal(2, [D1_LOW], frozen_day=3)]
    assert left(report(file(ANN, tied), ben)) == [(LeftOutReason.SECOND_APPRAISAL, (uid(1),))]


def test_not_blind_is_named_before_set_aside() -> None:
    rep = report(file(ANN, [appraisal(1, [D1_LOW], blind=False, set_aside=True)]))
    assert left(rep) == [(LeftOutReason.NOT_BLIND, (uid(1),))]


def test_an_apps_own_appraisal_naming_an_outcome_it_lacks_is_left_out() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0)
    own = _set(file(ANN, [appraisal(1, [d2])]))
    damaged = dataclasses.replace(own.appraisals[0], outcomes=())
    rep = agreement_report([dataclasses.replace(own, appraisals=(damaged,))])
    assert left(rep) == [(LeftOutReason.OUTCOMES_MISMATCH, (uid(1),))]


# --- one record, many files ---------------------------------------------------


def test_the_latest_copy_of_a_record_is_used_and_ones_own_is_the_latest() -> None:
    old, new = (file(ANN, [appraisal(1, [d])], day=day) for day, d in ((1, D1_HIGH), (2, D1_LOW)))
    ben = file(BEN, [appraisal(2, [D1_LOW])])
    for files in ((old, new, ben), (new, ben, old)):
        assert cell(report(*files), "D1", "low", "low") == 1
    own = _set(old)
    own = RecordSet(own.reviewer, "me", None, own.appraisals, own.machine_runs)
    rep = agreement_report([own, _set(new), _set(ben)])
    assert cell(rep, "D1", "high", "low") == 1
    assert rep.raters[0] == HumanRater(uid(ANN), "me")


def test_of_two_copies_as_late_the_one_given_later_is_used() -> None:
    one, two = (file(ANN, [appraisal(1, [d])]) for d in (D1_HIGH, D1_LOW))
    ben = file(BEN, [appraisal(2, [D1_LOW])])
    assert cell(report(one, two, ben), "D1", "low", "low") == 1
    assert cell(report(two, one, ben), "D1", "high", "low") == 1


def test_one_run_in_two_reviewers_files_is_one_record() -> None:
    shared = run(9, [D1_LOW])
    rep = report(file(ANN, runs=[shared]), file(BEN, [appraisal(1, [D1_LOW])], [shared]))
    assert [(p.a, p.b) for p in rep.pairs] == [(0, 2)]  # no pair of the machine with itself
    assert comparisons(rep, "D1") == 1


def test_a_reviewers_two_papers_both_count_and_one_text_does_not_join_them() -> None:
    over = D1_LOW | {"override": "high"}
    second = {"paper": paper(pmid="2", doi=None)}  # the same text, another trial
    rep = report(
        file(ANN, [appraisal(1, [over]), appraisal(2, [over]) | second]),
        file(BEN, [appraisal(3, [D1_LOW]), appraisal(4, [D1_LOW]) | second]),
    )
    assert (len(rep.papers), rep.left_out) == (2, ())
    assert rep.pairs[0].items["D1"].papers == (0, 1)
    assert cell(rep, "D1", "high", "low") == 2
    ann = rep.conformance[0]
    assert (ann.domain_verdicts, ann.domain_departures) == (2, 2)


def test_the_latest_copy_of_a_run_is_used() -> None:
    old, new = (file(ANN, runs=[run(1, [d])], day=day) for day, d in ((1, D1_HIGH), (2, D1_LOW)))
    ben = file(BEN, [appraisal(2, [D1_LOW])])
    for files in ((old, new, ben), (new, old, ben)):
        assert cell(report(*files), "D1", "low", "low") == 1


def test_an_appraisal_and_a_run_with_one_uuid_keep_their_own_papers() -> None:
    second = {"paper": paper(pmid="2", doi=None)}
    rep = report(file(ANN, [appraisal(1, [D1_LOW])], [run(1, [D1_LOW]) | second]))
    assert (len(rep.papers), rep.pairs) == (2, ())
    rep = report(file(ANN, [appraisal(1, [D1_LOW])], [run(1, [D1_LOW], rules=EARLIER_RULES)]))
    assert left(rep) == [(LeftOutReason.DIFFERENT_RULES, (uid(1),))]


# --- machines -----------------------------------------------------------------


def test_a_human_meets_the_newest_run_that_names_the_outcome() -> None:
    d2 = {v: domain("D2", {"2.1": "N"}, v, 0) for v in ("low", "some_concerns", "high")}
    older = run(1, [D1_LOW, d2["low"]], ["Death"], day=1)
    newer = run(2, [D1_HIGH, d2["high"]], ["Pain"], day=2)
    ann = appraisal(3, [D1_LOW, d2["some_concerns"]], outcomes=["death"])
    rep = report(file(ANN, [ann], [older, newer]))
    assert [(p.a, p.b) for p in rep.pairs] == [(0, 0), (0, 1)]
    assert cell(rep, "D1", "high", "low", pair=1) == 1  # the newest run
    assert cell(rep, "D2", "low", "some_concerns", pair=1) == 1  # the one naming death
    # Pain: once between the two runs (as is Death), once against Ann.
    assert [(x.reason, x.raters, x.outcome) for x in rep.left_out] == [
        (LeftOutReason.OUTCOME_UNMATCHED, (0, 0), OutcomeName("Death", None)),
        (LeftOutReason.OUTCOME_UNMATCHED, (0, 0), OutcomeName("Pain", None)),
        (LeftOutReason.OUTCOME_UNMATCHED, (0, 1), OutcomeName("Pain", None)),
    ]
    assert rep.left_out[2].records == (uid(2), uid(3))


def test_what_the_newest_run_did_not_assess_is_not_filled_from_an_older_one() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0)
    rep = report(file(ANN, [appraisal(3, [d2])], [run(1, [d2], day=1), run(2, [D1_LOW], day=2)]))
    assert (rep.pairs[1].b, rep.pairs[1].items["D2"].only_b) == (1, 1)
    assert comparisons(rep, "D2", pair=1) == 0


def test_every_two_runs_of_one_machine_meet_the_older_as_a() -> None:
    runs = [run(1, [D1_HIGH], day=2), run(2, [D1_LOW], day=1), run(3, [D1_LOW], day=3)]
    rep = report(file(ANN, runs=runs))
    assert [(p.a, p.b) for p in rep.pairs] == [(0, 0)]
    assert cell(rep, "D1", "low", "high") == 1  # 2 then 1
    assert cell(rep, "D1", "high", "low") == 1  # 1 then 3
    assert cell(rep, "D1", "low", "low") == 1  # 2 then 3
    assert rep.pairs[0].items["D1"].papers == (0,)


def test_of_two_runs_made_at_once_the_greater_uuid_is_newer() -> None:
    rep = report(file(ANN, runs=[run(2, [D1_LOW]), run(1, [D1_HIGH])]))
    assert cell(rep, "D1", "high", "low") == 1


def test_a_paired_runs_outcomes_are_its_appraisals() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0)
    ann = appraisal(1, [d2], outcomes=["Pain at rest"], paired=[2])
    paired = run(2, [d2], None, appraisal=1)
    rep = report(file(ANN, [ann], [paired]))
    assert cell(rep, "D2", "low", "low") == 1
    # The appraisal may come from another file, and be one that is not compared itself.
    rep = report(
        file(ANN, runs=[paired]),
        file(ANN, [ann | {"blind": False}]),
        file(BEN, [appraisal(3, [d2], outcomes=["pain, at rest"])]),
    )
    assert cell(rep, "D2", "low", "low") == 1


def test_a_run_without_usable_outcomes_is_left_out() -> None:
    d2_of_1 = domain("D2", {"2.1": "N"}, "low", 1)
    other = paper(text="other")
    rep = report(
        file(
            ANN,
            [appraisal(1, [], paired=[3, 4])],
            [run(2, appraisal=0xFF), run(5, [D1_LOW], count=0)],
        ),
        # Read apart from their appraisal, so the reader could not hold them to it.
        file(
            BEN,
            runs=[
                run(3, [d2_of_1], None, appraisal=1),
                run(4, [D1_LOW], None, appraisal=1) | {"paper": other},
            ],
        ),
    )
    assert left(rep) == [
        (LeftOutReason.APPRAISAL_MISSING, (uid(2),)),
        (LeftOutReason.OUTCOMES_MISMATCH, (uid(3),)),
        (LeftOutReason.OUTCOMES_MISMATCH, (uid(4),)),
        (LeftOutReason.NO_OUTCOMES, (uid(5),)),
    ]


def test_a_machines_overall_is_its_escalation_steps() -> None:
    ann = appraisal(1, [], overalls=[("low", None)])
    rep = report(file(ANN, [ann], [run(2, overalls=["some_concerns"])]))
    assert cell(rep, "overall", "some_concerns", "low") == 1


def test_a_step_that_failed_or_gave_no_verdict_is_a_gap() -> None:
    d2 = domain("D2", {"2.1": "N"}, "low", 0)
    failed = domain("D2", {}, None, 0)
    ann = appraisal(1, [d2], overalls=[("low", None)])
    rep = report(file(ANN, [ann], [run(2, [failed], overalls=[None])]))
    assert {i: (t.only_a, t.only_b, t.papers) for i, t in rep.pairs[0].items.items()} == {
        "overall": (0, 1, ()),
        "D2": (0, 1, ()),
    }


# --- papers -------------------------------------------------------------------


def test_papers_are_grouped_by_any_shared_identifier_along_the_chain() -> None:
    none = {"pmid": None, "doi": None}
    refs = [
        paper(pmid="1", doi=None, text="a"),
        paper(pmid=None, doi="10.1000/x", text="b"),
        paper(pmid="1", doi="10.1000/x", text="c"),
        paper(**none, text="c"),  # no identifier: by its text
        paper(**none, text="d"),
    ]
    rep = report(
        *(file(0xA0 + i, [appraisal(i + 1, [D1_LOW]) | {"paper": p}]) for i, p in enumerate(refs))
    )
    assert [(p.pmids, p.dois, len(p.texts)) for p in rep.papers] == [
        (("1",), ("10.1000/x",), 3),
        ((), (), 1),
    ]
    assert len(rep.pairs) == 6  # each two of the first four
    assert sum(p.items["D1"].text_differs for p in rep.pairs) == 5  # all but the two on "c"


def test_same_paper_is_the_rule_for_two() -> None:
    def ref(**ids: Any) -> PaperRef:
        return PaperRef.from_dict(paper(**({"pmid": None, "doi": None} | ids)), "paper")

    assert same_paper(ref(pmid="1", doi="10.1000/x"), ref(doi="10.1000/x", text="b"))
    assert not same_paper(ref(pmid="1"), ref(doi="10.1000/x"))  # the same text, both identified
    assert same_paper(ref(pmid="1"), ref())
    assert not same_paper(ref(pmid="1"), ref(text="b"))


def test_a_paper_with_conflicting_identifiers_is_left_out_whole() -> None:
    refs = [paper(pmid="1"), paper(pmid="2")]  # one DOI, two PMIDs
    rep = report(
        *(file(0xA0 + i, [appraisal(i + 1, [D1_LOW]) | {"paper": p}]) for i, p in enumerate(refs))
    )
    assert rep.papers[0].pmids == ("1", "2")
    assert left(rep) == [(LeftOutReason.CONFLICTING_IDENTIFIERS, (uid(1), uid(2)))]
    assert rep.left_out[0].raters == (0, 1)
    assert (rep.pairs, rep.conformance) == ((), ())


def test_a_preprint_or_pmc_id_joins_papers_and_an_empty_title_is_passed_over() -> None:
    bare: dict[str, Any] = {"pmid": None, "doi": None}
    refs = [
        paper(**bare, ppr="PPR5", text="a", title=""),
        paper(**bare, ppr="PPR5", pmc_id="PMC7", text="b"),
        paper(**bare, pmc_id="PMC7", text="c"),
    ]
    rep = report(
        *(file(0xA0 + i, [appraisal(i + 1, [D1_LOW]) | {"paper": p}]) for i, p in enumerate(refs))
    )
    assert [(p.pprs, p.pmc_ids, p.title) for p in rep.papers] == [(("PPR5",), ("PMC7",), "A trial")]


@pytest.mark.parametrize(
    "ids",
    [
        ({"doi": "10.1000/a"}, {"doi": "10.1000/b"}),
        ({"ppr": "PPR1"}, {"ppr": "PPR2"}),
        ({"pmc_id": "PMC1"}, {"pmc_id": "PMC2"}),
    ],
)
def test_every_kind_of_identifier_can_conflict(ids: tuple[dict[str, str], ...]) -> None:
    rep = report(
        *(file(0xA0 + i, [appraisal(i + 1, []) | {"paper": paper(**x)}]) for i, x in enumerate(ids))
    )
    assert left(rep) == [(LeftOutReason.CONFLICTING_IDENTIFIERS, (uid(1), uid(2)))]


def test_a_conflict_names_the_record_that_brings_it_though_not_used() -> None:
    cat = appraisal(3, [D1_LOW], blind=False) | {"paper": paper(pmid="9")}
    rep = report(
        file(ANN, [appraisal(1, [D1_LOW])]), file(BEN, [appraisal(2, [D1_LOW])]), file(0xC0, [cat])
    )
    assert left(rep) == [
        (LeftOutReason.NOT_BLIND, (uid(3),)),
        (LeftOutReason.CONFLICTING_IDENTIFIERS, (uid(1), uid(2), uid(3))),
    ]
    assert (rep.left_out[1].raters, rep.pairs) == ((0, 1, 2), ())


# --- outcomes -----------------------------------------------------------------


def test_outcome_keys() -> None:
    assert outcome_key("HbA1c, change", "12 Weeks") == outcome_key("hba1c change", "12 weeks")
    assert outcome_key("ﬁbrosis", None) == outcome_key("fibrosis", None)
    assert outcome_key("HbA₁c", None) == outcome_key("HbA1c", None)
    assert outcome_key("IL-6", None) != outcome_key("IL-β", None)
    assert outcome_key("x", None) == outcome_key("x", "  ")
    assert outcome_key("x", None) != outcome_key("x", "6 months")
    assert outcome_key("HbA1c <7%", None) != outcome_key("HbA1c ≥7%", None)
    assert outcome_key("CD4+ count", None) != outcome_key("CD4− count", None)
    assert len({outcome_key(f"x {c}", None) for c in "<>≤≥=+−±%"}) == 9
    assert outcome_key("???", None) != outcome_key("---", None)
    assert outcome_key("HbA1c<7 %", None) == outcome_key("hba1c < 7%", None)
    assert outcome_key("कि", None) != outcome_key("की", None)
    assert outcome_key("ΝΟΣΟΣ", None) == outcome_key("νοσοσ", None)


def test_one_name_at_two_timepoints_is_two_outcomes() -> None:
    two = [domain("D2", {"2.1": "N"}, v, i) for i, v in enumerate(("low", "high"))]
    ann = appraisal(1, two, [("Pain", "6 weeks"), ("Pain", "1 year")])
    rep = report(file(ANN, [ann]), file(BEN, [appraisal(2, two[:1], [("pain", "1 Year")])]))
    assert cell(rep, "D2", "high", "low") == 1
    assert [(x.reason, x.outcome) for x in rep.left_out] == [
        (LeftOutReason.OUTCOME_UNMATCHED, OutcomeName("Pain", "6 weeks"))
    ]


def test_the_second_of_two_outcomes_with_one_key_is_left_out() -> None:
    first = domain("D2", {"2.1": "N"}, "low", 0)
    second = domain("D2", {"2.1": "Y"}, "high", 1)
    ann = appraisal(
        1,
        [first, second],
        outcomes=["Pain", "PAIN."],
        overalls=[("low", None), ("high", "low")],
    )
    rep = report(file(ANN, [ann]), file(BEN, [appraisal(2, [first], outcomes=["pain"])]))
    assert [(x.reason, x.outcome) for x in rep.left_out] == [
        (LeftOutReason.DUPLICATE_OUTCOME, OutcomeName("PAIN.", None))
    ]
    assert comparisons(rep, "D2") == 1
    assert (rep.conformance[0].domain_verdicts, rep.conformance[0].overall_verdicts) == (1, 1)
    assert rep.conformance[0].overall_departures == 0


# --- rules --------------------------------------------------------------------


def test_records_under_different_rules_do_not_meet() -> None:
    rep = report(
        file(
            ANN,
            [appraisal(1, [D1_LOW], rules=EARLIER_RULES)],
            [run(2, [D1_LOW]), run(3, [D1_LOW], rules=EARLIER_RULES)],
        ),
        file(BEN, [appraisal(4, [D1_LOW])]),
    )
    by_pair = {(p.a, p.b): p.items for p in rep.pairs}
    assert {k: "D1" in v for k, v in by_pair.items()} == {
        (0, 0): False,
        (0, 1): True,
        (0, 2): True,
        (1, 2): False,
    }
    assert "1.1" not in by_pair[0, 1]  # rules this bmlib does not know: verdicts only
    assert "1.1" in by_pair[0, 2]
    assert [(x.reason, x.raters, x.records) for x in rep.left_out] == [
        (LeftOutReason.DIFFERENT_RULES, (0, 0), (uid(2), uid(3))),
        (LeftOutReason.RULES_NOT_KNOWN, (0, 1), (uid(1), uid(3))),
        (LeftOutReason.DIFFERENT_RULES, (1, 2), (uid(1), uid(4))),
    ]


def test_a_reviewers_rules_are_their_first_records() -> None:
    a = appraisal(1, [D1_LOW], rules=EARLIER_RULES)
    a["versions"].append(
        appraisal(1, [D1_LOW])["versions"][0] | {"number": 1, "kind": "after_reveal"}
    )
    rep = report(file(ANN, [a]), file(BEN, [appraisal(2, [D1_LOW])]))
    assert left(rep) == [(LeftOutReason.DIFFERENT_RULES, (uid(1), uid(2)))]


def test_two_machines_meet_under_each_version_of_the_rules_both_have() -> None:
    runs = [
        run(1, [D1_LOW], prompt=4),
        run(2, [D1_LOW], prompt=4, rules=EARLIER_RULES),
        run(3, [D1_HIGH], prompt=5),
        run(4, [D1_LOW], prompt=5, rules=EARLIER_RULES),
    ]
    rep = report(file(ANN, runs=runs))
    assert [(p.a, p.b) for p in rep.pairs] == [(0, 0), (0, 1), (1, 1)]
    assert cell(rep, "D1", "low", "high", pair=1) == 1  # 1 and 3
    assert cell(rep, "D1", "low", "low", pair=1) == 1  # 2 and 4


def test_rules_not_known_is_listed_where_questions_would_have_met() -> None:
    def d2(n: int, outcome: str) -> dict[str, Any]:
        d = domain("D2", {"2.1": "N"}, "low", 0)
        return appraisal(n, [d], [outcome], rules=EARLIER_RULES)

    rep = report(file(ANN, [d2(1, "Pain")]), file(BEN, [d2(2, "pain")]))
    assert left(rep) == [(LeftOutReason.RULES_NOT_KNOWN, (uid(1), uid(2)))]
    assert list(rep.pairs[0].items) == ["D2"]
    rep = report(file(ANN, [d2(1, "Pain")]), file(BEN, [d2(2, "Death")]))
    assert {x.reason for x in rep.left_out} == {LeftOutReason.OUTCOME_UNMATCHED}


# --- reading and pooling ------------------------------------------------------


def _tally(item: str, cells: dict[tuple[str, str], int], papers: tuple[int, ...] = (0,)) -> Tally:
    values = item_values(item)
    counts = tuple(tuple(cells.get((a, b), 0) for b in values) for a in values)
    return Tally(papers, counts, 1, 2, 3)


def test_a_question_is_read_by_the_side_that_points_to_risk() -> None:
    cells = {("Y", "PY"): 1, ("Y", "Y"): 2, ("PN", "PY"): 4, ("Y", "N"): 8, ("NI", "N"): 16}
    cells |= {("NI", "NI"): 32}
    towards_no = read_tally("1.1", _tally("1.1", cells))
    assert (towards_no.comparisons, towards_no.same, towards_no.same_collapsed) == (63, 34, 35)
    assert (towards_no.a_higher_risk, towards_no.b_higher_risk) == (4, 8)
    assert towards_no.ni_against_answer == 16
    towards_yes = read_tally("1.3", _tally("1.3", cells))
    assert (towards_yes.a_higher_risk, towards_yes.b_higher_risk) == (8, 4)


def test_pooling_adds_and_counts_a_paper_once() -> None:
    one = _tally("D1", {("low", "high"): 1}, (0, 2))
    two = _tally("D1", {("low", "high"): 2, ("high", "low"): 1}, (1, 2))
    pooled = pool_tallies("D1", [one, two])
    assert pooled == Tally((0, 1, 2), ((0, 0, 3), (0, 0, 0), (1, 0, 0)), 2, 4, 6)
    assert pool_tallies("D1", []) == Tally((), ((0, 0, 0),) * 3, 0, 0, 0)
    with pytest.raises(ValueError, match="shape of 1.1"):
        pool_tallies("1.1", [one])
    with pytest.raises(ValueError, match="shape of 1.1"):
        read_tally("1.1", one)


def test_the_items_in_the_order_to_show_them() -> None:
    items = agreement_items()
    assert items[:6] == ("overall", "D1", "1.1", "1.2", "1.3", "D2")
    assert (len(items), items[-1]) == (28, "5.3")
    with pytest.raises(ValueError, match="9.9 is not an item"):
        item_values("9.9")


def test_nothing_in_nothing_out() -> None:
    assert agreement_report([]) == AgreementReport((), (), (), (), ())


def test_the_wire_form() -> None:
    d1 = report(file(ANN, [appraisal(1, [D1_LOW])], [run(2, [D1_LOW])])).to_dict()
    assert json.loads(json.dumps(d1)) == d1
    assert d1["raters"] == [
        {"model": MODEL, "rob2_prompt": 5, "kind": "machine"},
        {"reviewer": uid(ANN), "label": "Reviewer 000000a0", "kind": "human"},
    ]
    assert d1["pairs"][0]["items"]["D1"] == {
        "papers": [0],
        "counts": [[1, 0, 0], [0, 0, 0], [0, 0, 0]],
        "only_a": 0,
        "only_b": 0,
        "text_differs": 0,
    }
