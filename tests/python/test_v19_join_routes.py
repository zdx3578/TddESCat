import unittest

from tests.bench.v14_construction_process import checked_join_compression, digest, exact_join_routes


class JoinRoutingTests(unittest.TestCase):
    def test_small_rectangle_and_legacy_routes(self):
        self.assertEqual(exact_join_routes(54, 3, "exact-row-pairs/v1"), ("galley", "index"))
        self.assertEqual(exact_join_routes(54, 3, "exact-row-pairs/v2"), ("index", "scan"))
        self.assertEqual(exact_join_routes(64, 64, "exact-row-pairs/v2"), ("index", "scan"))
        self.assertEqual(exact_join_routes(1, 4097, "exact-row-pairs/v2"), ("galley", "index"))
        with self.assertRaises(ValueError):
            exact_join_routes(1, 1, "other")

    def test_index_scan_certificate_cannot_relabel_a_trial(self):
        left, right = [[i % 2] for i in range(36)], [[1], [1], [3]]
        context = dict(version="exact-row-pairs/v2", left_keys=left, right_keys=right, types=dict(left=["X"], right=["X"]),
                       layout={}, consumer="exact-relation-join", direct="index", alternative="scan", schedule="default",
                       galley="0.2.2", frequency=dict(left=dict(distinct=2, maximum=18), right=dict(distinct=2, maximum=2)),
                       frequency_ns=1)
        scope = digest([context[k] for k in ("consumer", "version", "galley", "schedule", "types", "layout")])
        context["identity"] = digest(dict(left=digest(left), right=digest(right), scope=scope))
        reads = sorted([context["identity"], digest(left), digest(right)])
        row = dict(consumer=context["consumer"], scope=scope, reads=reads, dependency=digest(reads))
        pairs = [[i, j] for i in range(2, 37, 2) for j in (1, 2)]
        self.assertTrue(checked_join_compression(row, context, pairs, pairs))
        for changed in (dict(context, alternative="galley"), dict(context, version="exact-row-pairs/v1"),
                        dict(context, direct="scan", alternative="index")):
            with self.assertRaises(ValueError):
                checked_join_compression(row, changed, pairs, pairs)
        with self.assertRaises(ValueError):
            checked_join_compression(row, context, pairs, pairs[1:])
