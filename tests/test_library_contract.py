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

"""The shared library-module contract: canonical identifiers, installations and folder names.

Asserts against ``tests/fixtures/library_cases.json``, the file Rust's
``rust/bmlib/tests/library_contract.rs`` asserts against.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import shutil
import signal
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from bmlib.library import (
    CORRUPT_SUFFIX,
    MAX_FOLDER_NAME_BYTES,
    MAX_RECORD_PROBE_BYTES,
    BadIdentifier,
    BadInstallation,
    BadName,
    DigestMismatch,
    FileClash,
    FileRef,
    ForeignJats,
    Installation,
    Io,
    Library,
    LibraryError,
    Missing,
    NewerLibrary,
    NewerRecord,
    NotALibrary,
    NotDownloaded,
    PaperIds,
    PaperInfo,
    Problem,
    RecordProblem,
    SourceKind,
    Unreachable,
    canonical_ids,
    find,
    find_digest,
    find_library_in,
    folder_name,
    folder_name_numbered,
    group,
    open_library,
    open_library_in,
    parse_record,
    render_record,
    sha256_hex,
)

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "library_cases.json").read_text(encoding="utf-8")
)


def _cases(section: str) -> list[Any]:
    return [pytest.param(c, id=c["name"]) for c in _FIXTURE[section]]


@pytest.mark.parametrize("case", _cases("canonical_ids"))
def test_canonical_ids(case: dict[str, Any]) -> None:
    args = (case.get("pmid"), case.get("doi"), case.get("pmcid"))
    if "error" in case:
        with pytest.raises(BadIdentifier) as err:
            canonical_ids(*args)
        assert err.value.field == case["error"]
    else:
        assert canonical_ids(*args) == PaperIds(**case["expect"])


@pytest.mark.parametrize("case", _cases("installations"))
def test_installations(case: dict[str, Any]) -> None:
    if "error" in case:
        with pytest.raises(BadInstallation) as err:
            Installation.new(case["app"], case["id"], case["label"])
        assert err.value.field == case["error"]
    else:
        inst = Installation.new(case["app"], case["id"], case["label"])
        assert inst.record_file_name() == case["expect"]


def _info(case: dict[str, Any]) -> PaperInfo:
    return PaperInfo(
        ids=PaperIds(pmid=case["pmid"], doi=case["doi"], pmcid=case["pmcid"]),
        title=case["title"],
        year=case["year"],
        first_author=case["first_author"],
    )


def _name(case: dict[str, Any]) -> str:
    """The case's name: numbered when it has an ``n``, else the plain one."""
    if "n" in case:
        return folder_name_numbered(_info(case), case["n"])
    return folder_name(_info(case))


@pytest.mark.parametrize("case", _cases("folder_names"))
def test_folder_names(case: dict[str, Any]) -> None:
    assert _name(case) == case["expect"]


@pytest.mark.parametrize("case", _cases("folder_names"))
def test_folder_name_is_at_most_150_bytes(case: dict[str, Any]) -> None:
    assert MAX_FOLDER_NAME_BYTES == 150
    assert len(_name(case).encode("utf-8")) <= MAX_FOLDER_NAME_BYTES


def test_source_kinds_round_trip() -> None:
    for kind, name, ext in [
        (SourceKind.PDF, "pdf", "pdf"),
        (SourceKind.JATS, "jats", "xml"),
        (SourceKind.HTML, "html", "html"),
        (SourceKind.MARKDOWN, "markdown", "md"),
        (SourceKind.TEXT, "text", "txt"),
    ]:
        assert kind.value == name
        assert kind.extension() == ext
        assert SourceKind.parse(name) is kind
    assert SourceKind.parse("PDF") is None
    assert CORRUPT_SUFFIX == ".corrupt"


def test_merging_fills_gaps_and_names_conflicts() -> None:
    a = canonical_ids("1", None, "PMC5")
    b = canonical_ids("2", "10.1/x", "5")
    assert a.shares_any(b)
    merged, conflicts = a.merged(b)
    assert (merged.pmid, merged.doi) == ("1", "10.1/x")
    assert conflicts == ["pmid"]
    assert not a.shares_any(PaperIds())
    assert PaperIds().is_empty()


