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
vol = R.rolling(63, min_periods=40).std()
U = list(K.columns); inv = lambda s: s.div(s.abs().sum(axis=1), axis=0).fillna(0)
def xs(sig, names):
    s = (sig / vol[names]).where(d.member[names]); s = s.sub(s.mean(axis=1), axis=0); w = blank(d); w[names] = inv(s); return w
H3 = "Leveraged-ETF rebalancing pushes the underlying at the close of t; it reverts from t+1, in proportion to stack x return"
PL = [s for s in "XLP XLU XLI XLB XLY EWJ EWG EWU EWY EWT EWC EWA XRT XME IYT ITB".split() if s in R]

st = d.stocks; cum = lambda g: np.log1p(R.fillna(0)).groupby(g).cumsum()
