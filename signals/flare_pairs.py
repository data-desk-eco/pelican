import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, cross_val_predict
df=pd.read_parquet('srcdet.parquet'); src=pd.read_parquet('src.parquet'); tiles=pd.read_parquet('tiles.parquet').set_index('tile').nd
src=src[src.n>=8].reset_index(drop=True)
dates={s:set(g.date) for s,g in df.groupby('src')}
lat=src.lat.values; lon=src.lon.values
rows=[]
for i in range(len(src)):
    dy=(lat-lat[i])*111320; dx=(lon-lon[i])*111320*np.cos(np.radians(lat[i])); d=np.hypot(dx,dy)
    for j in np.where((d<1500)&(d>=60)&(np.arange(len(src))>i))[0]:
        A,B=dates[src.src[i]],dates[src.src[j]]; N=max(tiles.get(src.tile[i],0),len(A|B)+1)
        na,nb,nab=len(A),len(B),len(A&B)
        rows.append((src.sid[i],src.sid[j],src.kind[i],src.kind[j],d[j],na,nb,nab,N))
p=pd.DataFrame(rows,columns='sa sb ka kb d na nb nab N'.split()); p['same']=p.sa==p.sb
pa,pb,pab=p.na/p.N,p.nb/p.N,p.nab/p.N
p['phi']=(pab-pa*pb)/np.sqrt(pa*(1-pa)*pb*(1-pb)); p['jac']=p.nab/(p.na+p.nb-p.nab); p['ovl']=p.nab/np.minimum(p.na,p.nb)
p.to_parquet('srcpairs.parquet')
def rep(d,name):
    print(f"\n{name}: pairs={len(d)} same={d.same.sum()} diff={(~d.same).sum()} sites={pd.concat([d.sa,d.sb]).nunique()}")
    if d.same.nunique()<2: return
    for f,s in [('d',-1),('jac',1),('phi',1),('ovl',1)]: print(f"  AUC {f}: {roc_auc_score(d.same, s*d[f]):.3f}")
    X=np.c_[np.log(d.d),d.phi,d.jac,d.ovl]; g=d[['sa','sb']].min(axis=1).astype('category').cat.codes
    for cols,nm in [([0],'dist'),([1,2,3],'coact'),([0,1,2,3],'dist+coact')]:
        pr=cross_val_predict(LogisticRegression(max_iter=500,class_weight='balanced'),X[:,cols],d.same,groups=g,cv=GroupKFold(5),method='predict_proba')[:,1]
        print(f"  CV AUC {nm}: {roc_auc_score(d.same,pr):.3f}")
    print(d.groupby('same')[['d','phi','jac','ovl']].median().round(3).to_string())
rep(p,'all source pairs 60-1500 m')
for lo,hi in [(60,200),(200,500),(500,1000),(1000,1500)]: rep(p[(p.d>=lo)&(p.d<hi)],f'{lo}-{hi} m')
# per-site-balanced: weight so big sites don't dominate
w=p.copy(); print('\nsame pairs by kind:', w[w.same].ka.value_counts().head(8).to_dict()); print('diff pairs by kinds:', (w[~w.same].ka+'|'+w[~w.same].kb).value_counts().head(8).to_dict())
