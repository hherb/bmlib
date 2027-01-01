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
from bmlib.llm.pricing import PriceRule
from bmlib.llm.providers.base import ModelMetadata, ModelPricing, ProviderCapabilities
from bmlib.llm.providers.openai_compat import OpenAICompatibleProvider

_WEEKDAYS = (0, 1, 2, 3, 4)
#: 01:00 to 04:00 and 06:00 to 10:00, in minutes after midnight UTC. On a Chinese
#: public holiday there is no peak, which bmlib does not know.
_PEAK_WINDOWS = ((60, 240), (360, 600))


def _off_peak_pricing(input_cost: float, output_cost: float, cached: float) -> ModelPricing:
    """A price that is twice as much at DeepSeek's peak hours."""
    peak = tuple(
        PriceRule(
            2 * input_cost,
            2 * output_cost,
            2 * cached,
            utc_days=_WEEKDAYS,
            utc_start=start,
            utc_end=end,
        )
        for start, end in _PEAK_WINDOWS
    )
    return ModelPricing(input_cost, output_cost, cached, rules=peak)


_FLASH = _off_peak_pricing(0.15, 0.60, 0.003)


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

    # From https://api-docs.deepseek.com/quick_start/pricing on 2027-01-01. The
    # page says the two v4-flash names are billed as `deepseek-flash`; the last
    # two are older names it also answers (#995).
    MODEL_PRICING = {
        "deepseek-flash": _FLASH,
        "deepseek-v4-pro": _off_peak_pricing(0.66, 1.98, 0.022),
        "deepseek-v4-flash": _FLASH,
        "deepseek-v4-flash-vision-exp": _FLASH,
        "deepseek-chat": _FLASH,
        "deepseek-reasoner": _FLASH,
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
