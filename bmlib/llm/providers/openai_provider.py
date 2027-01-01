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

"""OpenAI provider — GPT models via the OpenAI API."""

from __future__ import annotations

import re

from bmlib.llm.data_types import LLMMessage
from bmlib.llm.pricing import PriceRule
from bmlib.llm.providers.base import ModelMetadata, ModelPricing, ProviderCapabilities
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider

# The o-series, gpt-5 and later, and the alias for ChatGPT's model. Only OpenAI's
# own names: a local server's gpt-oss takes the classic fields, and so does
# Azure's gpt-35-turbo. shortcut: one digit, so gpt-10 needs a wider pattern.
_REASONING_RE = re.compile(r"o[0-9]|gpt-[5-9]|chat-latest\Z")


def _long_prompt_pricing(
    input_cost: float, output_cost: float, cached: float, written: float
) -> ModelPricing:
    """A price that, above 272,000 input tokens, is twice as much for input and 1.5 for output."""
    long = PriceRule(
        2 * input_cost, 1.5 * output_cost, 2 * cached, 2 * written, min_prompt_tokens=272_001
    )
    return ModelPricing(input_cost, output_cost, cached, written, rules=(long,))


class OpenAIProvider(OpenAICompatibleProvider):
    """OpenAI GPT models."""

    PROVIDER_NAME = "openai"
    DISPLAY_NAME = "OpenAI"
    DESCRIPTION = "GPT models via OpenAI API"
    WEBSITE_URL = "https://platform.openai.com"
    SETUP_INSTRUCTIONS = "Get API key from platform.openai.com/api-keys"

    API_KEY_ENV_VAR = "OPENAI_API_KEY"
    DEFAULT_BASE_URL = "https://api.openai.com/v1"
    DEFAULT_MODEL = "gpt-6-luna"

    # Input, output, cached input and 30-minute cache write, standard tier, from
    # https://developers.openai.com/api/docs/pricing on 2027-01-01. Both gpt-4o
    # models end on 2027-01-14 (#999).
    MODEL_PRICING = {
        "gpt-6.3-astra": _long_prompt_pricing(8.0, 40.0, 0.40, 10.0),
        "gpt-6-astra": _long_prompt_pricing(10.0, 50.0, 1.0, 12.50),
        "gpt-6.2-sol": _long_prompt_pricing(2.0, 10.0, 0.10, 2.50),
        "gpt-6.1-sol": _long_prompt_pricing(2.0, 10.0, 0.10, 2.50),
        "gpt-6.1-terra": _long_prompt_pricing(1.0, 5.0, 0.05, 1.25),
        "gpt-6-luna": _long_prompt_pricing(0.10, 0.50, 0.01, 0.125),
        "gpt-4o": ModelPricing(2.50, 10.0, 1.25),
        "gpt-4o-mini": ModelPricing(0.15, 0.60, 0.075),
    }

    FALLBACK_MODELS = [
        ModelMetadata(
            model_id="gpt-6-luna",
            display_name="GPT-6 Luna",
            context_window=1_050_000,
            pricing=MODEL_PRICING["gpt-6-luna"],
            capabilities=ProviderCapabilities(
                supports_streaming=True,
                supports_vision=True,
                supports_function_calling=True,
                max_context_window=1_050_000,
            ),
        ),
        ModelMetadata(
            model_id="gpt-6.1-terra",
            display_name="GPT-6.1 Terra",
            context_window=1_050_000,
            pricing=MODEL_PRICING["gpt-6.1-terra"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
    ]

    def _is_reasoning_model(self, model: str) -> bool:
        """Whether OpenAI refuses *model* ``max_tokens``; most refuse ``temperature`` too (#999)."""
        return bool(_REASONING_RE.match((model or "").lower()))

    def _request_kwargs(
        self,
        messages: list[LLMMessage],
        model: str,
        temperature: float,
        max_tokens: int,
        kwargs: dict[str, object],
    ) -> dict[str, object]:
        """The OpenAI-compatible request, with reasoning off beside tools (#999).

        On Chat Completions, GPT-5.6 and later refuse tools at their default
        effort, so ``reasoning_effort`` is ``"none"`` unless ``think`` names one
        (which GPT-5.4 and later refuse beside tools). GPT-6 Astra, GPT-6.1 Sol
        and their successors refuse ``"none"`` too: they take no tools here at all.
        """
        request = super()._request_kwargs(messages, model, temperature, max_tokens, kwargs)
        # `chat-latest` takes tools as it is and refuses "none"; the o-series has ended.
        gpt = model.lower().startswith("gpt-") and self._is_reasoning_model(model)
        if gpt and "tools" in request:
            request.setdefault("reasoning_effort", "none")
        return request
