from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.bench import v22_fibre_synthesis as trial


class FibreSynthesis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corpus = trial.inputs(trial.HISTORY, trial.LIVE)
        path = trial.ROOT / "tests/fixtures/v22_fibre_synthesis/audit.json.gz"
        packed = path.read_bytes()
        if sha256(packed).hexdigest() != "af6ada9951e9fad91dbc30ce7aba1930d2e6075be286d70e8ed3f82c696ea1b9":
            raise ValueError("changed historical fibre audit")
        cls.audit = json.loads(gzip.decompress(packed))

    def test_distinct_training_review_and_later_tasks(self):
        stages, population = self.corpus
        self.assertEqual([len(stage) for stage in stages], [67, 232, 1474])
        self.assertEqual(len({c[3] for stage in stages for c in stage}), 1773)
        sources = [{c[2][0] for c in stage} for stage in stages]
        self.assertFalse(sources[0] & sources[1])
        self.assertFalse((sources[0] | sources[1]) & sources[2])
        self.assertEqual(sources[2], set(population["held"]))
        with (
            patch.object(Path, "read_bytes", side_effect=AssertionError("borrowed current source")),
            patch.object(Path, "read_text", side_effect=AssertionError("borrowed current release")),
        ):
            self.assertEqual(len(trial.verify(self.audit, self.corpus, historical=True)), 6)
        self.assertIs(self.audit["seal"]["control"], False)
        self.assertIs(self.audit["seal"]["production"], False)

    def test_current_parent_is_rebuilt(self):
        # A stale file cannot authorize a call even when the archived
        # program is still mathematically correct.
        with patch.object(Path, "read_bytes", return_value=b"changed source"), self.assertRaises(ValueError):
            trial.verify(self.audit, self.corpus)
        with patch.object(trial, "numbers", return_value=[[1, 2, 3]]), self.assertRaises(ValueError):
            trial.check_wires(self.audit["seal"]["wires"])

    def test_support_and_order(self):
        expected = [[0, 0, 2, 1, 2], [0, 0, 1, 1], [1, 1, 0, 2, 1], [1, 2, 4, 4, 3, 1], [1, 2, 4, 1, 2, 4], []]
        self.assertEqual([trial.answer(*c) for c in trial.CONTRAST], expected)
        for key in ("restored", "withdrawn", "stale", "parent_removed"):
            used = self.audit[key][-len(expected) :]
            self.assertEqual([v for _, v in used], expected)
            self.assertEqual([u[1] for u, _ in used], [int(key == "restored")] * len(expected))

    def test_stale_finite_graph(self):
        for family, index in ((0, 2), (0, 6), (0, 10), (0, -4), (1, 2), (1, -1)):
            wires = deepcopy(self.audit["seal"]["wires"])
            wires[family][index] += 1
            with self.subTest(family=family, index=index), self.assertRaises(ValueError):
                trial.check_wires(wires, historical=True)

    def test_profile_counts_independent_problems(self):
        events = self.audit["observations"]
        training = self.corpus[0][0]
        self.assertEqual(trial.profiles(events), [[59, 341, 75, 59], [8, 20, 15, 4]])
        with self.assertRaises(ValueError):
            trial.freeze(training + training, events + events)
        with self.assertRaises(ValueError):
            trial.freeze(training, list(reversed(events)))

    def test_retirement_follows_the_source(self):
        training = self.corpus[0][0]
        seal = self.audit["seal"]
        role = {c[2][3] for c in training if c[0] == "join"}
        exclusive = next(c[2][3] for c in training if c[2][3] not in role)
        self.assertEqual(trial.permissions(seal, [c for c in training if c[2][3] != exclusive]), [0, 1])
        self.assertEqual(trial.retirement(seal, training)["flags"], [0, 0])
        self.assertEqual(trial.permissions(seal, training), [1, 1])
        self.assertEqual(trial.permissions(seal, training[::-1]), [0, 0])

    def test_audit_rejects_wrong_context(self):
        for field in ("production", "graph", "source", "consumer", "credit", "cost", "withdrawn", "reuse"):
            audit = deepcopy(self.audit)
            group = audit["records"][0]["groups"][0]
            if field == "production":
                audit["seal"]["control"] = True
            elif field == "graph":
                audit["seal"]["graph"]["gap/ActionCognition/bin/serve.g"] = "0" * 64
            elif field == "source":
                group["jobs"][0]["source"] = group["jobs"][1]["source"]
            elif field == "consumer":
                group["jobs"][0]["used"][1] = 0
            elif field == "credit":
                group["result"]["faster"] = not group["result"]["faster"]
            elif field == "cost":
                group["jobs"][0]["cost"][1] += 1
            elif field == "withdrawn":
                audit["withdrawn"][0] = audit["restored"][0]
            else:
                audit["trial"][0] = 1 - audit["trial"][0]
            with self.subTest(field=field), self.assertRaises(ValueError):
                trial.verify(audit, self.corpus, historical=True)

    def test_no_grant_on_wall_or_local_regression(self):
        parent = [[100, 120, 8, 10]] * trial.ROUNDS
        child = [[80, 90, 8, 10]] * trial.ROUNDS
        costs = [[100, 120, 80, 90]]
        self.assertTrue(trial.estimate([parent, child], costs)["faster"])
        wall = [[80, 121, 8, 10]] * trial.ROUNDS
        self.assertFalse(trial.estimate([parent, wall], costs)["faster"])
        even = costs + [[70, 80, 100, 110]]
        self.assertFalse(trial.estimate([parent, child], even)["faster"])
        with self.assertRaises(ValueError):
            trial.estimate([parent, child[:-1]], costs)
        with self.assertRaises(ValueError):
            trial.estimate([parent, [[80, 90, 8, 9]] * trial.ROUNDS], costs)

    def test_pay_every_native_request(self):
        detail = [[[[25, 30]] * trial.ROUNDS, [[75, 85]] * trial.ROUNDS]]
        samples = [[[100, 125, 8, 10]] * trial.ROUNDS]
        self.assertEqual(trial.measured(detail, samples, 1, 2), [[25, 30], [75, 85]])
        with self.assertRaises(ValueError):
            trial.measured(detail, [[[99, 125, 8, 10]] * trial.ROUNDS], 1, 2)

    def test_first_conflict_has_the_request_and_both_answers(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            case = trial.CONTRAST[0]
            changed = [0, 0, 1, 3]
            expected = trial.answer(*case)
            with self.assertRaises(ValueError):
                trial.check(folder, case, "child", changed, expected)
            first = json.loads((folder / "first-error.json").read_text())
            self.assertEqual(first, dict(case=list(case), use="child", actual=changed, reference=expected))
