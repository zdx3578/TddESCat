from copy import deepcopy
from unittest import TestCase

from scripts.v22_operational import digest
from tests.bench.v22_frame_transfer import audit, replay


class FrameTransfer(TestCase):
    def setUp(self):
        def row(index, pixels, outcome, x):
            part = dict(definition=str(x), phase=dict(kind="indexed", index=0),
                        cells=[[x, 0, 1]], old=9, value=4)
            return dict(programs=[part], step=index, frame=[pixels], frame_digest=digest([pixels]),
                        before=str(index), probe=[2, -1, -1], arms=dict(probe="a", issued="b"),
                        complete=dict(probe=outcome))
        frames = [[9, i, i, j] for j in [2, 3] for i in [1, 0]]
        self.source = dict(game="a", seal="one",
                           rows=[row(k, f, bool(f[1]), 0) for k, f in enumerate(frames)])
        self.target = dict(game="a", seal="two",
                           rows=[row(1, [8, 9, 1, 1], True, 1), row(2, [8, 9, 1, 1], True, 1),
                                 row(3, [8, 9, 0, 1], False, 1), row(4, [8, 9, 0, 0], True, 1)])

    def test_reconstruct_all_singletons_and_same_site_repeats(self):
        expected = replay(self.source, self.target)
        self.assertEqual(expected["roots"], 2)
        self.assertEqual(expected["fresh"], 3)
        self.assertEqual(expected["summary"]["moved"], dict(unknown=1, right=1, wrong=1))
        self.assertTrue(expected["observations"][2]["moved"]["conflict"])
        self.assertEqual(expected["observations"][0]["raw"]["unbound"], "1")
        self.assertEqual(audit(self.source, self.target, expected)["errors"], [4])
        for key in ("label", "arms", "shift", "owners", "before", "mode", "raw", "moved"):
            corrupt = deepcopy(expected)
            corrupt["observations"][0][key] = None
            with self.assertRaises(ValueError, msg=key):
                audit(self.source, self.target, corrupt)

    def test_untrusted_labels_do_not_change_predictions(self):
        left = replay(self.source, self.target)
        for r in self.target["rows"]:
            r["complete"]["probe"] = not r["complete"]["probe"]
        right = replay(self.source, self.target)
        for a, b in zip(left["observations"], right["observations"], strict=True):
            self.assertEqual((a["raw"], a["moved"]), (b["raw"], b["moved"]))
        for key, value in (("step", 3), ("frame_digest", "other"), ("probe", [3, -1, -1])):
            invalid = deepcopy(self.target)
            invalid["rows"][0][key] = value
            with self.assertRaises(ValueError, msg=key):
                replay(self.source, invalid)
        self.target["rows"][0]["programs"][0]["phase"]["index"] = 1
        with self.assertRaises(ValueError):
            replay(self.source, self.target)
