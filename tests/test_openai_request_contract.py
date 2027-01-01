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

"""The shared OpenAI request contract, ``tests/fixtures/openai_request.json`` (#999, #730).

Rust's ``rust/bmlib/tests/llm_openai_request_contract.rs`` reads the same file.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from bmlib.llm import LLMMessage, LLMToolDefinition
from bmlib.llm.providers import get_provider

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "openai_request.json").read_text())
TOOL = LLMToolDefinition(name="add", description="Add", parameters={"type": "object"})


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda c: c["name"])
def test_case(case):
    provider = get_provider(case["provider"], api_key="k")
    options = {"top_p": 0.9, "think": case["think"], "tools": [TOOL] if case["tools"] else None}
    sent = provider._request_kwargs(
        [LLMMessage(role="user", content="hi")], case["model"], 0.5, 256, options
    )
    assert {k: v for k, v in sent.items() if k in FIXTURE["checked"]} == case["fields"]


def test_the_default_model():
    assert get_provider("openai", api_key="k").default_model == FIXTURE["default_model"]
