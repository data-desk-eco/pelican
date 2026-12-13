"""Local line fitting for paths in Outline Lab's 1024-pixel frame."""

import math

import numpy as np
from PIL import ImageFilter
from scipy.spatial import ConvexHull
from skimage.measure import approximate_polygon

import outline


def trim_spurs(points):
    # A long, thin excursion can change the perimeter without adding real area.
    if len(points) < 8:
        return points
    p = np.array(points, float)
    width = max(3, int(np.ptp(p, axis=0).max() * 0.045) | 1)
    mask = np.array(outline.mask([points]))
    opened = outline.ndimage.grey_opening(mask, size=(width, width))
    if opened.sum() < 0.90 * mask.sum():
        return points
    rings = outline.measure.find_contours(np.pad(opened, 1), 0.5)
    if len(rings) != 1:
        return points
    r = max(rings, key=len)[:, ::-1] - 1
    r = outline.measure.approximate_polygon(r, 2)
    if (
        np.linalg.norm(np.diff(r, axis=0), axis=1).sum()
        > 0.83 * np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1).sum()
    ):
        return points
    return r[:-1].tolist()


def straighten(points, im, *, gentle=False, adaptive=False):
    """Bridge shallow recesses, then fit long edges to local photo gradients."""
    if len(points) < 3:
        return []
    if gentle:
        points = trim_spurs(points)
    _, first = np.unique(points, axis=0, return_index=True)
    p = np.asarray(points, float)[np.sort(first)]
    if len(p) < 3 or np.linalg.matrix_rank(p - p[0]) < 2:
        return []
    span = np.ptp(p, axis=0).max()
    # Orthogonal drafts need more simplification than direct diagonal strokes.
    tolerance = 0.014 if gentle else 0.07
    # Retain real bays. Bridge shallow indentations that cut a long edge.
    shell = ConvexHull(p)
    hull = np.sort(shell.vertices)
    # An unusually long perimeter often comes from a repeated H/V staircase.
    # Bridge more of its teeth, then keep the smaller corners of the envelope.
    perimeter = np.linalg.norm(p - np.roll(p, 1, axis=0), axis=1).sum()
    jagged = adaptive and not gentle and perimeter > 1.2 * shell.area
    if jagged:
        tolerance = 0.045
    keep = np.ones(len(p), bool)
    for i, j in zip(hull, np.r_[hull[1:], hull[0] + len(p)]):
        ids = np.arange(i + 1, j) % len(p)
        if not len(ids):
            continue
        x, y = p[j % len(p)] - p[i]
        depth = np.abs((p[ids] - p[i]) @ [y, -x]) / np.hypot(x, y)
        if depth.max() < min(
            span * (0.025 if gentle else 0.17),
            np.hypot(x, y) * (0.55 if jagged else 0.26),
        ):
            keep[ids] = False
    p = p[keep]
    p = np.roll(p, -np.argmax(np.linalg.norm(p - p.mean(axis=0), axis=1)), axis=0)
    p = approximate_polygon(np.vstack([p, p[0]]), span * tolerance)[:-1]
    if len(p) < 3:
        return points
    gray = im.convert("L").resize((1024, 1024)).filter(ImageFilter.GaussianBlur(1.5))
    gy, gx = np.gradient(np.asarray(gray, float))
    lines = []
    for a, b in zip(p, np.roll(p, -1, axis=0)):
        mid = (a + b) / 2
        theta = math.atan2(*(b - a)[::-1])
        length = np.linalg.norm(b - a)
        angles = theta + np.deg2rad(np.arange(-12, 13))
        n = np.stack([-np.sin(angles), np.cos(angles)], axis=1)
        d = np.arange(-36, 37)
        sample = np.linspace(-0.44, 0.44, 80) * length
        xy = (
            mid
            + n[:, None, None, :] * d[None, :, None, None]
            + (n[:, None, None, ::-1] * [1, -1]) * sample[None, None, :, None]
        )
        x, y = np.moveaxis(np.rint(xy).astype(int).clip(0, 1024 - 1), -1, 0)
        strength = np.abs(
            gx[y, x] * n[:, 0, None, None] + gy[y, x] * n[:, 1, None, None]
        )
        score = (
            np.minimum(strength, 10).mean(axis=2)
            - (0.075 if gentle else 0.043) * abs(d)
            - (0.1 if gentle else 0.065) * np.abs(np.arange(-12, 13))[:, None]
        )
        i, j = np.unravel_index(score.argmax(), score.shape)
        lines.append((n[i], mid @ n[i] + d[j]))
    result = p.copy()
    for i, a in enumerate(p):
        ns, rhs = zip(lines[i - 1], lines[i])
        if abs(np.linalg.det(ns)) < 0.35:
            continue
        vertex = np.linalg.solve(ns, rhs)
        if np.linalg.norm(vertex - a) < min(
            65, 0.55 * min(np.linalg.norm(a - p[j % len(p)]) for j in [i - 1, i + 1])
        ):
            result[i] = vertex
    return result.tolist()
