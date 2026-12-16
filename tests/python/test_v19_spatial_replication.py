import unittest
from copy import deepcopy

from scripts.v19_spatial_replication import checked_replication, spatial_replication


class SpatialReplicationTests(unittest.TestCase):
    def setUp(self):
        self.source = {}
        for seq, (name, command, x) in enumerate((("reset", 0, 6), ("a", 3, 1), ("b", 2, 3), ("c", 2, 5))):
            frame = [[0] * 10 for _ in range(5)]
            frame[1][x], frame[2][x] = 1, 2
            action = dict(id=command)
            self.source[name] = (dict(sequence=seq, event_id=name, action=action,
                                      before_ref=(None, "reset", "a", "b")[seq]),
                                 dict(game_id="g", guid="run", state="NOT_FINISHED", levels_completed=0,
                                      frame=[frame]))
        target = dict(role=[[0, 0, 1], [0, 1, 2]], orientations=[], orientation=None,
                      signal=None, destination=[7, 1], binding=dict(point=[5, 1], orientation=1))
        self.use = dict(definition=dict(owner="spatial", ports=[], action=dict(id=2), target=target),
                        scope="scope", before_ref="c", cutoff=3, training=sorted(self.source))

    def derive(self):
        return spatial_replication(self.use, self.source.__getitem__)

    def test_prefix_and_boundary(self):
        p = self.derive()
        self.assertEqual(p["reads"], ["a", "b", "c"])
        self.assertEqual(p["witnesses"], ["b", "c"])
        self.source["reset"][1].clear()
        self.assertEqual(self.derive(), p)
        self.use["training"].remove("b")
        self.assertIsNone(self.derive())

    def test_counterexample_and_protocol(self):
        self.use["replication"] = self.derive()
        check = lambda v: checked_replication(self.use, v, self.source.__getitem__)
        self.assertTrue(check(1)["replication_proof"])
        with self.assertRaises(ValueError):
            check(0)
        self.use["replication"]["witnesses"].pop()
        with self.assertRaises(ValueError):
            check(1)
        self.source["b"][1]["frame"] = deepcopy(self.source["a"][1]["frame"])
        self.assertIsNone(self.derive())
        del self.use["replication"]
        with self.assertRaises(ValueError):
            check(1)

    def test_ambiguous_signal_and_isolation(self):
        self.source["a"][1]["frame"][0][1][3] = 7
        self.assertEqual(self.derive()["witnesses"], ["c"])
        self.source["b"][1]["frame"][0][1][8] = 1
        self.source["b"][1]["frame"][0][2][8] = 2
        self.assertIsNone(self.derive())
        self.setUp()
        self.source["a"][0]["action"]["id"] = 7
        self.assertIsNone(self.derive())
        self.setUp()
        self.source["b"][1]["levels_completed"] = 1
        self.assertIsNone(self.derive())
        self.setUp()
        self.use["definition"]["target"]["signal"] = dict(
            field=dict(box=dict(x=0, y=0, height=1, width=1), scale=1, background=1),
            expected=dict(width=1, height=1, mask="1", pigment=0))
        self.assertIsNotNone(self.derive())
        self.source["b"][1]["frame"][0][0][0] = 5
        self.assertIsNone(self.derive())
