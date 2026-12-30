"""Counterexamples for paid information, substitutions, library calls and prerequisite recovery."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
import unittest
from unittest.mock import patch

from scripts.v22_growth_effects import TASK_RATES, batch, program_use, summarize
from scripts.v22_growth_readers import GapRetry, OWNERS, live_reader, measured, prerequisites
from scripts.v22_growth_routes import disagreements, route_replay
from scripts.v22_growth_terms import check_round, code_cost, pattern
from scripts.v22_health import identity


def step(i, segment=1):
    return dict(step=i, segment=segment, event=f"e{i}", before=f"e{i-1}", command=f"c{i}",
                action=[2, -1, -1], group=f"e{i}", decision=identity(i))


def report(steps, events):
    receipt = dict(game="game", actions=len(steps), last_prefix="prefix",
                   commitments=sha256(b"".join(bytes.fromhex(s["decision"]) for s in steps)).hexdigest())
    raw = {t: events.get(t, []) for t in TASK_RATES}
    result = dict(version=1, width=5, **receipt, steps=steps, control_gain=None, evidence=identity([steps, raw]),
                  tasks={k: summarize(k, rows, steps, 5) for k, rows in raw.items()})
    return dict(game=receipt["game"], receipts=receipt, health=dict(growth_effects=result))


def posterior_route():
    candidates = [dict(source="circuit", action=dict(id=1), ready=True, question="q1"),
                  dict(source="base", action=dict(id=1), ready=True, question="q2")]
    choice = dict(action=dict(id=1), question="q2")
    cases, outcomes = [], []
    for direct, indirect, history in product((True, False), repeat=3):
        i = 1 if direct else 2
        if i > len(outcomes):
            trace = dict(eligible=["q1", "q2"] if direct else ["q2"], choice=choice)
            outcomes.append(dict(positions=[], result=dict(trace=trace),
                                 cost=None if direct else dict(elapsed_ns=1, allocated=0)))
        cases.append(dict(direct=direct, indirect=indirect, history=history, preferred=None, id=i,
                          changed_candidates=not direct, changed_command=False, changed_question=False))
    routes = dict(version=1, outcomes=outcomes, cases=cases, direct_slots=[1], relation_slots=[], order=None)
    return dict(candidates=candidates, choice=candidates[1], ranking_ready=["q1", "q2"], circuit_routes=routes)


def use(i, good=True, version="parent", edit=False, segment=1, approval=None):
    e = f"e{i}"
    revision = dict(child="child", semantics="child-hash", causes=[e], same_domain=True, restored=False)
    witness = dict(definitions=["d"], version=version, semantics=version+"-hash", issued=True, separate=True,
                   group=e, roots=["e1"], approvals=[] if not approval else [approval], new_binding=True,
                   parts=[[e, 1, "translation", "object", 2, True, 2 if good else 3, good]],
                   revisions=[revision] if edit else [])
    made = [dict(definition="d", proof="p", roots=["e1", "e2"], slots=[])] if i == 3 else []
    return dict(step=i, event=e, dispatch="ticket", made=made, uses=[witness], unbound=0)


class Growth(unittest.TestCase):
    def test_domain_switch_and_same_command(self):
        event = dict(action=dict(id=1), before_ref="before")
        arb = posterior_route()
        row = route_replay(arb, event, [1, 2])
        self.assertNotEqual(row["eligible"], row["eligible_without"])
        self.assertEqual(row["alternative"], [1, -1, -1])
        for fault in (lambda r: r.pop("circuit_routes"),
                      lambda r: r["circuit_routes"]["cases"][1].update(changed_command=True),
                      lambda r: r["circuit_routes"]["outcomes"][-1]["result"]["trace"].update(eligible=["q1"]),
                      lambda r: r["candidates"].pop(0)):
            item = deepcopy(arb)
            fault(item)
            with self.assertRaises(ValueError):
                route_replay(item, event, [1, 2])

    def test_realized_pair_follows_commands_and_visible_outcomes(self):
        a = dict(frame="a", shape=[2, 1], level=0, actions=[1, 2])
        b = dict(a, frame="b")
        rows = [dict(rule=str(i), mechanism="m", successor=dict(x, next_action=dict(id=cmd)))
                for i, (x, cmd) in enumerate([(a, 1), (a, 1), (b, 2)])]
        weights = {identity(a): Fraction(1, 3), identity(b): Fraction(2, 3)}
        result = disagreements(rows, a, weights)
        self.assertEqual((result["before"], result["after"], result["expected"]), (2, 0, [2, 1]))
        self.assertIsNone(disagreements(rows, dict(a, frame="unknown"))["after"])
        self.assertIsNone(disagreements(rows, a)["expected"])
        self.assertEqual(disagreements(rows[:2], a)["before"], 0)
        with self.assertRaises(ValueError):
            disagreements(rows, a, {"other": 1})
        with self.assertRaises(ValueError):
            disagreements([*rows, dict(rows[0], successor=rows[2]["successor"])], a)

    def test_repeated_pair_and_incompatible_sorts(self):
        types = {"vec": (["Integer"]*2, "Vector"), "i1": ([], "Integer"), "i2": ([], "Integer")}
        proof = dict(inputs=["(vec i1 i1)", "(vec i2 i2)"], slot_sorts=[[], []], events=["e1", "e2"],
                     substitutions=[["i1"], ["i2"]])
        p = dict(kind="Param", index=0)
        definition = dict(body=dict(kind="Call", operator="vec", args=[p, p]), parameter_sorts=["Integer"],
                          result_sort="Vector", pattern_text="(vec ?#0 ?#0)")
        self.assertEqual(pattern(proof, definition, types), [dict(sort="Integer", paths=[[0], [1]])])
        for wrong in (dict(proof, events=["e1", "e1"]), dict(proof, substitutions=[["i1"], ["i1"]]),
                      dict(proof, inputs=["(vec i1 i1)", "(vec $0 $0)"], slot_sorts=[[], ["Other"]])):
            with self.assertRaises(ValueError):
                pattern(wrong, definition, types)
        with self.assertRaises(ValueError):
            pattern(proof, dict(definition, pattern_text="(vec ?#0 ?#1)"), types)

    def test_wrong_member_cannot_hide_behind_matching_total(self):
        q = dict(holds=True, value=[1, 0], window="final", phase=-1, channel="translation-0-0",
                 operand=[[0, 0, 2], [1, 0, 2]])
        effect = dict(family="translation", before=q["operand"], after=[[1, 0, 2], [2, 0, 2]], values=q["value"])
        paid = dict(raw_value=q["value"], actual=q["value"], status="supported", observable=True)
        prior, data = dict(frame=[[[2, 2, 0]]]), dict(frame=[[[0, 2, 2]]])
        self.assertTrue(measured(q, paid, [effect], prior, data))
        self.assertIsNone(measured(dict(q, holds=None), paid, [effect], prior, data))
        with self.assertRaises(ValueError):
            measured(q, paid, [effect], prior, dict(frame=[[[0, 2, 3]]]))
        with self.assertRaises(ValueError):
            measured(q, dict(paid, actual=[0, 1]), [effect], prior, data)

    def test_observed_displacement_without_joint_binding_confers_no_credit(self):
        steps = [step(i) for i in range(1, 4)]
        row = use(3)
        reader = row["uses"][0]
        reader.update(dependent_motions=["e3"], parts=[["e3", 1, "translation-a", "obj", [0, 0], False, [1, 1], None]])
        result = summarize("56", [row], steps, 5)
        self.assertEqual(result["counts"]["dependent_motion_observations"], 1)
        self.assertIn("dependent_motion_without_joint_binding", result["reasons"])
        for key in ("predicate", "joint", "issued"):
            self.assertEqual(result["rates"]["growth_pattern_"+key]["trials"], 0)
        for invalid in (["missing"], ["e3", "e3"]):
            reader["dependent_motions"] = invalid
            with self.assertRaises(ValueError):
                summarize("56", [row], steps, 5)
        reader["dependent_motions"] = ["e3"]
        reader["parts"][0][-1] = True
        with self.assertRaisesRegex(ValueError, "received credit"):
            summarize("56", [row], steps, 5)

    def test_partial_color_and_motion_share_no_success_or_identity(self):
        steps = [step(i) for i in range(1, 4)]
        row = use(3)
        reader = row["uses"][0]
        reader.update(dependent_motions=["motion"], dependent_pigments=["color"],
                      parts=[["motion", 1, "translation-a", "obj", [0, 0], False, [1, 1], None],
                             ["color", 2, "pigment-b", "other", 9, True, 9, None]])
        out = summarize("56", [row], steps, 5)
        self.assertEqual(out["counts"]["dependent_pigment_observations"], 1)
        self.assertEqual(out["counts"]["dependent_motion_observations"], 1)
        self.assertIn("dependent_pigment_without_joint_binding", out["reasons"])
        self.assertEqual(out["rates"]["growth_pattern_joint"]["trials"], 0)
        for bad in (["motion"], ["unissued"], ["color", "color"]):
            reader["dependent_pigments"] = bad
            with self.assertRaises(ValueError):
                summarize("56", [row], steps, 5)
        reader["dependent_pigments"] = ["color"]
        reader["parts"][1][-1] = True
        with self.assertRaisesRegex(ValueError, "received credit"):
            summarize("56", [row], steps, 5)

    def test_unknown_predicate_never_hides_a_failed_group_or_manufactures_a_hit(self):
        steps = [step(i) for i in range(1, 7)]
        rows = [use(3, False), use(4, True), use(5, False), use(6, True)]
        rows[0]["uses"][0]["issued"] = False
        rows[0]["unbound"] = 2
        for i in (4, 5):
            rows[i-3]["uses"][0]["parts"].append([f"unknown{i}", 2, "speed", "other", 3, True, None, None])
        table = summarize("56", rows, steps, 5)
        self.assertEqual(table["first_error"]["step"], 3)
        self.assertEqual(table["first_issued_error"]["step"], 5)
        self.assertIn("missing_predicate_observation", table["reasons"])
        self.assertEqual(table["counts"]["partially_observed"], 2)
        expected = dict(answered=(6, 8), visible=(4, 6), predicate=(2, 4), joint=(1, 3),
                        issued_coverage=(2, 3), issued=(1, 2))
        for key, (hits, trials) in expected.items():
            result = table["rates"]["growth_pattern_"+key]
            self.assertEqual((result["hits"], result["trials"]), (hits, trials))
        trial = report(steps, {"56": rows})
        trial["health"]["growth_effects"]["tasks"]["56"]["first_issued_error"]["step"] = 3
        with self.assertRaisesRegex(ValueError, "changed growth count"):
            batch([trial])

    def test_reset_condition_may_support_a_read_but_never_confirms_it(self):
        steps = [step(i) for i in range(1, 4)]
        row = use(3)
        reading, = row["uses"]
        reading.update(roots=["e0", "e1"], reset_reads=["e0"], separate=False, new_binding=False)
        sealed = report(steps, {"56": [row]})
        with self.assertRaisesRegex(ValueError, "missing original reset"):
            batch([sealed])
        opening = dict(event="e0", before=None, action=[0, -1, -1])
        sealed["health"]["evidence"] = dict(events=[opening, *steps])
        verified = batch([sealed])["tasks"]["56"]
        self.assertEqual(verified["counts"]["compared"], 1)
        self.assertEqual(verified["counts"]["reset_conditioned"], 1)
        self.assertEqual(verified["counts"].get("applications", 0), 0)
        self.assertIsNone(verified["rates"]["growth_pattern_group"]["rate"])
        for change in (dict(action=[1, -1, -1]), dict(group="confirmed"), dict(event="unknown")):
            sealed["health"]["evidence"]["events"][0] = dict(opening, **change)
            with self.assertRaisesRegex(ValueError, "original reset"):
                batch([sealed])
        for changes in (dict(new_binding=True), dict(separate=True), dict(reset_reads=[]),
                        dict(roots=["foreign"], reset_reads=["foreign"]), dict(roots=["e0", "e3"])):
            broken = deepcopy(row)
            broken["uses"][0].update(changes)
            with self.assertRaises(ValueError):
                summarize("56", [broken], steps, 5)

    def test_future_reset_cannot_validate_a_past_read(self):
        steps = [step(i) for i in range(1, 5)]
        steps[-1].update(before="reset", segment=2)
        row = use(3)
        row["uses"][0].update(roots=["reset"], reset_reads=["reset"], separate=False, new_binding=False)
        with self.assertRaisesRegex(ValueError, "unverified reset"):
            summarize("56", [row], steps, 5)

    def test_fresh_history_does_not_repair_an_unchanged_meaning(self):
        steps = [step(i) for i in range(1, 7)]
        rows = [use(3, False, edit=True), use(4, True, "child"), use(6, True, "child", approval="e4")]
        edit = rows[0]["uses"][0]["revisions"][0]
        edit["semantics"] = "parent-hash"
        for row in rows[1:]:
            row["uses"][0]["semantics"] = "parent-hash"
        table = summarize("56", rows, steps, 5)
        self.assertEqual(table["counts"]["evidence_only_replacements"], 1)
        self.assertEqual(table["revisions"], [])
        self.assertIn("e3", table["pending"])
        self.assertIsNone(table["rates"]["growth_pattern_repair"]["rate"])
        edit["child"] = "parent"
        with self.assertRaisesRegex(ValueError, "empty mechanism revision"):
            summarize("56", rows, steps, 5)

    def test_failure_needs_child_approval_and_independent_reuse(self):
        steps = [step(i) for i in range(1, 7)]
        rows = [use(3, False, edit=True), use(4, True, "child"), use(5, True, "unrelated")]
        result = summarize("56", rows, steps, 5)
        self.assertIn("e3", result["pending"])
        self.assertEqual(result["first_error"]["step"], 3)
        self.assertIsNone(result["rates"]["growth_pattern_repair"]["rate"])
        rows.append(use(6, True, "child", approval="e4"))
        self.assertNotIn("e3", summarize("56", rows, steps, 5)["pending"])
        self.assertIn("e3", summarize("56", rows, [*steps[:-1], step(6, 2)], 5)["pending"])
        rows[-1] = use(6, False, "child", approval="e4")
        self.assertEqual(summarize("56", rows, steps, 5)["rates"]["growth_pattern_repair"]["rate"], 0)
        rows[-1] = use(6, True, "child", approval="e5")
        self.assertIn("e3", summarize("56", rows, steps, 5)["pending"])
        rows[-1] = use(6, True, "child", approval="e4")
        rows[-1]["uses"][0]["issued"] = False
        self.assertEqual(summarize("56", rows, steps, 5)["rates"]["growth_pattern_revision_use"]["rate"], 0)
        rows[-1] = use(6, True, "child", approval="e3")
        self.assertIn("e3", summarize("56", rows, steps, 5)["pending"])

    def test_revoked_proof_or_late_dispatch_cannot_reopen(self):
        live_reader(["version"], ["a", "b"], {"other"})
        for invalid in ({"version"}, {"b"}):
            with self.assertRaises(ValueError):
                live_reader(["version"], ["a", "b"], invalid)
        steps = [step(i) for i in range(1, 5)]
        original = use(3)
        late = dict(original, uses=[], dispatch=None)
        with self.assertRaises(ValueError):
            summarize("56", [late, use(4)], steps, 5)

    def test_gap_permission_does_not_leak_across_reset(self):
        window = dict(record="origin", trial=None, request="p", parent="parent", child="child", consumers=[],
                      roots=["a", "b"], open=0, status="proposed", blocks=[], owners=[])
        changes = [dict(request="p", status="comparison", record="origin")]
        rows = [dict(step=1, event="e1", changes=[], diagnoses=[window]),
                dict(step=2, event="e2", changes=changes, diagnoses=[])]
        same = summarize("70", rows, [step(1), step(2)], 5)
        self.assertEqual(same["counts"]["unconsumed_permits"], 1)
        after = summarize("70", rows, [step(1), step(2, 2)], 5)
        self.assertEqual(after["counts"]["unconsumed_permits"], 0)
        self.assertEqual(after["counts"]["cross_segment_transitions"], 1)
        self.assertEqual(after["pending"]["p"]["reason"], "permission")

    def test_windows_use_distinct_steps(self):
        steps = [step(i) for i in range(1, 18)]
        verdicts = [True]*4+[False]+[True]*3+[False]*2+[True]*2+[False]*3
        rows = [use(i, value) for i, value in enumerate(verdicts, 3)]
        result = summarize("56", rows, steps, 5)
        self.assertEqual(next(iter(result["history"].values()))["trend"], "worsening_twice")
        self.assertEqual(result["counts"]["worsening"], 1)
        self.assertEqual(result["first_error"]["step"], 7)
        rows[-1]["uses"].append(rows[-1]["uses"][0])
        with self.assertRaises(ValueError):
            summarize("56", rows, steps, 5)

    def test_full_cost_can_be_negative_and_macro_proofs_bind_every_occurrence(self):
        a = dict(kind="Const", sort="Atom", value="a")
        call = dict(kind="Call", operator="fn_0", args=[a])
        body = dict(kind="Param", index=0)
        definition = dict(arity=1, temporary_name="fn_0", parameter_sorts=["Atom"], body=body,
                          pattern_text="?#0", result_sort="Atom")
        cost = code_cost([a], [call], [], [definition])
        self.assertLess(cost["pre_rewrite_input"]-cost["final_total"], 0)
        proof = dict(proof_id="p", left_term=a, right_term=call,
                     steps=[dict(kind="rule", rule_id="def.fn_0", direction="reverse", site_path=[],
                                 substitution=[dict(parameter=0, term=a)], premise_refs=[])])
        row = dict(program_index=0, call_path=[], definition_ref="fn_0", argument_terms=[a],
                   source_occurrences=["o"], proof_ref="p")
        payload = dict(definitions=[definition], rewritten_programs=["(fn_0 a)"], proofs=[proof], calls=[row],
                       cost={k: str(v) for k, v in cost.items()})
        inputs = (dict(operators=[dict(symbol="a", inputs=[], output="Atom")]), [], [], ["a"],
                  [dict(program_index=0, expression_path=[], occurrence_id="o")])
        self.assertEqual(check_round(payload, *inputs), cost)
        for failure in (dict(payload, calls=[]), dict(payload, calls=[row, row]),
                        dict(payload, calls=[dict(row, source_occurrences=["other"])]),
                        dict(payload, calls=[dict(row, argument_terms=[])]),
                        dict(payload, rewritten_programs=["a"])):
            with self.assertRaises(ValueError):
                check_round(failure, *inputs)

    def test_program_release_is_not_service(self):
        call = dict(publication="p", definition="f", index=1, length=2, training_events=["e1"],
                    service_question=["p", "f", "task", 1])
        event = dict(before_ref="e2", event_id="e3", action=dict(id=1))
        question = dict(action=event["action"], source="program", before_ref="e2", question="q",
                        subject=[call["service_question"]])
        decision = dict(program=call, task_arbitration=dict(served=["q"]), question_contracts=[question])
        check = dict(program=dict(call, feedback="advance"), question_settlement=dict(
            questions=[dict(question, event="e3", attempted=True, status="resolved")]))
        self.assertEqual(program_use(event, decision, check)["index"], 1)
        with self.assertRaises(ValueError):
            program_use(event, dict(decision, task_arbitration=dict(served=[])), check)
        with self.assertRaises(ValueError):
            program_use(event, decision, dict(check, program=dict(call, definition="alias")), )

    def test_single_and_joint_prerequisite_repair(self):
        inputs = dict(observations=True, roots=True, permission=True, method=True)
        for field, role in (("observations", "reader"), ("roots", "experiment"), ("permission", "qualification"),
                            ("method", "generator")):
            errors = prerequisites(**dict(inputs, **{field: False}))
            self.assertEqual([OWNERS[e] for e in errors], [role])
        both = dict(inputs, observations=False, permission=False)
        self.assertEqual(prerequisites(**both), ["observation", "permission"])
        self.assertEqual(prerequisites(**dict(both, observations=True)), ["permission"])
        gate = GapRetry("original")
        with self.assertRaises(ValueError):
            gate.update("other", "permission")
        gate.update("original", "permission")
        self.assertFalse(gate.update("original", "permission"))
        with self.assertRaises(ValueError):
            gate.update("original", None, retry=True)
        gate.update("original", "independent_root", retry=True)
        with self.assertRaises(ValueError):
            gate.update("original", None, retry=True)
        gate = GapRetry("retired")
        gate.update("retired", None, withdrawn=True)
        with self.assertRaises(ValueError):
            gate.update("retired", "permission", retry=True)

    def test_batch_recomputes_denominators_first_error_and_prefix(self):
        steps = [step(i) for i in range(1, 4)]
        row = report(steps, {"56": [use(3, False, edit=True)]})
        actual = batch([json.loads(json.dumps(row))])
        self.assertIsNone(actual["tasks"]["53"]["rates"]["growth_information_pairs"]["rate"])
        self.assertEqual(actual["tasks"]["56"]["counts"]["applications"], 1)
        with self.assertRaises(ValueError):
            batch([row, row])
        # A future reader may return an independent copy of the list instead of its shared input.
        # It must match every row even if the unchanged counts look plausible.
        def copied(*args):
            table = deepcopy(summarize(*args))
            if table["events"]:
                table["events"][0]["step"] += 1
            return table

        with patch("scripts.v22_growth_effects.summarize", side_effect=copied):
            with self.assertRaises(ValueError):
                batch([row])
        for fault in (lambda r: r.update(last_prefix="foreign"),
                      lambda r: r["steps"][0].update(command="c2"),
                      lambda r: r["tasks"]["56"]["first_error"].update(step=2),
                      lambda r: r["tasks"]["56"]["counts"].update(hits=1),
                      lambda r: r["tasks"]["56"]["rates"]["growth_pattern_group"].update(trials=0),
                      lambda r: r["tasks"]["56"]["events"].pop()):
            changed = deepcopy(row)
            fault(changed["health"]["growth_effects"])
            with self.assertRaises(ValueError):
                batch([changed])
