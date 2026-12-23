# Walk-forward ties: which parameter set wins when training can't tell them apart?

## Fixed before the first run (2026-12-22)

**The bug.** `walk_forward_select` keeps the first candidate with the best training Sharpe, so on an exact tie the order in
which Optuna happened to try the sets decides which test returns enter the record. `_family_candidates` picks the `optuna`
candidate with `max()`, which has the same fault.

**What was already known when this was written.** Only `high52`: trying 0.95 first gives Sharpe 0.93 and a 20.2% drop, 0.85 first
0.81 and 28.9%. The rule below picks 0.90 in that window, neither of the two. No other family has been looked at.

**What the rule must do.** (1) Not depend on trial order. (2) Use nothing from the test window. (3) Name one parameter set, because the
book trades one: the rule that builds the history must be the rule that picks what trades now. (4) Be fixed in advance.

**Rule: when training can't tell, stay closest to the textbook.** Among sets with exactly equal training Sharpe, take the one with the
fewest searched parameters changed from the family's first default set (`Family.defaults[0]`, "textbook values, not fitted"). If that
still ties, take the lowest values, comparing parameters in alphabetical order. A tie means the training data hold no evidence for
moving away from the default, so we don't move.

**Considered and passed over, on principle.** *Average the tied sets' test returns:* order-independent, but fails (3): it is the record of a
mix nobody trades, mixing lowers the drawdown by itself, and the current window would still need a pick. *Lowest values only:* passes all
four, but always leans one way (for `high52`, always the loosest filter). It is kept as the last step only.

**Measurement.** `work/ties/measure.py`, all 22 searched families (18 daily, 4 intraday), with the number of parameter sets the nightly run of
2026-12-22 tried in each, in the same Optuna order, on real prices with the D-059 costs. The stored in-sample Sharpes of that
run check that the order was reproduced.
- A *tie*: two or more sets with exactly equal (bit for bit) best training Sharpe. Near-ties (within 1e-9) are counted separately.
- It *matters* when the tied sets' test-window returns differ.
- Reported per family: tied windows, windows that matter, whether the current window is tied, the spread of test returns, and the
  record since 2018 (intraday 2020) with the tied sets taken in trial order, in reverse order, by the rule and averaged.
- Also per family: the stitched record beside the current window's set run on its own over the same dates.

**Trials.** Every backtest counts, repeats included, plus three re-stitched records per family (reverse, rule, average).
**The rule doesn't change after the results**, whichever way they point.

**Added after the first run (the rule is unchanged).** The nightly run tries a different part of each grid every night, and D-059's costs
changed which part. So each daily family is measured a second time on its whole grid (`--full`), as an upper bound. The intraday
families need 15-minute bars, which only the GitHub Actions cache holds, so they run there, on the whole grid, with the nightly's 20 sets
analysed as a subset.


## Results (2026-12-22, real prices to Dec 22, D-059 costs)

D-061 changed how `high52` holds tied stocks while this was running, so `high52` was measured again on the new code; its row below is that run.
The old code gave 7 tied windows, 1 that matters: 0.93 / 20.2% in trial order, 0.78 / 28.9% by the rule.

| | families | windows | tied | families tied | matter | families that matter |
|---|---|---|---|---|---|---|
| Nightly's sets | 22 | 380 | 39 | 4 | 2 | 2 (`high52`, `pairs`) |
| Whole grid | 22 | 380 | 49 | 4 | 2 | 2 (the same) |

No near-ties. In every tie the tied sets had identical training returns: the parameter never came into play in those three years.
- `high52`, first half of 2020: 8 stocks at 0.90 returned -0.6%, at 0.85 +2.2%. (Old code: 5 stocks, 0.95 +5.5%, 0.85 +2.0%, 0.90 -3.1%.)
- `pairs`, first half of 2024: 1.13% or 1.08%.
- The `optuna` candidate is tied in `high52`, `reversal_5d` and `trend_ma`; the sets' later returns differ only in `high52`.
- The *current* window is tied in the same three (and in `pairs` on the whole grid). In `high52` it is 15 stocks at 0.85 or 0.90, so trial order picked
  the live rule. Both returned the same in both 2026 windows so far.

