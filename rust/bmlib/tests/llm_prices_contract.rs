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

//! The shared price contract, `tests/fixtures/llm_prices.json` (#996).
//!
//! The same file Python's `tests/test_llm_prices_contract.py` asserts.

#[path = "common/scripted_http.rs"]
mod scripted_http;

use bmlib::llm::openrouter_prices::{find_row, price_url, read_price_list, ListedPrice};
use bmlib::llm::price_book::{read_saved_prices, render_saved_prices};
use bmlib::llm::pricing::{call_cost, cost_of, ModelPricing, TokenCounts};
use bmlib::llm::{provider_specs, refresh_prices, LLMResponse, PriceRefreshStatus, Target};
use bmlib::publications::fetchers::FetchError;
use chrono::{DateTime, Utc};
use scripted_http::ScriptedClient;
use serde_json::Value;

const FIXTURE: &str = include_str!("../../../tests/fixtures/llm_prices.json");

/// Run every case of a section, which must not be empty, and report all failures.
fn each(section: &str, check: impl Fn(&Value) -> Result<(), String>) {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
    let cases = fixture[section].as_array().expect("a list of cases");
    assert!(!cases.is_empty(), "{section}");
    let failures: Vec<String> = cases
        .iter()
        .filter_map(|case| {
            let name = case["name"].as_str().expect("a name");
            check(case).err().map(|why| format!("{name}: {why}"))
        })
        .collect();
    assert!(failures.is_empty(), "{section}:\n{}", failures.join("\n"));
}

fn close(a: f64, b: f64) -> bool {
    a == b || (a - b).abs() <= a.abs().max(b.abs()) * 1e-12
}

fn close_opt(a: Option<f64>, b: Option<f64>) -> bool {
    match (a, b) {
        (Some(a), Some(b)) => close(a, b),
        (a, b) => a == b,
    }
}

/// Prices within rounding; conditions exactly.
fn same_pricing(got: &ModelPricing, want: &ModelPricing) -> bool {
    close(got.input_cost, want.input_cost)
        && close(got.output_cost, want.output_cost)
        && close_opt(got.cached_input_cost, want.cached_input_cost)
        && close_opt(got.cache_write_cost, want.cache_write_cost)
        && got.rules.len() == want.rules.len()
        && got.rules.iter().zip(&want.rules).all(|(got, want)| {
            close(got.input_cost, want.input_cost)
                && close(got.output_cost, want.output_cost)
                && close_opt(got.cached_input_cost, want.cached_input_cost)
                && close_opt(got.cache_write_cost, want.cache_write_cost)
                && got.min_prompt_tokens == want.min_prompt_tokens
                && got.utc_days == want.utc_days
                && (got.utc_start, got.utc_end) == (want.utc_start, want.utc_end)
        })
}

fn pricing(raw: &Value) -> ModelPricing {
    serde_json::from_value(raw.clone()).expect("a pricing")
}

fn moment(raw: &Value) -> DateTime<Utc> {
    DateTime::parse_from_rfc3339(raw.as_str().expect("a moment"))
        .expect("RFC 3339")
        .with_timezone(&Utc)
}

fn rows(raw: &Value) -> Vec<(String, i64, ModelPricing)> {
    let rows = raw.as_array().expect("rows").iter();
    rows.map(|row| {
        (
            row["id"].as_str().expect("an id").to_string(),
            row["created"].as_i64().expect("created"),
            pricing(&row["pricing"]),
        )
    })
    .collect()
}

fn same_rows(got: &[ListedPrice], want: &[(String, i64, ModelPricing)]) -> bool {
    got.len() == want.len()
        && got.iter().zip(want).all(|(got, (id, created, price))| {
            got.id == *id && got.created == *created && same_pricing(&got.pricing, price)
        })
}

fn text_of(case: &Value, text: &str, json: &str) -> String {
    case.get(text)
        .and_then(Value::as_str)
        .map_or_else(|| case[json].to_string(), str::to_string)
}

#[test]
fn costs() {
    each("costs", |case| {
        let count = |key: &str| case.get(key).and_then(Value::as_i64).unwrap_or(0);
        let tokens = TokenCounts {
            input: count("input_tokens"),
            output: count("output_tokens"),
            cached_input: count("cached_input_tokens"),
            cache_write: count("cache_write_tokens"),
        };
        let got = cost_of(&pricing(&case["pricing"]), &tokens, moment(&case["at"]));
        let want = case["cost"].as_f64().expect("a cost");
        close(got, want).then_some(()).ok_or(format!("{got}"))
    });
}

#[test]
fn replies() {
    each("replies", |case| {
        let provider = case["provider"].as_str().expect("a provider");
        let got = read_price_list(provider, &text_of(case, "reply_text", "reply"));
        match (got, case.get("error").and_then(Value::as_str)) {
            (Err(error), Some(want)) if error.to_string().contains(want) => Ok(()),
            (Ok(list), None)
                if same_rows(&list.rows, &rows(&case["rows"]))
                    && serde_json::json!(list.unread) == case["unread"] =>
            {
                Ok(())
            }
            (got, _) => Err(format!("{got:?}")),
        }
    });
}

