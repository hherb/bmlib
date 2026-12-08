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

//! The shared JATS encoding contract (#762) — the same file Python's
//! `tests/test_jats_encoding_contract.py` asserts against: a document's bytes
//! are decoded as expat decodes them, for expat's six encodings, and any other
//! declared name is refused.

use bmlib::fulltext::jats_reader::{decode, parse, refused_encoding};
use serde_json::Value;

const FIXTURE: &str = include_str!("../../../tests/fixtures/jats_encodings.json");

/// `text` encoded as the fixture's `encode` names it.
fn encode(text: &str, encoding: &str) -> Vec<u8> {
    match encoding {
        "utf-8" => text.as_bytes().to_vec(),
        "utf-16-le" => text.encode_utf16().flat_map(u16::to_le_bytes).collect(),
        "utf-16-be" => text.encode_utf16().flat_map(u16::to_be_bytes).collect(),
        "latin-1" => text
            .chars()
            .map(|c| u8::try_from(u32::from(c)).expect("a Latin-1 character"))
            .collect(),
        other => panic!("unknown encoding {other}"),
    }
}

fn document(fixture: &Value, case: &Value) -> Vec<u8> {
    let bom: &[u8] = match case["bom"].as_str().unwrap() {
        "" => b"",
        "utf-8" => b"\xef\xbb\xbf",
        "utf-16-le" => b"\xff\xfe",
        "utf-16-be" => b"\xfe\xff",
        other => panic!("unknown byte-order mark {other}"),
    };
    let text = format!(
        "{}{}",
        case["declaration"].as_str().unwrap_or(""),
        fixture["template"]
            .as_str()
            .unwrap()
            .replace("{title}", case["title"].as_str().unwrap())
    );
    [bom, &encode(&text, case["encode"].as_str().unwrap())].concat()
}

#[test]
fn contract_case() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
    let cases = fixture["cases"].as_array().expect("cases");
    assert!(cases.len() >= 35, "the fixture lost its cases");
    let named = cases
        .iter()
        .filter(|c| c["expect"].get("refused_encoding").is_some())
        .count();
    assert!(named >= 9, "the fixture lost its refused names");
    for case in cases {
        let name = case["name"].as_str().unwrap();
        let bytes = document(&fixture, case);
        // The name the library's identifier check fails closed on (#849).
        assert_eq!(
            refused_encoding(&bytes).as_deref(),
            case["expect"]["refused_encoding"].as_str(),
            "{name}"
        );
        if case["expect"]["refused"].as_bool() == Some(true) {
            // The decoder's refusal, or the parser's for a processing
            // instruction named `xml` (#850): the template itself parses.
            let parsed = decode(&bytes).and_then(|xml| parse(&xml));
            assert!(parsed.is_err(), "{name}: parsed as {parsed:?}");
        } else {
            let parsed = decode(&bytes).and_then(|xml| parse(&xml));
            let title = case["expect"]["title"].as_str().unwrap();
            assert_eq!(parsed.expect(name).title, title, "{name}");
        }
    }
}

#[test]
fn utf16_bytes_that_do_not_decode_are_refused() {
    // An odd byte count, and a lone high surrogate (U+D800) before `<a/>`.
    for bytes in [
        &b"\xff\xfe<\x00a\x00/\x00>\x00\x00"[..],
        b"\xff\xfe\x00\xd8<\x00a\x00/\x00>\x00",
    ] {
        assert!(decode(bytes).is_err(), "{bytes:?}");
    }
}

#[test]
fn a_utf8_document_is_borrowed_not_copied() {
    let bytes = b"<?xml version=\"1.0\" encoding=\"UTF-8\"?><a>Caf\xc3\xa9</a>";
    assert!(matches!(decode(bytes), Ok(std::borrow::Cow::Borrowed(_))));
}

#[test]
fn a_processing_instruction_named_xml_is_refused_anywhere() {
    // #850: expat refuses the target `xml` in any case, in the body and after
    // the root too; `xml-stylesheet` is an ordinary target.
    for xml in [
        "<article><body><?XmL x?><p>x</p></body></article>",
        "<article><body><p>x</p></body></article><?Xml x?>",
    ] {
        assert!(parse(xml).is_err(), "{xml}");
    }
    assert!(parse("<article><body><?xml-stylesheet x?><p>x</p></body></article>").is_ok());
}
