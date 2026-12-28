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
