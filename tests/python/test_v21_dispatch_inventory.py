from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_dispatch_inventory import DispatchLedger, check_early, checked_inventory
from scripts.v21_scoped_claims import digest, receipt_root


def event(n, action):
    return dict(event_id=f"event-{n}", command_ref=f"c{n:09}", sequence=n, before_ref=f"event-{n-1}" if n > 1 else None,
                completion="confirmed", action=action, response_blob=f"pixels-{n}")


def example(n):
    action = {"id": 6, "x": n, "y": 62}
    e = event(n, action)
    before = e["before_ref"]
    base = dict(source="base", question="primary", reason="control", ready=True, action=action)
    shared = dict(base, source="experiment", question="companion")
    defeated = dict(base, question="other", action=dict(action, x=60))
    candidates = [base, shared, defeated]
    audience = ["primary", "companion"]
    arb = dict(candidates=candidates, choice=base, ready=audience, served=audience, ranking_ready=["primary", "other"])
    domain = [[r[k] for k in ("source", "question", "action", "reason", "ready")] for r in candidates]
    sealed = dict(mode="ordinary", before=before, root=digest([before, domain, None, []]), early=[],
                  primary=1, decisions=["selected", "companion", "lost_ranking"], companion=None)
    contracts = [dict(question=p["question"], source=p["source"], before_ref=before, action=action) for p in (base, shared)]
    decision = dict(command_id=e["command_ref"], action=action, before_ref=before, task_arbitration=arb,
                    dispatch_inventory=sealed, question_contracts=contracts)
    answers = [dict(c, event=e["event_id"], status="resolved", reason="read") for c in contracts]
    check = dict(scoped_settlement=dict(root=receipt_root(e)),
                 question_settlement=dict(event=e["event_id"], questions=answers))
    return (decision, e, dict(available_actions=[6]), check, {e["event_id"]: "same"}, {"primary": ("resolved", "read")})


class DispatchInventory(unittest.TestCase):
    def test_one_receipt_per_step_two_readers_short_tail_and_group_overlap(self):
        ledger = DispatchLedger()
        ledger.reset(event(1, {"id": 0}))
        verdicts = []
        for n in range(2, 9):
            args = example(n)
            ledger.observe(*args, isolated=False)
            verdicts.append(dict(event=args[1]["event_id"], verdict="L"))
            with self.assertRaises(ValueError):
                ledger.observe(*args, isolated=False)
        summary = ledger.report(verdicts)
        self.assertEqual(summary["multiple"], 7)
        self.assertEqual(summary["confirmed_groups"], 1)
        self.assertEqual(len(summary["resets"]), 1)
        self.assertEqual([(r["first"], r["last"], r["tail"], r["unknown"]) for r in summary["windows"]],
                         [(1, 5, False, 5), (6, 7, True, 2)])
        for bad in (verdicts[1:], verdicts[:-1], verdicts[::-1], verdicts + [verdicts[1]]):
            with self.assertRaises(ValueError):
                ledger.report(bad)

    def test_unpaid_omitted_or_rebound_readers_are_rejected(self):
        for mutate in (lambda d, e, a: e.update(completion="unconfirmed"),
                       lambda d, e, a: e.update(action=dict(e["action"], x=42)),
                       lambda d, e, a: d["task_arbitration"]["candidates"].reverse(),
                       lambda d, e, a: d["task_arbitration"].update(ranking_ready=["other"]),
                       lambda d, e, a: d["dispatch_inventory"].update(mode="isolated"),
                       lambda d, e, a: a.pop(), lambda d, e, a: a[1].update(question="primary"),
                       lambda d, e, a: d["dispatch_inventory"]["decisions"].pop(),
                       lambda d, e, a: d["question_contracts"].pop()):
            ledger = DispatchLedger()
            ledger.reset(event(1, {"id": 0}))
            args = example(2)
            mutate(args[0], args[1], args[3]["question_settlement"]["questions"])
            with self.assertRaises(ValueError):
                ledger.observe(*args, isolated=False)
            self.assertEqual(ledger.rows, [])

    def test_preparation_supplier_and_removed_question_are_independently_bound(self):
        head = dict(id=6, x=8, y=9)
        goal = dict(target=["target", []], action=dict(id=1), omission=dict(writer="a", consumer="b"))
        for source in ("relation", "frontier", "endpoint"):
            for branched in (False, True):
                path = dict(source=["before", []], question=deepcopy(goal), steps=[dict(action=head)])
                identity = ["observed_frontier_preparation", path["source"], [6, 8, 9],
                            [goal["target"], [1, -1, -1], ["a", "b"]]]
                if branched:
                    del path["steps"]
                    path.update(policy_sha256="branch", action=head)
                    path["question"].update(omission=None, residual=dict(scope="scope"))
                    identity[3][-1] = None
                    identity.append("scope")
                owner = dict(source=source, question=digest([source, identity]), action=head,
                             frontier_preparation=path)
                question = digest(["frontier", identity])
                row = dict(source="frontier", question=question, action=head,
                           reason="duplicate_preparation", evidence=question)
                check_early(dict(candidates=[owner]), [row, row])
                for bad in (dict(row, action=dict(head, y=10)), dict(row, evidence="foreign"),
                            dict(row, question="f" * 64, evidence="f" * 64)):
                    with self.assertRaises(ValueError):
                        check_early(dict(candidates=[owner]), [bad])
                changed = dict(path, question=dict(path["question"], target=["another", []]))
                for bad in (dict(owner, source="program"), dict(owner, question="x"*64),
                            dict(owner, action=dict(id=1)), dict(owner, frontier_preparation=changed),
                            dict(owner, frontier_preparation={})):
                    with self.assertRaises(ValueError):
                        check_early(dict(candidates=[bad]), [row])
                with self.assertRaises(ValueError):
                    check_early(dict(candidates=[]), [row])

    def test_rebuild_native_inventories(self):
        if "TDDE_DISPATCH_INVENTORY" not in os.environ:
            self.skipTest("Build TDDE_DISPATCH_INVENTORY with v21_dispatch_inventory.jl")
        for d in json.loads(Path(os.environ["TDDE_DISPATCH_INVENTORY"]).read_bytes()):
            e = dict(command_ref=d["command_id"], action=d["action"], before_ref=d["before_ref"])
            prior = dict(available_actions=[6])
            isolated = "isolated_probe" in d
            self.assertEqual(checked_inventory(d, e, prior, isolated=isolated), d["dispatch_inventory"])
            for change in ("primary", "root", "companion", "mode"):
                bad = deepcopy(d)
                bad["dispatch_inventory"][change] = "bad"
                with self.assertRaises(ValueError):
                    checked_inventory(bad, e, prior, isolated=isolated)
            # Resealing the root cannot authorize a false exclusion.
            bad = deepcopy(d)
            book = bad["dispatch_inventory"]
            book["early"][1]["evidence"]["qualified"] = True
            c = bad["task_arbitration"]["candidates"]
            domain = [[r[k] for k in ("source", "question", "action", "reason", "ready")] for r in c]
            book["root"] = digest([e["before_ref"], domain, book["companion"], book["early"]])
            with self.assertRaises(ValueError):
                checked_inventory(bad, e, prior, isolated=isolated)
