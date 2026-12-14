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
quantisation. On this setup, a single drawing takes about nine seconds. Most
sites need a second drawing at a closer zoom, so a site takes about 17
seconds.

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

The menu bar app runs on Apple silicon with macOS 15 or later. Download it
from the [latest
release](https://github.com/data-desk-eco/pelican/releases/latest), or build
it with the Swift toolchain and librsvg. The same executable is the CLI, at
`Pelican.app/Contents/MacOS/Pelican`. The commands below use the build
output in `dist`.

```sh
./app/build.sh
```

The app does not contain the engine or the weights. Fetch the adapter with
Git LFS. Then follow the [Sushi setup](engine/) to build the engine and merge
the adapter into the stock model pack. Start the server. It draws one site at
a time.

```sh
git lfs pull
dist/pelican serve dist/pelican-qwen4
```

Open the app, or use the CLI from a second terminal.

```sh
open dist/Pelican.app
dist/pelican draw photo.jpg refinery
dist/pelican batch sites.csv boundaries.geojson
```

`draw` takes a square image with a known point at the centre. It returns
the SVG path and the fitted vertices. `batch` takes a CSV with the columns
`id,kind,lat,lon`, retrieves Esri World Imagery for each point and writes
GeoJSON with a review status for each site. The file is rewritten after
every site. An optional `source` column takes `flare` or `plume` for an
emissions observation. Other points count as catalogue locations.

Each feature has the `id`, `kind`, `lat` and `lon` of its row, and these
properties. A site with no outline has a null geometry.

| Property | Meaning |
|---|---|
| `outcome` | `candidate`, `clipped` (the outline touches the edge of the widest view), `abstained` (no site found) or `invalid` |
| `model` | The adapter and the runner version, for example `pelican-qwen4-0.1.1` |
| `pack` | The model pack that the local server loaded |
| `drawn` | The date of the drawing |
| `path` | The SVG path of the last drawing |
| `draws`, `width` | The number of drawings, and the width of the last view in metres |
| `edge` | True if the outline touches the edge of the view |

The app does the same work from its menu. Enter a latitude and longitude,
choose a site type and select Draw to copy one outline as GeoJSON. Load CSV
draws a whole file. The window button opens the panel in a window that stays
open.

The menu bar shows activity from all clients of the local Sushi server.
The CLI and the Python evaluation scripts also share the latest image and
draft outline with the app. The preview stays in
`~/.cache/pelican/live.json` until replaced. Set `PELICAN_PREVIEW=0`
in their environment to disable preview writes. The first drawing of a
process also sends the guide alone, so that the server keeps it and later
drawings do not compute it again. Set `PELICAN_PRIME=0` to disable this. Other Sushi clients
show activity only.

The training labels cover 21 facility types: cement plant, chemical plant,
coal mine, coal terminal, coke plant, compressor station, field station, gas
storage, gas terminal, landfill, LNG terminal, oil gas facility, oil terminal,
power plant, processing plant, pump station, refinery, spoil heap, steel
plant, wastewater plant and well pad. Other sites carry the generic label
`industrial site`. Fourteen types have a starting width in [the
app](app/Pelican.swift). Other types start at 3 km.

Treat the polygons as proposals for review. Adjacent facilities, outdated
imagery and inaccurate coordinates all cause errors. A polygon does not
establish who owns the land.

## How it works

1. **Frame.** The runner takes a square of imagery around the point, from 1 km
   wide for a compressor station to 9 km for a refinery. It rotates the
   square so that the strongest edges in the picture run level and upright.
   A cyan ring marks the point on the copy that the model sees.
2. **Draw.** The model receives the picture, the facility type and a [short
   guide](engine/guide.txt) to deciding where a site ends. The runner starts
   the path with `M` and stops it at `Z`. The model answers with horizontal,
   vertical and diagonal strokes on a grid from 0 to 1,000. A path with zero
   area means that it found no site.
3. **Zoom.** If the drawing touches the edge of the picture, the runner doubles
   the width and asks again. If the drawing is small in the picture, it
   centres a closer view on the drawing, at least 500 m wide. If the model
   finds no site in a wide view, it tries a third of the width. It makes
   three drawings at most.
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

![Kenai LNG terminal. SAM 3 follows industrial land across the road. Pelican isolates the terminal.](benchmarks/kenai.jpg)

***Kenai LNG terminal, Alaska.*** *White marks the reference, orange SAM 3
and cyan Pelican. SAM 3 follows the industrial land across the road. Pelican
stays on the waterfront, but it also misses part of the terminal.*

Pelican drew 1,617 outlines at 2,331 catalogue points where the Data Desk
archive lacked a boundary. It declined at the other 714. At 309 points with
an OpenStreetMap reference outside the training set, mean intersection over
union was 0.534, counting declines as zero. The current runner scores 0.617
at the same points.

The sample favours sites where SAM had failed or had drawn nothing. It
cannot tell us which model performs better overall. [Benchmarks and
limitations](benchmarks/) covers the reference comparison, the uncertainty
in visual review and a [sample of 64 outlines](benchmarks/sheet.jpg).

Imagery © Esri and its providers. Map data © [OpenStreetMap
contributors](https://www.openstreetmap.org/copyright).

The code and the weights are under the [Apache License 2.0](LICENSE). The
[training labels](training/labels.parquet) derive from OpenStreetMap and are
under the [ODbL](https://opendatacommons.org/licenses/odbl/).
