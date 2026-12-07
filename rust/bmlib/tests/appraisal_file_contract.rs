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

//! The shared appraisal-file contract, `tests/fixtures/appraisal_file.json`.
//!
//! The same file Python's `tests/test_appraisal_file_contract.py` asserts
//! against: files both must read and write back, changes to the first file
//! with the message each must give, and raw texts with theirs.

use bmlib::quality::appraisal_file::{read_appraisal_file, write_appraisal_file, StepResult};
use serde_json::Value;

const FIXTURE: &str = include_str!("../../../tests/fixtures/appraisal_file.json");

/// The contract fixture, decoded.
fn fixture() -> Value {
    serde_json::from_str(FIXTURE).expect("the fixture is JSON")
}

/// Python's `apply_change` in `scripts/make_appraisal_file.py`; an empty path
/// with `set` replaces the whole file.
fn apply_change(wire: &mut Value, change: &Value) {
    let path = change["path"].as_array().expect("path");
    let Some((last, parents)) = path.split_last() else {
        *wire = change["set"].clone();
        return;
    };
    let mut target = wire;
    for key in parents {
        target = step(target, key);
    }
    if let Some(value) = change.get("set") {
        *step(target, last) = value.clone();
    } else if change.get("remove").is_some() {
        if let Some(list) = step(target, last).as_array_mut() {
            list.pop();
        } else {
            target
                .as_object_mut()
                .expect("an object")
                .remove(last.as_str().expect("a key"));
        }
    } else {
        step(target, last).as_array_mut().expect("a list").reverse();
    }
}

/// `value[key]`, by index for a number and by name for text, created if absent.
fn step<'v>(value: &'v mut Value, key: &Value) -> &'v mut Value {
    match key.as_u64() {
        Some(index) => &mut value[usize::try_from(index).expect("an index")],
        None => &mut value[key.as_str().expect("a key")],
    }
}

#[test]
fn every_case_reads_and_writes_back() {
    let fixture = fixture();
    let cases = fixture["cases"].as_array().expect("cases");
    assert_eq!(cases.len(), 4);
    for case in cases {
        let name = &case["name"];
        let data = serde_json::to_vec(&case["file"]).expect("json");
        let read = read_appraisal_file(&data).unwrap_or_else(|e| panic!("{name}: {e}"));
        let expected: Vec<&str> = case["rules_not_checked"]
            .as_array()
            .expect("list")
            .iter()
            .map(|u| u.as_str().expect("uuid"))
            .collect();
        assert_eq!(read.rules_not_checked, expected, "{name}");
        let written = write_appraisal_file(&read.file).expect("writes");
        assert_eq!(
            serde_json::from_slice::<Value>(&written).expect("json"),
            case["file"],
            "{name}"
        );
    }
}

#[test]
fn every_refusal_names_what_does_not_add_up() {
    let fixture = fixture();
    let refusals = fixture["refusals"].as_array().expect("refusals");
    assert_eq!(refusals.len(), 128);
    for case in refusals {
        let mut wire = fixture["cases"][0]["file"].clone();
        apply_change(&mut wire, &case["change"]);
        let data = serde_json::to_vec(&wire).expect("json");
        let error = read_appraisal_file(&data).expect_err("refused");
        assert_eq!(
            error.to_string(),
            case["error"].as_str().expect("text"),
            "{}",
            case["name"]
        );
    }
}

#[test]
fn every_raw_text_is_refused_as_it_is() {
    let fixture = fixture();
    let raws = fixture["raw_refusals"].as_array().expect("raw_refusals");
    assert_eq!(raws.len(), 36);
    for raw in raws {
        let error = read_appraisal_file(raw["text"].as_str().expect("text").as_bytes())
            .expect_err("refused");
        assert_eq!(
            error.to_string(),
            raw["error"].as_str().expect("text"),
            "{}",
            raw["name"]
        );
    }
}

/// A plain (not optional) `num` that is not finite is named by the writer, as
/// Python's writer names it (#830).
#[test]
fn the_writer_names_a_similarity_that_is_not_finite() {
    let fixture = fixture();
    let data = serde_json::to_vec(&fixture["cases"][0]["file"]).expect("json");
    let mut file = read_appraisal_file(&data).expect("reads").file;
    for bad in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY] {
        let Some(StepResult::Design(design)) = &mut file.machine_runs[0].steps[0].result else {
            panic!("the first step is a design step");
        };
        design.lost.quotes[0].similarity = bad;
        assert_eq!(
            write_appraisal_file(&file)
                .expect_err("refused")
                .to_string(),
            "machine_runs[0].steps[0].result.quotes[0].similarity: is not a number"
        );
    }
}
