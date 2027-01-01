# Findings: `deepseek-flash` should think at effort `high` (#995)

Run on 2027-01-01, on 48 ROBoto2 trials. The rule was written in `README.md`
before the full run; three things were known by then, from a four-paper pilot:
the token counts, the cost and the times. `results.jsonl` holds the answers and
counts, `ceilings.jsonl` the second run.

## The four settings

| Setting | Agreement with experts | Below the best (95%) | Cost per paper | Median / p90 seconds a call | Failed tasks |
|---|---|---|---|---|---|
| off | 68.1% | 5.8 (1.9 to 10.0) | $0.014 | 2 / 5 | 3 of 240 |
| low | 71.6% | 2.3 (0.0 to 4.4) | $0.025 | 8 / 19 | 0 |
| **high** | 72.9% | 1.0 (-1.7 to 3.8) | $0.028 | 9 / 27 | 0 |
| max | 73.9% | - | $0.044 | 16 / 54 | 0 |

A paper is five calls: RoB 2 domains 1 to 4, and PICO. Cost is at the peak
price with nothing cached.

**By the rule, `high`.** It is also what DeepSeek does when nothing is sent.

- **`off` is worse, and that is measured**: 4.8 points below `high` (1.3 to
  8.5). Its three failures were replies that broke the asked format twice.
- **`low`, `high` and `max` are not told apart.** `high` over `low` is 1.3
  points (-1.5 to 4.0), `max` over `high` 1.0 (-1.7 to 3.8). `low` missed the
  rule's 2-point line by 0.3. It saves only 8% over `high`, so little is lost
  either way; `max` costs 60% more than `high`.
- **Quotes do not depend on thinking.** 99% or more were found in the paper at
  every setting, and every PICO part was verified.

## Tokens to budget

Thinking counts against `max_tokens`. Share of calls that would have been cut
at bmlib's own ceilings:

| Agent | Its ceiling | off | low | high | max | Longest reply at `high` |
|---|---|---|---|---|---|---|
| RoB 2, domains 1-4 | 16,384 | 0% | 0% | 0% | 5.7% | 14,095 |
| PICO | 4,096 | 0% | 0% | 0% | 2.1% | 2,767 |
| Study classifier | 1,024 | 0% | 0% | 0% | 0% | 241 |
| Quality agent (Tier 3) | 1,024 | 0% | 21% | **12%** | 33% | 2,002 |
| Cochrane assessor | 4,096 | 0% | 56% | **79%** | 96% | 7,517 |

So the quality agent and the Cochrane assessor need higher ceilings before a
thinking model can be the default. 4,096 and 16,384 are about twice the longest
reply seen.

## The API, as probed

- `deepseek-chat` and `deepseek-reasoner` **still answer**, though the change
  log gave 2026-07-24 as their end. `GET /models` lists neither, and the reply
  names `deepseek-flash` as its model: without thinking for the first, with it
  for the second.
- On `/chat/completions`, effort is `reasoning_effort`. `output_config.effort`
  is the Anthropic format; here it is accepted and has no effect (five replies
  each: `max` that way 1,442 to 2,206 tokens, by `reasoning_effort` 2,494 to
  3,895).

## Limits

- One run per setting, so run-to-run variation is not separated out.
- Agreement is a weak yardstick: the answers are lopsided, and always giving
  each question's commonest expert answer scores 74.5%. It ranks the settings;
  it does not say the answers are good.
- ROBoto2 names no outcome, so domains 2 to 4 were asked about "the trial's
  primary outcome", which may not be the one the experts judged.
- Trials in children only, 8,000 to 80,000 characters long. Domain 5, PRISMA,
  the transparency agent and `deepseek-v4-pro` were not run.
- The low-ceiling agents were run for their token counts, not their quality.
