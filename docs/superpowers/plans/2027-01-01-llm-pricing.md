# Live LLM prices Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A call's cost uses the provider's current price, fetched from OpenRouter when the app asks, and is unknown where there is no price.

**Architecture:** A pure reader turns OpenRouter's reply into price rows and matches model names to them. A process-wide price book holds the rows, loads and saves them, and is refreshed only by `refresh_prices()`. One function, `call_cost`, prices a finished call for the token tracker. Rust mirrors Python, held to it by one shared fixture.

**Tech Stack:** Python 3.11+ standard library (`urllib`), Rust with the crate's `HttpClient` trait and `chrono`. No new dependency.

**Spec:** [`docs/superpowers/specs/2027-01-01-llm-pricing-design.md`](../specs/2027-01-01-llm-pricing-design.md)

## Global Constraints

- Work in the worktree `/Users/hherb/src/bmlib-pricing-996`, branch `feat/pricing-996`; run Python as `env -u VIRTUAL_ENV uv run …`.
- AGPL header, docstrings and type hints on everything public; line length 100.
- No price from OpenRouter is committed anywhere: fixtures use invented prices.
- bmlib never contacts OpenRouter except inside `refresh_prices()`. No key, prompt or contact address is sent; `User-Agent` is `bmlib/<version>`.
- Timeout 10 s, body at most 5 MB (5,000,000 bytes), no retry.
- `refresh_prices()` never raises for a network, server, format or file failure.
- Prices are US dollars per million tokens in every bmlib type.
- JSON from outside is read with `bmlib._strict_json.strict_json_loads`; files are written with `atomic_write` (Rust: `crate::atomic::atomic_write`).
- New manual markers are bare `*(unreleased)*`.
- macOS: no GNU `sed`; use `perl -pi -e` or Python.

## Review Focus

- **The folder of `path` does not exist at first start**: it is created, and the prices are saved. (Task 4)
- **An app refreshes several providers from several threads into one file**: every provider's prices are in the file and in use. (Task 4)
- **A model id as Gemini's own list writes it, `models/gemini-…`**: priced as the bare name. (Task 3)
- **The app passes `"DeepSeek"`, or a model name in capitals**: same answer as lowercase. (Tasks 3, 4)
- **The machine is offline at every start**: the saved prices stay in use at any age, and chats work. (Task 4)

## Files

| File | Responsibility |
|---|---|
| `bmlib/llm/pricing.py` (new) | `ModelPricing`, `PriceRule`, the arithmetic, the price book, `refresh_prices`, `call_cost` |
| `bmlib/llm/openrouter_prices.py` (new) | Pure: OpenRouter's reply to rows; a model name to its row |
| `rust/bmlib/src/llm/pricing.rs`, `openrouter_prices.rs` (new) | The same two |
| `tests/fixtures/llm_prices.json` (new) | The shared contract |
| `scripts/check_llm_prices.py` (new) | The live check |

---

### Task 1: Count what was billed (Python and Rust)

**Files:** modify `bmlib/llm/data_types.py`, `bmlib/llm/stream.py`, `bmlib/llm/providers/openai_compat.py`, `rust/bmlib/src/llm/{data_types,protocol,stream}.rs`, `tests/fixtures/chat_stream.json`; tests `tests/test_openai_compat.py`, `tests/test_llm_stream.py`, `rust/bmlib/tests/{protocol,llm_stream_contract}.rs`.

**Interfaces — produces:**
- `LLMResponse.cached_input_tokens: int = 0`, `LLMResponse.cache_write_tokens: int = 0` (last two fields; Rust `i64`, `#[serde(default)]`).
- `read_openai_usage(usage: object) -> OpenAIUsage` in `stream.py`, a frozen dataclass `(input_tokens, output_tokens, cached_input_tokens, cache_write_tokens)`, each `int | None` (`None`: not stated), read from a mapping. The plain path passes it `as_dict(response.usage)`-style data so both paths share one rule. Rust: `pub(crate) fn read_openai_usage(usage: Option<&Value>) -> OpenAiUsage`.

