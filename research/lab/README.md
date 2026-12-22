# Original-research lab

Where the firm looks for its own edge. The nightly systematic research tests variants of known families; this lab
starts from a **mechanism** (who is forced to trade, who is slow, who is paid to take a risk), writes down the maths,
and only then tests it.

| File | What it is |
|---|---|
| `fetch.py`, `chain.sh` | Throttled, resumable market-data download (never during trading hours) |
| `build.py` | Point-in-time universe: the 1,000 most-traded US stocks and ETFs each day, delisted names included |
| `lab.py` | `load()`, `neutral()`, `test()`, `gates()`: next-bar execution, costs, known-factor attribution, trial ledger |
| `exam.py` | Look-ahead audit, then one sealed run on 2024–2026 per finalist |
| `ledger.py`, `remote.sh` | Permanent trial ledger in the database; run a test in GitHub Actions and read the result |
| `LAB_PANEL=dev_next` | A second universe (ranks 1,001–2,000) for pre-registered replications on unseen stocks |
| `trials/*.jsonl` | Every test ever run, good or bad. Append-only |
| `notes/*.md` | Each researcher's write-up: theory, papers read, what failed and why |
| `finalists/*.py` | Frozen strategies |
| `LOG.md` | The running diary: results, dead ends, next steps |

## Rules
1. **Mechanism first.** Write who is on the other side, why they accept losing, and what the data must show if the
   story is true (including where the effect should be *absent*), before the first test.
2. **Development data only** (2016–2023, `load()`). Nobody opens `panel/exam`, `daily/`, `halfhour_exam/` or `news_exam/`,
   and nobody uses knowledge of what markets did from 2024 on to pick or tune an idea.
3. **Every test goes through `test()`**, which logs it. Exploring a signal's correlation with returns outside the
   ledger counts as a test: log it. A big trial count is fine; a hidden one is not.
4. **Few parameters, and flat ones.** If moving a parameter by 25% breaks the result, it was noise.
5. **It must be new.** `alpha_t` is measured after ten known factors. Known ideas are welcome as ingredients, not as
   the result.
6. **Finalist gates** (`gates()`): net Sharpe > 1.0; > 0.3 at double cost; alpha t > 3; both halves > 0.4; drawdown
   < 15%. Then the look-ahead audit, an independent rebuild by the red team, and one exam sitting.
7. **A clean "no" is a result.** Write it up so nobody repeats it.
8. The engine must be able to trade it: US-listed, ≤ 15% per stock, 25% per ETF, 5% per short, longs ≤ 130%, shorts
   ≤ 30%, net ≤ 100%, orders at 15-minute runs, a book near $100k, no options or futures.
9. Passing the exam earns a place in **shadow** and a pitch to the board. Only the board gives capital.
