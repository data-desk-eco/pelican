# /// script
# requires-python = ">=3.11"
# dependencies = ["pillow", "numpy", "scipy", "scikit-image", "duckdb", "shapely"]
# ///
import csv, json, os, sys, time
from pathlib import Path
from PIL import Image
import outline as o

URL = os.environ.get("PELICAN_URL", "http://127.0.0.1:9964").rstrip("/")
SIZE = {"compressor_station": 1000, "pump_station": 1150,
        "processing_plant": 2200, "oil_terminal": 1850, "coal_terminal": 3150,
        "lng_terminal": 2400, "power_plant": 1500, "refinery": 4400,
        "coal_mine": 5100}


def initial_view(s):
    return [*o.merc(s["lon"], s["lat"]), SIZE[s["kind"]]]


def site(s, model_id):
    t0, v, log = time.time(), initial_view(s), []
    for step in range(3):
        im, a = o.frame(*v, o.N)
        text, p = draw(im, s["kind"])
        lo, hi = (min(map(min, p)), max(map(max, p))) if p else (0, 0)
        w = max(max(x for x, _ in p) - min(x for x, _ in p),
                max(y for _, y in p) - min(y for _, y in p)) if p else 0
        log.append([*v, a, text])
        k = 2 if p and (lo < 25 or hi > 975) else .5 if 0 < w < 100 else 1
        if step == 2 or k == 1 or not 150 <= v[2] * k <= 12000 or len(log) > 1 and \
                k != log[-2][-1]:
            break
        v = [*v[:2], v[2] * k]
        log[-1].append(k)
    d, f = o.fitted(p, im)
    v = [*v, a]
    return s | {"view": v, "log": log, "text": text, "model": model_id,
                "drawn": time.strftime("%Y-%m-%d"),
                "ring": [o.ll(q, v) for q in f + f[:1]],
                "edge": bool(p) and (lo < 25 or hi > 975),
                "sec": round(time.time() - t0, 1)}


def draw(im, kind):
    path = "M"
    live = os.getenv("PELICAN_PREVIEW")
    if live:
        im.resize((640,640)).save(live + ".tmp", "JPEG")
        os.replace(live + ".tmp", live + ".jpg")
    for token in o.stream(im, kind, URL):
        path += token
        if live and token.strip() in ("H","V","L"):
            preview(live, o.vertices(path), kind, False)
    path = path.split("Z")[0].strip() + " Z"
    points = o.parse(path)
    if live:
        preview(live, points, kind, True)
    return path, points


def preview(live, points, kind, done):
    Path(live+".tmp").write_text(json.dumps(dict(points=points, kind=kind, done=done)))
    os.replace(live+".tmp", live+".json")


def batch(source, out):
    import duckdb
    from shapely.geometry import Polygon
    with o.U.urlopen(URL+"/v1/models", timeout=10) as response:
        model = json.load(response)["data"][0]["id"]
    db = duckdb.connect()
    db.execute("load spatial")
    db.execute("""create table sites(id varchar primary key, kind varchar, lat double,
               lon double, model varchar, drawn date, path varchar, edge boolean,
               geometry geometry, outcome varchar)""")
    with open(source, newline="", encoding="utf-8-sig") as f:
        for s in csv.DictReader(f):
            r = site(dict(id=s["id"], kind=s["kind"], lat=float(s["lat"]), lon=float(s["lon"])), model)
            g = Polygon(r["ring"]) if r["ring"] else None
            ok = g is not None and g.is_valid and g.area > 0
            status = ("clipped" if r["edge"] else "candidate") if ok else (
                "abstained" if r["text"] == o.NONE else "invalid")
            db.execute("insert into sites values (?, ?, ?, ?, ?, ?, ?, ?, ST_GeomFromText(?), ?)",
                       [r[k] for k in ("id","kind","lat","lon","model","drawn","text","edge")]
                       + [g.wkt if ok else None, status])
            print(r["id"], status, flush=True)
    db.table("sites").write_parquet(str(out), compression="zstd")


if __name__ == "__main__":
    cmd, src, arg = sys.argv[1:]
    if cmd == "draw":
        im = Image.open(src).convert("RGB")
        if im.width != im.height:
            sys.exit("Use a square image.")
        path, points = draw(im.resize((1024,1024),1), arg)
        print(json.dumps({"path":path, "polygon":o.fitted(points, im.resize((1024,1024),1))[1]}))
    else:
        batch(src, arg)
