# Sentinel-2 only: quietness, stable regions and grouping of flare detections for one focus area.
# usage: quiet.py fetch|run NAME LAT LON [WX WY]
import numpy as np, pandas as pd, json, os, sys, time, pickle, warnings, duckdb
from scipy import ndimage as ndi
warnings.filterwarnings('ignore')
SEASON,EVENTS,GROW,CAP_HA,MIN_HA=0.15,0.6,0.25,300,1          # fixed at the values set on Arzew
LEVELS=np.round(np.arange(0.5,1.81,0.05),2)
cmd,NAME,LAT,LON=sys.argv[1],sys.argv[2],float(sys.argv[3]),float(sys.argv[4]); WX,WY=(int(sys.argv[5]),int(sys.argv[6])) if len(sys.argv)>6 else (1250,750)
D=f'area/{NAME}'; os.makedirs(D,exist_ok=True)
from pyproj import Transformer
from rasterio.transform import from_origin
if os.path.exists(f'{D}/plan.json'): pl=json.load(open(f'{D}/plan.json')); WX,WY=pl['WX'],pl['WY']
else:
    crs=f'EPSG:{(32600 if LAT>=0 else 32700)+int((LON+180)//6)+1}'; x,y=Transformer.from_crs(4326,crs,always_xy=True).transform(LON,LAT)
    pl=dict(name=NAME,crs=crs,WX=WX,WY=WY,clat=LAT,clon=LON,x0=round(x/10)*10-WX*5,ytop=round(y/10)*10+WY*5); json.dump(pl,open(f'{D}/plan.json','w'))
H,W=WY,WX; tr=from_origin(pl['x0'],pl['ytop'],10,10)
if cmd=='fetch':
    import rasterio, pystac_client
    from rasterio.vrt import WarpedVRT
    from rasterio.enums import Resampling
    from concurrent.futures import ThreadPoolExecutor
    ENV=dict(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_MAX_RETRY='3',GDAL_HTTP_RETRY_DELAY='2',VSI_CACHE='FALSE',GDAL_HTTP_TIMEOUT='90',AWS_NO_SIGN_REQUEST='YES')
    def read(href):
        for k in range(3):
            try:
                with rasterio.Env(**ENV):
                    with rasterio.open(href) as ds, WarpedVRT(ds,crs=pl['crs'],transform=tr,width=W,height=H,resampling=Resampling.nearest) as v: return v.read(1)
            except Exception: time.sleep(1+2*k)
    cat=pystac_client.Client.open('https://earth-search.aws.element84.com/v1')
    items=list(cat.search(collections=['sentinel-2-l2a'],intersects={'type':'Point','coordinates':[LON,LAT]},datetime='2017-01-01/2025-12-31',query={'eo:cloud_cover':{'lt':30}}).items())
    d={}
    for i in items: d.setdefault(i.datetime.date(),i)
    its=[d[k] for k in sorted(d)]
    if len(its)>300: its=[its[i] for i in np.linspace(0,len(its)-1,300).astype(int)]
    ex=ThreadPoolExecutor(24)
    def one(it):
        a=[f.result() for f in [ex.submit(read,it.assets[b].href) for b in ('red','nir','swir16','scl')]]
        if any(v is None for v in a): return None
        off=0 if it.properties.get('earthsearch:boa_offset_applied',False) or float(str(it.properties.get('s2:processing_baseline','0')))<4 else 1000
        return np.stack([np.clip(v.astype(np.int32)-off,0,65535) for v in a[:3]]+[a[3]]).astype(np.uint16)
    with ThreadPoolExecutor(6) as tp: res=list(tp.map(one,its))
    ok=[i for i,r in enumerate(res) if r is not None]
    np.save(f'{D}/s2.npy',np.stack([res[i] for i in ok])); json.dump([str(its[i].datetime.date()) for i in ok],open(f'{D}/s2_dates.json','w')); print(NAME,'scenes',len(items),'kept',len(ok),flush=True); sys.exit()
# ---- layers
S=np.load(f'{D}/s2.npy',mmap_mode='r'); B=(1,2,3,5) if S.shape[1]==6 else (0,1,2,3)
dates=pd.to_datetime(json.load(open(f'{D}/s2_dates.json'))); scl=np.asarray(S[:,B[3]]); bad=np.isin(scl,[0,1,3,8,9,10]); water=(scl==6).mean(0)>0.5; land=~water
ok=bad.reshape(len(dates),-1)[:,land.ravel()].mean(1)<0.15; dates=dates[ok]
red,nir,sw=[np.where(bad[ok],np.nan,np.asarray(S[ok,b]).astype(np.float32)/1e4) for b in B[:3]]; del scl
idx=[(nir-red)/(nir+red+1e-4),(red+nir+sw)/3,(sw-nir)/(sw+nir+1e-4)]
season=np.nanpercentile(idx[0],90,0)-np.nanpercentile(idx[0],10,0)
bins=(dates.year-dates.year.min())*6+(dates.month-1)//2; ub=np.unique(bins); nb=len(ub); ev=0
for a in idx:
    a=np.stack([np.nanmedian(a[bins==b],0) for b in ub]).reshape(nb,-1)
    a=np.nan_to_num(pd.DataFrame(a).interpolate(limit_direction='both').to_numpy(np.float32)).reshape(nb,H,W)
    r=a-ndi.median_filter(a,size=(5,1,1),mode='nearest'); ev=ev+(np.abs(r)>4*(np.median(np.abs(r),0)+0.005)).sum(0)
