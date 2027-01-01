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

//! The prices in use: fetched when the app asks, and kept in its file (#996).
//!
//! bmlib never fetches a price by itself. An app calls [`refresh_prices`] when a
//! key is saved and at each start, and a call is then costed at the prices its
//! provider charged at the last refresh. Python's `bmlib/llm/price_book.py`
//! writes and reads the same file.

use super::openrouter_prices::{
    find_row, is_whole, price_url, read_price_list, ListedPrice, PriceList,
};
use super::pricing::{provider_is_local, ModelPricing};
use crate::atomic::atomic_write;
use crate::publications::fetchers::registry::HttpClient;
use chrono::{DateTime, SecondsFormat, SubsecRound, Utc};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::io::ErrorKind;
use std::path::Path;
use std::sync::{Mutex, MutexGuard, PoisonError};

/// The largest reply read. A provider's list is about 100 KB.
pub const MAX_REPLY_BYTES: usize = 5_000_000;

const FILE_FORMAT: &str = "bmlib.llm_prices";
const FILE_VERSION: i64 = 1;
const MINUTES_PER_DAY: u16 = 24 * 60;
/// Python's logger name for this module.
const LOG: &str = "bmlib.llm.price_book";

/// What [`refresh_prices`] did.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PriceRefreshStatus {
    /// Fetched, and in use.
    Updated,
    /// Not fetched; the prices known before, if any, stay in use.
    Failed,
    /// A local provider: free, and no request was made.
    NotNeeded,
    /// No price source for this provider; no request was made.
    Unsupported,
}

/// The outcome of [`refresh_prices`].
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PriceRefresh {
    /// What happened.
    pub status: PriceRefreshStatus,
    /// When the prices now in use were fetched.
    pub prices_as_of: Option<DateTime<Utc>>,
    /// How many models they price.
    pub models: usize,
    /// Why the prices were not fetched, or not saved.
    pub detail: Option<String>,
}

/// One provider's prices, and when they were fetched.
#[derive(Debug, Clone, PartialEq)]
pub struct FetchedPrices {
    /// When they were fetched.
    pub fetched_at: DateTime<Utc>,
    /// One row per model.
    pub rows: Vec<ListedPrice>,
}

struct Book {
    /// The prices in use, by provider.
    prices: BTreeMap<String, FetchedPrices>,
    /// The models already said to have no price.
    unpriced_said: BTreeSet<(String, String)>,
}

/// Covers the file: reading it, merging into it and writing it are one step.
/// Taken before [`BOOK`], never after it.
static FILE: Mutex<()> = Mutex::new(());

/// Every chat takes this lock, so it is never held during I/O.
static BOOK: Mutex<Book> = Mutex::new(Book {
    prices: BTreeMap::new(),
    unpriced_said: BTreeSet::new(),
});

fn book() -> MutexGuard<'static, Book> {
    BOOK.lock().unwrap_or_else(PoisonError::into_inner)
}

/// Fetch what `provider` charges now, and use it for every later call.
///
/// Blocks for as long as the request takes, so call it off a UI thread. The
/// prices saved at `path` are in use while it runs, and stay in use if it fails.
/// The request names the provider to OpenRouter and nothing else: no key, nothing
/// about the user. Its time limit and `User-Agent` are `http`'s, so give it a
/// client that carries no contact address (`bmlib::http::UreqClient::new()` carries none).
///
/// `path` is where the prices are kept between runs, one file for all providers;
/// without it they last for the process. Two processes must not share a file: the
/// last to write wins.
///
/// A network, server, format or file fault is reported in the answer and as one
/// WARNING, never as an error.
pub fn refresh_prices(http: &dyn HttpClient, provider: &str, path: Option<&Path>) -> PriceRefresh {
    let name = provider_name(provider);
    let Some(url) = price_url(&name) else {
        let free = provider_is_local(&name);
        return PriceRefresh {
            status: if free {
                PriceRefreshStatus::NotNeeded
            } else {
                PriceRefreshStatus::Unsupported
            },
            prices_as_of: None,
            models: 0,
            detail: (!free).then(|| format!("no price source for {name}")),
        };
    };
    if let Some(path) = path {
        load(path);
    }
    let prices = match fetch(http, &name, &url) {
        Ok(prices) => prices,
        Err(why) => {
            log::warn!(target: LOG, "The prices of {name} were not refreshed: {why}");
            return outcome(PriceRefreshStatus::Failed, &name, Some(why));
        }
    };
    if !prices.unread.is_empty() {
        log::warn!(
            target: LOG,
            "OpenRouter's price could not be read for {} models of {name}: {}",
            prices.unread.len(),
            prices.unread.join(", ")
        );
    }
    let fetched = FetchedPrices {
        fetched_at: Utc::now().trunc_subsecs(0),
        rows: prices.rows,
    };
    let mut detail = None;
    {
        let _file = FILE.lock().unwrap_or_else(PoisonError::into_inner);
        book().prices.insert(name.clone(), fetched.clone());
        if let Some(path) = path {
            if let Err(error) = save(path, &name, &fetched) {
                detail = Some(format!("the prices were not saved: {error}"));
                log::warn!(target: LOG, "The prices of {name} are in use but not saved: {error}");
            }
        }
    }
    outcome(PriceRefreshStatus::Updated, &name, detail)
}

