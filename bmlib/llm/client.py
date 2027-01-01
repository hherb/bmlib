# bmlib — shared library for biomedical literature tools
# Copyright (C) 2024-2026 Dr Horst Herb
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""Unified LLM client with provider routing.

Routes requests to the appropriate provider based on model strings of
the form ``"provider:model_name"`` (e.g. ``"ollama:medgemma4B_it_q8"``
or ``"anthropic:claude-3-haiku-20240307"``).

Usage::

    from bmlib.llm import LLMClient, LLMMessage

    client = LLMClient(default_provider="ollama")
    resp = client.chat(
        messages=[LLMMessage(role="user", content="Summarise this paper.")],
        model="ollama:medgemma4B_it_q8",
        json_mode=True,
    )
"""

from __future__ import annotations

import inspect
import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from bmlib.llm.context_window import ModelLimits
from bmlib.llm.data_types import (
    BatchEmbeddingResponse,
    EmbeddingResponse,
    LLMMessage,
    LLMResponse,
    LLMToolDefinition,
)
from bmlib.llm.openrouter_prices import PRICE_SOURCES
from bmlib.llm.price_book import say_unpriced
from bmlib.llm.pricing import cost_of
from bmlib.llm.providers import (
    BaseProvider,
    ModelMetadata,
    _builtin_class,
    _normalise_name,
    get_provider,
    list_providers,
)
from bmlib.llm.stream import (
    CANCELLED_STOP_REASON,
    Stop,
    StreamDelta,
    refuse_tools,
    stop_reader,
)
from bmlib.llm.token_tracker import get_token_tracker

logger = logging.getLogger(__name__)

DEFAULT_PROVIDER = "anthropic"


class LLMClient:
    """Unified LLM client that delegates to provider implementations.

    Automatically routes requests to the appropriate provider based on
    the model string format ``"provider:model_name"``.
    """

    def __init__(
        self,
        default_provider: str = DEFAULT_PROVIDER,
        ollama_host: str | None = None,
        anthropic_api_key: str | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
    ) -> None:
        # Provider keys in the registry are lowercase; normalise here so a
        # mixed-case default ("Anthropic") routes and aggregates consistently.
        self.default_provider = default_provider.lower()
        self._provider_config: dict[str, dict[str, object]] = {
            "anthropic": {"api_key": anthropic_api_key or api_key},
            "ollama": {"base_url": ollama_host},
        }
        # OpenAI-compatible providers share the generic api_key / base_url
        for name in ("openai", "deepseek", "mistral", "gemini", "omlx"):
            self._provider_config[name] = {"api_key": api_key, "base_url": base_url}
        self._providers: dict[str, BaseProvider] = {}

    def _get_provider(self, name: str) -> BaseProvider:
        """Return a cached provider instance, creating it on first access.

        Every entry point reaches the registry through here, so the name is
        normalised here (#302): ``list_models("Ollama")`` used to miss the
        lowercase registry and answer ``[]``, and the configuration kept
        under ``"ollama"`` with it.
        """
        name = _normalise_name(name)
        if name not in self._providers:
            config = self._provider_config.get(name, {})
            self._providers[name] = get_provider(name, **config)
        return self._providers[name]

    def _parse_model_string(self, model: str | None) -> tuple[str, str]:
        """Split ``"provider:model_name"`` into (provider, model_name)."""
        if model and ":" in model:
            provider, model_name = model.split(":", 1)
            return provider.lower(), model_name
        provider = self.default_provider.lower()
        provider_instance = self._get_provider(provider)
        model_name = model or provider_instance.default_model
        return provider, model_name

    def honours_temperature(self, model: str | None = None) -> bool:
        """Whether *model* obeys the caller's ``temperature`` (#708, #731).

        ``False`` for a model that is sent none, and for one that ignores it.

        ``"provider:model_name"`` or a bare name for the default provider, as
        :meth:`chat` takes it; see :meth:`BaseProvider.honours_temperature`.
        """
        provider_name, model_name = self._parse_model_string(model)
        return self._get_provider(provider_name).honours_temperature(model_name)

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
    ) -> LLMResponse:
        """Send a chat request, routing to the appropriate provider.

        Extra *kwargs* are forwarded to the provider's ``chat()`` method.

        Thinking / reasoning
        --------------------
        Pass ``think=`` (via kwargs) to request the model's reasoning
        trace; it comes back in :attr:`LLMResponse.thinking` (``None``
        when the provider returned none). Accepted values: ``True``/
        ``False``, an effort level (``"low"``/``"medium"``/``"high"``),
        or an ``int`` token budget. Each provider maps the value to its
        native parameter — Ollama forwards it natively (int degrades to
        ``True``), Anthropic sends the shape the model's own metadata
        reports (adaptive, an effort level, or a token budget; looked up
        once per model) and raises
        :class:`~bmlib.llm.providers.anthropic.ThinkingRefusedError`, a
        ``ValueError``, before sending a request the model cannot take,
        and OpenAI-compatible providers send ``reasoning_effort`` for
        effort strings on reasoning models. Providers with no native
        mapping ignore the request side but still extract reasoning
        output from the response (e.g. DeepSeek's
        ``reasoning_content``). Outside Anthropic, whether a given model
        actually thinks — or errors on the parameter — is between the
        provider and the model; bmlib does not pre-validate it.

        Context window
        --------------
        Pass ``num_ctx=`` (a positive ``int``) to have Ollama load the model
        with that window in tokens; without it Ollama uses its own, often
        much smaller, default. Other providers ignore it. See
        :meth:`context_window` for the window a model supports.

        Tool calling
        ------------
        Pass *tools* to allow the model to invoke functions you define.
        Each :class:`~bmlib.llm.data_types.LLMToolDefinition` is forwarded
        to the provider in its native format. The model's response will
        contain :attr:`LLMResponse.tool_calls` with parsed
        :class:`LLMToolCall` objects when the model decides to invoke a
        tool. To send the tool result back, append a ``role="tool"``
        message with ``tool_call_id`` referencing the call's id.

        *tool_choice* controls how the model selects tools:

        * ``"auto"`` (default) — the model decides
        * ``"required"`` / ``"any"`` — the model must call at least one tool
        * ``"none"`` — disable tool calling for this turn

        Providers that do not support tool calling will raise
        :class:`NotImplementedError` if *tools* is not ``None``. Support is
        gated on a provider-name allowlist, not on the provider's declared
        :class:`~bmlib.llm.providers.base.ProviderCapabilities` — that
        metadata is descriptive only. To detect support without raising,
        call :func:`bmlib.llm.supports_tools` with the provider name or
        model string.

        Args:
            messages: Conversation messages.
            model: Model identifier in ``"provider:model_name"`` form.
            temperature: Sampling temperature.
            max_tokens: Maximum tokens to generate.
            top_p: Nucleus sampling threshold.
            json_mode: Force JSON-formatted output where supported.
            tools: Optional list of tool definitions the model can call.
            tool_choice: Tool selection strategy (see above).
            **kwargs: Provider-specific extras.

        Raises:
            NotImplementedError: If *tools* is provided but the resolved
                provider is not in the tool-capable allowlist.
        """
        provider_name, model_name = self._parse_model_string(model)

        logger.debug("Chat request: provider=%s, model=%s", provider_name, model_name)

        provider = self._get_provider(provider_name)

        # Pre-flight capability check: fail fast with a clear error if
        # the caller passed tools= to a provider that does not support
        # tool calling. We check at the LLMClient level so the error
        # path is consistent across providers and so we don't waste a
        # provider round-trip on a request that cannot succeed.
        if tools is not None and not _provider_supports_tools(provider):
            raise NotImplementedError(
                f"Provider {provider_name!r} does not support tool calling. "
                f"Pass tools=None or use a tool-capable provider "
                f"(anthropic, openai, ollama, deepseek, mistral, gemini)."
            )

        # Forward tools/tool_choice to the provider via kwargs. The
        # provider's chat() pulls them out of **kwargs the same way it
        # currently pulls top_p / json_mode / think. We do this rather
        # than passing them as named parameters because BaseProvider.chat()
        # does not declare them — that keeps the abstract contract
        # backwards compatible for any third-party subclass.
        if tools is not None:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = tool_choice

        response = provider.chat(
            messages=messages,
            model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p,
            json_mode=json_mode,
            **kwargs,
        )
        _record_usage(provider, provider_name, model_name, response)
        return response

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
        # `Any`, as for `generate()`: splatted into the provider's typed
        # signature, which now names `cancel` (#635).
        **kwargs: Any,
    ) -> LLMResponse:
        """Send a chat request and stream the answer as the model writes it.

        Routes and builds the request as :meth:`chat` does, then calls
        *on_delta* once per :class:`~bmlib.llm.stream.StreamDelta`, in order:
        ``kind="text"`` for the answer, ``kind="thinking"`` for a separated
        reasoning trace (pass ``think=`` as for :meth:`chat`). It returns the
        same :class:`LLMResponse` once the stream ends, and records its usage.

        Pass ``num_ctx=`` as for :meth:`chat`.

        Stopping
        --------
        *on_delta* returning ``False`` stops the stream: the connection is
        closed and the response holds what arrived, with ``stop_reason``
        ``"cancelled"`` (or the server's own, when its end marker came with
        the last delta). Any other return value (``None`` included) carries
        on. An exception *on_delta* raises propagates, closing the stream.

        *cancel* (an ``Event``, or a callable answering "stop now?") stops
        the call at once, even before the first event, while a local server
        is still reading the prompt (#635): the response holds what arrived,
        with ``stop_reason`` ``"cancelled"``, and usage is recorded as for a
        stop from *on_delta*. One already set sends nothing and records no
        usage. The request is then sent and read on a worker thread
        (*on_delta* still runs on this one), and a cancelled request's
        connection is closed only at the next event or when the request
        fails, so a server still reading the prompt goes on reading it until
        then; the SDKs' retries may still send it again, and Ollama's client
        has no timeout (#652).
        With *cancel*, a stop from *on_delta* closes the connection at the
        next event rather than before this returns.

        What differs from :meth:`chat`
        -------------------------------
        * **No tools.** Passing ``tools=`` raises, rather than dropping them;
          a tool call that arrives anyway (tools sent through ``extra_body``)
          is a :class:`~bmlib.llm.stream.StreamError`.
        * The content is exactly what was streamed: no ``<think>``-tag
          splitting and no JSON repair under *json_mode*. *json_mode* is still
          sent where the protocol has a field for it (OpenAI-compatible
          ``response_format``, Ollama ``format``); Anthropic has none, so
          there it does nothing on a stream.
        * A stopped stream reports the token counts the server had sent when
          it stopped: Anthropic's input count is exact and its output count
          partial; an OpenAI-compatible server usually sends usage in its
          last chunk, and native Ollama on its ``done`` chunk, so those have
          usually sent none. A stream that fails records no usage, as a
          failed :meth:`chat` records none.
        * OpenAI-compatible servers report token usage on a stream only when
          asked, and only :data:`~bmlib.llm.stream.STREAM_USAGE_PROVIDERS` are
          asked; elsewhere the counts are 0 unless the server sends them.

        Raises:
            NotImplementedError: If *tools* is passed, or the provider
                cannot stream.
            StreamError: If the stream fails after it opens (the server
                reports an error, or the connection breaks; the SDK's
                exception is the ``__cause__``), sends an event that is not
                a JSON object or carries a tool call, or ends before its end
                marker.
                The deltas already delivered are what arrived of an
                incomplete answer. A request refused before the stream opens
                raises what :meth:`chat` would.
        """
        refuse_tools(kwargs)
        provider_name, model_name = self._parse_model_string(model)
        logger.debug("Chat stream: provider=%s, model=%s", provider_name, model_name)
        provider = self._get_provider(provider_name)
        if cancel is not None:
            # A provider written before #635 would pass *cancel* on to its SDK
            # in **kwargs, or drop it, and the cancel would do nothing.
            if "cancel" not in inspect.signature(provider.chat_stream).parameters:
                raise NotImplementedError(
                    f"{provider_name}'s chat_stream does not take cancel; it cannot be cancelled"
                )
            # A request never sent records no usage, as in the Rust port.
            if stop_reader(cancel)():
                return LLMResponse(content="", model=model_name, stop_reason=CANCELLED_STOP_REASON)
            # Only when asked, so a provider written before #635 still streams.
            kwargs["cancel"] = cancel
        response = provider.chat_stream(
            messages,
            on_delta,
            model=model_name,
            temperature=temperature,
            max_tokens=max_tokens,
            top_p=top_p,
            json_mode=json_mode,
            **kwargs,
        )
        _record_usage(provider, provider_name, model_name, response)
        return response

    def generate(
        self,
        prompt: str,
        model: str | None = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        # `Any` rather than `object`: this bag is splatted into `chat()`'s
        # typed signature below, and `object` would make that call
        # uncheckable rather than checked (see `providers.get_provider`).
        **kwargs: Any,
    ) -> LLMResponse:
        """Convenience wrapper: generate a response from a single prompt.

        Wraps *prompt* as a single user message and delegates to :meth:`chat`.
        """
        messages = [LLMMessage(role="user", content=prompt)]
        return self.chat(
            messages=messages,
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )

    def embed(
        self,
        text: str,
        model: str | None = None,
        **kwargs: object,
    ) -> EmbeddingResponse:
        """Generate an embedding vector for *text*.

        Routes to the appropriate provider based on the *model* string.
        Not all providers support embeddings — the call will raise
        :class:`NotImplementedError` for providers that do not.

        Args:
            text: The text to embed.
            model: Model string (``"provider:model_name"`` format).
                   Defaults to the default provider's default model.
            **kwargs: Extra provider-specific arguments.
        """
        provider_name, model_name = self._parse_model_string(model)
        provider = self._get_provider(provider_name)
        return provider.embed(text=text, model=model_name, **kwargs)

    def embed_batch(
        self,
        texts: list[str],
        model: str | None = None,
        max_batch_size: int | None = None,
        # `Any` rather than `object`: splatted into `embed_batch()`'s typed
        # signature below (see `providers.get_provider`).
        **kwargs: Any,
    ) -> BatchEmbeddingResponse:
        """Generate embedding vectors for *texts* in few provider requests.

        Sends texts to the provider in batches rather than one request
        per text — for bulk workloads this is several times faster than
        looping :meth:`embed`. Routes on the *model* string like
        :meth:`embed` and raises :class:`NotImplementedError` for
        providers without embedding support.

        Not atomic: if a later batch fails, vectors already computed for
        earlier batches are discarded with the exception.

        Args:
            texts: The texts to embed. An empty list returns an empty
                response without contacting the provider.
            model: Model string (``"provider:model_name"`` format).
                   Defaults to the default provider's default model.
            max_batch_size: Maximum texts per provider request.  ``None``
                lets the provider choose its own default bound (Ollama:
                :pydata:`~bmlib.llm.providers.ollama.DEFAULT_EMBED_BATCH_SIZE`).
                Pass ``len(texts)`` to force a single round-trip.
            **kwargs: Extra provider-specific arguments.

        Returns:
            A :class:`~bmlib.llm.data_types.BatchEmbeddingResponse` with
            one vector per input text, in input order.
        """
        provider_name, model_name = self._parse_model_string(model)
        provider = self._get_provider(provider_name)
        if max_batch_size is not None:
            kwargs["max_batch_size"] = max_batch_size
        return provider.embed_batch(texts=texts, model=model_name, **kwargs)

    def test_connection(
        self,
        provider: str | None = None,
    ) -> bool | dict[str, tuple[bool, str]]:
        """Test connectivity to one or all providers."""
        if provider:
            try:
                p = self._get_provider(provider)
                success, _ = p.test_connection()
                return success
            except Exception:
                return False

        results = {}
        for name in list_providers():
            try:
                p = self._get_provider(name)
                results[name] = p.test_connection()
            except Exception as e:
                results[name] = (False, str(e))
        return results

    def list_models(
        self,
        provider: str | None = None,
    ) -> list[str] | list[ModelMetadata]:
        """List available models for one or all providers."""
        if provider:
            try:
                p = self._get_provider(provider)
                return [m.model_id for m in p.list_models()]
            except Exception:
                return []

        all_models: list[ModelMetadata] = []
        for name in list_providers():
            try:
                p = self._get_provider(name)
                all_models.extend(p.list_models())
            except Exception:
                pass
        return all_models

    def get_model_metadata(
        self,
        model: str,
        provider: str | None = None,
    ) -> ModelMetadata | None:
        """Return metadata for *model*, or ``None`` if unavailable."""
        if provider is None and ":" in model:
            provider, model = model.split(":", 1)
        provider = (provider or self.default_provider).lower()
        try:
            p = self._get_provider(provider)
            return p.get_model_metadata(model)
        except Exception:
            return None

    def context_window(self, model: str, provider: str | None = None) -> int | None:
        """Return *model*'s context window in tokens, or ``None`` if unknown.

        Routes ``"provider:model"`` as :meth:`get_model_metadata` does. The
        number is what a request may hold in total: **read it as input and
        answer together**, so a prompt that fills it leaves no room to reply.
        Providers state it in different terms (Anthropic and Gemini give the
        input limit; Ollama the trained window), and bmlib reports each as
        given. ``None`` means the provider did not say; it is not a guess.

        Unlike :meth:`get_model_metadata` this does not swallow errors: a
        wrong window silently truncates or overflows a prompt, so a failure
        must reach the caller.

        Routing differs from Rust's ``LlmClient::context_window(model)``:
        here a bare name (or ``""``) is a model of the default provider, while
        Rust reads a bare provider name as that provider's default model.

        Raises:
            ValueError: ``provider`` is not a known provider.
            ImportError: The provider's SDK is not installed.
            Exception: The provider SDK's own error, when its API key is
                missing.
            NoSuchModelError: The provider has no such model.
            ContextWindowError: The metadata could not be fetched.
        """
        if provider is None and ":" in model:
            provider, model = model.split(":", 1)
        provider = (provider or self.default_provider).lower()
        return self._get_provider(provider).context_window(model)

    def model_limits(self, model: str, provider: str | None = None) -> ModelLimits:
        """Return *model*'s context window and largest reply, from one lookup.

        Routes and raises as :meth:`context_window`. ``max_output`` is the
        most a request's ``max_tokens`` may ask for: Anthropic, Gemini and
        DeepSeek state it; Mistral, Ollama and OpenAI (answered from the
        table) do not, and give ``None``. Rust's ``LlmClient::model_limits``.
        """
        if provider is None and ":" in model:
            provider, model = model.split(":", 1)
        provider = (provider or self.default_provider).lower()
        return self._get_provider(provider).model_limits(model)

    def get_provider_info(self, provider: str) -> dict[str, object]:
        """Return a dict of provider metadata (name, URLs, capabilities).

        Answers for a built-in whose SDK is not installed too: none of these
        fields needs the SDK, and the setup instructions are wanted most
        exactly then.  Registration skips such a provider (#303), so it is
        built from its class directly rather than through the registry.
        """
        try:
            p = self._get_provider(provider)
        except ImportError:
            name = _normalise_name(provider)
            # `Any`, as get_provider() types the bag it splats into a typed
            # constructor signature.
            config: dict[str, Any] = dict(self._provider_config.get(name, {}))
            p = _builtin_class(name)(**config)
        return {
            "name": p.PROVIDER_NAME,
            "display_name": p.DISPLAY_NAME,
            "description": p.DESCRIPTION,
            "website_url": p.WEBSITE_URL,
            "setup_instructions": p.SETUP_INSTRUCTIONS,
            "is_local": p.is_local,
            "is_free": p.is_free,
            "requires_api_key": p.requires_api_key,
            "api_key_env_var": p.api_key_env_var,
            "default_base_url": p.default_base_url,
            "default_model": p.default_model,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# Allowlist of providers known to support OpenAI-style tool calling.
# Add new providers here when their tool-calling implementation lands.
_TOOL_CAPABLE_PROVIDERS = {
    "anthropic",
    "openai",
    "deepseek",
    "mistral",
    "gemini",
    "ollama",
}


def _record_usage(
    provider: BaseProvider, provider_name: str, model_name: str, response: LLMResponse
) -> None:
    """Record a finished call's tokens and cost in the process's token tracker."""
    at = datetime.now(UTC)
    get_token_tracker().record_usage(
        model=f"{provider_name}:{model_name}",
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        cost=call_cost(provider, model_name, response, at),
        at=at,
    )


def call_cost(
    provider: BaseProvider, model: str, response: LLMResponse, at: datetime
) -> float | None:
    """What a finished call cost in US dollars, or ``None`` if that is not known.

    It is not known where the reply states no input tokens, where a stream was
    cancelled (its counts are partial), where the provider was given another
    address (another server answers there, at its own prices) and where no
    price is known for the model. Only the last is logged, once per model.

    Args:
        provider: The provider that answered. One an app registered is asked
            its own ``calculate_cost`` if it has one.
        model: The model's name, without the provider's.
        response: The finished response.
        at: When it was read: the price in force then is used. It must state
            an offset.
    """
    if type(provider).calculate_cost is not BaseProvider.calculate_cost:
        return provider.calculate_cost(model, response.input_tokens, response.output_tokens)
    if provider.is_free:
        return 0.0
    if response.input_tokens <= 0 or response.stop_reason == CANCELLED_STOP_REASON:
        return None
    name = provider.PROVIDER_NAME
    # Only for these: an app's own provider may state no address at all.
    if name in PRICE_SOURCES and (
        provider._base_url.rstrip("/") != provider.default_base_url.rstrip("/")
    ):
        return None
    pricing = provider.get_model_pricing(model)
    if pricing is None:
        say_unpriced(name, model)
        return None
    return cost_of(
        pricing,
        response.input_tokens,
        response.output_tokens,
        cached_input_tokens=response.cached_input_tokens,
        cache_write_tokens=response.cache_write_tokens,
        at=at,
    )


def supports_tools(provider_name: str) -> bool:
    """Return True if the named provider supports tool calling.

    Probes the same allowlist that gates :meth:`LLMClient.chat`, so a True
    result means passing *tools* to that provider will not raise
    :class:`NotImplementedError`. Accepts a bare provider name
    (``"anthropic"``) or a full ``"provider:model"`` string
    (``"anthropic:claude-sonnet-5-5"``), case-insensitively.

    A static allowlist rather than a per-model capability query: some
    providers (e.g. Ollama) report capabilities per model, and querying
    every model just to answer "does this provider support tools?" is
    wasteful. Allowlisted providers have been verified to support
    OpenAI-style tool calling on at least one current model.
    """
    return provider_name.split(":", 1)[0].strip().lower() in _TOOL_CAPABLE_PROVIDERS


def _provider_supports_tools(provider: BaseProvider) -> bool:
    """Return True if *provider*'s name is in the tool-calling allowlist."""
    return supports_tools(getattr(provider, "PROVIDER_NAME", ""))


# ---------------------------------------------------------------------------
# Global singleton
# ---------------------------------------------------------------------------

_global_client: LLMClient | None = None
# Non-reentrant lock, held while LLMClient() is constructed — nothing reached
# from LLMClient.__init__ may call get_llm_client(), or first use deadlocks.
_client_lock = threading.Lock()


def get_llm_client() -> LLMClient:
    """Return the global :class:`LLMClient` singleton (created on first call).

    Thread-safe: concurrent first calls create exactly one client.
    """
    global _global_client
    with _client_lock:
        if _global_client is None:
            _global_client = LLMClient()
        return _global_client


def reset_llm_client() -> None:
    """Discard the global :class:`LLMClient` singleton so it is re-created on next use."""
    global _global_client
    with _client_lock:
        _global_client = None