Rules: a `bool`, a negative or a non-integer count is not stated. Output is `total_tokens - prompt_tokens` when that exceeds `completion_tokens`. Cached is `prompt_tokens_details.cached_tokens`, else `prompt_cache_hit_tokens`. If cached + written > input, both are 0 and a DEBUG line says so.

- [ ] **Step 1: Write the failing tests.** In `test_openai_compat.py`, one parametrised test through `chat()` with a stubbed SDK reply, and the same rows in Rust's `protocol.rs`:

| usage | (input, output, cached, written) |
|---|---|
| `{prompt 37, completion 2, total 306}` | (37, 269, 0, 0) |
| `{prompt 100, completion 20, total 120}` | (100, 20, 0, 0) |
| `{prompt 100, completion 20}` | (100, 20, 0, 0) |
| `{prompt 100, completion 20, total 90}` | (100, 20, 0, 0) |
| `+ prompt_tokens_details {cached 64, cache_write 30}` | (100, 20, 64, 30) |
| `+ prompt_cache_hit_tokens 64` | (100, 20, 64, 0) |
| `+ prompt_tokens_details {cached 0}, prompt_cache_hit_tokens 64` | (100, 20, 0, 0) |
| `+ prompt_tokens_details {cached 90, cache_write 30}` | (100, 20, 0, 0) |
| `+ prompt_tokens_details {cached true}` | (100, 20, 0, 0) |

  In `chat_stream.json`: the two fields in every expected `response`, and two cases, `openai/usage-thinking-left-out` (37/2/306) and `openai/usage-cached-and-written`. A test that `"gemini" in STREAM_USAGE_PROVIDERS` and that a Gemini stream's request carries `stream_options`.
- [ ] **Step 2:** `uv run pytest tests/test_openai_compat.py tests/test_llm_stream.py -q` fails on the new rows.
- [ ] **Step 3:** Implement both languages; add `"gemini"` to both lists and reword their doc comments (measured 2027-01-01).
- [ ] **Step 4:** The same pytest, and `cargo test -p bmlib --test protocol --test llm_stream_contract --test llm_chat_stream --test llm_client`, pass.
- [ ] **Step 5:** Commit `feat(llm): count cached, cache-written and Gemini's thinking tokens (#996)`.

### Task 2: Prices with conditions, and the arithmetic (Python)

**Files:** create `bmlib/llm/pricing.py`, `tests/fixtures/llm_prices.json`, `tests/test_llm_prices_contract.py`; modify `bmlib/llm/providers/base.py` (re-exports `ModelPricing` from `pricing.py`).

**Interfaces — produces:**

```python
@dataclass(frozen=True)
class PriceRule:                       # a price that holds under a condition
    input_cost: float
    output_cost: float
    cached_input_cost: float | None = None
    cache_write_cost: float | None = None
    min_prompt_tokens: int = 0         # 0: any length
    utc_days: tuple[int, ...] = ()     # Monday is 0; empty: every day
    utc_start: int | None = None       # minutes after midnight, included
    utc_end: int | None = None         # not included; 0 is midnight

@dataclass
class ModelPricing:                    # existing two fields, then:
    cached_input_cost: float | None = None
    cache_write_cost: float | None = None
    rules: tuple[PriceRule, ...] = ()

def cost_of(pricing: ModelPricing, input_tokens: int, output_tokens: int, *,
            cached_input_tokens: int = 0, cache_write_tokens: int = 0, at: datetime) -> float
```

`cost_of` picks the matching rule with the highest `min_prompt_tokens` (the first among equals), else the base price. A missing cached or cache-write price is the input price. `at` must be aware (`ValueError`), and is read in UTC.

- [ ] **Step 1: Write the fixture's `costs` section and its test.** Each case: `pricing` (the field names above), the four counts, `at` (ISO), `cost`. Invented prices: base 2/8, cached 0.2, written 2.5; a "peak" rule 4/16, cached 0.4, Monday to Friday, 60 to 240 and 360 to 600. Counts of 1,000,000 input and 1,000,000 output unless said:

