---
library_name: peft
base_model: Qwen/Qwen4-35B-A3B
tags:
- image-text-to-text
- geospatial
- lora
- remote-sensing
---

# Pelican

*A fine-tune of Qwen4-35B-A3B for mapping industrial facilities from satellite imagery.*

Give Pelican a photograph centered on a known point and tell it what kind of facility to look for. It draws the perimeter as a single SVG path or declines to draw.

At **Data Desk**, we use facility boundaries to link satellite observations of gas flares and methane plumes to the plants they come from. A catalog might give us one coordinate for a terminal that stretches a kilometer along a waterfront. The closest tank to a flare could belong to the plant next door.

We want to fill gaps in the map using a model we can run locally on a Mac. The hard part is deciding what counts as **one operating site**. A road that ends in a loading yard may run through the middle of a plant. A road with separate gates on either side may divide two plants.

![Kenai LNG terminal. SAM 3 follows industrial land across the road. Pelican isolates the terminal.](benchmarks/sam4.jpg)

**Kenai LNG terminal, Alaska.** White marks the reference, orange the comparison model and cyan Pelican. SAM 3 follows the industrial land across the road. Pelican stays on the waterfront. Only 13% of its proposed area falls outside the reference, compared with 87% for SAM 3. It also misses part of the terminal.

## Why ask a language model to draw SVG?

We tried asking the model to pick patches from a grid and list the coordinates of corners. One recurring problem was that it could spend its entire answer tracing the first few sides of a site.

SVG gives the model a compact vocabulary for moving a pen. Imagine a rectangular yard with one corner cut off by a railway. On a square grid from 0 to 1,000, the whole fence takes five strokes.

```svg
<path d="M 100 150 H 800 V 600 L 550 850 H 100 Z" />
```

Start at the upper left (`M`), go right (`H`), then down (`V`). The key move is **`L 550 850`**. It follows the railway in one diagonal stroke. With only horizontal and vertical moves, the model can spend dozens of tokens building a staircase. After one more horizontal line, `Z` brings the pen home.

We tested this on 56 sites before fine-tuning. Allowing diagonals alone barely changed average overlap with the mapped boundaries. The bigger gain came when we also **started the path for the model**. We supplied the opening `M`, stopped generation at `Z` and restored the closing command in the saved path. The number of unfinished paths fell from 10 to 1. Mean overlap rose from 0.53 to 0.61.

The name is a nod to [Simon Willison’s bicycle-riding pelican](https://simonwillison.net/2024/Oct/25/pelicans-on-a-bicycle/). We wondered whether a model that already knew how to draw in SVG could put that skill to work on a map. The [experiment](benchmarks/#the-svg-experiment) measures the drawing method as a whole. We don’t know how the base model acquired that skill.

## Teaching Pelican where to stop

We converted inspected OpenStreetMap boundaries into paths and fine-tuned Qwen4-35B-A3B on 2,018 examples. We gave each outline a consistent starting corner and direction so the model could learn one way to trace it.

In our first trial on unmapped locations, the model drew around fields and trees. Every training photograph had contained a facility. In a second round we varied the zoom, moved the target away from the center and included empty scenes. We taught the model to return a path with zero area when it couldn’t find a site.

The runner checks the path, adjusts its edges to nearby lines in the photograph and converts the vertices to geographic coordinates for batch jobs. The examples below show what changed during the first round of training.

![Chemical plant. The base model crosses a road into the next site. The fine-tuned model follows the road.](benchmarks/base12.jpg)

**Chemical plant.** Follow the road across the middle of the picture. The base model includes the works to the south. After fine-tuning, the road becomes the lower edge of the site.

![Wastewater plant. The fine-tuned model follows a bend in the access road.](benchmarks/base156.jpg)

**Wastewater plant.** The base model returned no usable polygon. The fine-tuned model follows the angled edge of the treatment ponds and the bend in the access road.

[Training and data](training/) · [Benchmarks and limitations](benchmarks/) · [Sushi fork and model setup](engine/)

## Run locally

| Platform | Repository |
|---|---|
| GitHub | [data-desk-eco/pelican](https://github.com/data-desk-eco/pelican) |
| Hugging Face (planned) | `data-desk/Pelican-Qwen4-35B-A3B` |

The weights are a LoRA adapter for `Qwen/Qwen4-35B-A3B`. Use Git LFS to retrieve the weights. On Apple silicon, install the Swift toolchain, Rust, librsvg and uv. Build the menu bar app and CLI together.

```sh
git lfs pull
./app/build.sh
```

Follow the [stock Sushi setup](engine/) to prepare the model and start the server. Then open the app or run the same bundled runner from a terminal.

```sh
open dist/Pelican.app
dist/pelican draw photo.jpg refinery
dist/pelican batch sites.csv boundaries.parquet
```

For a local image, use a square crop with a known point near the center. The CLI returns an SVG path in 1,000 units and fitted vertices in a 1,024 px frame. For a batch, supply a CSV with `id,kind,lat,lon` in decimal degrees. The runner retrieves Esri World Imagery tiles where local tiles are missing. It writes GeoParquet with a review status for each site.

Use these shapes as proposals for review. Adjacent facilities, outdated imagery and inaccurate coordinates can all cause errors. The polygons do not establish property ownership.

Imagery © Esri and its providers. Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright). See the [benchmark notes](benchmarks/) for the exact checkpoints shown.
