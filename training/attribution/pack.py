"""Pack a self-contained marked bank with a separate site-level loss sample."""

import hashlib
import json
import math
import random
import re
import shutil
import tarfile
from collections import Counter
from pathlib import Path

from evaluate import MARK
from inspect_sites import position
from PIL import Image, ImageDraw
from prepare import CROPS, D, o, read
from shapely.geometry import Point, Polygon

BANK = D / "bank"
OLD = D.parent / "bank"
NEGS = 400
rng = random.Random(1844)


def path(poly):
    for tolerance in [10, 6, 4, 2]:
        pts = [
            tuple(round(v) for v in q)
            for q in poly.simplify(tolerance).exterior.coords[:-1]
        ]
        if not 3 <= len(pts) <= 24:
            continue
        if not all(5 <= min(q) and max(q) <= 995 for q in pts):
            continue
        if not Polygon(pts).exterior.is_ccw:
            pts.reverse()
        first = min(range(len(pts)), key=lambda i: sum(pts[i]))
        pts = pts[first:] + pts[:first]
        x, y = pts[0]
        s = f"M {x} {y}"
        for a, b in pts[1:]:
            if abs(b - y) <= 2 and a != x:
                s += f" H {a}"
                x = a
            elif abs(a - x) <= 2 and b != y:
                s += f" V {b}"
                y = b
            else:
                s += f" L {a} {b}"
                x, y = a, b
        s += " Z"
        simplified = Polygon(o.parse(s))
        if not simplified.is_valid or not simplified.area:
            continue
        fit = poly.intersection(simplified).area / poly.union(simplified).area
        if fit >= 0.92:
            return s, round(fit, 5)


def prompt(kind, source):
    label = kind.replace("_", " ").replace("oil gas facility", "oil and gas facility")
    return (
        MARK.replace(
            "at a {kind}", "at " + ("an" if label[0] in "aeiou" else "a") + " {kind}"
        ).format(kind=label, source=source)
        + o.BOUNDARY.split(".", 1)[1]
        + o.INSTRUCTION
    )


def draw(im, q):
    img = im.copy()
    d = ImageDraw.Draw(img)
    x, y = [v * 0.768 for v in q]
    for radius, col, width in [(13, "black", 5), (12, "cyan", 3)]:
        d.ellipse(
            (x - radius, y - radius, x + radius, y + radius), outline=col, width=width
        )
    return img


def make(r, p, view, group, key, box, kind=None):
    left, top, size = box

    def project(point):
        x, y = position(point, view, 1024)
        return ((x - left) * 1000 / size, (y - top) * 1000 / size)

    g = Polygon([project(q) for q in r["geom"]["coordinates"][0]])
    result = path(g)
    if not result:
        return
    q = project((p["lon"], p["lat"]))
    if not (
        min(q) > 21
        and max(q) < 979
        and Polygon(o.parse(result[0])).distance(Point(q)) <= 5
    ):
        return
    source = "methane plume origin" if p["kind"] == "plume" else "flare location"
    return dict(
        id=r["id"],
        ask=prompt(kind or r["kind"], source),
        path=result[0],
        val=False,
        marked=True,
        source=p["id"],
        marker=q,
        fit=result[1],
        group=group,
        key=key,
        box=box,
    )


def alternate(r, p):
    # Shift the origin toward the observation while keeping the full reference in frame.
    x, y = position((p["lon"], p["lat"]), r["view"], 1024)
    n = 680

    def start(t):
        return min(282, max(62, round(t - n / 2)))

    return start(x), start(y), n


def save_img(row, im, n):
    name = f"img/{n:05}.jpg"
    if row["marked"]:
        im = draw(im, row["marker"])
    im.save(BANK / name, quality=92)
    row["img"] = name


