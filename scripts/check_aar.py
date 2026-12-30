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

"""Fail when bmlib's Android library lacks something an app needs at run time.

Each of these builds without a word and breaks later: a missing ABI or a
segment not aligned to 16 KB fails to load (Google Play refuses the latter),
and without the keep rules R8 strips JNA, so a release build crashes at its
first call into Rust.

Usage: ``python scripts/check_aar.py <library.aar>``; exit 1 names each fault.
"""

from __future__ import annotations

import io
import struct
import sys
import zipfile
from pathlib import Path

# The ELF machine number of each ABI shipped.
_MACHINES = {"arm64-v8a": 183, "x86_64": 62}
_PAGE = 0x4000
_PT_LOAD = 1
_KEEP_RULES = (
    "-keep class com.sun.jna.** { *; }",
    "-keep class * implements com.sun.jna.** { *; }",
    "-keep class org.bmlib.ffi.** { *; }",
)
_NOTICES = "assets/bmlib/THIRD-PARTY-NOTICES.txt"


def _library_fault(data: bytes, machine: int) -> str | None:
    """What is wrong with one shared library, or ``None``."""
    try:
        if data[:6] != b"\x7fELF\x02\x01":
            return "is not a 64-bit ELF library"
        found = struct.unpack_from("<H", data, 18)[0]
        table = struct.unpack_from("<Q", data, 32)[0]
        size, count = struct.unpack_from("<HH", data, 54)
        headers = [struct.unpack_from("<IIQQQQQQ", data, table + size * i) for i in range(count)]
    except struct.error:
        return "is not a 64-bit ELF library"
    if found != machine:
        return "is built for another machine"
    loads = [header[-1] for header in headers if header[0] == _PT_LOAD]
    if not loads:
        return "has no loadable segment"
    if any(alignment < _PAGE for alignment in loads):
        return "is not aligned to 16 KB pages"
    return None


def problems(aar: Path) -> list[str]:
    """Each thing an app would miss in *aar*, in words."""
    found: list[str] = []
    with zipfile.ZipFile(aar) as archive:
        names = set(archive.namelist())
        expected = {f"jni/{abi}/libbmlib_ffi.so": machine for abi, machine in _MACHINES.items()}
        for name, machine in expected.items():
            fault = "is missing"
            if name in names:
                fault = _library_fault(archive.read(name), machine) or ""
            if fault:
                found.append(f"{name} {fault}")
        for name in sorted(names - expected.keys()):
            if name.startswith("jni/") and not name.endswith("/"):
                found.append(f"{name} is not expected")
        rules = ""
        if "proguard.txt" in names:
            rules = archive.read("proguard.txt").decode("utf-8", "replace")
        found += [f"proguard.txt lacks {rule!r}" for rule in _KEEP_RULES if rule not in rules]
        classes: list[str] = []
        if "classes.jar" in names:
            with zipfile.ZipFile(io.BytesIO(archive.read("classes.jar"))) as jar:
                classes = jar.namelist()
        if not any(name.startswith("org/bmlib/ffi/") for name in classes):
            found.append("classes.jar holds nothing of org/bmlib/ffi")
        if _NOTICES not in names:
            found.append(f"{_NOTICES} is missing")
    return found


def main(argv: list[str]) -> int:
    """Check the library named by *argv*; 0 when usable, 1 on a fault, 2 on misuse."""
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        found = problems(Path(argv[0]))
    except (OSError, zipfile.BadZipFile) as error:
        found = [f"cannot be read: {error}"]
    for problem in found:
        print(f"{argv[0]}: {problem}", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
