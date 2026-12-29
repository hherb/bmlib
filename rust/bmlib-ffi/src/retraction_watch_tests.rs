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

//! The Retraction Watch folder through the FFI, against bmlib's
//! `tests/fixtures/library_retraction_watch.json`.

use std::collections::HashMap;
use std::path::PathBuf;

use serde_json::{json, Value};

use super::*;

const FIXTURE: &str = include_str!("../../../tests/fixtures/library_retraction_watch.json");

fn section(name: &str) -> Vec<Value> {
    let root: Value = serde_json::from_str(FIXTURE).expect("fixture is JSON");
    root[name].as_array().expect("section").clone()
}

fn text<'a>(v: &'a Value, key: &str) -> &'a str {
    v[key].as_str().unwrap_or_else(|| panic!("{key} in {v}"))
}

fn problem_json(problem: &RetractionWatchProblem) -> Value {
    match problem {
        RetractionWatchProblem::StrayEntry { name } => json!({"kind": "stray_entry", "name": name}),
        RetractionWatchProblem::LeftoverTemp { name } => {
            json!({"kind": "leftover_temp", "name": name})
        }
        RetractionWatchProblem::UnreadableRecord { file, .. } => {
            json!({"kind": "unreadable_record", "file": file})
        }
        RetractionWatchProblem::NewerRecord { file, version } => {
            json!({"kind": "newer_record", "file": file, "version": version})
        }
        RetractionWatchProblem::MisnamedRecord { file } => {
            json!({"kind": "misnamed_record", "file": file})
        }
        RetractionWatchProblem::RecordNotDownloaded { file } => {
            json!({"kind": "record_not_downloaded", "file": file})
        }
    }
}

fn as_set(v: Vec<Value>) -> Vec<String> {
    let mut all: Vec<String> = v.iter().map(Value::to_string).collect();
    all.sort();
    all
}

fn error_name(e: &LibraryError) -> &'static str {
    match e {
        LibraryError::DigestMismatch { .. } => "digest_mismatch",
        LibraryError::NotDownloaded { .. } => "not_downloaded",
        LibraryError::Io { .. } => "io",
        LibraryError::BadName { .. } => "bad_name",
        LibraryError::BadInstallation { .. } => "bad_installation",
        other => panic!("unexpected error {other:?}"),
    }
}

fn copy_named(seen: &HashMap<String, RetractionWatchCopy>, name: &str) -> RetractionWatchCopy {
    seen.get(name).cloned().unwrap_or_else(|| {
        let (downloaded_on, digest_prefix) = lib::parse_export_name(name).unwrap();
        RetractionWatchCopy {
            name: name.to_owned(),
            downloaded_on,
            digest_prefix,
            size: 0,
            not_downloaded: false,
        }
    })
}

fn step_copy(
    seen: &HashMap<String, RetractionWatchCopy>,
    step: &Value,
    key: &str,
) -> RetractionWatchCopy {
    match step.get("raw_copy") {
        Some(raw) => RetractionWatchCopy {
            name: text(step, key).to_owned(),
            downloaded_on: text(raw, "downloaded_on").to_owned(),
            digest_prefix: text(raw, "digest_prefix").to_owned(),
            size: 0,
            not_downloaded: false,
        },
        None => copy_named(seen, text(step, key)),
    }
}

fn want_error(want: &Value) -> Option<&str> {
    want.get("error").and_then(Value::as_str)
}

/// Every entry under `root`, a folder with a trailing `/`, sorted.
fn tree(root: &std::path::Path) -> Vec<String> {
    fn walk(root: &std::path::Path, dir: &std::path::Path, out: &mut Vec<String>) {
        for entry in std::fs::read_dir(dir).unwrap() {
            let path = entry.unwrap().path();
            let rel = path
                .strip_prefix(root)
                .unwrap()
                .to_string_lossy()
                .into_owned();
            if path.is_dir() {
                out.push(format!("{rel}/"));
                walk(root, &path, out);
            } else {
                out.push(rel);
            }
        }
    }
    let mut out = Vec::new();
    walk(root, root, &mut out);
    out.sort();
    out
}

