import numpy as np, pandas as pd, json, glob, os, pickle, warnings
from scipy import ndimage as ndi
from sklearn.metrics import roc_auc_score
from feat import geom, rc
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from rasterio.features import rasterize
warnings.filterwarnings('ignore')
plans={p['key']:p for p in json.load(open('plans.json'))}; al=pd.read_parquet('sitelist.parquet').set_index('key')
def fill(a):  # a[T,N] with NaN -> temporal interpolation
    return np.nan_to_num(pd.DataFrame(a).interpolate(limit_direction='both').to_numpy(np.float32))
def corr_to(a,ref):  # a[T,N], ref[T]
    ac=a-a.mean(0); rc_=ref-ref.mean(); return (ac*rc_[:,None]).sum(0)/(np.sqrt((ac**2).sum(0)*(rc_**2).sum())+1e-9)
def analyse(key,K=4):
    z=np.load(f's2/{key}.npz'); A=z['a']; T,_,W,_=A.shape; pl=plans[key]; row=al.loc[key]
    Wg,tr,t=geom(pl); g=stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(row.wkt)); ref=rasterize([g],out_shape=(W,W),transform=tr).astype(bool)
    red,nir,sw=[A[:,i].astype(np.float32)/1e4 for i in range(3)]; scl=A[:,3]
    bad=np.isin(scl,[0,1,3,8,9,10])|(red==0)
    keep=bad.reshape(T,-1).mean(1)<0.2; red,nir,sw,bad=red[keep],nir[keep],sw[keep],bad[keep]; T=keep.sum()
    S={'ndvi':(nir-red)/(nir+red+1e-4),'br':(red+nir+sw)/3,'ndbi':(sw-nir)/(sw+nir+1e-4)}
    r,c=W//2,W//2; rr,cc=np.mgrid[0:W,0:W]; dist=np.hypot(rr-r,cc-c).ravel()
    seedidx=np.ravel_multi_index(np.mgrid[r-1:r+2,c-1:c+2].reshape(2,-1),(W,W))
    out={'dist':-dist}; raw=0;res=0;syn=0
    for k,a in S.items():
        a=a.copy(); a[bad]=np.nan; a=fill(a.reshape(T,-1))
        raw=raw+corr_to(a,a[:,seedidx].mean(1))
        a=a-np.median(a,1,keepdims=True); a=a-a.mean(0)
        U,s,Vt=np.linalg.svd(a,full_matrices=False); a=a-(U[:,:K]*s[:K])@Vt[:K]     # strip common factors
        res=res+corr_to(a,a[:,seedidx].mean(1))
        d=np.diff(a,axis=0); mad=np.median(np.abs(d),0)+1e-4; e=np.clip(np.abs(d)/mad,0,8)   # event strength, sign-free
        e=e-np.median(e,1,keepdims=True)                                                   # remove scene-wide events
        syn=syn+corr_to(e,e[:,seedidx].mean(1))
    out['raw corr']=raw; out['residual corr']=res; out['event sync']=syn
    # one round of propagation: re-seed from the 30 most synchronous pixels within 150 m
    for nm in ('residual corr','event sync'):
        v=out[nm].copy(); v[dist>15]=-9; top=np.argsort(v)[-30:]
        tot=0
        for k,a in S.items():
            a=a.copy(); a[bad]=np.nan; a=fill(a.reshape(T,-1)); a=a-np.median(a,1,keepdims=True); a=a-a.mean(0)
            U,s,Vt=np.linalg.svd(a,full_matrices=False); a=a-(U[:,:K]*s[:K])@Vt[:K]
            if nm=='event sync':
                d=np.diff(a,axis=0); a=np.clip(np.abs(d)/(np.median(np.abs(d),0)+1e-4),0,8); a=a-np.median(a,1,keepdims=True)
            tot=tot+corr_to(a,a[:,top].mean(1))
        out[nm+' (propagated)']=tot
    for nm in list(out):
        if nm!='dist': out[nm+' smoothed']=ndi.gaussian_filter(out[nm].reshape(W,W),1.5).ravel()
    y=ref.ravel(); near=dist<=min(W//2, max(15, 3*np.sqrt(y.sum()/np.pi)))   # also score within 3 site-radii: the hard, local question
    def strat(v):   # AUC among pixels at the same distance from the seed, so distance itself cannot help
        b=np.digitize(dist,np.arange(0,dist[near].max()+3,3)); a=[];w=[]
        for i in np.unique(b[near]):
            m=near&(b==i)
            if 5<y[m].sum()<m.sum()-5: a.append(roc_auc_score(y[m],v[m])); w.append(m.sum())
        return np.average(a,weights=w) if a else np.nan
    sc={nm:(roc_auc_score(y,v), roc_auc_score(y[near],v[near]) if 0<y[near].sum()<near.sum() else np.nan, strat(v)) for nm,v in out.items()}
    return sc,out,ref,T
if __name__=='__main__':
    rows=[];maps={}
    for f in sorted(glob.glob('s2/*.npz')):
        key=os.path.basename(f)[:-4]
        try: sc,out,ref,T=analyse(key)
        except Exception as e: print('skip',key,repr(e)[:80]); continue
        for nm,(a,b,c) in sc.items(): rows.append(dict(key=key,kind=al.loc[key].kind,split=al.loc[key].split,T=T,feat=nm,auc=a,auc_near=b,auc_ring=c))
        maps[key]=dict(sync=out['event sync (propagated) smoothed'].astype(np.float32),res=out['residual corr (propagated) smoothed'].astype(np.float32),ref=ref)
    R=pd.DataFrame(rows); R.to_parquet('sync_results.parquet'); pickle.dump(maps,open('sync_maps.pkl','wb'))
    print('sites',R.key.nunique(),'median dates',R.groupby('key').T.first().median())
    print(R.groupby('feat',sort=False)[['auc','auc_near','auc_ring']].mean().round(3).to_string())
    print(R[R.feat.isin(['dist','event sync (propagated) smoothed','residual corr (propagated) smoothed'])].pivot_table(index='kind',columns='feat',values='auc_near').round(3).to_string())
