"""Independent checks for the pre-action interface and the circuit's causal columns."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_prefix import temporal_input_protocol
from scripts.v14_public_validation import program_guard_truth, public_program_guards, read_public_program_input, semantic_digest
from tests.bench.v14_preimage_evidence import checked_preparation
from scripts.v21_queries import check_protocol
from tests.bench.v14_computation_process import (
    ReceiptLedger, canonical, check_circuit_history, check_temporal_episodes, circuit_history_input, digest,
    history_suffix, public_phase_contract, raw_class, response_context, temporal_refs, training,
)

VERSION = {"temporal_input_version": 2}


def fixture():
    ledger = ReceiptLedger(VERSION)
    for i, action in enumerate((0, 1, 2, 7, 7, 2, 1, 3, 2, 3)):
        event = dict(action=dict(id=action), event_id=str(i), before_ref=str(i-1) if i else None, sequence=i)
        raw = dict(game_id="test", guid="session", frame=[[[1, 0]]], available_actions=[1, 2, 3, 7],
                   levels_completed=int(i >= 7), state="NOT_FINISHED", full_reset=False)
        ledger[str(i)] = event, raw
    return ledger


def field(kind, key, domain):
    return dict(kind=kind, id=key, domain=domain, phase="before")


LAST = field("last_action", "previous-public-action", list(range(1, 7)))


class TemporalInputTests(unittest.TestCase):
    def test_protocol_is_bound(self):
        self.assertFalse(temporal_input_protocol({}, {}))
        self.assertTrue(temporal_input_protocol(VERSION, VERSION))
        for bad in ({}, {"temporal_input_version": 1}, {"temporal_input_version": True},
                    {"temporal_input_version": 2.0}):
            with self.assertRaisesRegex(ValueError, "circuit history version"):
                check_protocol(VERSION, bad, True)
            with self.assertRaisesRegex(ValueError, "circuit history version"):
                temporal_input_protocol(bad, VERSION)

    def test_public_program_input_rebuilds_each_predecessor_in_its_own_session(self):
        ledger = fixture()
        with TemporaryDirectory() as folder:
            public = Path(folder)
            for directory in ("learning", "events", "blobs"):
                (public / directory).mkdir()
            for eid, (e, raw) in ledger.items():
                body = json.dumps(raw).encode()
                ref = sha256(body).hexdigest()
                (public / "blobs" / ref).write_bytes(body)
                (public / "events" / (eid+".json")).write_text(json.dumps(dict(e, response_blob=ref)))
            # Old records retain the previous literal public id for offline replay.
            self.assertEqual(read_public_program_input(public, "5")[1]["previous_action"], 7)
            (public / "learning/session.json").write_text(json.dumps(VERSION))
            facts = {i: read_public_program_input(public, str(i))[1] for i in range(1, 10)}
            self.assertEqual([f["previous_action"] for f in facts.values()],
                             [None, 1, None, None, None, 2, 1, None, 2])
            atom = dict(kind="interface_query", query=dict(kind="previous_public_action", action=1), present=True)
            self.assertIsNone(program_guard_truth(atom, facts[8]))
            self.assertEqual(public_program_guards(facts, [2], [8], False), [])
            self.assertIn(atom, public_program_guards(facts, [2], [6], False))

    def test_unseen_and_preparation_never_offer_isolated_history(self):
        for reason in ("test_history_response", "prepare_history_response"):
            proposal = dict(reason=reason, action={"id": 7})
            decision = dict(VERSION, task_arbitration={"candidates": [proposal]})
            with self.assertRaisesRegex(ValueError, "Isolated command"):
                check_protocol(VERSION, decision, True)
            proposal["action"] = {"id": 6, "x": 9, "y": 3}
            check_protocol(VERSION, decision, True)
        with self.assertRaisesRegex(ValueError, "History prediction"):
            check_protocol(VERSION, dict(VERSION, history_prediction={"action": {"id": 7}}), True)

    def test_confirmed_history_preparation_uses_the_frozen_array_digest(self):
        ledger = fixture()
        event, raw = ledger["5"]
        context = response_context(raw)
        definition = semantic_digest(["public_pre_action_suffix", context, 2, True])
        value = [[[2, -1, -1], semantic_digest([context, []])]]
        history = dict(width=2, receipts=True, definition=definition, value=value, reads=["5"])
        query = dict(kind="history_cell", definition=definition, value=semantic_digest(value))
        target = dict(kind="interface_query", query=query, present=True)
        goal = dict(definition="scope", preparation=target, goal_action={"id": 1})
        answer = dict(hits=[1], misses=[], unresolved=[], possible="proven", guaranteed="proven",
                      mass=None, probability="unknown_truth", threshold=None)
        body = dict(answer=answer, contracts=[], open=[], projections=["one"], readings=["proven"])
        witness = dict(preimage=body, query=target, quantifier="guaranteed", control=True)
        operation = "regress_public_goal"
        contract = dict(source="public_goal", subject=["scope", operation, [2, -1, -1]], reason=operation, question="q",
                        preparation_probe=dict(goal=goal, operation=operation, preimage=witness))
        reading = dict(scope="scope", event="5", action=event["action"], window="this_receipt", history=history,
                       binding_window=dict(reason="observed", readable=True, index=0), terminal=raw["state"],
                       observed_advance=False, query_status="preparation_observed")
        def replay():
            return checked_preparation(contract, {"goal_preimage_observations": {"q": reading}}, event,
                                       ledger["4"][1], raw, {}, {}, {}, ledger.__getitem__, bounded=True)
        self.assertEqual(replay(), ("resolved", "preparation_observed"))
        query["value"] = semantic_digest([[1, -1, -1]])
        reading["query_status"] = "preparation_absent"
        self.assertEqual(replay(), ("pending", "preparation_absent"))
        goal["goal_action"] = {"id": 7}
        reading["query_status"] = "preparation_unknown"
        self.assertEqual(replay(), ("pending", "awaiting_preparation_read"))
        history["reads"] = ["4", "5"]
        with self.assertRaisesRegex(ValueError, "ordered original receipts"):
            replay()

    def test_frozen_circuit_and_live_alternatives_agree(self):
        ledger = fixture()
        ctx = response_context(ledger["0"][1])
        scope = dict(context=ctx, width=2, receipts=True)
        definition = canonical(["public_pre_action_suffix", ctx, 2, True])
        declared = field("public_history", definition, [])
        job = dict(VERSION, history_definitions=[scope])
        schema = [field("action", "public-action", list(range(1, 8))), LAST, declared,
                  dict(kind="response", id="public-action-response", domain=list(range(4)), phase="receipt")]
        samples = []
        for i, expected in enumerate([None, 1, None, None, None, 2, 1, None, 2], start=1):
            event = ledger[str(i)][0]
            before, action = event["before_ref"], event["action"]
            self.assertEqual(circuit_history_input(ledger, job, before, action, LAST), expected)
            cell = circuit_history_input(ledger, job, before, action, declared)
            self.assertEqual(cell is None, expected is None or i >= 8)
            if cell and cell not in declared["domain"]:
                declared["domain"].append(cell)
            conditions = [action["id"] - 1, expected - 1 if expected else None,
                          declared["domain"].index(cell) if cell else None]
            samples.append(dict(event=str(i), values=conditions + [raw_class(ledger, str(i))]))
        job.update(format="frozen-response-fit/v4", level=0, schema=schema, schema_digest=digest(schema), snapshot="9",
                   samples=samples, structures=[], posterior_contract=public_phase_contract(schema), targets=[4],
                   construction_events=[r["event"] for r in samples])
        def replay(record):
            return training(None, ledger, None, dict(id=digest(record), job=record), lambda _: ({}, {}, {}, {}))
        self.assertEqual(replay(job)["events"], list("123456789"))
        for index, column, forged in ((1, 1, 0), (3, 1, 1), (4, 2, 0), (5, 1, 0), (8, 1, 2)):
            tampered = deepcopy(job)
            tampered["samples"][index-1]["values"][column] = forged
            with self.assertRaisesRegex(ValueError, "Frozen .* cell differs"):
                replay(tampered)
        with self.assertRaisesRegex(ValueError, "circuit history version"):
            replay({k:v for k,v in job.items() if k not in VERSION})
        design = dict(before_ref="2", action={"id": 7}, conditions=[6, None, None])
        check_circuit_history(ledger, job, design)
        with self.assertRaisesRegex(ValueError, "history boundary"):
            check_circuit_history(ledger, job, dict(design, conditions=[6, 1, None]))
        with self.assertRaisesRegex(ValueError, "domain includes"):
            circuit_history_input(ledger, job, "2", {"id": 1}, dict(LAST, domain=list(range(8))))

    def test_no_episode_joined_across_a_gap(self):
        ledger = fixture()
        def episode(*events):
            return dict(origin=response_context(ledger[str(events[0]-1)][1]),
                        steps=[dict(event=str(i)) for i in events])
        valid = dict(level=0, episodes=[episode(1, 2), episode(5, 6, 7)])
        check_temporal_episodes(ledger, valid)
        for events in ((1, 2, 3), (2, 5), (5, 6, 5), (6, 7, 8)):
            with self.assertRaises(ValueError):
                check_temporal_episodes(ledger, dict(level=0, episodes=[episode(*events)]))
        self.assertEqual(temporal_refs(ledger, "8"), ["8"])
        self.assertEqual(temporal_refs(ledger, "4"), [])
        scope = dict(width=3, receipts=False)
        self.assertEqual(history_suffix(ledger, "5", scope, bounded=True), [[2, -1, -1]])
        self.assertEqual(history_suffix(ledger, "7", scope, bounded=True, receipt=True),
                         [[2, -1, -1], [1, -1, -1], [3, -1, -1]])
        self.assertEqual(history_suffix(ledger, "8", scope, bounded=True, receipt=True), [[2, -1, -1]])

    @unittest.skipUnless(os.environ.get("TDDE_BP35_PREFIX") and os.environ.get("TDDE_LP85_PREFIX"),
                         "Optional archived native receipts")
    def test_archived_inputs(self):
        for name, prefix, steps, expected in (
                ("TDDE_BP35_PREFIX", "e-5930c4120e399e57-c", range(76, 82), [None, None, None, 6]),
                ("TDDE_LP85_PREFIX", "e-8dec5c682091e68f-c", range(8, 13), [6, None, 6])):
            public = Path(os.environ[name])
            ledger = ReceiptLedger(VERSION)
            for i in steps:
                ref = f"{prefix}{i:09d}"
                event = json.loads((public/"events"/(ref+".json")).read_bytes())
                raw = (public/"blobs"/event["response_blob"]).read_bytes()
                self.assertEqual(sha256(raw).hexdigest(), event["response_blob"])
                ledger[ref] = event, json.loads(raw)
            for (event, _), value in zip(list(ledger.values())[2:], expected, strict=True):
                self.assertEqual(circuit_history_input(ledger, VERSION, event["before_ref"], event["action"], LAST),
                                 value)
                old = read_public_program_input(public, event["event_id"])[1]["previous_action"]
                self.assertEqual(old, ledger[event["before_ref"]][0]["action"]["id"])


if __name__ == "__main__":
    unittest.main()
