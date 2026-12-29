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

"""``scripts/check_aar.py``: an Android library an app could not use."""

from __future__ import annotations

import importlib.util
import io
import struct
import zipfile
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parent.parent / "scripts" / "check_aar.py"
_spec = importlib.util.spec_from_file_location("check_aar", _PATH)
assert _spec is not None and _spec.loader is not None
check_aar = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_aar)

_ARM = "jni/arm64-v8a/libbmlib_ffi.so"
_X86 = "jni/x86_64/libbmlib_ffi.so"


def _elf(machine: int, *alignments: int) -> bytes:
    """An ELF64 header and one PT_LOAD per alignment, after a PT_NOTE aligned to 4."""
    headers = [(4, 4)] + [(1, alignment) for alignment in alignments]
    ident = b"\x7fELF" + bytes([2, 1, 1]) + bytes(9)
    head = struct.pack("<HHIQQQIHHHHHH", 3, machine, 1, 0, 64, 0, 0, 64, 56, len(headers), 0, 0, 0)
    segments = [struct.pack("<IIQQQQQQ", kind, 5, 0, 0, 0, 0, 0, align) for kind, align in headers]
    return ident + head + b"".join(segments)


def _jar(*names: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as jar:
        for name in names:
            jar.writestr(name, b"")
    return out.getvalue()


def _aar(folder: Path, **changes: bytes | None) -> Path:
    entries: dict[str, bytes | None] = {
        "AndroidManifest.xml": b"<manifest/>",
        "classes.jar": _jar("org/bmlib/ffi/Bmlib_ffiKt.class"),
        "proguard.txt": (
            b"-keep class com.sun.jna.** { *; }\n"
            b"-keep class * implements com.sun.jna.** { *; }\n"
            b"-keep class org.bmlib.ffi.** { *; }\n"
        ),
        "assets/bmlib/THIRD-PARTY-NOTICES.txt": b"uniffi_core 0.32.2",
        _ARM: _elf(183, 0x4000, 0x10000),
        _X86: _elf(62, 0x4000),
        **changes,
    }
    path = folder / "library.aar"
    with zipfile.ZipFile(path, "w") as aar:
        for name, data in entries.items():
            if data is not None:
                aar.writestr(name, data)
    return path


def test_a_usable_library_has_no_problem(tmp_path):
    assert check_aar.problems(_aar(tmp_path)) == []


@pytest.mark.parametrize(
    "changes, said",
    [
        ({_X86: None}, "x86_64"),
        ({"jni/x86/libbmlib_ffi.so": _elf(3, 0x4000)}, "jni/x86/libbmlib_ffi.so"),
        ({_ARM: _elf(183, 0x4000, 0x1000)}, "16 KB"),
        ({_ARM: _elf(183)}, "no loadable segment"),
        ({_ARM: _elf(62, 0x4000)}, "another machine"),
        ({_ARM: b"not a library"}, "not a 64-bit ELF"),
        ({_ARM: _elf(183, 0x4000)[:70]}, "not a 64-bit ELF"),
        ({"proguard.txt": b"-keep class org.bmlib.ffi.** { *; }\n"}, "com.sun.jna"),
        ({"proguard.txt": None}, "com.sun.jna"),
        ({"classes.jar": _jar("org/other/A.class")}, "org/bmlib/ffi"),
        ({"classes.jar": None}, "org/bmlib/ffi"),
        ({"assets/bmlib/THIRD-PARTY-NOTICES.txt": None}, "NOTICES"),
    ],
)
def test_each_fault_is_named(tmp_path, changes, said):
    found = check_aar.problems(_aar(tmp_path, **changes))
    assert any(said in problem for problem in found), found


def test_the_command_fails_on_a_problem(tmp_path, capsys):
    assert check_aar.main([str(_aar(tmp_path))]) == 0
    assert check_aar.main([str(_aar(tmp_path, **{_X86: None}))]) == 1
    assert "x86_64" in capsys.readouterr().err
    assert check_aar.main([str(tmp_path / "none.aar")]) == 1
    assert check_aar.main([]) == 2
