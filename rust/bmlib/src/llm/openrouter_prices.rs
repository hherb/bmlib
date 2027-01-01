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

//! OpenRouter's price list for one provider, read and searched (#996).
//!
//! Pure, and held to Python's `bmlib/llm/openrouter_prices.py` by
//! `tests/fixtures/llm_prices.json`; [`super::price_book`] makes the request.
//! OpenRouter is the source because its `providers=` filter answers with the
//! provider's own prices. Without the filter a row holds the price of whichever
//! host it picked.

use super::model_listing::GEMINI_MODEL_PREFIX;
use super::pricing::{ModelPricing, PriceRule};
use regex::Regex;
use serde_json::{Map, Value};
use std::collections::BTreeSet;
use std::sync::OnceLock;

const MODELS_URL: &str = "https://openrouter.ai/api/v1/models?providers=";
const DAYS: [&str; 7] = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
];
const MIDNIGHT: i64 = 2400;
/// The largest whole number JSON readers agree on.
const MAX_WHOLE: i64 = 1 << 53;
/// The names DeepSeek answers with its newest Flash model, and bills as it.
const DEEPSEEK_FLASH_NAMES: [&str; 5] = [
    "deepseek-flash",
    "deepseek-v4-flash",
    "deepseek-v4-flash-vision-exp",
    "deepseek-chat",
    "deepseek-reasoner",
];

/// A reply refused whole: no price in it can be trusted.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PriceListError(pub String);

impl std::fmt::Display for PriceListError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}", self.0)
    }
}

impl std::error::Error for PriceListError {}

/// How OpenRouter names a provider.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct PriceSource {
    /// The provider's name in bmlib.
    pub provider: &'static str,
    /// Its name in the `providers=` filter.
    pub filter_name: &'static str,
    /// What stands in front of its model ids.
    pub author: &'static str,
}

/// The providers whose prices can be fetched.
pub const PRICE_SOURCES: [PriceSource; 5] = [
    PriceSource {
        provider: "anthropic",
        filter_name: "anthropic",
        author: "anthropic",
    },
    PriceSource {
        provider: "openai",
        filter_name: "openai",
        author: "openai",
    },
    PriceSource {
        provider: "deepseek",
        filter_name: "deepseek",
        author: "deepseek",
    },
    PriceSource {
        provider: "mistral",
        filter_name: "mistral",
        author: "mistralai",
    },
    PriceSource {
        provider: "gemini",
        filter_name: "Google AI Studio",
        author: "google",
    },
];

/// The price source of `provider`, a name in lowercase.
#[must_use]
pub fn price_source(provider: &str) -> Option<&'static PriceSource> {
    PRICE_SOURCES.iter().find(|row| row.provider == provider)
}

/// One model's price, with OpenRouter's id and the time it was listed (Unix).
#[derive(Debug, Clone, PartialEq)]
pub struct ListedPrice {
    /// `author/model`.
    pub id: String,
    /// When OpenRouter listed it.
    pub created: i64,
    /// What it costs.
    pub pricing: ModelPricing,
}

/// A provider's prices.
#[derive(Debug, Clone, PartialEq)]
pub struct PriceList {
    /// The models whose price was read.
    pub rows: Vec<ListedPrice>,
    /// The ids of the provider's models whose price could not be read.
    pub unread: Vec<String>,
}

/// The address of one provider's prices, or `None` without a price source.
#[must_use]
pub fn price_url(provider: &str) -> Option<String> {
    let filter = price_source(provider)?.filter_name.replace(' ', "%20");
    Some(format!("{MODELS_URL}{filter}"))
}

