#!/usr/bin/env python3
"""Dump the pricing tables and cost arithmetic, for the Rust port."""

from __future__ import annotations

import dataclasses
import json
import sys
from datetime import datetime

from bmlib.llm.pricing import cost_of
from bmlib.llm.providers.anthropic import AnthropicProvider
from bmlib.llm.providers.deepseek import DeepSeekProvider
from bmlib.llm.providers.gemini import GeminiProvider
from bmlib.llm.providers.mistral import MistralProvider
from bmlib.llm.providers.openai_provider import OpenAIProvider

#: The provider key each class's table belongs to, matching the port's registry.
PROVIDERS = {
    "anthropic": AnthropicProvider,
    "deepseek": DeepSeekProvider,
    "gemini": GeminiProvider,
    "mistral": MistralProvider,
    "openai": OpenAIProvider,
}

#: At DeepSeek's peak hours, and at the weekend, when it has none.
TIMES = ("2027-01-04T02:00:00+00:00", "2027-01-02T02:00:00+00:00")


def main() -> int:
    tables = {}
    costs = []
    for key, cls in PROVIDERS.items():
        provider = cls(api_key="k")
        tables[key] = {
            model: dataclasses.asdict(pricing) for model, pricing in cls.MODEL_PRICING.items()
        }
        # Cost arithmetic over a grid, and a model the table does not name.
        for model in sorted(cls.MODEL_PRICING) + ["a-model-nobody-has-heard-of"]:
            pricing = provider.get_model_pricing(model)
            for in_tok, out_tok in (
                (0, 0),
                (1, 1),
                (1_000_000, 0),
                (0, 1_000_000),
                (1234, 5678),
                (1_000_000, 1_000_000),
            ):
                for at in TIMES:
                    cost = None
                    if pricing is not None:
                        cost = cost_of(pricing, in_tok, out_tok, at=datetime.fromisoformat(at))
                    costs.append(
                        {
                            "provider": key,
                            "model": model,
                            "input_tokens": in_tok,
                            "output_tokens": out_tok,
                            "at": at,
                            "cost": cost,
                        }
                    )
    json.dump({"tables": tables, "costs": costs}, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
