"""Test pre-action concept projections, actual member use and retirement."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_member_concepts import MemberAudit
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

    @unittest.skipUnless(os.getenv("TDDE_MEMBER_ORIGINALS"), "Julia projection on paid public prefixes")
    def test_every_original_projection_and_group(self):
        paths = os.environ["TDDE_MEMBER_ORIGINALS"].split(os.pathsep)
        original = json.loads(Path(os.environ["TDDE_MEMBER_REPORT"]).read_bytes())
        seen = set()
        for path, ledger in zip(paths, original, strict=True):
            audit = MemberAudit()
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
