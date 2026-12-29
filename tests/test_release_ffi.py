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

"""``scripts/release_ffi.py``: what a release of bmlib-ffi still has to publish."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("release_ffi", _ROOT / "scripts" / "release_ffi.py")
assert _spec is not None and _spec.loader is not None
release_ffi = importlib.util.module_from_spec(_spec)
sys.modules["release_ffi"] = release_ffi  # its dataclasses look their module up
_spec.loader.exec_module(release_ffi)

Published = release_ffi.Published
ReleaseError = release_ffi.ReleaseError
plan_release = release_ffi.plan_release

V = "0.7.0"
TAG = "v0.16.0"
FILES = release_ffi.file_names(V)


def _published(files=None, swift=(), maven=False):
    return Published(
        files={tag: frozenset(names) for tag, names in (files or {}).items()},
        swift_tags=frozenset(swift),
        on_maven=maven,
    )


class TestThePlan:
    def test_the_files_are_named_for_the_crate_version(self):
        assert FILES == (
            "BmlibFFI-0.7.0.xcframework.zip",
            "BmlibSwift-0.7.0.zip",
            "bmlib-android-0.7.0.aar",
        )

    def test_a_new_version_publishes_everything(self):
        earlier = _published({"v0.15.9": release_ffi.file_names("0.6.9")}, ["0.6.9"])
        plan = plan_release(V, TAG, earlier)
        assert (plan.files, plan.swift, plan.maven) == (FILES, True, True)

    @pytest.mark.parametrize("swift", [(), (V,)])  # () is a bad Swift tag, since deleted
    def test_a_python_only_release_publishes_nothing(self, swift):
        plan = plan_release(V, "v0.16.1", _published({TAG: FILES}, swift, True))
        assert (plan.files, plan.swift, plan.maven) == ((), False, False)
        assert TAG in plan.note

    def test_a_half_finished_release_publishes_what_is_missing(self):
        plan = plan_release(V, TAG, _published({TAG: FILES}, [V], False))
        assert (plan.files, plan.swift, plan.maven) == ((), False, True)

    def test_a_finished_release_publishes_nothing(self):
        plan = plan_release(V, TAG, _published({TAG: FILES}, [V], True))
        assert (plan.files, plan.swift, plan.maven) == ((), False, False)

    def test_only_the_missing_files_are_attached(self):
        assert plan_release(V, TAG, _published({TAG: FILES[:1]})).files == FILES[1:]

    @pytest.mark.parametrize("out", [_published(swift=[V]), _published(maven=True)])
    def test_a_used_version_without_files_is_refused(self, out):
        with pytest.raises(ReleaseError, match="new crate version"):
            plan_release(V, TAG, out)

    @pytest.mark.parametrize("tag", ["0.16.0", "v0.16", f"{TAG}; rm -rf /", "main", f"{TAG}\n", ""])
    def test_a_tag_that_is_no_release_tag_is_refused(self, tag):
        with pytest.raises(ReleaseError, match="release tag"):
            plan_release(V, tag, _published())


class TestTheManifest:
    URL = f"https://github.com/hherb/bmlib/releases/download/{TAG}/{FILES[0]}"

    def test_with_a_url(self):
        text = release_ffi.package_manifest(V, url=self.URL, checksum="ab" * 32)
        assert text.startswith("// swift-tools-version: 5.9\n")
        for part in (
            f'url: "{self.URL}"',
            f'checksum: "{"ab" * 32}"',
            ".iOS(.v17)",
            ".macOS(.v14)",
        ):
            assert part in text
        assert "path:" not in text

    def test_local(self):
        text = release_ffi.package_manifest(V, url=None, checksum=None)
        assert 'path: "BmlibFFI.xcframework"' in text
        assert "url:" not in text

    @pytest.mark.parametrize(
        "url, checksum",
        [
            (URL, None),
            (None, "ab" * 32),
            (URL, "ab"),
            (URL, "ab" * 32 + "\n"),
            (URL + '"', "ab" * 32),
        ],
    )
    def test_a_url_and_a_checksum_come_together_and_whole(self, url, checksum):
        with pytest.raises(ReleaseError):
            release_ffi.package_manifest(V, url=url, checksum=checksum)


class TestTheVersion:
    def test_it_is_the_workspaces(self):
        assert release_ffi.crate_version('[workspace.package]\nversion = "0.7.0"\n') == V

    def test_the_real_workspace_has_one(self):
        text = (_ROOT / "rust" / "Cargo.toml").read_text(encoding="utf-8")
        assert re.fullmatch(r"\d+\.\d+\.\d+", release_ffi.crate_version(text))

    @pytest.mark.parametrize("text", ["", '[workspace.package]\nversion = "0.7"\n'])
    def test_none_is_refused(self, text):
        with pytest.raises(ReleaseError, match="version"):
            release_ffi.crate_version(text)


class _Gh:
    """Stands in for ``subprocess.run``: one answer per repository path."""

    def __init__(self, answers):
        self.answers = answers

    def __call__(self, argv, **_):
        path = next(arg for arg in argv if arg.startswith("repos/"))
        code, out, err = self.answers[path]
        return subprocess.CompletedProcess(argv, code, out, err)


_RELEASES = "repos/hherb/bmlib/releases"
_TAGS = "repos/hherb/bmlib-swift/tags"


class TestReadingWhatIsOut:
    def _read(self, monkeypatch, *, releases=(0, "", ""), tags=(0, "", ""), maven=404):
        def head(request, timeout):
            assert request.get_method() == "HEAD"
            assert request.full_url == (
                "https://repo1.maven.org/maven2/org/bmlib/bmlib-android/0.7.0/bmlib-android-0.7.0.pom"
            )
            if isinstance(maven, Exception):
                raise maven
            if maven != 200:
                raise urllib.error.HTTPError(request.full_url, maven, "", None, None)
            return open("/dev/null", "rb")

        monkeypatch.setattr(subprocess, "run", _Gh({_RELEASES: releases, _TAGS: tags}))
        monkeypatch.setattr(release_ffi.urllib.request, "urlopen", head)
        return release_ffi.read_published(V)

    def test_what_is_out(self, monkeypatch):
        out = self._read(
            monkeypatch,
            releases=(0, f'["{TAG}","{FILES[0]}"]\n["v0.15.0"]\n', ""),
            tags=(0, "0.6.9\n0.7.0\n", ""),
            maven=200,
        )
        assert out.files == {TAG: frozenset(FILES[:1]), "v0.15.0": frozenset()}
        assert out.swift_tags == {"0.6.9", V}
        assert out.on_maven

    def test_nothing_is_out(self, monkeypatch):
        gone = (1, "", "gh: Not Found (HTTP 404)")  # bmlib-swift not created yet
        out = self._read(monkeypatch, tags=gone)
        assert (out.files, out.swift_tags, out.on_maven) == ({}, frozenset(), False)

    # A lookup that failed must never read as "not published yet".
    @pytest.mark.parametrize(
        "answers",
        [
            {"releases": (1, "", "gh: Not Found (HTTP 404)")},
            {"tags": (1, "", "gh: Bad gateway (HTTP 502)")},
            {"maven": 503},
            {"maven": 403},
            {"maven": urllib.error.URLError("no route")},
            {"maven": TimeoutError("timed out")},
        ],
    )
    def test_a_failed_lookup_is_an_error(self, monkeypatch, answers):
        with pytest.raises(ReleaseError, match="could not"):
            self._read(monkeypatch, **answers)


class TestTheCommandLine:
    def test_the_plan_reaches_the_workflow(self, monkeypatch, tmp_path, capsys):
        output, summary = tmp_path / "out", tmp_path / "summary"
        monkeypatch.setenv("GITHUB_OUTPUT", str(output))
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setattr(release_ffi, "workspace_version", lambda: V)
        monkeypatch.setattr(
            release_ffi, "read_published", lambda v: _published({TAG: FILES[:2]}, [V])
        )
        assert release_ffi.main(["plan", "--tag", TAG]) == 0
        assert output.read_text() == f"version=0.7.0\nfiles={FILES[2]}\nswift=false\nmaven=true\n"
        assert summary.read_text().strip() == capsys.readouterr().out.strip() != ""

    def test_an_error_is_reported_and_fails(self, monkeypatch, capsys):
        monkeypatch.setattr(release_ffi, "read_published", lambda v: _published())
        assert release_ffi.main(["plan", "--tag", "main"]) == 1
        assert capsys.readouterr().err.startswith("::error::")

    def test_the_version(self, monkeypatch, capsys):
        monkeypatch.setattr(release_ffi, "workspace_version", lambda: V)
        assert release_ffi.main(["version"]) == 0
        assert capsys.readouterr().out == "0.7.0\n"

    def test_the_manifests(self, capsys):
        assert release_ffi.main(["manifest", "--local"]) == 0
        assert "path:" in capsys.readouterr().out
        assert (
            release_ffi.main(["manifest", "--url", TestTheManifest.URL, "--checksum", "ab" * 32])
            == 0
        )
        assert "checksum:" in capsys.readouterr().out
        assert release_ffi.main(["manifest"]) == 1
