# learning: what weak signals are worth, and trading them cheaply

Status: theory written BEFORE the first test (2026-12-22). Results are appended below.

## 1. What is known

| Paper | What it says | What we take from it |
|---|---|---|
| Garleanu & Pedersen 2013, [Dynamic Trading](https://www.nber.org/papers/w15205) | With trading costs, trade partially towards an *aim*; slow-decaying signals get more weight | Speed is part of a signal's value |
| DeMiguel et al. 2020, [Transaction-cost perspective](https://econpapers.repec.org/RePEc:oup:rfinst:v:33:y:2020:i:5:p:2180-2222.) | Trades of different characteristics net out: with costs, 15 rather than 6 matter | Cost must be a *matrix* over signals, not a number per signal |
| Jensen, Kelly, Malamud, Pedersen, [Implementable efficient frontier](https://papers.ssrn.com/abstract=4187217) | Forecast-then-optimise loses after costs; put costs in the learning objective | Learn the policy, not the forecast |
| Blitz et al. 2023, [Term structure of ML alpha](https://www.robeco.com/en-uk/insights/2023/07/the-term-structure-of-machine-learning-alpha) | One-month ML alpha died net after 2004; longer targets survive better | Learn on slow targets |
| Blitz et al. 2023, [Alpha from short-term signals](https://rpc.cfainstitute.org/research/financial-analysts-journal/2023/beyond-fama-french-factors-alpha-from-short-term-signals) | Fast signals only survive when combined and traded with buy/hold rules | Combination + netting |
| Chen & Velikov 2023, [Zeroing in](https://www.federalreserve.gov/econres/feds/zeroing-in-on-the-expected-returns-of-anomalies.htm); Chen & Welch 2026, [What Useful Alphas?](https://arxiv.org/abs/2607.06502) | Post-2005 outside micro caps: median 7 bp/month, Var(t)=1.09, i.e. ~8% signal, 92% luck | The honest prior: nearly zero, tightly |
| Kelly, Malamud, Zhou vs [Nagel 2025](https://www.nber.org/papers/w34104) | "Virtue of complexity" largely mechanical, volatility-timed momentum | A complex model must beat the linear one *and* shuffled targets |
| Liao et al. 2025, [Uncertainty of ML predictions](https://arxiv.org/abs/2503.00549); Filipovic et al., [GPR](https://arxiv.org/abs/2212.01048) | Forecast confidence sets give a non-participation region | Ignorance should create abstention, not only smaller size |
| [When Alpha Breaks](https://arxiv.org/abs/2603.13252) | Inverse-uncertainty sizing per *stock* de-levers the strongest signals | Put uncertainty at strategy level (this abstract also mentions 2024 results; NOT used for anything here) |
| Lou, Polk, Skouras 2019, [Tug of war](https://eprints.lse.ac.uk/87481) | Overnight and intraday clienteles persist, opposite signs | Separate overnight/intraday features |
| Search for Levy area of (price, volume) as a cross-sectional predictor | none found; only return-return lead-lag uses | New feature here (section 2.5) |

## 2. The model: the cost cone ("what is a signal worth?")

**2.1 Objects.** Signal k gives a cross-sectional score z_k,t. Its unit book p_k,t = M_t (z_k,t / sigma_t), where sigma is
idiosyncratic vol and M_t projects out market, statistical factors and dollars. Ageing the book with an exponential kernel
of half-life s gives p_ks,t = EMA_s(p_k)_t. All policies are linear: w_t = sum theta_ks p_ks,t.
A signal's return impulse-response enters only through the aged books, so the learner chooses *decay kernel per signal*
and what it forecasts is the discounted future return stream.

**2.2 Objective.** f_t = vector of realised book returns, mu = E f, Sigma = Cov f. Trades of name i are
theta' dp_i. Costs are proportional (L1). For roughly Gaussian trades E|theta'dp_i| = sqrt(2/pi) sqrt(theta' T_i theta), and

    cost(theta) ~= || theta ||_T ,   T = (2/pi) * (sum_i c_i sd_i)-weighted average of E[dp dp']   (calibrated so it is exact for a single book)

Ignorance: mu is known only up to N(0, Sigma/n). The robust investor maximises the worst case in a delta-ellipsoid:

    max_theta  theta'm - gamma/2 theta'Sigma theta - ||theta||_T - delta ||theta||_{Sigma/n}            (1)

m = posterior mean. (1) is convex. Two *cones* and one parabola.

**2.3 The abstention theorem (elementary).** theta*=0 iff m lies in the Minkowski sum of the two ellipsoids
{x: x'T^-1 x <= 1} + {x: x'(Sigma/n)^-1 x <= delta^2}. With delta=0: trade iff m'T^-1 m > 1.
sqrt(m'T^-1 m) is the *worth ratio*: the largest gross return per unit of cost over ALL blends and speeds.
So the model abstains exactly, with no threshold tuned; more data widens participation at rate 1/sqrt(n).
Costs work as a data-given ridge that shrinks directions that churn, not directions of low variance (Kozak-Nagel-Santosh).

**2.4 Who pays us.** Liquidity takers (reversal, closing pressure), attention/lottery buyers (max, volume), slow reactors
(high-volume-day drift, common-component momentum). Each is paid too little to cover its own trades; the hypothesis is that
the *netted* bundle is not. A rival at large scale faces impact (quadratic) and cannot hold this bundle; we face only spread.

**2.5 New feature.** Levy area of the path (cumulative return x, cumulative abnormal volume v) over L days:
A = 1/2 sum (x dv - v dx), scale-free after dividing by sd. It is the order-2 signature term that is invisible to any
function of end points: *did volume come before or after the price move?* Price first, volume later = late attention -> reversal;
volume first = informed accumulation -> continuation. Time reversal flips the sign: that is its placebo.

**2.6 Predictions (written before testing).**
 P1 Individual net Sharpes mostly < 0; cross-sectional Var(t) of gross means not far above 1-2.
 P2 Worth ratio of the bundle > max of single-signal ratios (netting), and the chosen kernels are slower than gross-optimal ones.
 P3 (1) beats: equal-weight prior-sign blend, plain ridge forecast -> quintiles, and LightGBM, *net*, though not gross.
 P4 Placebos: signals permuted across stocks (persistent permutation) and time-shuffled targets -> theta ~= 0, no trading.
 P5 Expected net Sharpe if true, 0.5-1.0 in this universe. Above 2 = bug.
 P6 Effect concentrates below rank 300 if it is limits to arbitrage; if it is in the top 300 only, suspicious.

Fixed by theory, not tuned: delta=1 (one standard error), kernels {0,5,21,63} days half-life, expanding window, quarterly refit,
embargo 5 days (books hold next-day returns only, so no overlapping labels), first OOS 2018-07.

**2.7 Correction made before any test.** With K*S ~ 120 books, delta=1 on the raw standard-error ellipsoid is meaningless: pure noise has
m'(Sigma/n)^-1 m ~ 120. A simultaneous region (delta^2 ~ 120) would abstain for ever. The dimension has to be paid for by a prior.
Prior: each book's yearly Sharpe ~ N(s0, tau^2), independent, s0 = 0.11 (Chen & Welch median post-2005 Sharpe, signs as published),
tau^2 by empirical Bayes from the training window itself: tau^2 = max(Var(t)-1, 0.09)/years. Posterior m, V; then
maximise the ROBUST NET SHARPE  a(u)/sqrt(u'(Sigma+V)u),  a(u) = u'm - ||u||_T - delta ||u||_V  (delta = 1). Along any ray the optimal size is
a/(gamma u'Sigma u), so direction does not depend on risk aversion; if max a <= 0 the model holds nothing.

## 3. Results log

**Run 1 (old panel, since rebuilt; 5 trials).** costcone-main: net -0.40, gross 0.21, 2x cost -1.01, alpha t -0.9, breakeven 3.7 bps.
The model's own forecast of its robust net Sharpe fell from 2.4 (2018) to 0.5 (2023) and realised was negative: it overstates what it knows.
Equal-weight prior-sign blend, gross/net: no ageing 0.90/-4.39, 5d half-life 0.72/-0.30, 21d 0.42/-0.02, 63d 0.17/-0.09 (alpha t all < 0).
Everything below uses the rebuilt panel (clean `px`, duplicate tickers removed, bad spin-off days masked).

**Run 2 (clean panel): same picture.** costcone-main net -0.36 / gross 0.25 / 2x -0.97 / alpha t -0.7 / halves -0.14, -0.68.
Benchmarks gross/net: hl0 0.93/-4.36, hl5 0.75/-0.27, hl21 0.43/-0.01, hl63 0.17/-0.10.

**Why it fails (diagnostic, 124 books looked at, logged as one row with looks=124).**
Dispersion of true value across signals, Var(t) out of sample: 2.14 (no ageing), 1.24 (5d), 0.67 (21d), 0.36 (63d); 1.0 = luck alone.
Rank persistence of signal Sharpes, before 2018-07 vs after: +0.22, +0.27, -0.12, -0.29.
* Slow books (which costs force on us) have NO detectable differences in value. The cone learner put 62% of its weight on 63d kernels, i.e. exactly
  where there is nothing to learn, and fitted luck. This is the main result of the exercise.
* Fast books do have real value, all of ONE kind: liquidity provision (intra1, cvwap1, cvwap5, clv5, rev1, rev5: gross 0.9-1.2 after 2018), but
  earn only 0.1-0.3 of their own trading cost. Best ratio: momentum family (gross 2.6-3.3x cost at 21d) but Sharpe 0.2-0.3 net and known.
* Levy area: gross -0.16 (21d), -0.43 (63d): sign prediction of 2.5 refuted, no edge.

## 4. Idea 2 (written before testing): hurdle reversal, abstention per event
Mechanism: someone who must trade a stock today moves it away from its factor-implied value; the payer accepts the loss for immediacy.
Linear books average over thousands of 0.5-1 sigma moves that pay ~1 bp. Cost is fixed per trade while payoff grows with the size of the
dislocation, the scarcity of risk capital (market vol, cross-sectional dispersion) and falls with news (abnormal volume). So
    e_i,t = sigma_i * x_i,t' beta ,  x = {reversal scores} x {1, |size|, volume shock, vol state, dispersion, illiquidity},
beta = walk-forward ridge on the 10-day open-to-open factor-residual return stream; enter only if |e_i| > h * round-trip cost (h=1), hold until e
changes sign or 10 days pass without a new trigger. New entries stop at gross 1. Hedge with SPY to dollar neutral.
Predictions: trades cluster in stress; payoff per trade > cost; higher h = fewer, better trades; interaction with volume shock NEGATIVE (news does
not revert); shuffled targets -> almost no trades. Danger: extreme losers are where bad news and delisting sit.

**Run 3, idea 2 as registered: FAILED, and the placebo is what shows why.**
hurdle h=1 net 0.05 (2x -0.27, alpha t -0.8, dd -35%), h=2 net 0.17 (2x -0.16, dd -31%); shuffled-target placebo still made 6,385 trades and
scored 0.46 net by luck. (i) A hurdle on a point forecast is not abstention: sigma x estimation noise clears it. (ii) The book is
factor risk (momentum +0.54, low-vol -0.50, R2 0.59), so Sharpe here measures factor luck.
Event diagnostic (factor-residual 10-day payoff, walk-forward forecast; t day-clustered): predicted/round-trip 0-1x pays 1-2 bp, 1-2x 5 bp (t 1.1),
2-4x 15 bp (t 1.7), >4x **99 bp (t 2.9; predicted 98; round trip 14)**, longs 134, shorts 47. By year for >1x: 2019 -25, 2020 +60 (t 3.3), 2022 +12,
others ~0. The price of immediacy exists but is paid in stress only.

**Fix, registered before running (2b).** Enter only if |e| - 2 se(e) > round trip, se from a sandwich covariance clustered in 10-day blocks (x'Vx);
and project the book off the 10 statistical factors + dollars. Predictions: placebo trades almost vanish; most days flat; 2020 dominates.
If 2020 dominates completely this is one observation, not a strategy.

**Run 4, idea 2b.** LCB + neutral: net 0.40, gross 1.10, 2x -0.30, alpha t 0.4, halves 1.13/-0.50, dd -9%, 2,386 trades. Point forecast with h=4
(chosen after seeing the buckets, for information): net -0.05, halves 0.41/-0.78. Shuffled-target placebos: 30, 2 and 0 trades. So the clustered bound
abstains correctly (method validated), but the payoff it finds is 2020-21 only; 2022 -1.01, 2023 -0.18.

**Registered next (last batch):** delta flatness 1 and 3; one-session delay (trade at close t+1); long-only version hedged with SPY <= 25%;
P3 complexity: ridge vs LightGBM on the same 31 ranked features + 2 states, 10-day target, same neutral book at 5d and 21d ageing.
Expectation: LightGBM wins gross at 5d at most, neither positive net at a level that matters.
