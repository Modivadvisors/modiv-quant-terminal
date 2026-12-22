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
