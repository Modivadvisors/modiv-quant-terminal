# letf_close: leveraged-ETF pressure inside the day, with a natural experiment

**Sections 1-6 were written on 23 Dec 2026, before any run on market data.** That session had no access to GitHub Actions, so nothing here has been
tested on real data. The code was only checked on made-up data. Continues `flows.md` M3 and open thread 1 of `LOG.md`.

## 1. Who must trade
A fund with leverage L and assets A must trade A(L^2 - L)r near the close after a day return r. Bull and bear funds trade the SAME way: up days
force buying, down days selling. The other side is dealers and arbitrageurs, who want a discount for holding it overnight.

## 2. Two things the earlier work missed
1. **Wrong leverage after March 2020.** `work/flows/m3base.py` holds NUGT, DUST, JNUG, JDST, ERX, ERY, GUSH, DRIP and BRZU at 3x throughout. The issuer cut
   them (and RUSL) to 2x after the close of 2020-03-31. So L^2-L fell from 6 to 2 (bull) and from 12 to 6 (bear): the old flow proxy is 2 to 3 times too
   large there from April 2020 on. It affects the M3 trials only; their verdict (costs win) is not reopened by this.
2. **The cut is a natural experiment.** The same date changes forced demand per dollar of assets by -50% to -67% in GDX, GDXJ, XLE, XOP and EWZ and by nothing
   in SMH, XBI, XLF, IWM, QQQ, XLK, FXI, EEM, TLT, KRE and SPY. If forced flow causes the late move, the late-day slope must fall in the first group relative
   to the second. A story about news or attention doesn't predict that.
   Weakness: the issuer cut leverage BECAUSE these markets were wild, and assets moved too. So March-June 2020 is left out, and this is support, not proof.

## 3. Model
r = return from the previous close to 15:00. K = sum_f (L_f^2 - L_f) A_f / ADV_u, with A_f proxied by the fund's median dollar volume known the evening before.
f = K r. By eq. (1) of `flows.md`, with impact kappa and overnight survival phi:
    15:30 to close:      y1 = a_i r + b1 f + e,   b1 > 0        (flow still to come)
    close to next open:  y2 = c_i r + b2 f + e,   b2 < 0        (flow finished; the overnight part of the decay)
Each ETF has its own slope a_i, so b is read only from changes of K over time in the same ETF, not from "gold miners are different from the S&P".
M3 found the reversal mostly gone from the next open on. If the pressure exists, it must therefore revert overnight, and nobody here has tested that leg.

**Size expected.** The Fed study (Tuzun 2013, abstract/search extract only) has 6.9 bps per 1% index move in an average large stock. Later work (Ivanov and
Lenkey 2018, abstract only) finds nothing economically significant once investor flows, which run the other way, are counted. Round trips cost 4 bps in SPY,
IWM, EEM, TLT and 10 in the others. **My forecast: b1 is positive but small, and only the largest events could beat 10 bps. A "no" is more likely than a "yes".**

## 4. Fixed design (`work/daily/20261223_letf_close.py`)
- Half-hour bars, 2016-2023. Signal from bars complete by 15:00; entry at the 15:30 open; exit at the 16:00 close. Shortened sessions are dropped.
- Returns are divided by the ETF's 63-day volatility known the evening before; errors are clustered by date.
- Placebos: (P1) the same regression at midday (return to 11:30, move 12:00-12:30), where no fund rebalances; (P2) the same trade in ETFs with no large
  leveraged fund (XLP XLI XLU XLV EWJ HYG LQD).

| Step | Pass if |
|---|---|
| D1 late slope | b1 > 0 with t > 2.5, and larger than the midday placebo's b |
| D2 overnight slope | b2 < 0 with t < -2 |
| D3 natural experiment | the late slope falls more in the cut group than in the others, t < -1.65 (one-sided) |

**If D1 fails, stop: no trading rule is run and thread 1 is closed.** D2 and D3 can't rescue it.

## 5. Trading rules, run only if D1 passes
- A: at 15:30, trade with r when |r| > 1.5 daily sigma and K is above its own expanding median; out at the close.
- B: only if D2 also passes: at the close, trade against r on the same events; out at the next open.
- Weights: 25% per long, 5% per short (the engine's caps), gross scaled to 100% at most. The short cap makes A mostly an up-day trade and B a down-day trade.
- Flatness: 1.0 and 2.0 sigma are reported beside 1.5 and can't be picked instead. Usual gates().

## 6. What the numbers can't show
- The engine can't use closing-auction orders on the paper account, and exits at its last run (15:52), not at 16:00. If A passes, redo it with 15-minute bars.
- Dollar volume stands in for assets; heavy trading without assets inflates K. True assets would be better.
- The ETF's own dollar volume understates real liquidity (futures, the underlying shares), but only the changes within one ETF are used.
- `clock.md` I4 already looked at last-hour returns of several of these ETFs, so this sample is not fresh. The exam is the only clean test.

## 7. Sources
Barbon et al. https://papers.ssrn.com/abstract=3925725 ; Tuzun https://www.federalreserve.gov/pubs/feds/2013/201348/ ; Ivanov, Lenkey
https://ideas.repec.org/a/eee/finmar/v41y2018icp36-56.html ; Baltussen et al. https://repub.eur.nl/pub/131621 ; the leverage cut:
https://www.etftrends.com/leveraged-inverse-channel/direxion-expedites-change-in-investment-objectives-strategies-10-etfs/ .
All read as abstracts or search extracts, not in full.

## 8. Check of the code on made-up data (no market data, so no trials)
- Planted flow effect (0.05 of the move, half reverting overnight): D1 b 0.045, t 8.9; midday placebo t 0.4; D3 t -5.4. D2 only t -1.8: overnight noise is larger, so a
  real reversal of that size could be missed.
- Sixty worlds with late momentum from news but no flow effect: D1 above 2.5 in 0%, D2 below -2 not counted (below -1.65 in 8%), D3 below -1.65 in 3%.
- The error of b was about 0.005 there, so D1 can see roughly 1.3 bps per 1% move. Paying 10 bps on a 2.25% move takes about 4.4. **D1 can therefore pass while the
  trade still loses money**: in the planted world rule A had net Sharpe 0.28 at 5 bps a side. Real data has fatter tails and shared shocks, so expect less precision.

## Result (trials 405-408, 25 Dec 2026): closed
D1 late slope -0.0054 (t -1.65; the mark was above 0 with t > 2.5): **fail**, with the wrong sign. Midday placebo t -0.5. D2 overnight t -1.5: fail. D3 leverage cut t 0.5: fail. No trading rule was run.
