import numpy as np, pandas as pd, json, os, sys, time, rasterio, warnings
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin
from rasterio.enums import Resampling
from concurrent.futures import ThreadPoolExecutor
import pystac_client
warnings.filterwarnings('ignore')
plans={p['key']:p for p in json.load(open('plans.json'))}; al=pd.read_parquet('sitelist.parquet')
t=al[al.split!='train'].copy(); t=t[t.key.isin(plans)]
t['W']=[plans[k]['W'] for k in t.key]
sel=pd.concat([t[t.split=='framing'].sort_values('key').iloc[::2], t[t.split=='test309'].sort_values('key').iloc[::3]])
sel=sel[sel.W<=300]; print(len(sel), sel.kind.value_counts().to_dict(), flush=True)
cat=pystac_client.Client.open('https://earth-search.aws.element84.com/v1')
B=['red','nir','swir16','scl']
ENV=dict(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR',CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',GDAL_HTTP_MAX_RETRY='3',GDAL_HTTP_RETRY_DELAY='2',VSI_CACHE='FALSE',GDAL_HTTP_TIMEOUT='60',AWS_NO_SIGN_REQUEST='YES')
def read(href,crs,tr,W,rs):
    for k in range(3):
        try:
            with rasterio.Env(**ENV):
                with rasterio.open(href) as ds, WarpedVRT(ds,crs=crs,transform=tr,width=W,height=W,resampling=rs) as v: return v.read(1)
        except Exception: time.sleep(1+2*k)
    return None
def site(key,ex):
    out=f's2/{key}.npz'
    if os.path.exists(out): return
    pl=plans[key]; W=pl['W']; tr=from_origin(pl['tw']+pl['c0']*10,pl['ts']+(pl['r0']+W)*10,10,10)
    try: items=list(cat.search(collections=['sentinel-2-l2a'],intersects={'type':'Point','coordinates':[pl['clon'],pl['clat']]},datetime='2017-01-01/2025-12-31',query={'eo:cloud_cover':{'lt':40}}).items())
    except Exception as e: print('search fail',key,flush=True); return
    d={}
    for i in items: d.setdefault(i.datetime.date(),i)   # one per date
    its=[d[k] for k in sorted(d)]
    if len(its)>260: its=[its[i] for i in np.linspace(0,len(its)-1,260).astype(int)]
    def one(it):
        fs=[ex.submit(read,it.assets[b].href,pl['crs'],tr,W,Resampling.nearest) for b in B]; a=[f.result() for f in fs]
        if any(x is None for x in a): return None
        off=0 if it.properties.get('earthsearch:boa_offset_applied',False) or float(str(it.properties.get('s2:processing_baseline','0')))<4 else 1000
        return np.stack([np.clip(a[0].astype(np.int32)-off,0,65535),np.clip(a[1].astype(np.int32)-off,0,65535),np.clip(a[2].astype(np.int32)-off,0,65535),a[3]]).astype(np.uint16)
    with ThreadPoolExecutor(8) as tp: res=list(tp.map(one,its))
    ok=[i for i,r in enumerate(res) if r is not None]
    np.savez_compressed(out,a=np.stack([res[i] for i in ok]),dates=np.array([str(its[i].datetime.date()) for i in ok]))
    print(key,len(items),len(ok),flush=True)
ex=ThreadPoolExecutor(32)
with ThreadPoolExecutor(3) as outer: list(outer.map(lambda k: site(k,ex), sel.key))
print('done',flush=True)
