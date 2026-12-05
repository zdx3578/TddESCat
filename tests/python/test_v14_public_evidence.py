import unittest
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v14_public_prefix import live_cognitive_progress
from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
from tests.bench.v14_computation_process import refuted_library_reads


class VerifiedLedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.public = Path(tmp.name)
        for directory in ("events", "commands", "blobs", "checks", "decisions", "predictions", "learning"):
            (self.public / directory).mkdir()
        self.write("learning/session.json", dict(cognitive_closure_version=32, raw_action_dispatch_version=1))
        self.guid = "public-test-session"
        self.prefix = sha256(self.guid.encode()).hexdigest()[:16]
        self.before = self.receipt(1, None, {"id": 0}, [[[1, 2], [3, 4]]])
        self.after = self.receipt(2, self.before, {"id": 1}, [[[1, 2], [3, 5]], [[1, 0], [3, 5]]])
        ref = self.after["command_ref"]
        self.check = f"checks/{ref}.json"
        digest = self.write(self.check, dict(event_ref=self.after["event_id"]))
        proof = self.blob(dict(event=self.after["event_id"], verdict="L", stage="event_fit",
                               necessary_complete=True, check=digest,
                               decision=self.after["dispatch"]["decision_sha256"]))
        dispatch = self.blob(dict(event=self.before["event_id"], sequence=1, parent=None,
                                  changes=dict(phase="dispatch")))
        self.closed = dict(event=self.after["event_id"], verdict="L", proof=proof, dispatch=dispatch)
        self.publish_verdict()

    def write(self, name, value):
        data = json.dumps(value).encode()
        (self.public / name).write_bytes(data)
        return sha256(data).hexdigest()

    def blob(self, value):
        key = sha256(json.dumps(value).encode()).hexdigest()
        return self.write(f"blobs/{key}", value)

    def publish_verdict(self):
        counts = dict(N=1, L=1, R=0, T=0, F=0, O=0)
        progress = dict(confirmed=self.after["event_id"], counts=counts, open={}, closed=[self.closed])
        head = self.blob(dict(event=self.after["event_id"], sequence=2, parent=self.closed["dispatch"],
                              changes=dict(phase="settled"), cognitive_progress=progress))
        self.write("learning/cognitive-current.json", dict(manifest=head))

    def receipt(self, sequence, prior, action, frames):
        ref = f"c{sequence:09}"
        key = f"e-{self.prefix}-{ref}"
        before = None if prior is None else prior["event_id"]
        opening = action["id"] == 0
        request = json.dumps({"game_id": "game"})
        received = self.blob(dict(guid=self.guid, game_id="game", action_input=action,
                                  frame=frames, available_actions=[1]))
        event = dict(event_id=key, command_ref=ref, before_ref=before, sequence=sequence, action=action,
                     intervention_group=self.guid, response_blob=received, completion="confirmed",
                     frame_count=len(frames), frame_shapes=[[2, 2] for frame in frames],
                     request_sha256=sha256(request.encode()).hexdigest(), version_refs=dict(game="game"))
        command = dict(command_id=ref, event_id=key, completion="confirmed", before_ref=before, sequence=sequence,
                       response_blob=received, expected_game_id="game", expected_guid=None if opening else self.guid,
                       request_sha256=event["request_sha256"], request_body=request, kind="reset" if opening else "action",
                       path="/api/cmd/RESET" if opening else "/api/cmd/ACTION1")
        if not opening:
            decision = self.write(f"decisions/{ref}.json", dict(command_id=ref, before_ref=before, action=action))
            prediction = self.write(f"predictions/{ref}.json",
                                    dict(action=action, created_before_command=dict(command_id=ref, sequence=sequence)))
            previous = json.loads((self.public / "blobs" / prior["response_blob"]).read_bytes())["frame"][-1]
            pixels = bytes(row[x] for x in range(len(previous[0])) for row in previous)
            event["dispatch"] = command["dispatch"] = dict(format="public-action-dispatch/v1", decision_sha256=decision,
                prediction_sha256=prediction, before_response=prior["response_blob"],
                before_frame_sha256=sha256(pixels).hexdigest())
        self.write(f"events/{key}.json", event)
        self.write(f"commands/{ref}.json", command)
        return event

    def test_already_adjudicated_action_retains_its_original_frames_and_proof(self):
        progress = live_cognitive_progress(self.public, verify_receipts=True)
        self.assertTrue(progress["committed_counts_match"])
        self.assertEqual(progress["counts"], dict(N=1, L=1, R=0, T=0, F=0, O=0))
        self.assertEqual(progress["receipt_verification"]["receipts"], 2)
        row, = progress["confirmed_actions"]
        self.assertEqual(row["evidence"]["frame_shapes"], [[2, 2], [2, 2]])
        self.assertEqual(row["evidence"]["seal"], self.after["dispatch"])
        self.assertEqual(row["evidence"]["verdict_proof"], self.closed["proof"])
        self.assertEqual(row["evidence"]["dispatch"], self.closed["dispatch"])

    def test_closed_prefix_rejects_modified_response_frozen_files_and_check(self):
        command = self.after["command_ref"]
        for name, reason in (
            (f"blobs/{self.after['response_blob']}", "Public blob changed"),
            (f"decisions/{command}.json", "Frozen public dispatch changed"),
            (f"predictions/{command}.json", "Frozen public dispatch changed"),
            (self.check, "Committed verdict differs"),
        ):
            with self.subTest(name=name):
                path = self.public / name
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                try:
                    with self.assertRaisesRegex(ValueError, reason):
                        live_cognitive_progress(self.public, verify_receipts=True)
                finally:
                    path.write_bytes(original)

    def test_matching_metadata_cannot_omit_a_required_frozen_dispatch(self):
        for name in (f"events/{self.after['event_id']}.json", f"commands/{self.after['command_ref']}.json"):
            path = self.public / name
            entry = json.loads(path.read_bytes())
            del entry["dispatch"]
            self.write(name, entry)
        with self.assertRaisesRegex(ValueError, "Missing original frozen dispatch"):
            live_cognitive_progress(self.public, verify_receipts=True)

    def test_committed_verdict_must_read_the_sealed_predecessor(self):
        self.closed["dispatch"] = self.blob(dict(event=self.after["event_id"], parent=None, changes=dict(phase="dispatch")))
        self.publish_verdict()
        with self.assertRaisesRegex(ValueError, "lost its original pre-action dispatch"):
            live_cognitive_progress(self.public, verify_receipts=True)

    def test_verified_tail_counts_once_before_cognitive_ingestion(self):
        tail = self.receipt(3, self.after, {"id": 1}, [[[1, 6], [3, 5]]])
        name = f"commands/{tail['command_ref']}.json"
        command = json.loads((self.public / name).read_bytes())
        self.write(name, dict(command, completion="sent", event_id=None, http_status=200))
        with_receipt = live_cognitive_progress(self.public, verify_receipts=True)
        self.assertEqual(with_receipt["counts"], dict(N=2, L=1, R=0, T=0, F=0, O=1))
        self.assertEqual(with_receipt["unregistered_receipt"], tail["event_id"])
        self.assertEqual(with_receipt["confirmed_actions"][-1]["source"], "unabsorbed_confirmation")
        self.assertTrue(with_receipt["committed_counts_match"])
        self.assertFalse(with_receipt["unconfirmed_commands"])
        (self.public / "events" / (tail["event_id"] + ".json")).unlink()
        without_receipt = live_cognitive_progress(self.public, verify_receipts=True)
        self.assertEqual(without_receipt["counts"], dict(N=1, L=1, R=0, T=0, F=0, O=0))
        pending, = without_receipt["unconfirmed_commands"]
        self.assertEqual(pending["command"], tail["command_ref"])

    def test_legacy_latest_certificate_survives_repeated_settlement_checkpoints(self):
        counts = dict(N=1, L=1, R=0, T=0, F=0, O=0)
        progress = dict(confirmed=self.after["event_id"], counts=counts, open={}, latest=self.closed)
        epoch = dict(event=self.after["event_id"], sequence=2, parent=self.closed["dispatch"],
                     changes=dict(phase="settled"), cognitive_progress=progress)
        first = self.blob(epoch)
        repeated = self.blob(dict(epoch, parent=first))
        self.write("learning/cognitive-current.json", dict(manifest=repeated))
        ledger = live_cognitive_progress(self.public, verify_receipts=True)
        self.assertEqual(ledger["counts"], counts)
        self.assertTrue(ledger["committed_counts_match"])
        self.assertEqual(ledger["receipt_verification"]["final_verdicts"], 1)
        self.assertEqual(ledger["confirmed_actions"][0]["evidence"]["verdict_proof"], self.closed["proof"])

    def test_legacy_open_work_uses_the_unique_confirmation_sequence(self):
        event = self.after["event_id"]
        root = dict(before=self.after["before_ref"], response=self.after["response_blob"], status="O", failure=None,
                    dispatch=self.closed["dispatch"], decision=self.after["dispatch"]["decision_sha256"])
        counts = dict(N=1, L=0, R=0, T=0, F=0, O=1)
        progress = dict(confirmed=event, counts=counts, open={event:root}, latest=None)
        head = self.blob(dict(event=event, sequence=2, parent=self.closed["dispatch"],
                              changes=dict(phase="event_fit"), cognitive_progress=progress))
        self.write("learning/cognitive-current.json", dict(manifest=head))
        ledger = live_cognitive_progress(self.public, verify_receipts=True)
        self.assertEqual(ledger["counts"], counts)
        self.assertTrue(ledger["committed_counts_match"])
        self.assertEqual(ledger["confirmed_actions"][0]["source"], "committed_open_work")


