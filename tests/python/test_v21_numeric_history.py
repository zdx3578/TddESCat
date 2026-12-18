"""Replay the observation immediately before a scalar query, independently of Julia."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from scripts.v18_numeric_cover import checked_numeric_covers
from scripts.v21_numeric_history import (
    FEATURE, VERSION, check_numeric_history, history_version, numeric_predecessor,
)
from scripts.v21_queries import check_protocol
from tests.bench.v14_numeric_process import read_state
from tests.python.test_v21_dimension_evidence import FRAME, GROUPS, count


class NumericHistory(unittest.TestCase):
    def setUp(self):
        self.entries = []
        for index, command in enumerate((0, 3, 7, 1, 2)):
            event = dict(event_id=index, sequence=index, before_ref=index - 1 if index else None,
                         action=dict(id=command), completion="confirmed")
            observation = dict(game_id="g", guid="s", state="NOT_FINISHED", frame=[FRAME], levels_completed=0)
            self.entries.append((event, observation))

    def receipt(self, ref):
        return self.entries[ref]

    def event(self, index):
        return self.receipt(index)[0]

    def scope(self, index, previous):
        scope = count()["contract"]
        scope[VERSION] = 1
        features = scope["state"]["features"]
        features["command"] = self.event(index)["action"]["id"]
        if previous is not None:
            features[FEATURE] = previous
        return scope

    def test_no_skip_across_a_boundary(self):
        for index, previous in enumerate((None, None, None, None, 1)):
            event = self.event(index)
            scope = self.scope(index, previous)
            self.assertEqual(numeric_predecessor(event, self.receipt), previous)
            check_numeric_history(scope, event, self.receipt)
            for mutation in (0, 2, 7, True, None):
                forged = deepcopy(scope)
                forged["state"]["features"][FEATURE] = mutation
                with self.assertRaises(ValueError):
                    check_numeric_history(forged, event, self.receipt)
            forged = deepcopy(scope)
            forged["state"]["features"]["command"] = 3 if index != 1 else 1
            with self.assertRaises(ValueError):
                check_numeric_history(forged, event, self.receipt)
        with self.assertRaises(ValueError):
            check_numeric_history(self.scope(4, None), self.event(4), self.receipt)

    def test_boundaries_belong_to_the_previous_receipt_only(self):
        event = self.event(4)
        # Future and post-action inputs are unavailable to the reader.
        self.receipt(4)[1].clear()
        self.assertEqual(numeric_predecessor(event, self.receipt), 1)
        for patch in (dict(levels_completed=1), dict(full_reset=True), dict(guid="t"), dict(game_id="h"),
                      dict(state="WIN"), dict(frame=[[[1]], FRAME])):
            original = deepcopy(self.receipt(3)[1])
            self.receipt(3)[1].update(patch)
            check_numeric_history(self.scope(4, None), event, self.receipt)
            with self.assertRaises(ValueError):
                check_numeric_history(self.scope(4, 1), event, self.receipt)
            self.receipt(3)[1].update(original, full_reset=False)
        self.event(3)["sequence"] = event["sequence"]
        with self.assertRaises(ValueError):
            numeric_predecessor(event, self.receipt)

    def test_training_and_rejected_action_use_their_own_time_and_command(self):
        scope = self.scope(4, 1)
        event = self.event(4)
        row = dict(event=3, state=self.scope(3, None)["state"])
        check_numeric_history(scope, event, self.receipt, rows=[row])
        row["state"]["features"][FEATURE] = 7
        with self.assertRaises(ValueError):
            check_numeric_history(scope, event, self.receipt, rows=[row])
        check_numeric_history(self.scope(2, None), event, self.receipt, command={"id": 7})
        with self.assertRaises(ValueError):
            check_numeric_history(self.scope(2, 1), event, self.receipt, command={"id": 7})
        # The chosen command was isolated, but a rejected ordinary candidate
        # on the same input would still have seen the previous ordinary action.
        check_numeric_history(self.scope(3, 3), self.event(2), self.receipt, command={"id": 1})

    def test_legacy_and_new_envelopes_cannot_mix(self):
        event = self.event(3)
        scope = self.scope(3, 7)
        legacy = deepcopy(scope)
        legacy.pop(VERSION)
        read_state(legacy, FRAME, GROUPS, event["action"], 7)
        with self.assertRaises(ValueError):
            read_state(scope, FRAME, GROUPS, event["action"], 7)
        for version in (True, None, 0, 2, 1.0):
            with self.assertRaises(ValueError):
                history_version({VERSION: version})

        def verify(value, protocol, *, expression=None):
            if expression is None:
                value = dict(value, guard_covers=dict(version=1, rows=[], proofs=[]))
                expression = dict(code="0", ports=[], guard=[])
            decision = dict(effect_declarations=[dict(numeric_scope="x", expression=expression)])
            prediction = dict(predicted_values={"numeric-scope-x": value})
            return checked_numeric_covers(decision, prediction, event, self.receipt, None, version=1,
                                          numeric_history=protocol, dispatch=SimpleNamespace(check=lambda *_: {}))

        self.assertEqual(verify(legacy, 0), [])
        self.assertEqual(verify(self.scope(3, None), 1), [])
        for value, version in ((scope, 1), (scope, 0), (legacy, 1)):
            with self.assertRaises(ValueError):
                verify(value, version)
        with self.assertRaises(ValueError):
            verify({}, 1, expression=dict(kind="typed_before_rows", input_atoms=["before-public-action"]))

        descriptor = dict(kind="Atom", layout=dict(name="before-public-action"))
        signature = dict(operators=[dict(descriptor=descriptor)])
        with self.assertRaises(ValueError):
            verify({}, 1, expression=dict(kind="typed_before_rows", signature=signature))

    def test_program_and_blocked_port_are_versioned_in_the_same_session(self):
        scope = self.scope(3, None)
        program = dict(program_numeric=dict(ports=[dict(raw=scope)]))
        binding = dict(rejections=[dict(evidence=dict(effects=[dict(search={}, contract=scope)]))])
        batch = dict(transfer=False, attempts=[dict(bindings=[binding])])
        session = dict(unified_cognition_version=1, numeric_history_version=1)
        for contracts, query in (([program], dict(transfer=False)), ([], batch)):
            decision = dict(unified_cognition_version=1, question_contracts=contracts, query_batch=query)
            check_protocol(session, decision)
            with self.assertRaises(ValueError):
                check_protocol(dict(unified_cognition_version=1), decision)
