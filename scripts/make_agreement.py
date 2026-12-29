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

"""Write ``tests/fixtures/agreement.json``, the contract of the agreement report.

Python and Rust both read the same file.  Each case holds the appraisal files
(``sets``; ``own`` marks an app's own records, which count as the latest), the
``report`` both languages must give for them, and ``pools``: each pair of rater
classes with its tallies summed and read.

The reports are what Python gives.  They are not the proof that the method is
right: ``tests/test_agreement.py`` counts each rule's figures by hand, with the
builders below.

    python scripts/make_agreement.py [tests/fixtures/agreement.json]

``tests/test_agreement_contract.py`` checks that this script still builds the
committed fixture, so add a case here and re-run it.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from bmlib.quality.agreement import (
    AgreementReport,
    RecordSet,
    agreement_items,
    agreement_report,
    pool_tallies,
    read_tally,
    record_set,
)
from bmlib.quality.appraisal_file import read_appraisal_file
from bmlib.quality.evidence_ladder import LADDER_VERSION
from bmlib.quality.rob2_algorithm import ROB2_ALGORITHM_VERSION

DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "tests/fixtures/agreement.json"

EARLIER_RULES = "rob2-2019-08-22/assignment/parallel/0"
MODEL = "test:model"
PROMPT = 5
LOST = {"quotes": [], "quotes_not_found": [], "quotes_contradicted": [], "quotes_dropped": 0}
NO_RESULT = dict.fromkeys(
    ("measure", "scale", "estimate", "ci_low", "ci_high", "ci_level", "n_analysed")
)


def uid(n: int) -> str:
    """A fixed lower-case uuid; *n* is written in hex."""
    return f"{n:08x}-0000-4000-8000-000000000000"


def on(day: int) -> str:
    """A time on that day of a month."""
    return f"2026-12-{day:02d}T09:00:00Z"


def paper(text: str = "text", **ids: Any) -> dict[str, Any]:
    """A Paper whose canonical text is *text*; *ids* override the identifiers."""
    base: dict[str, Any] = {
        "pmid": "12345678",
        "ppr": None,
        "doi": "10.1000/xyz123",
        "pmc_id": None,
        "title": "A trial",
        "text": {"converter_version": "1", "sha256": hashlib.sha256(text.encode()).hexdigest()},
    }
    return base | ids


def domain(
    name: str,
    answers: dict[str, str | None],
    derived: str | None,
    outcome: int | None = None,
    override: str | None = None,
) -> dict[str, Any]:
    """One domain as a reviewer judged it; :func:`run` turns it into a step, a failed
    one when nothing was *derived*."""
    used = {"protocol": False, "registry": False, "supplement": False}
    return {
        "domain": name,
        "outcome": outcome,
        "answers": [
            {"question": q, "answer": a, "mark": None, "used": used} for q, a in answers.items()
        ],
        "derived": derived,
        "override": override,
        "note": None,
    }


Names = list[str] | list[tuple[str, str]]
"""Outcomes by name, or by name and timepoint."""


def _names(names: Names | None, count: int) -> list[dict[str, str | None]]:
    """The outcomes' names and timepoints: *names*, or *count* standing ones."""
    given = names if names is not None else [f"Outcome {i}" for i in range(count)]
    pairs = [(o, None) if isinstance(o, str) else o for o in given]
    return [{"name": name, "timepoint": timepoint} for name, timepoint in pairs]


