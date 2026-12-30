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

"""Write ``tests/fixtures/appraisal_file.json``, the appraisal file's shared contract.

Python and Rust both read the same file.  ``cases`` are well-formed files (as the
decoded JSON a reader is given) with the uuids a reader lists in
``rules_not_checked``; each ``refusals`` entry is a ``change`` to ``cases[0]``'s
file and the exact message reading it gives (``<path>: <reason>``, the format's
*Messages* table); each ``raw_refusals`` entry is a whole file as text.  A file
over the size cap or not UTF-8 needs raw bytes, so each language tests those in
its own unit tests.

The cases are literal dicts: this script does not import the reader it tests.
A refusal holds one fault, so its message is that fault's, unless a comment
says it holds two: then it pins which is reported first (the manual's *Check
order*).

    python scripts/make_appraisal_file.py [tests/fixtures/appraisal_file.json]
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from bmlib.quality.evidence_ladder import LADDER_VERSION
from bmlib.quality.rob2_algorithm import ROB2_ALGORITHM_VERSION

DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "tests/fixtures/appraisal_file.json"

EARLIER_RULES = "rob2-2019-08-22/assignment/parallel/0"
WHEN = "2026-12-01T09:00:00Z"
LATER = "2026-12-02T10:30:00Z"
TEXT = "A trial of metformin\n\nParticipants were randomly assigned 1:1 to metformin or placebo."
SHA = hashlib.sha256(TEXT.encode("utf-8")).hexdigest()
RUN_NOT_IN_FILE = "0000000f-0000-4000-8000-000000000000"
#: Far past 2^53 - 1, the largest whole number a reader accepts.
HUGE = 2**60


def uid(n: int) -> str:
    """A fixed lower-case uuid; *n* is written in hex, so some contain letters."""
    return f"{n:08x}-0000-4000-8000-000000000000"


def paper(**ids: Any) -> dict[str, Any]:
    """A Paper; *ids* override the identifiers."""
    base: dict[str, Any] = {
        "pmid": "12345678",
        "ppr": None,
        "doi": "10.1000/xyz123",
        "pmc_id": "PMC1234567",
        "title": "A trial of metformin",
        "text": {"converter_version": "1", "sha256": SHA},
    }
    return base | ids


def lost(**parts: Any) -> dict[str, Any]:
    """The Lost fields, empty unless given."""
    base: dict[str, Any] = {
        "quotes": [],
        "quotes_not_found": [],
        "quotes_contradicted": [],
        "quotes_dropped": 0,
    }
    return base | parts


def quote(role: str, start: int, end: int, similarity: float = 1.0) -> dict[str, Any]:
    """A Quote located at *start*..*end* of the text."""
    return {
        "role": role,
        "text": TEXT[start:end],
        "start": start,
        "end": end,
        "similarity": similarity,
        "exact": similarity == 1.0,
    }


def answer(question: str, a: str, mark: bool = False, protocol: bool = False) -> dict[str, Any]:
    """A ReaderAnswer, with a mark when asked."""
    return {
        "question": question,
        "answer": a,
        "mark": {"start": 22, "end": 40, "text": TEXT[22:40]} if mark else None,
        "used": {"protocol": protocol, "registry": False, "supplement": False},
    }


def domain(
    name: str, outcome: int | None, answers: list[dict[str, Any]], **more: Any
) -> dict[str, Any]:
    """A ReaderDomain."""
    base = {
        "domain": name,
        "outcome": outcome,
        "answers": answers,
        "derived": "low",
        "override": None,
        "note": None,
    }
    return base | more


def ladder() -> dict[str, Any]:
    """A Ladder of two steps."""
    return {
        "start": "high",
        "level": "moderate",
        "weight": 0.75,
        "error": None,
        "steps": [
            {
                "reason": "risk of bias",
                "judgement": "some_concerns",
                "n": None,
                "threshold": None,
                "levels": 1,
            },
            {"reason": "imprecision", "judgement": None, "n": 1200, "threshold": 400, "levels": 0},
        ],
    }


def version(number: int, **more: Any) -> dict[str, Any]:
    """A Version of appraisal A: D1 and D2-D5 for outcome 0, 3.2 answered in D3."""
    domains = [
        domain("D1", None, [answer("1.1", "Y", mark=True, protocol=True), answer("1.2", "PN")]),
        domain("D2", 0, [answer("2.1", "N")]),
        domain("D3", 0, [answer("3.2", "PY"), answer("3.1", "Y")]),
        domain("D4", 0, [answer("4.1", "N")]),
        domain("D5", 0, [answer("5.1", "Y")]),
    ]
    base = {
        "number": number,
        "kind": "first_record" if number == 0 else "after_reveal",
        "algorithm_version": ROB2_ALGORITHM_VERSION,
        "ladder_version": LADDER_VERSION,
        "created_at": WHEN,
        "frozen_at": None,
        "closed_at": None,
        "domains": domains,
        "overalls": [],
    }
    return base | more


def appraisal(n: int, **more: Any) -> dict[str, Any]:
    """An Appraisal with nothing answered; *more* overrides fields."""
    base: dict[str, Any] = {
        "uuid": uid(n),
        "paper": paper(),
        "blind": False,
        "expertise_at_start": None,
        "started_at": WHEN,
        "confirmed_at": None,
        "revealed_at": None,
        "saved_at": None,
        "set_aside_at": None,
        "design": None,
        "rct_layout": None,
        "outcomes": [],
        "paired_runs": [],
        "compared_run": None,
        "versions": [],
    }
    return base | more


def step(kind: str, status: str = "done", **more: Any) -> dict[str, Any]:
    """A Step; a done one needs a ``result`` in *more*."""
    base: dict[str, Any] = {
        "kind": kind,
        "domain": None,
        "outcome": None,
        "status": status,
        "condensed": False,
        "failure": None,
        "result": None,
    }
    return base | more


def domain_result(judgement: str, answers: list[dict[str, Any]], d5: Any = None) -> dict[str, Any]:
    """A domain step's result."""
    return {
        "judgement": judgement,
        "ignored": [],
        "facts_outcome": None,
        "answers": answers,
        "d5": d5,
    }


def machine_answer(question: str, a: str, **parts: Any) -> dict[str, Any]:
    """A MachineAnswerRecord."""
    return {"question": question, "answer": a, "reasoning": "As the methods say."} | lost(**parts)


def outcomes_result() -> dict[str, Any]:
    """An outcomes step's result: one outcome, named and with its result quoted."""
    outcome = {
        "name": "All-cause mortality",
        "timepoint": "28 days",
        "measure": "risk ratio",
        "scale": "ratio",
        "estimate": 0.7,
        "ci_low": 0.55,
        "ci_high": 0.88,
        "ci_level": 0.95,
        "n_analysed": 1200,
        "result_error": None,
    } | lost(quotes=[quote("named", 22, 40), quote("result", 41, 60, 0.95)])
    return {"outcomes": [outcome]}


def run_versions() -> dict[str, Any]:
    """The RunVersions of a run under the current rules."""
    return {
        "design_prompt": 1,
        "outcome_prompt": 1,
        "rob2_prompt": 1,
        "algorithm": ROB2_ALGORITHM_VERSION,
        "ladder": LADDER_VERSION,
        "ladder_settings": {"weight_high": 1.0, "levels": [1, 2]},
    }


def run(n: int, **more: Any) -> dict[str, Any]:
    """A MachineRun with no steps; *more* overrides fields."""
    base: dict[str, Any] = {
        "uuid": uid(n),
        "paper": paper(),
        "model": "test:model",
        "created_at": WHEN,
        "status": "complete",
        "kind": "assessed",
        "too_long": False,
        "versions": run_versions(),
        "appraisal": None,
        "steps": [],
    }
    return base | more


