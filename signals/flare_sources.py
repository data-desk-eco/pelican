import duckdb, numpy as np, pandas as pd
from sklearn.cluster import DBSCAN
c=duckdb.connect(); c.sql("load spatial; set geometry_always_xy=true")
c.sql("""create table st as select id sid,kind,hectares,method,geometry g from 'data-desk_sites_data.parquet'
  where geometry is not null and st_isvalid(geometry) and method in ('osm','catalogue') and id like 'OSM:%'""")
c.sql("create index sidx on st using rtree(g)")
c.sql("""create table d as select row_number() over () i, lat,lon,date,regexp_extract(scene,'_(T[0-9A-Z]{5})_',1) tile, max_b12, radiance, pixels
  from 'data-desk_detections_data.parquet' where kind='flare' and provider='data-desk'""")
c.sql("""create table ds as select d.*, s.sid, s.kind, s.hectares from d join st s on st_contains(s.g, st_point(d.lon,d.lat))
  qualify row_number() over (partition by d.i order by s.hectares)=1""")
df=c.sql("select * from ds").df(); print('detections inside OSM sites',len(df), df.sid.nunique())
# cluster into sources: DBSCAN 25 m
lat0=np.radians(df.lat.values); X=np.c_[df.lat.values*111320, df.lon.values*111320*np.cos(lat0)]
df['src']=DBSCAN(eps=25,min_samples=5).fit_predict(X)
df=df[df.src>=0]
src=df.groupby('src').agg(lat=('lat','median'),lon=('lon','median'),n=('date','nunique'),sid=('sid',lambda s:s.mode()[0]),kind=('kind','first'),ha=('hectares','first'),tile=('tile',lambda s:s.mode()[0])).reset_index()
print('sources',len(src),'sites',src.sid.nunique()); print(src.n.describe())
df.to_parquet('srcdet.parquet'); src.to_parquet('src.parquet')
tiles=c.sql("select tile, count(distinct date) nd from d group by 1").df(); tiles.to_parquet('tiles.parquet')
