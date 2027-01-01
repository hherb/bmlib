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

//! What a call cost: prices, the conditions on them, the built-in tables and the
//! arithmetic.
//!
//! Every price is in US dollars per million tokens. [`model_pricing`] answers
//! with the fetched price ([`super::price_book`]), else the built-in one, else
//! `None`: **a price bmlib does not know is never a guess** (#996).
//!
//! The built-in tables are Python's, with the providers' own price pages and the
//! date named there; `tests/cost.rs` asserts the two are equal.

use super::client::{provider_specs, Target};
use super::data_types::LLMResponse;
use super::openrouter_prices::{comparable, price_source};
use super::price_book::{fetched_price, provider_name, say_unpriced};
use super::stream::CANCELLED_STOP_REASON;
use chrono::{DateTime, Datelike, Timelike, Utc};
use serde::{Deserialize, Deserializer, Serialize};
use std::collections::BTreeMap;
use std::sync::OnceLock;

/// A price that holds instead of the base price, under a condition.
///
/// All the conditions a rule states must hold. A cached or cache-write price of
/// `None` is the rule's own input price.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct PriceRule {
    /// Dollars per million input tokens.
    pub input_cost: f64,
    /// Dollars per million output tokens.
    pub output_cost: f64,
    /// Per million tokens read from the provider's cache.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cached_input_cost: Option<f64>,
    /// Per million tokens written to it.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cache_write_cost: Option<f64>,
    /// The prompt length it holds from, included.
    #[serde(default, deserialize_with = "null_is_default")]
    pub min_prompt_tokens: i64,
    /// The days it holds on, Monday 0; empty is every day.
    #[serde(
        default,
        deserialize_with = "null_is_default",
        skip_serializing_if = "Vec::is_empty"
    )]
    pub utc_days: Vec<u8>,
    /// Minutes after midnight UTC it holds from, included.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub utc_start: Option<u16>,
    /// Minutes after midnight UTC it holds to, not included. An end at or before
    /// the start runs past midnight.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub utc_end: Option<u16>,
}

impl PriceRule {
    /// Whether a prompt of `input_tokens` at `at` has this price.
    #[must_use]
    pub fn holds(&self, input_tokens: i64, at: DateTime<Utc>) -> bool {
        let day = at.weekday().num_days_from_monday();
        if input_tokens < self.min_prompt_tokens
            || !(self.utc_days.is_empty() || self.utc_days.iter().any(|d| u32::from(*d) == day))
        {
            return false;
        }
        let (Some(start), Some(end)) = (self.utc_start, self.utc_end) else {
            return true;
        };
        let (start, end) = (u32::from(start), u32::from(end));
        let minute = at.hour() * 60 + at.minute();
        if start < end {
            (start..end).contains(&minute)
        } else {
            minute >= start || minute < end
        }
    }
}

/// A model's price in US dollars per million tokens.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ModelPricing {
    /// Dollars per million input tokens.
    pub input_cost: f64,
    /// Dollars per million output tokens.
    pub output_cost: f64,
    /// Per million tokens read from the provider's cache; `None`, where the
    /// provider states none, is the input price.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cached_input_cost: Option<f64>,
    /// Per million tokens written to it, likewise.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub cache_write_cost: Option<f64>,
    /// The prices that hold instead at some hours or prompt lengths.
    #[serde(
        default,
        deserialize_with = "null_is_default",
        skip_serializing_if = "Vec::is_empty"
    )]
    pub rules: Vec<PriceRule>,
}

fn null_is_default<'de, D, T>(deserializer: D) -> Result<T, D::Error>
where
    D: Deserializer<'de>,
    T: Default + Deserialize<'de>,
{
    Ok(Option::deserialize(deserializer)?.unwrap_or_default())
}

/// The tokens of one call. The cached and written ones are part of `input`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub struct TokenCounts {
    /// The whole prompt.
    pub input: i64,
    /// The answer, its reasoning included.
    pub output: i64,
    /// How many of the prompt's were read from the provider's cache.
    pub cached_input: i64,
    /// How many of the prompt's were written to it.
    pub cache_write: i64,
}

/// What a call at `at` cost in US dollars.
///
/// Of several rules that hold then, the one with the highest
/// `min_prompt_tokens` counts, the first among equals. A cost is a **float and
/// not an integer of cents**, because the rates are fractional and rounding here
/// would lose the fraction before a caller can sum a day's calls.
#[must_use]
pub fn cost_of(pricing: &ModelPricing, tokens: &TokenCounts, at: DateTime<Utc>) -> f64 {
    let rule = pricing
        .rules
        .iter()
        .rev() // `max_by_key` keeps the last of equals
        .filter(|rule| rule.holds(tokens.input, at))
        .max_by_key(|rule| rule.min_prompt_tokens);
    let (input, output, cached, written) = match rule {
        Some(r) => (
            r.input_cost,
            r.output_cost,
            r.cached_input_cost,
            r.cache_write_cost,
        ),
        None => (
            pricing.input_cost,
            pricing.output_cost,
            pricing.cached_input_cost,
            pricing.cache_write_cost,
        ),
    };
    let cost = |count: i64, rate: f64| count as f64 / 1_000_000.0 * rate;
    cost(
        tokens.input - tokens.cached_input - tokens.cache_write,
        input,
    ) + cost(tokens.cached_input, cached.unwrap_or(input))
        + cost(tokens.cache_write, written.unwrap_or(input))
        + cost(tokens.output, output)
}

