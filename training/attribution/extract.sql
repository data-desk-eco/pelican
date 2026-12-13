-- Run from the Pelican root with the Data Desk build path in variable root.
load spatial;
set variable sites_path = getvariable('root') || '/sites.parquet';
set variable detections_path = getvariable('root') || '/source/site_detections.parquet';
create temp table prior as select distinct id from 'training/labels.parquet';
create temp table sites as select id,kind,country,lat,lon,geometry g from read_parquet(getvariable('sites_path')) where id like 'OSM:%';
copy (
  select id,lon,lat,st_asgeojson(g)::json geom from sites semi join prior using(id)
) to 'private/phase3/prior.json' (format json,array);
copy (
  with candidates as (
    select s.id,s.kind,s.country,st_asgeojson(s.g)::json geom,
           list(struct_pack(id:=d.id,provider:=d.provider,kind:=d.kind,lon:=d.lon,lat:=d.lat)
                order by d.id) observations
    from sites s join read_parquet(getvariable('detections_path')) d on s.id=d.site_id
    where d.rule='inside' and d.kind in ('flare','plume')
      and st_isvalid(s.g) and st_geometrytype(s.g)='POLYGON'
      and st_contains(s.g,st_point(d.lon,d.lat))
    group by s.id,s.kind,s.country,s.g
  ) select * from candidates order by id
) to 'private/phase3/candidates.json' (format json,array);
set variable old_sites = getvariable('bank') || '/sites.json';
set variable old_empty = getvariable('bank') || '/empty.json';
copy (
  select distinct id,lon,lat from (
    select id,lon,lat from read_json_auto(getvariable('old_sites'))
    union all select id,lon,lat from read_json_auto(getvariable('old_empty'))
  ) semi join prior using(id)
) to 'private/phase3/legacy.json' (format json,array);
copy (select distinct id from prior order by id) to 'private/phase3/ids.csv';
