from collections import Counter
from itertools import product
from types import SimpleNamespace
import unittest

from tests.bench import v22_row_cardinality as check
from tests.bench.v22_cardinality_cap import certificate
from tests.bench.v22_directed_live import sha


class Cardinality(unittest.TestCase):
    def test_native_pairing_and_actual_sites_are_required(self):
        edits = [(1, 4, 5), (2, 5, 4)]
        reply = "row 2 2 4 1 1 1 1 2 5 1 1 1 2 1"
        self.assertTrue(certificate(2, edits, reply)["balanced"])
        self.assertEqual(certificate(3, [], "row 3 0")["deficit"], 0)
        for altered in (reply[:-3] + "1 2", reply + " 0", reply.replace("4 1 1 1", "4 1 1 0")):
            with self.assertRaises(ValueError):
                certificate(2, edits, altered)
        changed = certificate(1, [(128, 11, 5)], "row 1 2 5 0 1 0 128 11 1 0 0 128")
        self.assertFalse(changed["balanced"])
        self.assertEqual(changed["deficit"], 1)

    def test_hamming_lower_bound_is_attainable_for_unrestricted_permutations(self):
        for size in range(1, 6):
            words = list(product(range(3), repeat=size))
            classes = {}
            for word in words:
                classes.setdefault(tuple(sorted(word)), []).append(word)
            for a, group in classes.items():
                for b in words:
                    low = min(
                        sum(x != y for x, y in zip(item, b, strict=True))
                        for item in group
                    )
                    self.assertEqual(low, check.histogram(a, b)["deficit"])
        self.assertEqual(
            check.histogram((0, 0, 1), (0, 2, 2)),
            dict(deficit=2, changed=2, added_labels=[2], lost_labels=[1]),
        )
        with self.assertRaises(ValueError):
            check.histogram((1, 2), (1,))

    def test_wrong_label_scope_or_later_witness(self):
        h = check.History()
        cmd = (6, 3, 5)
        h.first[cmd, "2"] = check.witness([(0, 1)], [], cmd, "2", 7, 2)
        plan = dict(
            port=[list(cmd), 2],
            event=9,
            gap="row_correspondence",
            evidence=[7],
            witness=[7, 1, 0],
            id="p",
        )
        h.check(plan)
        for item in (
            dict(port=[[6, 5, 3], 2]),
            dict(port=[list(cmd), 3]),
            dict(event=7),
            dict(evidence=[]),
            dict(witness=[7, 0, 1]),
            dict(gap="bounded_language"),
        ):
            with self.assertRaises(ValueError):
                h.check(dict(plan, **item))
        with self.assertRaises(ValueError):
            check.History().check(plan)
        with self.assertRaises(ValueError):
            check.witness([(0, 1), (0, 1)], [(0, 1)], cmd, "2", 7, 2)

    def test_old_obstruction_and_current_endpoint_are_distinct(self):
        # An earlier answer lost one position. This answer would be correct
        # under persistence even though rejection remains mandatory for the fit.
        h = check.History()
        cmd = (1, -1, -1)
        h.first[cmd, "1"] = check.witness([(0, 0), (0, 1)], [(0, 0)], cmd, "1", 2, 2)
        p = dict(
            port=[list(cmd), 1],
            event=3,
            gap="row_correspondence",
            evidence=[2],
            witness=[2, 2, 1],
            id="p",
        )
        state = dict(plan="p", state="row_correspondence")
        actor = dict(plans=[p], offers=[dict(command=list(cmd), fibres={"1": state})])
        d = dict(
            event=3,
            command=list(cmd),
            offers=dict(learn=actor),
            answers=dict(learn={"1": None}, cut={"1": None}),
        )
        paid = dict(
            transitions=dict(
                learn=dict(settlements={"1": dict(state, verdict="unknown")})
            )
        )
        frame = SimpleNamespace(aligned=True, image=bytes([1]))
        observed = h.consume(d, paid, frame, frame, 3)
        self.assertEqual(observed["deficit"], 0)
        self.assertEqual(observed["roles"][0]["prior_gap"], 2)
        totals = Counter()
        check.add([totals], observed)
        self.assertEqual(totals["blocked/same"], 1)
        self.assertEqual(totals["obstructed/row_correspondence/unknown"], 0)
        d["answers"]["learn"]["1"] = sha([(0, 0)])
        paid["transitions"]["learn"]["settlements"]["1"]["verdict"] = "right"
        with self.assertRaises(ValueError):
            h.consume(d, paid, frame, frame, 3)