/// Read OpenRouter's reply for `provider`.
///
/// Another author's models, a `:` variant (another service) and a model with a
/// fee per call are skipped. A model whose price cannot be read for certain is
/// left out and named in [`PriceList::unread`].
///
/// # Errors
///
/// The reply is not the whole, filtered list, or `provider` has no price source.
pub fn read_price_list(provider: &str, text: &str) -> Result<PriceList, PriceListError> {
    let refuse = |why: String| Err(PriceListError(why));
    let Some(source) = price_source(provider) else {
        return refuse(format!("no price source for {provider}"));
    };
    let reply: Value = match serde_json::from_str(text) {
        Ok(reply) => reply,
        Err(error) => return refuse(format!("the price list is not JSON: {error}")),
    };
    let Some(reply) = reply.as_object() else {
        return refuse("the price list is not an object".into());
    };
    let Some(data) = reply.get("data").and_then(Value::as_array) else {
        return refuse("the price list holds no list of models".into());
    };
    let mut models: Vec<(&str, &Map<String, Value>)> = Vec::new();
    for row in data {
        let Some(row) = row.as_object() else {
            return refuse("the price list holds a model that is not an object".into());
        };
        let Some(id) = row.get("id").and_then(Value::as_str) else {
            return refuse("the price list holds a model without an id".into());
        };
        models.push((id, row));
    }
    if !matches!(
        reply.get("links").and_then(|links| links.get("next")),
        Some(Value::Null)
    ) {
        return refuse("the price list has more than one page, or does not say".into());
    }
    let Some(total) = reply.get("total_count").and_then(whole) else {
        return refuse("the price list states no total_count".into());
    };
    if total != data.len() as i64 {
        return refuse(format!(
            "the price list holds {} of {total} models",
            data.len()
        ));
    }
    // An unknown filter name is ignored without an error, and the whole list
    // comes back with other hosts' prices. No one provider serves all five.
    let authors: BTreeSet<&str> = models
        .iter()
        .filter_map(|(id, _)| id.split('/').next())
        .collect();
    if PRICE_SOURCES.iter().all(|row| authors.contains(row.author)) {
        return refuse("the price list is not filtered by provider".into());
    }

    let (mut rows, mut unread) = (Vec::new(), Vec::new());
    for (id, row) in models {
        let own = id
            .strip_prefix(source.author)
            .is_some_and(|rest| rest.starts_with('/'));
        if !own || id.contains(':') {
            continue;
        }
        let pricing = read_pricing(row.get("pricing"));
        match (pricing, row.get("created").and_then(whole)) {
            (Some(Priced::Is(pricing)), Some(created)) => rows.push(ListedPrice {
                id: id.to_string(),
                created,
                pricing,
            }),
            (Some(Priced::PerCall), Some(_)) => {}
            _ => unread.push(id.to_string()),
        }
    }
    if rows.is_empty() {
        return refuse(format!(
            "the price list holds no price for {provider} that can be read"
        ));
    }
    Ok(PriceList { rows, unread })
}

/// Whether a JSON value is a count: a whole number, no float, not negative.
pub(crate) fn whole(value: &Value) -> Option<i64> {
    value.as_i64().filter(|n| is_whole(*n))
}

/// The range a count may have.
pub(crate) fn is_whole(n: i64) -> bool {
    (0..=MAX_WHOLE).contains(&n)
}

/// Dollars per token, as a decimal string, in dollars per million.
fn price(value: &Value) -> Option<f64> {
    static PRICE: OnceLock<Regex> = OnceLock::new();
    let pattern = PRICE.get_or_init(|| {
        Regex::new(r"\A[0-9]+(\.[0-9]+)?([eE][+-]?[0-9]+)?\z").expect("a valid pattern")
    });
    let text = value.as_str().filter(|text| pattern.is_match(text))?;
    let price = text.parse::<f64>().ok()? * 1_000_000.0;
    price.is_finite().then_some(price)
}

/// What a model's row says it costs.
enum Priced {
    /// This much per token.
    Is(ModelPricing),
    /// A fee per call too, which bmlib does not count.
    PerCall,
}

/// A model's price, or `None` where a price or a condition cannot be read.
fn read_pricing(raw: Option<&Value>) -> Option<Priced> {
    let raw = raw?.as_object()?;
    if has_call_fee(raw)? {
        return Some(Priced::PerCall);
    }
    let (input_cost, output_cost, cached_input_cost, cache_write_cost) = costs(raw)?;
    let rules = match raw.get("overrides") {
        None => Vec::new(),
        Some(overrides) => overrides
            .as_array()?
            .iter()
            .map(|one| read_rule(raw, one))
            .collect::<Option<_>>()?,
    };
    Some(Priced::Is(ModelPricing {
        input_cost,
        output_cost,
        cached_input_cost,
        cache_write_cost,
        rules,
    }))
}

fn has_call_fee(raw: &Map<String, Value>) -> Option<bool> {
    raw.get("request")
        .map_or(Some(false), |fee| Some(price(fee)? != 0.0))
}

type Costs = (f64, f64, Option<f64>, Option<f64>);

fn costs(raw: &Map<String, Value>) -> Option<Costs> {
    let optional = |key: &str| match raw.get(key) {
        None => Some(None),
        Some(value) => price(value).map(Some),
    };
    Some((
        price(raw.get("prompt")?)?,
        price(raw.get("completion")?)?,
        optional("input_cache_read")?,
        optional("input_cache_write")?,
    ))
}

