import numpy as np, pandas as pd, json, os, sys, time, rasterio, warnings
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from concurrent.futures import ThreadPoolExecutor
import pystac_client, planetary_computer as pc
warnings.filterwarnings('ignore')
plans=json.load(open('plans.json'))
cat=pystac_client.Client.open('https://planetarycomputer.microsoft.com/api/stac/v1',modifier=pc.sign_inplace)
BANDS=['red','nir08','swir16','qa_pixel']; YEARS=list(range(1984,2026))
ENV=dict(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.TIF,.tif',GDAL_HTTP_MAX_RETRY='4',GDAL_HTTP_RETRY_DELAY='2',VSI_CACHE='FALSE',GDAL_HTTP_TIMEOUT='60')
def read(href,crs,tr,H):
    for k in range(3):
        try:
            with rasterio.Env(**ENV):
                with rasterio.open(href) as ds, WarpedVRT(ds,crs=crs,transform=tr,width=H,height=H,resampling=Resampling.nearest) as v:
                    return v.read(1)
        except Exception as ex: time.sleep(2+2*k)
    return None
def scene(it,crs,tr,H,ex):
    fs=[ex.submit(read,it.assets[b].href,crs,tr,H) for b in BANDS]; a=[f.result() for f in fs]
    if any(x is None for x in a): return None
    qa=a[3]; bad=(qa&0b11111)!=0  # fill,dilated cloud,cirrus,cloud,shadow
    bad|=(qa&(1<<5))!=0  # snow
    out=np.stack([x.astype(np.float32)*2.75e-5-0.2 for x in a[:3]]); out[:,bad|(a[0]==0)]=np.nan
    return out
def site(pl,ex):
    out=f"ls/{pl['key']}.npy"
    if os.path.exists(out): return
    W=pl['W']; H=int(np.ceil(W/3)); x0=pl['tw']+pl['c0']*10; ytop=pl['ts']+(pl['r0']+W)*10
    tr=from_origin(x0,ytop,30,30)
    for k in range(4):
        try:
            items=list(cat.search(collections=['landsat-c2-l2'],intersects={'type':'Point','coordinates':[pl['clon'],pl['clat']]},
                datetime='1984-01-01/2025-12-31',query={'eo:cloud_cover':{'lt':30},'platform':{'in':['landsat-5','landsat-7','landsat-8','landsat-9','landsat-4']}}).items()); break
        except Exception as e: time.sleep(5); items=None
    if not items: print('no items',pl['key'],flush=True); return
    df=pd.DataFrame(dict(it=items,dt=[i.datetime for i in items],cc=[i.properties['eo:cloud_cover'] for i in items],pf=[i.properties['platform'] for i in items]))
    df['year']=[d.year for d in df.dt]; df['doy']=[d.timetuple().tm_yday for d in df.dt]
    target=200 if pl['clat']>0 else 20
    df['dd']=np.minimum((df.doy-target)%365,(target-df.doy)%365)
    # prefer non-SLC-off L7 where possible: penalise landsat-7 after 2003
    df['pen']=df.dd+df.cc*2+np.where((df.pf=='landsat-7')&(df.year>2003),60,0)
    arr=np.full((len(YEARS),3,H,H),np.nan,np.float32); used=[]
    def one(y):
        g=df[df.year==y].sort_values('pen').head(2)
        got=[s for s in (scene(i,pl['crs'],tr,H,ex) for i in g.it) if s is not None]
        if got: arr[y-1984]=np.nanmean(np.stack(got),0); used.append((y,len(got)))
    with ThreadPoolExecutor(6) as tp: list(tp.map(one,YEARS))
    np.save(out,arr.astype(np.float16)); print(pl['key'],len(items),len(used),flush=True)
if __name__=='__main__':
    ex=ThreadPoolExecutor(32); sel=plans[int(sys.argv[1]):int(sys.argv[2])]
    todo=[p for p in sel if not os.path.exists(f"ls/{p['key']}.npy")][:45]
    with ThreadPoolExecutor(3) as outer: list(outer.map(lambda p: site(p,ex),todo))