def appraisal(
    n: int,
    domains: list[dict[str, Any]],
    outcomes: Names | None = None,
    *,
    overalls: tuple[tuple[str | None, str | None], ...] | list[tuple[str | None, str | None]] = (),
    count: int = 1,
    blind: bool = True,
    frozen: bool = True,
    set_aside: bool = False,
    day: int = 1,
    frozen_day: int | None = None,
    rules: str = ROB2_ALGORITHM_VERSION,
    paired: tuple[int, ...] | list[int] = (),
) -> dict[str, Any]:
    """An Appraisal with a first record of *domains* and *overalls* (derived, override),
    started on *day* and frozen on it too unless *frozen_day* is given."""
    return {
        "uuid": uid(n),
        "paper": paper(),
        "blind": blind,
        "expertise_at_start": None,
        "started_at": on(day),
        "confirmed_at": None,
        "revealed_at": None,
        "saved_at": None,
        "set_aside_at": on(day) if set_aside else None,
        "design": None,
        "rct_layout": None,
        "outcomes": [
            {**name, **NO_RESULT, "from_proposed": None} for name in _names(outcomes, count)
        ],
        "paired_runs": [uid(p) for p in paired],
        "compared_run": None,
        "versions": [
            {
                "number": 0,
                "kind": "first_record",
                "algorithm_version": rules,
                "ladder_version": LADDER_VERSION,
                "created_at": on(day),
                "frozen_at": on(frozen_day or day) if frozen else None,
                "closed_at": None,
                "domains": domains,
                "overalls": [
                    {
                        "outcome": i,
                        "escalate": None,
                        "derived": derived,
                        "override": override,
                        "ladder": None,
                    }
                    for i, (derived, override) in enumerate(overalls)
                ],
            }
        ],
    }


def _step(kind: str, result: dict[str, Any] | None, **at: Any) -> dict[str, Any]:
    """A Step, done unless *at* says otherwise."""
    base = {"kind": kind, "domain": None, "outcome": None, "status": "done", "condensed": False}
    return base | {"failure": None, "result": result} | at


def run(
    n: int,
    domains: list[dict[str, Any]] | tuple[()] = (),
    outcomes: Names | None = None,
    *,
    overalls: list[str | None] | tuple[()] = (),
    count: int = 1,
    day: int = 1,
    prompt: int = PROMPT,
    rules: str = ROB2_ALGORITHM_VERSION,
    appraisal: int | None = None,
) -> dict[str, Any]:
    """A MachineRun that gave *domains*; paired (without an outcomes step) when it names an
    *appraisal*, and without one too when *count* is 0."""
    names = _names(outcomes, count)
    steps = []
    if appraisal is None and names:
        proposed = [{**name, **NO_RESULT, "result_error": None, **LOST} for name in names]
        steps.append(_step("outcomes", {"outcomes": proposed}))
    for d in domains:
        at = {"domain": d["domain"], "outcome": d["outcome"]}
        if d["derived"] is None:
            failure = {"message": "rate limited", "retryable": True, "status": 429}
            steps.append(_step("domain", None, status="failed", failure=failure, **at))
            continue
        answers = [
            {"question": a["question"], "answer": a["answer"], "reasoning": "", **LOST}
            for a in d["answers"]
        ]
        result = {"judgement": d["derived"], "ignored": [], "facts_outcome": None}
        result |= {"answers": answers, "d5": None}
        steps.append(_step("domain", result, **at))
    for i, overall in enumerate(overalls):
        result = {"escalation": "not_needed", "escalate": None, "reasoning": None}
        steps.append(_step("escalation", result | {"overall": overall, "ladder": None}, outcome=i))
    return {
        "uuid": uid(n),
        "paper": paper(),
        "model": MODEL,
        "created_at": on(day),
        "status": "complete",
        "kind": "assessed",
        "too_long": False,
        "versions": {
            "design_prompt": 1,
            "outcome_prompt": 1,
            "rob2_prompt": prompt,
            "algorithm": rules,
            "ladder": LADDER_VERSION,
            "ladder_settings": {},
        },
        "appraisal": None if appraisal is None else uid(appraisal),
        "steps": steps,
    }


def file(
    reviewer: int,
    appraisals: list[dict[str, Any]] | tuple[()] = (),
    runs: list[dict[str, Any]] | tuple[()] = (),
    *,
    name: str | None = None,
    day: int = 9,
) -> dict[str, Any]:
    """An AppraisalFile of *reviewer*, exported on *day*."""
    producer = {"app": "studyanalyzer", "app_version": "0.3.0", "bmlib_version": "0.15.0"}
    return {
        "format": "bmlib.rob_appraisals",
        "format_version": 1,
        "export": {
            "uuid": uid(0xE0E0E0),
            "kind": "full",
            "exported_at": on(day),
            "producer": producer,
        },
        "reviewer": {
            "uuid": uid(reviewer),
            "name": name,
            "expertise": "specialist",
            "consent": {"version": 1, "given_at": on(1), "name_included": name is not None},
        },
        "appraisals": list(appraisals),
        "machine_runs": list(runs),
    }


