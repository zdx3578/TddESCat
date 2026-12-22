from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_role_withdrawal import check_motion, check_role, frozen_inputs


@unittest.skipUnless(os.environ.get("TDDE_WITHDRAWAL_PREFIX") and os.environ.get("TDDE_WITHDRAWAL_REPORT"),
                     "Needs a frozen but unissued re-encounter")
class TestRoleWithdrawal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = Path(os.environ["TDDE_WITHDRAWAL_PREFIX"])
        data = json.loads(Path(os.environ["TDDE_WITHDRAWAL_REPORT"]).read_bytes())
        cls.decision, cls.receipts, cls.checks, cls.groups, roles, _, _ = frozen_inputs(source, data)
        cls.case = data["roles"]["cases"][0]
        cls.paths = roles[cls.case["name"]]
        cls.motion = data["motion"]

    @unittest.skipUnless(os.environ.get("TDDE_APPLICATION_REPORT"), "Needs the unissued motion replay")
    def test_original_unissued_forecasts_are_reconstructed_without_later_receipts(self):
        from scripts.v21_motion_applications import forecasts
        from scripts.v21_scoped_claims import ScopedAudit

        source = json.loads(Path(os.environ["TDDE_WITHDRAWAL_REPORT"]).read_bytes())
        report = json.loads(Path(os.environ["TDDE_APPLICATION_REPORT"]).read_bytes())
        use, = [c["control_use"] for c in self.decision["question_contracts"]
                if (c.get("control_use") or {}).get("return_receipt")]
        actual = forecasts(ScopedAudit(), use, self.groups, self.receipts.__getitem__)
        for key in ("head", "seal", "before"):
            self.assertEqual(source[key], report[key])
        self.assertEqual(report["issued"], 0)
        self.assertEqual(actual, report["application"])
        self.assertTrue(actual["separate"])
        self.assertEqual(len({g for row in actual["rows"] for g in row["origins"]}), 4)
        self.assertTrue(all(r["prediction"] == self.motion["baseline"]["prediction"]["frame"]
                            for r in actual["rows"]))
        changed = self.groups.copy()
        for ref in use["replication"]["witnesses"]:
            if ref != use["grant"]["event"]:
                changed[ref] = changed[use["grant"]["event"]]
        shared = forecasts(ScopedAudit(), use, changed, self.receipts.__getitem__)
        self.assertFalse(shared["separate"])

    @unittest.skipUnless(os.environ.get("TDDE_MEMBER_MOTION"), "Prior ticket paired with independent member history")
    def test_unissued_member_motion_and_identity_of_every_paid_input(self):
        from scripts.v21_member_concepts import MemberAudit
        from scripts.v21_motion_applications import forecasts
        from scripts.v21_scoped_claims import ScopedAudit
        from tests.bench.v21_domain_matrix import confirmed

        source = Path(os.environ["TDDE_WITHDRAWAL_PREFIX"])
        report = json.loads(Path(os.environ["TDDE_MEMBER_MOTION"]).read_bytes())
        use, = [c["control_use"] for c in self.decision["question_contracts"]
                if (c.get("control_use") or {}).get("return_receipt")]
        member = MemberAudit(revise=True, reuse=True)
        for _, _, e, prior, after, d, check in confirmed(source, 120):
            if not d:
                continue
            ticket = member.prepare(prior, e["before_ref"], e["action"], "isolated_probe" in d)
            member.settle(ticket, e, prior, after, check["coverage"]["confirmation_group"],
                          check.get("phase_partitions", ()))
        before = use["before_ref"]
        current = self.receipts[before][1]
        frozen = member.prepare(current, before, use["definition"]["action"], False)["forecast"]
        self.assertEqual(report["members"], frozen)
        self.assertEqual(report["issued"], 0)

        def forecast(members, groups=None):
            return forecasts(ScopedAudit(), use, self.groups if groups is None else groups, self.receipts.__getitem__,
                             members=members)

        original = forecast(None)
        actual = forecast(frozen)
        self.assertEqual(original, report["original"])
        self.assertEqual(actual, report["application"])
        self.assertFalse(actual["separate"])
        first, second = actual["rows"]
        self.assertEqual(first, original["rows"][0])
        self.assertEqual(first["prediction"], second["prediction"])
        self.assertNotEqual(second["scope"], original["rows"][1]["scope"])
        self.assertLess(second["member"]["translated"], second["member"]["repainted"])
        self.assertEqual(actual["preferred"], "displacement")
        self.assertEqual(original["preferred"], "same_site")
        changed = deepcopy(frozen)
        changed["reopenings"][0]["reuse"]["method"] = "unpaid"
        with self.assertRaisesRegex(ValueError, "source for motion member"):
            forecast(changed)
        changed = deepcopy(frozen)
        changed["readings"][0]["partition"]["selected"] += 1
        with self.assertRaisesRegex(ValueError, "differs from the component"):
            forecast(changed)
        changed = deepcopy(frozen)
        changed["readings"][0]["proofs"] *= 2
        self.assertEqual(forecast(changed), original)
        altered = self.groups.copy()
        altered[second["member"]["sources"][0]] = "another"
        with self.assertRaisesRegex(ValueError, "Changed motion member group"):
            forecast(frozen, altered)

    def test_role_sources_must_be_disjoint(self):
        a, b = check_role(self.case, self.paths, self.groups, self.receipts)
        self.assertTrue(a and b and set(a).isdisjoint(b))
        groups = self.groups.copy()
        groups[self.case["replacement"]["reads"][0]] = a[0]
        with self.assertRaisesRegex(ValueError, "independent"):
            check_role(self.case, self.paths, groups, self.receipts)

    def test_role_rejects_wrong_reader_or_incomplete_path(self):
        for field in ("pixels", "expired", "replacement", "paths", "rebound"):
            case = deepcopy(self.case)
            if field == "pixels":
                case[field][0][2] ^= 1
            elif field == "replacement":
                case[field]["reads"].pop()
            elif field == "rebound":
                case[field] = case["frozen"]
            else:
                case[field].pop()
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_role(case, self.paths, self.groups, self.receipts)

    def test_control_cut_does_not_erase_prediction(self):
        value = check_motion(self.motion, self.decision, self.receipts, self.checks, self.groups)
        self.assertEqual(value, self.motion["control"]["prediction"])
        for field in ("baseline", "payment", "control", "common", "paid"):
            changed = deepcopy(self.motion)
            if field == "baseline":
                changed[field]["prediction"]["frame"] = "0" * 64
            elif field == "paid":
                changed[field]["resolution"] = changed[field]["request"]
            elif field == "common":
                changed[field]["prediction"] = value
            elif field == "control":
                changed[field]["prediction"] = None
            else:
                changed[field]["permit"] = True
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_motion(changed, self.decision, self.receipts, self.checks, self.groups)

    def test_reject_payment_reassigned_to_another_reader(self):
        checks = deepcopy(self.checks)
        claim = checks[self.motion["paid"]["previous"]]["scoped_settlement"]["motion_request"]
        claim["reader"] = self.motion["question"]
        with self.assertRaises(ValueError):
            check_motion(self.motion, self.decision, self.receipts, checks, self.groups)
