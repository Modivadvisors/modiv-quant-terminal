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
(none yet)
