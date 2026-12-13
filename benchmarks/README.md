# Boundary comparisons

![Power plant with cooling towers and yards.](sam5.jpg)

**Power plant.** Both outlines stay close to the mapped site. SAM 3 leaves out more of the surrounding yard. Pelican misses 30% of the reference area, compared with 44% for SAM 3.

![Oil terminal where both models miss the outer yard.](sam2.jpg)

**Oil terminal.** Both methods focus too closely on the tanks. Pelican cuts through the working area and misses 77% of the site. SAM 3 misses 66%.

## Three ways to read a drawing

Spill is the share of the drawing outside the reference. Missed area is the share of the reference left out. Intersection over union (IoU) divides the shared area by the combined area. Each site gets equal weight. The captions give IoU. The reference itself can be wrong.

| Nine unflagged sites | Spill | Missed area | IoU |
|---|---:|---:|---:|
| SAM 3 | 10.6% | 37.8% | 0.521 |
| Pelican | 3.1% | 40.0% | 0.584 |

Pelican had higher IoU on seven of these nine sites. The LNG terminal accounts for much of the difference in spill. Including three references previously flagged for location or extent changes the mean IoU to **0.492 for SAM 3 and 0.484 for Pelican**. [All 12 cases](sam.csv) include the flags and both error measures. A blank spill value means no polygon.

We replayed the archived SAM 3 crops through Pelican at 768 px and compared the fitted paths on the same 1,024 px reference masks. SAM 3 used a box from an earlier locator and an industrial-site prompt. Pelican received a facility type. The examples compare pipelines on development images. They cannot establish which model performs better in general.

These shots use the step-1,844 adapter on the lab’s abliterated 2.25 bpw Sushi pack. The recommended stock Beamster pack has not been benchmarked here.

## A run on 2,331 catalogue points

We ran the step-1,844 adapter on catalogue points that had no boundary in the Data Desk archive. Pelican drew 1,617 outlines and declined 714 times. Claude then inspected each outline on the imagery, nine to a sheet, using the instructions that Data Desk gives its production judge.

| Facility type | Points | Drawn | Accepted |
|---|---:|---:|---:|
| Pump station | 1,126 | 875 | 668 |
| Compressor station | 818 | 528 | 359 |
| Seven other types | 387 | 214 | 76 |
| All | 2,331 | 1,617 | 1,103 |

The judge accepted 68% of the outlines. It refused 181 as too large, 134 as too small, 42 as in the wrong place and 157 as not a facility. It did not examine the points where Pelican declined, so these figures do not measure whether declining was correct. An accepted outline is not a verified one.

At 1,063 of these points, the archive held a SAM 2.1 outline that a judge had refused as too large. Pelican drew 694 outlines there and the judge accepted 415. OpenStreetMap had a site polygon around 309 points, none of them in the training set. Mean IoU with those polygons was 0.534, with each declined point scored as zero.

[Every point](run.csv) has its verdict and scores. [A sheet of 64 outlines](sheet.jpg) shows a sample taken in hash order across types and countries. `make benchmarks/run.csv` repeats the scoring from the [saved outlines](run.parquet) and the public archive.

## What changed with fine-tuning

We scored [32 separate development crops](base.csv) with no teaching examples at inference. The base model and first-phase checkpoints used BF16 on Modal and the same contour fitting. An unusable drawing scores zero.

| Model | Mean IoU |
|---|---:|
| Qwen4-35B-A3B | 0.452 |
| Step 401 | 0.572 |
| Step 1,113 | 0.601 |
| Step 2,018 | 0.608 |

The chemical and wastewater examples show the last row against the base model. The second training phase started from step 1,113, selected by validation loss. These scores measure the first phase. Most crops used reference geometry to set the view. On the ten point-located crops alone, mean IoU rose from 0.433 to 0.443.

## The SVG experiment

We tested three prompts and decoding settings on the same 56 reference-framed crops before fine-tuning. [Saved paths and scores](svg.csv) include every site. The overlap column gives mean IoU after contour fitting.

| Drawing instructions | Saved paths missing Z | Overlap |
|---|---:|---:|
| Horizontal and vertical | 16 of 56 | 0.527 |
| Allow a diagonal for each slope | 10 of 56 | 0.531 |
| Same diagonal instructions, supply the opening M and stop at Z | 1 of 56 | 0.612 |

The diagonal prompt also changed the requested corner budget. In the last run, the decoder restored the stop character on a normal stop. The count therefore measures the saved output of the pipeline. A closed path can still outline the wrong site. All three runs used SVG, so this test cannot establish whether SVG beats a plain list of vertices.