| Case | `at` | Cost |
|---|---|---|
| `peak-start-included` | Mon 2027-01-04T01:00Z | 20 |
| `just-before-peak` | 2027-01-04T00:59:59Z | 10 |
| `peak-end-excluded` | 2027-01-04T04:00Z | 10 |
| `second-window` | 2027-01-04T06:00Z | 20 |
| `weekend` | Sat 2027-01-02T02:00Z | 10 |
| `another-offset-is-read-in-utc` | 2027-01-04T12:30+11:00 | 20 |
| `cached` (400,000 cached), `cached-at-peak` | off peak / peak | 9.28 / 18.56 |
| `written` (300,000 written) | off peak | 10.15 |
| `no-cached-price` (400,000 cached) | off peak | 10 |
| `long-prompt-at-threshold` / `one-token-short` (rule 4/12 from 272,000; input 272,000 / 271,999, output 0) | any | 1.088 / 0.543998 |
| `past-midnight` (rule 1/4, 900 to 60, every day) at 23:00, 00:30, 01:00 | | 5, 5, 10 |
| `end-at-midnight` (rule 1/4, 600 to 0) at 23:59, 00:00 | | 5, 10 |
| `highest-threshold-wins` (rules from 100 at 3/9 and from 200 at 4/12; input 1,000,000, output 0) | | 4 |

  Compare with `pytest.approx(rel=1e-12)`. Also test that a naive `at` raises.
- [ ] **Step 2:** It fails on the import. **Step 3:** Implement. **Step 4:** `uv run pytest tests/test_llm_prices_contract.py tests/test_llm.py -q` passes.
- [ ] **Step 5:** Commit `feat(llm): prices that depend on the hour, the prompt's length and the cache`.

### Task 3: Read OpenRouter's reply, and find a model in it (Python)

**Files:** create `bmlib/llm/openrouter_prices.py`; extend the fixture and its test.

**Interfaces — consumes** `ModelPricing`, `PriceRule`. **Produces:**

```python
class PriceListError(ValueError): ...            # a reply refused whole

@dataclass(frozen=True)
class PriceSource: filter_name: str; author: str
PRICE_SOURCES: dict[str, PriceSource]            # the spec's five rows

@dataclass(frozen=True)
class ListedPrice: id: str; created: int; pricing: ModelPricing

@dataclass(frozen=True)
class PriceList: rows: tuple[ListedPrice, ...]; unread: tuple[str, ...]  # ids left out

def price_url(provider: str) -> str
def read_price_list(provider: str, text: str) -> PriceList
def find_row(provider: str, model: str, rows: Sequence[ListedPrice]) -> ListedPrice | None
```

A price string must match `\d+(\.\d+)?([eE][+-]?\d+)?` (ASCII) and be finite; it is multiplied by 1,000,000. `utc_start`/`utc_end` must be whole numbers in HHMM with minutes below 60 and at most 2400 (2400 and 0 both mean midnight), and both present or neither. A `:` variant or a row with a non-zero `request` is skipped and not in `unread`.

- [ ] **Step 1: Fixture `replies`** (`provider`, `reply`, and `rows` + `unread`, or `error` with a substring of the message):
  read: `plain`, `cached-and-written`, `time-windows` (days and HHMM to minutes), `long-prompt`, `override-inherits-base`, `variant-skipped`, `per-call-fee-skipped`, `other-author-skipped` (Mistral with a `deepseek/` row), `unknown-price-field-ignored`.
  In `unread`: `negative-price`, `price-not-a-string`, `price-nan`, `no-completion-price`, `unknown-condition`, `days-with-a-window-past-midnight`, `minutes-not-below-60`, `start-without-end`, `created-missing`.
  `error`: `not-json`, `not-an-object`, `data-not-a-list`, `next-page`, `total-count-differs`, `unfiltered` (all five authors), `no-row-of-the-author`.
