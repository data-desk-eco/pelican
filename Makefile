benchmarks/sheet.jpg: benchmarks/run.csv
	duckdb -bail -f benchmarks/sheet.sql | uv run benchmarks/sheet.py $@

benchmarks/run.csv: benchmarks/run.sql benchmarks/run.parquet benchmarks/judge.csv
	duckdb -bail -f $<
