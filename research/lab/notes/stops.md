# Stops that buy straight back: does a time, ATR or trailing stop do anything while the entry signal stays on?

## Fixed before the first run (2026-12-22)

**The bug.** `hold_from_rules` checks exits, then entries, on the same bar. When a stop fires while the entry signal is still true, the name is
bought back at the same close with a new stop, so nothing is traded and the stop did nothing. Found in `trend_ma` (`ties.md`, side finding).

**What was already known when this was written.** `trend_ma`: all 15 fast/slow pairs score the same with all three stops. From reading the code, for
the other callers: an exit that is the opposite of the entry can't be bought back on the same bar; a stop can, whenever the entry is a *state* that lasts
(an average above another, VIX below a level) and not a one-day *event* (a new high). No returns under the rule below have been seen.

**What the rule must do.** (1) Make the written rule true: "exit after 10 days" means out. (2) Treat every caller alike. (3) Add no parameter to
fit. (4) Be fixed in advance, whatever the returns say.

**Rule: a name that was sold needs a fresh signal.** After any exit, the entry signal must be off for at least one bar with a price before the name can be
bought again. A bar without a price is not evidence that the signal went off.

**Considered and passed over, on principle.**
- *Drop `atr_k` from `trend_ma`:* honest and changes no holding, but leaves the same fault in every generated rule, and takes away a protection we say we have.
- *Wait one bar:* buys back the next day, so the stop only adds two trades' costs.
- *Wait N days:* one more parameter to fit.
- *Keep the behaviour and reword the texts:* true, but then a stop is a parameter that changes nothing, and each value of it still costs a trial.

**Known price of the rule.** A time stop on a lasting signal keeps the name out until the signal has gone off and come back, which can take months.

**Measurement** (`work/stops/measure.py`, real prices, D-059 costs, code unchanged with the rule off).
- *Holdings only, no returns, so no trials:* every stored generated rule that has a stop, and each searched family that calls `hold_from_rules` on its whole
  parameter grid. Counted: stops fired, how many were bought back on the same bar, days since 2018 with different weights, and whether today's weights differ.
- *Backtests, each one a counted trial:* every seated strategy that uses `hold_from_rules`, before and after (5 x 2); `trend_ma`'s whole grid, 15 without
  and 45 with the rule; the first default of the five other families, before and after (5 x 2). 80 in all.

**Trials.** Written to `trials` and `settings.n_trials_total` only while no lab or research run is active.
**Nothing seated changes** without Kai's yes: the rule is built as an option that no caller switches on.

**Decided 2026-12-23 (Kai: "Fix stops everywhere"):** the rule is now the only behaviour (D-064). "Today" below means before that.


## Results (2026-12-22, real prices to Dec 22, D-059 costs, since 2018)

**How often a stop does nothing** (holdings only). "Bought back": the stop fired and the name was bought again at the same close.

| caller | rules | stops fired | bought back | rules whose holdings would change | median days changed |
|---|---|---|---|---|---|
| `trend_ma` (ATR) | 45 | 7,892 | 7,892 (100%) | 45 | 54% |
| `pairs` (time) | 24 | 1,135 | 392 (35%) | 20 | 4% |
| `rsi2` (time) | 24 | 12,786 | 4,154 (32%) | 24 | 6% |
| `sector_rel` (time) | 216 | 85,272 | 25,845 (30%) | 204 | 7% |
| `ibs` (time) | 8 | 26,072 | 7,622 (29%) | 8 | 24% |
| `boll_z` (time) | 6 | 4,032 | 304 (8%) | 6 | 4% |
| `donchian` (ATR) | 24 | 1,877 | 0 | 0 | 0% |
| generated rules with a stop | 403 | 2,690,828 | 2,403,100 (89%) | 393 | 64% |

- Generated rules, by stop: time 92% bought back, ATR 78%, trailing 76% (a bar can trigger more than one). In 127 of the 403 every stop was bought back, so
  their stops did nothing at all. Average exposure would fall from 68% to 42% of the book.
- No exit on a signal was ever bought back on the same bar (0 of 278,283 in the generated rules, 0 in the families): only stops have the fault.
- `donchian` is clean because its entry is a one-day event.

