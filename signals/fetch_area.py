# Fetch AlphaEarth, Sentinel-2 and Landsat windows for one rectangular focus area on the AlphaEarth 10 m grid.
import duckdb, numpy as np, pandas as pd, requests, io, tifffile, zstandard, json, os, sys, time, threading, warnings, rasterio
from concurrent.futures import ThreadPoolExecutor
from pyproj import Transformer
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
import pystac_client, planetary_computer as pc
warnings.filterwarnings('ignore')
NAME,LAT,LON,WX,WY=sys.argv[1],float(sys.argv[2]),float(sys.argv[3]),int(sys.argv[4]),int(sys.argv[5])
D=f'area/{NAME}'; os.makedirs(D,exist_ok=True)
idx=duckdb.sql("select path,crs,year,utm_zone,utm_west w,utm_south s,utm_east e,utm_north n,wgs84_west xw,wgs84_east xe,wgs84_south ys,wgs84_north yn from 'aef_index.parquet'").df()
best=None
for t in idx[(idx.year==2025)&(idx.xw<=LON)&(idx.xe>=LON)&(idx.ys<=LAT)&(idx.yn>=LAT)].itertuples():
    x,y=Transformer.from_crs(4326,t.crs,always_xy=True).transform(LON,LAT); m=min(x-t.w,t.e-x,y-t.s,t.n-y)
    if best is None or m>best[0]: best=(m,t,x,y)
