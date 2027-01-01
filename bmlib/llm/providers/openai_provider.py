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

from bmlib.llm.pricing import PriceRule
from bmlib.llm.providers.base import ModelMetadata, ModelPricing, ProviderCapabilities
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider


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
    DEFAULT_MODEL = "gpt-4o"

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
            model_id="gpt-4o",
            display_name="GPT-4o",
            context_window=128_000,
            pricing=MODEL_PRICING["gpt-4o"],
            capabilities=ProviderCapabilities(
                supports_streaming=True,
                supports_vision=True,
                supports_function_calling=True,
                supports_system_messages=True,
                max_context_window=128_000,
            ),
        ),
        ModelMetadata(
            model_id="gpt-4o-mini",
            display_name="GPT-4o Mini",
            context_window=128_000,
            pricing=MODEL_PRICING["gpt-4o-mini"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
        ModelMetadata(
            model_id="gpt-6-luna",
            display_name="GPT-6 Luna",
            context_window=1_050_000,
            pricing=MODEL_PRICING["gpt-6-luna"],
            capabilities=ProviderCapabilities(supports_streaming=True),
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
        """OpenAI o-series (o1/o3/o4...) are reasoning models."""
        name = (model or "").lower()
        # Match the o-series families (o1, o1-mini, o3, o3-mini, o4-mini, ...)
        # without misfiring on names that merely start with the letter "o".
        return bool(re.match(r"o\d", name))
