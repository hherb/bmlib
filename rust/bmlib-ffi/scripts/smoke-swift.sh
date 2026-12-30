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

# Use a finished Swift package as an app would: run its smoke tests on macOS and
# link them for iOS, device and simulator.
#
#   rust/bmlib-ffi/scripts/smoke-swift.sh <package-dir> <version> <commit>
set -euo pipefail
[ $# -eq 3 ] || { echo "usage: smoke-swift.sh <package-dir> <version> <commit>" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")/.." && pwd)          # rust/bmlib-ffi
BMLIB_PACKAGE_DIR=$(cd "$1" && pwd)
export BMLIB_PACKAGE_DIR BMLIB_EXPECT_VERSION=$2 BMLIB_EXPECT_COMMIT=$3
# A copy, so no build output lands in the checkout.
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
cp -R "$HERE/apple/smoke" "$WORK/"
cd "$WORK/smoke"

swift test

link() { # <platform>; its own build folder, so both can run at once
  xcodebuild build-for-testing -quiet -scheme smoke-Package -derivedDataPath "$WORK/derived $1" \
    -destination "generic/platform=$1" CODE_SIGNING_ALLOWED=NO
  echo "links for $1"
}
link "iOS" &
device=$!
link "iOS Simulator"
wait "$device"
