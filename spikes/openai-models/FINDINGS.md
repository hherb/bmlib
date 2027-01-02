# Findings: `gpt-6-luna` stays the default (#999)

Run on 2027-01-02 on 48 ROBoto2 trials, each model at its own default effort. The
rule was written in `README.md` before the first run. `results.jsonl` holds the
answers and counts: 720 tasks, $8.30, none failed and none cut.

| Model | Agreement with experts | Below Luna (95%) | Cost per paper | Median / p90 seconds a call |
|---|---|---|---|---|
| **`gpt-6-luna`** | 71.4% | - | $0.007 | 9 / 16 |
| `gpt-6.1-terra` | 67.0% | 4.4 (1.0 to 8.1) | $0.057 | 11 / 16 |
| `gpt-6.2-sol` | 69.9% | 1.5 (-1.3 to 4.4) | $0.109 | 9 / 15 |

A paper is five calls: RoB 2 domains 1 to 4, and PICO. Cost is at the standard
price with nothing cached.

**By the rule, Luna**: it is the cheapest and nothing scored higher.

- **Luna and Sol are not told apart.** Sol costs 16 times as much.
- **Terra scored lower than Luna**, in this one run.
- **Quotes**: about 99% or more were found in the paper for every model, and every
  PICO part was verified. Terra gave 26% and Sol 31% more RoB 2 quotes than Luna.
- **Tokens**: Luna writes the most, a median of 1,338 a RoB 2 call against Sol's
  672. Its longest reply was 3,475 tokens for RoB 2 (ceiling 16,384) and **3,318
  for PICO, whose ceiling is 4,096**.
- **Beside `deepseek-flash`** at effort `high`, on the same papers and questions
  (`../deepseek-thinking`): 72.9% against Luna's 71.4%, a difference of 1.5 points
  (-2.1 to 5.2), so not told apart. A paper cost $0.028 there, at the peak price.

## Limits

- One run per model, so run-to-run variation is not separated out.
- **Agreement is a weak yardstick**: always giving each question's commonest
  expert answer scores 74.5%, more than any model here. It ranks the models; it
  does not say the answers are good. Nor does it say who was right where a model
  and the experts differ.
- Trials in children only, and no outcome named for domains 2 to 4, as in
  `../deepseek-thinking`. Domain 5, PRISMA, the transparency, design and outcome
  agents, and other efforts were not run.
