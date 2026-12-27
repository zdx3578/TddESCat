"""Independent exhaustive witness checks on small observed role domains."""
from collections import defaultdict
from itertools import chain, combinations, product
from random import Random
import unittest

from scripts.v22_operational import conflict, features, projection
from scripts.v22_reader_check import generated_sections, generated_word, reader_policy
from tests.bench.v22_partition_audit import canonical, kernel, ROOT
from tddesc_tools.toolchain import runtime_config

AXES = ("command", "radius", "generated", "offsets", "preceding", "binding")


def reference(pattern, rows, answers, invent):
    inputs = [features(pattern, (u, 0), (a, x+u, y), prev) for (a, x, y), prev, u in rows]
    keys = ["command"]
    if any(f["command"] == 6 for f in inputs):
        keys.append("radius")
    initial = conflict(inputs, answers, keys)
    policy = None
    if "radius" in keys and initial != [0, 0]:
        if invent and all(f["command"] == 6 for f in inputs):
            points = [(x, y) for (_, x, y), _, _ in rows]
            policy = reader_policy(pattern, points, answers)
            if policy:
                keys.append("generated")
                for f, pt in zip(inputs, points, strict=True):
                    f["generated"] = generated_word(policy, pattern, pt)
        keys.append("offsets")
    if conflict(inputs, answers, keys) != [0, 0]:
        keys += ["preceding", "binding"]
    fibres = defaultdict(set)
    for row, y in zip(inputs, answers, strict=True):
        fibres[projection(row, keys)].add(y)
    failed = [i for i, row in enumerate(inputs, 1) if len(fibres[projection(row, keys)]) != 1]
    if len(failed) == len(rows):
        return None
    target = [None if i in failed else y for i, y in enumerate(answers, 1)]
    minima = []
    for k in range(len(keys)+1):
        for choice in combinations(keys, k):
            if conflict(inputs, target, choice) == [0, 0] and not any(set(c) < set(choice) for c in minima):
                minima.append(choice)
    minima.sort(key=lambda v: ("binding" in v, len(v), "preceding" in v,
                               len({projection(r, v) for r in inputs}), [AXES.index(t) for t in v]))
    best = minima[0]
    cuts = [conflict(inputs, target, [j for j in best if j != t]) for t in best]
    return initial, failed, policy, inputs, minima, cuts