/// The fetched or saved price of `model`, or `None` if none is known.
#[must_use]
pub fn fetched_price(provider: &str, model: &str) -> Option<ModelPricing> {
    let name = provider_name(provider);
    let book = book();
    find_row(&name, model, &book.prices.get(&name)?.rows).map(|row| row.pricing.clone())
}

/// Warn that the cost of `model` is not known, once per process.
pub(crate) fn say_unpriced(provider: &str, model: &str) {
    let name = provider_name(provider);
    if book()
        .unpriced_said
        .insert((name.clone(), model.to_string()))
    {
        log::warn!(
            target: LOG,
            "No price is known for {name}:{model}, so the cost of its calls is unknown"
        );
    }
}

/// Forget every fetched price (for tests). Saved files are left alone.
pub fn reset_prices() {
    let mut book = book();
    book.prices.clear();
    book.unpriced_said.clear();
}

pub(crate) fn provider_name(provider: &str) -> String {
    provider.trim().to_lowercase()
}

fn outcome(status: PriceRefreshStatus, name: &str, detail: Option<String>) -> PriceRefresh {
    let book = book();
    let known = book.prices.get(name);
    PriceRefresh {
        status,
        prices_as_of: known.map(|prices| prices.fetched_at),
        models: known.map_or(0, |prices| prices.rows.len()),
        detail,
    }
}

fn fetch(http: &dyn HttpClient, name: &str, url: &str) -> Result<PriceList, String> {
    let response = http.get(url).map_err(|error| error.to_string())?;
    if !response.is_success() {
        return Err(format!("HTTP {}", response.status));
    }
    if response.body.len() > MAX_REPLY_BYTES {
        return Err(format!(
            "the price list is larger than {MAX_REPLY_BYTES} bytes"
        ));
    }
    let text = std::str::from_utf8(&response.body)
        .map_err(|_| "the price list is not UTF-8".to_string())?;
    read_price_list(name, text).map_err(|error| error.to_string())
}

/// Use the prices saved at `path`, where they are newer than those in use.
fn load(path: &Path) {
    let _file = FILE.lock().unwrap_or_else(PoisonError::into_inner);
    let saved = match read_file(path) {
        Ok(saved) => saved,
        Err(error) if error.kind() == ErrorKind::NotFound => return,
        Err(error) => {
            let path = path.display();
            log::warn!(target: LOG, "The saved prices at {path} are not used: {error}");
            return;
        }
    };
    let mut book = book();
    for (name, prices) in saved {
        let known = book.prices.get(&name);
        if known.is_none_or(|known| prices.fetched_at > known.fetched_at) {
            book.prices.insert(name, prices);
        }
    }
}

/// Put one provider's prices into the file, keeping the others'.
fn save(path: &Path, name: &str, prices: &FetchedPrices) -> std::io::Result<()> {
    // Absent, or `load` has said what is wrong with it.
    let mut saved = read_file(path).unwrap_or_default();
    saved.insert(name.to_string(), prices.clone());
    if let Some(folder) = path.parent() {
        std::fs::create_dir_all(folder)?;
    }
    atomic_write(path, render_saved_prices(&saved).as_bytes())
}