#[test]
fn names() {
    each("names", |case| {
        let listed = case["listed"].as_array().expect("rows").iter();
        let mut listed: Vec<ListedPrice> = listed
            .map(|row| ListedPrice {
                id: row["id"].as_str().expect("an id").to_string(),
                created: row["created"].as_i64().expect("created"),
                pricing: ModelPricing::default(),
            })
            .collect();
        let provider = case["provider"].as_str().expect("a provider");
        let model = case["model"].as_str().expect("a model");
        // In either order: the newest is asked for, not the first.
        for _ in 0..2 {
            let found = find_row(provider, model, &listed).map(|row| row.id.as_str());
            if found != case["id"].as_str() {
                return Err(format!("{found:?}"));
            }
            listed.reverse();
        }
        Ok(())
    });
}

/// Python writes and reads the same files, so a file either wrote serves both.
#[test]
fn saved_files() {
    each("saved_files", |case| {
        let got = read_saved_prices(&text_of(case, "text", "file"));
        let (Ok(saved), None) = (&got, case.get("refused")) else {
            return match (got, case.get("refused")) {
                (Err(_), Some(_)) => Ok(()),
                (got, _) => Err(format!("{got:?}")),
            };
        };
        let want = case["providers"].as_object().expect("providers");
        let same = saved.len() == want.len()
            && want.iter().all(|(name, entry)| {
                saved.get(name).is_some_and(|got| {
                    got.fetched_at == moment(&entry["fetched_at"])
                        && same_rows(&got.rows, &rows(&entry["rows"]))
                })
            });
        if !same {
            return Err(format!("{saved:?}"));
        }
        let again = read_saved_prices(&render_saved_prices(saved)).map_err(|e| e.to_string())?;
        (again == *saved).then_some(()).ok_or(format!("{again:?}"))
    });
}

/// A file with every member, written back, is the file Python wrote.
#[test]
fn a_saved_file_is_written_as_python_writes_it() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
    let file = &fixture["saved_files"][0]["file"];
    let saved = read_saved_prices(&file.to_string()).expect("the good file");
    let written: Value = serde_json::from_str(&render_saved_prices(&saved)).expect("JSON");
    assert_eq!(&written, file);
}

/// The only test of this binary that uses the process's prices.
#[test]
fn calls() {
    let fixture: Value = serde_json::from_str(FIXTURE).expect("the fixture is JSON");
    let path = std::env::temp_dir().join(format!("bmlib-prices-{}.json", std::process::id()));
    std::fs::write(&path, fixture["call_prices"].to_string()).expect("written");
    let down = ScriptedClient::new(vec![Err(FetchError::Transport("no network".into()))]);
    let refreshed = refresh_prices(down.as_ref(), "deepseek", Some(&path));
    std::fs::remove_file(&path).expect("removed");
    assert_eq!(refreshed.status, PriceRefreshStatus::Failed);

    let specs = provider_specs();
    each("calls", |case| {
        let provider = case["provider"].as_str().expect("a provider");
        let spec = &specs[provider];
        let text = |key: &str| case.get(key).and_then(Value::as_str);
        let own = format!(
            "{}{}",
            spec.base_url,
            text("base_url_suffix").unwrap_or_default()
        );
        let target = Target {
            provider: provider.to_string(),
            model: case["model"].as_str().expect("a model").to_string(),
            protocol: spec.protocol,
            base_url: text("base_url").map_or(own, str::to_string),
            api_key: None,
        };
        let usage = &case["response"];
        let count = |key: &str| usage.get(key).and_then(Value::as_i64).unwrap_or(0);
        let response = LLMResponse {
            input_tokens: count("input_tokens"),
            output_tokens: count("output_tokens"),
            cached_input_tokens: count("cached_input_tokens"),
            cache_write_tokens: count("cache_write_tokens"),
            stop_reason: usage
                .get("stop_reason")
                .and_then(Value::as_str)
                .map(str::to_string),
            ..LLMResponse::default()
        };
        let got = call_cost(&target, &response, moment(&case["at"]));
        close_opt(got, case["cost"].as_f64())
            .then_some(())
            .ok_or(format!("{got:?}"))
    });
}

#[test]
fn the_request_names_one_provider() {
    let url = |name| price_url(name).expect("a price source");
    let base = "https://openrouter.ai/api/v1/models?providers=";
    assert_eq!(url("anthropic"), format!("{base}anthropic"));
    assert_eq!(url("openai"), format!("{base}openai"));
    assert_eq!(url("deepseek"), format!("{base}deepseek"));
    assert_eq!(url("mistral"), format!("{base}mistral"));
    assert_eq!(url("gemini"), format!("{base}Google%20AI%20Studio"));
    assert_eq!(price_url("ollama"), None);
}
