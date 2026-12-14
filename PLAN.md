# Plan: facility segmentation from how pixels change

## Goal

Segment industrial facilities from satellite time series without seeds or labels, so that facilities emerge from the data. Use the regions to group Sentinel-2 flare detections into facilities and to find sites nobody has mapped. Pelican stays as the tool for drawing a fine outline at a known point.

## What we know

All scores are intersection over union against OpenStreetMap and archive outlines. The code and results are in [signals](signals/).

- **Flare co-activity does not separate sites.** Hot sources on neighbouring sites light up together as often as sources on one site.
- **Facilities exist in the data at 10 m.** A merge tree built from Sentinel-2 time series and annual embeddings holds a node matching each facility at about Pelican's level (0.66 against 0.65 on 26 sites). That figure chooses the node with the reference, so it is an upper bound.
- **Hand-built temporal features did no better than raw time series** in that tree.
- **Quietness works where the surroundings change.** Industrial ground has little seasonal swing and few temporary events. Regions that stay stable as the quietness threshold moves scored 0.61 at Arzew with no reference in the choice.
- **Quietness does not transfer.** With the Arzew settings it scored 0.47 at Altamira, 0.32 at Bahía Blanca, 0.31 at Lake Charles and 0.00 at Asaluyeh. A desert is as quiet as a plant. Large complexes break into process blocks. Towns and tidal flats are quiet too.
- **Grouping detections is more forgiving than outlining.** Where regions formed, 79% to 94% of same-site flare pairs shared a region and 94% to 99% of different-site pairs did not. Each figure rests on three to six sites.
- **Sites under 2 ha are limited by 10 m pixels** whatever the method.

## What the current method leaves unused

- It scores how much each pixel changes. It never asks whether two pixels change together.
- It reads three of the ten usable Sentinel-2 bands.
- It reduces about 200 dates to two numbers per pixel. The phase of the season, the length of a disturbance and the dates of events are discarded.
- It uses no edges and no texture.

## The rebuild

Each step is deterministic. None needs training.

1. **Per-pixel history.** Fit every band with a seasonal curve, a trend and break points. Keep the coefficients as a descriptor of typical behaviour and keep the leftover series as events. Breaks are lasting changes. Leftover spikes are temporary ones.
2. **Neighbour comparison.** For each pair of adjacent pixels, test whether they follow one process. Compare their descriptors and compare the dates of their leftover events. Only adjacent pairs are needed, so the full series of dates can be used directly.
3. **Persistent edges.** Average the image gradient over all dates. Noise cancels and fixed lines such as fences, roads and walls reinforce.
4. **Hierarchical segmentation.** Build the hierarchy from the neighbour scores and the edge map. Choose regions with the stability rule already in use.

### Speculative signals to test alongside

- **Shadow seasonality.** Brightness beside a tall structure should follow the sun's elevation through the year. Flat ground should not. This could mark built land in a desert.
- **Texture.** At 10 m a plant is spatially busy, sand is smooth and housing has a fine regular grain.

## Telling industry from everything else

Treat this as a second step applied to regions. Describe each region by its material mix, texture, shadow signal and hot sources. A region with persistent flare detections is almost certainly industrial. Annual embeddings and Sentinel-1 radar can help here. Detections that fall in housing regions are probably glint and can be filtered.

## Evaluation

- Fix settings on two areas and report on the others. Arzew was tuned and cannot count as a test.
- Keep the five current areas. Add a second desert and an oilfield of small sites.
- Report three things for each area: outline IoU with no reference in the choice, the upper bound with the reference, and the share of same-site and different-site flare pairs grouped correctly.
- Exclude outlines under 0.5 ha or filling more than half the window from tree and threshold upper bounds. A hierarchy matches those by chance.
- Use windows that contain each site whole.

## Order of work

1. Fetch all ten bands for the five areas and two new ones.
2. Build the per-pixel history and the persistent edge map. Inspect both as images before segmenting.
3. Build neighbour scores, the hierarchy and the stable regions. Compare with quietness on the same areas.
4. Test shadow seasonality and texture at Asaluyeh.
5. Describe and classify regions. Group and filter the flare detections.
6. Decide whether a trained model is worth building on top. Field delineation models are the closest prior work.

## Risks

- The 20 m bands blur small sites.
- Cloudy regions give few clear dates. Altamira had 99.
- A continuous industrial strip may have no changeable ground between plants. Persistent edges are the main hope there.
- OpenStreetMap outlines sometimes show a parcel and sometimes an operating site, so the scores carry label noise.

## Data

- Sentinel-2 L2A from Earth Search on AWS.
- AlphaEarth annual embeddings from Source Cooperative.
- Landsat Collection 2 from Planetary Computer.
- Roads and barriers from Overture Maps.
- Sites, outlines and flare detections from the Data Desk archive.
