# What an LLM call cost: live prices, and "unknown" where there is none (#996, #733)

Status: approved by the maintainer, 2027-01-01. Python and Rust.

"Maintainer" marks what the maintainer decided on 2027-01-01. "Call" marks what
this document decides, for the maintainer to correct.

## Why

bmlib's price tables go stale unnoticed, and a model they do not name is costed
at a made-up rate that looks like a real price. On 2027-01-01 both were true of
two default models: `claude-sonnet-5-5` was costed at $3/$15 per million tokens
(Anthropic charges $2/$10) and `gemini-flash-lite-latest` at $1/$3. One price per
model also cannot say that DeepSeek charges half off peak and a fiftieth for
cached input.

## Goals

- The cost of a call uses the price the provider charges now, for Anthropic,
  OpenAI, DeepSeek, Mistral and Gemini.
- Cached input, time-of-day rates and long-prompt rates are counted.
- No price is invented (maintainer): a call with no known price has an unknown
  cost, and a total says how many calls it leaves out.
- A past call keeps the cost it had.

## Non-goals

- Matching an invoice to the cent: batch, priority and regional rates, taxes,
  OpenRouter's own fee, and per-use tools such as web search.
- Chinese public holidays. OpenRouter does not state them, so DeepSeek's peak
  rate is applied on them and the cost is overstated.
- A spending limit, a cost display, or an FFI interface.
- A history of prices. The tracker stores each call's cost, which is enough.

## Anti-goals

- bmlib contacting OpenRouter on its own. Only the app's call does it.
- Sending an API key, a prompt or anything about the user with the request.
- A failed refresh breaking a chat, or removing prices that were known.
- A copy of OpenRouter's list in this repository. Its terms forbid automated
  copying "of any information on the Site"; whether one user's app reading its
  documented API is covered is unclear. **Owed by the maintainer before a
  release that ships this**: ask OpenRouter.

## Approaches

1. **Ship a file generated from OpenRouter.** Covers most models, works offline.
   Dropped: the terms, and it is stale between releases.
2. **Keep our own table, with OpenRouter as an alarm at release time.** Every
   price first-hand, few models. Dropped: still stale between releases.
3. **The app asks for the prices of the provider in use**, when a key is saved
   and at each start. **Chosen by the maintainer.** Current, one request of 2 to
   10 KB, nothing copied into the repository. It costs a dependency on
   OpenRouter's format, which the fallbacks below contain.

## What the app does

```python
from bmlib.llm import refresh_prices

# When a key is saved, and at app start, for each provider in use.
result = refresh_prices("deepseek", path=app_dir / "llm_prices.json")
```

The call blocks for as long as the request takes, so an app makes it off its UI
thread. It first loads the prices saved at `path`, so another thread's chat can
use them while the request runs; then it fetches, replaces that provider's
prices, and saves. `path` may be left out; the prices then last for the process.

It returns a `PriceRefresh`: `status`, `prices_as_of` (when the prices now in use
were fetched, or `None`), `models` (how many are priced) and `detail` (the reason
for a failure). `status` is one of:

| Status | Meaning |
|---|---|
| `updated` | Fetched and in use |
| `failed` | Not fetched; the saved prices, if any, stay in use |
| `not_needed` | A local provider (Ollama, oMLX): free, no request made |
| `unsupported` | No price source for this provider; no request made |

A network, server or format failure is `failed` and one WARNING, never an
exception. So is a fetch that worked but could not be saved: the new prices are
in use, and `detail` says they were not written. A provider name is folded to
lowercase, as everywhere in `llm/`.

Rust: `llm::pricing::refresh_prices(http: &dyn HttpClient, provider, path)`, the
same result and wording. The transport is the caller's, as for the fetchers.

## Which price a call gets

In this order:

