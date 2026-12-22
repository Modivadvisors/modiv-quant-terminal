src=open('i4.py').read(); exec(src[:src.index('go("I4-last')])
P=lambda c,k: lab.simulate(smooth(c.astype(float)/n,k).reindex(columns=E),d)
a,b=P(F["lasthour"]<-1,5),P(F["midday"]<-1,5); sp=d.ret["SPY"]; res={}
act=lambda s: s["exposure"].mean()
for nm,s in (("last",a),("mid",b)): res[nm]={"exposure":act(s),"bps_per_day_invested":float(s["net"].mean()/act(s)*1e4)}
diff=(a["net"]/act(a)-b["net"]/act(b)).iloc[260:]; res["diff_bps_day"]=float(diff.mean()*1e4); res["diff_t"]=float(nw(diff,10))
res["etf_buy_hold_bps_day"]=float(d.ret[E].mean(axis=1).mean()*1e4); print(res); desc("I4-paired-last-v-midday","is the last-hour bounce larger than the midday one, per unit invested",res,looks=1)
i=[k for k in range(1)]
