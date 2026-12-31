"""Audit the exact kernel, minimal selections, and row provenance."""
from itertools import combinations, product
from pathlib import Path
import unittest

from scripts.v22_member_quotients import solve
from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_partition_audit import kernel

ROOT = Path(__file__).resolve().parents[2]


class MemberEquations(unittest.TestCase):
    def test_all_boolean_selections(self):
        for n in range(1, 5):
            edges = list(combinations(range(1, n + 1), 2))
            for selected in product((False, True), repeat=len(edges)):
                pairs = [p for p, take in zip(edges, selected, strict=True) if take]
                for excluded in ([], [n]):
                    q = solve(n, pairs, excluded)
                    want = {v for v in product((False, True), repeat=n)
                            if not any(v[i - 1] for i in excluded)
                            and all(v[i - 1] == v[j - 1] for i, j in pairs)}
                    available = q["allowed"]
                    got = [tuple(i in subset for i in q["projection"])
                           for k in range(len(available) + 1) for subset in combinations(available, k)]
                    self.assertEqual(set(got), want)
                    self.assertEqual(len(got), len(want))
                    self.assertEqual(len(q["forest"]), n - len(set(q["projection"])))

    def test_reject_non_labels(self):
        for heading in [(True, [], []), (0, [], []), (3, [(1, 4)], []),
                        (3, [(True, 1)], []), (3, [[1]], []), (3, [], [0])]:
            with self.assertRaises(ValueError):
                solve(*heading)

    def test_wire(self):
        requests = [(5, [(1, 4), (2, 3), (3, 4)], [5]),
                    (5, [(4, 1), (4, 3), (3, 2), (1, 1), (3, 2)], [3, 2]),
                    (2, [], []), (3, [], [3, 1]), (1, [(1, 1)], [1])]
        body, expected = [], [len(requests)]
        for n, pairs, excluded in requests:
            body.append((n, len(pairs), len(excluded)))
            if pairs:
                body.append([i for pair in pairs for i in pair])
            if excluded:
                body.append(excluded)
            q = solve(n, pairs, excluded)
            expected.extend([n, len(q["forest"]), len(q["allowed"]), len(q["blocked"]),
                             *q["projection"], *q["forest"], *q["allowed"],
                             *(i for pair in q["blocked"] for i in pair)])
        with kernel(runtime_config(ROOT).with_name("action-category.toml")) as (query, _):
            self.assertEqual(query(78, len(requests), "member_quotients", body), expected)

    def test_independent_proof_inputs_preserve_rows_and_types(self):
        from tests.bench.v22_member_proof import wire, examples

        cases = dict(examples())
        self.assertEqual((sum(cases.values()), len(cases)), (1101, 1118))
        self.assertFalse(cases["4|1,4;2,3;3,4||1;2;2;1|1;2|1;2|"])
        self.assertFalse(cases["3|1,2||1;1;1|1|1|"])
        request = dict(width=4, pairs=[[1, 4], [2, 3], [3, 4]], excluded=[])
        proof = solve(**request)
        self.assertEqual(wire(request, proof), "4|1,4;2,3;3,4||1;1;1;1|1;2;3|1|")
        for altered in (dict(proof, projection=["1;1;1;1"]), dict(proof, allowed=[True]),
                        dict(proof, forest=[1.0]), dict(proof, blocked=[[1]]), dict(proof, extra=[])):
            with self.assertRaises(ValueError):
                wire(request, altered)
