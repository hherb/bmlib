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

//! The shared agreement contract, `tests/fixtures/agreement.json`.
//!
//! The same file Python's `tests/test_agreement_contract.py` asserts against:
//! appraisal files and the report both languages must give for them, with every
//! item's tallies summed by class of rater and read.

use std::collections::BTreeSet;

use bmlib::quality::agreement::{
    agreement_items, agreement_report, pool_tallies, read_tally, AgreementReport, LeftOutReason,
    PairTally, Rater, RecordSet,
};
use bmlib::quality::appraisal_file::read_appraisal_file;
use serde_json::{json, Value};

const FIXTURE: &str = include_str!("../../../tests/fixtures/agreement.json");

/// The contract fixture, decoded.
fn fixture() -> Value {
    serde_json::from_str(FIXTURE).expect("the fixture is JSON")
}

/// A case's files as record sets, each read by the file's own reader.
fn record_sets(case: &Value) -> Vec<RecordSet> {
    case["sets"]
        .as_array()
        .expect("sets")
        .iter()
        .map(|entry| {
            let data = serde_json::to_vec(&entry["file"]).expect("json");
            let mut set = RecordSet::from(read_appraisal_file(&data).expect("reads").file);
            if entry["own"] == json!(true) {
                set.exported_at = None;
            }
            set
        })
        .collect()
}

/// The class of a rater, as the wire names it.
fn class(rater: &Rater) -> &'static str {
    match rater {
        Rater::Human { .. } => "human",
        Rater::Machine { .. } => "machine",
    }
}

/// Every item's tallies summed over each two classes of rater, as the script builds them.
fn pools(report: &AgreementReport) -> Value {
    let classes = |p: &PairTally| (class(&report.raters[p.a]), class(&report.raters[p.b]));
    let mut out = Vec::new();
    for both in report.pairs.iter().map(classes).collect::<BTreeSet<_>>() {
        for item in agreement_items() {
            let tallies: Vec<_> = report
                .pairs
                .iter()
                .filter(|p| classes(p) == both)
                .filter_map(|p| p.items.get(item))
                .collect();
            if tallies.is_empty() {
                continue;
            }
            let pooled = pool_tallies(item, tallies);
            out.push(json!({
                "classes": [both.0, both.1],
                "item": item,
                "papers": pooled.papers,
                "reading": read_tally(item, &pooled),
            }));
        }
    }
    Value::from(out)
}

#[test]
fn the_items_are_the_contracts() {
    assert_eq!(json!(agreement_items()), fixture()["items"]);
}

#[test]
fn every_case_gives_its_report() {
    let fixture = fixture();
    let cases = fixture["cases"].as_array().expect("cases");
    assert_eq!(cases.len(), 29);
    for case in cases {
        let report = agreement_report(&record_sets(case));
        let wire = serde_json::to_value(&report).expect("json");
        for part in ["raters", "papers", "pairs", "conformance", "left_out"] {
            assert_eq!(wire[part], case["report"][part], "{}: {part}", case["name"]);
        }
        assert_eq!(wire, case["report"], "{}", case["name"]);
        assert_eq!(pools(&report), case["pools"], "{}", case["name"]);
    }
}

/// An app's own records never went through the file's reader, so an outcome index
/// out of range is listed, not a panic.
#[test]
fn an_apps_own_appraisal_naming_an_outcome_it_lacks_is_left_out() {
    let fixture = fixture();
    let case = &fixture["cases"][1];
    let mut set = record_sets(case).swap_remove(0);
    set.machine_runs.clear();
    set.appraisals[0].outcomes.clear();
    let left = agreement_report(&[set]).left_out;
    assert_eq!(left.len(), 1);
    assert_eq!(left[0].reason, LeftOutReason::OutcomesMismatch);
}
