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
    RETRACTION_WATCH_DIR,
    BadName,
    DigestMismatch,
    ExportCopy,
    ExportProblem,
    ExportStore,
    Installation,
    LibraryError,
    NotDownloaded,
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


def _tree(root: Path) -> list[str]:
    """Every entry under *root*, relative, folders ending in ``/``, sorted."""
    return sorted(str(p.relative_to(root)) + ("/" if p.is_dir() else "") for p in root.rglob("*"))


def _problem(p: ExportProblem) -> dict[str, Any]:
    """A problem as the fixture writes it (an unreadable record's reason left out)."""
    out: dict[str, Any] = {"kind": p.kind}
    out.update({"file": p.file} if p.file is not None else {"name": p.name})
    if p.kind == "newer_record":
        out["version"] = p.version
    return out


def _as_set(values: list[dict[str, Any]]) -> list[str]:
    """The values sorted by their JSON text: an unordered comparison."""
    return sorted(json.dumps(v, sort_keys=True) for v in values)


def _error_name(err: LibraryError) -> str:
    """An error's name as the fixture writes it."""
    if isinstance(err, DigestMismatch):
        return "digest_mismatch"
    if isinstance(err, NotDownloaded):
        return "not_downloaded"
    raise AssertionError(f"unexpected error {err!r}")


def _copy_named(seen: dict[str, ExportCopy], name: str) -> ExportCopy:
    """The copy the runner has seen by *name*, or one made from the name alone."""
    if name in seen:
        return seen[name]
    parsed = parse_export_name(name)
    assert parsed is not None
    return ExportCopy(name, parsed[0], parsed[1], 0, False)


@pytest.mark.parametrize("case", _cases("scenarios"))
def test_scenarios_match_the_fixture(case: dict[str, Any], tmp_path: Path) -> None:
    store = ExportStore(tmp_path / RETRACTION_WATCH_DIR)
    seen: dict[str, ExportCopy] = {}
    for step in case["steps"]:
        want = step.get("expect")
        op = step["op"]
        if op == "save":
            copy = store.save(step["text"].encode(), step["downloaded_on"])
            assert copy.name == want
            seen[copy.name] = copy
        elif op == "record_use":
            who = Installation.new(step["app"], step["id"], "Test Mac")
            copy = _copy_named(seen, step["copy"])
            if want and "error" in want:
                with pytest.raises(LibraryError) as caught:
                    store.record_use(who, copy, step["sha256"])
                assert _error_name(caught.value) == want["error"]
            else:
                store.record_use(who, copy, step["sha256"])
        elif op == "remove_unused":
            got = store.remove_unused(_copy_named(seen, step["keep"]))
            assert list(got.removed) == want["removed"]
            assert (got.withheld is not None) == want["withheld"]
            assert not got.failed
        elif op == "list":
            listed = store.list()
            assert [c.name for c in listed.copies] == want["copies"]
            assert [c.name for c in listed.copies if c.not_downloaded] == want["not_downloaded"]
            got_records = [f"{r.installation.app}-{r.installation.id}" for r in listed.records]
            assert got_records == want["records"]
            assert _as_set([_problem(p) for p in listed.problems]) == _as_set(want["problems"])
            seen.update({c.name: c for c in listed.copies})
        elif op == "read":
            copy = _copy_named(seen, step["copy"])
            if "error" in want:
                with pytest.raises(LibraryError) as caught:
                    store.read(copy)
                assert _error_name(caught.value) == want["error"]
            else:
                assert store.read(copy).sha256 == want["sha256"]
        elif op == "write_raw":
            path = store.dir / step["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(step["text"], encoding="utf-8")
        else:
            raise AssertionError(f"unknown op {op}")
    if "paths" in case:
        assert _tree(tmp_path) == case["paths"]
    for rel, want_record in case.get("records", {}).items():
        got_record = json.loads((tmp_path / rel).read_text(encoding="utf-8"))
        del got_record["recorded_at"]
        assert got_record == want_record