class RoleFit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = kernel(runtime_config(ROOT).with_name("action-category.toml"))
        cls.ask, cls.metrics = cls.worker.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.worker.__exit__(None, None, None)

    def compare(self, rows, answers, invent=True):
        pattern = [(0, 0, 1), (0, 2, 1), (2, -1, 3)]
        questions = dict.fromkeys(q for q, _, _ in rows)
        ids = {item: i for i, item in enumerate(questions, 1)}
        answers = canonical(answers)
        body = [[len(ids), int(invent)], [len(pattern)], [v for x, y, _ in pattern for v in (x, y)],
                list(chain.from_iterable(ids)), list(chain.from_iterable(
                    (ids[q], prev, u, answer) for (q, prev, u), answer in zip(rows, answers, strict=True)))]
        result = type(self).ask(74, len(rows), "fit_role", body)
        expected = reference(pattern, rows, answers, invent)
        if expected is None:
            self.assertEqual(result, [0])
            return
        obs, failed, policy, inputs, keys, cuts = expected
        raw = iter(result)
        self.assertEqual([next(raw) for _ in range(4)], [1, *obs, len(failed)])
        self.assertEqual([next(raw) for _ in failed], failed)
        proof = [next(raw) for _ in range(next(raw))]
        if policy:
            known = [policy["definitions"], policy["partitions"], len(policy["policies"])]
            for p in policy["policies"]:
                known.extend([p["classes"], len(p["code"]), *chain.from_iterable(p["code"])])
            for r in inputs:
                known.extend([len(r["generated"]), *r["generated"]])
            self.assertEqual(proof, known)
        else:
            self.assertTrue(not proof or len(proof) == 3 and proof[2] == 0)
        for q in questions:
            offsets = features(pattern, (0, 0), q, 0)["offsets"]
            self.assertEqual([next(raw) for _ in range(1+2*len(offsets))],
                             [len(offsets), *chain.from_iterable(offsets)])
        self.assertEqual(next(raw), len(keys))
        for choice in keys:
            self.assertEqual([next(raw) for _ in range(1+len(choice))],
                             [len(choice), *(AXES.index(k)+1 for k in choice)])
        self.assertEqual(list(raw), list(chain.from_iterable(cuts)))

    def test_all_policies_are_live_even_when_the_first_has_an_answer(self):
        shape = [(0, 0, 1), (0, 1, 1)]
        for a, b in [((1, 0), (-1, 0)), ((1, 0), (0, -1))]:
            pts = [a, b, a]
            labels = [1, 2, 1]
            reader = reader_policy(shape, pts, labels)
            probes = list(product(range(-3, 4), repeat=2))
            original = {}
            for policies in (reader["policies"], reader["policies"][::-1]):
                body = [[1, -len(policies)], [2], [0, 0, 0, 1], *[[1, x, y] for x, y in probes], [len(pts)],
                        [k for (x, y), t in zip(pts, labels, strict=True) for k in (1, x, y, t)]]
                for policy in policies:
                    body.extend([[len(policy["code"])], list(chain.from_iterable(policy["code"]))])
                raw = iter(type(self).ask(20, len(probes), "interpret", body))
                self.assertEqual([next(raw) for _ in range(3)], [1, len(policies), len(probes)])
                self.assertGreater(next(raw), next(raw))
                self.assertEqual([next(raw) for _ in policies], [p["classes"] for p in policies])
                pools = [[]]+[[next(raw) for _ in range(next(raw))] for _ in range(next(raw))]
                self.assertEqual(len(set(map(tuple, pools))), len(pools))
                seen = set()
                for probe in probes:
                    model = dict(reader, policies=policies)
                    expected = generated_sections(model, shape, pts, labels, probe)
                    code = next(raw)
                    word = tuple(next(raw) for _ in range(next(raw)))
                    evidence = [pools[next(raw)] for _ in policies]
                    self.assertEqual(evidence, expected["evidence"])
                    value = expected["answer"]
                    if value is None:
                        value = (-2 if expected["missing"] else -1) if expected["conflict"] else 0
                    self.assertEqual(code, value)
                    self.assertEqual(original.setdefault(probe, code), code)
                    self.assertEqual(word, generated_word(model, shape, probe) if value > 0 else ())
                    if evidence[0] and code <= 0:
                        seen.add(code)
                self.assertIsNone(next(raw, None))
                if b == (-1, 0):
                    if policies == reader["policies"]:
                        self.assertIn(0, seen)
                    self.assertEqual(original[(-1, -3)], 0)
                else:
                    mixed = generated_sections(reader, shape, pts, labels, (-3, -1))
                    self.assertTrue(mixed["conflict"] and mixed["missing"])
                    self.assertIsNone(mixed["answer"])

    def test_aliased_readings_ties_invention_and_unknowns(self):
        left, right, tied, first, second = (6, -1, 0), (6, 1, 0), (6, 0, 1), (1, -1, -1), (2, -1, -1)
        for points in [(left, right, tied, right), (first, first, second, first),
                       (tied, left, first, second), (right, right, right, right)]:
            rows = list(zip(points, (0, 0, 1, 1), (1, 2, 1, 2), strict=True))
            for labels in product((1, 2), repeat=4):
                for invent in (False, True):
                    self.compare(rows, labels, invent)
        self.compare([(left, 0, 1)]*2, [2, 1])
        self.compare([(left, 0, 1)]*2+[(right, 1, 2)], [1, 2, 1])
        self.compare([(left, 0, 1)], [1])

    def test_reordered_and_withdrawn_observations(self):
        random = Random(226)
        vocabulary = [(6, 0, 1), (6, -1, 2), (6, 0, 0), (6, 3, -1), (6, 1, 1), (4, -1, -1)]
        for _ in range(80):
            n = random.randint(4, 15)
            rows = [(random.choice(vocabulary), random.randint(0, 3), random.randint(1, 3)) for _ in range(n)]
            answers = [random.randint(1, 3) for _ in rows]
            self.compare(rows, answers)
            self.compare(rows[-2::-1], answers[-2::-1])