ANN, BEN, CAT = 0xA0, 0xB0, 0xC0
"""Three reviewers."""

D1_LOW = domain("D1", {"1.1": "Y", "1.2": "Y", "1.3": "N"}, "low")
D1_HIGH = domain("D1", {"1.1": "PY", "1.2": "N", "1.3": "NI"}, "high")
D1_PART = domain("D1", {"1.1": "Y", "1.2": None, "1.3": None}, None)


def assessed(low: bool, outcome: int = 0) -> list[dict[str, Any]]:
    """D2 to D5 of one outcome, every question answered that applies."""
    if low:
        given = [
            ("D2", {"2.1": "N", "2.2": "PN", "2.6": "Y"}, "low"),
            ("D3", {"3.1": "Y"}, "low"),
            ("D4", {"4.1": "N", "4.2": "N", "4.3": "N"}, "low"),
            ("D5", {"5.1": "Y", "5.2": "N", "5.3": "N"}, "low"),
        ]
    else:
        given = [
            ("D2", {"2.1": "Y", "2.2": "Y", "2.3": "NI", "2.6": "N", "2.7": "PY"}, "high"),
            ("D3", {"3.1": "N", "3.2": "PN", "3.3": "Y", "3.4": "N"}, "some_concerns"),
            ("D4", {"4.1": "N", "4.2": "N", "4.3": "Y", "4.4": "Y", "4.5": "NI"}, "high"),
            ("D5", {"5.1": "NI", "5.2": "N", "5.3": "N"}, "some_concerns"),
        ]
    return [domain(name, answers, verdict, outcome) for name, answers, verdict in given]


