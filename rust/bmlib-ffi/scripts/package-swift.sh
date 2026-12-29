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

# Package build-xcframework.sh's output as the two zips a release attaches.
#
#   rust/bmlib-ffi/scripts/package-swift.sh <xcframework-out> <dest>
#
# Writes to <dest>:
#   BmlibFFI-<version>.xcframework.zip   what hherb/bmlib-swift downloads
#   BmlibSwift-<version>.zip             a whole Swift package, xcframework
#                                        inside, for an app that keeps its
#                                        packages in its own repository
set -euo pipefail
[ $# -eq 2 ] || { echo "usage: package-swift.sh <xcframework-out> <dest>" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")/.." && pwd)          # rust/bmlib-ffi
ROOT=$(cd "$HERE/../.." && pwd)                  # the bmlib checkout
BUILT=$(cd "$1" && pwd)
mkdir -p "$2"
DEST=$(cd "$2" && pwd)
VERSION=$(python3 "$ROOT/scripts/release_ffi.py" version)
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

PKG="$STAGE/BmlibSwift"
mkdir -p "$PKG/Sources/Bmlib"
cp "$BUILT/Swift/bmlib_ffi.swift" "$HERE/apple/Extensions.swift" "$PKG/Sources/Bmlib/"
cp "$HERE/apple/README.md" "$ROOT/LICENSE" "$PKG/"
python3 "$ROOT/scripts/release_ffi.py" manifest --local > "$PKG/Package.swift"
"$HERE/scripts/notices.sh" "$PKG/THIRD-PARTY-NOTICES.txt"
cp -R "$BUILT/BmlibFFI.xcframework" "$PKG/"
# The notices stay with the binary when it travels on its own.
cp "$PKG/THIRD-PARTY-NOTICES.txt" "$PKG/BmlibFFI.xcframework/"

FFI="BmlibFFI-$VERSION.xcframework.zip"
WHOLE="BmlibSwift-$VERSION.zip"
# -y keeps the macOS framework's symbolic links as links.
(cd "$PKG" && zip -qry "$STAGE/$FFI" BmlibFFI.xcframework)
(cd "$STAGE" && zip -qry "$WHOLE" BmlibSwift)

# A macOS framework whose links became copies builds, and is then refused by
# codesign when an app is archived. So look at what an app would unpack.
for zip in "$FFI" "$WHOLE"; do
  mkdir "$STAGE/check"
  (cd "$STAGE/check" && unzip -q "../$zip")
  fw=$(find "$STAGE/check" -path '*macos-*/BmlibFFI.framework' -type d)
  [ -L "$fw/BmlibFFI" ] || { echo "$zip: the macOS framework lost its links" >&2; exit 1; }
  codesign --force --sign - "$fw"
  rm -rf "$STAGE/check"
done
mv "$STAGE/$FFI" "$STAGE/$WHOLE" "$DEST/"
ls -l "$DEST/$FFI" "$DEST/$WHOLE"
