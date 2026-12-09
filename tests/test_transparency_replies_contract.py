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

"""The shared transparency-reply contract.

The same file Rust's ``rust/bmlib/tests/transparency_replies_contract.rs``
asserts against: for each reply, the statements asked, and either the reading
or the message it is refused with.  The fixture is written by
``scripts/make_transparency_replies.py``, which must still build it.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import sys
from pathlib import Path
from typing import Any

import pytest

from bmlib.quality.transparency_models import (
    Statement,
    TransparencyReply,
    read_transparency_reply,
)

FIXTURE = Path(__file__).parent / "fixtures" / "transparency_replies.json"
CONTRACT: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "make_transparency_replies.py"


def test_every_reply_reads_as_expected_or_is_refused_as_expected(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert CONTRACT["cases"]
    for case in CONTRACT["cases"]:
        asked = [Statement(a) for a in case["asked"]]
        args = (case["reply"], asked, case["text"], CONTRACT["min_similarity"])
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger="bmlib.quality.transparency_models"):
            if "error" in case:
                with pytest.raises(ValueError) as raised:
                    read_transparency_reply(*args)
                assert str(raised.value) == case["error"], case["name"]
            else:
                reply = read_transparency_reply(*args)
                assert reply.to_dict() == case["expected"], case["name"]
                assert TransparencyReply.from_dict(case["expected"]) == reply, case["name"]
        warned = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warned) == case["warnings"], case["name"]


def test_the_contract_covers_the_strict_evidence_rule() -> None:
    cases = {c["name"]: c for c in CONTRACT["cases"]}
    assert [s["statement"] for s in cases["whole"]["expected"]["statements"]] == [
        s.value for s in Statement
    ]
    unbacked = cases["unbacked"]["expected"]["statements"][0]
    assert (unbacked["judgement"], unbacked["unbacked"]) == ("not_reported", True)
    assert cases["na_outside_registration"]["expected"]["statements"][0]["unbacked"]
    assert cases["na_registration_unquoted"]["expected"]["statements"][0]["unbacked"]
    stands = cases["na_registration_quoted"]["expected"]["statements"][0]
    assert (stands["judgement"], stands["unbacked"]) == ("not_applicable", False)
    assert cases["refused_id"]["expected"]["refused_ids"] == ["NCT123"]
    assert [f["industry"] for f in cases["industry_funder"]["expected"]["funders"]] == [True, False]
    assert cases["fact_not_asked"]["expected"]["funders"] == []
    kept = cases["level_kept_when_unbacked"]["expected"]["statements"][0]
    assert (kept["data_level"], kept["judgement"]) == ("open", "not_reported")


def test_the_generator_still_builds_the_fixture() -> None:
    """A case edited into the JSON by hand, not into the script, is lost on regeneration."""
    spec = importlib.util.spec_from_file_location("bmlib_make_transparency_replies", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    make = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = make
    spec.loader.exec_module(make)
    expected = json.dumps(make.build_contract(), ensure_ascii=False, indent=1) + "\n"
    assert make.build_contract() == CONTRACT
    assert FIXTURE.read_text(encoding="utf-8") == expected