def cases() -> list[tuple[str, list[dict[str, Any]]]]:
    """Each case's name and files; a file under the reviewer's own name ``me`` is an app's own."""
    d2 = {v: domain("D2", {"2.1": "N"}, v, 0) for v in ("low", "some_concerns", "high")}
    leftover = domain("D3", {"3.1": "Y", "3.2": "N"}, "low", 0)
    asked = domain("D3", {"3.1": "N", "3.2": "N"}, "low", 0)
    unanswered = domain("D4", {}, None, 0, override="high")
    other_text = {"paper": paper(text="other")}
    revised = appraisal(1, [D1_LOW])
    revised["versions"] += [
        appraisal(1, [D1_HIGH])["versions"][0] | {"number": 1, "kind": "after_reveal"}
    ]
    shared = run(9, [D1_LOW])
    paired = run(2, [d2["low"]], appraisal=1)
    hindi = [domain("D2", {"2.1": "N"}, v, i) for i, v in enumerate(("low", "high"))]
    chain = [
        paper(pmid="1", doi=None, text="a", title=None),
        paper(pmid=None, doi="10.1000/x", text="b"),
        paper(pmid="1", doi="10.1000/x", pmc_id="PMC7", text="c", title="Another"),
        paper(pmid=None, doi=None, text="c"),
        paper(pmid=None, doi=None, ppr="PPR5", text="d"),
    ]
    three = ("low", "some_concerns", "high")
    second_paper = {"paper": paper(pmid="2", doi=None)}
    judged_again = appraisal(1, [D1_LOW], rules=EARLIER_RULES)
    judged_again["versions"] += [
        appraisal(1, [D1_LOW])["versions"][0] | {"number": 1, "kind": "after_reveal"}
    ]
    failed = domain("D2", {}, None, 0)
    bare: dict[str, Any] = {"pmid": None, "doi": None}
    return [
        ("no file", []),
        (
            "machines, a prompt change and humans over a whole paper",
            [
                file(
                    ANN,
                    [appraisal(1, [D1_LOW, *assessed(True)], overalls=[("low", None)], paired=[2])],
                    [
                        run(2, [D1_HIGH, *assessed(False)], appraisal=1, overalls=["high"]),
                        run(3, [D1_LOW, *assessed(True)], overalls=["low"], day=2),
                        run(4, [D1_LOW, *assessed(False)], overalls=["high"], prompt=4),
                    ],
                    name="Ann",
                ),
                file(BEN, [appraisal(5, [D1_HIGH, *assessed(False)], overalls=[("high", None)])]),
                file(CAT),
            ],
        ),
        (
            "an override is the verdict",
            [
                file(
                    ANN,
                    [
                        appraisal(
                            1,
                            [D1_LOW, d2["low"] | {"override": "high"}, asked, unanswered],
                            overalls=[("some_concerns", "high")],
                        )
                    ],
                ),
                file(BEN, [appraisal(2, [d2["low"] | {"override": "low"}])]),
            ],
        ),
        (
            "an answer to a question not applicable is no value",
            [file(ANN, [appraisal(1, [leftover])]), file(BEN, [appraisal(2, [asked])])],
        ),
        (
            "appraisals that do not count",
            [
                file(
                    ANN,
                    [
                        appraisal(1, [D1_LOW], blind=False, set_aside=True),
                        appraisal(2, [D1_LOW], set_aside=True),
                        appraisal(3, [D1_LOW], frozen=False),
                        appraisal(4, []) | {"versions": []},
                        appraisal(5, [D1_HIGH], day=1, frozen_day=3),
                        appraisal(6, [D1_LOW], day=2),
                    ],
                ),
                file(BEN, [appraisal(7, [D1_LOW])]),
            ],
        ),
        ("a revision is not read", [file(ANN, [revised]), file(BEN, [appraisal(2, [D1_LOW])])]),
        (
            "the latest copy, and a name withdrawn",
            [
                file(ANN, [appraisal(1, [D1_LOW])], day=3),
                file(ANN, [appraisal(1, [D1_HIGH])], day=2, name="Ann"),
                file(BEN, [appraisal(2, [D1_LOW])]),
            ],
        ),
        (
            "two copies as late: the one given later",
            [
                file(ANN, [appraisal(1, [D1_LOW])]),
                file(ANN, [appraisal(1, [D1_HIGH])]),
                file(BEN, [appraisal(2, [D1_LOW])]),
            ],
        ),
        (
            "an app's own records are the latest",
            [
                file(ANN, [appraisal(1, [D1_HIGH])], day=1, name="me"),
                file(ANN, [appraisal(1, [D1_LOW])], day=3, name="Ann"),
                file(BEN, [appraisal(2, [D1_LOW])]),
            ],
        ),
        (
            "one run in two files",
            [file(ANN, runs=[shared]), file(BEN, [appraisal(1, [D1_LOW])], [shared])],
        ),
        (
            "the newest run that names the outcome",
            [
                file(
                    ANN,
                    [appraisal(3, [D1_LOW, d2["some_concerns"]], ["death"])],
                    [
                        run(1, [D1_LOW, d2["low"]], ["Death"], day=1),
                        run(2, [D1_HIGH, d2["high"]], ["Pain"], day=2),
                        run(4, [d2["high"]], ["Pain", "Death"], day=1),
                    ],
                )
            ],
        ),
        (
            "runs without usable outcomes",
            [
                file(
                    ANN,
                    [appraisal(1, [], paired=[3, 4])],
                    [run(2, appraisal=0xFF), run(5, [D1_LOW], count=0)],
                ),
                file(
                    BEN,
                    runs=[
                        run(3, [domain("D2", {"2.1": "N"}, "low", 1)], appraisal=1),
                        run(4, [D1_LOW], appraisal=1) | other_text,
                    ],
                ),
            ],
        ),
        (
            "a paired run's appraisal from another file",
            [
                file(ANN, runs=[paired]),
                file(ANN, [appraisal(1, [d2["low"]], ["Pain at rest"], blind=False, paired=[2])]),
                file(BEN, [appraisal(3, [d2["low"]], ["pain, at rest"])]),
            ],
        ),
        (
            "papers along a chain of identifiers",
            [
                file(0xD0 + i, [appraisal(i + 1, [D1_LOW]) | {"paper": p}])
                for i, p in enumerate(chain)
            ],
        ),
        (
            "conflicting identifiers",
            [
                file(ANN, [appraisal(1, [D1_LOW]) | {"paper": paper(pmid="2")}]),
                file(BEN, [appraisal(2, [D1_LOW]) | {"paper": paper(pmid="10")}]),
            ],
        ),
        (
            "a repeated outcome, and outcomes unmatched",
            [
                file(
                    ANN,
                    [
                        appraisal(
                            1,
                            [d2["low"], domain("D2", {"2.1": "Y"}, "high", 1)],
                            ["HbA1c <7%", "hba₁c < 7 %.", "HbA1c ≥7%", "Death"],
                            overalls=[("low", None), ("high", "low")],
                        )
                    ],
                ),
                file(BEN, [appraisal(2, [d2["high"]], ["HbA1c<7%", "ΝΟΣΟΣ"])]),
            ],
        ),
        (
            "outcomes that differ by a vowel sign",
            [
                file(ANN, [appraisal(1, hindi, ["कि", "की"])]),
                file(BEN, [appraisal(2, hindi, ["की", "कि"])]),
            ],
        ),
        (
            "different rules",
            [
                file(
                    ANN,
                    [appraisal(1, [D1_LOW], rules=EARLIER_RULES)],
                    [run(2, [D1_LOW]), run(3, [D1_LOW], rules=EARLIER_RULES)],
                ),
                file(BEN, [appraisal(4, [D1_LOW])]),
            ],
        ),
        (
            "outcomes apart by their timepoint, and names without a word",
            [
                file(
                    ANN,
                    [
                        appraisal(
                            1,
                            [domain("D2", {"2.1": "N"}, v, i) for i, v in enumerate(three)],
                            [("Pain", "6 weeks"), ("Pain", "1 year"), "???"],
                        )
                    ],
                ),
                file(BEN, [appraisal(2, [d2["high"]], [("pain", "1 Year"), "---"])]),
            ],
        ),
        (
            "two papers of each reviewer, on one text",
            [
                file(
                    ANN,
                    [
                        appraisal(1, [D1_LOW | {"override": "high"}]),
                        appraisal(2, [D1_LOW | {"override": "high"}]) | second_paper,
                    ],
                ),
                file(BEN, [appraisal(3, [D1_LOW]), appraisal(4, [D1_HIGH]) | second_paper]),
            ],
        ),
        (
            "the first record's rules, not a revision's",
            [file(ANN, [judged_again]), file(BEN, [appraisal(2, [D1_LOW])])],
        ),
        (
            "the latest copy of a run",
            [
                file(ANN, runs=[run(1, [D1_LOW])], day=3),
                file(ANN, runs=[run(1, [D1_HIGH])], day=2),
                file(BEN, [appraisal(2, [D1_LOW])]),
            ],
        ),
        (
            "questions not answered and steps that failed",
            [
                file(
                    ANN,
                    [appraisal(1, [D1_PART, d2["low"]], overalls=[("low", None)])],
                    [run(2, [D1_LOW, failed], overalls=[None])],
                )
            ],
        ),
        (
            "two machines under two versions of the rules",
            [
                file(
                    ANN,
                    runs=[
                        run(1, [D1_LOW], prompt=4),
                        run(2, [D1_LOW], prompt=4, rules=EARLIER_RULES),
                        run(3, [D1_HIGH]),
                        run(4, [D1_LOW], rules=EARLIER_RULES),
                    ],
                )
            ],
        ),
        (
            "rules not known, where questions would have met and where not",
            [
                file(
                    ANN,
                    [appraisal(1, [d2["low"]], ["Pain"], rules=EARLIER_RULES)],
                    [
                        run(2, [d2["low"]], ["Pain"], rules=EARLIER_RULES),
                        run(3, [d2["low"]], ["Death"], day=2, rules=EARLIER_RULES),
                    ],
                ),
                file(BEN, [appraisal(4, [d2["low"]], ["Fever"], rules=EARLIER_RULES)]),
            ],
        ),
        (
            "papers by a preprint or PMC ID, one untitled, and one text's gap",
            [
                file(0xD0 + i, [appraisal(i + 1, d) | {"paper": p}])
                for i, (p, d) in enumerate(
                    [
                        (paper(**bare, ppr="PPR5", text="a", title=""), [D1_LOW]),
                        (paper(**bare, ppr="PPR5", pmc_id="PMC7", text="b"), [d2["low"]]),
                        (paper(**bare, pmc_id="PMC7", text="c"), [D1_LOW]),
                    ]
                )
            ],
        ),
        (
            "each identifier that can conflict",
            [
                file(0xD0 + i, [appraisal(i + 1, [D1_LOW]) | {"paper": p}])
                for i, p in enumerate(
                    [
                        paper(pmid="1", doi="10.1000/a"),
                        paper(pmid="1", doi="10.1000/b"),
                        paper(pmid="2", doi=None, ppr="PPR1"),
                        paper(pmid="2", doi=None, ppr="PPR2"),
                        paper(pmid="3", doi=None, pmc_id="PMC1"),
                        paper(pmid="3", doi=None, pmc_id="PMC2"),
                    ]
                )
            ],
        ),
        (
            "a conflict that a record not used brings",
            [
                file(ANN, [appraisal(1, [D1_LOW])]),
                file(BEN, [appraisal(2, [D1_LOW])]),
                file(CAT, [appraisal(3, [D1_LOW], blind=False) | {"paper": paper(pmid="9")}]),
            ],
        ),
        (
            "an appraisal and a run with one uuid",
            [
                file(
                    ANN,
                    [appraisal(1, [D1_LOW]), appraisal(2, [D1_LOW]) | second_paper],
                    [run(1, [D1_LOW]) | second_paper, run(2, [D1_LOW], rules=EARLIER_RULES)],
                )
            ],
        ),
    ]


