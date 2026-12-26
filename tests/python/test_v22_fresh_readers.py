from copy import deepcopy
import unittest

from scripts.v22_fresh_readers import candidate_rows, evidence, prepare, scores
from tests.bench.v22_task_cut import archive, recover


class FrozenBranches(unittest.TestCase):
    def test_bindings_and_domains(self):
        cut = recover()
        prefix = archive(cut["source"]["game"], cut["source"]["prefix"])
        opening = next(prefix)
        start = opening["response"]
        data = prepare(cut, opening, start, {tuple(next(prefix)["action"])})
        self.assertEqual(len(data["questions"]), 11)
        self.assertTrue(data["historical_commands"])
        for q in data["questions"]:
            self.assertNotIn("answer", q)
            self.assertEqual(evidence(q, start["frame"][-1]), q["before"])
        lost = deepcopy(start)
        u, v = data["roots"][0]
        lost["frame"][-1][v][u] += 1
        with self.assertRaisesRegex(ValueError, "binding lost"):
            prepare(cut, opening, lost, set())
        locked = dict(start, available_actions=[1, 2])
        with self.assertRaisesRegex(ValueError, "no comparable"):
            prepare(cut, opening, locked, set())

    def test_competing_answers_and_incomplete_observations(self):
        shape = dict(shape=[[0, 0, 1], [2, 1, 1]], offsets=[[0, 0], [0, 1], [1, 2], [1, 1]])
        qs = candidate_rows(shape, [[1, 2, 0], [2, 3, 1], [1, 0, 0]], [[0, 0]])
        p = dict(definition="left", guesses=[[1, 1], [0, 0], [3, 1], None])
        r = scores([p], qs, [[1, 1], [0, 0], None, [0, 0]])
        self.assertEqual(r["left"], dict(opportunities=4, changes=1, holds=1, incomparable=1, unknown=1))
        with self.assertRaises(ValueError):
            scores([p, p], qs, [[0, 0]]*4)
        with self.assertRaises(ValueError):
            scores([p], qs, [[0, 0]]*3)
