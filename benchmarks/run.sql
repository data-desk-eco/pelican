install h3 from community;
load h3;
load spatial;
load httpfs;
set geometry_always_xy = true;
create macro a(g) as st_area_spheroid(g) / 1e4;
create macro archive(p) as
  'https://s3.WAW3-2.cloudferro.com/data-desk-archive/' || p;
create temp table run as
select id, kind, lat, lon, geometry g from 'benchmarks/run.parquet';
set variable cells = (select list(distinct archive('osm/infrastructure/cell='
  || h3_latlng_to_cell_string(lat, lon, 1) || '/data.parquet')) from run);
create temp table osm as
select r.id, o.id osm, o.geometry o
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
  select id, kind, g is not null drawn, ok, fault, judged_kind,
         round(a(g), 2) hectares,
         round(st_distance(st_transscale(g, -lon, -lat,
           111320 * cos(radians(lat)), 111320), st_point(0, 0))) point_m,
         osm, round(1 - a(st_intersection(g, o)) / a(g), 3) spill,
         round(1 - coalesce(a(st_intersection(g, o)), 0) / a(o), 3) missed,
         round(case when o is not null then coalesce(
           a(st_intersection(g, o)) / a(st_union(g, o)), 0) end, 3) iou,
         sam_fault, round(a(s), 2) sam_hectares
  from run left join osm using (id) left join sam using (id)
  left join 'benchmarks/judge.csv' using (id)
  order by id
) to 'benchmarks/run.csv';
select coalesce(kind, 'all') kind, count(*) sites, countif(drawn) drawn,
       countif(ok) accepted, count(osm) mapped, round(avg(iou), 3) iou
from 'benchmarks/run.csv' group by rollup (kind) order by sites desc;
