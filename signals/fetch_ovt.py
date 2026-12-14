import duckdb, json, os, time
from pyproj import Transformer
plans=json.load(open('plans.json')); files=json.load(open('overture_files.json'))
c=duckdb.connect(); c.sql("load httpfs; load spatial; set enable_object_cache=true; set http_keep_alive=true; set geometry_always_xy=true")
for pl in plans:
    out=f"osm/{pl['key']}.json"
    if os.path.exists(out): continue
    W=pl['W']; x0=pl['tw']+pl['c0']*10; y0=pl['ts']+pl['r0']*10
    t=Transformer.from_crs(pl['crs'],4326,always_xy=True)
    xs,ys=t.transform([x0,x0+W*10,x0,x0+W*10],[y0,y0,y0+W*10,y0+W*10])
    bb=f"bbox.xmin<{max(xs)} and bbox.xmax>{min(xs)} and bbox.ymin<{max(ys)} and bbox.ymax>{min(ys)}"
    for k in range(3):
        try:
            rows=c.execute(f"""select 'seg' src, subtype, class, len(list_filter(coalesce(access_restrictions,[]), lambda x: x.access_type='denied' and x."when" is null))>0 priv, st_astext(geometry) wkt from read_parquet(?) where {bb}""",[files['segment']]).fetchall()
            rows+=c.execute(f"select 'infra' src, subtype, class, false, st_astext(geometry) from read_parquet(?) where {bb} and subtype in ('barrier','pipeline','power','tower','utility')",[files['infra']]).fetchall()
            rows+=c.execute(f"select 'water' src, subtype, class, false, st_astext(geometry) from read_parquet(?) where {bb} and subtype in ('river','canal','stream')",[files['water']]).fetchall()
            json.dump(rows,open(out,'w')); break
        except Exception as e: print('retry',pl['key'],str(e)[:120],flush=True); time.sleep(5)
print('done',flush=True)
