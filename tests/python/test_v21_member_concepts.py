"""Test pre-action concept projections, actual member use and retirement."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_member_concepts import MemberAudit, areas, revise_member
from scripts.v21_scoped_claims import digest
from tests.bench.v21_domain_matrix import confirmed


def frame(left, end=10, action=1):
    pixels = [[3 if 2 <= y <= 3 and left <= x <= end else 0 for x in range(14)] for y in range(6)]
    return dict(game_id="g", guid="s", levels_completed=0, state="NOT_FINISHED", frame=[pixels],
                action_input=dict(id=action), available_actions=[1, 2, 7])


def step(n, a=1):
    return dict(event_id=f"e{n}", before_ref=f"e{n-1}", sequence=n, response_blob=f"b{n}",
                action=dict(id=a), completion="confirmed")


class Membership(unittest.TestCase):
    def test_concept_without_training_cannot_make_a_partition(self):
        audit = MemberAudit()
        before = frame(0)
        after = frame(1)
        ticket = audit.prepare(before, "e1", dict(id=1), False)
        self.assertIsNone(ticket["forecast"])
        response = audit.settle(ticket, step(2), before, after, "g2", ())
        lesson, = response["records"]
        self.assertEqual(lesson["model"]["tests"], [dict(axis=2, limit=0, edge=[10, 2, 3])])
        with self.assertRaises(ValueError):
            audit.settle(ticket, step(2), before, after, "g2", ())
        ticket = audit.prepare(after, "e2", dict(id=1), False)
        forecast = ticket["forecast"]
        part, = forecast["readings"]
        self.assertEqual(part["partition"]["selected"], 2)
        self.assertEqual(len(set(part["partition"]["members"])), 2)
        self.assertIsNone(audit.prepare(after, "e2", dict(id=2), False)["forecast"])
        self.assertIsNone(audit.prepare(after, "e2", dict(id=1), True)["forecast"])
        self.assertIsNone(audit.prepare(after, "foreign", dict(id=1), False)["forecast"])
        self.assertEqual(audit.prepare(frame(1, 9), "e2", dict(id=1), False)["forecast"]["readings"], [])
        truth = deepcopy(audit).settle(ticket, step(3), after, frame(2), "g3", ())
        decision = dict(member_forecast=forecast)
        prediction = dict(event_reads=["e1", "e2"], predicted_values=decision)
        check = dict(coverage=dict(confirmation_group="g3"), member_concepts=truth)
        for d, p, c in [({}, prediction, check), (decision, dict(prediction, event_reads=["e2"]), check),
                        (decision, dict(prediction, predicted_values={}), check),
                        (decision, prediction, dict(check, member_concepts=response))]:
            with self.assertRaises(ValueError):
                deepcopy(audit).verify(d, p, c, step(3), after, frame(2))
        verified = deepcopy(audit)
        verified.verify(decision, prediction, check, step(3), after, frame(2))
        self.assertEqual(verified.stats["member_supported"], 1)
        self.assertEqual(verified.stats["member_four_groups_supported"], 0)
        wrong = audit.settle(ticket, step(3), after, frame(1), "g3", ())
        self.assertEqual(wrong["retired"][0]["definition"], lesson["definition"])
        self.assertIsNone(audit.prepare(after, "e3", dict(id=1), False)["forecast"])

    def test_full_reopening_audit_with_single_column_and_source_removal(self):
        audit = MemberAudit(revise=True)
        audit.groups["e1"] = "g1"
        screens = [frame(0), frame(1), frame(2), frame(2), frame(2, action=2), frame(3)]
        for i, s in enumerate(screens):
            s["frame"][-1][0][0] = 5 if i != 2 else 4
        for i in range(2, 6):
            e = step(i, 2 if i == 5 else 1)
            ticket = audit.prepare(screens[i-2], e["before_ref"], e["action"], False)
            audit.settle(ticket, e, screens[i-2], screens[i-1], f"g{i}", ())
        original = deepcopy(audit)
        ticket = audit.prepare(screens[4], "e5", dict(id=1), False)
        reading = ticket["forecast"]
        case, = reading["reopenings"]
        self.assertEqual(case["columns"], [dict(ink=5, area=1, actual=1)])
        key = case["definition"]
        inputs = (audit.examples[key], audit.failures[key], audit.counts, audit.groups, areas(screens[4]["frame"][-1]))
        self.assertEqual(revise_member(*inputs, omit=(5,))["status"], "inseparable")
        self.assertEqual(revise_member(inputs[0][1:], *inputs[1:])["status"], "insufficient_groups")
        self.assertEqual(revise_member(*inputs), case)
        e = step(6)
        paid = audit.settle(ticket, e, screens[4], screens[5], "g6", ())
        self.assertEqual(paid["answers"][0]["groups"], ["outside_revision"])
        check = dict(coverage=dict(confirmation_group="g6"), member_concepts=paid)
        d = dict(member_forecast=reading)
        prediction = dict(predicted_values=deepcopy(d), event_reads=["e1", "e2", "e3", "e4"])
        for ref in prediction["event_reads"]:
            short = deepcopy(prediction)
            short["event_reads"].remove(ref)
            with self.assertRaisesRegex(ValueError, "Missing member sources"):
                deepcopy(original).verify(d, short, check, e, screens[4], screens[5])
        forged = deepcopy(d)
        forged["member_forecast"]["reopenings"][0]["columns"][0]["actual"] = 0
        with self.assertRaisesRegex(ValueError, "pre-dispatch"):
            deepcopy(original).verify(forged, dict(prediction, predicted_values=forged), check, e, screens[4], screens[5])
        original.verify(d, prediction, check, e, screens[4], screens[5])
        self.assertEqual(original.stats["member_revision_outside_supported"], 1)

    def test_only_bounded_learning_runs_can_exercise_the_method(self):
        from scripts.v21_member_concepts import check_method_budget

        session = dict(unclaimed_version=7, frozen=False)
        check_method_budget({}, dict(session, unclaimed_version=6))
        check_method_budget(dict(max_ordinary_actions=12), session)
        for budget in (True, -1, 0, None):
            with self.assertRaises(ValueError):
                check_method_budget(dict(max_ordinary_actions=budget), session)
        with self.assertRaises(ValueError):
            check_method_budget(dict(max_ordinary_actions=12), dict(session, frozen=True))
        with self.assertRaises(ValueError):
            check_method_budget(dict(max_ordinary_actions=12, frozen_evaluation=True), session)

    def test_next_search_only_credits_a_paid_separator_and_checks_the_whole_palette(self):
        audit = MemberAudit(revise=True, reuse=True)
        audit.groups["e1"] = "g1"
        screens = [frame(0), frame(1), frame(2), frame(2), frame(2, action=2), frame(3),
                   frame(3, action=2), frame(4)]
        for i, s in enumerate(screens):
            s["frame"][-1][0][0] = 5 if i != 2 else 4
            s["frame"][-1][0][4] = 6
        for i in range(2, 8):
            e = step(i, 2 if i in (5, 7) else 1)
            ticket = audit.prepare(screens[i-2], e["before_ref"], e["action"], False)
            paid = audit.settle(ticket, e, screens[i-2], screens[i-1], f"g{i}", ())
            if i == 6:
                learned, = paid["methods"]
                self.assertEqual(learned["columns"], [dict(ink=5, area=1)])
                self.assertIsNone(learned["parent"])
            else:
                self.assertNotIn("methods", paid)
        e = step(8)
        before, after = screens[-2:]
        ticket = audit.prepare(before, "e7", e["action"], False)
        case, = ticket["forecast"]["reopenings"]
        self.assertEqual(case["reuse"]["method"], learned["id"])
        self.assertEqual((case["reuse"]["eligible"], case["reuse"]["checked"]), (2, 1))
        result = deepcopy(audit).settle(ticket, e, before, after, "g8", ())
        self.assertEqual(result["methods"][0]["parent"], learned["id"])
        shared = deepcopy(audit).settle(ticket, e, before, after, "g6", ())
        self.assertNotIn("methods", shared)
        d = dict(member_forecast=ticket["forecast"])
        check = dict(coverage=dict(confirmation_group="g8"), member_concepts=result)
        p = dict(event_reads=[f"e{i}" for i in range(1, 7)], predicted_values=d)
        for k, v in (("eligible", 1), ("checked", True), ("method", "stale"), ("example", "other")):
            forged = deepcopy(d)
            forged["member_forecast"]["reopenings"][0]["reuse"][k] = v
            with self.assertRaisesRegex(ValueError, "pre-dispatch"):
                deepcopy(audit).verify(forged, dict(p, predicted_values=forged), check, e, before, after)
        bad = deepcopy(check)
        del bad["member_concepts"]["methods"]
        with self.assertRaisesRegex(ValueError, "receipt"):
            deepcopy(audit).verify(d, p, bad, e, before, after)
        bad = deepcopy(audit)
        bad.methods[case["definition"]][0]["columns"] = [dict(ink=6, area=1)]
        with self.assertRaisesRegex(ValueError, "drop a valid"):
            bad.prepare(before, "e7", e["action"], False)
        audit.verify(d, p, check, e, before, after)
        self.assertEqual(audit.stats["member_methods_issued"], 2)
        self.assertEqual(audit.stats["member_method_reused"], 1)

    @unittest.skipUnless(os.getenv("TDDE_MEMBER_ORIGINALS"), "Julia projection on paid public prefixes")
    def test_every_original_projection_and_group(self):
        paths = os.environ["TDDE_MEMBER_ORIGINALS"].split(os.pathsep)
        original = json.loads(Path(os.environ["TDDE_MEMBER_REPORT"]).read_bytes())
        seen = set()
        for path, ledger in zip(paths, original, strict=True):
            audit = MemberAudit(revise=os.environ.get("TDDE_MEMBER_REVISE") == "1",
                                reuse=os.environ.get("TDDE_MEMBER_REUSE") == "1")
            rows = iter(ledger["rows"])
            for _, _, e, prior, response, d, check in confirmed(Path(path), 120):
                if not d:
                    continue
                self.assertEqual(ledger["game"], prior["game_id"])
                ticket = audit.prepare(prior, e["before_ref"], e["action"], "isolated_probe" in d)
                row = next(rows)
                self.assertEqual(row["event"], e["event_id"])
                self.assertEqual(ticket["forecast"], row["forecast"])
                result = audit.settle(ticket, e, prior, response, check["coverage"]["confirmation_group"],
                                      check.get("phase_partitions", ()))
                self.assertEqual(result, row["receipt"])
                self.assertEqual(digest(result), digest(row["receipt"]))
                seen.update(a["result"] for a in result["answers"])
            self.assertIsNone(next(rows, None))
        self.assertTrue({"supported", "refuted"} <= seen)
