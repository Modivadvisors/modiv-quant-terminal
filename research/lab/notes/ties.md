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
