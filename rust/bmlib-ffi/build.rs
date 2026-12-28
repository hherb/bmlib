// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

//! Records the commit the binary is built from, for `bmlib_build_info()`
//! (#493): `BMLIB_GIT_COMMIT` (40 hex digits, or `unknown` outside a git
//! checkout) and `BMLIB_GIT_DIRTY` (`true` or `false`).

use std::process::Command;

/// One git command's output, trimmed; `None` when git is missing or refuses.
fn git(args: &[&str]) -> Option<String> {
    let out = Command::new("git").args(args).output().ok()?;
    out.status
        .success()
        .then(|| String::from_utf8_lossy(&out.stdout).trim().to_owned())
}

fn main() {
    let commit = git(&["rev-parse", "HEAD"]).unwrap_or_else(|| "unknown".to_owned());
    // The Rust workspace alone (this package's parent): nothing outside it
    // reaches the binary, and a checkout's other files are often edited.
    let dirty = git(&["status", "--porcelain", "--", ".."]).is_some_and(|s| !s.is_empty());
    println!("cargo:rustc-env=BMLIB_GIT_COMMIT={commit}");
    println!("cargo:rustc-env=BMLIB_GIT_DIRTY={dirty}");

    // Run again when the commit moves (`logs/HEAD` grows with every commit,
    // checkout and reset) or when something the binary is built from changes.
    // Not on `index`: a plain `git status` rewrites it.
    for name in ["HEAD", "logs/HEAD"] {
        if let Some(path) = git(&["rev-parse", "--git-path", name]) {
            println!("cargo:rerun-if-changed={path}");
        }
    }
    for path in [
        "build.rs",
        "Cargo.toml",
        "src",
        "../Cargo.toml",
        "../Cargo.lock",
        "../bmlib/Cargo.toml",
        "../bmlib/src",
    ] {
        println!("cargo:rerun-if-changed={path}");
    }
}
