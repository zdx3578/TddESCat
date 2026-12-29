from copy import deepcopy
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import (
    checked_independent_dispatch, checked_open_effect_fits, checked_original_program_output,
    checked_program_condition, checked_program_interface_confirmation,
    checked_program_interface_use, checked_query_contracts, checked_question_outcomes, read_public_program_input,
    checked_revised_endpoint_fits, checked_support_relations, open_work_roots, required_endpoint_revisions, required_open_refutations,
    output_observation_proofs, receipt_window_counts, required_program_condition, semantic_digest, support_preparation_ports,
    checked_receipt_learning, checked_stationary_spatial_effects, circuit_prediction_changed, record_learning_change,
)
from tests.bench.v14_numeric_process import checked_endpoint_windows
from tests.bench.v14_construction_process import checked_guard_input_information
from tests.bench.check_real_public import comparison_scores, frozen_history_priority, frozen_offer_ranking
from tests.bench.v14_computation_process import (
    check_measured_history_probe, check_required_history_cells, check_required_history_protocols,
    checked_circuit_weight_read, checked_controlled_history_read,
    checked_current_effect_learning, checked_current_output_learning, checked_effect_projection, checked_history_fit_discrepancy,
    checked_history_preparation, checked_later_history_counterexample, frame_identity,
    checked_control_output_reads, checked_mapped_observation, checked_output_abstraction, checked_output_revision, checked_predictive_change,
    checked_query_output_information, checked_receipt_predictive_change, checked_refined_effect_partitions,
    checked_effect_history, checked_output_selection, checked_public_output_lineage, digest, effect_evidence_scope, effect_input_scope,
    effect_view_identity, align_effect_targets, lift_effect_mapping, lift_effect_view, planned_effect_refinements,
    same_effect_partition,
    frozen_control_output_views, frozen_effect_query_views, frozen_event_mass_verifier, frozen_experiment_output_views,
    frozen_predictive_partitions,
    historical_output, history_test_definition, information, mapped_repair_scope, public_phase_contract,
    raw_class, response_context, training,
)
from tests.bench.v14_policy_evidence import macro_control_channels
from tests.bench.v14_surprise_evidence import checked_numeric_effect_errors, literal_numeric_ports


