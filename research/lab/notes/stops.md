# The trend_ma stop that never acted

## Fixed before any test of returns (2026-12-23)

**The bug.** `hold_from_rules` checks exits, then entries, on the same close. `trend_ma` enters while its fast average is above its slow one, which is
still true on the close where the ATR stop fires. It buys straight back, so the holdings never change and `atr_k` does nothing.

**What was already known when this was written.** Without a working stop, all 15 fast/slow pairs have the same record for `atr_k` 2, 3 and 4
(`ties.md`). No version with a working stop has been tested.

**Rule.** After a stop sells, the strategy stays out until its entry signal has switched off and on again: a new cross. A stop says this trade was
wrong; the same signal still being on is not new evidence. This is also what the stored hypothesis and the plain-English card already say
("exit on the cross back or a 3xATR stop").

**Passed over.** *Drop the stop:* simpler, but it changes the rule we describe to fit the bug. *Wait a fixed number of days:* one more number to fit.
*Buy back above the old price:* a second entry rule nobody wrote down.

**Scope.** `trend_ma` only. The other callers (`donchian`, `rsi2`, `ibs`, `boll_z`, `pairs`, `sector_rel`, generated rules) keep today's behaviour. How often they
sell on a stop or time limit and buy straight back is counted from their holdings (no returns), for Kai to decide.

**Measurement.** The whole `trend_ma` grid (45 sets) and its 3 default strategies, with the working stop; the 3 defaults also as they were. Every
backtest counts as a trial. **The rule doesn't change after the results**, whichever way they point.
