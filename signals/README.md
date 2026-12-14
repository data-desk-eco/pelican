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

## Arzew and Bethioua without a model

A 12.5 by 7.5 km window on the Algerian coast holds ten archive outlines. `area.py` computes per-pixel history layers from 218 clear Sentinel-2 dates and annual Landsat. `area_mser.py` scores each pixel for quietness, meaning little seasonal swing and few temporary events. It keeps the regions whose area changes least as the quietness threshold moves. No seed, label or reference takes part in the choice.

| Method | Mean IoU, ten outlines |
|---|---:|
| Persistent nodes of the merge tree | 0.18 |
| Quiet land at one fixed threshold | 0.54 |
| Stable quiet regions, capped at 300 ha | 0.61 |
| Best merge tree node, chosen with the reference | 0.65 |
| Best quietness threshold per site, chosen with the reference | 0.71 |

![Quietness and stable regions at Arzew](arzew/regions.jpg)

***Arzew and Bethioua, Algeria.*** *The middle panel shows quietness. The bottom panel shows the stable regions in colour against the archive outlines in white.*

Nine outlines score between 0.56 and 0.80. The Kahrama power plant merges with its neighbours. Towns are also quiet, so the method does not tell industry from housing. We chose the thresholds and the size cap while looking at this one area.

[The history layers](arzew/layers.jpg) show seasonal swing, temporary events and the year of lasting change.

## The same settings at four other areas

`quiet.py` repeats the quietness method from Sentinel-2 alone, with the Arzew settings unchanged. It also clusters the archive's Sentinel-2 flare detections into sources and checks whether sources at one mapped site fall in one region.

| Area | Outlines | Mean IoU | Best threshold per site | Same-site pairs joined | Different-site pairs split |
|---|---:|---:|---:|---:|---:|
| Arzew, Algeria | 10 | 0.61 | 0.71 | 94% | 99% |
| Altamira, Mexico | 7 | 0.47 | 0.59 | 79% | 95% |
| Bahía Blanca, Argentina | 9 | 0.32 | 0.44 | 82% | 94% |
| Lake Charles, United States | 18 | 0.31 | 0.41 | | |
| Asaluyeh, Iran | 17 | 0.00 | 0.05 | 0% | 100% |

![Quietness and stable regions at five areas](quiet_sites.jpg)

***Five areas.*** *The columns show Esri imagery with archive outlines, quietness, and the stable regions with flare sources as yellow dots.*

At Asaluyeh the desert is as quiet as the plants, so no facility separates. At Lake Charles the large complexes break into process blocks. The pair counts come from three to six sites in each area. [quiet_sites.csv](quiet_sites.csv) lists every outline.

## Files

- `flare_sources.py` and `flare_pairs.py` cluster archive flare detections into sources and score co-detection.
- `sites.py` starts the site list. [sitelist.parquet](sitelist.parquet) is the list used, with the held-out catalogue points added. [plans.json](plans.json) gives each site's 10 m grid.
- `fetch_aef.py`, `fetch_ls.py`, `fetch_ovt.py` and `fetch_s2.py` download embeddings, Landsat, Overture and Sentinel-2 windows.
- `feat.py` builds per-pixel features relative to a seed. `run.py` trains the ablation and writes [ablation.parquet](ablation.parquet).
- `sync.py` runs the synchrony test and writes [synchrony.parquet](synchrony.parquet).
- `seedless.py` builds a merge tree at each site and writes [seedless.parquet](seedless.parquet). `fig_seedless.py` draws the sheet.
- `fetch_area.py` and `patch_aef.py` download one focus area. `area.py`, `area_quiet.py`, `area_mser.py` and `area_fig.py` process it. `quiet.py` and `quiet_fig.py` run the Sentinel-2 version at any area.

## Limits

The supervised model classifies pixels one at a time at 10 m and takes the connected region around the seed. Sites over 4.4 km wide are clipped. The synchrony score uses one seed at the centre of each site and 31 sites of five types. Thresholding the synchrony map with Otsu's method gives IoU 0.17. The best threshold chosen with the reference gives 0.57. The merge tree score also uses the reference to choose the node, so it is an upper bound. It excludes five sites where the reference is under 0.5 ha or fills more than half the window, because a tree matches those by chance.

The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind. Imagery © Esri and its providers. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright) and Overture Maps Foundation.
