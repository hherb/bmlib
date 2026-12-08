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
    export_name, parse_export_name, parse_export_record, render_export_record, LibraryError,
    RecordProblem,
};
use serde_json::Value;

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
