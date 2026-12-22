import sleeves as S; from sleeves import *; from lab import load, summarize
d = load(); want = {"eta": .52, "block_day": .38, "scarce_reversal": .32, "learned": .57}
sh = lambda w, ex="open": (lambda s: round(sharpe(s["net"][s["exposure"].gt(0).cummax()]), 2))(simulate(w, d, ex))
for k, v in want.items(): print(k, sh(pd.read_parquet(f"dev_{k}.parquet")), "logged", v)
o = S.cal_ahead; S.cal_ahead = lambda i, n: o(i, 2)   # the logged versions: same sessions, traded at the close
print("month_end_stocks", sh(month_end_stocks(d, 0), "close"), "logged 0.63 | month_end_policy", sh(month_end_policy(d.ret), "close"), "logged 0.33")
