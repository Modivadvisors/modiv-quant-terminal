exec(open('step4.py').read().split('T("I-day')[0])
T("I2-hold10-v2tester", wt((zD<-1)&(zN>0),10), d, "rerun on the 11:15 tester")
T("I3-LS-v2tester", wt(((zD<-1)&(zN>0)).astype(float)-((zN<-1)&(zD>0)).astype(float),10), d, "rerun on the 11:15 tester")
src=open('step2.py').read(); exec(src[src.index('m = d.stocks'):src.index('E_ =')].replace("relay-A-top600-clean","relay-A-v2tester"))
