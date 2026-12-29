"""独立重放一份由 Julia 原生测试导出的两次真实支付，逐项破坏身份、时点和结果。"""
from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import unittest

from scripts.v21_scoped_claims import checked_dispatch_uses, dispatch_uses, final_programs, program_receipts
from scripts.v22_finite_capabilities import DOMAIN, FiniteAudit, digest, executable, finite_window, plan_for


def packets():
    sample = json.loads((Path(__file__).parents[1]/"fixtures/v22_portfolio.json").read_bytes())
    for i, (x, y) in enumerate((("issue", "receipt"), ("issued", "result")), 1):
        issue, check = sample[x], sample[y]
        e = dict(sequence=i, before_ref=issue["before"], event_id="e"+str(i), action={"id": 1})
        d = dict(before_ref=e["before_ref"], action=e["action"], scoped_use_version=6, question_contracts=[],
                 adopted_proofs=[], generated_reads=dict(reads=issue["reads"]), capability=issue)
        d["scoped_uses"] = dict(dispatch_uses(d), applications=final_programs(d))
        c = dict(capability=check, scoped_settlement=dict(
            applications=[dict(use=u["id"], status=u["status"]) for u in check["uses"]]))
        state = dict(frame=[[[0, 1, 0], [1, 2, 0]]])
        before = dict(frame=[[[0]*3]*2]) if i == 1 else state
        yield e, d, c, before, state, "continuous", [[0]*6, [0, 0, 1, 1, 1, 2]]


class Finite(unittest.TestCase):
    session = dict(common_action_version=57, scoped_use_version=6)

    def test_consumers(self):
        audit = FiniteAudit()
        history = []
        for args in packets():
            event, decision, check, prior, data = args[:5]
            uses = checked_dispatch_uses(self.session, decision, event, None)
            self.assertEqual(program_receipts(uses, decision, check, event, (prior, data)),
                             check["scoped_settlement"]["applications"])
            history.append(dict(capability=audit.verify(*args)))
            self.assertEqual(uses["services"], [])
        summary = finite_window(history)
        self.assertEqual((summary["calls"], summary["needed_relative"], summary["needed_joint"]), (2, 4, 6))
        self.assertEqual(summary["better_than_plain"], -1)
        self.assertEqual(summary["joint_errors"], 2)
        with self.assertRaises(ValueError):
            audit.verify(*args)

    def test_reject_changed_command_or_reader(self):
        _, (event, decision, check, prior, data, *_) = packets()
        for key in ("generated_reads", "capability"):
            forged = deepcopy(decision)
            del forged[key]
            with self.assertRaises(ValueError):
                checked_dispatch_uses(self.session, forged, event, None)
        with self.assertRaises(ValueError):
            checked_dispatch_uses(dict(self.session, scoped_use_version=5), dict(decision, scoped_use_version=5), event, None)
        uses = decision["scoped_uses"]["applications"]
        for altered in (uses[:1], uses[::-1], uses+uses, [dict(uses[0], reader="foreign"), uses[1]]):
            dispatch = dict(decision["scoped_uses"], applications=altered)
            with self.assertRaises(ValueError):
                checked_dispatch_uses(self.session, dict(decision, scoped_uses=dispatch), event, None)
        check["capability"]["uses"].reverse()
        with self.assertRaises(ValueError):
            program_receipts(decision["scoped_uses"], decision, check, event, (prior, data))

    def test_reject_changed_receipts_even_when_resealed(self):
        for field in ("changed_original", "future", "edits", "proof", "code", "missing", "replacement", "occurrence"):
            first, second = packets()
            audit = FiniteAudit()
            audit.verify(*first)
            e, d, c, _, after, _, _ = second
            call, receipt = d["capability"], c["capability"]
            if field == "changed_original":
                after["frame"][-1][0][1] += 1
            elif field == "future":
                call["reads"].append(e["event_id"])
            elif field == "edits":
                call["edits"].reverse()
            elif field == "proof":
                call["proof"]["sources"] = ["e1"]
            elif field == "code":
                proof = call["proof"]
                proof["program"]["roots"].reverse()
                proof["definition"] = digest([proof["question"], proof["program"]])
            elif field == "missing":
                receipt["values"]["open"][0] += 1
            elif field == "occurrence":
                receipt["revision"]["positions"] += 1
            else:
                call["plan"]["needed"][1] -= 1
            call["seal"] = digest({k: v for k, v in call.items() if k != "seal"})
            receipt["seal"] = call["seal"]
            d["scoped_uses"]["applications"] = final_programs(d)
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit.verify(*second)

    def test_unseen_fibres_remain_open(self):
        for n in range(1, len(DOMAIN)+1):
            for subset in combinations(range(1, len(DOMAIN)+1), n):
                program, name = executable(subset)
                self.assertEqual(program["observed"], list(subset))
                self.assertEqual(len(name), 64)
                plan = plan_for([[0, 0], [0, 1]], subset)
                self.assertEqual(plan["needed"], [1 if {1, 2}.issubset(subset) else 2, 2])
