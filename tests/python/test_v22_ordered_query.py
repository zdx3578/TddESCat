import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v22_ordered_query import choose, origin, session


def item(n, same, base, fresh=False):
    return dict(command=[n, -1, -1], fresh=fresh, requests=[dict(expected=8, closure=same, previous=base)])


class QueryTests(unittest.TestCase):
    def test_choice_uses_all_legal_preissues_and_excludes_historical_command(self):
        rows = [item(1, 8, 8), item(2, 8, 3), item(3, 4, 8), item(4, 4, 8, True), item(5, 4, 8, True)]
        self.assertEqual(choose(rows, [1, 2, 3, 4, 5], None), rows[3])
        self.assertEqual(choose(rows, [1, 2, 3, 4, 5], [4, -1, -1]), rows[4])
        self.assertEqual(choose(rows[:3], [1, 2, 3], [3, -1, -1]), rows[1])
        with self.assertRaises(ValueError):
            choose(rows[1:], [1, 2, 3, 4, 5], None)
        with self.assertRaises(ValueError):
            choose(rows, [1, 2, 3, 4, 6], None)
        self.assertIsNone(choose([dict(rows[0], requests=[])], [1], None))
        self.assertIsNone(choose([rows[0]], [1], [1, -1, -1]))

    def test_no_synthetic_payment_for_passive_or_repeated_commands(self):
        cmd = [1, -1, -1]
        other = [3, -1, -1]
        old = dict(frame=[[[0]]], state="NOT_FINISHED", levels_completed=0, win_levels=1,
                   available_actions=[1, 3])
        new = dict(old, frame=[[[1]]])
        self.assertIsNone(origin(old, old, cmd, other, "last", "event"))
        self.assertEqual(origin(old, new, cmd, cmd, "last", "event"), "last")
        self.assertEqual(origin(old, new, cmd, other, "last", "event"), "event")
        self.assertIsNone(origin(old, new, cmd, cmd, None, "event"))

    def test_reordered_or_resealed_wire_fails_before_payment(self):
        with TemporaryDirectory() as folder:
            wire = Path(folder)/"query.gz"
            with gzip.open(wire, "wt") as stream:
                for row in (dict(kind="command", number=0, value=dict(action=[0, -1, -1], seal="other"), time_ns=1),
                            dict(kind="receipt", number=0, value={}, time_ns=2)):
                    print(json.dumps(row), file=stream)
            with session(None, Path(folder)) as exchange, self.assertRaisesRegex(ValueError, "misordered"):
                exchange("unnamed", [dict(action=(0, -1, -1))], [1, -1, -1], wire, "sealed")
