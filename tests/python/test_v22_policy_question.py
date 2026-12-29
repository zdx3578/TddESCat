"""A relation claim and a co-served question have separate evidence."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_unbound_policy


class PolicyQuestion(unittest.TestCase):
    def test_only_pending_when_no_individual_reading(self):
        action = {"id": 3}
        purpose = dict(kind="distinguish_relation")
        offer = dict(question="other", reason="execute_relation_policy", source="relation_policy",
                     action=action, subject=dict(definition="original", purpose=purpose))
        contract = dict(offer, before_ref="before", queries=[], model=None)
        decision = dict(relation_policy=dict(definition="original", purpose=purpose),
                        task_arbitration=dict(candidates=[dict(offer, ready=True)], served=["winner", "other"]))
        scope = dict(event="after", action=action, definition="original", claim="established")
        check = dict(relation_policy_feedback=dict(event="after", definition="original", claim_scope=scope))
        event = dict(action=action, completion="confirmed", before_ref="before", event_id="after")
        prediction = dict(predicted_values={"question-other": deepcopy(contract)})
        args = [contract, decision, check, event, prediction]
        self.assertEqual(checked_unbound_policy(*args), ("pending", "needs_observation"))
        for row, chain, field, value in [
            (0, [], "model", "other"), (0, [], "queries", ["bound"]),
            (1, ["task_arbitration"], "served", ["winner"]),
            (1, ["task_arbitration", "candidates", 0], "ready", False),
            (1, ["relation_policy"], "definition", "swapped"),
            (2, ["relation_policy_feedback", "claim_scope"], "action", {"id": 4}),
            (2, ["relation_policy_feedback"], "event", "before"),
            (3, [], "completion", "unconfirmed"),
            (4, ["predicted_values", "question-other"], "before_ref", "later")]:
            trial = deepcopy(args)
            target = trial[row]
            for key in chain:
                target = target[key]
            target[field] = value
            with self.assertRaises(ValueError):
                checked_unbound_policy(*trial)



class PendingProgramPort(unittest.TestCase):
    @staticmethod
    def example():
        from scripts.v14_public_validation import semantic_digest as digest

        earlier = dict(id=6, x=2, y=1)
        service = ["publication", "library", None, 1, None]
        first = dict(event_id="issued", sequence=3, action=earlier, before_ref="seed", completion="confirmed")
        issued = dict(definition="library", publication="publication", service_question=service, index=1, length=2,
                      ordinary_action=dict(id=3), training_events=["seed"])
        task = dict(question="shared", subject=[service, None], source="program", before_ref="seed", action=earlier)
        one = dict(action=earlier, program=issued, question_contracts=[task],
                   task_arbitration=dict(choice=dict(question="other"), served=["other", "shared"]))
        paid = dict(task, event="issued", attempted=True, status="resolved")
        result = dict(event_ref="issued", program=dict(issued, feedback="advance"),
                      question_settlement=dict(questions=[paid]))
        origin = digest(["publication", "library", "issued"])
        goal = digest(["library", origin, 2, "required_port_binding"])
        subject = [goal, "observe_program_binding", [6, 2, 3]]
        question = digest(["public_goal", subject])
        action = dict(id=6, x=2, y=3)
        offer = dict(question=question, source="public_goal", reason="observe_program_binding",
                     subject=subject, action=action)
        contract = dict(offer, before_ref="before", queries=[], model=None)
        entry = dict(event_id="paid", sequence=5, before_ref="before", action=action, completion="confirmed")
        reads = ["seed", "issued"]
        policy = dict(operation="observe_program_binding", observes_selection=False, status="experimental",
                      publication="publication", program="library", origin=origin, step=2, event_reads=reads,
                      goal=dict(relation="required_program_binding", definition=goal), definitions=["d0", "d1"])
        claims, judgments = [], []
        for i in range(2):
            identity = dict(query_ref=f"q{i}", channel="x", definition=f"d{i}", definition_version="v", context="c",
                            qualification="k", semantic_digest="s")
            claims.append(dict(identity, before_ref="before", action=action, reads=reads, holds=True, value=i))
            judgments.append(dict(identity, event="paid", status="supported" if i else "refuted"))
        decision = dict(before_ref="before", action=action, policy=policy, effect_declarations=claims,
                        task_arbitration=dict(choice=dict(offer, control=False, contrast=True), served=[question]))
        note = dict(event="paid", action=action, judgments=deepcopy(judgments), selections=[])
        check = dict(event_ref="paid", policy=dict(deepcopy(policy), observation_receipt=note),
                     effect_query_checks=judgments)
        prediction = dict(event_reads=list(reads), predicted_values={"question-"+question: deepcopy(contract)})
        return contract, decision, check, prediction, entry, dict(seed=dict(event_id="seed", sequence=1), issued=first), one, result

    @staticmethod
    def read(args):
        from scripts.v21_revisit_proofs import pending_program_port
        events, before, check = args[5:]
        return pending_program_port(*args[:5], lambda ref: (events[ref], None), lambda ref: before, lambda ref: check)

    def test_secondary_program_execution_cannot_confirm_a_later_role(self):
        args = self.example()
        self.assertEqual(self.read(args), ("pending", "needs_observation"))
        args[1]["policy"]["command_role_query"] = {"scope": "other"}
        self.assertIsNone(self.read(args))
        args = self.example()
        args[0]["queries"] = ["other"]
        self.assertIsNone(self.read(args))

    def test_cross_event_or_unpaid_support_rejected(self):
        for case in ("source", "alternative", "receipt", "service", "permission", "payment", "advance", "order",
                     "judgment", "moved", "no_disagreement", "query", "binding", "role", "grant", "declaration"):
            args = self.example()
            contract, decision, check, prediction, _, events, previous, settled = args
            observation = check["policy"]["observation_receipt"]
            if case == "source":
                prediction["event_reads"].pop()
            if case == "alternative":
                previous["action"] = previous["program"]["ordinary_action"]
            if case == "receipt":
                settled["event_ref"] = "unrelated"
            if case == "service":
                previous["task_arbitration"]["served"].remove("shared")
            if case == "permission":
                decision["task_arbitration"]["choice"]["control"] = True
            if case == "payment":
                settled["question_settlement"]["questions"][0]["attempted"] = False
            if case == "advance":
                settled["program"]["feedback"] = "refuted"
            if case == "order":
                events["issued"]["sequence"] = 6
            if case == "judgment":
                observation["judgments"].reverse()
            if case == "moved":
                observation["judgments"][0]["event"] = "elsewhere"
            if case == "no_disagreement":
                decision["effect_declarations"][0]["value"] = 1
            if case == "query":
                prediction["predicted_values"]["question-"+contract["question"]]["model"] = "other"
            if case == "binding":
                check["policy"]["command_role_receipt"] = {}
            if case == "role":
                decision["task_arbitration"]["program_binding_questions"] = [contract["question"]]
            if case == "grant":
                check["policy"]["public_goal_feedback"] = dict(query_status="command_role_observed")
            if case == "declaration":
                decision["effect_declarations"][0]["query_ref"] = "new"
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.read(args)

    def companion(self):
        args = self.example()
        contract, decision = args[:2]
        task = decision["task_arbitration"]
        plan = dict(task["choice"], ready=True, unit="controlled_contrast",
                    planning_service=dict(linked=False, binding=False))
        leader = dict(source="endpoint", question="leader", reason="test_endpoint_transform",
                      action=deepcopy(contract["action"]), ready=True)
        both = sorted([leader["question"], plan["question"]])
        task.update(choice=deepcopy(leader), candidates=[leader, plan], ready=both.copy(),
                    served=both.copy(), ranking_ready=both.copy(), goal_ticket_question=plan["question"])
        return args

    def test_joint_read_identifies_the_served_question_without_awarding_control(self):
        args = self.companion()
        self.assertEqual(self.read(args), ("pending", "needs_observation"))
        task = args[1]["task_arbitration"]
        task["choice"]["source"] = task["candidates"][0]["source"] = "relation"
        self.assertEqual(self.read(args), ("pending", "needs_observation"))

    def test_joint_read_requires_the_exact_compatible_plan(self):
        for case in ("ticket", "owner", "duplicate", "missing", "leader", "payment", "not_ready", "ranking",
                     "linked", "binding", "role", "retarget", "control", "changed", "receipt", "stronger"):
            args = self.companion()
            contract, decision = args[:2]
            task = decision["task_arbitration"]
            leader, plan = task["candidates"]
            if case == "ticket":
                del task["goal_ticket_question"]
            elif case == "owner":
                task["goal_ticket_question"] = "leader"
            elif case == "duplicate":
                task["candidates"].append(deepcopy(plan))
            elif case == "missing":
                task["candidates"].pop()
            elif case == "leader":
                task["choice"]["question"] = "elsewhere"
            elif case == "payment":
                task["served"].remove("leader")
            elif case == "not_ready":
                plan["ready"] = False
            elif case == "ranking":
                task["ranking_ready"].remove(plan["question"])
            elif case == "linked":
                plan["planning_service"]["linked"] = True
            elif case == "binding":
                plan["planning_service"]["binding"] = True
            elif case == "role":
                plan["program_binding_scope"] = "new"
            elif case == "retarget":
                plan["action"] = dict(id=6, x=2, y=5)
            elif case == "control":
                plan["control"] = True
            elif case == "changed":
                leader["reason"] = "other"
            elif case == "receipt":
                leader["receipt_goal"] = task["choice"]["receipt_goal"] = {}
            elif case == "stronger":
                other = dict(plan, question="stronger", unit="nats", information=1.0)
                task["candidates"].append(other)
                for field in ("ranking_ready", "ready"):
                    task[field] = sorted([*task[field], other["question"]])
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    self.read(args)
