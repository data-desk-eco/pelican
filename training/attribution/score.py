"""Score only complete paired experiments. A decline counts against recall."""

import csv
import json
import math
import statistics
import sys
from pathlib import Path

from PIL import Image, ImageDraw
from shapely.affinity import scale
from shapely.geometry import Point, Polygon, shape

D = Path("private/phase3")


def overlap(a, b):
    return a.intersection(b).area / a.union(b).area if a.area and b.area else 0.0


def distance(poly, p):
    if not poly.area:
        return math.inf
    return scale(poly, 111200 * math.cos(math.radians(p.y)), 111200, origin=p).distance(
        p
    )


def score(pair, runs, refs):
    polys = [shape(r["geometry"]) if r["geometry"] else Polygon() for r in runs]
    if any(
        r["site"] != site or r["source"] != source
        for r, site, source in zip(runs, pair["sites"], pair["sources"])
    ):
        raise ValueError("Prediction does not match this benchmark")
    points = [Point(p["lon"], p["lat"]) for p in pair["sources"]]
    targets = [refs[k] for k in pair["sites"]]
    iou = overlap(*polys)
    gap = max(distance(g, p) for g in polys for p in points)
    result = dict(
        same=pair["same"],
        metres=pair["metres"],
        kind=pair["kind"],
        pair_iou=round(iou, 4),
        max_gap_m=round(gap, 1) if math.isfinite(gap) else None,
        strict=iou >= 0.5 and gap == 0,
        match=iou >= 0.5 and gap <= 20,
    )
    for k, r, g, p, t in zip("ab", runs, polys, points, targets):
        result[k + "_status"] = r["status"]
        result[k + "_iou"] = round(overlap(g, t), 4)
        result[k + "_inside"] = g.covers(p)
        result[k + "_site"] = r["site"]
    if not pair["same"]:
        for i, k in enumerate("ab"):
            own = overlap(polys[i], targets[i])
            other = overlap(polys[i], targets[1 - i])
            result[k + "_neighbour_iou"] = round(other, 4)
            result[k + "_wrong_neighbour"] = other >= 0.5 and own < 0.1
    else:
        for k in "ab":
            result[k + "_neighbour_iou"] = None
            result[k + "_wrong_neighbour"] = None
    return result


def overlay(im, r, ref):
    d = ImageDraw.Draw(im)
    x, y, w, a = r["view"]
    z = math.radians(a)

    def project(lon, lat):
        u = 6378137 * math.radians(lon) - x
        v = y - 6378137 * math.asinh(math.tan(math.radians(lat)))
        return (
            512 + 1024 * (u * math.cos(z) + v * math.sin(z)) / w,
            512 + 1024 * (v * math.cos(z) - u * math.sin(z)) / w,
        )

    d.line([project(*p) for p in ref.exterior.coords], fill="white", width=4)
    if r["ring"]:
        d.line([tuple(p) for p in r["ring"] + r["ring"][:1]], fill="#ffca27", width=5)
    if r["marked"]:
        d.ellipse((496, 496, 528, 528), outline="cyan", width=4)
    return im.resize((384, 384))


def main(tag):
    out = D / tag
    pairs = json.loads((D / "pairs.json").read_text())
    refs = {
        r["id"]: shape(r["geom"])
        for r in json.loads((D / "reference.json").read_text())
    }
    rows = []
    html = """<!doctype html><meta charset=utf-8><title>Pelican · Attribution</title>
    <style>body{margin:32px;background:#10212a;color:white;font:16px system-ui}
    img{width:25%}small{color:#bfd2db}</style><h1>Pelican · Attribution</h1>
    <p>Each source appears twice, unmarked then marked. White shows OSM, yellow shows Pelican.
    Cyan marks the observation. The source is centred in every view.</p>
    <small>Imagery © Esri and its providers · Map data © OpenStreetMap contributors</small>"""
    for i, pair in enumerate(pairs):
        paths = [[out / f"{i}-{j}-{m}.json" for j in (0, 1)] for m in (0, 1)]
        if not all(p.exists() for arm in paths for p in arm):
            continue
        runs = [[json.loads(p.read_text()) for p in arm] for arm in paths]
        assert len({r["model"] for arm in runs for r in arm}) == 1
        html += f"<h3>{i} · {'Same site' if pair['same'] else 'Different sites'} · {pair['kind']} · {pair['metres']} m</h3>"
        for m, arm in enumerate(runs):
            result = score(pair, arm, refs)
            rows.append(dict(pair=i, marked=bool(m), **result))
            html += f"<p>{'Marked' if m else 'Unmarked'} · pair IoU {result['pair_iou']:.2f} · {'linked' if result['match'] else 'unlinked'} · OSM IoU {result['a_iou']:.2f} / {result['b_iou']:.2f}</p>"
            if any(result[k + "_wrong_neighbour"] for k in "ab"):
                html += "<strong>Check target · overlaps the neighbour instead of its reference</strong>"
        for j in (0, 1):
            for m in (0, 1):
                r = runs[m][j]
                name = f"{i}-{j}-{m}.jpg"
                overlay(
                    Image.open(D / f"{i}-{j}.png").convert("RGB"), r, refs[r["site"]]
                ).save(out / name, quality=92)
                html += f'<img src="{name}">'
    if not rows:
        raise SystemExit("No complete pairs")
    (out / "index.html").write_text(html)
    with (out / "scores.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    for marked in (False, True):
        b = [r for r in rows if r["marked"] == marked]
        print(
            "marked",
            marked,
            "mean reference IoU",
            round(statistics.mean(r[k + "_iou"] for r in b for k in "ab"), 3),
        )
        for same in (True, False):
            a = [r for r in b if r["same"] == same]
            print(
                "same" if same else "different",
                sum(r["match"] for r in a),
                "linked of",
                len(a),
            )


if __name__ == "__main__":
    main(sys.argv[1])
