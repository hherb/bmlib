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

//! The prices an app fetches, keeps and saves (#996), as Python's
//! `tests/test_llm_pricing.py` states them.
//!
//! The prices in use are the process's, so every test here holds one lock.

#[path = "common/log_capture.rs"]
#[allow(dead_code)]
mod log_capture;

use bmlib::llm::price_book::{fetched_price, read_saved_prices};
use bmlib::llm::pricing::{calculate_cost, call_cost, model_pricing};
use bmlib::llm::{
    provider_specs, refresh_prices, reset_prices, LLMResponse, PriceRefresh, PriceRefreshStatus,
    Target,
};
use bmlib::publications::fetchers::{FetchError, HttpClient, HttpResponse};
use chrono::{DateTime, TimeZone, Utc};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::{Barrier, Mutex, MutexGuard, PoisonError};
use std::time::Duration;

static ONE_AT_A_TIME: Mutex<()> = Mutex::new(());

/// An empty price book, and a folder of this test's own.
struct Fresh {
    folder: PathBuf,
    _lock: MutexGuard<'static, ()>,
}

impl Fresh {
    fn new(test: &str) -> Self {
        let lock = ONE_AT_A_TIME.lock().unwrap_or_else(PoisonError::into_inner);
        let folder = std::env::temp_dir().join(format!("bmlib-{test}-{}", std::process::id()));
        std::fs::create_dir_all(&folder).expect("a folder");
        reset_prices();
        log_capture::start();
        Fresh {
            folder,
            _lock: lock,
        }
    }

    fn path(&self) -> PathBuf {
        self.folder.join("prices.json")
    }

    fn files(&self) -> usize {
        std::fs::read_dir(&self.folder).expect("the folder").count()
    }
}

impl Drop for Fresh {
    fn drop(&mut self) {
        reset_prices();
        let _ = std::fs::remove_dir_all(&self.folder);
    }
}

/// A transport whose GET is a closure.
struct Get<F>(F);

impl<F: Fn(&str) -> Result<HttpResponse, FetchError>> HttpClient for Get<F> {
    fn get(&self, url: &str) -> Result<HttpResponse, FetchError> {
        self.0(url)
    }
}

const NAMES: [(&str, &str); 2] = [
    ("deepseek", "deepseek/deepseek-v9"),
    ("openai", "openai/gpt-x"),
];

fn reply(provider: &str) -> Value {
    let (_, id) = NAMES
        .iter()
        .find(|(name, _)| *name == provider)
        .expect("a name");
    let row = json!({"id": id, "created": 5,
        "pricing": {"prompt": "0.000002", "completion": "0.000008"}});
    json!({"data": [row], "total_count": 1, "links": {"next": null}})
}

fn answer_each(url: &str) -> Result<HttpResponse, FetchError> {
    let provider = url.split("providers=").nth(1).expect("a provider");
    Ok(HttpResponse::ok_text(reply(provider).to_string()))
}

fn down(_: &str) -> Result<HttpResponse, FetchError> {
    Err(FetchError::Transport("no route".into()))
}

fn refresh(
    get: impl Fn(&str) -> Result<HttpResponse, FetchError>,
    provider: &str,
    path: Option<&Path>,
) -> PriceRefresh {
    refresh_prices(&Get(get), provider, path)
}

fn input_cost(provider: &str, model: &str) -> Option<f64> {
    fetched_price(provider, model).map(|price| (price.input_cost * 1e6).round() / 1e6)
}

fn warnings() -> Vec<String> {
    log_capture::take_lines("bmlib.llm")
        .into_iter()
        .filter(|line| line.starts_with("WARNING"))
        .collect()
}

/// Prices of 400 days ago, as a refresh then saved them.
fn write_old_prices(path: &Path) {
    let row = json!({"id": "deepseek/deepseek-v9", "created": 1,
        "pricing": {"input_cost": 7, "output_cost": 9}});
    let saved = json!({"format": "bmlib.llm_prices", "version": 1, "providers": {
        "deepseek": {"fetched_at": "2025-11-27T09:00:00+00:00", "rows": [row]}}});
    std::fs::write(path, saved.to_string()).expect("written");
}

