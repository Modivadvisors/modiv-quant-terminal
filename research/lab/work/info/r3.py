from feat import *
d=load(); eta,w,b,sig=eta_frame(d); m=d.stocks
E=eta.where(m); 
ats=(d.volume/d.trades).where(m)
med=np.log(ats.median(axis=1)); x=med-med.rolling(21,center=True).median()
print("days with odd cross-section median trade size\n", x[x.abs()>.25].round(2).to_string())
sd=E.std(axis=1); print("days with largest eta dispersion\n", sd.nlargest(15).round(2).to_string()); print("median disp",sd.median())
o=E.loc['2021-09-25':'2021-11-05']; print(o.quantile([.01,.05,.25,.5,.75,.95,.99],axis=1).T.round(2).to_string())
s=o.min().nsmallest(5).index
print(pd.concat({k:pd.DataFrame({'v':d.volume[k],'n':d.trades[k],'c':d.close[k]}) for k in s[:2]},axis=1).loc['2021-09-28':'2021-10-29'].to_string())
print("trades==0/nan share in members by year", (d.trades.isna()|(d.trades<=0)).where(m).stack().groupby(level=0).mean().groupby(lambda t:t.year).mean().round(4).to_dict())
nn=np.log(d.trades.where(d.trades>0)); j=(nn-nn.rolling(11,center=True).median()).where(m); bad=(j<-1.5).sum(axis=1); print("days with many names of trade count <22% of local median\n",bad.nlargest(12).to_string())
