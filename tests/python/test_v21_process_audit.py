"""Check a cross-segment promotion and refutation without interpreting the player's state."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_validation import record_learning_change, receipt_learning_effects
from scripts.v21_action_category import verify_category
from scripts.v21_process_audit import Case, ProcessAudit, query


class ProcessTests(unittest.TestCase):
    def setUp(self):
        self.audit = ProcessAudit()
        f = bytes([4] * 24)
        g = bytes([4] * 9 + [8] + [4] * 14)
        self.f, self.images = f, (g, f)
        self.prior = dict(game_id="unknown", guid="run", levels_completed=0, state="NOT_FINISHED",
                          available_actions=[2, 1, 7], frame=[[[4] * 6 for _ in range(4)]])
        self.input = dict(action=dict(id=1), before_ref="reset")
        self.first = self.audit.register

    def prepare(self, before, proof=None):
        self.input["before_ref"] = before
        plan = self.audit.prepare(self.input, self.prior, None)
        key, f, width, _, segment, _ = plan
        info, order = query(self.audit.table[key], self.audit.register, segment, f, width, [], proof)
        return (*plan[:-1], info), order

    def rows(self):
        for i, before in enumerate(["reset", "1", "gap", "3", "4"], 1):
            plan, order = self.prepare(before)
            if i == 5:
                yield plan[-1], order, None, None
                break
            result, gain = self.audit.observe(plan, str(i), True, (self.f,) if i == 4 else self.images)
            yield plan[-1], order, result, gain

    def test_reuse_and_refutation(self):
        rows = list(self.rows())
        self.assertEqual(rows[0], (None, None, None, None))
        self.assertEqual(rows[1][2]["outcome"], "unchanged")
        self.assertIsNone(rows[1][3])
        self.assertIsNone(rows[2][1])
        self.assertEqual(rows[2][2]["outcome"], "repeated")
        self.assertEqual(rows[3][1]["windows"], [[[3, 1, 4, 8]], [[3, 1, 8, 4]]])
        self.assertEqual(rows[3][2]["outcome"], "refuted")
        self.assertEqual(rows[4][0]["mode"], "ambiguous")
        self.assertEqual(rows[4][0]["mask"], 1)
        plan, order = self.prepare("different")
        self.assertEqual(plan[-1]["support"], ["1", "3"])
        self.assertTrue(order and plan[-1]["applied"])
        self.prior["available_actions"].remove(7)
        self.assertIsNone(self.prepare("different")[0][-1])

    def test_registered_branch_and_inseparable_class(self):
        a = Case("a", 1, self.first, self.images)
        b = Case("b", 2, self.first, (self.f,))
        c = Case("c", 3, (0, 1, 1, 1, 1, 1, 0), (self.f, self.f))
        info, order = query([a, b, c], self.first, 4, self.f, 6, [])
        self.assertEqual(info["mode"], "ambiguous")
        self.assertIsNone(order)
        self.assertEqual(info["support"], ["a", "b"])
        self.assertIsNone(info["expected"])
        self.assertEqual(info["labels"], [1, 2, 3])
        with self.assertRaisesRegex(ValueError, "quotient"):
            query([a, b, c], self.first, 4, self.f, 6, [], dict(covers=[]))
        with self.assertRaisesRegex(ValueError, "equalizer"):
            query([a, a], self.first, 4, self.f, 6, [], dict(covers=[], equalizers=[]))

    def test_unsigned_support_and_false_application(self):
        rows = list(self.rows())
        self.input["before_ref"] = "4"
        ticket = dict(forecast=dict(command=[1, -1, -1], edits=[]), information=rows[-1][0],
                      reads=[], generation=dict(ordered=dict(status="process")))
        with self.assertRaisesRegex(ValueError, "Unsigned"):
            self.audit.prepare(self.input, self.prior, ticket)
        ticket["reads"] = ["1", "2", "3", "4"]
        with self.assertRaisesRegex(ValueError, "Unverified"):
            self.audit.prepare(self.input, self.prior, ticket)
        ticket["generation"]["ordered"]["status"] = "no_source"
        ticket["information"]["mask"] = 0
        with self.assertRaisesRegex(ValueError, "cut"):
            self.audit.prepare(self.input, self.prior, ticket)

    def test_noncontinuous(self):
        plan, _ = self.prepare("origin")
        self.audit.observe(plan, "1", True, self.images)
        response = deepcopy(self.prior)
        response["state"] = "GAME_OVER"
        event = dict(before_ref="1", event_id="2", action=dict(id=1))
        self.assertIsNone(self.audit.verify(event, self.prior, response, None, None))
        self.assertEqual(self.audit.register, self.first)
        self.assertEqual(self.prepare("outside")[0][-1]["support"], ["1"])

    @unittest.skipUnless(os.getenv("TDDE_PROCESS_CASE"), "requires paired Julia receipt")
    def test_native_signed_learning(self):
        result = json.loads(Path(os.environ["TDDE_PROCESS_CASE"]).read_bytes())
        verify_category(result["category"])
        rows = list(self.rows())
        self.assertEqual([r[0] for r in rows[2:]], result["test"])
        self.assertEqual([r[2] for r in rows[2:4]], result["outcomes"])
        for i, row in enumerate(rows[2:4]):
            changes = []
            record_learning_change(changes, str(i + 3), *row[3])
            self.assertEqual(changes, result["changes"][i])
            self.assertEqual(receipt_learning_effects(changes, [])["primary"], "protocol")
        self.assertEqual(self.prepare("4", result["category"])[0][-1], rows[-1][0])
