"""Check finite transport paths and relation images from their occurrence maps."""
from itertools import product
from random import Random
import unittest

from scripts.v21_action_category import ACTION_OPERATIONS
from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_partition_audit import canonical, kernel, ROOT


class GeneratedControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worker = kernel(runtime_config(ROOT).with_name("action-category.toml"))
        cls.ask, cls.metrics = cls.worker.__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.worker.__exit__(None, None, None)

    @staticmethod
    def compare(size, body):
        return GeneratedControl.ask(ACTION_OPERATIONS.index("squares")+1, size, "squares", body)

    def test_all_binary_transport_paths(self):
        # Independent of the order in which CAP numbers a pullback.
        columns = list(product((1, 2), repeat=2))
        graphs = list(product(columns, repeat=4))
        body, expected = [[3]], []
        for f, u, v, g in graphs:
            body.extend([[2, 2, 2, 2], f, u, v, g])
            expected.extend(v[i-1] for i in f)
            expected.extend(g[i-1] for i in u)
        self.assertEqual(self.compare(len(graphs), body), expected)

    def test_noninjective_partial_relations_and_repeated_occurrences(self):
        rng = Random(7141)
        for _ in range(120):
            n, m = rng.randint(1, 12), rng.randint(1, 11)
            middle = rng.randint(1, n + m)
            a, b = canonical(rng.randrange(n) for _ in range(n)), [rng.randint(1, middle) for _ in range(n)]
            c, d = [rng.randint(1, middle) for _ in range(m)], canonical(rng.randrange(m) for _ in range(m))
            out = self.compare(n, [[4], [m, middle], a, b, c, d])
            count = out[0]
            self.assertEqual(len(out), 1 + 3*count)
            paths = sorted(zip(out[1:1+count], out[1+count:1+2*count], out[1+2*count:], strict=True))
            self.assertEqual([(x, y) for x, y, _ in paths],
                             [(x+1, y+1) for x, i in enumerate(b) for y, j in enumerate(c) if i == j])
            self.assertEqual(canonical(k for _, _, k in paths),
                             canonical((a[x-1], d[y-1]) for x, y, _ in paths))
