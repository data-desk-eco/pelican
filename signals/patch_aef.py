import duckdb, numpy as np, requests, io, tifffile, zstandard, json, time
from concurrent.futures import ThreadPoolExecutor
D='area/arzew'; pl=json.load(open(f'{D}/plan.json')); WX,WY=pl['WX'],pl['WY']; TW=745760.0
c0=int((pl['x0']-TW)//10); r0=pl['r0']; ex=ThreadPoolExecutor(24)
def get(u,a,b):
    for k in range(5):
        try:
            r=requests.get(u,headers={'Range':f'bytes={a}-{b}'},timeout=90)
            if r.status_code in (200,206): return r.content
        except Exception: pass
        time.sleep(2+3*k)
for year in (2025,2017,2021):
    u=duckdb.sql(f"select path from 'aef_index.parquet' where year={year} and utm_zone='30N' and utm_west={TW} and utm_south={pl['ts']}").fetchall()[0][0].replace('s3://us-west-2.opendata.source.coop/','https://data.source.coop/')
    p=tifffile.TiffFile(io.BytesIO(get(u,0,400000))).pages[0]; off=np.array(p.dataoffsets).reshape(64,64); bc=np.array(p.databytecounts).reshape(64,64)
    def block(b,ti):
        if bc[b,ti]<200: return np.full((1024,1024),-128,np.int8)
        return np.frombuffer(zstandard.ZstdDecompressor().decompress(get(u,off[b,ti],off[b,ti]+bc[b,ti]-1),max_output_size=1<<21),np.int8).reshape(1024,1024)
    a=np.load(f'{D}/aef_{year}.npy')[:,::-1,:].copy(); c1,r1=max(c0,0),max(r0,0); c2,r2=min(c0+WX,8192),min(r0+WY,8192); jobs=[]
    for tr in range(r1//1024,(r2-1)//1024+1):
        for tc in range(c1//1024,(c2-1)//1024+1):
            for b in range(64): jobs.append((b,tr,tc,ex.submit(block,b,tr*8+tc)))
    for b,tr,tc,f in jobs:
        blk=f.result(); ra,rb=max(r1,tr*1024),min(r2,tr*1024+1024); ca,cb=max(c1,tc*1024),min(c2,tc*1024+1024)
        sub=blk[ra-tr*1024:rb-tr*1024,ca-tc*1024:cb-tc*1024]; dst=a[b,ra-r0:rb-r0,ca-c0:cb-c0]; m=dst==-128; dst[m]=sub[m]
    np.save(f'{D}/aef_{year}.npy',a[:,::-1,:]); print(year,(a[0]!=-128).mean().round(3),flush=True)
