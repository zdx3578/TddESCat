from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase, skipUnless

import numpy as np

from scripts import v22_effect_completion as use
from scripts.v22_operational import digest


class NativePlacements(TestCase):
    @skipUnless(os.environ.get("TDDE_PLACEMENT_CASES"), "native placement receipts")
    def test_julia_issues_rebuilt_before_reading_the_receipt(self):
        from scripts.v21_effect_tasks import EffectAudit, grade
        from scripts import v22_experiment_placements as placement
        from scripts.v22_experiment_readers import Readers
        from scripts.v22_generated_reads import original

        cases = json.loads(Path(os.environ["TDDE_PLACEMENT_CASES"]).read_bytes())
        self.assertEqual(len(cases), 9)
        history, groups, book, audit = [], {}, {}, EffectAudit()
        hits = []
        for n, row in enumerate(cases, 1):
            frame = np.asarray(row["before"], dtype=np.uint8)
            order, task = row["order"], row["task"]
            self.assertEqual(order["seal"], digest({k: v for k, v in order.items() if k != "seal"}))
            self.assertEqual(order["reads"], ["e0"]+[s.event for s in history])
            if history:
                np.testing.assert_array_equal(history[-1].windows[-1], frame.ravel())
            command = order["selected"]
            pool = Readers(history, command, {}, groups, None, "full")
            issue = placement.commitment(pool, book, frame, order, order.get("predictions"), order.get("recursive"),
                                         row["forecast"], order.get("placements"), version=11)
            before = dict(game_id="example", guid="scope", frame=[row["before"]], levels_completed=0,
                          state="NOT_FINISHED", available_actions=order["menu"])
            _, relations, end = audit.prepare(use.baseline(task), (row["prior"], before), dict(id=command[0]))
            decision = dict(action_effect_task=task, adjacent_effect=dict(forecast=row["forecast"]))
            use.verify_order(decision, order, frame, audit.effect_grants, 3)
            if n == 9:
                initial = cases[4]["order"]
                for ref in (initial["seal"], initial["placements"]["programs"][0]["digest"], "g5", "g7"):
                    revoked = deepcopy(audit.effect_grants)
                    revoked.revoke([ref])
                    with self.assertRaises(ValueError):
                        use.verify_order(decision, order, frame, revoked, 3)
            event, paid = row["event"], row["paid"]
            key = event["event_id"]
            self.assertEqual(key, f"e{n}")
            self.assertEqual(event["before_ref"], row["prior"]["event_id"])
            groups[key] = row["root"]
            frames = np.asarray(row["frames"], dtype=np.uint8).reshape(-1, frame.size)
            if issue:
                payments = placement.measure(order, key, "continuous", frame.ravel(), frames[-1], groups)
                self.assertEqual(paid["placements"], payments)
                placement.retain(book, order, payments, key)
            if "completion" in task:
                expected, _ = use.grade_use(decision, order, paid, before, dict(before, frame=row["frames"]), event)
                hits.append((n, expected["completion"]["image"]["net"], expected["completion"]["delta"]["final"]))
            else:
                expected, _ = grade(row["before"], relations, row["frames"], "continuous", end, False)
                expected.update(seal=task["seal"], event=key)
            self.assertEqual(digest(expected), digest(row["report"]))
            use.remember(audit.effect_grants, order, paid)
            history.append(original(event, command, frame.ravel(), frames))
            audit.history.append((tuple(command), dict(event_id=key, before_id=event["before_ref"]),
                                  row["before"], row["frames"]))
        self.assertEqual(hits, [(7, 1, 1), (9, 1, 1)])