fn read_file(path: &Path) -> std::io::Result<BTreeMap<String, FetchedPrices>> {
    let text = std::fs::read_to_string(path)?;
    read_saved_prices(&text).map_err(|why| std::io::Error::new(ErrorKind::InvalidData, why))
}

#[derive(Serialize, Deserialize)]
struct Document {
    format: String,
    version: i64,
    providers: BTreeMap<String, Entry>,
}

#[derive(Serialize, Deserialize)]
struct Entry {
    fetched_at: String,
    rows: Vec<Row>,
}

#[derive(Serialize, Deserialize)]
struct Row {
    id: String,
    created: i64,
    pricing: ModelPricing,
}

/// The file [`refresh_prices`] keeps, as text.
#[must_use]
pub fn render_saved_prices(saved: &BTreeMap<String, FetchedPrices>) -> String {
    let entry = |prices: &FetchedPrices| Entry {
        fetched_at: prices
            .fetched_at
            .to_rfc3339_opts(SecondsFormat::Secs, false),
        rows: prices
            .rows
            .iter()
            .map(|row| Row {
                id: row.id.clone(),
                created: row.created,
                pricing: row.pricing.clone(),
            })
            .collect(),
    };
    let document = Document {
        format: FILE_FORMAT.to_string(),
        version: FILE_VERSION,
        providers: saved
            .iter()
            .map(|(name, prices)| (name.clone(), entry(prices)))
            .collect(),
    };
    serde_json::to_string(&document).expect("string keys and finite numbers are JSON")
}

/// Read a file [`refresh_prices`] wrote: the prices by provider.
///
/// # Errors
///
/// It is not such a file, or any part of it cannot be read.
pub fn read_saved_prices(text: &str) -> Result<BTreeMap<String, FetchedPrices>, String> {
    let document: Document = serde_json::from_str(text).map_err(|error| error.to_string())?;
    if document.format != FILE_FORMAT {
        return Err("not a file of bmlib's saved prices".into());
    }
    if document.version != FILE_VERSION {
        let version = document.version;
        return Err(format!(
            "version {version} of the saved prices is not known"
        ));
    }
    let read = |(name, entry): (String, Entry)| {
        let fetched_at = DateTime::parse_from_rfc3339(&entry.fetched_at)
            .map_err(|error| format!("fetched_at {:?}: {error}", entry.fetched_at))?
            .with_timezone(&Utc);
        let rows = entry
            .rows
            .into_iter()
            .map(|row| {
                if !(is_whole(row.created) && is_sound(&row.pricing)) {
                    return Err(format!("the saved price of {} cannot be read", row.id));
                }
                Ok(ListedPrice {
                    id: row.id,
                    created: row.created,
                    pricing: row.pricing,
                })
            })
            .collect::<Result<_, String>>()?;
        Ok((name, FetchedPrices { fetched_at, rows }))
    };
    document.providers.into_iter().map(read).collect()
}

/// Whether every price is a price and every condition one that can hold.
fn is_sound(pricing: &ModelPricing) -> bool {
    let costs = |input: f64, output: f64, cached: Option<f64>, written: Option<f64>| {
        [Some(input), Some(output), cached, written]
            .into_iter()
            .flatten()
            .all(|cost| cost.is_finite() && cost >= 0.0)
    };
    costs(
        pricing.input_cost,
        pricing.output_cost,
        pricing.cached_input_cost,
        pricing.cache_write_cost,
    ) && pricing.rules.iter().all(|rule| {
        costs(
            rule.input_cost,
            rule.output_cost,
            rule.cached_input_cost,
            rule.cache_write_cost,
        ) && is_whole(rule.min_prompt_tokens)
            && rule.utc_days.iter().all(|day| *day < 7)
            && rule.utc_start.is_some() == rule.utc_end.is_some()
            && [rule.utc_start, rule.utc_end]
                .into_iter()
                .flatten()
                .all(|minute| minute < MINUTES_PER_DAY)
    })
}
