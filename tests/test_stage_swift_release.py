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

"""``stage-swift-release.sh``: one commit and one tag in a clone of bmlib-swift."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

_SCRIPT = (
    Path(__file__).resolve().parent.parent
    / "rust/bmlib-ffi/scripts/stage-swift-release.sh"
)  # fmt: skip
V, TAG = "0.7.0", "v0.16.0"

pytestmark = pytest.mark.skipif(
    any(shutil.which(tool) is None for tool in ("bash", "git", "unzip", "shasum")),
    reason="a POSIX shell with git, unzip and shasum",
)


def _git(folder: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


@pytest.fixture
def files(tmp_path):
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / f"BmlibFFI-{V}.xcframework.zip").write_bytes(b"the binary")
    with zipfile.ZipFile(folder / f"BmlibSwift-{V}.zip", "w") as package:
        for name in ("Package.swift", "README.md", "LICENSE", "THIRD-PARTY-NOTICES.txt"):
            package.writestr(f"BmlibSwift/{name}", f"new {name}")
        package.writestr("BmlibSwift/Sources/Bmlib/bmlib_ffi.swift", "new bindings")
        package.writestr("BmlibSwift/BmlibFFI.xcframework/Info.plist", "a binary, not for git")
    return folder


@pytest.fixture
def clone(tmp_path):
    folder = tmp_path / "bmlib-swift"
    folder.mkdir()
    _git(folder, "init", "-q", "-b", "main")
    _git(folder, "config", "user.name", "Test")
    _git(folder, "config", "user.email", "test@example.org")
    (folder / "README.md").write_text("old")
    (folder / "Sources/Bmlib").mkdir(parents=True)
    (folder / "Sources/Bmlib/gone.swift").write_text("dropped since")
    _git(folder, "add", "-A")
    _git(folder, "commit", "-qm", "first")
    return folder


def _stage(files: Path, clone: Path, version: str = V) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", _SCRIPT, files, version, TAG, clone], capture_output=True, text=True
    )


def test_a_release_is_one_commit_and_one_tag(files, clone):
    done = _stage(files, clone)
    assert done.returncode == 0, done.stderr
    assert _git(clone, "rev-list", "--count", "main") == "2"
    assert _git(clone, "rev-parse", f"{V}^{{commit}}") == _git(clone, "rev-parse", "main")
    assert _git(clone, "status", "--porcelain") == ""
    # What the earlier release held and this one does not is gone; the binary is not in git.
    assert _git(clone, "ls-files").splitlines() == [
        "LICENSE",
        "Package.swift",
        "README.md",
        "Sources/Bmlib/bmlib_ffi.swift",
        "THIRD-PARTY-NOTICES.txt",
    ]
    manifest = (clone / "Package.swift").read_text()
    assert f"/hherb/bmlib/releases/download/{TAG}/BmlibFFI-{V}.xcframework.zip" in manifest
    assert hashlib.sha256(b"the binary").hexdigest() in manifest


def test_a_version_already_tagged_is_refused(files, clone):
    _git(clone, "tag", V)
    before = _git(clone, "rev-parse", "main")
    done = _stage(files, clone)
    assert done.returncode != 0
    assert "already" in done.stderr
    assert (_git(clone, "rev-parse", "main"), _git(clone, "status", "--porcelain")) == (before, "")


def test_a_missing_file_changes_nothing(files, clone):
    (files / f"BmlibFFI-{V}.xcframework.zip").unlink()
    before = _git(clone, "rev-parse", "main")
    assert _stage(files, clone).returncode != 0
    assert (_git(clone, "rev-parse", "main"), _git(clone, "status", "--porcelain")) == (before, "")
    assert _git(clone, "tag") == ""


def test_a_folder_inside_another_repository_is_refused(files, clone):
    # git would work there too, on the repository around it.
    folder = clone / "Sources"
    done = _stage(files, folder)
    assert done.returncode != 0
    assert "not a clone" in done.stderr
    assert (_git(clone, "status", "--porcelain"), _git(clone, "tag")) == ("", "")
