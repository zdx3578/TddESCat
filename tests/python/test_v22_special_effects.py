"""Counterexamples for specialist dispatch, measurement, ranking and scope isolation."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.v21_literal_routes import MEANING
from scripts.v22_special_audit import compare_slots, literals, risk_test, role_cells
from scripts.v22_health import identity
from scripts.v22_special_circuit import mixture, parent_law, score
from scripts.v22_special_cost import Pricing
from scripts.v22_special_effects import Effects, batch, summarize
from tests.bench.v14_computation_process import checked_literal_model_evaluation, digest, response_context


def steps(count):
    return [dict(step=i, event=f"e{i}", command=f"c{i}", before=f"e{i-1}", action=[1, -1, -1],
                 boundary="continuous", segment=1, group=f"g{i}", decision=f"d{i}",
                 states={"52": "frozen", "54": "risk_requested"}) for i in range(1, count+1)]


def report():
    data = dict(game_id="g", levels_completed=0, frame=[[[1]]], available_actions=[1])
    monitor = Effects(Path("."), 2)
    ledger = SimpleNamespace(rows=[])
    monitor.check(dict(event_id="e0", action=dict(id=0), response_blob="b0"), None, None, None, data, ledger)
    receipts = steps(4)
    for step, extra in zip(receipts, ({}, dict(isolated_probe=dict(version=1)),
                                     dict(special_circuit_duty=dict(version=1, model_available=False, scope=None)),
                                     dict(special_circuit_duty=dict(version=1, model_available=True, scope="m"))),
                           strict=True):
        ledger.rows.append(step)
        cmd = dict(id=1)
        event = dict(action=cmd, event_id=step["event"], command_ref=step["command"], before_ref=step["before"],
                     dispatch=dict(decision_sha256=step["decision"]), response_blob="b"+str(step["step"]))
        decision = dict(action=cmd, task_arbitration=dict(choice=dict(action=cmd)), **extra)
        check = dict(action=cmd, event_ref=step["event"], coverage=dict(confirmation_group=step["group"]))
        monitor.check(event, decision, check, data, data, ledger)
    summary = dict(actions=len(receipts), resets=1, game="g", last_prefix="prefix")
    return json.loads(json.dumps(dict(game="g", receipts=summary, health=dict(
        special_effects=monitor.finish(summary), evidence=dict(events=receipts)))))


class SpecialTests(unittest.TestCase):
    def test_missing_model_is_not_a_forecast_opportunity(self):
        row = report()
        task = row["health"]["special_effects"]["tasks"]["52"]
        self.assertEqual(task["status"], dict(no_model=1, isolated_probe=1, unobserved_model=1, missing_forecast=1))
        total = batch([row])["tasks"]["52"]["rates"]
        self.assertEqual(total["special_circuit_frozen"], dict(hits=0, trials=1, rate=0.))
        self.assertIsNone(total["special_circuit_brier_win"]["rate"])

    def test_reject_wrong_ledger_and_changed_denominators(self):
        row = report()
        with self.assertRaises(ValueError):
            batch([row, row])
        for change in (
            lambda d: d["evidence"]["events"][1].update(group="other"),
            lambda d: d["special_effects"].update(last_prefix="foreign"),
            lambda d: d["special_effects"]["tasks"]["52"]["events"][0].update(event="wrong"),
            lambda d: d["special_effects"]["tasks"]["52"]["counts"].update(due=0),
            lambda d: d["special_effects"]["tasks"]["52"].update(first_error=dict(step=4)),
            lambda d: d["special_effects"]["steps"][1]["states"].update({"52": "frozen"}),
        ):
            mutated = deepcopy(row)
            change(mutated["health"])
            with self.assertRaises(ValueError):
                batch([mutated])

    def test_role_missing_and_counterexample(self):
        row = dict(producer="test", scope="bound", roles=[dict(family="count", port=dict(instance="a", support=[]))])
        self.assertIsNone(role_cells(row, [[4]], [[4]], None))
        row["roles"][0]["port"]["support"] = [[0, 0, 4]]
        good = role_cells(row, [[4]], [[4]], None)
        bad = role_cells(row, [[5]], [[5]], None)
        self.assertTrue(good["expected"])
        self.assertFalse(bad["expected"])
        self.assertEqual(bad["assignment"], [0, 0, 4])
        self.assertEqual(good["role"], bad["role"])
        self.assertNotEqual(good["binding"], bad["binding"])
        row["roles"][0]["port"]["instance"] = "b"
        self.assertNotEqual(good["role"], role_cells(row, [[4]], [[4]], None)["role"])
        row["roles"][0]["port"]["support"] = [[1, 0, 4]]
        with self.assertRaises(ValueError):
            role_cells(row, [[4]], [[4]], None)

    def test_correct_batch_without_a_reader_and_wrong_polarity(self):
        prior = dict(frame=[[[1]]], levels_completed=0, available_actions=[1])
        event = dict(action=dict(id=1), before_ref="b", sequence=2)
        port = dict(family="pigment", channel="p", operand=[], layout={},
                    reader=dict(complete=True, expected_rows=None))
        models = [dict(scope="bound", mechanism=i, definition=str(i), conditions=[], ports=[port], expected=dict(p=i))
                  for i in range(2)]
        request = dict(premise=dict(comparison="distinguish_concrete_effects"), window="final", phase=-1,
                       hypotheses=models)
        item = dict(action=event["action"], cutoff=1, request=request, before_ref="b", context=response_context(prior))
        key = digest(item)
        expected = checked_literal_model_evaluation(item)
        route = dict(version=1, request=key, before="b", domain=digest(expected["domain"]), meaning=MEANING,
                     backend="finite_rows", reason="local", absent=[])
        result = dict(expected, backend="finite_rows", computation=None)
        arb = dict(scientific_questions={key: item}, choice={}, literal_comparisons={key: result},
                   literal_routes={key: dict(status="delivered", route=route)},
                   candidates=[dict(action=event["action"], scientific_question=key, question="offer")])
        _, rows = literals(event, prior, {}, dict(task_arbitration=arb), {})
        self.assertEqual(rows[0]["reason"], "no_reader")
        self.assertFalse(rows[0]["paid"])
        self.assertEqual(rows[0]["slot_check"]["matched"], 2)
        self.assertEqual(rows[0]["slots"][0][-2:], rows[0]["slots"][1][-2:][::-1])
        with TemporaryDirectory() as tmp:
            root = Path(tmp)/"learning"
            for name in ("compression", "compression-publication", "operations"):
                (root/name).mkdir(parents=True)
            phases = [dict(name=k, ns=1, allocated=2) for k in ("generate", "worker", "finite", "verify_and_score", "seal")]
            sample = dict(start_ns=0, stop_ns=5, wall_ns=5, allocated=10, process_peak_bytes=99, phases=phases)
            detail = dict(request=key, output=digest(result), values=digest(result["values"]), trial=None,
                          reference=None, calls=[], verified=False, backend="finite_rows", worker=None)
            raw = json.dumps(dict(family="query_cost", operation="literal_batch", cutoff="b",
                                  body=dict(version=1, ordinal=1, generation="G", sample=sample, detail=detail))).encode()
            ref = sha256(raw).hexdigest()
            packet = root/"operations"/(ref+".json")
            packet.write_bytes(raw)
            summary = dict(query_costs=dict(version=1, generation="G", calls=1,
                           root=identity([identity(["query-cost/v1", "G"]), ref])))
            seal, body = identity(summary), json.dumps(summary).encode()
            (root/"compression"/(seal+".json")).write_bytes(body)
            (root/"compression-publication"/(seal+".json")).write_text(json.dumps(dict(id=seal, stored_bytes=len(body))))
            Pricing(Path(tmp)).apply(rows, arb, "b")
            self.assertEqual(rows[0]["elapsed_ns"], 5)
            self.assertEqual(len(rows[0]["costs"]), 1)
            packet.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "cost request"):
                Pricing(Path(tmp)).apply(rows, arb, "b")
        wrong = deepcopy(result["values"])
        wrong["literals"].reverse()
        self.assertEqual(compare_slots(result["values"], wrong)["first_wrong"], 1)
        arb["literal_comparisons"][key] = dict(result, values=wrong)
        with self.assertRaisesRegex(ValueError, "slot 1"):
            literals(event, prior, {}, dict(task_arbitration=arb), {})

    def test_circuit_support_and_bad_normalization(self):
        law = dict(status="supported", probabilities=[1., 0.], structural_support=[True, False],
                   log_probabilities=[0., None])
        member = dict(id="m", forecast=law, weight=1., log_weight=0., weight_status="supported",
                      parameter_status="qualified", posterior_ref="p")
        ticket = dict(members=[member], targets=[dict(domain=[0, 1])], unresolved=[],
                      covered_members=[dict(id="m", posterior_ref="p", weight=1.)])
        self.assertEqual(mixture(ticket), [1., 0.])
        member.update(weight=.5, log_weight=math.log(.5))
        ticket["covered_members"][0]["weight"] = .5
        with self.assertRaises(ValueError):
            mixture(ticket)
        member.update(weight=1., log_weight=0.)
        ticket["covered_members"][0]["weight"] = 1.
        law["structural_support"][1] = True
        with self.assertRaises(ValueError):
            mixture(ticket)

    def test_joint_score_has_no_retroactive_bucket(self):
        targets = [dict(id="x", domain=["x", "y"]), dict(id="y", domain=[1, 0])]
        law = [.1, .2, .6, .1]
        value = score(targets, ["y", 1], law, [.25]*4)
        self.assertEqual(value["index"], 2)
        self.assertAlmostEqual(value["brier"], .22)
        self.assertTrue(value["hit"])
        self.assertIsNone(score(targets, ["new", 1], law, [.25]*4)["gain"])
        self.assertFalse(score(targets, ["y", 1], [.25]*4, None)["hit"])
        with self.assertRaises(ValueError):
            score(targets, ["y", 1], law, [.5]*2)

    def test_revision_must_be_reused_beyond_its_group(self):
        targets = [dict(id="x", domain=[0, 1])]
        law, baseline = [.9, .1], [.6, .4]
        row = dict(step=1, event="e1", problem="s", model="m", scope="v1", version="old", revision="new",
                   forecast="f", declared=True, settled=True, targets=targets, law=law, baseline=baseline,
                   history=[], observed=[1], fit=[], route=dict(offers=0, readers=[], changed=None),
                   **score(targets, [1], law, baseline))
        next_row = dict(row, step=2, event="e2", version="new", history=["e1"], revision=None)
        audit = summarize("52", [row, next_row], steps(2), 1)
        self.assertEqual(audit["first_regression"]["event"], "e1")
        from scripts.v22_health_watch import calibration, probability_report
        part = dict(steps=steps(2), width=1, tasks={"52": audit})
        reading = calibration(part)
        self.assertIn("同域退化 2/2，首次退化第 1 步", probability_report(reading))
        self.assertIn("未知", probability_report(calibration(None)))
        for damage in ("first_regression", "brier", "events"):
            wrong = deepcopy(part)
            table = wrong["tasks"]["52"]
            if damage == "events":
                table["events"][0]["observed"] = [0]
            else:
                table[damage]["gain"] = 0
            with self.assertRaises(ValueError):
                calibration(wrong)
        self.assertEqual(audit["counts"]["reused"], 1)
        self.assertEqual(audit["counts"]["overconfident"], 2)
        for key, value in (("group", "g1"), ("segment", 2)):
            ledger = steps(2)
            ledger[1][key] = value
            self.assertEqual(summarize("52", [row, next_row], ledger, 1)["counts"]["reused"], 0)
        self.assertEqual(summarize("52", [row, dict(next_row, history=[])], steps(2), 1)["counts"]["reused"], 0)
        ticket = dict(targets=targets, weight_version="new", weight_events=["e1"], random=False, members=[
            dict(id=id_, forecast=dict(status="supported", probabilities=law_))
            for id_, law_ in (("a", [1., 0.]), ("b", [0., 1.]))])
        source = dict(event="e1", version="old", revision="new", targets=identity(targets), weights=dict(b=.4, a=.6))
        parent = parent_law(ticket, source)
        self.assertEqual(parent["law"], baseline)
        self.assertIsNone(parent_law(dict(ticket, weight_events=[]), source))
        revised = summarize("52", [row, dict(next_row, parent=parent)], steps(2), 1)
        self.assertEqual(revised["counts"]["revision_paired"], 1)
        self.assertLess(revised["revisions"][0]["gain"], 0)

    def test_risk_threshold_and_late_class(self):
        for num, passed in ((4999, True), (5000, True), (5001, False)):
            verdict = risk_test([1, 1], [1, 1], [1], Fraction(num, 10000))
            self.assertIs(verdict["eligible"], passed)
            self.assertEqual(verdict["risk"], [1, 2])
        self.assertFalse(risk_test([2, 0], [1, 1], [1], Fraction(1, 2))["eligible"])
        self.assertFalse(risk_test([1, 1], [0, 2], [1], Fraction(1, 2))["eligible"])
        with self.assertRaises(ValueError):
            risk_test([1, 1], [1, 1], [1, 1], Fraction(1, 2))

    def test_risk_payment_is_separate_from_eligibility(self):
        samples = [dict(group=f"g{i}", sequence=i, outcome=1+i%2) for i in range(4)]
        row = dict(problem="parent", version="child", step=1, event="e1", reason="not_selected", samples=samples,
                   fit=[1, 1], check=[1, 1], hits=[1], threshold=[1, 2], admitted=True, paid=False, actual=None,
                   **risk_test([1, 1], [1, 1], [1], Fraction(1, 2)))
        result = summarize("54", [row], steps(1), 1)
        self.assertIsNone(result["rates"]["special_risk_fulfilled"]["rate"])
        paid = dict(row, reason="settled", paid=True, actual=False)
        result = summarize("54", [paid], steps(1), 1)
        self.assertEqual(result["risk"], dict(events=1, predicted=.5, actual=1.))
        with self.assertRaisesRegex(ValueError, "source population"):
            summarize("54", [dict(paid, samples=[samples[1], *samples[1:]])], steps(1), 1)
