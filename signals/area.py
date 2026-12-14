# Deterministic facility segmentation for one focus area: per-pixel history layers, a merge tree, and persistence-based selection.
import numpy as np, pandas as pd, json, sys, warnings, pickle
from scipy import ndimage as ndi
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.image import grid_to_graph
from sklearn.utils.extmath import randomized_svd
warnings.filterwarnings('ignore')
D=f'area/{sys.argv[1]}'; pl=json.load(open(f'{D}/plan.json')); H,W=pl['WY'],pl['WX']
S=np.load(f'{D}/s2.npy',mmap_mode='r'); dates=pd.to_datetime(json.load(open(f'{D}/s2_dates.json'))); T=len(dates)
scl=np.asarray(S[:,5]); bad=np.isin(scl,[0,1,3,8,9,10]); water=(scl==6).mean(0)>0.5
ok=bad.reshape(T,-1)[:, ~water.ravel()].mean(1)<0.15; print('dates',T,'clear',ok.sum(),flush=True)
band=lambda i: np.where(bad[ok],np.nan,np.asarray(S[ok,i]).astype(np.float32)/1e4)
blue,red,nir,sw1,sw2=[band(i) for i in range(5)]; dates=dates[ok]; T=len(dates); del scl
idx={'ndvi':(nir-red)/(nir+red+1e-4),'br':(blue+red+nir+sw1)/4,'ndbi':(sw1-nir)/(sw1+nir+1e-4)}
L={}                                                     # per-pixel layers
L['rgb']=np.stack([np.nanmedian(b,0) for b in (sw1,nir,red)],-1)
L['ndvi']=np.nanmedian(idx['ndvi'],0); L['season']=np.nanpercentile(idx['ndvi'],90,0)-np.nanpercentile(idx['ndvi'],10,0)
del blue,sw2
# two-month medians: a clean, gap-light series for every pixel
bins=(dates.year-dates.year.min())*6+(dates.month-1)//2; ub=np.unique(bins)
def agg(a): return np.stack([np.nanmedian(a[bins==b],0) for b in ub])
ser={k:agg(v) for k,v in idx.items()}; nb=len(ub); print('bins',nb,flush=True)
def fill(a):
    a=a.reshape(nb,-1); return np.nan_to_num(pd.DataFrame(a).interpolate(limit_direction='both').to_numpy(np.float32)).reshape(nb,H,W)
ser={k:fill(v) for k,v in ser.items()}
# permanent change: the best single step in each pixel's series, kept only if the new level holds
def step(a):
    n=len(a); cs=np.cumsum(a,0); cs2=np.cumsum(a*a,0); best=np.zeros(a.shape[1:],np.float32); at=np.zeros(a.shape[1:],np.int16); dl=np.zeros(a.shape[1:],np.float32)
    for i in range(4,n-4):
        mb=cs[i-1]/i; ma=(cs[-1]-cs[i-1])/(n-i); vb=cs2[i-1]/i-mb**2; va=(cs2[-1]-cs2[i-1])/(n-i)-ma**2
        sc=np.abs(ma-mb)/(np.sqrt(np.clip((vb*i+va*(n-i))/n,0,None))+0.01); m=sc>best; best[m]=sc[m]; at[m]=i; dl[m]=(ma-mb)[m]
    return best,at,dl
year0=dates.year.min(); bm=[step(ser[k]) for k in ('ndvi','br','ndbi')]
mag=np.max([b[0] for b in bm],0); which=np.argmax([b[0] for b in bm],0); at=np.choose(which,[b[1] for b in bm])
L['step_mag']=mag; L['step_year']=year0+ub[np.clip(at,0,nb-1)]/6.0; L['step_dndvi']=bm[0][2]
# transient events: departures from a running median that do not persist
ev=0
for k in ('ndvi','br','ndbi'):
    a=ser[k]; r=a-ndi.median_filter(a,size=(5,1,1),mode='nearest'); madv=np.median(np.abs(r),0)+0.005; ev=ev+(np.abs(r)>4*madv).sum(0)
L['events']=ev/((nb/6.0)*3)
# long history from Landsat: year of the largest lasting step since 1984
ls=np.load(f'{D}/ls.npy').astype(np.float32); r_,n_,s_=ls[:,0],ls[:,1],ls[:,2]
def lfill(a):
    a=a-np.nanmedian(a,axis=(1,2),keepdims=True); s=a.shape; a=np.nan_to_num(pd.DataFrame(a.reshape(s[0],-1)).interpolate(limit_direction='both').to_numpy(np.float32)).reshape(s)
    return ndi.median_filter(a,size=(3,1,1),mode='nearest')
lb=[step(lfill(a)) for a in ((n_-r_)/(n_+r_+1e-4),(r_+n_+s_)/3,(s_-n_)/(s_+n_+1e-4))]
lm=np.max([b[0] for b in lb],0); lw=np.argmax([b[0] for b in lb],0); la=np.choose(lw,[b[1] for b in lb])
up=lambda v: np.repeat(np.repeat(v,3,0),3,1)[:H,:W]
L['ls_mag']=up(lm); L['ls_year']=up(1984+la).astype(np.float32); L['water']=water
pickle.dump(L,open(f'{D}/layers.pkl','wb'),protocol=4); print('layers done',flush=True)
# merge tree over land pixels from the two-month series and the annual embedding
X=np.concatenate([ser[k] for k in ('ndvi','br','ndbi')]).reshape(3*nb,-1).T; land=~water.ravel()
Xs=X-X.mean(1,keepdims=True); Xs=Xs/(Xs.std(1,keepdims=True)+1e-3)            # shape of the history
U,s,Vt=randomized_svd(Xs[land],16,random_state=0); A=U*s
lev=np.c_[L['ndvi'].ravel(),L['rgb'].reshape(-1,3)][land]; lev=np.nan_to_num((lev-np.nanmean(lev,0))/(np.nanstd(lev,0)+1e-6))    # its level
v=np.load(f'{D}/aef_2025.npy').reshape(64,-1).T[land].astype(np.float32)/127.5; E=v*np.abs(v)
nz=lambda v: v/(np.sqrt((v**2).sum(1)).mean()+1e-9)
F=np.c_[nz(A),0.5*nz(lev),nz(E)].astype(np.float32)
G=grid_to_graph(H,W,mask=~water); print('pixels',land.sum(),flush=True)
m=AgglomerativeClustering(n_clusters=1,linkage='ward',connectivity=G,compute_distances=True).fit(F)
np.savez(f'{D}/tree.npz',children=m.children_,dist=m.distances_,land=land); print('tree done',flush=True)