/// An override's price. A price it does not state is the base's.
///
/// In an override every price is a string and every condition is not, so an
/// unknown string is a price bmlib does not count, and anything else unknown a
/// condition it cannot judge.
fn read_rule(base: &Map<String, Value>, one: &Value) -> Option<PriceRule> {
    let one = one.as_object()?;
    let mut conditions = one
        .iter()
        .filter(|(_, value)| !value.is_string())
        .peekable();
    conditions.peek()?;
    let known = ["min_prompt_tokens", "utc_days", "utc_start", "utc_end"];
    if !conditions.all(|(key, _)| known.contains(&key.as_str())) || has_call_fee(one)? {
        return None;
    }
    let min_prompt_tokens = one.get("min_prompt_tokens").map_or(Some(0), whole)?;
    let utc_days = match one.get("utc_days") {
        None => Vec::new(),
        Some(days) => days
            .as_array()
            .filter(|days| !days.is_empty())?
            .iter()
            .map(|day| DAYS.iter().position(|name| Some(*name) == day.as_str()))
            .map(|day| u8::try_from(day?).ok())
            .collect::<Option<_>>()?,
    };
    let (mut utc_start, mut utc_end) = (None, None);
    if one.contains_key("utc_start") || one.contains_key("utc_end") {
        let (start, end) = (minutes(one.get("utc_start"))?, minutes(one.get("utc_end"))?);
        // Which day would the hours after midnight belong to? It does not say.
        if !utc_days.is_empty() && 0 < end && end <= start {
            return None;
        }
        (utc_start, utc_end) = (Some(start), Some(end));
    }
    let mut merged = base.clone();
    merged.extend(one.iter().map(|(key, value)| (key.clone(), value.clone())));
    let (input_cost, output_cost, cached_input_cost, cache_write_cost) = costs(&merged)?;
    Some(PriceRule {
        input_cost,
        output_cost,
        cached_input_cost,
        cache_write_cost,
        min_prompt_tokens,
        utc_days,
        utc_start,
        utc_end,
    })
}

/// Minutes after midnight of a time written as the number HHMM.
fn minutes(value: Option<&Value>) -> Option<u16> {
    let time = whole(value?).filter(|time| *time <= MIDNIGHT && time % 100 < 60)?;
    u16::try_from(time % MIDNIGHT / 100 * 60 + time % 100).ok()
}

/// The row with the price of `model`, as `provider` names it.
///
/// An exact name wins. Otherwise only an alias the provider documents is
/// followed, to the newest model it can mean. Nothing else is guessed.
#[must_use]
pub fn find_row<'a>(
    provider: &str,
    model: &str,
    rows: &'a [ListedPrice],
) -> Option<&'a ListedPrice> {
    let name = comparable(provider, model);
    let newest = |matches: &dyn Fn(&str) -> bool| {
        rows.iter()
            .filter(|row| {
                let listed = row.id.split_once('/').map_or("", |(_, model)| model);
                matches(&comparable(provider, listed))
            })
            .max_by_key(|row| (row.created, &row.id))
    };
    newest(&|listed| listed == name).or_else(|| {
        let alias = Regex::new(&format!(r"\A(?:{})\z", alias(provider, &name)?)).ok()?;
        newest(&|listed| alias.is_match(listed))
    })
}

/// `model` as it is compared: in lowercase, without what its writers vary.
pub(crate) fn comparable(provider: &str, model: &str) -> String {
    let name = model.to_lowercase().replace('.', "-");
    match name.strip_prefix(GEMINI_MODEL_PREFIX) {
        Some(rest) if provider == "gemini" => rest.to_string(),
        _ => name,
    }
}

/// A pattern for the models `name` stands for, if it is an alias.
fn alias(provider: &str, name: &str) -> Option<String> {
    match provider {
        "anthropic" => {
            let (base, date) = name.rsplit_once('-')?;
            let dated = date.len() == 8 && date.bytes().all(|b| b.is_ascii_digit());
            (dated && !base.is_empty()).then(|| regex::escape(base))
        }
        "deepseek" if DEEPSEEK_FLASH_NAMES.contains(&name) => {
            Some(r"deepseek-v[0-9]+(-[0-9]+)?-flash(-[0-9]{4})?".into())
        }
        "deepseek" if name == "deepseek-v4-pro" => Some(r"deepseek-v4-pro-[0-9]{4}".into()),
        "mistral" => {
            let family = name.strip_suffix("-latest")?;
            Some(format!("{}-[0-9-]+", regex::escape(family)))
        }
        "gemini" => {
            let variant = name.strip_prefix("gemini-")?.strip_suffix("-latest")?;
            (!variant.is_empty()).then(|| format!("gemini-[0-9-]+-{}", regex::escape(variant)))
        }
        // OpenAI's dated versions of one model can differ in price.
        _ => None,
    }
}
