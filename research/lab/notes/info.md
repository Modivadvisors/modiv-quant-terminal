# info: who is trading, and what do they know

Written before the first test (2026-12-22, panel not yet built). Everything under "Results" was added afterwards.

## 1. What is known
| Paper | Finding used here |
|---|---|
| Llorente, Michaely, Saar, Wang (RFS 2002), [NBER w8312](https://www.nber.org/papers/w8312) | Volume from risk sharing makes returns reverse; volume from private information makes them continue. They tell the two apart only by firm type, not day by day |
| Kyle, Obizhaeva, Tuzun, [FEDS 2016-034](https://www.federalreserve.gov/econres/feds/microstructure-invariance-in-us-stock-market-trades.htm) | Trades per day scale as W^(2/3), W = price x volume x volatility; the exponent drifted to ~0.79 after 2001; ~88% of the cross-section explained |
| Benzaquen, Donier, Bouchaud, [arXiv 1602.03011](https://arxiv.org/abs/1602.03011); Bucci et al., [arXiv 1902.03457](https://arxiv.org/abs/1902.03457) | The 3/2 law holds for 300 US stocks over many time scales, but I = W/N^(3/2) is stock-specific and tracks trading cost, so each stock must be compared with itself |
| Boehmer, Jones, Zhang, Zhang (JF 2021); critique [arXiv 2403.17095](https://arxiv.org/html/2403.17095v1) | Raw trade size stopped identifying retail once algorithms split orders. **This is a direct warning against seed (a)** |
| Barber, Huang, Odean, Schwarz (JF 2022), [IDEAS](https://ideas.repec.org/a/bla/jfinan/v77y2022i6p3141-3190.html) | Herding by app users: -4.7% abnormal over 20 days for the top names |
| Medhat, Schmeling (RFS 2022); Dai, Medhat, Novy-Marx, Rizova (FAJ 2024) | Low-turnover moves reverse, high-turnover moves continue; volatility sets the size of reversal, turnover its persistence. **A signal that only re-finds volume conditioning is not new** |
| Jiang, Li, Wang (JFE 2021), [SSRN 2679614](https://papers.ssrn.com/abstract=2679614) | News-driven intraday returns continue, others reverse |
| Tetlock (RFS 2010), [IDEAS](https://ideas.repec.org/a/oup/rfinst/v23y2010i9p3520-3557.html); Tetlock (RFS 2011) | Reversal is weaker on news days; stale news is over-reacted to (2011 paper seen as a citation only) |
| Joint news, [arXiv 1703.02715](https://arxiv.org/abs/1703.02715); news networks, [arXiv 2108.05721](https://arxiv.org/abs/2108.05721) | Joint coverage: up now, reversed later. Leader-follower predictability is marginal at one day and gone at a month |
| Martineau (CFR 2022), [link](https://nowpublishers.com/article/Details/CFR-0122) | No earnings drift in large stocks since 2006, so (c) starts from a weak prior |

Most were read as abstracts or search summaries (many publisher sites are blocked here); the arXiv ones were opened.
Two searches found no paper using the residual of the invariance law to predict returns. That is weak evidence of novelty.

## 2. Model: the fragmentation residual
Stock i, day t: price P, volume V, trades N, own trailing volatility s. Traded risk W = P V s. Invariance says
    log N = a_i + b log W + eta,   b ~ 2/3 to 0.8.
Equivalently log(V/N) = const + (1-b) log W - eta: **eta > 0 means the same risk changed hands in more, smaller trades
than this stock normally needs**; eta < 0 means blocks, crosses and auctions. a_i is a trailing own mean, so tick, price
level and usual algorithm use drop out. This answers the "trade size is dead" criticism only if splitting habits move slowly.

Signed flow y = theta + u. theta: institutions trading on a signal they have not finished using. u: crowd flow without
information. Day return r = L(theta + u) + public news e. Later returns: E[R | theta, u] = k theta L - d u L, with 0<k<1
(rest of the information) and 0<d<=1 (pressure decays). With q(eta) = P(crowd | eta), decreasing in block share:
    E[R(t+1..t+h) | r, eta] = r [ k(1-q(eta)) - d q(eta) ] ~ r (c0 - c1 eta),   c1 > 0.      (1)
Crowd buying is one-sided (retail rarely shorts), so a *persistent* rise in eta means overpricing whatever today's return:
    E[R | mean eta over 21d minus its own year] = -c2 * that,   c2 > 0.                      (2)

### Predictions, sizes, placebos
- P1. Slope of future return on r x eta is negative, beyond r and r x volume. LMSW-type slopes are 0.02 to 0.05 per day, so a
  2% residual move is worth 4 to 10 bps: **below round-trip cost for ordinary days**. Only large moves or multi-day holds can pay.
- P2. Stocks with rising fragmentation underperform over 5 to 21 days; stronger on the short side and in volatile names.
- Placebo A: ETFs. Arbitrage pins the price to the basket, so (1) and (2) must be ~0 there.
- Placebo B: replace eta by eta of the same stock 126 days earlier. Must be ~0.
- Placebo C: drop eta, keep r x volume. If that does as well, the result is the known volume effect.
- Rival story: high V/N from index rebalancing closes is institutional but *uninformed* and should reverse. It works against P1.

## 3. News (when the files arrive)
A = headlines before the decision against the stock's own rate (Poisson surprise); novelty = 1 - max TF-IDF cosine with its
last 60 days of headlines. (1) becomes r [k n - d(1-n)], n = P(move is news-driven). Prediction: new news continues,
no-news moves reverse; moves with *stale* news reverse most. Placebo: news after the decision time shifted a year.
Network: neighbours' news-day residual returns lead, only through links seen before t. Weak prior from the literature.

## 4. Test plan (fixed now)
Residual r = return minus beta-free cross-section mean. b estimated by trailing pooled regression, not tuned. Horizons 1, 5, 21
days. Start with P2 and P1, then placebos, then costs. Expected to be thin: base rate for this kind of idea is a "no".

## Results
### Round 1 (trials 230-235): both predictions FAILED as written
Fama-MacBeth slopes, bps per cross-sectional sd, open t+1 to open t+1+h, 2016-2023, about 763 stocks a day.
- P1 (r x eta): -0.5 / -1.0 / +0.4 bps at 1 / 5 / 21 days, |t| < 0.6. No crowd-reverses, blocks-continue effect.
- P2 (eta means overpricing, negative): **wrong sign**. eta gives +1.2 (t 2.0), +6.3 (t 3.4), +19 bps (t 3.9). ETFs: +0.3 (t 0.1).
- Anything built on the positive sign is therefore POST HOC. eta correlates 0.31 with |move|, so rule that out first.

### Round 2 (249-289)
- **Data fault:** 2021-10-25 has single-digit trade counts for ~490 names. Rounds before trial 283 include that day; `good_trades()` in work/info/feat.py masks it.
- eta with controls (momentum, vol, |z|, range): 21d slope falls from +19 (t 3.9) to +5.7 bps (t 1.3); 5d +2.7 (t 2.0). Lag-126 placebo -0.7 (t -0.2).
- eta portfolio (ewm10): net 0.37, 2x -0.24, alpha t 1.4; top 300: net 0.52, 2x 0.24, alpha t 2.2. Below the gates.
- (c) events |z|>3 with high volume: no consistent drift for crowd or block events at 1-42 days. (Counts logged in trial 289 are wrong: they include empty cells. Means and t are not affected.)
- **Rival story (declared in section 2) holds:** on days when the median trade size jumps >0.25 log over its 21-day median
  (index rebalances, found from trade size alone, 51 days), today's move reverses 11.5 bps/sd next day (t -4.6), 22 bps in 5 days (t -2.8), more
  where blocks were larger (z x block t -2.3, -2.0). All stock-days at h=1: -0.2 bps.

## 5. The block-day model (written after trials 285-288, before the tests below)
Block volume = own part + common part. The common part is found from the panel alone:
x_t = log median trade size today - its median over the previous 21 days. A jump in x_t means most stocks printed blocks at once.
No private signal arrives in 700 stocks at once, so that flow is mandated (index funds at the closing auction, witching).
The other side is dealers and arbitrageurs who hold the inventory for a few days and are paid for it; index funds accept the
loss because they are judged on tracking error, not price. Impact with decay phi per day, forced flow f_i, impact k:
    E[r_i(t+1..t+h)] = -(1 - phi^h) k s_i f_i on days with x_t large;   ~0 when blocks are the stock's own business.
Sign of f_i is not seen; the day's residual move is its noisy proxy.
Predictions: (R1) dose: reversal grows with x_t. (R2) the same rule 5 sessions earlier or later gives ~0.
(R3) blocks print at the close, so the late part (close vs VWAP) reverses more than the rest of the day's move. (R4) most of it is over in ~5 days.
Risk: ~6.5 event days a year, so t-statistics rest on ~50 dates, not on 38,000 stock-days.
Main rule fixed now: score = -z, x_t > 0.25, rank weights, hold 5 sessions, trade at the open.

### 5.1 Results (304-309): the block-day book FAILS
Net 0.34 / gross 0.81 / 2x -0.14, alpha t 0.4; 17 bps net per event, t 1.0, 51% winners. R1 fails (slope -65 bps at x 0.25-0.45 but -14 above 0.45).
R2 fails: moved +5 sessions net 0.25, -5 sessions 0.01. R3 fails: late part -9 (t -1.1), rest of day -24 bps (t -1.8).
The next-day t of -4.6 is still unexplained; checked once more below at h=1.

## 6. One combined estimate (written before its test)
Linear Kyle filter: E[R] = b'X with X = {z, w, eta, late, z*w, z*eta, z*x+, block, 10-day mean of eta}, each ranked/z-scored by day.
b = trailing mean of daily cross-section slopes for the 5-day open-to-open return, 504 days, using only slopes whose 5 days are over (lag 6).
Score = forecast smoothed with a 5-day half-life. No tuning; variants only as flatness checks (window 252, half-life 10). Placebo: same fit in ETFs.
A pass needs the gates; my expectation is a fail after cost.

### 6.1 Results (310-342)
- **Next-day block effect, all stocks:** slope on event days -14.5 bps/sd (t -3.5); one session earlier or later -1; +/-5 sessions -0.5, -5.3 (none significant).
  Dose: ~0 below x 0.1, +9.5 (t 1.9) at 0.1-0.25, -13 at 0.25-0.45, -15 (t -3.2) above. So the *one-day* effect passes shift and roughly passes dose.
  Traded (10% tails, top 600, one day): gross 0.98, net 0.38, 2x -0.24, breakeven 10.7 bps, alpha t 0.9. Cost eats it.
- **Combined filter, first version (318, 319, 321, 323, 329): INVALID, my bug.** x_t is the same for all stocks on a day, so z*x was identical to z after
  daily scaling and the slopes exploded. Ignore those five numbers. Fixed by fitting a separate z slope on block days, after seeing the bad output.

## 7. Table of everything that matters (35 trials, 5 invalid)
| Idea | net / gross / 2x Sharpe | alpha t | halves (net) | Verdict |
|---|---|---|---|---|
| P1 crowd moves reverse, block moves continue (230-232) | slope t -0.6, -0.5, +0.1 | | | **No** |
| P2 rising fragmentation is overpricing (233-234) | wrong sign | | | **No** |
| Post hoc: high eta outperforms, all stocks (283) | 0.37 / 0.98 / -0.24 | 1.4 | 0.07, 0.57 | below gates |
| same, top 300 (284) | 0.52 / 0.81 / 0.24 | 2.2 | 0.55, 0.55 | below gates, most promising |
| same, top 300, slower smoothing (341) | 0.46 / 0.69 / 0.23 | 2.0 | 0.51, 0.47 | flat in smoothing |
| same, ETFs = placebo (342) | -0.18 / 0.50 / -0.87 | -0.8 | -0.40, 0.04 | net absent; gross 0.50 is not clean |
| (c) drift after volume events by who traded (289) | mixed signs | | | **No** |
| Block-day reversal, 5 sessions (304) | 0.34 / 0.81 / -0.14 | 0.4 | -0.09, 0.55 | **No**, fails shift |
| Block-day reversal, 1 session (317) | 0.38 / 0.98 / -0.24 | 0.9 | 0.36, 0.42 | real-looking, cost eats it |
| Combined filter, fixed (338) | 0.29 / 1.08 / -0.49 | 0.6 | -0.05, 0.52 | **No** |
| Combined filter, top 300 (339) | 0.38 / 0.75 / 0.01 | 1.0 | 0.20, 0.51 | **No** |
| Combined filter, ETFs = placebo (340) | -0.02 / 0.69 / -0.71 | -0.3 | -0.01, -0.02 | gross not clean |

**No finalist.** Why the central idea fails: r x eta carries nothing at any horizon, as the "trade size is dead" literature warned. What trade size does
identify is *index* flow, which is uninformed and whose reversal is mostly inside the round-trip cost by the next open.
Strongest case against the top-300 eta result: the sign is the opposite of what I predicted, the 21-day slope loses its significance once momentum, volatility
and move size are controlled (t 1.3; top 300 alone t 0.25), and it loads 0.37 on volume_shock, so it may be the known high-volume premium.

## 8. News plan (nothing run; files not downloaded)
Data rules
- Loader `load_news(dirname, end)` in one place; drop rows with created_at >= 16:00 New York on the last session of the data, so the exam audit can truncate it.
- A headline belongs to session t if created after 16:00 on t-1 and before 16:00 on t (13:00 on half days). Trade at the open of t+1.
- Drop headlines tagging > 5 symbols for firm signals (lists, market wraps); keep 2-5 for the network. Drop templates: headlines whose digit- and
  ticker-stripped text appears for > 20 symbols in the trailing 60 days ("shares are trading higher" describes the move already made).
- First output: headlines per year, per stock, share after the close, and coverage by rank. If coverage changes by > 2x between years, use own-rate measures only.
Measures (day t, stock i)
- Surprise A = (n - m)/sqrt(m + 0.5), m = own mean daily count over the previous 60 sessions.
- Novelty v = 1 - max cosine between today's headlines and the stock's last 60 days, TF-IDF with idf from trailing data only.
- News move: n_i = 1 if any kept headline, r split into r*n*v (new), r*n*(1-v) (stale), r*(1-n) (none).
Tests, in order, 12 trials at most
 1. FM at h = 1, 5, 21 on r_new, r_stale, r_none, A, controls |z|, w, sig, r21. Predict r_new > 0, r_none < 0, r_stale lowest. (3 trials)
 2. Placebo: the news calendar of the same stock 252 sessions earlier: new minus none ~0. (1)
 3. Only if r_new - r_none has t > 2.5 in FM and one sign in both halves: book = -z on no-news moves, +z on new-news moves, 5-day half-life; top 600; 10% tails. (3)
 4. The same with block days (x_t > 0.25) removed from the no-news leg: they are the one identified uninformed flow. (1)
 5. Network: edge weight = trailing 126-day co-mentions / sqrt(count_i count_j), known at t-1; signal = neighbours' r_new minus own r, controlling for industry-like
    correlation (trailing 126-day return correlation neighbours). Predict > 0 at h = 1 to 5; placebo = same graph with permuted names. (3)
 6. Spare (1).
Kill rule: if step 1 fails, stop; do not look for a subset in which it works.

## 9. Next steps
1. Block days with half-hour bars: the closing print itself is the shock. Test whether fading it at the next open's first bars or in after-hours marks pays more than 10.7 bps.
   Dates are known in advance (index calendars), so an order at the close of the event day is possible in principle; the lab cannot express it now.
2. The news plan above.
3. Do not run more variants of eta on 2016-2023.
