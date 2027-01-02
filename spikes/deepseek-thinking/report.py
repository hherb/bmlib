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


"""Read ``run.py``'s output: agreement, tokens, cost and time per thinking setting."""

from __future__ import annotations

import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from run import CONFIGS, TASKS, cost, load_papers

MAIN = ("1.1", "1.2", "1.3", "2.1", "2.2", "2.6", "3.1", "4.1", "4.2", "4.3")
CEILINGS = (1024, 4096, 8192, 16384, 32768)
RESAMPLES = 10_000
LEVELS = {"Low": "low", "Some concerns": "some_concerns", "High": "high"}

Pairs = dict[str, list[tuple[str, str]]]


def side(answer: str) -> str:
    """``Y``, ``N`` or ``NI``: the direction of an answer, however sure it is."""
    return "NI" if answer == "NI" else "Y" if "Y" in answer else "N"


def pct(values: list[int], q: float) -> int:
    """The *q* quantile of *values*, by nearest rank."""
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(q * len(ordered)))]


def over(values: list[int], ceiling: int) -> float:
    """The share of *values* above *ceiling*, in percent."""
    return 100 * sum(v > ceiling for v in values) / len(values)


def agreement(pairs: list[tuple[str, str]]) -> float:
    """The share of (expert, model) pairs that agree, in percent."""
    return 100 * sum(e == m for e, m in pairs) / len(pairs)


def kappa(pairs: list[tuple[str, str]]) -> float:
    """Cohen's unweighted kappa of (expert, model) pairs."""
    n = len(pairs)
    experts, models = Counter(e for e, _ in pairs), Counter(m for _, m in pairs)
    chance = sum(experts[k] * models[k] for k in experts) / n**2
    return (agreement(pairs) / 100 - chance) / (1 - chance)


def interval(papers: list[str], a: Pairs, b: Pairs) -> tuple[float, float]:
    """The 95% interval of agreement(a) - agreement(b), papers resampled together."""
    rng = random.Random(995)
    score = {
        p: tuple(sum(e == m for e, m in side_[p]) for side_ in (a, b)) + (len(a[p]),)
        for p in papers
    }
    diffs = []
    for _ in range(RESAMPLES):
        drawn = [score[p] for p in rng.choices(papers, k=len(papers))]
        diffs.append(100 * sum(x - y for x, y, _ in drawn) / sum(n for *_, n in drawn))
    diffs.sort()
    return diffs[int(0.025 * RESAMPLES)], diffs[int(0.975 * RESAMPLES)]


def main() -> int:
    """Print the report for the papers every setting and task finished."""
    lines = Path(sys.argv[2]).read_text(encoding="utf-8").splitlines()
    rows: list[dict[str, Any]] = [json.loads(line) for line in lines]
    dataset = {p["id"]: p for p in load_papers(Path(sys.argv[1]))}
    for row in rows:
        if row["task"] != "PICO":
            paper, number = dataset[row["paper"]], row["task"][1]
            row["expert"] = {k: v for k, v in paper["expert"].items() if k[0] == number}
            row["expert_level"] = paper["levels"][int(number) - 1]
    seen = Counter(r["paper"] for r in rows)
    whole = sorted(p for p, n in seen.items() if n == len(CONFIGS) * len(TASKS))
    rows = [r for r in rows if r["paper"] in set(whole)]
    print(f"{len(whole)} papers complete, {len(seen) - len(whole)} incomplete and left out\n")

    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by[row["config"]].append(row)
    pairs: dict[str, Pairs] = {c: defaultdict(list) for c in CONFIGS}
    per_question: dict[str, Pairs] = {c: defaultdict(list) for c in CONFIGS}
    for row in rows:
        for question, expert in row.get("expert", {}).items():
            if question in MAIN:
                given = (row.get("answers") or {}).get(question)
                pair = (side(expert), side(given["answer"]) if given else "none")
                pairs[row["config"]][row["paper"]].append(pair)
                per_question[row["config"]][question].append(pair)
    first = next(iter(CONFIGS))  # every setting has the same expert answers
    papers = [p for p in whole if pairs[first].get(p)]
    flat = {c: [x for p in papers for x in pairs[c][p]] for c in CONFIGS}

    guess = sum(
        max(Counter(e for e, _ in per_question[first][q]).values()) for q in per_question[first]
    )
    print(f"ten questions, {len(flat[first])} expert answers; always giving each question's")
    print(f"commonest expert answer would agree on {100 * guess / len(flat[first]):.1f}%\n")
    best = max(CONFIGS, key=lambda c: agreement(flat[c]))
    print("setting  agree%  kappa  below best (95%)      domain%  $/paper  failed")
    for c in CONFIGS:
        low, high = interval(papers, pairs[best], pairs[c])
        gap = agreement(flat[best]) - agreement(flat[c])
        rob = [r for r in by[c] if r["task"] != "PICO"]
        level = [(LEVELS[r["expert_level"]], r.get("judgement", "none")) for r in rob]
        print(
            f"{c:7} {agreement(flat[c]):6.1f} {kappa(flat[c]):6.3f}  "
            f"{gap:4.1f} ({low:5.1f} to {high:4.1f})   {agreement(level):6.1f}  "
            f"{sum(map(cost, by[c])) / len(whole):7.4f}  {sum(bool(r['error']) for r in by[c])}"
        )

    print("\nagreement by question\n" + " " * 8 + "".join(f"{q:>6}" for q in MAIN))
    for c in CONFIGS:
        print(f"{c:7} " + "".join(f"{agreement(per_question[c][q]):6.0f}" for q in MAIN))

    print("\nquotes: share found in the paper (RoB 2 answers, PICO parts), and PICO states")
    for c in CONFIGS:
        tally: dict[str, Counter[str]] = {"rob": Counter(), "pico": Counter()}
        states: Counter[str] = Counter()
        for row in by[c]:
            for answer in (row.get("answers") or {}).values():
                tally["rob"].update(answer["quotes"])
            for part in (row.get("parts") or {}).values():
                tally["pico"].update(part["quotes"])
                states[part["state"]] += 1
        shares = [f"{100 * t['found'] / t.total():.1f}% of {t.total()}" for t in tally.values()]
        print(f"{c:7} RoB {shares[0]}, PICO {shares[1]}, {dict(states)}")

    print("\noutput tokens per call, and the share over each ceiling")
    print("setting task   median    p90    p99    max   " + "".join(f">{k:<7}" for k in CEILINGS))
    for c in CONFIGS:
        for name, tasks in (("RoB", TASKS[:4]), ("PICO", TASKS[4:])):
            out = [x["out"] for r in by[c] if r["task"] in tasks for x in r["calls"]]
            line = "".join(f"{pct(out, q):7}" for q in (0.5, 0.9, 0.99, 1.0))
            print(f"{c:7} {name:5}{line}   " + "".join(f"{over(out, k):<8.1f}" for k in CEILINGS))

    print("\nseconds per call: median, p90;  calls that repeated a task; cut replies")
    for c in CONFIGS:
        calls = [x for r in by[c] for x in r["calls"]]
        took = [round(x["seconds"]) for x in calls]
        again = len(calls) - len(by[c])
        cut = sum(x["stop"] == "length" for x in calls)
        print(f"{c:7} {pct(took, 0.5)} {pct(took, 0.9)};  {again};  {cut}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
