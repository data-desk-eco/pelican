import numpy as np, pandas as pd, json, requests, io, warnings
from PIL import Image
from scipy import ndimage as ndi
from sklearn.cluster import AgglomerativeClustering
from sklearn.cluster._agglomerative import _hc_cut
from sklearn.feature_extraction.image import grid_to_graph
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
exec(open('seedless.py').read().split('rows=[]')[0])
warnings.filterwarnings('ignore')
R=pd.read_parquet('seedless.parquet'); r=R[R.feat=='synchrony + embedding'].sort_values('best_iou',ascending=False).reset_index(drop=True)
r=r[[x.ha*100/plans[x.key]['W']**2<0.5 and x.ha>=0.5 for x in r.itertuples()]].reset_index(drop=True)
pick=[r.key[i] for i in (0,4,9,14,20,len(r)-1)]
fig,ax=plt.subplots(len(pick),4,figsize=(17,4.25*len(pick)))
for i,key in enumerate(pick):
    pl=plans[key]; row=al.loc[key]; S,W=events(key); emb=deq(np.load(f'aef/{key}_2025.npy')).reshape(64,-1).T
    nz=lambda v: v/(np.sqrt((v**2).sum(1)).mean()+1e-9); X=np.c_[nz(S),nz(emb)]
    Wg,tr,t=geom(pl); g=stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(row.wkt)); ref=rasterize([g],out_shape=(W,W),transform=tr).astype(bool)
    m=AgglomerativeClustering(n_clusters=1,linkage='ward',connectivity=grid_to_graph(W,W)).fit(X); ch=m.children_; N=W*W
    size=np.r_[np.ones(N),np.zeros(N-1)]; hit=np.r_[ref.ravel().astype(float),np.zeros(N-1)]; par=np.zeros(2*N-1,int)-1
    for j,(a,b) in enumerate(ch): size[N+j]=size[a]+size[b]; hit[N+j]=hit[a]+hit[b]; par[a]=par[b]=N+j
    iou=hit/(size+ref.sum()-hit); best=iou.argmax()
    def leaves(n):
        out=[];st=[n]
        while st:
            x=st.pop()
            if x<N: out.append(x)
            else: st+=list(ch[x-N])
        mk=np.zeros(N,bool); mk[out]=True; return mk.reshape(W,W)
    x0=pl['tw']+pl['c0']*10; y0=pl['ts']+pl['r0']*10; epsg=pl['crs'].split(':')[1]
    im=Image.open(io.BytesIO(requests.get('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export',params=dict(bbox=f'{x0},{y0},{x0+W*10},{y0+W*10}',bboxSR=epsg,imageSR=epsg,size='700,700',format='jpg',f='image'),timeout=60).content))
    ext=(0,W,W,0)
    for a in ax[i]: a.imshow(im,extent=ext); a.set_xticks([]); a.set_yticks([])
    ax[i,0].contour(ref.astype(float),levels=[0.5],colors='white',linewidths=1.6)
    lab=_hc_cut(40,ch,N).reshape(W,W); rng=np.random.default_rng(1); col=rng.random((40,3))*0.8+0.2
    ax[i,1].imshow(col[lab],extent=ext,alpha=0.62)
    edge=(ndi.maximum_filter(lab,3)!=ndi.minimum_filter(lab,3)); ax[i,1].imshow(np.dstack([np.zeros((W,W,3)),edge*0.9]),extent=ext)
    # nested ancestors of the centre pixel
    n=np.ravel_multi_index((W//2,W//2),(W,W)); chain=[]
    while par[n]>=0:
        n=par[n]
        if not chain or size[n]>=2.2*size[chain[-1]]: chain.append(n)
    chain=[c for c in chain if 8<=size[c]<=0.6*N][:6]; cm=plt.cm.plasma(np.linspace(0.15,0.95,max(len(chain),1)))
    for c,cl in zip(chain,cm): ax[i,2].contour(leaves(c).astype(float),levels=[0.5],colors=[cl],linewidths=1.5)
    ax[i,2].plot(W/2,W/2,'+',color='white',ms=9)
    ax[i,3].contour(ref.astype(float),levels=[0.5],colors='white',linewidths=1.6); ax[i,3].contour(leaves(best).astype(float),levels=[0.5],colors='cyan',linewidths=1.6)
    ax[i,0].set_ylabel(f"{row.kind.replace('_',' ')}\n{W*10/1000:.1f} km wide, {ref.sum()/100:.1f} ha",fontsize=12)
    ax[i,3].set_title(f"Best node IoU {iou[best]:.2f}"+(f" (Pelican {row.pelican:.2f})" if pd.notna(row.pelican) else ''),fontsize=12)
    print(key,round(iou[best],2),flush=True)
for a,tl in zip(ax[0],['OSM reference (white)','Tree cut into 40 segments','Nested nodes around the centre point','']): 
    if tl: a.set_title(tl,fontsize=12)
ax[0,3].set_title('Best-matching node (cyan) against reference\n'+ax[0,3].get_title(),fontsize=12)
plt.tight_layout(); plt.savefig('seedless.jpg',dpi=100); print('ok')
