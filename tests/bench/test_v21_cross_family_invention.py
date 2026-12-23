import os
from pathlib import Path
import unittest

from tests.bench.v21_cross_family_invention import (
    bind, first_change, reduce_task, region_table, reapply, reapply_writes, run_search,
    time_table, verify, verify_admission, write_table,
)


class FamilyChecks(unittest.TestCase):
    def test_multiple_paths_are_not_endpoints(self):
        kind, key, ports, table = region_table([[1, 2], [3, 1]])
        self.assertEqual([v for _, v in table], [1, 2, 2, 1])
        self.assertEqual([r[6] for r, _ in table], [2] * 4)
        self.assertEqual([r[7] for r, _ in table], [2, 1, 1, 2])
        self.assertEqual(region_table([[1]])[-1][0][1], 0)
        self.assertEqual(len(ports), 10)
        rows, info = reduce_task(kind, key, ports, table)
        self.assertEqual(info["distinct"], 3)
        self.assertIsNone(bind(rows, []))
        self.assertEqual(len(bind(rows, [8])), 2)

    def test_ambiguous_signatures_remain_unknown(self):
        task = "regions", [], [], [((1,), 1), ((1,), 2), ((2,), 3)]
        rows, info = reduce_task(*task)
        self.assertEqual(info["ambiguous"], 1)
        table = bind(rows, [1])
        self.assertEqual(reapply(dict(selected=[1], table=table, key=[]), task),
                         dict(tests=3, key=[], known=1, right=1))
        positive = "writes", [0, 1], [], task[-1]
        self.assertEqual(bind(reduce_task(*positive)[0], []), {(): False})
        self.assertEqual(list(write_table([[0]], [[0]])), [])
        programs = [dict(key=[1, value], table={(): True}, selected=[]) for value in (2, 3)]
        score = reapply_writes(programs, [[1]], [[2]])
        self.assertEqual((score["offered"], score["conflicts"], score["right"]), (0, 1, 0))

    def test_first_different_ordinal_and_reversion(self):
        def problem(*values):
            return time_table([(i, [[v]]) for i, v in enumerate(values)])

        self.assertIsNone(problem(1))
        self.assertEqual(problem(1, 1, 1, 1)[-1][0][1], 0)
        self.assertEqual(problem(1, 2, 1, 1)[-1][0][1], 1)
        self.assertEqual(problem(1, 1, 2, 1)[-1][0][1], 2)
        self.assertEqual(problem(1, 1, 1, 2)[-1][0][1], 3)
        self.assertIsNone(time_table([(0, [[1]]), (1, [[1, 2]])]))

    def test_earliest_actual_fork_and_bound(self):
        ports = [dict(cost=1, inputs=[["shared", 1]])] * 3
        rows = [((1, 0, 1), True), ((0, 1, 0), False)]
        raw, forks, origins = run_search(rows, ports, [])
        optimized, changed, _ = run_search(rows, ports, [(1, ())])
        self.assertEqual(raw["selected"], optimized["selected"])
        self.assertEqual(raw["work"] - optimized["work"], 2)
        self.assertEqual(origins[0]["q"]["rows"], [])
        self.assertEqual(origins[1]["limit"], 99990)
        self.assertIsNone(first_change(forks, forks))
        self.assertEqual(first_change(forks, changed)["round"], 2)
        self.assertEqual(first_change(forks, changed)["replacement"]["remaining"], [1])

    def test_refuse_premature_admission(self):
        proposal = dict(status="candidate", proposal=dict(support=["root"]))
        state = dict(edit=proposal)
        verify_admission(state, dict(status="isolated"), [])
        with self.assertRaises(ValueError):
            verify_admission(state, dict(status="verified"), [])
        proposal["proposal"]["support"].append("other")
        with self.assertRaises(ValueError):
            verify_admission(state, dict(status="verified"), [])

    @unittest.skipUnless(os.environ.get("TDDE_CROSS_FAMILY"), "Requires sealed public receipts and replay")
    def test_original_public_response_chain(self):
        verify(*map(Path, os.environ["TDDE_CROSS_FAMILY"].split(os.pathsep)))


if __name__ == "__main__":
    unittest.main()
