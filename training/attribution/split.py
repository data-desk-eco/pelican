"""Create deterministic source pairs and quarantine entire neighbourhoods."""

import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import shape

D = Path("private/phase3")
GAP = 2000
OIL = set(
    "oil_gas_facility processing_plant refinery well_pad compressor_station oil_terminal field_station pump_station lng_terminal gas_storage".split()
)


def read(name):
    return json.loads((D / (name + ".json")).read_text())


def xyz(lon, lat):
    x, y = map(math.radians, (lon, lat))
    return 6371000 * np.array(
        [math.cos(y) * math.cos(x), math.cos(y) * math.sin(x), math.sin(y)]
    )


def ball(row):
    if not row.get("geom"):
        return xyz(row["lon"], row["lat"]), 0
    w, s, e, n = shape(row["geom"]).bounds
    # Conservative upper bound on distance via meridian and parallel.
    return xyz((w + e) / 2, (s + n) / 2), 111200 * (e - w + n - s) / 2


def neighbours(left, right, gap):
    a, ra = map(np.array, zip(*map(ball, left)))
    b, rb = map(np.array, zip(*map(ball, right)))
    tree = cKDTree(b)
    max_r = max(rb)
    for i, centre in enumerate(a):
        for j in sorted(tree.query_ball_point(centre, gap + ra[i] + max_r)):
            if math.dist(centre, b[j]) <= gap + ra[i] + rb[j]:
                yield i, j


def rank(r):
    return hashlib.sha256(r["id"].encode()).hexdigest()


def point(p):
    return xyz(p["lon"], p["lat"])


def same(r):
    obs = r["observations"]
    if len(obs) < 2:
        return
    a = np.array(list(map(point, obs)))
    d = np.linalg.norm(a[:, None] - a, axis=2)
    # Prefer cross-sensor pairs, then greater separation.
    flare = np.array([p["kind"] == "flare" for p in obs])
    i, j = np.unravel_index(
        np.argmax(d + 1e7 * ((d >= 50) & (flare[:, None] != flare))), d.shape
    )
    if d[i, j] >= 50:
        return pair(r, r, obs[i], obs[j])


def pair(a, b, p, q):
    return dict(
        sites=[a["id"], b["id"]],
        sources=[p, q],
        metres=round(math.dist(point(p), point(q)), 1),
        same=a["id"] == b["id"],
        kind=a["kind"] if a["kind"] == b["kind"] else "oil_gas_facility",
    )


def main():
    prior = read("prior") + read("legacy")
    ids = {r["id"] for r in csv.DictReader(open(D / "ids.csv"))}
    assert ids == {r["id"] for r in prior}
    candidates = sorted(read("candidates"), key=rank)

    # Keep pilot regions out of evaluation and training.
    def pilot(r):
        w, s, e, n = shape(r["geom"]).bounds
        return (
            w < -103.32
            and e > -103.78
            and s < 32.06
            and n > 31.77
            or w < 69.95
            and e > 69.76
            and s < 22.45
            and n > 22.27
        )

    clean = [r for r in candidates if r["id"] not in ids and not pilot(r)]
    blocked = {i for i, _ in neighbours(clean, prior, GAP)}
    pool = [r for i, r in enumerate(clean) if i not in blocked]
    oil = [r for r in pool if r["kind"] in OIL]
    used, pairs = set(), []
    for i, j in neighbours(oil, oil, 800):
        a, b = oil[i], oil[j]
        if i >= j or used.intersection((a["id"], b["id"])):
            continue
        if not shape(a["geom"]).disjoint(shape(b["geom"])):
            continue
        p, q = min(
            ((p, q) for p in a["observations"] for q in b["observations"]),
            key=lambda pq: math.dist(*map(point, pq)),
        )
        row = pair(a, b, p, q)
        if 50 <= row["metres"] <= 800:
            pairs.append(row)
            used.update(row["sites"])
        if len(pairs) == 50:
            break
    print("different", len(pairs))
    for domain, count in [(oil, 150), ([r for r in pool if r["kind"] not in OIL], 50)]:
        for r in domain:
            if r["id"] in used:
                continue
            row = same(r)
            if row:
                pairs.append(row)
                used.add(r["id"])
                count -= 1
            if count == 0:
                break
    held = [r for r in pool if r["id"] in used]
    excluded = {i for i, _ in neighbours(clean, held, GAP)}
    train = [r for i, r in enumerate(clean) if i not in excluded]
    assert not any(neighbours(train, held, GAP))
    assert not any(neighbours(held, prior, GAP))
    for name, rows in [("reference", held), ("pairs", pairs), ("train_pool", train)]:
        (D / (name + ".json")).write_text(json.dumps(rows, sort_keys=True))
    with (D / "benchmark.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "pair",
                "same",
                "type",
                "metres",
                "site_a",
                "site_b",
                "source_a",
                "source_b",
                "country",
                "subset",
            ]
        )
        by_id = {r["id"]: r for r in held}
        for i, r in enumerate(pairs):
            w.writerow(
                [
                    i,
                    r["same"],
                    r["kind"],
                    r["metres"],
                    *r["sites"],
                    *(p["id"] for p in r["sources"]),
                    by_id[r["sites"][0]]["country"],
                    "pilot" if i in (0, 1, 2, 50, 51, 52) else "held_out",
                ]
            )
    with (D / "training_pairs.csv").open("w") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "site",
                "kind",
                "country",
                "metres",
                "source_a",
                "source_b",
                "cross_kind",
                "review",
            ]
        )
        for site in train:
            r = same(site)
            if r:
                a, b = r["sources"]
                w.writerow(
                    [
                        site["id"],
                        site["kind"],
                        site["country"],
                        r["metres"],
                        a["id"],
                        b["id"],
                        a["kind"] != b["kind"],
                        "pending",
                    ]
                )
    print(
        len(pool),
        "eligible",
        len(held),
        "reserved",
        len(train),
        "training candidates",
        sum(same(r) is not None for r in train),
        "with separated sources",
    )
    print(
        "cross-kind",
        sum(
            p["same"] and p["sources"][0]["kind"] != p["sources"][1]["kind"]
            for p in pairs
        ),
    )


if __name__ == "__main__":
    main()
