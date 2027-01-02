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

"""Run or report `deepseek-thinking`'s spike over OpenAI's three model sizes."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent.parent / "deepseek-thinking"))

import report  # noqa: E402
import run  # noqa: E402

CONFIGS = {
    "luna": {"model": "openai:gpt-6-luna"},
    "terra": {"model": "openai:gpt-6.1-terra"},
    "sol": {"model": "openai:gpt-6.2-sol"},
}
# Uncached, per token (https://developers.openai.com/api/docs/pricing, 2027-01-01).
PRICES = {"luna": (0.10e-6, 0.50e-6), "terra": (1.00e-6, 5.00e-6), "sol": (2.00e-6, 10.00e-6)}


class Recorder(run.Recorder):
    """The spike's recorder, asking the setting's model and noting which one answered."""

    def __init__(self, client: Any, config: dict[str, Any]) -> None:
        super().__init__(client, {})
        self._model = config["model"]

    def chat(self, **kwargs: Any) -> Any:
        """:meth:`run.Recorder.chat`, to this setting's model."""
        reply = super().chat(**{**kwargs, "model": self._model})
        self.calls[-1]["model"] = reply.model
        return reply


def cost(row: dict[str, Any]) -> float:
    """What the row's replies cost, nothing cached."""
    price_in, price_out = PRICES[row["config"]]
    return sum(c["in"] * price_in + c["out"] * price_out for c in row["calls"])


if __name__ == "__main__":
    run.MODEL, run.Recorder = CONFIGS["luna"]["model"], Recorder
    run.CONFIGS = report.CONFIGS = CONFIGS
    run.cost = report.cost = cost
    step = sys.argv.pop(1)
    raise SystemExit({"run": run.main, "report": report.main}[step]())