- [ ] **Step 2: Fixture `names`**: one invented row list per provider, and `model` → `id` or null:
  Anthropic `claude-sonnet-5-5`, `claude-sonnet-5.5`, `CLAUDE-SONNET-5-5`, `claude-sonnet-5-5-20260928` → `anthropic/claude-sonnet-5.5`; `claude-sonnet-9` → null.
  OpenAI `gpt-4o` and `gpt-4o-2024-08-06` → their own rows; `gpt-4o-2024-05-13` (absent) and `ft:gpt-4o:org` → null.
  DeepSeek `deepseek-flash`, `deepseek-chat`, `deepseek-reasoner` → the newer of two `-flash-MMDD` rows; `deepseek-v4-pro` → `deepseek/deepseek-v4-pro-0813`; `deepseek-v3` → null.
  Mistral `mistral-large-latest` → `mistral-large-4-0`, newer than `mistral-large-2512`; `codestral-latest` → null.
  Gemini `gemini-flash-lite-latest` and `models/gemini-flash-lite-latest` → 3.5 Flash-Lite, not `gemini-3.9-flash-lite-image`; `gemini-flash-latest` → the newest Flash, not Flash-Lite; `models/gemini-3.5-flash-lite` → itself.
- [ ] **Step 3:** Run, see it fail; implement; run, see it pass; run once against the real replies saved in the session scratchpad and confirm the five default models match as the spec says (not committed).
- [ ] **Step 4:** Commit `feat(llm): read OpenRouter's price list for one provider`.

### Task 4: The price book and `refresh_prices` (Python)

**Files:** modify `bmlib/llm/pricing.py`, `bmlib/llm/__init__.py` (export `refresh_prices`, `reset_prices`, `PriceRefresh`, `PriceRefreshStatus`); create `tests/test_llm_pricing.py`; extend the fixture.

**Interfaces — produces:**

```python
class PriceRefreshStatus(StrEnum): UPDATED, FAILED, NOT_NEEDED, UNSUPPORTED  # lowercase names
@dataclass(frozen=True)
class PriceRefresh:
    status: PriceRefreshStatus
    prices_as_of: datetime | None = None
    models: int = 0
    detail: str | None = None

def refresh_prices(provider: str, *, path: Path | None = None) -> PriceRefresh
def reset_prices() -> None
def fetched_price(provider: str, model: str) -> ModelPricing | None
```

`_fetch(url: str) -> str` is the one network function, and what the tests replace. A local provider is asked of the provider registry, not listed by name. The saved file:

```json
{"format": "bmlib.llm_prices", "version": 1, "providers": {"deepseek": {
  "fetched_at": "2027-01-01T09:00:00+00:00",
  "rows": [{"id": "…", "created": 1, "pricing": {"input_cost": 2.0, "output_cost": 8.0, "rules": []}}]}}}
```

`null` and default members may be left out. One lock covers reading, merging and writing the file and the book; it is not held during the request. Saving re-reads the file first, so another provider's newer entry survives. A file entry older than the book's is not loaded over it.

- [ ] **Step 1: Tests** in `test_llm_pricing.py`: updated and saved (statuses, count, date; the file is published, by hooking `os.replace` and asserting the target is absent at that moment); `"DeepSeek"` is `deepseek`; the folder is created; a second provider keeps the first's entry; two threads refreshing two providers keep both; `ollama` and `omlx` are `not_needed` and an unknown name `unsupported`, with `_fetch` never called; each failure (timeout, HTTP 500, over 5 MB, `PriceListError`) is `failed` with one WARNING, and the saved prices, 400 days old, still price a model; an unwritable path is `updated` with the reason in `detail` and the new prices in use; the saved prices are usable **while** `_fetch` runs; no `path` touches no file; the request's only headers are `User-Agent: bmlib/<version>` and what `urllib` adds.
  Fixture `saved_files`: one good file → rows; `wrong-version`, `wrong-format`, `not-json`, `row-with-a-negative-price` → nothing loaded.
