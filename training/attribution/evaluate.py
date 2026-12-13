# /// script
# dependencies = ["pillow", "numpy", "scipy", "scikit-image", "shapely"]
# ///
"""Compare source-conditioned and ordinary drawings on fixed, point-centred views."""

import argparse
import json
import math
import os
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from shapely.geometry import Polygon, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
import outline as o

D = Path("private/phase3")
MARK = (
    "The hollow cyan ring marks an approximate {source} at a {kind}. "
    "Trace the entire site that point belongs to. Ignore the ring when tracing the boundary."
)
GUIDE = o.GUIDE.replace(
    "The centre is a location clue.", "The cyan ring is a location clue."
)
PLAIN = o.ANCHOR, o.GUIDE
PILOT = [0, 1, 2, 50, 51, 52]
URL = os.environ.get("PELICAN_URL", "http://127.0.0.1:9964").rstrip("/")
SIZE = {
    "compressor_station": 1000,
    "pump_station": 1150,
    "processing_plant": 2200,
    "oil_terminal": 1850,
    "coal_terminal": 3150,
    "lng_terminal": 2400,
    "power_plant": 1500,
    "refinery": 4400,
    "coal_mine": 5100,
}


def draw(im, kind):
    path = ("M" + "".join(o.stream(im, kind, URL))).split("Z")[0].strip() + " Z"
    return path, o.parse(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tag")
    parser.add_argument("--pairs", type=int, nargs="+", default=PILOT)
    args = parser.parse_args()
    model = json.load(o.U.urlopen(URL + "/v1/models"))["data"][0]["id"]
    pairs = json.loads((D / "pairs.json").read_text())
    output = D / args.tag
    output.mkdir(exist_ok=True)
    for i in args.pairs:
        pair = pairs[i]
        for j, p in enumerate(pair["sources"]):
            x, y = o.merc(p["lon"], p["lat"])
            kind = pair["kind"]
            label = kind.replace("_", " ").replace(
                "oil gas facility", "oil and gas facility"
            )
            width = SIZE.get(
                kind,
                1000
                if kind in {"oil_gas_facility", "well_pad", "field_station"}
                else 3000,
            )
            w = width / math.cos(math.radians(p["lat"]))
            prefix = f"{i}-{j}"
            for marked in [False, True] if (i + j) % 2 else [True, False]:
                target = output / f"{prefix}-{int(marked)}.json"
                if target.exists():
                    assert json.loads(target.read_text())["model"] == model
                    continue
                frame = D / f"{prefix}.png"
                angle = frame.with_suffix(".angle")
                if not frame.exists():
                    im, a = o.frame(x, y, w, o.N)
                    angle.write_text(str(a))
                    im.save(frame)
                im = Image.open(frame).convert("RGB")
                view = [x, y, w, float(angle.read_text())]
                img = im.copy()
                o.ANCHOR, o.GUIDE = PLAIN
                if marked:
                    draw = ImageDraw.Draw(img)
                    for radius, col, t in [(17, "black", 6), (16, "cyan", 4)]:
                        draw.ellipse(
                            (512 - radius, 512 - radius, 512 + radius, 512 + radius),
                            outline=col,
                            width=t,
                        )
                    source = (
                        "methane plume origin"
                        if p["kind"] == "plume"
                        else "flare location"
                    )
                    o.ANCHOR, o.GUIDE = MARK.replace("{source}", source), GUIDE
                text, pts = draw(img, label)
                ring = o.fitted(pts, im)[1]
                poly = Polygon([o.ll(q, view) for q in ring])
                valid = poly.is_valid and poly.area > 0
                result = dict(
                    model=model,
                    site=pair["sites"][j],
                    source=p,
                    marked=marked,
                    view=view,
                    path=text,
                    ring=ring,
                    ask=o.ask(label, True),
                    geometry=mapping(poly) if valid else None,
                    status="drawn"
                    if valid
                    else "declined"
                    if text == o.NONE
                    else "invalid",
                )
                target.write_text(json.dumps(result))
                print(target, result["status"], flush=True)


if __name__ == "__main__":
    main()
