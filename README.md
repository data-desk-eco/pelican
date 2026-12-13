---
library_name: peft
base_model: Qwen/Qwen4-35B-A3B
tags:
- image-text-to-text
- geospatial
- lora
- remote-sensing
---

# Pelican-35B-A3B

Pelican draws the perimeter of one industrial facility from a satellite image. Give it a point and a facility type. It returns a closed SVG path or declines to draw.

![Kenai LNG terminal. SAM 3 follows industrial land across the road. Pelican isolates the terminal.](benchmarks/sam4.jpg)

**Kenai LNG terminal, Alaska.** The white line marks the reference site. SAM 3 follows the industrial land across the road. Pelican stays on the waterfront. Only 13% of its proposed area falls outside the reference, compared with 87% for SAM 3. It also misses part of the terminal.

## What the model learned

![Chemical plant. The base model crosses a road into the next site. The fine-tuned model follows the road.](benchmarks/base12.jpg)

**Chemical plant.** Follow the road across the middle of the picture. The base model includes the works to the south. After fine-tuning, the road becomes the lower edge of the site.

![Wastewater plant. The fine-tuned model follows a bend in the access road.](benchmarks/base156.jpg)

**Wastewater plant.** The base model returned no usable polygon. The fine-tuned model follows the angled edge of the treatment ponds and the bend in the access road.

The adapter was trained on Qwen4-35B-A3B in two phases. The first taught the model to draw compact paths. The second introduced off-center locations, variable zoom and empty scenes. The runner adjusts the draft to nearby image edges.

[Training and data](training/) · [Benchmarks and limitations](benchmarks/) · [Sushi fork and model setup](engine/)

## Run locally

This repository contains a PEFT adapter. Use Git LFS to retrieve the weights. On Apple silicon, install the Swift toolchain, Rust, librsvg and uv. Build the menu bar app and CLI together.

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
