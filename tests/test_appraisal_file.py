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
import time
import tracemalloc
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


@pytest.mark.parametrize(
    ("data", "detail"),
    [
        (b"\xff", "byte 0"),
        (b'{"a": "\xc3\xa9\xff"}', "byte 9"),
        (b'{"a": "\xc3', "byte 7"),
        (b"\xed\xa0\x80", "byte 0"),  # an encoded surrogate
        (b"\xc0\x80", "byte 0"),  # an overlong encoding
    ],
)
def test_not_utf8_says_at_which_byte(data: bytes, detail: str) -> None:
    """The first byte that is not UTF-8, counted from 0, as Rust's ``valid_up_to`` (#830)."""
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(data)
    assert (str(e.value), e.value.detail) == ("file: is not UTF-8", detail)


def test_not_json_says_where_and_keeps_it_out_of_the_message() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(b'{\n  "a": }')
    assert (str(e.value), e.value.detail) == ("file: is not JSON", "line 2, column 8")


@pytest.mark.parametrize("text", [b'{"a": NaN}', b'{"a": 1e999}', b'{"a": "\\ud800"}'])
def test_not_json_without_a_position_has_no_detail(text: bytes) -> None:
    """Refused by a hook or the walk after parsing: Python has no position for these."""
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(text)
    assert (str(e.value), e.value.detail) == ("file: is not JSON", None)


def test_a_refusal_of_a_field_has_no_detail() -> None:
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(b"[]")
    assert (str(e.value), e.value.detail) == ("file: is not an object", None)


def test_the_writer_writes_format_and_its_version_first() -> None:
    out = json.loads(write_appraisal_file(_read()))
    assert list(out)[:2] == ["format", "format_version"]
    assert (out["format"], out["format_version"]) == ("bmlib.rob_appraisals", 1)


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
    wire["appraisals"][0]["outcomes"][0]["ci_high"] = 1
    outcome = read_appraisal_file(json.dumps(wire).encode()).file.appraisals[0].outcomes[0]
    assert outcome.ci_high == 1.0
    assert isinstance(outcome.ci_high, float)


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
    assert (str(e.value), e.value.detail) == ("file: is not JSON", None)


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


def test_a_long_name_over_a_long_list_costs_no_copy_of_the_name_per_item() -> None:
    """The repeat walk joins a path only to refuse (#907): 20 MB of paths before."""
    name = "n" * 10_000
    wire = json.loads(
        json.dumps({name: [0] * 2_000})[:-2] + ', {"a": 1, "a": 2}]}',
        object_pairs_hook=_object_pairs,
    )
    tracemalloc.start()
    try:
        with pytest.raises(AppraisalFileError) as e:
            _refuse_repeated(wire)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert str(e.value) == f'{name[:80]}…[2000]: has a repeated field "a"'
    assert peak < 2_000_000


def _paired_file(n: int) -> bytes:
    """A file of *n* appraisals, each paired with its own run."""
    wire = copy.deepcopy(CASE)
    a0 = wire["appraisals"][0] | {"outcomes": [], "versions": [], "compared_run": None}
    r0 = wire["machine_runs"][0] | {"steps": []}
    a_uuid, r_uuid = "{:08x}-0000-4000-8000-00000000000a", "{:08x}-0000-4000-8000-00000000000c"
    wire["appraisals"] = [
        a0 | {"uuid": a_uuid.format(k), "paired_runs": [r_uuid.format(k)]} for k in range(n)
    ]
    wire["machine_runs"] = [
        r0 | {"uuid": r_uuid.format(k), "appraisal": a_uuid.format(k)} for k in range(n)
    ]
    return json.dumps(wire).encode()


def test_many_paired_records_are_read_in_linear_time() -> None:
    """Each run's pairing is looked up, not scanned (#907).

    Four times the records cost about four times the CPU; before #907 they
    cost about thirteen times.  A ratio, so coverage's tracing (which slows
    both reads alike) does not move it.
    """
    cpu: list[float] = []
    for n in (2_000, 8_000):
        data = _paired_file(n)
        start = time.process_time()
        read = read_appraisal_file(data)
        cpu.append(time.process_time() - start)
        assert len(read.file.machine_runs) == n
    assert cpu[1] / cpu[0] < 8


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
    outcome = replace(appraisal.outcomes[0], ci_high=1)
    out = write_appraisal_file(replace(file, appraisals=(replace(appraisal, outcomes=(outcome,)),)))
    assert json.loads(out)["appraisals"][0]["outcomes"][0]["ci_high"] == 1.0
    assert b'"ci_high": 1.0' in out


