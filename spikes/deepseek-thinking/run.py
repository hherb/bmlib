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

"""Run bmlib's RoB 2 and PICO agents over ROBoto2 papers at four thinking settings."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from bmlib.llm import LLMClient
from bmlib.quality.outcome_agent import ProposedOutcome
from bmlib.quality.pico_agent import PicoAgent
from bmlib.quality.rob2_agent import DomainFailed, Rob2Agent, Rob2Digests
from bmlib.quality.rob2_algorithm import Domain

MODEL = "deepseek:deepseek-flash"
CONFIGS: dict[str, dict[str, Any]] = {
    "off": {"thinking": {"type": "disabled"}},
    "low": {"thinking": {"type": "enabled"}, "reasoning_effort": "low"},
    "high": {"thinking": {"type": "enabled"}, "reasoning_effort": "high"},
    "max": {"thinking": {"type": "enabled"}, "reasoning_effort": "max"},
}
TASKS = ("D1", "D2", "D3", "D4", "PICO")
# Peak, uncached, per token (https://api-docs.deepseek.com/quick_start/pricing/, 2027-01-01).
PRICE_IN, PRICE_OUT = 0.30e-6, 1.20e-6
MAX_TOKENS = 65536
MIN_SIMILARITY = 0.85
SEED = 995
# ROBoto2 names no outcome, so domains 2 to 4 are asked about the trial's own primary one.
OUTCOME = ProposedOutcome(name="the trial's primary outcome")


def load_papers(path: Path) -> list[dict[str, Any]]:
    """The ROBoto2 rows with both experts' answers and a usable text, in a fixed random order."""
    csv.field_size_limit(sys.maxsize)
    papers = []
    with path.open(newline="", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            manual, parse = json.loads(row["manual_assessment"]), json.loads(row["paper_parse"])
            if not manual or not parse:
                continue
            body = (parse.get("pdf_parse") or {}).get("body_text") or []
            parts, last = [parse.get("abstract") or ""], None
            for block in body:
                if block.get("section") and block["section"] != last:
                    last = block["section"]
                    parts.append(last)
                parts.append(block.get("text") or "")
            text = "\n\n".join(p for p in parts if p)
            if not 8_000 <= len(text) <= 80_000:
                continue
            expert = {
                f"{q['domain_number']}.{q['question_number']}": q["expertPrediction"]
                for q in manual[0]["result"]
                if q["expertPrediction"]
            }
            papers.append(
                {
                    "id": row["paper_id"],
                    "title": parse.get("title") or "",
                    "text": text,
                    "expert": expert,
                    "levels": manual[0]["domain_risk_levels"],
                }
            )
    papers.sort(key=lambda p: p["id"])
    random.Random(SEED).shuffle(papers)
    return papers


class Recorder:
    """An ``LLMClient`` stand-in that adds the thinking setting and notes each reply's cost."""

    def __init__(self, client: LLMClient, extra: dict[str, Any]) -> None:
        self._client, self._extra = client, extra
        self.calls: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def chat(self, **kwargs: Any) -> Any:
        """:meth:`LLMClient.chat` with the setting, timed."""
        start = time.monotonic()
        reply = self._client.chat(**kwargs, extra_body=self._extra)
        self.calls.append(
            {
                "in": reply.input_tokens,
                "out": reply.output_tokens,
                "stop": reply.stop_reason,
                "seconds": round(time.monotonic() - start, 2),
                "content_chars": len(reply.content),
                "thinking_chars": len(reply.thinking or ""),
            }
        )
        return reply


def quotes(item: Any, contradicted: str) -> dict[str, int]:
    """How many of an answer's quotes were found, not found and contradicted."""
    return {
        "found": len(item.citations),
        "not_found": len(item.quotes_not_found),
        "contradicted": len(getattr(item, contradicted)),
    }


def run_task(client: LLMClient, paper: dict[str, Any], config: str, task: str) -> dict[str, Any]:
    """One paper, one setting, one task: the answers and what they cost."""
    recorder = Recorder(client, CONFIGS[config])
    row: dict[str, Any] = {"paper": paper["id"], "config": config, "task": task, "error": None}
    llm: Any = recorder
    try:
        if task == "PICO":
            pico = PicoAgent(llm, MODEL, max_tokens=MAX_TOKENS).extract(
                paper["title"], paper["text"], min_similarity=MIN_SIMILARITY
            )
            row["parts"] = {
                name: {
                    "state": getattr(pico, name).state.value,
                    "quotes": quotes(getattr(pico, name), "quotes_contradicted"),
                }
                for name in ("population", "intervention", "comparison", "outcome")
            }
        else:
            domain = Domain(task)
            result = Rob2Agent(llm, MODEL, max_tokens=MAX_TOKENS).assess_domain(
                domain,
                paper["title"],
                paper["text"],
                None if domain is Domain.D1 else OUTCOME,
                min_similarity=MIN_SIMILARITY,
                digests=Rob2Digests(),
            )
            if isinstance(result, DomainFailed):
                row["error"] = str(result.to_dict())[:300]
            else:
                row["judgement"] = result.judgement.value
                row["answers"] = {
                    key: {"answer": a.answer.value, "quotes": quotes(a, "contradicted")}
                    for key, a in result.answers.items()
                }
    except Exception as exc:  # one failed task must not lose the others' paid-for replies
        row["error"] = f"{type(exc).__name__}: {exc}"[:300]
    row["calls"] = recorder.calls
    return row


def cost(row: dict[str, Any]) -> float:
    """What the row's replies cost at the peak price, nothing cached."""
    return sum(c["in"] * PRICE_IN + c["out"] * PRICE_OUT for c in row["calls"])


def main() -> int:
    """Run what *output* does not hold yet, and stop at the budget."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--papers", type=int, default=3)
    parser.add_argument("--budget", type=float, default=5.0)
    parser.add_argument("--workers", type=int, default=48)
    args = parser.parse_args()
    logging.basicConfig(level=logging.CRITICAL)

    papers = load_papers(args.dataset)
    print(f"{len(papers)} usable papers, running {min(args.papers, len(papers))}")
    rows = []
    if args.output.exists():
        rows = [json.loads(line) for line in args.output.read_text(encoding="utf-8").splitlines()]
    done = {(r["paper"], r["config"], r["task"]) for r in rows}
    spent = sum(map(cost, rows))
    todo = [
        (p, c, t)
        for p in papers[: args.papers]
        for c in CONFIGS
        for t in TASKS
        if (p["id"], c, t) not in done
    ]
    client = LLMClient()
    # built once, before the threads share it
    client._get_provider(MODEL.split(":")[0])._get_client()
    stop = threading.Event()

    def work(item: tuple[dict[str, Any], str, str]) -> dict[str, Any] | None:
        return None if stop.is_set() else run_task(client, *item)

    with (
        args.output.open("a", encoding="utf-8") as out,
        ThreadPoolExecutor(args.workers) as pool,
    ):
        for future in as_completed([pool.submit(work, item) for item in todo]):
            row = future.result()
            if row is None:
                continue
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
            spent += cost(row)
            if spent >= args.budget:
                stop.set()
    print(f"spent ${spent:.2f} in all, at the peak price" + (" (STOPPED)" if stop.is_set() else ""))
    return 1 if stop.is_set() else 0


if __name__ == "__main__":
    raise SystemExit(main())