def record_sets(case: dict[str, Any]) -> list[RecordSet]:
    """A case's files as record sets, each read by the file's own reader."""
    sets = []
    for entry in case["sets"]:
        read = record_set(read_appraisal_file(json.dumps(entry["file"]).encode("utf-8")).file)
        sets.append(dataclasses.replace(read, exported_at=None) if entry["own"] else read)
    return sets


def pools(report: AgreementReport) -> list[dict[str, Any]]:
    """Every item's tallies summed over each two classes of rater, with what is read off them."""
    out = []
    kinds = [r.kind.value for r in report.raters]
    for classes in sorted({(kinds[p.a], kinds[p.b]) for p in report.pairs}):
        pairs = [p for p in report.pairs if (kinds[p.a], kinds[p.b]) == classes]
        for item in agreement_items():
            tallies = [p.items[item] for p in pairs if item in p.items]
            if tallies:
                pooled = pool_tallies(item, tallies)
                out.append(
                    {
                        "classes": list(classes),
                        "item": item,
                        "papers": list(pooled.papers),
                        "reading": dataclasses.asdict(read_tally(item, pooled)),
                    }
                )
    return out


def build_contract() -> dict[str, Any]:
    """The whole contract, as the JSON-ready dict the fixture holds."""
    built = []
    for name, files in cases():
        sets = [{"own": f["reviewer"]["name"] == "me", "file": f} for f in files]
        case: dict[str, Any] = {"name": name, "sets": sets}
        report = agreement_report(record_sets(case))
        built.append(case | {"report": report.to_dict(), "pools": pools(report)})
    return {"items": list(agreement_items()), "cases": built}


def contract_text() -> str:
    """The fixture's text: one case a line, so a changed case is a changed line."""
    contract = build_contract()
    lines = ",\n".join(json.dumps(c, ensure_ascii=False) for c in contract["cases"])
    return f'{{"items": {json.dumps(contract["items"])},\n"cases": [\n{lines}\n]}}\n'


def main() -> None:
    """Write the contract to the path given, or to the committed fixture."""
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    output.write_text(contract_text(), encoding="utf-8")


if __name__ == "__main__":
    main()
