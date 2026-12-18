import copy
import unittest

from scripts.v14_public_validation import semantic_digest
from tests.bench.v21_group_translation import binding, evaluate


class SetTranslationTests(unittest.TestCase):
    def setUp(self):
        self.action = {"id": 2}
        self.frame = [[5] * 8 for _ in range(7)]
        for row in self.frame[1:4]:
            row[1] = row[5] = 4
        role = dict(template=semantic_digest([[0, y, 4] for y in range(3)]),
                    color=4, area=3, offsets=[[0, 0], [4, 0]])
        writes = [[4, 4], [4, 5], [5, 4]]
        term = dict(kind="group_translation", dx=0, dy=1, roles=[role], fill_color=5, writes=writes)
        self.parts = [[a, b, [dict(term, pair=[a, b])], ["constant", 0, 0] if b == 5 else ["copy", 0, -1], False]
                      for a, b in writes]

    def read(self, parts):
        scene, profile = binding(self.frame, self.action)
        return evaluate(["joint", parts], self.frame, self.action, scene, profile)

    def test_entire_union_and_overlap(self):
        _, claim = self.read(self.parts)
        self.assertEqual([len(x) for x in claim], [4, 2, 2])
        self.assertEqual({(x, y) for part in claim for x, y, _, _ in part},
                         {(x, y) for y in range(1, 5) for x in (1, 5)})
        self.frame[4][1] = 8
        self.assertIsNone(self.read(self.parts))
        self.frame[4][1] = 5
        self.frame[3][1] = 5
        self.assertIsNone(self.read(self.parts))

    def test_reject_wrong_partition_or_inverse(self):
        for parts in (self.parts[:2], self.parts[::-1], self.parts * 2):
            with self.assertRaises(ValueError):
                self.read(parts)
        parts = copy.deepcopy(self.parts)
        parts[0][3] = ["copy", 0, 1]
        with self.assertRaises(ValueError):
            self.read(parts)
        self.parts[0][2][0]["roles"][0]["offsets"] = [[0, 0], [0, 4]]
        self.assertIsNone(self.read(self.parts))
