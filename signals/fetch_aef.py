import duckdb, numpy as np, pandas as pd, requests, io, tifffile, zstandard, json, os, sys, time, threading, zlib
from concurrent.futures import ThreadPoolExecutor
from pyproj import Transformer
YEARS=[int(y) for y in sys.argv[1].split(',')]
al=pd.read_parquet('sitelist.parquet')
c=duckdb.connect(); c.sql("load spatial")
idx=c.sql("select path,crs,year,utm_zone,utm_west w,utm_south s,utm_east e,utm_north n,wgs84_west xw,wgs84_east xe,wgs84_south ys,wgs84_north yn from 'aef_index.parquet'").df()
loc=threading.local()
def sess():
    if not hasattr(loc,'s'): loc.s=requests.Session()
    return loc.s
def get(u,a,b):
    for k in range(5):
        try:
            r=sess().get(u,headers={'Range':f'bytes={a}-{b}'},timeout=90)
            if r.status_code in (200,206): return r.content
        except Exception as ex: pass
        time.sleep(2+3*k)
    raise RuntimeError('fail '+u)
hdr={}
def header(u):
    if u not in hdr:
        tf=tifffile.TiffFile(io.BytesIO(get(u,0,400000))); p=tf.pages[0]
        hdr[u]=(np.array(p.dataoffsets).reshape(64,64),np.array(p.databytecounts).reshape(64,64))
    return hdr[u]
def block(u,band,ti):
    o,b=header(u)
    if b[band,ti]<200: return np.full((1024,1024),-128,np.int8)
    raw=zstandard.ZstdDecompressor().decompress(get(u,o[band,ti],o[band,ti]+b[band,ti]-1),max_output_size=1<<21)
    return np.frombuffer(raw,np.int8).reshape(1024,1024)
def plan(r):
    rng=np.random.default_rng(zlib.crc32(r.id.encode()))
    if pd.notna(r.plat): la,lo=r.plat,r.plon
    else:
        j=rng.uniform(-0.2,0.2,2)*r.width; la=r.lat+j[0]/111320; lo=r.lon+j[1]/(111320*np.cos(np.radians(r.lat)))
    cand=idx[(idx.year==2025)&(idx.xw<=lo)&(idx.xe>=lo)&(idx.ys<=la)&(idx.yn>=la)]
    best=None
    for t in cand.itertuples():
        x,y=Transformer.from_crs(4326,t.crs,always_xy=True).transform(lo,la)
        m=min(x-t.w,t.e-x,y-t.s,t.n-y)
        if best is None or m>best[0]: best=(m,t,x,y)
    if best is None: return None
    _,t,x,y=best; W=int(r.width//10); W+=W%2
    c0=int((x-t.w)//10)-W//2; r0=int((y-t.s)//10)-W//2   # bottom-up row
    return dict(key=r.key,crs=t.crs,zone=t.utm_zone,tw=t.w,ts=t.s,c0=c0,r0=r0,W=W,clat=la,clon=lo)
def fetch(pl,year,ex):
    out=f"aef/{pl['key']}_{year}.npy"
    if os.path.exists(out): return
    t=idx[(idx.year==year)&(idx.utm_zone==pl['zone'])&(idx.w==pl['tw'])&(idx.s==pl['ts'])]
    if len(t)==0: print('no tile',pl['key'],year,flush=True); return
    u=t.path.iloc[0].replace('s3://us-west-2.opendata.source.coop/','https://data.source.coop/')
    W,c0,r0=pl['W'],pl['c0'],pl['r0']; a=np.full((64,W,W),-128,np.int8)
    c1,r1=max(c0,0),max(r0,0); c2,r2=min(c0+W,8192),min(r0+W,8192)
    if c2<=c1 or r2<=r1: return
    header(u); jobs=[]
    for tr in range(r1//1024,(r2-1)//1024+1):
        for tc in range(c1//1024,(c2-1)//1024+1):
            for b in range(64): jobs.append((b,tr,tc,ex.submit(block,u,b,tr*8+tc)))
    for b,tr,tc,f in jobs:
        blk=f.result()
        ra,rb=max(r1,tr*1024),min(r2,tr*1024+1024); ca,cb=max(c1,tc*1024),min(c2,tc*1024+1024)
        a[b,ra-r0:rb-r0,ca-c0:cb-c0]=blk[ra-tr*1024:rb-tr*1024,ca-tc*1024:cb-tc*1024]
    np.save(out,a[:,::-1,:])   # flip to north-up
plans=[p for p in (plan(r) for r in al.itertuples()) if p]
json.dump(plans,open('plans.json','w'))
print(len(plans),'plans',flush=True)
ex=ThreadPoolExecutor(20); t0=time.time()
for y in YEARS:
    with ThreadPoolExecutor(3) as outer:
        list(outer.map(lambda p: fetch(p,y,ex), plans))
    print('year',y,'done',round(time.time()-t0),flush=True)
