# Model behaviour

Recurring failure modes seen in Pelican's drawings. Add new entries as they appear.

## Zigzag to the edge, then a diagonal home

The model starts repeating short alternating strokes and continues, often for many steps, until the path reaches the edge of the frame. It then returns to the starting point quickly, usually with one long diagonal and sometimes a few short strokes after it. The return ignores whatever it crosses.

## One block of a large complex

At a refinery, steel plant or chemical complex the model often outlines the single block around the point. It does this most in a view narrower than the site, where no outer boundary shows. Two points in the same complex can then produce separate outlines. A wider first view reduces it.

## The wrong object in a wide view

Where a small pad fills only a few pixels, the model sometimes outlines a larger feature nearby. A closer view centred on that drawing keeps the error. The runner now ignores a first drawing that lies well away from the point.

## A point left outside

A flare or a plume origin on bare ground at the edge of a site can fall outside the outline, which follows the equipment. In the framing test, ten of 120 points lay more than 20 m outside their own drawing.

## A smaller feature in the closer view

After a wide drawing that takes the whole site, the closer view sometimes returns one building or pad inside it. The runner keeps the closer drawing. We tested keeping the earlier drawing where the closer one covered less than 70% of its area. At 60 reference points, 52 of them pump stations, mean IoU fell from 0.610 to 0.541, because the wide drawing there is usually loose. Lower thresholds also scored below the current rule.