def file(kind: str, reviewer: dict[str, Any], appraisals: list, runs: list) -> dict[str, Any]:
    """An AppraisalFile."""
    return {
        "format": "bmlib.rob_appraisals",
        "format_version": 1,
        "export": {
            "uuid": uid(0xE0E0E0),
            "kind": kind,
            "exported_at": LATER,
            "producer": {"app": "studyanalyzer", "app_version": "0.1.0", "bmlib_version": "0.14.0"},
        },
        "reviewer": reviewer,
        "appraisals": appraisals,
        "machine_runs": runs,
    }


def reviewer(name: str | None) -> dict[str, Any]:
    """A Reviewer, named exactly when *name* is text."""
    return {
        "uuid": uid(0xBEE),
        "name": name,
        "expertise": "specialist",
        "consent": {"version": 1, "given_at": WHEN, "name_included": name is not None},
    }


def full_export() -> dict[str, Any]:
    """Case 1: everything the format holds."""
    overall = {
        "outcome": 0,
        "escalate": False,
        "derived": "some_concerns",
        "override": "high",
        "ladder": ladder(),
    }
    v0 = version(0)
    v0["domains"][2]["answers"][1]["answer"] = None  # a question not yet answered
    v1 = version(1, frozen_at=LATER, closed_at=LATER, overalls=[overall])
    v1["domains"][1] |= {
        "derived": "low",
        "override": "some_concerns",
        "note": "Concealment unclear.",
    }
    a = appraisal(
        0xA,
        blind=True,
        expertise_at_start="specialist",
        confirmed_at=WHEN,
        revealed_at=WHEN,
        saved_at=LATER,
        design="rct",
        rct_layout="parallel",
        outcomes=[
            {
                "name": "All-cause mortality",
                "timepoint": "28 days",
                "measure": "risk ratio",
                "scale": "ratio",
                "estimate": 0.7,
                "ci_low": 0.55,
                "ci_high": 0.88,
                "ci_level": 0.95,
                "n_analysed": 1200,
                "from_proposed": 0,
            }
        ],
        paired_runs=[uid(0xC1), RUN_NOT_IN_FILE],
        compared_run=RUN_NOT_IN_FILE,
        versions=[v0, v1],
    )
    b = appraisal(
        0xB,
        paper=paper(pmid=None, doi=None, pmc_id=None, ppr="PPR123", title=None),
        confirmed_at=WHEN,
        set_aside_at=LATER,
    )
    d5 = {
        "facts": [
            {"fact": "measure_fixed", "claimed": True, "verdict": "supported"}
            | lost(quotes=[quote("planned", 0, 20)]),
        ],
        "measurements": [
            {
                "label": "Mortality at 28 days",
                "second_look": {"asked": True, "retryable": False, "error": None, "status": None},
            }
            | lost(quotes=[quote("second_look", 22, 40)])
        ],
        "analysis": {"differs": False} | lost(quotes=[quote("reported", 41, 60)]),
    }
    steps = [
        step(
            "design",
            result={"design": "rct", "rct_layout": "parallel", "reasoning": "Randomised."}
            | lost(quotes=[quote("quote", 22, 60)]),
        ),
        step("outcomes", result=outcomes_result()),
        step(
            "domain",
            domain="D1",
            result=domain_result(
                "low",
                [
                    machine_answer("1.1", "Y", quotes_not_found=["assigned at random"]),
                    machine_answer(
                        "1.2",
                        "PN",
                        quotes_contradicted=[{"quote": "x", "contradiction": "The text says y."}],
                        quotes_dropped=1,
                    ),
                ],
            ),
        ),
        step(
            "domain",
            domain="D2",
            outcome=0,
            result=domain_result("low", [machine_answer("2.1", "N")]),
        ),
        step(
            "domain",
            domain="D3",
            outcome=0,
            result=domain_result("low", [machine_answer("3.2", "PY"), machine_answer("3.1", "Y")]),
        ),
        step(
            "domain",
            domain="D4",
            outcome=0,
            result=domain_result("low", [machine_answer("4.1", "N")]),
        ),
        step(
            "domain",
            domain="D5",
            outcome=0,
            condensed=True,
            result=domain_result("some_concerns", [machine_answer("5.1", "Y")], d5),
        ),
        step(
            "escalation",
            outcome=0,
            result={
                "escalation": "asked",
                "escalate": True,
                "reasoning": "Concerns in two domains.",
                "overall": "some_concerns",
                "ladder": ladder(),
            },
        ),
    ]
    r1 = run(0xC1, appraisal=uid(0xA), steps=steps)
    failure = {"message": "rate limited", "retryable": True, "status": 429}
    r2 = run(
        0xC2,
        paper=paper(pmid=None, doi=None, pmc_id=None, ppr="PPR123", title=None),
        status="incomplete",
        kind=None,
        steps=[
            step("design", result=copy.deepcopy(steps[0]["result"])),
            step("outcomes", result=outcomes_result()),
            step("domain", "failed", domain="D3", outcome=0, failure=failure),
            step("domain", "pending", domain="D4", outcome=0),
        ],
    )
    return file("full", reviewer("Dr Test"), [a, b], [r1, r2])


def incremental_nameless() -> dict[str, Any]:
    """Case 2: no name, and a pairing with a run that is not in the file."""
    # a capital outside ASCII (U+A7CB, Unicode 16): DOI case is checked in ASCII only
    a = appraisal(0xA2, paper=paper(doi="10.1000/a\ua7cbb"), paired_runs=[RUN_NOT_IN_FILE])
    return file("incremental", reviewer(None), [a], [])


def earlier_rules() -> dict[str, Any]:
    """Case 3: a version and a run under other rules, read whole, never checked."""
    v = version(0, algorithm_version=EARLIER_RULES)
    v["domains"] = [domain("D1", None, [answer("9.9", "Y")])]
    a = appraisal(0xA3, versions=[v])
    r = run(0xC3)
    r["versions"]["algorithm"] = EARLIER_RULES
    old_d1 = domain_result("low", [machine_answer("9.9", "Y")])
    r["steps"] = [
        step("design", result={"design": "rct", "rct_layout": None, "reasoning": ""} | lost()),
        step("domain", domain="D1", result=old_d1),
    ]
    return file("full", reviewer(None), [a], [r])


