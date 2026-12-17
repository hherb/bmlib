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

//! The Retraction Watch export's folder in a library, from
//! `tests/fixtures/library_retraction_watch.json` — the file Python's
//! `tests/test_library_retraction_watch.py` asserts against.

use bmlib::library::{
    export_name, parse_export_name, parse_export_record, render_export_record, ExportCopy,
    ExportProblem, ExportStore, Installation, LibraryError, RecordProblem, RETRACTION_WATCH_DIR,
};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

const FIXTURE: &str = include_str!("../../../tests/fixtures/library_retraction_watch.json");

/// The cases of one section of the fixture.
fn section(name: &str) -> Vec<Value> {
    let root: Value = serde_json::from_str(FIXTURE).expect("fixture is JSON");
    root[name]
        .as_array()
        .unwrap_or_else(|| panic!("section {name}"))
        .clone()
}

/// A case's string field.
fn text<'a>(case: &'a Value, key: &str) -> &'a str {
    case[key]
        .as_str()
        .unwrap_or_else(|| panic!("{key} in {case}"))
}

#[test]
fn export_names_match_the_fixture() {
    for case in section("export_names") {
        let got = export_name(text(&case, "downloaded_on"), text(&case, "sha256"));
        match text(&case, "expect") {
            "bad_name" => assert!(
                matches!(got, Err(LibraryError::BadName { .. })),
                "{}: {got:?}",
                case["name"]
            ),
            want => assert_eq!(got.as_deref(), Ok(want), "{}", case["name"]),
        }
    }
}

#[test]
fn parse_export_names_match_the_fixture() {
    for case in section("parse_export_names") {
        let got = parse_export_name(text(&case, "file"));
        let want = case["parse"].as_array().map(|pair| {
            (
                pair[0].as_str().unwrap().to_owned(),
                pair[1].as_str().unwrap().to_owned(),
            )
        });
        assert_eq!(got, want, "{}", case["name"]);
    }
}

#[test]
fn export_records_match_the_fixture() {
    for case in section("export_records") {
        let name = &case["name"];
        let got = parse_export_record(text(&case, "text"));
        match &case["expect"] {
            Value::String(s) if s == "ok" => {
                let record = got.unwrap_or_else(|e| panic!("{name}: {e:?}"));
                assert_eq!(
                    render_export_record(&record),
                    text(&case, "rendered"),
                    "{name}"
                );
            }
            Value::String(s) if s == "unreadable" => assert!(
                matches!(got, Err(RecordProblem::Unreadable(_))),
                "{name}: {got:?}"
            ),
            other => {
                let version = other["newer"].as_u64().unwrap();
                assert_eq!(
                    got,
                    Err(RecordProblem::Newer(u32::try_from(version).unwrap())),
                    "{name}"
                );
            }
        }
    }
}

