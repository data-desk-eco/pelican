import unittest

from score import score
from shapely.geometry import box, mapping


class AttributionTest(unittest.TestCase):
    def setUp(self):
        self.a = box(0, 0, 0.001, 0.001)
        self.b = box(0.002, 0, 0.003, 0.001)

    def check(self, same, points, predictions):
        ids = ["a", "a" if same else "b"]
        sources = [dict(lon=x, lat=0.0005) for x in points]
        pair = dict(same=same, sites=ids, sources=sources, kind="well_pad", metres=100)
        runs = [
            dict(
                site=k,
                source=p,
                geometry=mapping(g) if g is not None else None,
                status="drawn" if g is not None else "declined",
            )
            for k, p, g in zip(ids, sources, predictions)
        ]
        return score(pair, runs, {"a": self.a, "b": self.b})

    def test_neighbour(self):
        r = self.check(False, [0.0005, 0.0025], [self.b, self.b])
        self.assertTrue(r["a_wrong_neighbour"])
        self.assertFalse(r["match"])

    def test_buffer(self):
        r = self.check(True, [0.0005, 0.0011], [self.a, self.a])
        self.assertTrue(r["match"])
        self.assertFalse(r["strict"])
        self.assertFalse(self.check(True, [0.0005, 0.0012], [self.a, self.a])["match"])

    def test_false_merge(self):
        both = box(0, 0, 0.003, 0.001)
        r = self.check(False, [0.0005, 0.0025], [both, both])
        self.assertTrue(r["match"])
        self.assertFalse(r["same"])

    def test_decline(self):
        r = self.check(True, [0.0004, 0.0008], [None, self.a])
        self.assertFalse(r["match"])
        self.assertEqual(r["a_iou"], 0)
        self.assertIsNone(r["max_gap_m"])


if __name__ == "__main__":
    unittest.main()
