load spatial;
copy (
  select kind, view, st_asgeojson(geometry) -> 'coordinates' -> 0 ring
  from (select *, row_number() over (partition by kind order by c, hash(id)) n
        from (select *, row_number() over (partition by kind, country
                order by hash(id)) c
              from 'benchmarks/run.parquet' where geometry is not null))
  order by n, kind limit 64
) to '/dev/stdout' (format json);
