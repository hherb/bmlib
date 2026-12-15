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

//! The shared transparency-reply contract, `tests/fixtures/transparency_replies.json`.
//!
//! The same file Python's `tests/test_transparency_replies_contract.py` asserts
//! against: for each reply, the statements asked, and either the reading or
//! the message it is refused with.

mod common;

use bmlib::quality::transparency_models::{read_transparency_reply, Statement, TransparencyReply};
use common::log_capture;
use log::Level;
use serde_json::{json, Value};

const FIXTURE: &str = include_str!("../../../tests/fixtures/transparency_replies.json");
const TARGET: &str = "bmlib.quality.transparency_models";

fn fixture() -> Value {
    serde_json::from_str(FIXTURE).expect("the fixture is JSON")
}

#[test]
fn every_reply_reads_as_expected_or_is_refused_as_expected() {
    let fixture = fixture();
    let similarity = fixture["min_similarity"].as_f64().expect("min_similarity");
    let cases = fixture["cases"].as_array().expect("cases");
    assert!(!cases.is_empty());
    for case in cases {
        let name = &case["name"];
        let asked: Vec<Statement> = case["asked"]
            .as_array()
            .expect("asked")
            .iter()
            .map(|s| Statement::parse(s.as_str().expect("word")).expect("a statement"))
            .collect();
        log_capture::start();
        let read = read_transparency_reply(
            &case["reply"],
            &asked,
            case["text"].as_str().expect("text"),
            similarity,
        );
        match case.get("error") {
            Some(error) => assert_eq!(
                read.expect_err(&name.to_string()),
                error.as_str().expect("error"),
                "{name}"
            ),
            None => {
                let reply = read.unwrap_or_else(|e| panic!("{name}: {e}"));
                assert_eq!(reply.to_json(), case["expected"], "{name}");
                let in_quotes: Vec<bool> = reply
                    .registry_ids
                    .iter()
                    .map(|r| r.id_in_quotes())
                    .collect();
                let expected = case.get("ids_in_quotes").cloned().unwrap_or(json!([]));
                assert_eq!(json!(in_quotes), expected, "{name}");
                assert_eq!(
                    TransparencyReply::from_json(&case["expected"]),
                    Ok(reply),
                    "{name}"
                );
            }
        }
        let warned = log_capture::take(TARGET)
            .iter()
            .filter(|r| r.level == Level::Warn)
            .count();
        assert_eq!(warned as u64, case["warnings"], "{name}");
    }
}
