# Facility attribution pilot

The benchmark asks whether Pelican links two emissions observations from the same site and keeps neighbours apart. Reference labels are provisional. They come from spatial joins in the Data Desk archive and can inherit errors in source locations and OSM boundaries. The flare and plume observations span providers and years. These are archive records, not a dedicated Sentinel-2 test.

## Prepare the split

Run from the Pelican root with DuckDB Spatial, Python 3.11+, NumPy, SciPy, Pillow, scikit-image and Shapely. Set DATA_DESK to the directory containing sites.parquet and source/site_detections.parquet. ORIGINAL_BANK points to the original training metadata with sites.json and empty.json. The latter covers prior site IDs missing from the current archive. Keep a separate copy of the private split before rebuilding against a new archive.

```sh
mkdir -p private/phase3
duckdb -bail -cmd "set variable root='$DATA_DESK'; set variable bank='$ORIGINAL_BANK'" -f training/attribution/extract.sql
python3 training/attribution/split.py
python3 training/attribution/review.py
python3 training/attribution/test_score.py
```

Open private/phase3/review.html to inspect the references and export decisions. Decisions are separate from the original split. Keep rejected sites quarantined. Only reviewed positives should become training labels. Repeated observations of a single OSM polygon can belong to different operations, and separate polygons can belong to the same operation.

- Use valid OSM polygons with flare or plume origins strictly inside them. Exclude the two earlier Burnoff pilot regions. Exclude every previous training and validation ID. A conservative distance check reserves a 2 km gap between evaluation and both training pools using bounding circles, with a point fallback for historical locations. This separates site footprints but cannot guarantee that every background pixel of wide crops is unseen.
- For distinct-site pairs, select disjoint oil and gas polygons with nearest observations 50–800 m apart. Each site occurs in only one pair. For same-site pairs, prefer a flare and plume separated by at least 50 m, then maximise separation. Sample 150 oil and gas pairs and 50 others, in deterministic hashed site order.
- The initial six pairs are development examples. Exclude them from final metrics. Freeze pairs.json and reference.json across models. The benchmark is enriched for ambiguous sites. A high score does not estimate population precision. Measure abstention correctness separately on known negatives.
- training_pairs.csv is a shortlist from train_pool.json. It contains pending labels and no imagery. The split has no dependency on the old viewer or a running Modal job.

## Evaluate a checkpoint

With the local Pelican server running, use a new tag for each checkpoint.

```sh
uv run training/attribution/evaluate.py step1844
python3 training/attribution/score.py step1844
```

The default covers only six pilot pairs. Supply explicit space-separated pair numbers with `--pairs` for additional cases. The script caches source-centred frames and alternates condition order. Each pair costs four local generations. The same facility-type clue goes to both conditions. Marked inputs also receive a source-specific instruction. Comparisons measure the combined effect. The fixed ground widths use the type defaults and fallbacks in evaluate.py. No reference geometry controls the crop. Fit both drawings on the original unmarked pixels.

The gallery and scores.csv include complete pairs only. The strict rule requires polygon IoU ≥ 0.5 and both points inside both polygons. The relaxed rule permits 20 m outside. Track same-site recall, distinct-site false merges, declines, wrong-neighbour selections and individual reference IoU separately. A wrong-neighbour flag means at least 0.5 IoU with the other polygon and less than 0.1 with the intended polygon. An invalid or declined drawing has zero overlap and cannot link. IoU is planar on local longitude/latitude coordinates and distances use a local latitude correction.

Imagery © Esri and its providers. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

## Prepare the marked bank

Run from the repo root in the same Python environment. The split files and the original phase-two bank under private/bank are inputs. Use imagery licensed for the intended use. Set TILE_ROOTS to colon-separated tile directories with z/x/y.jpg files. Missing tiles are downloaded into private/phase3/tiles.

```sh
python3 training/attribution/prepare.py plan
python3 training/attribution/prepare.py all
python3 training/attribution/neighbour_views.py
```

The inspection command sends numbered image sheets to Claude Opus 5.5 via the signed-in Claude CLI. It consumes Claude usage. Each row in screen.jsonl records the sheet, tile, model, decision and reason. Repeating the command retries missing sheets. The screen excludes unclear cases and checks whether a proposed polygon and the approximate observations plausibly belong together. Its decisions are provisional.

```sh
python3 training/attribution/inspect_sites.py
python3 training/attribution/pack.py
```

For the negative pool, the optional `inspect_sites.py --negative` screen produced incomplete results. We visually screened 700 thumbnails from the original pool, excluded disputed examples and retained 476 paths in [blank-images.txt](blank-images.txt). The packer samples 400 of these. A blank label means no clear target near the centre. It does not certify the absence of industrial activity.

Packing takes the retained sites, checks simplified SVG validity and overlap (minimum 0.92), and rejects source points over five SVG units beyond a simplified edge. Target views include two sources on a common crop, shifted crops and pairs of neighbouring sites where the same background has two different targets. The packer uses centre markers on a subset of old blank examples and retains unmarked examples. The 48 loss-validation images come from 24 separate source sites outside the benchmark. Validation loss alone does not measure attribution. The resulting private/phase3/phase3.tar includes the manifest, prefix and images. Training uses no teaching pairs.

To use an existing volume with the model under /model and the original adapter under /runs/run3/adapter-1844, upload the tar under a new name. Choose an unused run tag. The second command starts a paid H200 job with a 45-minute execution timeout, periodic checkpoints and no application retries.

```sh
uvx modal volume put "$PELICAN_VOLUME" private/phase3/phase3.tar /bank/phase3.tar
PELICAN_VOLUME="$PELICAN_VOLUME" uvx modal run --detach training/train.py::phase3 --archive phase3 --tag phase3a
```

The time limit includes unpacking and initialisation inside the function. The trainer adjusts the step target after warm-up and reserves time for validation and saving. A run can end before one epoch. The timeout is not a billing cap.
