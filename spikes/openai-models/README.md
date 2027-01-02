# Spike: which OpenAI model should be the default? (#999)

Compares `gpt-6-luna` (the default since #999), `gpt-6.1-terra` and
`gpt-6.2-sol`, each at its own default effort, through bmlib's own agents.

It is the harness, the data, the five tasks and the 48 papers of
[`../deepseek-thinking`](../deepseek-thinking/README.md), so the two spikes can be
read side by side. ROBoto2's expert answers are CC BY-NC 4.0 and are not
committed.

## Fixed before the first run

- **Primary measure and rule**: those of `deepseek-thinking`. Agreement with the
  experts on the ten questions asked of nearly every trial; take the cheapest
  model less than 2 points below the best one, provided the 95% interval of that
  difference (papers resampled, paired) does not reach 5 points.
- **The rule advises; the maintainer decides.** Terra costs ten times what Luna
  does and Sol twenty times.
- **A request the API refused** (a rate limit, a timeout) is run again: delete its
  row first, since the harness skips every task that has one. It is no answer of the
  model's, and only a reply bmlib could not use counts against it.
- **Cost** is at the standard price, nothing cached.

```bash
uv run python spikes/openai-models/compare.py run DATASET.csv out.jsonl --papers 48 --budget 15
uv run python spikes/openai-models/compare.py report DATASET.csv out.jsonl
```
