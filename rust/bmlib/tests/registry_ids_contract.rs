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

//! The shared registry-ID contract, `tests/fixtures/registry_ids.json`.

use bmlib::quality::registry_ids::{
    find_registry_ids, is_registry_id, quote_holds_id, registry_ids_found, RegistryMatch, DASHES,
    REGISTRY_PATTERNS, WHOLE_ONLY_PATTERNS,
};
use serde_json::Value;

const FIXTURE: &str = include_str!("../../../tests/fixtures/registry_ids.json");

fn fixture() -> Value {
    serde_json::from_str(FIXTURE).expect("the fixture is JSON")
}

fn triples(matches: &[RegistryMatch]) -> Vec<(String, u64, u64)> {
    matches
        .iter()
        .map(|m| (m.id.clone(), m.start as u64, m.end as u64))
        .collect()
}

fn expected(v: &Value) -> Vec<(String, u64, u64)> {
    v.as_array()
        .expect("array")
        .iter()
        .map(|t| {
            (
                t[0].as_str().expect("id").to_string(),
                t[1].as_u64().expect("start"),
                t[2].as_u64().expect("end"),
            )
        })
        .collect()
}

#[test]
fn patterns_match_fixture() {
    let fixture = fixture();
    let patterns: Vec<&str> = fixture["patterns"]
        .as_array()
        .expect("patterns")
        .iter()
        .map(|p| p.as_str().expect("pattern"))
        .collect();
    assert_eq!(REGISTRY_PATTERNS.to_vec(), patterns);
    let whole_only: Vec<&str> = fixture["whole_only_patterns"]
        .as_array()
        .expect("whole_only_patterns")
        .iter()
        .map(|p| p.as_str().expect("pattern"))
        .collect();
    assert_eq!(WHOLE_ONLY_PATTERNS.to_vec(), whole_only);
    assert_eq!(DASHES, fixture["dashes"].as_str().expect("dashes"));
}

#[test]
fn fixture_cases() {
    let fixture = fixture();
    let cases = fixture["cases"].as_array().expect("cases");
    assert!(!cases.is_empty());
    for case in cases {
        let name = case["name"].as_str().expect("name");
        let text = case["text"].as_str().expect("text");
        assert_eq!(
            triples(&find_registry_ids(text)),
            expected(&case["find"]),
            "{name}"
        );
        let named: Vec<String> = case["named"]
            .as_array()
            .expect("named")
            .iter()
            .map(|n| n.as_str().expect("named").to_string())
            .collect();
        let skip: Vec<(usize, usize)> = case["skip"]
            .as_array()
            .expect("skip")
            .iter()
            .map(|s| {
                (
                    s[0].as_u64().expect("s") as usize,
                    s[1].as_u64().expect("e") as usize,
                )
            })
            .collect();
        let found = registry_ids_found(text, &named, &skip);
        assert_eq!(triples(&found), expected(&case["found"]), "{name}");
        for (candidate, want) in case["is_id"].as_object().expect("is_id") {
            assert_eq!(
                is_registry_id(candidate),
                want.as_bool().expect("bool"),
                "{name}: {candidate}"
            );
        }
    }
}

#[test]
fn offsets_are_code_points() {
    let found = find_registry_ids("\u{e9} NCT12345678");
    assert_eq!(
        found,
        vec![RegistryMatch {
            id: "NCT12345678".into(),
            start: 2,
            end: 13
        }]
    );
}

/// #876: letters and digits are compared, so a printed space or dash is no mismatch.
#[test]
fn a_quote_holds_an_id_as_the_fixture_says() {
    let fixture = fixture();
    let cases = fixture["quotes"].as_array().expect("quotes");
    assert!(!cases.is_empty());
    for case in cases {
        assert_eq!(
            quote_holds_id(
                case["quote"].as_str().expect("quote"),
                case["id"].as_str().expect("id")
            ),
            case["holds"].as_bool().expect("holds"),
            "{}",
            case["name"]
        );
    }
}