**Seats.** 10 strategies hold one; 5 use `hold_from_rules`, all of them shadows ($0). The live `high52-66a79029` doesn't, nor do the other four.

| shadow | stops bought back | days changed, of 2,256 | today differs | invested | Sharpe | CAGR | worst drop |
|---|---|---|---|---|---|---|---|
| `generated-b9002ed3` | 2,996 of 2,996 | 1,864 | yes | 96% to 78% | 0.75 to 0.23 | 9.1% to 2.1% | 21.0% to 24.0% |
| `generated-301bfd27` | 824 of 947 | 1,524 | no | 49% to 8% | 0.69 to 0.46 | 5.7% to 1.7% | 24.5% to 12.1% |
| `generated-d837e7fd` | 11 of 259 | 126 | no | 53% to 52% | 1.09 to 1.09 | 12.3% to 12.2% | 23.7% both |
| `pairs-9c953b5e` | 2 of 39 | 40 | no | 6% both | 0.64 to 0.61 | 1.4% to 1.3% | 4.2% both |
| `pairs-c6becdb9` | 2 of 31 | 24 | no | 4% both | 0.89 to 0.90 | 1.8% to 1.9% | 2.8% both |

Under the rule the first two would miss the shadow screen (Sharpe above 0.5). What they earned came from holding on, not from the exits their text describes.

**`trend_ma`, whole grid.** Today: 15 different results for 45 sets. With the rule: 45. Median Sharpe since 2018: 0.60 today; 0.57, 0.56 and 0.60 with a stop of
2, 3 and 4 ATR. Median worst drop: 16.1% today; 15.0%, 15.2%, 16.6%. So a working stop neither helps nor hurts much here.

**Other families, first default:** `rsi2` 0.34 to 0.32, `ibs` 0.49 to 0.37, `boll_z` 0.17 to 0.18, `sector_rel` 0.49 to 0.49, `donchian` identical.

**The rule doesn't make strategies better.** On these numbers it is neutral to worse. The case for it is that the rules we store, explain and test would then
be the rules that run.

**Texts that promise a stop that may not act.** `reports/explain.py`: `_trend_ma` (never true today), `_generated` (89% of the time not), and the "or after N
days" of `_rsi2`, `_ibs`, `_boll_z`, `_sector_rel` and `_pairs`. `_donchian` is right. The same promise is in the hypotheses in `library.py` and in
`describe_genome`, which are copied into the written reason of each trade.

**Limits.** The single-pair families `pair` and `pair_ls` (no seats) run the same code as `pairs` and were not measured on their own. Yahoo's 10-year yield stood in for `DGS10`; the other FRED series are missing, so generated rules that use them never trade here. One stored rule,
`generated-fa8290a4` (retired), uses a basket that no longer exists and was left out. The 244 stored rules that D-060 changed were measured as they run today.

**Trials.** 160 (20,669 to 20,828): the 80 planned backtests ran twice, because the first pass crashed on that missing basket before saving. In-sample Sharpes: `work/stops/trials.csv`;
holdings: `work/stops/holdings.csv`.

## Independent check (2026-12-23)

A second session fixed `trend_ma` with the same rule, written down before its first test and before it had seen this work. Its code was dropped; D-064's stays.
- *Same holdings* in 72 of 72 strategies: the 45 `trend_ma` sets, the defaults of the seven families that use `hold_from_rules`, and the five shadow seats.
- *Same grid result:* median Sharpe since 2018 0.57, 0.56 and 0.60 with a stop of 2, 3 and 4 ATR.
- *The three `trend_ma` defaults, stop never acting to stop working (Sharpe / worst drop):* US funds 20/50: 0.48 / 16.1% to 0.47 / 15.2%; US funds 50/200: 0.74 / 14.0% to
  0.88 / 11.7%; Canadian funds 50/200: 0.29 / 17.5% to -0.02 / 9.4%. Walk-forward over the grid: 0.56 / 16.9% to 0.53 / 17.8%.
- *Trials:* 52 (20,979 to 21,030), `work/stops/trials_check.csv`.
