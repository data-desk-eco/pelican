# /// script
# dependencies = ["pillow", "numpy", "scipy", "scikit-image"]
# ///
from functools import lru_cache
import base64, io, json, math, os, re, threading, time
import urllib.request as U
import sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from skimage import measure

R, N, BUDGET = 6378137, 1024, 800
C, D = 2 * math.pi * R, Path(__file__).parent
ESRI = ("https://services.arcgisonline.com/arcgis/rest/services/"
        "World_Imagery/MapServer/tile/%d/%d/%d")
HAVE = os.environ.get("TILES", "tiles")
POOL = ThreadPoolExecutor(16)
GUIDE = (D / "guide.txt").read_text(encoding="utf-8")
BOUNDARY = (
    "Trace the entire {kind} at the centre. "
    "First locate its outer fence, perimeter roads or edge of worked ground. "
    "Then check all four sides for omitted yards, storage and utilities. "
    "Where a road divides the works, look for pipe racks, gantries or "
    "conveyors linking the blocks within that perimeter. Include both sides "
    "of internal roads. Follow the actual boundary around separately "
    "enclosed neighbours and unused land.")
INSTRUCTION = (
    " Plan 4 to 8 main corners around the whole site before drawing. "
    "Cover all four sides. Skip minor jogs. Use a single straight L for each "
    "slope. Return only one clockwise SVG path from the upper left, absolute "
    "coordinates 0 to 1000 on both axes. M x y, H x, V y, L x y, Z.")
NUM = r"(?:0|[1-9][0-9]{0,2}|1000)"
PATH = re.compile(rf"M ?{NUM} {NUM}(?: [HV] {NUM}| L {NUM} {NUM}){{2,63}} Z")


ANCHOR = ("The centre of this photograph is a known point at a {kind}, "
          "such as an emission source or a catalogue location. "
          "Trace the entire site that point belongs to.")
NONE = "M 500 500 H 500 V 500 Z"


def ask(kind, anchor=False):
    k = kind.replace("_", " ")
    return (ANCHOR.format(kind=k) + BOUNDARY.split(".", 1)[1] if anchor
            else "Draw only the final unmarked photograph. "
            + BOUNDARY.format(kind=k)) + INSTRUCTION


def vertices(t):
    p, x, y = [], 0, 0
    for c, a, b in re.findall(r"([MHVL]) ?(\d+)(?: (\d+))?(?= [HVLZ])", t):
        x, y = (float(a), y) if c == "H" else (x, float(a)) if c == "V" \
            else (float(a), float(b))
        p.append((x, y))
    return p


def parse(t):
    p = vertices(t) if PATH.fullmatch(t) else []
    return p if len(p) < 64 and len(set(p)) >= 3 else []


def merc(lon, lat):
    y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    return math.radians(lon) * R, y * R


def ll(p, v):
    x, y, s, a = v
    c, d = math.cos(math.radians(a)), math.sin(math.radians(a))
    u, w = (p[0] - N / 2) * s / N, (p[1] - N / 2) * s / N
    x, y = x + u * c - w * d, y - u * d - w * c
    return [math.degrees(x / R),
            math.degrees(2 * math.atan(math.exp(y / R))) - 90]


def tile(z, i, j):
    f, g = Path.home() / f".cache/pelican/{z}/{i}/{j}.jpg", f"{HAVE}/{z}/{i}/{j}.jpg"
    if os.path.exists(g):
        return Path(g).read_bytes()
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(4):
            try:
                b = U.urlopen(ESRI % (z, j, i), timeout=30).read()
                break
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(2 ** attempt)
        t = f.with_suffix(f".{threading.get_ident()}")
        t.write_bytes(b)
        t.replace(f)
    return f.read_bytes()


