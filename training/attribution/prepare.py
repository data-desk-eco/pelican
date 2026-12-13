"""Plan source and neighbour views, using cached Esri tiles where possible."""

import http.client
import io
import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageStat
from shapely.geometry import Polygon
from split import OIL, D, neighbours, point, read, same

sys.path.insert(0, "engine")
import outline as o

ROOTS = [
    Path(p).expanduser()
    for p in os.environ.get("TILE_ROOTS", "~/.cache/pelican").split(":")
]
ROOTS.append(D / "tiles")
CROPS = D / "crops"
CROPS.mkdir(exist_ok=True)


def geometry(s):
    return Polygon([o.merc(*p) for p in s["geom"]["coordinates"][0]])


def plan():
    rows = read("train_pool")
    result = []
    for s in sorted(rows, key=lambda s: s["kind"] not in OIL):
        a = same(s)
        if a:
            s["targets"] = a["sources"]
        else:
            s["targets"] = s["observations"][:1]
        del s["observations"]
        g = geometry(s)
        w, b, e, t = g.bounds
        length = max(e - w, t - b)
        s["extent"] = length
        if (
            len(s["geom"]["coordinates"]) != 1
            or g.area < 0.1 * length**2
            or length > 9000
        ):
            continue
        s["view"] = [(w + e) / 2, (b + t) / 2, max(240, 2.55 * length)]
        if len(s["targets"]) == 2:
            result.append(s)
    oil = [r for r in rows if "view" in r and r["kind"] in OIL]
    links = []
    for i, j in neighbours(oil, oil, 800):
        if j <= i:
            continue
        a, b = oil[i], oil[j]
        ga, gb = geometry(a), geometry(b)
        if not ga.disjoint(gb):
            continue
        dist = math.dist(point(a["targets"][0]), point(b["targets"][0]))
        w, y, e, t = ga.union(gb).bounds
        size = max(e - w, t - y) * 1.42
        if (
            60 <= dist <= 800
            and min(a["extent"], b["extent"]) > 0.12 * size
            and size < 4000
        ):
            links.append(
                dict(ids=[a["id"], b["id"]], view=[(w + e) / 2, (t + y) / 2, size])
            )
    ids = {x for link in links for x in link["ids"]}
    result.extend(s for s in oil if s["id"] in ids and len(s["targets"]) == 1)
    (D / "plans.json").write_text(json.dumps(result))
    (D / "links.json").write_text(json.dumps(links))
    print(
        "eligible",
        len(result),
        "links",
        len(links),
        "neighbour sites",
        len(ids),
        flush=True,
    )
    return result


def tiles(view, z):
    x, y, w = view
    k = 2**z / o.C
    a, b, d = (x + o.C / 2 - w / 2) * k, (o.C / 2 - y - w / 2) * k, w * k
    left, top = math.floor(a), math.floor(b)
    cells = [
        (i, j)
        for i in range(left, math.ceil(a + d))
        for j in range(top, math.ceil(b + d))
    ]
    return cells, left, top, (a - left) * 256, (b - top) * 256, d * 256


def cached(z, i, j):
    for root in ROOTS:
        p = root / f"{z}/{i}/{j}.jpg"
        if p.exists():
            return p


def choose(view):
    z = min(19, round(math.log2(1024 * o.C / view[2] / 256)))
    options = []
    for level in (z, z - 1, z + 1):
        if level > 19 or tiles(view, level)[-1] < 400:
            continue
        cells = tiles(view, level)[0]
        missing = sum(cached(level, *p) is None for p in cells)
        options.append((missing, level))
        if not missing:
            return level, 0
    if not options:
        return z, len(tiles(view, z)[0])
    n, level = min(options, key=lambda t: t[0] + (10 if t[1] < z else 0))
    return level, n


local = threading.local()


def fetch(url):
    host, path = url.split("://")[1].split("/", 1)
    for attempt in range(3):
        try:
            if not hasattr(local, "conn"):
                local.conn = http.client.HTTPSConnection(host, timeout=20)
            local.conn.request(
                "GET", "/" + path, headers={"User-Agent": "Pelican/phase3"}
            )
            response = local.conn.getresponse()
            data = response.read()
            if response.status == 200:
                return data
            if response.status in (403, 404):
                break
            raise OSError(response.status)
        except (OSError, http.client.HTTPException):
            local.conn.close()
            del local.conn
            if attempt == 2:
                raise
            time.sleep(2**attempt)
    raise ValueError("tile unavailable")


def render(view, z):
    cells, left, top, x, y, w = tiles(view, z)

    def tile(ij):
        path = cached(z, *ij)
        if not path:
            path = ROOTS[-1] / f"{z}/{ij[0]}/{ij[1]}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            raw = fetch(o.ESRI % (z, ij[1], ij[0]))
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            tmp = path.with_suffix("." + str(threading.get_ident()))
            tmp.write_bytes(raw)
            tmp.replace(path)
            return im
        return Image.open(path).convert("RGB")

    im = Image.new(
        "RGB",
        (
            256 * (1 + max(i for i, j in cells) - left),
            256 * (1 + max(j for i, j in cells) - top),
        ),
    )
    for (i, j), tile_im in zip(cells, o.POOL.map(tile, cells)):
        im.paste(tile_im, ((i - left) * 256, (j - top) * 256))
    return im.resize((1024, 1024), Image.Resampling.LANCZOS, (x, y, x + w, y + w))


def make(r):
    target = CROPS / (r["id"][4:] + ".jpg")
    if target.exists():
        return True
    try:
        im = render(r["view"], r["zoom"])
        if ImageStat.Stat(im.convert("L")).stddev[0] < 5:
            return False
        im.save(target, quality=95)
        return True
    except Exception as exc:
        print(r["id"], str(exc)[:90], flush=True)
        return False


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        rows = plan()
        for r in rows:
            r["zoom"], r["missing"] = choose(r["view"])
        (D / "plans.json").write_text(json.dumps(rows))
        print(
            "cached",
            sum(r["missing"] == 0 for r in rows),
            "missing tiles",
            sum(r["missing"] for r in rows),
        )
    else:
        rows = read("plans")
        if sys.argv[1] == "cached":
            rows = [r for r in rows if not r["missing"]]
        with ThreadPoolExecutor(4) as pool:
            print("rendered", sum(pool.map(make, rows)))
