import copy
import hashlib
import unittest

from scripts.v14_public_validation import (
    action_object_observation, checked_action_object_contract_version, checked_action_object_history_distinction,
    checked_action_object_reads, checked_action_object_unit, checked_phase_response_observation, checked_receipt_endpoint_reuse,
    checked_sequence_phase_dependencies, receipt_endpoint_reuse_at_dispatch, semantic_digest,
)


class ActionObjectEvidenceTest(unittest.TestCase):
    def packet(self, sequence, action, frames):
        event = dict(event_id=f"event-{sequence}", before_ref=f"event-{sequence-1}", sequence=sequence,
                     command_ref=f"command-{sequence}", action={"id": action}, response_blob=f"blob-{sequence}")
        response = dict(game_id="synthetic", guid="session", frame=frames, state="NOT_FINISHED",
                        levels_completed=0, win_levels=2, available_actions=[1, 2], full_reset=False)
        return event, response

    def test_joint_role_use_requires_original_scope_and_complete_command(self):
        command = {"id": 6, "x": 4, "y": 7}
        first, second = [1, 2], [3, 4]
        left, right = dict(removed=[first], added=[[2, 2]]), dict(removed=[second], added=[[4, 4]])
        shared = dict(removed=[], added=[])
        scope = ("public-side", "joint-role")
        role = dict(origin=first, expected=[[[2, 2]], []], version="proof-3", issued_at="receipt-3", issued_sequence=3)
        units = {"receipt-2": dict(role_interpretations={scope: role},
                                   observation=dict(source=dict(event="receipt-2", before="receipt-1"),
                                                    initial=dict(unit="original-unit")))}
        premise = dict(training="receipt-2", training_before="receipt-1", context=scope[0], action=command, joint={},
                       cases=[dict(origin=first, forecast="predicted", changes=[left, shared]),
                              dict(origin=[6, 8], forecast="unread", changes=None),
                              dict(origin=second, forecast="predicted", changes=[right, shared])])
        read = dict(source="receipt-2", unit="original-unit", version="proof-3", issued_at="receipt-3",
                    before_ref="receipt-3", action=command, context=scope[0], scope=scope[1],
                    origin=first, expected=role["expected"], reads=["receipt-1", "receipt-2", "receipt-3"])
        distinction = dict(command=command, origins=[first, second], cohort=1, left=left, right=right,
                           changed_cohorts=[1], shared_cohorts=[2])
        probe = dict(scope=scope[1], premise=premise, validation=dict(origin=first),
                     action_object=dict(distinction=distinction, read=read))
        contract = dict(question="obligation", role_binding_probe=probe)
        decision = dict(question_contracts=[contract], task_arbitration=dict(candidates=[
            dict(question="obligation", action=command, role_binding_probe=probe)]))
        prediction = dict(event_reads=read["reads"], predicted_values={"question-obligation": contract})
        event = dict(event_id="receipt-4", before_ref="receipt-3", action=command, sequence=4, response_blob="raw-confirmation")
        answer = dict(event="receipt-4", scope=scope[1], window=dict(readable=True), anchors=[[[4, 4]], []])
        use, = checked_action_object_reads({}, decision, prediction, event, {}, copy.deepcopy(units),
                                           dynamic_interpretations=True, role_bindings={"obligation": answer})
        self.assertEqual((use["version"], use["result"], use["response_blob"]), ("proof-3", "refuted", "raw-confirmation"))
        unread = dict(answer, window=dict(readable=False))
        self.assertEqual(checked_action_object_reads({}, decision, prediction, event, {}, copy.deepcopy(units),
                         dynamic_interpretations=True, role_bindings={"obligation": unread}), [])
        for altered in (None, dict(distinction, command=dict(command, x=5)), dict(distinction, shared_cohorts=[])):
            corrupted = copy.deepcopy(decision)
            corrupted["question_contracts"][0]["role_binding_probe"]["action_object"]["distinction"] = altered
            with self.assertRaisesRegex(ValueError, "original action–object interpretation"):
                checked_action_object_reads({}, corrupted, prediction, event, {}, copy.deepcopy(units),
                                            dynamic_interpretations=True, role_bindings={"obligation": answer})

    def test_history_distinction_reconstructs_the_observed_outputs(self):
        from tests.bench.v14_program_process import public_context

        scene, changed = [[0, 0], [0, 0]], [[4, 0], [0, 0]]
        observations = [self.packet(i, action, [image]) for i, (action, image) in enumerate(
            [(0, scene), (1, scene), (2, changed), (0, scene), (1, scene), (2, scene)], 1)]
        rows = {e["event_id"]: (dict(e, completion="confirmed"), packet) for e, packet in observations}
        left, right = "event-3", "event-6"
        event = rows[right][0]
        context = public_context(rows["event-5"][1])
        scope = dict(width=1, receipts=False)
        witness = dict(command=dict(id=2), context=context, scope=scope, history=[[1, -1, -1]],
                       left=dict(event=left, before="event-2", output=[public_context(rows[left][1]), "NOT_FINISHED", False]),
                       right=dict(event=right, before="event-5", output=[context, "NOT_FINISHED", False]))
        refinement = dict(context=context, evidence=[left, right], before_width=1, before_receipts=False, distinction=witness)
        self.assertEqual(checked_action_object_history_distinction(event, refinement, rows.__getitem__, scope), witness)
        with self.assertRaisesRegex(ValueError, "two original public responses"):
            checked_action_object_history_distinction(event, dict(refinement, distinction=None), rows.__getitem__, scope)

    def test_missing_endpoint_reuse_session_version_cannot_disable_a_sealed_requirement(self):
        decision = {"receipt_endpoint_reuse_version": 1}
        session = {"receipt_endpoint_reuse_version": 1, "frozen": False}
        self.assertTrue(receipt_endpoint_reuse_at_dispatch(decision, session))
        with self.assertRaisesRegex(ValueError, "version differs between the sealed decision and session"):
            receipt_endpoint_reuse_at_dispatch(decision, {"frozen": False})
        with self.assertRaisesRegex(ValueError, "version differs between the sealed decision and session"):
            receipt_endpoint_reuse_at_dispatch({}, session)
        with self.assertRaisesRegex(ValueError, "version differs between the sealed decision and session"):
            receipt_endpoint_reuse_at_dispatch({"receipt_endpoint_reuse_version": True}, session)
        self.assertFalse(receipt_endpoint_reuse_at_dispatch(decision, dict(session, frozen=True)))
        self.assertFalse(receipt_endpoint_reuse_at_dispatch({}, {}))
        self.assertFalse(receipt_endpoint_reuse_at_dispatch({"receipt_endpoint_reuse_version": 0}, {}))

    def test_session_downgrade_cannot_disable_a_sealed_action_object_version(self):
        checked_action_object_contract_version({}, 4)
        checked_action_object_contract_version({"action_object_contract_version": 5}, 5)
        for decision, version in (({}, 5), ({"action_object_contract_version": 5}, 4),
                                  ({"action_object_contract_version": 5.0}, 5)):
            with self.subTest(decision=decision, version=version), self.assertRaisesRegex(ValueError, "sealed decision"):
                checked_action_object_contract_version(decision, version)

    def test_receipt_endpoint_reuse_checks_original_inputs_and_both_reader_results(self):
        base = [[0, 0], [0, 0]]
        pulse = [[0, 0], [3, 0]]
        previous = self.packet(2, 1, [pulse, base])
        event, response = self.packet(3, 2, [pulse, pulse, base])
        scope = semantic_digest(dict(shape=[2, 2], points=[[0, 1]], initial="00", response=["03", "03", "00"]))
        summary = dict(scope=scope, shape=[2, 2], point_count=1, scope_digest=semantic_digest([[0, 1]]),
                       phases=[dict(phase=i, digest=hashlib.sha256(bytes([value])).hexdigest(), changed=int(value != 0))
                               for i, value in enumerate([3, 3, 0])],
                       final_recovery=True, causal_status="unresolved")
        check = dict(public_relation_feedback=dict(phase_response=summary))
        phase_read = checked_phase_response_observation(check, event, previous[1], response)
        observation = action_object_observation(event, previous, response, "decision-3")
        check["action_object_unit"] = dict(observation, contract_version=1, revisions=[])
        units = {}
        checked_action_object_unit(check, {}, previous, event, response, "decision-3", {}, units)
        source = units[event["event_id"]]["observation"]

        def edits(data, changed):
            return dict(changed=changed, held=4-changed, edits=hashlib.sha256(data).hexdigest())

        phases = [dict(phase=i, extent=[2, 2], alignment="aligned", from_before=reading)
                  for i, reading in enumerate([edits(bytes([0, 1, 0, 3]), 1)]*2 + [edits(b"", 0)])]
        proof = semantic_digest(dict(schema_version=1, event="event-3", before="event-2", before_phase=1,
                                     before_response="blob-2", response="blob-3", pre_action_cutoff=2, observed_at=3,
                                     boundary="continuous", phases=phases))
        reads = [dict(reader="phase_response_summary", proof=proof, result=scope),
                 dict(reader="action_object_observation", proof=proof, result=semantic_digest(source["phases"]))]
        reuse = dict(schema_version=1, event="event-3", before="event-2", before_phase=1, proof=proof, readers=reads)
        check["receipt_endpoint_reuse"] = reuse
        self.assertEqual(checked_receipt_endpoint_reuse(check, source, phase_read, 1), reuse)
        for changed in (None, dict(reuse, proof="old-contents"), dict(reuse, before_phase=0), dict(reuse, readers=reads[:1]),
                        dict(reuse, readers=[dict(reads[0], result="foreign-scope"), reads[1]])):
            tampered = dict(check)
            if changed is None:
                del tampered["receipt_endpoint_reuse"]
            else:
                tampered["receipt_endpoint_reuse"] = changed
            with self.assertRaisesRegex(ValueError, "Shared endpoint proof"):
                checked_receipt_endpoint_reuse(tampered, source, phase_read, 1)
        self.assertIsNone(checked_receipt_endpoint_reuse({}, source, None, 1))
        with self.assertRaisesRegex(ValueError, "Shared endpoint proof"):
            checked_receipt_endpoint_reuse(check, source, None, 1)

    def test_immutable_observation_and_prospectively_separated_revisions(self):
        initial = [[0, 0], [0, 0]]
        changed = [[0, 0], [3, 0]]
        reset = self.packet(1, 0, [initial])
        first, before = self.packet(2, 1, [changed, initial])
        second, response = self.packet(3, 2, [changed, initial])

        observation = action_object_observation(first, reset, before, "decision-2")
        self.assertEqual([p["adjacent"]["changed"] for p in observation["phases"]], [1, 1])
        self.assertEqual([p["from_before"]["changed"] for p in observation["phases"]], [1, 0])
        first_check = {"action_object_unit": dict(observation, contract_version=1, revisions=[])}
        units = {}
        self.assertEqual(checked_action_object_unit(first_check, {}, reset, first, before, "decision-2", {}, units),
                         {"observations": 1})

        next_observation = action_object_observation(second, (first, before), response, "decision-3")
        check = {"action_object_unit": dict(next_observation, contract_version=1, revisions=[])}
        outcome = ("resolved", "phase_predictions_distinguished")
        source, trigger, question, scope = first["event_id"], second["event_id"], "phase-question", "scope"
        resolved = dict(values=["03", "00"],
                        verdicts=[{"kind": "scene_invariant", "version": "scene", "result": "supported"},
                                  {"kind": "current_command", "version": "command", "result": "refuted"}])
        decision = {"question_contracts": [dict(question=question, public_query={
            "kind": "phase_response_contrast", "scope": scope, "sources": [{"event": source}],
        })]}
        check["question_settlement"] = {"questions": [dict(question=question, observed=resolved)]}

        for target, original in [(first, observation), (second, next_observation)]:
            ref = target["event_id"]
            evidence = dict(kind="phase_response_distinction", source=ref, work=semantic_digest([trigger, question, scope, ref]),
                            scope=scope, question=question, reference_events=[source], observed_values=resolved["values"],
                            verdicts=resolved["verdicts"], dependencies=[question, "scene", "command", source])
            body = dict(unit=original["initial"]["unit"], previous=original["initial"]["version"], source=ref,
                        issued_at=trigger, issued_sequence=3, pre_action_cutoff=target["sequence"]-1,
                        source_reads=sorted([target["before_ref"], ref]), evidence=evidence)
            check["action_object_unit"]["revisions"].append(dict(body, version=semantic_digest(body)))

        self.assertEqual(checked_action_object_unit(check, decision, (first,before), second, response, "decision-3",
                                                   {question: outcome}, copy.deepcopy(units)),
                         {"observations": 1, "phase_response_distinction": 2})
        self.assertEqual(first_check["action_object_unit"]["revisions"], [])
        for corrupt in ("removed_unit", "future_precondition", "removed_historical_version"):
            modified = copy.deepcopy(check)
            if corrupt == "removed_unit":
                del modified["action_object_unit"]
            elif corrupt == "future_precondition":
                modified["action_object_unit"]["revisions"][0]["source_reads"].append(trigger)
            else:
                del modified["action_object_unit"]["revisions"][0]
            with self.assertRaisesRegex(ValueError, "independently rechecked versions"):
                checked_action_object_unit(modified, decision, (first,before), second, response, "decision-3",
                                           {question: outcome}, copy.deepcopy(units))


    def test_joint_role_explanation_rejects_a_mixed_assignment(self):
        frame=[[0,0],[0,0]]
        reset=self.packet(1,0,[frame])
        original=self.packet(2,1,[frame])
        event,response=self.packet(3,1,[frame])
        units={}
        initial=action_object_observation(original[0],reset,original[1],"decision-2")
        checked_action_object_unit({"action_object_unit":dict(initial,contract_version=1,revisions=[])},
                                   {},reset,*original,"decision-2",{},units)
        current=action_object_observation(event,original,response,"decision-3")
        training,trigger,question,scope="event-2","event-3","role-question","role-scope"
        cases=[dict(origin=[0,0],forecast="predicted",changes=[dict(removed=[[0,0]],added=[[1,0]])]),
               dict(origin=[0,1],forecast="predicted",changes=[dict(removed=[[0,1]],added=[[1,1]])])]
        history=dict(definition="history-v1",value=[1])
        ports=[dict(cohort=1,offset=[0,0],delta=[1,0]),dict(cohort=2,offset=[1,0],delta=[0,1])]
        joint=dict(ports=ports,cohorts=[{"template":[[0,0,1]]},{"template":[[0,0,2]]}])
        probe=dict(scope=scope, premise=dict(history=history,cases=cases,joint=joint,version="role-definition",
                   training=training,training_before="event-1",action=event["action"]),
                   reads=["event-1",training],validation=None)
        observed=dict(event=trigger,scope=scope,window=dict(readable=True,index=0),compatible=[[0,0]],
                      refuted=[[0,1]],anchors=[[[1,0]],[[1,1]]],status="distinguished")
        assignments=[
            dict(origin=[0,0],assignments=[dict(cohort=1,anchor=[0,0],delta=[1,0]),
                                           dict(cohort=2,anchor=[1,0],delta=[0,1])],
                 changes=cases[0]["changes"],reading="compatible"),
            dict(origin=[0,1],assignments=[dict(cohort=1,anchor=[0,1],delta=[1,0]),
                                           dict(cohort=2,anchor=[1,1],delta=[0,1])],
                 changes=cases[1]["changes"],reading="refuted"),
        ]
        revisions = []
        for source,block in [(training,initial),(trigger,current)]:
            body=dict(unit=block["initial"]["unit"],previous=block["initial"]["version"],source=source,issued_at=trigger,
                      issued_sequence=3,pre_action_cutoff=block["source"]["pre_action_cutoff"],
                      source_reads=sorted([source,block["source"]["before"]]),
                      evidence=dict(kind="joint_object_role_interpretation",source=source,
                                    work=semantic_digest([trigger,question,scope,source]),scope=scope,question=question,
                                    training=training,definition="role-definition",command=event["action"],history=history,
                                    cohorts=joint["cohorts"],phase=0,assignments=assignments,observed_anchors=observed["anchors"],
                                    status="distinguished",dependencies=["event-1",training,"role-definition",question]))
            revisions.append(dict(body,version=semantic_digest(body)))
        decision={"question_contracts":[dict(question=question,role_binding_probe=probe)]}
        check={"action_object_unit":dict(current,contract_version=1,revisions=revisions)}
        self.assertEqual(checked_action_object_unit(check,decision,original,event,response,"decision-3",{},copy.deepcopy(units),
                                                   role_bindings={question:observed}),
                         {"observations":1,"joint_object_role_interpretation":2})
        altered=copy.deepcopy(check)
        evidence=altered["action_object_unit"]["revisions"][0]["evidence"]
        evidence["assignments"][0]["assignments"][1]["anchor"]=[1,1]
        with self.assertRaisesRegex(ValueError,"independently rechecked versions"):
            checked_action_object_unit(altered,decision,original,event,response,"decision-3",{},copy.deepcopy(units),
                                       role_bindings={question:observed})

    def test_temporal_sources_precede_a_later_reader_and_stop_at_reset(self):
        final = [[0, 0], [0, 0]]
        transient = [[0, 0], [7, 0]]
        confirmations = [
            self.packet(1, 0, [final]),
            self.packet(2, 1, [transient,final]),
            self.packet(3, 2, [transient,final]),
            self.packet(4, 1, [final]),
            self.packet(5, 0, [final]),
            self.packet(6, 2, [final]),
        ]
        candidates = [dict(event="event-2", phase=0, qualification="possible_history_input"),
                      dict(event="event-3", phase=0, qualification="possible_history_input")]
        effect = dict(family="pigment", before=[[0,1,0]])
        origin = dict(event_ref="event-4",effects=[effect],action={"id": 1},possible_phase_sources=candidates)
        after = dict(event_ref="event-6",effects=[effect],action={"id": 2})
        corpus = dict(obligations=[],scopes=[dict(steps=[origin,after])],
                      phase_dependencies=[dict(event="event-4",before="event-3",candidates=candidates)])
        self.assertEqual(checked_sequence_phase_dependencies(corpus,confirmations),1)
        tampered = copy.deepcopy(corpus)
        tampered["scopes"][0]["steps"][0]["possible_phase_sources"] = candidates[1:]
        tampered["phase_dependencies"][0]["candidates"] = candidates[1:]
        with self.assertRaisesRegex(ValueError,"lost a possible earlier phase source"):
            checked_sequence_phase_dependencies(tampered,confirmations)


if __name__ == "__main__":
    unittest.main()
