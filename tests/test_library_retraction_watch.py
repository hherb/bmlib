"""The Retraction Watch export's folder in a library.

Asserts against ``tests/fixtures/library_retraction_watch.json``, the file Rust's
``rust/bmlib/tests/library_retraction_watch.rs`` asserts against.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bmlib.library import (
    BadName,
    RecordProblem,
    export_name,
    parse_export_name,
    parse_export_record,
    render_export_record,
)

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "library_retraction_watch.json").read_text(
        encoding="utf-8"
    )
)


def _cases(section: str) -> list[Any]:
    """The cases of one section, each named by its ``name``."""
    return [pytest.param(c, id=c["name"]) for c in _FIXTURE[section]]


@pytest.mark.parametrize("case", _cases("export_names"))
def test_export_names_match_the_fixture(case: dict[str, Any]) -> None:
    if case["expect"] == "bad_name":
        with pytest.raises(BadName):
            export_name(case["downloaded_on"], case["sha256"])
    else:
        assert export_name(case["downloaded_on"], case["sha256"]) == case["expect"]


@pytest.mark.parametrize("case", _cases("parse_export_names"))
def test_parse_export_names_match_the_fixture(case: dict[str, Any]) -> None:
    want = tuple(case["parse"]) if case["parse"] is not None else None
    assert parse_export_name(case["file"]) == want


@pytest.mark.parametrize("case", _cases("export_records"))
def test_export_records_match_the_fixture(case: dict[str, Any]) -> None:
    expect = case["expect"]
    if expect == "ok":
        assert render_export_record(parse_export_record(case["text"])) == case["rendered"]
        return
    with pytest.raises(RecordProblem) as caught:
        parse_export_record(case["text"])
    if expect == "unreadable":
        assert caught.value.kind == "unreadable"
    else:
        assert (caught.value.kind, caught.value.version) == ("newer", expect["newer"])
