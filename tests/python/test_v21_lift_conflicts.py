"""Verify a non-pairwise command obstruction and its independent public evidence."""
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest import TestCase

from scripts.v21_lift_conflicts import checked_lift_dispatch, checked_lift_family, checked_lift_result
from tests.bench.v14_policy_evidence import checked_abstraction_comparisons, checked_observable_distinction


def triangle():
    inputs = [dict(state=s, commands=[[6, x, 1] for x in xs])
              for s, xs in enumerate(((1, 2), (2, 3), (1, 3)), 1)]
    action = [4, -1, -1]
    other = [dict(state=r["state"], commands=[action] + r["commands"]) for r in inputs]
    labels = ["x", "y", "z"]
    rows = [dict(state=i, labels=[x for x in labels if x != label], complete=True, reads=[])
            for i, label in enumerate(labels, 1)]
    branches = [dict(outcome=x, survivors=[r["state"] for r in rows if x in r["labels"]], remaining=[])
                for x in labels]
    deletion = [dict(state=s, commands=[[6, x, 1]]) for s, x in enumerate((3, 1, 2), 1)]
    core = dict(core=[1, 2, 3], inputs=deepcopy(inputs), deletion=deletion)
    probe = dict(action=action, support=rows, branches=branches, reads=[], usable=True, worst=0, best=0, unread=1)
    return dict(version=1, status="closed", examined=4, cores=[core], probes=[probe],
                token=1, inputs=inputs, domains=other)


class JointLiftTests(TestCase):
    def test_all_pairs_overlap_but_the_full_group_is_distinguished(self):
        q = triangle()
        eligible = checked_lift_family(q)
        marker, rows = eligible[4, -1, -1]
        self.assertEqual(marker["unread"], 1)
        for x in ("x", "y", "z"):
            verdicts = ["compatible" if x in r["labels"] else "counterexample" for r in rows]
            result = checked_lift_result(marker, rows, verdicts, [True, False, False])
            self.assertTrue(result["resolved"])
            self.assertEqual(len(result["survivors"]), 2)
        for verdict in ("counterexample", "unknown", "compatible"):
            result = checked_lift_result(marker, rows, [verdict]*3, [True, False, False])
            self.assertFalse(result["resolved"])
        for bad in ("core", "deletion", "domain", "missing", "unbound", "truncated", "wrong", "unread", "support", "cost"):
            trial = deepcopy(q)
            p = trial["probes"][0]
            if bad == "cost":
                trial["examined"] -= 1
            elif bad == "core":
                trial["cores"].clear()
            elif bad == "deletion":
                trial["cores"][0]["deletion"][2]["commands"].clear()
            elif bad == "domain":
                trial["domains"][2]["commands"].pop(0)
            elif bad == "missing":
                trial["probes"].clear()
            elif bad == "unbound":
                p["support"][1]["complete"] = False
            elif bad == "truncated":
                trial["status"] = "work_limit"
            elif bad == "wrong":
                p["branches"][0]["survivors"].clear()
            elif bad == "unread":
                p["unread"] = 0
            else:
                p["support"][2]["labels"].clear()
            with self.assertRaises(ValueError, msg=bad):
                checked_lift_family(trial)

    def test_live_julia_handoff(self):
        if "TDDE_LIFT_CASE" not in os.environ:
            self.skipTest("Supply the result of tests/julia/v21_lift_conflicts.jl")
        data = json.loads(Path(os.environ["TDDE_LIFT_CASE"]).read_bytes())
        note = data["note"]
        action = {"id": 4}
        event = dict(before_ref="current", event_id="new4", sequence=12, action=action)
        decision = data["decision_record"]
        self.assertEqual(decision["policy"], note)
        self.assertTrue(any("lift_probe" in c for c in decision["question_contracts"]))
        checked_lift_dispatch(decision, event)

        def raw(i):
            return dict(state="NOT_FINISHED", game_id="lifting", guid="g", levels_completed=0,
                        frame=[[[i]*4 for _ in range(3)]], available_actions=[4, 6])

        def receipt(ref):
            if ref.startswith("before"):
                return dict(action={"id": 0}, before_ref=None), raw(int(ref[-1]))
            s, t = map(int, ref.split("-"))
            return dict(sequence=s*3+t-1, action=action, before_ref=f"before{s}"), raw(3+t)

        self.assertEqual(checked_abstraction_comparisons(note, event, raw(1), receipt), set(note["event_reads"]))
        for color in (4, 5, 6):
            frozen = dict(event, event_id=f"new{color}")
            found = data["results"][str(color)]
            self.assertEqual(checked_observable_distinction(note, found, frozen, raw(1), raw(color), receipt, None),
                             (True, True))
            broken = deepcopy(found)
            broken["lift_result"]["direct"][1] = True
            with self.assertRaises(ValueError):
                checked_observable_distinction(note, broken, frozen, raw(1), raw(color), receipt, None)
        for tag, n, source, reply, match in (("none", 7, 1, 7, True), ("unknown", 8, 2, 4, False)):
            self.assertEqual(checked_observable_distinction(note, data[tag], dict(event, event_id=f"new{n}"),
                                                           raw(source), raw(reply), receipt, None), (False, match))
        for change in ("control", "missing", "other", "input", "label", "claim", "question", "contract", "action"):
            altered = deepcopy(decision)
            offer = next(c for c in altered["task_arbitration"]["candidates"] if "lift_probe" in c)
            if change == "control":
                offer["control"] = True
            elif change == "claim":
                offer["subject"][2][0] = 1
            elif change == "question":
                offer["question"] = "unsigned"
            elif change == "contract":
                next(c for c in altered["question_contracts"] if "lift_probe" in c)["projected_distinction"] = {}
            elif change == "action":
                offer["action"]["id"] = 5
            elif change == "missing":
                altered["abstract_query_obligations"].clear()
            elif change == "other":
                altered["policy"]["comparisons"][2]["successors"].pop()
            elif change == "input":
                altered["policy"]["comparisons"][1]["reads"].clear()
            else:
                altered["policy"]["lift_probe"]["members"].reverse()
            with self.assertRaises(ValueError, msg=change):
                checked_lift_dispatch(altered, event)
