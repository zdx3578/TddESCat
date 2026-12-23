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

    def test_large_rectangles_bind_pair_version_and_enumeration(self):
        from tests.bench.v14_construction_process import check_join_backend
        from tests.bench.v14_program_process import check_pair_sequence, checked_three_join_routes

        version = "exact-row-pairs/v3"
        self.assertEqual(exact_join_routes(64, 64, version), ("index", "scan"))
        self.assertEqual(exact_join_routes(4097, 1, version), ("left_index", "index"))
        self.assertEqual(exact_join_routes(0, 1, version), ("empty_input", None))
        ledger = dict(left=65, right=64, pair_version=version, schedule="default", first=False)
        check_join_backend(ledger, "left_index", "paired_direct", 3)
        check_join_backend(ledger, "index", "paired_alternative", 3)
        check_join_backend(ledger, "index", "ordinary", 3)
        for backend, lane in (("left_index", "paired_alternative"), ("index", "paired_direct"),
                              ("galley", "request"), ("scan", "ordinary")):
            with self.assertRaises(ValueError):
                check_join_backend(ledger, backend, lane, 3)
        with self.assertRaises(ValueError):
            check_join_backend(dict(ledger, first=True), "index", "request", 3)
        with self.assertRaises(ValueError):
            check_join_backend(ledger, "left_index", "request", 0)
        with self.assertRaises(ValueError):
            check_join_backend({"left": 65, "right": 64}, "left_index", "request")
        pairs = [[1, 1], [2, 1], [1, 2], [2, 2]]
        join = dict(left=[[]]*65, right=[[]]*64, context=dict(pair_version=version), pairs=pairs)
        check_pair_sequence(join, "left_index")
        check_pair_sequence(join, "index")
        with self.assertRaises(ValueError):
            check_pair_sequence(dict(join, pairs=sorted(pairs)), "left_index")
        with self.assertRaises(ValueError):
            check_pair_sequence(join, "galley")
        plan = dict(ordinal=1, paired=True, binary=["left_index", "index"], output="a",
                    operands=dict(direct=dict(sha256="a"), alternative=dict(sha256="a")))
        checked_three_join_routes(plan, "binary", (65, 64, 8, 1), True, "a", version)
        with self.assertRaises(ValueError):
            checked_three_join_routes(plan, "binary", (65, 64, 8, 1), True, "a", "exact-row-pairs/v2")

    def test_validly_resigned_route_does_not_certify_the_wrong_order_contract(self):
        version = "exact-row-pairs/v3"
        left, right = [[i] for i in range(65)], [[i] for i in range(64)]
        context = dict(version=version, left_keys=left, right_keys=right, types=dict(left=["X"], right=["X"]),
                       layout={}, consumer="exact-relation-join", direct="left_index", alternative="index",
                       schedule="default", galley="0.2.2", request_context=dict(before="real", pair_version=version),
                       frequency=dict(left=dict(distinct=65, maximum=1), right=dict(distinct=64, maximum=1)),
                       frequency_ns=1)
        scope = digest([context[k] for k in ("consumer", "version", "galley", "schedule", "types", "layout")])
        context["identity"] = digest(dict(left=digest(left), right=digest(right), scope=scope))
        reads = sorted([context["identity"], digest(left), digest(right)])
        row = dict(consumer=context["consumer"], scope=scope, reads=reads, dependency=digest(reads))
        pairs = [[i, i] for i in range(1, 65)]
        self.assertTrue(checked_join_compression(row, context, pairs, pairs))
        for changed in (dict(context, direct="galley"), dict(context, alternative="scan"),
                        dict(context, request_context=dict(before="real"))):
            with self.assertRaises(ValueError):
                checked_join_compression(row, changed, pairs, pairs)
