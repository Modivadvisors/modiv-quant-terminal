# flows: forced and mechanical flow

Researcher `flows`. Sections 1-3 were written BEFORE the first test (data was still downloading). Results from section 4 on.

## 1. What is known (and what I add)
Source depth: I read abstracts/search extracts, not full papers, except where stated (SSRN, NBER-hosted PDFs and EDHEC were
not reachable from this session). Numbers below are therefore as quoted in abstracts/summaries.

| Flow | Known result | Link |
|---|---|---|
| Stock/bond rebalancing | Stocks overweight -> next-day equity return about -17 bp; threshold (drift band) and calendar (last 5 days of month) signals; gross Sharpe 1.08 on ES/TY futures 1997-2023, in-sample calibration (CXO summary) | Harvey, Mazzoleni, Melone 2025, https://www.nber.org/papers/w33554 |
| Target-date funds | Contrarian; stocks held by TDFs do worse after equities beat bonds | Parker, Schoar, Sun, https://www.nber.org/papers/w28028 |
| Leveraged ETFs | (L^2-L)*AUM*r at the close; end-of-day momentum, reverts at/within the next day; the LETF effect is falling over time | Barbon et al., https://papers.ssrn.com/abstract=3925725 ; Tuzun, https://www.federalreserve.gov/pubs/feds/2013/201348/index.html |
| LETF investor flows | Contrarian "speculation sentiment" predicts returns negatively | Davies 2022, https://www.cambridge.org/core/product/846E44374D60D2760DFE5CE4B291F4EA |
| Payment cycle | Selling until about T-4, buying T-3..T+3, give-back T+4..T+8 | Etula et al. 2020, https://academic.oup.com/rfs/article/33/1/75/5494694 |
| Dividend reinvestment | Top-quintile payment days have about 4x normal market returns | Hartzmark, Solomon, https://www.nber.org/papers/w30688 |
| Closing auction | Deviations at the close are mostly uninformed and revert overnight | Bogousslavsky, Muravyev, https://aeaweb.org/conference/2021/preliminary/paper/H9T4hef7 |
| Reconstitution | Waiting for the reconstitution close costs passive funds hundreds of bp | https://arxiv.org/abs/2506.21775 |
| Sampled risk limits | Theory: rules on sampled variance/VaR create exploitable flows | Nicolai, https://francesconicolai.github.io/papers/Paper.pdf |

What I add: (a) one law that turns any scheduled flow into an expected return (sec. 2); (b) the **ghost flow**: a volatility
estimate with a fixed window moves when an old return LEAVES it, on a date known months ahead, so the forced trade carries
no news at all; (c) the policy portfolio treated as many sleeves, not only stocks vs bonds.

## 2. The common law
Forced net demand q_s (dollars), daily volume V, volatility sigma, linear impact kappa, exponential decay phi per day.
Price displacement  P_t = kappa*sigma * sum_{s<=t} phi^(t-s) q_s/V.  With f = q/V,

    E_t[r_{t+1}] = kappa*sigma*( E_t[f_{t+1}] - (1-phi)*sum_{s<=t} phi^(t-s) f_s )        (1)

First term: continuation, only for flow still to come. Second: reversal of flow already done. Consequences:
* flow that is finished by the close of t can only be traded as a reversal, and only if phi is not ~0 overnight;
* with anticipation by arbitrageurs the first term moves earlier and shrinks; the second survives.

## 3. Models, predictions, placebos
**M1 Policy drift.** Policy weights w*, sleeve return since last reset R_k, portfolio return R_p. Demand per unit of sleeve
size is D_k/w*_k = (1+R_p)... ~= R_p - R_k (weights cancel if sleeve size is proportional to policy weight). So
f_k = (R_p - R_k), executed (i) in the last N~5 sessions of the month (calendar), (ii) when |drift| crosses a band (threshold).
Predict: month-to-date losers among policy sleeves (SPY IWM EFA EEM VNQ | TLT IEF LQD HYG) beat winners in the last 5 sessions;
give-back in the first ~5 sessions of the next month. Placebo: the same rule at mid-month; and assets no pension holds as a
sleeve (GLD SLV USO UNG UUP FXE).