def square(x, y, s, n):
    z = min(19, math.ceil(math.log2(n * C / s / 256)))
    while 1:
        k = 256 * 2**z / C
        l, t, w = (x + C / 2 - s / 2) * k, (C / 2 - y - s / 2) * k, s * k
        i, j, m = int(l // 256), int(t // 256), int(w // 256) + 2
        ab = [(a, b) for a in range(m) for b in range(m)]
        g = list(POOL.map(lambda p: tile(z, i + p[0], j + p[1]), ab))
        if len(set(g)) > 1 or z < 9:
            break
        z -= 1
    im = Image.new("RGB", (m * 256, m * 256))
    for (a, b), v in zip(ab, g):
        im.paste(Image.open(io.BytesIO(v)), (a * 256, b * 256))
    l, t = l - i * 256, t - j * 256
    return im.resize((n, n), 1, (l, t, l + w, t + w))


@lru_cache(maxsize=1)
def orientation_weights():
    r = np.hypot(*np.mgrid[-1 : 1 : N * 1j, -1 : 1 : N * 1j])
    return np.exp(-8 * r * r)


def frame(x, y, s, n):
    big, k = square(x, y, s * 1.5, n * 3 // 2), n // 4
    box = (k, k, k + n, k + n)
    g = np.asarray(big.crop(box).convert("L").resize((N, N)), float)
    gy, gx = np.gradient(ndimage.gaussian_filter(g, 2))
    z = (gx * gx + gy * gy) * orientation_weights()
    a = np.angle((z * np.exp(4j * np.arctan2(gy, gx))).sum()) / 4
    a = round(math.degrees(a), 1)
    return big.rotate(a, Image.BICUBIC).crop(box), a


def mask(rings):
    m = Image.new("1", (N, N))
    for r in rings:
        if len(r) > 2:
            ImageDraw.Draw(m).polygon([tuple(p) for p in r], fill=1)
    return m


def joint(p, im):
    from contour import align
    from fit import straighten
    if len(p) < 3:
        return []
    e = np.roll(p, -1, 0) - np.asarray(p)
    gentle = np.count_nonzero(np.all(e != 0, 1)) > len(p) / 4
    return align(straighten(p, im, gentle=gentle, adaptive=True), im)


def fitted(p, im):
    if not p:
        return [], []
    d = [[x * 1.024, y * 1.024] for x, y in p]
    return d, joint(d, im) or d


def b64(im):
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=90)
    return base64.b64encode(b.getvalue()).decode()


def photo(b):
    return {"type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + b}}


def post(url, path, d):
    r = U.Request(url + path, json.dumps(d).encode(),
                  {"Content-Type": "application/json"})
    with U.urlopen(r, timeout=900) as f:
        return json.load(f)


def publish_preview(jpeg, kind, points, done):
    """Publish one atomic snapshot for the menu bar, even from a CLI process."""
    if sys.platform != "darwin" or os.getenv("PELICAN_PREVIEW") == "0":
        return
    root = Path.home() / ".cache/pelican"
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as f:
            try:
                json.dump(dict(jpeg=jpeg, kind=kind, points=points, done=done), f)
                f.close()
                os.replace(f.name, root / "live.json")
            finally:
                Path(f.name).unlink(missing_ok=True)
    except OSError:
        pass  # A read-only cache must not interrupt inference.


def stream(im, kind, url):
    img = b64(im.resize((768, 768), 1))
    messages = [{"role": "system", "content": GUIDE},
                {"role": "user", "content": [photo(img), {"type": "text", "text": ask(kind, True)}]}]
    prompt = post(url, "/apply-template", {"messages": messages, "reasoning_effort": "off",
                  "chat_template_kwargs": {"enable_thinking": False}})["prompt"]
    prompt = re.sub(r"<__media_\d+__>", "<__media__>", prompt) + "M"
    body = {"prompt": {"prompt_string": prompt, "multimodal_data": [img]},
            "cache_prompt": True, "temperature": 0, "n_predict": BUDGET,
            "stream": True, "stop": ["Z"]}
    request = U.Request(url + "/completion", json.dumps(body).encode(),
                        {"Content-Type": "application/json"})
    path = "M"
    publish_preview(img, kind, [], False)
    with U.urlopen(request, timeout=900) as response:
        for line in response:
            if line.startswith(b"data: {"):
                token = json.loads(line[6:])["content"]
                path += token
                if token.strip() in ("H", "V", "L"):
                    publish_preview(img, kind, vertices(path), False)
                yield token
    publish_preview(img, kind, parse(path.split("Z")[0].strip() + " Z"), True)
