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

//! Unified LLM access.
//!
//! A port of `bmlib/llm/`. There are no per-provider SDKs: a provider is a
//! row in [`provider_specs`], and every request goes through one
//! [`LlmClient`] over an injected
//! [`HttpClient`](crate::publications::fetchers::registry::HttpClient), in
//! one of three wire protocols — Anthropic's Messages API, the
//! OpenAI-compatible chat API, and Ollama's native `/api/chat`.
//!
//! | Python | Here | Status |
//! |---|---|---|
//! | `llm/client.py`, `llm/providers/*` | [`client`], [`protocol`], [`pricing`] | ported: chat, tool calling, thinking, cost; no embeddings or model listing |
//! | `llm/stream.py` | [`stream`] | ported |
//! | `llm/openrouter_prices.py`, `llm/price_book.py` | [`openrouter_prices`], [`price_book`] | ported |
//! | `llm/context_window.py` | [`context_window`] | ported |
//! | `llm/data_types.py` | [`data_types`] | ported |
//! | `llm/token_tracker.py` | [`token_tracker`] | ported |
//! | `llm/text_utils.py` | [`text_utils`] | ported |
//! | `llm/json_repair.py` | [`json_repair`] | ported (fixes #299) |
//! | `llm/utils.py` | [`utils`] | ported |

pub mod client;
pub mod context_window;
pub mod data_types;
pub mod json_repair;
pub mod model_listing;
pub mod openrouter_prices;
pub mod price_book;
pub mod pricing;
pub mod protocol;
pub mod stream;
pub mod text_utils;
pub mod thinking;
pub mod token_tracker;
pub mod utils;

pub use client::{
    chat_body, chat_headers, chat_stream_body, chat_url, is_reasoning_model, parse_model_string,
    parse_response, provider_specs, resolve_target, supports_tools, ChatError, ChatRequest,
    LlmClient, ProviderSpec, Target, CANCEL_POLL_INTERVAL, DEFAULT_PROVIDER,
    DEFAULT_RETRY_BASE_DELAY, ERROR_BODY_LIMIT, RETRYABLE_STATUSES, STREAM_OPEN_ATTEMPTS,
    TOOL_CAPABLE_PROVIDERS,
};
pub use context_window::{
    known_context_window, read_context_window, read_model_limits, read_output_limit,
    ContextWindowError, ModelLimits, KNOWN_CONTEXT_WINDOWS,
};
pub use data_types::{
    BatchEmbeddingResponse, EmbeddingResponse, LLMMessage, LLMResponse, LLMToolCall,
    LLMToolDefinition, Role,
};
pub use json_repair::{
    apply_repairs, extract_and_repair_json, repair_json, repair_json_default, safe_json_loads,
    salvage_json_fields, JsonRepairError, RepairError, MAX_JSON_LENGTH, MAX_REPAIR_ATTEMPTS,
    MAX_SALVAGE_MATCHES,
};
pub use model_listing::{
    read_model_listing, ListModelsError, ModelListingPage, ANTHROPIC_LISTING_PAGE_SIZE,
    GEMINI_MODEL_PREFIX, MAX_LISTING_PAGES,
};
pub use price_book::{refresh_prices, reset_prices, PriceRefresh, PriceRefreshStatus};
pub use protocol::{
    json_dumps_python, messages_to_anthropic, messages_to_ollama, messages_to_openai,
    parse_anthropic_response, parse_ollama_response, parse_openai_response, reasoning_from_openai,
    split_think_tags, think_to_ollama, tool_arguments_from_openai, tool_choice_to_openai,
    tool_def_to_ollama, tool_def_to_openai, Protocol, ProtocolError, ANTHROPIC_VERSION,
    OLLAMA_CHARS_PER_TOKEN,
};
pub use stream::{
    ndjson_events, run_stream, run_stream_until, SseEvents, StreamDelta, StreamState,
    CANCELLED_STOP_REASON, SSE_DONE, STREAM_USAGE_PROVIDERS, THINKING_BLOCK_SEPARATOR,
};
pub use text_utils::{
    chunk_text, combine_title_and_text, get_text_with_priority, process_with_map_reduce,
    process_with_rolling_summary, ChunkInfo, ChunkerError, TextChunk, TextChunker,
    DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, DEFAULT_MIN_CHUNK_SIZE,
};
pub use thinking::{
    anthropic_thinking, think_is_on, ThinkingRefusal, ADAPTIVE_THINKING_DISPLAY,
    DEFAULT_THINKING_BUDGET, THINKING_BUDGET_MIN, THINKING_EFFORT_BUDGETS,
};
pub use token_tracker::{
    reset_token_tracker, with_token_tracker, ModelUsage, TokenTracker, TokenUsageRecord,
    TokenUsageSummary,
};
pub use utils::{extract_json, iter_json_spans};
