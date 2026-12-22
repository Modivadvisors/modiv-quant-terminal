exec(open('step4.py').read().split('T("I-day')[0])
h="disagreement: sold by day (z<-1) while bought at night (z>0): forced day flow against willing night buyers, bounces in 5 days"
a=T("I2-disagreement", wt((zD<-1)&(zN>0)), d, h)
b=T("I2-placebo-mirror", wt((zN<-1)&(zD>0)), d, "mirror placebo: sold at night, bought by day; no bounce expected")
for k in (3,10): T(f"I2-disagreement-hold{k}", wt((zD<-1)&(zN>0),k), d, "flatness of the holding period")
