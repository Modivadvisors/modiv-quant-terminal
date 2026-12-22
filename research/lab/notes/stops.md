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
