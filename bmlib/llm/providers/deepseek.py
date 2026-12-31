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

"""DeepSeek provider — DeepSeek models via OpenAI-compatible API."""

from __future__ import annotations

from bmlib.llm.context_window import ModelLimits, as_dict, fetch_model_limits
from bmlib.llm.data_types import LLMMessage
from bmlib.llm.providers.base import ModelMetadata, ModelPricing, ProviderCapabilities
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider


class DeepSeekProvider(OpenAICompatibleProvider):
    """DeepSeek models via OpenAI-compatible API."""

    PROVIDER_NAME = "deepseek"
    DISPLAY_NAME = "DeepSeek"
    DESCRIPTION = "DeepSeek models (DeepSeek-V4.1 Flash, V4 Pro)"
    WEBSITE_URL = "https://platform.deepseek.com"
    SETUP_INSTRUCTIONS = "Get API key from platform.deepseek.com/api_keys"

    API_KEY_ENV_VAR = "DEEPSEEK_API_KEY"
    DEFAULT_BASE_URL = "https://api.deepseek.com"
    DEFAULT_MODEL = "deepseek-flash"

    # The peak price with nothing cached, so a cost is never understated: off
    # peak it is half, and cached input less still (#995). The last two are the
    # old names, which `deepseek-flash` answers.
    MODEL_PRICING = {
        "deepseek-flash": ModelPricing(input_cost=0.30, output_cost=1.20),
        "deepseek-v4-pro": ModelPricing(input_cost=1.32, output_cost=3.96),
        "deepseek-chat": ModelPricing(input_cost=0.30, output_cost=1.20),
        "deepseek-reasoner": ModelPricing(input_cost=0.30, output_cost=1.20),
    }

    FALLBACK_MODELS = [
        ModelMetadata(
            model_id="deepseek-flash",
            display_name="DeepSeek-V4.1-Flash",
            context_window=1_048_576,
            pricing=MODEL_PRICING["deepseek-flash"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
        ModelMetadata(
            model_id="deepseek-v4-pro",
            display_name="DeepSeek-V4-Pro",
            context_window=1_048_576,
            pricing=MODEL_PRICING["deepseek-v4-pro"],
            capabilities=ProviderCapabilities(supports_streaming=True),
        ),
    ]

    def _request_kwargs(
        self,
        messages: list[LLMMessage],
        model: str,
        temperature: float,
        max_tokens: int,
        kwargs: dict[str, object],
    ) -> dict[str, object]:
        """The OpenAI-compatible request, with ``think`` in DeepSeek's own fields (#995).

        A string is a ``reasoning_effort``, anything else turns ``thinking`` on
        or off (DeepSeek takes no token budget). ``None`` sends neither, which
        DeepSeek reads as thinking at effort ``high``. The caller's
        ``extra_body`` wins.
        """
        think = kwargs.get("think")
        request = super()._request_kwargs(
            messages, model, temperature, max_tokens, {**kwargs, "think": None}
        )
        if think is not None:
            fields: dict[str, object] = (
                {"reasoning_effort": think}
                if isinstance(think, str)
                else {"thinking": {"type": "enabled" if think else "disabled"}}
            )
            # `thinking` is no parameter of the SDK's, so both go in `extra_body`.
            own: dict[str, object] = kwargs.get("extra_body") or {}  # type: ignore[assignment]
            request["extra_body"] = {**fields, **own}
        return request

    def honours_temperature(self, model: str) -> bool:
        """``True`` only for ``deepseek-chat`` (#731).

        Current DeepSeek models (``deepseek-flash``, ``deepseek-v4-pro``) and
        the retired ``deepseek-reasoner`` accept ``temperature`` in the wire
        body without rejecting it, so :meth:`_is_reasoning_model` stays ``False``
        and requests keep ``temperature`` and ``max_tokens``, while ``chat_json``
        at ``temperature=0`` may still retry because sampling is not greedy.
        """
        bare = (model or self.default_model).rsplit(":", 1)[-1].lower()
        return bare == "deepseek-chat"

    def model_limits(self, model: str) -> ModelLimits:
        """The model's ``context_window`` and ``max_output_tokens``, from the one-body list.

        DeepSeek has no per-model endpoint, so this lists them all. The openai
        SDK retries transient failures itself, so no backoff here.

        Raises:
            NoSuchModelError: The list has no such model.
            ContextWindowError: The request failed.
        """
        client = self._get_client()
        return fetch_model_limits(
            self.PROVIDER_NAME,
            model,
            lambda: {"data": [as_dict(m) for m in client.models.list()]},
        )