class FrozenLibraryReads(unittest.TestCase):
    def test_counterexample_links_the_frozen_call_to_the_scoped_revision(self):
        event = dict(event_id="after", before_ref="before", action={"id": 2}, command_ref="cmd", sequence=2)
        old, new = {"effect": "original"}, {"effect": "revised"}
        library_ref = "lib_" + semantic_digest(["definition", 1])
        q = dict(definition="query-definition", definition_version="version-1",
                 semantic_digest=semantic_digest(old), channel="translation-port", port=1,
                 operand=[[0, 0, 1]], value=[0, 0], holds=True, guard="proven", window="final", phase=-1,
                 before_ref="before", action=event["action"], context="context", reads=["before"],
                 definition_reads=[library_ref])
        ref = semantic_digest(dict(definition_version=q["definition_version"],
            obligation=dict(definition=q["definition"], port=q["port"]), binding=q["operand"],
            before_ref=q["before_ref"], action=q["action"], context=q["context"], window=q["window"], phase=q["phase"]))
        q["query_ref"] = ref
        decision = dict(adopted_proofs=[], effect_declarations=[q])
        prediction = dict(predicted_values={"claim-" + ref: deepcopy(q)}, action=event["action"],
                          created_before_command={"command_id": "cmd", "sequence": 2})
        checked = dict(query_ref=ref, definition_version=q["definition_version"], semantic_digest=q["semantic_digest"],
                       raw_value=[1, 0], status="refuted", observable=True)
        revision = dict(event_ref="after", domain_continuous=True, withdrawn=q["definition_version"],
                        replacement="version-2", parent_meaning=old, parent_semantics=semantic_digest(old),
                        replacement_meaning=new, replacement_semantics=semantic_digest(new), refuted_queries=[ref])
        report = dict(event_ref="after", effect_query_checks=[checked], revisions=[revision])
        prior, response = {"frame": [[[1, 0, 0], [0, 0, 0]]]}, {"frame": [[[0, 1, 0], [0, 0, 0]]]}

        def audit(library):
            return refuted_library_reads(decision, report, prediction, event, prior, response, {"before"}, 1, library)

        self.assertEqual(audit({library_ref}), [dict(query=ref, definitions=[library_ref],
                                                   withdrawn="version-1", replacement="version-2")])
        self.assertEqual(audit({q["definition"]}), [])
        revision["refuted_queries"] = []
        self.assertEqual(audit({library_ref}), [])
        revision["refuted_queries"] = [ref]
        prediction["predicted_values"]["claim-" + ref]["definition_reads"] = []
        with self.assertRaisesRegex(ValueError, "not read by the frozen query"):
            audit({library_ref})


