"""Jointly align the vertices of a closed outline to photographic edges."""

import numpy as np
from scipy import ndimage as ndi
from skimage.measure import approximate_polygon

import outline


def cycle(weights):
    """Max-sum on a ring. Keep every starting state until the last edge."""
    cost = weights[0]
    back = []
    for w in weights[1:]:
        via = cost[:, :, None] + w[None, :, :]
        back.append(via.argmax(axis=1))
        cost = via.max(axis=1)
    start = cost.diagonal().argmax()
    j = start
    ids = []
    for b in reversed(back):
        j = b[start, j]
        ids.append(j)
    return np.array([start, *reversed(ids)])


def likelihood(im, p):
    """Estimate local foreground preference away from the uncertain boundary."""
    rgb = np.asarray(im.convert("RGB").resize((512, 512)), np.float32)
    gray = rgb.mean(axis=-1)
    mean = ndi.uniform_filter(gray, 11)
    texture = np.sqrt(np.maximum(ndi.uniform_filter(gray**2, 11) - mean**2, 0))
    green = ndi.uniform_filter(rgb[:, :, 1] - rgb[:, :, 0], 7)
    features = [mean, texture, green]
    ranges = [(0, 256), (0, 64), (-50, 50)]
    mask = np.asarray(outline.mask([p.tolist()]))[::2, ::2]
    inside = ndi.binary_erosion(mask, iterations=6)
    outside = ndi.binary_dilation(mask, iterations=48) & ~ndi.binary_dilation(
        mask, iterations=6
    )
    bins = tuple(
        np.clip((f - a) * 16 / (b - a), 0, 15).astype(int)
        for f, (a, b) in zip(features, ranges)
    )

    def density(zone):
        counts = np.zeros((16, 16, 16))
        np.add.at(counts, tuple(b[zone] for b in bins), 1)
        return ndi.gaussian_filter(counts, 0.85) / max(zone.sum(), 1)

    a, b = density(inside), density(outside)
    return ndi.uniform_filter(((a - b) / (a + b + 0.0001))[bins], 6)


def signed_area(p):
    x, y = p.T
    return (x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2


def simple(p):
    """Reject crossings, repeated vertices and edges that fold back on themselves."""
    if len(p) < 3 or abs(signed_area(p)) < 1:
        return False

    def cross(a, b):
        return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]

    q = np.roll(p, -1, axis=0)
    edge = q - p
    prev = np.roll(edge, 1, axis=0)
    if np.any((abs(cross(prev, edge)) < 1e-8) & ((prev * edge).sum(axis=1) <= 0)):
        return False
    sides = cross(edge[:, None, :], p[None, :, :] - p[:, None, :])
    meets = sides * np.roll(sides, -1, axis=1) <= 0
    overlap = np.minimum(p, q)[:, None, :] <= np.maximum(p, q)[None, :, :]
    hits = meets & overlap.all(axis=2)
    i, j = np.triu_indices(len(p), 2)
    return not np.any(hits[i, j] & hits[j, i] & ((j - i) < len(p) - 1))


def align(points, im):
    """Refine one closed draft in the lab's 1024 px coordinate frame."""

    if len(points) < 3:
        return []
    p = np.asarray(points, float)
    if not simple(p):
        return []
    pieces = []
    for a, b in zip(p, np.roll(p, -1, axis=0)):
        pieces.extend(
            np.linspace(
                a, b, max(1, round(np.linalg.norm(b - a) / 100)), endpoint=False
            )
        )
    base = np.array(pieces)
    lengths = np.linalg.norm(np.roll(base, -1, axis=0) - base, axis=1)
    if min(lengths) < 2:
        return points
    p = base.copy()
    gray = np.asarray(im.convert("L").resize((1024, 1024)), np.float32)
    field = likelihood(im, p)
    area = signed_area(p)
    sign = np.sign(area)
    grid = np.mgrid[-2:3, -2:3].reshape(2, -1).T
    for step, sigma in [(16, 4), (7, 2.5), (3, 1.6), (1, 1)]:
        gy, gx = np.gradient(ndi.gaussian_filter(gray, sigma))
        candidates = (p[:, None] + grid * step).clip(0, 1023)
        delta = np.linalg.norm(candidates - base[:, None], axis=2)
        # Each edge votes on all 25 x 25 combinations of endpoint positions.
        weights = []
        for i, a in enumerate(candidates):
            j = (i + 1) % len(p)
            b = candidates[j]
            edge = b[None, :, :] - a[:, None, :]
            length = np.maximum(np.linalg.norm(edge, axis=2), 1)
            dx, dy = np.moveaxis(edge / length[:, :, None], -1, 0)
            t = np.linspace(0.025, 0.975, 40)
            xy = a[:, None, None, :] + edge[:, :, None, :] * t[None, None, :, None]
            x, y = np.moveaxis(np.rint(xy).astype(int), -1, 0)
            g = (gx[y, x] * dy[:, :, None] - gy[y, x] * dx[:, :, None]) * sigma
            g = np.clip(g, -15, 15)
            support = 0.7 * np.abs(g).mean(axis=2) + 0.3 * np.abs(g.mean(axis=2))
            cosine = (edge @ (base[j] - base[i])) / (length * lengths[i])

            def side(distance, x=x, y=y, dx=dx, dy=dy):
                u = (x[:, :, ::4] - dy[:, :, None] * sign * distance) / 2
                v = (y[:, :, ::4] + dx[:, :, None] * sign * distance) / 2
                return field[
                    v.astype(int).clip(0, 511), u.astype(int).clip(0, 511)
                ].mean(axis=2)

            region = side(16) - side(-16)
            value = (
                support
                + 2 * region
                - 0.0014 * (delta[i, :, None] ** 2 + delta[j, None, :] ** 2)
                - 8 * (1 - cosine)
            ) * lengths[i] - 1.7 * length
            value[
                (length < 0.4 * lengths[i])
                | (length > 1.75 * lengths[i])
                | (cosine < 0.48)
            ] = -np.inf
            weights.append(value)
        candidate = candidates[np.arange(len(p)), cycle(weights)]
        if simple(candidate) and 0.70 < signed_area(candidate) / area < 1.35:
            p = candidate
    simplified = approximate_polygon(np.vstack([p, p[0]]), 7)[:-1]
    if simple(simplified) and 0.70 < signed_area(simplified) / area < 1.35:
        return simplified.tolist()
    return p.tolist()
