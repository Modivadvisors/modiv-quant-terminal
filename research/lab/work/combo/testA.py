"""Test A: one run of the frozen mix on development data, plus the diagnostics promised in notes/combination.md."""
import itertools, json; from sleeves import *; from lab import load, test, gates, summarize
d = load(); K = ["month_end_stocks", "month_end_policy", "eta", "block_day", "scarce_reversal", "learned"]
S = {k: pd.read_parquet(f"dev_{k}.parquet") for k in K}
s = simulate(S["learned"], d); s = s[s["exposure"].gt(0).cummax()]; print("learned gross", round(sharpe(s["gross"]), 2), "(logged 1.23)")
w = blend(S, d); w.astype("float32").to_parquet("dev_mix.parquet")
r = test("combination-six-sleeves", w, d, "head", "pre-registered in notes/combination.md: six frozen weak signals, equal risk, trades netted")
print("GATES FAILED:", gates(r), "| betas", r["betas"], "| exposure", round(r["exposure"], 2), "short max", round(float(w.clip(upper=0).sum(axis=1).min()), 2), "vol", round(r["vol_ann"], 4), "alpha ann", round(r["alpha_ann"], 4))
from quant_dsr import dsr; print("DSR", dsr(r))
one = {k: simulate(blend({k: S[k]}, d), d) for k in K}   # each sleeve as sized in the mix, traded alone
G, N = (pd.DataFrame({k: one[k][c] for k in K}) for c in ("gross", "net")); on = r["series"].index[r["series"]["exposure"].gt(0).cummax()]
G, N = G.loc[on], N.loc[on]
print("alone (net, gross):", {k: (round(sharpe(N[k]), 2), round(sharpe(G[k]), 2)) for k in K}); print(N.corr().round(2).to_string())
print("mean corr", round(float(N.corr().to_numpy()[np.triu_indices(6, 1)].mean()), 3), "| cost alone", round(float((G - N).sum().sum()), 4), "cost in the mix", round(float(r["series"]["cost"].sum()), 4))
print("leave one out:", {k: round(sharpe((lambda q: q["net"].loc[on])(simulate(blend({j: S[j] for j in K if j != k}, d), d))), 2) for k in K})
c = (G - N).sum(axis=1) * r["series"]["cost"].sum() / (G - N).sum().sum()
f = sorted(((round(sharpe((G * list(x)).sum(axis=1) - c), 2), x) for x in itertools.product((1, -1), repeat=6)), reverse=True)
print("sign flips: rank of the true mix", [i for i, q in enumerate(f) if q[1] == (1,) * 6][0] + 1, "of 64; best five", f[:5])
x = r["series"]["net"].loc[on]; rng = np.random.default_rng(1); b = [sharpe(pd.Series(np.concatenate([x.to_numpy()[i:i + 21] for i in rng.integers(0, len(x) - 21, len(x) // 21)]))) for _ in range(2000)]
print("bootstrap Sharpe 5/50/95%", np.quantile(b, [.05, .5, .95]).round(2), "| without the best 10 days", round(sharpe(x.drop(x.nlargest(10).index)), 2), "| 2020 removed", round(sharpe(x[x.index.year != 2020]), 2))
