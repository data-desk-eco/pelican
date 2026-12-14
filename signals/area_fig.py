import numpy as np, pandas as pd, json, sys, pickle, duckdb, requests, io, warnings
from PIL import Image
from scipy import ndimage as ndi
from pyproj import Transformer
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from rasterio.features import rasterize
from rasterio.transform import from_origin
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
warnings.filterwarnings('ignore')
D=f'area/{sys.argv[1]}'; pl=json.load(open(f'{D}/plan.json')); H,W=pl['WY'],pl['WX']; L=pickle.load(open(f'{D}/layers.pkl','rb'))
z=np.load(f'{D}/tree.npz'); ch=z['children']; land=z['land']; N=land.sum(); M=2*N-1
size=np.r_[np.ones(N),np.zeros(N-1)]; h=np.r_[np.zeros(N),z['dist']]; par=np.full(M,-1)
for i,(a,b) in enumerate(ch): size[N+i]=size[a]+size[b]; par[a]=par[b]=N+i
def acc(v):   # sum a per-pixel value up the tree
    s=np.r_[v.ravel()[land].astype(np.float64),np.zeros(N-1)]
    for i,(a,b) in enumerate(ch): s[N+i]=s[a]+s[b]
    return s
# references
tr=from_origin(pl['x0'],pl['ytop'],10,10); t=Transformer.from_crs(4326,pl['crs'],always_xy=True); ti=Transformer.from_crs(pl['crs'],4326,always_xy=True)
lo0,la0=ti.transform(pl['x0'],pl['ytop']-H*10); lo1,la1=ti.transform(pl['x0']+W*10,pl['ytop'])
c=duckdb.connect(); c.sql("load spatial")
refs=c.sql(f"select id,kind,coalesce(name,kind) name,hectares,st_astext(geometry) wkt from 'data-desk_sites_data.parquet' where geometry is not null and method<>'model' and lat between {la0} and {la1} and lon between {lo0} and {lo1} order by hectares desc").df()
refs['mask']=[rasterize([stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(w))],out_shape=(H,W),transform=tr).astype(bool) for w in refs.wkt]
# persistence: how far a node's merge height sits below its parent's, on a log scale
ph=np.where(par>=0,h[np.clip(par,0,None)],h.max()); pers=np.log((ph+1e-9)/(h+1e-9)); ha=size/100
cand=np.where((ha>=1)&(ha<=600)&(np.arange(M)>=N))[0]; cand=cand[np.argsort(-pers[cand])]
sel=np.zeros(M,bool); hasdesc=np.zeros(M,bool); chosen=[]
for n in cand:
    if pers[n]<0.25 or len(chosen)>=400: break
    if hasdesc[n]: continue
    a=par[n]; okk=True
    while a>=0:
        if sel[a]: okk=False; break
        a=par[a]
    if not okk: continue
    sel[n]=True; chosen.append(n); a=par[n]
    while a>=0 and not hasdesc[a]: hasdesc[a]=True; a=par[a]
lab=np.where(sel,np.arange(M),-1)
for n in range(M-2,-1,-1):
    if lab[n]<0: lab[n]=lab[par[n]]
img=np.full(H*W,-1); img[land]=lab[:N]; img=img.reshape(H,W)
ndv=acc(np.nan_to_num(L['ndvi']))/size; sea=acc(np.nan_to_num(L['season']))/size
built=(ndv<0.2)&(sea<0.12)
print('selected',len(chosen),'non-vegetated',int(built[chosen].sum()))
rows=[]
for r in refs.itertuples():
    hit=acc(r.mask); tot=r.mask.sum(); iou=hit/(size+tot-hit); iou[:N]=0
    b=iou.argmax(); bs=max(chosen,key=lambda n: iou[n])
    rows.append(dict(name=r.name[:34],kind=r.kind,ha=round(tot/100,1),in_view=round(tot/100/r.hectares,2),oracle=round(iou[b],2),selected=round(iou[bs],2),sel_ha=round(ha[bs],1),pers=round(pers[bs],2)))
