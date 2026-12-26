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

    def test_exact_archive_interface_and_reset_flag(self):
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        from scripts.v22_sdk_branches import TrialEnvironments, read_arm
        cut = recover()["source"]
        stream = archive(cut["game"], cut["prefix"])
        initial, trial = next(stream), next(stream)
        class Source:
            def __init__(self, *_):
                self.environment = object()

            def call(self, game, issue):
                return (initial, trial)[issue.step]["response"]
        with tempfile.TemporaryDirectory() as tmp, patch("scripts.v22_sdk_branches.PublicSDK", Source):
            root = Path(tmp)
            path = root/"t.gz"
            args = cut["game"], [initial], trial["action"], path, "seal"
            with TrialEnvironments(root, root) as trials:
                trials.capture(*args)
            r, response = read_arm(*args)
            self.assertEqual((r["status"], r["verified"], response), ("aligned", 1, trial["response"]))
            with self.assertRaises(ValueError):
                read_arm(*args[:-1], "changed")
            altered = deepcopy(initial)
            altered["response"]["full_reset"] = not initial["response"]["full_reset"]
            path = root/"t2.gz"
            args = cut["game"], [altered], trial["action"], path, "seal"
            with TrialEnvironments(root, root) as trials:
                trials.capture(*args)
            mismatch, response = read_arm(*args)
            self.assertEqual((mismatch["first"], mismatch["fields"], response), (0, ["full_reset"], None))
