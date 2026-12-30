# Pooled overfitting check (PBO): replay protocol

**Status: DRAFT 2, not frozen (2026-12-30).** No data has been looked at for it, no logging is on, and no gate changes. Only Kai can change a gate.

**Problem.** Each lab and nightly run computes PBO from its own trials, and all generated strategies in the run share that one number. Since Dec 23: 56 lab runs, mean 0.487
(34 under the 0.50 screen); 7 nightly runs, mean about 0.59 (one under 0.50). 30 shadows were retired on Dec 28 and 29 and 19 generated ones seated in the 21 hours after,
so few live long enough to reach the 10 sessions they need.

**Question.** Does one PBO pooled over many runs steady the seating decision without seating more noise?

**Data.** Every trial's daily out-of-sample returns, per run, from the day logging starts. Nothing earlier can be rebuilt.

## What the board broke in draft 1
Draft 1 asked for half the run-to-run variation and a third of the flips. Consecutive 20-run windows share 19 runs, so any smoother passes. The quant showed it: a plain trailing 20-run
average of the existing PBOs, which adds no information, has a standard deviation of 0.021 against 0.138 and crosses 0.50 4 times against 21.

## Draft 2
1. **Two baselines:** the per-run PBO, and its plain trailing 20-run average. The pool must beat the second, on windows that don't overlap.
2. **Accuracy test that can fail:** made-up trials, pure noise and a planted edge. Noise must be seated no more often than now, and the planted edge no less often.
3. **Columns:** remove duplicate genome hashes first (latest run kept), then draw 100 trials per run. Fixed seed 20261230, repeated with four more seeds, spread reported. Same number of columns in
   both arms. S = 16 blocks.
4. **Dates:** one common date range for every column. `pbo_cscv` turns missing days into zero returns, so a column with gaps is left out.
5. **Lab and nightly runs** are reported separately as well as together; so is each regime label.
6. **Shadow results are a safety check, not proof:** strategies that share market days are close to one observation.

## Still open, to settle before freezing
- Which pool decides: the generated family or all trials.
- What happens to a candidate the draw leaves out.
- The window in trading days (20 runs is only about 2.5 days).
- The numeric margin, the minimum number of seated strategies and the end date for point 6; the exact definition of a flip.
- Near-duplicate genomes: hash de-duplication leaves highly correlated columns.

**Known limit.** PBO judges the selection process, not one strategy. A pooled number still seats or retires the whole family at once when it crosses the line. The trailing average has sat between 0.45 and
0.53, right on the limit, so pooling alone may not help.
