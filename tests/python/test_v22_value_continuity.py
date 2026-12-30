"""复核同一用途的计价资格，保留原命令、未计价和未观察的后续。"""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v22_operational import digest
from scripts.v22_value_continuity import analyze


class Continuity(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.public = Path(folder.name)
        self.rows, self.issues = [], []
        self.reads = ["e0"]

    def put(self, folder, command, data):
        path = self.public / folder / (command+".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(data, separators=(",", ":")).encode()
        path.write_bytes(raw)
        return sha256(raw).hexdigest()

    def push(self, *, context=None, attempts=0, history=None, served=False, failure=None,
             completed=None, expired=None, compared=0, withdrawn=None, boundary="continuous",
             alternative=None, no_route=False, scope="s", click=(2, 4), net=2):
        step = len(self.rows)+1
        before, event, command = self.reads[-1], f"e{step}", f"c{step:09d}"
        prior = None if context is None else dict(kind="experiment", command=[6, *click], scope=scope,
                                                 context=context, attempts=attempts, history=history)
        value = dict(version=1, before=before, authority=False, prior=prior,
                     alternative=alternative, compared=compared)
        value["seal"] = digest(value)
        chosen = alternative or prior
        action = chosen["command"] if served else [1, -1, -1]
        if no_route:
            action = [7, -1, -1]
        offer = None if not chosen else dict(kind=chosen["kind"], command=chosen["command"],
                                             scope=chosen["scope"], proof="proof")
        issue = dict(version=5, before=before, selected=action, served=served,
                     reads=sorted(self.reads), valuation=value, offer=offer, rebind=dict(status="absent"))
        decision = dict(command_id=command, before_ref=before, generated_reads=dict(reads=self.reads),
                        action=dict(id=6, x=action[1], y=action[2]) if action[0] == 6 else dict(id=action[0]),
                        paid_check_version=1)
        if not no_route:
            decision["generated_route"] = issue
        row = dict(step=step, event=event, command=command, before=before, action=action,
                   segment=1, boundary=boundary, decision=self.put("decisions", command, decision))
        opened = None
        unknown = []
        if served:
            opened = dict(kind=chosen["kind"], command=action, scope=chosen["scope"],
                          context=chosen["context"], opened=event, before=before, ordinal=len(self.reads))
        if failure or expired:
            origin = opened if failure else self.rows[expired-1]["generated_route"]["valuation"]["opened"]
            unknown.append(dict(scope=origin["scope"], command=origin["command"],
                                opened=origin["opened"], reason=failure or "unavailable"))
        done = []
        if completed:
            original = self.rows[completed-1]["generated_route"]["valuation"]["opened"]
            done = [dict(original, event=event, net=net, complete=True, progress=0, outside=0, touched=0,
                         windows=0, violations=0, actions=1, displaced=0, delay=step-completed)]
        payment = dict(version=1, source=value["seal"], event=event, ordinal=len(self.reads),
                       opened=opened if boundary == "continuous" else None, completed=done,
                       unpriced=unknown, boundary=boundary)
        paid = dict(valuation=payment, event=event, before=before, boundary=boundary,
                    selected=action, served=served, withdrawn=withdrawn)
        if not no_route:
            row["generated_route"] = dict(paid, kind=(offer or {}).get("kind"),
                                          offered=(offer or {}).get("command"), version=5,
                                          priced_redirect=bool(alternative), opened=None)
        check = self.put("checks", command, dict(event_ref=event, generated_route=None if no_route else paid))
        self.put("learning/paid-checks", command, dict(version=1, command=command, event=event,
                 before=before, response="response", decision=row["decision"], check=check))
        self.issues.append(decision)
        self.rows.append(row)
        self.reads = [event] if no_route or boundary != "continuous" else [*self.reads, event]

    def report(self):
        return analyze(self.rows, self.public)

    def test_cross_window_opening_paid_in_tail_is_not_a_loss(self):
        for _ in range(4):
            self.push()
        self.push(context="a",served=True)
        self.push(context="a",attempts=1,completed=5)
        report=self.report()
        first, tail=report["windows"]
        self.assertEqual((first["last"], first["pending_at_close"], first["counts"]["opened"]), (5,1,1))
        self.assertEqual((tail["last"], tail["pending_at_close"], tail["counts"]["completed"]), (6,0,1))
        self.assertEqual(tail["queries"], {"pending":1})
        self.assertTrue(tail["tail"])
        self.assertFalse(first["tail"])
        self.assertEqual(report["counts"]["unpriced"],0)
        self.assertEqual(report["counts"]["pending"],0)

    def test_unknown_does_not_fill_a_window_with_success(self):
        self.push(context="a",served=True)
        self.push(expired=1)
        self.push(context="a",attempts=1)
        rows = analyze(self.rows)
        self.assertEqual(rows["windows"][0]["counts"]["missing"],3)
        self.assertEqual(rows["windows"][0]["counts"]["unpriced"],1)
        self.assertEqual(rows["windows"][0]["queries"],{})
        self.assertEqual(self.report()["windows"][0]["queries"],{"untried":1,"unpriced":1})

    def test_expired_attempt_survives_a_later_completion_and_offers(self):
        self.push(context="a", served=True)
        self.push(expired=1)
        self.push(context="a", attempts=1, served=True)
        self.push(completed=3)
        self.push(context="a", attempts=2)
        report = self.report()
        self.assertEqual(report["status"], "checked")
        self.assertEqual(report["counts"]["attempts"], 2)
        self.assertEqual(report["counts"]["unpriced"], 1)
        self.assertEqual(report["counts"]["completed"], 1)
        self.assertEqual(report["first_unpriced"]["step"], 2)
        case, = report["cases"]
        self.assertEqual(case["first_blocked"]["step"], 3)
        self.assertEqual(case["after_unpriced"], "blocked")
        self.assertEqual(case["longest_unrecovered"], 5)
        self.assertEqual([x["paid"] for x in case["queries"]], [0, 0, 1])
        self.assertEqual([a["status"] for a in report["attempts"]], ["unpriced", "completed"])

    def test_later_comparison_requires_new_payment_and_a_real_query(self):
        self.push(context="a", served=True)
        self.push(context="a", attempts=1, completed=1)
        axes = [2, 1, 0, 0, 0, 0, 0, -1, 0, -1]
        h = dict(n=1, events=["e0", "e1", "e2"], lower=axes, upper=axes)
        self.push(context="a", attempts=1, history=h)
        self.push(context="a", attempts=1, history=h, compared=2)
        case, = self.report()["cases"]
        self.assertEqual(case["after_mismatch"], "compared")
        self.assertEqual(case["first_eligible"]["step"], 3)
        self.assertEqual(case["first_comparison"]["step"], 4)
        self.assertEqual(case["longest_unrecovered"], 1)
        self.assertEqual(case["gaps"][0]["end"], "balanced")
        self.assertIsNone(case["after_unpriced"])

    def test_other_input_slice_never_pays_this_context(self):
        self.push(context="a", served=True)
        self.push(completed=1)
        self.push(context="b", attempts=1, served=True)
        self.push(completed=3)
        self.push(context="a", attempts=2)
        report = self.report()
        self.assertEqual(report["counts"]["attempts"], 2)
        first, other = report["cases"]
        self.assertEqual(first["queries"][-1]["status"], "other_context")
        self.assertEqual(other["first_blocked"]["step"], 3)
        self.assertEqual(other["queries"][0]["paid"], 0)
        self.assertEqual(first["queries"][-1]["paid"], 1)
        self.assertGreaterEqual(len(first["gaps"]), 2)

    def test_cut_does_not_recover_and_no_followup_is_not_success(self):
        self.push(context="a", served=True, failure="refuted", withdrawn="proof")
        self.push(no_route=True, boundary="isolated_probe")
        self.push(context="a", served=True, failure="boundary", boundary="level_change")
        self.push(context="a", served=True)
        report = self.report()
        prior, boundary, later = report["cases"]
        self.assertEqual(prior["after_unpriced"], "no_opportunity")
        self.assertEqual(prior["longest_unrecovered"], 1)
        self.assertEqual(boundary["end"], "level_change")
        self.assertEqual(later["queries"][0]["attempts"], 0)
        self.assertEqual(report["counts"]["withdrawn"], 1)
        self.assertEqual(report["counts"]["pending"], 1)
        self.assertEqual(report["counts"]["unpriced"], 2)
        self.assertEqual(report["attempts"][-1]["status"], "pending")

    def test_missing_and_wrong_material_are_different(self):
        self.push(context="a", served=True, failure="unread")
        self.push(context="a", attempts=1)
        missing = analyze(self.rows)
        self.assertEqual(missing["status"], "unknown")
        self.assertEqual(missing["counts"]["attempts"], 1)
        self.assertEqual(missing["cases"][0]["after_unpriced"], "unknown")
        f = self.public / "decisions" / "c000000002.json"
        f.unlink()
        self.assertEqual(self.report()["status"], "partial")
        f.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "decision"):
            self.report()

    def test_moved_receipt_and_mispriced_history_rejected(self):
        self.push(context="a", served=True)
        self.push(completed=1)
        self.push(context="a", attempts=1)
        with self.assertRaisesRegex(ValueError, "history"):
            self.report()
        self.rows.pop()
        self.rows[-1]["generated_route"]["valuation"]["completed"][0]["opened"] = "e0"
        with self.assertRaisesRegex(ValueError, "payment|receipt"):
            self.report()

    def test_unknown_outcomes_never_double_close(self):
        self.push(context="a", served=True, failure="unread")
        self.push(expired=1)
        with self.assertRaisesRegex(ValueError, "opening|closed"):
            self.report()

    def test_no_evidence_is_not_an_empty_positive_result(self):
        self.assertEqual(analyze([])["status"], "no_opportunity")
        self.push(no_route=True, boundary="isolated_probe")
        self.assertEqual(self.report()["status"], "no_opportunity")

    def test_unpriced_duration_starts_when_pending_is_declared_expired(self):
        self.push(context="a", served=True)
        self.push(expired=1)
        self.push(context="a", attempts=1)
        case, = self.report()["cases"]
        self.assertEqual(case["longest_unrecovered"], 3)
        self.assertEqual(case["unpriced_length"], 2)
        self.assertEqual(case["blocked_queries"], 1)

    def test_redirect_saves_both_descriptors_but_charges_only_the_chosen_binding(self):
        self.push(context="a", served=True)
        self.push(completed=1)
        self.push(context="a", served=True, scope="other", click=(3, 4))
        self.push(completed=3, net=3)
        old = [2, 1, 0, 0, 0, 0, 0, -1, 0, -1]
        new = [3, *old[1:]]
        history = dict(n=1, events=["e0", "e1", "e2"], lower=old, upper=old)
        better = dict(n=1, events=["e2", "e3", "e4"], lower=new, upper=new)
        other = dict(kind="experiment", command=[6, 3, 4], scope="other", context="a",
                     attempts=1, history=better)
        self.push(context="a", served=True, attempts=1, history=history, compared=1, alternative=other)
        report = self.report()
        self.assertEqual(report["counts"]["compared"], 1)
        self.assertEqual(report["counts"]["attempts"], 3)
        self.assertEqual(report["attempts"][-1]["scope"], "other")
        self.assertEqual([c["attempts"] for c in report["cases"]], [1, 2])
        self.assertEqual([c["after_mismatch"] for c in report["cases"]], ["compared", "compared"])

    def test_same_count_with_missing_sources_is_ineligible(self):
        self.push(context="a", served=True)
        self.push(completed=1)
        self.push(context="a", attempts=1)
        d = self.issues[2]
        d["generated_route"]["reads"] = d["generated_reads"]["reads"] = ["e0", "e2"]
        self.reseal(2)
        case, = self.report()["cases"]
        self.assertEqual(case["first_blocked"]["status"], "source_outside")
        self.assertEqual(case["first_blocked"]["paid"], 1)

    def reseal(self, i):
        command = self.rows[i]["command"]
        path = self.public / "learning" / "paid-checks" / (command+".json")
        seal = json.loads(path.read_bytes())
        seal["decision"] = self.rows[i]["decision"] = self.put("decisions", command, self.issues[i])
        self.put("learning/paid-checks", command, seal)

    def test_rebind_and_proof_withdrawals_keep_the_original_binding(self):
        self.push(context="a", served=True)
        self.push(expired=1)
        self.issues[1]["generated_route"]["rebind"] = dict(status="withdrawn", event="e1")
        self.reseal(1)
        self.push(context="b", attempts=1, served=True, failure="refuted", withdrawn="proof")
        report = self.report()
        self.assertEqual(report["counts"]["withdrawn"], 2)
        self.assertEqual([(r["kind"], r["context"]) for r in report["withdrawals"]],
                         [("rebind", "a"), ("proof", "b")])
        self.assertEqual(report["counts"]["unpriced"], 2)

    def test_altered_checks_and_inconsistent_attempts_are_rejected(self):
        self.push(context="a", served=True)
        self.push(context="a", attempts=0)
        with self.assertRaisesRegex(ValueError, "attempts"):
            self.report()
        path = self.public / "checks" / "c000000001.json"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "payment seal"):
            self.report()

    def test_no_priced_use_and_never_offered_are_distinct(self):
        self.push()
        self.assertEqual(self.report()["activity"], "no_offer")
        self.push(context="a")
        self.assertEqual(self.report()["activity"], "not_served")
        self.push(context="a", served=True)
        self.assertEqual(self.report()["activity"], "attempted")

    def test_new_segment_and_changed_anchor_cut_pending_sources(self):
        self.push(context="a", served=True)
        self.reads = ["reset"]
        self.push(context="a")
        self.rows[-1]["segment"] = 2
        self.reads = ["e2"]
        self.push(context="a", served=True)
        self.rows[-1]["segment"] = 2
        report = self.report()
        self.assertEqual([r["reason"] for r in report["boundaries"]], ["reset", "changed_anchor"])
        self.assertEqual(report["attempts"][0]["censored_by"], "reset")
        self.assertEqual(report["counts"]["completed"], 0)
        self.assertEqual(report["counts"]["pending"], 2)
