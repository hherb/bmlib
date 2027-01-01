# bmlib.agents — Agent Base Class

Base class for building LLM-powered agents. Provides shared infrastructure for agents that call LLMs: model/provider resolution, message helpers, template rendering, and resilient JSON response parsing.

Unlike a monolithic agent framework, `BaseAgent` does not read configuration from hardcoded paths. The calling application passes in the model string and LLM client explicitly.

The package is two files, `bmlib/agents/base.py` and `bmlib/agents/metrics.py`, exporting two names — `bmlib.agents.__all__`:

| Member | Kind | Purpose |
|--------|------|---------|
| `BaseAgent` | class | The agent base class. |
| `PerformanceMetrics` | class | Thread-safe per-agent call accounting, returned by `BaseAgent.metrics`. See [Performance Metrics](#performance-metrics). |
| `chat()` / `chat_json()` | methods | LLM interaction; `chat_json()` adds parsing, retry, and truncation handling. |
| `embed()` / `embed_batch()` | methods | Embedding calls, kept out of `PerformanceMetrics`. See [Embeddings](#embeddings). |
| `test_connection()` | method | Provider reachability check. See [Connectivity](#connectivity). |
| `system_msg()` / `user_msg()` / `assistant_msg()` | static methods | `LLMMessage` constructors. |
| `render_template()` | method | Prompt rendering via the injected `TemplateEngine`. |
| `parse_json()` | static method | Four-stage JSON extraction and repair, returning `dict \| list`. Pass `require_dict=True` to demand an object. |

## Imports

```python
from bmlib.agents import (
    BaseAgent,
    ChatJsonEmptyError,
    ChatJsonError,
    ChatJsonTruncatedError,
    ChatJsonUnparseableError,
    ChatJsonWrongShapeError,
    PerformanceMetrics,
)
```

---

## BaseAgent

### Constructor

```python
class BaseAgent:
    def __init__(
        self,
        llm: LLMClient,
        model: str,
        template_engine: TemplateEngine | None = None,
        temperature: float = 0.3,
        max_tokens: int = 4096,
        embedding_model: str | None = None,
    ) -> None
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `llm` | `LLMClient` | *(required)* | The LLM client to use for chat requests. |
| `model` | `str` | *(required)* | Full model string (e.g. `"anthropic:claude-3-haiku-20240307"`). |
| `template_engine` | `TemplateEngine \| None` | `None` | Template engine for loading prompt files. Required if `render_template()` is called. |
| `temperature` | `float` | `0.3` | Default sampling temperature (lower = more deterministic). |
| `max_tokens` | `int` | `4096` | Default maximum tokens to generate. |
| `embedding_model` | `str \| None` | `None` | Default model string for [`embed()`](#embeddings) / [`embed_batch()`](#embeddings). `None` defers to the client's own default. Declared **last**, after `max_tokens`, so existing positional construction keeps working unchanged across versions. |

**Instance attributes:**

| Attribute | Type | Description |
|-----------|------|-------------|
| `self.llm` | `LLMClient` | The LLM client. |
| `self.model` | `str` | The model string. |
| `self.templates` | `TemplateEngine \| None` | The template engine. |
| `self.temperature` | `float` | Default temperature. |
| `self.max_tokens` | `int` | Default max tokens. |
| `self.embedding_model` | `str \| None` | Default embedding model. |

> **Note the name change across the boundary.** The constructor parameter is `template_engine`, but it is stored as **`self.templates`** — there is no `self.template_engine` attribute. Subclasses that touch the engine directly must use `self.templates`.

All six parameters are positional-or-keyword; there is no keyword-only marker in the signature. `model` is a full `"provider:model_name"` string (see [`bmlib.llm`](llm.md)), not a bare model name.

---

### Message Helpers

Static methods for creating `LLMMessage` instances:

#### `BaseAgent.system_msg`

```python
@staticmethod
def system_msg(content: str) -> LLMMessage
```

Create a system message.

#### `BaseAgent.user_msg`

```python
@staticmethod
def user_msg(content: str) -> LLMMessage
```

Create a user message.

#### `BaseAgent.assistant_msg`

```python
@staticmethod
def assistant_msg(content: str) -> LLMMessage
```

Create an assistant message.

---

### `BaseAgent.chat`

```python
def chat(
    self,
    messages: list[LLMMessage],
    *,
    json_mode: bool = False,
    temperature: float | None = None,
    max_tokens: int | None = None,
    **kwargs: Any,
) -> LLMResponse
```

Send a chat request through the LLM client using the agent's configured model and defaults.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `messages` | `list[LLMMessage]` | *(required)* | The conversation messages. |
| `json_mode` | `bool` | `False` | Request JSON-formatted output. |
| `temperature` | `float \| None` | `None` | Override the agent's default temperature. |
| `max_tokens` | `int \| None` | `None` | Override the agent's default max tokens. |
| `**kwargs` | `Any` | | Forwarded to `LLMClient.chat()` and on to the provider — e.g. `think=True`, `tools=`, or, for Ollama, `num_ctx=` *(0.12.0)* to load the model with that context window. See [`bmlib.llm`](llm.md). |

**Returns:** `LLMResponse`

The per-call `temperature` and `max_tokens` substitute the agent's defaults only when they are `None`; passing `0` or `0.0` is honoured as an explicit value.

> **No streaming or context-window wrapper** *(0.12.0)*. `BaseAgent` has no `chat_stream()` and no `context_window()`; call them on the client, `agent.llm.chat_stream(...)` / `agent.llm.context_window(agent.model)`. A streamed call made that way is not recorded into [`PerformanceMetrics`](#performance-metrics), which only `chat()` writes.

---

### `BaseAgent.chat_json`

```python
def chat_json(
    self,
    messages: list[LLMMessage],
    *,
    temperature: float | None = None,
    max_tokens: int | None = None,
    max_retries: int = 3,
    retry_context: str = "",
    require_dict: bool = False,
    **kwargs: object,
) -> dict | list
```

Send a chat request in JSON mode, parse the result, and retry on empty, unparseable, or truncated responses. This is the method agent subclasses should call — it combines [`chat()`](#baseagentchat) with [`parse_json()`](#baseagentparse_json) and exponential backoff.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `messages` | `list[LLMMessage]` | *(required)* | The conversation messages. |
| `temperature` | `float \| None` | `None` | Override the agent's default temperature. Also selects the truncation policy (see below). |
| `max_tokens` | `int \| None` | `None` | Override the agent's default max tokens. |
| `max_retries` | `int` | `3` | Total attempts, not extra attempts after the first. *(0.13.0)* Fewer than one is one, as in Rust; `0` used to make no request and raise `ChatJsonUnparseableError` for a reply never asked for (#574). |
| `retry_context` | `str` | `""` | Label naming the task being attempted, folded into every retry, error, and failure message — `retry_context="quality classification"` turns `Retry 2/3 after 2s` into `Retry 2/3 for quality classification after 2s`. Also appears in the truncation `ValueError` and the final exhaustion message. Empty by default, in which case every message reads exactly as it did before this parameter existed. |
| `require_dict` | `bool` | `False` | Demand a JSON object. A response that parses to anything else is retried like any other bad response — see [Shape handling](#shape-handling). |
| `**kwargs` | `object` | | Forwarded to `chat()` and on to the provider. |

**Returns:** the parsed `dict`, or the parsed `list` when `require_dict` is unset and the model answered with a top-level array. `@overload` on `Literal[True]` narrows the return to `dict` for `require_dict=True`, so strict callers need no `isinstance` check. A third overload takes a plain `bool` and returns the union, so `require_dict=self.strict` — a runtime flag, which matches neither literal — still type-checks.

**Raises:** `ValueError` — immediately on truncation at temperature 0, immediately on a wrong shape at temperature 0 under `require_dict`, or after all attempts are exhausted.

`json_mode=True` is always set; it is not a parameter.

**Backoff.** Attempts run as `for attempt in range(max_retries)`. Before every attempt after the first, the method logs a WARNING naming the previous error and sleeps `2 ** (attempt - 1)` seconds — 1s, 2s, 4s, …

---

#### Truncation handling

A response that stopped because it hit the token ceiling is reported as *truncation*, not as an "unparseable response". Truncation is detected from `LLMResponse.stop_reason` against a module constant:

```python
# bmlib/agents/base.py
_TRUNCATION_STOP_REASONS = ("max_tokens", "length")
```

Anthropic reports `"max_tokens"`; OpenAI-compatible providers report `"length"`.

The truncation check runs **first on every attempt** — before the empty-content check and before parsing. The four outcomes:

| Outcome | Condition | Behaviour |
|---------|-----------|-----------|
| **Complete despite truncation** | `stop_reason` is a truncation reason, but the content is complete JSON **as written** — it parses directly or as a whole span (stages 1–2 of [`parse_json()`](#baseagentparse_json)), with no repair and no fragment | The parsed value is **returned as-is**. A truncation `stop_reason` is not automatically a failure. |
| **Truncated at temperature 0** | Content is not complete as written and the effective temperature is exactly `0.0` | Raises `ValueError` (*(0.12.0)* `ChatJsonTruncatedError`) **immediately — no retry**. Greedy sampling reproduces the identical truncation, so retrying only pays for it again. *(0.13.0, #708)* Not where the model is sent no `temperature`, or ignores it — see below. |
| **Truncated above temperature 0** | Content is not complete as written and the effective temperature is `> 0` | Logged at ERROR with the full response, then falls into the normal retry path — a resample may produce a shorter completion that fits. The truncation message is kept as `last_error`, so the final exhaustion error names truncation as the real cause. |
| **Exhaustion** | All `max_retries` attempts consumed | Raises `ValueError(f"Failed after {max_retries} attempts{context}: {last_error}")`, where `context` is `" for <retry_context>"`, or empty — *(0.12.0)* the `ChatJson*Error` subclass naming the last attempt's cause; see [Which failure it was](#which-failure-it-was-0120). |

The effective temperature is `temperature if temperature is not None else self.temperature` — an agent constructed with `temperature=0.0` gets the no-retry policy even when the call site passes nothing.

*(0.13.0, #708)* **Only where the model obeys its temperature.** Anthropic is sent none (#705), nor is an [OpenAI reasoning model](llm.md#openai), which since #999 *(unreleased)* includes GPT-5 and later, so each samples at its API's default and is not greedy at 0: there a truncation or a wrong shape at temperature 0 takes the normal retries, as above 0. *(unreleased, #731)* So does every DeepSeek model but `deepseek-chat`: DeepSeek is sent the temperature, and its models ignore it while they think, which they do by default. The rule reads the model's name alone, so with `think=False` it still retries. `chat_json()` asks `LLMClient.honours_temperature(model)` (`BaseProvider.honours_temperature`, `True` unless a provider overrides it); Rust's `ChatSource::honours_temperature` (default `true`), which the quality agents' and the condenser's `ClientSource` answers with `LlmClient::honours_temperature` — read off the request's provider and model, and held by tests to what `chat_body` sends.

**"Complete as written" is not "parses".** `parse_json()` repairs — it closes the brackets and strings the model never closed — so a response that stopped mid-value parses into a complete-looking object: `{"summary": "The study found that metformin` becomes a whole string field, and `{"n": 12` a number the stream never finished. Until *(0.11.0)* the shortcut asked only whether the content parsed and returned exactly those (#300); a response that parses only after repair, or yields only a nested fragment, is now the truncation it is. A response that stopped *normally* is still repaired and returned, with `parse_json()`'s WARNING.

The truncation error message names the budget that was actually in force (`max_tokens` if given, otherwise `self.max_tokens`):

```
response truncated at max_tokens=256 (stop_reason='max_tokens') — raise max_tokens or request less output
```

**The other failure modes** are treated as ordinary retryable errors:

| Failure | `last_error` | Log level |
|---------|--------------|-----------|
| Empty content after `.strip()` | `"empty response from model"` | WARNING — treated as a transport/model error. |
| `parse_json()` raises `ValueError` | `"unparseable response"` | ERROR, **with the full model output** for diagnosis. A bare scalar answer (`42`) lands here — it is outside `parse_json()`'s `dict \| list` contract. The attempts after it carry `JSON_CORRECTION_NOTE` on the last user turn (`bmlib.agents.with_json_correction(messages)`, a user turn of its own when the last is not one), so a retry at temperature 0 asks something new *(0.13.0, #717)*; the reply itself is not sent back. The note is added once and stays on every later attempt of the call, whatever that attempt's reply; no other row adds it. |
| `require_dict=True` and the result is not a dict | `"expected a JSON object, got list"` | ERROR. A separate diagnosis from unparseability: the response *was* valid JSON, just the wrong shape. At temperature 0 this raises immediately instead, for the same reason truncation does. |

**Example — reacting to the two kinds of failure:**

```python
try:
    data = agent.chat_json(
        [agent.system_msg("Reply with JSON only."), agent.user_msg(prompt)],
        temperature=0.0,
        max_tokens=256,
    )
except ValueError as exc:
    if "truncated" in str(exc):
        # Deterministic: retrying is futile, so widen the budget instead.
        data = agent.chat_json(
            [agent.system_msg("Reply with JSON only."), agent.user_msg(prompt)],
            temperature=0.0,
            max_tokens=1024,
        )
    else:
        raise
```

---

#### Shape handling

`chat_json()` returns whatever the response parsed to, so a model that answers with a top-level array yields that array **whole**. Callers that need an object pass `require_dict=True` rather than assuming one:

```python
data = agent.chat_json(
    [agent.system_msg("Reply with a JSON object."), agent.user_msg(prompt)],
    require_dict=True,
)
data["score"]  # safe — a list would have been retried, then raised
```

A wrong shape is not a parse failure, and the two are reported separately: `chat_json()` runs its own `isinstance` check instead of catching a `ValueError` out of `parse_json()`, because `"unparseable response"` and `"expected a JSON object, got list"` are different diagnoses and message-sniffing to separate them would be fragile. The check covers both return paths — the normal one and the truncation path's `_try_parse_complete()` shortcut, which must not hand back a list either.

| Effective temperature | Behaviour on a wrong shape |
|---|---|
| `> 0` | Logged at ERROR, then the normal backoff retry — a resample may answer with the object that was asked for. The final exhaustion error names the shape. |
| exactly `0.0` | Raises `ValueError` (*(0.12.0)* `ChatJsonWrongShapeError`) **immediately — no retry**. Greedy sampling returns the same array from the same messages, exactly as it reproduces a truncation. *(0.13.0, #708)* Retried as above 0 where the model is sent no `temperature`. |

This mirrors the truncation policy deliberately: two adjacent branches in one method must not sit on opposite rules for the same reason. It matters for a caller pinning temperature 0 for reproducibility — which is exactly the caller most likely to want `require_dict`.

---

#### Which failure it was *(0.12.0)*

Every way `chat_json()` gives up raises a subclass of `ChatJsonError`, itself a `ValueError`, so an existing `except ValueError` still catches all of them:

| Class | Cause |
|---|---|
| `ChatJsonTruncatedError` | The reply hit the output ceiling. Raise `max_tokens`. |
| `ChatJsonWrongShapeError` | The reply parsed, but not as the object `require_dict` asked for. |
| `ChatJsonEmptyError` | The model returned nothing. |
| `ChatJsonUnparseableError` | The reply did not parse as JSON. |

An immediate raise (a truncation or a wrong shape at temperature 0) names its own cause; the raise after the retries are spent names the **last** attempt's. The message text is unchanged. A provider's own exception still propagates as raised, not wrapped. The classes mirror the Rust port's `ChatJsonError` variants, less `Transport`. Import them from `bmlib.agents`.

### `BaseAgent.render_template`

```python
def render_template(self, template_name: str, **variables: Any) -> str
```

Render a prompt template using the configured template engine — delegates to `self.templates.render(template_name, **variables)`.

**Raises:** `RuntimeError` if `self.templates` is `None`:

```
No template engine configured — cannot render 'scoring.txt'
```

---

### `BaseAgent.parse_json`

```python
@staticmethod
def parse_json(text: str, *, require_dict: bool = False) -> dict | list
```

Extract and parse JSON from LLM response text, escalating through four stages and stopping at the first that succeeds:

1. **Direct parse** — `json.loads(text)`.
2. **Whole-span extraction** — [`extract_json(text, allow_fragments=False)`](llm.md#bmlibllmutilsextract_json) from `bmlib.llm.utils`. Walks the candidate spans yielded by `iter_json_spans()` — fenced code blocks first, then balanced `{...}`/`[...]` spans — and returns the first candidate that parses **to a dict**, falling back to the best span that parses at all if no candidate is an object. A greedy first-brace-to-last-brace match would swallow prose between two separate objects; walking balanced spans does not. If nothing whole parses, the extractor returns the input unchanged and this stage is skipped rather than re-parsed.
3. **Repair** — `extract_and_repair_json()` from `bmlib.llm.json_repair`. Walks the same candidate spans (with nested-object candidates suppressed, so it can never return an object nested inside a candidate it has already rejected) and returns the first that either validates as-is or repairs: single-quote string delimiters, trailing commas, missing commas, unquoted keys, unescaped newlines/tabs/control characters inside strings, and truncated output (missing closing brackets are appended). **A repaired candidate logs a WARNING** naming the response as possibly truncated — repair closes brackets, so a truncated response can parse into a valid but incomplete object.
4. **Nested fragment** — `extract_json(text)` with fragments allowed, for a span that neither parsed nor repaired. Only `'[{"a": 1}, invalid junk]'`-shaped input reaches here: nothing whole is recoverable, so the object dug out of the inside beats reporting the response unparseable.

**Stage order matters, and 4 comes after 3 deliberately.** A truncated array of objects — `'[{"a": 1}, {"b": 2}'` — never balances, so the only span extraction can offer is the first object. Taking it at stage 2 would drop the sibling *and* skip stage 3's truncation warning; letting repair go first closes the bracket and recovers the whole array — and, since *(0.11.0)*, the same holds with the last object still open, `'[{"a": 1}, {"b": 2'`, which needs `}]` and could not be repaired before (#299). That is the same silent loss the whole-span preference exists to prevent, one level up.

**Returns:** whatever the response parsed to — `dict | list`, because both really happen. A model that answers with a top-level array yields that array **whole**, including when the array sits unfenced in prose. Callers that need an object pass `require_dict=True`, which raises rather than returning a non-object; `@overload` on `Literal[True]` narrows the return to `dict` for them, and a third `bool` overload keeps a caller passing a runtime flag (`require_dict=self.strict`) type-checkable.

**`dict | list` is the whole contract, and it is enforced.** A response that parses to a bare scalar — `42`, `"done"`, `true`, `null` — raises rather than being handed back past an annotation that excludes it. A scalar is not a structured answer to a `json_mode` request, and returning one only defers the failure to the caller's first subscript. Inside `chat_json()` it surfaces as an ordinary unparseable response and is retried.

**Raises:** `ValueError` if all four stages fail. The message embeds the first 200 characters of the input:

```
Could not parse JSON from LLM response: '<first 200 chars>'
```

Also `ValueError` when the result is outside the contract, naming the shape it got:

```
expected a JSON object or array, got int      # any scalar result
expected a JSON object, got list              # require_dict=True only
```

**Only numbers JSON defines are read** *(0.13.0)*: every stage decodes with [`strict_json_loads()`](llm.md#strict_json_loads), so `NaN`, `Infinity`, `-Infinity`, a float past the binary64 range (`1e999`) and an integer past it are a decode failure at every stage, and a reply carrying one is unparseable — `ChatJsonUnparseableError` from `chat_json()`, as in Rust, where the same reply gave `UnusableReply` while Python returned a result (#572). Before, `json.loads()` read them as `nan`, `inf` and an exact `int`. `1e-999` still reads as `0.0`. A lone surrogate escape and nesting deeper than 127 levels are refused the same way. **A refusal is final**: the extraction, repair and fragment stages each read another span of the reply, so once any decode has refused a value none of them may answer — `[{"a": 1}, {"b": NaN}]` is unparseable, not `{"a": 1}` — and the `ValueError` names the refusal (`LLM response holds what JSON does not define (NaN is not a JSON value): …`).

`RecursionError` is caught at every stage alongside the decode errors. `json.loads()` descends recursively, so text nested past the interpreter's stack limit — `'{"j": ' * 20000`, the shape a repetition-looping model emits — blows the stack rather than failing to decode. Such a response is unparseable, and the contract is to report that as `ValueError`.

**Example:**

```python
# All of these work:
BaseAgent.parse_json('{"score": 8}')                    # stage 1
BaseAgent.parse_json('```json\n{"score": 8}\n```')      # stage 2
BaseAgent.parse_json('The result is {"score": 8}.')     # stage 2
BaseAgent.parse_json("{'score': 8,}")                   # stage 3 — quotes + trailing comma
BaseAgent.parse_json('{"score": 8, "notes": "cut off')  # stage 3 — truncation repair
BaseAgent.parse_json('[{"a": 1}, invalid junk]')        # stage 4 -> {"a": 1}

# An array answer comes back whole, in every shape:
BaseAgent.parse_json('[{"pmid": "1"}, {"pmid": "2"}]')           # -> list of 2
BaseAgent.parse_json('Records: [{"pmid": "1"}, {"pmid": "2"}]')  # -> list of 2
BaseAgent.parse_json('[{"pmid": "1"}, {"pmid": "2"}')            # -> list of 2, repaired

# Demand an object instead:
BaseAgent.parse_json('[{"pmid": "1"}]', require_dict=True)       # ValueError

# A scalar is outside the contract either way:
BaseAgent.parse_json('42')                                       # ValueError
```

> **Stage 3 can close a truncated response, and that is why `chat_json()` does not accept its result on the truncation path.** Repaired truncation means the tail of the JSON was invented by bracket-closing, so a direct `parse_json()` caller should treat trailing fields as unreliable; [`chat_json()`](#truncation-handling) knows the stop reason and so reports the truncation instead (*(0.11.0)*, #300). Closing the openers is a stack, innermost first — `'[{"a": 1}, {"b": 2'` needs `}]` — and until *(0.11.0)* it appended every `]` before every `}`, so that shape failed stage 3 and fell to stage 4, which returned `{"a": 1}` and dropped the sibling (#299).

> **`salvage_json_fields()` is an opt-in last resort, not a fifth stage.** `parse_json()` never calls it automatically — silently returning partial data would turn a loud failure into a quiet wrong answer. When only a few known fields matter, catch the `ValueError` from `parse_json()` and call `salvage_json_fields(text, keys)` yourself; see [llm.md](llm.md#salvage_json_fields).

Internally, `chat_json()`'s truncation path uses the private static method `_try_parse_complete(text)`: stages 1 and 2 only, returning `None` instead of raising — for empty input, for text only repair or a fragment could rescue, and for a bare scalar, which `parse_json()` refuses. The `require_dict` check lives in `chat_json()` rather than there, so the truncation shortcut still reports "truncated" and "wrong shape" as the distinct outcomes they are.

---

## Performance Metrics

`BaseAgent` accumulates call statistics into a private `PerformanceMetrics` instance (`self._metrics`), independent of the process-wide `TokenTracker` (`bmlib.llm`). `PerformanceMetrics` answers "what did this agent do"; `TokenTracker` answers "what has this process spent" — an agent's calls never write to global state, and nothing feeds a shared tracker automatically.

### `BaseAgent.metrics`

```python
@property
def metrics(self) -> PerformanceMetrics
```

An independent snapshot — a `PerformanceMetrics` copy taken under the internal lock. Reading `agent.metrics` while another thread is mid-call is safe; mutating the returned object has no effect on the agent.

### `BaseAgent.reset_metrics` / `start_metrics` / `stop_metrics`

```python
def reset_metrics(self) -> None
def start_metrics(self) -> None
def stop_metrics(self) -> None
```

`reset_metrics()` clears every counter and both time marks. `start_metrics()` / `stop_metrics()` set `start_time` / `end_time` (what `elapsed_time_seconds` measures against) — they do not gate whether calls are recorded; `chat()` records into the counters regardless of whether a collection period has been started.

### `BaseAgent.format_metrics_report`

```python
def format_metrics_report(self) -> str
```

Shorthand for `agent.metrics.format_report(title=type(agent).__name__)` — a human-readable report titled with the agent's class name.

### What gets recorded

`chat()` times each call with `time.monotonic()` and calls `PerformanceMetrics.add_request(prompt_tokens, completion_tokens, wall_time_seconds)` **only on success** — a raised call (network error, provider exception) records nothing, so a burst of failures does not silently deflate `tokens_per_second`. `chat_json()` additionally calls `add_retry()` before every attempt after the first, so `total_requests` counts attempts (each one a successful `chat()` call) and `total_retries` counts attempts beyond the first for the same logical request.

`embed()` / `embed_batch()` calls are **not** recorded — see [Embeddings](#embeddings).

### `PerformanceMetrics`

```python
from bmlib.agents import PerformanceMetrics
```

Thread-safe: an internal `threading.Lock` guards every mutation, so a `BaseAgent` shared across worker threads accumulates correctly.

**Fields:**

| Field | Type | Description |
|-------|------|--------------|
| `total_prompt_tokens` | `int` | Tokens sent to the model, summed across requests. |
| `total_completion_tokens` | `int` | Tokens generated by the model, summed across requests. |
| `total_tokens` | `int` | `total_prompt_tokens + total_completion_tokens`. |
| `total_requests` | `int` | Successful requests — every attempt that returned, not just the first per logical call. |
| `total_retries` | `int` | Attempts beyond the first, across all `chat_json()` calls. Counted when an attempt *begins*, so a retry whose request then raises is counted without a matching entry in `total_requests`. |
| `total_wall_time_seconds` | `float` | Wall-clock time inside successful requests only, accumulated from `time.monotonic()`. |
| `start_time` | `float \| None` | `time.time()` at the last `mark_start()` / `start_metrics()`, or `None`. An absolute timestamp, for rendering as a date — durations come from `elapsed_time_seconds`. |
| `end_time` | `float \| None` | `time.time()` at the last `mark_end()` / `stop_metrics()`, or `None` while still running. Absolute, as `start_time`. |

**Methods:**

| Method | Description |
|--------|-------------|
| `add_request(prompt_tokens, completion_tokens, wall_time_seconds)` | Record one successful call. |
| `add_retry()` | Record one retry attempt. |
| `mark_start()` | Set `start_time` to now, clear `end_time`. |
| `mark_end()` | Set `end_time` to now. |
| `reset()` | Clear every counter and both time marks. |
| `snapshot()` | Return an independent copy, read under the lock, carrying the monotonic marks across so its `elapsed_time_seconds` matches the original's. The only supported way to copy an instance — the `threading.Lock` field makes `copy.deepcopy()` and `pickle` raise `TypeError` directly on a `PerformanceMetrics`. |
| `to_dict()` | Serialise to a plain dict, including the derived properties below (each rounded). |
| `from_dict(data)` | Classmethod; rebuild from `to_dict()` output. Derived values are ignored — they are recomputed from the raw fields. |
| `format_report(title=None)` | Render a human-readable, multi-line report. The heading line is omitted entirely when `title` is `None`. |

**Properties (derived, not stored):**

| Property | Formula | Notes |
|----------|---------|-------|
| `elapsed_time_seconds` | Monotonic time since `mark_start()`, frozen at `mark_end()` | Measured on `time.monotonic()`, not on the `time.time()` timestamps in `start_time` / `end_time`. A wall-clock *difference* can be distorted — or made negative — by an NTP step or a DST change mid-run, and `format_report()` prints this figure directly against `total_wall_time_seconds`, which is itself accumulated from `time.monotonic()`; two clocks either side of that comparison is how "12.3s elapsed (14.1s in requests)" gets printed. An instance rebuilt by `from_dict()` has no monotonic marks — they are not meaningful across processes, so they are not serialised — and falls back to `end_time - start_time`. `0.0` if `start_time` is `None`. |
| `tokens_per_second` | `total_completion_tokens / total_wall_time_seconds` | Wall time, not model-inference time — no provider reports inference time through bmlib (`LLMResponse.duration_seconds` is declared but never populated), so an inference-time figure would be permanently zero. `0.0` if no wall time has accumulated. |
| `average_tokens_per_request` | `total_tokens / total_requests` | `0.0` if there have been no requests. |

**Example:**

```python
agent = ScoringAgent(llm=llm, model="anthropic:claude-3-haiku-20240307")
agent.start_metrics()
for title, abstract in papers:
    agent.score(title, abstract)
agent.stop_metrics()

print(agent.format_metrics_report())
# === ScoringAgent Performance Metrics ===
# Requests:     42 (3 retries)
# Tokens:       18,204 total (15,900 prompt + 2,304 completion)
# Time:         61.40s elapsed (58.12s in requests)
# Speed:        39.6 tokens/sec
# Avg/Request:  433 tokens

snap = agent.metrics    # an independent copy
agent.reset_metrics()   # snap is unaffected — it was already copied out
```

---

## Embeddings

### `BaseAgent.embed`

```python
def embed(self, text: str, model: str | None = None) -> list[float]
```

Embed *text* through `self.llm.embed()`, returning the raw vector.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | Text to embed. |
| `model` | `str \| None` | `None` | Overrides `self.embedding_model` for this call. `None` falls back to the agent's `embedding_model`, then to the client's own default. |

**Raises:** `ValueError` if the provider returns an empty vector.

### `BaseAgent.embed_batch`

```python
def embed_batch(
    self,
    texts: list[str],
    model: str | None = None,
    max_batch_size: int | None = None,
) -> list[list[float]]
```

Embed *texts* in as few provider requests as possible — several times faster than looping `embed()` over a bulk corpus.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `texts` | `list[str]` | *(required)* | Texts to embed. An empty list returns `[]` without contacting the provider. |
| `model` | `str \| None` | `None` | Overrides `self.embedding_model`. |
| `max_batch_size` | `int \| None` | `None` | Maximum texts per provider request; `None` lets the provider choose. |

**Returns:** one vector per input text, in input order.

**Raises:** `ValueError` if the provider returns a different number of vectors than texts given.

### `embedding_model`

Constructor parameter and instance attribute (`self.embedding_model`) — see the [constructor table](#constructor) above.

> **Embedding calls do not touch `PerformanceMetrics`.** Mixing embedding tokens into `tokens_per_second` — a figure about generation throughput — would distort it. Track embedding usage via `TokenTracker` or the raw `EmbeddingResponse` / `BatchEmbeddingResponse` if you need it.

---

## Connectivity

### `BaseAgent.test_connection`

```python
def test_connection(self) -> bool
```

Reports whether this agent's provider is reachable — nothing more. The provider is taken from the `"provider:model"` prefix of `self.model` when present, otherwise `self.llm.default_provider`.

This answers reachability only. Whether *this specific model* is installed or available is a separate question, answered by `llm.list_models(provider)` — a reachable Ollama server can still be missing the model `self.model` names.

---

## Creating Custom Agents

Subclass `BaseAgent` to build task-specific agents:

```python
from bmlib.agents import BaseAgent
from bmlib.llm import LLMClient
from bmlib.templates import TemplateEngine
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class ScoringAgent(BaseAgent):
    """Scores paper relevance to user interests."""

    def score(self, title: str, abstract: str, interests: list[str]) -> dict:
        prompt = self.render_template(
            "scoring.txt",
            title=title,
            abstract=abstract,
            interests=interests,
        )
        try:
            return self.chat_json(
                messages=[
                    self.system_msg("You are a biomedical paper relevance scorer."),
                    self.user_msg(prompt),
                ],
                temperature=0.1,
                max_tokens=256,
            )
        except ValueError as exc:
            # Retries are already exhausted by chat_json; degrade rather than raise.
            logger.warning("Scoring failed: %s", exc)
            return {"score": 0, "reason": "unavailable"}


# Usage
llm = LLMClient()
engine = TemplateEngine(default_dir=Path("prompts/"))
agent = ScoringAgent(
    llm=llm,
    model="anthropic:claude-3-haiku-20240307",
    template_engine=engine,
    temperature=0.1,
    max_tokens=512,
)

result = agent.score(
    title="A Randomized Controlled Trial of ...",
    abstract="We conducted a double-blind RCT ...",
    interests=["oncology", "immunotherapy"],
)
print(f"Relevance score: {result['score']}/10")
```

### Design Pattern

The typical agent pattern is:

1. **Render a prompt** from a template with task-specific variables
2. **Build messages** with `system_msg()` + `user_msg()`
3. **Call `self.chat_json()`** for structured output — it sets `json_mode`, parses, and retries in one step
4. **Convert the dict** into a domain object (dataclass, dict, etc.)
5. **Catch the exception** and return a neutral value rather than propagating

This keeps agent logic focused on the domain while `BaseAgent` handles LLM plumbing.

> **Prefer `chat_json()` over `chat(json_mode=True)` + `parse_json()`.** The manual pairing gets no retries, no backoff, and no truncation diagnosis — a response that hit the token ceiling surfaces as a bare "Could not parse JSON" instead of naming the budget that caused it. Reach for `chat()` directly only when you want the raw `LLMResponse` (token counts, `stop_reason`, tool calls) or non-JSON output.

### In-tree examples

The two `BaseAgent` subclasses shipped with bmlib both follow this pattern — see [`bmlib.quality`](quality.md) for the full pipeline:

| Agent | Method | Call settings | On failure |
|-------|--------|---------------|------------|
| `StudyClassifier` (Tier 2) | `classify(title, abstract)` | constructor defaults `temperature=0.1, max_tokens=1024`; `require_dict=True` | Logs a warning, returns `QualityAssessment.unclassified()` |
| `QualityAgent` (Tier 3) | `assess(title, abstract)` | constructor defaults `temperature=0.2, max_tokens=4096`; `require_dict=True` | Logs a warning, returns `QualityAssessment.unclassified()` |

Neither passes *sampling* arguments to `chat_json()`, so the constructor's values apply — a call-site argument would silently override whatever the constructor was given, which is what once made the classifier's budget impossible to raise.

Both pass `require_dict=True`, because both hand the result to a `_parse_data()` that calls `.get()`. Without it a top-level array raised `AttributeError` into the broad `except Exception` below and degraded the paper to `UNCLASSIFIED` — no retry, and nothing in the log naming the shape.

Both run at temperature `> 0`, so neither a truncated response nor a wrong shape fails fast: each consumes the full retry budget, buying up to three attempts at a usable answer instead of one silent failure. Neither propagates the `ValueError`: a failed assessment degrades one document rather than aborting a batch.

> **What that costs in a batch.** `QualityManager.assess_batch()` is a serial loop, and the retry backoff is a blocking `time.sleep`. A model that answers *every* request with the wrong shape now spends 3 calls plus ~3s per paper where it previously spent 1 call and no sleep — a real difference across a few thousand records. The trade is deliberate: the alternative is one silent `UNCLASSIFIED` per paper with nothing in the log to explain it. If the log fills with `expected a JSON object`, fix the prompt or the model rather than absorbing the retries.
