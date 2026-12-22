"""Accounting over already checked data. There are no game receipts in these tests."""
import unittest

from scripts.v19_control_lineages import check_role_sources, control_report


def receipt(ref, row):
    return dict(event=ref, control_evidence=dict(roles=[], controls=[row], withdrawals=[]))


class ControlLineages(unittest.TestCase):
    def setUp(self):
        self.issued = dict(issued="g", grant=None, status="supported", verified=True, controlled=False,
                           outside=True, conflict=False, selected=True, owner="spatial", group="a",
                           scope="x", action=dict(id=1), withdrawn=None, ports={})
        self.used = dict(self.issued, issued=None, grant="g", grant_event="validation", group="b", controlled=True)
        self.start = receipt("validation", self.issued)

    def test_validation_alone_and_passive_readings_are_not_adoptions(self):
        def score(change):
            return control_report([self.start, receipt("later", dict(self.used, **change))])["independently_supported"]
        self.assertEqual(control_report([self.start])["selected_adoptions"], 0)
        self.assertEqual(score({}), 1)
        for change in (dict(group="a"), dict(ports={"unread": 1}), dict(verified=False),
                       dict(conflict=True), dict(selected=False, controlled=False), dict(outside=False)):
            self.assertEqual(score(change), 0)
        old = receipt("validation", dict(self.issued, verified=False))
        self.assertEqual(control_report([old, receipt("later", self.used)])["independently_supported"], 0)

    def test_retired_or_foreign_grants_do_not_close_another_lineage(self):
        for change in (dict(grant="other"), dict(scope="y"), dict(grant_event="other")):
            with self.assertRaises(ValueError):
                control_report([self.start, receipt("later", dict(self.used, **change))])
        retired = receipt("failure", dict(self.used, status="refuted", withdrawn="g"))
        with self.assertRaises(ValueError):
            control_report([self.start, retired, receipt("later", self.used)])
        self.assertEqual(len(control_report([self.start, retired])["withdrawals"]), 1)

    def test_support_requires_the_selected_goal_suffix(self):
        from scripts.v21_native_report import goal_settlements

        used = receipt("head", dict(self.used, question="selected"))
        request = dict(id="promise", reader="selected", link=dict(event="head", scope="x"),
                       edges=["edge"], purpose="control", grant="g", valid=True)
        used["control_evidence"]["goal_request"] = request
        prefix = [self.start, used]
        self.assertEqual(control_report(prefix)["independently_supported"], 0)
        for result in ("refuted", "supported", "switched", "unread", "suspended", "withdrawn"):
            row = dict(reader="selected", scope="x", event="head", grant="g", request="promise",
                       independent=True, stop=result == "refuted", affected=["edge"])
            payment = dict(event="end", previous="head", scope="x", request="promise", result=result,
                           question="next", progress="unread", disposition="issued", resolutions=[row])
            end = dict(event="end", control_evidence=dict(roles=[], controls=[], withdrawals=[], goal_payment=payment))
            settled = control_report(prefix + [end])
            self.assertEqual(settled["independently_supported"], int(result == "supported"))
            self.assertEqual(settled["independently_refuted"], int(result == "refuted"))
            self.assertEqual(len(settled["withdrawals"]), int(result == "refuted"))
            trace = [dict(event="head", goal_requests=[dict(participation="dispatch")]),
                     dict(event="end", before="head", control_followup=payment)]
            scoped = dict(goal_requests=[request], goal_payments=[payment], outstanding=[])
            summary = goal_settlements(trace, scoped, settled)
            self.assertEqual(summary["control_outcomes"], {result: 1})
            self.assertEqual(summary["waiting"], [])
            if result == "refuted":
                with self.assertRaises(ValueError):
                    control_report(prefix + [end, receipt("later", self.used)])
            row.update(reader="other")
            with self.assertRaises(ValueError):
                control_report(prefix + [end])
            with self.assertRaises(ValueError):
                goal_settlements(trace, scoped, settled)

    def test_ambiguity_and_confirmation_sources_must_belong_to_one_role(self):
        proof = dict(binding="b", child="c", parents=["p"], confirmations=["u", "v"], origin=[2, 2])
        first = dict(child="c", group="u", status="distinguished", possible=[[2, 2]], parents=["p"])
        seen = {("p", "b"): dict(child=None, group="p", status="ambiguous"),
                ("u", "b"): first, ("v", "b"): dict(first, group="v")}
        check_role_sources(proof, seen)
        for change in (dict(group="p"), dict(group="u"), dict(child="other"), dict(parents=["r"]),
                       dict(possible=[[4, 4]]), dict(status="unread")):
            with self.assertRaises(ValueError):
                check_role_sources(proof, {**seen, ("v", "b"): dict(seen[("v", "b")], **change)})
