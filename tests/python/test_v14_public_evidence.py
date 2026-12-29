import unittest
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import zlib

from scripts.check_v13_process import check_dispatch_seal
from scripts.v14_public_diagnosis_audit import (
    audit_recorded_ingestion_failure, checked_computation_consumptions, native_window_feedback,
)
from scripts.v14_public_prefix import (
    EFFECT_CLAIM_VIEW, EFFECT_DECLARATIONS_CODEC, EFFECT_QUESTION_LIST_CODEC,
    freeze_prefix, live_cognitive_progress, public_decision_matches,
    read_public_decision, read_public_decision_and_prediction, read_public_prediction,
)
from scripts.v14_public_validation import (
    checked_open_query_read, checked_question_outcomes, checked_revised_consumer, checked_window_request_feedback,
    required_open_refutations, semantic_digest,
)
from scripts.v14_public_windows import group_action_windows
from tddesc_tools.codex_feedback import FeedbackLedger, publish_ingestion_failure
from tddesc_tools.window_observer import PublicWindowObserver, window_identity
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

    def test_window_request_proof_matches_both_fields_of_the_original_check(self):
        original = dict(event_ref=self.after["event_id"],
                        window_construction_feedback=dict(id="construct", status="no_construction_work",
                                                          candidates=["alternative"]))
        digest = self.write(self.check, original)
        checked = json.loads((self.public / self.check).read_bytes())
        summary = dict(version=1, construction=dict(id="construct", status="no_construction_work"), history=None)
        proof = dict(event=self.after["event_id"], check=digest, window_request_feedback=summary)
        checked_window_request_feedback(checked, proof)
        checked_window_request_feedback(checked, dict(check=digest))
        for forged in (dict(summary, construction=None), dict(summary, history=dict(id="history", status="same")),
                       dict(summary, construction=dict(id="construct", status="applied")),
                       dict(version=1, construction=summary["construction"]), dict(summary, version=True)):
            with self.assertRaisesRegex(ValueError, "differs from the original check"):
                checked_window_request_feedback(checked, dict(proof, window_request_feedback=forged))

    def test_ingestion_failure_deduplicates_native_and_independent_delivery(self):
        before = self.after
        failed = self.receipt(3, before, {"id": 1}, [[[4, 2], [3, 5]]])
        event = failed["event_id"]
        build, config = "a"*40, "b"*64
        learning = dict(source_sha256="c"*64)
        self.write("supervision.json", dict(state="FAILED", implementation_commit=build,
                                            config_sha256=config, learning_build=learning))
        dispatch = self.blob(dict(event=before["event_id"], sequence=2, response=before["response_blob"],
            changes=dict(phase="dispatch"), build=dict(build=learning, config=config),
            cognitive_progress=dict(confirmed=before["event_id"], counts=dict(N=1))))
        journal = self.public/"learning/cognitive-journal"
        journal.mkdir()
        self.write(f"learning/cognitive-journal/{before['event_id']}-dispatch.json", dict(manifest=dispatch))
        window = window_identity("game", before["event_id"], event)
        terminal = dict(id=window, game="game", kind="terminal", status="FAILED", start_step=1, end_step=2,
                        reported_by="native_supervisor", recovered=False, first_event=before["event_id"],
                        last_event=event, terminal_event=event, transport_confirmed=event,
                        cognitive_manifest=dispatch, cognitive_confirmed=before["event_id"],
                        cognition_absorbed_step=1, awaiting_ingestion=[event], public_state="NOT_FINISHED")
        terminal_path = f"learning/self-diagnosis/{window}/terminal-failed.json"
        (self.public/terminal_path).parent.mkdir(parents=True)
        self.write(terminal_path, terminal)
        failure_path = f"learning/cognitive-journal/{event}-ingestion-failure.json"
        failure = dict(event=event, before=before["event_id"], response=failed["response_blob"],
                       dispatch=dispatch, decision=failed["dispatch"]["decision_sha256"], owner="ingestion",
                       error="Relation witness digest collision")

        with TemporaryDirectory() as audit_dir:
            ledger = FeedbackLedger(audit_dir)
            first = native_window_feedback(self.public, terminal, ledger, build=build, consumer="codex")
            self.assertIsNone(ledger.claim_next("codex"))
            self.assertEqual(audit_recorded_ingestion_failure(self.public, window)["status"], "pending")
            self.write(failure_path, dict(failure, error="An unrelated process stopped"))
            self.assertEqual(audit_recorded_ingestion_failure(self.public, window)["status"], "pending")
            signature = self.write(failure_path, failure)
            audit = audit_recorded_ingestion_failure(self.public, window)
            self.assertEqual(audit["occurrence"]["record"], signature)
            self.assertEqual(audit["occurrence"]["cutoff"]["manifest"], dispatch)
            second = publish_ingestion_failure(ledger, audit, consumer="codex")
            self.assertEqual(native_window_feedback(self.public, terminal, ledger, build=build, consumer="codex"), first)
            issue = ledger.claim_next("codex")
            self.assertEqual([n["stage"] for n in ledger.pending("codex")["notices"]], ["terminal", "ingestion_failure"])
            occurrence, = issue["occurrences"]
            self.assertEqual((occurrence["sequence"], occurrence["event"], occurrence["function"]),
                             (second, event, "relation_witness!"))
            self.assertEqual(ledger.claim_next("codex"), issue)
            self.write(failure_path, dict(failure, decision="d"*64))
            with self.assertRaisesRegex(ValueError, "original frozen intervention"):
                audit_recorded_ingestion_failure(self.public, window)

    def receipt(self, sequence, prior, action, frames):
        ref = f"c{sequence:09}"
        key = f"e-{self.prefix}-{ref}"
        before = None if prior is None else prior["event_id"]
        opening = action["id"] == 0
        request = json.dumps({"game_id": "game"})
        received = self.blob(dict(guid=self.guid, game_id="game", action_input=action, state="NOT_FINISHED",
                                  levels_completed=0, frame=frames, available_actions=[1]))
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

    def test_query_history_reuses_two_decodes_but_reopens_predecessors_each_time(self):
        from scripts.v21_queries import _query_receipts

        a, b = self.before["event_id"], self.after["event_id"]
        history = _query_receipts(self.public)
        first = history(a)
        second = history(b)
        self.assertEqual(history(a), first)
        self.assertEqual(history(b), second)
        first[1]["frame"][0][0][0] = 99
        first[1]["action_input"].clear()
        first[1]["available_actions"].clear()
        self.assertEqual(history(a), _query_receipts(self.public)(a))
        self.assertEqual(history(a)[1]["frame"][0][0][0], 1)
        self.assertEqual(history(a)[1]["action_input"]["id"], 0)
        self.assertEqual(history(a)[1]["available_actions"], [1])
        body = self.public / "blobs" / self.before["response_blob"]
        body.write_bytes(body.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "Public blob changed"):
            history(a)
        self.write(f"events/{a}.json", dict(self.before, response_blob=self.after["response_blob"]))
        self.assertEqual(history(a)[1], second[1])
        (self.public / f"events/{a}.json").unlink()
        with self.assertRaises(FileNotFoundError):
            history(a)

    def test_query_batch_cannot_use_a_disappeared_or_replaced_dispatch(self):
        from scripts.check_v13_process import check_command_binding
        from scripts.v21_queries import audit

        self.write("learning/session.json", dict(unified_cognition_version=1, frozen=True))
        name = self.after["command_ref"] + ".json"
        path = self.public / "decisions" / name
        decision = dict(json.loads(path.read_bytes()), unified_cognition_version=1)
        signature = self.write(path, decision)
        command = json.loads((self.public / "commands" / name).read_bytes())
        command["dispatch"]["decision_sha256"] = signature
        self.after["dispatch"]["decision_sha256"] = signature
        self.write("commands/" + name, command)
        self.write("events/" + self.after["event_id"] + ".json", self.after)
        self.assertIsNone(check_command_binding(self.public, self.after, "game"))
        read_again = check_command_binding(self.public, self.after, "game", reopen=True)
        chosen, identity = read_again(self.public, self.after)
        self.assertEqual((chosen, identity), (decision, signature))
        chosen["action"]["id"] = 99
        with self.assertRaisesRegex(ValueError, "already consumed"):
            read_again(self.public, self.after)
        self.assertEqual(audit(self.public)["actions"], 0)

        def replace(*args, **kwargs):
            chosen = check_command_binding(*args, **kwargs)
            if chosen is not None:
                path.write_bytes(path.read_bytes() + b" ")
            return chosen

        with patch("scripts.v21_queries.check_command_binding", side_effect=replace):
            with self.assertRaisesRegex(ValueError, "Changed dispatch"):
                audit(self.public)
        self.write(path, decision)
        read_again = check_command_binding(self.public, self.after, "game", reopen=True)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            read_again(self.public, self.after)

    def test_dispatch_reopening_is_bound_to_the_original_event_directory_and_forecast(self):
        from scripts.check_v13_process import check_command_binding

        def reader():
            return check_command_binding(self.public, self.after, "game", reopen=True)

        for root, event in ((self.public.parent, self.after), (self.public, self.before),
                            (self.public, dict(self.after, action={"id": True})),
                            (self.public, dict(self.after, before_ref="foreign"))):
            read_again = reader()
            with self.assertRaisesRegex(ValueError, "Foreign dispatch"):
                read_again(root, event)
            with self.assertRaisesRegex(ValueError, "already consumed"):
                read_again(self.public, self.after)
        read_again = reader()
        self.after["action"]["id"] = 2
        with self.assertRaisesRegex(ValueError, "Foreign dispatch"):
            read_again(self.public, self.after)
        self.after["action"]["id"] = 1
        name = self.after["command_ref"] + ".json"
        expected = read_public_decision_and_prediction(self.public, name)
        self.assertEqual(reader()(self.public, self.after, prediction=True)[:2], expected)
        read_again = reader()
        path = self.public / "predictions" / name
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "Frozen prediction"):
            read_again(self.public, self.after, prediction=True)

    def test_preseal_decisions_are_read_from_disk_without_reusing_an_unsigned_choice(self):
        from scripts.check_v13_process import check_command_binding
        name = self.after["command_ref"] + ".json"
        path = self.public / "commands" / name
        command = json.loads(path.read_bytes())
        del command["dispatch"], self.after["dispatch"]
        self.write(path, command)
        read_again = check_command_binding(self.public, self.after, "game", reopen=True)
        replacement = dict(version=1, after="legacy")
        digest = self.write("decisions/" + name, replacement)
        self.assertEqual(read_again(self.public, self.after), (replacement, digest))

    def test_effect_declaration_storage_preserves_dispatch_and_prefix(self):
        filename = self.after["command_ref"] + ".json"
        decision = json.loads((self.public / "decisions" / filename).read_bytes())
        composition = self.blob(dict(outputs=[]))
        joint = f"publication/joint-compositions/{composition}.json"
        (self.public / joint).parent.mkdir(parents=True)
        self.write(joint, dict(outputs=[]))
        rows = [
            dict(query_ref="first", expression=None),
            dict(query_ref="second"),
            dict(query_ref="third", expression=dict(joint_output=dict(certificate=composition))),
        ]
        self.write(f"decisions/{filename}", dict(decision, effect_declarations=rows))
        self.assertEqual(read_public_decision(self.public, filename), dict(decision, effect_declarations=rows))

        chunks = []
        for batch in (rows[:2], rows[2:]):
            raw = json.dumps(batch).encode()
            payload = zlib.compress(raw)
            digest = sha256(payload).hexdigest()
            (self.public / "blobs" / digest).write_bytes(payload)
            chunks.append(dict(sha256=digest, bytes=len(raw), count=len(batch)))
        archived = dict(decision, effect_declarations_storage=dict(
            codec=EFFECT_DECLARATIONS_CODEC, count=len(rows), chunks=chunks))
        digest = self.write(f"decisions/{filename}", archived)
        wire = (self.public / "decisions" / filename).read_bytes()
        self.after["dispatch"]["decision_sha256"] = digest
        command = json.loads((self.public / "commands" / filename).read_bytes())
        command["dispatch"] = self.after["dispatch"]
        self.write(f"commands/{filename}", command)
        self.write(f"events/{self.after['event_id']}.json", self.after)
        check_dispatch_seal(self.public, self.after, command)
        expanded = dict(decision, effect_declarations=rows)
        self.assertEqual(read_public_decision(self.public, filename), expanded)
        self.assertTrue(public_decision_matches(self.public, wire, archived))
        self.assertTrue(public_decision_matches(self.public, wire, expanded))
        self.assertFalse(public_decision_matches(self.public, wire, dict(decision, effect_declarations=rows[::-1])))

        for path in ("supervision.json", "native-access.json", "agent.toml", "arc-source.json", "supervisor.lock"):
            (self.public / path).touch()
        self.write(f"predictions/{self.before['command_ref']}.json", {})
        (self.public / "learning/cognitive-journal").mkdir()
        self.write(f"learning/cognitive-journal/{self.before['event_id']}-dispatch.json", dict(manifest=self.closed["dispatch"]))
        prefix = self.public / "retained-prefix"
        freeze_prefix(self.public, prefix, [self.before, self.after])
        self.assertEqual((prefix / "decisions" / filename).read_bytes(), wire)
        check_dispatch_seal(prefix, self.after, command)
        self.assertEqual(read_public_decision(prefix, filename), expanded)
        self.assertEqual((prefix / joint).read_bytes(), (self.public / joint).read_bytes())

        (self.public / "blobs" / chunks[0]["sha256"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Frozen effect declaration blob changed"):
            check_dispatch_seal(self.public, self.after, command)
        with self.assertRaisesRegex(ValueError, "Public blob changed"):
            read_public_decision(self.public, filename)
        archived["effect_declarations_storage"]["chunks"] = chunks[1:]
        self.write(f"decisions/{filename}", archived)
        with self.assertRaisesRegex(ValueError, "chunk inventory"):
            read_public_decision(self.public, filename)

    def test_ordered_effect_question_lists_are_lossless_and_sealed(self):
        filename = self.after["command_ref"] + ".json"
        path = f"decisions/{filename}"
        decision = json.loads((self.public / path).read_bytes())
        # Exercise the same linked count-operation envelope as the prefix reader.
        parent = b'{"operation":"CountDistinct","body":{"count_update":{"before_operation":null}}}'
        parent_ref = sha256(parent).hexdigest()
        operation = json.dumps(dict(operation="CountDistinct",
                                    body=dict(count_update=dict(before_operation=parent_ref)))).encode()
        operation_ref = sha256(operation).hexdigest()
        operation_path = Path("learning/operations") / (operation_ref + ".json")
        (self.public / operation_path.parent).mkdir()
        parent_path = operation_path.parent / (parent_ref + ".json")
        (self.public / parent_path).write_bytes(parent)
        (self.public / operation_path).write_bytes(operation)
        decision["effect_declarations"] = [{"output_count_reads": [{"operation": operation_ref}]}]
        reason = "distinguish_effect_definitions"
        definitions = [("c2"*32), ("01"*32), ("c2"*32)]
        queries = definitions[::-1] + ["04"*32]

        def save(values):
            raw = b"".join(bytes.fromhex(value) for value in values)
            digest = sha256(raw).hexdigest()
            (self.public / "blobs" / digest).write_bytes(raw)
            return {"effect_question_list": digest}

        subject, query_refs = save(definitions), save(queries)
        definition_sha, query_sha = subject["effect_question_list"], query_refs["effect_question_list"]
        candidate = dict(reason=reason, subject=subject, comparison_domain=dict(unit="excluded_models", target=subject))
        contract = dict(reason=reason, queries=query_refs, subject=subject)
        archived = dict(effect_question_storage=dict(codec=EFFECT_QUESTION_LIST_CODEC,
                        entries={definition_sha:len(definitions), query_sha:len(queries)}), **decision,
                        task_arbitration=dict(choice=candidate, candidates=[candidate]), question_contracts=[contract])
        digest = self.write(path, archived)
        command = json.loads((self.public / "commands" / filename).read_bytes())
        self.after["dispatch"]["decision_sha256"] = digest
        command["dispatch"] = self.after["dispatch"]
        self.write(f"commands/{filename}", command)
        self.write(f"events/{self.after['event_id']}.json", self.after)
        check_dispatch_seal(self.public, self.after, command)
        wire = (self.public / path).read_bytes()
        logical_candidate = dict(candidate, subject=definitions, comparison_domain=dict(unit="excluded_models", target=definitions))
        logical = dict(decision, task_arbitration=dict(choice=logical_candidate, candidates=[logical_candidate]),
                       question_contracts=[dict(contract, queries=queries, subject=definitions)])
        loaded = read_public_decision(self.public, filename)
        self.assertEqual(loaded, logical)
        self.assertTrue(public_decision_matches(self.public, wire, logical))
        loaded["task_arbitration"]["choice"]["subject"].pop()
        self.assertEqual(loaded["task_arbitration"]["candidates"][0]["subject"], definitions)

        for name in ("supervision.json", "native-access.json", "agent.toml", "arc-source.json", "supervisor.lock"):
            (self.public / name).touch()
        self.write(f"predictions/{self.before['command_ref']}.json", {})
        (self.public / "learning/cognitive-journal").mkdir()
        self.write(f"learning/cognitive-journal/{self.before['event_id']}-dispatch.json", dict(manifest=self.closed["dispatch"]))
        prefix = self.public / "retained-question-prefix"
        freeze_prefix(self.public, prefix, [self.before, self.after])
        self.assertEqual((prefix / path).read_bytes(), wire)
        self.assertEqual((prefix / operation_path).read_bytes(), operation)
        self.assertEqual((prefix / parent_path).read_bytes(), parent)
        self.assertEqual(read_public_decision(prefix, filename), logical)
        check_dispatch_seal(prefix, self.after, command)

        blob = self.public / "blobs" / query_sha
        raw = blob.read_bytes()
        for wrong in (raw[:-1], bytes([raw[0] ^ 1]) + raw[1:]):
            blob.write_bytes(wrong)
            with self.assertRaisesRegex(ValueError, "Frozen effect question list blob changed"):
                check_dispatch_seal(self.public, self.after, command)
            with self.assertRaisesRegex(ValueError, "Public blob changed"):
                read_public_decision(self.public, filename)
        blob.unlink()
        with self.assertRaises(FileNotFoundError):
            read_public_decision(self.public, filename)
        blob.write_bytes(raw)
        broken = deepcopy(archived)
        del broken["question_contracts"][0]["queries"]
        self.write(path, broken)
        with self.assertRaisesRegex(ValueError, "Incomplete effect question list inventory"):
            read_public_decision(self.public, filename)

        self.write(path, logical)
        self.assertEqual(read_public_decision(self.public, filename), logical)

    def test_effect_claim_view_preserves_the_frozen_forecast_and_rejects_changes(self):
        ref = self.after["command_ref"]
        filename = ref + ".json"
        decision_path = f"decisions/{filename}"
        prediction_path = f"predictions/{filename}"
        command_path = f"commands/{filename}"
        decision = json.loads((self.public / decision_path).read_bytes())
        original = json.loads((self.public / prediction_path).read_bytes())
        command = json.loads((self.public / command_path).read_bytes())
        command["prediction_ref"] = ref
        common = dict(holds=True, value=7, channel="color", guard="proven", semantics="sufficient",
                      context=["a", "b"], definition_version="version", semantic_digest="meaning", qualification="scope",
                      port=1, before_ref=self.before["event_id"], window="final", phase=-1, numeric_scope=None,
                      expression=None, definition_reads=["definition"])
        rows = [dict(common, query_ref="first", operand=[6, 2], open_owner=None),
                dict(common, query_ref="second", operand=[6, 7], relation_reads=["read"],
                     output_reads=[], output_revalidation=None, qualification_origin={"event": "e-origin"},
                     parent_predictions=[{"id": "parent"}], joint_prediction=False, residual_omissions=[])]
        inline = {"numeric-scope-example": {"value": 0}, "residual-example": [{"obligation": "q"}]}
        original["predicted_values"] = dict(inline, **{
            "claim-first": dict(common, relation_reads=[], open_owner=None),
            "claim-second": dict(common, relation_reads=["read"], output_reads=[], output_revalidation=None,
                                 qualification_origin={"event": "e-origin"}, parent_predictions=[{"id": "parent"}],
                                 joint_prediction=False, residual_omissions=[]),
        })
        original["query_scope"] = sorted(original["predicted_values"])
        self.write(prediction_path, original)
        self.assertEqual(read_public_prediction(self.public, filename), original)

        chunks = []
        for row in rows:
            raw = json.dumps([row]).encode()
            payload = zlib.compress(raw)
            digest = sha256(payload).hexdigest()
            (self.public / "blobs" / digest).write_bytes(payload)
            chunks.append(dict(sha256=digest, bytes=len(raw), count=1))
        stored = dict(decision, effect_declarations_storage=dict(
            codec=EFFECT_DECLARATIONS_CODEC, count=len(rows), chunks=chunks))
        decision_digest = self.write(decision_path, stored)
        thin = dict(original, predicted_values=inline, effect_claim_view=dict(
            format=EFFECT_CLAIM_VIEW, decision_sha256=decision_digest, count=len(rows)))

        def seal(prediction):
            prediction_digest = self.write(prediction_path, prediction)
            command["dispatch"] = self.after["dispatch"] = dict(
                self.after["dispatch"], decision_sha256=decision_digest, prediction_sha256=prediction_digest)
            self.write(command_path, command)
            self.write(f"events/{self.after['event_id']}.json", self.after)

        seal(thin)
        check_dispatch_seal(self.public, self.after, command)
        self.assertEqual(read_public_prediction(self.public, filename), original)
        self.assertEqual(read_public_decision_and_prediction(self.public, filename),
                         (dict(decision, effect_declarations=rows), original))
        for path in ("supervision.json", "native-access.json", "agent.toml", "arc-source.json", "supervisor.lock"):
            (self.public / path).touch()
        self.write(f"predictions/{self.before['command_ref']}.json", {})
        (self.public / "learning/cognitive-journal").mkdir()
        self.write(f"learning/cognitive-journal/{self.before['event_id']}-dispatch.json", dict(manifest=self.closed["dispatch"]))
        prefix = self.public / "retained-prefix"
        freeze_prefix(self.public, prefix, [self.before, self.after])
        self.assertEqual((prefix / prediction_path).read_bytes(), (self.public / prediction_path).read_bytes())
        check_dispatch_seal(prefix, self.after, command)
        self.assertEqual(read_public_prediction(prefix, filename), original)

        blob = self.public / "blobs" / chunks[0]["sha256"]
        payload = blob.read_bytes()
        blob.unlink()
        with self.assertRaises(FileNotFoundError):
            read_public_prediction(self.public, filename)
        blob.write_bytes((self.public / "blobs" / chunks[1]["sha256"]).read_bytes())
        with self.assertRaisesRegex(ValueError, "Public blob changed"):
            read_public_prediction(self.public, filename)
        blob.write_bytes(payload)

        self.write(decision_path, dict(stored, action={"id": 3}))
        with self.assertRaisesRegex(ValueError, "original sealed decision"):
            read_public_prediction(self.public, filename)
        self.write(decision_path, stored)
        self.write(prediction_path, dict(thin, predicted_values=dict(inline, **{"numeric-scope-example": {"value": 1}})))
        with self.assertRaisesRegex(ValueError, "Frozen prediction changed"):
            read_public_prediction(self.public, filename)
        with self.assertRaisesRegex(ValueError, "Frozen public dispatch changed"):
            check_dispatch_seal(self.public, self.after, command)

        seal(dict(thin, query_scope=sorted(("claim-first", "claim-unrelated", *inline))))
        with self.assertRaisesRegex(ValueError, "differs from its declarations"):
            read_public_prediction(self.public, filename)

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

    def test_window_read_uses_the_original_verified_receipts(self):
        before = {p.relative_to(self.public):p.read_bytes() for p in self.public.rglob("*.json")}
        progress = live_cognitive_progress(self.public, verify_receipts=True, include_windows=True)
        first = group_action_windows(progress, None, {"state": "RUNNING"})
        self.assertEqual(first, group_action_windows(
            live_cognitive_progress(self.public, verify_receipts=True, include_windows=True), None, {"state": "RUNNING"}))
        self.assertEqual(before, {p.relative_to(self.public):p.read_bytes() for p in self.public.rglob("*.json")})
        window, = first["windows"]
        action, = window["actions"]
        self.assertEqual((window["start"], window["end"], window["complete"]), (1, 1, False))
        self.assertEqual(action["command"], self.after["command_ref"])
        self.assertEqual(action["cognition"]["adjudication"]["proof"], self.closed["proof"])
        self.assertEqual(first["termination"]["state"], "running")

    def test_native_observer_emits_transport_window_once_before_absorption(self):
        launch = dict(cognitive_closure_version=32, raw_action_dispatch_version=1, self_diagnosis_version=1)
        self.write("learning/session.json",launch)
        (self.public/"agent.toml").write_text('[environment]\ngame_id="game"\n')
        prev = self.after
        for n in range(3,7):
            prev = self.receipt(n,prev,{"id":1},[[[1,3],[0,2]]])
        ident = window_identity("game",self.after["event_id"],prev["event_id"])
        observed = []
        def publish(path, body):
            path.write_text(json.dumps(body))
            observed.append(path)
        first = PublicWindowObserver(self.public,publish)
        first.observe()
        first.observe()
        resume = PublicWindowObserver(self.public,publish,recovered=True)
        resume.observe()
        path, = observed
        self.assertEqual(path,self.public/"learning/self-diagnosis"/ident/"transport.json")
        result = json.loads(path.read_bytes())
        self.assertEqual(result["cognitive_confirmed"],self.after["event_id"])
        self.assertEqual(result["absorption"],"awaiting_ingestion")
        self.assertEqual(result["end_step"],5)

    def test_computation_diagnosis_receipt_keeps_earlier_window_and_process_interval(self):
        offer = dict(id="review", window="earlier", owner="computation", scope="keys", dependency="inputs",
                     certificate="pairs", generation="process", next_paired_use=8, paired_trials=3, issued_after=12)
        result = dict(offer, request="process/17", observed_use=8, status="one_certified_route")
        body = dict(pressure=dict(computation=dict(generation="process", requests=17)),
                    previous_consumptions=[result])
        pending = {"review": offer}
        self.assertEqual(checked_computation_consumptions(body, pending), [result])
        self.assertFalse(pending)
        for change in (dict(request="process/12"), dict(request="process/18"), dict(certificate="other")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                checked_computation_consumptions(dict(body, previous_consumptions=[dict(result, **change)]),
                                                 {"review": offer})
        with self.assertRaises(ValueError):
            checked_computation_consumptions(dict(body, previous_consumptions=[result, result]), {"review": offer})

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


class FrozenOpenQueryReads(unittest.TestCase):
    def test_adopted_open_quantity_uses_its_frozen_scope_and_original_counterexample(self):
        with TemporaryDirectory() as folder:
            public = Path(folder)
            for name in ("blobs", "events", "predictions"):
                (public / name).mkdir()

            def receipt(ref, before, action, frame):
                raw = json.dumps(dict(game_id="game", guid="session", state="NOT_FINISHED",
                                      levels_completed=0, frame=[frame])).encode()
                digest = sha256(raw).hexdigest()
                (public / "blobs" / digest).write_bytes(raw)
                event = dict(event_id=ref, before_ref=before, command_ref=ref, action=action, response_blob=digest)
                (public / "events" / (ref + ".json")).write_text(json.dumps(event))
                return event

            before = [[0, 3, 0]]
            receipt("before", None, {"id": 0}, before)
            event = receipt("after", "before", {"id": 1}, [[0, 0, 0]])
            template = [[0, 0, 3]]
            instance = semantic_digest(["all-visible-component-count", template])
            channel = "count-" + instance
            key = semantic_digest(["original", 1, channel])
            numeric = dict(family="count", unit="discrete-component", capacity=None, instance=instance,
                           source=dict(template=template, include_displays=True, exclusions=[], visibility=[]))
            q = dict(query_ref="count-output", definition_version="original", port=1, channel=channel,
                     guard="proven", holds=True, open_owner="quantity-rule", numeric_scope=key, value=2,
                     window="final", expression=dict(kind="typed_before_rows", family="count"))
            decision = dict(adopted_proofs=[dict(query_ref=q["query_ref"])], question_contracts=[],
                            effect_declarations=[q])
            row = dict(query_ref=q["query_ref"], status="refuted", applicability="applicable",
                       event="after", raw_value=0, raw_effect=False, observable=True)
            check = dict(effect_query_checks=[row])
            values = {"numeric-scope-" + key: numeric, "claim-" + q["query_ref"]: dict(numeric_scope=key)}
            prediction = public / "predictions/after.json"
            prediction.write_text(json.dumps(dict(predicted_values=values)))

            with patch("scripts.v14_public_validation.check_open_effect_value") as evaluate:
                self.assertEqual(required_open_refutations(public, event, decision, check), {"original": [q]})
                self.assertEqual(evaluate.call_args.kwargs["numeric_scope"], numeric)
                row["raw_value"] = 1
                with self.assertRaisesRegex(ValueError, "differs from its original reading"):
                    required_open_refutations(public, event, decision, check)
                del values["numeric-scope-" + key]
                prediction.write_text(json.dumps(dict(predicted_values=values)))
                with self.assertRaisesRegex(ValueError, "lost its original frozen observation scope"):
                    required_open_refutations(public, event, decision, check)

    def test_decidable_frozen_query_cannot_remain_unread_after_refit(self):
        with TemporaryDirectory() as folder:
            public = Path(folder)
            frame = [[0, 1, 0, 4]]
            prior = json.dumps(dict(frame=[frame])).encode()
            digest = sha256(prior).hexdigest()
            scope_path = public / "learning/guard-proofs/guard"
            for directory in (public / "blobs", public / "events", scope_path):
                directory.mkdir(parents=True)
            (public / "blobs" / digest).write_bytes(prior)
            (public / "events/before.json").write_text(json.dumps(dict(
                before_ref=None, action={"id": 0}, event_id="before", response_blob=digest)))
            action = {"id": 1}
            origin = dict(event_id="original", before_ref="before", action=action)
            current = dict(event_id="trigger", sequence=3)
            active = dict(kind="component_color", position=[3, 0], offsets=[[0, 0]], color=7)
            meaning = dict(feasible=True, conditions=[active])
            fit = dict(replacement="revised", meaning=meaning, domain=dict(feasible=True, meaning=semantic_digest(meaning)),
                       branches=[dict(scope="guard")])
            operand = [[1, 0, 1]]
            scope = dict(channel="pigment-1-0", binding=semantic_digest(operand), window="final", phase=-1)
            q = dict(query_ref="frozen", channel=scope["channel"], phase=-1, window="final", operand=operand,
                     semantics="sufficient", port=1, value=7)
            role = dict(family="pigment", support=operand, query_input={k: scope[k] for k in ("channel", "binding")})
            corpus = dict(events=["original"], operands=[dict(before="before", roles=[role], default=None)])
            (scope_path / "input.json").write_text(json.dumps(corpus))
            row = dict(id=semantic_digest(["open-query-recomputation", "trigger", "frozen", "revised"]),
                       kind="original_query_recomputation", event="trigger", cutoff=3, source="original",
                       before="before", action=action, query="frozen", previous_version="old", version="revised",
                       meaning=fit["domain"]["meaning"], scope=scope, semantics="sufficient", original=7,
                       status="inapplicable", truth="disproven", value=None)

            def check(result, query=q, *, strict=True):
                checked_open_query_read(public, current, origin, fit, query, result, "old",
                                        watched=True, frozen_guard=strict)

            check(row)
            check(dict(row, status="absent", semantics="total"), dict(q, semantics="total"))
            pending = dict(row, status="unresolved", truth="unknown_truth")
            check(pending, strict=False)
            with self.assertRaisesRegex(ValueError, "hid an exclusion"):
                check(pending)
            with self.assertRaisesRegex(ValueError, "original input availability"):
                check(dict(pending, status="unresolved_binding"))
            with self.assertRaisesRegex(ValueError, "recorded visual operand"):
                role["query_input"]["binding"] = "altered"
                (scope_path / "input.json").write_text(json.dumps(corpus))
                check(dict(pending, status="unresolved_binding"))

            (scope_path / "input.json").write_text(json.dumps(dict(events=[], operands=[])))
            check(dict(pending, status="unresolved_binding"))

    def test_published_consumer_cannot_report_unknown_under_its_success_reason(self):
        meaning = dict(feasible=True, conditions=[])
        fit = dict(replacement="revised", meaning=meaning)
        result = dict(version="revised", meaning=semantic_digest(meaning), feasible=True,
                      reason="published_joint_effects", truth="unknown_truth")
        with self.assertRaisesRegex(ValueError, "changed the published evaluation result"):
            checked_revised_consumer(None, None, fit, None, result)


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
