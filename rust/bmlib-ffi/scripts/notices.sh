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

# Write the third-party notices that travel with the Swift and Android libraries.
#
#   rust/bmlib-ffi/scripts/notices.sh <out-file>
#
# Fails on a crate whose licence about.toml does not accept. Needs cargo-about
# (cargo install cargo-about --version 0.9.3 --locked --features cli).
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: notices.sh <out-file>" >&2; exit 2; }

HERE=$(cd "$(dirname "$0")/.." && pwd)          # rust/bmlib-ffi
cargo about generate --locked --fail --manifest-path "$HERE/Cargo.toml" \
  --config "$HERE/about.toml" --output-file "$1" "$HERE/about.hbs"
# UniFFI is MPL-2.0, which asks for this notice: an output without it is wrong.
grep -q 'uniffi_core ' "$1" || { echo "$1 does not name uniffi_core" >&2; exit 1; }
