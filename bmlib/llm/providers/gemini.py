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

"""Google Gemini provider — Gemini models via OpenAI-compatible API."""

from __future__ import annotations

from bmlib.llm.context_window import (
    ContextWindowError,
    ModelLimits,
    NoSuchModelError,
    fetch_model_limits,
)
from bmlib.llm.pricing import PriceRule
from bmlib.llm.providers.base import ModelMetadata, ModelPricing, ProviderCapabilities
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider

HTTP_NOT_FOUND = 404
HTTP_TOO_MANY_REQUESTS = 429
HTTP_SERVER_ERROR = 500
HTTP_ERROR = 400

LOOKUP_TIMEOUT_SECONDS = 30.0

#: The OpenAI-compatible base URL ends in this; the model metadata lives
#: on the native API one level up.
OPENAI_SUFFIX = "/openai"


class GeminiProvider(OpenAICompatibleProvider):
    """Google Gemini models via OpenAI-compatible API."""

    PROVIDER_NAME = "gemini"
    DISPLAY_NAME = "Google Gemini"
    DESCRIPTION = "Gemini models via Google AI Studio"
    WEBSITE_URL = "https://aistudio.google.com"
    SETUP_INSTRUCTIONS = "Get API key from aistudio.google.com/apikey"

    API_KEY_ENV_VAR = "GEMINI_API_KEY"
    DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
    DEFAULT_MODEL = "gemini-flash-lite-latest"

    # Text prices, standard tier, from https://ai.google.dev/gemini-api/docs/pricing
    # on 2027-01-01. Google documents a `-latest` name as the newest release of its
    # variant, and 3.5 is the newest Flash-Lite.
    MODEL_PRICING = {
        "gemini-flash-lite-latest": ModelPricing(0.30, 2.50, 0.03),
        "gemini-3.5-flash-lite": ModelPricing(0.30, 2.50, 0.03),
        "gemini-3.1-flash-lite": ModelPricing(0.25, 1.50, 0.025),
        "gemini-3.8-flash": ModelPricing(1.50, 7.50, 0.15),
        "gemini-3.6-flash": ModelPricing(1.50, 7.50, 0.15),
        "gemini-3.1-pro-preview": ModelPricing(
            2.0,
            12.0,
            0.20,
            # "Prompts > 200k tokens".
            rules=(PriceRule(4.0, 18.0, 0.40, min_prompt_tokens=200_001),),
        ),
    }

    FALLBACK_MODELS = [
        ModelMetadata(
            model_id="gemini-flash-lite-latest",
            display_name="Gemini Flash-Lite (latest)",
            context_window=1_048_576,
            pricing=MODEL_PRICING["gemini-flash-lite-latest"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
        ModelMetadata(
            model_id="gemini-3.8-flash",
            display_name="Gemini 3.8 Flash",
            context_window=1_048_576,
            pricing=MODEL_PRICING["gemini-3.8-flash"],
            capabilities=ProviderCapabilities(
                supports_streaming=True,
                supports_vision=True,
                supports_function_calling=True,
                supports_system_messages=True,
                max_context_window=1_048_576,
            ),
        ),
        ModelMetadata(
            model_id="gemini-3.1-pro-preview",
            display_name="Gemini 3.1 Pro Preview",
            context_window=1_048_576,
            pricing=MODEL_PRICING["gemini-3.1-pro-preview"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
    ]

    def model_limits(self, model: str) -> ModelLimits:
        """The model's ``inputTokenLimit`` and ``outputTokenLimit``, from the native ``models.get``.

        The OpenAI-compatible endpoint lists no windows, so this asks the
        native API (the base URL without its ``/openai``). A 404 is
        :class:`NoSuchModelError`; a 429, a 5xx or a transport error is
        retried with backoff; any other refusal is not.

        Raises:
            NoSuchModelError: Gemini has no such model.
            ContextWindowError: The request failed.
        """
        import httpx

        native = self._base_url.rstrip("/").removesuffix(OPENAI_SUFFIX)

        def fetch() -> object:
            resp = httpx.get(
                f"{native}/models/{model}",
                headers={"x-goog-api-key": self._api_key or ""},
                timeout=LOOKUP_TIMEOUT_SECONDS,
            )
            if resp.status_code == HTTP_NOT_FOUND:
                raise NoSuchModelError(
                    f"gemini has no model {model!r}", provider=self.PROVIDER_NAME, model=model
                )
            status = resp.status_code
            if status == HTTP_TOO_MANY_REQUESTS or status >= HTTP_SERVER_ERROR:
                resp.raise_for_status()  # HTTPStatusError: retried
            elif status >= HTTP_ERROR:
                # Any other refusal (400, 403) will not change on a retry.
                raise ContextWindowError(
                    f"gemini refused the lookup for {model!r}: HTTP {status}",
                    provider=self.PROVIDER_NAME,
                    model=model,
                    status=status,
                )
            return resp.json()

        return fetch_model_limits(
            self.PROVIDER_NAME,
            model,
            fetch,
            retry_on=(httpx.HTTPStatusError, httpx.TransportError),
        )
