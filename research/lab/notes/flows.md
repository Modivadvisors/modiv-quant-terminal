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