/// The built-in prices, by `(provider, model)`: Python's `MODEL_PRICING` tables.
fn built_in() -> &'static BTreeMap<(&'static str, &'static str), ModelPricing> {
    static TABLE: OnceLock<BTreeMap<(&'static str, &'static str), ModelPricing>> = OnceLock::new();
    TABLE.get_or_init(|| {
        let mut table = BTreeMap::new();
        for (model, input, output, cached, written) in [
            ("claude-fable-5-2", 8.0, 40.0, 0.20, 10.0),
            ("claude-fable-5-1", 10.0, 50.0, 0.25, 12.50),
            ("claude-fable-5", 10.0, 50.0, 1.0, 12.50),
            ("claude-opus-5-6", 4.0, 20.0, 0.20, 5.0),
            ("claude-opus-5-5", 4.0, 20.0, 0.20, 5.0),
            ("claude-opus-5", 5.0, 25.0, 0.50, 6.25),
            ("claude-opus-4-8", 5.0, 25.0, 0.50, 6.25),
            ("claude-opus-4-7", 5.0, 25.0, 0.50, 6.25),
            ("claude-opus-4-6", 5.0, 25.0, 0.50, 6.25),
            ("claude-opus-4-5-20251101", 5.0, 25.0, 0.50, 6.25),
            ("claude-sonnet-5-6", 2.0, 10.0, 0.10, 2.50),
            ("claude-sonnet-5-5", 2.0, 10.0, 0.10, 2.50),
            ("claude-sonnet-5", 2.0, 10.0, 0.20, 2.50),
            ("claude-sonnet-4-6", 3.0, 15.0, 0.30, 3.75),
            ("claude-haiku-4-5-20251001", 1.0, 5.0, 0.10, 1.25),
        ] {
            let price = priced(input, output, Some(cached), Some(written));
            table.insert(("anthropic", model), price);
        }
        let haiku = ModelPricing {
            rules: vec![long_prompt(
                100_001,
                priced(0.50, 2.50, Some(0.05), Some(0.625)),
            )],
            ..priced(0.10, 0.50, Some(0.01), Some(0.125))
        };
        table.insert(("anthropic", "claude-haiku-5-5"), haiku);

        // Above 272,000 input tokens twice as much for input, 1.5 for output.
        for (model, input, output, cached, written) in [
            ("gpt-6.3-astra", 8.0, 40.0, 0.40, 10.0),
            ("gpt-6-astra", 10.0, 50.0, 1.0, 12.50),
            ("gpt-6.2-sol", 2.0, 10.0, 0.10, 2.50),
            ("gpt-6.1-sol", 2.0, 10.0, 0.10, 2.50),
            ("gpt-6.1-terra", 1.0, 5.0, 0.05, 1.25),
            ("gpt-6-luna", 0.10, 0.50, 0.01, 0.125),
        ] {
            let long = priced(
                2.0 * input,
                1.5 * output,
                Some(2.0 * cached),
                Some(2.0 * written),
            );
            let price = ModelPricing {
                rules: vec![long_prompt(272_001, long)],
                ..priced(input, output, Some(cached), Some(written))
            };
            table.insert(("openai", model), price);
        }

        for (model, input, output, cached) in [
            ("deepseek-flash", 0.15, 0.60, 0.003),
            ("deepseek-v4-pro", 0.66, 1.98, 0.022),
            ("deepseek-v4-flash", 0.15, 0.60, 0.003),
            ("deepseek-v4-flash-vision-exp", 0.15, 0.60, 0.003),
            ("deepseek-chat", 0.15, 0.60, 0.003),
            ("deepseek-reasoner", 0.15, 0.60, 0.003),
        ] {
            table.insert(("deepseek", model), off_peak_pricing(input, output, cached));
        }

        for (provider, model, input, output, cached) in [
            ("openai", "gpt-4o", 2.50, 10.0, Some(1.25)),
            ("openai", "gpt-4o-mini", 0.15, 0.60, Some(0.075)),
            ("mistral", "mistral-large-latest", 0.70, 2.10, Some(0.07)),
            ("mistral", "mistral-large-4-0", 0.70, 2.10, Some(0.07)),
            ("mistral", "mistral-small-latest", 0.15, 0.60, None),
            ("mistral", "mistral-small-2603", 0.15, 0.60, None),
            ("mistral", "ministral-8b-latest", 0.15, 0.15, None),
            ("mistral", "ministral-8b-2512", 0.15, 0.15, None),
            ("gemini", "gemini-flash-lite-latest", 0.30, 2.50, Some(0.03)),
            ("gemini", "gemini-3.5-flash-lite", 0.30, 2.50, Some(0.03)),
            ("gemini", "gemini-3.1-flash-lite", 0.25, 1.50, Some(0.025)),
            ("gemini", "gemini-3.8-flash", 1.50, 7.50, Some(0.15)),
            ("gemini", "gemini-3.6-flash", 1.50, 7.50, Some(0.15)),
        ] {
            table.insert((provider, model), priced(input, output, cached, None));
        }
        let pro = ModelPricing {
            rules: vec![long_prompt(200_001, priced(4.0, 18.0, Some(0.40), None))],
            ..priced(2.0, 12.0, Some(0.20), None)
        };
        table.insert(("gemini", "gemini-3.1-pro-preview"), pro);
        table
    })
}