def held_across_records() -> dict[str, Any]:
    """Case 4: what the file's cross-record checks leave alone (#829).

    Run C4 is paired with A4, which confirmed two outcomes where C4 proposed one: its
    D2 step's outcome 1 indexes A4's outcomes, not its own.  C4 is incomplete yet
    assessed (a failed second look), and its paper differs from A4's but for the
    text.  C5 names an appraisal not in the file, and C6 is unpaired with its
    outcomes step pending: neither has outcomes to index, so outcome 5 stands.

    A5's first paired run C8 has its outcomes step pending, so A5's ``from_proposed``
    3 is not held to the one outcome C7, its second, proposed (#838); and two
    outcomes with no ``from_proposed`` are no repeat.

    A4's version judges D2-D5 and the overall for both its outcomes: a domain or
    an overall is one per outcome, not one per version (#912).
    """
    exported = full_export()["appraisals"][0]
    confirmed = copy.deepcopy(exported["outcomes"][0])
    v0 = version(0)
    v0["domains"] += [d | {"outcome": 1} for d in copy.deepcopy(v0["domains"][1:])]
    overall = copy.deepcopy(exported["versions"][1]["overalls"][0])
    v0["overalls"] = [overall, overall | {"outcome": 1, "ladder": None}]
    a = appraisal(
        0xA4,
        confirmed_at=WHEN,
        design="rct",
        rct_layout="parallel",
        outcomes=[confirmed, confirmed | {"name": "Stroke", "from_proposed": None}],
        paired_runs=[uid(0xC4)],
        versions=[v0],
    )
    text = {"converter_version": "2", "sha256": SHA}
    d2 = domain_result("low", [machine_answer("2.1", "N")])
    c4 = run(
        0xC4,
        paper=paper(pmid=None, title="Metformin: a trial", text=text),
        status="incomplete",
        appraisal=uid(0xA4),
        steps=[
            step("outcomes", result=outcomes_result()),
            step("domain", domain="D2", outcome=1, result=d2),
        ],
    )
    pending_d2 = step("domain", "pending", domain="D2", outcome=5)
    c5 = run(0xC5, status="incomplete", kind=None, appraisal=uid(0xA9), steps=[pending_d2])
    c6 = run(
        0xC6,
        status="incomplete",
        kind=None,
        steps=[step("outcomes", "pending"), copy.deepcopy(pending_d2)],
    )
    a5 = appraisal(
        0xA5,
        confirmed_at=WHEN,
        design="rct",
        rct_layout="parallel",
        outcomes=[
            confirmed | {"from_proposed": 3},
            confirmed | {"name": "Stroke", "from_proposed": None},
            confirmed | {"name": "Bleeding", "from_proposed": None},
        ],
        paired_runs=[uid(0xC8), uid(0xC7)],
    )
    c7 = run(
        0xC7,
        status="incomplete",
        kind=None,
        appraisal=uid(0xA5),
        steps=[step("outcomes", result=outcomes_result())],
    )
    c8 = run(
        0xC8,
        status="incomplete",
        kind=None,
        appraisal=uid(0xA5),
        steps=[step("outcomes", "pending")],
    )
    return file("incremental", reviewer(None), [a, a5], [c4, c5, c6, c7, c8])


#: The longest reviewer's name the format takes, in code points (#984).
MAX_REVIEWER_NAME_CHARS = 80


def range_edges() -> dict[str, Any]:
    """Case 5: the values at the edge of each range a result or a status is held to (#894).

    A difference may be negative, its bounds may equal its estimate, and a count
    may be 2^32-1.  A result may have no bounds, level or count, and an outcome
    may have no result (a proposed one then may say why).  A status may be 100
    or 599.  A reviewer's name may have 80 characters, counted as code points
    (#984): each here is two UTF-16 units and four bytes.
    """
    wire = full_export()
    wire["reviewer"]["name"] = "\U00020000" * MAX_REVIEWER_NAME_CHARS
    wire["appraisals"][0]["outcomes"][0] |= {
        "scale": "difference",
        "estimate": -2.0,
        "ci_low": -2.0,
        "ci_high": -2.0,
        "ci_level": 0.5,
        "n_analysed": 2**32 - 1,
    }
    r1, r2 = wire["machine_runs"]
    no_result = dict.fromkeys(
        ("measure", "scale", "estimate", "ci_low", "ci_high", "ci_level", "n_analysed")
    )
    r1["steps"][1]["result"]["outcomes"][0] |= no_result | {"result_error": "estimate is text"}
    r1["steps"][6]["result"]["d5"]["measurements"][0]["second_look"] = {
        "asked": True,
        "retryable": True,
        "error": "The server failed.",
        "status": 599,
    }
    r2["steps"][1]["result"]["outcomes"][0] |= dict.fromkeys(
        ("ci_low", "ci_high", "ci_level", "n_analysed")
    )
    r2["steps"][2]["failure"]["status"] = 100
    return wire


def case_list() -> list[dict[str, Any]]:
    """The cases and the uuids each leaves unchecked."""
    return [
        {"name": "full export", "file": full_export(), "rules_not_checked": []},
        {"name": "incremental, nameless", "file": incremental_nameless(), "rules_not_checked": []},
        {
            "name": "earlier rules",
            "file": earlier_rules(),
            "rules_not_checked": [uid(0xA3), uid(0xC3)],
        },
        {"name": "held across records", "file": held_across_records(), "rules_not_checked": []},
        {"name": "range edges", "file": range_edges(), "rules_not_checked": []},
    ]


def apply_change(wire: dict[str, Any], change: dict[str, Any]) -> None:
    """Apply one refusal's change to *wire* in place.

    ``path`` leads to the value changed; ``"set"`` replaces it and ``"remove"``
    deletes the member there (only ever a member of an object).  An empty
    ``path`` with ``"set"`` replaces the whole file (an object) with that value,
    for a refusal that must change two top-level members at once.
    """
    if not change["path"]:
        wire.clear()
        wire.update(change["set"])
        return
    *parents, last = change["path"]
    target: Any = wire
    for key in parents:
        target = target[key]
    if "set" in change:
        target[last] = change["set"]
    else:
        del target[last]


def where(path: list[Any]) -> str:
    """The message path of *path*: members by name, items by index; ``file`` at the top."""
    out = ""
    for key in path:
        out += f"[{key}]" if isinstance(key, int) else (f".{key}" if out else key)
    return out or "file"


A = ["appraisals", 0]
V0 = [*A, "versions", 0]
V1 = [*A, "versions", 1]
R1 = ["machine_runs", 0]
R2 = ["machine_runs", 1]
D3_32 = [*V1, "domains", 2, "answers", 0]  # appraisal A's answer to 3.2
DATE = "is not a UTC time (YYYY-MM-DDTHH:MM:SSZ)"
NOT_QUESTION = "is not a question id"
SPAN_LENGTH = "is not end - start code points long"
#: An unknown member name that needs escaping: a newline, an ESC and a non-ASCII letter.
AWKWARD_NAME = "a\nb\x1bé"
#: Line breaks a JSON string may hold as they are: DEL, NEL, the line and paragraph separators.
RAW_BREAKS = "a" + chr(0x7F) + chr(0x85) + chr(0x2028) + chr(0x2029) + "b"
RAW_BREAKS_SHOWN = r"a\u007f\u0085\u2028\u2029b"


def unknown(name: str) -> str:
    """The reason for unknown member *name*, one shown whole: the name as a JSON string."""
    return f"has an unknown field {json.dumps(name, ensure_ascii=False)}"


def refusal(
    name: str,
    path: list[Any],
    reason: str,
    *,
    at: list[Any] | None = None,
    **change: Any,
) -> tuple[str, dict[str, Any], str]:
    """A refusal: set (``value=``) or remove at *path*; the fault is at *at* or *path*."""
    spec: dict[str, Any] = {"path": path}
    if "value" in change:
        spec["set"] = change["value"]
    else:
        spec["remove"] = True
    return name, spec, f"{where(path if at is None else at)}: {reason}"


