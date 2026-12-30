"""Counterexamples for guard issuance, deterministic execution and typed scalar reuse."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from scripts.v14_public_prefix import EFFECT_CLAIM_FIELDS
from scripts.v22_health import identity
from scripts.v22_numeric_effects import Effects, batch, summarize
from scripts.v22_numeric_guards import guard_case, rejections, signed_branch
from scripts.v22_numeric_plans import common_path, common_result, projected_result
from tests.bench.v14_policy_evidence import observable_successor


def frame(n=1, menu=(1, 2)):
    return dict(game_id="case", frame=[[[3, 0], [0, 3 if n == 2 else 0]]],
                available_actions=list(menu), state="NOT_FINISHED", levels_completed=0)


def expr(n):
    return dict(code=str(16*n+1), ports=[], guard=[])


def meaning(n):
    return dict(effect="counter", numeric=[[expr(n)]])


class NumericCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.public = Path(temp.name)
        for name in ("events", "checks", "predictions", "learning/operations"):
            (self.public / name).mkdir(parents=True)
        (self.public/"learning/session.json").write_text(json.dumps(dict(
            confirmation_source_version=2, action_object_stability_version=1)))
        self.effects = Effects(self.public, 5)
        self.ledger = SimpleNamespace(rows=[])
        self.hash = sha256()
        self.prior = self.previous = None
        self.segment = self.number = self.resets = 0
        self.reset()

    def reset(self):
        self.resets += 1
        self.segment += 1
        self.number += 1
        self.previous = f"reset{self.resets}"
        self.prior = frame()
        self.effects.check(dict(event_id=self.previous, action=dict(id=0), sequence=self.number,
                                completion="confirmed"), None, None, None, self.prior, self.ledger)

    def step(self, *, numeric=None, observed=1, script=None, menu=(1, 2), action=1, repeat=None):
        i = len(self.ledger.rows)+1
        self.number += 1
        ref, cmd = f"r{i}", f"c{i}"
        event = dict(event_id=ref, command_ref=cmd, before_ref=self.previous, sequence=self.number,
                     completion="confirmed", action=dict(id=action), response_blob=identity([i, observed]))
        decision = dict(action=event["action"], command_id=cmd, before_ref=self.previous,
                        task_arbitration=dict(remaining_actions=100-i))
        check = dict(action=event["action"], event_ref=ref, repeat_confirmation=dict(origin=repeat or ref))
        if repeat:
            decision["repeat_confirmation"] = dict(action=event["action"], before_ref=self.previous, group=repeat)
        data = frame(observed, menu)
        ticket = dict(action=event["action"], created_before_command=dict(command_id=cmd, sequence=self.number),
                      predicted_values={})
        if numeric:
            self.add_integer(event, decision, check, ticket, numeric, observed)
        if script:
            script(event, decision, check, ticket)
        raw = json.dumps(ticket).encode()
        (self.public/"predictions"/(cmd+".json")).write_bytes(raw)
        event["dispatch"] = dict(prediction_sha256=sha256(raw).hexdigest(), decision_sha256=identity(decision))
        self.ledger.rows.append(dict(event=ref, step=i, command=cmd, segment=self.segment, before=self.previous,
                                     action=[action, -1, -1], decision=identity(decision), boundary="continuous"))
        self.hash.update(bytes.fromhex(identity(decision)))
        self.effects.check(event, decision, check, self.prior, data, self.ledger)
        self.previous, self.prior = ref, data

    def add_integer(self, e, d, c, ticket, spec, observed):
        n, source, aliases = spec
        v, template = "version"+str(n), [[0, 0, 3]]
        inst = identity(["all-visible-component-count", template])
        channel = "count-"+inst
        scope = identity([v, 1, channel])
        prior = 2 if self.prior["frame"][-1][1][1] else 1
        slots = {"component-count/color/3": prior, "component-count/color/0": prior}
        features = dict(slots, command=1, value=prior, **{"role-members": prior})
        binding = dict(family="count", unit="discrete-component", instance=inst, before=prior, capacity=None,
                       state=dict(slots=slots, features=features), meters=[],
                       source=dict(visibility=[], template=template, exclusions=[], include_displays=True))
        ticket["predicted_values"]["numeric-scope-"+scope] = binding
        d["effect_declarations"], c["effect_query_checks"] = [], []
        for i in aliases:
            query = "q"+str(i)
            claim = dict(definition=query, definition_version=v, semantic_digest=identity(meaning(n)),
                         port=1, window="final", phase=-1, channel=channel, context="original", qualification=query,
                         expression=expr(n), value=n, holds=True, semantics="sufficient", guard="proven",
                         before_ref=e["before_ref"], action=e["action"], reads=[source], definition_reads=[],
                         numeric_scope=scope, query_ref=query)
            ticket["predicted_values"]["claim-"+query] = {k: claim[k] for k in EFFECT_CLAIM_FIELDS}
            d["effect_declarations"].append(claim)
            status = "supported" if n == observed else "refuted"
            verdict = {k: claim[k] for k in ("query_ref", "channel", "context", "phase", "window",
                       "definition_version", "semantic_digest", "definition", "qualification")}
            c["effect_query_checks"].append(dict(verdict, observable=True, event=e["event_id"], actual=observed,
                agreement=status, applicability="applicable", status=status, raw_value=observed))

    def report(self):
        summary = dict(actions=len(self.ledger.rows), resets=self.resets, game="case", last_prefix="p",
                       commitments=self.hash.hexdigest())
        result = self.effects.finish(summary)
        self.assertEqual(json.loads(json.dumps(result)), result)
        row = dict(game="case", receipts=summary, health=dict(numeric_effects=result))
        verified = batch([row])
        for task, info in result["tasks"].items():
            self.assertEqual(info["counts"], verified["tasks"][task]["counts"])
        return result["tasks"], row

    def test_empty_population_and_wrong_attempt(self):
        self.step()
        tasks, row = self.report()
        for table in tasks.values():
            self.assertTrue(all(r["rate"] is None for r in table["rates"].values()))
        with self.assertRaises(ValueError):
            batch([row, row])
        for key in ("commitments", "last_prefix", "game"):
            bad = deepcopy(row)
            bad["receipts"][key] = "foreign"
            with self.assertRaises(ValueError):
                batch([bad])

    def test_signed_aliases_collapse_and_training_replay_stays_out(self):
        self.step()
        self.step(numeric=(1, "r1", [2, 1]), repeat="r1")
        self.step(numeric=(1, "r1", [1, 2]))
        self.step(numeric=(1, "r1", [2, 1]), repeat="r3")
        tasks, row = self.report()
        result = tasks["49"]
        counts = result["counts"]
        self.assertEqual((counts["expressions"], counts["declarations"], counts["overlap"]), (3, 6, 1))
        self.assertEqual(counts["repeated_group"], 1)
        self.assertEqual(result["rates"]["numeric_integer_first"], dict(hits=1, trials=1, rate=1.0))
        self.assertEqual(result["events"][1]["query_digest"], result["events"][2]["query_digest"])
        for mode in ("repeated", "population", "origin", "missing", "first", "step"):
            bad = deepcopy(row)
            table = bad["health"]["numeric_effects"]["tasks"]["49"]
            if mode == "repeated":
                table["events"].append(table["events"][-1])
            elif mode == "population":
                table["counts"]["first_compared"] += 1
            elif mode == "origin":
                table["events"][0]["event"] = "foreign"
            elif mode == "missing":
                table["events"].pop()
            elif mode == "step":
                table["events"][0]["step"] = 0
            else:
                table["first_error"] = dict(step=1)
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                batch([bad])

    def test_scalar_wrong_unit_after_only_and_query_reassignment(self):
        def change(e, d, c, t):
            query = d["effect_declarations"][0]
            values = t["predicted_values"]
            if mode == "unit":
                values["numeric-scope-"+query["numeric_scope"]]["unit"] = "seconds"
            elif mode == "time":
                query["phase"] = 0
            elif mode == "future":
                query["reads"] = [e["event_id"]]
            elif mode == "operand":
                query["expression"].update(code="0", ports=["after"])
            elif mode == "claim":
                values["claim-q1"]["value"] = 2
            elif mode == "raw":
                c["effect_query_checks"][0]["raw_value"] = 2
            else:
                c["effect_query_checks"][0]["query_ref"] = "foreign"
        for mode in ("unit", "time", "future", "operand", "claim", "raw", "reader"):
            with self.subTest(mode=mode):
                self.setUp()
                self.step()
                with self.assertRaises(ValueError):
                    self.step(numeric=(1, "r1", [1]), script=change)

    @staticmethod
    def exclude(e, d, c, ticket):
        first = d["effect_declarations"][0]
        first.update(guard="disproven", semantics="total", holds=False)
        ticket["predicted_values"]["claim-q1"] = {k: first[k] for k in EFFECT_CLAIM_FIELDS}
        c["effect_query_checks"][0].update(status="refuted", agreement="refuted", raw_effect=True,
                                           applicability="inapplicable")
        c["revisions"] = [dict(parent_meaning=meaning(1), replacement_meaning=meaning(2),
            parent_semantics=identity(meaning(1)), replacement_semantics=identity(meaning(2)),
            event_ref=e["event_id"], withdrawn="version1", replacement="version2",
            refuted_queries=["q1"], domain_continuous=True)]

    def test_excluded_value_was_observed_without_a_positive_forecast(self):
        self.step()
        self.step(numeric=(1, "r1", [1]), script=self.exclude)
        table = self.report()[0]["49"]
        self.assertEqual(table["counts"]["refuted_exclusions"], 1)
        self.assertEqual(table["counts"]["withdrawals"], 0)
        self.assertEqual(table["counts"].get("compared", 0), 0)
        self.assertIsNone(table["rates"]["numeric_integer_reuse"]["rate"])
        self.assertNotIn("withdrawal", table["events"][0])

    def test_both_polarities_on_one_value_preserve_individual_outcomes(self):
        self.step()
        self.step(numeric=(1, "r1", [1, 2]), script=self.exclude)
        table = self.report()[0]["49"]
        self.assertEqual(table["events"][0]["votes"], {"confirmed": 1, "exclusion_refuted": 1})
        self.assertEqual((table["counts"]["exact"], table["counts"]["compared"]), (1, 1))

    def test_distinct_value_supports_exclusion_only(self):
        def different(e, d, c, t):
            self.exclude(e, d, c, t)
            c["effect_query_checks"][0].update(status="supported", agreement="supported", raw_effect=False)
            c["revisions"] = []
        self.step()
        self.step(numeric=(1, "r1", [1]), observed=2, script=different)
        table = self.report()[0]["49"]
        self.assertEqual(table["counts"]["supported_exclusions"], 1)
        self.assertEqual(table["counts"].get("compared", 0), 0)
        self.assertIsNone(table["rates"]["numeric_integer_reuse"]["rate"])

    def test_exclusion_cannot_hide_refutation_by_changing_agreement(self):
        def tamper(e, d, c, t):
            self.exclude(e, d, c, t)
            c["effect_query_checks"][0].update(status="supported", agreement="supported")
            c["revisions"] = []
        self.step()
        # q0 sorts before q1 and is checked by the frame comparator.
        # The other polarity on q1 still needs its own verdict check.
        with self.assertRaisesRegex(ValueError, "negative guard"):
            self.step(numeric=(1, "r1", [1, 0]), script=tamper)

    def test_forged_negative_evidence_cannot_pay_an_exclusion(self):
        def tamper(e, d, c, t):
            self.exclude(e, d, c, t)
            c["effect_query_checks"][0].update(raw_effect=False)
        self.step()
        with self.assertRaisesRegex(ValueError, "negative guard"):
            self.step(numeric=(1, "r1", [1]), script=tamper)

    def test_counterexample_replacement_fresh_check_then_independent_reuse(self):
        def revise(e, d, c, t):
            c["revisions"] = [dict(parent_meaning=meaning(1), replacement_meaning=meaning(2),
                parent_semantics=identity(meaning(1)), replacement_semantics=identity(meaning(2)),
                event_ref=e["event_id"], withdrawn="version1", replacement="version2",
                refuted_queries=["q1"], domain_continuous=True)]
        self.step()
        self.step(numeric=(1, "r1", [1]), observed=2, script=revise)
        self.step(numeric=(2, "r2", [1]), observed=2)
        self.step(numeric=(2, "r2", [1]), observed=2)
        self.step(numeric=(2, "r2", [1]), observed=1)
        self.reset()
        self.step()
        self.step(numeric=(2, "r6", [1]), observed=2)
        tasks, _ = self.report()
        table = tasks["49"]
        self.assertEqual(table["first_error"]["step"], 2)
        self.assertEqual(table["rates"]["numeric_integer_reuse"], dict(hits=1, trials=2, rate=0.5))
        self.assertEqual([r["revision"]["state"] for r in table["events"] if "revision" in r],
                         ["independent_check", "reused", "reopened"])
        self.assertNotIn("revision", table["events"][-1])

    def test_window_is_grouped_by_step_and_version(self):
        self.step()
        for n in (1, 2, 3):
            for i in range(5):
                self.step(numeric=(1, "r1", [1, 2]), observed=2 if i < n else 1)
        tasks, _ = self.report()
        history, = tasks["49"]["histories"].values()
        self.assertEqual((history["trials"], history["trend"]), (15, "worsening_twice"))

    def test_arithmetic_without_a_frozen_reader_has_no_observed_value(self):
        def lookup(e, d, c, t):
            call = dict(action=[1, -1, -1], code="17", ports=[], values=[], channel="count-local", version="v",
                        port=1, result="1", source=None, start_ns=1, lookup_ns=2, value_ns=3, stop_ns=4)
            d["scalar_work"] = dict(version=1, rows=[call], before=e["before_ref"], requests=1,
                                    evaluations=1, hits=0, bypassed=0)
        self.step(script=lookup)
        tasks, _ = self.report()
        self.assertEqual(tasks["49"]["counts"]["selected_calculations"], 1)
        self.assertEqual(tasks["49"]["rates"]["numeric_integer_binding"]["hits"], 0)
        self.assertEqual(tasks["49"]["rates"]["numeric_integer_first"]["trials"], 0)

    def test_projected_two_steps_and_rewritten_suffix(self):
        self.step(script=projected(1))
        tasks, _ = self.report()
        self.assertEqual(tasks["48"]["counts"]["projected_truncated"], 1)
        self.assertIsNone(tasks["48"]["rates"]["numeric_projected_completion"]["rate"])
        self.step(script=projected(2), action=2)
        tasks, _ = self.report()
        self.assertEqual(tasks["48"]["rates"]["numeric_projected_completion"]["hits"], 1)
        self.assertEqual(tasks["48"]["events"][-1]["prefix"], 2)
        self.setUp()
        self.step(script=projected(1))
        with self.assertRaises(ValueError):
            self.step(script=projected(2, altered=True), action=2)

    def test_menu_abort_and_unread_successor(self):
        self.step(script=projected(1))
        self.prior["available_actions"] = [1]
        self.step()
        tasks, _ = self.report()
        self.assertEqual(tasks["48"]["events"][-1]["reason"], "menu")
        self.assertEqual(tasks["48"]["counts"]["projected_completed"], 0)
        self.setUp()
        self.step(script=projected(1, feedback="suspended_unobserved_query"))
        tasks, _ = self.report()
        self.assertEqual(tasks["48"]["counts"]["projected_pending"], 1)
        self.assertEqual(tasks["48"]["counts"]["projected_due"], 0)

    def test_lost_menu_cannot_be_marked_supported(self):
        with self.assertRaisesRegex(ValueError, "false planning"):
            self.step(script=projected(1), menu=(1,))

    def test_same_endpoint_different_intermediate_members(self):
        plan = dict(origin="start", menu=[1, 2], path=[1], bindings=[[1, -1, -1]], steps=[
            dict(command=[1,-1,-1], writes=[], side="unknown", values=[3])], sites=[[0, 0]], members=[[[0, 0]]],
            extent=[2, 2], reference=[3, 0, 0, 0], question=dict(color=3, refs=[], start=[1], targets=[1]),
            trace=[[1]], answer=dict(status="yes"))
        slot, = common_path(plan, "start", frame())
        current = dict(**plan["steps"][0], members=plan["members"], extent=plan["extent"], sites=plan["sites"],
                       expected=plan["reference"], origin="start", positions=[1], question=plan["question"],
                       step=1, length=1)
        ctrl = dict(current=current, id="root", step=1, issued=current["command"])
        good = dict(status="compared", missed=0, projected=True, references=True, complete=True,
                    goal=True, screen=0, covered=False, outside=0, observed=[1])
        bad = dict(good, missed=1, projected=False, goal=False, screen=1, observed=[],
                   first_error=dict(i=1, p=[0, 0], observed=0, predicted=3))
        actual = dict(status="checked", id="root", before="start", command=current["command"], event="e",
                      step=1, windows=[bad, good], index=2, continuation=False, reached=True, relation="test")
        data = frame()
        data["frame"].insert(0, [[0, 0], [0, 0]])
        step = dict(event="e", before="start", action=current["command"], boundary="continuous")
        status, error, _ = common_result(slot, ctrl, actual, data, step)
        self.assertEqual((status, error["frame"]), ("failed", 1))
        self.assertEqual(projected_result(dict(target=observable_successor(data)),
                         "achieved", data, 0, True)[0], "pending")


def projected(index, *, altered=False, feedback=None):
    def add(e, d, c, ticket):
        steps = []
        for j in range(index, 3):
            successor = observable_successor(frame())
            label = identity(successor)
            successor.update(level=0, next_action=dict(id=2 if j == 1 else 1), prepares=j == 2)
            steps.append(dict(action=[j,-1,-1], before=j, after=j+1, rank=3-j, next_belief=[j+1],
                              belief=[j], next_command=[2,-1,-1] if j == 1 else None,
                              label=label, successor=successor, expected={"value": 2 if altered else 1}))
        plan = dict(previous=None if index == 1 else "r1", root_command="c1", rank=3-index)
        d["policy"] = dict(operation="regress_public_goal", steps=steps, goal_plan=plan, projected_state=index,
                           projected_steps_sha256=identity(steps), goal=dict(goal_action=dict(id=1)))
        c["policy"] = dict(d["policy"], feedback=feedback or ("supported" if index == 1 else "achieved"))
    return add


class GuardTests(unittest.TestCase):
    def test_rejected_source_is_not_an_approved_guard(self):
        with TemporaryDirectory() as tmp:
            public = Path(tmp)
            folder = public/"learning/operations"
            folder.mkdir(parents=True)
            (public/"events").mkdir()
            (public/"checks").mkdir()
            sequence = {}
            for i in range(1, 5):
                ref, cmd = f"r{i}", f"c{i}"
                sequence[ref] = i
                event = dict(event_id=ref, before_ref=f"r{i-1}", completion="confirmed",
                             action=dict(id=1), command_ref=cmd)
                (public/"events"/(ref+".json")).write_text(json.dumps(event))
                check = dict(event_ref=ref, coverage=dict(confirmation_group=ref, action=dict(id=1),
                                                          before=f"r{i-1}"))
                (public/"checks"/(cmd+".json")).write_text(json.dumps(check))
            rows = [dict(event=f"r{i}", steps=[f"r{i+1}"], at=0, positive=i == 1, edges=[], controls=[],
                         outcomes=[], reads=[f"r{i}", f"r{i+1}"]) for i in (1, 3)]
            part = dict(version=1, snapshot="r4", rows=rows, roots={k: k for k in sequence}, components=[1, 2],
                        status="insufficient_groups", training=[], held=[], missing=[])
            record = dict(family="policy_sources", operation=part["status"], cutoff="r4", body=dict(partition=part))
            raw = json.dumps(record).encode()
            path = folder/(sha256(raw).hexdigest()+".json")
            path.write_bytes(raw)
            cutoff, row = next(rejections(public, sequence, False))
            self.assertEqual(cutoff, "r4")
            self.assertFalse(row["eligible"])
            path.write_bytes(raw+b" ")
            with self.assertRaisesRegex(ValueError, "foreign guard"):
                list(rejections(public, sequence, False))

    def test_unnecessary_history_empty_guard_and_ambiguous_positive_result(self):
        rows = [dict(steps=[f"r{i}"], positive=i<3, at=0) for i in range(1, 5)]
        part = dict(rows=rows, status="separate", snapshot="r1", held=[2,4], training=[1,3], missing=[])
        proof = dict(partition=part, initial=dict(status="determined"), history=None,
                     rewrite=dict(status="verified"), held_assessment=dict(status="verified", outcomes=["matched"]*2))
        body = dict(determinacy=proof, atoms=dict(a1=dict(kind="available_action", value=1)))
        good = guard_case(body, "test", "verified")
        self.assertFalse(good["history"])
        for changed in (dict(body, atoms={}), dict(body, determinacy=dict(proof, history=dict(domain=[1]))),
                        dict(body, determinacy=dict(proof, rewrite=dict(status="pending")))):
            with self.assertRaises(ValueError):
                guard_case(changed, "test", "verified")
        rows = [dict(good, step=1, event="r1"), dict(kind="branch", step=2, event="r2", problem="same",
                     version=good["version"], partition=good["partition"], status="refuted", changed=True)]
        steps = [dict(event=f"r{i}", segment=1, action=[1,-1,-1], group=f"r{i}") for i in (1, 2)]
        metrics = summarize("47", rows, steps, [], 5)
        self.assertEqual(metrics["counts"]["permitted_failed"], 1)
        self.assertIsNone(metrics["rates"]["numeric_guard_false_refusal"]["rate"])
        rows[0]["status"] = "synthesis_pending"
        with self.assertRaisesRegex(ValueError, "unverified branch"):
            summarize("47", rows, steps, [], 5)

    def test_payment_and_refutation_are_bound_to_the_selected_definition(self):
        cmd = dict(id=1)
        event = dict(event_id="r5", action=cmd)
        d = dict(relation_policy=dict(definition="d", publication="p", branches=[], training=["r2"],
                 available_after="r3", baseline_action=cmd, changed_action=False),
                 public_relation_task=dict(action=cmd, obligation=dict(wait=True)))
        verdict = dict(event="r5", definition="d", result="withdrawn", branches=[],
                       claim_scope=dict(event="r5", action=cmd, claim="refuted", definition="d"))
        check = dict(relation_policy_feedback=verdict)
        self.assertEqual(signed_branch(d, check, event, frame(), frame(2))["result"], "withdrawn")
        for changed in (None, dict(verdict, definition="other"), dict(verdict, result="continue")):
            with self.assertRaises(ValueError):
                signed_branch(d, dict(relation_policy_feedback=changed), event, frame(), frame(2))


class CommonPlanTests(unittest.TestCase):
    @staticmethod
    def example(unique=False, reached=False, issued=True):
        sites = [[0, 0], [1, 0], [0, 1]]
        move = [2, 3, 1]
        members = [[p] for p in sites]
        command = [1, -1, -1]
        question = dict(color=3, refs=[], start=[1], targets=[2])
        blocks = ([dict(sources=[i], targets=[j]) for i, j in enumerate(move, 1)] if unique else
                  [dict(sources=[1, 2], targets=[2, 3]), dict(sources=[3], targets=[1])])
        rule = dict(sites=sites, members=members, move=move, alternatives="1" if unique else "2", blocks=blocks,
                    command=command, sources=["a"])
        answer = (dict(status="yes", work=3, yes="1", no="0", remaining="0") if unique else
                  dict(status="conflict", work=5, yes="1", no="1", remaining="0"))
        guarantee = (dict(status="unanimous", reason="unique_binding", work=0) if unique else
                     dict(status="conflict", reason="terminal_disagreement", work=0))
        row = dict(command=command, writes=[[0, 0, 3, 0], [1, 0, 0, 3]], side="unknown",
                   values=[0, 3, 0], source=[3, 1, 2])
        plan = dict(origin="start", menu=[1, 2], path=[1], bindings=[command], steps=[row], sites=sites, id="root",
                    extent=[2, 2], reference=[3, 0, 0, 0], question=question, members=members, projection=dict(fields=[]),
                    trace=[[2]], answer=answer, purpose=dict(guarantee=guarantee), rules=[rule], moves=[move],
                    sources=["a", "start"])
        current = dict(**row, members=members, extent=plan["extent"], sites=sites, expected=[0, 0, 3, 0],
                       origin="start", positions=[2], question=question, step=1, length=1)
        report = dict(status="offered", search=dict(status="reached", paths=[[1]]), question=question,
                      answer=answer, projection=plan["projection"])
        proof = dict(paths=[[1]], moves=[move], bindings=[command], initial=[1], targets=[2])
        backend = dict(input=dict(proof=proof), result=dict(selected=1, traces=[[[2]]]))
        ctrl = dict(current=current, id="root", step=1, command=command, issued=command, purpose="reach",
                    reports=[deepcopy(report)], status="offered", adopted=issued, backend=deepcopy(backend),
                    before="start", sources=["a", "start"], plan=plan)
        detail = dict(status="compared", missed=0, projected=True, references=True, complete=True, goal=True,
                      screen=0, covered=False, outside=0, observed=[2])
        data = frame()
        if reached:
            data["frame"] = [[[0, 3], [0, 0]]]
        else:
            detail.update(missed=2, projected=False, goal=False, screen=2, observed=[1],
                          first_error=dict(i=1, p=[0, 0], observed=3, predicted=0))
        actual = dict(status="checked", id="root", before="start", command=command, event="e",
                      step=1, windows=[detail], index=1, continuation=False, reached=reached,
                      relation="reached_without_progress" if reached else "member_counterexample")
        if not issued:
            actual = dict(status="not_dispatched")
        step = dict(step=1, segment=1, level=0, event="e", before="start", action=command, boundary="continuous",
                    group="e")
        return step, ctrl, actual, data

    @staticmethod
    def run_plan(step, ctrl, actual, data):
        from scripts.v22_numeric_plans import Plans
        decision = dict(task_arbitration=dict(remaining_actions=3), adjacent_effect=dict(version=4, control=ctrl))
        check = dict(adjacent_effect=dict(control=actual))
        row, = Plans(None).inspect(step, {}, decision, check, frame(), data, {})
        row.update(step=1, event="e")
        return row, summarize("48", [row], [step], [], 5)

    def test_real_continuation_after_screen_error_does_not_repair_the_prefix(self):
        from scripts.v22_numeric_plans import Plans
        from scripts.v22_health import identity
        controller = Plans(None)
        steps = [dict(step=i, event=f"e{i}", action=[1,-1,-1], group=f"e{i}", segment=1, level=0)
                 for i in range(1,5)]
        path = [dict(command=s["action"],proof=identity([i,s["event"]])) for i,s in enumerate(steps)]
        cursor = controller._open("common","r","q",steps[0],path,4)
        rows = []
        for i, outcome in enumerate(["failed","failed","continued","completed"]):
            if i:
                cursor = controller.active.pop("common")
            err = dict(frame=1,reason="screen",pixels=1) if outcome=="failed" else None
            item = controller._result(cursor,outcome,issued=True,error=err,evidence="receipt",
                                      continue_failed=bool(err))
            rows.append(dict(item,step=i+1,event=steps[i]["event"]))
        table = summarize("48", rows, steps, [], 5)
        self.assertEqual((rows[-1]["legal_prefix"],rows[-1]["prefix"]), (4,0))
        self.assertEqual(table["first_error"]["step"],1)
        counts = table["counts"]
        self.assertEqual((counts["common_compared"],counts["common_due"],counts["common_completed"]), (4,1,0))
        self.assertEqual(counts["common_after_failure"],3)
        for i, change in [(0,dict(continue_failed=False)),(1,dict(first_failure=None)),(3,dict(prefix=1))]:
            altered = [dict(r) for r in rows]
            altered[i].update(change)
            with self.assertRaises(ValueError):
                summarize("48", altered, steps, [], 5)
        with self.assertRaises(ValueError):
            controller._result(cursor,"failed",issued=True,error=err,continue_failed=True)

    def test_conditional_failure_keeps_original_counterexample(self):
        source = self.example()
        row, table = self.run_plan(*source)
        self.assertEqual(row["condition"]["answer"]["no"], "1")
        self.assertEqual(row["error"], dict(frame=1, reason="member", i=1, p=[0, 0], observed=3, predicted=0))
        self.assertEqual((row["prefix"], row["legal_prefix"]), (0, 1))
        self.assertEqual(table["counts"]["conditional_common_failed"], 1)
        self.assertEqual(table["counts"]["common_due"], 0)
        self.assertEqual(table["status"], "unverified")
        row.pop("condition")
        with self.assertRaises(ValueError):
            summarize("48", [row], [source[0]], [], 5)

    def test_conditional_success_and_unissued_do_not_pay_for_a_deterministic_plan(self):
        _, table = self.run_plan(*self.example(reached=True))
        self.assertEqual(table["counts"]["conditional_common_completed"], 1)
        self.assertIsNone(table["rates"]["numeric_common_completion"]["rate"])
        self.assertIsNone(table["control_gain"])
        _, table = self.run_plan(*self.example(issued=False))
        self.assertEqual(table["counts"]["conditional_common_unissued"], 1)
        self.assertEqual(table["counts"]["conditional_common_dispatched"], 0)
        row, table = self.run_plan(*self.example(unique=True, reached=True))
        self.assertNotIn("condition", row)
        self.assertEqual(table["rates"]["numeric_common_completion"]["rate"], 1)
        source = self.example(unique=True, reached=True)
        ctrl = source[1]
        ctrl["reports"][0]["projection"]["fields"] = [1]
        ctrl["plan"]["projection"]["fields"] = [1]
        ctrl["plan"]["purpose"]["guarantee"] = dict(status="conditional", reason="dependent_read", work=0)
        _, table = self.run_plan(*source)
        self.assertEqual(table["counts"]["common_due"], 0)

    def test_answer_is_independently_rebuilt_including_unissued_candidates(self):
        for change in (lambda c: c["plan"].update(menu=[1]), lambda c: c["plan"].update(origin="later"),
                       lambda c: c["plan"]["answer"].update(no="0", status="yes"),
                       lambda c: c["plan"].update(sources=["start"]),
                       lambda c: c["plan"]["rules"][0].update(move=[]),
                       lambda c: c["plan"]["rules"][0].update(alternatives="1"),
                       lambda c: c["plan"]["steps"][0].update(values=[3, 0, 0]),
                       lambda c: c["plan"]["steps"][0].update(source=[1, 2, 3]),
                       lambda c: c["plan"]["rules"][0]["blocks"][0].update(targets=[2, 1]),
                       lambda c: c["plan"]["purpose"]["guarantee"].update(status="unanimous"),
                       lambda c: c["reports"][0]["answer"].update(remaining="1"),
                       lambda c: c["backend"]["result"].update(traces=[[[1]]]),
                       lambda c: c["plan"].pop("purpose"),
                       lambda c: c["plan"]["reference"].__setitem__(0, 2)):
            source = self.example(issued=False)
            change(source[1])
            with self.assertRaises(ValueError):
                self.run_plan(*source)
        # Changing both copies of a claim still cannot change the matching count.
        for status, yes, no in (("yes", "2", "0"), ("conflict", "2", "1"), ("other", "1", "1")):
            source = self.example()
            ctrl = source[1]
            for item in (ctrl["reports"][0], ctrl["plan"]):
                item["answer"].update(status=status, yes=yes, no=no)
            with self.assertRaisesRegex(ValueError, "terminal answer"):
                self.run_plan(*source)
        source = self.example()
        source[2]["windows"][0]["first_error"]["observed"] = 0
        with self.assertRaisesRegex(ValueError, "first plan mismatch"):
            self.run_plan(*source)

    def test_one_terminal_answer_can_have_two_incompatible_prefixes(self):
        from scripts.v22_numeric_bindings import binding_scope, count_answers
        plan = self.example()[1]["plan"]
        rule = plan["rules"][0]
        other = deepcopy(rule)
        other.update(command=[2, -1, -1], move=[3, 2, 1], alternatives="1",
                     blocks=[dict(sources=[i], targets=[4-i]) for i in (1, 2, 3)])
        rule.update(move=[2, 1, 3], blocks=[dict(sources=[1, 2], targets=[1, 2]), dict(sources=[3], targets=[3])])
        path, trace = [1, 1, 2], [[2], [1], [3]]
        plan.update(bindings=[rule["command"], other["command"]], moves=[rule["move"], other["move"]],
                    rules=[rule, other], path=path, trace=trace)
        question = plan["question"]
        question["targets"] = [3]
        domains = {1:{1:(1, 2), 2:(1, 2), 3:(3,)}, 2:{1:(3,), 2:(2,), 3:(1,)}}
        answer = count_answers(path, question, domains, 2)
        self.assertEqual(answer, dict(status="yes", yes="2", no="0", remaining="0", work=13))
        early = count_answers(path, question, domains, 2, trace)
        self.assertEqual(early, dict(status="conflict", yes="1", no="1", remaining="0", work=8))
        plan.update(answer=answer, purpose=dict(guarantee=dict(early, reason="all_prefixes")))
        self.assertEqual(binding_scope(plan)["guarantee"]["status"], "conflict")
        rule.update(move=[])
        rule["blocks"][0]["targets"] = [2, 1]
        with self.assertRaisesRegex(ValueError, "example without unanimous"):
            binding_scope(plan)
        self.assertEqual(count_answers(path, question, domains, 2, limit=3),
                         dict(status="pending", yes="0", no="0", remaining="2", work=3))
        # One generator stack per occupied address, without Python recursion.
        self.assertEqual(count_answers([2]*1501, question, domains, 2)["yes"], "2")
        rule.update(move=[2, 1, 3])
        plan.update(path=[1]*4096+[2], trace=[[2], [1]]*2048+[[3]],
                    answer=dict(status="pending", work=0, yes="0", no="0", remaining="2"),
                    purpose=dict(guarantee=dict(status="pending", reason="terminal_disagreement", work=0)))
        self.assertEqual(binding_scope(plan)["guarantee"]["status"], "pending")