events=ev/((nb/6.0)*3); del red,nir,sw,idx
q=np.maximum(ndi.median_filter(np.nan_to_num(season,nan=1),3)/SEASON, ndi.median_filter(np.nan_to_num(events,nan=9),3)/EVENTS); q[~land]=9
# ---- stable regions
labs=[]
for lv in LEVELS:
    m=ndi.binary_opening(q<lv,iterations=2); m=ndi.binary_fill_holes(ndi.binary_closing(m,iterations=1)); lab,n=ndi.label(m)
    sz=np.r_[0,ndi.sum(m,lab,range(1,n+1))]; lab[sz[lab]<MIN_HA*100]=0; labs.append((lab,sz))
def parent(k,i):
    v=labs[k+1][0][labs[k][0]==i]; v=v[v>0]; return np.bincount(v).argmax() if len(v) else 0
stab={}
for k in range(len(LEVELS)-3):
    sz=labs[k][1]
    for i in np.unique(labs[k][0])[1:]:
        a=i
        for s in range(3):
            a=parent(k+s,a)
            if a==0: break
        if a: stab[(k,i)]=(labs[k+3][1][a]-sz[i])/sz[i]
out=np.zeros((H,W),int); n=0; taken=np.zeros((H,W),bool)
for (k,i),g in sorted(stab.items(),key=lambda x:x[1]):
    if g>GROW: break
    if labs[k][1][i]>CAP_HA*100: continue
    m=labs[k][0]==i
    if (taken&m).sum()>0.2*m.sum(): continue
    n+=1; out[m&~taken]=n; taken|=m
# ---- score against archive outlines
from shapely import wkt as swkt
from shapely.ops import transform as stransform
from rasterio.features import rasterize
t=Transformer.from_crs(4326,pl['crs'],always_xy=True); ti=Transformer.from_crs(pl['crs'],4326,always_xy=True)
xs,ys=ti.transform([pl['x0'],pl['x0']+W*10,pl['x0'],pl['x0']+W*10],[pl['ytop'],pl['ytop'],pl['ytop']-H*10,pl['ytop']-H*10])
c=duckdb.connect(); c.sql("load spatial")
refs=c.sql(f"select id,kind,coalesce(name,kind) name,hectares,st_astext(geometry) wkt from 'data-desk_sites_data.parquet' where geometry is not null and method<>'model' and hectares>=2 and lat between {min(ys)} and {max(ys)} and lon between {min(xs)} and {max(xs)} order by hectares desc").df()
refs['mask']=[rasterize([stransform(lambda x,y,z=None:t.transform(x,y),swkt.loads(w))],out_shape=(H,W),transform=tr).astype(bool) for w in refs.wkt]
refs=refs[[m.sum()/100>=0.9*h for m,h in zip(refs['mask'],refs.hectares)]].reset_index(drop=True)
iou=lambda a,b:(a&b).sum()/max((a|b).sum(),1); rows=[]
for r in refs.itertuples():
    ids=np.unique(out[r.mask]); best=max([(iou(out==i,r.mask),(out==i).sum()/100) for i in ids[ids>0]],default=(0,0))
    orc=max([iou(lab==i,r.mask) for lab,_ in labs for i in np.unique(lab[r.mask])[1:]],default=0)
    rows.append(dict(area=NAME,name=r.name[:32],kind=r.kind,ref_ha=round(r.mask.sum()/100,1),iou=round(best[0],2),region_ha=round(best[1],1),oracle=round(orc,2)))
R=pd.DataFrame(rows)
# ---- group flare detections
from sklearn.cluster import DBSCAN
det=c.sql(f"select lat,lon,date from 'data-desk_detections_data.parquet' where kind='flare' and provider='data-desk' and lat between {min(ys)} and {max(ys)} and lon between {min(xs)} and {max(xs)}").df()
G=dict(sources=0); src=pd.DataFrame()
if len(det)>10:
    x,y=t.transform(det.lon.values,det.lat.values); det['c']=((x-pl['x0'])/10).astype(int); det['r']=((pl['ytop']-y)/10).astype(int); det=det[(det.c>=0)&(det.c<W)&(det.r>=0)&(det.r<H)]
    det['src']=DBSCAN(eps=2.5,min_samples=5).fit_predict(det[['r','c']].values); src=det[det.src>=0].groupby('src').agg(r=('r','median'),c=('c','median'),n=('date','nunique')).astype(int).reset_index()
    _,(ir,ic)=ndi.distance_transform_edt(out==0,return_indices=True); d=np.hypot(ir[src.r,src.c]-src.r,ic[src.c*0+src.r,src.c]-src.c)
    src['region']=np.where(d<=3,out[ir[src.r,src.c],ic[src.r,src.c]],0)
    site=np.full((H,W),-1)
    for j,m in sorted(enumerate(refs['mask']),key=lambda x:-x[1].sum()): site[m]=j
    src['site']=site[src.r,src.c]; s=src[src.site>=0]; a,b=np.triu_indices(len(s),1)
    same=s.site.values[a]==s.site.values[b]; reg=(s.region.values[a]==s.region.values[b])&(s.region.values[a]>0)
    G=dict(sources=len(src),in_region=round((src.region>0).mean(),2),in_site=len(s),sites=s.site.nunique(),same_pairs=int(same.sum()),same_joined=round(reg[same].mean(),2) if same.any() else None,diff_pairs=int((~same).sum()),diff_split=round((~reg[~same]).mean(),2) if (~same).any() else None,regions_with_sources=src[src.region>0].region.nunique())
print(R.to_string()); print(NAME,'dates',len(dates),'regions',n,'mean IoU',R.iou.mean().round(3),'oracle',R.oracle.mean().round(3),'n',len(R)); print('grouping',G,flush=True)
pickle.dump(dict(pl=pl,q=q.astype(np.float32),land=land,out=out,refs=refs[['name','kind','hectares','mask']],R=R,G=G,src=src,ndates=len(dates)),open(f'{D}/quiet.pkl','wb'),protocol=4)