def build_refusals(base: dict[str, Any]) -> list[tuple[str, dict[str, Any], str]]:
    """Every refusal, each a single change to *base* (case 1's file)."""
    uuid_a = base["appraisals"][0]["uuid"]
    export_two_unknown = base["export"] | {"zz": 1, "aa": 2}
    v1 = base["appraisals"][0]["versions"][1]
    v0 = base["appraisals"][0]["versions"][0]
    steps = base["machine_runs"][0]["steps"]
    d2_item = copy.deepcopy(v0["domains"][1])
    q_repeat = copy.deepcopy(v0["domains"][0]["answers"][0])
    overall_two = [copy.deepcopy(v1["overalls"][0]), copy.deepcopy(v1["overalls"][0])]
    d4_result = copy.deepcopy(steps[5]["result"])
    d5_facts = copy.deepcopy(steps[6]["result"]["d5"])
    mark_text = v0["domains"][0]["answers"][0]["mark"]["text"]
    quote_text = steps[0]["result"]["quotes"][0]["text"]
    other_text_and_outcome = copy.deepcopy(base)
    r1 = other_text_and_outcome["machine_runs"][0]
    r1["paper"]["text"]["sha256"] = "0" * 64
    r1["steps"][3]["outcome"] = 1
    unpaired_and_other_text = copy.deepcopy(base)
    unpaired_and_other_text["appraisals"][0]["paired_runs"] = [RUN_NOT_IN_FILE]
    unpaired_and_other_text["machine_runs"][0]["paper"]["text"]["sha256"] = "0" * 64
    # C1 proposed two outcomes and A confirmed one: only A's outcomes refuse index 1.
    run_two_outcomes = copy.deepcopy(base["machine_runs"][0])
    own = run_two_outcomes["steps"][1]["result"]["outcomes"]
    own.append(copy.deepcopy(own[0]))
    run_two_outcomes["steps"][3]["outcome"] = 1
    unlisted_and_listed_elsewhere = copy.deepcopy(base["appraisals"])
    unlisted_and_listed_elsewhere[0]["paired_runs"] = [RUN_NOT_IN_FILE]
    unlisted_and_listed_elsewhere[1]["paired_runs"] = [uid(0xC1)]
    listed_elsewhere_other_text = copy.deepcopy(base)
    listed_elsewhere_other_text["appraisals"][1]["paired_runs"] = [uid(0xC1)]
    listed_elsewhere_other_text["machine_runs"][0]["paper"]["text"]["sha256"] = "0" * 64
    other_text_then_bad_run = copy.deepcopy(base["machine_runs"])
    other_text_then_bad_run[0]["paper"]["text"]["sha256"] = "0" * 64
    other_text_then_bad_run[1]["created_at"] = "x"
    unpaired_listed_twice = copy.deepcopy(base["appraisals"])
    for a in unpaired_listed_twice:
        a["paired_runs"].append(uid(0xC2))
    # #838: A's one outcome came from C1's proposal 0, C1 being A's first paired run.
    confirmed = base["appraisals"][0]["outcomes"][0]
    from_twice = [confirmed, confirmed | {"name": "Stroke"}]
    # Index 1 is within A's two outcomes, past C1's one proposal.
    from_past_proposals = [confirmed, confirmed | {"name": "Stroke", "from_proposed": 1}]
    from_twice_bad_paired = copy.deepcopy(base["appraisals"][0])
    from_twice_bad_paired["outcomes"] = copy.deepcopy(from_twice)
    from_twice_bad_paired["paired_runs"] = ["x"]
    from_twice_past = [confirmed | {"from_proposed": 5}, confirmed | {"from_proposed": 5}]
    step_and_from_past = copy.deepcopy(base)
    step_and_from_past["appraisals"][0]["outcomes"][0]["from_proposed"] = 1
    step_and_from_past["machine_runs"][0]["steps"][3]["outcome"] = 1
    not_proposed = "is not an index into machine_runs[0].steps[1].result.outcomes"
    enum_a = "is not one of Y, PY, PN, N, NI"
    enum_j = "is not one of low, some_concerns, high"
    return [
        # the file as a whole, and unknown fields
        refusal("file member missing", ["reviewer"], "is missing", remove=True),
        refusal("unknown field at the top", ["extra"], unknown("extra"), at=[], value=1),
        refusal(
            "unknown field in export",
            ["export", "zz"],
            unknown("zz"),
            at=["export"],
            value=1,
        ),
        refusal("two unknown fields", ["export"], unknown("aa"), value=export_two_unknown),
        refusal(
            "unknown field in a paper",
            [*A, "paper", "x"],
            unknown("x"),
            at=[*A, "paper"],
            value=1,
        ),
        refusal(
            "unknown field in an outcome result",
            [*R1, "steps", 1, "result", "outcomes", 0, "x"],
            unknown("x"),
            at=[*R1, "steps", 1, "result", "outcomes", 0],
            value=1,
        ),
        refusal(
            "unknown field name with a newline, an ESC and a non-ASCII letter",
            ["export", AWKWARD_NAME],
            unknown(AWKWARD_NAME),
            at=["export"],
            value=1,
        ),
        # #984: 80 characters of a name are shown, and nothing in one can break a line
        refusal(
            "unknown field name of 80 characters is shown whole",
            ["export", "é" * 80],
            unknown("é" * 80),
            at=["export"],
            value=1,
        ),
        refusal(
            "unknown field name of 81 characters is cut",
            ["export", "é" * 81],
            'has an unknown field "' + "é" * 80 + '…"',
            at=["export"],
            value=1,
        ),
        refusal(
            "unknown field name cut after a character that is escaped",
            ["export", "a" * 79 + "\nb"],
            'has an unknown field "' + "a" * 79 + '\\n…"',
            at=["export"],
            value=1,
        ),
        refusal(
            "unknown field name with the breaks JSON leaves as they are",
            ["export", RAW_BREAKS],
            f'has an unknown field "{RAW_BREAKS_SHOWN}"',
            at=["export"],
            value=1,
        ),
        refusal("format wrong", ["format"], "is not bmlib.rob_appraisals", value="other"),
        refusal(
            "format_version 2",
            ["format_version"],
            "2 is newer than this reader's 1; update bmlib",
            value=2,
        ),
        refusal("format_version 0", ["format_version"], "is not a known version", value=0),
        refusal(
            "newer version with a new field",
            [],
            "2 is newer than this reader's 1; update bmlib",
            at=["format_version"],
            value=base | {"format_version": 2, "extra": 1},
        ),
        refusal(
            "format_version not a whole number",
            ["format_version"],
            "is not a whole number",
            value="1",
        ),
        # wrong JSON types
        refusal("text is not text", ["export", "producer", "app"], "is not text", value=1),
        refusal(
            "number is not a whole number",
            [*A, "outcomes", 0, "from_proposed"],
            "is not a whole number",
            value="0",
        ),
        refusal(
            "n_analysed 1.0", [*A, "outcomes", 0, "n_analysed"], "is not a whole number", value=1.0
        ),
        refusal(
            "outcome index is true",
            [*V0, "domains", 1, "outcome"],
            "is not a whole number",
            value=True,
        ),
        refusal(
            "estimate is not a number",
            [*A, "outcomes", 0, "estimate"],
            "is not a number",
            value="0.7",
        ),
        refusal("blind is not true or false", [*A, "blind"], "is not true or false", value="yes"),
        refusal("outcomes is not a list", [*A, "outcomes"], "is not a list", value={}),
        refusal("producer is not an object", ["export", "producer"], "is not an object", value=[]),
        refusal(
            "ladder_settings is not an object",
            [*R1, "versions", "ladder_settings"],
            "is not an object",
            value=1,
        ),
        refusal("empty text", ["export", "producer", "app"], "is empty", value=""),
        refusal("n_analysed negative", [*A, "outcomes", 0, "n_analysed"], "is negative", value=-1),
        refusal(
            "n_analysed huge", [*A, "outcomes", 0, "n_analysed"], "is out of range", value=HUGE
        ),
        refusal(
            "mark start negative",
            [*V0, "domains", 0, "answers", 0, "mark", "start"],
            "is negative",
            value=-1,
        ),
        refusal(
            "quotes_dropped not a whole number",
            [*R1, "steps", 0, "result", "quotes_dropped"],
            "is not a whole number",
            value="1",
        ),
        # enums
        refusal(
            "export kind", ["export", "kind"], "is not one of incremental, full", value="partial"
        ),
        refusal(
            "expertise",
            ["reviewer", "expertise"],
            "is not one of student, trainee, specialist, methodologist",
            value="novice",
        ),
        refusal(
            "scale", [*A, "outcomes", 0, "scale"], "is not one of ratio, difference", value="odds"
        ),
        refusal(
            "domain name",
            [*V0, "domains", 0, "domain"],
            "is not one of D1, D2, D3, D4, D5",
            value="D6",
        ),
        refusal("answer", D3_32 + ["answer"], enum_a, value="Maybe"),
        refusal("override", [*V1, "domains", 1, "override"], enum_j, value="bad"),
        refusal(
            "ladder level",
            [*V1, "overalls", 0, "ladder", "level"],
            "is not one of high, moderate, low, very_low",
            value="mid",
        ),
        refusal(
            "run status", [*R1, "status"], "is not one of incomplete, complete", value="waiting"
        ),
        refusal(
            "run kind",
            [*R1, "kind"],
            "is not one of not_covered, no_primary_outcome, assessed",
            value="other",
        ),
        refusal(
            "step kind",
            [*R1, "steps", 0, "kind"],
            "is not one of design, outcomes, domain, escalation",
            value="plan",
        ),
        refusal(
            "step status",
            [*R1, "steps", 0, "status"],
            "is not one of pending, done, failed",
            value="waiting",
        ),
        refusal(
            "quote role empty",
            [*R1, "steps", 0, "result", "quotes", 0, "role"],
            "is empty",
            value="",
        ),
        refusal(
            "escalation state",
            [*R1, "steps", 7, "result", "escalation"],
            "is not one of not_needed, asked, failed",
            value="maybe",
        ),
        # missing members
        refusal("producer app missing", ["export", "producer", "app"], "is missing", remove=True),
        refusal("sha256 missing", [*A, "paper", "text", "sha256"], "is missing", remove=True),
        refusal(
            "used protocol missing",
            [*V0, "domains", 0, "answers", 0, "used", "protocol"],
            "is missing",
            remove=True,
        ),
        refusal(
            "design result design missing",
            [*R1, "steps", 0, "result", "design"],
            "is missing",
            remove=True,
        ),
        # identifiers
        refusal("uuid not a uuid", ["export", "uuid"], "is not a UUID", value="nope"),
        refusal(
            "uuid upper case",
            ["export", "uuid"],
            "is not a UUID",
            value=base["export"]["uuid"].upper(),
        ),
        refusal("paired run not a uuid", [*A, "paired_runs", 0], "is not a UUID", value="x"),
        refusal("time without Z", ["export", "exported_at"], DATE, value="2026-12-02T10:30:00"),
        refusal(
            "time 2026-02-30T00:00:00Z",
            ["export", "exported_at"],
            DATE,
            value="2026-02-30T00:00:00Z",
        ),
        refusal("consent time", ["reviewer", "consent", "given_at"], DATE, value="yesterday"),
        refusal(
            "sha256 upper case",
            [*A, "paper", "text", "sha256"],
            "is not a lower-case SHA-256",
            value=SHA.upper(),
        ),
        refusal("pmid leading zero", [*A, "paper", "pmid"], "is not a PMID", value="0123"),
        refusal("ppr malformed", [*A, "paper", "ppr"], "is not a preprint accession", value="ppr1"),
        refusal(
            "doi upper case",
            [*A, "paper", "doi"],
            "is not a lower-case DOI",
            value="10.1000/XYZ123",
        ),
        refusal("pmc_id malformed", [*A, "paper", "pmc_id"], "is not a PMC ID", value="PMC"),
        refusal(
            "question id malformed",
            [*V0, "domains", 0, "answers", 0, "question"],
            NOT_QUESTION,
            value="1",
        ),
        refusal(
            "ignored question id malformed",
            [*R1, "steps", 2, "result", "ignored"],
            NOT_QUESTION,
            at=[*R1, "steps", 2, "result", "ignored", 0],
            value=["x"],
        ),
        # repeats
        refusal(
            "repeated appraisal uuid",
            ["appraisals", 1, "uuid"],
            f"repeats {where([*A, 'uuid'])}",
            value=uuid_a,
        ),
        refusal(
            "repeated run uuid",
            [*R2, "uuid"],
            f"repeats {where([*R1, 'uuid'])}",
            value=base["machine_runs"][0]["uuid"],
        ),
        refusal(
            "repeated paired run",
            [*A, "paired_runs"],
            f"repeats {where([*A, 'paired_runs', 0])}",
            at=[*A, "paired_runs", 2],
            value=[*base["appraisals"][0]["paired_runs"], base["appraisals"][0]["paired_runs"][0]],
        ),
        refusal(
            "repeated domain and outcome",
            [*V0, "domains", 4],
            f"repeats {where([*V0, 'domains', 1])}",
            value=d2_item,
        ),
        refusal(
            "repeated question in a domain",
            [
                *V0,
                "domains",
                0,
                "answers",
                1,
            ],
            f"repeats {where([*V0, 'domains', 0, 'answers', 0, 'question'])}",
            at=[*V0, "domains", 0, "answers", 1, "question"],
            value=q_repeat,
        ),
        refusal(
            "repeated question in a machine domain step",
            [*R1, "steps", 3, "result", "answers"],
            f"repeats {where([*R1, 'steps', 3, 'result', 'answers', 0, 'question'])}",
            at=[*R1, "steps", 3, "result", "answers", 1, "question"],
            value=[machine_answer("2.1", "N"), machine_answer("2.1", "Y")],
        ),
        refusal(
            "repeated step",
            [*R2, "steps", 3, "domain"],
            f"repeats {where([*R2, 'steps', 2])}",
            at=[*R2, "steps", 3],
            value="D3",
        ),
        refusal(
            "repeated overall outcome",
            [*V1, "overalls"],
            f"repeats {where([*V1, 'overalls', 0, 'outcome'])}",
            at=[*V1, "overalls", 1, "outcome"],
            value=overall_two,
        ),
        refusal(
            "reviewer name of 81 characters",
            ["reviewer", "name"],
            f"is longer than {MAX_REVIEWER_NAME_CHARS} characters",
            value="é" * (MAX_REVIEWER_NAME_CHARS + 1),
        ),
        # cross-field rules
        refusal(
            "name without text",
            ["reviewer", "name"],
            "must be text exactly when consent.name_included is true",
            value=None,
        ),
        refusal(
            "name without consent",
            ["reviewer", "consent", "name_included"],
            "must be text exactly when consent.name_included is true",
            at=["reviewer", "name"],
            value=False,
        ),
        refusal(
            "compared run not paired",
            [*A, "compared_run"],
            "is not one of paired_runs",
            value=uid(0xDD),
        ),
        refusal("version 1 numbered 2", [*V1, "number"], "is not 1", value=2),
        refusal(
            "version 0 not first_record",
            [*V0, "kind"],
            "must be first_record",
            value="after_reveal",
        ),
        refusal(
            "version 1 not after_reveal",
            [*V1, "kind"],
            "must be after_reveal",
            value="first_record",
        ),
        refusal(
            "D1 with an outcome", [*V0, "domains", 0, "outcome"], "must be null for D1", value=0
        ),
        refusal(
            "D2 without an outcome",
            [*V0, "domains", 1, "outcome"],
            "must be an outcome index",
            value=None,
        ),
        refusal(
            "D3 outcome past outcomes",
            [*V0, "domains", 2, "outcome"],
            "is not an index into outcomes",
            value=1,
        ),
        refusal(
            "step design with a domain",
            [*R1, "steps", 0, "domain"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 0],
            value="D1",
        ),
        refusal(
            "step D1 with an outcome",
            [*R1, "steps", 2, "outcome"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 2],
            value=0,
        ),
        refusal(
            "step D2 without an outcome",
            [*R1, "steps", 3, "outcome"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 3],
            value=None,
        ),
        refusal(
            "step escalation with a domain",
            [*R1, "steps", 7, "domain"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 7],
            value="D1",
        ),
        refusal(
            "result on a pending step",
            [*R2, "steps", 3, "result"],
            "must be present exactly when status is done",
            value=d4_result,
        ),
        refusal(
            "done step without a result",
            [*R1, "steps", 0, "result"],
            "must be present exactly when status is done",
            value=None,
        ),
        refusal(
            "failed step without failure",
            [*R2, "steps", 2, "failure"],
            "is missing on a failed step",
            value=None,
        ),
        refusal(
            "unpaired run, escalation outcome 999",
            [*R2, "steps", 3],
            "is not an index into outcomes",
            at=[*R2, "steps", 3, "outcome"],
            value=step("escalation", "pending", outcome=999),
        ),
        refusal(
            "unpaired run, domain outcome past its outcomes",
            [*R2, "steps", 2, "outcome"],
            "is not an index into outcomes",
            value=1,
        ),
        refusal("d5 on D3", [*R1, "steps", 4, "result", "d5"], "is only for D5", value=d5_facts),
        refusal(
            "mark end before start",
            [*V0, "domains", 0, "answers", 0, "mark", "end"],
            "is not after start",
            value=5,
        ),
        refusal(
            "mark end at start",
            [*V0, "domains", 0, "answers", 0, "mark", "end"],
            "is not after start",
            value=22,
        ),
        refusal(
            "quote end at start",
            [*R1, "steps", 0, "result", "quotes", 0, "end"],
            "is not after start",
            value=22,
        ),
        refusal(
            "mark text longer than its span",
            [*V0, "domains", 0, "answers", 0, "mark", "text"],
            SPAN_LENGTH,
            value=mark_text + "x",
        ),
        refusal(
            # As many UTF-8 bytes as the span has code points: a byte count accepts it.
            "mark text short by a code point, its bytes the span's length",
            [*V0, "domains", 0, "answers", 0, "mark", "text"],
            SPAN_LENGTH,
            value="\u00e9" + mark_text[2:],
        ),
        refusal(
            # As many UTF-16 units as the span has code points: a UTF-16 count accepts it.
            "quote text short by a code point, its UTF-16 units the span's length",
            [*R1, "steps", 0, "result", "quotes", 0, "text"],
            SPAN_LENGTH,
            value="\U0001f600" + quote_text[2:],
        ),
        refusal(
            "paired run left out of its appraisal's paired_runs",
            [*A, "paired_runs"],
            "names appraisals[0], whose paired_runs leaves this run out",
            at=[*R1, "appraisal"],
            value=[RUN_NOT_IN_FILE],
        ),
        refusal(
            "appraisal names a run paired with another",
            ["appraisals", 1, "paired_runs"],
            "is not appraisals[1].uuid, whose paired_runs names this run",
            at=[*R1, "appraisal"],
            value=[uid(0xC1)],
        ),
        refusal(
            "appraisal names an unpaired run",
            ["appraisals", 1, "paired_runs"],
            "is not appraisals[1].uuid, whose paired_runs names this run",
            at=[*R2, "appraisal"],
            value=[uid(0xC2)],
        ),
        refusal(
            "paired run on another text",
            [*R1, "paper", "text", "sha256"],
            "differs from appraisals[0].paper.text.sha256",
            value="0" * 64,
        ),
        refusal(
            "paired run, domain outcome within its own outcomes, past the appraisal's",
            R1,
            "is not an index into outcomes",
            at=[*R1, "steps", 3, "outcome"],
            value=run_two_outcomes,
        ),
        refusal(
            "paired run, escalation outcome past the appraisal's outcomes",
            [*R1, "steps", 7, "outcome"],
            "is not an index into outcomes",
            value=1,
        ),
        refusal(
            # Two faults: the run's own appraisal is checked before any other.
            "paired run left out of paired_runs, listed by another appraisal",
            ["appraisals"],
            "names appraisals[0], whose paired_runs leaves this run out",
            at=[*R1, "appraisal"],
            value=unlisted_and_listed_elsewhere,
        ),
        refusal(
            # Two faults: the pairing is checked before the text.
            "appraisal names a run paired with another, on another text too",
            [],
            "is not appraisals[1].uuid, whose paired_runs names this run",
            at=[*R1, "appraisal"],
            value=listed_elsewhere_other_text,
        ),
        refusal(
            # Two faults: a run is held to the appraisals before the next run is read.
            "paired run on another text, the next run's created_at bad",
            ["machine_runs"],
            "differs from appraisals[0].paper.text.sha256",
            at=[*R1, "paper", "text", "sha256"],
            value=other_text_then_bad_run,
        ),
        refusal(
            # Two appraisals list it: the first in file order is named.
            "unpaired run named by two appraisals",
            ["appraisals"],
            "is not appraisals[0].uuid, whose paired_runs names this run",
            at=[*R2, "appraisal"],
            value=unpaired_listed_twice,
        ),
        refusal(
            # Two faults: the text is checked before the step outcomes.
            "paired run on another text, a step outcome past the outcomes too",
            [],
            "differs from appraisals[0].paper.text.sha256",
            at=[*R1, "paper", "text", "sha256"],
            value=other_text_and_outcome,
        ),
        refusal(
            # Two faults: the pairing is checked before the text.
            "paired run left out of paired_runs, on another text too",
            [],
            "names appraisals[0], whose paired_runs leaves this run out",
            at=[*R1, "appraisal"],
            value=unpaired_and_other_text,
        ),
        refusal(
            "from_proposed past the first paired run's proposals",
            [*A, "outcomes", 0, "from_proposed"],
            not_proposed,
            value=1,
        ),
        refusal(
            "from_proposed within the appraisal's outcomes, past the proposals",
            [*A, "outcomes"],
            not_proposed,
            at=[*A, "outcomes", 1, "from_proposed"],
            value=from_past_proposals,
        ),
        refusal(
            "from_proposed repeated",
            [*A, "outcomes"],
            "repeats appraisals[0].outcomes[0].from_proposed",
            at=[*A, "outcomes", 1, "from_proposed"],
            value=from_twice,
        ),
        refusal(
            # Two faults: a repeat is found as the outcome is read, before paired_runs.
            "from_proposed repeated, a paired run not a UUID too",
            A,
            "repeats appraisals[0].outcomes[0].from_proposed",
            at=[*A, "outcomes", 1, "from_proposed"],
            value=from_twice_bad_paired,
        ),
        refusal(
            # Two faults: the repeat, within the appraisal, before the proposals.
            "from_proposed repeated, past the proposals too",
            [*A, "outcomes"],
            "repeats appraisals[0].outcomes[0].from_proposed",
            at=[*A, "outcomes", 1, "from_proposed"],
            value=from_twice_past,
        ),
        refusal(
            # Two faults: the run's step outcomes before the appraisal's from_proposed.
            "step outcome past the outcomes, from_proposed past the proposals too",
            [],
            "is not an index into outcomes",
            at=[*R1, "steps", 3, "outcome"],
            value=step_and_from_past,
        ),
        refusal(
            "similarity 1.5",
            [*R1, "steps", 0, "result", "quotes", 0, "similarity"],
            "is not between 0 and 1",
            value=1.5,
        ),
        refusal(
            "similarity negative",
            [*R1, "steps", 1, "result", "outcomes", 0, "quotes", 1, "similarity"],
            "is not between 0 and 1",
            value=-0.5,
        ),
        # the rules (current algorithm version only)
        refusal(
            "NI to 3.2 under current rules",
            D3_32 + ["answer"],
            "is not allowed for 3.2",
            value="NI",
        ),
        refusal(
            "question 1.9 in D1 under current rules",
            [*V0, "domains", 0, "answers", 1, "question"],
            "is not a question of D1",
            value="1.9",
        ),
        refusal(
            "run question of another domain",
            [*R1, "steps", 2, "result", "answers", 0, "question"],
            "is not a question of D1",
            value="2.1",
        ),
        refusal(
            "run NI to 3.2",
            [*R1, "steps", 4, "result", "answers", 0, "answer"],
            "is not allowed for 3.2",
            value="NI",
        ),
        refusal(
            "doi with a control character",
            [*A, "paper", "doi"],
            "is not a lower-case DOI",
            value="10.1000/xyz\x1f123",
        ),
        refusal(
            "failure on a done step",
            [*R1, "steps", 0, "failure"],
            "is only for a pending or failed step",
            value={"message": "x", "retryable": False, "status": None},
        ),
        refusal("time year 0000", ["export", "exported_at"], DATE, value="0000-01-01T00:00:00Z"),
        refusal("time second 60", ["export", "exported_at"], DATE, value="2026-12-31T23:59:60Z"),
        refusal(
            "consent version 0",
            ["reviewer", "consent", "version"],
            "is not a known version",
            value=0,
        ),
        refusal(
            "doi empty suffix", [*A, "paper", "doi"], "is not a lower-case DOI", value="10.1000/"
        ),
        refusal(
            "doi short prefix", [*A, "paper", "doi"], "is not a lower-case DOI", value="10.100/x"
        ),
        refusal(
            "doi with a space", [*A, "paper", "doi"], "is not a lower-case DOI", value="10.1000/a b"
        ),
        refusal(
            "doi with U+001C",
            [*A, "paper", "doi"],
            "is not a lower-case DOI",
            value="10.1000/a\x1cb",
        ),
        refusal("optional member missing", [*A, "paper", "doi"], "is missing", remove=True),
        refusal(
            "n_analysed at 2^53",
            [*A, "outcomes", 0, "n_analysed"],
            "is out of range",
            value=2**53,
        ),
        refusal(
            "step outcomes with an outcome",
            [*R1, "steps", 1, "outcome"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 1],
            value=0,
        ),
        refusal(
            "step domain without a domain",
            [*R1, "steps", 3, "domain"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 3],
            value=None,
        ),
        refusal(
            "step escalation without an outcome",
            [*R1, "steps", 7, "outcome"],
            "is not a valid step (kind, domain, outcome)",
            at=[*R1, "steps", 7],
            value=None,
        ),
        refusal(
            "overall outcome past outcomes",
            [*V1, "overalls", 0, "outcome"],
            "is not an index into outcomes",
            value=5,
        ),
        *result_refusals(),
    ]


