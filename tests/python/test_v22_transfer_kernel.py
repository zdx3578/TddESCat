"""Independent checks of transfer op 40 through the single native wire."""
from itertools import chain, product
from pathlib import Path
import subprocess
import sys
import tomllib
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "python/src"), str(ROOT / "scripts"), str(ROOT)]
from scripts.v21_action_category import ACTION_OPERATIONS, ACTION_PROTOCOL  # noqa: E402
from tddesc_tools.toolchain import runtime_config  # noqa: E402
from tests.bench.v22_partition_audit import kernel  # noqa: E402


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

    def test_local_blockers_and_disagreement(self):
        outcomes = [(2, 0), (3, 0), (4, 0), (5, 0), *((1, i) for i in range(1, 5))]
        for (s1, a), (s2, b), observed in product(outcomes, outcomes, range(1, 7)):
            rows = [[0, 1, 0, 15, 0, 3, 4], [0, 1, 0, 15, observed, 2, 4],
                    [0, 1, 0, 15, observed, 3, 4], [1, 1, 0, 15, 5, 3, 4]]
            blocked_a = [1, 2] if s1 == 1 and a != observed else []
            blocked_b = [1, 2] if s2 == 1 and b != observed else []
            first = 9 if blocked_a else s1
            second = 9 if blocked_b else s2
            mask = (first == 1) + 2*(second == 1)
            answer = 1 if mask in (1, 3) else mask
            expected = [first, second, mask, answer, 1, len(blocked_a), len(blocked_b),
                        *blocked_a, *blocked_b]
            self.assertEqual(self.ask(5, rows, [s1, a, s2, b]), expected)
            fresh = [s1, s2, (s1 == 1)+2*(s2 == 1), 0, 0, 0, 0]
            if s1 == s2 == 1 and a != b:
                fresh[3] = -1
            elif s1 == 1:
                fresh[3] = 1
            elif s2 == 1:
                fresh[3] = 2
            self.assertEqual(self.ask(5, [rows[0], rows[-1]], [s1, a, s2, b]), fresh)

    def test_probe_before_and_after_expansion(self):
        for coverage, changed, targets, score in product(range(2), repeat=4):
            gate = [coverage, changed, targets]
            can_use = not any(gate) and score == 0
            inputs = [[1, score, 0, 0], [2, 0, 0, 0]]
            self.assertEqual(self.ask(6, inputs, [*gate, 0]), [1, 2] if can_use else [])
            self.assertEqual(self.ask(6, inputs[:1], [*gate, 0]), [])
            queries = [[1, score, 1, 1], [1, score, -1, 0], [2, 0, 1, 0], [2, 0, 2, 0]]
            self.assertEqual(self.ask(6, queries, [*gate, 1]), [2, 3, 4] if can_use else [])
        for a, b, c in product(range(-1, 3), repeat=3):
            actual = self.ask(6, [[1, 0, a, 0], [1, 0, b, 1], [2, 0, c, 0]], [0, 0, 0, 1])
            known = [i for i, v in ((1, a), (3, c)) if v > 0]
            self.assertEqual(actual, ([1 if known[0] == 1 else 2, *known] if known else []))

    def test_resolve_against_independent_target_audit(self):
        from tests.bench.v22_transfer_audit import eligibility
        a, b, c, d = (1, 1, 3, 4), (2, 1, 4, 3), (1, 1, 3, 5), (4, 0, 5, 3)
        labels = ("disputed_prior", "unbound", "expected_hold", "protected", "conflicting", "unseen", "bound", "overlap")
        for hold, exterior, protect, remove, base_code, second in product(
                range(2), range(2), range(2), range(2), range(3), range(3)):
            base = (set(), {a}, {c})[base_code]
            ticket = dict(forecast=dict(expects_empty=hold, quotient=dict(held=[b[:2]] if protect else [])),
                          generation=dict(programs=dict(exterior="open" if exterior else None, bindings=[]),
                                          removed=[(0, *a)] if remove else []), registration=None)
            other = ([a, d], [c, d], [b, d])[second]
            trials = [dict(dispute=True, changes=[]), dict(dispute=False, changes=[]),
                      dict(dispute=False, changes=[a, b], providers=["game"]),
                      dict(dispute=False, changes=other, providers=["level"])]
            items, reasons = eligibility(trials, ticket, base, None)
            rows = [[1, -1]+[0]*9, [2, 0]+[0]*9]
            for i, trial in enumerate(trials[2:], 3):
                for e in trial["changes"]:
                    prior = next((r[2:] for r in base if e[:2] == r[:2]), (-1, -1))
                    rows.append([i, 1, *e, *prior, int(protect and e == b), int(remove and e[:2] == a[:2]), 0])
            result = self.ask(7, rows, [hold, exterior])
            self.assertEqual([labels[i-1] for i in result[:4]], reasons)
            expected = {e for item in items for e in item["changes"]} - base
            self.assertEqual({tuple(rows[i-1][2:6]) for i in result[4:]}, expected)
            self.assertEqual(len(result)-4, len(expected))
        visible = [[1, 1, *a, -1, -1, 0, 0, 0], [1, 1, *b, -1, -1, 0, 0, 1]]
        self.assertEqual(self.ask(7, visible, [0, 0]), [6])
        visible.append([2, 1, *c, -1, -1, 0, 0, 0])
        self.assertEqual(self.ask(7, visible, [0, 0]), [6, 7, 3])

    def test_constant_translation_requires_the_complete_directed_group(self):
        first = [[2, 3, 1, 0], [2, 6, 1, 0]]
        following = [[3, 3, 1, 0], [3, 6, 1, 0]]
        self.assertEqual(self.ask(8, first, [1, 0, 0, 0]), [0, 2, 1, 2])
        self.assertEqual(self.ask(8, first+following, [1, 2, 0, 0]), [1, 1, 0, 2, 1, 2])
        self.assertEqual(self.ask(8, first, [1, 2, 0, 0]), [1, 0, 0])
        for changed in (following[:1], [following[0], [3, 8, 1, 0]]):
            self.assertEqual(self.ask(8, first+changed, [1, 2, 0, 0])[:3], [1, 0, 0])
        self.assertEqual(self.ask(8, first+following+[[5, 5, 0, 1]], [1, 2, 0, 0]), [1, 0, 0])

    def test_continuation_or_its_independent_veto(self):
        body = [[2, 3, 1, 1, 5, 2], [2, 6, 1, 4, 5, 2]]
        def outcome(prior, local=(), query=body):
            history = [[domain, x, y, 0, 0, 0] for domain, rows in enumerate((prior, local)) for x, y in rows]
            return self.ask(8, history+query, [2, 2, 2, 5])
        for dx, dy in ((-1, 0), (1, 0), (4, 4), (0, 2)):
            move = [(dx, dy)]
            self.assertEqual(outcome(move*2), [1, 6, 2, 0, 0, 2+dx, 3+dy, 2, 5, 2+dx, 6+dy, 2, 5])
            self.assertEqual(outcome(move, move), [10, 6, 2, 0, 0])
            self.assertEqual(outcome(move, [(0, 0), *move, (-dx, -dy)]), [9, 6, 2, 0, 2, 1, 3])
            self.assertEqual(outcome(move*2+[(0, 0)]), [3, 6, 2, 3, 0])
            self.assertEqual(outcome(move, query=[body[0], [2, 6, 1, 4, 5, -1]]), [8, 6, 2, 0, 0])
            self.assertEqual(outcome(move, query=[body[0], [2, 6, 1, 5, 5, 2]])[0], 6)
        self.assertEqual(outcome([]), [2, 6, 2, 0, 0])
        self.assertEqual(outcome([(0, 0)]), [4, 6, 2, 0, 0])

    def test_reject_malformed_evidence(self):
        settings = tomllib.loads(self.path.read_text())
        argv = [settings["executable"], "-l", ";".join(settings["package_roots"]), "-b", "-q", "-r",
                "-A", "--quitonbreak", "--alwaystrace", str(ROOT / "gap/ActionCognition/bin/serve.g")]
        for question in ("1\n0 0 1 1 3", "2\n0 0 1 0 1 0 3 2 3 2 1 2\n0 0 0 15 2 0 0 0 15 1\n1 1 1 1 3 2 2 2 2",
                         "4\n2 3 1 1 1 5", "5\n1 3 2 0\n0 1 0 1 0 2 2",
                         "6\n0 0 0 0\n1 0 1 0", "7\n0 0\n1 1 66 1 2 0 -1 -1 0 0 0",
                         "8\n1 2 0 0\n1 2 3 4", "8\n2 1 2 2\n1 2 3 4 2 5"):
            result = subprocess.run(argv,
                                    input=f"{ACTION_PROTOCOL} 9 0 0 0\n{ACTION_PROTOCOL} 9 1 40 1\n"
                                    f"{question}\n{ACTION_PROTOCOL} 9 2 0 0\n",
                                    text=True, capture_output=True, timeout=60)
            self.assertTrue(result.stdout.startswith(f"ready {ACTION_PROTOCOL} 9 0 "), result.stderr)
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("finished", result.stdout)


if __name__ == "__main__":
    unittest.main()
