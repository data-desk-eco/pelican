"""Use one identical frame for both targets of each neighbouring-site pair."""

from concurrent.futures import ThreadPoolExecutor

from prepare import D, choose, read, render


def make(item):
    i, r = item
    p = D / "joint" / f"{i}.jpg"
    if not p.exists():
        z, _ = choose(r["view"])
        render(r["view"], z).save(p, quality=95)
    return i


if __name__ == "__main__":
    (D / "joint").mkdir(exist_ok=True)
    with ThreadPoolExecutor(3) as pool:
        print(len(list(pool.map(make, enumerate(read("links"))))))
