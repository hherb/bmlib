#!/usr/bin/env bash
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

# Build bmlib's Android library.
#
#   rust/bmlib-ffi/scripts/build-android.sh <dest>
#
# Fills android/generated/ (the Kotlin bindings, the library for each ABI and
# for this machine, the notices), runs the Kotlin smoke tests and writes
# <dest>/bmlib-android-<version>.aar.
#
# Needs: rustup's two Android targets, cargo-ndk, cargo-about, python3, a JDK
# (17 or later), Gradle 8.13 (GRADLE names it when it is not on the path) and
# the Android SDK at ANDROID_HOME with NDK 29.0.14206865.
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: build-android.sh <dest>" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")/.." && pwd)          # rust/bmlib-ffi
WS=$(cd "$HERE/.." && pwd)                       # rust/
ROOT=$(cd "$WS/.." && pwd)                       # the bmlib checkout
GEN="$HERE/android/generated"
GRADLE=${GRADLE:-gradle}
NDK=29.0.14206865                                # aligns to 16 KB pages by itself
MIN_SDK=26
mkdir -p "$1"
DEST=$(cd "$1" && pwd)

"$GRADLE" --version | grep -qx 'Gradle 8.13' ||
  { echo "Gradle 8.13 is needed; name it with GRADLE=<path>" >&2; exit 1; }
export ANDROID_HOME=${ANDROID_HOME:?the Android SDK folder}
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/$NDK"
[ -d "$ANDROID_NDK_HOME" ] || { echo "no NDK $NDK in $ANDROID_HOME" >&2; exit 1; }

cd "$WS"
VERSION=$(python3 "$ROOT/scripts/release_ffi.py" version)
TARGET_DIR=$(cargo metadata --no-deps --format-version 1 |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["target_directory"])')

rm -rf "$GEN"
mkdir -p "$GEN/kotlin" "$GEN/jniLibs" "$GEN/host" "$GEN/assets/bmlib"
"$HERE/scripts/with-remapped-paths.sh" \
  cargo ndk -t arm64-v8a -t x86_64 -p "$MIN_SDK" -o "$GEN/jniLibs" \
  build -p bmlib-ffi --profile release-ffi --locked

# The unstripped host build carries UniFFI's metadata, and is what the tests load.
cargo build -p bmlib-ffi --features bindgen --lib --bins --release --locked
case "$(uname -s)" in Darwin) LIB=libbmlib_ffi.dylib ;; *) LIB=libbmlib_ffi.so ;; esac
cp "$TARGET_DIR/release/$LIB" "$GEN/host/"
"$TARGET_DIR/release/uniffi-bindgen" generate --no-format \
  --library "$GEN/host/$LIB" --language kotlin --out-dir "$GEN/kotlin"
python3 "$ROOT/scripts/check_kotlin_binding_names.py" "$GEN/kotlin/org/bmlib/ffi/bmlib_ffi.kt"
"$HERE/scripts/notices.sh" "$GEN/assets/bmlib/THIRD-PARTY-NOTICES.txt"

cd "$HERE/android"
BMLIB_EXPECT_VERSION=$VERSION BMLIB_EXPECT_COMMIT=$(git rev-parse HEAD) \
  "$GRADLE" --no-daemon --console=plain "-PbmlibVersion=$VERSION" testReleaseUnitTest assembleRelease
# Gradle passes a run that found no test.
grep -q '<testsuite name="org.bmlib.ffi.SmokeTest" tests="3" skipped="0"' \
  build/test-results/testReleaseUnitTest/TEST-org.bmlib.ffi.SmokeTest.xml ||
  { echo "the Kotlin smoke tests did not all run" >&2; exit 1; }

AAR="$DEST/bmlib-android-$VERSION.aar"
cp build/outputs/aar/bmlib-android-release.aar "$AAR"
python3 "$ROOT/scripts/check_aar.py" "$AAR"
ls -l "$AAR"