@pytest.mark.parametrize("case", _cases("records"))
def test_records(case: dict[str, Any]) -> None:
    if case["expect"] == "ok":
        rec = parse_record(case["text"])
        assert len(rec.files) == case["files"]
        # The same bytes Rust renders: the fixture holds the expected text.
        assert render_record(rec) == case["rendered"]
        assert parse_record(render_record(rec)) == rec
        return
    with pytest.raises(RecordProblem) as err:
        parse_record(case["text"])
    assert err.value.kind == case["expect"]
    if case["expect"] == "newer":
        assert err.value.version == case["version"]
    else:
        assert err.value.reason


def test_a_record_nested_past_the_stack_is_unreadable() -> None:
    # #758: Python's decoder raised RecursionError, which escaped a scan; Rust's
    # serde_json refuses it at 128 levels, as the fixture's records cases do.
    with pytest.raises(RecordProblem) as err:
        parse_record("[" * 100_000 + "]" * 100_000)
    assert err.value.kind == "unreadable"
    assert err.value.reason.startswith("not JSON: nested too deeply to decode")


@pytest.mark.parametrize("case", _cases("open"))
def test_open(case: dict[str, Any], tmp_path: Path) -> None:
    root = tmp_path / "root"
    if case["entries"] is not None:
        root.mkdir()
        for e in case["entries"]:
            if "dir" in e:
                (root / e["dir"]).mkdir()
            else:
                (root / e["file"]).write_text(e["text"], encoding="utf-8")
    expect = case["expect"]
    if expect in ("created", "opened"):
        lib = open_library(root)
        assert lib.root == root
        assert (root / "papers").is_dir()
        if "marker" in case:
            assert (root / "bmlib-library.json").read_text(encoding="utf-8") == case["marker"]
        return
    kinds: dict[str, type[LibraryError]] = {
        "newer": NewerLibrary,
        "not_a_library": NotALibrary,
        "unreachable": Unreachable,
    }
    with pytest.raises(kinds[expect]) as err:
        open_library(root)
    if expect == "newer":
        assert err.value.version == case["version"]  # type: ignore[attr-defined]


_OPEN_IN_ERRORS: dict[str, type[LibraryError]] = {
    "newer": NewerLibrary,
    "not_a_library": NotALibrary,
    "unreachable": Unreachable,
    "io": Io,
}


@pytest.mark.parametrize("case", _cases("open_in"))
def test_open_in(case: dict[str, Any], tmp_path: Path) -> None:
    root = tmp_path / "root"
    if case["entries"] is not None:
        root.mkdir()
        for e in case["entries"]:
            if "dir" in e:
                (root / e["dir"]).mkdir(parents=True, exist_ok=True)
            else:
                (root / e["file"]).parent.mkdir(parents=True, exist_ok=True)
                (root / e["file"]).write_text(e["text"], encoding="utf-8")
    picked = root / case["picked"]
    want = case["expect"]
    assert set(want) <= {"library", "made", "error", "reason", "version", "at"}
    made: bool | None = None
    try:
        if case["op"] == "open_in":
            chosen = open_library_in(picked)
            lib, made = chosen.library, chosen.made
        else:
            assert case["op"] == "find_in"
            lib = find_library_in(picked)
    except LibraryError as err:
        assert type(err) is _OPEN_IN_ERRORS[want["error"]], err
        if "reason" in want:
            assert err.reason == want["reason"]  # type: ignore[attr-defined]
        if "version" in want:
            assert err.version == want["version"]  # type: ignore[attr-defined]
        if "at" in want:
            assert err.path == root / want["at"]  # type: ignore[attr-defined]
    else:
        assert "error" not in want, lib.root
        assert lib.root == root / want["library"]
        assert made == want.get("made")
    # What the call left on disk: a refusal and find_library_in make nothing.
    if "after" in case:
        assert _tree(root) == case["after"]


@pytest.mark.parametrize(("extra", "refused"), [(0, True), (1, False)])
def test_a_file_too_large_to_be_a_record_is_not_read(
    extra: int, refused: bool, tmp_path: Path
) -> None:
    # At the limit the record is read, and the folder is a paper's. One byte more and it is
    # some app's large file: not read, so no evidence.
    text = '{"format": "bmlib-library-record", "version": 1}'
    (tmp_path / "records").mkdir()
    (tmp_path / "records" / "big.json").write_text(
        text.ljust(MAX_RECORD_PROBE_BYTES + extra), encoding="utf-8"
    )
    if refused:
        with pytest.raises(NotALibrary):
            open_library_in(tmp_path)
    else:
        assert open_library_in(tmp_path).made