fn saved_providers(path: &Path) -> Vec<String> {
    let text = std::fs::read_to_string(path).expect("the file");
    read_saved_prices(&text)
        .expect("readable")
        .into_keys()
        .collect()
}

#[test]
fn fetched_prices_are_in_use_and_saved() {
    let fresh = Fresh::new("saved");
    let path = fresh.folder.join("new").join("prices.json");
    let before = Utc::now() - chrono::TimeDelta::seconds(1);
    let result = refresh(answer_each, "DeepSeek", Some(&path));
    assert_eq!(result.status, PriceRefreshStatus::Updated);
    assert_eq!((result.models, &result.detail), (1, &None));
    let as_of = result.prices_as_of.expect("a date");
    assert!(before <= as_of && as_of <= Utc::now());
    assert_eq!(input_cost("DeepSeek", "deepseek-v9"), Some(2.0));
    assert_eq!(input_cost("deepseek", "deepseek-v8"), None);
    assert_eq!(input_cost("openai", "gpt-x"), None);
    let text = std::fs::read_to_string(&path).expect("saved");
    let saved = read_saved_prices(&text).expect("readable");
    assert_eq!(saved["deepseek"].fetched_at, as_of);
    // Published, with no temporary file left beside it.
    assert_eq!(
        std::fs::read_dir(path.parent().expect("new"))
            .expect("new")
            .count(),
        1
    );
    assert_eq!(warnings(), Vec::<String>::new());
}

#[test]
fn another_providers_saved_prices_are_kept() {
    let fresh = Fresh::new("kept");
    refresh(answer_each, "openai", Some(&fresh.path()));
    reset_prices(); // the next start of the app
    refresh(answer_each, "deepseek", Some(&fresh.path()));
    assert_eq!(saved_providers(&fresh.path()), ["deepseek", "openai"]);
    assert_eq!(input_cost("openai", "gpt-x"), Some(2.0));
}

#[test]
fn two_providers_at_once_are_both_kept() {
    let fresh = Fresh::new("at-once");
    let both_asked = Barrier::new(2);
    std::thread::scope(|scope| {
        for (provider, _) in NAMES {
            let (path, both_asked) = (fresh.path(), &both_asked);
            scope.spawn(move || {
                let get = |url: &str| {
                    both_asked.wait();
                    answer_each(url)
                };
                refresh(get, provider, Some(&path))
            });
        }
    });
    assert_eq!(saved_providers(&fresh.path()), ["deepseek", "openai"]);
}

#[test]
fn a_model_left_out_is_named_once() {
    let _fresh = Fresh::new("left-out");
    let mut listed = reply("deepseek");
    let odd = json!({"id": "deepseek/odd-1", "created": 1, "pricing": {}});
    listed["data"].as_array_mut().expect("rows").push(odd);
    listed["total_count"] = json!(2);
    let result = refresh(
        |_| Ok(HttpResponse::ok_text(listed.to_string())),
        "deepseek",
        None,
    );
    assert_eq!(result.models, 1);
    let warned = warnings();
    assert_eq!(warned.len(), 1);
    assert!(warned[0].contains("deepseek/odd-1"), "{warned:?}");
}

#[test]
fn no_request_is_made_where_there_is_nothing_to_ask() {
    let fresh = Fresh::new("no-request");
    for (provider, status) in [
        ("ollama", PriceRefreshStatus::NotNeeded),
        ("omlx", PriceRefreshStatus::NotNeeded),
        ("acme", PriceRefreshStatus::Unsupported),
    ] {
        let result = refresh(
            |_| panic!("a request was made"),
            provider,
            Some(&fresh.path()),
        );
        assert_eq!(result.status, status, "{provider}");
        assert_eq!((result.models, result.prices_as_of), (0, None));
    }
    assert_eq!(fresh.files(), 0);
}

