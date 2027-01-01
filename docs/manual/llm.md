# bmlib.llm — LLM Abstraction Layer

Unified interface for interacting with large language models across multiple providers. Routes requests to the appropriate provider based on model strings of the form `"provider:model_name"`.

Beyond plain chat, the module provides tool calling, embeddings, token accounting, JSON repair for malformed model output, and text chunking for documents that exceed a context window.

## Installation

```bash
# Anthropic Claude
pip install bmlib[anthropic]

# Ollama (local models)
pip install bmlib[ollama]

# OpenAI (also enables DeepSeek, Mistral, Gemini and oMLX via OpenAI-compatible base)
pip install bmlib[openai]

# Multiple providers
pip install bmlib[anthropic,ollama,openai]

# Everything
pip install bmlib[all]
```

The `anthropic` extra requires `anthropic>=0.41` *(0.12.0; it was `>=0.30`)*, the first release with `models.retrieve`, which [`LLMClient.context_window`](#llmclientcontext_window-0120) uses.

## Imports

```python
from bmlib.llm import (
    JSONRepairError,
    LLMClient,
    # Data types
    BatchEmbeddingResponse,
    EmbeddingResponse,
    LLMMessage,
    LLMResponse,
    LLMToolCall,
    LLMToolDefinition,
    # Streaming (0.12.0)
    StreamDelta,
    StreamError,
    StreamState,
    run_stream,
    # Prices (unreleased)
    PriceRefresh,
    PriceRefreshStatus,
    refresh_prices,
    reset_prices,
    TextChunk,
    TextChunker,
    TokenTracker,
    chunk_text,
    combine_title_and_text,
    extract_and_repair_json,
    get_llm_client,
    get_text_with_priority,
    get_token_tracker,
    iter_json_spans,
    process_with_map_reduce,
    process_with_rolling_summary,
    repair_json,
    reset_llm_client,
    reset_token_tracker,
    safe_json_loads,
    salvage_json_fields,
    supports_tools,
)
```

Provider-level types are **not** re-exported from `bmlib.llm`; import them from the provider subpackage:

```python
from bmlib.llm.providers import (
    BaseProvider,
    ModelMetadata,
    ModelPricing,
    ProviderCapabilities,
    get_provider,
    list_providers,
    register_provider,
)
```

`TokenUsageRecord` and `TokenUsageSummary` live in `bmlib.llm.token_tracker`, and `extract_json` in `bmlib.llm.utils`. *(0.12.0)* The stream constants and a provider author's helpers (`STREAM_PROTOCOLS`, `STREAM_USAGE_PROVIDERS`, `CANCELLED_STOP_REASON`, `closing_stream`, `refuse_tools`, `sdk_events`; *(0.13.0)* `read_stream`, `CANCEL_POLL_SECONDS`, `Stop` and `stop_reader`) live in `bmlib.llm.stream`; the context-window errors and table (`ContextWindowError`, `NoSuchModelError`, `KNOWN_CONTEXT_WINDOWS`, `known_context_window`) in `bmlib.llm.context_window`.

---

## Data Types

### `LLMMessage`

```python
@dataclass
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_call_id: str | None = None
    tool_calls: list[LLMToolCall] | None = None
```

A message in an LLM conversation.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `role` | `Literal["system", "user", "assistant", "tool"]` | *(required)* | The role of the message sender. `"tool"` carries a tool-call result back to the model. |
| `content` | `str` | *(required)* | The text content of the message. For `role="tool"` messages this should be a JSON-encoded string of the tool output. May be empty for assistant messages that consist solely of tool calls. |
| `tool_call_id` | `str \| None` | `None` | For `role="tool"` messages, the id of the tool call being answered. Ignored for other roles. |
| `tool_calls` | `list[LLMToolCall] \| None` | `None` | For `role="assistant"` messages that replay a turn in which the model invoked tools. Ignored for other roles. |

**Example:**

```python
system = LLMMessage(role="system", content="You are a research assistant.")
user = LLMMessage(role="user", content="Summarise this paper.")
```

---

### `LLMToolDefinition`

```python
@dataclass
class LLMToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any] = field(default_factory=dict)
```

Definition of a tool the model may call. Follows the OpenAI function-calling JSON Schema format; providers needing a different shape (e.g. Anthropic's `input_schema`) convert internally.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `name` | `str` | *(required)* | Canonical tool name. Unique within a tool list and matching `[a-zA-Z0-9_-]{1,64}`. |
| `description` | `str` | *(required)* | What the tool does. The model reads this to decide when to call it, so clarity matters. |
| `parameters` | `dict[str, Any]` | `{}` | JSON Schema describing the tool's parameters. |

**Example:**

```python
add_tool = LLMToolDefinition(
    name="add",
    description="Add two integers and return the sum",
    parameters={
        "type": "object",
        "properties": {
            "a": {"type": "integer"},
            "b": {"type": "integer"},
        },
        "required": ["a", "b"],
    },
)
```

---

### `LLMToolCall`

```python
@dataclass
class LLMToolCall:
    id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
```

A tool invocation emitted by the model, returned in `LLMResponse.tool_calls`.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `id` | `str` | *(required)* | Provider-assigned id for this call. Echo it back in the following `role="tool"` message's `tool_call_id`. |
| `name` | `str` | *(required)* | Name of the tool being invoked. Matches one of the names passed in `tools=`. |
| `arguments` | `dict[str, Any]` | `{}` | Arguments the model passes to the tool, **already parsed** into a plain dict — do not call `json.loads()` on it. Validate against the tool's schema before executing. |

---

### `LLMResponse`

```python
@dataclass
class LLMResponse:
    content: str
    model: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    stop_reason: str | None = None
    duration_seconds: float = 0.0
    tool_calls: list[LLMToolCall] | None = None
    thinking: str | None = None
    cached_input_tokens: int = 0
    cache_write_tokens: int = 0
```

Response from an LLM request.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `content` | `str` | *(required)* | The text response from the model. May be empty when the model emits only tool calls. |
| `model` | `str` | `""` | The model that generated the response. |
| `input_tokens` | `int` | `0` | Number of input tokens consumed. |
| `output_tokens` | `int` | `0` | Number of output tokens billed, the model's thinking included. |
| `total_tokens` | `int` | `0` | Total tokens used. Auto-computed as `input_tokens + output_tokens` if left at `0`. |
| `stop_reason` | `str \| None` | `None` | Why the model stopped generating (e.g. `"stop"`, `"max_tokens"`). Tool-capable providers report `"tool_use"` (Anthropic) or `"tool_calls"` (OpenAI/Ollama) when a tool call caused the stop. |
| `duration_seconds` | `float` | `0.0` | Wall-clock time spent in the request. |
| `tool_calls` | `list[LLMToolCall] \| None` | `None` | Tool invocations the model emitted, or `None` if it called no tool. |
| `thinking` | `str \| None` | `None` | The model's reasoning trace, separated from `content`, when the provider returns one. Request it with the `think` kwarg — see [Thinking / Reasoning](#thinking--reasoning). |
| `cached_input_tokens` *(unreleased)* | `int` | `0` | How many of `input_tokens` the provider read from its cache. `0` when it states none. |
| `cache_write_tokens` *(unreleased)* | `int` | `0` | How many of `input_tokens` the provider wrote to its cache. `0` when it states none. |

---

### `EmbeddingResponse`

```python
@dataclass
class EmbeddingResponse:
    embedding: list[float]
    model: str = ""
    dimensions: int = 0
    input_tokens: int = 0
```

Response from an embedding request.

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `embedding` | `list[float]` | *(required)* | The embedding vector. |
| `model` | `str` | `""` | The model that generated the embedding. |
| `dimensions` | `int` | `0` | Number of dimensions in the vector. |
| `input_tokens` | `int` | `0` | Number of input tokens processed. |

---

### `BatchEmbeddingResponse`

```python
@dataclass
class BatchEmbeddingResponse:
    embeddings: list[list[float]]
    model: str = ""
    dimensions: int = 0
    input_tokens: int = 0
```

Response from a batch embedding request ([`LLMClient.embed_batch`](#llmclientembed_batch)).

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `embeddings` | `list[list[float]]` | *(required)* | One embedding vector per input text, in input order. |
| `model` | `str` | `""` | The model that generated the embeddings. |
| `dimensions` | `int` | `0` | Number of dimensions per vector (0 for an empty batch). |
| `input_tokens` | `int` | `0` | Total input tokens processed across the whole batch. |

---

## LLMClient

The central class for all LLM interactions. Automatically routes requests to the correct provider based on the model string.

### Constructor

```python
class LLMClient:
    def __init__(
        self,
        default_provider: str = "anthropic",
        ollama_host: str | None = None,
        anthropic_api_key: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `default_provider` | `str` | `"anthropic"` | Provider to use when no `"provider:"` prefix is in the model string. Normalised to lowercase. |
| `ollama_host` | `str \| None` | `None` | Ollama server URL. Defaults to `OLLAMA_HOST` env var or `http://localhost:11434`. A scheme-less `host:port` may carry a path — `localhost:11434/ollama`, the reverse-proxy form, is read as the SDK reads it; until *(0.11.0)* the provider refused to construct on it (#301). |
| `anthropic_api_key` | `str \| None` | `None` | Anthropic API key. Defaults to `ANTHROPIC_API_KEY` env var. |
| `api_key` | `str \| None` | `None` | Generic API key used by OpenAI-compatible providers (OpenAI, DeepSeek, Mistral, Gemini, oMLX). Each provider but oMLX also checks its own env var (e.g. `OPENAI_API_KEY`). |
| `base_url` | `str \| None` | `None` | Override the base URL for OpenAI-compatible providers. Each provider has its own default. |

Provider instances are created lazily on first use and cached for the lifetime of the client.

---

### Model String Format

Model strings use the format `"provider:model_name"`:

```
"anthropic:claude-sonnet-5-5"
"openai:gpt-6-luna"
"ollama:medgemma4B_it_q8"
"deepseek:deepseek-flash"
"mistral:mistral-large-latest"
"gemini:gemini-flash-lite-latest"
```

If no provider prefix is given, `default_provider` is used. If no model is specified at all, the provider's default model is used.

---

### `LLMClient.chat`

```python
def chat(
    self,
    messages: list[LLMMessage],
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    top_p: float | None = None,
    json_mode: bool = False,
    tools: list[LLMToolDefinition] | None = None,
    tool_choice: str = "auto",
    **kwargs: object,
) -> LLMResponse
```

Send a chat request, routing to the appropriate provider. Token usage is automatically tracked via the global `TokenTracker`.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `messages` | `list[LLMMessage]` | *(required)* | The conversation messages. |
| `model` | `str \| None` | `None` | Model string (e.g. `"ollama:medgemma4B_it_q8"`). Uses default if `None`. |
| `temperature` | `float` | `0.7` | Sampling temperature (0.0 = deterministic, 1.0 = creative). *(0.13.0)* **Not sent to Anthropic** (#705): API version `2026-10-21`, which anthropic 2.x sends, refuses it on every model and Claude Opus 4.7+ refuses it on `2023-06-01` too, so an Anthropic request samples at the API's defaults. |
| `max_tokens` | `int` | `4096` | Maximum tokens to generate. |
| `top_p` | `float \| None` | `None` | Nucleus sampling parameter. *(0.13.0)* Not sent to Anthropic, as `temperature` is not. |
| `json_mode` | `bool` | `False` | Request JSON output. For Anthropic, extracts JSON from code blocks if needed. For Ollama, uses native `format="json"`. For OpenAI-compatible providers, sets `response_format={"type": "json_object"}`. |
| `tools` | `list[LLMToolDefinition] \| None` | `None` | Tool definitions the model may call. See [Tool Calling](#tool-calling). |
| `tool_choice` | `str` | `"auto"` | Tool selection strategy. Ignored when `tools` is `None`. |
| `**kwargs` | `object` | | Provider-specific options, plus the cross-provider `think` kwarg — see [Thinking / Reasoning](#thinking--reasoning) — and *(0.12.0)* Ollama's `num_ctx` — see [Context windows](#context-windows-0120). |

**Returns:** `LLMResponse` with the model's response content, any tool calls, and token usage.

**Raises:** `NotImplementedError` if `tools` is not `None` and the resolved provider is not tool-capable. The check happens before any network call. On Ollama, `ValueError` if `num_ctx` is not a positive `int` of at most `2**32 - 1`. *(0.13.0, #617)* On Ollama, `ValueError` for a 200 answer (or a stream's first line) that is not a JSON object, naming its JSON type: the server's failure, not bmlib's; a refusal whose body is JSON but not an object (or a streamed `error` that is not text) is the `ollama.ResponseError` the SDK was building, its status kept. *(0.13.0, #617)* On an OpenAI-compatible provider, `ValueError` for a 200 answer carrying no choice — `choices` absent, empty or not a list, or a body that is not a JSON object — quoting the server's `error` message, or else the body's first 200 characters: the server's failure, not bmlib's. A field of the wrong type in an answer that does carry a choice raises nothing and reads as Rust reads it: token counts 0, a tool call naming no function dropped, and content that is not text (or a choice with no message) as `""`, with a WARNING. *(0.13.0, #698)* On every provider, `ValueError` for a 200 answer nested too deeply for Python's JSON decoder to read (`"anthropic: the response is nested too deeply to decode"`), where it was a bare `RecursionError`; recognised by the SDK's own decode frames, so a recursion bug in bmlib, or a request too deep to encode, still propagates as itself. On Ollama a *refusal* too deep to read is the `ollama.ResponseError` the SDK was building, its status kept. Model content too deep to decode is read as unreadable content: `json_mode` falls back to extraction, and an OpenAI-compatible tool call keeps its arguments as `{"_raw": ...}`. An Anthropic or OpenAI-compatible stream's events, and an Ollama stream's lines after the first, already reported it as `StreamError`.

**Example:**

```python
client = LLMClient(default_provider="ollama")

# Simple chat
response = client.chat(
    messages=[LLMMessage(role="user", content="What is apoptosis?")],
    model="ollama:medgemma4B_it_q8",
)
print(response.content)

# JSON mode with Anthropic
response = client.chat(
    messages=[
        LLMMessage(role="system", content="Classify the study design. Return JSON."),
        LLMMessage(role="user", content="Title: A Randomized Controlled Trial of..."),
    ],
    model="anthropic:claude-3-haiku-20240307",
    json_mode=True,
    temperature=0.1,
)

# Ollama with thinking mode
response = client.chat(
    messages=[LLMMessage(role="user", content="Complex reasoning task...")],
    model="ollama:deepseek-r1:8b",
    think=True,
)
```

> **Note:** There is no `LLMClient.chat_json()`. JSON-with-retry convenience lives on `BaseAgent.chat_json()` — see [agents.md](agents.md). For raw responses, combine `json_mode=True` with `safe_json_loads()` or `extract_and_repair_json()`.

---

### `LLMClient.chat_stream` *(0.12.0)*

```python
def chat_stream(
    self,
    messages: list[LLMMessage],
    on_delta: Callable[[StreamDelta], object],
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    top_p: float | None = None,
    json_mode: bool = False,
    cancel: Stop | None = None,
    **kwargs: Any,
) -> LLMResponse
```

Send a chat request and stream the answer as the model writes it. Routes and builds the request as `chat()` does, calls `on_delta` once per [`StreamDelta`](#streamdelta-0120), in order, and returns the same `LLMResponse` once the stream ends, recording its usage with the global `TokenTracker`. Implemented by the Anthropic, OpenAI-compatible (OpenAI, DeepSeek, Mistral, Gemini) and Ollama providers. See [Streaming](#streaming-0120) for what a delta is and how a stream fails.

**Parameters:** as for [`chat()`](#llmclientchat), less `tools` / `tool_choice`, plus:

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `on_delta` | `Callable[[StreamDelta], object]` | *(required)* | Called once per delta: `kind="text"` for the answer, `kind="thinking"` for a separated reasoning trace (pass `think=` as for `chat()`). Returning exactly `False` stops the stream; any other value (`None` included) carries on. An exception it raises propagates, closing the stream. |
| `cancel` *(0.13.0)* | `threading.Event \| Callable[[], bool] \| None` | `None` | Stops the call **at once, even before the first delta** (#635) — while a local server is still reading a long prompt, which on a large model takes minutes and calls no `on_delta`. The response holds what arrived, with `stop_reason` `"cancelled"` (empty content if nothing had), and its usage is recorded as for a stop from `on_delta`. One already set sends nothing and records no usage. A callable must not raise. See *Cancelling* below. |

**Returns:** `LLMResponse`. A stopped stream holds what arrived, with `stop_reason` `"cancelled"` — or the server's own, when its end marker came with the last delta — and the token counts the server had sent by then: Anthropic's input count is exact and its output count partial, while an OpenAI-compatible server (in its last chunk) and native Ollama (on its `done` chunk) have usually sent none.

**Cancelling** *(0.13.0)*. With `cancel`, the request is sent and its events read on a worker thread (`on_delta` still runs on yours), and your thread looks at `cancel` every `CANCEL_POLL_SECONDS` (0.05 s, in `bmlib.llm.stream`). A cancelled request is **given up at the socket** (#649, #652): once your call returns, the read the worker waits in fails within `CANCEL_POLL_SECONDS` and it writes nothing more (a write or connect already under way runs to its own timeout first), and the connection closes, so a local server still reading the prompt stops; and an SDK's retry of opening the stream (the Anthropic and OpenAI SDKs retry twice by default) opens no connection and sends nothing. That is the give-up wrapper of `bmlib.llm.give_up`, which every built-in provider installs on its SDK client's connection pools (`install_give_up`); a third-party provider gets it by calling `install_give_up(client)` when it makes its SDK client, and without it the worker closes the connection only at the next event or when its request fails. The same holds for a stop from `on_delta` or a raise in it. (The Rust port does the same through `HttpClient::post_json_stream_with_cancel`, which `UreqClient` honours.) A failure the cancel overtook, or one after it, is logged at DEBUG, not raised. Without `cancel` nothing changes: no thread, and the connection is closed before the call returns.

```python
import threading

stop = threading.Event()  # set from the UI thread's Stop button
response = client.chat_stream(messages, show, model="ollama:qwen3:32b", cancel=stop)
if response.stop_reason == "cancelled" and not response.content:
    print("stopped before the model wrote anything")
```

What differs from `chat()`:

- **No tools.** Passing `tools=` raises `NotImplementedError` before anything is sent, rather than dropping them and letting prose read as the model choosing not to call one. A tool call that arrives anyway (tools sent through `extra_body`) fails the stream with `StreamError`.
- **The content is exactly what was streamed**: no `<think>`-tag splitting and no JSON repair under `json_mode`. `json_mode` is still sent where the protocol has a field for it (OpenAI-compatible `response_format`, Ollama `format`); Anthropic has none, so there it does nothing on a stream.
- **Usage on an OpenAI-compatible stream is asked for only from `STREAM_USAGE_PROVIDERS`** (`openai`, `deepseek`, `ollama`), since some servers refuse `stream_options` as unknown; elsewhere the counts are 0 unless the server sends them unasked. Usage asked for and never sent is logged at WARNING, as it is then recorded as 0. A stream that fails records no usage, as a failed `chat()` records none.
- On Ollama, a stream whose last chunk carries no token counts reports 0 rather than `chat()`'s estimate.

**Raises:**
- `NotImplementedError` if `tools` is passed, or the provider cannot stream (a third-party provider that does not override [`BaseProvider.chat_stream`](#baseprovider-abstract-interface)), or `cancel` is passed to a provider whose `chat_stream` declares no `cancel` parameter (it would pass it to its SDK or drop it).
- `TypeError` if `cancel` is neither an `Event` nor callable, before anything is sent.
- `StreamError` if the stream fails after it opens (an error event, a broken connection — the SDK's exception is the `__cause__` — or an event that is not a JSON object), carries a tool call, or ends before its end marker. The deltas already delivered are what arrived of an incomplete answer; it is never returned as a short one.
- Whatever `chat()` would raise for a request refused before the stream opens — Ollama's lazy stream included: a missing model is `ollama.ResponseError`, a stopped server `ConnectionError`.

**Example:**

```python
import sys

client = LLMClient()

def show(delta: StreamDelta) -> None:
    if delta.kind == "text":
        print(delta.text, end="", flush=True)

try:
    response = client.chat_stream(
        [LLMMessage(role="user", content="Summarise the CONSORT checklist.")],
        show,
        model="ollama:qwen3:8b",
        num_ctx=16_384,
    )
except StreamError as exc:
    print(f"\n[stream failed: {exc}]", file=sys.stderr)
else:
    print(f"\n[{response.stop_reason}, {response.output_tokens} tokens]")
```

---

### `LLMClient.generate`

```python
def generate(
    self,
    prompt: str,
    model: str | None = None,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    **kwargs: Any,
) -> LLMResponse
```

Convenience wrapper that wraps *prompt* as a single user message and delegates to `chat()`.

**Example:**

```python
response = client.generate(
    "List three biomarkers for sepsis.",
    model="anthropic:claude-3-5-haiku-20241022",
)
print(response.content)
```

---

### `LLMClient.embed`

```python
def embed(
    self,
    text: str,
    model: str | None = None,
    **kwargs: object,
) -> EmbeddingResponse
```

Generate an embedding vector for *text*, routing on the *model* string. See [Embeddings](#embeddings) for provider support and caveats.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | The text to embed. |
| `model` | `str \| None` | `None` | Model string (`"provider:model_name"`). Falls back to the default provider's **chat** default model — almost always wrong for embeddings, so pass an explicit model. |
| `**kwargs` | `object` | | Extra provider-specific arguments. Ollama forwards these verbatim to the SDK's `embed()` (`truncate`, `options`, `keep_alive`). |

**Returns:** `EmbeddingResponse` with the vector, model, dimensions, and input token count.

**Raises:** `NotImplementedError` for providers that do not implement embeddings (everything except Ollama); otherwise as `embed_batch()` below, which Ollama's `embed` delegates to.

**Example:**

```python
client = LLMClient(default_provider="ollama")
resp = client.embed("Myocardial infarction", model="ollama:nomic-embed-text")
print(resp.dimensions, resp.embedding[:3])
```

For bulk workloads, use [`LLMClient.embed_batch`](#llmclientembed_batch) — it embeds many texts per provider round-trip instead of one request per text.

---

### `LLMClient.embed_batch`

```python
def embed_batch(
    self,
    texts: list[str],
    model: str | None = None,
    max_batch_size: int | None = None,
    **kwargs: Any,
) -> BatchEmbeddingResponse
```

Generate embedding vectors for many texts, sent to the provider **in batches** rather than one request per text. On the bulk-corpus path this is several times faster than looping `embed()` — one HTTP request and one model load per batch instead of per text.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `texts` | `list[str]` | *(required)* | The texts to embed. An empty list returns an empty response without contacting the provider. |
| `model` | `str \| None` | `None` | Model string (`"provider:model_name"` format). Defaults to the default provider's **chat** default model — pass an embedding-specific model explicitly. |
| `max_batch_size` | `int \| None` | `None` | Maximum texts per provider request. `None` lets the provider choose its own bound (Ollama: `DEFAULT_EMBED_BATCH_SIZE`, 256). Pass `len(texts)` to force a single round-trip. Must be `>= 1`. |
| `**kwargs` | `Any` | | Extra provider-specific arguments. Ollama forwards these verbatim to the SDK's `embed()` (`truncate`, `options`, `keep_alive`). |

**Returns:** `BatchEmbeddingResponse` with one vector per input text, in input order. `input_tokens` is summed across every request made.

**Raises:** `NotImplementedError` for providers without embedding support (everything except Ollama); `ConnectionError` if the request fails in transport (connection refused, timed out or dropped, and nothing else); the provider's own error if it refuses the request (Ollama: `ollama.ResponseError`); `ValueError` if `max_batch_size < 1`, or if the provider returns a different number of vectors than texts sent, or a 200 whose body is not a JSON object or is nested too deeply to decode.

> **Note — batching is bounded, and not atomic.** Texts are sent in groups of at most `max_batch_size` so that a large corpus does not become one enormous request. If a later group fails, the vectors already computed for earlier groups are **discarded** along with the raised exception — the caller must retry the whole batch. For very large corpora, chunk the work yourself if you need to checkpoint partial progress.

**Example:**

```python
client = LLMClient(default_provider="ollama")
chunks = ["first chunk ...", "second chunk ...", "third chunk ..."]
resp = client.embed_batch(chunks, model="ollama:nomic-embed-text")
assert len(resp.embeddings) == len(chunks)
print(resp.dimensions, resp.input_tokens)

# 10k chunks: sent as 40 requests of 256 rather than one huge one.
resp = client.embed_batch(big_corpus, model="ollama:nomic-embed-text")
```

---

### `LLMClient.test_connection`

```python
def test_connection(
    self, provider: str | None = None,
) -> bool | dict[str, tuple[bool, str]]
```

Test connectivity to one or all providers.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `provider` | `str \| None` | `None` | Test a specific provider, case-insensitively. If `None`, tests all registered providers. |

**Returns:**
- If `provider` is given: `bool` (True if connected).
- If `provider` is `None`: `dict[str, tuple[bool, str]]` mapping provider names to `(success, message)` tuples.

**Example:**

```python
# Test one provider
if client.test_connection("ollama"):
    print("Ollama is available")

# Test all providers
results = client.test_connection()
for name, (ok, msg) in results.items():
    print(f"{name}: {'OK' if ok else 'FAILED'} — {msg}")
```

---

### `LLMClient.list_models`

```python
def list_models(
    self, provider: str | None = None,
) -> list[str] | list[ModelMetadata]
```

List available models for one or all providers.

**Parameters:**

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `provider` | `str \| None` | `None` | List models for a specific provider, case-insensitively. If `None`, lists all. |

**Returns:**
- If `provider` is given: `list[str]` of model IDs.
- If `provider` is `None`: `list[ModelMetadata]` with full metadata.

A provider name is matched case-insensitively here and in `test_connection()` and `get_provider_info()`, as it always was in `chat()`. Until *(0.11.0)* these three looked the raw name up in the lowercase registry, so `list_models("Ollama")` answered `[]` — reading as "this provider has no models" — and `test_connection("Anthropic")` `False` without attempting a connection (#302).

*(0.13.0, #680)* `bmlib.llm.model_listing.read_model_listing(provider, body)` reads one page of a provider's raw listing body into a `ModelListingPage` (`ids`, and Anthropic's `next_after` cursor), raising `ModelListingError` for a body that is not a listing. It is the contract the Rust port's `LlmClient::list_models` reads each page with, shared through `tests/fixtures/model_listing.json`; this client's providers keep their own listing (their SDKs', and Ollama's raw `/api/tags`) and do not call it. Unlike this method, Rust's `list_models` reports every failure as an error rather than `[]`.

Provider `list_models()` results are cached with a TTL, and the Anthropic and OpenAI-compatible providers return a **copy** of the cached list at both the cache-hit and cache-store paths. Mutating what you get back cannot corrupt the cache for later callers, so sorting or filtering the result in place is safe.

---

### `LLMClient.get_model_metadata`

```python
def get_model_metadata(
    self, model: str, provider: str | None = None,
) -> ModelMetadata | None
```

Return metadata for a specific model, or `None` if unavailable. Any error is swallowed into `None`. Its `context_window` (and the one `list_models()` reports) may be a fallback guess rather than a figure the provider stated (#566); use [`context_window()`](#llmclientcontext_window-0120) when the number matters.

---

### `LLMClient.context_window` *(0.12.0)*

```python
def context_window(self, model: str, provider: str | None = None) -> int | None
```

Return *model*'s context window in tokens, or `None` when the provider did not say — never a guess, since a wrong window silently truncates or overflows a prompt. Routes `"provider:model"` as `get_model_metadata()` does (no prefix and no *provider* means `default_provider`). **Read the number as a total, input and answer together**, so a prompt that fills it leaves no room to reply — although providers state it in different terms (Anthropic and Gemini give the input limit, Ollama the trained window) and bmlib reports each as given. Per-provider sources are under [Context windows](#context-windows-0120).

**Raises:** unlike `get_model_metadata()`, this does not swallow errors — `NoSuchModelError` if the provider has no such model; `ContextWindowError` (its base class) if the metadata could not be fetched. Both live in `bmlib.llm.context_window` and carry `provider` and `model` attributes. *(0.13.0, #664)* `ContextWindowError` also carries `status`: the HTTP status the provider answered with, so a refused key (401, 403) can be told from an outage, or `None` where no HTTP answer came. Before any lookup: `ValueError` for an unknown provider, `ImportError` if its SDK is not installed, and the SDK's own error when its API key is missing.

```python
from bmlib.llm.context_window import ContextWindowError, NoSuchModelError

try:
    window = client.context_window("ollama:qwen3:8b")
except NoSuchModelError:
    window = None  # not pulled on this server
```

---

### `LLMClient.get_provider_info`

```python
def get_provider_info(self, provider: str) -> dict[str, object]
```

Return a dictionary of provider metadata: identification, URLs, and configuration.

**Returned keys:** `name`, `display_name`, `description`, `website_url`, `setup_instructions`, `is_local`, `is_free`, `requires_api_key`, `api_key_env_var`, `default_base_url`, `default_model`.

It answers for a built-in whose SDK is **not installed** too — none of these fields needs the SDK, and the setup instructions are wanted most exactly then — although [`list_providers()`](#list_providers) omits such a provider.

> **Note:** The returned dict contains no `capabilities` key. To inspect model capabilities, use `get_model_metadata(model).capabilities`. To test tool support ahead of time, see [Detecting tool support](#detecting-tool-support).

---

## Tool Calling

Pass `tools` to `chat()` to let the model invoke functions you define. Each `LLMToolDefinition` is translated into the provider's native format. When the model chooses to call a tool, the response carries parsed `LLMToolCall` objects in `LLMResponse.tool_calls`, and `stop_reason` is `"tool_use"` (Anthropic) or `"tool_calls"` (OpenAI-compatible, Ollama). To continue the conversation, append the assistant turn (with its `tool_calls`) and one `role="tool"` message per call carrying the JSON-encoded result, then re-send the whole message list — see the [multi-turn example](#multi-turn-example). [`chat_stream()`](#llmclientchat_stream-0120) does not carry tools.

### `tool_choice` values

| Value | Behaviour |
|-------|-----------|
| `"auto"` | *(default)* The model decides whether to call a tool. |
| `"required"` / `"any"` | The model must call at least one tool. |
| `"none"` | Tool calling is disabled for this turn. |
| *any other string* | Interpreted as a specific tool name the model is forced to call. |

### Provider support

| Provider | Tool calling | Notes |
|----------|--------------|-------|
| `anthropic` | Yes | `tool_choice="auto"` omits the parameter (Anthropic's own default). |
| `openai` | Yes | |
| `deepseek` | Yes | OpenAI-compatible path. |
| `mistral` | Yes | OpenAI-compatible path. |
| `gemini` | Yes | OpenAI-compatible path. |
| `ollama` | Yes | **`tool_choice` is accepted but discarded** — Ollama's native API has no equivalent parameter, so the model always decides. Ollama does not always assign call ids; bmlib synthesises `call_0`, `call_1`, … from position. |

Passing `tools` to any other provider — including a custom OpenAI-compatible provider registered under another name — raises `NotImplementedError` at the client level, before any network round-trip.

### Detecting tool support

Support is gated by a provider-name allowlist in `bmlib.llm.client` (`anthropic`, `openai`, `deepseek`, `mistral`, `gemini`, `ollama`) — **not** by `ProviderCapabilities.supports_function_calling`, which is populated per model and unreliable for this purpose. To probe without raising, use the public `supports_tools()` helper, which checks the same allowlist that gates `chat()`:

```python
from bmlib.llm import supports_tools

supports_tools("ollama")                              # True
supports_tools("anthropic:claude-sonnet-5-5")  # full model strings work too
supports_tools("some_custom_provider")                # False
```

### Single-turn example

```python
from bmlib.llm import LLMClient, LLMMessage, LLMToolDefinition

client = LLMClient()

weather_tool = LLMToolDefinition(
    name="get_weather",
    description="Return the current temperature in Celsius for a city",
    parameters={
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
    },
)

response = client.chat(
    messages=[LLMMessage(role="user", content="What's the weather in Oslo?")],
    model="anthropic:claude-sonnet-5-5",
    tools=[weather_tool],
)

for call in response.tool_calls or []:
    print(call.name, call.arguments)   # arguments is already a dict
```

### Multi-turn example

After the model emits tool calls, execute them, then re-send the **whole** conversation with the assistant turn plus one `role="tool"` message per call:

```python
import json

from bmlib.llm import LLMClient, LLMMessage, LLMToolDefinition

client = LLMClient()

add_tool = LLMToolDefinition(
    name="add",
    description="Add two integers and return the sum",
    parameters={
        "type": "object",
        "properties": {"a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"],
    },
)

TOOLS = {"add": lambda a, b: a + b}

messages = [LLMMessage(role="user", content="What is 17 plus 25?")]

while True:
    response = client.chat(
        messages=messages,
        model="anthropic:claude-sonnet-5-5",
        tools=[add_tool],
    )

    if not response.tool_calls:
        print(response.content)
        break

    # 1. Replay the assistant turn, including the tool calls it emitted.
    messages.append(
        LLMMessage(
            role="assistant",
            content=response.content,
            tool_calls=response.tool_calls,
        )
    )

    # 2. Append one tool-result message per call, echoing the call id.
    for call in response.tool_calls:
        result = TOOLS[call.name](**call.arguments)
        messages.append(
            LLMMessage(
                role="tool",
                content=json.dumps({"result": result}),
                tool_call_id=call.id,
            )
        )

    # 3. Loop: the full message list is re-sent on the next iteration.
```

Guard the loop with an iteration cap in production code — a model can keep requesting tools indefinitely.

---

## Thinking / Reasoning

Pass `think=` to `chat()` (or `generate()`) to request the model's reasoning
trace. It travels to the provider via `**kwargs`, and the trace comes back in
`LLMResponse.thinking` (`None` when the provider returned none — `content` is
never mixed with reasoning output).

```python
response = client.chat(
    messages=[LLMMessage(role="user", content="Complex reasoning task...")],
    model="ollama:qwen3:8b",
    think=True,
)
print(response.thinking)  # the reasoning trace (or None)
print(response.content)   # the final answer, clean
```

### Accepted `think` values

| Value | Meaning |
|-------|---------|
| `True` / `False` | Enable / explicitly disable thinking. |
| `"low"` / `"medium"` / `"high"` | Effort level (Anthropic also takes `"xhigh"` and `"max"` where the model reports them, and DeepSeek takes both). |
| `int` | Thinking token budget. |

### Per-provider mapping

| Provider | Request side | Response side (`LLMResponse.thinking`) |
|----------|--------------|------------------------------------------|
| Ollama | `think` forwarded natively (`bool` or effort string; `int` degrades to on/off by truthiness). `think=False` reaches the server, for models that think by default. | `message.thinking` |
| Anthropic | The shape is read off the model's own `models.retrieve` (`GET /v1/models/{id}`), once per model per provider, before the chat is sent *(0.13.0, #707)*. A model reporting **adaptive** thinking (Claude Opus 4.6+, Sonnet 4.6+, Haiku 5.5, Fable) is sent `thinking: {"type": "adaptive", "display": "summarized"}` *(0.13.0, #710: Opus 4.7+, Sonnet 5+, Haiku 5.5 and Fable default `display` to omitted, which returns empty thinking text, so `LLMResponse.thinking` was `None`; the summary is billed no differently)*: `True` at the model's default effort, and an effort level it reports under `capabilities.effort` as `output_config.effort` (one it does not report is refused). An `int` is a `budget_tokens` and needs a model reporting **budgets**: it is refused on an adaptive-only model (Opus 4.7+, Sonnet 5+, Haiku 5.5, Fable) and is a budget on one reporting both (Opus 4.6, Sonnet 4.6). A model reporting only budgets (the 4.5 models and the thinking models before them) is sent `budget_tokens` for every value: `int` sets it, `"low"`/`"medium"`/`"high"` map to 2048/8192/16384 (another level is refused), `True` = 8192, clamped to `[1024, max_tokens - 1]`. A model reporting no thinking (one before Sonnet 3.7) is refused. Every refusal is `bmlib.llm.providers.anthropic.ThinkingRefusedError` (a `ValueError`, its `reason` naming the rule), raised before the chat; a failed lookup raises the SDK's error, with a note naming the lookup, and a `chat_stream` cancel already set makes no lookup. `temperature` / `top_p` are never sent, thinking or not *(0.13.0)*. | `thinking` content blocks (`redacted_thinking` blocks are skipped) |
| DeepSeek | *(unreleased, #995; not forwarded before)* An effort string is sent as `reasoning_effort` (`"low"`, `"high"`, `"max"`; DeepSeek reads `"medium"` as `"high"`), and `True` / `False` as `thinking: {"type": "enabled"}` / `"disabled"`. An `int` is on, or off at 0: there is no token budget. A field of the same name in `extra_body` wins. | `message.reasoning_content`, as below. |
| OpenAI / Mistral / Gemini / oMLX (OpenAI-compatible) | An effort **string** on one of OpenAI's reasoning models ([which they are](#openai)) is sent as `reasoning_effort`. Other values are not forwarded (unknown parameters make many servers return 400) — use `extra_body` for server-specific knobs, e.g. `extra_body={"chat_template_kwargs": {"enable_thinking": True}}` for vLLM. | `message.reasoning_content` (DeepSeek, vLLM, SGLang) or `message.reasoning` (OpenRouter-style). Fallback: a leading `<think>…</think>` block is split out of `content` — only when the caller passed a truthy `think`. |

Whether a given model actually thinks — or rejects the parameter — is between
the provider and the model, except for Anthropic, whose models report it and
which bmlib checks first (above). Ollama, for example, errors when
`think=True` is sent to a model without thinking support.

Two provider-specific caveats:

- **Effort strings are only validated by Anthropic.** Anthropic raises
  `ThinkingRefusedError` for an effort level the model cannot take (on an
  adaptive model one it does not report, on a model taking only budgets one
  other than `"low"`/`"medium"`/`"high"`);
  Ollama and the OpenAI-compatible providers forward the string verbatim.
  That lets you use server-specific levels (e.g. OpenAI's `"minimal"`), but
  an invalid value surfaces as a server-side error rather than a local one.
- **Anthropic: thinking does not compose with multi-turn tool loops.** When
  returning tool results, the Anthropic API requires the original `thinking`
  blocks (with their signatures) to be re-sent in the preceding assistant
  turn. `LLMResponse.thinking` is a plain string and the message converter
  does not round-trip thinking blocks, so the follow-up request of a
  `think=` + `tools` conversation is rejected by the API. Use thinking or
  tool loops with Anthropic, not both in the same conversation (a single
  request that merely *defines* tools is fine). Tracked in ROADMAP.md.

Backwards compatibility: callers that never pass `think` get byte-identical
requests and untouched `content`; `thinking` is simply `None`.

---

## Streaming *(0.12.0)*

[`LLMClient.chat_stream()`](#llmclientchat_stream-0120) hands the answer to a callback piece by piece. Underneath it is a pure reducer, `StreamState`, which reads a stream's events in order, returns the deltas each carries, and builds the final `LLMResponse`. The providers feed it the events their SDKs yield; the Rust port (`bmlib::llm::stream`) feeds it the events it parses off the wire, and both are held to the shared contract `tests/fixtures/chat_stream.json` (29 cases; the five `cancel_after` ones *(0.13.0)* cut a stream short with a cancel). Three protocols are read:

| Protocol | Events | End marker |
|----------|--------|------------|
| `"anthropic"` | Anthropic's Messages stream (`message_start`, `content_block_*`, `message_delta`, `message_stop`) | `message_stop` |
| `"openai"` | OpenAI-compatible `chat.completion.chunk` objects | a `finish_reason` |
| `"ollama"` | Ollama's native `/api/chat` chunks | `done: true` |

**A stream that ends before its end marker is an error**, never a short answer: a dropped connection would otherwise read as a model that stopped early. Reasoning is read as `chat()` reads it — Anthropic's `thinking` blocks (two blocks joined by a blank line; `redacted_thinking` skipped), `reasoning_content` *or* `reasoning` on an OpenAI-compatible server (the first that is set, so a server sending both is read once), Ollama's `message.thinking`. A tool call in any protocol raises `StreamError`.

### `StreamDelta` *(0.12.0)*

```python
@dataclass(frozen=True)
class StreamDelta:
    kind: Literal["text", "thinking"]
    text: str
```

One piece of a streamed answer: `"text"` for the answer itself, `"thinking"` for the model's separated reasoning trace. `text` is never empty — an empty piece is not sent — and construction raises `ValueError` for an unknown `kind` or empty `text`.

### `StreamError` *(0.12.0)*

```python
class StreamError(RuntimeError)
```

A stream that failed or ended before the answer was complete: an `error` event or object (the server's own message is quoted), a stream that broke off after it opened (the providers wrap their SDK's exception, kept as `__cause__`), an event that is not a JSON object, a tool call, or a missing end marker. The deltas already handed to `on_delta` stay valid as what arrived. A request refused before the stream opened raises what `chat()` would, not this.

### `StreamState` *(0.12.0)*

```python
class StreamState:
    def __init__(self, protocol: Literal["anthropic", "openai", "ollama"]) -> None
    complete: bool                      # property: has the end marker arrived?
    def apply(self, event: Mapping[str, Any]) -> list[StreamDelta]
    def finish(self, model: str, *, cancelled: bool = False) -> LLMResponse
```

Feed every event to `apply()`, which returns the deltas it carries, in order; then call `finish()` once for the response. `finish(cancelled=True)` skips the end-marker check and sets `stop_reason` to `"cancelled"` unless the marker had already arrived, when the server's own reason is kept. The state is private and spent by `finish()`: a later `apply()` or `finish()` raises `RuntimeError`.

**Raises:** `ValueError` for an unknown protocol; `StreamError` from `apply()` (server error, non-object event, tool call) and from `finish()` (no end marker, not cancelled).

### `run_stream` *(0.12.0)*

```python
def run_stream(
    protocol: Literal["anthropic", "openai", "ollama"],
    events: Iterable[Mapping[str, Any]],
    model: str,
    on_delta: Callable[[StreamDelta], object],
    cancelled: Callable[[], bool] | None = None,
) -> LLMResponse
```

Read *events* to the end through a `StreamState`, calling *on_delta* for every delta. *on_delta* returning exactly `False` (not merely falsy) stops reading: no further event is read and the response is `finish(model, cancelled=True)`. *cancelled* *(0.13.0)* is asked once *events* ends: true means a cancel cut them short, so the response is `finish(model, cancelled=True)` rather than an error for the missing end marker. Closing the underlying connection is the caller's job. Raises as `StreamState` does.

```python
from bmlib.llm import StreamError, run_stream

events = [
    {"choices": [{"delta": {"reasoning_content": "Count the letters."}}]},
    {"choices": [{"delta": {"content": "Three"}}]},
    {"choices": [{"delta": {"content": "."}, "finish_reason": "stop"}]},
    {"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 4}},
]
seen = []
response = run_stream("openai", events, "gpt-6-luna", seen.append)
# seen: thinking 'Count the letters.', text 'Three', text '.'
# response.content == "Three.", response.thinking == "Count the letters.",
# stop_reason "stop", 12 + 4 tokens

try:
    run_stream("openai", events[:2], "gpt-6-luna", seen.append)
except StreamError as exc:
    print(exc)  # the openai stream ended before a finish_reason; the answer is incomplete

stopped = run_stream("openai", events, "gpt-6-luna", lambda delta: False)
# stopped.content == "", stopped.stop_reason == "cancelled"
```

### Writing a streaming provider

`BaseProvider.chat_stream()` is not abstract, so a provider written before streaming keeps working; its default raises `NotImplementedError` rather than falling back to `chat()`, which would make a caller's progress display wait for the whole answer without saying why. A provider that streams overrides it, and `bmlib.llm.stream` has the helpers the built-ins use:

| Helper | What it does |
|--------|--------------|
| `refuse_tools(kwargs)` | Raises `NotImplementedError` if `kwargs["tools"]` is set. Call it before sending. |
| `sdk_events(stream, dump)` | Yields an SDK stream's events as dicts (`dump` converts one), and turns whatever the SDK raises while iterating into `StreamError` with the SDK's exception as its cause. An exception `dump` raises propagates unchanged. |
| `closing_stream(stream)` | Context manager closing *stream* on the way out. If a `StreamError` or `on_delta` exception is already propagating, a `close()` that raises is suppressed so it cannot replace it; after a complete answer it raises. |
| `read_stream(protocol, open_stream, events, model, on_delta, cancel=None)` *(0.13.0)* | Calls `open_stream()` (which sends the request and returns the SDK's stream), reads `events(stream)` through `run_stream` and closes it with `closing_stream`. Given a `cancel`, does the opening and reading on a worker thread so the cancel works before the first event (#635), relaying whatever they raise unchanged. |

```python
from bmlib.llm.stream import read_stream, refuse_tools, sdk_events

def chat_stream(self, messages, on_delta, model=None, temperature=0.7, max_tokens=4096,
                cancel=None, **kwargs):
    refuse_tools(kwargs)
    model = model or self.default_model
    request = ...  # what chat() would send, with stream=True
    return read_stream(
        "openai",
        lambda: self._client.chat.completions.create(**request),
        lambda stream: sdk_events(stream, lambda c: c.to_dict()),
        model,
        on_delta,
        cancel,
    )
```

Declare `cancel` only if the provider honours it: `LLMClient.chat_stream` refuses a cancel for a provider that does not, rather than letting it reach the SDK through `**kwargs`.

Every model entry of a built-in provider that streams declares `ProviderCapabilities.supports_streaming=True`.

---

## Context windows *(0.12.0)*

Two separate numbers: the window a model **supports**, which [`LLMClient.context_window()`](#llmclientcontext_window-0120) reports, and the window Ollama **loads it with**, which `num_ctx` sets.

### Ollama's `num_ctx`

Pass `num_ctx=` (a positive `int`, tokens) to `chat()`, `generate()` or `chat_stream()` to have Ollama load the model with that window. Without it Ollama uses its own default, which is often far smaller than the model's window and silently drops the start of a long prompt. It is sent as `options.num_ctx`; anything but a positive `int` of at most `MAX_NUM_CTX` (`2**32 - 1`, in `bmlib.llm.providers.ollama`, the most the Rust port's `u32` can express) — a `bool` included — raises `ValueError` before the request. Other providers ignore it.

```python
window = client.context_window("ollama:qwen3:8b")   # e.g. 40960, or None
response = client.chat(
    messages=[LLMMessage(role="user", content=long_prompt)],
    model="ollama:qwen3:8b",
    num_ctx=min(window or 8192, 32_768),
)
```

### Where each provider's window comes from

| Provider | Source | Retried |
|----------|--------|---------|
| `anthropic` | `max_input_tokens` from `models.retrieve` (`GET /v1/models/{id}`) | by the SDK |
| `mistral` | `max_context_length` from `GET /v1/models/{id}` | by the SDK |
| `gemini` | `inputTokenLimit` from the native `/models/{id}` (the base URL less its `/openai`) | 429, 5xx and transport errors, with backoff |
| `deepseek` | the entry's `context_window` in `/models` (DeepSeek has no per-model endpoint) | by the SDK |
| `omlx` | the entry's `max_model_len` in `/v1/models` (oMLX has no per-model endpoint; no output limit is stated) *(0.15.0)* | by the SDK |
| `ollama` | `/api/show`'s `model_info` (or `modelinfo`), the key `<general.architecture>.context_length` — the trained window, not `num_ctx` | connection errors and 5xx, with backoff |
| `openai` | no request: `KNOWN_CONTEXT_WINDOWS` | — |

A value that is not a positive integer up to `2**64 - 1` (a `bool`, a float, a string, zero) is unknown, logged at WARNING; an absent field is unknown at INFO. A 404 is `NoSuchModelError` — except from Ollama, where only a 404 whose JSON `error` says "not found" is; any other (a base URL ending `/v1`, say, which Ollama answers with the plain-text `404 page not found`) is a wrong address and a `ContextWindowError`. For DeepSeek and oMLX it is a list with no entry for the model, and a 404 is a `ContextWindowError`, since their list names no model. Retries are up to three attempts in all, one second before the first retry and doubling; any other refusal is not retried, since it will not change on a second ask. A third-party provider inherits the default, which asks the table and makes no request.

### `KNOWN_CONTEXT_WINDOWS` / `known_context_window`

```python
from bmlib.llm.context_window import KNOWN_CONTEXT_WINDOWS, known_context_window

KNOWN_CONTEXT_WINDOWS: Mapping[tuple[str, str], int]
def known_context_window(provider: str, model: str) -> int | None
```

Windows bmlib knows without asking, keyed by exact `(provider, model)`: five OpenAI rows, read from developers.openai.com on 2026-10-29, held with their sources in `tests/fixtures/context_window.json`, which the Rust port is tested against too. Keys match **exactly** — no prefix, case-folding or suffix matching — so a dated snapshot id is unknown, not guessed:

```python
known_context_window("openai", "gpt-4o-mini")             # 128000
known_context_window("openai", "gpt-4o-mini-2024-07-18")  # None
```

---

## Embeddings

`LLMClient.embed()` returns an `EmbeddingResponse` for a single string. `LLMClient.embed_batch()` returns a `BatchEmbeddingResponse` for a list of strings, embedded **in batches** rather than one request per text — always prefer it on bulk paths (measured on 32 chunks against a local Ollama server: one batch call 0.59 s vs a loop of single calls 4.48 s). Batch size is bounded (default 256 texts per request), so it is safe to hand it a whole corpus; see [`LLMClient.embed_batch`](#llmclientembed_batch) for the non-atomic failure caveat.

> **Warning — provider support is narrow.** `BaseProvider.embed()` and `BaseProvider.embed_batch()` are concrete methods that raise `NotImplementedError(f"{PROVIDER_NAME} does not support embeddings")`. **Only Ollama overrides them.** Anthropic, OpenAI, DeepSeek, Mistral, and Gemini all raise.

> **Warning — pass an explicit model.** When `model` is omitted, the provider's *chat* default model is used. For Ollama that is `medgemma4B_it_q8`, a chat model, not an embedding model. Always name an embedding model explicitly.

> **Note — endpoint migration (post-0.4.0).** Both methods now use Ollama's `/api/embed` endpoint (`client.embed(input=[...])`); previously `embed()` used the deprecated `/api/embeddings` endpoint. `/api/embed` returns **L2-normalised** vectors, the legacy endpoint returned raw vectors. Cosine similarity is scale-invariant and unaffected, but raw dot-product or Euclidean comparisons against vectors stored from the old endpoint will differ in scale — re-embed the corpus if you rely on those. `embed(t)` and `embed_batch([t]).embeddings[0]` are now guaranteed to agree.

**Example:**

```python
from bmlib.llm import LLMClient

client = LLMClient(default_provider="ollama")

# Single text
result = client.embed(
    text="Metformin reduces HbA1c in type 2 diabetes.",
    model="ollama:nomic-embed-text",
)
print(result.dimensions, len(result.embedding))

# Bulk corpus path — one API call for the whole batch
batch = client.embed_batch(
    ["chunk one ...", "chunk two ...", "chunk three ..."],
    model="ollama:nomic-embed-text",
)
print(len(batch.embeddings), batch.input_tokens)
```

Ollama raises `ConnectionError("Ollama embedding failed: ...")` only if the request fails in transport (a refused connection, or an `httpx` transport error such as a timeout or a dropped connection), `ollama.ResponseError` if it refuses the request (a missing model is a 404), and `ValueError` if it returns a different number of vectors than texts sent, or a 200 whose body is not a JSON object (`"ollama: the response is not a JSON object (got an array)"`) or is nested too deeply to decode (#698). Anything else (a bad keyword argument, a bmlib defect) propagates as itself (#697; until then every failure was a `ConnectionError`).

> **Note:** Unlike `chat()`, the embedding paths do **not** record usage with the global `TokenTracker`, even though `input_tokens` is populated. Track embedding cost yourself if you need it.

---

## Global Singleton

### `get_llm_client`

```python
def get_llm_client() -> LLMClient
```

Return the global `LLMClient` singleton, created on first call with default settings. Thread-safe: concurrent first calls create exactly one client.

### `reset_llm_client`

```python
def reset_llm_client() -> None
```

Discard the global singleton so it is re-created on next use.

---

## Token Tracking

### `TokenTracker`

Thread-safe tracker that records token usage and estimated costs across all LLM calls.

#### `TokenTracker.record_usage`

```python
def record_usage(
    self,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost: float | None = None,
    at: datetime | None = None,
) -> None
```

Record token usage for a single LLM call. A *cost* of `None` is not known and `0.0` is free; *at* *(unreleased)* is when the call was made, now if left out. Called automatically by `LLMClient.chat()` (and therefore by `generate()`), but not by `embed()`.

#### `TokenTracker.get_summary`

```python
def get_summary(self) -> TokenUsageSummary
```

Return an aggregate summary of all recorded usage.

**`TokenUsageSummary` fields:**

| Field | Type | Description |
|-------|------|-------------|
| `total_input_tokens` | `int` | Total input tokens across all calls. |
| `total_output_tokens` | `int` | Total output tokens across all calls. |
| `total_tokens` | `int` | Sum of input + output. |
| `total_cost_usd` | `float` | What the calls with a known cost came to, in USD. Read it with `unpriced_calls`: $0.00 with unpriced calls is not free. |
| `call_count` | `int` | Number of LLM calls made. |
| `by_model` | `dict[str, dict]` | Per-model breakdown with keys: `input_tokens`, `output_tokens`, `cost_usd`, `calls`, `unpriced_calls` *(unreleased)*. |
| `unpriced_calls` *(unreleased)* | `int` | Calls whose cost is not known; `total_cost_usd` leaves them out. |

#### `TokenTracker.reset`

```python
def reset(self) -> None
```

Clear all recorded usage.

#### `TokenTracker.get_recent_records`

```python
def get_recent_records(self, count: int = 10) -> list[TokenUsageRecord]
```

Return the *count* most recent usage records, oldest first. `0` returns none — until *(0.11.0)* it returned every record, `records[-0:]` being the whole list (#308) — a *count* above the number recorded returns them all, and a negative *count* raises `ValueError`.

**`TokenUsageRecord` fields:**

| Field | Type | Description |
|-------|------|-------------|
| `model` | `str` | Model string (e.g. `"anthropic:claude-3-haiku-20240307"`). |
| `input_tokens` | `int` | Input tokens for this call. |
| `output_tokens` | `int` | Output tokens for this call. |
| `timestamp` | `datetime` | When the call was made (UTC). |
| `cost_usd` | `float \| None` | Estimated cost of this call; `0.0` is free, `None` *(unreleased)* is not known. |

### `get_token_tracker`

```python
def get_token_tracker() -> TokenTracker
```

Return the global `TokenTracker` singleton.

### `reset_token_tracker`

```python
def reset_token_tracker() -> None
```

Replace the global `TokenTracker` with a fresh instance.

**Example:**

```python
from bmlib.llm import get_token_tracker

tracker = get_token_tracker()
summary = tracker.get_summary()
print(f"Total calls: {summary.call_count}")
print(f"Total cost: ${summary.total_cost_usd:.4f}")
if summary.unpriced_calls:
    print(f"  plus {summary.unpriced_calls} calls of unknown cost")
for model, stats in summary.by_model.items():
    print(f"  {model}: {stats['calls']} calls, ${stats['cost_usd']:.4f}")
```

### What a call costs *(unreleased)*

Every `chat()` and `chat_stream()` is recorded with its cost in US dollars, priced at what the provider charged when the reply was read. **A cost bmlib does not know is `None`, never a guess** (#996), and the model is named once at WARNING. That is so for:

- a model with neither a fetched nor a built-in price;
- a call to OpenAI, or another provider with a price source, at another address (`base_url=`): another server answers there, at its own prices;
- a cancelled stream, whose token counts are partial;
- a reply that states no input tokens, as some OpenAI-compatible servers' streams do.

Ollama, oMLX and any provider whose `is_free` is `True` cost `0.0`.

The price counts cached and cache-write tokens, DeepSeek's peak hours and the higher prices of long prompts. It is an estimate all the same: batch and priority rates, fees for a provider's own tools, and a price agreed in a contract are not counted.

#### `refresh_prices`

```python
def refresh_prices(provider: str, *, path: Path | None = None) -> PriceRefresh
```

Fetch what *provider* charges now, and use it for every later call. bmlib never does this by itself: call it **once when an API key is saved, and once at each start of the app**, for the providers the user has a key for. It blocks for as long as the request takes (10 seconds at most without an answer), so call it off a UI thread.

The prices come from [OpenRouter's public list](https://openrouter.ai/models), which holds each provider's own. The request names the provider and nothing else: no key, no prompt, nothing about the user. OpenRouter sees the address it comes from, so tell your users.

*path* is where the prices are kept between runs, one JSON file for all providers, which the Rust crate reads too. They are in use while the request runs, and stay in use if it fails; so do the built-in prices for a model no list names. Without *path* they last for the process. Two processes must not share a file: the last to write wins.

It raises for no network, server, format or file fault; each is one WARNING and is reported in the answer:

| `PriceRefresh` field | Type | Description |
|----------------------|------|-------------|
| `status` | `PriceRefreshStatus` | `UPDATED`; `FAILED` (the prices known before stay in use); `NOT_NEEDED` (a local provider, no request made); `UNSUPPORTED` (no price source for it, no request made). |
| `prices_as_of` | `datetime \| None` | When the prices now in use were fetched; `None` if only the built-in ones are. |
| `models` | `int` | How many models the fetched prices cover. |
| `detail` | `str \| None` | Why the prices were not fetched, or not saved. |

Anthropic, OpenAI, DeepSeek, Mistral and Gemini have a price source. `reset_prices()` forgets the fetched prices, for tests; it leaves files alone.

```python
from pathlib import Path

from bmlib.llm import refresh_prices

refreshed = refresh_prices("gemini", path=Path.home() / ".myapp" / "llm_prices.json")
print(refreshed.status, refreshed.prices_as_of, refreshed.detail or "")
```

---

## JSON Repair

`bmlib.llm.json_repair` fixes the syntax errors LLMs habitually produce: single-quoted strings, unescaped newlines/tabs/control characters inside strings, trailing commas, missing commas between values, truncated output (unclosed brackets and strings), and unquoted JavaScript-style keys. Truncated output is closed innermost first — the openers still open, in reverse — so `'[{"a": 1}, {"b": 2'` gets `}]`; until *(0.11.0)* every `]` was appended before every `}`, which is right only while every `[` precedes every `{`, and that shape could not be repaired at all (#299). Locating the JSON inside a response that also contains prose or code fences is a separate concern, handled by `bmlib.llm.utils.iter_json_spans()` — the locator shared by `extract_json()` and `extract_and_repair_json()` below.

**Module constants:**

| Constant | Value | Description |
|----------|-------|-------------|
| `MAX_REPAIR_ATTEMPTS` | `3` | Default number of repair iterations. |
| `MAX_JSON_LENGTH` | `1_000_000` | Maximum input size in characters (1 MB). |
| `MAX_SALVAGE_MATCHES` | `200` | Matches of one key `salvage_json_fields()` decodes in its fast pass before giving up on it. |

### `JSONRepairError`

```python
class JSONRepairError(Exception)
```

Raised by `repair_json()` when the input cannot be repaired.

### `repair_json`

```python
def repair_json(json_str: str, max_attempts: int = MAX_REPAIR_ATTEMPTS) -> str
```

Repair a malformed JSON string and return the repaired text. Valid input is returned unchanged.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `json_str` | `str` | *(required)* | Potentially malformed JSON. |
| `max_attempts` | `int` | `3` | Maximum repair iterations; each feeds its output into the next. |

**Raises:** `JSONRepairError` if unrepairable; `ValueError` if the input is empty or exceeds `MAX_JSON_LENGTH`.

### `strict_json_loads`

```python
from bmlib.llm.utils import strict_json_decoder, strict_json_loads

def strict_json_loads(text: str) -> Any
def strict_json_decoder() -> json.JSONDecoder
```

`json.loads()` reading only what RFC 8259 and the Rust port's `serde_json` read *(0.13.0, #572)*: `NaN`, `Infinity`, `-Infinity`, a float past the binary64 range (`1e999`, `1.8e308`) and an integer past it raise `json.JSONDecodeError` (so an existing `except json.JSONDecodeError` catches them), as do integers past Python's 4,300-digit conversion limit. A number that underflows reads as `0.0`; an integer inside the binary64 range stays an exact `int` (Rust holds one past `u64` as a float). `strict_json_decoder()` is a fresh decoder with the same refusals, for `raw_decode`, where a refusal is a `ValueError`. Every decode in `parse_json()`, `extract_json()`, `repair_json()`, `safe_json_loads()`, `extract_and_repair_json()` and `salvage_json_fields()` goes through these, so each refuses those numbers: `salvage_json_fields` drops a field holding one, and repair does not mend one. A lone surrogate escape and nesting deeper than 127 levels (`serde_json`'s limit) are refused too, by a walk over the decoded value; `strict_json_decoder()` does not walk, so `raw_decode` callers call the private `bmlib._strict_json.check_serde_parity` themselves, as `salvage_json_fields` does. A refusal's `JSONDecodeError.pos` is 0, not the refused value's position.

```python
from bmlib.llm.utils import json_mode_reply, watch_refusals

def watch_refusals() -> ContextManager[list[str]]
def json_mode_reply(content: str) -> str
```

`watch_refusals()` collects the reason of every refusal `strict_json_loads()` makes inside its block (a syntax error is not one), and an enclosing block sees a nested one's. `parse_json()` uses it so that once a decode has refused a value no fallback stage answers with another span. `json_mode_reply()` is what the Anthropic and OpenAI-compatible providers make of a `json_mode` reply: the content when it decodes, else what `extract_json()` finds — unless a value was refused on the way, when the content is returned as it came, so `chat_json` sees the refused value rather than the object beside it.

### `safe_json_loads`

```python
def safe_json_loads(
    json_str: str,
    repair: bool = True,
    max_attempts: int = MAX_REPAIR_ATTEMPTS,
) -> Any
```

Parse JSON, repairing first if the initial parse fails.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `json_str` | `str` | *(required)* | JSON string to parse. |
| `repair` | `bool` | `True` | Attempt repair on parse failure. |
| `max_attempts` | `int` | `3` | Maximum repair attempts when `repair` is true. |

**Returns:** the parsed data (dict, list, or primitive).

**Raises:** `ValueError` if the JSON cannot be parsed even after repair — `JSONRepairError` is converted into `ValueError`, so callers only need to catch the one exception.

### `bmlib.llm.utils.iter_json_spans`

```python
def iter_json_spans(text: str, *, nested_objects: bool = True) -> Iterator[str]
```

The locator shared by `extract_json()` and `extract_and_repair_json()` below. Yields candidate JSON spans from *text*, best first, **without validating them** — a caller applies its own acceptance policy by walking the candidates in order and taking the first that satisfies it. Re-exported from `bmlib.llm` as well as `bmlib.llm.utils`.

**Stages, in priority order:**

1. ` ```json ` fenced code block bodies, in document order.
2. Other fenced bodies whose content starts with `{` or `[`.
3. The remaining fenced bodies (a ` ``` ` block that is not JSON-shaped).
4. Balanced `{...}`/`[...]` spans in the raw text, in document order. Only the pair type of a span's *own* opener is counted, so an array's balance is not disturbed by braces nested inside it, and a brace or bracket inside a quoted string is ignored.
5. Brace-only balanced spans not already yielded by stage 4 — so an object nested inside an array (`[{"a": 1}]`) is still offered as a candidate in its own right, after the array. Skipped when `nested_objects=False`.
6. The text from the first opener to the end of the string — only when stages 4 and 5 yielded nothing balanced, which is what truncated model output looks like. The opener search is string-aware: an opener character inside a quoted string does not count.

**No span is yielded twice**, compared by text rather than by position. The stages overlap heavily — stages 4 and 5 rescan fence interiors as plain text, so every fenced body would otherwise reach the caller a second time — and a repeated candidate is pure waste: an identical string parses and repairs identically, so re-offering it only buys a second run of `repair_json()`'s attempt loop on a span that has already failed.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | Text to scan for JSON spans. |
| `nested_objects` | `bool` | `True` | When `False`, stage 5 is skipped. Note the imbalance: every caller in bmlib passes this explicitly, and only `extract_json()`'s last-resort second walk passes `True`. `extract_and_repair_json()` passes `False` because repairing a nested fragment would silently discard the structure around it; `extract_json()`'s *first* walk passes `False` so a whole span always outranks a fragment plucked from inside one. The default stays `True` because that is what the parameter name reads as. |

**Example:**

```python
from bmlib.llm.utils import iter_json_spans

list(iter_json_spans('Result: [{"a": 1}]'))
# ['[{"a": 1}]', '{"a": 1}']  — the array (stage 4), then the object nested inside it (stage 5)

list(iter_json_spans('Result: [{"a": 1}]', nested_objects=False))
# ['[{"a": 1}]']  — the nested object is suppressed
```

### `extract_and_repair_json`

```python
def extract_and_repair_json(response: str, repair: bool = True) -> tuple[str, bool]
```

Locate JSON inside a raw LLM response and repair it. Walks the candidates from `iter_json_spans(response, nested_objects=False)` and returns the first one that either parses as-is or repairs successfully. A candidate that does neither is a dead end — the walk moves on to the next one rather than giving up on the whole response.

`nested_objects=False` is deliberate: it keeps the walk from ever returning an object nested *inside* a candidate it has already rejected — repairing that fragment alone would silently discard the array or object around it.

**Returns:** `(json_string, was_repaired)`.

**Raises:** `ValueError` if every candidate is exhausted without one parsing or repairing. A candidate that raises `RecursionError` — `json.loads()` descends recursively, so text nested past the interpreter's stack limit blows the stack rather than failing to decode — counts as one that did not parse, so the walk continues and the contract stays `ValueError`.

**Example:**

```python
from bmlib.llm import extract_and_repair_json, safe_json_loads

# A fenced block containing single quotes and a trailing comma.
raw = (
    "Here is the classification:\n\n"
    "```json\n"
    "{'design': 'RCT', 'confidence': 0.9,}\n"
    "```\n"
)

json_str, was_repaired = extract_and_repair_json(raw)
data = safe_json_loads(json_str)
print(data["design"], was_repaired)   # RCT True
```

### `bmlib.llm.utils.extract_json`

```python
def extract_json(text: str, *, allow_fragments: bool = True) -> str
```

Not exported from `bmlib.llm` — import it from `bmlib.llm.utils`. Applies one acceptance policy to the shared locator **twice**: first over whole spans only (`nested_objects=False`), and — only if nothing there parsed — again with the nested-object stage enabled. Each walk returns the first candidate that came from a fence or **parses to a dict**, else the best span that parses at all. Returns *text* unchanged if nothing parses in either walk.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | Text to extract a JSON span from. |
| `allow_fragments` | `bool` | `True` | When `False`, the second walk is skipped, so *text* comes back unchanged rather than an object dug out of the inside of a span. See [Withholding the fragment](#withholding-the-fragment). |

**Never raises.** That matters more here than elsewhere: this runs unconditionally on every `json_mode` response in both the Anthropic and OpenAI-compatible providers, so anything that escapes takes out the provider call. A candidate that raises `RecursionError` — `json.loads()` descends recursively, so text nested past the interpreter's stack limit blows the stack instead of failing to decode — is skipped like any other undecodable candidate.

The dict preference is deliberate, and applies to **top-level** spans: the callers here — the Anthropic and OpenAI-compatible providers' `json_mode` path, and `BaseAgent.parse_json()` — want the object a model was asked for, not an incidental array that happens to appear earlier in the response:

```python
from bmlib.llm.utils import extract_json

extract_json('[1, 2] then {"a": 1}')
# '{"a": 1}' — the object, not the incidental array before it
```

**An object reachable only from inside another span is a last resort, not a preference.** That is what the second walk is: preferring the nested fragment reduced an array of objects to its first element and dropped every sibling with no error anywhere.

```python
extract_json('Records: [{"a": 1}, {"b": 2}]')
# '[{"a": 1}, {"b": 2}]' — the whole array

extract_json('Here: [garbage {"a": 1} garbage]')
# '{"a": 1}' — no whole span parses, so the second walk rescues the fragment
```

The non-dict fallback inside each walk is **ranked**, not first-parseable: a span that is a list holding at least one object beats any other non-dict span. Without the ranking, an incidental parseable span earlier in the response would be accepted by the first walk, so the second would never run — and the caller would receive unrelated data that parses cleanly and survives every downstream shape check.

```python
extract_json('[] and [{"a": 1}]')
# '[{"a": 1}]' — not '[]'
```

A fence outranks all of this: it is the model's own delimitation of its answer, so a fenced array must not be reduced to an object plucked from inside it by a later, unfenced stage.

```python
extract_json('```json\n[{"a": 1}, {"a": 2}]\n```')
# '[{"a": 1}, {"a": 2}]' — the whole fenced array, not the first element
```

#### Withholding the fragment

The fragment is a last resort *for this function*, but a caller that can **repair** has something better to try than a fragment. A truncated array of objects never balances, so no whole span parses and the second walk offers the first object — while repair closes the bracket and recovers the whole array:

```python
extract_json('[{"a": 1}, {"b": 2}')
# '{"a": 1}' — the fragment, and the sibling is gone

extract_json('[{"a": 1}, {"b": 2}', allow_fragments=False)
# '[{"a": 1}, {"b": 2}' — unchanged, so the caller can try repair instead
```

`BaseAgent.parse_json()` passes `allow_fragments=False` for exactly that reason and re-asks with the default once repair has also failed — see [Stage order](agents.md#baseagentparse_json). The providers' `json_mode` path takes the default: it has no repair stage, so a fragment is the best it can do.

Both extractors share `iter_json_spans()` as their locator and differ only in acceptance policy:

| | `extract_json` | `extract_and_repair_json` |
|---|---|---|
| Locates candidates via | `iter_json_spans(text, nested_objects=False)`, then `nested_objects=True` if the first walk found nothing | `iter_json_spans(text, nested_objects=False)` |
| Acceptance policy | First candidate that is fenced or parses **to a dict**; else the best non-dict span (a list of objects outranks anything else) | First candidate that parses **or repairs** |
| Top-level arrays | Returned whenever they parse and no top-level dict is present | Returned if it is the first candidate that parses or repairs |
| Nested objects | Last resort — only when no whole span parsed, and not at all under `allow_fragments=False` | Never |
| Repairs malformed JSON | No | Yes (unless `repair=False`) |
| On failure | Returns the input unchanged | Raises `ValueError` |
| Return value | `str` | `tuple[str, bool]` |

The dict preference is the row to watch: `extract_and_repair_json()` does **not** have one. On `'text [1,2] then {"a": 1}'`, `extract_json()` returns `{"a": 1}` and `extract_and_repair_json()` returns `[1,2]`. That is deliberate — dict preference serves `json_mode` callers who asked a model for an object, whereas `extract_and_repair_json()` is a general-purpose extractor whose caller may well want the array. The divergence cannot surface through `BaseAgent.parse_json()`: it reaches `extract_and_repair_json()` only once no *whole* span has parsed, and dict preference can only differ from first-parseable when at least one whole span did.

`extract_and_repair_json()` has no equivalent second walk, and must not grow one. *Validating* a nested fragment reports what is there; *repairing* one closes brackets around it and fabricates a structure the model never emitted — `'[{"a": 1}, invalid junk]'` would come back as `{"a": 1}` where it should raise.

Prefer `extract_and_repair_json()` for new code — it recovers more responses and never silently hands back unparsed input.

### `salvage_json_fields`

```python
def salvage_json_fields(text: str, keys: Iterable[str]) -> dict[str, Any]
```

Recovers individual named fields from a document that will not parse at all — the last resort after `extract_and_repair_json()` has given up. A long structured LLM answer is often malformed in only one place while the fields the caller actually needs are intact elsewhere; `salvage_json_fields()` locates each requested key by a regex over the raw text and decodes just the value that follows it, independent of whether the rest of the document parses.

| Parameter | Type | Description |
|-----------|------|-------------|
| `text` | `str` | Raw response, valid JSON or not. |
| `keys` | `Iterable[str]` | Field names to look for. |

**Returns:** a dict of the keys that could be recovered. **Never raises** on malformed text — returns `{}` when nothing is found, and simply omits any key whose value cannot be decoded. `RecursionError` counts as "cannot be decoded": `raw_decode()` descends recursively, so a value nested past the interpreter's stack limit would otherwise escape as a non-`ValueError`.

**Algorithm, per key** — two phases, both bounded. Every failed decode scans forward to the end of the document, so an unbounded pass is quadratic in the response length, and a repetition-looping model — exactly the failure mode salvage exists for — is what produces thousands of matches:

1. **Fast pass:** the first `MAX_SALVAGE_MATCHES` (200) regex matches of `"key"\s*:\s*` are decoded with a plain `json.JSONDecoder.raw_decode()` — no repair. The first match that decodes wins.
2. **Repair pass, at most once:** only if no match decoded in phase 1, and only at the *last* match — repair is for closing a truncated tail, which by construction exists in only one place. The last match is used regardless of the cap.

Together those bounds make the work linear in the response length: 50,000 matches of one key take ~0.08s, against ~135s for the unbounded "repair every match" shape and ~1.0s for a version that bounded only the repair pass.

**Note:** matching is textual, not structural — a key name that happens to appear inside a string *value* can match, and the first occurrence that decodes wins regardless of nesting depth. A key occurring more than `MAX_SALVAGE_MATCHES` times whose only decodable occurrence lies past the cap is recovered only if that occurrence is also the last one.

**Example — recovering known fields from a document a genuine syntax error elsewhere makes entirely unparseable:**

```python
from bmlib.llm.json_repair import extract_and_repair_json, salvage_json_fields

text = (
    '{"summary": "Great paper", "score": 8, '
    '"results": [{"metric": "x" "value": 1}, {"metric": "y", "value": 2]}'
)

try:
    extract_and_repair_json(text)
except ValueError:
    salvaged = salvage_json_fields(text, ["summary", "score", "results"])
# salvaged == {"summary": "Great paper", "score": 8}
# "results" is missing: its own value is corrupted (a comma is missing
# inside the array), so there is nothing valid to decode for that key.
```

`salvage_json_fields()` is **not** wired into `BaseAgent.parse_json()` — see [agents.md](agents.md#baseagentparse_json). Returning partial data automatically would turn a loud failure into a quiet wrong answer; callers catch the `ValueError` from `parse_json()` (or `extract_and_repair_json()`) and opt in explicitly.

---

## Text Utilities

`bmlib.llm.text_utils` splits documents that exceed a context window and drives processing over the pieces. The chunker is **boundary-aware** by default: chunk ends are pulled back to the nearest paragraph or sentence break, and no character of the input is ever discarded.

> **All sizes are measured in characters, not tokens.**

**Module constants:**

| Constant | Value | Description |
|----------|-------|-------------|
| `DEFAULT_CHUNK_SIZE` | `10000` | Default maximum chunk size in characters. |
| `DEFAULT_CHUNK_OVERLAP` | `250` | Default overlap between consecutive chunks, in characters. |
| `DEFAULT_MIN_CHUNK_SIZE` | `500` | Minimum offset at which a boundary break may occur. |

### `TextChunk`

```python
@dataclass
class TextChunk:
    content: str
    start_pos: int
    end_pos: int
    chunk_index: int
    total_chunks: int
```

| Field | Type | Description |
|-------|------|-------------|
| `content` | `str` | The chunk text. |
| `start_pos` | `int` | Start offset (inclusive) in the source text. |
| `end_pos` | `int` | End offset (exclusive) in the source text. |
| `chunk_index` | `int` | Zero-based index of this chunk. |
| `total_chunks` | `int` | Total number of chunks the source was split into. |

**Property:**

| Property | Type | Description |
|----------|------|-------------|
| `size` | `int` | Length of `content` in characters. |

### `TextChunker`

```python
class TextChunker:
    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        overlap: int = DEFAULT_CHUNK_OVERLAP,
        *,
        boundary_aware: bool = True,
        min_chunk_size: int = DEFAULT_MIN_CHUNK_SIZE,
    ) -> None
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `chunk_size` | `int` | `10000` | Maximum size of each chunk in characters. |
| `overlap` | `int` | `250` | Characters of overlap between consecutive chunks. |
| `boundary_aware` | `bool` | `True` | Keyword-only. Prefer paragraph/sentence breaks over hard cuts. |
| `min_chunk_size` | `int` | `500` | Keyword-only. Minimum offset a boundary break may occur at, avoiding tiny leading chunks. |

**Raises:** `ValueError` if `chunk_size <= 0`, `overlap < 0`, or `overlap >= chunk_size`.

#### `TextChunker.chunk_text`

```python
def chunk_text(self, text: str) -> list[TextChunk]
```

Split *text* into overlapping chunks. Returns `[]` for empty input, and a single chunk when the text fits within `chunk_size`.

#### `TextChunker.get_chunk_info`

```python
def get_chunk_info(self, text: str) -> dict[str, Any]
```

Chunk *text* and summarise the result without returning the chunks themselves.

**Returned keys:** `text_length`, `num_chunks`, `chunk_size`, `overlap`, `avg_chunk_size`, `last_chunk_size`.

### `chunk_text`

```python
def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
    *,
    boundary_aware: bool = True,
    min_chunk_size: int = DEFAULT_MIN_CHUNK_SIZE,
) -> list[TextChunk]
```

Convenience wrapper that builds a one-off `TextChunker`.

**Example:**

```python
from bmlib.llm import chunk_text

for chunk in chunk_text(long_document, chunk_size=8000, overlap=200):
    print(f"[{chunk.chunk_index + 1}/{chunk.total_chunks}] {chunk.size} chars")
```

### `process_with_map_reduce`

```python
def process_with_map_reduce(
    text: str,
    map_fn: Callable[[str], Any],
    reduce_fn: Callable[[list[Any]], Any],
    max_chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> Any
```

Map each chunk to an intermediate result, then reduce the list to a final result.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | Full text to process. |
| `map_fn` | `Callable[[str], Any]` | *(required)* | Maps one chunk's content to an intermediate result. |
| `reduce_fn` | `Callable[[list[Any]], Any]` | *(required)* | Combines the intermediate results. |
| `max_chunk_size` | `int` | `10000` | Maximum chunk size in characters. |

Text no longer than `max_chunk_size` bypasses chunking entirely and returns `map_fn(text)` — `reduce_fn` is never called in that case.

**Example:**

```python
from bmlib.llm import LLMMessage, get_llm_client, process_with_map_reduce

client = get_llm_client()

def summarise(chunk: str) -> str:
    return client.chat(
        messages=[LLMMessage(role="user", content=f"Summarise in one sentence:\n\n{chunk}")],
        model="anthropic:claude-3-5-haiku-20241022",
    ).content

def merge(parts: list[str]) -> str:
    return client.chat(
        messages=[
            LLMMessage(role="user", content="Merge these summaries:\n\n" + "\n".join(parts))
        ],
        model="anthropic:claude-sonnet-5-5",
    ).content

overall = process_with_map_reduce(long_document, summarise, merge)
```

### `process_with_rolling_summary`

```python
def process_with_rolling_summary(
    text: str,
    process_fn: Callable[[str, str | None], tuple[Any, str]],
    max_chunk_size: int = DEFAULT_CHUNK_SIZE,
    summary_max_length: int = 500,
) -> Any
```

Process chunks in order, carrying a summary of what came before into each call.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `text` | `str` | *(required)* | Full text to process. |
| `process_fn` | `Callable[[str, str \| None], tuple[Any, str]]` | *(required)* | `(chunk, previous_summary) -> (result, new_summary)`. Receives `None` as the summary for the first chunk. |
| `max_chunk_size` | `int` | `10000` | Maximum chunk size in characters. |
| `summary_max_length` | `int` | `500` | The carried summary is truncated to this length (plus `"..."`). |

**Returns:** the result from the **final** chunk only — intermediate results are discarded. Accumulate them inside `process_fn` if you need them all. Short text bypasses chunking and is called once with `None`.

**Example:**

```python
from bmlib.llm import process_with_rolling_summary

findings: list[str] = []

def extract(chunk: str, previous: str | None) -> tuple[list[str], str]:
    context = f"Context so far: {previous}\n\n" if previous else ""
    text = client.chat(
        messages=[LLMMessage(role="user", content=f"{context}List findings in:\n\n{chunk}")],
        model="anthropic:claude-3-5-haiku-20241022",
    ).content
    findings.append(text)
    return findings, text[:400]

process_with_rolling_summary(long_document, extract)
print(len(findings))
```

### `get_text_with_priority`

```python
def get_text_with_priority(
    document: dict[str, Any],
    prefer_full_text: bool = True,
) -> tuple[str, str]
```

Return the best available text from a document mapping, along with the name of the field it came from. Never truncates.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `document` | `dict[str, Any]` | *(required)* | Mapping with candidate `full_text`, `abstract`, `content`, `text` fields. |
| `prefer_full_text` | `bool` | `True` | Prefer `full_text` over `abstract` when both are present. |

**Resolution order:**

| `prefer_full_text` | Order |
|--------------------|-------|
| `True` | `full_text` → `abstract` → `content` → `text` |
| `False` | `abstract` → `full_text` → `content` → `text` |

**Returns:** `(text, source_field_name)`, or `("", "none")` if every candidate field is empty.

> **Note:** `prefer_full_text=False` does not disable full text — it merely demotes it below the abstract. There is no way to exclude `full_text` from consideration.

### `combine_title_and_text`

```python
def combine_title_and_text(title: str, text: str, max_title_length: int = 500) -> str
```

Prefix a document body with its title for analysis.

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `title` | `str` | *(required)* | Document title, truncated at `max_title_length` as a guard. |
| `text` | `str` | *(required)* | Document body (abstract or full text). |
| `max_title_length` | `int` | `500` | Maximum retained title length. |

**Returns:** `"Title: {title}\n\n{text}"`; `"Title: {title}"` when `text` is empty; the bare `text` when `title` is empty.

**Example:**

```python
from bmlib.llm import combine_title_and_text, get_text_with_priority

body, source = get_text_with_priority(document)
prompt_text = combine_title_and_text(document["title"], body)
print(source)   # "full_text" | "abstract" | "content" | "text" | "none"
```

---

## Provider Details

For a model's context window ask [`LLMClient.context_window()`](#llmclientcontext_window-0120): the one in a model's listing metadata may be a fallback guess (#566). Every built-in provider implements `chat_stream()` *(0.12.0)*.

### Anthropic

| Property | Value |
|----------|-------|
| Provider name | `anthropic` |
| Default model | `claude-sonnet-5-5` |
| API key env var | `ANTHROPIC_API_KEY` |
| Base URL | `https://api.anthropic.com` |
| Is local | No |
| Is free | No |
| Tool calling | Yes |
| Embeddings | No |
| System messages | Separated per Anthropic API requirement; several are joined by a blank line, wherever they sit in the transcript (until *(0.11.0)* only the last was sent, #315) |
| Sampling parameters | `temperature` / `top_p` are never sent *(0.13.0)*, #705 |

**Built-in prices** *(unreleased)*, per million tokens, from [Anthropic's price page](https://platform.claude.com/docs/en/about-claude/pricing) on 2027-01-01. They are used until the prices are [refreshed](#what-a-call-costs-unreleased).

| Model | Input | Cached input | Cache write | Output |
|---|---|---|---|---|
| `claude-fable-5-2` | $8.00 | $0.20 | $10.00 | $40.00 |
| `claude-fable-5-1` | $10.00 | $0.25 | $12.50 | $50.00 |
| `claude-fable-5` | $10.00 | $1.00 | $12.50 | $50.00 |
| `claude-opus-5-6`, `claude-opus-5-5` | $4.00 | $0.20 | $5.00 | $20.00 |
| `claude-opus-5`, `claude-opus-4-8`, `claude-opus-4-7`, `claude-opus-4-6`, `claude-opus-4-5-20251101` | $5.00 | $0.50 | $6.25 | $25.00 |
| `claude-sonnet-5-6`, `claude-sonnet-5-5` | $2.00 | $0.10 | $2.50 | $10.00 |
| `claude-sonnet-5` | $2.00 | $0.20 | $2.50 | $10.00 |
| `claude-sonnet-4-6` | $3.00 | $0.30 | $3.75 | $15.00 |
| `claude-haiku-5-5` | $0.10 | $0.01 | $0.125 | $0.50 |
| `claude-haiku-4-5-20251001` | $1.00 | $0.10 | $1.25 | $5.00 |

`claude-haiku-5-5` costs five times as much for a prompt above 100,000 tokens.

### OpenAI

| Property | Value |
|----------|-------|
| Provider name | `openai` |
| Default model | `gpt-6-luna` *(unreleased, #999; `gpt-4o` before)* |
| API key env var | `OPENAI_API_KEY` |
| Base URL | `https://api.openai.com/v1` |
| Is local | No |
| Is free | No |
| Tool calling | Yes |
| Embeddings | No |

**Reasoning models** are the o-series, `gpt-5` and later, and `chat-latest` *(unreleased, #999; only the o-series before, so every GPT-5 and GPT-6 chat failed with a 400)*. OpenAI refuses them `max_tokens`, and from GPT-5.5 on any `temperature` but 1, so they are sent `max_completion_tokens` and no `temperature` or `top_p`. Two things follow:

- **Their thinking counts against `max_tokens`.** With no `think` they reason at OpenAI's own default, `medium` for `gpt-6-luna`. Pass `think="none"` to turn it off where the model allows (`gpt-6-luna` and `gpt-6.1-terra` do; GPT-6 Astra, GPT-6.1 Sol and later, and `chat-latest` answer 400), or another effort; `think=False` is not sent.
- **Tools turn reasoning off.** From GPT-5.6 on, this endpoint refuses tools at the model's default effort, so a `gpt-` model given `tools` is sent `reasoning_effort: "none"`. An effort you name in `think` is sent instead, and **from GPT-5.4 on OpenAI answers 400 to any but `"none"` beside tools**. GPT-6 Astra, GPT-6.1 Sol and their successors refuse `"none"` as well, so **they cannot call tools through bmlib**: use `gpt-6-luna`, whose page documents it (`gpt-6.1-terra` took them too on 2027-01-01, though its page says it does not).

The rule reads OpenAI's own names, and only for this provider, so a local server behind `base_url` is sent `max_tokens` and `temperature` as before.

**Built-in prices** *(unreleased)*, per million tokens, from [OpenAI's price page](https://developers.openai.com/api/docs/pricing) on 2027-01-01. They are used until the prices are [refreshed](#what-a-call-costs-unreleased).

| Model | Input | Cached input | Cache write | Output |
|---|---|---|---|---|
| `gpt-6.3-astra` | $8.00 | $0.40 | $10.00 | $40.00 |
| `gpt-6-astra` | $10.00 | $1.00 | $12.50 | $50.00 |
| `gpt-6.2-sol`, `gpt-6.1-sol` | $2.00 | $0.10 | $2.50 | $10.00 |
| `gpt-6.1-terra` | $1.00 | $0.05 | $1.25 | $5.00 |
| `gpt-6-luna` | $0.10 | $0.01 | $0.125 | $0.50 |
| `gpt-4o` | $2.50 | $1.25 | – | $10.00 |
| `gpt-4o-mini` | $0.15 | $0.075 | – | $0.60 |

For a prompt above 272,000 tokens the GPT-6 models charge twice as much for input and 1.5 times for output. **OpenAI ends `gpt-4o` and `gpt-4o-mini` on 2027-01-14** (#999), and `gpt-4.1` with them.

### DeepSeek

| Property | Value |
|----------|-------|
| Provider name | `deepseek` |
| Default model | `deepseek-flash` |
| API key env var | `DEEPSEEK_API_KEY` |
| Base URL | `https://api.deepseek.com` |
| Is local | No |
| Is free | No |
| Tool calling | Yes |
| Embeddings | No |

**Built-in prices** *(unreleased)*, per million tokens, from [DeepSeek's price page](https://api-docs.deepseek.com/quick_start/pricing) on 2027-01-01. They are used until the prices are [refreshed](#what-a-call-costs-unreleased).

| Model | Input | Cached input | Cache write | Output |
|---|---|---|---|---|
| `deepseek-flash`, `deepseek-v4-flash`, `deepseek-v4-flash-vision-exp`, `deepseek-chat`, `deepseek-reasoner` | $0.15 | $0.003 | – | $0.60 |
| `deepseek-v4-pro` | $0.66 | $0.022 | – | $1.98 |

These are the off-peak prices. At peak, 01:00 to 04:00 and 06:00 to 10:00 UTC from Monday to Friday, all of them are doubled, and bmlib counts that. DeepSeek has no peak on Chinese public holidays, which bmlib does not know, so a cost on such a day can read twice too high.

The old names are still answered (as probed on 2027-01-01) by `deepseek-flash`: `deepseek-chat` without thinking, `deepseek-reasoner` with it. DeepSeek had announced their end for 2026-07-24, so do not rely on them.

**Both models think unless told not to**, at effort `high`; [`think=`](#thinking--reasoning) changes that. The thinking counts against `max_tokens` and is billed as output. `high` was the setting chosen in `spikes/deepseek-thinking/FINDINGS.md`, which also says how many tokens each agent needs.

**A model that thinks ignores `temperature`**, as DeepSeek documents: the request is sent it, without effect. *(unreleased, #731)* So `honours_temperature` is `False` for every DeepSeek model but `deepseek-chat`, and [`chat_json`](agents.md#baseagentchat_json) retries a truncated reply at temperature 0 instead of giving up at once.

### Mistral

| Property | Value |
|----------|-------|
| Provider name | `mistral` |
| Default model | `mistral-large-latest` |
| API key env var | `MISTRAL_API_KEY` |
| Base URL | `https://api.mistral.ai/v1` |
| Is local | No |
| Is free | No |
| Tool calling | Yes |
| Embeddings | No |

**Built-in prices** *(unreleased)*, per million tokens, from [Mistral's price page](https://docs.mistral.ai/inference/pricing) on 2027-01-01. They are used until the prices are [refreshed](#what-a-call-costs-unreleased).

| Model | Input | Cached input | Cache write | Output |
|---|---|---|---|---|
| `mistral-large-latest`, `mistral-large-4-0` | $0.70 | $0.07 | – | $2.10 |
| `mistral-small-latest`, `mistral-small-2603` | $0.15 | – | – | $0.60 |
| `ministral-8b-latest`, `ministral-8b-2512` | $0.15 | – | – | $0.15 |

Mistral states a cached price for some models only; the others' cached input is costed as input.

### Gemini

| Property | Value |
|----------|-------|
| Provider name | `gemini` |
| Default model | `gemini-flash-lite-latest` |
| API key env var | `GEMINI_API_KEY` |
| Base URL | `https://generativelanguage.googleapis.com/v1beta/openai/` |
| Is local | No |
| Is free | No |
| Tool calling | Yes |
| Embeddings | No |

**Built-in prices** *(unreleased)*, per million tokens, from [Google's price page](https://ai.google.dev/gemini-api/docs/pricing) on 2027-01-01. They are used until the prices are [refreshed](#what-a-call-costs-unreleased).

| Model | Input | Cached input | Cache write | Output |
|---|---|---|---|---|
| `gemini-flash-lite-latest`, `gemini-3.5-flash-lite` | $0.30 | $0.03 | – | $2.50 |
| `gemini-3.1-flash-lite` | $0.25 | $0.025 | – | $1.50 |
| `gemini-3.8-flash`, `gemini-3.6-flash` | $1.50 | $0.15 | – | $7.50 |
| `gemini-3.1-pro-preview` | $2.00 | $0.20 | – | $12.00 |

`gemini-3.1-pro-preview` costs $4.00 in, $0.40 cached and $18.00 out for a prompt above 200,000 tokens.

### oMLX *(0.15.0)*

A local [oMLX](https://github.com/jundot/omlx) server, which serves MLX models on Apple silicon through an OpenAI-compatible API.

| Property | Value |
|----------|-------|
| Provider name | `omlx` |
| Default model | `Inkling-2-Mini-oQ4e-mtp` (oMLX names no default; this one is worth trying first) |
| API key env var | none — no key is needed |
| Base URL | `http://127.0.0.1:8000/v1` |
| Is local | Yes |
| Is free | Yes — every model costs $0 |
| Tool calling | No — not in the tool-calling allowlist, so `supports_tools("omlx")` is `False` |
| Embeddings | No |

Models are listed from `/v1/models`. The context window is that list's `max_model_len` for the model (see [Where each provider's window comes from](#where-each-providers-window-comes-from)). Rust's `provider_specs()` has the same row, its base URL without the `/v1`.

### Ollama

| Property | Value |
|----------|-------|
| Provider name | `ollama` |
| Default model | `medgemma4B_it_q8` |
| Host env var | `OLLAMA_HOST` |
| Default URL | `http://localhost:11434` |
| Is local | Yes |
| Is free | Yes |
| Tool calling | Yes (`tool_choice` ignored) |
| Embeddings | Yes — the only built-in provider implementing `embed()` / `embed_batch()` (both via `/api/embed`) |
| Extra kwargs | `think=True` for thinking mode; `num_ctx=` for the window to load the model with *(0.12.0)* — see [Context windows](#context-windows-0120) |

---

## Provider Registry

Providers live in a module-level registry keyed by lowercase name — every function below folds the name it is given, stripped and lowercased. Built-ins are registered lazily on first lookup.

```python
from bmlib.llm.providers import get_provider, list_providers, register_provider
```

### `register_provider`

```python
def register_provider(name: str, cls: type[BaseProvider]) -> None
```

Register a provider class under *name*, lowercased. Registering an existing name replaces it — a built-in's included, even before any lookup: the built-ins are registered first, so the first lookup's lazy registration cannot overwrite the replacement. Until *(0.11.0)* it could, and a mixed-case name was kept as given, so it could be listed but never routed to by `chat()`, which lowercases.

### `list_providers`

```python
def list_providers() -> list[str]
```

Return the names of all registered providers, registering the built-ins first if that has not yet happened.

> **Note:** Built-in registration **skips** any provider whose SDK is not installed, probing it with `importlib.util.find_spec` rather than importing it. With only `bmlib[ollama]` installed, `list_providers()` returns `["ollama"]` — the absence of a name means "SDK missing", not "unsupported" — and `bmlib[openai]` alone yields its four providers. `LLMClient.test_connection()` and `list_models()` iterate this list, so they too only see installed providers. Until *(0.11.0)* this note was false: every provider imports its SDK lazily, so the import registration guarded never failed and all six names were always listed (#303).

### `get_provider`

```python
def get_provider(name: str, **kwargs: Any) -> BaseProvider
```

Instantiate and return a provider by name, forwarding `**kwargs` to its constructor.

**Raises:** `ImportError` if *name* is a built-in whose SDK is not installed, naming the extra to install (`pip install bmlib[anthropic]`) — "unknown provider" would be a false diagnosis. `ValueError` if *name* is not registered at all (the message lists what is available).

**Example:**

```python
from bmlib.llm.providers import get_provider, list_providers

print(list_providers())            # e.g. ['anthropic', 'ollama']
provider = get_provider("ollama", base_url="http://gpu-box:11434")
ok, message = provider.test_connection()
```

---

## Custom Providers

New providers can be registered at runtime:

```python
from bmlib.llm.providers import register_provider, BaseProvider

class MyProvider(BaseProvider):
    PROVIDER_NAME = "mycloud"
    # ... implement abstract methods ...

register_provider("mycloud", MyProvider)
```

Once registered, the provider is reachable through the normal model-string routing:

```python
from bmlib.llm import LLMClient, LLMMessage

client = LLMClient()
response = client.chat(
    messages=[LLMMessage(role="user", content="Hello")],
    model="mycloud:my-model-v1",
)
```

> **Note:** Tool calling for custom providers is blocked by the client-level allowlist described under [Detecting tool support](#detecting-tool-support). Passing `tools=` to a custom provider raises `NotImplementedError` regardless of what the class implements.

### `BaseProvider` Abstract Interface

**Class attributes to override:**

| Attribute | Type | Description |
|-----------|------|-------------|
| `PROVIDER_NAME` | `str` | Short identifier (e.g. `"anthropic"`). |
| `DISPLAY_NAME` | `str` | Human-readable label. |
| `DESCRIPTION` | `str` | One-line description. |
| `WEBSITE_URL` | `str` | The provider's website. |
| `SETUP_INSTRUCTIONS` | `str` | How to get started. |

**Constructor:**

```python
def __init__(
    self,
    api_key: str | None = None,
    base_url: str | None = None,
    **kwargs: object,
) -> None
```

`base_url` falls back to `default_base_url`; leftover `**kwargs` are stored as extra config.

**Must be implemented:**

| Method / Property | Type | Description |
|-------------------|------|-------------|
| `is_local` | `property -> bool` | Whether the provider runs locally. |
| `is_free` | `property -> bool` | Whether usage is free. |
| `requires_api_key` | `property -> bool` | Whether an API key is needed. |
| `default_base_url` | `property -> str` | Default API URL. |
| `default_model` | `property -> str` | Default model ID. |
| `chat(messages, model, temperature, max_tokens, **kwargs)` | `method -> LLMResponse` | Send a chat request. `top_p`, `json_mode`, `tools`, and `tool_choice` arrive via `**kwargs`. |
| `list_models(force_refresh=False)` | `method -> list[ModelMetadata]` | List available models. |
| `test_connection()` | `method -> tuple[bool, str]` | Test connectivity. |
| `count_tokens(text, model=None)` | `method -> int` | Count tokens in text. |

**Provided with usable defaults (override as needed):**

| Method / Property | Type | Default behaviour |
|-------------------|------|-------------------|
| `api_key_env_var` | `property -> str` | Returns `""`. |
| `chat_stream(messages, on_delta, model=None, temperature=0.7, max_tokens=4096, cancel=None, **kwargs)` *(0.12.0; `cancel` 0.13.0)* | `method -> LLMResponse` | Raises `NotImplementedError` — never falls back to `chat()`. See [Writing a streaming provider](#writing-a-streaming-provider). |
| `context_window(model)` *(0.12.0)* | `method -> int \| None` | `known_context_window(PROVIDER_NAME, model)`; no request. |
| `embed(text, model=None, **kwargs)` | `method -> EmbeddingResponse` | Raises `NotImplementedError`. |
| `embed_batch(texts, model=None, max_batch_size=None, **kwargs)` | `method -> BatchEmbeddingResponse` | Raises `NotImplementedError`. |
| `get_model_pricing(model)` | `method -> ModelPricing \| None` | Free if `is_free`, else the fetched price, else the one in the class's `MODEL_PRICING`, else `None`, not known *(unreleased)*; it was zero before. |
| `calculate_cost(model, input_tokens, output_tokens)` | `method -> float \| None` | Applies `get_model_pricing()`, at the rate in force now and with nothing cached; `None` if the price is not known. A provider that overrides it is asked for the cost of every call. |
| `get_model_metadata(model)` | `method -> ModelMetadata \| None` | Linear search over `list_models()`. |
| `validate_model(model)` | `method -> bool` | Membership test over `list_models()`. |
| `format_model_string(model)` | `method -> str` | Returns `f"{PROVIDER_NAME}:{model}"`. |

**Worked example:**

```python
from bmlib.llm.data_types import LLMMessage, LLMResponse
from bmlib.llm.providers import (
    BaseProvider,
    ModelMetadata,
    ModelPricing,
    ProviderCapabilities,
    register_provider,
)


class EchoProvider(BaseProvider):
    """Trivial provider that echoes the last user message."""

    PROVIDER_NAME = "echo"
    DISPLAY_NAME = "Echo"
    DESCRIPTION = "Test provider that echoes input"
    WEBSITE_URL = ""
    SETUP_INSTRUCTIONS = "No setup required."

    @property
    def is_local(self) -> bool:
        return True

    @property
    def is_free(self) -> bool:
        return True

    @property
    def requires_api_key(self) -> bool:
        return False

    @property
    def default_base_url(self) -> str:
        return ""

    @property
    def default_model(self) -> str:
        return "echo-1"

    def chat(
        self,
        messages: list[LLMMessage],
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        **kwargs: object,
    ) -> LLMResponse:
        last = messages[-1].content if messages else ""
        return LLMResponse(
            content=last,
            model=model or self.default_model,
            input_tokens=self.count_tokens(last),
            output_tokens=self.count_tokens(last),
            stop_reason="stop",
        )

    def list_models(self, force_refresh: bool = False) -> list[ModelMetadata]:
        return [
            ModelMetadata(
                model_id="echo-1",
                display_name="Echo 1",
                context_window=8192,
                pricing=ModelPricing(),
                capabilities=ProviderCapabilities(max_context_window=8192),
            )
        ]

    def test_connection(self) -> tuple[bool, str]:
        return True, "Echo provider is always available"

    def count_tokens(self, text: str, model: str | None = None) -> int:
        return len(text) // 4


register_provider("echo", EchoProvider)
```

Optional overrides (non-abstract, with base implementations):

| Method | Type | Description |
|--------|------|-------------|
| `embed(text, model, **kwargs)` | `method -> EmbeddingResponse` | Generate an embedding. The base implementation raises `NotImplementedError`. |
| `get_model_pricing(model)` | `method -> ModelPricing \| None` | What a call is costed at; `None` is not known. A paid provider can set the class attribute `MODEL_PRICING`, a `dict[str, ModelPricing]` by model id, instead. |

### `ModelMetadata`

```python
@dataclass
class ModelMetadata:
    model_id: str
    display_name: str
    context_window: int
    pricing: ModelPricing | None  # None: not known (unreleased)
    capabilities: ProviderCapabilities = field(default_factory=ProviderCapabilities)
    is_deprecated: bool = False
```

### `ModelPricing`

```python
@dataclass
class ModelPricing:
    input_cost: float = 0.0   # USD per million tokens
    output_cost: float = 0.0  # USD per million tokens
    cached_input_cost: float | None = None  # None: as input_cost
    cache_write_cost: float | None = None   # None: as input_cost
    rules: tuple[PriceRule, ...] = ()
```

*(unreleased)* The last three are new. A `PriceRule` (in `bmlib.llm.pricing`) is a price that holds instead under a condition: from `min_prompt_tokens` on, on `utc_days` (Monday 0), from `utc_start` to `utc_end` (minutes after midnight UTC). Of several that hold, the one with the highest `min_prompt_tokens` counts, the first among equals.

### `ProviderCapabilities`

```python
@dataclass
class ProviderCapabilities:
    supports_streaming: bool = False
    supports_function_calling: bool = False
    supports_vision: bool = False
    supports_system_messages: bool = True
    max_context_window: int = 128_000
```

> **Note:** `supports_function_calling` is descriptive metadata only. `LLMClient.chat()` does not consult it when deciding whether to accept `tools=` — see [Detecting tool support](#detecting-tool-support).