fn priced(input: f64, output: f64, cached: Option<f64>, written: Option<f64>) -> ModelPricing {
    ModelPricing {
        input_cost: input,
        output_cost: output,
        cached_input_cost: cached,
        cache_write_cost: written,
        rules: Vec::new(),
    }
}

/// `price` for a prompt of at least `min_prompt_tokens`.
fn long_prompt(min_prompt_tokens: i64, price: ModelPricing) -> PriceRule {
    PriceRule {
        input_cost: price.input_cost,
        output_cost: price.output_cost,
        cached_input_cost: price.cached_input_cost,
        cache_write_cost: price.cache_write_cost,
        min_prompt_tokens,
        ..PriceRule::default()
    }
}

/// A price that is twice as much at DeepSeek's peak hours: 01:00 to 04:00 and
/// 06:00 to 10:00 UTC, Monday to Friday. On a Chinese public holiday there is no
/// peak, which bmlib does not know.
fn off_peak_pricing(input: f64, output: f64, cached: f64) -> ModelPricing {
    let peak = |(start, end)| PriceRule {
        input_cost: 2.0 * input,
        output_cost: 2.0 * output,
        cached_input_cost: Some(2.0 * cached),
        utc_days: vec![0, 1, 2, 3, 4],
        utc_start: Some(start),
        utc_end: Some(end),
        ..PriceRule::default()
    };
    ModelPricing {
        rules: [(60, 240), (360, 600)].map(peak).to_vec(),
        ..priced(input, output, Some(cached), None)
    }
}

/// What `provider` charges for `model`, or `None` if that is not known.
///
/// A local provider is free. Otherwise it is the fetched price, else the
/// built-in one, whatever the capitals. Nothing is estimated.
#[must_use]
pub fn model_pricing(provider: &str, model: &str) -> Option<ModelPricing> {
    if provider_is_local(provider) {
        return Some(ModelPricing::default());
    }
    fetched_price(provider, model).or_else(|| {
        let provider = provider_name(provider);
        let name = comparable(&provider, model);
        built_in()
            .iter()
            .find(|((owner, listed), _)| *owner == provider && comparable(owner, listed) == name)
            .map(|(_, pricing)| pricing.clone())
    })
}

/// Whether a provider serves models from the caller's own machine.
#[must_use]
pub fn provider_is_local(provider: &str) -> bool {
    provider_specs()
        .get(provider_name(provider).as_str())
        .is_some_and(|spec| spec.is_local)
}

/// What these tokens cost now, none of them cached; `None` if not known.
#[must_use]
pub fn calculate_cost(
    provider: &str,
    model: &str,
    input_tokens: i64,
    output_tokens: i64,
) -> Option<f64> {
    let tokens = TokenCounts {
        input: input_tokens,
        output: output_tokens,
        ..TokenCounts::default()
    };
    model_pricing(provider, model).map(|pricing| cost_of(&pricing, &tokens, Utc::now()))
}

/// What a finished call cost in US dollars, or `None` if that is not known.
///
/// It is not known where the reply states no input tokens, where a stream was
/// cancelled (its counts are partial), where the provider was given another
/// address (another server answers there, at its own prices) and where no price
/// is known for the model. Only the last is logged, once per model. `at` is when
/// the reply was read: the price in force then is used.
#[must_use]
pub fn call_cost(target: &Target, response: &LLMResponse, at: DateTime<Utc>) -> Option<f64> {
    let provider = provider_name(&target.provider);
    let provider = provider.as_str();
    if provider_is_local(provider) {
        return Some(0.0);
    }
    let cancelled = response.stop_reason.as_deref() == Some(CANCELLED_STOP_REASON);
    if response.input_tokens <= 0 || cancelled {
        return None;
    }
    let at_home = provider_specs().get(provider).is_some_and(|spec| {
        spec.base_url.trim_end_matches('/') == target.base_url.trim_end_matches('/')
    });
    if price_source(provider).is_some() && !at_home {
        return None;
    }
    let Some(pricing) = model_pricing(provider, &target.model) else {
        say_unpriced(provider, &target.model);
        return None;
    };
    let tokens = TokenCounts {
        input: response.input_tokens,
        output: response.output_tokens,
        cached_input: response.cached_input_tokens,
        cache_write: response.cache_write_tokens,
    };
    Some(cost_of(&pricing, &tokens, at))
}

/// Every `(provider, model)` the built-in tables price.
#[must_use]
pub fn priced_models() -> Vec<(&'static str, &'static str)> {
    built_in().keys().copied().collect()
}