#[test]
fn a_failure_leaves_the_saved_prices_in_use() {
    let too_large = || HttpResponse::ok(vec![b' '; 5_000_001]);
    type Case = (
        &'static str,
        Box<dyn Fn(&str) -> Result<HttpResponse, FetchError>>,
    );
    let cases: [Case; 5] = [
        ("no route", Box::new(down)),
        (
            "500",
            Box::new(|_| Ok(HttpResponse::from_bytes(500, Vec::new()))),
        ),
        (
            "not JSON",
            Box::new(|_| Ok(HttpResponse::ok_text("<html>"))),
        ),
        ("not UTF-8", Box::new(|_| Ok(HttpResponse::ok(vec![0xff])))),
        ("larger than", Box::new(move |_| Ok(too_large()))),
    ];
    for (reason, get) in cases {
        let fresh = Fresh::new("failure");
        write_old_prices(&fresh.path());
        let before = std::fs::read(fresh.path()).expect("the file");
        let result = refresh(get, "deepseek", Some(&fresh.path()));
        assert_eq!(
            (result.status, result.models),
            (PriceRefreshStatus::Failed, 1)
        );
        let old = Utc.with_ymd_and_hms(2025, 11, 27, 9, 0, 0).single();
        assert_eq!(result.prices_as_of, old);
        let detail = result.detail.expect("a reason");
        assert!(detail.contains(reason), "{detail}");
        assert_eq!(input_cost("deepseek", "deepseek-v9"), Some(7.0));
        assert_eq!(std::fs::read(fresh.path()).expect("the file"), before);
        assert_eq!(warnings().len(), 1, "{reason}");
    }
}

#[test]
fn a_missing_file_is_no_fault_and_an_older_one_replaces_nothing() {
    let fresh = Fresh::new("older");
    let result = refresh(down, "deepseek", Some(&fresh.path()));
    assert_eq!((result.models, result.prices_as_of), (0, None));
    assert_eq!(warnings().len(), 1);
    refresh(answer_each, "deepseek", None);
    write_old_prices(&fresh.path());
    refresh(down, "deepseek", Some(&fresh.path()));
    assert_eq!(input_cost("deepseek", "deepseek-v9"), Some(2.0));
}

#[test]
fn prices_that_cannot_be_saved_are_in_use() {
    let fresh = Fresh::new("unsaved");
    std::fs::write(fresh.folder.join("file"), "").expect("written");
    let inside_a_file = fresh.folder.join("file").join("prices.json");
    let result = refresh(answer_each, "deepseek", Some(&inside_a_file));
    assert_eq!(result.status, PriceRefreshStatus::Updated);
    assert!(result.detail.expect("a reason").contains("not saved"));
    assert_eq!(input_cost("deepseek", "deepseek-v9"), Some(2.0));
    assert!(warnings().iter().any(|line| line.contains("not saved")));
}

#[test]
fn a_damaged_file_is_replaced_with_one_warning() {
    let fresh = Fresh::new("damaged");
    std::fs::write(fresh.path(), b"\xff{").expect("written");
    refresh(answer_each, "deepseek", Some(&fresh.path()));
    assert_eq!(saved_providers(&fresh.path()), ["deepseek"]);
    assert_eq!(warnings().len(), 1);
}

/// A pipe stands for the file: reading it lasts until its writer closes it.
#[cfg(unix)]
#[test]
fn a_chat_does_not_wait_for_a_stalled_disk() {
    let pipe = |path: &Path| {
        let made = std::process::Command::new("mkfifo").arg(path).status();
        assert!(made.expect("mkfifo runs").success());
    };
    for stalled in ["reading", "saving"] {
        let fresh = Fresh::new("stalled");
        let path = fresh.path();
        if stalled == "reading" {
            pipe(&path);
        }
        let (send, answered) = std::sync::mpsc::channel();
        std::thread::scope(|scope| {
            scope.spawn(|| {
                refresh(
                    |url| {
                        if stalled == "reading" {
                            return down(url);
                        }
                        pipe(&path);
                        answer_each(url)
                    },
                    "deepseek",
                    Some(&path),
                )
            });
            // Opens once the refresh reads.
            let writer = loop {
                match std::fs::OpenOptions::new().write(true).open(&path) {
                    Ok(writer) => break writer,
                    Err(_) => std::thread::yield_now(), // the pipe is not made yet
                }
            };
            scope.spawn(move || send.send(fetched_price("openai", "gpt-x")));
            let answer = answered.recv_timeout(Duration::from_secs(5));
            drop(writer);
            assert!(answer.is_ok(), "a chat waited for the {stalled}");
        });
    }
}