#: The reasons a result or a status is refused for (#894).
LEVEL = "is not above 0 and below 1"
RANGE = "is out of range"
HTTP = "is not an HTTP status"
CORE = "has a result without its measure, scale or estimate"
RATIO = "is not above 0 on the ratio scale"
LOOK = "is retryable or has a status without an error"


def result_refusals() -> list[tuple[str, dict[str, Any], str]]:
    """What an outcome's result, a failure and a second look are held to (#894).

    The base's result is a risk ratio 0.7 (0.55 to 0.88) at 0.95 in 1,200.
    """
    confirmed = [*A, "outcomes", 0]
    proposed = [*R1, "steps", 1, "result", "outcomes", 0]
    look = [*R1, "steps", 6, "result", "d5", "measurements", 0, "second_look"]
    failure = [*R2, "steps", 2, "failure"]

    def looked(**members: Any) -> dict[str, Any]:
        return {"asked": True, "retryable": False, "error": None, "status": None} | members

    result = {
        "measure": "risk ratio",
        "scale": "ratio",
        "estimate": 0.7,
        "ci_low": 0.55,
        "ci_high": 0.88,
        "ci_level": 0.95,
        "n_analysed": 1200,
    }

    def alone(part: str) -> dict[str, Any]:
        """A confirmed outcome whose result is *part* and nothing else."""
        outcome = {"name": "All-cause mortality", "timepoint": "28 days"}
        return outcome | dict.fromkeys(result) | {part: result[part], "from_proposed": 0}

    return [
        *(
            refusal(f"{part} alone of a result", confirmed, CORE, value=alone(part))
            for part in result
        ),
        refusal("ci_level a percentage", [*confirmed, "ci_level"], LEVEL, value=95.0),
        refusal("ci_level 0", [*confirmed, "ci_level"], LEVEL, value=0),
        refusal("ci_level 1", [*confirmed, "ci_level"], LEVEL, value=1),
        refusal("proposed ci_level a percentage", [*proposed, "ci_level"], LEVEL, value=95),
        refusal("n_analysed 2^32", [*confirmed, "n_analysed"], RANGE, value=2**32),
        refusal("proposed n_analysed 2^32", [*proposed, "n_analysed"], RANGE, value=2**32),
        refusal("result without measure", [*confirmed, "measure"], CORE, at=confirmed, value=None),
        refusal("result without scale", [*confirmed, "scale"], CORE, at=confirmed, value=None),
        refusal(
            "result without estimate", [*confirmed, "estimate"], CORE, at=confirmed, value=None
        ),
        refusal(
            "proposed result without estimate",
            [*proposed, "estimate"],
            CORE,
            at=proposed,
            value=None,
        ),
        refusal(
            "ci_low without ci_high",
            [*confirmed, "ci_high"],
            "is given without ci_high",
            at=[*confirmed, "ci_low"],
            value=None,
        ),
        refusal(
            "ci_high without ci_low",
            [*confirmed, "ci_low"],
            "is given without ci_low",
            at=[*confirmed, "ci_high"],
            value=None,
        ),
        refusal("ratio estimate 0", [*confirmed, "estimate"], RATIO, value=0),
        refusal("ratio ci_low 0", [*confirmed, "ci_low"], RATIO, value=0),
        refusal("ratio ci_high below 0", [*confirmed, "ci_high"], RATIO, value=-1),
        refusal("ci_low above estimate", [*confirmed, "ci_low"], "is above estimate", value=0.71),
        refusal("ci_high below estimate", [*confirmed, "ci_high"], "is below estimate", value=0.69),
        refusal(
            "proposed ci_low above estimate",
            [*proposed, "ci_low"],
            "is above estimate",
            value=0.71,
        ),
        refusal(
            "result_error with a result",
            [*proposed, "result_error"],
            "is given with a result",
            value="estimate is text",
        ),
        refusal("failure status 99", [*failure, "status"], HTTP, value=99),
        refusal("failure status 600", [*failure, "status"], HTTP, value=600),
        refusal(
            "second look status 99",
            look,
            HTTP,
            at=[*look, "status"],
            value=looked(error="No answer.", status=99),
        ),
        refusal("second look retryable, no error", look, LOOK, value=looked(retryable=True)),
        refusal("second look status, no error", look, LOOK, value=looked(status=500)),
    ]


