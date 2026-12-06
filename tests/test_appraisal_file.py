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

"""What the contract fixture cannot hold: raw bytes, and the writer's own checks."""

from __future__ import annotations

import copy
import inspect
import json
import pickle
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from bmlib.quality.appraisal_file import (
    MAX_APPRAISAL_FILE_BYTES,
    NESTING_LIMIT,
    AppraisalFileError,
    Consent,
    _object_pairs,
    _refuse_repeated,
    read_appraisal_file,
    write_appraisal_file,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "appraisal_file.json"
CASE: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"][0]["file"]


def _read() -> Any:
    return read_appraisal_file(json.dumps(CASE).encode()).file


def test_over_the_cap_is_refused() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(b" " * (MAX_APPRAISAL_FILE_BYTES + 1))
    assert str(e.value) == "file: is larger than 134217728 bytes"


def test_not_utf8_is_refused() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(b"\xff")
    assert str(e.value) == "file: is not UTF-8"


def test_writer_refuses_what_the_reader_refuses() -> None:
    file = _read()
    reviewer = replace(file.reviewer, consent=replace(file.reviewer.consent, name_included=False))
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, reviewer=reviewer))
    assert str(e.value) == "reviewer.name: must be text exactly when consent.name_included is true"


def test_writer_output_is_utf8_unescaped() -> None:
    file = _read()
    paper = replace(file.appraisals[0].paper, title="Lösung")
    out = write_appraisal_file(
        replace(file, appraisals=(replace(file.appraisals[0], paper=paper),))
    )
    assert "Lösung".encode() in out
    assert b"\\u00f6" not in out


def test_an_int_in_a_number_field_is_held_as_a_float() -> None:
    wire = json.loads(json.dumps(CASE))
    wire["appraisals"][0]["outcomes"][0]["estimate"] = 1
    outcome = read_appraisal_file(json.dumps(wire).encode()).file.appraisals[0].outcomes[0]
    assert outcome.estimate == 1.0
    assert isinstance(outcome.estimate, float)


def test_consent_version_below_one_is_refused() -> None:
    with pytest.raises(AppraisalFileError) as e:
        Consent.from_dict(
            {"version": 0, "given_at": "2026-12-01T09:00:00Z", "name_included": True}, "c"
        )
    assert str(e.value) == "c.version: is not a known version"


def _nested(depth: int) -> bytes:
    """Arrays nested so that the innermost object is at *depth* (the top level is 1)."""
    return b"[" * (depth - 1) + b'{"a": 1}' + b"]" * (depth - 1)


def test_nesting_one_short_of_the_limit_is_not_refused_as_json() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(_nested(127))
    assert str(e.value) == "file: is not an object"


def test_nesting_at_the_limit_is_refused_as_json() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(_nested(128))
    assert str(e.value) == "file: is not JSON"


def test_a_repeat_at_the_deepest_nesting_needs_none_of_the_callers_stack() -> None:
    """The walk for a repeated name does not recurse, so a deep caller gets the refusal.

    Called directly: on Python 3.11 ``json.loads`` itself spends the caller's
    stack on nesting, so the whole reader cannot be held to this.
    """
    deepest = NESTING_LIMIT - 2  # lists around the object, itself the deepest container allowed
    text = "[" * deepest + '{"a": 1, "a": 2}' + "]" * deepest
    wire = json.loads(text, object_pairs_hook=_object_pairs)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(len(inspect.stack(0)) + 40)
    try:
        with pytest.raises(AppraisalFileError) as e:
            _refuse_repeated(wire)
    finally:
        sys.setrecursionlimit(limit)
    assert str(e.value) == "[0]" * deepest + ': has a repeated field "a"'


def test_writer_refuses_nan_and_lone_surrogates_as_the_reader_would() -> None:
    file = _read()
    run = file.machine_runs[0]
    settings = replace(run.versions, ladder_settings={"x": float("nan")})
    bad_run = replace(run, versions=settings)
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, machine_runs=(bad_run, *file.machine_runs[1:])))
    assert str(e.value) == "file: is not JSON"
    appraisal = file.appraisals[0]
    paper = replace(appraisal.paper, title="\ud800")
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, appraisals=(replace(appraisal, paper=paper),)))
    assert str(e.value) == "file: is not JSON"


def test_writer_writes_a_num_as_a_float() -> None:
    file = _read()
    appraisal = file.appraisals[0]
    outcome = replace(appraisal.outcomes[0], estimate=1)
    out = write_appraisal_file(replace(file, appraisals=(replace(appraisal, outcomes=(outcome,)),)))
    assert json.loads(out)["appraisals"][0]["outcomes"][0]["estimate"] == 1.0
    assert b'"estimate": 1.0' in out


def test_writer_refuses_a_num_too_large_for_a_float_as_the_reader_would() -> None:
    file = _read()
    appraisal = file.appraisals[0]
    outcome = replace(appraisal.outcomes[0], estimate=10**400)
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, appraisals=(replace(appraisal, outcomes=(outcome,)),)))
    assert str(e.value) == "file: is not JSON"
    wire = json.loads(json.dumps(CASE))
    wire["appraisals"][0]["outcomes"][0]["estimate"] = 10**400
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(json.dumps(wire).encode())
    assert str(e.value) == "file: is not JSON"


def test_a_refusal_survives_pickle_and_copy() -> None:
    """A refusal raised in a worker process comes back whole (path and reason)."""
    error = AppraisalFileError("export.kind", "is not one of full, incremental")
    for back in (pickle.loads(pickle.dumps(error)), copy.copy(error)):
        assert (back.path, back.reason, str(back)) == (error.path, error.reason, str(error))