- [ ] **Step 2:** Fail; implement; pass. **Step 3:** Commit `feat(llm): refresh_prices(), asked for by the app`.

### Task 5: Built-in tables, unknown costs and the tracker (Python)

**Files:** modify `bmlib/llm/pricing.py`, `bmlib/llm/client.py`, `bmlib/llm/token_tracker.py`, `bmlib/llm/providers/{base,openai_compat,anthropic,openai_provider,deepseek,mistral,gemini,omlx}.py`, `rust/oracle/dump_cost.py`; tests `tests/test_llm.py`, `tests/test_llm_pricing.py`, `tests/test_openai_compat.py`.

**Interfaces — produces:**
- `call_cost(provider: BaseProvider, model: str, response: LLMResponse, at: datetime) -> float | None`.
- `BaseProvider.get_model_pricing(model) -> ModelPricing | None` (base: free when `is_free`, else `None`); `calculate_cost(model, input_tokens, output_tokens) -> float | None`; `ModelMetadata.pricing: ModelPricing | None`.
- `TokenTracker.record_usage(..., cost: float | None = None, at: datetime | None = None)`; `TokenUsageRecord.cost_usd: float | None`; `TokenUsageSummary.unpriced_calls: int = 0` (last); `by_model[...]["unpriced_calls"]`.

`call_cost` in order: an overridden `calculate_cost` is asked; free providers cost 0.0; a cancelled response or one with no input tokens is `None`; a base URL other than the default (trailing slashes ignored) is `None`; then `fetched_price`, then `MODEL_PRICING`, then `None`. For a provider not in `PRICE_SOURCES` the base-URL rule does not apply, since the app chose its address. Only the last `None` logs the WARNING, once per `provider:model` and process.

