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
        self.assertEqual([next(raw) for _ in range(2*len(cuts))], list(chain.from_iterable(cuts)))
        # Compare to a quadratic oracle that is independent of both
        # operating implementations. Retain the original observation order.
        if failed:
            for key in keys:
                for name in key:
                    values = [projection(r, [k for k in key if k != name]) for r in inputs]
                    pairs = [(i, j) for j in range(len(rows)) for i in range(j) if values[i] == values[j]]
                    change = next(([i+1,j+1] for i,j in pairs if i+1 not in failed and j+1 not in failed
                                   and answers[i] != answers[j]), [0,0])
                    guard = [0,0,0]
                    for i, j in pairs:
                        if (i+1 in failed) == (j+1 in failed):
                            continue
                        known, blocked = (j, i) if i+1 in failed else (i, j)
                        opponent = next(n for n, f in enumerate(inputs)
                                        if f == inputs[blocked] and answers[n] != answers[blocked])
                        guard = [known+1, blocked+1, opponent+1]
                        break
                    self.assertTrue(change[0] or guard[0])
                    self.assertEqual([next(raw) for _ in range(5)], change + guard)
        self.assertIsNone(next(raw, None))

    def test_known_and_conflicting_domains_share_an_axis(self):
        rows = [((a,-1,-1), 0, b) for a,b in [(1,1),(2,1),(1,2),(1,2),(2,2),(1,3)]]
        for answers in product((1,2), repeat=len(rows)):
            self.compare(rows, answers)
            self.compare(rows[:-1], answers[:-1])
            self.compare(rows[::-1], answers[::-1])

    def test_native_menu_binding_and_all_competing_explanations(self):
        # Enumerate every legal point independently. The kernel can use the
        # much smaller inverse of observed offset words. All evidence rows
        # in the signed positive and negative pools must be reconstructible.
        pattern = [(0, 0, 1), (0, 1, 1)]
        rng = Random(974)
        questions = [(a, -1, -1) for a in (1, 2)] + [(6, x, y) for x, y in product(range(-1, 2), repeat=2)]
        cases = [([((6, 1, 0), 0, 1), ((6, 2, 0), 0, 1)], [1, 2]),
                 ([((1, -1, -1), 0, 1), ((2, -1, -1), 1, 2)], [1, 2])]
        for _ in range(120):
            rows = [(rng.choice(questions), rng.randrange(3), rng.choice([1, 2])) for _ in range(rng.randrange(4, 11))]
            cases.append((rows, [rng.choice([1, 2, 3]) for _ in rows]))
        observed = set()
        for permitted in ((1, 2, 6), (6,), (1, 2)):
            mask = [int(a in permitted) for a in range(1, 7)]
            jobs = []
            expected = []
            for rows, outcome in cases:
                ids = {q: i for i, q in enumerate(dict.fromkeys(q for q, _, _ in rows), 1)}
                labels = canonical(outcome)
                # Value 2 denotes a hold in this generated domain.
                hold = labels[outcome.index(2)] if 2 in outcome else 0
                places = [(1, 0, 1), (2, 0, 2), (3, 0, 0)]
                jobs.extend([[len(rows), len(ids), hold], [2], [0, 0, 0, 1],
                             list(chain.from_iterable(ids)),
                             [v for (q, prev, u), c in zip(rows, labels, strict=True) for v in (ids[q], prev, u, c)],
                             [len(places)], list(chain.from_iterable(places))])
                if len({v == hold for (q, _, _), v in zip(rows, labels, strict=True) if q[0] in permitted}) < 2:
                    expected.append([-1])
                    continue
                fit = reference(pattern, rows, labels, True)
                if fit is None or not set(fit[4][0]) & set(AXES[:4]):
                    expected.append([0])
                    continue
                _, failed, reader, inputs, keys, _ = fit
                groups = canonical([projection(r, keys[0]) for r in inputs])
                observed.add(len(keys) > 1)
                per_site = []
                for x, y, _ in places:
                    origin = (x, y)

                    def vote(q):
                        a, dx, dy = q
                        point = (a, x+dx, y+dy) if a == 6 else q
                        f = features(pattern, origin, point, 1, reader)
                        values = []
                        for k in keys:
                            indices = [i for i, r in enumerate(inputs) if projection(r, k) == projection(f, k)]
                            if not indices or any(i+1 in failed for i in indices):
                                return None
                            values.append(labels[indices[0]])
                            if k == keys[0]:
                                group = groups[indices[0]]
                        return (values[0], group) if len(set(values)) == 1 else None

                    negative = [i+1 for i, (q, _, _) in enumerate(rows) if labels[i] == hold and i+1 not in failed
                                and q[0] in permitted and (q[0] != 6 or 0 <= x+q[1] < 5 and 0 <= y+q[2] < 4)
                                and vote(q) == (hold, groups[i])]
                    accepted = {}
                    for q in [(1, -1, -1), (2, -1, -1)] + [(6, a-x, b-y) for a, b in product(range(5), range(4))]:
                        if not negative or q[0] not in permitted:
                            continue
                        word = features(pattern, (0, 0), q, 0)["offsets"]
                        generated = any("generated" in k for k in keys)
                        if not any(t[0] == q[0] and labels[i] != hold and i+1 not in failed
                                   and (q == t if generated else word == inputs[i]["offsets"])
                                   for i, (t, _, _) in enumerate(rows)):
                            continue
                        answer = vote(q)
                        if answer is None or answer[0] == hold:
                            continue
                        positives = [i+1 for i, (t, _, _) in enumerate(rows)
                                     if t[0] == q[0] and groups[i] == answer[1] and i+1 not in failed]
                        if positives:
                            accepted[q] = (answer[1], positives)
                    per_site.append((negative, accepted))
                expected.append(per_site)
            result = iter(type(self).ask(74, len(cases), "fit_role", [[-1, 1], [5, 4, 1, *mask], *jobs]))
            for (rows, goals), truth in zip(cases, expected, strict=True):
                raw = iter([next(result) for _ in range(next(result))])
                n = next(raw)
                if n <= 0:
                    self.assertEqual([n], truth)
                else:
                    for _ in range(n):
                        next(raw)
                    counts = [next(raw) for _ in range(9)]
                    self.assertEqual(counts[2], sum(counts[4:7])+counts[8])
                    pools = [[]]+[[next(raw) for _ in range(next(raw))] for _ in range(next(raw))]
                    admitted = 0
                    for rivals, commands in truth:
                        self.assertEqual([next(raw) for _ in range(next(raw))], rivals, (rows, goals))
                        seen = {}
                        for _ in range(next(raw)):
                            i, x, y, group, pool = [next(raw) for _ in range(5)]
                            key = (rows[i-1][0][0], x, y)
                            self.assertNotIn(key, seen)
                            seen[key] = group, pools[pool]
                        self.assertEqual(seen, commands, (rows, goals))
                        admitted += len(seen)
                    self.assertEqual(counts[0], sum(counts[1:4])+admitted)
                self.assertIsNone(next(raw, None))
            self.assertIsNone(next(result, None))
        self.assertEqual(observed, {False, True})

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
