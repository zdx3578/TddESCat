import unittest
from unittest.mock import patch

from scripts import v14_public_validation as validation
from tests.bench import v14_public_acceptance as acceptance
from tests.bench.v14_acceptance_verdicts import campaign_core, campaign_gate, dimensions
from tests.bench.v14_program_process import Evidence, REQUIRED


class OriginalGateTests(unittest.TestCase):
    def test_distributed_requirements_and_nonmaskable_error(self):
        def sample(name, **read):
            status, details = dimensions({}, read)
            return name,status,details
        rows = [sample("a",source=True,revision=False),sample("b",source=False,revision=True)]
        self.assertEqual(campaign_gate("P25",rows),"PASS")
        self.assertEqual(campaign_gate("P25",rows[:1]),"UNCOVERED")
        rows.append(("c",True,dict(failures=["late wrong query"])))
        self.assertEqual(campaign_gate("P25",rows,pending=["d"]),"FAIL")
        self.assertEqual(campaign_gate("P25",[],pending=["a"]),"NOT_RUN")
        self.assertEqual(campaign_gate("P25",[],blocked={"a":"native resource unavailable"}),"BLOCKED")
        self.assertEqual(campaign_gate("P25",[],invalid=True),"FAIL")

    def test_one_published_program_owns_every_dimension(self):
        state = Evidence()
        names = REQUIRED["P36"]
        proof = dict(publication="one",definition="program",input_sha256="source",event="original")
        for i,name in enumerate(names):
            state.record("P36",name,dict(proof,publication=str(i)))
        def read():
            ok,details = state.result("game",12)["P36"]
            return ok,campaign_gate("P36",[("game",ok,details)])
        self.assertEqual(read(),(False,"UNCOVERED"))
        for name in names:
            # This publisher arrives after more than four other examples.
            for i in range(5):
                state.record("P36",name,dict(proof,publication=name+str(i)))
            state.record("P36",name,proof)
        self.assertEqual(read(),(True,"PASS"))

    def test_real_ticket_cannot_be_pooled_between_games(self):
        rows = [("a",False,dict(original_ticket_chains=[])),("b",False,dict(original_ticket_chains=[]))]
        self.assertEqual(campaign_gate("P31",rows),"UNCOVERED")
        rows.append(("c",True,dict(original_ticket_chains=["ticket"])))
        self.assertEqual(campaign_gate("P31",rows),"PASS")

    def test_full_ledger_scope_and_actual_resume(self):
        r = dict(qualified=True,official=True,build_match=True,effective_profile_match=True,independent_replay=True,
                 P45_confirmed_revisions=[],P46_current_ledger=True,state="WIN",resumed_ledgers=[],ordinary_actions=1)
        games = {"a":dict(r),"b":dict(r)}
        def core(**kwargs):
            args = dict(required=["a","b"],failures={},blocked={},pending=[],identity_ok=True,stable=True)
            args.update(kwargs)
            return campaign_core(games,**args)
        self.assertEqual(core(),dict(P44="PASS",P45="UNCOVERED",P46="UNCOVERED"))
        games["b"]["resumed_ledgers"]=["attested live interruption"]
        self.assertEqual(core()["P46"],"PASS")
        games["a"]["P46_current_ledger"]=False
        self.assertEqual(core(pending=["new game"])["P46"],"FAIL")
        del games["a"]
        self.assertEqual(core(blocked={"a":"native host missing"})["P46"],"BLOCKED")
        self.assertEqual(core(pending=["a"],stable=False)["P46"],"NOT_RUN")
        self.assertEqual(core(failures={"a":"original hash mismatch"},pending=["other"])["P46"],"FAIL")
        self.assertEqual(core()["P46"],"FAIL")

    def test_action_denominator_includes_non_timeout_unfinished_work(self):
        counts = dict(N=5,L=1,R=1,T=1,F=0,O=2)
        summary = validation.action_closure_totals(counts)
        self.assertEqual((summary["F"],summary["pending_non_timeout"],summary["qualified"]),(2,2,2))
        self.assertFalse(summary["all_confirmed_qualified"])
        with self.assertRaises(ValueError):
            validation.action_closure_totals(dict(counts,N=4))

    def test_live_dispatch_gate_uses_measured_original_timeout(self):
        limit=dict(reason="required_cognition_deadline",owner="event_fit",elapsed_seconds=1.2,limit_seconds=1)
        def check(f,**work):
            return validation.checked_ordinary_dispatch_gate(dict(counts=dict(F=f),open={"original":work} if work else {}))
        self.assertIsNone(check(0))
        self.assertIsNone(check(0,status="T",failure=limit))
        self.assertIsNone(check(0,status="O",endpoint_timeout=limit))
        for f,w in ((1,{}),(0,dict(status="O")),(0,dict(status="F",endpoint_timeout=limit)),
                    (0,dict(status="T",failure=dict(limit,elapsed_seconds=0.2)))):
            with self.assertRaises(ValueError):
                check(f,**w)

    def test_pending_original_identity_and_failure_type(self):
        import json
        from collections import Counter
        root = dict(before="b",response="raw",sequence=3,dispatch="d",decision="hash",stage="event_fit",
                    status="T",failure=dict(owner="event_fit",reason="required_cognition_deadline",limit_seconds=2,elapsed_seconds=3))
        manifest = dict(build="build",cognitive_progress=dict(open={"after":root}))
        event = dict(event_id="after",before_ref="b",response_blob="raw",sequence=3,command_ref="c")
        parent=dict(event="b",build="build",changes=dict(phase="dispatch"))
        with patch.object(validation,"read_public_file",return_value=("hash",None)), patch.object(
                validation,"public_blob",return_value=json.dumps(parent)), patch.object(validation,"checked_independent_dispatch"):
            counts = Counter()
            got = validation.checked_pending_intervention(None,manifest,root,event,{},counts)
            self.assertEqual((got["remaining"],counts),(root,dict(N=1,T=1)))
            for changed in (dict(root,status="O"),dict(root,response="later"),dict(root,failure=dict(root["failure"],elapsed_seconds=1))):
                with self.assertRaises(ValueError):
                    validation.checked_pending_intervention(None,manifest,changed,event,{},counts)

    def test_observer_failure_is_scoped_to_its_original_inputs(self):
        from tests.bench import v14_program_process as program, v14_computation_process as computation
        from tests.bench import v14_construction_process as construction
        def partial(ids):
            return {k:(False,{}) for k in ids}
        with patch.object(program,"observe",side_effect=ValueError("changed original binding")), patch.object(
                computation,"observe",return_value=partial(computation.IDS)), patch.object(
                construction,"observe",return_value=partial(construction.IDS)):
            results=acceptance.observe_second_stage(None,{})
        self.assertEqual(results["P36"][0],"FAIL")
        self.assertEqual(results["P37"][0],"NOT_RUN")
        self.assertIs(results["P31"][0],False)