1. A local provider: free.
2. A provider set to a base URL other than its default: **unknown**. Another
   server answers there, at prices bmlib does not know. (Call. Today it is costed
   at the named provider's prices.)
3. The fetched or saved prices.
4. The built-in table.
5. Unknown.

A reply that states no input tokens is unknown too, and so is a stream that was
cancelled, whose output count is partial or missing (call): today the first costs
$0 and the second too little.

Prices are process-wide, like the token tracker, behind a lock, with a
`reset_prices()` for tests.

### The built-in table

It serves an app before its first refresh, and a model OpenRouter does not list.
It stays where it is (`MODEL_PRICING` in Python, `pricing.rs` in Rust), and is
still held equal by `cost_expected.json`. Every row is checked against **the
provider's own price page**, with the page and date in a comment; a row whose
model that page no longer lists is removed. The fallback rates
(`_FALLBACK_PRICING`, `FALLBACK_PRICING`) are removed.

It names every provider's default model, so a default is priced before the first
refresh, and gains the cached, cache-write and conditional prices where the page
states them. It is matched by exact name only: an alias is written as its own row.
`FALLBACK_MODELS`, and Anthropic's offline model list, which is built from the
table, are brought up to the same models, and take their prices from it.

## Reading OpenRouter

`GET https://openrouter.ai/api/v1/models?providers=<name>`, no key, with the
`User-Agent` `bmlib/<version>`, as the embedding model's download sends: the
shared `user_agent()` carries a contact address, which this request must not.
Python uses the standard library (call: the `anthropic` and `openai` extras no
longer guarantee `httpx`). Timeout 10 s, body at most 5 MB, no retry (the next
start is the retry).

| bmlib | `providers=` | Author in ids |
|---|---|---|
| anthropic | `anthropic` | `anthropic/` |
| openai | `openai` | `openai/` |
| deepseek | `deepseek` | `deepseek/` |
| mistral | `mistral` | `mistralai/` |
| gemini | `Google AI Studio` | `google/` |

Measured on 2027-01-01: with the filter each row holds the provider's **own**
price. Without it a row holds another host's (`deepseek-v4-pro-0813` at 1.32/3.96
with no time of day, `gemini-3.8-flash` at 1.65/8.25 where Google charges
1.50/7.50).

**An unknown filter name is ignored without an error**, and all 489 models come
back with those misleading prices. So a reply holding models of all five authors
above is refused as unfiltered. No single provider of the five serves all five
(Mistral serves three authors).

A reply is also refused when it is not the expected shape, when `links.next` is
set or `total_count` is not the number of rows (a partial list), or when no row
of the provider's author can be read.

### One row

- Only the provider's own author is read. An id with a `:` (`:batch`, `:tee`) is
  another service and is skipped.
- Prices are decimal strings in dollars per token. `prompt` and `completion` are
  required; `input_cache_read` and `input_cache_write` are optional.
- A row with a negative, non-finite or unreadable price, or a non-zero `request`
  (a fee per call), is left out: its model is then unpriced by this source.
- `overrides` is a list of conditional prices. The conditions seen are
  `min_prompt_tokens`, `utc_days` (English day names) and `utc_start`/`utc_end`.
  The times are numbers in HHMM form (`100` is 01:00); the start is included, the
  end is not, `0` as an end is midnight, and a start after the end runs past
  midnight.
