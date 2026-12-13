---
license: apache-2.0
library_name: peft
base_model: Qwen/Qwen4-35B-A3B
pipeline_tag: image-text-to-text
tags:
- lora
- geospatial
- remote-sensing
---

# <img src="app/Pelican.svg" width="40" align="top"> *PELICAN*

Pelican is a [LoRA
adapter](https://en.wikipedia.org/wiki/LoRA_(machine_learning)) for
[Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) that teaches the
model to produce outlines of industrial facilities from satellite imagery by
generating [SVG](https://en.wikipedia.org/wiki/SVG) paths. The adapter was
trained on one H200 GPU using outlines from OpenStreetMap and high-resolution
satellite imagery from Esri.

Pelican adapts Qwen4 for a specific use case: generating facility boundaries
from catalogue points and emissions observations for use in Data Desk's
[Aerial](https://aerial.datadesk.eco/) map. It is designed to run on one M2
MacBook Air with 24 GB of memory, on a patched build of the
[Sushi](https://github.com/beamivalice/sushi) inference engine and a 2.25 bpw
quantisation. On this setup, a single drawing takes about seven seconds. A
site that needs a second look at a different zoom takes about 17 seconds.

AI labs are widely thought to 'benchmaxx' their models on SVG drawing, partly
as a result of Simon Willison's [pelican on a
bicycle](https://simonwillison.net/2024/Oct/25/pelicans-on-a-bicycle/)
benchmark. This fits with our findings while developing Pelican. We tested
more than a dozen ways of getting a boundary out of the base model: lists of
corners, angled boxes, squares picked from a grid, ASCII sketches, numbered
OpenStreetMap shapes and a box handed to a segmentation model. SVG paths gave
the best outlines.

![Three pump stations. Pelican's outlines closely match the OpenStreetMap references.](benchmarks/outlines.jpg)

***Three pump stations, United States.*** *White marks the OpenStreetMap
reference and cyan Pelican. Intersection over union is 0.91, 0.92 and 0.92.*

## How to use it

On Apple silicon, install the Swift toolchain, Rust, librsvg, uv and Git LFS.
Fetch the weights, then build the menu bar app and the CLI together.

```sh
git lfs pull
./app/build.sh
```

Follow the [Sushi setup](engine/) to build the engine and merge the adapter
into the stock model pack. Then start the server. It draws one site at a time.

```sh
dist/pelican serve dist/Pelican-Qwen4-35B-A3B
```

Open the app, or use the CLI from a second terminal.

```sh
open dist/Pelican.app
dist/pelican draw photo.jpg refinery
dist/pelican batch sites.csv boundaries.parquet
```

`draw` takes a square image with a known point near the centre. It returns
the SVG path and the fitted vertices. `batch` takes a CSV with the columns
`id,kind,lat,lon`, retrieves Esri World Imagery for each point and writes
GeoParquet with a review status for each site.

The training labels cover 21 facility types: cement plant, chemical plant,
coal mine, coal terminal, coke plant, compressor station, field station, gas
storage, gas terminal, landfill, LNG terminal, oil gas facility, oil terminal,
power plant, processing plant, pump station, refinery, spoil heap, steel
plant, wastewater plant and well pad. Other sites carry the generic label
`industrial site`. `batch` accepts the nine types that have a starting width
in [run.py](engine/run.py).

Treat the polygons as proposals for review. Adjacent facilities, outdated
imagery and inaccurate coordinates all cause errors. A polygon does not
establish who owns the land.

## How it works

1. **Frame.** The runner takes a square of imagery around the point, from 1 km
   wide for a compressor station to 5.1 km for a coal mine. It rotates the
   square so that the strongest edges in the picture run level and upright.
2. **Draw.** The model receives the picture, the facility type and a [short
   guide](engine/guide.txt) to deciding where a site ends. The runner starts
   the path with `M` and stops it at `Z`. The model answers with horizontal,
   vertical and diagonal strokes on a grid from 0 to 1,000. A path with zero
   area means that it found no site.
3. **Zoom.** If the drawing touches the edge of the picture, the runner doubles
   the width and asks again. If the drawing is less than a tenth of the width,
   it halves the width. It makes three drawings at most.
4. **Fit.** The runner straightens each side and then moves all the corners
   together to the nearest lines in the picture, in one joint solve around the
   ring. It converts the result to longitude and latitude.

The adapter learned from 2,018 inspected OpenStreetMap outlines. A second
round of training added off-centre targets, varied zoom and empty scenes.
[Training and data](training/) gives the details.

## Why not a segmentation model?

A segmentation model follows what looks alike. The boundary of a facility
depends on how the site operates: a road that ends in a loading yard is inside
the plant, and a road with gates on both sides divides two plants.

Data Desk's archive shows the result. Claude judges have examined 72,833
outlines that SAM 2.1 drew at flares, plumes and catalogue points. They
accepted 24,168 and refused 9,337 as too large. Where a plant is part of a
larger complex, SAM can take in the whole industrial area.

![Kenai LNG terminal. SAM 3 follows industrial land across the road. Pelican isolates the terminal.](benchmarks/kenai.jpg)

***Kenai LNG terminal, Alaska.*** *White marks the reference, orange SAM 3
and cyan Pelican. SAM 3 follows the industrial land across the road. Pelican
stays on the waterfront, but it also misses part of the terminal.*

We ran Pelican on 2,331 catalogue points that had no boundary in the archive.
It drew 1,617 outlines and declined 714 times. A Claude Opus 5.5 judge accepted
1,103 of the outlines, or 68%. At 1,063 of the points, SAM's outline had been
refused as too large. Pelican drew 694 outlines there. The median one covered
28% of the area of SAM's, and the judge accepted 415.

SAM had failed or had not drawn at these points, so the figures do not compare
the two models on equal terms. Pelican is also slower, and it does worse on
large sites. [Benchmarks and limitations](benchmarks/) has the full results
and a [sheet of 64 outlines](benchmarks/sheet.jpg).

Imagery © Esri and its providers. Map data © [OpenStreetMap
contributors](https://www.openstreetmap.org/copyright).

The code and the weights are under the [Apache License 2.0](LICENSE). The
[training labels](training/labels.parquet) derive from OpenStreetMap and are
under the [ODbL](https://opendatacommons.org/licenses/odbl/).
