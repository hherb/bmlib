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


"""How many tokens the agents with low ceilings need, per thinking setting."""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from run import CONFIGS, MAX_TOKENS, MODEL, Recorder, cost, load_papers

from bmlib.llm import LLMClient
from bmlib.quality.cochrane_assessor import CochraneAssessor
from bmlib.quality.quality_agent import QualityAgent
from bmlib.quality.study_classifier import StudyClassifier

# Each agent with its own ceiling, and how much of the paper it is given (the first two read
# an abstract, which the papers' text starts with).
AGENTS = {
    "classifier": (StudyClassifier, "classify", 1024, 2500),
    "quality": (QualityAgent, "assess", 1024, 2500),
    "cochrane": (CochraneAssessor, "assess", 4096, None),
}
PAPERS = 24


def main() -> int:
    """Run each agent at a high ceiling and report what its own would have cut."""
    papers = load_papers(Path(sys.argv[1]))[:PAPERS]
    client = LLMClient()
    client._get_provider("deepseek")._get_client()

    def one(job: tuple[str, str, dict[str, Any]]) -> dict[str, Any]:
        config, name, paper = job
        agent, method, _, chars = AGENTS[name]
        llm: Any = Recorder(client, CONFIGS[config])
        call = getattr(agent(llm, MODEL, max_tokens=MAX_TOKENS), method)
        call(paper["title"], paper["text"][:chars])
        return {"config": config, "agent": name, "paper": paper["id"], "calls": llm.calls}

    jobs = [(c, a, p) for c in CONFIGS for a in AGENTS for p in papers]
    with ThreadPoolExecutor(120) as pool:
        rows = list(pool.map(one, jobs))
    with Path(sys.argv[2]).open("w", encoding="utf-8") as out:
        out.writelines(json.dumps(r) + "\n" for r in rows)
    print(f"${sum(map(cost, rows)):.2f} at the peak price")
    print("agent      setting  median    p90    max  own ceiling  over it")
    for name, (_, _, ceiling, _) in AGENTS.items():
        for config in CONFIGS:
            mine = [r for r in rows if (r["config"], r["agent"]) == (config, name)]
            out = sorted(c["out"] for r in mine for c in r["calls"])
            over = 100 * sum(o > ceiling for o in out) / len(out)
            print(
                f"{name:10} {config:7} {out[len(out) // 2]:7} {out[int(0.9 * len(out))]:6} "
                f"{out[-1]:6}  {ceiling:11}  {over:5.0f}%"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