- An override with both `utc_days` and a window running past midnight leaves the
  row out: it does not say which day the hours after midnight belong to. None is
  listed today (DeepSeek's are split at midnight).
- A field an override does not state keeps the base price.
- If several overrides apply, the one with the highest `min_prompt_tokens` wins,
  and among equals the first (call; none overlap today).
- In an override every price is a string and every condition is not. A condition
  bmlib does not know leaves the whole row out, since the price would be a guess.
  An unknown *price* field is ignored.

Rows left out are counted, and named once in a WARNING per refresh when they are
of the provider's author and not a `:` variant or a per-call fee.

### Finding a model's row

Ids are compared without the author, in lowercase, with `.` read as `-`, so
`claude-sonnet-5-5` finds `anthropic/claude-sonnet-5.5`. The `models/` in front of
a Gemini id is dropped, as Google's own list writes it. An exact match always wins.
Otherwise:

- **Anthropic**: a trailing `-YYYYMMDD` is dropped from the asked name.
- **DeepSeek**: `deepseek-flash`, and its old names `deepseek-chat` and
  `deepseek-reasoner`, take the newest `deepseek-v<version>-flash[-MMDD]`.
  `deepseek-v4-pro` takes the newest `deepseek-v4-pro-MMDD`.
- **Mistral** `<family>-latest`: the newest `<family>-<digits and hyphens>`.
- **Gemini** `gemini-<variant>-latest`: the newest `gemini-<version>-<variant>`
  with nothing after it. Google documents the alias as the newest release of a
  variant. So the default `gemini-flash-lite-latest` gets 3.5 Flash-Lite's price.
- **OpenAI**: exact only. Its dated versions can differ in price (`gpt-4o`'s do).

"Newest" is the row's `created`. Nothing else is guessed: no match is no price.

### The saved file

JSON, format version 1, written with `atomic_write`: per provider, when it was
fetched and each row in bmlib's own form (dollars per million tokens, conditions
parsed), with OpenRouter's id and `created`. A file that is missing, unreadable,
or of another version is as if absent, with a WARNING unless missing; the next
refresh replaces it. Saving keeps the other providers' entries. Two processes
sharing one file are out of scope: the last writer wins, and the loser's prices
come back at its next start.

## Counting what was billed

`LLMResponse` gains two counts, both **part of** `input_tokens`, appended last
and 0 by default:

| Field | OpenAI-compatible reply |
|---|---|
| `cached_input_tokens` | `prompt_tokens_details.cached_tokens`, else DeepSeek's `prompt_cache_hit_tokens` |
| `cache_write_tokens` | `prompt_tokens_details.cache_write_tokens` (OpenAI from GPT-5.6, at 1.25 times input) |

Both are read from a plain reply and from a stream. A count that is missing or
not a whole number is 0. If the two exceed `input_tokens`, both are taken as 0
with a DEBUG line. Without a count, or where the row has no cached price, those
tokens cost the full input price.

Anthropic reports cached tokens *beside* `input_tokens`, and only for a request
that asks for caching, which bmlib never does. It is left alone.

Cost = uncached input + cached + cache-write + output, each at its rate. The rate
is the one in force when the reply has been read (call), which is the tracker's
timestamp. `min_prompt_tokens` is compared with `input_tokens`, equal included.

### Measured first: Gemini and Mistral (2027-01-01, on the maintainer's keys)

- **Gemini leaves thinking tokens out of `completion_tokens`**: 2 reported, where
  `total_tokens - prompt_tokens` was 269. So on the OpenAI-compatible protocol,
  plain or streamed, `output_tokens` is `total_tokens - prompt_tokens` where that
  is the larger. Elsewhere the two agree, so nothing else moves.
- **Gemini reports usage on a stream only when asked**, and accepts the request. It
  joins `STREAM_USAGE_PROVIDERS`.
- **Mistral is not measured**: the key has no subscription (HTTP 402). Its API
  description gives each stream chunk an optional `usage` and has no field to ask
  for it, so it stays off the list; a stream that sends none has an unknown cost.
  It reports cached tokens as `prompt_tokens_details.cached_tokens`.

## What changes for callers (breaking)

- `BaseProvider.calculate_cost()` returns `float | None`,
  `get_model_pricing()` returns `ModelPricing | None`, and
  `ModelMetadata.pricing` may be `None`. Rust: `Option`.
- **The tracker costs a call through one new function**, which takes the provider,
  the model, the response, the base URL and the time. It applies every rule above,
  and it is what the shared contract's priced calls assert.
- `calculate_cost()` keeps its three arguments and answers a simpler question:
  these tokens, none cached, at the rate in force now, at the provider's own
  address. The tracker asks it only for a provider an app registered itself, so an
  app's override still works.
- `ModelPricing` gains the cached and cache-write prices and the conditional
  prices, all optional and last.
- `TokenTracker.record_usage(cost=)` takes `None` for unknown, now the default.
  `TokenUsageRecord.cost_usd` may be `None`. `TokenUsageSummary` and each
  `by_model` entry gain `unpriced_calls`; `total_cost_usd` sums only the priced
  ones. An app must read the two together: $0.00 with unpriced calls is not free.
- Anthropic's "no pricing entry" WARNING becomes one WARNING per
  `provider:model` and process, for every provider, in both languages.

No app found reads these today (StudyAnalyzer, BioMedicalNews, BMLibrarian,
bmlibrarian_lite, 2027-01-01).

## Tests

- One shared contract, `tests/fixtures/llm_prices.json`, asserted by both
  languages: replies to parsed prices, refusals, names to rows, and priced calls
  with their cost (each DeepSeek window's edges, a weekend, a window past
  midnight, both sides of a long-prompt threshold, cached and written tokens,
  unknown). Its replies are **made up in OpenRouter's shape, with invented
  prices**, so no copy of their list is committed.
- `chat_stream.json` gains the two counts.
- The refresh: saved prices survive each failure, other providers' entries
  survive a save, no key and no request for a local provider. The save is tested
  for the publish, as CLAUDE.md asks.
- `scripts/check_llm_prices.py`, run by hand and before a release: for the five
  filter names, that the reply is still filtered, every default model has a price,
  and the built-in table agrees. It prints differences and writes nothing.

## Left to the builder

Module layout (`bmlib/llm/pricing.py` beside Rust's `llm/pricing.rs`), private
names, log wording, and how the contract is split into cases.

## Done when

- Both languages pass the contract, and the gates in CLAUDE.md are clean.
- `check_llm_prices.py` finds a price for all five default models.
- `docs/manual/llm.md`, Rust's manual, CHANGELOG, DECISIONS, HANDOVER and ROADMAP
  say what changed. #733 and #996 are closed by the PR.
