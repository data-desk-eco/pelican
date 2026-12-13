# Training Pelican

We inspected 4,363 OpenStreetMap outlines on Esri World Imagery. We retained 2,100 that covered one working site. The target is a clockwise SVG path on a 1,000-unit square. The model sees a 768 px image and the facility type. Only answer tokens contribute to the loss.

| Phase | Train | Reserved | Recipe |
|---|---:|---:|---|
| Initial | 2,018 | 82 | Four epochs, learning rate 0.0001, teaching pairs on half the batches |
| Anchored | 4,917 | 200 | Start at step 1,113. Train 1.5 epochs at 0.00005 without teaching pairs. |

The second phase varies zoom and centers the image on a real or simulated observation. Of 5,117 crops, 4,085 have outlines. Another 242 show no visible facility and 790 are additional negatives. A zero-area path encodes abstention. Split membership follows the site ID. Validation loss uses the first 48 reserved examples per phase. The final adapter reached 0.916 at step 1,844.

Both phases used one H200, BF16, batch size four, AdamW and rank-32 LoRA with alpha 64 and dropout 0.05. See [train.py](train.py) for the layer selection and learning rate schedule. The release script saves step 1,113 explicitly so the continuation does not depend on checkpoint timing.

## Run on Modal

[labels.parquet](labels.parquet) contains the exact ordered prompts, targets, split flags, site IDs and relative image paths. [prefix.json](prefix.json) contains the system guide and four example captions. The training images and teaching pairs are separate. Use a licensed copy of the corresponding files. Credit © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright).

Run from the repository root with Modal configured and the Hugging Face secret named in the script. Place the image directories and example images under a bank directory. These commands start paid jobs.

```sh
export BANK=/path/to/bank
cp training/prefix.json "$BANK/"
for phase in data data3; do
  duckdb -bail -c "copy (select id,img,ask,path,val from 'training/labels.parquet' where phase='$phase' order by seq) to '$BANK/$phase.jsonl' (format json)"
done
uvx modal run training/train.py::fetch
uvx modal volume put pelican "$BANK" /bank
uvx modal run training/train.py::train --hours 3.5 --epochs 4 --tag run
uvx modal run training/train.py::train --data data3 --start run/adapter-1113 --pairs 0 --epochs 1.5 --lr 0.00005 --hours 1.7 --tag run3
```