def main():
    rows = read("plans")
    reviews = {
        r["id"]: r["decision"] for r in map(json.loads, open(D / "screen.jsonl"))
    }
    assert set(reviews) == {r["id"] for r in rows}
    good = {r["id"]: r for r in rows if reviews[r["id"]] == "keep"}
    print("screen", Counter(reviews.values()), flush=True)
    held = {r["id"] for r in read("reference")}
    assert not held.intersection(good)
    links = read("links")
    adjacent = {k for link in links for k in link["ids"]}
    normal = []
    zoom = []
    both = []
    valid = []
    order = list(good.values())
    rng.shuffle(order)
    for r in order:
        pts = r["targets"]
        if len(pts) != 2:
            continue
        key = r["id"][4:]
        originals = [make(r, p, r["view"], "source", key, (0, 0, 1024)) for p in pts]
        if not all(originals):
            continue
        if len(valid) < 48 and r["id"] not in adjacent:
            for row in originals:
                row["val"] = True
            valid.extend(originals)
            continue
        normal.append(originals)
        pair = [make(r, p, r["view"], "zoom", key, alternate(r, p)) for p in pts]
        if all(pair):
            zoom.append(pair)
    for i, link in enumerate(links):
        if not all(k in good for k in link["ids"]):
            continue
        a, b = [good[k] for k in link["ids"]]
        for box in [(0, 0, 1024), (84, 84, 856)]:
            pair = [
                make(
                    r,
                    r["targets"][0],
                    link["view"],
                    "neighbour",
                    f"joint{i}",
                    box,
                    "oil_gas_facility",
                )
                for r in (a, b)
            ]
            if all(pair) and math.dist(*[r["marker"] for r in pair]) >= 40:
                both.append(pair)
    print("available pairs", len(normal), len(zoom), len(both), flush=True)
    assert len(valid) == 48
    for group in [normal, zoom, both]:
        rng.shuffle(group)
    selected = (both[:200] + normal + zoom)[:1400]
    data = [r for pair in selected for r in pair] + valid
    (BANK / "img").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(OLD / "prefix.json", BANK / "prefix.json")
    write_sources(data)
    finish(data, held)


def write_sources(data):
    for n, row in enumerate(data):
        key = row["key"]
        p = (
            D / "joint" / (key[5:] + ".jpg")
            if key.startswith("joint")
            else CROPS / (key + ".jpg")
        )
        x, y, w = row["box"]
        im = (
            Image.open(p)
            .convert("RGB")
            .resize((768, 768), Image.Resampling.LANCZOS, (x, y, x + w, y + w))
        )
        save_img(row, im, n)


def finish(data, held):
    old = [r for r in map(json.loads, open(OLD / "data3.jsonl")) if not r["val"]]
    rng.shuffle(old)
    blank = set(Path(__file__).with_name("blank-images.txt").read_text().splitlines())
    assert len(blank) >= NEGS
    for negative, count in [(False, 800), (True, NEGS)]:
        pool = [r for r in old if (r["path"] == o.NONE) == negative]
        if negative:
            pool = [r for r in pool if r["img"] in blank]
        assert len(pool) >= count
        for i, r in enumerate(pool[:count]):
            r = dict(r)
            r["original_image"] = r["img"]
            img = OLD / r["img"]
            r["marked"] = negative and i % 2 == 0
            r["group"] = "negative" if negative else "replay"
            if r["marked"]:
                kind = re.search(r"known point at a (.*?), such as", r["ask"]).group(1)
                r.update(ask=prompt(kind, "emission source"), marker=[500, 500])
                save_img(
                    r, Image.open(img).convert("RGB").resize((768, 768)), len(data)
                )
            else:
                r["img"] = f"img/{len(data):05}.jpg"
                shutil.copyfile(img, BANK / r["img"])
            data.append(r)
    rng.shuffle(data)
    assert not held.intersection(r["id"] for r in data)
    assert not {r["id"] for r in data if r["val"]}.intersection(
        r["id"] for r in data if not r["val"]
    )
    assert len(set(r["img"] for r in data)) == len(data)
    assert (
        len(
            {r["source"] for r in data if r["val"]}.intersection(
                r.get("source") for r in data if not r["val"]
            )
        )
        == 0
    )
    for r in data:
        assert r["path"] == o.NONE or o.parse(r["path"])
        with Image.open(BANK / r["img"]) as im:
            assert im.size == (768, 768), im.size
            im.load()
    print(
        "training",
        Counter(r["group"] for r in data if not r["val"]),
        len(data),
        "incl validation",
        flush=True,
    )
    manifest = BANK / "data4.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in data))
    with tarfile.open(D / "phase3.tar", "w") as tar:
        for name in ["prefix.json", "data4.jsonl"] + [r["img"] for r in data]:
            tar.add(BANK / name, arcname=name)
    print(hashlib.file_digest(open(D / "phase3.tar", "rb"), "sha256").hexdigest())


if __name__ == "__main__":
    main()