@pytest.mark.skipif(os.name == "nt", reason="a symbolic link needs a privilege on Windows")
def test_a_link_into_a_library_is_refused(tmp_path: Path) -> None:
    (tmp_path / "lib").mkdir()
    library = open_library(tmp_path / "lib")
    link = tmp_path / "link"
    link.symlink_to(library.root / "papers", target_is_directory=True)
    with pytest.raises(NotALibrary):
        open_library_in(link)
    # Nothing is made through the link.
    assert _tree(tmp_path / "lib") == ["bmlib-library.json", "papers/"]


@pytest.mark.parametrize("version", [1, 99])
def test_a_marker_published_by_another_opener_decides(
    version: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The marker's FileClash never reaches the caller: the other opener's marker is read.
    from bmlib.library import library as opening

    real = opening.write_once

    def race(path: Path, data: bytes, sha256: str) -> object:
        path.write_text(json.dumps({"format": "bmlib-library", "version": version}), "utf-8")
        return real(path, data, sha256)

    monkeypatch.setattr(opening, "write_once", race)
    root = tmp_path / "root"
    root.mkdir()
    if version == 1:
        assert open_library(root).root == root
    else:
        with pytest.raises(NewerLibrary):
            open_library(root)


_SAMPLE = Path(__file__).parent / "fixtures" / "library" / "sample"


@pytest.fixture
def sample(tmp_path: Path) -> Library:
    """The sample library copied to a temporary directory, so nothing writes into the fixture."""
    root = tmp_path / "sample"
    shutil.copytree(_SAMPLE, root)
    return open_library(root)


def test_scan_matches_the_fixture(sample: Library) -> None:
    scan = sample.scan()
    want = _FIXTURE["scan"][0]["expect"]
    got_folders = [
        {
            "folder": f.folder,
            "ids": {"pmid": f.ids().pmid, "doi": f.ids().doi, "pmcid": f.ids().pmcid},
            "records": [
                {
                    "app": r.installation.app,
                    "id": r.installation.id,
                    "files": [e.name for e in r.files],
                }
                for r in f.records
            ],
            "files_on_disk": list(f.files_on_disk),
            "used_by": {
                e.sha256: [f"{i.app}-{i.id}" for i in f.used_by(e.sha256)]
                for r in f.records
                for e in r.files
            },
        }
        for f in scan.folders
    ]
    assert got_folders == want["folders"]
    got_problems = []
    for p in scan.problems:
        d: dict[str, Any] = {"kind": p.kind}
        for key in ("folder", "file", "name", "field"):
            if getattr(p, key) is not None:
                d[key] = getattr(p, key)
        if p.kind == "newer_record":
            d["version"] = p.version
        else:
            assert p.version is None
        if p.kind == "unreadable_record":
            assert p.reason
        got_problems.append(d)
    assert got_problems == want["problems"]


@pytest.mark.parametrize("case", _cases("find"))
def test_find_matches_the_fixture(case: dict[str, Any], sample: Library) -> None:
    ids = canonical_ids(case.get("pmid"), case.get("doi"), case.get("pmcid"))
    hits = find(sample.scan(), ids)
    assert [h.folder for h in hits] == case["expect"]


@pytest.mark.parametrize("case", _cases("find_digest"))
def test_find_digest_matches_the_fixture(case: dict[str, Any], sample: Library) -> None:
    got = find_digest(sample.scan(), case["sha256"])
    want = case["expect"]
    if want is None:
        assert got is None
    else:
        assert got == FileRef(
            want["folder"], want["name"], case["sha256"], SourceKind(want["kind"])
        )


@pytest.mark.parametrize("case", _cases("group"))
def test_group_matches_the_fixture(case: dict[str, Any], sample: Library) -> None:
    assert group(sample.scan()) == case["expect"]


@pytest.mark.parametrize("case", _cases("read"))
def test_read_matches_the_fixture(case: dict[str, Any], sample: Library) -> None:
    f = case["file"]
    ref = FileRef(f["folder"], f["name"], f["sha256"], SourceKind(f["kind"]))
    expect = case["expect"]
    if expect == "ok":
        assert sha256_hex(sample.read(ref)) == case["bytes_sha256"]
        return
    kinds: dict[str, type[LibraryError]] = {
        "digest_mismatch": DigestMismatch,
        "not_downloaded": NotDownloaded,
        "missing": Missing,
        "bad_name": BadName,
    }
    with pytest.raises(kinds[expect]) as err:
        sample.read(ref)
    if expect == "digest_mismatch":
        assert err.value.expected == case["expected"]  # type: ignore[attr-defined]
        assert err.value.found == case["found"]  # type: ignore[attr-defined]


def test_scan_never_writes_into_the_library(sample: Library) -> None:
    before = sorted(str(p) for p in sample.root.rglob("*"))
    sample.scan()
    assert sorted(str(p) for p in sample.root.rglob("*")) == before


_SAVED_AT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def _tree(root: Path) -> list[str]:
    """Every file and folder under *root* (folders with a trailing slash), sorted."""
    return sorted(
        p.relative_to(root).as_posix() + ("/" if p.is_dir() else "") for p in root.rglob("*")
    )


def _paper_info(p: dict[str, Any]) -> PaperInfo:
    return PaperInfo(
        canonical_ids(p.get("pmid"), p.get("doi"), p.get("pmcid")),
        p.get("title"),
        p.get("year"),
        p.get("first_author"),
    )


_STEP_ERRORS: dict[str, tuple[type[LibraryError], tuple[str, ...]]] = {
    "foreign_jats": (ForeignJats, ("folder", "name", "field", "theirs", "ours")),
    "file_clash": (FileClash, ("folder", "name")),
    "bad_name": (BadName, ("name",)),
    "newer_record": (NewerRecord, ("folder", "file", "version")),
}


def _refused(step: dict[str, Any], call: Callable[[], object], root: Path) -> object:
    """*call*'s result, or, when *step* expects an error, the check that it raises that one.

    An ``io`` error names its ``path`` relative to the library *root*; its reason is the
    system's or the library's wording and is not compared.
    """
    want = step.get("expect")
    if not isinstance(want, dict):
        return call()
    if want["error"] == "io":
        with pytest.raises(Io) as io_err:
            call()
        assert io_err.value.path.relative_to(root).as_posix() == want["path"]
        assert set(want) == {"error", "path"}
        return None
    kind, fields = _STEP_ERRORS[want["error"]]
    with pytest.raises(kind) as err:
        call()
    assert {k: getattr(err.value, k) for k in fields} == {k: want[k] for k in fields}
    assert set(want) == {"error", *fields}
    return None


def _problem(p: Problem) -> dict[str, Any]:
    """A scan problem as the fixture writes it: every field it uses, read from the dataclass."""
    got = {f.name: getattr(p, f.name) for f in dataclasses.fields(p)}
    return {k: v for k, v in got.items() if v is not None}


@pytest.mark.parametrize("case", _cases("save_scenarios"))
def test_save_scenarios_match_the_fixture(case: dict[str, Any], tmp_path: Path) -> None:
    (tmp_path / "lib").mkdir()
    lib = open_library(tmp_path / "lib")
    saved: list[FileRef | None] = []
    for step in case["steps"]:
        op = step["op"]
        saved.append(None)
        if op == "save":
            who = Installation.new(step["app"], step["id"], "Test Mac")
            got = _refused(
                step,
                lambda: lib.save(
                    who,
                    _paper_info(step["paper"]),
                    step["text"].encode(),
                    SourceKind(step["kind"]),
                    step["origin"],
                ),
                lib.root,
            )
            saved[-1] = got if isinstance(got, FileRef) else None
        elif op == "plant":
            (lib.root / step["path"]).parent.mkdir(parents=True, exist_ok=True)
            (lib.root / step["path"]).write_text(step["text"], encoding="utf-8")
        elif op == "scan":
            scan = lib.scan()
            assert [f.folder for f in scan.folders] == step["expect"]["folders"]
            assert [_problem(p) for p in scan.problems] == step["expect"]["problems"]
        elif op == "release":
            ref = saved[step["of"]]
            assert ref is not None
            lib.release(Installation.new(step["app"], step["id"], "Test Mac"), ref)
        elif op == "record_use":
            ref = saved[step["of"]]
            assert ref is not None
            who = Installation.new(step["app"], step["id"], "Test Mac")
            _refused(step, lambda: lib.record_use(who, _paper_info(step["paper"]), ref), lib.root)
        elif op == "remove_file":
            ref = saved[step["of"]]
            assert ref is not None
            if step.get("expect") == "missing":
                with pytest.raises(Missing):
                    lib.remove_file(ref)
            else:
                lib.remove_file(ref)
        elif op == "remove_folder":
            if step.get("expect") == "bad_name":
                with pytest.raises(BadName):
                    lib.remove_folder(step["folder"])
            elif step.get("expect") == "missing":
                with pytest.raises(Missing):
                    lib.remove_folder(step["folder"])
            else:
                lib.remove_folder(step["folder"])
        elif op == "read":
            ref = saved[step["of"]]
            assert ref is not None
            with pytest.raises(Missing):
                lib.read(ref)
        elif op == "used_by":
            ref = saved[step["of"]]
            assert ref is not None
            users = sorted(
                f"{i.app}-{i.id}"
                for f in lib.scan().folders
                if f.folder == ref.folder
                for i in f.used_by(ref.sha256)
            )
            assert users == step["expect"]
        elif op == "find_digest":
            ref = saved[step["of"]]
            assert ref is not None
            kind = None if step["kind"] is None else SourceKind(step["kind"])
            want = None if step["expect"] is None else saved[step["expect"]]
            assert find_digest(lib.scan(), ref.sha256, kind) == want
        else:
            raise AssertionError(op)
    want = case["expect"]
    assert _tree(lib.root) == want["paths"]
    for rel, record in want["records"].items():
        got = json.loads((lib.root / rel).read_text(encoding="utf-8"))
        for entry in got["files"]:
            assert _SAVED_AT.fullmatch(entry.pop("saved_at"))
        assert got == record, rel


def test_numbered_one_is_the_plain_name() -> None:
    info = _info(_FIXTURE["folder_names"][0])
    assert folder_name_numbered(info, 1) == folder_name(info)


@pytest.mark.parametrize("case", _cases("component"))
def test_component_matches_the_fixture(case: dict[str, Any], tmp_path: Path) -> None:
    # A folder the bad names could reach on Windows ("x." is x there, "..." is papers itself)
    # is planted; no bad name may remove or read anything.
    (tmp_path / "lib").mkdir()
    lib = open_library(tmp_path / "lib")
    (lib.root / "papers" / "x").mkdir()
    (lib.root / "papers" / "x" / "keep").write_text("planted", encoding="utf-8")
    before = _tree(lib.root)
    ref = FileRef(case["value"], "keep", sha256_hex(b"planted"), SourceKind.TEXT)
    want: type[LibraryError] = BadName if case["expect"] == "bad_name" else Missing
    with pytest.raises(want):
        lib.remove_folder(case["value"])
    with pytest.raises(want):
        lib.read(ref)
    assert _tree(lib.root) == before


def _outside(directory: Path) -> dict[str, bytes | None]:
    """Every entry under *directory* with its bytes (``None`` for a folder)."""
    return {
        p.relative_to(directory).as_posix(): None if p.is_dir() else p.read_bytes()
        for p in directory.rglob("*")
    }


@pytest.mark.skipif(
    sys.platform == "win32", reason="symbolic links need Developer Mode; there are no FIFOs"
)
@pytest.mark.parametrize("case", _cases("special_entries"))
def test_special_entries_match_the_fixture(case: dict[str, Any], tmp_path: Path) -> None:
    # One paper is saved, then one of its entries is replaced by a FIFO, or moved outside the
    # library and linked back to (same bytes, so only the link is refused, #761), or a link to
    # a folder outside (#778) or a real folder holding a file (#855) is planted at a name that
    # was free or in place of the entry (#857).
    (tmp_path / "lib").mkdir()
    lib = open_library(tmp_path / "lib")
    who = Installation.new("studyanalyzer", "aaaa", "Test Mac")
    paper = _paper_info(
        {"pmid": "111", "year": 2024, "first_author": "Smith", "title": "Metformin"}
    )
    ref = lib.save(who, paper, b"pdf bytes one", SourceKind.PDF, "unit test")
    outside = tmp_path / "outside"
    outside.mkdir()
    target = lib.root / case["replace"]
    if case["with"] in ("linked_folder", "linked_folder_instead"):
        if case["with"] == "linked_folder":
            assert not target.exists(), case["replace"]
        else:
            target.unlink()
        target.symlink_to(outside, target_is_directory=True)
    elif case["with"] in ("folder", "folder_instead"):
        if case["with"] == "folder":
            assert not target.exists(), case["replace"]
        else:
            target.unlink()
        target.mkdir()
        (target / "inner.json").write_bytes(b"{}")
    elif case["with"] == "several":
        # Five problems of four kinds, named so byte order is not the scan's order (#857).
        (target / "records" / "sub").mkdir()
        (target / ".notes.txt.0123456789abcdef0123456789abcdef.tmp").write_bytes(b"half")
        (target / "zz").mkdir()
        os.mkfifo(target / "yy")
        (target / "aa").write_bytes(b"mine")
    elif case["with"] in ("symlink", "dangling_symlink"):
        moved = outside / target.name
        target.rename(moved)
        target.symlink_to(moved, target_is_directory=moved.is_dir())
        if case["with"] == "dangling_symlink":
            shutil.rmtree(moved)
    elif case["with"] == "file":
        shutil.rmtree(target)
        target.write_bytes(b"not a folder")
    else:
        assert case["with"] == "fifo", case["with"]
        target.unlink()
        os.mkfifo(target)
    before = _outside(outside)
    op, want = case["op"], case["expect"]
    other = Installation.new("medicalfactchecker", "bbbb", "Test Mac")
    calls = {
        "read": lambda: lib.read(ref),
        "record_use": lambda: lib.record_use(other, paper, ref),
        "save": lambda: lib.save(who, paper, b"pdf bytes one", SourceKind.PDF, "unit test"),
        "release": lambda: lib.release(who, ref),
        "remove_file": lambda: lib.remove_file(ref),
        "remove_folder": lambda: lib.remove_folder(ref.folder),
        "open": lambda: open_library(lib.root),
    }
    # A FIFO opened by mistake blocks: fail the case rather than hang the run.
    signal.signal(signal.SIGALRM, _blocked)
    signal.alarm(_BLOCK_SECONDS)
    try:
        _run_special_entry(lib, op, want, calls)
    finally:
        signal.alarm(0)
    assert _outside(outside) == before
    if case["with"] in ("folder", "folder_instead") and op != "remove_folder":
        assert (target / "inner.json").read_bytes() == b"{}"
    if op in ("remove_file", "remove_folder") and "error" not in want:
        assert not os.path.lexists(target)


_BLOCK_SECONDS = 20


def _blocked(signum: int, frame: object) -> None:
    raise TimeoutError("the call blocked: a FIFO was opened")


def _run_special_entry(
    lib: Library, op: str, want: dict[str, Any], calls: dict[str, Callable[[], object]]
) -> None:
    """Run one ``special_entries`` op and check its outcome against *want*."""
    # A key no runner reads would check nothing.
    assert set(want) <= {"error", "reason", "folder", "folders", "problems", "files_on_disk"}
    if op == "scan":
        scan = lib.scan()
        assert [f.folder for f in scan.folders] == want["folders"]
        if "files_on_disk" in want:
            assert [list(f.files_on_disk) for f in scan.folders] == want["files_on_disk"]
        got = [
            {
                "kind": p.kind,
                **{
                    k: getattr(p, k)
                    for k in ("folder", "file", "name", "reason")
                    if getattr(p, k) is not None
                },
            }
            for p in scan.problems
        ]
        assert got == want["problems"]
    elif "error" in want:
        kind: type[LibraryError] = {"io": Io, "missing": Missing}[want["error"]]
        with pytest.raises(kind) as err:
            calls[op]()
        if "reason" in want:
            assert getattr(err.value, "reason", None) == want["reason"]
    else:
        assert getattr(calls[op](), "folder", None) == want.get("folder")
