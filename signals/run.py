import numpy as np, pandas as pd, json, os, zlib, pickle, lightgbm as lgb, warnings, gc
from scipy import ndimage as ndi
from sklearn.metrics import roc_auc_score
from feat import Site
from model import seeds, al, plans, GROUPS
from train_lib import grp, CFG, mask_from, iou
warnings.filterwarnings('ignore')
keys=[k for k in al.index if k in plans and all(os.path.exists(f'aef/{k}_{y}.npy') for y in (2017,2021,2025)) and os.path.exists(f'ls/{k}.npy') and os.path.exists(f'osm/{k}.json')]
print('sites with all inputs',len(keys),flush=True)
def site(k):
    try: s=Site(plans[k],al.loc[k])
    except Exception as e: print('skip',k,repr(e)[:80]); return None
    return s if s.valid.mean()>=0.9 and s.ref.sum()>=4 else None
if not os.path.exists('train.pkl'):
    X=[];Y=[];names=None; rng=np.random.default_rng(0)
    for k in keys:
        if al.loc[k].split!='train': continue
        s=site(k)
        if s is None: continue
        for r,c,tag in seeds(s,al.loc[k]):
            if tag!='t': continue
            F,nm=s.features(r,c,GROUPS); names=names or nm
            if nm!=names: continue
            y=s.ref.ravel(); pos=np.where(y)[0]; neg=np.where(~y)[0]
            idx=np.r_[rng.choice(pos,min(len(pos),1500),replace=False),rng.choice(neg,min(len(neg),1500),replace=False)]
            X.append(F[idx]);Y.append(y[idx])
        del s; gc.collect()
    X=np.concatenate(X);Y=np.concatenate(Y); pickle.dump((X,Y,names),open('train.pkl','wb'))
X,Y,names=pickle.load(open('train.pkl','rb')); print('train px',X.shape,flush=True)
gr=np.array([grp(n) for n in names]); M={}
for cn,gs in CFG.items():
    cols=np.where(np.isin(gr,gs))[0]
    M[cn]=(cols,lgb.LGBMClassifier(n_estimators=300,learning_rate=0.05,num_leaves=31,colsample_bytree=0.5,min_child_samples=50,subsample=0.8,subsample_freq=1,verbose=-1,n_jobs=4).fit(X[:,cols],Y))
cols,m=M['all satellite']; imp=pd.Series(m.booster_.feature_importance('gain'),index=np.array(names)[cols]); imp/=imp.sum()
print('top gain:',imp.sort_values(ascending=False).head(14).round(3).to_dict()); print('gain by group:',imp.groupby(gr[cols]).sum().round(3).to_dict(),flush=True)
P={};meta={}
for k in keys:
    row=al.loc[k]; s=site(k)
    if s is None: continue
    for r,c,tag in seeds(s,row):
        if tag=='t': continue
        F,nm=s.features(r,c,GROUPS)
        if nm!=names: continue
        for cn,(cols,m) in M.items(): P[(cn,k,tag)]=(m.predict_proba(F[:,cols])[:,1].astype(np.float16),r,c)
    meta[k]=dict(W=s.W,ref=s.ref,ref_frac=s.ref_frac,split=row.split,kind=row.kind,pelican=row.pelican,ha=row.hectares,osm=s.osm['n'],nyears=s.nyears,pl=s.pl)
    del s; gc.collect()
pickle.dump(dict(P=P,meta=meta),open('pred.pkl','wb')); print('predicted',len(meta),flush=True)
res=[]
for cn in CFG:
    ks=[k for k in P if k[0]==cn]
    best=max(np.arange(0.2,0.85,0.05),key=lambda t: np.mean([iou(mask_from(P[k][0].astype(np.float32),meta[k[1]]['W'],P[k][1],P[k][2],t),meta[k[1]]['ref']) for k in ks if k[2]=='v']))
    for k in ks:
        mt=meta[k[1]]; p=P[k][0].astype(np.float32); mk=mask_from(p,mt['W'],P[k][1],P[k][2],best); y=mt['ref'].ravel()
        res.append(dict(cfg=cn,key=k[1],tag=k[2],split='val' if k[2]=='v' else mt['split'],kind=mt['kind'],iou=iou(mk,mt['ref']),auc=roc_auc_score(y,p) if 0<y.sum()<len(y) else np.nan,thr=best,pelican=mt['pelican'],ha=mt['ha'],ref_frac=mt['ref_frac'],area=mk.sum()/100))
R=pd.DataFrame(res); R.to_parquet('results.parquet')
A=R[R.tag.isin(['a','v'])]
print(A.groupby(['cfg','split'],sort=False).agg(n=('iou','size'),iou=('iou','mean'),auc=('auc','mean')).unstack(1).round(3).to_string())
