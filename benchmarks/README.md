# Benchmarks

## A run on 2,331 catalogue points

We ran the step-1,844 adapter on catalogue points that had no boundary in the Data Desk archive. Pelican drew 1,617 outlines and declined 714 times. Claude Opus 5.5 then inspected each outline on the imagery, nine to a sheet, using the instructions that Data Desk gives its production judge.

| Facility type | Points | Drawn | Accepted |
|---|---:|---:|---:|
| Pump station | 1,126 | 875 | 668 |
| Compressor station | 818 | 528 | 359 |
| Seven other types | 387 | 214 | 76 |
| All | 2,331 | 1,617 | 1,103 |

The judge accepted 68% of the outlines. It refused 181 as too large, 134 as too small, 42 as in the wrong place and 157 as not a facility. It did not examine the points where Pelican declined, so these figures do not measure whether declining was correct. An accepted outline is not a verified one.

At 1,063 of these points, the archive held a SAM 2.1 outline that a judge had refused as too large. Pelican drew 694 outlines there and the judge accepted 415. OpenStreetMap had a site polygon around 309 points, none of them in the training set. Mean intersection over union (IoU) with those polygons was 0.534, with each declined point scored as zero. IoU divides the area that two shapes share by the area that they cover together.

The run used the lab’s abliterated 2.25 bpw Sushi pack. The recommended stock Beamster pack has not been benchmarked.

[Every point](run.csv) has its verdict and scores. [A sheet of 64 outlines](sheet.jpg) shows a sample taken in hash order across types and countries. `make benchmarks/run.csv` repeats the scoring from the [saved outlines](run.parquet) and the public archive.

### Larger outlines and the starting width

The judge accepted 80% of the outlines below 1 ha, 73% from 1 ha to 3 ha, 50% from 3 ha to 10 ha and 29% (36 of 126) at 10 ha or more. From 3 ha to 30 ha, too large was the most frequent fault.

We drew the 387 points of the seven other types again with the starting width of the picture halved. The same judge examined the new outlines.

| Starting width | Drawn | Accepted | Too large | Too small |
|---|---:|---:|---:|---:|
| Released | 214 | 76 | 49 | 44 |
| Halved | 208 | 101 | 23 | 44 |

The median outline fell from 6.8 ha to 3.2 ha. The judge accepted 51 points at both widths, 25 at the released width only and 50 at the halved width only. Pelican declined at 133 points at both widths, so the width does not explain the declines. We did not repeat a run at one width, so the variation between two identical runs is not known. The runner still uses the released widths. [Each point](half.csv) has its verdict at the halved width.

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