class QuestionEvidenceTest(unittest.TestCase):
    def test_fresh_round_protects_a_legal_unvisited_command_from_scope_multiplicity(self):
        repeated = [dict(action={"id": 1}, source="endpoint", question=f"effect-{i}",
                         unit="excluded_models", separation=1, comparison_scope=f"scope-{i}",
                         unvisited=False, control=False)
                    for i in range(4)]
        unvisited = dict(action={"id": 2}, source="base", question="unvisited",
                         unit="public_coverage", comparison_scope="coverage", unvisited=True, control=False)
        offers = repeated + [unvisited]
        ready = {offer["question"] for offer in offers}
        self.assertEqual(frozen_offer_ranking(offers, ready, 1)[0], repeated[0])
        self.assertEqual(frozen_offer_ranking(offers, ready, 1, arbitration={"coverage_start": True})[0], unvisited)

    def test_goal_comparison_retains_incomparable_worst_case_results(self):
        rows = [dict(goal=dict(guaranteed=steps, domain="goal"),
                     science=dict(status="compared", domain="evidence", guaranteed=exclusions))
                for steps, exclusions in ((2, 1), (3, 3), (4, 2), (2, 1), (3, 0), (3, 4))]
        self.assertEqual(comparison_scores(rows, [], tradeoffs=True),
                         ("goal_and_guaranteed_exclusions", [1, 0, 0, 1, 0, 1]))
        rows[3]["science"]["domain"] = "another scope"
        self.assertEqual(comparison_scores(rows, [], tradeoffs=True)[0], "guaranteed_actions")

    def test_controlled_condition_needs_a_verified_preparation_and_all_ordered_frames(self):
        from scripts.v14_public_validation import checked_condition_comparison

        source = [[1,0],[0,0]]
        final = [[2,0],[0,0]]
        original = dict(frame=[source],state="NOT_FINISHED",game_id="game",guid="episode",
                        levels_completed=0,available_actions=[1,2])
        prior = dict(original,frame=[final])
        prep_action, tested_action = {"id":1},{"id":2}
        event = dict(event_id="later",before_ref="prep",sequence=5,action=tested_action)
        seed = dict(event_id="seed",before_ref="seed-before",sequence=2,action=tested_action)
        received = dict(event_id="prep",before_ref="before",sequence=4,action=prep_action)
        history = {"seed":(seed,original), "seed-before":({},original), "before":({},original), "prep":(received,prior)}
        preparation = dict(event="prep",before="before",scope="scope",query="color-query",version="color-version",
                           reads=["before","prep","training"])
        candidate = dict(preparation=preparation,origin="controlled_preparation",changed_conditions=1,seed="seed",
                         condition=dict(point=[0,0],pixels=1,pigments=[1,2]),certificate=None,action=tested_action,
                         strength=0,source_confidence=dict(origin="seed",response=dict(grade="seed_only"),contracts=[]))
        choice = dict(stage="one_condition",seed="seed",action=tested_action,condition=candidate["condition"],
                      source_confidence=candidate["source_confidence"],reads=preparation["reads"],
                      condition_comparison=dict(candidates=[candidate],shared=False,selected="seed"))
        decision = dict(task_arbitration=dict(scientific_questions={}),effect_comparison=choice)
        previous = dict(adopted_proofs=[dict(kind="effect",query_ref="color-query")],
                        effect_declarations=[dict(query_ref="color-query",channel="pigment-0-0",window="final",
                            before_ref="before",action=prep_action,operand=[[0,0,1]],value=2,
                            definition_version="color-version",reads=["training"])])
        control = dict(event="prep",scope="scope",participation="dispatch",status="supported",grant="valid",
                       source_outside=True,ports=[dict(query="color-query",status="supported")])

        def verify(read, *, verified=True):
            checked_condition_comparison(decision,event,read,history.__getitem__,decision_at={"prep":previous}.__getitem__,
                prediction=dict(event_reads=preparation["reads"]),preceding_control=dict(receipt=control,verified=verified))

        verify(prior)
        with self.assertRaisesRegex(ValueError,"qualified preparation"):
            verify(prior,verified=False)
        with self.assertRaisesRegex(ValueError,"outside the proved condition"):
            verify(dict(prior,frame=[[[2,4],[0,0]],final]))

    def test_control_stability_uses_the_scope_representative_and_raw_readability(self):
        from scripts.v14_public_validation import record_control_scope_outcomes

        use = dict(scope="scope",definition={"owner":"relation"})
        decision = dict(question_contracts=[dict(question=q,control_use=use) for q in ("main","alias")])
        prior = {"frame":[[[1]]]}
        def answers(status, group, *, independent=True, verified=True):
            row = dict(representative="main",status=status,source_outside=independent,group=group,grant=None,
                       scope=use["scope"],event=group)
            return {q:dict(receipt=row,verified=verified) for q in ("main","alias")}

        tallies = {}
        record_control_scope_outcomes(tallies,answers("supported","new"),decision,prior)
        record_control_scope_outcomes(tallies,answers("supported","old",independent=False),decision,prior)
        record_control_scope_outcomes(tallies,answers("unread","unknown"),decision,prior)
        record_control_scope_outcomes(tallies,answers("refuted","no-proof",verified=False),decision,prior)
        row = tallies["scope"]
        self.assertEqual(row["counts"],dict(attempts=4,supported=1,training_group_readable=1,unread=1,unverified=1))
        self.assertEqual(row["groups"],{"new"})
        self.assertEqual(len(row["backgrounds"]),1)
        self.assertEqual([o["receipt"]["event"] for o in row["outcomes"]], ["new", "old", "unknown", "no-proof"])
        self.assertTrue(all(o["receipt"]["scope"] == use["scope"] for o in row["outcomes"]))

    def test_construction_probe_reads_the_original_hold_and_every_frozen_phase(self):
        action = {"id":1}
        before = [[1,0],[0,3]]
        prior = dict(frame=[before],state="NOT_FINISHED",game_id="game",guid="session",
                     levels_completed=0,available_actions=[1])
        original = dict(event_id="source",before_ref="source-before",sequence=2,action=action,response_blob="source-response")
        event = dict(event_id="new",before_ref="before",sequence=4,action=action)
        response = dict(prior,frame=[[[1,0],[0,4]],before])
        scope = dict(window="final",phase=-1,comparison="pre_action",extent=[2,2],points=[[0,0],[1,1]])
        binding = dict(colors=[1,3],source_contract="held-output")
        domain = ["game",0,[2,2]]
        family = digest([domain,[1,-1,-1],scope,{"colors":[1,3]}])
        query = digest(["construction_read",scope,binding["source_contract"]])
        origin = "construction-source/"+semantic_digest(["source",query])
        training = dict(kind="construction_source",event="source",before="source-before",cutoff=2,action=action,
                        response=original["response_blob"],group="source",domain=domain,source_query=query,
                        question_family=family,family_version=1,read_scope=scope,before_binding=binding,
                        answer="held",reason="aligned")
        source_check = dict(public_relation_feedback=dict(confirmation_group="source",residual_questions=[],
                            construction_sources=[dict(id=origin,origin=training)]))
        expected = [dict(query_ref="q1",definition="d1",value=3),dict(query_ref="q2",definition="d2",value=4)]
        probe_id = digest([family,sorted(digest([p["definition"],p["value"]]) for p in expected)])
        subject = "effect_discrimination"
        question = semantic_digest([subject,probe_id])
        probe = dict(id=probe_id,version=1,question_family=family,before_ref="before",action=action,origin=origin,
                     scope=scope,binding=binding,expected=expected,training=["source","source-before"],source_group="source")
        contract = dict(source=subject,reason="observe_construction_source",question=question,before_ref="before",
                        subject=family,action=action,queries=["q1","q2"],construction_probe=probe)
        claims = [dict(p,before_ref="before",action=action,guard="proven",holds=True,window="final",
                       phase=-1,operand=[[0,0,1],[1,1,3]]) for p in expected]
        values = {"claim-"+q["query_ref"]:q for q in claims}
        values["question-"+question] = contract
        prediction = dict(predicted_values=values,query_scope=sorted(values),event_reads=["source-before","source","before"])
        decision = dict(question_contracts=[contract],effect_declarations=claims,
                        task_arbitration=dict(candidates=[dict(contract,ready=True)]))
        answer = dict(event="new",origin=origin,status="changed",independent=True,phases=[0,1],
                      reads=["101b6df5304ea1859544218e7cef4dfb421b0c9957dab738f840b1da934fa4cc",
                             "57d38e1db350d677891defd4c55c595531d583d18f4194834705832a3683b61d"])
        row = dict(contract,attempted=True,event="new",status="resolved",reason="construction_hold_refuted",
                   construction=answer)
        receipts = {"source":(original,prior),"source-before":(dict(event_id="source-before"),prior)}

        def audit(material, *, packet=response, frozen=prediction):
            check = dict(question_settlement=dict(questions=[material]))
            return checked_question_outcomes(decision,check,event,prior,packet,(),(),prediction=frozen,
                                             receipt=receipts.__getitem__,check_at={"source":source_check}.__getitem__)

        self.assertEqual(audit(row),{question:("resolved","construction_hold_refuted")})
        unaligned = dict(response,frame=[[[1]],before])
        unread = dict(row,status="pending",reason="construction_read_unavailable",
                      construction=dict(answer,reads=[],status="unread"))
        self.assertEqual(audit(unread,packet=unaligned),{question:("pending","construction_read_unavailable")})
        with self.assertRaisesRegex(ValueError,"ordered phase"):
            audit(dict(row,construction=dict(answer,reads=answer["reads"][1:])))
        with self.assertRaisesRegex(ValueError,"frozen competitor"):
            audit(row,frozen=dict(prediction,query_scope=["claim-q1","question-"+question]))

    def test_typed_control_validation_requires_one_held_out_receipt_for_all_ports(self):
        from scripts.v14_public_validation import checked_typed_control_validations

        marker = dict(version=1, definitions=["motion", "resource"])
        joint = dict(row=[0, -5, 40])
        claims = [dict(port=port, definition=definition, qualification="scope", query_ref=f"output-{port}",
                       expression=dict(joint_output=marker), joint_prediction=joint, output_reads=[{}],
                       semantics="sufficient", guard="proven", holds=True, output_revalidation=[],
                       qualification_origin=dict(read_count=1), reads=["training"], context="scene",
                       definition_version="joint", semantic_digest="joint-version", predicate="guard",
                       action=self.action, before_ref=self.event["before_ref"])
                  for port, definition in enumerate(marker["definitions"], 1)]
        queries = {q["query_ref"]: q for q in claims}
        subject = ["typed_effect_control", [[q["port"], q["definition"], q["qualification"]] for q in claims]]
        reason = "validate_typed_effect_control"
        question = semantic_digest(["effect_discrimination", subject])
        contract = dict(question=question, source="effect_discrimination", subject=subject, reason=reason,
                        queries=list(queries), action=self.action, before_ref=self.event["before_ref"])
        offer = dict(contract, control=False, validation_queries=list(queries))
        decision = dict(question_contracts=[contract], task_arbitration=dict(candidates=[offer]))
        ref = self.event["event_id"]
        updates = {(q["definition"], q["qualification"]): dict(status="supported", event=ref,
                    control_validation=dict(event=ref, query=q["query_ref"])) for q in claims}

        def audit(updates, groups=None):
            results = {}
            checked_typed_control_validations(decision, queries, {}, updates, self.event,
                                              {} if groups is None else groups, results)
            return results[question]

        validated = ("resolved", "effect_control_validated")
        unread = ("pending", "effect_control_unread")
        self.assertEqual(audit(updates), validated)
        self.assertEqual(audit({("motion", "scope"): updates["motion", "scope"]}), unread)
        self.assertEqual(audit(updates, {ref: "training"}), ("pending", "effect_control_training_group"))
        wrong = dict(updates)
        wrong["resource", "scope"] = dict(event=ref, status="refuted")
        self.assertEqual(audit(wrong), ("resolved", "effect_control_refuted"))
        report = dict(contract, event=ref, attempted=True, status=validated[0], reason=validated[1])
        check = dict(question_settlement=dict(questions=[report]))
        args = (decision, check, self.event, self.prior, self.response, (), ())
        self.assertEqual(checked_question_outcomes(*args, typed_control_validations={question: validated}),
                         {question: validated})
        with self.assertRaisesRegex(ValueError, "contradicts its own public observations"):
            checked_question_outcomes(*args, typed_control_validations={question: unread})
        contract["queries"] = ["output-1"]
        with self.assertRaisesRegex(ValueError, "necessary outputs"):
            audit(updates)

    def test_typed_control_needs_an_original_earlier_outside_group_receipt(self):
        from scripts.v14_public_validation import checked_typed_control_source

        training = ["pre-training", "training"]
        origin = dict(question="construction-question", evidence="original-evidence",
                      read_count=len(training),read_sha256=semantic_digest(training))
        head = dict(definition="measured-output", scope="bound-input")
        query = dict(qualification_origin=origin, reads=training,
                     expression=dict(kind="typed_before_rows"))
        validation = dict(event="validation", query="original-output", sequence=2, group="validation")
        prior = dict(status="supported", event="validation", control_validation=validation)
        proof = dict(control_validation=validation)
        prediction = dict(event_reads=[*training, "validation"])
        event = dict(sequence=3)

        def read_training(definition, evidence, question):
            self.assertEqual((definition, evidence, question), (head["definition"], origin["evidence"], origin["question"]))
            return dict(samples=[dict(before="pre-training", event="training")])

        def audit(candidate, *, groups=None, adopted=None, earlier=None):
            return checked_typed_control_source(candidate, candidate, head, prior, proof if adopted is None else adopted,
                prediction, event, set(prediction["event_reads"]) if earlier is None else earlier,
                groups or {}, read_training)

        audit(query)
        with self.assertRaisesRegex(ValueError, "earlier source-qualified"):
            audit(query, groups={"training":"validation"})
        with self.assertRaisesRegex(ValueError, "earlier source-qualified"):
            audit(query, earlier=set(training))
        with self.assertRaisesRegex(ValueError, "construction receipts"):
            audit(dict(query,qualification_origin=dict(origin,read_count=1,read_sha256=semantic_digest(training[:1]))))
        with self.assertRaisesRegex(ValueError, "earlier source-qualified"):
            audit(query, adopted=dict(control_validation=dict(validation,query="different-port")))

    def test_goal_control_cannot_claim_a_first_grant_from_the_training_group(self):
        from scripts.v14_control_qualification import checked_control_use

        action = dict(id=2)
        previous = dict(event_id="before", sequence=3, action=dict(id=1))
        event = dict(event_id="receipt", before_ref="before", sequence=4, action=action,
                     completion="confirmed", response_blob="raw-result")
        prior = dict(game_id="goal", guid="session", levels_completed=0, state="NOT_FINISHED",
                     available_actions=[1,2], frame=[[[0,0,0],[0,1,0],[0,0,0]]])
        response=dict(prior,levels_completed=1)
        target=dict(goal="advance",operation="apply_public_goal_producer",
                    preparation=dict(kind="role_output",role=[[1,1,1]]),goal_action=action)
        context=dict(game_id="goal",guid="session",scene=response_context(prior),previous=[1,-1,-1],history=None)
        definition=dict(owner="public_goal",context=context,action=action,target=target,ports=[])
        scope=digest(definition)
        use=dict(scope=scope,definition=definition,training=["training"],before_ref="before",cutoff=3,
                 question="advance-query",grant=None,ports=[])
        contract=dict(question=use["question"],source="public_goal",control_use=use)
        choice=dict(question=use["question"],source="public_goal",control=False,
                    control_use=dict(scope=scope,mode="validate",grant=None))
        goal=dict(definition="advance",preparation=target["preparation"],goal_action=action)
        decision=dict(task_arbitration=dict(choice=choice),question_contracts=[contract],
                      policy=dict(goal=goal,operation=target["operation"],event_reads=["training"]))
        prediction=dict(event_reads=["before","training"],predicted_values={"question-advance-query":contract})

        def receipt(ref):
            return (previous if ref=="before" else {"sequence":2},prior)

        outcome=dict(event="receipt",scope=scope,question=choice["question"],ports=[],status="supported",
                     group="receipt",source_outside=True,result=dict(status="supported",advanced=True))
        grant=dict(scope=scope,event="receipt",before="before",sequence=4,group="receipt",
                   response="raw-result",proof=digest(outcome))
        registered=dict(grant,id=digest(grant))
        check=dict(effect_query_checks=[],control_qualification=dict(
            outcome,admitted=registered,grant=None,withdrawal=None,rejection=None))

        def audit(material, groups, registry):
            return checked_control_use(decision,material,prediction,event,prior,response,[],[],
                receipt=receipt,registry=registry,groups=groups,before_typed=[],typed=[],required=True)

        state={}
        self.assertTrue(audit(check,{},state)["verified"])
        self.assertEqual(state[scope]["grant"],registered)
        with self.assertRaisesRegex(ValueError,"active source-out"):
            audit(check,{},state)
        with self.assertRaisesRegex(ValueError,"original receipt"):
            audit(check,{"receipt":"training"},{})
        corrected=deepcopy(check)
        corrected["control_qualification"].update(group="training",source_outside=False,admitted=None)
        same_group={}
        self.assertTrue(audit(corrected,{"receipt":"training"},same_group)["verified"])
        self.assertEqual(same_group,{})

    def test_learning_ledger_requires_the_original_query_change_and_receipt(self):
        event = dict(event_id="receipt", before_ref="predecessor", sequence=4, action={"id": 2},
                     completion="confirmed", response_blob="original-bytes")
        reading = dict(before="unknown", after="observed", value=2)
        checked = []
        record_learning_change(checked,"receipt","reader","query","scope","unknown","observed",reading)
        ledger = dict(version=1,event="receipt",before="predecessor",cutoff=4,action=event["action"],
                      response="original-bytes",changes=deepcopy(checked))
        self.assertTrue(checked_receipt_learning(event,ledger,checked))
        self.assertFalse(checked_receipt_learning(event,dict(ledger,changes=[]),[],frozen=True))
        for field,replacement in (("response","other"), ("cutoff",3), ("changes",[])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                checked_receipt_learning(event,dict(ledger,**{field:replacement}),checked)
        incorrect = deepcopy(ledger)
        incorrect["changes"][0]["scope"] = digest("other")
        with self.assertRaises(ValueError):
            checked_receipt_learning(event,incorrect,checked)
        with self.assertRaises(ValueError):
            checked_receipt_learning(event,ledger,checked+checked)
        with self.assertRaises(ValueError):
            checked_receipt_learning(event,ledger,checked,frozen=True)
        with self.assertRaises(ValueError):
            record_learning_change(checked,"receipt","reader","query","scope","same","same",reading)
        self.assertFalse(circuit_prediction_changed([-0.2,None],[-0.2+1e-14,None]))
        self.assertTrue(circuit_prediction_changed([-0.2,None],[-0.21,None]))
        self.assertTrue(circuit_prediction_changed([-0.2,None],None))

    def test_bound_effect_receipt_cannot_supply_another_questions_required_port(self):
        before = [[0]*6 for _ in range(6)]
        before[1][1], before[3][3] = 1, 2
        after = [[0]*6 for _ in range(6)]
        after[2][1] = 1
        scene = dict(game_id="bound", guid="session", levels_completed=0,
                     state="NOT_FINISHED", available_actions=[2])
        prior, response = dict(scene, frame=[before]), dict(scene, frame=[after])
        action = dict(id=2)
        event = dict(event_id="receipt", before_ref="original", sequence=4, action=action, response_blob="bytes")

        def port(index, x, y, color):
            return dict(port=index, channel=f"translation-{x}-{y}", family="translation", operand=[[x,y,color]],
                        reader=dict(visual=True, expected_rows=None, complete=True))

        first, extra = port(1,1,1,1), port(2,3,3,2)
        registry, contracts, answers, settled = {}, [], {}, []
        for label, ports, sources in (("shared", [first], ("intervention", "relation")),
                                      ("expanded", [first, extra], ("relation",))):
            case = dict(ports=ports, expected={p["channel"]: [0,1] for p in ports})
            request = dict(kind="bound_effect_response", window="final", phase=-1,
                           premise=dict(comparison="effect_at_bound_condition"), hypotheses=[case])
            record = dict(before_ref=event["before_ref"], cutoff=3, context=response_context(prior), action=action,
                          request=request)
            key = digest(record)
            registry[key] = record
            observed = [dict(channel=first["channel"], value=[0,1], judgment="supported")]
            outcome = ("resolved", "bound_effect_observed")
            if label == "expanded":
                observed.append(dict(channel=extra["channel"], value=None, judgment="unknown"))
                outcome = ("pending", "unread_bound_effect_ports")
            answers[key] = dict(event=event["event_id"], response_blob="bytes",
                                hypotheses=[dict(hypothesis=digest(case), ports=observed)],
                                status=outcome[0], reason=outcome[1])
            for source in sources:
                c = dict(question=f"{label}-{source}", source=source, subject=[], before_ref=event["before_ref"],
                         action=action, queries=[], scientific_question=key)
                contracts.append(c)
                settled.append(dict(c, event=event["event_id"], attempted=True, status=outcome[0], reason=outcome[1]))
        decision = dict(task_arbitration=dict(scientific_questions=registry), question_contracts=contracts)
        check = dict(question_settlement=dict(scientific_responses=answers, questions=settled))

        def audit(material):
            return checked_question_outcomes(decision,material,event,prior,response,(),())

        self.assertEqual({**{f"shared-{s}": ("resolved", "bound_effect_observed") for s in ("intervention", "relation")},
                          "expanded-relation": ("pending", "unread_bound_effect_ports")}, audit(check))
        shared, expanded = (r["scientific_question"] for r in (contracts[0], contracts[-1]))
        for change in ("missing", "copied", "another_receipt", "wrong_port", "invented_value"):
            with self.subTest(change=change):
                altered = deepcopy(check)
                responses = altered["question_settlement"]["scientific_responses"]
                result = responses[expanded]
                if change == "missing":
                    del responses[expanded]
                elif change == "copied":
                    responses[expanded] = responses[shared]
                elif change == "another_receipt":
                    result["response_blob"] = "different"
                elif change == "wrong_port":
                    result["hypotheses"][0]["ports"][1] = result["hypotheses"][0]["ports"][0]
                else:
                    result["hypotheses"][0]["ports"][1].update(value=[0,1], judgment="supported")
                with self.assertRaises(ValueError):
                    audit(altered)

    def test_output_observation_replays_its_own_construction_question(self):
        first = dict(evidence_ref="same-witnesses", question="first-question")
        second = dict(first, question="second-question")
        rows = [dict(stable_id="same-definition", typed_evidence=proof) for proof in (first, second)]
        lookup = output_observation_proofs(None, evidence=rows)
        self.assertEqual(lookup("same-definition", "same-witnesses", "first-question"), first)
        self.assertEqual(lookup("same-definition", "same-witnesses", "second-question"), second)
        with self.assertRaisesRegex(ValueError, "original published proof"):
            lookup("same-definition", "same-witnesses", "substituted-question")

    def test_guard_information_is_recomputed_with_the_complete_original_action(self):
        ids = ["p1","p2","n1","n2"]
        events = {eid:dict(before_ref="before-"+eid,action=dict(id=6,x=4,y=5)) for eid in ids}
        inputs = dict(events=ids,positive=[1,2],negative=[3,4],atoms=["weak","strong"])
        small = math.log(2)+0.5*math.log(2/3)+0.25*math.log(1/3)
        info = dict(measure="uniform_over_confirmed_interventions",target="joint_effect_outcome",unit="nats",
                    facts=[dict(event=eid,before="before-"+eid,action=[6,4,5],output=i<2) for i,eid in enumerate(ids)],
                    entries=[dict(position=i,status="measured",missing=[],recovered=value)
                             for i,value in enumerate((small,math.log(2)),1)])
        inputs["input_information"] = info
        readings = {"weak":[True,True,False,True],"strong":[True,True,False,False]}
        raw = {1:True,2:True,3:False,4:False}
        read = lambda atom,i:readings[atom][i]
        self.assertTrue(checked_guard_input_information(inputs,events,raw,read))
        tampered = deepcopy(inputs)
        tampered["input_information"]["facts"][2]["action"] = [6,9,5]
        with self.assertRaisesRegex(ValueError,"changed an intervention"):
            checked_guard_input_information(tampered,events,raw,read)
        readings["strong"][3] = None
        with self.assertRaisesRegex(ValueError,"discarded an unread observation"):
            checked_guard_input_information(inputs,events,raw,read)

    def test_mapped_repair_leaves_an_unrelated_port_out_of_its_causal_scope(self):
        targets = [dict(kind="effect",id="other",domain=["l","r"]),
                   dict(kind="effect",id="related",domain=["a","b"]),
                   dict(kind="response",id="public-action-response",domain=[0,1,2,3])]
        p = dict(targets=targets,effect_abstraction={"positions":[2,3]})
        p["output_partitions"] = frozen_predictive_partitions(p,{"position":2,"classes":[0,0,1,1]})
        support = {(other,value,response) for other in ("l","r") for value,response in (("a",0),("b",1))}
        rejected = mapped_repair_scope(p,["l","b",0],support,[2,0,1])
        self.assertEqual(rejected["positions"],[2,3])
        self.assertEqual(rejected["allowed_values"],[["b"],[0]])
        self.assertIsNone(mapped_repair_scope(p,["l","b",1],support,[2,0,1]))

    def test_mapped_repair_preserves_the_original_crossing_relation(self):
        targets = [dict(kind="effect",id=name,domain=domain) for name,domain in (
            ("a",["i0;","i1;","i2;"]),("b",["i0;","i1;"]),("unrelated",["i0;","i1;"]))]
        targets.append(dict(kind="response",id="public-action-response",domain=[0,1,2,3]))
        maps = [{"matches":[{"position":1,"value":1},{"position":2,"value":1}]},
                {"matches":[{"position":1,"value":2}]},{"matches":[{"position":2,"value":1}]}]
        p = dict(targets=targets,query_views=[dict(mapping=m) for m in maps])
        p["output_partitions"] = frozen_predictive_partitions(p,{"position":3,"classes":[0,0,1,1]})
        support = {(a,b,z,0) for a,b in (("i1;","i1;"),("i2;","i0;")) for z in targets[2]["domain"]}
        old = mapped_repair_scope(p,["i1;","i0;","i0;",0],support,[0,1,2])
        self.assertEqual(old["allowed_values"],[["i0;","i1;"],["i0;"]])
        p["mapped_conflict_contract"] = 2
        rejected = mapped_repair_scope(p,["i1;","i0;","i0;",0],support,[0,1,2])
        self.assertEqual(rejected,dict(layer="mapped_output_relation",positions=[1,2],
                         projections=[dict(mapping=m,value=0) for m in maps[:2]],
                         allowed_tuples=[["i0;","i0;"],["i0;","i1;"],["i1;","i0;"]]))
        self.assertIsNone(mapped_repair_scope(p,[None,"i0;","i0;",0],support,[1,2,3]))

    def test_repair_can_require_more_than_two_observed_views(self):
        targets = [dict(kind="effect",id=k,domain=[0,1]) for k in ("a","b","c","d","unrelated")]
        targets.append(dict(kind="response",id="public-action-response",domain=[0,1,2,3]))
        maps = [dict(matches=[dict(position=i,value=1)]) for i in range(1,5)]
        p = dict(targets=targets,query_views=[dict(mapping=m) for m in maps],mapped_conflict_contract=3)
        p["output_partitions"] = frozen_predictive_partitions(p,{"position":5,"classes":[0,0,1,1]})
        support = {tuple(int(i!=omitted) for i in range(4))+(free,0) for omitted in range(4) for free in range(2)}
        rejected = mapped_repair_scope(p,[1,1,1,1,0,0],support,[0,1,2,3,4])
        self.assertEqual(rejected,dict(layer="mapped_output",positions=[1,2,3,4],
                         projections=[dict(mapping=m,value=1) for m in maps],allowed_values=[[1]]*4))
        p["mapped_conflict_contract"] = 2
        self.assertEqual(mapped_repair_scope(p,[1,1,1,1,0,0],support,[0,1,2,3,4])["positions"],[1,2,3,4,5])

    def test_query_projection_recomputes_parameter_loss_on_the_original_draw_fibres(self):
        action=dict(id=6,x=2,y=3)
        mapping=dict(matches=[dict(position=1,value=1)])
        view=dict(version="v",queries=["query"],mapping=mapping)
        claim=dict(guard="proven",holds=True,before_ref="before",action=action,window="final",
                   phase=-1,definition_version="v",query_ref="query",channel="color",value=1)
        decision=dict(effect_declarations=[claim,dict(claim,query_ref="other",action=dict(action,x=4))])
        loss=dict(partition=mapping,domain=[2,2],structure_retained=0.,structure_lost=0.2,
                  parameter_retained=0.11,parameter_lost=0.04,joint_lost=0.24,unit="nats",
                  target="structure_and_finite_posterior_draws")
        targets=[dict(kind="effect",id="color",domain=["i0;","i1;"]),
                 dict(kind="effect",id="move",domain=["i0;","i1;"])]
        rows=[[0.4,0.1,0.4,0.1],[0.1,0.4,0.1,0.4]]
        logs={key:list(map(math.log,row)) for key,row in zip("ab",rows,strict=True)}
        member=lambda key,value: dict(id=key,weight_status="supported",weight=0.5,forecast=dict(projections=[
            dict(partition={"classes":[0,0,1,1]},status="supported",parameter_information=value)]))
        marginals={key:{((0,1),(2,3)):([0.5,0.5],value)} for key,value in zip("ab",(0.08,0.14),strict=True)}
        p=dict(targets=targets,before_ref="before",action=action,query_views=[view],
               query_information=[dict(view=view,loss=loss)],declared_model_information=0.35,
               structure_information=0.2,parameter_information=0.15,members=[member("a",0.08),member("b",0.14)])
        self.assertEqual(frozen_effect_query_views(p,decision),[view])
        self.assertTrue(checked_query_output_information(p,decision,logs,marginals))
        p["members"][0]["forecast"]["projections"][0]["parameter_information"]=0.1
        with self.assertRaisesRegex(ValueError,"original posterior draws"):
            checked_query_output_information(p,decision,logs,marginals)
        p["members"][0]["forecast"]["projections"].clear()
        with self.assertRaisesRegex(ValueError,"inferred unavailable parameter information"):
            checked_query_output_information(p,decision,logs,marginals)
        for key in ("parameter_retained","parameter_lost","joint_lost"):
            loss[key]=None
        self.assertTrue(checked_query_output_information(p,decision,logs,marginals))

    def test_joint_distinction_replays_two_original_output_definitions_and_requires_both_reads(self):
        action = dict(id=1)
        fields = ("count", "meter")
        targets = [dict(kind="response", id="response", domain=[0]),
                   *(dict(kind="effect", id=f, domain=["i0;", "i1;"]) for f in fields)]
        claims = [dict(guard="proven", holds=True, before_ref="before", action=action, window="final", phase=-1,
                       definition=field, definition_version=field+"-v", semantic_digest=field+"-meaning",
                       query_ref=field+"-query", channel=field, value=1) for field in fields]
        singles = [dict(mapping=dict(matches=[dict(position=i, value=1)]), version=q["definition_version"],
                        definitions=[[q["definition"], q["semantic_digest"]]], queries=[q["query_ref"]])
                   for i, q in enumerate(claims, 2)]
        joint = dict(mapping=dict(parts=[b["mapping"] for b in singles]),
                     version=digest(dict(parts=[effect_view_identity(b) for b in singles])),
                     queries=[q["query_ref"] for q in claims], definitions=[b["definitions"][0] for b in singles])
        structure = math.log(2)
        p = dict(effect_projection_contract=6, effect_history=[], weight_events=[], effect_abstraction=None,
                 effect_query_bindings=[*singles, joint], targets=targets, action=action, before_ref="before",
                 schema_digest="schema", context="context", role=None, conditions=[], random=[],
                 provenance="live_decision", structure_information=structure, parameter_information=None,
                 members=[dict(id=k, weight=0.5, weight_status="supported", forecast={}) for k in ("equal", "different")])
        p["effect_scope"] = effect_evidence_scope(p)
        decision = dict(effect_declarations=claims)
        plan = planned_effect_refinements(p, decision, None, coordinates=False)
        parent, groups, _, _, candidates, _, _ = plan
        self.assertEqual(groups, ((0, 1, 2, 3),))
        joint_view, finer, fibres = candidates[-1]
        self.assertEqual((joint_view, fibres), (joint, ((0,), (1,), (2,), (3,))))
        logs = dict(equal=[-structure, -math.inf, -math.inf, -structure],
                    different=[-math.inf, -structure, -structure, -math.inf])
        marginals = {name: {fibre: ([sum(math.exp(member[i]) for i in group) for group in fibre], 0.0)
                            for fibre in (groups, *(row[2] for row in candidates))}
                     for name, member in logs.items()}

        def loss(mapping, retained):
            return dict(partition=mapping, domain=[1, 2, 2], structure_retained=retained,
                        structure_lost=structure-retained, parameter_retained=None, parameter_lost=None, joint_lost=None,
                        unit="nats", target="structure_and_finite_posterior_draws")
        p["effect_parent_loss"] = loss(parent, 0.0)
        candidate = dict(parent=parent, view=joint, refined=loss(finer, structure), structure_gain=structure,
                         parameter_gain=None, classes=4, gain=structure, information_target="structure",
                         witnesses=[dict(parent_value=0, values=[0, 1, 2, 3], log_mass=[-2*structure]*4)])
        p["effect_refinement_tests"] = [candidate]
        feedback = dict(mass_status="supported", effect_refinement=candidate, event="event", effect_scope=p["effect_scope"])
        qualified = checked_refined_effect_partitions(p, feedback, [0, "i0;", "i1;"], logs, marginals, plan)
        self.assertEqual(qualified["current"]["after"], 1)
        self.assertIsNone(checked_refined_effect_partitions(p, dict(mass_status="supported"),
                          [0, "i0;", None], logs, marginals, plan))
        with self.assertRaisesRegex(ValueError, "original witnessed distinction"):
            checked_refined_effect_partitions(p, feedback, [0, None, "i1;"], logs, marginals, plan)
        for changed in (dict(p, effect_query_bindings=singles),
                        dict(p, effect_query_bindings=[*singles, dict(joint, queries=["count-query"])])):
            with self.assertRaisesRegex(ValueError, "definition absent from the dispatch"):
                planned_effect_refinements(changed, decision, None, coordinates=False)
        with self.assertRaisesRegex(ValueError, "definition absent from the dispatch"):
            wrong_scope = dict(effect_declarations=[claims[0], dict(claims[1], before_ref="other")])
            planned_effect_refinements(p, wrong_scope, None, coordinates=False)
        old = dict(p, effect_projection_contract=5, effect_query_bindings=singles)
        self.assertEqual(len(planned_effect_refinements(old, decision, None, coordinates=False)[4]), 2)

    def test_higher_order_distinction_requires_each_frozen_query_even_when_raw_ports_are_known(self):
        action = dict(id=1)
        fields = ("a", "b", "c")
        targets = [dict(kind="response", id="response", domain=[0]),
                   *(dict(kind="effect", id=f, domain=["i0;", "i1;"]) for f in fields)]
        claims = [dict(guard="proven", holds=True, before_ref="before", action=action, window="final", phase=-1,
                       definition=f, definition_version=f+"-v", semantic_digest=f+"-meaning",
                       query_ref=f+"-query", channel=f, value=1) for f in fields]
        single = [dict(version=q["definition_version"], mapping=dict(matches=[dict(position=i, value=1)]),
                       definitions=[[q["definition"], q["semantic_digest"]]], queries=[q["query_ref"]])
                  for i, q in enumerate(claims, 2)]

        def joined(parts):
            sources = [effect_view_identity(b) for b in parts]
            composed = dict(mapping=dict(parts=[b["mapping"] for b in parts]), version=digest(dict(parts=sources)),
                            queries=[b["queries"][0] for b in parts], definitions=[b["definitions"][0] for b in parts])
            if len(parts) == 3:
                composed["sources"] = sources
            return composed

        joint = joined(single)
        structure = math.log(2)
        p = dict(effect_projection_contract=7, effect_history=[], weight_events=[], effect_abstraction=None,
                 effect_query_bindings=[*single, *map(joined, combinations(single, 2)), joint], targets=targets,
                 action=action, before_ref="before", schema_digest="schema", context="context", role=None, conditions=[],
                 random=[], provenance="live_decision", structure_information=structure, parameter_information=None,
                 members=[dict(id=k, weight=0.5, weight_status="supported", forecast={}) for k in ("even", "odd")])
        p["effect_scope"] = effect_evidence_scope(p)
        decision = dict(effect_declarations=claims)
        plan = planned_effect_refinements(p, decision, None, coordinates=False)
        parent, parent_fibres, _, _, candidates, _, _ = plan
        view, finer, fibres = candidates[-1]
        self.assertEqual((view, fibres), (joint, tuple((i,) for i in range(8))))
        logs = {name: [-math.log(4) if i.bit_count()%2==parity else -math.inf for i in range(8)]
                for parity, name in enumerate(("even", "odd"))}
        marginals = {name: {fibre: ([math.fsum(math.exp(member[i]) for i in group) for group in fibre], 0.0)
                            for fibre in (parent_fibres, *(row[2] for row in candidates))}
                     for name, member in logs.items()}

        def loss(mapping, retained):
            return dict(partition=mapping, domain=[1, 2, 2, 2], structure_retained=retained,
                        structure_lost=structure-retained, parameter_retained=None, parameter_lost=None,
                        joint_lost=None, unit="nats", target="structure_and_finite_posterior_draws")

        p["effect_parent_loss"] = loss(parent, 0.0)
        candidate = dict(parent=parent, view=joint, refined=loss(finer, structure), structure_gain=structure,
                         parameter_gain=None, classes=8, gain=structure, information_target="structure",
                         witnesses=[dict(parent_value=0, values=list(range(8)), log_mass=[-math.log(8)]*8)])
        p["effect_refinement_tests"] = [candidate]
        feedback = dict(mass_status="supported", effect_refinement=candidate, event="event", effect_scope=p["effect_scope"])
        actual = [0, "i0;", "i1;", "i1;"]
        checks = [dict(query_ref=q["query_ref"], definition=q["definition"], definition_version=q["definition_version"],
                       semantic_digest=q["semantic_digest"], event="event", raw_value=value, observable=True,
                       phase=-1, window="final", applicability="applicable", status="supported" if value else "refuted")
                  for q, value in zip(claims, (0, 1, 1), strict=True)]

        def witnessed(rows):
            confirmed = set()
            checked_control_output_reads(p, decision, dict(effect_query_checks=rows), {}, actual, "event", confirmed=confirmed)
            return confirmed

        verified = checked_refined_effect_partitions(p, feedback, actual, logs, marginals, plan, confirmed=witnessed(checks))
        self.assertEqual(verified["current"]["after"], 3)
        for changed in (dict(checks[2], event="foreign"), dict(checks[2], query_ref="other-view-of-c"),
                        dict(checks[2], semantic_digest="other-definition"), dict(checks[2], phase=0)):
            with self.assertRaisesRegex(ValueError, "original witnessed distinction"):
                checked_refined_effect_partitions(p, feedback, actual, logs, marginals, plan,
                                                confirmed=witnessed([*checks[:2], changed]))
        with self.assertRaisesRegex(ValueError, "definition absent from the dispatch"):
            altered = dict(joint, sources=joint["sources"][:2])
            planned_effect_refinements(dict(p,effect_query_bindings=[*p["effect_query_bindings"][:-1],altered]),
                                       decision, None, coordinates=False)

    def test_output_evidence_keeps_original_inputs_and_lifts_only_compatible_output_axes(self):
        def variable(kind, id, domain, phase="receipt"):
            return dict(kind=kind, id=id, domain=domain, phase=phase)

        old_inputs = [variable("action", "public-action", [1, 2], "before")]
        new_inputs = [variable("action", "public-action", [2, 1], "before")]
        a = variable("effect", "a", ["i0;", "i1;"])
        b = variable("effect", "b", ["i0;", "i1;"])
        response = variable("response", "response", [0])
        extra = variable("effect", "extra", ["i0;", "i1;"])
        original = [a, b, response]
        current = [response, dict(b, domain=["i1;", "i0;"]), extra, a]

        def model(inputs, targets):
            schema = [*inputs,*targets]
            return dict(schema=schema, schema_digest=digest(schema), targets=list(range(2,len(schema)+1)),
                        posterior_contract=public_phase_contract(schema))

        jobs = {"old-model": model(old_inputs, original), "new-model": model(new_inputs, current)}

        def design(model, targets, conditions, contract, before, history):
            p = dict(model_ref=model, schema_digest=jobs[model]["schema_digest"], before_ref=before,
                     action=dict(id=1), context="scene", role=None, conditions=conditions, random=[], targets=targets,
                     effect_projection_contract=contract, effect_history=history, weight_events=[])
            p["effect_scope"] = effect_evidence_scope(p)
            if contract==8:
                p["effect_input"] = effect_input_scope(p,jobs[model])
            return p

        prior=design("old-model",original,[0],7,"reset",[])
        fresh=design("new-model",current,[1],8,"seen",["seen"])
        self.assertNotEqual(prior["effect_scope"],fresh["effect_scope"])
        self.assertEqual(fresh["effect_input"],effect_input_scope(prior,jobs["old-model"]))
        ledger={"reset":(dict(event_id="reset",before_ref=None,sequence=1,action=dict(id=0)), {}),
                "seen":(dict(event_id="seen",before_ref="reset",sequence=2,action=dict(id=1)), {})}
        recorded=dict(effect_scope=prior["effect_scope"],qualification="frozen_forecast_on_confirmed_intervention",
                      effect_refinement={})
        values=lambda e:(dict(circuit_prediction=prior),dict(circuit_prediction_feedback=recorded),None,None)
        blob=lambda ref:dict(job=jobs[ref])
        checked_effect_history(fresh,ledger,values,{},blob)
        with self.assertRaisesRegex(ValueError,"omitted or changed an earlier effect"):
            checked_effect_history(dict(fresh,effect_history=[]),ledger,values,{},blob)
        foreign=design("new-model",current,[0],8,"seen",["seen"])
        with self.assertRaisesRegex(ValueError,"omitted or changed an earlier effect"):
            checked_effect_history(foreign,ledger,values,{},blob)

        alignment=align_effect_targets(original,current)
        old_map=dict(parts=[dict(positions=[3]),dict(matches=[dict(position=2,value=1)])])
        lifted=dict(parts=[dict(positions=[1]),dict(matches=[dict(position=2,value=0)])])
        self.assertEqual(lift_effect_mapping(old_map,alignment),lifted)
        self.assertTrue(same_effect_partition([1,2,2,2],lifted,dict(positions=[2])))
        incompatible=[current[0],dict(current[1],domain=["i1;","i0;","i2;"]),*current[2:]]
        self.assertIsNone(lift_effect_mapping(old_map,align_effect_targets(original,incompatible)))
        self.assertIsNone(lift_effect_mapping(old_map,align_effect_targets(original,[response,extra,a])))

        def original_atom(k,position):
            return dict(mapping=dict(matches=[dict(position=position,value=1)]),version=k,
                        definitions=[[k,"meaning-"+k]],queries=["old-"+k])

        sources=[original_atom("a",1),original_atom("b",2)]
        joint=dict(mapping=dict(parts=[s["mapping"] for s in sources]),
                   version=digest(dict(parts=[effect_view_identity(s) for s in sources])),
                   definitions=[s["definitions"][0] for s in sources],queries=["old-a","old-b"])
        rebound=[dict(s,mapping=lift_effect_mapping(s["mapping"],alignment),queries=["new-"+s["version"]]) for s in sources]
        view=lift_effect_view({effect_view_identity(s):s for s in rebound},joint,sources,alignment)
        self.assertEqual(view["queries"],["new-a","new-b"])
        self.assertEqual(view["mapping"],lift_effect_mapping(joint["mapping"],alignment))

    def test_ordinary_joint_fit_reconstructs_higher_order_dependence_and_open_support(self):
        channels = ("a", "b", "c", "unrelated")
        schema = [dict(kind="action", id="public-action", domain=list(range(1, 8)), phase="before"),
                  dict(kind="predicate", id="present", domain=[0, 1], phase="before"),
                  *(dict(kind="effect", id=f, domain=["i0;", "i1;"], phase="receipt") for f in channels),
                  dict(kind="response", id="public-action-response", domain=[0, 1, 2, 3], phase="receipt")]
        raw = dict(frame=[[[0, 0], [0, 0]]], levels_completed=0, available_actions=[1, 2], state="NOT_FINISHED")
        ledger, reads, samples = {}, {}, []
        data = [(a, b, a^b, u) for a in range(2) for b in range(2) for u in range(2) for _ in range(2)]
        for i, measured in enumerate([*data, (0, 0, None, 0), (1, 1, None, 1)], 1):
            before, event = f"before-{i}", f"event-{i}"
            ledger[before] = (dict(action=dict(id=0)), raw)
            ledger[event] = (dict(before_ref=before, action=dict(id=1), sequence=i), raw)
            post = {f: f"i{v};" for f, v in zip(channels, measured, strict=True) if v is not None}
            reads[event] = ({}, {}, {"present": 1}, post)
            samples.append(dict(event=event, values=[0, 1, *measured, 0]))

        fields = [3, 4, 5]
        outcomes = [dict(values=[a, b, a^b], count=4) for a in range(2) for b in range(2)]
        leaf = lambda index: dict(kind="category", variable=index)
        indicator = lambda index, value: dict(kind="indicator", variable=index, value=value)
        product = lambda factors: dict(kind="product", children=factors)
        joint = dict(kind="sum", children=[product([indicator(i-1, v) for i, v in
                      zip(fields, cell["values"], strict=True)]) for cell in outcomes])
        focused = product([indicator(0, 0), indicator(1, 1), leaf(5), leaf(6), joint])
        tree = dict(kind="sum", children=[product([leaf(i) for i in range(len(schema))]), focused])
        member = digest(tree)
        dependence = dict(context=response_context(raw), action=[1, -1, -1], conditions=[0, 1], columns=fields,
                          events=[s["event"] for s in samples[:16]], outcomes=outcomes, log_gain=16*math.log(2),
                          penalty=2*math.log(16), member=member)
        job = dict(format="frozen-response-fit/v4", schema=schema, schema_digest=digest(schema),
                   output_selection_contract=1, output_dependence=dependence, posterior_contract=public_phase_contract(schema),
                   targets=[*fields, len(schema)], cursor="0", fitting={"work": 1}, level=0,
                   snapshot=samples[-1]["event"], samples=samples, construction_events=[s["event"] for s in samples],
                   structures=[dict(source="observed-output-dependence", identity=member, tree=tree)])
        replay = lambda record: training(None, ledger, None, dict(job=record, id=digest(record)), reads.__getitem__)
        self.assertEqual(replay(job)["output_dependence"], dependence)
        with self.assertRaisesRegex(ValueError, "measured source population"):
            replay(dict(job, output_dependence=dict(dependence, events=dependence["events"][1:])))
        with self.assertRaisesRegex(ValueError, "changed its active training population"):
            replay(dict(job, samples=samples[:-1]))
        with self.assertRaisesRegex(ValueError, "measured joint output relation"):
            replay(dict(job, targets=[3, len(schema)]))
        with self.assertRaisesRegex(ValueError, "measured joint output relation"):
            replay(dict(job, structures=[dict(job["structures"][0], tree=focused)]))
        with self.assertRaisesRegex(ValueError, "Frozen effect cell"):
            reads["event-1"][3].pop("c")
            replay(job)
        reads["event-1"][3]["c"] = "i0;"
        stratified = deepcopy(ledger)
        for row in samples:
            event = row["event"]
            a, b, c = row["values"][2:5]
            before = stratified[event][0]["before_ref"]
            stratified[before] = (ledger[before][0], dict(raw, frame=[[[a, b], [c or 0, 0]]]))
        fallback = dict(job, targets=[3, len(schema)])
        fallback.pop("output_dependence")
        self.assertIsNone(checked_output_selection(fallback, stratified))
        with self.assertRaisesRegex(ValueError, "without measured dependence"):
            checked_output_selection(job, stratified)

    def test_control_output_partition_retains_its_program_or_goal_and_exact_required_reads(self):
        action=dict(id=2)
        targets=[dict(kind="effect",id=k,domain=["i0;","i1;"]) for k in ("color","count","other")]
        before, event, question = "before", "confirmed", "selected-question"
        claims=[dict(query_ref=k,definition=k,definition_version="model-v",semantic_digest="model-meaning",
                     channel=k,port=i,operand=[i],before_ref=before,action=action,window="final",phase=-1,
                     guard="proven",holds=True,value=1,qualification=k,open_owner="producer",
                     expression=dict(definition=dict(stable_id=k+"-interface")))
                for i,k in enumerate(("color","count","other"),1)]
        selected=dict(source="program",control=True,action=action,question=question)
        proofs=[dict(q,kind="effect",consumer="program",question=question) for q in claims[:2]]
        call=dict(purpose="execute_program",definition="program",publication="published",index=1,
                  parameter_binding=dict(stage=1,interface="program-port-domain",
                                         domains=[dict(effect=q["channel"],role=q["operand"],port=q["port"])
                                                  for q in claims[:2]]))
        decision=dict(task_arbitration=dict(choice=selected),adopted_proofs=proofs,program=call,effect_declarations=claims)
        p=dict(action=action,before_ref=before,targets=targets,query_views=[],control_views=[],mapped_conflict_contract=3)
        view,=frozen_control_output_views(p,decision)
        self.assertEqual(view["owner"]["version"],"program-port-domain")
        self.assertEqual(view["mapping"]["matches"],[dict(position=1,value=1),dict(position=2,value=1)])
        p["control_views"]=[view]
        p["output_partitions"]=frozen_predictive_partitions(p,None)
        actual=["i1;","i1;","i0;"]
        support={("i0;","i1;","i0;"),("i1;","i0;","i1;")}
        repair=mapped_repair_scope(p,actual,support,[0,1,2])
        self.assertEqual(repair["positions"],[1,2])
        self.assertEqual(repair["projections"],[dict(mapping=view["mapping"],value=1)])
        checks=[dict(query_ref=q["query_ref"],event=event,raw_value=1,status="supported",observable=True,
                     applicability="applicable",definition_version=q["definition_version"]) for q in claims[:2]]
        reads=[dict(query=q["query_ref"],value="i1;",matched=True) for q in claims[:2]]
        feedback=dict(control_output_checks=[dict(owner=view["owner"],value=1,reads=reads)])
        self.assertEqual(checked_control_output_reads(p,decision,dict(effect_query_checks=checks),feedback,actual,event),())
        # The second channel can still be populated by a different declaration.
        # It cannot confirm the adopted program port.
        unknown=dict(owner=view["owner"],value=None,reads=reads[:1])
        foreign=dict(checks[1],query_ref="other-count-forecast")
        check=dict(effect_query_checks=[checks[0],foreign])
        self.assertEqual(checked_control_output_reads(p,decision,check,dict(control_output_checks=[unknown]),
                                                      actual,event),(1,))
        self.assertIsNone(mapped_repair_scope(p,actual,support,[0,1,2],unread=(1,)))
        masked=dict(views=[dict(mapping=view["mapping"],value=None,status="unread")],links=[])
        self.assertTrue(checked_mapped_observation(p,actual,masked,
            lambda *args: self.fail("Unqualified program output got a probability"),unread=(1,)))
        with self.assertRaisesRegex(ValueError,"borrowed another receipt or port"):
            checked_control_output_reads(p,decision,check,feedback,actual,event)
        with self.assertRaisesRegex(ValueError,"borrowed another receipt or port"):
            checked_control_output_reads(p,decision,dict(effect_query_checks=checks),feedback,actual,event,readable=False)
        changed=deepcopy(decision)
        changed["program"]["parameter_binding"]["domains"][0]["role"]=[3]
        with self.assertRaisesRegex(ValueError,"substituted the original program or goal"):
            checked_control_output_reads(p,changed,check,feedback,actual,event)
        changed=deepcopy(decision)
        changed["program"]["interface_read"]=dict(interface="program-port-domain",version="candidate",qualified=False)
        self.assertEqual(frozen_control_output_views(p,changed),[])

        model_fields=("query_ref","port","channel","definition","definition_version","semantic_digest")
        prepared=dict(selected,ready=True,subject=[["published","program","execution",1,None],None],
                      model_outputs=[{k:q[k] for k in model_fields} for q in claims[:2]])
        source=dict(choice=dict(selected),program=call,proofs=proofs,preparation=None,reads=[before])
        experimental=dict(task_arbitration=dict(choice=dict(source="circuit"),candidates=[deepcopy(prepared)]),
                          control_experiment_sources=[source],effect_declarations=claims)
        self.assertEqual(frozen_experiment_output_views(p,experimental),[view])
        binding=dict(mapping=view["mapping"],control=view["owner"],queries=["color","count"],
                     definitions=[["color","model-meaning"],["count","model-meaning"]],version="program-port-domain")
        scoped=dict(p,control_views=[],experiment_views=[view],effect_query_bindings=[binding])
        scoped["output_partitions"]=frozen_predictive_partitions(scoped,None)
        confirmed=set()
        self.assertEqual(checked_control_output_reads(scoped,experimental,check,
            dict(control_output_checks=[unknown]),actual,event,confirmed=confirmed),(1,))
        self.assertEqual(confirmed,set())
        self.assertEqual(checked_control_output_reads(scoped,experimental,dict(effect_query_checks=checks),
            feedback,actual,event,confirmed=confirmed),())
        self.assertEqual(confirmed,{effect_view_identity(binding)})
        self.assertEqual(effect_view_identity(dict(binding,control=dict(view["owner"],question="later"))),
                         effect_view_identity(binding))
        changed=deepcopy(experimental)
        changed["task_arbitration"]["candidates"][0]["ready"]=False
        with self.assertRaisesRegex(ValueError,"qualified control proposal"):
            frozen_experiment_output_views(scoped,changed)

        world_rows=[dict(interface=q["channel"]+"-interface",operand=q["operand"],value=q["value"],port=q["port"])
                    for q in (claims[0],claims[2])]
        goal=dict(definition="goal",preparation=dict(kind="joint_effect_values",phase="final",
                                                     rows=[dict(world_rows[0]),dict(world_rows[1],value=0)]))
        world=dict(rule="producer",version="model-v",gate="proven",action=action,rows=world_rows)
        probe=dict(goal=goal,operation="observe_goal_preimage",preimage=dict(preimage=dict(contracts=[world])))
        selected.update(source="public_goal",control=False,preparation_probe=probe)
        decision["question_contracts"]=[dict(selected,before_ref=before)]
        goal_view,=frozen_control_output_views(p,decision)
        self.assertEqual(goal_view["owner"]["definition"],"goal")
        self.assertEqual(goal_view["mapping"]["matches"],[dict(position=1,value=1),dict(position=3,value=0)])
        p["control_views"]=[goal_view]
        p["output_partitions"]=frozen_predictive_partitions(p,None)
        typed=[dict(r,typed_observation=dict(model="producer",port=i,query=r["query_ref"],value=r["raw_value"]))
               for i,r in zip((1,3),(checks[0],dict(checks[1],query_ref="other",raw_value=0)),strict=True)]
        accepted=dict(owner=goal_view["owner"],value=1,reads=[reads[0],dict(query="other",value="i0;",matched=True)])
        self.assertEqual(checked_control_output_reads(p,decision,dict(effect_query_checks=typed),
            dict(control_output_checks=[accepted]),actual,event),())
        typed[1]["typed_observation"]["model"]="unrelated-producer"
        with self.assertRaisesRegex(ValueError,"borrowed another receipt or port"):
            checked_control_output_reads(p,decision,dict(effect_query_checks=typed),
                dict(control_output_checks=[accepted]),actual,event)
        prepared=dict(selected,ready=True,preparation_probe=dict(probe,
            preimage=dict(preimage=dict(contracts=[dict(world,conditions=[],reads=[before])]))))
        source=dict(choice={k:selected[k] for k in ("source","control","action","question")},program=None,
                    proofs=[],preparation=probe,reads=[before])
        experimental=dict(task_arbitration=dict(choice=dict(source="circuit"),candidates=[deepcopy(prepared)]),
                          control_experiment_sources=[source],effect_declarations=claims)
        self.assertEqual(frozen_experiment_output_views(p,experimental),[goal_view])
        changed=deepcopy(experimental)
        changed["control_experiment_sources"][0]["preparation"]["goal"]["preparation"]["rows"][0]["value"]=0
        with self.assertRaisesRegex(ValueError,"prepared typed target"):
            frozen_experiment_output_views(p,changed)

    def test_numeric_effect_errors_use_original_units_and_single_port_observations(self):
        action=dict(id=6,x=2,y=3)
        targets=[dict(kind="effect",id=channel,domain=domain) for channel,domain in (
            ("translation-2-3",["[i0;i0;]","[i2;i-1;]"]),("measurement-meter",["i1;","i3;"]),("pigment-2-3",["i2;","i7;"]))]
        claim=dict(guard="proven",holds=True,before_ref="before",action=action,window="final",phase=-1)
        decision=dict(effect_declarations=[dict(claim,channel=t["id"],query_ref=t["id"]+"-query") for t in targets])
        probabilities=[0.1,0,0.4,0,0.1,0,0.4,0]
        forecast=dict(status="supported",probabilities=probabilities)
        p=dict(before_ref="before",action=action,targets=targets,members=[dict(forecast=forecast)])
        ports=literal_numeric_ports(p,decision)
        self.assertEqual([q["unit"] for q in ports],["pixel","complete-cross-section"])
        values=checked_numeric_effect_errors(p,["[i4;i-1;]","i1;","i9;"],ports,[1.0])
        self.assertAlmostEqual(values[0][1],3.5)
        self.assertAlmostEqual(values[0][2],9.25)
        self.assertAlmostEqual(values[1][1],1.6)
        self.assertEqual(len(checked_numeric_effect_errors(p,[None,"i1;","i9;"],ports,[1.0])),1)
        self.assertEqual(checked_numeric_effect_errors(p,["[i4;i-1;]","i1;","i9;"],ports,[0.8]),[])

    def test_mapped_observation_keeps_an_unread_crossing_view_unresolved(self):
        targets = [dict(kind="response",id="public-action-response",domain=[0,1,2,3]),
                   dict(kind="effect",id="port",domain=["a","b"])]
        public = {"position":0,"classes":[0,0,1,1]}
        response, effect = {"positions":[1]}, {"positions":[2]}
        joint = {"parts":[public,effect]}
        distributions = {"a":[math.log(0.125)]*8}
        members = [dict(id="a",weight_status="supported",log_weight=0.,weight=1.)]
        p = dict(targets=targets,output_partitions=[public,response,effect,joint])

        def measure(parent, child):
            return dict(status="estimate",mass=[child,child],conditional=[child/parent]*2,
                        parent_log_mass=math.log(parent),known_log_mass=math.log(child),
                        conditional_surprise=-math.log(child/parent))

        record = dict(views=[
            dict(mapping=public,value=0,status="read",cardinality=4,event=measure(1.,0.5),
                 observed_given_view=measure(0.5,0.25)),
            dict(mapping=response,value=0,status="read",cardinality=2,event=measure(1.,0.25),
                 observed_given_view=measure(0.25,0.25)),
            dict(mapping=effect,value=None,status="unread"),
            dict(mapping=joint,value=None,status="unread")],
            links=[dict(left=1,right=2,relation="right_refines_left",cardinality=2,
                        joint_given_left=measure(0.5,0.25),joint_given_right=measure(0.25,0.25),
                        observed_given_joint=measure(0.25,0.25))])
        verify = frozen_event_mass_verifier(members,distributions)
        self.assertTrue(checked_mapped_observation(p,[0,None],record,verify))
        altered = deepcopy(record)
        altered["views"][3]["value"] = 0
        with self.assertRaisesRegex(ValueError,"unread output partition"):
            checked_mapped_observation(p,[0,None],altered,verify)
        altered = deepcopy(record)
        altered["links"][0]["joint_given_left"] = measure(1.,0.25)
        with self.assertRaisesRegex(ValueError,"same-event likelihood|frozen-member enumeration"):
            checked_mapped_observation(p,[0,None],altered,verify)

    def test_layered_surprise_verifies_zero_support_and_underflow_in_log_space(self):
        member = dict(id="a", weight=1., weight_status="supported", log_weight=0.)
        verify = frozen_event_mass_verifier([member], {"a":[0., -math.inf, -1000., -1001.]}, extended=True)
        zero = dict(status="structural_zero", mass=[0.,0.], conditional=[0.,0.], parent_log_mass=0.,
                    known_log_mass=None, conditional_surprise="positive_infinity")
        verify(zero, {1}, {0,1})
        with self.assertRaisesRegex(ValueError, "same-event"):
            verify(dict(zero, conditional_surprise=None), {1}, {0,1})
        no_parent = dict(zero, status="zero_parent", parent_log_mass=None, conditional=None, conditional_surprise=None)
        verify(no_parent, {1}, {1})
        with self.assertRaisesRegex(ValueError, "same-event"):
            verify(dict(no_parent, conditional_surprise="positive_infinity"), {1}, {1})
        underflow = dict(zero, status="numeric_underflow", conditional=[1/(math.e+1)]*2,
                         parent_log_mass=-1000+math.log1p(math.exp(-1)), known_log_mass=-1001.,
                         conditional_surprise=math.log1p(math.e))
        verify(underflow, {3}, {2,3})
        with self.assertRaisesRegex(ValueError, "not nested"):
            verify(zero, {1}, {0})

    def test_confidence_surprise_requires_a_defined_reference_posterior(self):
        from tests.bench.v14_surprise_evidence import confidence_surprise_from_receipt

        members = [dict(id=i, weight=0.5, log_weight=-math.log(2), posterior_ref=i) for i in ("a","b")]
        alternatives = {ref: dict(status="declared", members=[dict(id=i, log_weight=math.log(w), posterior=i)
                                                              for i,w in zip(("a","b"), weights)])
                        for ref,weights in (("uniform", (0.5,0.5)),("reset", (0.8,0.2)))}
        prediction = dict(members=members,confidence_references=alternatives)
        scored = dict(id="a", status="scored", log_probability=0.)
        conflict = dict(id="b", status="structural_conflict", log_probability=None)
        feedback = dict(mass_status="supported", members=[scored,conflict])
        for ref in alternatives:
            self.assertEqual(confidence_surprise_from_receipt(prediction,feedback,ref),
                             ("positive_infinity","structure_only","support_excluded"))
            excluded = dict(feedback, mass_status="structural_zero", members=[dict(conflict,id="a"),conflict])
            self.assertEqual(confidence_surprise_from_receipt(prediction,excluded,ref),
                             (None,None,"zero_observation_support"))
        for member in members:
            member["parameter_status"] = "qualified"
        self.assertEqual(confidence_surprise_from_receipt(prediction,feedback,"reset"),
                         ("positive_infinity","structure_and_parameters","marginal_support_excluded"))
        malformed = deepcopy(prediction)
        malformed["confidence_references"]["reset"]["members"][0]["log_weight"] = 0
        with self.assertRaisesRegex(ValueError, "normalized"):
            confidence_surprise_from_receipt(malformed, feedback, "reset")

    def test_conditional_prediction_requires_every_surviving_parameter_member(self):
        member = {"id":"a","weight_status":"supported","log_weight":0.0}
        prediction = {"targets":[{"id":"typed-output","kind":"effect","domain":[0,1]}],
                      "members":[member],"receipt_parameter_conditioning":True}
        change = {"members":[{"id":"a","log_weight":0.0}]}
        scope = "structure_and_parameters_on_original_input"
        old, new = [math.log(0.5)]*2, [math.log(0.68),math.log(0.32)]
        record = {"scope":scope,"status":"supported","unit":"nats",
                  "parameter_measure":"receipt_conditioned_frozen_posterior_draws",
                  "projection":None,"prediction":{"outside":[],"status":"finite_estimate",
                                                  "kl":0.5*math.log(0.5/0.68)+0.5*math.log(0.5/0.32)}}
        self.assertTrue(checked_receipt_predictive_change(prediction,{"a":old},{"a":new},change,record))
        with self.assertRaisesRegex(ValueError,"subset of members"):
            checked_receipt_predictive_change(prediction,{"a":old},{},change,record)
        debt = {"scope":scope,"status":"unresolved_parameter_prediction","unit":"nats","unavailable":["a"]}
        self.assertFalse(checked_receipt_predictive_change(prediction,{"a":old},{},change,debt))

    def test_predictive_change_must_use_the_original_learned_output_partition(self):
        prior, posterior = (0.4,0.2,0.2,0.2), (0.2,0.4,0.3,0.1)
        public = {"position":0, "classes":[0,0,1,1]}
        learned = {"position":0, "classes":[0,1,2,2]}
        prediction = {"targets":[{"id":"public-action-response","kind":"response","domain":[0,1,2,3]}],
                      "output_abstraction":{"quotient":learned}, "output_partitions":[public,learned]}

        def kl(left, right):
            return sum(p*math.log(p/q) for p,q in zip(left,right,strict=True))

        def measured(value):
            return {"status":"finite_estimate", "outside":[], "kl":value}

        fine = kl(prior,posterior)
        legacy = {"outcome":measured(0.0), "conditional":{"status":"finite_estimate","kl":fine}}
        learned_coarse = kl((0.4,0.2,0.4),(0.2,0.4,0.4))
        record = {"prediction":measured(fine), "projection":{"quotient":public, **legacy},
                  "projections":[{"mapping":public, **legacy},
                                 {"mapping":learned,"outcome":measured(learned_coarse),
                                  "conditional":{"status":"finite_estimate","kl":fine-learned_coarse}}]}
        logs = [math.log(p) for p in prior], [math.log(p) for p in posterior]
        checked_predictive_change(prediction,*logs,record)
        altered = deepcopy(record)
        altered["projections"][1]["conditional"]["kl"] = 0
        with self.assertRaisesRegex(ValueError,"did not decompose"):
            checked_predictive_change(prediction,*logs,altered)
        altered = deepcopy(prediction)
        altered["output_partitions"] = [public,{"position":0,"classes":[0,0,1,2]}]
        with self.assertRaisesRegex(ValueError,"moved to different receipt ports"):
            checked_predictive_change(altered,*logs,record)

        full = {"position":0, "classes":[0,1,2,3]}
        first = {"event":"split-1", "quotient":learned}
        second = {"event":"split-2", "quotient":full}
        prediction.update(predictive_public_lineage_contract=1, public_output_contract=2, provenance="live_decision",
                          output_abstraction={"quotient":full,"lineage":[first,second]},
                          output_partitions=[public,learned,full])
        record["projections"].append(dict(mapping=full,outcome=measured(fine),
                                          conditional=dict(status="finite_estimate",kl=0.0)))
        record["public_refinement_kl"] = [
            dict(event="split-1",parent_event=None,conditional=dict(status="finite_estimate",kl=learned_coarse)),
            dict(event="split-2",parent_event="split-1",conditional=dict(status="finite_estimate",kl=fine-learned_coarse)),
        ]
        checked_predictive_change(prediction,*logs,record)
        for field in ("parent_event","conditional"):
            forged=deepcopy(record)
            forged["public_refinement_kl"][1][field] = forged["public_refinement_kl"][0][field]
            with self.assertRaisesRegex(ValueError,"confirmation order|did not decompose"):
                checked_predictive_change(prediction,*logs,forged)
        without_chain = {k:v for k,v in record.items() if k != "public_refinement_kl"}
        with self.assertRaisesRegex(ValueError,"lost a confirmed public refinement"):
            checked_predictive_change(prediction,*logs,without_chain)

    def test_advertised_closure_version_cannot_skip_the_receipt_audit(self):
        from scripts.v14_public_prefix import tracks_cognitive_closure
        with TemporaryDirectory() as folder:
            public = Path(folder)
            session = public / "learning/session.json"
            self.assertFalse(tracks_cognitive_closure(public))
            session.parent.mkdir()
            session.write_text(json.dumps({"source_semantics_version": 1}))
            self.assertFalse(tracks_cognitive_closure(public))
            import re
            entry = (Path(__file__).resolve().parents[2] / "scripts/run.jl").read_text()
            current = int(re.search(r'"cognitive_closure_version"\s*=>\s*(\d+)',entry)[1])
            for version in (1, 21, 22, 23, current):
                session.write_text(json.dumps({"cognitive_closure_version": version}))
                self.assertTrue(tracks_cognitive_closure(public))
            for version in (0, current+1, None, True, 22.0, "22"):
                session.write_text(json.dumps({"cognitive_closure_version": version}))
                with self.assertRaisesRegex(ValueError, "Unsupported cognitive closure version"):
                    tracks_cognitive_closure(public)

    def test_frozen_release_copies_only_committed_library_ancestry(self):
        from scripts.v14_public_prefix import checked_source_epoch, freeze_prefix, joint_composition_path, public_library_head
        with TemporaryDirectory() as directory:
            public = Path(directory) / "public"
            def write(name, value):
                path = public / name
                path.parent.mkdir(parents=True, exist_ok=True)
                data = json.dumps(value).encode()
                path.write_bytes(data)
                return hashlib.sha256(data).hexdigest()
            def block(value, folder="blobs", prefix="", suffix=""):
                ref = hashlib.sha256(json.dumps(value).encode()).hexdigest()
                write(f"{folder}/{prefix}{ref}{suffix}", value)
                return ref
            for name in ("supervision.json","native-access.json","agent.toml","arc-source.json","supervisor.lock"):
                write(name, {})
            write("learning/session.json", {"source_semantics_version": 1, "knowledge_release_version": 1})
            old = block({"index": 0}, "publication", suffix=".json")
            pub = block({"applied_jobs": {"job": old}}, "publication", suffix=".json")
            joint = block({"version": 2}, "publication/joint-compositions", suffix=".json")
            construction = block({"entries": [], "evidence":[{"joint_evidence":{"certificate":joint}}]},
                                 "publication", "construction-", ".json")
            head = {"publication": pub, "construction": construction}
            orphan = block({"index": 1}, "publication", suffix=".json")
            write("publication/current.json", {"publication": orphan})
            ref, cmd = "e-0123456789abcdef-c000000001", "c000000001"
            event = dict(event_id=ref, command_ref=cmd, before_ref=None, sequence=1, action={"id": 0},
                         request_sha256=hashlib.sha256(b"{}").hexdigest(), response_blob=block({"frame":[]}))
            write(f"commands/{cmd}.json", dict(event, completion="confirmed", request_body="{}"))
            write(f"events/{ref}.json", event)
            write(f"predictions/{cmd}.json", {})
            proof = block({"frames":[]})
            write(f"grounding/{ref}.json", {"frames":[]})
            manifest = dict(parent=None, event=ref, sequence=1, response=event["response_blob"],
                            changes={"phase":"settled"}, source_watermarks=dict(confirmed=ref, completed=ref,
                            continuation=None, proof=proof), knowledge_release=dict(library=head, generation=1, pending={}))
            root = block(manifest)
            marker = "learning/cognitive-current.json"
            write(marker, {"manifest":root})
            journal = f"learning/cognitive-journal/{ref}-settled.json"
            write(journal, {"manifest":root})
            frozen = Path(directory) / "frozen"
            freeze_prefix(public, frozen, [event])
            self.assertEqual(public_library_head(frozen), head)
            self.assertEqual(sorted(p.name for p in (frozen/"publication").iterdir()),
                             sorted([old+".json", pub+".json", "construction-"+construction+".json", "joint-compositions"]))
            self.assertEqual((frozen/joint_composition_path(joint)).read_bytes(),
                             (public/joint_composition_path(joint)).read_bytes())
            # The construction owner's physical chunks and the logical row
            # references must both survive a frozen prefix.
            nested = block(dict(source="construction"))
            rows = [dict(id="active", execution=dict(program="p", source=nested))]
            contents = json.dumps(rows).encode()
            import zlib
            compressed = zlib.compress(contents)
            part = hashlib.sha256(compressed).hexdigest()
            (public/"blobs"/part).write_bytes(compressed)
            owner = dict(codec="zlib-gear-v1", chunks=[part], bytes=len(contents),
                         sha256=hashlib.sha256(contents).hexdigest())
            cursor = dict(format="construction-cursors/v1", source=owner, count=1)
            pending = dict(open_construction=dict(cursors=cursor))
            revised = dict(manifest, knowledge_release=dict(manifest["knowledge_release"], pending=pending))
            updated = dict(manifest=block(revised))
            write(marker, updated)
            write(journal, updated)
            retained = Path(directory) / "construction"
            freeze_prefix(public, retained, [event])
            self.assertEqual(public_library_head(retained), head)
            self.assertEqual((retained/"blobs"/nested).read_bytes(), (public/"blobs"/nested).read_bytes())
            self.assertEqual((retained/"blobs"/part).read_bytes(), compressed)
            (retained/"blobs"/part).write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "blob changed"):
                public_library_head(retained)
            write(marker, {"manifest":root})
            write(journal, {"manifest":block(dict(manifest, orphan=True))})
            with self.assertRaisesRegex(ValueError, "uncommitted"):
                freeze_prefix(public, Path(directory)/"invalid", [event])
            manifest["source_watermarks"]["proof_storage"] = "grounding"
            (public/"blobs"/proof).unlink()
            pointer = {"manifest":block(manifest)}
            write(marker, pointer)
            write(journal, pointer)
            deduplicated = Path(directory) / "grounding-proof"
            freeze_prefix(public, deduplicated, [event])
            ground = deduplicated/"grounding"/f"{ref}.json"
            self.assertEqual(checked_source_epoch(deduplicated, event, ground.read_bytes())[1], pointer)
            self.assertFalse((deduplicated/"blobs"/proof).exists())
            with self.assertRaisesRegex(ValueError, "disagrees"):
                checked_source_epoch(deduplicated, event, ground.read_bytes()+b" ")

    def test_frozen_prefix_retains_only_used_joint_certificates(self):
        from scripts.v14_public_prefix import freeze_prefix, joint_composition_path

        with TemporaryDirectory() as directory:
            public = Path(directory) / "public"

            def write(name, data):
                path = public / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(data))

            for name in ("supervision.json", "native-access.json", "agent.toml", "arc-source.json", "supervisor.lock"):
                write(name, {})
            response = hashlib.sha256(b"{}").hexdigest()
            write("blobs/" + response, {})
            selected = []
            for seq, action in enumerate((0, 1), 1):
                cmd = f"c{seq:09d}"
                ref = "e-0000000000000000-" + cmd
                event = dict(event_id=ref, command_ref=cmd, sequence=seq, action=dict(id=action),
                             before_ref=selected[-1]["event_id"] if selected else None,
                             request_sha256=response, response_blob=response)
                write(f"events/{ref}.json", event)
                write(f"commands/{cmd}.json", dict(event, request_body="{}", completion="confirmed"))
                write(f"predictions/{cmd}.json", {})
                selected.append(event)
            cert = joint_composition_path(response)
            other = joint_composition_path("a" * 64)
            write(cert, {})
            write(other, {"unused": True})
            write(f"decisions/{cmd}.json", {"effect_declarations": [
                {"expression": {"joint_output": {"certificate": response}}}
            ]})
            write(f"checks/{cmd}.json", {})
            write(f"learning/cognitive-journal/{event['before_ref']}-dispatch.json", {"manifest": response})
            copied = Path(directory) / "frozen"
            freeze_prefix(public, copied, selected)
            self.assertEqual((copied / cert).read_bytes(), (public / cert).read_bytes())
            self.assertFalse((copied / other).exists())

    def test_endpoint_support_experiment_checks_origin_selection_and_control(self):
        from scripts.v14_public_validation import checked_endpoint_support_experiments
        request=dict(kind="supporting_endpoint_response",scope="owner",event="negative",before_ref="previous",
                     ticket="ticket",window="indexed",phase=1)
        reads=["previous","negative"]
        trial=dict(key="owner",scope="support_experiment",support_requests=[request],supported_here=False,
                   contrast=True,domain_definition=dict(restricted=True),reads=reads,
                   query_refs=[dict(query_ref="port",window="indexed",expected=3,independent=True)])
        decision=dict(public_relation_task=dict(transitions=[trial]),task_arbitration=dict(choice=dict(question="q")),
                      question_contracts=[dict(question="q",source="endpoint",queries=["port"])])
        pred=dict(predicted_values={"endpoint-support-requests-owner":[request]},event_reads=reads)
        waiting={("owner","negative"):request}
        def check(current=decision, history=waiting):
            return checked_endpoint_support_experiments(current,pred,set(reads),history)
        self.assertEqual(check(),[dict(scope="owner",origin="negative",selected=True)])
        self.assertFalse(check(dict(decision,question_contracts=[]))[0]["selected"])
        with self.assertRaisesRegex(ValueError,"verified original"):
            check(history={("owner","negative"):dict(request,phase=0)})
        with self.assertRaisesRegex(ValueError,"unqualified"):
            check(dict(decision,adopted_proofs=[dict(query_ref="port")]))
        with self.assertRaisesRegex(ValueError,"differs from its dispatched trial"):
            check(dict(decision,public_relation_task=None))

    def test_triggered_revision_is_graded_against_its_continuous_successor(self):
        from tests.bench.check_v14_process import process_grade
        from tests.bench.v14_program_process import p24_continuation_failures
        a=dict(event="A",before="start",action={"id":1},verified_ports=[dict(ref="q",adopted=True,status="refuted")])
        b=dict(event="B",before="A",action={"id":2},verified_ports=[])
        revision=dict(counterexample="A",old_query="q")
        report=dict(obligation_ledger=[a],P24_scope_withdrawals=[],P24_confirmed_revisions=[])
        self.assertEqual(p24_continuation_failures(report),[])
        self.assertEqual(process_grade(False,dict(failures=[]))[0],"UNCOVERED")
        report["obligation_ledger"]=[a,b]
        violations=p24_continuation_failures(report)
        self.assertEqual([r["reason"] for r in violations],["adopted_scope_not_withdrawn","missing_revised_use"])
        self.assertEqual(process_grade(True,dict(failures=violations))[0],"FAIL")
        report["P24_scope_withdrawals"]=[revision]
        report["P24_confirmed_revisions"]=[dict(revision,confirmed_successor="later")]
        self.assertEqual(p24_continuation_failures(report)[0]["reason"],"missing_revised_use")
        b["action"]={"id":1}
        self.assertEqual(p24_continuation_failures(report)[0]["reason"],"confirmed_action_repeated")
        b["action"]={"id":2}
        report["P24_confirmed_revisions"]=[dict(revision,confirmed_successor="B")]
        self.assertEqual(p24_continuation_failures(report),[])
        self.assertEqual(process_grade(True,{})[0],"PASS")
        b["before"]="reset"
        report["P24_confirmed_revisions"]=[]
        self.assertEqual(p24_continuation_failures(report),[])

    def setUp(self):
        self.action = {"id": 5}
        self.event = {"event_id": "observed", "before_ref": "previous", "action": self.action}
        self.prior = {"game_id": "game", "guid": "session", "state": "NOT_FINISHED", "levels_completed": 0,
                      "available_actions": [5], "frame": [[[0, 2, 0, 0]]]}
        self.response = dict(self.prior, full_reset=False, frame=[[[0, 0, 2, 0]]])
        self.earlier = {"previous", "witness"}

    def test_level_progress_only_proves_pending_joint_base_outputs(self):
        subject = ["published_joint_effects", [5, -1, -1]]
        outputs = [dict(port=i, channel=f"object-{i}", definition=f"d{i}", definition_version="v",
                        semantic_digest="joint", query_ref=f"ref-{i}") for i in (1, 2)]
        identity = [[r[k] for k in ("port", "channel", "definition", "definition_version", "semantic_digest")]
                    for r in outputs]
        question = semantic_digest(["base", [subject, identity]])
        model = dict(source="base", reason=subject[0], subject=subject, question=question, action=self.action)
        base = dict(model, control=True, model_outputs=outputs)
        contract = dict(model, queries=["ref-1", "ref-2"], before_ref="previous")
        declarations = [dict(r, before_ref="previous", action=self.action, guard="proven", holds=True,
                             phase=-1, window="final", semantics="sufficient", reads=["witness"],
                             value=[0, 0], qualification="here", context="scene") for r in outputs]
        frozen = {"claim-" + q["query_ref"]: deepcopy(q) for q in declarations}
        frozen["question-" + question] = deepcopy(contract)
        prediction = dict(predicted_values=frozen, event_reads=["witness"], query_scope=list(frozen))
        decision = dict(question_contracts=[contract], effect_declarations=declarations,
                        task_arbitration=dict(baseline=base, candidates=[base]))
        results = [dict(q, event="observed", observation_reason="level_boundary", observable=False,
                        independent=False, applicability="applicable", actual=None, raw_value=None, raw_effect=None,
                        status="unknown", agreement="unknown", joint_status="unresolved") for q in declarations]
        answer = dict(contract, event="observed", attempted=True, status="pending", reason="requires_further_evidence")
        check = dict(question_settlement=dict(questions=[answer]), effect_query_checks=results)
        after = dict(self.response, levels_completed=1)
        effects = {}

        def verify(response=after, rows=results):
            return checked_question_outcomes(decision, dict(check, effect_query_checks=rows), self.event, self.prior,
                                             response, (), (), prediction=prediction, question_effects=effects)

        self.assertEqual(verify(), {question: ("pending", "requires_further_evidence")})
        self.assertEqual(effects, {})
        for other in (self.response, dict(after, guid="other"), dict(after, full_reset=True), dict(after, game_id="other")):
            self.assertEqual(verify(other), {})
        for changed in (dict(status="supported"), dict(raw_effect=False), dict(independent=True),
                        dict(event="other"), dict(phase=0), dict(actual=[0, 0]), dict(observation_reason="missing")):
            with self.assertRaises(ValueError):
                verify(rows=[results[0], dict(results[1], **changed)])
        for rows in (results[:1], results + results[:1]):
            with self.assertRaises(ValueError):
                verify(rows=rows)
        frozen["claim-ref-2"]["value"] = [1, 0]
        with self.assertRaises(ValueError):
            verify()
        frozen["claim-ref-2"]["value"] = [0, 0]
        answer.update(status="resolved", reason="declared_action_outputs_checked")
        with self.assertRaises(ValueError):
            verify()

    def test_shared_base_model_contract_retains_its_original_joint_ports(self):
        from scripts.v14_public_validation import check_base_model_service
        subject=["published_joint_effects",[5,-1,-1]]
        outputs=[dict(port=i,channel=f"object-{i}",definition=f"d{i}",definition_version="model",semantic_digest="joint",
                      query_ref=f"ref-{i}") for i in (1,2)]
        declarations={r["query_ref"]:dict(r,before_ref="previous",action=self.action,guard="proven",holds=True) for r in outputs}
        def proposal(outputs):
            identity=[[r[k] for k in ("port","channel","definition","definition_version","semantic_digest")] for r in outputs]
            return dict(source="base",reason=subject[0],subject=subject,action=self.action,control=True,
                        model_outputs=outputs,question=semantic_digest(["base",[subject,identity]]))
        def verify(base,rows,refs):
            contract=dict(source="base",reason=subject[0],subject=subject,question=base["question"],queries=refs)
            check_base_model_service(dict(baseline=base,candidates=[base]),contract,rows,self.event,required=True)
        base=proposal(outputs)
        verify(base,declarations,["ref-1","ref-2"])
        with self.assertRaisesRegex(ValueError,"joint outputs"):
            verify(proposal(outputs[:1]),declarations,["ref-1"])
        with self.assertRaisesRegex(ValueError,"unrelated frozen effect"):
            verify(base,dict(declarations,**{"ref-2":dict(declarations["ref-2"],before_ref="other")}),["ref-1","ref-2"])
        missing=dict(base)
        missing.pop("model_outputs")
        with self.assertRaisesRegex(ValueError,"original model proposal"):
            verify(missing,declarations,[])
        contract=dict(question=base["question"],source="base",subject=subject,reason=subject[0],
                      before_ref="previous",action=self.action,queries=["ref-1","ref-2"])
        def result(status,reason,votes):
            row=dict(contract,event="observed",attempted=True,status=status,reason=reason)
            return checked_question_outcomes(dict(question_contracts=[contract]),dict(question_settlement=dict(questions=[row])),
                self.event,self.prior,self.response,[],[],question_effects=votes)
        self.assertTrue(result("resolved","declared_action_outputs_checked",{"ref-1":"refuted","ref-2":"supported"}))
        self.assertTrue(result("pending","requires_further_evidence",{"ref-1":"refuted","ref-2":"unknown"}))
        self.assertFalse(result("resolved","declared_action_outputs_checked",{"ref-1":"supported"}))

    def test_control_owner_observes_role_without_taking_control(self):
        ports=[dict(port=1,channel="subject",input=[[1,0,2]])]
        roles=[dict(port=1,channel="subject",support=[[1,0,2]],prior=[2])]
        original=dict(original="step",owner="program",subject=["published",2],ports=ports,roles=roles,
                      missing="role_binding",outputs=[],reads=[],wake="recheck_bound_control_proof")
        evidence=dict(original,signature="scope")
        c=dict(question="observation",source="control_observation",reason="observe_required_control_evidence",
               subject=original["subject"],before_ref="previous",action=self.action,queries=[],evidence=evidence)
        proposal=dict(c,ready=True,control=False)
        decision=dict(question_contracts=[c],task_arbitration=dict(candidates=[proposal],control_blocked={"step":original}))
        row=dict(c,event="observed",attempted=True,status="resolved",reason="required_role_observed",
                 role_readings=[dict(port=1,values=[0])])
        def verify(row,reply):
            return checked_question_outcomes(decision,dict(question_settlement=dict(questions=[row])),self.event,
                                             self.prior,reply,[],[])
        self.assertTrue(verify(row,self.response))
        with self.assertRaisesRegex(ValueError,"public frame"):
            verify(dict(row,role_readings=[dict(port=1,values=[2])]),self.response)
        self.assertTrue(verify(dict(row,reason="awaiting_required_role",status="pending",
                                   role_readings=[dict(port=1,values=None)]),dict(self.response,full_reset=True)))
        proposal["control"]=True
        with self.assertRaisesRegex(ValueError,"necessary public outputs"):
            verify(row,self.response)

    def test_history_information_carrier_is_bound_to_the_original_receipts(self):
        from tests.bench.v14_computation_process import frontier_information_observation, canonical
        trace={}
        old={"width":1,"receipts":False}
        fine={"width":2,"receipts":False}
        context=response_context(self.prior)
        carrier, matrix_rows, history_reads=[], [], []
        visits=["aa","bb"]
        for i,(label,first_action,target) in enumerate(zip(visits,(1,4),(2,3))):
            reset,prefix,common=label+"-reset",label+"-first",label+"-last"
            def record(ref, parent, action, number, raw):
                trace[ref]=(dict(event_id=ref,before_ref=parent,action={"id":action},sequence=number),raw)
            record(reset,None,0,4*i,self.prior)
            record(prefix,reset,first_action,4*i+1,self.prior)
            record(common,prefix,5,4*i+2,self.prior)
            result=dict(self.prior,frame=[[[target]]])
            record(label,common,5,4*i+3,result)
            action=[5,-1,-1]
            inputs=[[first_action,-1,-1],action]
            reads=[prefix,common]
            output=[response_context(result),result["state"],False]
            carrier.append(dict(event=label,before_ref=common,prefix_reads=reads,weight=1,action=action,
                                fine=inputs,old=[action],refined=inputs,output=output))
            matrix_rows.append(dict(history=inputs,cells=[dict(action=action,status="observed",outcomes=[output],
                                                              reads=[common,label])]))
            history_reads.append(reads)
        report=dict(context=context,before_scope=old,after_scope=fine,fine=fine,reads=visits,actions=[action],
                    target="public_successor_context_and_outcome",measure="uniform_over_confirmed_observed_interventions",
                    unit="nats",before=math.log(2),after=0.0,complete=True,total_weight=2,cutoff="bb",
                    carrier_sha256=canonical(carrier),fine_domain="common_refinement_of_observed_history_scopes",
                    interpretation="historical_pre_action_reinterpretation",recovered=math.log(2),tolerance=1e-10)
        refinement=dict(context=context,status="refined",before_width=1,before_receipts=False,**fine,
                        input_information_loss=report,evidence=visits,history_reads=history_reads,
                        response_matrix=dict(context=context,**fine,actions=[action],available_actions=[5],
                                             coordinate_domain=0,unrecorded_response="unknown",rows=matrix_rows))
        def verify():
            return frontier_information_observation(trace["bb"][0],refinement,trace.__getitem__,visits,old,require_carrier=True)
        self.assertEqual(verify()["carrier_sha256"],canonical(carrier))
        for field,bad in [("cutoff","aa"),("fine_domain","all_history"),("recovered",0),("carrier_sha256",canonical(carrier[:1]))]:
            original=report[field]
            report[field]=bad
            with self.assertRaisesRegex(ValueError,"frozen population"):
                verify()
            report[field]=original

    def test_spatial_window_unknown_cannot_use_its_later_final_binding(self):
        source=dict(self.prior,frame=[[[2,3,0,0,0,0,0]]],available_actions=[1,5])
        prior=dict(self.prior,frame=[[[0,2,3,0,0,0,0]]])
        response=dict(self.response,frame=[[[2,3,0,0,2,3,0]],[[0,0,0,2,3,0,0]]])
        start=dict(sequence=1,action={"id":0},before_ref=None)
        previous=dict(sequence=2,action={"id":1},before_ref="start")
        event=dict(self.event,sequence=3)
        receipts={"start":(start,source),"previous":(previous,prior)}
        role=[[0,0,2],[1,0,3]]
        context=semantic_digest([0,*frame_identity(prior["frame"][-1]),[5],[1,-1,-1]])
        scope=semantic_digest([context,role,[]])
        subject=["test_unbound_spatial_action",[1,0],scope]
        question=semantic_digest(["spatial",[*subject,[5,-1,-1]]])
        binding=dict(point=[1,0],orientation=1)
        final=dict(point=[3,0],orientation=1)
        query=dict(before_ref="previous",scope=scope,action=self.action,reads=["start","previous"],
                   role=role,orientations=[],binding=binding)
        contract=dict(question=question,before_ref="previous",action=self.action,queries=[],source="spatial",
                      reason=subject[0],subject=subject,spatial_probe=query)
        observed=dict(boundary="continuous",first_landing=None,final=final,phases=[
            dict(phase=0,status="ambiguous",binding=None),dict(phase=1,status="observed",binding=final)])
        row=dict(contract,event=event["event_id"],attempted=True,status="pending",
                 reason="spatial_window_unresolved",observed=observed)
        decision=dict(question_contracts=[contract])
        prediction=dict(predicted_values={"question-"+question:contract},event_reads=query["reads"])
        check=dict(question_settlement=dict(questions=[row]))
        args=(decision,check,event,prior,response,(),())
        kwargs=dict(receipt=receipts.__getitem__,prediction=prediction)
        self.assertEqual(checked_question_outcomes(*args,**kwargs),{question:("pending","spatial_window_unresolved")})
        observed["first_landing"]=final["point"]
        with self.assertRaisesRegex(ValueError,"raw ordered frames"):
            checked_question_outcomes(*args,**kwargs)

        def effect(cell):
            return dict(family="translation",before=[cell],after=[cell],values=[0,0],changed=[],
                        context={"stationary_probe": {"question":question,"scope":scope}})

        effects=[effect([1,0,2]),effect([2,0,3])]
        phase_outputs=[dict(query=semantic_digest(["translation",None,e["before"],e["after"],e["values"]]),
                            values=[[0,0],[0,0]]) for e in effects]
        check["evidence"]=dict(effects=effects,public_delta=dict(phase_outputs=phase_outputs))
        observed["first_landing"]=None
        with self.assertRaisesRegex(ValueError,"differ from the original bound role"):
            checked_stationary_spatial_effects(decision,check,prediction,event,prior,response,receipts.__getitem__,enabled=True)
        hold=dict(response,frame=[prior["frame"][-1]]*2)
        observed.update(first_landing=binding["point"],final=binding,
                        phases=[dict(phase=i,status="observed",binding=binding) for i in range(2)])
        checked_stationary_spatial_effects(decision,check,prediction,event,prior,hold,receipts.__getitem__,enabled=True)
        omitted=deepcopy(check)
        omitted["evidence"]["effects"].pop()
        with self.assertRaisesRegex(ValueError,"differ from the original bound role"):
            checked_stationary_spatial_effects(decision,omitted,prediction,event,prior,hold,receipts.__getitem__,enabled=True)
        phase_outputs[0]["values"].pop()
        with self.assertRaisesRegex(ValueError,"lost a read at its original phase"):
            checked_stationary_spatial_effects(decision,check,prediction,event,prior,hold,receipts.__getitem__,enabled=True)

    def test_survey_keeps_the_viewpoint_open_until_its_final_frame_is_read(self):
        role=[[0,0,2],[1,0,3]]
        source=dict(self.prior,frame=[[[2,3,0,0,0,0,0]]],available_actions=[1,5])
        prior=dict(self.prior,frame=[[[0,2,3,0,0,0,0]]])
        start=dict(sequence=1,action={"id":0},before_ref=None)
        previous=dict(sequence=2,action={"id":1},before_ref="start")
        event=dict(self.event,sequence=3)
        receipts={"start":(start,source),"previous":(previous,prior)}
        context=semantic_digest([0,*frame_identity(prior["frame"][-1]),[5],[1,-1,-1]])
        scope=semantic_digest([context,role,[]])
        reason="inspect_unseen_neighborhood"
        reads=["start","previous"]
        target=[4,0]
        step=[3,0]
        subject=[reason,target]
        domain=semantic_digest(["start","game","session",0,[1,7],role])
        question=semantic_digest(["spatial",[*subject,domain]])
        survey=dict(viewpoint=target,step=step,window="final",scene="start")
        query=dict(before_ref="previous",scope=scope,action=self.action,reads=reads,role=role,orientations=[],
                   binding=dict(point=[1,0],orientation=1),survey=survey,
                   forecast=dict(destination=step,frontier=target,role_reads=reads,orientation=None))
        contract=dict(question=question,before_ref="previous",action=self.action,queries=[],source="spatial",
                      reason=reason,subject=subject,spatial_probe=query)
        model=dict(reason=reason,id=5,role=[1,0],frontier=target,destination=step,reads=reads,survey_scope=scope,
                   survey_domain=domain,survey=dict(viewpoint=target,step=step,scene="start"))
        prediction=dict(predicted_values={"question-"+question:contract},event_reads=reads)
        decision=dict(question_contracts=[contract],spatial_experiment=model)

        def check(point):
            frame=[[0]*7]
            frame[0][point[0]:point[0]+2]=[2,3]
            arrived=point==target
            binding=dict(point=point,orientation=1)
            shape,digest=frame_identity(frame)
            view=dict(point=point,phase=0,shape=shape,digest=digest) if arrived else None
            observed=dict(boundary="continuous",phases=[dict(phase=0,status="observed",binding=binding)],
                          first_landing=point,final=binding,forecast_agreement="supported" if point==step else "refuted",
                          viewpoint_frame=view)
            expected=("resolved","survey_viewpoint_observed") if arrived else ("pending","survey_viewpoint_pending")
            row=dict(contract,event=event["event_id"],attempted=True,status=expected[0],reason=expected[1],observed=observed)
            def verify():
                return checked_question_outcomes(decision,dict(question_settlement=dict(questions=[row])),
                    event,prior,dict(self.response,frame=[frame]),(),(),receipt=receipts.__getitem__,prediction=prediction)
            self.assertEqual(verify(),{question:expected})
            return observed,verify

        decision.update(adopted_proofs=[],task_arbitration=dict(candidates=[dict(question=question,
                        action=self.action,survey_scope=scope)]))
        checked_query_contracts(decision,{},prediction,event,prior,self.response,{})
        without_query={k:v for k,v in contract.items() if k!="spatial_probe"}
        with self.assertRaisesRegex(ValueError,"frozen viewpoint measurement"):
            checked_query_contracts(dict(decision,question_contracts=[without_query]),{},
                dict(prediction,predicted_values={"question-"+question:without_query}),event,prior,self.response,{})
        check(step)
        observed,verify=check(target)
        observed["viewpoint_frame"]["digest"]="different frame"
        with self.assertRaisesRegex(ValueError,"raw ordered frames"):
            verify()
        decision.pop("spatial_experiment")
        check(target)  # A shared command still measures its own frozen survey.
        decision["spatial_experiment"]=dict(model,survey=dict(viewpoint=step,step=step))
        with self.assertRaisesRegex(ValueError,"final viewpoint"):
            check(step)

    def test_numeric_endpoint_compares_frozen_alternatives_on_the_same_count(self):
        event=dict(self.event,sequence=3)
        before=self.prior
        response=dict(self.response,frame=[before["frame"][-1],[[0,2,0,2]]])
        template=[[0,0,2]]
        instance=semantic_digest(["discrete-component-count",template,[]])
        scope=dict(family="count",instance=instance,unit="discrete-component",capacity=None,before=1,meters=[],
                   source=dict(template=template,visibility=[[0,0,0]],include_displays=False,exclusions=[]))
        variable=["reading",instance,1,-1]
        models=[dict(definition=str(i),version="version",value=i) for i in (1,2)]
        context=response_context(before)
        obligation=dict(endpoint_variable=variable,predicate="distinguish",models=models,context=context)
        predictions=[dict(m,query_ref=semantic_digest(["endpoint-reading","previous",[5,-1,-1],variable,
                                                       m["definition"],m["version"]])) for m in models]
        observation=dict(variable=variable,predicate="distinguish",context=context,predictions=predictions,
                         reads=["witness"],readings={"version":scope},attempt=semantic_digest([context,models]))
        contract=dict(question="count",source="endpoint",reason="test_endpoint_transform",before_ref="previous",
                      action=self.action,queries=[p["query_ref"] for p in predictions],observation=observation,
                      subject=["test_endpoint_transform",[5,-1,-1],[],[],obligation])
        row=dict(contract,event=event["event_id"],attempted=True,status="resolved",
                 reason="distinguished_predictions",observed_value=2)
        trial=dict(id="version",instance=instance,input=1,binding=deepcopy(scope),reads=["witness"],
                   alternatives=[dict(definition=m["definition"],value=m["value"],applicable="proven") for m in models])
        prediction=dict(predicted_values={"question-count":contract,"meter-version":trial},event_reads=["witness"])
        args=(dict(question_contracts=[contract]),dict(question_settlement=dict(questions=[row])),event,before,response,(),())
        kwargs=dict(receipt=lambda _: (dict(sequence=1),before),prediction=prediction)
        self.assertEqual(checked_question_outcomes(*args,**kwargs),{"count":("resolved","distinguished_predictions")})
        trial["binding"]["source"]["visibility"]=[]
        with self.assertRaisesRegex(ValueError,"original bound domain"):
            checked_question_outcomes(*args,**kwargs)

    def test_followup_reads_the_original_hold_and_the_ordered_response(self):
        start=dict(self.prior,available_actions=[1,5])
        before=dict(start,frame=[start["frame"][-1],start["frame"][-1]])
        after=dict(self.response,available_actions=[1,5],frame=[self.response["frame"][-1],start["frame"][-1]])
        event=dict(self.event,sequence=3)
        initial=dict(event_id="previous",sequence=2,before_ref="start",action={"id":1})
        ledger={"previous":(initial,before),"start":(dict(sequence=1,action={"id":0}),start)}
        query=dict(kind="delayed_response",window="ordered_receipts",prefix="previous",prefix_before="start",
                   input=initial["action"],followup=self.action)
        obligation=dict(prefix=query["prefix"],prefix_before=query["prefix_before"],action=query["input"])
        contract=dict(question="followup",source="relation",reason="test_delayed_effect",before_ref="previous",
                      action=self.action,queries=[],public_query=query,subject=["test_delayed_effect",[5,-1,-1],[],[],obligation])
        observed=dict(initial_action=initial["action"],followup_action=self.action,
                      initial=dict(event="previous",before="start",boundary="continuous",changes=[0,0],
                                   final_changes=0,same_context=True),
                      followup=dict(event=event["event_id"],before="previous",boundary="continuous",changes=[2,2],
                                    final_changes=0,same_context=True))
        row=dict(contract,event=event["event_id"],attempted=True,status="resolved",reason="ordered_followup_observed",observed=observed)
        prediction=dict(predicted_values={"question-followup":contract},event_reads=["start","previous"])
        args=(dict(question_contracts=[contract]),dict(question_settlement=dict(questions=[row])),event,before,after,(),())
        kwargs=dict(receipt=ledger.__getitem__,prediction=prediction)
        self.assertEqual(checked_question_outcomes(*args,**kwargs),{"followup":("resolved","ordered_followup_observed")})
        observed["followup"]["changes"]=[0,0]
        with self.assertRaisesRegex(ValueError,"original ordered frames"):
            checked_question_outcomes(*args,**kwargs)

    def test_shared_prefix_comparison_reads_both_original_actions_and_histories(self):
        frame=[[0,2,0,0]]
        other_frame=[[0,0,2,0]]
        available=[2,4,5,7]
        before=dict(self.prior,frame=[frame],available_actions=available,full_reset=False)
        baseline_reply=dict(before,frame=[other_frame,frame])
        response=dict(before,frame=[other_frame])
        event=dict(self.event,sequence=7)
        baseline=dict(event_id="baseline",sequence=4,before_ref="source-four",action={"id":7})
        def step(ref,sequence,previous,action):
            return dict(event_id=ref,sequence=sequence,before_ref=previous,action={"id":action})
        for typed in (False,True):
            source_input=before if typed else dict(before,frame=[other_frame])
            ledger={"start":(step("start",1,None,0),before),
                    "source-two":(step("source-two",2,"start",2),before),
                    "source-four":(step("source-four",3,"source-two",4),source_input),
                    "baseline":(baseline,baseline_reply),
                    "latest-two":(step("latest-two",5,"baseline",2),before),
                    "previous":(step("previous",6,"latest-two",4),before)}
            context=response_context(before)
            scope=dict(kind="action_suffix",width=2)
            prefix=[2,4]
            if typed:
                definition=semantic_digest(["public_pre_action_suffix",context,2,True])
                scope=dict(kind="declared_history",width=2,receipts=True,definition=definition)
                tag=semantic_digest([context,[]])
                prefix=[definition,[[[i,-1,-1],tag] for i in (2,4)]]
            subject=[["prefix_contrast",prefix,baseline["action"]],[5,-1,-1]]
            question=semantic_digest(["experiment",subject])
            query=dict(kind="prefix_contrast_response",window="ordered_receipts",question=question,
                       before="previous",baseline_before="source-four",baseline_event="baseline",baseline=baseline["action"],
                       action=self.action,prefix=prefix,level=0,available=available,context=context,
                       baseline_context=response_context(source_input),history_scope=scope,
                       baseline_history=["source-two","source-four"],current_history=["latest-two","previous"],
                       reads=["baseline","source-four","previous","source-two","latest-two"])
            contract=dict(question=question,source="experiment",reason="distinguish_public_experiment",
                          before_ref="previous",action=self.action,queries=[],subject=subject,public_query=query)
            answer=dict(contract,attempted=True,event="observed",status="resolved",reason="ordered_prefix_contrast_observed",
                        observed=dict(baseline=receipt_window_counts(baseline,source_input,baseline_reply,include_edits=True),
                                      response=receipt_window_counts(event,before,response,include_edits=True),same_public_input=typed))
            decision=dict(question_contracts=[contract],experiment_obligation=dict(action=self.action,
                duties=[dict(question=question,obligation=dict(prefix=prefix,baseline=baseline["action"],baseline_event="baseline"))]))
            prediction=dict(predicted_values={"question-"+question:contract},event_reads=query["reads"])
            args=(decision,dict(question_settlement=dict(questions=[answer])),event,before,response,(),())
            kwargs=dict(receipt=ledger.__getitem__,prediction=prediction)
            self.assertEqual(checked_question_outcomes(*args,**kwargs),{question:("resolved","ordered_prefix_contrast_observed")})
            answer["observed"]["baseline"]["changes"][0]+=1
            with self.assertRaisesRegex(ValueError,"original ordered frames"):
                checked_question_outcomes(*args,**kwargs)
            query["current_history"]=["source-two","previous"]
            with self.assertRaisesRegex(ValueError,"original action history"):
                checked_question_outcomes(*args,**kwargs)

    def test_support_membership_reads_the_declared_phase_and_preserves_fine_refutations(self):
        context = semantic_digest([0, [1, 4], hashlib.sha256(bytes([0, 2, 0, 0])).hexdigest(), [5]])
        response = dict(self.response, frame=[[[0, 6, 0, 0]], [[0, 7, 0, 0]]])
        decision = dict(action=self.action, before_ref="previous", public_relation_task=dict(transitions=[]))
        checks = []
        predictions = []
        frozen = {}
        for value in (5, 7):
            key, version = f"support-{value}", f"v{value}"
            claim = dict(kind="support_transform", cells=[[1, 0, 1, value]], missing=[], unbound=False,
                         query_color=7, source_color=2, known=1, total=1, frame_index=0)
            operand = ["pixel", 1, 0, 1, 7]
            ref = semantic_digest(dict(definition_version=version, obligation=[key, operand, value],
                binding=["input", operand], before_ref="previous", action=self.action, context=context,
                window="indexed", phase=0))
            port = dict(query_ref=ref, operand=operand, expected=value, window="indexed", phase=0,
                        context=context, before_ref="previous", definition_version=version, semantic_digest=key,
                        independent=True)
            trial = dict(key=key, version=version, signature="input", expected=claim, query_refs=[port], reads=["witness"])
            decision["public_relation_task"]["transitions"].append(trial)
            frozen[f"endpoint-{key}"] = claim
            checks.append(dict(key=key, version=version, queries=[dict(port, event="observed", raw_value=6,
                raw_effect=False, applicability="applicable", agreement="refuted", observable=True)]))
            predictions.append(dict(query_ref=ref, definition=key, version=version, value=value == 7))
        variable = ["support", 1, 0, 7, "indexed", 0]
        observation = dict(variable=variable, predicate="distinguish", context=context, predictions=predictions)
        contract = dict(question="membership", source="endpoint", reason="test_endpoint_transform",
                        before_ref="previous", action=self.action, queries=[p["query_ref"] for p in predictions],
                        observation=observation, subject=["test_endpoint_transform", [5, -1, -1]])
        row = dict(contract, event="observed", attempted=True, status="resolved", reason="distinguished_predictions",
                   observed_value=False)
        decision["question_contracts"] = [contract]
        check = dict(event_ref="observed", question_settlement=dict(questions=[row]),
                     public_relation_feedback=dict(feedback=dict(transition_checks=checks)))
        windows = checked_endpoint_windows(decision, check, dict(predicted_values=frozen), self.event,
                                           self.prior, response, self.earlier)
        self.assertEqual([q["outcome"] for q in windows], ["refuted", "refuted"])
        args = (decision, check, self.event, self.prior, response, windows, [])
        self.assertEqual(checked_question_outcomes(*args), {"membership": ("resolved", "distinguished_predictions")})
        row["observed_value"] = True
        with self.assertRaisesRegex(ValueError, "raw endpoint measurement"):
            checked_question_outcomes(*args)
        row["observed_value"] = False
        observation["variable"] = ["support", 1, 0, 7, "final", -1]
        with self.assertRaisesRegex(ValueError, "different endpoint variables"):
            checked_question_outcomes(*args)

    def test_measured_history_probe_requires_the_original_pair_and_equal_public_scene(self):
        action = self.action
        ledger = {
            "reset": (dict(sequence=1,action={"id":0},before_ref=None),self.prior),
            "a": (dict(sequence=2,action=action,before_ref="reset"),self.response),
            "b": (dict(sequence=3,action=action,before_ref="a"),self.prior),
        }
        context = response_context(self.prior)
        root = digest(["controlled-history-prefix",context])
        steps = [["5:-1:-1",historical_output(ledger,eid,{})] for eid in ("a","b")]
        target = root
        for primitive,observed in steps:
            target = digest([target,primitive,observed])
        probe = dict(source_prefix=root,source_before="reset",context=context,target_prefix=target,events=["a","b"])
        model = dict(episodes=[dict(steps=[dict(event=e,input=i,output=o) for e,(i,o) in zip(("a","b"),steps)])],
                     spectral=dict(origin=context,prefix_root=root,output_scope_digest=digest({}),
                                   construction_episode_count=1,validation_events=[],
                                   tests=[dict(steps=steps,source=dict(selection="measured_shifted_test",
                                                                      prefix=root,events=["a","b"]))]))
        definition = history_test_definition(model,0,None,probe)
        check_measured_history_probe(ledger,model,definition,probe,"b",{})
        modified = dict(ledger,b=(ledger["b"][0],self.response))
        with self.assertRaisesRegex(ValueError,"original equal public scene"):
            check_measured_history_probe(modified,model,definition,probe,"b",{})
        with self.assertRaisesRegex(ValueError,"original measured adjacent window"):
            history_test_definition(model,0,None,dict(probe,events=["b","a"]))

    def test_guard_clause_family_keeps_every_original_minimal_condition(self):
        from tests.bench.v14_construction_process import check_guard_clause_family, valid_groups

        observed = [{1,2},{2,3},{1,2,3},{1,2}]
        events = ["negative-a","negative-b","superset","repeated"]
        proof = dict(negatives=events,clauses=[[1,2],[2,3]])
        check_guard_clause_family(proof,observed,events)
        self.assertEqual(valid_groups(observed,3),valid_groups(proof["clauses"],3))
        with self.assertRaisesRegex(ValueError,"complete family"):
            check_guard_clause_family(dict(proof,clauses=[[1,2]]),observed,events)
        with self.assertRaisesRegex(ValueError,"original minimal conditions"):
            check_guard_clause_family(dict(proof,negatives=events[:-1]),observed,events)

    def test_reaching_history_freezes_the_original_continuous_prefix(self):
        def event(ref,before,sequence,action=5):
            return dict(event_id=ref,before_ref=before,action={"id":action},sequence=sequence)

        ledger = {
            "original-reset": (event("original-reset",None,1,0), self.prior),
            "prepared": (event("prepared","original-reset",2), self.prior),
            "witness": (event("witness","prepared",3), self.response),
            "live-reset": (event("live-reset","witness",4,0), self.prior),
            "attempt": (event("attempt","live-reset",5), self.prior),
        }
        origin = response_context(self.prior)
        root = digest(["controlled-history-prefix",origin])
        expected = historical_output(ledger,"prepared",{})
        target = digest([root,"5:-1:-1",expected])
        model = dict(format="response-history/v3",scopes={},episodes=[
            dict(steps=[dict(event="prepared"),dict(event="witness")])],
            spectral=dict(origin=origin,prefix_root=root,tests=[dict(steps=[["5:-1:-1",expected]],
                source=dict(prefix=target,counterexample="witness",selection="frozen_history_conflict"))]))
        route = dict(model_ref="frozen",column=0,source="witness",prefix=target,scopes={},
                     origin_ref="original-reset",route=["prepared"],current=[],step=1,
                     expected=expected,level=0,origin=origin)
        reads = ["live-reset","original-reset","prepared","witness"]
        contract = dict(subject=[None]*4+[route],action=self.action,question="prepare")
        decision = dict(task_arbitration=dict(choice=dict(question="prepare")),
                        public_relation_task=dict(intent="prepare_history_response",action=self.action,
                                                  obligation=route,reads=reads))
        check = dict(read_events=reads)
        arguments = (ledger, lambda _: model, contract, decision, check, ledger["attempt"][0])
        self.assertEqual(checked_history_preparation(*arguments),("resolved","history_preparation_observed"))
        ledger["attempt"] = ledger["attempt"][0], self.response
        self.assertEqual(checked_history_preparation(*arguments),("resolved","history_preparation_refuted"))
        with self.assertRaisesRegex(ValueError,"measured action prefix"):
            checked_history_preparation(*arguments[:4], {"read_events":reads[:-1]}, arguments[-1])
        route["route"] = ["witness"]
        with self.assertRaisesRegex(ValueError,"incompatible"):
            checked_history_preparation(*arguments)

    def test_missing_controlled_rank_is_recomputed_at_the_other_basis_prefix(self):
        symbols = [("1:-1:-1","different"),("1:-1:-1","same")]
        word = [["1:-1:-1","same"]] * 2
        block = dict(scope="original-scope",tests=[[list(x)] for x in symbols],
                     matrix=[dict(prefix=p) for p in ("root","other")],training_tickets=["first","anchor"],validation_tickets=[])
        def cell(prefix,steps):
            visible = "same" if prefix=="root" else "different"
            value = None if prefix=="other" and len(steps)>1 else float(all(o==visible for _,o in steps))
            return dict(probability=value)

        missing = [dict(prefix="other",steps=[list(x),list(y)]) for x in symbols for y in symbols]
        query = dict(status="unknown",reason="unclosed_controlled_operator",prefix="root",steps=word,
                     required_cells=missing,fit=dict(rank=2))
        check_required_history_cells(query,block,cell)
        with self.assertRaisesRegex(ValueError,"missing prefix or test"):
            check_required_history_cells({k:v for k,v in query.items() if k!="required_cells"},block,cell)
        relocated = dict(query,required_cells=[dict(row,prefix="root") for row in missing])
        with self.assertRaisesRegex(ValueError,"missing prefix or test"):
            check_required_history_cells(relocated,block,cell)
        def source(ticket,prefix,steps,ref):
            return dict(ticket=ticket,prefix=prefix,steps=steps,origin="public-origin",scopes={},
                        receipts=[dict(event=ref, applied=True)])

        block["queries"] = [query]
        record = dict(spectral=dict(prospective_identification=dict(blocks=[block])),prospective_tests=[
            source("first","root",word,"original-query-read"),source("anchor","other",word[:1],"target-prefix-read")])
        requirement = dict(scope=block["scope"],reason=query["reason"],query=word,prefix="other",query_prefix="root")
        target = history_test_definition(record,0,requirement)
        self.assertEqual((target["prefix"],target["source"],target["steps"]),
                         ("other","target-prefix-read",missing[0]["steps"]))
        with self.assertRaisesRegex(ValueError,"original missing test"):
            history_test_definition(record,0,dict(requirement,query_prefix="other"))

    def test_successor_basis_uses_a_real_shift_and_its_missing_cells(self):
        head = ("1:-1:-1","observed")
        shifted = (head,head)
        parent = "root"
        child = digest([parent,*head])
        witness = dict(parent=parent,prefix=child,head=list(head),ticket="first",
                       first_event="transition",source="continuation")
        block = dict(tests=[[list(head)]],matrix=[dict(prefix=parent)],training_tickets=["first"],
                     validation_tickets=[],scope="block")

        def cell(prefix, steps, *, head_only=False):
            probability = float(len(steps)==1 or head_only) if prefix==parent else None
            return dict(probability=probability,
                        observed=[dict(ticket="first",events=["transition","continuation"],matches=True)])

        steps = [list(x) for x in shifted]
        cells = [dict(prefix=child,steps=q) for q in (steps[:1],steps)]
        query = dict(status="unknown",reason="unclosed_controlled_operator",prefix=parent,steps=steps,
                     fit=dict(rank=1),required_cells=cells,basis_extension=witness)
        check_required_history_cells(query,block,cell,successor_basis=True)
        with self.assertRaisesRegex(ValueError,"observed successor"):
            check_required_history_cells({k:v for k,v in query.items() if k!="basis_extension"},block,cell,
                                         successor_basis=True)
        block["queries"] = [query]
        record = dict(spectral=dict(prospective_identification=dict(blocks=[block])),prospective_tests=[
            dict(ticket="first",prefix=parent,steps=steps,origin="origin",scopes={},receipts=[
                dict(event="transition",input=head[0],output=head[1],applied=True),dict(event="continuation",applied=True)])])
        requirement = dict(scope="block",reason=query["reason"],query=steps,prefix=child,query_prefix=parent,
                           basis_extension=witness)
        self.assertEqual(history_test_definition(record,0,requirement)["source"],"continuation")
        witness["first_event"] = "wrong-receipt"
        with self.assertRaisesRegex(ValueError,"original confirmed successor"):
            history_test_definition(record,0,requirement)

    def test_later_history_refutation_uses_the_measured_fit_and_exact_response(self):
        a = "1:-1:-1"
        one = [[a,"same"]]
        word = one*2
        actual = [one[0],[a,"different"]]
        prefix = "same-prefix"

        def cell(h,steps):
            return dict(probability=1.0 if h==prefix and [list(s) for s in steps] in (one,word) else None)

        scale = math.sqrt(0.5)
        fit = dict(basis=[one],basis_prefixes=[prefix],fit=dict(rank=1,observation_basis=[[scale,scale]]),
                   state=[2*scale],termination=[scale],operators=[dict(test=one[0],matrix=[[1.0]])],
                   shifted_cells=[dict(prefix=prefix,symbol=one[0],cells=[cell(prefix,one),cell(prefix,word)])])
        first, later = "train", "holdout"
        events = ["later-first","later-last"]
        later_rows=[dict(event=e,input=s[0],output=s[1],applied=True) for e,s in zip(events,actual)]
        witness=dict(ticket=later,events=events,likelihood=None)
        query=dict(reason="unpredicted_later_protocol_output",prefix=prefix,steps=word,later_tickets=[later],
                   blocked_later_tickets=[],later_counterexample=witness,counterexample_fit=fit,
                   required_cells=[dict(prefix=prefix,steps=actual)])
        block=dict(scope="scope",tests=[one,word],matrix=[dict(prefix=prefix)],
                   training_tickets=[first],validation_tickets=[later],queries=[query])
        records=[dict(ticket=t,origin="origin",status="completed",scopes={},prefix=prefix,steps=word,receipts=rows)
                 for t,rows in ((first,[dict(event="training",applied=True)]),(later,later_rows))]
        model=dict(spectral=dict(prospective_identification=dict(blocks=[block])),prospective_tests=records)
        checked_later_history_counterexample(query,block,cell,records[1:],{later:later_rows},[])
        requirement=dict(reason=query["reason"],scope="scope",prefix=prefix,query=word,later_counterexample=witness)
        self.assertEqual(history_test_definition(model,0,requirement)["source"],"later-last")
        with self.assertRaisesRegex(ValueError,"actual later response"):
            checked_later_history_counterexample(dict(query,required_cells=[dict(prefix=prefix,steps=word)]),
                                                 block,cell,records[1:],{later:later_rows},[])
        with self.assertRaisesRegex(ValueError,"omitted a measured basis or output"):
            checked_later_history_counterexample(dict(query,counterexample_fit=dict(fit,operators=[])),
                                                 block,cell,records[1:],{later:later_rows},[])

    def test_alias_in_a_closed_row_space_requires_its_original_distinguishing_column(self):
        a, b = "1:-1:-1", "2:-1:-1"
        root, other = "before", "shifted"
        symbols = [(action,result) for action in (a,b) for result in ("different","same")]
        original = [(b,"same"),(a,"same")]
        distinguishing = [(b,"different")]

        def cell(prefix,steps):
            if len(steps)>2 or len(steps)==2 and steps[1][0]!=a:
                return dict(probability=None,opportunities=0,observed=[],missing=[],matched=0)
            action,result=steps[0]
            mass=0.5 if action==a or prefix==root else float(result=="same")
            if len(steps)==2:
                mass *= 0.5
            n=round(4*mass)
            observations=[dict(ticket=f"{prefix}-{i}",events=[f"{prefix}-{i}-c{j}" for j in range(len(steps))],
                               matches=i<n) for i in range(4)]
            return dict(probability=mass,opportunities=4,observed=observations,missing=[],matched=n)

        block=dict(tests=[[[action,result]] for action,result in symbols]+[[list(pair) for pair in original]],
                   matrix=[dict(prefix=h) for h in (root,other)])
        witness=dict(symbol=list(distinguishing[0]),steps=[list(distinguishing[0])],
                     measured=[dict(prefix=h,**cell(h,distinguishing)) for h in (root,other)])
        required=[dict(prefix=h,steps=[list(head),list(distinguishing[0])]) for h in (root,other) for head in symbols]
        query=dict(prefix=root,steps=[list(pair) for pair in original],reason="unclosed_controlled_operator",
                   fit=dict(rank=1),basis_refinement=witness,required_cells=required)
        check_required_history_cells(query,block,cell,successor_basis=True,distinguishing_basis=True)
        with self.assertRaisesRegex(ValueError,"distinguishes the original basis"):
            check_required_history_cells(dict(query,basis_refinement=None),block,cell,successor_basis=True,distinguishing_basis=True)
        with self.assertRaisesRegex(ValueError,"changed the missing prefix or test"):
            check_required_history_cells(dict(query,required_cells=required[:-1]),block,cell,
                                         successor_basis=True,distinguishing_basis=True)

    def test_controlled_fit_discrepancy_checks_original_data_and_required_horizon(self):
        a, b = "1:-1:-1", "2:-1:-1"
        prefix = "measured"
        basis = [[[act,outcome]] for act in (a,b) for outcome in ("other","same")]
        word = [[a,"same"],[a,"same"],[b,"same"]]
        rows = [dict(event=f"result-{i}",input=action,applied=True) for i,(action,_) in enumerate(word)]
        events = [r["event"] for r in rows]

        def cell(h,steps):
            value = {1:0.5,2:0.25}.get(len(steps),0.25 if steps==word else None) if h==prefix else None
            return dict(probability=value,observed=[dict(ticket="measurement",events=events[:len(steps)])])

        scale = math.sqrt(0.5)
        fit = dict(basis=basis,basis_prefixes=[prefix],fit=dict(rank=1,observation_basis=[[scale,*[scale/2]*4]]),
                   state=[2*scale],termination=[scale],operators=[dict(test=p,matrix=[[0.5]]) for (p,) in basis],
                   shifted_cells=[dict(prefix=prefix,symbol=p,cells=[cell(prefix,[p]),
                                  *[cell(prefix,[p,*test]) for test in basis]]) for (p,) in basis])
        evidence = dict(prefix=prefix,steps=word,measured=0.25,projected=0.125,ticket="measurement",events=events)
        query = dict(prefix=prefix,steps=word,reason="inconsistent_controlled_response",counterexample_fit=fit,
                     required_cells=[dict(prefix=prefix,steps=word)],fit_discrepancy=evidence)
        block = dict(scope="scope",tests=[*basis,word],matrix=[dict(prefix=prefix)],queries=[query],
                     training_tickets=["measurement"],validation_tickets=[])
        checked_history_fit_discrepancy(query,block,cell)
        with self.assertRaisesRegex(ValueError,"measured discrepancy"):
            checked_history_fit_discrepancy(dict(query,fit_discrepancy=dict(evidence,projected=0.25)),block,cell)
        with self.assertRaisesRegex(ValueError,"requested cell"):
            checked_history_fit_discrepancy(dict(query,required_cells=[dict(prefix=prefix,steps=word[:2])]),block,cell)
        model = dict(spectral=dict(prospective_identification=dict(blocks=[block])),prospective_tests=[
            dict(ticket="measurement",prefix=prefix,origin="origin",steps=word,scopes={},receipts=rows)])
        requirement = dict(scope="scope",prefix=prefix,reason=query["reason"],query=word,fit_discrepancy=evidence)
        self.assertEqual(history_test_definition(model,0,requirement)["source"],events[-1])
        evidence["events"]=events[:2]
        with self.assertRaisesRegex(ValueError,"original measured cell"):
            history_test_definition(model,0,requirement)

    def test_effect_projection_reads_an_observed_distinction_on_the_same_parent(self):
        targets = [dict(kind="effect",id="output-role",domain=["left","right"]),
                   dict(kind="response",id="public-action-response",domain=[0,1])]
        forecasts = [dict(positions=indices,status="supported",parameter_information=0.0) for indices in ([1],[0,1])]
        members = [dict(id=name,weight_status="supported",forecast=dict(projections=forecasts)) for name in ("first","second")]
        weights = [0.5,0.5]
        marginals = {(1,):[([1.,0.],0.),([1.,0.],0.)],(0,1):[([1.,0.,0.,0.],0.),([0.,0.,1.,0.],0.)]}
        logs = dict(first=[0.,-math.inf,-math.inf,-math.inf],second=[-math.inf,-math.inf,0.,-math.inf])
        structure = math.log(2.)
        loss = dict(positions=[2],domain=[2,2],structure_retained=0.,structure_lost=structure,parameter_retained=0.,
                    parameter_lost=0.,joint_lost=structure,unit="nats",target="structure_and_finite_posterior_draws")
        fine = dict(loss,positions=[1,2],structure_retained=structure,structure_lost=0.,joint_lost=0.)
        distinction = dict(position=1,parent=[2],refined=fine,structure_gain=structure,parameter_gain=0.,gain=structure,
                           witnesses=[dict(parent_value=0,values=[0,1],mass=[0.5,0.5])])
        prediction = dict(effect_projection_contract=1,targets=targets,output_loss=loss,structure_information=structure,
                          parameter_information=0.,members=members,weight_events=[],effect_refinement_tests=[distinction],
                          provenance="live_decision",unresolved=[],scope="scope",stratum="stratum",digest="frozen")
        earlier = dict(event="confirmed",prediction="frozen",scope="scope",stratum="stratum",effect_refinement=distinction)
        sources = {"confirmed":(None,dict(circuit_prediction_feedback=earlier))}
        verify = lambda p, f, raw: checked_effect_projection(p,f,raw,logs,weights,marginals,sources.__getitem__)
        verified = verify(prediction,earlier,["left",0])
        current = dict(position=1,parent=[2],positions=[1,2],before=0,after=0)
        self.assertEqual(verified,dict(event="confirmed",applied=False,current=current))
        gain = dict(event="confirmed",scope="scope",stratum="stratum",forecast="frozen",
                    consumer="published_effect_projection",**current)
        self.assertEqual(checked_current_effect_learning(prediction,earlier,gain,verified),gain)
        with self.assertRaisesRegex(ValueError,"current verified forecast consumer"):
            checked_current_effect_learning(prediction,earlier,None,verified)
        self.assertIsNone(verify(prediction,dict(event="ambiguous"),[None,0]))
        with self.assertRaisesRegex(ValueError,"originally declared observation"):
            verify(prediction,earlier,["left",1])
        later = dict(prediction,weight_events=["confirmed"],effect_refinement_tests=[],effect_abstraction=dict(
            event="confirmed",forecast="frozen",positions=[1,2],log_probabilities=[-structure,None,-structure,None]))
        feedback = dict(effect_observation=dict(source="confirmed",result=2,log_probability=-structure,status="finite_posterior_estimate"))
        self.assertEqual(verify(later,feedback,["right",0]),dict(event="confirmed",applied=True))
        feedback["effect_observation"]["result"]=0
        with self.assertRaisesRegex(ValueError,"frozen projection"):
            verify(later,feedback,["right",0])

    def test_joint_effect_information_requires_both_declared_ports(self):
        targets = [dict(kind="response",id="public-action-response",domain=[0,1]),
                   dict(kind="effect",id="left-port",domain=["a","b"]),
                   dict(kind="effect",id="right-port",domain=["a","b"])]
        rows = [[0.25,0,0,0.25,0.25,0,0,0.25],[0,0.25,0.25,0,0,0.25,0.25,0]]
        logs = {k:[math.log(p) if p else -math.inf for p in row] for k,row in zip(("a","b"),rows,strict=True)}
        projections = {(0,):[([0.5,0.5],0.)]*2,(0,1):[([0.25]*4,0.)]*2,
                       (0,2):[([0.25]*4,0.)]*2,(0,1,2):[(row,0.) for row in rows]}
        forecasts = [dict(positions=list(pos),status="supported",parameter_information=0.) for pos in projections]
        members = [dict(id=k,weight_status="supported",forecast=dict(projections=forecasts)) for k in logs]
        gain = math.log(2)
        loss = dict(positions=[1],domain=[2,2,2],structure_retained=0.,structure_lost=gain,
                    parameter_retained=0.,parameter_lost=0.,joint_lost=gain,
                    unit="nats",target="structure_and_finite_posterior_draws")
        joint = dict(position=None,parent=[1],structure_gain=gain,parameter_gain=0.,gain=gain,
                     refined=dict(loss,positions=[1,2,3],structure_retained=gain,structure_lost=0.,joint_lost=0.),
                     witnesses=[dict(parent_value=i,values=[0,1,2,3],mass=[0.125]*4) for i in (0,1)])
        p = dict(effect_projection_contract=2,targets=targets,structure_information=gain,parameter_information=0.,
                 provenance="live_decision",unresolved=[],members=members,output_loss=loss,weight_events=[],
                 effect_refinement_tests=[joint],scope="scope",stratum="stratum")
        f = dict(event="confirmed",effect_refinement=joint,prediction="original",scope="scope",stratum="stratum")
        sources = {"confirmed":(None,dict(circuit_prediction_feedback=f))}
        def verify(prediction, feedback, observation):
            return checked_effect_projection(prediction,feedback,observation,logs,[0.5,0.5],projections,sources.__getitem__)
        self.assertEqual(verify(p,f,[0,"a","b"])["current"]["positions"],[1,2,3])
        self.assertIsNone(verify(p,dict(event="partial"),[0,"a",None]))
        with self.assertRaisesRegex(ValueError,"originally declared observation"):
            verify(p,f,[0,"a",None])
        with self.assertRaisesRegex(ValueError,"refine its original observed response"):
            verify(dict(p,effect_refinement_tests=[]),dict(event="missing"),[0,"a","b"])
        later = dict(p,weight_events=["confirmed"],effect_refinement_tests=[],effect_abstraction={
            "event":"confirmed","forecast":"original","positions":[1,2,3],"log_probabilities":[math.log(0.125)]*8})
        observed = dict(effect_observation={
            "source":"confirmed","result":6,"log_probability":math.log(0.125),"status":"finite_posterior_estimate"})
        self.assertEqual(verify(later,observed,[1,"b","a"]),dict(event="confirmed",applied=True))

    def test_further_effect_refinement_uses_the_previously_published_parent(self):
        targets = [dict(kind="response",id="state",domain=[0]),dict(kind="effect",id="left",domain=["a","b"]),
                   dict(kind="effect",id="right",domain=["a","b"])]
        rows = [[0.5625,0.1875,0.1875,0.0625],[0.0625,0.1875,0.1875,0.5625]]
        logs = {name:list(map(math.log,row)) for name,row in zip(("a","b"),rows,strict=True)}
        weights = [0.5,0.5]
        retained = [([0.75,0.25],0.),([0.25,0.75],0.)]
        projections = {(0,):[([1.],0.)]*2,(0,1):retained,(0,2):retained,(0,1,2):[(row,0.) for row in rows]}
        forecasts = [dict(positions=list(pos),status="supported",parameter_information=0.) for pos in projections]
        members = [dict(id=k,weight_status="supported",forecast=dict(projections=forecasts)) for k in logs]
        structure = information(weights,rows)
        retained_information = information(weights,[row for row,_ in retained])
        def loss(positions, saved):
            return dict(positions=positions,domain=[1,2,2],structure_retained=saved,structure_lost=structure-saved,
                        parameter_retained=0.,parameter_lost=0.,joint_lost=structure-saved,
                        unit="nats",target="structure_and_finite_posterior_draws")
        joint_gain = structure-retained_information
        refinement = dict(position=3,parent=[1,2],refined=loss([1,2,3],structure),
                          structure_gain=joint_gain,parameter_gain=0.,gain=joint_gain,
                          witnesses=[dict(parent_value=0,values=[0,1],mass=[0.3125,0.1875]),
                                     dict(parent_value=1,values=[0,1],mass=[0.1875,0.3125])])
        previous = dict(event="first",scope="scope",stratum="stratum",prediction="original",
                        effect_refinement=dict(position=2,parent=[1],refined=loss([1,2],retained_information)))
        sources = {"first":(None,dict(circuit_prediction_feedback=previous))}
        p = dict(effect_projection_contract=3,targets=targets,provenance="live_decision",unresolved=[],
                 structure_information=structure,parameter_information=0.,members=members,scope="scope",stratum="stratum",
                 output_loss=loss([1],0.),effect_parent_loss=loss([1,2],retained_information),
                 weight_events=["first"],effect_refinement_tests=[refinement],
                 effect_abstraction=dict(event="first",forecast="original",positions=[1,2],log_probabilities=[-math.log(2)]*2))
        observation = {"source":"first","result":0,"log_probability":-math.log(2),"status":"finite_posterior_estimate"}
        def verify(prediction, feedback, actual):
            return checked_effect_projection(prediction,feedback,actual,logs,weights,projections,sources.__getitem__)
        f = dict(event="second",effect_observation=observation,effect_refinement=refinement)
        self.assertEqual(verify(p,f,[0,"a","b"])["current"]["parent"],[1,2])
        self.assertEqual(verify(p,dict(effect_observation=observation),[0,"a",None]),dict(event="first",applied=True))
        with self.assertRaisesRegex(ValueError,"previously qualified parent"):
            verify(dict(p,effect_parent_loss=loss([1],0.)),f,[0,"a","b"])

    def test_partition_member_rebuilds_the_clicked_split_or_merge_before_rebinding(self):
        from scripts.v14_public_validation import checked_partition_sources, support_condition_ports, transition_condition_scene

        full=[[0,3,3,3,3,3,0]]
        cut=[[0,3,3,0,3,3,0]]
        action=dict(id=6,x=2,y=0)
        template=[[x,0,3] for x in range(5)]
        members=[[0,0],[1,0]]
        key="partition-role/"+semantic_digest([template,members])
        for side,left,right in (("split",full,cut),("merge",cut,full)):
            sources={"before":(dict(event_id="before",sequence=1),dict(self.prior,frame=[left])),
                     "observed":(dict(self.event,action=action,before_ref="before",sequence=2,completion="confirmed"),
                                 dict(self.response,frame=[left,right]))}
            witness=dict(event="observed",before_ref="before",phase=1,side=side,point=[2,0])
            term=dict(kind="partition_member",shape=json.dumps(template),ref=key,members=members,witness=witness,dx=0,dy=0)
            rule=dict(input_color=3,query_color=4,total=False,operation=["constant",0,0],selectors=[term])
            domain=dict(rule_type="SupportTransform",rule=rule)
            trial=dict(domain_definition=domain,reads=list(sources))
            decision=dict(public_relation_task=dict(transitions=[trial]))
            def verify():
                checked_partition_sources(decision,dict(event_reads=list(sources)),dict(sequence=3),
                                          set(sources),sources.__getitem__,set())
            verify()
            shifted=[[0,0,3,3,3,3,3]]
            self.assertEqual(list(support_condition_ports(rule,shifted,transition_condition_scene(shifted,action))),
                             [((2,0),True,4),((3,0),True,4)])
            witness["phase"]=0
            with self.assertRaisesRegex(ValueError,"two surviving"):
                verify()
            witness["phase"]=1
            trial["reads"]=["observed"]
            with self.assertRaisesRegex(ValueError,"dropped its original"):
                verify()

    def test_open_support_factor_must_reconstruct_observed_sources_and_current_binding(self):
        reads, receipts = [], {}
        for i, (ink, observed) in enumerate(((2, 2), (3, 3), (5, 1))):
            previous, source = f"before-{i}", f"source-{i}"
            other = ink if i == 0 else 0
            frame = [[other, 1, 1, 0, 0, ink, 1, 0]]
            prior = dict(self.prior, frame=[frame])
            middle = [[other, observed, 1, 0, 0, ink, 1, 0]]
            receipts[previous] = dict(event_id=previous, sequence=2*i), prior
            receipts[source] = (dict(event_id=source, before_ref=previous, action=self.action,
                                     completion="confirmed", sequence=2*i+1), dict(prior, frame=[frame, middle, frame]))
            reads.append(dict(event=source, before_ref=previous, origin=[0, 0], context=response_context(prior),
                              digest=semantic_digest([[[1, 0], observed], [[2, 0], 1]])))
        def expression(before, after):
            role = f"(confirmed_before_role {before})"
            return f"(support_color_transfer {role} (confirmed_output_role {after}) (relative_color_read {role} (vec i4 i0)))"

        originals = []
        for source in reads[:2]:
            role = "before-role-" + semantic_digest([source["before_ref"], source["origin"], source["context"]])
            output = "output-role-" + semantic_digest([source["event"], 2, source["digest"]])
            originals.append(dict(term=expression(role, output), arguments=[role, output]))
        proof = dict(phase=2, offset=[4, 0], reads=reads, cells=["proven", "proven", "disproven"],
                     extent=["source-0", "source-1"], possible=["source-0", "source-1"], rank=2,
                     pivots=[[-1, 0], [4, 0]], expression=dict(body=expression("?#0", "?#1"),
                                                              sorts=["Atom", "Atom"], inputs=originals))
        rule = dict(input_color=1, query_color=1, operation=["copy", 4, 0], total=False,
                    selectors=[dict(kind="shape", shape="[[0,0,1],[1,0,1]]", dx=0, dy=0)])
        domain = dict(key="compiled", phase=2, rule_type="SupportTransform", rule=rule, restricted=False, excluded=[])
        signature = semantic_digest([[1,0,1,4], [2,0,1,1]])
        expected = dict(kind="support_transform", cells=[[1,0,1,4], [2,0,1,1]], missing=[], known=2, total=2,
                        unbound=False, query_color=1, source_color=1, frame_index=1)
        ports = [dict(operand=["pixel", x, 0, 1, 1], variable=["pixel_color", x, 0, "indexed", 1], expected=value,
                      predicted_value=value, query_ref=f"port-{x}", phase=1, window="indexed")
                 for x, value in ((1, 4), (2, 1))]
        trial = dict(key="compiled", expected=expected, domain_definition=domain, domain_ref=semantic_digest(domain),
                     query_refs=ports, support_relation=proof, signature=signature, reads=sorted(receipts))
        decision = dict(public_relation_task=dict(transitions=[trial]))
        prediction = dict(event_reads=sorted(receipts), predicted_values={"endpoint-relation-compiled": proof,
                                                                         "endpoint-compiled": expected})
        dispatch = dict(self.event, sequence=7)
        before = dict(self.prior, frame=[[[0, 1, 1, 0, 0, 4, 1, 0]]])
        verified = set()
        checked_support_relations(decision,prediction,dispatch,before,set(receipts),receipts.__getitem__,verified)
        self.assertEqual(len(verified),1)
        with self.assertRaisesRegex(ValueError,"omitted its executable before-row image"):
            checked_support_relations(decision,prediction,dispatch,before,set(receipts),receipts.__getitem__,
                                      verified,require_image=True)
        ports[0]["expected"] = 7
        with self.assertRaisesRegex(ValueError,"actual pre-action binding"):
            checked_support_relations(decision,prediction,dispatch,before,set(receipts),receipts.__getitem__,verified)
        ports[0]["expected"] = 4
        proof["cells"][-1] = "unknown_truth"
        with self.assertRaisesRegex(ValueError,"positive, refuted or unknown cell"):
            checked_support_relations(decision,prediction,dispatch,before,set(receipts),receipts.__getitem__,verified)
        proof["cells"][-1] = "disproven"
        validation = dict(signature="validation-binding", expression=semantic_digest(proof), queries=["earlier-query"],
                          event="validated",source="before-validation",context="earlier-context",ticket="original-snapshot")
        trial["support_validation"] = validation
        trial["reads"].extend([validation["event"],validation["source"]])
        prediction["event_reads"].extend([validation["event"],validation["source"]])
        prediction["predicted_values"]["endpoint-confirmation-compiled"] = validation
        with self.assertRaisesRegex(ValueError,"source-external confirmation"):
            checked_support_relations(decision,prediction,dispatch,before,set(receipts),receipts.__getitem__,verified)
        independently_measured = {("compiled","validated"):(validation,[1,8])}
        observed = set(receipts) | {validation["event"],validation["source"]}
        self.assertEqual(checked_support_relations(decision,prediction,dispatch,before,observed,receipts.__getitem__,
                                                  verified,independently_measured),{"port-1","port-2"})

    def test_composed_support_color_relation_checks_actual_mapping_and_unknowns(self):
        from scripts.v14_public_validation import check_support_factor, support_condition_ports, transition_condition_scene

        receipts, reads = {}, []
        for i,(inputs,outputs) in enumerate((((2,3),(4,5)),((3,2),(5,4)),((2,6),(4,7)))):
            event, previous = f"lookup-{i}", f"before-{i}"
            before = [[0,1,1,0,0,*inputs,0]]
            middle = [[0,*outputs,0,0,*inputs,0]]
            prior = dict(self.prior,frame=[before])
            receipts[previous] = dict(event_id=previous,sequence=2*i), prior
            receipts[event] = (dict(event_id=event,before_ref=previous,action=self.action,
                                    completion="confirmed",sequence=2*i+1),dict(prior,frame=[before,middle,before]))
            reads.append(dict(event=event,before_ref=previous,origin=[0,0],context=response_context(prior),
                              digest=semantic_digest([[[1,0],outputs[0]],[[2,0],outputs[1]]])))

        def expression(before, after):
            role = f"(confirmed_before_role {before})"
            table = "(color_pair color2 color4 (color_pair color3 color5 empty_color_relation))"
            read = f"(color_lookup (relative_color_read {role} (vec i4 i0)) {table})"
            return f"(support_color_transfer {role} (confirmed_output_role {after}) {read})"

        terms = []
        for read in reads[:2]:
            before = "before-role-" + semantic_digest([read["before_ref"],read["origin"],read["context"]])
            after = "output-role-" + semantic_digest([read["event"],2,read["digest"]])
            terms.append(dict(term=expression(before,after),arguments=[before,after]))
        proof = dict(phase=2,offset=[4,0],reads=reads,cells=["proven","proven","unknown_truth"],
                     extent=["lookup-0","lookup-1"],possible=["lookup-0","lookup-1","lookup-2"],rank=0,pivots=[],
                     expression=dict(body=expression("?#0","?#1"),sorts=["Atom","Atom"],inputs=terms))
        rule = dict(input_color=1,query_color=1,operation=["lookup",4,0,[2,4],[3,5]],total=False,
                    selectors=[dict(kind="shape",shape="[[0,0,1],[1,0,1]]",dx=0,dy=0)])
        dispatch = dict(action=self.action,sequence=7)
        from scripts.v14_public_validation import support_row_image
        proof["row_image"]=support_row_image(rule["operation"])
        with self.assertRaisesRegex(ValueError,"executable before-row image"):
            check_support_factor(dict(proof,row_image=support_row_image(["copy",4,0])),rule,dispatch,receipts.__getitem__)
        check_support_factor(proof,rule,dispatch,receipts.__getitem__)
        frame = receipts["before-2"][1]["frame"][0]
        scene = transition_condition_scene(frame,self.action)
        self.assertEqual(list(support_condition_ports(rule,frame,scene)),[((1,0),True,4),((2,0),True,None)])
        with self.assertRaisesRegex(ValueError,"changed the measured color relation"):
            check_support_factor(proof,dict(rule,operation=["lookup",4,0,[2,7],[3,5]]),dispatch,receipts.__getitem__)

        before = [[0,1,1,8,0,3,2,0]]
        middle = [[0,5,6,8,0,3,2,0]]
        prior = dict(self.prior,frame=[before])
        refs = [*reads[:2],dict(event="counter",before_ref="counter-before",origin=[0,0],context=response_context(prior),
                               digest=semantic_digest([[[1,0],5],[[2,0],6]]))]
        receipts["counter-before"] = dict(event_id="counter-before",sequence=6),prior
        receipts["counter"] = (dict(event_id="counter",before_ref="counter-before",action=self.action,
                                    completion="confirmed",sequence=7),dict(prior,frame=[before,middle,before]))
        domain = dict(key="parent",rule_type="SupportTransform",rule=rule,phase=2)
        original = dict(proof,reads=reads[:2])
        signature = semantic_digest([(1,0,1,5),(2,0,1,4)])
        columns = dict(definition_version="original",before_ref="counter-before",context=response_context(prior),
                       window="indexed",phase=1)
        queries = []
        for x, prediction in ((1,5),(2,4)):
            operand = ["pixel",x,0,1,1]
            ref = semantic_digest(dict(columns,obligation=["parent",operand,prediction],
                                       binding=[signature,operand],action=self.action))
            queries.append(dict(columns,operand=operand,expected=prediction,domain_ref=semantic_digest(domain),
                                variable=["pixel_color",x,0,"indexed",1],query_ref=ref,independent=True))
        parent = dict(key="parent",version="original",domain_definition=domain,domain_ref=semantic_digest(domain),
                      support_relation=original,signature=signature,query_refs=queries)
        decisions = {"counter":dict(public_relation_task=dict(transitions=[parent]))}
        refinement = dict(event="counter",key="parent",version="original",domain_ref=parent["domain_ref"],
                          signature=signature,expression=semantic_digest(original),queries=[queries[1]["query_ref"]])
        table = [
            [2,0,4],[2,1,4],[2,8,6],[3,0,5],[3,1,5],
        ]
        refined_rule = dict(rule,operation=["joint_lookup",4,0,[1,0],*table])
        def refined_expression(before, after):
            role = f"(confirmed_before_role {before})"
            left = f"(append_color_read empty_color_reads (relative_color_read {role} (vec i4 i0)))"
            both = f"(append_color_read {left} (relative_color_read {role} (vec i1 i0)))"
            cases = "empty_color_cases"
            for left_color,right_color,output in reversed(table):
                key = f"(append_color_key (append_color_key empty_color_key color{left_color}) color{right_color})"
                cases = f"(color_case {key} color{output} {cases})"
            return f"(support_color_transfer {role} (confirmed_output_role {after}) (joint_color_lookup {both} {cases}))"

        inputs = []
        for row in refs:
            a = "before-role-" + semantic_digest([row["before_ref"],row["origin"],row["context"]])
            b = "output-role-" + semantic_digest([row["event"],2,row["digest"]])
            inputs.append(dict(term=refined_expression(a,b),arguments=[a,b]))
        extent = [r["event"] for r in refs]
        refined = dict(phase=2,offset=[1,0],reads=refs,cells=["proven"]*3,extent=extent,possible=extent,
                       rank=1,pivots=[[1,0]],refinement=refinement,
                       expression=dict(body=refined_expression("?#0","?#1"),sorts=["Atom","Atom"],inputs=inputs))
        later = dict(dispatch,sequence=9)
        check_support_factor(refined,refined_rule,later,receipts.__getitem__,decision_at=decisions.__getitem__)
        with self.assertRaisesRegex(ValueError,"lacked an independent original counterexample"):
            missing = dict(refined,refinement=dict(refinement,queries=[]))
            check_support_factor(missing,refined_rule,later,receipts.__getitem__,decision_at=decisions.__getitem__)

    def test_goal_preparation_requires_its_complete_component_boundary_and_confirmed_outputs(self):
        operation = "repair_program_interface"
        goal = dict(definition="component-preparation",preparation=dict(kind="role_output",role=[[0,1,4]]))
        readings = [(0,0,0),(0,1,4),(0,2,0),(1,1,0)]
        ports = [dict(query_ref=f"p-{x}-{y}", operand=["pixel",x,y,1,1],expected=value,
                      independent=True,window="final") for x,y,value in readings]
        claim = dict(kind="support_transform",cells=[[x,y,1,value] for x,y,value in readings])
        trial = dict(key="relation",version="v",signature="bound",expected=claim,domain_definition=dict(phase=0),
                     query_refs=ports,supported_here=True,support_validation=dict(event="earlier-held-out"))
        ticket = {key:trial[key] for key in ("key","version","signature","expected")}
        ticket["required_ports"] = [p["operand"] for p in ports]
        policy = dict(operation=operation,status="ready",goal=goal,endpoint_queries=[ticket],
                      support_preparation=dict(shape=[[0,1,4]],requirements=[dict(point=[x,y],member=value==4)
                                                                           for x,y,value in readings]))
        choice = dict(control=True, source="public_goal",question="prepare")
        decision = dict(policy=policy,task_arbitration=dict(choice=choice))
        before = [[1,1,0],[1,1,0],[1,1,0]]
        adopted = {p["query_ref"] for p in ports}
        self.assertEqual(support_preparation_ports(decision,before,[trial],adopted),adopted)
        with self.assertRaisesRegex(ValueError,"all necessary known outputs"):
            support_preparation_ports(decision,before,[trial],adopted-{"p-1-1"})
        competing = dict(expected=dict(kind="support_transform",cells=[[1,1,1,4]]),key="opposition")
        with self.assertRaisesRegex(ValueError,"competing forecast"):
            support_preparation_ports(decision,before,[trial,competing],adopted)

        prior = dict(self.prior,frame=[before])
        after = dict(prior,frame=[[[0,0,0],[4,0,0],[0,0,0]]])
        contract = dict(question="prepare",source="public_goal",reason="regress_public_endpoint",
                        subject=[goal["definition"],operation,[5,-1,-1]],before_ref=self.event["before_ref"],
                        action=self.action,queries=sorted(adopted))
        decision["question_contracts"] = [contract]
        feedback = dict(scope=goal["definition"],event=self.event["event_id"],action=self.action,
                        query_status="preparation_observed")
        outcome = dict(contract,event=self.event["event_id"],attempted=True,status="resolved",reason="preparation_observed")
        check = dict(policy=dict(public_goal_feedback=feedback),question_settlement=dict(questions=[outcome]))
        answers = [dict(query=ref,outcome="established") for ref in adopted]
        self.assertEqual(checked_question_outcomes(decision,check,self.event,prior,after,answers,[]),
                         {"prepare":("resolved","preparation_observed")})
        with self.assertRaisesRegex(ValueError,"Scientific question status"):
            checked_question_outcomes(decision,check,self.event,prior,after,answers[1:],[])

    def test_structure_learning_requires_actual_same_domain_use(self):
        prediction=dict(members=[dict(id=c,log_weight=math.log(0.5),weight_status="supported") for c in "ab"])
        likelihood=[dict(id=c,status="scored",log_probability=math.log(0.5)) for c in "ab"]
        feedback=dict(qualification="frozen_forecast_on_confirmed_intervention",mass_status="supported",
                      members=likelihood)
        self.assertIsNone(checked_circuit_weight_read(prediction,feedback,None))
        with self.assertRaisesRegex(ValueError,"unchanged model weights"):
            checked_circuit_weight_read(prediction,feedback,dict(consumer="circuit_design_members"))
        likelihood[1]["log_probability"]=math.log(0.1)
        with self.assertRaisesRegex(ValueError,"did not reach the ordinary circuit design"):
            checked_circuit_weight_read(prediction,feedback,None)
        feedback["mass_status"]="unresolved"
        self.assertIsNone(checked_circuit_weight_read(prediction,feedback,None))

    def test_observed_output_split_is_read_and_scored_on_the_same_carrier(self):
        distributions = [[0.7,0.1,0.1,0.1],[0.1,0.7,0.1,0.1]]
        weights = [0.5,0.5]
        structural = information(weights,distributions)
        base = dict(position=0,classes=[0,0,1,1])
        finer = dict(position=0,classes=[0,1,2,2])
        terminal = dict(position=0,classes=[0,0,1,2])
        metrics = dict(unit="nats",target="structure_and_finite_posterior_draws",domain=[4],
                       parameter_retained=0.,parameter_lost=0.)
        coarse = dict(metrics,quotient=base,structure_retained=0.,structure_lost=structural,joint_lost=structural)
        fine = dict(metrics,quotient=finer,structure_retained=structural,structure_lost=0.,joint_lost=0.)
        test = dict(values=[0,1],mass=[0.4,0.4],coarse=base,refined=fine,structure_gain=structural,
                    parameter_gain=0.,information_target="structure_and_finite_posterior_draws",gain=structural)
        forecast = dict(projections=[dict(quotient=q,status="supported",parameter_information=0.)
                                    for q in (base,finer,terminal)])
        p = dict(scope="model",stratum="before",targets=[dict(domain=[0,1,2,3])],
                 weight_events=[],provenance="live_decision",members=[dict(id=c,weight_status="supported",forecast=forecast)
                                                                       for c in "ab"],
                 structure_information=structural,parameter_information=0.,public_outcome_loss=coarse,
                 output_refinement_tests=[test])
        logs = {c:list(map(math.log,r)) for c,r in zip("ab",distributions,strict=True)}
        options = {(0,(0,1,2,2)):[([0.7,0.1,0.2],0.),([0.1,0.7,0.2],0.)],
                   (0,(0,0,1,2)):[([0.8,0.1,0.1],0.),([0.8,0.1,0.1],0.)]}
        feedback = dict(scope="model",stratum="before",event="earlier",prediction="original",
                        output_refinement=test)
        values = lambda _: ({},dict(circuit_prediction_feedback=feedback),{}, {})
        self.assertEqual(checked_output_abstraction(p,feedback,[0],logs,weights,options,values),
                         dict(event="earlier",applied=False))
        with self.assertRaisesRegex(ValueError,"observed fibre"):
            checked_output_abstraction(p,feedback,[2],logs,weights,options,values)
        later = dict(p,output_refinement_tests=[],weight_events=["earlier"],output_abstraction=dict(
            event="earlier",forecast="original",quotient=finer,log_probabilities=list(map(math.log,[0.4,0.4,0.2]))))
        observation = dict(source="earlier",result=1,log_probability=math.log(0.4),status="finite_posterior_estimate")
        self.assertEqual(checked_output_abstraction(later,dict(output_observation=observation),[1],
                                                   logs,weights,options,values),dict(event="earlier",applied=True))
        with self.assertRaisesRegex(ValueError,"omitted or changed"):
            checked_output_abstraction(dict(later,output_abstraction=None),{},[1],logs,weights,options,values)

        raw = dict(state="NOT_FINISHED",levels_completed=0,available_actions=[1],frame=[[[0]]])
        receipts = {"before":({},raw), "earlier":(dict(before_ref="before"),deepcopy(raw))}
        p=p | dict(digest="original",model_ref="fit",members=[
            dict(m,log_weight=math.log(w)) for m,w in zip(p["members"],weights,strict=True)])
        feedback=feedback | dict(model_ref="fit",qualification="frozen_forecast_on_confirmed_intervention",
            mass_status="supported",members=[
                dict(id=c,status="scored",log_probability=math.log(row[0])) for c,row in zip("ab",distributions,strict=True)])
        verified=checked_output_abstraction(
            p,feedback,[raw_class(receipts,"earlier")],logs,weights,options,values,include_current=True)
        gain=dict(event="earlier",scope="model",stratum="before",forecast="original",weight_events=["earlier"],
                  consumer="published_output_projection",parent=base,mapping=finer,observed=0,before=0,after=0)
        self.assertEqual(checked_current_output_learning(p,feedback,gain,verified),gain)
        for bad in (None,dict(gain,mapping=base),dict(gain,weight_events=["earlier","earlier"])):
            with self.assertRaisesRegex(ValueError,"verified current forecast consumer"):
                checked_current_output_learning(p,feedback,bad,verified)
        with self.assertRaisesRegex(ValueError,"original forecast or conditioning scope"):
            checked_current_output_learning(dict(p,stratum="foreign"),feedback,gain,verified)
        conflict=dict(feedback,mass_status="structural_zero",
                      members=[dict(id=c,status="structural_conflict") for c in "ab"])
        self.assertIsNone(checked_current_output_learning(p,conflict,None,verified))
        with self.assertRaisesRegex(ValueError,"verified current forecast consumer"):
            checked_current_output_learning(p,conflict,gain,verified)

    def test_successive_public_output_splits_keep_the_original_parent(self):
        base=dict(position=0,classes=[0,0,1,1])
        first=dict(position=0,classes=[0,1,2,2])
        complete=dict(position=0,classes=[0,1,2,3])
        qualification="frozen_forecast_on_confirmed_intervention"
        saved = {
            "z-first": dict(event="z-first",prediction="first-ticket",scope="scope",stratum="stratum",model_ref="model",
                            qualification=qualification,output_refinement=dict(parent_event=None,coarse=base,
                                refined=dict(quotient=first),values=[0,1],action=[1,-1,-1])),
            "a-second": dict(event="a-second",prediction="second-ticket",scope="scope",stratum="stratum",model_ref="model",
                             qualification=qualification,output_refinement=dict(parent_event="z-first",coarse=first,
                                 refined=dict(quotient=complete),values=[2,3],action=[1,-1,-1])),
        }
        p=dict(public_output_contract=2,weight_events=sorted(saved),scope="scope",stratum="stratum",model_ref="model",
               action={"id":1})
        def read(ref):
            return {}, dict(circuit_prediction_feedback=saved[ref]), {}, {}
        lineage=checked_public_output_lineage(p,base,read)
        self.assertEqual([row["event"] for row in lineage],["z-first","a-second"])
        self.assertEqual([row["quotient"] for row in lineage],[first,complete])
        self.assertEqual(checked_public_output_lineage(dict(p,action={"id":2}),base,read),[])
        with self.assertRaisesRegex(ValueError,"original parent observation"):
            checked_public_output_lineage(dict(p,weight_events=["a-second"]),base,read)
        saved["a-second"]["output_refinement"]["coarse"]=base
        with self.assertRaisesRegex(ValueError,"original observed class"):
            checked_public_output_lineage(p,base,read)
        saved["a-second"]["output_refinement"]["coarse"]=first
        saved["a-second"]["scope"]="another-fit"
        with self.assertRaisesRegex(ValueError,"original observed class"):
            checked_public_output_lineage(p,base,read)

    def test_controlled_history_reads_the_qualified_anchor_once_and_withdraws_refuted_use(self):
        def row(eid, before, action, sequence):
            return dict(event_id=eid,before_ref=before,action={"id":action},sequence=sequence),self.prior
        ledger = {"train":row("train","root",1,2),"heldout":row("heldout","root",1,3),
                  "root":row("root",None,0,1),"prefix":row("prefix","root",3,4),
                  "observed":row("observed","prefix",5,5)}
        origin = response_context(self.prior)
        outcome = historical_output(ledger,"prefix",{})
        before = digest([digest(["controlled-history-prefix",origin]),"3:-1:-1",outcome])
        scope = digest(dict(origin=origin,scopes={},projection="all_declared_action_prefixes"))
        action = "5:-1:-1"
        steps = [[action,outcome],["2:-1:-1",outcome]]
        query = dict(status="qualified",prefix=before,steps=steps,later_tickets=["validation"],
                     state=[1.],termination=[1.],
                     operators=[dict(test=[action,outcome],matrix=[[0.7]]),
                                dict(test=[action,"different"],matrix=[[0.3]])])
        block = dict(scope=scope,queries=[query],training_tickets=["training"])
        def protocol(ticket,event):
            return dict(ticket=ticket,origin=origin,scopes={},receipts=[dict(event=event,applied=True)])
        records = [protocol("training","train"),protocol("validation","heldout")]
        model = dict(snapshot="heldout",episodes=[dict(steps=[dict(event="train"),dict(event="heldout")])],
                     spectral=dict(prospective_identification=dict(blocks=[block])),prospective_tests=records)
        query_id=digest([scope,before,steps])
        key=digest(["model",query_id,before,action])
        evidence=dict(key=key,model_ref="model",scope=scope,query=query_id,anchor=before,prefix=before,
                      suffix=[],reads=["heldout","train"])
        ticket=dict(controlled=evidence,reads=["prefix"],origin=origin,scopes={},spectral_ref="model",
                    distribution={outcome:0.7,"different":0.3},provenance="live_decision")
        qualified=dict(qualified_queries=[dict(scope=scope,prefix=before,steps=steps,later_tickets=["validation"])])
        feedback=dict(actual=outcome,controlled=dict(evidence=evidence,status="scored"),log_probability=math.log(0.7))
        withdrawn=set()
        result=checked_controlled_history_read(ledger,"observed",ticket,feedback,model,qualified,withdrawn)
        self.assertEqual((result["status"],result["suffix"],result["later_tickets"]),("scored",[],["validation"]))
        bad=dict(ticket,controlled=dict(evidence,suffix=["prefix"]))
        with self.assertRaisesRegex(ValueError,"unrelated prefix"):
            checked_controlled_history_read(ledger,"observed",bad,feedback,model,qualified,withdrawn)
        refuted=dict(actual="outside",controlled=dict(evidence=evidence,status="outside_observed_outputs"),
                     log_probability=None)
        checked_controlled_history_read(ledger,"observed",ticket,refuted,model,qualified,withdrawn)
        self.assertEqual(withdrawn,{key})
        with self.assertRaisesRegex(ValueError,"withdrawn query"):
            checked_controlled_history_read(ledger,"observed",ticket,feedback,model,qualified,withdrawn)

    def test_independent_check_reconstructs_missing_history_cell_and_its_ready_priority(self):
        first = ["1:-1:-1","visible"]
        missing = ["2:-1:-1","visible"]
        trace = [first,missing]
        query = dict(reason="missing_controlled_one_step_domain",prefix="origin",steps=trace,
                     required_protocols=[[missing]])
        block = dict(tests=[[first],trace])
        def cell(prefix, steps):
            return {"probability":1. if list(map(list,steps)) in ([first],trace) else None}
        check_required_history_protocols(query,block,[],[],cell,[])
        with self.assertRaisesRegex(ValueError,"changed the missing action protocol"):
            check_required_history_protocols(dict(query,required_protocols=[[first]]),block,[],[],cell,[])
        offer = dict(source="relation",reason="test_history_response",question="measured-cell",control=False,ready=True,
                     action={"id":2},
                     subject=[None,None,None,None,dict(history=dict(ticket="frozen",window=1,continuation=False,
                                                                  controlled_requirement=query))])
        room = dict(candidates=[offer],ready=["measured-cell"],history_continuations=[],history_starts=["measured-cell"])
        self.assertEqual(frozen_history_priority(room),{"measured-cell"})
        with self.assertRaisesRegex(ValueError,"ready public round"):
            frozen_history_priority(dict(room,history_starts=[]))
        waiting=dict(id="review",window="committed-window",action_id=2,candidate=None,reason="incompatible_history_start")
        self.assertEqual(frozen_history_priority(dict(room,window_history_wait=waiting)),{"measured-cell"})
        with self.assertRaisesRegex(ValueError,"frozen action opportunity"):
            frozen_history_priority(dict(room,window_history_wait=dict(waiting,reason="no_history_start")))

    def test_history_diagnosis_defers_only_unstarted_observations_in_the_frozen_round(self):
        history=dict(ticket="frozen",window=2,continuation=False,answer="unknown",state=None,probe={"source":"prior"})
        old=dict(source="relation",reason="test_history_response",question="history",control=False,
                 action=dict(id=6,x=6,y=20),comparison_scope="history",unit="none",
                 subject=[None,None,None,None,dict(history=history)])
        probe=dict(source="intervention",reason="probe_visible_object",question="probe",control=False,
                   action=dict(id=6,x=6,y=38),comparison_scope="probes",unit="none")
        request=dict(id="review",window="committed-window",action_id=6)
        room=dict(candidates=[old,probe],ready=["history","probe"],history_starts=["history"],
                  history_continuations=[],service_index=0)
        legacy=dict(room,choice=old,window_history_wait=dict(request,reason="ordinary_not_intervention",
                                                            candidate=old["action"]))
        self.assertEqual(frozen_history_priority(legacy),{"history"})
        reviewed=dict(room,choice=probe,window_history_routing_version=2,
                      window_history_review=dict(request=request,original=old,selected=probe,
                                                 deferred=dict(ordinary=old,starts=["history"])))
        self.assertEqual(frozen_history_priority(reviewed),{"probe"})
        with self.assertRaisesRegex(ValueError,"misstated the ordinary alternative"):
            frozen_history_priority(dict(reviewed,window_history_review=dict(reviewed["window_history_review"],
                                                                             deferred=dict(ordinary=old,starts=[]))))
        with self.assertRaisesRegex(ValueError,"changed its frozen action opportunity"):
            frozen_history_priority(dict(legacy,window_history_routing_version=2))

    def test_directed_output_fit_preserves_the_joint_rejected_relation(self):
        event = dict(self.event,command_ref="c000000002",sequence=2)
        ledger = {"previous":({"sequence":1},self.prior),"observed":(event,self.prior)}
        action = dict(id="public-action",kind="action",phase="before",domain=[5])
        count = dict(id="count",kind="effect",phase="receipt",domain=["i0;","i1;"])
        response = dict(id="public-action-response",kind="response",phase="receipt",domain=[0,1,2,3])
        targets = [count,response]
        category = [dict(kind="category",variable=i) for i in range(3)]

        def indicator(variable, value):
            return dict(kind="indicator",variable=variable,value=value)

        def product(*children):
            return dict(kind="product",children=list(children))

        original = dict(kind="sum",children=[product(category[0],indicator(1,0),indicator(2,2)),
                                            product(category[0],indicator(1,1),indicator(2,0))])
        member_id = digest(original)
        basis = dict(job=dict(snapshot="previous",construction_events=["previous"],schema=[action,*targets],
                              targets=[2,3],structures=[dict(identity=member_id,tree=original)]))
        frozen = dict(before_ref="previous",command=event["command_ref"],action=event["action"],provenance="live_decision",
                      model_ref="basis",scope="scope",stratum="stratum",conditions=[0],targets=targets,
                      members=[dict(id=member_id,weight=1.,weight_status="supported",forecast=dict(
                          status="supported",structural_support=[i in (2,4) for i in range(8)]))])
        frozen["digest"] = digest(frozen)
        feedback = dict(event="observed",prediction=frozen["digest"],model_ref="basis",mass_status="structural_zero",
                        qualification="frozen_forecast_on_confirmed_intervention",structure_growth=True,actual=["i0;",0])
        rejected = dict(layer="common_refinement",positions=[1,2])
        obligation = dict(event="observed",source="feedback",scope="scope",stratum="stratum",
                          action=event["action"],targets=targets,conflict_projection=targets,rejected=rejected,
                          reason="all_declared_members_refuted_in_this_design",next="expand_structure_and_discriminate")
        other = dict(count,id="also")
        schema = [action,other,*targets]
        full = [dict(kind="category",variable=i) for i in range(4)]
        whole = dict(kind="sum",children=[product(*full),
            product(*full[:2],indicator(2,0),dict(kind="sum",children=[indicator(3,0),indicator(3,1)]))])
        revision = dict(event="observed",source="feedback",forecast=frozen["digest"],model_ref="basis",
                        scope="scope",stratum="stratum",action=event["action"],positions=[1,2],rejected=rejected,
                        targets=targets,obligation=digest(obligation),member=digest(whole),
                        request=digest(dict(source="feedback",schema=digest(schema))),
                        cells=[dict(index=3,values=[0]),dict(index=4,values=[0,1])])
        job = dict(construction_events=["observed"],schema=schema,schema_digest=digest(schema),targets=[3,4],
                   samples=[dict(event="observed",values=[0,0,0,0])],output_revision=revision,
                   structures=[dict(tree=whole,identity=digest(whole))])
        blobs = {"feedback":feedback,"basis":basis}
        def values(_):
            return dict(circuit_prediction=frozen),dict(circuit_prediction_feedback=feedback),{},{"count":"i0;"}
        with TemporaryDirectory() as folder:
            public = Path(folder)
            directory = public/"learning/circuit-obligations"
            directory.mkdir(parents=True)
            (directory/"observed.json").write_text(json.dumps(obligation))
            self.assertEqual(checked_output_revision(public,ledger,blobs.__getitem__,job,values),
                             dict(event="observed",member=digest(whole),positions=[1,2],layer="common_refinement"))
            with self.assertRaisesRegex(ValueError,"entire rejected output relation"):
                checked_output_revision(public,ledger,blobs.__getitem__,dict(job,targets=[4]),values)
            basis["job"]["structures"][0]["tree"] = product(*category)
            with self.assertRaisesRegex(ValueError,"frozen structural support"):
                checked_output_revision(public,ledger,blobs.__getitem__,job,values)

    def test_lost_visibility_is_an_unknown_count_and_cannot_support_a_model(self):
        template=[[0,0,2]]
        instance=semantic_digest(["discrete-component-count",template,[]])
        channel="count-"+instance
        scope_id=semantic_digest(["v",1,channel])
        operand=dict(instance=instance,count=1,support=[[1,0,2]])
        ref=semantic_digest(dict(definition_version="v",obligation=dict(definition="count",port=1),binding=operand,
                                 before_ref="previous",action=self.action,context="scene",window="final",phase=-1))
        q=dict(definition="count",definition_version="v",port=1,channel=channel,operand=operand,semantic_digest="family",
               before_ref="previous",action=self.action,context="scene",window="final",phase=-1,query_ref=ref,
               value=1,holds=True,guard="proven",semantics="total",reads=["witness"],numeric_scope=scope_id,
               expression=dict(code=0,ports=[],guard=[]),definition_reads=[])
        counts={"component-count/color/2":1,"component-count/color/0":2}
        scope=dict(family="count",instance=instance,source=dict(template=template,exclusions=[],include_displays=False,
                   visibility=[[1,0,2]]),unit="discrete-component",capacity=None,before=1,meters=[],
                   state=dict(slots=counts,features=dict(counts,command=5,value=1,**{"role-members":1})))
        contract=dict(question="original",source="effect_discrimination",subject=["count"],queries=[ref],
                      reason="distinguish_effect_definitions",action=self.action,before_ref="previous")
        decision=dict(adopted_proofs=[],effect_declarations=[q],question_contracts=[contract])
        frozen=dict(predicted_values={"numeric-scope-"+scope_id:scope,"claim-"+ref:q,"question-original":contract})
        row=dict(query_ref=ref,definition_version="v",semantic_digest="family",event="observed",observable=False,
                 raw_value=None,raw_effect=None,agreement="unknown",status="unknown",independent=True)
        answer=dict(contract,attempted=True,event="observed",status="pending",reason="requires_further_evidence")
        check=dict(effect_query_checks=[row],question_settlement=dict(questions=[answer]))
        def replay(response):
            votes={}
            facts,adopted=checked_query_contracts(decision,check,frozen,self.event,self.prior,response,
                                                 self.earlier,question_effects=votes)
            self.assertEqual((facts,adopted),([],[]))
            return checked_question_outcomes(decision,check,self.event,self.prior,response,[],facts,question_effects=votes)
        self.assertEqual(replay(self.response),{"original":("pending","requires_further_evidence")})
        self.assertEqual(replay(dict(self.response,frame=self.prior["frame"])),{})
        row["raw_value"]=0
        with self.assertRaisesRegex(ValueError,"asserted a measured value"):
            replay(self.response)

    def test_negative_total_forecast_is_scored_for_discrimination(self):
        queries, results = [], []
        frozen = {}
        for rule, holds, status in (("a", True, "refuted"), ("b", False, "supported")):
            binding = [[1, 0, 2]]
            ref = semantic_digest(dict(definition_version=rule, obligation={"definition": rule, "port": 1},
                binding=binding, before_ref="previous", action=self.action, context="scene", window="final", phase=-1))
            q = dict(query_ref=ref, definition=rule, definition_version=rule, semantic_digest=rule, port=1,
                     operand=binding, action=self.action, before_ref="previous", context="scene", window="final",
                     phase=-1, channel="translation-1-0", value=[2, 0], holds=holds, semantics="total",
                     guard="proven" if holds else "disproven", reads=["witness"])
            queries.append(q)
            results.append(dict(query_ref=ref, definition_version=rule, semantic_digest=rule, status=status,
                                raw_value=[1, 0], observable=True, independent=True))
            frozen["claim-" + ref] = q
        c = dict(question="contrast", source="effect_discrimination", reason="distinguish_effect_definitions",
                 before_ref="previous", action=self.action, queries=[q["query_ref"] for q in queries],
                 subject=["a","b"], model=None)
        frozen["question-contrast"] = c
        observed = dict(c, attempted=True, event="observed", status="resolved", reason="distinguished_predictions")
        d = dict(adopted_proofs=[], effect_declarations=queries, question_contracts=[c])
        check = dict(effect_query_checks=results, question_settlement={"questions": [observed]})
        prediction = dict(predicted_values=frozen)
        votes = {}
        facts, adopted = checked_query_contracts(d, check, prediction, self.event, self.prior, self.response,
                                                 self.earlier, question_effects=votes)
        self.assertEqual([q["ref"] for q in facts], [queries[0]["query_ref"]])
        self.assertEqual(adopted, [])
        self.assertEqual(checked_question_outcomes(d, check, self.event, self.prior, self.response, [], facts,
                                                   question_effects=votes),
                         {"contrast": ("resolved", "distinguished_predictions")})
        altered = deepcopy(prediction)
        altered["predicted_values"]["claim-"+queries[1]["query_ref"]]["guard"] = "proven"
        with self.assertRaisesRegex(ValueError, "frozen qualification"):
            checked_query_contracts(d, check, altered, self.event, self.prior, self.response,
                                    self.earlier, question_effects={})

    def test_recovery_question_compares_the_original_color_only_at_the_final_window(self):
        from tests.bench.v14_numeric_process import recovery_question_vote
        frame=self.prior["frame"][0]
        claim=dict(kind="support_transform",cells=[[1,0,1,5]],missing=[])
        q=dict(operand=["color",1,0],expected=2,independent=True)
        row=dict(applicability="applicable",independent=True,observable=True,raw_value=2)
        self.assertEqual(recovery_question_vote(claim,q,row,frame,{},2,True),"established")
        self.assertEqual(recovery_question_vote(claim,q,dict(row,raw_value=0),frame,{},0,True),"refuted")
        with self.assertRaisesRegex(ValueError,"original measurement"):
            recovery_question_vote(claim,dict(q,expected=5),row,frame,{},2,True)
        with self.assertRaisesRegex(ValueError,"final reading"):
            recovery_question_vote(claim,q,row,frame,{},0,True)
        rectangle=dict(kind="edge_displacement",source=[1,0,1,0],color=2)
        box=dict(q,operand=["rectangle",rectangle["source"]])
        missing=dict(row,observable=False,raw_value=None)
        self.assertEqual(recovery_question_vote(rectangle,box,missing,frame,{(1,0,1,0):2},None,True),"unresolved")
        with self.assertRaisesRegex(ValueError,"original component"):
            recovery_question_vote(rectangle,box,missing,frame,{},None,True)

    def test_endpoint_question_keeps_a_missing_role_unresolved(self):
        frame = self.prior["frame"][0]
        raw = bytes(frame[y][x] for x in range(4) for y in range(1))
        scene = semantic_digest([0, [1, 4], hashlib.sha256(raw).hexdigest(), [5]])
        key, version, signature = "support", "v1", "read"
        claim = dict(kind="support_transform", cells=[], missing=[], unbound=True, query_color=4,
                     source_color=2, known=0, total=1)
        operand = ["role", 2]
        ref = semantic_digest(dict(definition_version=version, obligation=[key, operand, None],
            binding=[signature, operand], before_ref="previous", action=self.action, context=scene,
            window="final", phase=-1))
        port = dict(query_ref=ref, operand=operand, expected=None, window="final", phase=-1, context=scene,
                    before_ref="previous", definition_version=version, semantic_digest=key, independent=False)
        trial = dict(key=key, version=version, signature=signature, expected=claim, query_refs=[port],
                     reads=["witness"])
        c = dict(question="support-group", source="endpoint", reason="test_endpoint_transform", before_ref="previous",
                 action=self.action, queries=[ref], subject=["test_endpoint_transform", [5, -1, -1], [key], [], None])
        reported = dict(c, event="observed", attempted=True, status="pending", reason="requires_further_evidence")
        d = dict(action=self.action, before_ref="previous", public_relation_task={"transitions": [trial]},
                 question_contracts=[c])
        result = dict(port, event="observed", applicability="unknown", agreement="unresolved", observable=False)
        check = dict(event_ref="observed", question_settlement={"questions": [reported]},
                     public_relation_feedback={"feedback":{"transition_checks":[dict(key=key, version=version, queries=[result])]}})

        def windows():
            return checked_endpoint_windows(d, check, {}, self.event, self.prior, self.response,
                                            self.earlier, support_questions=True)

        def answers():
            return checked_question_outcomes(d, check, self.event, self.prior, self.response, windows(), [])

        self.assertEqual(answers(), {"support-group": ("pending", "requires_further_evidence")})
        reported.update(status="resolved", reason="distinguished_predictions")
        with self.assertRaisesRegex(ValueError, "contradicts its own"):
            answers()
        reported.update(status="pending", reason="requires_further_evidence", queries=[])
        c["queries"] = []
        with self.assertRaisesRegex(ValueError, "changed its declared ports"):
            answers()

    def test_program_control_requires_the_command_that_used_its_frozen_ports(self):
        choice = dict(source="program", question="step", control=True, action=self.action)
        query = dict(query_ref="movement", channel="translation-1-0", holds=True, guard="proven", window="final")
        proof = dict(kind="effect", consumer="program", question="step", query_ref="movement", channel=query["channel"])
        d = dict(action=self.action, task_arbitration={"choice":choice}, effect_declarations=[query],
                 adopted_proofs=[proof], question_contracts=[dict(question="step", source="program",
                                                                 action=self.action, queries=["movement"])])
        self.assertEqual(macro_control_channels(d, {"purpose":"execute_program"}), {query["channel"]})
        self.assertEqual(macro_control_channels(d, {"purpose":"test_program_interface"}), set())
        altered = deepcopy(d)
        altered["task_arbitration"]["choice"]["source"] = "intervention"
        self.assertEqual(macro_control_channels(altered, {"purpose":"execute_program"}), set())
        altered = deepcopy(d)
        altered["adopted_proofs"][0]["channel"] = "translation-2-0"
        self.assertEqual(macro_control_channels(altered, {"purpose":"execute_program"}), set())

    def test_program_repair_reads_its_frozen_raw_ports_and_ordinary_control_reads_the_earlier_certificate(self):
        from scripts.v14_public_validation import (
            check_ledger, checked_program_interface_recoveries, checked_recovered_program_conditions,
            checked_recovered_program_refutations, read_recovered_program, recorded_interface_inputs,
        )

        with TemporaryDirectory() as temp:
            public=Path(temp)

            def save(name,value):
                path=public/name
                path.parent.mkdir(parents=True,exist_ok=True)
                raw=json.dumps(value).encode()
                path.write_bytes(raw)
                return hashlib.sha256(raw).hexdigest()

            prior_frame=[[0,0,0,0,0],[0,3,0,4,0],[0,0,0,0,0],[0,0,7,0,0]]
            output=[[0,0,0,0,0],[0,5,0,6,0],[0,0,0,0,0],[0,0,7,0,0]]
            action=dict(id=2)
            packet=dict(game_id="fixture",guid="guid",levels_completed=0,state="NOT_FINISHED",available_actions=[1,2])

            def event(ref,seq,before,cmd,frame):
                raw=dict(packet,frame=[frame],action_input=cmd)
                sha=hashlib.sha256(json.dumps(raw).encode()).hexdigest()
                save("blobs/"+sha,raw)
                row=dict(event_id=ref,before_ref=before,sequence=seq,command_ref=f"c{seq:09}",response_blob=sha,
                         action=cmd,completion="confirmed")
                save("events/"+ref+".json",row)
                return row

            failed=event("failed",3,"failed-before",action,prior_frame)
            before=event("held-out-before",4,"failed",dict(id=1),prior_frame)
            trial=event("held-out",5,"held-out-before",action,output)
            _,facts=read_public_program_input(public,trial["event_id"])
            facts["history"]=None
            atom=dict(kind="interface_query",query=dict(kind="previous_public_action",action=1),present=True)
            origin=dict(event="failed",definition="paint",publication="initial")
            revision=dict(origin=origin,interface="typed-paint",version="v1",reads=["on-train","failed"],step=1,
                          conditions=[atom],alternatives=[[atom]],failures=["failed"])
            save("checks/"+failed["command_ref"]+".json",
                 dict(program=dict(feedback="effect_refuted",interface_revision=revision)))
            view=dict(origin=origin,interface="typed-paint",version="v1",reads=revision["reads"],
                      domain=semantic_digest(["fixture",0,[4,5],[1,2]]),cell=["proven"],ready=True,qualified=False,
                      confirmation=None,confirmation_contract=1)
            scope=dict(definition="paint",**{k:view[k] for k in ("interface","version","domain","cell")})
            domain=[dict(port=i,role=[[x,1,color]],effect=f"pigment-{color}-{color}")
                    for i,x,color in ((1,1,3),(2,3,4))]
            application=dict(stage=1,interface="typed-paint",domains=domain,inputs={},outputs={},
                             output_roles={"second-role":[2]})
            call=dict(definition="paint",publication="initial",index=1,training_events=["on-train"],
                      service_question=["initial","paint",None,1,"v1"],use_scope="test-held-out",
                      parameter_binding=application,interface_read=view,purpose="test_program_interface")
            contract=dict(question="interface",source="program",before_ref=before["event_id"],action=action,
                          program_validation=scope,subject=[],queries=[])
            decision=dict(program=call,question_contracts=[contract],task_arbitration={"served":["interface"]})
            name=trial["command_ref"]+".json"
            sha=save("decisions/"+name,decision)
            observed=[dict(port=i,query=p["effect"],raw_value=c,expected=c,raw_effect=True,result="supported",
                           binding="observed",event="held-out",before="held-out-before")
                      for i,(p,c) in enumerate(zip(domain,[5,6]),1)]
            pred=dict(action=action,event_reads=revision["reads"],query_scope=[q["query"] for q in observed],
                      predicted_values={q["query"]:q["expected"] for q in observed})
            save("predictions/"+name,pred)
            ports=[dict(port=q["port"],query=q["query"],value=q["raw_value"],
                        output=[[p["role"][0][0],1,q["raw_value"]]]) for q,p in zip(observed,domain,strict=True)]
            binding=dict(before="held-out-before",event="held-out",step=1,interface="typed-paint",
                         verified_outputs={str(p["port"]):p["output"] for p in ports})
            dispatch=dict(before="held-out-before",event="held-out",command=trial["command_ref"],action=action,
                          decision_sha256=sha,response=trial["response_blob"],before_response=before["response_blob"],
                          window="final",phase=0)
            certified_ports=[dict(port=p["port"],query=p["query"],value=p["value"],output_sha256=digest(p["output"]))
                             for p in ports]
            certificate=dict(scope,event="held-out",before="held-out-before",publication="initial",step=1,
                             dispatch=dispatch,shared=[],ports=certified_ports,input_sha256=digest(facts))
            certificate["digest"]=digest(certificate)
            answer=dict(contract,event="held-out",attempted=True,status="resolved",reason="confirmed_repaired_program_interface")
            check=dict(program=dict(feedback="completed",query_judgments=observed,confirmed_bindings=binding,
                                    repaired_interface=certificate),question_settlement=dict(questions=[answer]))
            save("checks/"+name,check)
            confirm=checked_program_interface_confirmation(public,trial,decision,check)
            self.assertEqual(confirm,certificate)
            self.assertEqual(checked_question_outcomes(decision,check,trial,packet,packet,[],[],
                                                       interface_confirmation=confirm),
                             {"interface":("resolved","confirmed_repaired_program_interface")})
            partial=deepcopy(check)
            partial["program"]["confirmed_bindings"]["verified_outputs"].pop("2")
            with self.assertRaisesRegex(ValueError,"observed required output"):
                checked_program_interface_confirmation(public,trial,decision,partial)
            wrong=deepcopy(check)
            wrong["program"]["repaired_interface"]["version"]="v2"
            with self.assertRaisesRegex(ValueError,"certificate changed"):
                checked_program_interface_confirmation(public,trial,decision,wrong)

            later_before=event("later-before",8,"held-out",dict(id=1),prior_frame)
            later=event("later",9,"later-before",action,output)
            ordinary=dict(program=dict(call,publication="equivalent",purpose="execute_program",
                                       interface_read=dict(view,qualified=True,confirmation={
                                           k:certificate[k] for k in ("event","digest")})))
            later_pred="predictions/"+later["command_ref"]+".json"
            save(later_pred,dict(event_reads=["failed","held-out"]))
            self.assertEqual(checked_program_interface_use(public,later,ordinary),certificate)
            save(later_pred,dict(event_reads=["failed"]))
            with self.assertRaisesRegex(ValueError,"substituted its version-specific confirmation"):
                checked_program_interface_use(public,later,ordinary)
            save(later_pred,dict(event_reads=["failed","held-out"]))
            failed_again=event("failed-again",7,later_before["before_ref"],action,prior_frame)
            new_origin=dict(origin,event="failed-again")
            new_revision=dict(revision,origin=new_origin,version="v2",failures=["failed","failed-again"])
            save("checks/"+failed_again["command_ref"]+".json",
                 dict(program=dict(feedback="effect_refuted",interface_revision=new_revision)))
            ordinary["program"]["interface_read"].update(version="v2",origin=new_origin)
            with self.assertRaisesRegex(ValueError,"substituted its version-specific confirmation"):
                checked_program_interface_use(public,later,ordinary)

            recovery=event("recovery",6,"held-out",dict(id=1),output)
            waiting=deepcopy(check)
            w=waiting["program"]
            w.update(feedback="effect_query_unknown",confirmed_waiting_observation=True)
            del w["repaired_interface"]
            w["confirmed_bindings"]["verified_outputs"].pop("2")
            w["query_judgments"][1].update(result="unknown",raw_value=None,raw_effect=None)
            waiting["question_settlement"]["questions"][0].update(status="pending",
                                                                  reason="awaiting_repaired_program_observation")
            save("checks/"+name,waiting)
            late_proof=dict(certificate,recovered_at=recovery["event_id"])
            del late_proof["digest"]
            late_proof["digest"]=digest(late_proof)
            row=dict(origin=semantic_digest(["initial","paint","held-out"]),program="paint",original="held-out",
                     observed_at="recovery",status="settled",reason="original_result_observed",unresolved=[],
                     validation=dict(question="interface",proof=late_proof))
            recovered_check=dict(confirmed_step_recoveries=dict(programs=[row]))
            recovery_path="checks/"+recovery["command_ref"]+".json"
            save(recovery_path,recovered_check)
            known=checked_program_interface_recoveries(public,recovery,recovered_check)
            self.assertEqual(known[late_proof["digest"]]["substitution"]["second-role"],dict(
                sort="RoleAfter",value=[[3,1,6]],kind="step_output",port=2,step=1,event="held-out",
                recovered_at="recovery",confirmation=late_proof["digest"]))
            self.assertIsNone(checked_program_interface_confirmation(public,trial,decision,waiting))
            consumer=dict(program=dict(call,purpose="execute_program",interface_read=dict(view,qualified=True,
                confirmation={k:late_proof[k] for k in ("event","digest","recovered_at")})))
            with self.assertRaisesRegex(ValueError,"before its recovered observation"):
                checked_program_interface_use(public,later,consumer)
            uses=dict(event_reads=["failed","held-out","recovery"])
            save(later_pred,uses)
            self.assertEqual(checked_program_interface_use(public,later,consumer),late_proof)
            self.assertEqual(read_recovered_program(public,consumer["program"]["interface_read"]["confirmation"],
                                                    later,uses)["outputs"],{p["port"]:p["output"] for p in ports})

            base=dict(question="base",source="base",before_ref="held-out",action=recovery["action"],queries=[])
            continuation=dict(pending_before=["interface"],question_contracts=[base],
                              task_arbitration=dict(served=["base"],choice={"question":"base"}))
            scope_read=dict(available=[1,2],level=0,parameter_count=2)
            recovered_check.update(coverage=dict(domain=scope_read,intervention="recovery",action=recovery["action"],
                before="held-out",ordered_frames=[dict(ordinal=0,blob=recovery["response_blob"],shape=[4,5])],
                unexplained_pixels=0,role_alternatives=[],queries=[]), evidence=dict(residual=[],alternatives=[]),
                effect_query_checks=[],question_settlement=dict(before=["interface"],after=[],event="recovery",
                    questions=[dict(base,attempted=True,event="recovery",status="resolved")],
                    recovered=[dict(question="interface",event="held-out",observed_at="recovery",
                                    confirmation=late_proof["digest"])]))
            self.assertEqual(check_ledger(continuation,recovered_check,recovery,packet,dict(packet,frame=[output]),
                                          {"interface"},interface_recoveries=known),set())
            recovered_check["question_settlement"]["recovered"][0]["event"]="recovery"
            with self.assertRaisesRegex(ValueError,"lost its original program observation"):
                check_ledger(continuation,recovered_check,recovery,packet,dict(packet,frame=[output]),
                             {"interface"},interface_recoveries=known)

            # The later response still contains both changes. Remove a required output
            # only from the original, and update the digest to request a fresh raw audit.
            hidden=deepcopy(output)
            hidden[1][3]=4
            missing=event("held-out",5,"held-out-before",action,hidden)
            corrupt=dict(late_proof,dispatch=dict(dispatch,response=missing["response_blob"]))
            del corrupt["digest"]
            corrupt["digest"]=digest(corrupt)
            row["validation"]["proof"]=corrupt
            with self.assertRaisesRegex(ValueError,"observed required output"):
                checked_program_interface_recoveries(public,recovery,recovered_check)

            # The original command painted the second role differently. The later
            # scene has the predicted color and cannot replace that counterexample.
            contrary=deepcopy(output)
            contrary[1][3]=8
            failed_trial=event("held-out",5,"held-out-before",action,contrary)
            root=dict(event="held-out",program="paint",publication="initial",step=1,interface="typed-paint",
                      use_scope="test-held-out",training_event="on-train",queries=[],recovered_at="recovery")
            refutation=dict(root=root,dispatch=dict(dispatch,response=failed_trial["response_blob"]),
                            ports=[dict(port=2,query=observed[1]["query"],expected=6,value=8)],question="interface")
            refutation["digest"]=digest(refutation)
            negative=dict(row,status="replan",reason="original_result_refuted",unresolved=[observed[1]["query"]],
                          refutation=refutation)
            del negative["validation"]
            countercheck=dict(confirmed_step_recoveries=dict(programs=[negative]))
            save(recovery_path,countercheck)
            negatives=checked_recovered_program_refutations(public,recovery,countercheck)
            self.assertEqual(negatives,{"held-out":refutation})
            settlement=deepcopy(recovered_check)
            settlement["question_settlement"]["recovered"]=[dict(question="interface",event="held-out",
                                        observed_at="recovery",refutation=refutation["digest"])]
            self.assertEqual(check_ledger(continuation,settlement,recovery,packet,dict(packet,frame=[output]),
                                          {"interface"},recovered_refutations=negatives),set())
            altered=deepcopy(countercheck)
            altered["confirmed_step_recoveries"]["programs"][0]["refutation"]["ports"][0]["value"]=9
            with self.assertRaisesRegex(ValueError,"original receipt"):
                checked_recovered_program_refutations(public,recovery,altered)
            altered=deepcopy(countercheck)
            altered["confirmed_step_recoveries"]["programs"][0]["refutation"]["dispatch"]["phase"]=1
            with self.assertRaisesRegex(ValueError,"original action or phase"):
                checked_recovered_program_refutations(public,recovery,altered)

            event("training-before",1,None,dict(id=1),prior_frame)
            event("on-train",2,"training-before",action,output)
            _,training_facts=read_public_program_input(public,"on-train")
            _,failure_facts=read_public_program_input(public,"held-out")
            guard_scope="guard-fixture"
            inputs=dict(query_scope=dict(root,kind="program_interface_condition"),events=["on-train","held-out"],
                        operands=[training_facts,failure_facts],positive=[1],negative=[2],atoms=[],literals=[],
                        false_literals=[[]])
            result=dict(scope=guard_scope,complete=True,pending=[],deferred=[],max_atoms=None,solutions=[])
            stamp=semantic_digest(result)
            save(f"learning/guard-proofs/{guard_scope}/input.json",inputs)
            save(f"learning/guard-proofs/{guard_scope}/{stamp}.json",result)
            new_origin=dict(origin,event="held-out",recovered_at="recovery")
            replacement=dict(revision,version="v2late",origin=new_origin,conditions=[],alternatives=[],
                             reads=["training-before","on-train","held-out-before","held-out","recovery"],
                             failures=["held-out"],source_publications={"on-train":"initial"},
                             rejected_queries=[observed[1]["query"]])
            interface=dict(kind="program_interface_view",version="v2late",cell=[],ready=False,qualified=False)
            record=dict(root=root,revision=replacement,refutation=refutation,
                        branches=[dict(scope=guard_scope,proof=stamp)],consumer=interface)
            digest_file=save("learning/program-condition-proofs/held-out.json",record)
            fit=dict(root=root,version="v2late",certificate=digest_file,consumer=interface)
            work=dict(required_recovered_programs=[root],completed_recovered_programs=[fit])
            proof=dict(frozen=False,recovered_program_conditions=[fit])
            self.assertEqual(checked_recovered_program_conditions(public,recovery,negatives,proof,work),[fit])
            with self.assertRaisesRegex(ValueError,"omitted or repeated"):
                checked_recovered_program_conditions(public,recovery,negatives,dict(frozen=False),work)
            adoption=dict(program=dict(call,interface_read=dict(view,origin=new_origin,version="v2late",
                                                               reads=replacement["reads"],cell=[],ready=False)))
            self.assertEqual(recorded_interface_inputs(public,later,adoption)[0],replacement)
            with self.assertRaisesRegex(ValueError,"frozen interface"):
                recorded_interface_inputs(public,recovery,adoption)

    def test_selected_program_port_requires_a_confirmed_change_to_the_clicked_object(self):
        from tests.bench.v14_policy_evidence import macro_port_witness

        def frame(center):
            rows=[[0]*10 for _ in range(5)]
            for y in range(1,4):
                for x in range(center-1,center+2):
                    if y!=2 or x!=center:
                        rows[y][x]=4
            rows[2][2],rows[2][7]=1,2
            return rows

        role=[[7,2,2]]
        claim=dict(raw_value=[7,2],result="supported",binding="observed")
        domain=dict(role=role,effect="selection-2")
        click=dict(id=6,x=7,y=2)
        self.assertEqual(macro_port_witness(domain,claim,frame(2),frame(7),{},click),role)
        self.assertIsNone(macro_port_witness(domain,claim,frame(7),frame(7),{},click))
        self.assertIsNone(macro_port_witness(domain,claim,frame(2),frame(7),{},dict(click,x=2)))

    def test_condition_responsibility_is_rebuilt_from_support_ports_even_without_a_revision_log(self):
        event=dict(self.event,command_ref="c000000002",sequence=2)
        declarations, settled, adopted, frozen = [], [], [], {}
        common = dict(known=1, cells=[[1,0,1,4]], query_color=4)
        rule = dict(input_color=2,query_color=4,selectors=[dict(kind="color",dx=0,dy=0,shape="")],
                    operation=["paint",0,0],total=False)
        for key, kind, operand, claim in (
            ("support","SupportTransform",["pixel",1,0,1,4],dict(common,kind="support_transform")),
            ("joint","JointSupportTransform",["part",1,["pixel",1,0,1,4]],dict(kind="joint_support",claims=[common])),
        ):
            joint = key == "joint"
            inputs = [[1,0,1,4]]
            signature = semantic_digest([inputs] if joint else inputs)
            domain=dict(key=key,phase=0,rule_type=kind,excluded=[],rule=dict(parts=[rule]) if joint else rule)
            domain_ref=semantic_digest(domain)
            version=key+"-version"
            ref=semantic_digest(dict(definition_version=version,obligation=[key,operand,4],
                binding=[signature,operand], before_ref=event["before_ref"],action=self.action,
                context="context",window="final",phase=-1))
            query=dict(query_ref=ref,operand=operand,expected=4,window="final",phase=-1,domain_ref=domain_ref,
                       context="context",before_ref=event["before_ref"],independent=True)
            frozen_domain=dict(version=version,domain_definition=domain,domain_ref=domain_ref,signature=signature)
            declarations.append(dict(frozen_domain,key=key,expected=claim,query_refs=[query]))
            observed=dict(query,event=event["event_id"],applicability="applicable",
                          agreement="refuted",observable=True,raw_value=0)
            revised=dict(withdrawn_ticket=version,event_ref=event["event_id"],parent_meaning=domain,
                         replacement_meaning=dict(domain,excluded=[[signature,"context"]]),refuted_queries=[ref])
            settled.append(dict(key=key,version=version,queries=[observed],revision=revised))
            adopted.append(dict(query_ref=ref))
            frozen["endpoint-"+key]=claim
            frozen["endpoint-domain-"+key]=frozen_domain
        decision=dict(public_relation_task=dict(transitions=declarations),adopted_proofs=adopted,question_contracts=[])
        check=dict(public_relation_feedback=dict(feedback=dict(transition_checks=settled)))
        with TemporaryDirectory() as folder:
            public=Path(folder)
            for name in ("events","blobs","learning","predictions"):
                (public/name).mkdir()
            def blob(packet):
                raw=json.dumps(packet).encode()
                fingerprint=hashlib.sha256(raw).hexdigest()
                (public/"blobs"/fingerprint).write_bytes(raw)
                return fingerprint
            before=dict(event_id="previous",response_blob=blob(self.prior))
            observed=blob(dict(self.response,available_actions=[1,5]))
            event["response_blob"]=observed
            (public/"events/previous.json").write_text(json.dumps(before))
            (public/"predictions/c000000002.json").write_text(json.dumps(dict(predicted_values=frozen)))
            session=public/"learning/session.json"
            session.write_text(json.dumps(dict(cognitive_closure_version=9)))
            self.assertEqual(required_endpoint_revisions(decision,check,False,public=public,event=event),{})
            session.write_text(json.dumps(dict(cognitive_closure_version=10)))
            self.assertEqual(set(required_endpoint_revisions(decision,check,False,public=public,event=event)),
                             {"support","joint"})
            session.write_text(json.dumps(dict(cognitive_closure_version=15)))
            self.assertEqual(set(required_endpoint_revisions(decision,check,False,public=public,event=event)),
                             {"support","joint"})
            session.write_text(json.dumps(dict(cognitive_closure_version=20,effect_choice_rechecks_version=4)))
            (public/"agent.toml").write_text("[execution]\n")
            for folder,value in (("events",event),("decisions",decision),("checks",check)):
                (public/folder).mkdir(exist_ok=True)
                name = event["event_id"] if folder=="events" else event["command_ref"]
                (public/folder/(name+".json")).write_text(json.dumps(value))
            check_sha=hashlib.sha256((public/"checks/c000000002.json").read_bytes()).hexdigest()
            named={t["key"]:t for t in declarations}
            writes=["joint","support"]
            withdrawals=[dict(scope=key,signature=named[key]["signature"],context="context",ticket=named[key]["version"])
                         for key in writes]
            failure=dict(owner="event_fit",reason="isolated_endpoint_failure",scope="joint",
                         exception="ErrorException",error="isolated test failure")
            evidence=dict(scope=failure["scope"],exception=failure["exception"],error=failure["error"],
                          check=check_sha,withdrawals=withdrawals)
            work=dict(stage="event_fit",status="F",failure=failure,endpoint_failure=evidence,
                      required_endpoints=writes,isolated_endpoint_fits=writes)
            ref=event["event_id"]
            build="fixed-build"
            first=blob(dict(build=build,sequence=2,parent=None,cognitive_progress=dict(open={ref:work})))
            other={"id":1}
            choice=dict(source="base",action=other,control=False)
            later=dict(action=other,command_id="c000000003",task_arbitration=dict(choice=choice),question_contracts=[])
            (public/"predictions/c000000003.json").write_text(json.dumps(dict(event_reads=[ref],action=other)))
            independent=dict(before=ref,decision="later-decision",unfinished=[ref],source="base",action=other,binding=None,
                             reads=[dict(event=ref,kind="public_legal_actions_and_binding")],
                             isolated=[dict(event=ref,writes=writes,endpoint_failure=evidence)])
            progress=dict(completed=event["before_ref"],open={ref:work},independent=independent)
            dispatch=dict(event=ref,response=observed,build=build,parent=first,cognitive_progress=progress)
            checked_independent_dispatch(public,dispatch,later,"later-decision")
            work.update(status="O",failure=None)
            checked_independent_dispatch(public,dispatch,later,"later-decision")
            for reads in (dict(effect_choice_context=dict(scene="room")),
                          dict(effect_choice_rechecks=[dict(impact="old-use", action=other)])):
                with self.subTest(reads=reads), self.assertRaisesRegex(ValueError,"read an unfinished intervention"):
                    checked_independent_dispatch(public,dispatch,dict(later, **reads),"later-decision")
            with self.assertRaisesRegex(ValueError,"original failed endpoint scope"):
                checked_independent_dispatch(public,dict(dispatch,parent=None),later,"later-decision")
            evidence["withdrawals"] = []
            with self.assertRaisesRegex(ValueError,"original failed endpoint scope"):
                checked_independent_dispatch(public,dispatch,later,"later-decision")
            missing = deepcopy(decision)
            missing["public_relation_task"]["transitions"][0].pop("domain_definition")
            with self.assertRaisesRegex(ValueError,"omitted its frozen domain"):
                required_endpoint_revisions(missing,check,False,public=public,event=event)
            altered = deepcopy(decision)
            altered["public_relation_task"]["transitions"][1]["reads"] = ["changed"]
            with self.assertRaisesRegex(ValueError,"differs from its original prediction domain"):
                required_endpoint_revisions(altered,check,False,public=public,event=event)
            hidden = deepcopy(decision)
            hidden["public_relation_task"]["transitions"][0]["query_refs"][0]["independent"] = False
            with self.assertRaisesRegex(ValueError,"independent predicted pixel"):
                required_endpoint_revisions(hidden,check,False,public=public,event=event)
            with self.assertRaisesRegex(ValueError,"dropped a requested"):
                checked_revised_endpoint_fits(public,event["event_id"],event,decision,check,
                                              dict(frozen=False,repairs=[]),dict(required_endpoints=[]))
            repairs=[dict(scope=k, version=named[k]["version"], refutation=ref, anchors=[], negatives=[ref],
                          reads={ref:[]}, status="awaiting_supporting_response", frontiers=[]) for k in writes]
            proof=dict(frozen=False,repairs=repairs)
            opening=dict(required_endpoints=writes)
            with self.assertRaisesRegex(ValueError,"Missing or mismatched experiment"):
                checked_revised_endpoint_fits(public,ref,event,decision,check,proof,opening,require_support_request=True)
            for fit in repairs:
                fit["next_query"]=dict(kind="supporting_endpoint_response",scope=fit["scope"],event=ref,
                                       before_ref="previous",ticket=fit["version"],window="final",phase=-1)
            checked_revised_endpoint_fits(public,ref,event,decision,check,proof,opening,require_support_request=True)
            settled[0].pop("revision")
            with self.assertRaisesRegex(ValueError,"did not withdraw"):
                required_endpoint_revisions(decision,check,False,public=public,event=event)
            settled[0]["queries"].clear()
            with self.assertRaisesRegex(ValueError,"did not reach its condition owner"):
                required_endpoint_revisions(decision,check,False,public=public,event=event)

    def test_required_support_reads_the_owned_binding_on_the_original_frame(self):
        from scripts.v14_public_validation import independent_support_condition_ports, transition_condition_scene

        frame = [[0,2,2,4]]
        scene = transition_condition_scene(frame, {"id": 6, "x": 1, "y": 0})
        rule = dict(input_color=2,query_color=4,selectors=[dict(kind="clicked",dx=0,dy=0,shape="")],
                    operation=["copy",1,0],total=False)
        domain = dict(rule_type="SupportTransform",rule=rule)
        expected = [[0,0,1,2],[1,0,1,4]]
        self.assertEqual(dict(independent_support_condition_ports(domain,frame,scene,semantic_digest(expected))),
                         {("pixel",1,0,1,4):2, ("pixel",2,0,1,4):4})
        with self.assertRaisesRegex(ValueError,"changed its binding"):
            dict(independent_support_condition_ports(domain,frame,scene,semantic_digest([[0,0,1,3],[1,0,1,4]])))
        joint = dict(rule_type="JointSupportTransform",rule=dict(parts=[rule,rule]))
        self.assertEqual(dict(independent_support_condition_ports(joint,frame,scene,semantic_digest([expected,expected]))),{})

    def test_joint_overlap_cannot_discard_an_independent_original_refutation(self):
        from scripts.v14_public_validation import independent_support_condition_ports, transition_condition_effect, transition_condition_scene

        frame = [[0,2,2,2,0]]
        prior = dict(self.prior,frame=[frame])
        after = dict(prior,frame=[[[0,2,4,7,0]]])
        scene = transition_condition_scene(frame,self.action)
        def paint(cells, color):
            return dict(input_color=2,query_color=color,total=False,operation=["paint",0,0],
                        selectors=[dict(kind="coordinate",dx=x,dy=0) for x in cells])

        domain = dict(rule_type="JointSupportTransform",phase=0,rule=dict(parts=[paint((1,2),4),paint((2,3),7)]))
        self.assertEqual(dict(independent_support_condition_ports(domain,frame,scene)),
                         {("part",1,("pixel",1,0,1,4)):4,("part",2,("pixel",3,0,1,7)):7})
        self.assertIs(transition_condition_effect(domain,self.event,prior,after,scene),False)
        after["frame"][0][0][1] = 4
        self.assertIsNone(transition_condition_effect(domain,self.event,prior,after,scene))

    def test_joint_row_program_is_bound_to_its_public_output(self):
        from scripts.v14_public_validation import open_role_row_program, read_open_effect_value
        frame=[[0,1,0,4,4]]
        role=[[1,0,1]]
        expression=dict(kind="unique_before_role_displacement",selectors=[semantic_digest([[0,0],[1,0]])])
        from scripts.v14_public_validation import check_open_effect_value
        with self.assertRaisesRegex(ValueError,"omitted its frozen"):
            check_open_effect_value(dict(expression=expression,value=[2,0],operand=role),frame,{},require_image=True)
        expression["row_program"]=open_role_row_program(expression["kind"])
        self.assertEqual(read_open_effect_value(expression,role,frame,{}),[2,0])
        expression["row_program"]=open_role_row_program("unique_before_role_color")
        with self.assertRaisesRegex(ValueError,"typed before-row"):
            read_open_effect_value(expression,role,frame,{})

    def test_open_output_counterexample_requires_a_complete_guard_certificate(self):
        event=dict(self.event,command_ref="c000000003",sequence=3)
        prior=dict(self.prior,frame=[[[0,1,0,4,4]]])
        after=dict(prior,frame=[[[0,2,0,4,4]]])
        expression=dict(kind="unique_before_role_color",selectors=[semantic_digest([[0,0],[1,0]])])
        q=dict(query_ref="output",definition_version="original",definition="relation",qualification="bound",
               window="final",guard="proven",holds=True,value=4,channel="pigment-1-0",operand=[[1,0,1]],
               expression=expression,open_owner="color-rule")
        decision=dict(effect_declarations=[q],adopted_proofs=[dict(query_ref=q["query_ref"])],question_contracts=[])
        result=dict(query_ref=q["query_ref"],observable=True,raw_value=2,status="refuted",event=event["event_id"])
        check=dict(effect_query_checks=[result])
        with TemporaryDirectory() as folder:
            public=Path(folder)
            for name in ("events","blobs"):
                (public/name).mkdir()
            def blob(packet):
                raw=json.dumps(packet).encode()
                fingerprint=hashlib.sha256(raw).hexdigest()
                (public/"blobs"/fingerprint).write_bytes(raw)
                return fingerprint
            before=dict(event_id=event["before_ref"],response_blob=blob(prior))
            (public/"events/previous.json").write_text(json.dumps(before))
            event["response_blob"]=blob(after)
            required=required_open_refutations(public,event,decision,check)
            opening=dict(required_open=open_work_roots(required))
            self.assertEqual(opening["required_open"],[dict(parent="original",queries=["output"])])
            for changed in (dict(expression=dict(kind="unimplemented_output")),dict(expression=None),
                            dict(window="indexed"),dict(expression=dict(expression,selectors=["other/"+expression["selectors"][0]]))):
                altered=dict(decision,effect_declarations=[dict(q,**changed)])
                with self.assertRaisesRegex(ValueError,"Unsupported"):
                    required_open_refutations(public,event,altered,check)
            experiment=dict(decision,adopted_proofs=[],task_arbitration=dict(choice=dict(question="Q")),
                            question_contracts=[dict(question="Q",reason="test_constructed_effect_output",queries=["output"])],
                            effect_declarations=[dict(q,open_owner=None,expression={})])
            with self.assertRaisesRegex(ValueError,"Unsupported"):
                required_open_refutations(public,event,experiment,check)
            with self.assertRaisesRegex(ValueError,"lacks its declared port"):
                required_open_refutations(public,event,dict(experiment,effect_declarations=[]),check)
            hidden=deepcopy(check)
            hidden["effect_query_checks"][0].update(observable=False,raw_value=None,status="unknown")
            with self.assertRaisesRegex(ValueError,"observable open-output counterexample was omitted"):
                required_open_refutations(public,event,decision,hidden)
            with self.assertRaisesRegex(ValueError,"omitted a required open-output"):
                checked_open_effect_fits(public,event,decision,check,dict(frozen=False),opening)
            proof=dict(frozen=False,open_repairs=[dict(parent="original",rule="color-rule",event=event["event_id"],
                status="awaiting_joint_binding",queries=[{k:q[k] for k in ("query_ref","definition","qualification")}],
                missing=[1],branches=[])])
            with self.assertRaisesRegex(ValueError,"unwitnessed missing"):
                checked_open_effect_fits(public,event,decision,check,proof,opening)

            q["semantic_digest"]="old-meaning"
            second=dict(q,port=2,query_ref="missing",operand=None,guard="unknown_truth",holds=None)
            decision["effect_declarations"]=[dict(q,port=1),second]
            repair=proof["open_repairs"][0]
            repair["missing"]=[2]
            repair["original_domain"]=dict(version="original",meaning="old-meaning",feasible=True)
            roots=repair["queries"]
            ref=event["event_id"]
            identity=semantic_digest(["open-effect-revision","color-rule","original",ref,["output"]])
            request=dict(id=identity,rule="color-rule",parent="original",event=ref,before=event["before_ref"],
                         domain=["game",0,[1,5]],action=self.action,queries=["output"],missing=[2],
                         status="awaiting_joint_binding",window="final")
            repair.update(next_query=request,gains=[dict(**roots[0],prior=None,after=dict(status="refuted",event=ref),
                                                         consumer="frozen_effect_queries")])
            result["prior_evidence"]=None
            waiting={}
            self.assertEqual(checked_open_effect_fits(public,event,decision,check,proof,opening,
                            qualifications={},waiting=waiting),repair["gains"])
            self.assertEqual(waiting[identity]["request"],request)
            prior_evidence=dict(status="refuted",event="older")
            prior_qualifications={("relation","bound"):prior_evidence}
            result["prior_evidence"]=prior_evidence
            with self.assertRaisesRegex(ValueError,"original qualification change"):
                checked_open_effect_fits(public,event,decision,check,proof,opening,qualifications=prior_qualifications)
            repair["gains"]=[]
            self.assertEqual(checked_open_effect_fits(public,event,decision,check,proof,opening,
                             qualifications=prior_qualifications),[])
            request["event"]="wrong"
            with self.assertRaisesRegex(ValueError,"original action"):
                checked_open_effect_fits(public,event,decision,check,proof,opening,qualifications=prior_qualifications,waiting={})

    def test_open_revision_answer_uses_the_original_joint_binding_and_public_frame(self):
        from scripts.v14_public_validation import checked_repair_answer
        from tests.bench.v14_policy_evidence import frame_digest
        prior=dict(self.prior,frame=[[[0,1,0,4,4]]])
        after=dict(prior,frame=[[[0,4,0,4,4]]])
        expr=dict(kind="unique_before_role_color",selectors=[semantic_digest([[0,0],[1,0]])])
        decl=dict(port=1,definition_version="model",channel="pigment-1-0",operand=[[1,0,1]],expression=expr)
        port=dict(port=1,channel=decl["channel"],operand=decl["operand"],expected=4,expression=expr,
                  expected_rows=[[4]],complete=True,reads=["source"],numeric=None)
        request=dict(event="origin",action=self.action,domain=["game",0,[1,5]],parent="model")
        owner=dict(request=request,decision=dict(effect_declarations=[decl]),attempts=set())
        scope=semantic_digest(["id",[5,-1,-1],frame_digest(prior["frame"][-1]),[{k:v for k,v in port.items() if k!="reads"}]])
        probe=dict(before="previous",action=self.action,scope=scope,request=request,ports=[port],prior=None)
        contract=dict(question="Q",subject="id",source="open_repair",repair_probe=probe)
        output=dict(port=1,channel=port["channel"],actual=4,status="supported")
        row=dict(repair_answer=dict(question="Q",request="id",origin="origin",event="observed",before="previous",
                                    scope=scope,prior=None,truth="proven",outputs=[output]))
        def check(public_after):
            return checked_repair_answer(contract,row,self.event,prior,public_after,{"id":owner})
        self.assertEqual(check(after),("resolved","observed_supporting_joint_response"))
        with self.assertRaisesRegex(ValueError,"original public response"):
            check(dict(after,frame=[[[0,6,0,4,4]]]))
        output.update(actual=6,status="refuted")
        row["repair_answer"]["truth"]="disproven"
        self.assertEqual(check(dict(after,frame=[[[0,6,0,4,4]]])),("pending","observed_contrary_joint_response"))
        output.update(actual=None,status="unknown")
        row["repair_answer"]["truth"]="unknown_truth"
        self.assertEqual(check(dict(after,levels_completed=1)),("pending","awaiting_readable_joint_response"))
        owner["attempts"].add(scope)
        with self.assertRaisesRegex(ValueError,"retried"):
            check(after)

    def test_chosen_program_postcondition_requires_a_scoped_completion(self):
        event=dict(self.event,command_ref="c000000004",sequence=4)
        q=dict(query_ref="port",channel="pigment-1-0",holds=True,guard="proven",window="final",
               operand=[[1,0,1]],value=5)
        call=dict(definition="program",publication="release",purpose="execute_program",index=1,
                  training_events=["training"],use_scope="old-use",
                  parameter_binding=dict(stage=1,interface="stage-interface",
                                         domains=[dict(port=1,effect=q["channel"],role=q["operand"])]))
        adopted=dict(kind="effect",consumer="program",question="chosen",query_ref=q["query_ref"],channel=q["channel"])
        choice=dict(source="program",action=self.action,control=True,question=adopted["question"])
        contract=dict(source="program",question=choice["question"],action=self.action,queries=[q["query_ref"]],
                      before_ref=event["before_ref"],subject=[],reason="revalidated_learned_program")
        decision=dict(action=self.action,program=call,task_arbitration=dict(choice=choice),
                      effect_declarations=[q],adopted_proofs=[adopted],question_contracts=[contract])
        receipt=dict(query_ref=q["query_ref"],observable=True,raw_value=2,status="refuted",
                     event=event["event_id"],applicability="applicable")
        check=dict(effect_query_checks=[receipt])
        with TemporaryDirectory() as folder:
            public=Path(folder)
            (public/"events").mkdir()
            (public/"blobs").mkdir()
            for target,frame in (("previous",[[0,1,0,4,4]]),("observed",[[0,2,0,4,4]])):
                raw=json.dumps(dict(self.prior,frame=[frame])).encode()
                digest=hashlib.sha256(raw).hexdigest()
                (public/"blobs"/digest).write_bytes(raw)
                if target=="previous":
                    (public/"events/previous.json").write_text(json.dumps(dict(event_id=target,response_blob=digest)))
                else:
                    event["response_blob"]=digest
            required=required_program_condition(public,event,decision,check)
            self.assertEqual(required["queries"],[dict(query_ref="port",channel="pigment-1-0")])
            self.assertEqual(required["training_event"],"training")
            with self.assertRaisesRegex(ValueError,"omitted a required adopted program"):
                checked_program_condition(public,event,decision,check,dict(frozen=False),
                                          dict(required_program=required))
            prior=dict(self.prior,frame=[[[0,1,0,4,4]]])
            response=dict(self.prior,frame=[[[0,2,0,4,4]]])
            port=dict(query=q["channel"],port=1,expected=5,raw_value=2,result="refuted",binding="observed",
                      event=event["event_id"],before=event["before_ref"],window="final",phase=0)
            receipt.update(agreement="refuted",independent=True,raw_effect=False,
                           observation_reason="original_program_output")
            check["program"]=dict(feedback="effect_refuted",query_judgments=[port])
            measured=lambda: checked_original_program_output(q,receipt,decision,check,{},event,prior,response,{"port"})
            self.assertEqual(measured(),"refuted")
            port["phase"]=1
            with self.assertRaisesRegex(ValueError,"lacks its measured final output"):
                measured()
            port["phase"]=0
            with self.assertRaisesRegex(ValueError,"changed the adopted output binding"):
                checked_original_program_output(q,receipt,decision,check,{},event,prior,response,set())
            answer=dict(contract,attempted=True,event=event["event_id"],status="resolved",
                        reason="required_step_output_refuted")
            check["question_settlement"]=dict(questions=[answer])
            self.assertEqual(checked_question_outcomes(decision,check,event,prior,response,(),(),
                program_refutation=required),{"chosen":("resolved","required_step_output_refuted")})
            with self.assertRaisesRegex(ValueError,"lacks an original adopted counterexample"):
                checked_question_outcomes(decision,check,event,prior,response,(),())
            receipt.update(observable=False,raw_value=None,status="unknown")
            with self.assertRaisesRegex(ValueError,"observable adopted program counterexample was omitted"):
                required_program_condition(public,event,decision,check)
            check["program"]["confirmed_waiting_observation"]=True
            port["result"]="unknown"
            self.assertIsNone(required_program_condition(public,event,decision,check))
            with self.assertRaisesRegex(ValueError,"observable adopted program counterexample was omitted"):
                required_program_condition(public,event,decision,check,allow_readable_waiting=False)
