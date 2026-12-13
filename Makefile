benchmarks/sheet.jpg: benchmarks/archive.md
	duckdb -bail -f benchmarks/sheet.sql | uv run benchmarks/sheet.py $@

benchmarks/archive.md: benchmarks/archive.sql benchmarks/run.parquet benchmarks/judge.csv
	duckdb -bail -markdown -f $< > $@
