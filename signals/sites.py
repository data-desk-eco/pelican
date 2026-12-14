import duckdb, numpy as np, pandas as pd
c=duckdb.connect(); c.sql("load spatial; set geometry_always_xy=true")
P='/home/user/pelican/'
c.sql("create table st as select id,kind,hectares,lat,lon,st_astext(geometry) wkt from 'data-desk_sites_data.parquet' where id like 'OSM:%' and geometry is not null and st_isvalid(geometry)")
size={"compressor_station":1000,"oil_gas_facility":1000,"well_pad":1000,"pump_station":1150,"processing_plant":2200,"lng_terminal":2400,"coal_terminal":3150,"landfill":4400,"power_plant":4400,"oil_terminal":6000,"chemical_plant":9000,"coal_mine":9000,"refinery":9000,"steel_plant":9000}
# train: inspected single-site outlines, not validation
tr=c.sql(f"""select s.*, 'train' split, null::double plat, null::double plon, null::double pelican from st s
  where id in (select id from '{P}training/labels.parquet' where phase='data' and not val)
  qualify row_number() over (partition by kind order by hash(id)) <= 8""").df()
# test 1: the 309 reframed catalogue points with an OSM reference
t1=c.sql(f"""select s.id, r.kind, s.hectares, s.lat, s.lon, s.wkt, 'test309' split, p.lat plat, p.lon plon, f.iou pelican, r.id cid
  from '{P}benchmarks/run.csv' r join '{P}benchmarks/reframed.csv' f using(id) join '{P}benchmarks/run.parquet' p using(id) join st s on s.id=r.osm
  qualify r.kind<>'pump_station' or row_number() over (partition by r.kind order by hash(r.id))<=45""").df()
print('309 refs found in sites table:', c.sql(f"select count(*), countif(s.id is not null) from '{P}benchmarks/run.csv' r left join st s on s.id=r.osm where r.osm is not null").fetchall())
# test 2: the 60 framing sites, with two observations each
fr=c.sql(f"""with f as (select site, any_value(kind) kind, avg(iou) filter (framing=(select max(framing) from '{P}benchmarks/framing.csv' where framing like '%zoom%' and framing not like '%ring%')) pel from '{P}benchmarks/framing.csv' group by 1)
  select * from f""").df()
print(c.sql(f"select framing,count(*),avg(iou) from '{P}benchmarks/framing.csv' group by 1").fetchall())
obs=c.sql(f"""select d.site_id, d.id, d.kind okind, d.lat, d.lon from 'data-desk_source_site_detections.parquet' d
  where d.rule='inside' and d.kind in ('flare','plume') and d.site_id in (select distinct site from '{P}benchmarks/framing.csv')""").df()
rows=[]
for sid,g in obs.groupby('site_id'):
    g=g.drop_duplicates(['lat','lon']); 
    if len(g)<2: continue
    la,lo=g.lat.values,g.lon.values; D=np.hypot((la[:,None]-la)*111320,(lo[:,None]-lo)*111320*np.cos(np.radians(la.mean())))
    i,j=np.unravel_index(D.argmax(),D.shape); rows.append((sid,la[i],lo[i],la[j],lo[j],D[i,j]))
ob=pd.DataFrame(rows,columns='id plat plon plat2 plon2 sep'.split())
t2=c.sql("select s.id,s.kind,s.hectares,s.lat,s.lon,s.wkt,'framing' split from st s").df().merge(ob,on='id').merge(fr.rename(columns={'site':'id','pel':'pelican'})[['id','pelican']],on='id')
print(len(tr),len(t1),len(t2))
al=pd.concat([tr,t1,t2],ignore_index=True)
al['width']=al.kind.map(size).fillna(3000).clip(upper=4400)
al.to_parquet('sitelist.parquet'); print(al.groupby(['split','kind']).size().unstack(0).fillna(0).astype(int)); print(al.groupby('split').hectares.describe())
