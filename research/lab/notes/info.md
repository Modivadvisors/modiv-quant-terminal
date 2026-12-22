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
