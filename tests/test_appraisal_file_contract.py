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

"""The shared appraisal-file contract.

The same ``tests/fixtures/appraisal_file.json`` Rust's
``rust/bmlib/tests/appraisal_file_contract.rs`` asserts against: each case is
read and written back to itself, each refusal gives its exact message.  The
fixture is written by ``scripts/make_appraisal_file.py``, which must still
build it.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from bmlib.quality.appraisal_file import (
    AppraisalFileError,
    read_appraisal_file,
    write_appraisal_file,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "appraisal_file.json"
CONTRACT: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
_SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "make_appraisal_file.py"


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("bmlib_make_appraisal_file", _SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    make = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = make
    spec.loader.exec_module(make)
    return make


apply_change = _generator().apply_change


def test_the_fixture_is_what_the_script_builds() -> None:
    """Byte for byte, as the script's ``main`` writes it: Rust reads the committed bytes."""
    built = json.dumps(_generator().build_contract(), ensure_ascii=False, indent=1) + "\n"
    assert built == FIXTURE.read_text(encoding="utf-8")


@pytest.mark.parametrize("case", CONTRACT["cases"], ids=lambda c: c["name"])
def test_case_reads_and_writes_back(case: dict[str, Any]) -> None:
    read = read_appraisal_file(json.dumps(case["file"]).encode())
    assert read.rules_not_checked == case["rules_not_checked"]
    assert json.loads(write_appraisal_file(read.file)) == case["file"]


@pytest.mark.parametrize("refusal", CONTRACT["refusals"], ids=lambda r: r["name"])
def test_refusal(refusal: dict[str, Any]) -> None:
    wire = copy.deepcopy(CONTRACT["cases"][0]["file"])
    apply_change(wire, refusal["change"])
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(json.dumps(wire, ensure_ascii=False).encode())
    assert str(e.value) == refusal["error"]


@pytest.mark.parametrize("raw", CONTRACT["raw_refusals"], ids=lambda r: r["name"])
def test_raw_refusal(raw: dict[str, Any]) -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(raw["text"].encode())
    assert str(e.value) == raw["error"]
