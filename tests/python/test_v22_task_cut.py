from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from tests.bench.v22_task_cut import ROUNDS, assign, fit_scope, freeze, novel_scope, recover, verify, visible


class Cut(unittest.TestCase):
    def test_recovered_and_unbound_holdout(self):
        population = recover()
        train = population["train"]
        self.assertEqual((train["interventions"], len(train["rows"]), len(train["origins"])), (22, 44, 2))
        self.assertEqual(len(population["historical"]), 11)
        self.assertEqual(len(train["offsets"]), 11)
        self.assertEqual({tuple(sorted(q)) for q in train["rows"]},
                         {("answer", "before", "click", "members")})
        unseen = population["unseen"]
        self.assertNotEqual(unseen["first"], unseen["archived_next"])
        self.assertTrue(unseen["roots"])
        self.assertFalse(any(x in train["origins"] for x in unseen["roots"]))
        groups = population["rounds"]
        self.assertEqual(tuple(groups), ROUNDS)
        ordered = [g for a in groups.values() for g in a]
        self.assertEqual(len(set(ordered)), 25)
        reversed_list = ordered[::-1]
        self.assertEqual(groups, assign(reversed_list, population["source"]["ancestor"]))
        with self.assertRaises(ValueError):
            assign(reversed_list[:-1]+[reversed_list[0]], population["source"]["ancestor"])

    def test_unseen_shapes_are_bound_before_consumption(self):
        before = [[4, 4, 0, 4, 4, 0, 4, 4]]
        members = [(1, 0), (0, 0), (4, 0), (3, 0)]
        left = [[0, 0, 0, 4, 4, 0, 4, 4]]
        right = [[4, 4, 0, 0, 0, 0, 4, 4]]
        cut = fit_scope((members, before, [((0, 0), [left]), ((3, 0), [right])]))
        self.assertEqual(novel_scope(cut, before), [[6, 0]])
        bad = deepcopy(before)
        bad[0][7] = 1
        self.assertFalse(visible(bad, cut["shape"], [6, 0]))
        self.assertEqual(novel_scope(cut, bad), [])

    def test_recompute_on_changed_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"cut"
            freeze(path)
            verify(path)
            with self.assertRaises(FileExistsError):
                freeze(path)
            target = path/"unseen.json"
            data = json.loads(target.read_bytes())
            data["first"] = data["archived_next"]
            target.write_text(json.dumps(data))
            from hashlib import sha256
            seal = path/"seal.json"
            summary = json.loads(seal.read_bytes())
            summary["unseen"] = sha256(target.read_bytes()).hexdigest()
            seal.write_text(json.dumps(summary))
            with self.assertRaisesRegex(ValueError, "changed source"):
                verify(path)