fn scratch(case: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "bmlib-ffi-rw-{}-{}",
        std::process::id(),
        case.replace(' ', "-")
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn scenarios_match_the_fixture_through_the_ffi() {
    for case in section("scenarios") {
        let name = text(&case, "name");
        if cfg!(windows) && case["unix_only"].as_bool() == Some(true) {
            continue;
        }
        let root = scratch(name);
        let store =
            RetractionWatchStore::at(root.join(lib::RETRACTION_WATCH_DIR).display().to_string());
        let mut seen: HashMap<String, RetractionWatchCopy> = HashMap::new();
        for step in case["steps"].as_array().unwrap() {
            let want = &step["expect"];
            match text(step, "op") {
                "save" => {
                    let copy = store
                        .save(
                            text(step, "text").as_bytes().to_vec(),
                            text(step, "downloaded_on").to_owned(),
                        )
                        .unwrap();
                    assert_eq!(copy.name, want.as_str().unwrap(), "{name}");
                    seen.insert(copy.name.clone(), copy);
                }
                "record_use" => {
                    let who = Installation {
                        app: text(step, "app").to_owned(),
                        id: text(step, "id").to_owned(),
                        label: step["label"].as_str().unwrap_or("Test Mac").to_owned(),
                    };
                    let got = store.record_use(
                        who,
                        step_copy(&seen, step, "copy"),
                        text(step, "sha256").to_owned(),
                    );
                    match want.get("error") {
                        Some(e) => {
                            assert_eq!(got.as_ref().map_err(error_name).err(), e.as_str(), "{name}")
                        }
                        None => got.unwrap(),
                    }
                }
                "remove_unused" => {
                    let got = store.remove_unused(step_copy(&seen, step, "keep"));
                    if let Some(e) = want_error(want) {
                        assert_eq!(got.as_ref().map_err(error_name).err(), Some(e), "{name}");
                        continue;
                    }
                    let got = got.unwrap();
                    assert_eq!(json!(got.removed), want["removed"], "{name}");
                    assert_eq!(
                        got.withheld.is_some(),
                        want["withheld"].as_bool().unwrap(),
                        "{name}"
                    );
                    assert!(got.failed.is_empty(), "{name}");
                }
                "list" => {
                    let got = store.list();
                    if let Some(e) = want_error(want) {
                        assert_eq!(got.as_ref().map_err(error_name).err(), Some(e), "{name}");
                        continue;
                    }
                    let got = got.unwrap();
                    let names: Vec<&str> = got.copies.iter().map(|c| c.name.as_str()).collect();
                    assert_eq!(json!(names), want["copies"], "{name}");
                    let dataless: Vec<&str> = got
                        .copies
                        .iter()
                        .filter(|c| c.not_downloaded)
                        .map(|c| c.name.as_str())
                        .collect();
                    assert_eq!(json!(dataless), want["not_downloaded"], "{name}");
                    let records: Vec<String> = got
                        .records
                        .iter()
                        .map(|r| format!("{}-{}", r.installation.app, r.installation.id))
                        .collect();
                    assert_eq!(json!(records), want["records"], "{name}");
                    assert_eq!(
                        as_set(got.problems.iter().map(problem_json).collect()),
                        as_set(want["problems"].as_array().unwrap().clone()),
                        "{name}"
                    );
                    for copy in got.copies {
                        seen.insert(copy.name.clone(), copy);
                    }
                }
                "read" => {
                    let got = store.read(step_copy(&seen, step, "copy"));
                    match want.get("error") {
                        Some(e) => {
                            assert_eq!(got.as_ref().map_err(error_name).err(), e.as_str(), "{name}")
                        }
                        None => assert_eq!(got.unwrap().sha256, text(want, "sha256"), "{name}"),
                    }
                }
                "write_raw" => {
                    let path = PathBuf::from(store.dir()).join(text(step, "path"));
                    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
                    std::fs::write(&path, text(step, "text")).unwrap();
                }
                "write_outside" => {
                    let path = root.join(text(step, "path"));
                    std::fs::create_dir_all(path.parent().unwrap()).unwrap();
                    std::fs::write(&path, text(step, "text")).unwrap();
                }
                #[cfg(unix)]
                "symlink" => {
                    let rel = text(step, "path");
                    let dir = PathBuf::from(store.dir());
                    let link = if rel.is_empty() { dir } else { dir.join(rel) };
                    std::fs::create_dir_all(link.parent().unwrap()).unwrap();
                    std::os::unix::fs::symlink(root.join(text(step, "target")), &link).unwrap();
                }
                "remove_dir" => {
                    std::fs::remove_dir(PathBuf::from(store.dir()).join(text(step, "path")))
                        .unwrap();
                }
                "exists_outside" => assert!(root.join(text(step, "path")).is_file(), "{name}"),
                other => panic!("{name}: unknown op {other}"),
            }
        }
        if let Some(paths) = case.get("paths") {
            assert_eq!(json!(tree(&root)), *paths, "{name}");
        }
        std::fs::remove_dir_all(&root).unwrap();
    }
}

#[test]
fn every_export_problem_keeps_its_fields() {
    let all = [
        lib::ExportProblem::StrayEntry { name: "a".into() },
        lib::ExportProblem::LeftoverTemp { name: "b".into() },
        lib::ExportProblem::UnreadableRecord {
            file: "c".into(),
            reason: "d".into(),
        },
        lib::ExportProblem::NewerRecord {
            file: "e".into(),
            version: 7,
        },
        lib::ExportProblem::MisnamedRecord { file: "f".into() },
        lib::ExportProblem::RecordNotDownloaded { file: "g".into() },
    ];
    for core in all {
        // Field by name: a swap or a wrong variant changes the text.
        assert_eq!(
            format!("{:?}", RetractionWatchProblem::from(core.clone())),
            format!("{core:?}")
        );
    }
}

#[test]
fn a_copy_passed_back_with_a_negative_size_is_refused() {
    let root = scratch("negative-size");
    let store = RetractionWatchStore::at(root.join("rw").display().to_string());
    let saved = store
        .save(b"Record ID\n1\n".to_vec(), "2026-12-01".into())
        .expect("saved");
    assert_eq!(saved.size, 12);
    let doctored = RetractionWatchCopy {
        size: -1,
        ..saved.clone()
    };
    for refused in [
        store.read(doctored.clone()).map(|_| ()),
        store.remove_unused(doctored).map(|_| ()),
    ] {
        match refused {
            Err(LibraryError::BadName { name }) => assert_eq!(name, saved.name),
            other => panic!("{other:?}"),
        }
    }
    // The copy as it was handed out still reads.
    assert_eq!(store.read(saved).expect("reads").bytes, b"Record ID\n1\n");
}

#[test]
fn a_library_hands_out_its_retraction_watch_folder() {
    let root = scratch("library");
    let lib = PaperLibrary::open(root.display().to_string()).unwrap();
    assert_eq!(
        PathBuf::from(lib.retraction_watch().dir()),
        root.join(lib::RETRACTION_WATCH_DIR)
    );
    std::fs::remove_dir_all(&root).unwrap();
}
