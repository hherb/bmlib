# Spike: how much should `deepseek-flash` think? (#995)

Compares four settings of `deepseek-flash` through bmlib's own agents:
thinking off, and on at effort `low`, `high` and `max`.

**Data.** ROBoto2: published trials with experts' answers to the RoB 2
signalling questions, and the papers' parsed text
([larchlab/ROBoto2](https://github.com/larchlab/ROBoto2)). The experts' answers
are CC BY-NC 4.0, so nothing of the dataset is committed: the scripts take its
path, and write the model's answers and counts only.

**Tasks.** `Rob2Agent` domains 1 to 4 (graded against the experts), and
`PicoAgent.extract` (no experts' answers: only whether its quotes are found).
Domain 5 is left out: bmlib answers it from facts, by its own rules.

## Fixed before the first full run

- **Primary measure**: agreement with the experts on the ten questions asked of
  nearly every trial (1.1, 1.2, 1.3, 2.1, 2.2, 2.6, 3.1, 4.1, 4.2, 4.3), `PY`
  read as `Y` and `PN` as `N`. A question the setting failed to answer counts
  as wrong. Every setting is run on the same papers.
- **Rule**: take the cheapest setting whose agreement is less than 2 points
  below the best one, provided the 95% interval of that difference (papers
  resampled, paired) does not reach 5 points. If none qualifies but the best,
  take the best.
- **Token ceiling**: the spike asks for 65,536, so that a long reply is seen
  whole, and reports what share would have been cut at bmlib's own ceilings.
- **Cost** is at the peak price, nothing cached: $0.30 in, $1.20 out per
  million tokens.
- **Spending** stops at `--budget` dollars, 5 by default, counted at that price.

```bash
uv run python spikes/deepseek-thinking/run.py DATASET.csv out.jsonl --papers 3
uv run python spikes/deepseek-thinking/report.py DATASET.csv out.jsonl
uv run python spikes/deepseek-thinking/ceilings.py DATASET.csv ceilings.jsonl
```
