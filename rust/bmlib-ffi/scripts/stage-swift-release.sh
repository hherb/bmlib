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


# Write a release into a clone of hherb/bmlib-swift, as one commit and one tag.
# Pushing it is the caller's (.github/workflows/release-ffi.yml), once the
# result has passed smoke-swift.sh.
#
#   rust/bmlib-ffi/scripts/stage-swift-release.sh <files-dir> <version> <tag> <clone>
#
# <files-dir> holds the two zips package-swift.sh wrote, as downloaded from the
# bmlib release <tag>: the checksum an app will check is taken from them.
set -euo pipefail
[ $# -eq 4 ] || { echo "usage: stage-swift-release.sh <files-dir> <version> <tag> <clone>" >&2; exit 2; }

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)    # the bmlib checkout
FILES=$(cd "$1" && pwd)
VERSION=$2
TAG=$3
CLONE=$(cd "$4" && pwd)
FFI="BmlibFFI-$VERSION.xcframework.zip"
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT

# Its own repository, not a folder inside another: everything in it is replaced.
[ -d "$CLONE/.git" ] || { echo "$CLONE is not a clone of bmlib-swift" >&2; exit 1; }
if git -C "$CLONE" rev-parse -q --verify "refs/tags/$VERSION" > /dev/null; then
  echo "bmlib-swift already has $VERSION" >&2
  exit 1
fi

# Everything that can fail comes before the first change to the clone.
SUM=$(shasum -a 256 "$FILES/$FFI" | cut -d ' ' -f 1)
(cd "$STAGE" && unzip -q "$FILES/BmlibSwift-$VERSION.zip")
rm -rf "$STAGE/BmlibSwift/BmlibFFI.xcframework"
python3 "$ROOT/scripts/release_ffi.py" manifest --checksum "$SUM" \
  --url "https://github.com/hherb/bmlib/releases/download/$TAG/$FFI" \
  > "$STAGE/BmlibSwift/Package.swift"

git -C "$CLONE" rm -rq --ignore-unmatch .
cp -R "$STAGE/BmlibSwift/." "$CLONE/"
git -C "$CLONE" add -A
git -C "$CLONE" commit -qm "Bmlib $VERSION, from hherb/bmlib $TAG"
git -C "$CLONE" tag "$VERSION"
echo "staged $VERSION in $CLONE"