class PublicRelationOutcomes(unittest.TestCase):
    def test_shared_dispatch_checks_each_public_predicate(self):
        action = {"id": 2}
        event = dict(event_id="after", before_ref="before", action=action)
        contract = dict(question="availability", source="relation", reason="prepare_public_outcome",
                        subject=["prepare_public_outcome", [2, -1, -1], [], [], {"action": 5}],
                        before_ref="before", action=action, queries=[],
                        public_query={"kind": "action_available", "action": 5, "window": "final", "expected": True})
        outcome = dict(question="availability", source="relation", event="after", before_ref="before",
                       action=action, attempted=True, queries=[], public_query=contract["public_query"],
                       status="resolved", reason="public_result_observed", observed=True)
        prior = {"available_actions": [2], "levels_completed": 0}
        response = {"available_actions": [5], "levels_completed": 0, "state": "NOT_FINISHED"}
        decision = {"question_contracts": [contract]}
        report = {"question_settlement": {"questions": [outcome]}}
        self.assertEqual(checked_question_outcomes(decision, report, event, prior, response, (), ()),
                         {"availability": ("resolved", "public_result_observed")})
        outcome["observed"] = False
        with self.assertRaisesRegex(ValueError, "contradicts the original public receipt"):
            checked_question_outcomes(decision, report, event, prior, response, (), ())