- [ ] **Step 1: Look up the prices.** Read each provider's own price page and its list of current and retired models. Rewrite `MODEL_PRICING` and `FALLBACK_MODELS` with the page's URL and `2027-01-01` in a comment. Every `DEFAULT_MODEL` has a row. An alias is its own row, priced as the model its provider's page says it is; DeepSeek's rows carry the off-peak price and the peak rules. A page that cannot be read is reported to the maintainer, and its rows are removed, not guessed. **If a page says a default model is being retired, file an issue.**
- [ ] **Step 2: Tests**: `test_every_default_model_has_a_built_in_price`; the order above, one test per line, including an app's own override of `calculate_cost` with three parameters; `unpriced_calls` in the summary and `by_model`, with a total that sums the rest; the WARNING once for two calls; `list_models()` gives `pricing=None` for a model with no price; `tests/test_llm.py`'s fallback-price tests rewritten to expect `None`.
- [ ] **Step 3:** Fail; implement (remove both `_FALLBACK_PRICING`s and Anthropic's `_pricing_warned`); `uv run pytest tests/ -q` passes, `uv run mypy` is clean.
- [ ] **Step 4:** Commit `feat(llm)!: a call with no known price has an unknown cost (#996, #733)`. The Rust side is red until Task 7.

### Task 6: The Rust reader and arithmetic

**Files:** create `rust/bmlib/src/llm/openrouter_prices.rs`, `rust/bmlib/tests/llm_prices_contract.rs`; modify `pricing.rs`, `mod.rs`.

**Interfaces — produces** the Rust forms of Tasks 2 and 3: `ModelPricing` (no longer `Copy`; `Option<f64>` and `Vec<PriceRule>`), `PriceRule`, `cost_of(&ModelPricing, &TokenCounts, DateTime<Utc>) -> f64` with `TokenCounts { input, output, cached_input, cache_write }`, `PriceListError`, `ListedPrice`, `PriceList`, `price_url`, `read_price_list`, `find_row`.

- [ ] **Step 1:** `llm_prices_contract.rs` runs the fixture's `costs`, `replies` and `names`, and asserts that no section is empty. **Step 2:** Fail. **Step 3:** Implement. No `regex` unless the crate already has it. **Step 4:** `cargo test -p bmlib --test llm_prices_contract` passes. **Step 5:** Commit `feat(rust): read OpenRouter's price list`.

### Task 7: The Rust price book, table and tracker

**Files:** modify `rust/bmlib/src/llm/{pricing,client,token_tracker,mod}.rs`, `rust/bmlib/tests/{cost,token_tracker,llm_client}.rs`, `rust/bmlib/tests/data/cost_expected.json` (by `scripts/rerun_rust_oracle.py --write`).

**Interfaces — produces:**
- `refresh_prices(http: &dyn HttpClient, provider: &str, path: Option<&Path>) -> PriceRefresh`, `reset_prices()`, `fetched_price(...)`.
- `model_pricing(provider, model) -> Option<ModelPricing>`, `calculate_cost(provider, model, input, output) -> Option<f64>`, `call_cost(&Target, &LLMResponse, DateTime<Utc>) -> Option<f64>`; `fallback_pricing` is removed.
- `record_usage(.., cost: Option<f64>)`; `cost_usd: Option<f64>`; `unpriced_calls: i64` on the summary and `ModelUsage`.

- [ ] **Step 1: Tests**: the fixture's `saved_files`; Task 4's list over a scripted `HttpClient` (but the headers, which are the client's); Task 5's order; `cost.rs`'s fallback test becomes "unknown, not zero and not a guess"; `cost_expected.json` gains the cached and conditional prices, compared field by field. **A file written by Python is read by Rust and the other way round**: both load the fixture's good file, and both write it back as the same JSON value.
- [ ] **Step 2:** Fail; implement; `cargo test --workspace`, `cargo test -p bmlib --no-default-features`, `cargo clippy --workspace --all-targets -- -D warnings` and `cargo fmt --check` pass; `uv run python scripts/rerun_rust_oracle.py` is clean.
- [ ] **Step 3:** Commit `feat(rust)!: live prices, and an unknown cost where there is none`.

### Task 8: The live check

**Files:** create `scripts/check_llm_prices.py`, `tests/test_check_llm_prices.py`.

**Interfaces — consumes** `price_url`, `read_price_list`, `find_row`, each provider's `MODEL_PRICING` and `DEFAULT_MODEL`. **Produces** `check(provider, fetch) -> list[str]` (problems) and a `main()` that prints them and exits 1 if there is any. A failed request is reported as "not checked", never as agreement.

- [ ] **Step 1:** Offline tests with a stubbed fetch: agrees, a differing built-in price, a default model with no row, an unfiltered reply, a failed request. **Step 2:** Fail; implement; pass. **Step 3:** Run it live and settle each difference against the provider's page. **Step 4:** Commit.

### Task 9: Documentation, gates and the pull request

- [ ] **Step 1:** `docs/manual/llm.md` (refreshing prices, unknown costs, the new fields, which streams are unpriced), `rust/bmlib/docs/manual/llm.md` (its example asserts the old fallback), both CHANGELOGs under *Changed — breaking* and *Added*, `docs/DECISIONS.md` (why unknown and not a guess; why only the app's call fetches; why all five authors mean unfiltered; the `-latest` rule), `docs/ARCHITECTURE.md` and CLAUDE.md (tree, test map, one line of rules), ROADMAP, and HANDOVER (the OpenRouter permission owed by the maintainer, Mistral not measured, what downstream must change; under 500 lines if possible).
- [ ] **Step 2:** All gates: `uv run pytest tests/ -q` with PostgreSQL (`BMLIB_TEST_POSTGRESQL_DSN`, `BMLIB_REQUIRE_POSTGRESQL=1`), `uvx ruff@0.15.20 check .` and `format --check .`, `uv run mypy`, the oracle, the Rust gates of Task 7, `cargo doc` with `-D warnings`.
- [ ] **Step 3:** Push and open a PR to `main` with `Closes #996` and `Closes #733`, each on its own line. Do not merge.
