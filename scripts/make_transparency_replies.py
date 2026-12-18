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

"""Write ``tests/fixtures/transparency_replies.json`` from the Python reader.

The shared contract Python and Rust both assert against: for each reply, the
statements asked, and either the reading or the message it is refused with.
The prompts are under a top-level ``"prompts"`` key.

    python scripts/make_transparency_replies.py [tests/fixtures/transparency_replies.json]

``tests/test_transparency_replies_contract.py`` checks that this script still
builds the committed fixture, so add a case here and re-run it.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

from bmlib.quality.transparency_agent import (
    EMPTY_DIGEST_EXPLANATION,
    STATEMENT_DEFINITIONS,
    TRANSPARENCY_CONDENSE_QUERY,
    TRANSPARENCY_PROMPT_VERSION,
    TRANSPARENCY_SYSTEM_PROMPT,
    TRANSPARENCY_TASK_PROMPT,
    _nothing_found_reply,
)
from bmlib.quality.transparency_models import (
    ALL_STATEMENTS,
    Statement,
    read_transparency_reply,
)

DEFAULT_OUTPUT = Path(__file__).resolve().parent.parent / "tests/fixtures/transparency_replies.json"

FUNDING = "This study was funded by Pfizer Inc. and the University of Leeds."
COI = "Dr Smith reports consulting fees from Acme Pharma."
DATA = "The data are available on request from the corresponding author."
CONTRIB = "AB designed the study and CD analysed the data."
REGISTRATION = "The trial was registered as NCT01234567 before enrolment."
# The leading é (2 bytes in UTF-8, 1 code point) tells code-point offsets from byte offsets;
# it is in the BMP, so it cannot tell them from UTF-16 ones.
TEXT = "é " + " ".join([FUNDING, COI, DATA, CONTRIB, REGISTRATION])
MIN_SIMILARITY = 0.9

_QUOTES = {
    "funding": FUNDING,
    "conflicts_of_interest": COI,
    "data_availability": DATA,
    "author_contributions": CONTRIB,
    "registration": REGISTRATION,
}


def _entry(statement: str, **overrides: Any) -> dict[str, Any]:
    """A backed ``reported`` entry for *statement*, with fields overridden."""
    value: dict[str, Any] = {
        "statement": statement,
        "judgement": "reported",
        "explanation": "Stated in the paper.",
        "quotes": [_QUOTES[statement]],
        "data_level": None,
    }
    value.update(overrides)
    return value


def _reply(statements: list[Any] | None = None, **facts: Any) -> dict[str, Any]:
    """A reply of all five backed statements unless *statements* is given."""
    if statements is None:
        statements = [_entry(s.value) for s in ALL_STATEMENTS]
    return {"statements": statements, **facts}


def _only(statement: str, **overrides: Any) -> list[Any]:
    """A statements list holding one entry."""
    return [_entry(statement, **overrides)]


ALL = [s.value for s in ALL_STATEMENTS]
REG = ["registration"]
COI_ONLY = ["conflicts_of_interest"]

# (name, asked, reply, warnings); the expected side is whatever the reader makes of it.
CASES: list[tuple[str, list[str], Any, int]] = [
    ("whole", ALL, _reply(), 0),
    ("unbacked", ["funding"], _reply(_only("funding", quotes=["Money came from somewhere."])), 0),
    (
        "na_outside_registration",
        ["funding"],
        _reply(_only("funding", judgement="not_applicable")),
        0,
    ),
    (
        "na_registration_unquoted",
        REG,
        _reply(_only("registration", judgement="not_applicable", quotes=[])),
        0,
    ),
    ("na_registration_quoted", REG, _reply(_only("registration", judgement="not_applicable")), 0),
    (
        "refused_id",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {"id": "NCT01234567", "quotes": [REGISTRATION]},
                {"id": "NCT123", "quotes": [REGISTRATION]},
            ],
        ),
        0,
    ),
    (
        # #872: the same ID, in the same or another spelling, is one entry, its quotes added.
        "folded_ids",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {"id": "NCT01234567", "quotes": [REGISTRATION]},
                {"id": "ACTRN12620000034932p", "quotes": []},
                {"id": "NCT01234567", "quotes": [REGISTRATION, "Registered on ClinicalTrials."]},
                {"id": "ACTRN12620000034932", "quotes": ["The ANZCTR number is given."]},
                {"id": "osf.io/abc12", "quotes": None},
                {"id": " OSF.IO/ABC12 ", "quotes": 5},
            ],
        ),
        0,
    ),
    (
        # #872: every result of the later spelling is added, in naming order; an unbacked
        # first spelling gains the later one's citation.
        "folded_results",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {
                    "id": "NCT01234567",
                    "quotes": [
                        REGISTRATION,
                        "Not in the paper at all.",
                        "The trial was registered as NCT01234568 before enrolment.",
                        7,
                    ],
                },
                {
                    "id": "NCT01234567",
                    "quotes": [
                        CONTRIB,
                        "Also not in the paper.",
                        "The trial was registered as NCT01234569 before enrolment.",
                        "",
                    ],
                },
                {"id": "ACTRN12620000034932", "quotes": []},
                {"id": "ACTRN12620000034932p", "quotes": [REGISTRATION]},
            ],
        ),
        0,
    ),
    (
        # #872: a PROSPERO or EudraCT word folds in either order; other IDs do not.
        # #871: so does an EU CT number's fourth group (`-01` into the first ID).
        "folded_prefix_words",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {"id": i, "quotes": []}
                for i in [
                    "2004-000123-12",
                    "EudraCT 2004-000123-12",
                    "PROSPERO CRD42020123456",
                    "CRD42020123456",
                    "NCT01234568",
                    "2004-000123-12-01",
                ]
            ],
        ),
        0,
    ),
    (
        # #872: a refused ID is never folded, into an accepted one or another refused one.
        "refused_not_folded",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {"id": i, "quotes": []} for i in ["NCT01234567", "NCT0123 4567", "NCT123", "NCT123"]
            ],
        ),
        0,
    ),
    (
        # #876: an ID its located quote does not print is kept, and `id_in_quotes` says so;
        # one quote of several that prints it is enough.
        "id_not_in_its_quote",
        REG,
        _reply(
            _only("registration"),
            registry_ids=[
                {"id": "NCT01234567", "quotes": [CONTRIB, REGISTRATION]},
                {"id": "NCT07654321", "quotes": [REGISTRATION]},
                {"id": "ISRCTN12345678", "quotes": ["Registered as ISRCTN12345678."]},
            ],
        ),
        0,
    ),
    (
        "industry_funder",
        ["funding"],
        _reply(
            _only("funding"),
            funders=[
                {"name": "Pfizer Inc.", "quotes": [FUNDING]},
                {"name": "University of Leeds", "quotes": [FUNDING]},
            ],
        ),
        0,
    ),
    (
        "unbacked_funder",
        ["funding"],
        _reply(
            _only("funding"), funders=[{"name": "Wellcome Trust", "quotes": ["Wellcome paid."]}]
        ),
        0,
    ),
    ("missing_statement", ["funding", "registration"], _reply(_only("funding")), 0),
    (
        "duplicate_statement",
        ["funding"],
        _reply([_entry("funding"), _entry("funding")]),
        0,
    ),
    (
        "reported_elsewhere",
        ["funding"],
        _reply(_only("funding", judgement="reported_elsewhere")),
        0,
    ),
    (
        "unknown_level",
        ["data_availability"],
        _reply(_only("data_availability", data_level="sometimes")),
        0,
    ),
    (
        "fact_not_asked",
        REG,
        _reply(_only("registration"), funders=[{"name": "Pfizer Inc.", "quotes": [FUNDING]}]),
        1,
    ),
    (
        "level_on_other_statement",
        ["funding"],
        _reply(_only("funding", data_level="open")),
        1,
    ),
    (
        "level_kept_when_unbacked",
        ["data_availability"],
        _reply(_only("data_availability", data_level="open", quotes=["Data are in a vault."])),
        0,
    ),
    (
        # #912: the conflicts reader, with an author and without, a quote found and one not.
        "conflicts",
        COI_ONLY,
        _reply(
            _only("conflicts_of_interest"),
            conflicts=[
                {"author": "Dr Smith", "declared": "consulting fees, Acme Pharma", "quotes": [COI]},
                {"author": None, "declared": "none", "quotes": ["No author has a conflict."]},
                {"declared": "shares", "quotes": None},
            ],
        ),
        0,
    ),
    (
        "conflict_without_declared",
        COI_ONLY,
        _reply(_only("conflicts_of_interest"), conflicts=[{"author": "Dr Smith", "quotes": [COI]}]),
        0,
    ),
    (
        "conflict_author_not_text",
        COI_ONLY,
        _reply(_only("conflicts_of_interest"), conflicts=[{"author": 5, "declared": "fees"}]),
        0,
    ),
    (
        "conflicts_not_asked",
        ["funding"],
        _reply(_only("funding"), conflicts=[{"author": None, "declared": "fees", "quotes": [COI]}]),
        1,
    ),
    # What a re-check answers when the condensation kept nothing (#909); each
    # language's agent test holds its reply to this case's reading.
    (
        "nothing_found",
        ["data_availability"],
        _nothing_found_reply([Statement("data_availability")]),
        0,
    ),
]


def build_contract() -> dict[str, Any]:
    """Build the whole contract from the Python implementation."""
    cases = []
    for name, asked, reply, warnings in CASES:
        case: dict[str, Any] = {
            "name": name,
            "asked": asked,
            "text": TEXT,
            "reply": reply,
            "warnings": warnings,
        }
        try:
            read = read_transparency_reply(
                reply, [Statement(a) for a in asked], TEXT, MIN_SIMILARITY
            )
            case["expected"] = read.to_dict()
            if read.registry_ids:
                case["ids_in_quotes"] = [r.id_in_quotes() for r in read.registry_ids]
        except ValueError as exc:
            case["error"] = str(exc)
        cases.append(case)
    prompts = {
        "prompt_version": TRANSPARENCY_PROMPT_VERSION,
        "system_prompt": TRANSPARENCY_SYSTEM_PROMPT,
        "task_prompt": TRANSPARENCY_TASK_PROMPT,
        "condense_query": TRANSPARENCY_CONDENSE_QUERY,
        "definitions": {s.value: STATEMENT_DEFINITIONS[s] for s in ALL_STATEMENTS},
        "condense_queries": {s.value: s.condense_query() for s in ALL_STATEMENTS},
        "empty_digest_explanation": EMPTY_DIGEST_EXPLANATION,
    }
    return {"min_similarity": MIN_SIMILARITY, "cases": cases, "prompts": prompts}


def main() -> None:
    """Write the contract to the path given, or to the committed fixture."""
    logging.disable(logging.WARNING)  # the cases log on purpose
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT
    text = json.dumps(build_contract(), ensure_ascii=False, indent=1) + "\n"
    output.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