def test_writer_refuses_a_num_too_large_for_a_float_as_the_reader_would() -> None:
    file = _read()
    appraisal = file.appraisals[0]
    outcome = replace(appraisal.outcomes[0], estimate=10**400)
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, appraisals=(replace(appraisal, outcomes=(outcome,)),)))
    assert str(e.value) == "appraisals[0].outcomes[0].estimate: is not a number"
    wire = json.loads(json.dumps(CASE))
    wire["appraisals"][0]["outcomes"][0]["estimate"] = 10**400
    with pytest.raises(AppraisalFileError) as e:
        read_appraisal_file(json.dumps(wire).encode())
    assert str(e.value) == "file: is not JSON"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_writer_names_a_num_that_is_not_finite(bad: float) -> None:
    """The field, not ``file: is not JSON`` (#830), as Rust's writer says."""
    file = _read()
    run = file.machine_runs[0]
    quote = replace(run.steps[0].result.lost.quotes[0], similarity=bad)
    lost = replace(run.steps[0].result.lost, quotes=(quote,))
    step = replace(run.steps[0], result=replace(run.steps[0].result, lost=lost))
    bad_run = replace(run, steps=(step, *run.steps[1:]))
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, machine_runs=(bad_run, *file.machine_runs[1:])))
    assert str(e.value) == "machine_runs[0].steps[0].result.quotes[0].similarity: is not a number"


def test_writer_refuses_a_mistyped_lost_as_not_json() -> None:
    """What ``to_dict`` cannot build is a refusal, never a bare ``TypeError``."""
    file = _read()
    run = file.machine_runs[0]
    step = replace(run.steps[0], result=replace(run.steps[0].result, lost=None))
    bad_run = replace(run, steps=(step, *run.steps[1:]))
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, machine_runs=(bad_run, *file.machine_runs[1:])))
    assert str(e.value) == "file: is not JSON"


def test_writer_checks_the_size_cap_before_the_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    """In the reader's order, as Rust's writer: the size, then the field."""
    file = _read()
    monkeypatch.setattr("bmlib.quality.appraisal_file.MAX_APPRAISAL_FILE_BYTES", 100)
    with pytest.raises(AppraisalFileError) as e:
        write_appraisal_file(replace(file, export=replace(file.export, uuid="nope")))
    assert str(e.value) == "file: is larger than 100 bytes"


def test_a_refusal_survives_pickle_and_copy() -> None:
    """A refusal raised in a worker process comes back whole (path, reason, detail)."""
    error = AppraisalFileError("file", "is not JSON", "line 1, column 2")
    for back in (pickle.loads(pickle.dumps(error)), copy.copy(error)):
        assert (back.path, back.reason, back.detail, str(back)) == (
            error.path,
            error.reason,
            error.detail,
            str(error),
        )


def test_the_status_range_is_the_models_own() -> None:
    """#894: the file refuses the statuses a stored failure refuses."""
    from bmlib.quality import _full_text_agent, appraisal_file

    assert (appraisal_file.MIN_HTTP_STATUS, appraisal_file.MAX_HTTP_STATUS) == (
        _full_text_agent.HTTP_STATUS_MIN,
        _full_text_agent.HTTP_STATUS_MAX,
    )


def _results(wire: Any) -> list[dict[str, Any]]:
    """Every outcome in *wire* that carries a result, confirmed or proposed."""
    found = []
    if isinstance(wire, dict):
        if wire.get("estimate") is not None and "ci_level" in wire:
            found.append(wire)
        for value in wire.values():
            found += _results(value)
    elif isinstance(wire, list):
        for value in wire:
            found += _results(value)
    return found


def test_every_result_a_case_holds_is_one_the_model_accepts() -> None:
    """#894: the fixture wrote ``ci_level`` 95.0, which ``ReportedResult`` refuses."""
    from bmlib.quality.evidence_ladder import EffectScale, ReportedResult

    cases = json.loads(FIXTURE.read_text(encoding="utf-8"))["cases"]
    results = [r for case in cases for r in _results(case["file"])]
    assert len(results) >= 10
    for r in results:
        ReportedResult(
            r["measure"],
            EffectScale(r["scale"]),
            r["estimate"],
            r["ci_low"],
            r["ci_high"],
            r["ci_level"],
            r["n_analysed"],
        ).validate()