**M2 Ghost flow.** Vol-control exposure e = min(cap, s*/s_L), s_L^2 = mean of the last L squared returns. When tomorrow comes,
r^2_{t+1-L} leaves. Known today:  E_t[dln e_{t+1}] = (1/2L)*(r^2_{t+1-L}/s_L^2 - 1).     (2)
A 3-sigma day leaving L=21 gives +19% exposure. If $300bn follows such rules that is tens of $bn, a large share of index
futures volume, so the predicted next-day move is of order +0.1 to +0.3 sigma. Published rules act with a 1-2 day lag, so
the arrival part (a big day ENTERING) also gives known selling at t+1, t+2; that part is confounded with news, ghost is not.
Predict: positive slope for SPY at L = 20-22 and 60-63 (windows people use). Placebo: L = 27-33, 45-55, 70-80 (nobody),
and GLD/USO/UNG.

**M3 Leveraged-ETF stack.** q_u = r_u * sum_f A_f (L_f^2 - L_f), A_f proxied by a slow median of fund dollar volume;
f_u = q_u / ADV_u. Finished at the close of t, so (1) gives only the reversal: E[r_{t+1}] = -(1-phi) kappa sigma f_u, larger
where LETF volume is large against the underlying. Literature says most is gone at the next open, so I expect little at
execution="open"; if it is alive it must scale with f, not with r alone. Placebo: equal-size moves in sector ETFs without a
large LETF.

**M4 Equal-weight / capped index reset.** Third Friday of Mar/Jun/Sep/Dec: demand_i ~ (R_mean - R_i) since last reset / ADV_i.
Predict: quarter losers beat winners in the 5 sessions up to that close, give-back after. Placebo: third Fridays of the
other eight months; ranks 600-1000 (outside the S&P 500).

**M5 Tax-loss selling.** Taxable holders sell year-to-date losers through late December, stop on the last session; January
rebound. Only 7-8 events: cannot pass alone, at most an ingredient. Placebo: other month-ends.

**M6 Cash-raising footprint.** Funds sell for month-end cash until ~T-4. Stocks that fell (vs. market) T-8..T-4 were sold for
cash, not news, so they rebound T-3..T+3. Placebo: the same rule at mid-month.

Decision rule fixed now: a mechanism is accepted only if the sign is as predicted, the placebo is clearly weaker, and both
halves agree. Gates are gates; combining flows is allowed only for components that each passed that rule.

## 4. Results log (first panel build; superseded where section 5 repeats them)
First pass, 19 trials. Gross Sharpe / net Sharpe / breakeven bp, placebo beside it:
* M1 multi-sleeve drift at month end 0.91 / 0.33 / 8.7; mid-month placebo -0.36 / -0.84; non-policy assets -0.40 / -1.06. SPY-IEF only 0.43 / 0.07.
* M2 ghost flow on SPY, L=20-22: 0.32 / -0.11; L=60-63: 0.20 / -0.03; unused windows -0.12, -0.19, +0.16 gross; GLD -0.48, +0.24.
* M3 LETF stack reversal at the next open 1.01 / -0.21 / 4.6; no-LETF ETFs 0.14 / -3.63 / 0.3; same names, return only 0.81 / -0.64 / 3.1. Costs win.
* M4 equal-weight reset 0.40 / 0.25; other months -0.23; outside the S&P 500 0.36 (placebo FAILS: not weaker).
* M6 cash footprint (form T-8..T-4, hold the last 3 sessions) 1.03 / 0.62 / 16.1, alpha t 1.4; mid-month placebo 0.00 / -0.32.

## 5. Second pass (rebuilt panel): plan for M6, written before running it
Let T be the last session of the month. A fund needing cash at T must sell by T-S, S = settlement lag: 3 until 2017-09-05, 2 after
(a public rule change, so the timing has no free parameter). Predictions that could kill M6:
 a. sliding the whole rule through the month (same length, same holding) should peak at the month end, not elsewhere;
 b. the settlement-dated version should do at least as well as fixed T-8..T-4;
 c. forced SELLING means the losers' leg carries the result, not the winners' leg;
 d. impact per dollar is larger in less liquid names, but funds sell what is liquid: effect present in ranks 1-500, no sign flip by bucket;
 e. small changes (window, quantile) must not matter; the gain should come mostly by T+3 and stop.

### 5.1 M6 verdict so far (trials 236-246)
Base 1.04 gross / 0.63 net, alpha t 1.4. (a) passes: moved 3/6/9/12 sessions earlier 0.45/0.33/-0.23/0.20 gross. (b) FAILS: settlement-dated 0.74 / 0.26.
(c) FAILS: winners' leg 1.10 gross is as strong as losers' 0.88, so it is not one-sided forced selling. (d) no sign flip (0.74 top 200; 0.95
ranks 501-1000, killed by cost). (e) shaky: one session's shift halves the net; holding to T+3 0.29 net.
Post-hoc reading (formed AFTER seeing 5.1, so weaker evidence): symmetric = funds trading back to target weights, i.e. M1 inside equities.
If so, the month-to-date shortfall (not only T-8..T-4) should predict the last 5 sessions for stocks and sectors, and not at mid-month.