FORMAT_ONLY = '{"format": "bmlib.rob_appraisals", "format_version": %s}'
MINUS_ZERO = FORMAT_ONLY % "-0"
PAST_U64 = FORMAT_ONLY % "18446744073709551616"
BELOW_I64 = FORMAT_ONLY % "-9223372036854775809"
#: serde_json refuses arrays and objects nested this deep (the top level counts as 1).
NESTING_LIMIT = 128
RAW_REFUSALS: list[tuple[str, str, str]] = [
    ("not JSON", "this is not json", "file: is not JSON"),
    ("NaN literal", '{"format": NaN}', "file: is not JSON"),
    ("Infinity literal", '{"format": Infinity}', "file: is not JSON"),
    ("-Infinity literal", '{"format": -Infinity}', "file: is not JSON"),
    ("a list at the top", "[]", "file: is not an object"),
    ("minus zero is a float", MINUS_ZERO, "format_version: is not a whole number"),
    ("integer past u64 is a float", PAST_U64, "format_version: is not a whole number"),
    ("float past f64", '{"format": 1e999}', "file: is not JSON"),
    ("lone surrogate in text", '{"format": "\\ud800"}', "file: is not JSON"),
    ("lone surrogate in a key", '{"\\ud800": 1}', "file: is not JSON"),
    ("integer below i64 is a float", BELOW_I64, "format_version: is not a whole number"),
    (
        "nesting at the limit",
        "[" * (NESTING_LIMIT - 1) + '{"a": 1}' + "]" * (NESTING_LIMIT - 1),
        "file: is not JSON",
    ),
    # A member name given twice (#828).  Whatever is not JSON, in any copy, is
    # said first; then the name whose second copy comes first in the text.
    ("repeated field", '{"a": 1, "a": 1}', 'file: has a repeated field "a"'),
    (
        "repeated field, spelled with an escape",
        '{"a": 1, "\\u0061": 2}',
        'file: has a repeated field "a"',
    ),
    ("repeated field outside ASCII", '{"é": 1, "é": 2}', 'file: has a repeated field "é"'),
    (
        "repeated field named as a JSON string",
        '{"a\\"b": 1, "a\\"b": 2}',
        'file: has a repeated field "a\\"b"',
    ),
    (
        "repeated field in a list item",
        '{"a": [{"b": 1}, {"b": 1, "c": {"d": 1, "d": 2}}]}',
        'a[1].c: has a repeated field "d"',
    ),
    (
        "repeated field, the inner second copy comes first",
        '{"a": 1, "b": {"c": 1, "c": 2}, "a": 2}',
        'b: has a repeated field "c"',
    ),
    (
        "repeated field, the outer second copy comes first",
        '{"a": 1, "a": {"c": 1, "c": 2}}',
        'file: has a repeated field "a"',
    ),
    (
        "repeated field inside the copy that is not the last",
        '{"a": {"c": 1, "c": 2}, "a": 2}',
        'a: has a repeated field "c"',
    ),
    (
        "repeated field under an empty name",
        '{"": {"a": 1, "a": 2}}',
        'file: has a repeated field "a"',
    ),
    (
        "repeated field before text that is not JSON",
        '{"a": 1, "a": 2, "b": "\\ud800"}',
        "file: is not JSON",
    ),
    (
        "repeated field, lone surrogate in the first copy",
        '{"a": "\\ud800", "a": 1}',
        "file: is not JSON",
    ),
    (
        "repeated field, lone surrogate in a first copy's key",
        '{"a": {"\\ud800": 1}, "a": 1}',
        "file: is not JSON",
    ),
    (
        "repeated field, the first copy nested too deep",
        '{"a": ' + "[" * NESTING_LIMIT + "]" * NESTING_LIMIT + ', "a": 1}',
        "file: is not JSON",
    ),
    # What the walk must not get wrong (PR 832's review): which of two names is
    # named, what is no repeat, and that the repeat is said before the format.
    (
        "two repeated fields in one object",
        '{"a": 1, "b": 1, "b": 2, "a": 2}',
        'file: has a repeated field "b"',
    ),
    (
        "repeated field in a newer file",
        '{"format": "bmlib.rob_appraisals", "format_version": 2, "a": 1, "a": 2}',
        'file: has a repeated field "a"',
    ),
    (
        "repeated field in another format's file",
        '{"format": "other", "a": 1, "a": 2}',
        'file: has a repeated field "a"',
    ),
    ("names that differ in case are not a repeat", '{"a": 1, "A": 2}', "format: is missing"),
    (
        "a name an outer object gave is not a repeat",
        '{"a": 1, "b": {"a": 1}, "c": {"d": 1, "d": 2}}',
        'c: has a repeated field "d"',
    ),
    (
        "repeated field in a list at the top",
        '[{"a": 1, "a": 2}]',
        '[0]: has a repeated field "a"',
    ),
    (
        "repeated field with a control character",
        '{"a\\u0001": 1, "a\\u0001": 2}',
        'file: has a repeated field "a\\u0001"',
    ),
    (
        "repeated field below an empty name",
        '{"": {"a": {"b": 1, "b": 2}}}',
        'a: has a repeated field "b"',
    ),
    (
        "repeated field in a list in a list",
        '{"a": [[1, {"b": 1, "b": 2}]]}',
        'a[0][1]: has a repeated field "b"',
    ),
    (
        "repeated field at the deepest nesting",
        "[" * (NESTING_LIMIT - 2) + '{"a": 1, "a": 2}' + "]" * (NESTING_LIMIT - 2),
        "[0]" * (NESTING_LIMIT - 2) + ': has a repeated field "a"',
    ),
    # #984: a name in the message, the path's included, is cut and escaped.
    (
        "repeated field with a long name",
        '{"' + "n" * 81 + '": 1, "' + "n" * 81 + '": 2}',
        'file: has a repeated field "' + "n" * 80 + '…"',
    ),
    (
        "repeated field below a long name",
        '{"' + "n" * 81 + '": [{"' + "m" * 80 + '": {"a": 1, "a": 2}}]}',
        "n" * 80 + "…[0]." + "m" * 80 + ': has a repeated field "a"',
    ),
    (
        "repeated field below a name with line breaks",
        '{"x\\nfile: is fine": {"' + RAW_BREAKS + '": {"a": 1, "a": 2}}}',
        "x\\nfile: is fine." + RAW_BREAKS_SHOWN + ': has a repeated field "a"',
    ),
    (
        "repeated field below a name with a quote and a backslash",
        '{"a\\"b\\\\c": {"a": 1, "a": 2}}',
        'a\\"b\\\\c: has a repeated field "a"',
    ),
]


