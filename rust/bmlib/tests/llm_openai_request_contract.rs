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

//! The shared OpenAI request contract, `tests/fixtures/openai_request.json`
//! (the file Python's `tests/test_openai_request_contract.py` reads; #999, #730).

use bmlib::llm::{
    chat_body, is_reasoning_model, provider_specs, resolve_target, ChatRequest, LLMMessage,
    LLMToolDefinition,
};
use serde_json::{json, Map, Value};

const FIXTURE: &str = include_str!("../../../tests/fixtures/openai_request.json");

fn fixture() -> Value {
    serde_json::from_str(FIXTURE).expect("fixture is JSON")
}

#[test]
fn every_case() {
    let fx = fixture();
    let checked: Vec<&str> = (fx["checked"].as_array().unwrap().iter())
        .map(|field| field.as_str().unwrap())
        .collect();
    for case in fx["cases"].as_array().unwrap() {
        let name = case["name"].as_str().unwrap();
        let (provider, model) = (
            case["provider"].as_str().unwrap(),
            case["model"].as_str().unwrap(),
        );
        let mut request = ChatRequest::new(vec![LLMMessage::user("hi")])
            .with_model(format!("{provider}:{model}"));
        request.max_tokens = 256;
        request.temperature = 0.5;
        request.top_p = Some(0.9);
        // Python's `think` value as the text Rust carries it in.
        request.think = match &case["think"] {
            Value::Null => None,
            Value::String(text) => Some(text.clone()),
            other => Some(other.to_string()),
        };
        if case["tools"].as_bool().unwrap() {
            let tool = LLMToolDefinition::new("add", "Add", json!({"type": "object"}));
            request.tools = Some(vec![tool]);
        }
        let target = resolve_target(&request, "ollama", None, Some("k")).expect(name);
        let body = chat_body(&request, &target);
        let sent: Map<String, Value> = (body.as_object().unwrap().iter())
            .filter(|(field, _)| checked.contains(&field.as_str()))
            .map(|(field, value)| (field.clone(), value.clone()))
            .collect();
        assert_eq!(Value::Object(sent), case["fields"], "{name}");
        assert_eq!(
            is_reasoning_model(provider, model),
            case["fields"].get("max_completion_tokens").is_some(),
            "{name}"
        );
    }
}

#[test]
fn the_default_model() {
    assert_eq!(
        provider_specs()["openai"].default_model,
        fixture()["default_model"]
    );
}