### 5.2 Rebalancing reading, flatness, M3 on large events (trials 261-274, rebuilt panel)
| Test | gross / net / 2x-cost Sharpe | alpha t | halves (net) | placebo gross / net |
|---|---|---|---|---|
| M1 nine policy sleeves, last 5 sessions | 0.91 / 0.33 / -0.25 | 0.9 | 0.34, 0.33 | mid-month -0.36 / -0.84; non-policy -0.40 / -1.06 (first panel) |
| M1 sector funds | 0.63 / 0.07 / -0.48 | 0.1 | 0.05, 0.09 | not run |
| M1 single stocks (month-to-date) | 0.70 / 0.25 / -0.21 | 0.9 | 0.15, 0.32 | mid-month 0.01 / -0.39 |
| M6 base | 1.04 / 0.63 / 0.22 | 1.4 | 0.27, 0.87 | moved earlier: 0.45, 0.33, -0.23, 0.20 gross |
| M6 10% tails | 1.09 / 0.74 / 0.39 | 1.8 | 0.39, 0.99 | |
| M6 formation 3 sessions / 6 sessions | 0.96 / 0.59 ; 0.72 / 0.31 | 1.3 ; 0.4 | -0.10, 1.00 ; 0.13, 0.42 | |
| M6 traded at the open | 0.91 / 0.53 / 0.13 | 0.8 | 0.22, 0.74 | |
| M1 sleeves + M6, equal mix (diagnostic) | 1.31 / 0.66 / -0.00 | 1.5 | 0.11, 1.00 | |
| M3 LETF events > 1.5 sigma / > 2.5 sigma | 0.13 / -0.41 ; 0.16 / -0.00 | -2.7 ; -1.1 | | -0.33 / -1.32 ; -0.35 / -0.64 |

## 6. Conclusions
* **No finalist.** Best of 43 trials is M6 with 10% tails: net 0.74, alpha t 1.8, and it is the best of four flatness variants.
* **Month-end pressure looks real but small.** Gross, the reversal shows up at month end in policy sleeves, sectors and stocks, and
  disappears mid-month (stocks 0.70 vs 0.01). These are not three independent proofs: same dates, overlapping assets. No single t reaches 3.
* **My cash-raising story is not supported**: two of its own predictions failed (settlement timing, losers' leg). "Rebalancing to target
  weights" fits better but was formed after seeing the data; its first direct stock test (net 0.25) is weaker than M6 itself.
* **M6 is timing-sensitive**: moving deadline by one session cuts net from 0.63 to 0.26; adding one formation session to 0.31. Rule 4 says that is a fail.
* **M2 ghost flow**: windows people use 4.2 and 4.7 bp breakeven vs -0.8, -1.5, +1.3 for unused ones. Right direction, far from significant,
  below cost. Not rerun on the rebuilt panel. ETF inputs look unchanged: M1 sleeves reproduced to the digit.
* **M3**: dense version beats its placebo (breakeven 4.6 vs 0.3 bp) but trades 1.4x a day against 5+ bp cost. Restricting to large moves
  did NOT help. Consistent with the literature: most of the reversal is over by the next open.
* **M4**: failed its own placebo (gross 0.40 vs 0.36 outside the S&P 500). Drop. First panel only.
* **M5 tax-loss: never tested** (script crashed before the interruption; no trial logged). 7-8 events cannot pass alone.

Not done: sec. 1 is based on abstracts and search extracts; the threshold (drift band) signal of Harvey et al.; the last-half-hour test of M3
(half-hour bars were not available); month-end day-by-day profile (skipped to respect the trial budget).

## 7. Next steps
1. M3 inside the day, once half-hour bars arrive: position at 15:30 from the return so far x stack, out at the close or next open. This is the only
   place where eq. (1)'s first term is tradable. Needs an intraday tester; `lab.simulate` cannot express it.
2. Month-end book: use it as a free ingredient (time trades another book makes anyway) instead of a stand-alone strategy.
3. A new, untouched test of the symmetric month-end reading: longer history or non-US markets, not more variants on 2016-2023.
