"""M3 (leveraged-ETF stack), M4 (equal-weight reset), M5 (tax loss), M6 (cash-raising footprint), with placebos."""
from fl import *
d = load(); idx = d.close.index; R = d.ret
LETF = {"SPY": {"SPXL": 3, "UPRO": 3, "SSO": 2, "SPXS": -3, "SPXU": -3, "SDS": -2, "SH": -1},
        "QQQ": {"TQQQ": 3, "QLD": 2, "SQQQ": -3, "QID": -2, "PSQ": -1}, "IWM": {"TNA": 3, "UWM": 2, "TZA": -3, "TWM": -2, "RWM": -1},
        "SMH": {"SOXL": 3, "SOXS": -3, "USD": 2}, "XBI": {"LABU": 3, "LABD": -3}, "XLF": {"FAS": 3, "FAZ": -3}, "XLE": {"ERX": 3, "ERY": -3},
        "XOP": {"GUSH": 3, "DRIP": -3}, "GDX": {"NUGT": 3, "DUST": -3}, "GDXJ": {"JNUG": 3, "JDST": -3}, "EEM": {"EDC": 3, "EDZ": -3},
        "FXI": {"YINN": 3, "YANG": -3}, "TLT": {"TMF": 3, "TMV": -3, "TBT": -2, "UBT": 2}, "XLK": {"TECL": 3, "TECS": -3},
        "USO": {"UCO": 2, "SCO": -2}, "UNG": {"BOIL": 2, "KOLD": -2}, "SLV": {"AGQ": 2, "ZSL": -2}, "KRE": {"DPST": 3}, "EWZ": {"BRZU": 3}}
adv = d.adv.ffill(limit=5)
def stack(u, fs):
    k = sum((L * L - L) * adv[f].fillna(0) for f, L in fs.items() if f in adv)  # AUM proxy ~ slow median dollar volume
    return k / adv[u]
K = pd.DataFrame({u: stack(u, fs) for u, fs in LETF.items() if u in adv})
print("LETF rebalancing $ per 1% move / underlying ADV, median by year (x AUM/ADV ratio)\n", K.groupby(K.index.year).median().round(2).T)
vol = R.rolling(63, min_periods=40).std()
U = list(K.columns); inv = lambda s: s.div(s.abs().sum(axis=1), axis=0).fillna(0)
def xs(sig, names):
    s = (sig / vol[names]).where(d.member[names]); s = s.sub(s.mean(axis=1), axis=0); w = blank(d); w[names] = inv(s); return w
H3 = "Leveraged-ETF rebalancing pushes the underlying at the close of t; it reverts from t+1, in proportion to stack x return"
test("M3-letf-stack-reversal", xs(-(K * R[U]), U), d, "flows", H3)
PL = [s for s in "XLP XLU XLI XLB XLY EWJ EWG EWU EWY EWT EWC EWA XRT XME IYT ITB".split() if s in R]
test("M3-placebo-no-letf", xs(-R[PL], PL), d, "flows", "placebo: same reversal in ETFs without large leveraged funds")
test("M3-control-return-only", xs(-R[U], U), d, "flows", "control: same names, return without the stack scaling")

st = d.stocks; cum = lambda g: np.log1p(R.fillna(0)).groupby(g).cumsum()
cf = cal_frame(idx); tf = cf["third_fri"]; qm = idx.month.isin([3, 6, 9, 12])
# reset at the last quarterly third Friday (or the Thursday before a Friday holiday); next event from the public calendar
cc = cal_frame(CAL); ev = pd.Series(cc["third_fri"].to_numpy() & CAL.month.isin([3, 6, 9, 12]), CAL); evm = pd.Series(cc["third_fri"].to_numpy() & ~CAL.month.isin([3, 6, 9, 12]), CAL)
def to_next(e):  # sessions until the next event, counted on the public calendar
    n = np.arange(len(CAL)); nx = pd.Series(np.where(e, n, np.nan), CAL).bfill(); return (nx - n).reindex(idx, method="ffill")
def ew_w(e, lo, hi, mask, sign=1.0):
    reset = ev.reindex(idx).fillna(False).shift(1, fill_value=False).cumsum()
    f = -cum(reset) / d.adv.pow(0.5); h = to_next(e)         # square-root liquidity scaling
    on = (h - 2).between(lo, hi)                              # day t+2 is lo..hi sessions before the event
    return neutral(f, mask & on.to_numpy()[:, None], q=0.2)
top = st & (d.rank <= 500); out = st & (d.rank > 600)
H4 = "Equal-weight and capped index funds buy quarter losers and sell winners into the quarterly third Friday"
test("M4-eqweight-into-reset", ew_w(ev, 0, 4, top), d, "flows", H4, "close")
test("M4-placebo-other-months", ew_w(evm, 0, 4, top), d, "flows", "placebo: third Fridays without index resets", "close")
test("M4-placebo-outside-sp500", ew_w(ev, 0, 4, out), d, "flows", "placebo: ranks 600-1000", "close")

def foot(lo_form, hi_form, lo, hi, mask):
    """Residual return summed over sessions with `left` in the formation window; held over the sessions after it."""
    m = R.where(st).mean(axis=1); res = R.sub(m, axis=0); form = cf["left"].between(lo_form, hi_form).to_numpy()
    g = (pd.Series(form, idx) & ~pd.Series(form, idx).shift(1, fill_value=False)).cumsum()
    s = res.fillna(0).mul(form.astype(float), axis=0).groupby(g).cumsum()
    a = cal_ahead(idx, 2); on = a["left"].between(lo, hi).to_numpy()
    return neutral(-s / vol, mask & on[:, None], q=0.2)
liq = st & (d.rank <= 500)
H6 = "Stocks sold T-8..T-4 to raise month-end cash rebound over the last three sessions of the month"
test("M6-cash-footprint", foot(4, 8, 0, 2, liq), d, "flows", H6, "close")
test("M6-placebo-midmonth", foot(12, 16, 8, 10, liq), d, "flows", "placebo: same rule mid-month", "close")

ytd = cum(pd.Series(idx.year, idx)); a = cal_ahead(idx, 2)
def tax(month_sell, m_on, lo, hi):
    on = ((a["left"].between(lo, hi)) if m_on is None else m_on).to_numpy(); return neutral(-ytd.where(ytd < 0), st & on[:, None] & (idx.month == month_sell)[:, None], q=0.3)