#[test]
fn the_saved_prices_are_in_use_while_the_request_runs() {
    let fresh = Fresh::new("meanwhile");
    write_old_prices(&fresh.path());
    let get = |url: &str| {
        let (send, seen) = std::sync::mpsc::channel();
        std::thread::spawn(move || send.send(input_cost("deepseek", "deepseek-v9")));
        let seen = seen
            .recv_timeout(Duration::from_secs(10))
            .expect("not blocked");
        assert_eq!(seen, Some(7.0));
        answer_each(url)
    };
    refresh(get, "deepseek", Some(&fresh.path()));
}

fn target(provider: &str, model: &str) -> Target {
    let spec = &provider_specs()[provider.to_lowercase().as_str()];
    Target {
        provider: provider.to_string(),
        model: model.to_string(),
        protocol: spec.protocol,
        base_url: spec.base_url.to_string(),
        api_key: None,
    }
}

fn million() -> LLMResponse {
    LLMResponse {
        input_tokens: 1_000_000,
        output_tokens: 1_000_000,
        ..LLMResponse::default()
    }
}

fn peak() -> DateTime<Utc> {
    Utc.with_ymd_and_hms(2027, 1, 4, 2, 0, 0)
        .single()
        .expect("a moment")
}

#[test]
fn a_fetched_price_comes_before_the_built_in_one() {
    let _fresh = Fresh::new("first");
    let flash = target("deepseek", "deepseek-flash");
    let cost = |target: &Target| call_cost(target, &million(), peak()).expect("priced");
    assert!((cost(&flash) - 1.5).abs() < 1e-9, "built in");
    let listed = reply("deepseek")
        .to_string()
        .replace("deepseek-v9", "deepseek-v9-flash-0101");
    refresh(
        |_| Ok(HttpResponse::ok_text(listed.clone())),
        "deepseek",
        None,
    );
    assert!((cost(&flash) - 10.0).abs() < 1e-9, "fetched");
    // A model the list does not hold keeps its built-in price.
    assert!((cost(&target("deepseek", "deepseek-v4-pro")) - 5.28).abs() < 1e-9);
}

#[test]
fn every_default_model_has_a_built_in_price() {
    let _fresh = Fresh::new("defaults");
    for (name, spec) in provider_specs() {
        let price = model_pricing(name, spec.default_model).expect(name);
        assert_eq!(price.input_cost > 0.0, !spec.is_local, "{name}");
    }
}

#[test]
fn a_built_in_price_is_found_whatever_the_capitals() {
    let _fresh = Fresh::new("capitals");
    let price = model_pricing("deepseek", "deepseek-flash");
    assert!(price.is_some());
    assert_eq!(model_pricing("DeepSeek", "DeepSeek-Flash"), price);
    assert_eq!(calculate_cost("Ollama", "anything", 5, 5), Some(0.0));
    let call = call_cost(&target("DeepSeek", "DeepSeek-Flash"), &million(), peak());
    assert!(call.is_some());
}

#[test]
fn an_unknown_price_is_said_once_per_model() {
    let _fresh = Fresh::new("said-once");
    for model in ["claude-future-99", "claude-future-99", "claude-future-98"] {
        assert_eq!(
            call_cost(&target("anthropic", model), &million(), peak()),
            None
        );
    }
    let warned = warnings();
    assert_eq!(warned.len(), 2, "{warned:?}");
    assert!(warned[0].contains("anthropic:claude-future-99"));
    // Not where the price is not the reason.
    let mut away = target("openai", "gpt-4o");
    away.base_url = "https://proxy.example".into();
    assert_eq!(call_cost(&away, &million(), peak()), None);
    let unstated = LLMResponse::default();
    assert_eq!(
        call_cost(&target("openai", "gpt-4o"), &unstated, peak()),
        None
    );
    assert_eq!(warnings(), Vec::<String>::new());
}
