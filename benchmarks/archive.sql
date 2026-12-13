install h3 from community;
load h3;
load spatial;
load httpfs;
set geometry_always_xy = true;
create macro a(g) as st_area_spheroid(g) / 1e4;
create macro archive(p) as
  'https://s3.WAW3-2.cloudferro.com/data-desk-archive/' || p;
create temp table run as
select *, h3_latlng_to_cell_string(lat, lon, 1) cell, geometry g
from 'benchmarks/run.parquet';
set variable cells = (select list(distinct archive(
  'osm/infrastructure/cell=' || cell || '/data.parquet')) from run);
create temp table osm as
select r.id, o.id osm, o.kind osm_kind, o.geometry o
from read_parquet(getvariable('cells')) o
join run r on st_contains(o.geometry, st_point(r.lon, r.lat))
where o.kind in ('pipeline_station', 'pumping_station', 'compressor_station',
                 'industrial', 'works', 'power_plant')
  and o.id not in (select id from 'training/labels.parquet')
qualify row_number() over (partition by r.id order by st_area(o.geometry)) = 1;
create temp table sam as
select unnest(sources) id, fault sam_fault, geometry s
from read_parquet(archive('data-desk/source/outlines.parquet'))
where outcome = 'refused' and fault in ('too_large', 'too_small');
copy (
  select id, kind, country, draws, g is not null drawn, ok, fault,
         judged_kind,
         round(a(g), 2) hectares,
         round(st_distance(st_transscale(g, -lon, -lat,
           111320 * cos(radians(lat)), 111320), st_point(0, 0))) point_m,
         osm, osm_kind, round(a(o), 2) osm_hectares,
         round(1 - a(st_intersection(g, o)) / a(g), 3) spill,
         round(1 - coalesce(a(st_intersection(g, o)), 0) / a(o), 3) missed,
         round(case when o is not null then coalesce(
           a(st_intersection(g, o)) / a(st_union(g, o)), 0) end, 3) iou,
         sam_fault, round(a(s), 2) sam_hectares,
         round(a(st_intersection(g, s)) / a(g), 3) in_sam
  from run left join osm using (id) left join sam using (id)
  left join 'benchmarks/judge.csv' using (id)
  order by id
) to 'benchmarks/archive.csv';
create temp table t as from 'benchmarks/archive.csv';
select coalesce(kind, 'all') kind, count(*) sites, countif(drawn) drawn,
       countif(ok) ok, round(countif(ok) / countif(drawn), 3) ok_share,
       countif(fault = 'too_large') too_large,
       countif(fault = 'too_small') too_small,
       countif(fault = 'wrong_place') wrong_place,
       countif(fault = 'not_a_facility') not_a_facility,
       round(median(hectares), 1) hectares, countif(point_m = 0) on_point,
       countif(point_m <= 100) within_100_m
from t group by rollup (kind) order by sites desc;
select coalesce(fault, 'abstained') fault, count(*) sites,
       countif(point_m = 0) on_point, round(median(hectares), 1) hectares,
       count(osm) osm, round(avg(iou), 3) iou
from t group by all order by sites desc;
select coalesce(kind, 'all') kind, count(*) sites, countif(drawn) drawn,
       round(avg(spill), 3) spill, round(avg(missed), 3) missed,
       round(avg(iou), 3) iou, round(avg(iou) filter (drawn), 3) drawn_iou
from t where osm is not null group by rollup (kind) order by sites desc;
select sam_fault, count(*) sites, countif(drawn) drawn, countif(ok) ok,
       round(countif(ok) / countif(drawn), 3) ok_share,
       countif(hectares < sam_hectares) smaller,
       round(median(hectares / sam_hectares), 2) area_ratio,
       round(median(in_sam), 3) in_sam
from t where sam_fault is not null group by all order by all;