/// Every entry under `root`, relative, folders ending in `/`, sorted.
fn tree(root: &Path) -> Vec<String> {
    fn walk(root: &Path, dir: &Path, out: &mut Vec<String>) {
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

/// A problem as the fixture writes it.
fn problem_json(problem: &ExportProblem) -> Value {
    match problem {
        ExportProblem::StrayEntry { name } => json!({"kind": "stray_entry", "name": name}),
        ExportProblem::LeftoverTemp { name } => json!({"kind": "leftover_temp", "name": name}),
        ExportProblem::UnreadableRecord { file, .. } => {
            json!({"kind": "unreadable_record", "file": file})
        }
        ExportProblem::NewerRecord { file, version } => {
            json!({"kind": "newer_record", "file": file, "version": version})
        }
        ExportProblem::MisnamedRecord { file } => json!({"kind": "misnamed_record", "file": file}),
        ExportProblem::RecordNotDownloaded { file } => {
            json!({"kind": "record_not_downloaded", "file": file})
        }
    }
}

/// The values of `v`, sorted by their JSON text: an unordered comparison.
fn as_set(v: Vec<Value>) -> Vec<String> {
    let mut all: Vec<String> = v.iter().map(Value::to_string).collect();
    all.sort();
    all
}

/// An error's name as the fixture writes it.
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

/// The copy the runner has seen by `name`, or one made from the name alone.
fn copy_named(seen: &HashMap<String, ExportCopy>, name: &str) -> ExportCopy {
    seen.get(name).cloned().unwrap_or_else(|| {
        let (downloaded_on, digest_prefix) = parse_export_name(name).unwrap();
        ExportCopy {
            name: name.to_owned(),
            downloaded_on,
            digest_prefix,
            size: 0,
            not_downloaded: false,
        }
    })
}

/// The step's copy: built unchecked from `raw_copy` when given, else by name.
fn step_copy(seen: &HashMap<String, ExportCopy>, step: &Value, key: &str) -> ExportCopy {
    match step.get("raw_copy") {
        Some(raw) => ExportCopy {
            name: text(step, key).to_owned(),
            downloaded_on: text(raw, "downloaded_on").to_owned(),
            digest_prefix: text(raw, "digest_prefix").to_owned(),
            size: 0,
            not_downloaded: false,
        },
        None => copy_named(seen, text(step, key)),
    }
}

/// The step's installation: built unchecked when `raw_installation`, else by `new`.
fn step_who(step: &Value) -> Installation {
    if step["raw_installation"].as_bool() == Some(true) {
        Installation {
            app: text(step, "app").to_owned(),
            id: text(step, "id").to_owned(),
            label: step["label"].as_str().unwrap_or("Test Mac").to_owned(),
        }
    } else {
        Installation::new(text(step, "app"), text(step, "id"), "Test Mac").unwrap()
    }
}

/// The error a step's `expect` names, if it names one.
fn want_error(want: &Value) -> Option<&str> {
    want.get("error").and_then(Value::as_str)
}

/// A fresh empty folder for one case.
fn scratch(case: &str) -> PathBuf {
    let dir = std::env::temp_dir().join(format!(
        "bmlib-rw-{}-{}",
        std::process::id(),
        case.replace(' ', "-")
    ));
    let _ = std::fs::remove_dir_all(&dir);
    std::fs::create_dir_all(&dir).unwrap();
    dir
}

#[test]
fn scenarios_match_the_fixture() {
    for case in section("scenarios") {
        let name = text(&case, "name");
        if cfg!(windows) && case["unix_only"].as_bool() == Some(true) {
            continue;
        }
        let root = scratch(name);
        let store = ExportStore::at(&root.join(RETRACTION_WATCH_DIR));
        let mut seen: HashMap<String, ExportCopy> = HashMap::new();
        for step in case["steps"].as_array().unwrap() {
            let want = &step["expect"];
            match text(step, "op") {
                "save" => {
                    let copy = store
                        .save(text(step, "text").as_bytes(), text(step, "downloaded_on"))
                        .unwrap_or_else(|e| panic!("{name}: {e:?}"));
                    assert_eq!(copy.name, want.as_str().unwrap(), "{name}");
                    seen.insert(copy.name.clone(), copy);
                }
                "record_use" => {
                    let who = step_who(step);
                    let copy = step_copy(&seen, step, "copy");
                    let got = store.record_use(&who, &copy, text(step, "sha256"));
                    match want.get("error") {
                        Some(e) => {
                            assert_eq!(got.as_ref().map_err(error_name).err(), e.as_str(), "{name}")
                        }
                        None => got.unwrap_or_else(|e| panic!("{name}: {e:?}")),
                    }
                }
                "remove_unused" => {
                    let got = store.remove_unused(&step_copy(&seen, step, "keep"));
                    if let Some(e) = want_error(want) {
                        assert_eq!(got.as_ref().map_err(error_name).err(), Some(e), "{name}");
                        continue;
                    }
                    let got = got.unwrap_or_else(|e| panic!("{name}: {e:?}"));
                    assert_eq!(json!(got.removed), want["removed"], "{name}");
                    assert_eq!(
                        got.withheld.is_some(),
                        want["withheld"].as_bool().unwrap(),
                        "{name}"
                    );
                    assert!(got.failed.is_empty(), "{name}: {:?}", got.failed);
                }
                "list" => {
                    let got = store.list();
                    if let Some(e) = want_error(want) {
                        assert_eq!(got.as_ref().map_err(error_name).err(), Some(e), "{name}");
                        continue;
                    }
                    let got = got.unwrap_or_else(|e| panic!("{name}: {e:?}"));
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
                    let got = store.read(&step_copy(&seen, step, "copy"));
                    match want.get("error") {
                        Some(e) => {
                            assert_eq!(got.as_ref().map_err(error_name).err(), e.as_str(), "{name}")
                        }
                        None => assert_eq!(
                            got.unwrap_or_else(|e| panic!("{name}: {e:?}")).sha256,
                            text(want, "sha256"),
                            "{name}"
                        ),
                    }
                }
                "write_raw" => {
                    let path = store.dir().join(text(step, "path"));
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
                    let link = if rel.is_empty() {
                        store.dir().to_owned()
                    } else {
                        store.dir().join(rel)
                    };
                    std::fs::create_dir_all(link.parent().unwrap()).unwrap();
                    std::os::unix::fs::symlink(root.join(text(step, "target")), &link).unwrap();
                }
                "remove_dir" => std::fs::remove_dir(store.dir().join(text(step, "path"))).unwrap(),
                "exists_outside" => {
                    assert!(root.join(text(step, "path")).is_file(), "{name}");
                }
                other => panic!("{name}: unknown op {other}"),
            }
        }
        if let Some(paths) = case.get("paths") {
            assert_eq!(json!(tree(&root)), *paths, "{name}");
        }
        if let Some(records) = case.get("records").and_then(Value::as_object) {
            for (rel, want) in records {
                let mut got: Value =
                    serde_json::from_str(&std::fs::read_to_string(root.join(rel)).unwrap())
                        .unwrap();
                got.as_object_mut().unwrap().remove("recorded_at");
                assert_eq!(&got, want, "{name}: {rel}");
            }
        }
        std::fs::remove_dir_all(&root).unwrap();
    }
}

/// Written once (#912): other bytes at the copy's name are a clash and stay
/// as they are.
#[test]
fn a_save_never_writes_over_a_copy() {
    let root = scratch("write-once");
    let store = ExportStore::at(&root.join(RETRACTION_WATCH_DIR));
    let copy = store.save(b"rw dec", "2026-12-08").unwrap();
    let path = store.dir().join(&copy.name);
    std::fs::write(&path, b"tampered").unwrap();
    let again = store.save(b"rw dec", "2026-12-08");
    assert!(
        matches!(again, Err(LibraryError::FileClash { .. })),
        "{again:?}"
    );
    assert_eq!(std::fs::read(&path).unwrap(), b"tampered");
    std::fs::remove_dir_all(&root).unwrap();
}