Sharpe / worst drop since 2018 (intraday 2020). "Alone" is the current window's set in trial order, run by itself.

| family | sets | tied | matter | stitched, trial order | stitched, rule | alone |
|---|---|---|---|---|---|---|
| boll_z | 6 | 0 | 0 | 0.17 / 34.6% | same | 0.36 / 28.8% |
| ca_banks_curve | 3 | 0 | 0 | 0.69 / 42.4% | same | 0.76 / 42.7% |
| ca_cad_regime | 3 | 0 | 0 | 0.56 / 53.6% | same | 0.53 / 56.2% |
| ca_energy_wti | 6 | 0 | 0 | 0.59 / 36.2% | same | 0.65 / 40.6% |
| ca_gold_miners | 6 | 0 | 0 | 0.54 / 30.5% | same | 0.51 / 43.7% |
| donchian | 14 | 0 | 0 | 0.44 / 21.5% | same | 0.64 / 15.3% |
| dual_momentum | 4 | 0 | 0 | 0.65 / 22.5% | same | 0.36 / 33.7% |
| high52 | 12 | 7 | 1 | 0.83 / 21.3% (reverse 0.78 / 29.1%) | 0.83 / 21.3% | 0.88 / 28.6% |
| ibs | 8 | 0 | 0 | 0.47 / 32.4% | same | 0.50 / 34.6% |
| low_vol | 9 | 0 | 0 | 0.60 / 25.1% | same | 0.68 / 26.1% |
| pairs | 14 | 2 | 1 | 0.48 / 5.0% | 0.48 / 5.0% | 0.79 / 5.0% |
| reversal_5d | 9 | 16 | 0 | 0.67 / 39.9% | same | 0.79 / 46.2% |
| rsi2 | 15 | 0 | 0 | 0.40 / 15.0% | same | 0.51 / 12.3% |
| sector_rel | 15 | 0 | 0 | 0.65 / 28.4% | same | 0.50 / 27.5% |
| trend_ma | 13 | 14 | 0 | 0.56 / 16.9% | same | 0.48 / 16.1% |
| tsmom | 9 | 0 | 0 | 0.67 / 33.8% | same | 0.78 / 26.4% |
| vol_target | 12 | 0 | 0 | 0.61 / 20.3% | same | 0.75 / 21.4% |
| xs_momentum | 4 | 0 | 0 | 0.61 / 32.3% | same | 0.72 / 32.0% |
| intraday_gap | 20 | 0 | 0 | -0.36 / 11.9% | same | 0.19 / 4.7% |
| intraday_imom | 20 | 0 | 0 | -0.50 / 10.3% | same | -0.09 / 9.8% |
| intraday_orb | 20 | 0 | 0 | -0.74 / 32.6% | same | -0.53 / 32.7% |
| intraday_vwap | 20 | 0 | 0 | -0.61 / 24.7% | same | -0.33 / 23.1% |

"Alone" is not a fair test: those parameters were picked with most of that history in view. Its worst drop is still a loss the traded rule
would have had.

**Side finding, not fixed here.** `trend_ma`'s ATR stop does nothing: the entry (fast average above slow) is still true on the bar the stop
fires, so it buys straight back (fixed in D-064). All 15 fast/slow pairs score the same with all three stops, which is why it always ties.

**Limits.** FRED needs a key, so Yahoo's 10-year yield stood in for `DGS10` (`ca_gold_miners` only). The rule removes the dependence on
trial *order*; which sets get tried still depends on Optuna's seeded search wherever a grid is larger than the nightly budget.

**Trials.** 901 (19,768 to 20,668): 766 backtests, repeats included, and 135 re-stitched records. Each one is in `work/ties/trials.csv`.

**Decision.** Kai turned the rule on, 2026-12-22 (D-062).