R=pd.DataFrame(rows); print(R.to_string()); print(R[R.in_view>0.9][['oracle','selected']].mean().round(3).to_dict()); R.to_csv(f'{D}/refs.csv',index=False)
im=Image.open(io.BytesIO(requests.get('https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/export',params=dict(bbox=f"{pl['x0']},{pl['ytop']-H*10},{pl['x0']+W*10},{pl['ytop']}",bboxSR=pl['crs'].split(':')[1],imageSR=pl['crs'].split(':')[1],size=f'{W},{H}',format='jpg',f='image'),timeout=90).content))
fig,ax=plt.subplots(4,2,figsize=(22,27)); ax=ax.ravel(); ext=(0,W,H,0); wm=np.ma.masked_where
def refline(a,col='white'):
    for r in refs.itertuples(): a.contour(r.mask.astype(float),levels=[0.5],colors=col,linewidths=1.3)
ax[0].imshow(im,extent=ext); refline(ax[0])
for r in refs.itertuples():
    yy,xx=np.where(r.mask)
    if len(yy): ax[0].text(xx.mean(),yy.mean(),r.name[:22],color='white',fontsize=8,ha='center',va='center',bbox=dict(fc='black',alpha=0.45,lw=0,pad=1))
ax[0].set_title('Esri imagery with archive outlines')
ax[1].imshow(np.clip(L['rgb']/np.array([0.45,0.45,0.35]),0,1),extent=ext); ax[1].set_title('Sentinel-2 median 2017–2025 (SWIR, NIR, red)')
p=ax[2].imshow(wm(L['water'],L['season']),extent=ext,cmap='YlGn',vmin=0,vmax=0.4); plt.colorbar(p,ax=ax[2],fraction=0.03,pad=0.01); ax[2].set_title('Seasonal swing in greenness (NDVI 90th minus 10th percentile)')
p=ax[3].imshow(wm(L['water'],L['events']),extent=ext,cmap='magma',vmin=0,vmax=np.nanpercentile(L['events'][~L['water']],99)); plt.colorbar(p,ax=ax[3],fraction=0.03,pad=0.01); ax[3].set_title('Temporary events per year (departures that do not persist)')
ax[4].imshow(im,extent=ext,alpha=0.45); p=ax[4].imshow(wm(L['water']|(L['step_mag']<2.5),L['step_year']),extent=ext,cmap='turbo',vmin=2017,vmax=2026); plt.colorbar(p,ax=ax[4],fraction=0.03,pad=0.01); ax[4].set_title('Year of lasting change, Sentinel-2 (strong steps only)')
ax[5].imshow(im,extent=ext,alpha=0.45); p=ax[5].imshow(wm(L['water']|(L['ls_mag']<2.5),L['ls_year']),extent=ext,cmap='turbo',vmin=1986,vmax=2026); plt.colorbar(p,ax=ax[5],fraction=0.03,pad=0.01); ax[5].set_title('Year of lasting change, Landsat since 1984 (strong steps only)')
rng=np.random.default_rng(3); ids=np.unique(img[img>=0]); lut=dict(zip(ids,rng.random((len(ids),3))*0.8+0.2)); col=np.zeros((H,W,3)); 
for i in ids: col[img==i]=lut[i]
ax[6].imshow(im,extent=ext); ax[6].imshow(np.dstack([col,(img>=0)*0.6]),extent=ext); ax[6].set_title(f'{len(chosen)} persistent nodes chosen from the merge tree, no seeds or labels')
ax[7].imshow(im,extent=ext); bi=np.isin(img,[n for n in chosen if built[n]]); 
edge=lambda m: ndi.maximum_filter(np.where(m,img,-1),3)!=ndi.minimum_filter(np.where(m,img,-1),3)
ax[7].imshow(np.dstack([np.zeros((H,W)),np.ones((H,W)),np.ones((H,W)),edge(bi)*1.0]),extent=ext); refline(ax[7]); ax[7].set_title('Non-vegetated chosen nodes (cyan) against archive outlines (white)')
for a in ax: a.set_xticks([]); a.set_yticks([])
plt.tight_layout(); plt.savefig(f'{D}/sheet.jpg',dpi=85); pickle.dump(dict(img=img,chosen=chosen,built=built[chosen]),open(f'{D}/selected.pkl','wb')); print('ok')
