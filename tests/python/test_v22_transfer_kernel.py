"""Independent checks of transfer op 40 through the single native wire."""
from itertools import chain, product
from pathlib import Path
import subprocess
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "python/src"), str(ROOT / "scripts"), str(ROOT)]
from scripts.v21_action_category import ACTION_OPERATIONS
from tddesc_tools.toolchain import runtime_config
from tests.bench.v22_partition_audit import kernel


class TransferKernel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = runtime_config(ROOT).with_name("action-category.toml")
        cls.worker = kernel(cls.path)
        cls.talk, cls.metrics = cls.worker.__enter__()
        cls.addClassCleanup(cls.worker.__exit__, None, None, None)

    def ask(self, op, rows, *params):
        self.assertEqual(ACTION_OPERATIONS[39], "transfer")
        return type(self).talk(40, len(rows), "transfer", [[op], *params, list(chain.from_iterable(rows))])

    def test_every_fibre_retains_every_conflict(self):
        for values in product(range(1, 7), repeat=3):
            rows = [(0, 1, 0, 15, v) for v in values]
            rows.insert(1, (1, 1, 0, 15, values[0]))
            result = self.ask(1, rows)
            self.assertEqual(len(result), 2 * len(rows))
            for k, r in enumerate(rows):
                answer, peer = result[2*k:2*k+2]
                if r[0] == 1 or len(set(values)) == 1:
                    self.assertEqual((answer, peer), (r[-1], 0))
                else:
                    self.assertEqual(answer, 0)
                    self.assertIn(peer, (1, 3, 4))
                    self.assertNotEqual(r[-1], rows[peer-1][-1])

    def test_rebind_and_wrong_or_empty_control(self):
        moves = ((3, 0), (0, 3), (-3, 0), (0, -3))
        for rotation, (wx, wy) in enumerate(moves):
            for mask in range(1, 16):
                for output, (dx, dy) in enumerate(moves):
                    if not mask & 1 << output:
                        continue
                    body = [[10, y, 24, y+7, 2, *(0 if mask & 1 << i else 3 for i in range(4))]
                            for y in (8, 15)]
                    args = [0, 0, 3, 0, wx, wy, 2, 0, 2, 0, 1, 1]
                    table = [0, 0, rotation, mask, output+1]
                    result = self.ask(2, body, args, table)
                    expected = [1, 6, 2, rotation, mask, output+1, 2]
                    for y in (8, 15):
                        expected.extend([10, y, 2, 0, 10+dx, y+dy, 0, 2])
                    self.assertEqual(result, expected)

    def test_vetoed_bindings_cannot_write(self):
        rows = [[3, 7, 2, 7, 5, 7, 7, 7, 7], [4, 7, 3, 7, 5, 7, 7, 7, 7]]
        table = [0, 0, 0, 15, 1]
        p = [0, 0, 2, 0, 2, 0, 5, 7, 5, 7, 1, 1]
        cases = [(rows, p[:-1]+[0], [], 2), (rows, p, [table[:-1]+[0]], 3),
                 (rows, p, [table[:-1]+[5]], 4), (rows, p, [table[:-1]+[6]], 5),
                 ([rows[0], [4, 7, 3, 8, 5, 7, 7, 7, 7]], p, [table], 6),
                 (rows, p[:8]+[7, 5, 1, 1], [table], 6), (rows, p[:4]+[1]+p[5:], [table], 7),
                 ([r[:5]+[1]*4 for r in rows], p, [table], 8), (rows, p[:-2]+[0, 1], [table], 9)]
        for body, header, plans, reason in cases:
            answer = self.ask(2, body, header, *plans)
            self.assertEqual(len(answer), 7)
            self.assertEqual(answer[0], reason)
            self.assertEqual(answer[5], 0)

    def test_frozen_group_requires_all_departures_and_arrivals(self):
        for mask in range(1, 16):
            for truth in range(16):
                reply = [[3, *(5 if truth & 1 << i else 3 for i in range(4))], [3, 5, 5, 5, 5]]
                hits = mask & truth
                answer = 5 if not hits else 6 if hits.bit_count() > 1 else hits.bit_length()
                self.assertEqual(self.ask(3, reply, [mask, 5, 3]), [answer])
                reply[1][0] = 5
                self.assertEqual(self.ask(3, reply, [mask, 5, 3]), [5])

    def test_reciprocal_legs_include_disconnected_members(self):
        rows = [[1, 2, 1, 3, 2, 100], [1, 8, 1, 3, 2, 100], [4, 2, 3, 1, 100, 2],
                [4, 8, 3, 1, 100, 2], [6, 2, 2, 4, 1, 1], [6, 4, 4, 2, 1, 1]]
        self.assertEqual(self.ask(4, rows), [1, 3, 3, 0, 2, 3, 4])
        rows[3][0] += 1
        self.assertEqual(self.ask(4, rows), [])
        self.assertEqual(self.ask(4, rows[:3]), [])

    def test_reject_malformed_evidence(self):
        settings = tomllib.loads(self.path.read_text())
        argv = [settings["executable"], "-l", ";".join(settings["package_roots"]), "-b", "-q", "-r",
                "-A", "--quitonbreak", "--alwaystrace", str(ROOT / "gap/ActionCognition/bin/serve.g")]
        for question in ("1\n0 0 1 1 3", "2\n0 0 1 0 1 0 3 2 3 2 1 2\n0 0 0 15 2 0 0 0 15 1\n1 1 1 1 3 2 2 2 2",
                         "4\n2 3 1 1 1 5"):
            result = subprocess.run(argv, input=f"22 9 0 0 0\n22 9 1 40 1\n{question}\n22 9 2 0 0\n",
                                    text=True, capture_output=True, timeout=60)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("finished", result.stdout)


if __name__ == "__main__":
    unittest.main()
