# /// script
# dependencies = ["pillow", "numpy", "scipy", "scikit-image"]
# ///
import json, math, sys
from pathlib import Path
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).parent.parent / "engine"))
import outline as o

rows, T = [json.loads(l) for l in sys.stdin], 512
n = math.isqrt(len(rows) - 1) + 1
s = Image.new("RGB", (n * T, n * T))
for i, r in enumerate(rows):
    x, y, m, a = v = r["view"]
    im = o.frame(x, y, m, o.N)[0]
    c, k = math.cos(math.radians(a)), math.sin(math.radians(a))
    q = [((p[0] - x) / m * o.N, (y - p[1]) / m * o.N)
         for p in (o.merc(*p) for p in r["ring"])]
    d = ImageDraw.Draw(im)
    d.line([(u * c + w * k + 512, w * c - u * k + 512) for u, w in q],
           fill="#00ffff", width=4)
    d.ellipse((504, 504, 520, 520), outline="#ffd000", width=3)
    t = "%s %d m" % (r["kind"].replace("_", " "), m)
    d.rectangle((0, 0, 13 * len(t) + 8, 34), fill="black")
    d.text((6, 4), t, fill="white", font_size=24)
    s.paste(im.resize((T, T), 1), (i % n * T, i // n * T))
s.save(sys.argv[1], quality=85)
