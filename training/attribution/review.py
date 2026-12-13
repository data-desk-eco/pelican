import csv
import json
from pathlib import Path

from split import OIL, D, read, same

refs = {r["id"]: r for r in read("reference")}
pairs = read("pairs")
rows = []


def add(pair, sites, key, group):
    rows.append(
        dict(
            **pair,
            key=key,
            group=group,
            country=sites[0]["country"],
            refs=[s["geom"] for s in sites],
        )
    )


for row in csv.DictReader(open(D / "benchmark.csv")):
    i = int(row["pair"])
    pair = pairs[i]
    add(
        pair,
        [refs[k] for k in dict.fromkeys(pair["sites"])],
        f"pair {i}",
        "pilot"
        if row["subset"] == "pilot"
        else "same"
        if pair["same"]
        else "different",
    )
for site in sorted(read("train_pool"), key=lambda r: r["kind"] not in OIL):
    pair = same(site)
    if pair:
        add(pair, [site], site["id"], "train")
template = Path(__file__).with_suffix(".html").read_text()
(D / "review.html").write_text(
    template.replace("REVIEW_DATA", json.dumps(rows).replace("</", "<\\/"))
)
