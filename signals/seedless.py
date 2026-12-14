import numpy as np, pandas as pd, json, glob, os, warnings
from scipy import ndimage as ndi
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.image import grid_to_graph
from sklearn.utils.extmath import randomized_svd
from feat import geom, deq
from sync import fill
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from rasterio.features import rasterize
warnings.filterwarnings('ignore')
plans={p['key']:p for p in json.load(open('plans.json'))}; al=pd.read_parquet('sitelist.parquet').set_index('key')
def events(key,K=4,resid=True):
    z=np.load(f's2/{key}.npz'); A=z['a']; T,_,W,_=A.shape
    red,nir,sw=[A[:,i].astype(np.float32)/1e4 for i in range(3)]; bad=np.isin(A[:,3],[0,1,3,8,9,10])|(red==0)
    keep=bad.reshape(T,-1).mean(1)<0.2; red,nir,sw,bad=red[keep],nir[keep],sw[keep],bad[keep]; T=keep.sum(); out=[]
    for a in ((nir-red)/(nir+red+1e-4),(red+nir+sw)/3,(sw-nir)/(sw+nir+1e-4)):
        a=a.copy(); a[bad]=np.nan; a=fill(a.reshape(T,-1)); a=a-a.mean(0)
        if not resid: out.append(a/(a.std(0)+1e-4)); continue
        a=a-np.median(a,1,keepdims=True); U,s,Vt=np.linalg.svd(a,full_matrices=False); a=a-(U[:,:K]*s[:K])@Vt[:K]
        d=np.diff(a,axis=0); e=np.clip(np.abs(d)/(np.median(np.abs(d),0)+1e-4),0,8); e=e-np.median(e,1,keepdims=True)
        out.append(e)
    E=np.concatenate(out); E=ndi.gaussian_filter(E.reshape(-1,W,W),(0,1,1)).reshape(len(E),-1)
    E=(E-E.mean(0))/(E.std(0)+1e-6)
    U,s,Vt=randomized_svd(E,16,random_state=0); return (Vt*s[:,None]).T, W      # spectral coordinates of the pixel-pixel correlation
def tree_best(X,W,ref):
    m=AgglomerativeClustering(n_clusters=1,linkage='ward',connectivity=grid_to_graph(W,W)).fit(X)
    N=W*W; size=np.r_[np.ones(N),np.zeros(N-1)]; hit=np.r_[ref.ravel().astype(float),np.zeros(N-1)]
    for i,(a,b) in enumerate(m.children_): size[N+i]=size[a]+size[b]; hit[N+i]=hit[a]+hit[b]
    iou=hit/(size+ref.sum()-hit); j=iou.argmax(); return iou[j], size[j]
rows=[]
for f in sorted(glob.glob('s2/*.npz')):
    key=os.path.basename(f)[:-4]; pl=plans[key]; row=al.loc[key]
    try:
        S,W=events(key); R,_=events(key,resid=False)
        Wg,tr,t=geom(pl); g=stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(row.wkt)); ref=rasterize([g],out_shape=(W,W),transform=tr).astype(bool)
        if ref.sum()<6: continue
        emb=deq(np.load(f'aef/{key}_2025.npy')).reshape(64,-1).T
        rr,cc=np.mgrid[0:W,0:W]; xy=np.c_[rr.ravel(),cc.ravel()].astype(np.float32)
        nz=lambda v: v/ (np.sqrt((v**2).sum(1)).mean()+1e-9)
        for nm,X in (('position only',xy),('annual embedding',emb),('raw time series',R),('event synchrony',S),('synchrony + embedding',np.c_[nz(S),nz(emb)])):
            b,sz=tree_best(X,W,ref); rows.append(dict(key=key,kind=row.kind,ha=ref.sum()/100,feat=nm,best_iou=b,node_ha=sz/100,pelican=row.pelican))
        print(key,flush=True)
    except Exception as e: print('skip',key,repr(e)[:100],flush=True)
R=pd.DataFrame(rows); R.to_parquet('seedless.parquet')
print(R.groupby('feat',sort=False).best_iou.agg(['mean','median','count']).round(3).to_string()); print('pelican on same sites',R.drop_duplicates('key').pelican.mean().round(3))
print(R.pivot_table(index='kind',columns='feat',values='best_iou').round(2).to_string())
