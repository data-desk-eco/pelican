# Satellite signals for facility segmentation

Exploratory tests of whether open satellite data can separate one facility from its surroundings without high-resolution imagery. The scripts are scratch code from one session. They read and write in the current directory and expect the archive tables named in `sites.py`.

## What was tested

| Test | Data | Result |
|---|---|---|
| Flare co-activity | 2,190 Sentinel-2 hot sources at 174 OSM sites | Does not separate sites. AUC 0.43–0.56 against 0.70 for distance. |
| Supervised pixel model | AlphaEarth embeddings, Landsat 1984–2025, Overture roads, 126 training sites | Pixel AUC 0.97. Mean IoU 0.45 on 59 framing sites, where Pelican scores 0.64. |
| Unsupervised event synchrony | About 220 Sentinel-2 dates at each of 31 sites | AUC 0.87 among pixels at the same distance from the seed. Distance scores 0.63 and raw correlation 0.70. |
| Seedless merge tree | 26 of the same sites | The best node has mean IoU 0.66 with the reference. A tree built from position alone gives 0.47 and raw time series 0.68. Pelican scores 0.65 at these sites. |

![Event synchrony with the seed pixel at eight sites](synchrony.jpg)

***Eight test sites.*** *The top row shows Esri imagery with the OpenStreetMap reference. The bottom row shows how closely each pixel's Sentinel-2 change events coincide with those at the marked point.*

![The merge tree at six sites](seedless.jpg)

***Six test sites.*** *The columns show the reference, the tree cut into 40 segments, the nested nodes around the centre point and the node that best matches the reference.*

## Files

- `flare_sources.py` and `flare_pairs.py` cluster archive flare detections into sources and score co-detection.
- `sites.py` starts the site list. [sitelist.parquet](sitelist.parquet) is the list used, with the held-out catalogue points added. [plans.json](plans.json) gives each site's 10 m grid.
- `fetch_aef.py`, `fetch_ls.py`, `fetch_ovt.py` and `fetch_s2.py` download embeddings, Landsat, Overture and Sentinel-2 windows.
- `feat.py` builds per-pixel features relative to a seed. `run.py` trains the ablation and writes [ablation.parquet](ablation.parquet).
- `sync.py` runs the synchrony test and writes [synchrony.parquet](synchrony.parquet).
- `seedless.py` builds a merge tree at each site and writes [seedless.parquet](seedless.parquet). `fig_seedless.py` draws the sheet.

## Limits

The supervised model classifies pixels one at a time at 10 m and takes the connected region around the seed. Sites over 4.4 km wide are clipped. The synchrony score uses one seed at the centre of each site and 31 sites of five types. Thresholding the synchrony map with Otsu's method gives IoU 0.17. The best threshold chosen with the reference gives 0.57. The merge tree score also uses the reference to choose the node, so it is an upper bound. It excludes five sites where the reference is under 0.5 ha or fills more than half the window, because a tree matches those by chance.

The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind. Imagery © Esri and its providers. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and Overture Maps Foundation.
