from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_scoped_claims import ScopedAudit, adjudicate, dispatch_uses, scoped_verdict
from tests.python.control_link_cases import reviewed


class GoalSettlements(unittest.TestCase):
    def test_order_independent_resolution_needs_the_complete_original(self):
        pending = dict(id="a", event="parent", sequence=2, reader="r", scope="s", proof="p", purpose="control",
                       question="q", outcome="awaiting_successor", group="one", eligible=True)
        paid = dict(pending, id="b", event="child", sequence=3, resolves="a", group="two", outcome="supported")
        done = adjudicate([pending, paid])
        self.assertEqual(done, adjudicate([paid, pending, paid]))
        self.assertEqual(done["judgment"]["unread"], [])
        self.assertEqual(done["judgment"]["support"], ["two"])
        for change in (dict(reader="foreign"), dict(scope="x"), dict(proof="x"), dict(purpose="prediction"),
                       dict(resolves="x"), dict(sequence=1)):
            with self.assertRaises(ValueError):
                adjudicate([pending, dict(paid, **change)])
        with self.assertRaises(ValueError):
            adjudicate([pending, paid, dict(paid, id="another")])

    def test_reconstruct_julia_goal_steps(self):
        if not os.environ.get("TDDE_GOAL_SETTLEMENTS"):
            self.skipTest("Set TDDE_GOAL_SETTLEMENTS from v21_goal_settlements.jl")
        rows = json.loads(Path(os.environ["TDDE_GOAL_SETTLEMENTS"]).read_bytes())
        session = dict(frozen=False, scoped_use_version=3)

        def observe(audit, row, registry, *, groups=None):
            event, decision, check = row["event"], row["decision"], row["check"]
            services = {a["question"]: dict(receipt=a, verified=True) for a in check["control_qualifications"]}
            questions = {q["question"]: (q["status"], q["reason"]) for q in check["question_settlement"]["questions"]}
            dispatch = dispatch_uses(decision)
            self.assertEqual(dispatch, decision["scoped_uses"])
            audit.observe(session, dispatch, decision, check, event, groups or rows["groups"],
                          {"q": "supported"}, questions, services, registry=registry,
                          followup=check.get("control_followup"))

        for example in rows["examples"]:
            with self.subTest(outcome=example["mode"]):
                first = example["first_step"]
                nxt = example["next"]
                grant = first["check"]["control_qualifications"][0]["grant"]
                registry = {grant["scope"]: dict(grant=grant, withdrawn=False)}
                audit = ScopedAudit()
                observe(audit, first, registry)
                self.assertEqual(len(audit.report()["outstanding"]), 1)
                before = deepcopy(audit.report())
                recheck = nxt["decision"]["public_goal_recheck"]
                withdrawn = dict(recheck, reason="goal_permission_withdrawn")
                with self.assertRaises(ValueError):
                    audit.check_goal_permission(withdrawn, registry)
                for reason in ("offer_next_step", "offer_goal_action"):
                    with self.assertRaises(ValueError):
                        audit.check_goal_permission(dict(recheck, reason=reason), {})
                for field, value in (("result", "fabricated"), ("request", "missing"), ("independent", 1),
                                     ("resolutions", []), ("scope", "another"), ("previous", "wrong"),
                                     ("event", "another"), ("id", "x"), ("reader", "unselected")):
                    bad = deepcopy(nxt)
                    bad["check"]["scoped_settlement"]["payment"][field] = value
                    with self.assertRaises(ValueError):
                        observe(audit, bad, registry)
                    self.assertEqual(audit.report(), before)
                bad = deepcopy(nxt)
                bad["check"]["scoped_settlement"]["facts"].pop()
                with self.assertRaises(ValueError):
                    observe(audit, bad, registry)
                with self.assertRaises(ValueError):
                    observe(ScopedAudit(), nxt, registry)
                if example["mode"] in ("supported", "refuted"):
                    with self.assertRaises(ValueError):
                        observe(audit, nxt, registry, groups=dict(rows["groups"], tail="one"))
                observe(audit, nxt, registry)
                self.assertEqual(audit.report()["outstanding"], [])
                links = reviewed(audit, [first, nxt])
                self.assertEqual(links["distinct_requests"], 1)
                self.assertEqual(links["uses"], 2)
                self.assertEqual(links["results"], {example["mode"]: 2})
                self.assertTrue(all(r["original"] == "unresolved" and r["resolution"]["dispatch"]["ordinary"] == 2
                                    for r in links["rows"]))
                self.assertEqual({r["reader"] for r in links["rows"]}, {first["result"]["request"]["reader"]})
                self.assertEqual(len({r["scope"] for r in links["rows"]}), 2)
                changed = deepcopy(audit)
                next(iter(changed.goal_payments.values()))["resolutions"][0]["grant"] = "wrong"
                with self.assertRaisesRegex(ValueError, "original goal"):
                    reviewed(changed, [first, nxt])
                self.assertEqual(registry[grant["scope"]]["withdrawn"], example["mode"] == "refuted")
                self.assertEqual(audit.report()["goal_payments"][0]["result"], example["mode"])
                verdict = scoped_verdict(nxt["check"], nxt["event"])["goal"]
                self.assertEqual(verdict["result"], example["mode"])
                self.assertEqual(verdict["settled"], first["result"]["request"]["id"])
                if example["mode"] == "refuted":
                    self.assertEqual(registry[grant["scope"]]["refutation"], example["retirement"]["refutation"])
                    audit.check_goal_permission(withdrawn, registry)
                with self.assertRaises(ValueError):
                    observe(audit, nxt, registry)
                for history in example["history"]:
                    prior = audit.history[history["scope"]]
                    self.assertEqual(history["sources"], sorted(prior))
                    self.assertEqual(history["status"], adjudicate(prior.values())["judgment"]["status"])
        if "reset" in rows:
            audit = ScopedAudit()
            session["scoped_use_version"] = 4
            head = deepcopy(rows["before_reset"])
            head["decision"]["scoped_use_version"] = 4
            observe(audit, head, {})
            reset = rows["reset"]
            interruption = rows["interrupted"]
            before = deepcopy(audit.report())
            for changed in (None, dict(interruption, updates=[]), dict(interruption, boundary={})):
                with self.assertRaises(ValueError):
                    audit.reset(reset, changed)
                self.assertEqual(audit.report(), before)
            for changed in (dict(reset, before_ref="other"), dict(reset, action={"id": 1}),
                            dict(reset, completion="unconfirmed"), dict(reset, response_blob="wrong")):
                with self.assertRaises(ValueError):
                    audit.reset(changed, interruption)
            audit.reset(reset, interruption)
            self.assertEqual(audit.report()["goal_interruptions"], [interruption["boundary"]])
            stopped = reviewed(audit, [head], reset=reset)
            self.assertEqual(stopped["resets"], 1)
            self.assertEqual(stopped["results"], {"interrupted": 2})
            self.assertTrue(all(r["resolution"]["dispatch"]["reset"] for r in stopped["rows"]))
            self.assertEqual(audit.report()["outstanding"], [])
            self.assertEqual(audit.report()["interventions"], 1)
            self.assertEqual(audit.report()["goal_payments"], [])
            with self.assertRaises(ValueError):
                audit.reset(reset, interruption)
            with self.assertRaises(ValueError):
                observe(audit, rows["examples"][0]["next"], {})
            session["scoped_use_version"] = 3
        audit = ScopedAudit()
        for k in ("head_step", "intermediate", "final"):
            observe(audit, rows[k], {})
        self.assertEqual([p["result"] for p in audit.report()["goal_payments"]], ["continued", "supported"])
        self.assertEqual(audit.report()["goal_payments"][-1]["resolutions"][0]["event"], "head")
        lineage = reviewed(audit, [rows[k] for k in ("head_step", "intermediate", "final")])
        self.assertTrue(lineage["rows"])
        self.assertTrue(all(r["resolution"]["dispatch"]["ordinary"] == 3 for r in lineage["rows"]))
