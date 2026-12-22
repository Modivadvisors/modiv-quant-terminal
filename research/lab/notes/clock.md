# clock: time-of-day clienteles
_Theory section written before the first test (22 Dec). Results are appended below it._

## 1. What is known (P = primary text/abstract read, S = search summary only; most publisher sites were blocked)
| Fact | Source |
|---|---|
| Overnight return predicts overnight (+) and intraday (-) for up to 60 months; authors say costs make it unattractive | Lou, Polk, Skouras 2019 JFE, https://personal.lse.ac.uk/polk/research/TugOfWar.pdf (S) |
| Frequent "up overnight, down by day" predicts higher returns next month (daytime arbitrageurs over-correct); no net effect in China | Akbas, Boehmer, Jiang, Koch 2022 JFE, https://econpapers.repec.org/RePEc:eee:jfinec:v:145:y:2022:i:3:p:850-875 (S) |
| Same-half-hour continuation at multiples of one day, 40 days; other lags reverse within an hour | Heston, Korajczyk, Sadka 2010 JF, https://arxiv.org/abs/1005.3535 (P) |
| Reversal and momentum come from past INTRADAY returns, not overnight | Barardehi, Bogousslavsky, Muravyev, https://jacobslevycenter.wharton.upenn.edu/wp-content/uploads/2022/09/Bogousslavsky.pdf (S); Miwa 2019 (S) |
| Last-half-hour cross-sectional reversal, about 3.5 bps/day gross | Baltussen, Da, Soebhag, https://www3.nd.edu/~zda/EOD.pdf (S) |
| Closing-auction deviations revert almost fully overnight | Bogousslavsky, Muravyev 2023 JFM, https://ideas.repec.org/a/eee/finmar/v66y2023ics1386418123000502.html (S) |
| Mispricing trades earn by day and lose at the close/overnight (carry cost) | Bogousslavsky 2021 JFE, https://ideas.repec.org/a/eee/jfinec/v141y2021i1p172-194.html (S) |
| News topics explain part of the night/day gap and its continuation | Glasserman et al. 2025, https://arxiv.org/abs/2507.04481 (P) |
| State-space efficient price + inventory pressure, half-life 0.92 day | Hendershott, Menkveld 2014 JFE, https://faculty.haas.berkeley.edu/hender/price_pressures.pdf (S) |
| Low-turnover months reverse, high-turnover months continue | Medhat, Schmeling 2022, https://repec.cepr.org/repec/cpr/ceprdp/DP15857.pdf (S) |

**What is added here.** The literature uses ONE pressure (Hendershott-Menkveld) or reports slot-by-slot sorts. We use several
pressures with a home slot and their own decay, filter them jointly, and trade only the forecast of the *multi-day
close-to-close* return, i.e. what is left after the clienteles have cancelled each other out.

## 2. Models
Everything is on returns in excess of the cross-sectional mean. Slots s: N = close to open, D = open to close (half-hour data
splits D into O first half hour, M midday, L last half hour; and N into after-hours, dark, pre-market).

### A. Relay (state space)
    p_t,s = m_t,s + sum_k x^k_t,s            observed = efficient + clientele pressures
    m_t,s = m_t,s-1 + w_t,s                  news
    x^k   = phi_k x^k(-1 day) + f^k_t        pushed only in the home slot of k, decays through the others
    f^k_t = rho_k f^k_t-1 + e^k_t            parent orders are split over days (Heston et al.)
Forecast over H days: E[r(H)] = sum_k { -(1-phi_k^H) x^k + f^k * sum_{h=1..H} rho_k^h * phi_k^(H-h) }.
A slot return is news + own flow - decay of the others, so its reduced form is a kernel per slot:
    E[r(H)] = sum_s sum_j K_s(j) r_s,t-j ,  K_s = mix of exponentials
estimated as walk-forward pooled ridge on EWMAs of slot returns (half-lives 1, 5, 21 days). Slots differ in the share of
news variance q_s = var(w_s)/var(r_s): news arrives at night, so q_N > q_D.
- A1: K_D(short) < 0 and more negative than K_N(short). Size: tens of bps per week between extreme quintiles.
- A2: same-slot continuation, cross-slot reversal, largely cancelling close to close.
- A3 placebo: swap the N/D labels at random per stock-day. Any gain over plain reversal must vanish.
- A4 placebo: ETFs. Pressure on a basket is arbitraged, so the disagreement must predict nothing.

### B. Untested move (volume clock)
In Kyle terms r = lambda*flow + news. A move with volume V far below normal was not contested: few holders had the
chance to trade against it. With v = log(V / usual V for that stock and clock slot), posterior news share is q(v) = q0 + b v, b > 0.
    U_t = - sum_j delta^j r_D,t-j * g(-v_t-j)     (g increasing; expect reversal)
- B1: reversal of low-v moves > reversal of high-v moves. B2: the VWAP-close distance adds to it (price ended away from where
  volume traded). B3 placebo: v taken from a random other stock must give no difference.

### C. Programme exhaustion (half-hour data)
A split parent order leaves a clock signature: C_t = mean over last 5 days of same-half-hour autocovariance of returns.
While the signature lives, f > 0 (continue); when it dies, x decays unopposed (reverse the accumulated move).
- C1: E[r(5)] rises in C*sign(R5). C2 placebo: signature measured at shifted half-hours (lag of 1 day + 1 bar) must give nothing.

### D. Closing pressure
The last-half-hour move is price-insensitive (index, MOC) flow: x^L with a fast decay. Expect overnight/next-day reversal of the
r_L not matched by the rest of the day. Needs large moves to pay 10 bps round trip.

**Who loses:** A/B/C impatient daytime buyers paying for immediacy; D passive funds obliged to trade the close.
**Main risk to all:** this is short-term reversal in disguise; the lab's reversal factors must not span it.
**Execution limits:** shorts <= 30%, so finalists run 30% long / 30% short, not 50/50.

## 3. Results