def repeated_consent(base: dict[str, Any]) -> tuple[str, str, str]:
    """Case 0 as text, its reviewer's consent giving ``name_included`` twice (#828)."""
    text = json.dumps(base, ensure_ascii=False)
    once = '"name_included": true'
    if text.count(once) != 1:
        raise AssertionError("case 0 no longer holds name_included once")
    return (
        "repeated field in a real file",
        text.replace(once, once + ', "name_included": false'),
        'reviewer.consent: has a repeated field "name_included"',
    )


def build_contract() -> dict[str, Any]:
    """Build the whole contract, checking each refusal changes its file."""
    cases = case_list()
    base = cases[0]["file"]
    refusals = []
    for name, change, error in build_refusals(base):
        wire = copy.deepcopy(base)
        apply_change(wire, change)
        if wire == base:
            raise AssertionError(f"{name} changed nothing")
        refusals.append({"name": name, "change": change, "error": error})
    names = [r["name"] for r in refusals]
    if len(set(names)) != len(names):
        raise AssertionError("two refusals share a name")
    raw = [
        {"name": n, "text": t, "error": e} for n, t, e in [*RAW_REFUSALS, repeated_consent(base)]
    ]
    return {"cases": cases, "refusals": refusals, "raw_refusals": raw}


def main() -> None:
    """Write the contract to the path given, or to the committed fixture."""
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    text = json.dumps(build_contract(), ensure_ascii=False, indent=1) + "\n"
    output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
