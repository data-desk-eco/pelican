# Benchmarks

## A run on 2,331 catalogue points

We ran the step-1,844 adapter on catalogue points that had no boundary in the Data Desk archive. Pelican drew 1,617 outlines and declined 714 times. The sample concentrates on sites where SAM 2.1 had failed or drawn nothing, so it cannot support a head-to-head comparison.

| Facility type | Points | Drawn | Declined |
|---|---:|---:|---:|
| Pump station | 1,126 | 875 | 251 |
| Compressor station | 818 | 528 | 290 |
| Seven other types | 387 | 214 | 173 |
| All | 2,331 | 1,617 | 714 |

OpenStreetMap had a site polygon around 309 points, none of those polygons in the training set. Mean intersection over union (IoU) was 0.534, with each decline scored as zero. IoU divides the area two shapes share by the area they cover together. It measures agreement with the mapped boundary. A mapped parcel and an operating site can differ.

The run used the lab’s abliterated 2.25 bpw Sushi pack. The recommended stock Beamster pack has not been benchmarked.

[Every point](run.csv) has its scores and first-pass verdict. [A sheet of 64 outlines](sheet.jpg) shows a sample taken in hash order across types and countries. `make benchmarks/run.csv` repeats the scoring from the [saved outlines](run.parquet) and the public archive.

### How reliable is visual review?

Claude Opus 5.5 inspected the imagery nine outlines at a time. It accepted 1,103 drawings on the first pass. We showed it the remaining 514 with the catalogue point and facility type, asking separately whether Pelican found the intended site and whether it traced the whole operating area.

| First-pass objection | Reviewed | Accepted | Uncertain | Rejected |
|---|---:|---:|---:|---:|
| Too large | 181 | 121 | 23 | 37 |
| Too small | 134 | 41 | 3 | 90 |
| Wrong place | 42 | 19 | 10 | 13 |
| No facility | 157 | 67 | 64 | 26 |
| All | 514 | 248 | 100 | 166 |

The [second review](recheck.csv) reversed two thirds of the size objections about excess land. A compressor station can include maintained grass inside its perimeter. At a terminal, adjacent tanks may belong to a different operator. Both judgements can be difficult from a single image.

Across the two passes, 1,351 drawings received an acceptance. Only the first-pass rejections got a second look, and neither pass examined declines. These counts describe review decisions. They cannot establish an accuracy rate or rank performance by site size.

### Starting width

We repeated the 387 points outside the two station categories at half the starting width. Pelican drew 208 outlines, compared with 214 at the released widths. Median area fell from 6.8 ha to 3.2 ha. It declined at 133 points in both runs. We did not measure variation between repeats at the same width or apply the second review to the [half-width drawings](half.csv). The runner retains the released widths.

## What changed with fine-tuning

We scored [32 separate development crops](base.csv) with no teaching examples at inference. The base model and first-phase checkpoints used BF16 on Modal and the same contour fitting. An unusable drawing scores zero.

| Model | Mean IoU |
|---|---:|
| Qwen4-35B-A3B | 0.452 |
| Step 401 | 0.572 |
| Step 1,113 | 0.601 |
| Step 2,018 | 0.608 |

The second training phase started from step 1,113, selected by validation loss. These scores measure the first phase. Most crops used reference geometry to set the view. On the ten point-located crops alone, mean IoU rose from 0.433 to 0.443.

![Chemical plant. The base model crosses a road into the next site. The fine-tuned model follows the road.](chemical.jpg)

**Chemical plant.** The base model includes the works south of the road. After fine-tuning, the road becomes the lower edge of the site.

## The SVG experiment

We tested three prompts and decoding settings on the same 56 reference-framed crops before fine-tuning. [Saved paths and scores](svg.csv) include every site. The overlap column gives mean IoU after contour fitting.

| Drawing instructions | Saved paths missing Z | Overlap |
|---|---:|---:|
| Horizontal and vertical | 16 of 56 | 0.527 |
| Allow a diagonal for each slope | 10 of 56 | 0.531 |
| Same diagonal instructions, supply the opening M and stop at Z | 1 of 56 | 0.612 |

The diagonal prompt also changed the requested corner budget. In the last run, the decoder restored the stop character on a normal stop. The count therefore measures the saved output of the pipeline. A closed path can still outline the wrong site. All three runs used SVG, so this test cannot establish whether SVG beats a plain list of vertices.
