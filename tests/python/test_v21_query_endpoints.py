"""Replay one queried endpoint on a synthetic, three-pixel public receipt."""
from copy import deepcopy
import unittest

from scripts.v21_queries import read_probe
from scripts.v21_query_endpoints import digest, verify_source


class QueryEndpoints(unittest.TestCase):
    def setUp(self):
        action = {"id": 1}
        self.prior = dict(game_id="g", guid="s", frame=[[[4, 4, 0]]], state="NOT_FINISHED", levels_completed=0)
        self.response = dict(self.prior, frame=[[[4, 0, 0]]])
        self.event = dict(action=action, before_ref="e2", event_id="e3")
        self.batch = dict(before="e2", context="context", transfer=False)
        self.row = dict(request=dict(use="local_effect", level=0, action=action, window="final"),
                        attempt=2, previous="e1", pending_since="e1", reason="missing_target_producer")
        self.binding = dict(action=action, reason="missing_target_producer", producers=[], rejections=[],
                            readers=["reader"], reads=["e1"])
        self.build(action, support=False)

    def build(self, action, *, support):
        variable = (["support", 1, 0, 4, "final", -1] if support else ["edge", [0, 0, 1, 0], 4, 3, "final", -1])
        models, predictions, trials, checks = [], [], [], []
        for i, value in enumerate([False, True] if support else [0, 2]):
            model = dict(definition="d" + str(i), version="v" + str(i), value=value)
            if support:
                operand = ["pixel", 1, 0, int(value), 4]
                claim = dict(kind="support_transform", query_color=4, cells=[[1, 0, int(value), 4]])
                expected = 4
            else:
                operand = ["edge", variable[1], [0, 0, value, 0], 4]
                claim = dict(kind="edge_displacement", source=operand[1], box=operand[2], color=4)
                expected = True
            q = dict(definition_version=model["version"], semantic_digest=model["definition"],
                     operand=operand, expected=expected, before_ref="e2", context="context", independent=True,
                     phase=-1, window="final")
            if not support:
                q.update(variable=variable, predicted_value=value)
            q["query_ref"] = digest(dict(definition_version=model["version"],
                                         obligation=[model["definition"], operand, expected], binding=["sig", operand],
                                         before_ref="e2", action=action, context="context", window="final", phase=-1))
            models.append(model)
            predictions.append(dict(model, query_ref=q["query_ref"]))
            trials.append(dict(key=model["definition"], version=model["version"], signature="sig", expected=claim,
                               numeric_applicability="proven", transfer=None, reads=["e1"], query_refs=[q], edge=3))
            result = dict(q, event="e3", applicability="applicable", observable=True,
                          raw_value=0 if support else value == 0)
            if not support:
                result.update(observed_value=0)
            checks.append(dict(queries=[result]))
        obs = dict(variable=variable, predicate="distinguish", predictions=predictions, context="context",
                   reads=["e1"], attempt=digest(["context", models]))
        obligation = dict(endpoint_variable=variable, predicate="distinguish", models=models, context="context")
        ids = [m["definition"] for m in models]
        domain = ["test_endpoint_transform", [action["id"], action.get("x", -1), action.get("y", -1)], variable, "distinguish", ids]
        question = digest(["endpoint", domain])
        self.offer = dict(source="endpoint", action=action, reason=domain[0], ready=True, endpoint_ready=True,
                          subject=[*domain[:2], ids, [], obligation], question=question)
        self.reader = dict(id="reader", action=action, probe=dict(kind="endpoint", question=question, observation=obs))
        self.decision = dict(public_relation_task=dict(action=action, transitions=trials))
        self.check = dict(public_relation_feedback=dict(feedback=dict(transition_checks=checks)))

    def read(self):
        verify_source(self.row, self.binding, self.reader, self.batch, [self.offer])
        return read_probe(self.reader["probe"], self.event, self.prior, self.response,
                          decision=self.decision, check=self.check)

    def test_edges_and_projected_support(self):
        self.assertEqual(self.read(), dict(status="separated", value=0, excluded=["d1"]))
        self.build(self.event["action"], support=True)
        result = self.read()
        self.assertIs(result["value"], False)
        self.assertEqual(result["excluded"], ["d1"])
        self.response["levels_completed"] = 1
        self.assertEqual(self.read(), dict(status="interrupted", value=None, excluded=[]))

    def test_only_same_command_open_local_problem(self):
        for obj, field, changed in (
            (self.offer, "ready", False), (self.offer, "endpoint_ready", False),
            (self.offer, "action", {"id": 2}), (self.binding, "producers", ["fiction"]),
            (self.row, "pending_since", "e2"), (self.row, "attempt", 1), (self.batch, "transfer", True),
            (self.row["request"], "use", "first_instruction"),
            (self.reader["probe"]["observation"]["predictions"][0], "version", "changed"),
        ):
            with self.subTest(field=field):
                old = obj[field]
                obj[field] = changed
                with self.assertRaises(ValueError):
                    self.read()
                obj[field] = old

    def test_frozen_port_and_original_receipt(self):
        trial = self.decision["public_relation_task"]["transitions"][0]
        result = self.check["public_relation_feedback"]["feedback"]["transition_checks"][0]["queries"][0]
        for obj, field, changed in (
            (trial, "transfer", {"source": "foreign"}), (trial, "reads", ["future"]),
            (trial, "signature", "changed"), (trial["query_refs"][0], "window", "indexed"),
            (trial["query_refs"][0], "independent", False), (result, "event", "future"),
            (result, "raw_value", False), (result, "observed_value", 2), (result, "semantic_digest", "other"),
            (self.response, "frame", [[[4, 4, 4]]]),
        ):
            with self.subTest(field=field):
                old = deepcopy(obj[field])
                obj[field] = changed
                with self.assertRaises(ValueError):
                    self.read()
                obj[field] = old
