import numpy as np, pandas as pd, json, os, sys, zlib, pickle, lightgbm as lgb
from scipy import ndimage as ndi
from feat import Site, rc
al=pd.read_parquet('sitelist.parquet').set_index('key'); plans={p['key']:p for p in json.load(open('plans.json'))}
GROUPS=['geo','aef','aefraw','aefchg','ls','osm']
def seeds(s,row):
    W=s.W; out=[]
    if row.split=='train' and zlib.crc32(s.key.encode())%4==0:
        rr,cc=np.where(s.ref[2:-2,2:-2])
        if len(rr)==0: return []
        i=zlib.crc32(s.key.encode())%len(rr); return [(rr[i]+2,cc[i]+2,'v')]
    if row.split=='train':
        rng=np.random.default_rng(zlib.crc32(s.key.encode())); rr,cc=np.where(s.ref[2:-2,2:-2])
        if len(rr)==0: return []
        for i in rng.choice(len(rr),min(3,len(rr)),replace=False): out.append((rr[i]+2,cc[i]+2,'t'))
    else:
        out.append((W//2,W//2,'a'))
        if row.split=='framing':
            r,c=rc(s.pl,row.plat2,row.plon2)
            if s.seed_ok(r,c): out.append((r,c,'b'))
    return out
def build():
    S={}
    for key,row in al.iterrows():
        pl=plans.get(key)
        if pl is None or not all(os.path.exists(f'aef/{key}_{y}.npy') for y in (2017,2021,2025)) or not os.path.exists(f'ls/{key}.npy'): continue
        try: s=Site(pl,row)
        except Exception as e: print('skip',key,repr(e)[:100]); continue
        if s.valid.mean()<0.9 or s.ref.sum()<4: continue
        S[key]=s
    return S
def _unused(): pass
if __name__=='__main__':
    S=build(); print('sites',len(S), pd.Series([al.loc[k].split for k in S]).value_counts().to_dict(), 'osm', sum(s.osm is not None for s in S.values()), flush=True)
    X=[];Y=[];G=[];names=None; rng=np.random.default_rng(0); test={}
    for key,s in S.items():
        row=al.loc[key]
        for r,c,tag in seeds(s,row):
            F,nm=s.features(r,c,GROUPS)
            if names is None: names=nm
            if nm!=names: print('feature mismatch',key,len(nm)); continue
            y=s.ref.ravel()
            if tag=='t':
                n=len(y); k=min(n,3000); pos=np.where(y)[0]; neg=np.where(~y)[0]
                idx=np.r_[rng.choice(pos,min(len(pos),k//2),replace=False),rng.choice(neg,min(len(neg),k//2),replace=False)]
                X.append(F[idx]);Y.append(y[idx]);G+= [key]*len(idx)
            else: test[(key,tag)]=(F.astype(np.float16),r,c)
    X=np.concatenate(X);Y=np.concatenate(Y);G=np.array(G)
    meta={k:dict(W=s.W,ref=s.ref,ref_frac=s.ref_frac,split=al.loc[k].split,kind=al.loc[k].kind,pelican=al.loc[k].pelican,ha=al.loc[k].hectares,osm=s.osm['n'] if s.osm else None,nyears=getattr(s,'nyears',0)) for k,s in S.items()}
    pickle.dump(dict(X=X,Y=Y,G=G,names=names,test=test,meta=meta),open('data.pkl','wb'),protocol=4)
    print('train px',X.shape,'test seeds',len(test),'features',len(names))