_,t,x,y=best; c0=int((x-t.w)//10)-WX//2; r0=int((y-t.s)//10)-WY//2
pl=dict(name=NAME,crs=t.crs,zone=t.utm_zone,tw=t.w,ts=t.s,c0=c0,r0=r0,WX=WX,WY=WY,clat=LAT,clon=LON,x0=t.w+c0*10,ytop=t.s+(r0+WY)*10)
json.dump(pl,open(f'{D}/plan.json','w')); print(pl,flush=True)
loc=threading.local()
def get(u,a,b):
    if not hasattr(loc,'s'): loc.s=requests.Session()
    for k in range(5):
        try:
            r=loc.s.get(u,headers={'Range':f'bytes={a}-{b}'},timeout=90)
            if r.status_code in (200,206): return r.content
        except Exception: pass
        time.sleep(2+3*k)
    raise RuntimeError(u)
ex=ThreadPoolExecutor(24)
for year in (2025,2017,2021):
    out=f'{D}/aef_{year}.npy'
    if os.path.exists(out): continue
    tt=idx[(idx.year==year)&(idx.utm_zone==pl['zone'])&(idx.w==pl['tw'])&(idx.s==pl['ts'])]
    u=tt.path.iloc[0].replace('s3://us-west-2.opendata.source.coop/','https://data.source.coop/')
    p=tifffile.TiffFile(io.BytesIO(get(u,0,400000))).pages[0]; off=np.array(p.dataoffsets).reshape(64,64); bc=np.array(p.databytecounts).reshape(64,64)
    def block(b,ti):
        if bc[b,ti]<200: return np.full((1024,1024),-128,np.int8)
        return np.frombuffer(zstandard.ZstdDecompressor().decompress(get(u,off[b,ti],off[b,ti]+bc[b,ti]-1),max_output_size=1<<21),np.int8).reshape(1024,1024)
    a=np.full((64,WY,WX),-128,np.int8); c1,r1=max(c0,0),max(r0,0); c2,r2=min(c0+WX,8192),min(r0+WY,8192); jobs=[]
    for tr in range(r1//1024,(r2-1)//1024+1):
        for tc in range(c1//1024,(c2-1)//1024+1):
            for b in range(64): jobs.append((b,tr,tc,ex.submit(block,b,tr*8+tc)))
    for b,tr,tc,f in jobs:
        blk=f.result(); ra,rb=max(r1,tr*1024),min(r2,tr*1024+1024); ca,cb=max(c1,tc*1024),min(c2,tc*1024+1024)
        a[b,ra-r0:rb-r0,ca-c0:cb-c0]=blk[ra-tr*1024:rb-tr*1024,ca-tc*1024:cb-tc*1024]
    np.save(out,a[:,::-1,:]); print('aef',year,flush=True)
ENV=dict(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif,.TIF',GDAL_HTTP_MAX_RETRY='3',GDAL_HTTP_RETRY_DELAY='2',VSI_CACHE='FALSE',GDAL_HTTP_TIMEOUT='90')
def read(href,tr,w,h,env={}):
    for k in range(3):
        try:
            with rasterio.Env(**ENV,**env):
                with rasterio.open(href) as ds, WarpedVRT(ds,crs=pl['crs'],transform=tr,width=w,height=h,resampling=Resampling.nearest) as v: return v.read(1)
        except Exception: time.sleep(1+2*k)
    return None
# Sentinel-2
if not os.path.exists(f'{D}/s2.npy'):
    cat=pystac_client.Client.open('https://earth-search.aws.element84.com/v1'); tr=from_origin(pl['x0'],pl['ytop'],10,10)
    items=list(cat.search(collections=['sentinel-2-l2a'],intersects={'type':'Point','coordinates':[LON,LAT]},datetime='2017-01-01/2025-12-31',query={'eo:cloud_cover':{'lt':30}}).items())
    d={}
    for i in items: d.setdefault(i.datetime.date(),i)
    its=[d[k] for k in sorted(d)]
    if len(its)>300: its=[its[i] for i in np.linspace(0,len(its)-1,300).astype(int)]
    print('s2 scenes',len(items),len(its),flush=True)
    def one(it):
        a=[f.result() for f in [ex.submit(read,it.assets[b].href,tr,WX,WY,{'AWS_NO_SIGN_REQUEST':'YES'}) for b in ('blue','red','nir','swir16','swir22','scl')]]
        if any(v is None for v in a): return None
        off=0 if it.properties.get('earthsearch:boa_offset_applied',False) or float(str(it.properties.get('s2:processing_baseline','0')))<4 else 1000
        return np.stack([np.clip(v.astype(np.int32)-off,0,65535) for v in a[:5]]+[a[5]]).astype(np.uint16)
    with ThreadPoolExecutor(6) as tp: res=list(tp.map(one,its))
    ok=[i for i,r in enumerate(res) if r is not None]
    np.save(f'{D}/s2.npy',np.stack([res[i] for i in ok])); json.dump([str(its[i].datetime.date()) for i in ok],open(f'{D}/s2_dates.json','w')); print('s2 done',len(ok),flush=True)
# Landsat, one or two scenes a year
if not os.path.exists(f'{D}/ls.npy'):
    cat=pystac_client.Client.open('https://planetarycomputer.microsoft.com/api/stac/v1',modifier=pc.sign_inplace); H,Wd=int(np.ceil(WY/3)),int(np.ceil(WX/3)); tr=from_origin(pl['x0'],pl['ytop'],30,30)
    items=list(cat.search(collections=['landsat-c2-l2'],intersects={'type':'Point','coordinates':[LON,LAT]},datetime='1984-01-01/2025-12-31',query={'eo:cloud_cover':{'lt':30}}).items())
    df=pd.DataFrame(dict(it=items,year=[i.datetime.year for i in items],doy=[i.datetime.timetuple().tm_yday for i in items],cc=[i.properties['eo:cloud_cover'] for i in items],pf=[i.properties['platform'] for i in items]))
    df['pen']=np.minimum((df.doy-200)%365,(200-df.doy)%365)+df.cc*2+np.where((df.pf=='landsat-7')&(df.year>2003),60,0)
    arr=np.full((42,3,H,Wd),np.nan,np.float32)
    def yr(y):
        got=[]
        for it in df[df.year==y].sort_values('pen').head(2).it:
            a=[f.result() for f in [ex.submit(read,it.assets[b].href,tr,Wd,H) for b in ('red','nir08','swir16','qa_pixel')]]
            if any(v is None for v in a): continue
            o=np.stack([v.astype(np.float32)*2.75e-5-0.2 for v in a[:3]]); o[:,((a[3]&0b111111)!=0)|(a[0]==0)]=np.nan; got.append(o)
        if got: arr[y-1984]=np.nanmean(np.stack(got),0)
    with ThreadPoolExecutor(6) as tp: list(tp.map(yr,range(1984,2026)))
    np.save(f'{D}/ls.npy',arr.astype(np.float16)); print('ls done',int(np.isfinite(arr[:,0]).any(axis=(1,2)).sum()),flush=True)
print('done',flush=True)
