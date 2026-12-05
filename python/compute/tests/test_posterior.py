"""Statistical and lifecycle contracts on constructed finite-domain circuits."""

import itertools
import json
import math
from pathlib import Path
import tomllib
import unittest

import numpy as np
import torch

from tddesc_compute import posterior, worker
from tddesc_compute.circuit_adapter import Mixture


class JointReceiptPosterior(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[3] / "config/circuit-posterior.toml"
        self.policy = tomllib.loads(path.read_text())
        self.contract = {"version":posterior.CONTRACT,"missing":posterior.MISSING,"before":[0],"receipt":[1,2]}
        self.artifact = Mixture([2,2,2],2).artifact()
        self.samples = [
            {"event":"joint","values":[0,0,1]},
            {"event":"one-missing","values":[1,None,0]},
            {"event":"missing-before","values":[None,1,None]},
            {"event":"no-outcomes","values":[0,None,None]},
        ]
        self.payload = {"artifact":self.artifact,"samples":self.samples,"contract":self.contract,
                        "schema_sha256":"a"*64,"threads":1,"policy":self.policy}
        torch.set_num_threads(1)

    def test_parameter_update_reuses_the_same_weighted_log_likelihood(self):
        likelihood=np.tile(np.array([[-1000.0,-math.inf],[-1001.0,-math.inf]]),(16,1))
        weights=np.tile([0.25,0.75],16)/16
        weight_logs=np.log(weights)
        mass=np.logaddexp.reduce(likelihood+weight_logs[:,None],axis=0)
        update,impossible=posterior.conditional_parameter_updates(likelihood,mass,weight_logs,(4,8,2),self.policy)
        self.assertIsNotNone(update)
        self.assertAlmostEqual(update["expected_log_probability"],-1000.75)
        self.assertAlmostEqual(update["kl"],math.log(0.25+0.75*math.exp(-1))+0.75)
        self.assertEqual(update["draws"],32)
        self.assertGreaterEqual(update["mcse_nats"],0)
        self.assertEqual(update["diagnostic_status"],"qualified")
        self.assertIsNone(impossible)
        low_ess=posterior.conditional_parameter_updates(
            likelihood,mass,weight_logs,(4,8,2),{**self.policy,"min_ess":33})[0]
        self.assertEqual(low_ess["diagnostic_status"],"unqualified")
        self.assertEqual(low_ess["kl"],update["kl"])

    def test_predictive_update_reweights_draws_without_reusing_the_receipt_as_input(self):
        distribution = np.tile([[0.8,0.2],[0.2,0.8]], (32,1))
        base = {"status":"supported", "posterior":"fixture", "log_evidence":-0.3}
        prior_weights = np.log(np.tile([0.25,0.75],32)/32)
        update = posterior.receipt_conditioned_prediction(
            base, np.log(distribution), prior_weights, [0], (4,16,2), self.policy)
        self.assertAlmostEqual(update["event_probability"],0.35)
        result = update["receipt_prediction"]
        self.assertEqual(result["status"],"supported")
        self.assertAlmostEqual(math.exp(result["log_probabilities"][0]), (4*0.8+3*0.2)/7)
        self.assertAlmostEqual(math.exp(result["log_probabilities"][1]), (4*0.2+3*0.8)/7)
        self.assertEqual(result["draws"],64)
        weak = posterior.receipt_conditioned_prediction(
            base, np.log(distribution), prior_weights, [0], (4,16,2), {**self.policy,"min_ess":64})
        self.assertEqual(weak["receipt_prediction"]["status"],"unknown")
        self.assertIsNone(weak["receipt_prediction"]["log_probabilities"])

    def test_training_masks_and_subset_share_one_target(self):
        target = posterior.CircuitTarget(self.artifact,self.samples,self.contract,self.policy["prior_scale"])
        self.assertEqual(target.sample_events,[r["event"] for r in self.samples])
        self.assertEqual(target.observed_events,["joint","one-missing","missing-before"])
        self.assertEqual(target.designs,[[0,None,None],[1,None,None],[None,None,None]])
        position = torch.linspace(-1,1,target.dimension,dtype=torch.float64)
        target.set_position(position)
        domain = list(itertools.product(range(2),repeat=3))
        probs = target.model.mass(domain).detach().tolist()

        def mass(mask):
            return sum(p for row,p in zip(domain,probs,strict=True)
                       if all(v is None or v==x for v,x in zip(mask,row,strict=True)))

        for row,base,observed in zip(target.data,target.designs,target.diagnostic_prediction(),strict=True):
            self.assertAlmostEqual(observed,mass(row)/mass(base),places=11)
        leaky_base = [0,None,1]
        self.assertGreater(abs(mass(target.data[0])/mass(leaky_base)-target.diagnostic_prediction()[0]),0.01)
        self.assertAlmostEqual(mass([None]*3),1,places=11)

        # A fixed circuit isolates the public partition and query contract from diagnostics.
        tree = {"kind":"product","children":[{"kind":"indicator","variable":i,"value":value}
                                             for i,value in enumerate([0,0,1])]}
        artifact = Mixture([2,2,2],1,tree).artifact()
        payload = {**self.payload,"artifact":artifact,"samples":self.samples[:1]}
        saved = posterior.sample(payload)
        self.assertEqual((saved["status"],saved["reason"]),("qualified","no_free_coordinates"))
        query = {"artifact":artifact,"posterior":saved,"contract":self.contract,"schema_sha256":"a"*64,
                 "evidence":[[0,None,None]],"target":[1,2]}
        row = worker.dispatch("query_circuit",query)["rows"][0]
        self.assertEqual(row["probabilities"],[0,1,0,0])
        events = {**query,"evidence":[[0,None,None]]*2,
                  "outcome_evidence":[[None,1],[1,None]],"random_evidence":[[],[0]]}
        admitted, impossible = worker.dispatch("query_circuit",events)["rows"]
        self.assertEqual((admitted["event_probability"],admitted["event_log_probability"],admitted["event_supported"]),
                         (1.0,0.0,True))
        self.assertEqual((impossible["event_probability"],impossible["event_log_probability"],impossible["event_supported"]),
                         (0.0,None,False))
        self.assertNotIn("probabilities",admitted)
        repeated, excluded = worker.dispatch("query_circuit",{**events,"predict_after_outcome":True})["rows"]
        self.assertEqual(repeated["receipt_prediction"],
                         {"status":"supported", "draws":0, "log_probabilities":[None,0.0,None,None]})
        self.assertEqual(excluded["receipt_prediction"],{"status":"structural_zero"})
        with self.assertRaisesRegex(ValueError,"explicitly observed receipt"):
            worker.dispatch("query_circuit",{**query,"predict_after_outcome":True})
        with self.assertRaisesRegex(ValueError,"target order"):
            worker.dispatch("query_circuit",{**query,"outcome_evidence":[[0]]})
        relations = [{"disjoint":[[None,1],[1,0]]}, {"disjoint":[]}]
        admitted, empty = worker.dispatch("query_circuit",{
            **query,"evidence":[[0,None,None]]*2,"outcome_evidence":relations})["rows"]
        self.assertEqual((admitted["event_probability"],admitted["event_supported"]), (1.0,True))
        self.assertEqual((empty["event_probability"],empty["event_supported"]), (0.0,False))
        with self.assertRaisesRegex(ValueError,"overlap"):
            worker.dispatch("query_circuit",{**query,"outcome_evidence":[{"disjoint":[[None,1],[1,None]]}]})
        subset = worker.dispatch("query_circuit",{**query,"target":[2]})["rows"][0]
        self.assertEqual((subset["posterior"],subset["probabilities"]),(saved["target"],[0,1]))
        projected = worker.dispatch("query_circuit",{**query,"projections":[[0],[]]})["rows"][0]
        self.assertEqual(projected["projections"],[
            {"positions":[0],"parameter_information":0,"status":"supported"},
            {"positions":[],"parameter_information":0,"status":"supported"}])
        partition={"classes":[0,1,1,0]}
        projected = worker.dispatch("query_circuit",{**query,"projections":[partition]})["rows"][0]
        self.assertEqual(projected["projections"],[
            {"partition":partition,"parameter_information":0,"status":"supported"}])
        with self.assertRaisesRegex(ValueError,"positions in the frozen output"):
            worker.dispatch("query_circuit",{**query,"projections":[[1,0]]})
        with self.assertRaisesRegex(ValueError,"complete output distribution"):
            worker.dispatch("query_circuit",{**events,"projections":[[0]]})
        with self.assertRaisesRegex(ValueError,"Receipt variables"):
            worker.dispatch("query_circuit",{**query,"target":[1],"evidence":[[0,None,1]]})
        with self.assertRaisesRegex(ValueError,"receipt variables"):
            worker.dispatch("query_circuit",{**query,"target":[0],"evidence":[]})
        with self.assertRaisesRegex(ValueError,"phase contract"):
            worker.dispatch("query_circuit",{**query,"schema_sha256":"b"*64})

    def test_projection_loses_only_parameter_difference_inside_its_fibres(self):
        draws=np.asarray([[[0.5,0,0.5,0],[0,0.5,0,0.5]]*32]*2)
        weights=np.full(128,1/128)
        projections=[[],[0],[1],[0,1]]
        axes=posterior.projection_axes(projections,2)
        policy={**self.policy,"max_rhat":2,"min_ess":1,"max_probability_mcse":1}
        result=posterior.projected_parameter_information(draws,[2,2],projections,axes,weights,policy)
        for row,expected in zip(result,[0,0,math.log(2),math.log(2)],strict=True):
            self.assertEqual(row["status"],"supported")
            self.assertAlmostEqual(row["parameter_information"],expected)
        quotient={"position":0,"classes":[0,0,1,1]}
        axes=posterior.projection_axes([quotient],1,[4])
        projected,=posterior.projected_parameter_information(draws,[4],[quotient],axes,weights,policy)
        self.assertEqual(projected,{"quotient":quotient,"parameter_information":0.0,"status":"supported"})
        with self.assertRaisesRegex(ValueError,"one class per value"):
            posterior.projection_axes([{"position":0,"classes":[0,0,8,8]}],1,[4])
        parity={"classes":[0,1,1,0]}
        draws=np.asarray([[[0.5,0,0,0.5],[0,0.5,0.5,0]]*32]*2)
        axes=posterior.projection_axes([parity,[0],[1]],2,[2,2])
        result=posterior.projected_parameter_information(draws,[2,2],[parity,[0],[1]],axes,weights,policy)
        self.assertEqual(result[0]["partition"],parity)
        for row,expected in zip(result,[math.log(2),0,0],strict=True):
            self.assertEqual(row["status"],"supported")
            self.assertAlmostEqual(row["parameter_information"],expected)
        with self.assertRaisesRegex(ValueError,"one class per assignment"):
            posterior.projection_axes([{"classes":[0,2,2,0]}],2,[2,2])

    def test_successive_response_projections_keep_effects_out_of_the_parameter_measure(self):
        response=np.array([[0.30,0.20,0.40,0.10],[0.10,0.40,0.15,0.35]])
        effect=np.array([[0.80,0.20],[0.30,0.70]])
        joint=(response[:,:,None]*effect[:,None,:]).reshape(2,8)
        draws=np.asarray([list(joint)*32]*2)
        weights=np.full(128,1/128)
        mappings=[dict(position=0,classes=classes) for classes in ([0,0,1,1],[0,1,2,2],[0,0,1,2],[0,1,2,3])]
        query=[*mappings,[0,1]]
        axes=posterior.projection_axes(query,2,[4,2])
        policy={**self.policy,"max_rhat":2,"min_ess":1,"max_probability_mcse":1}
        rows=posterior.projected_parameter_information(draws,[4,2],query,axes,weights,policy)
        def information(values):
            return float(np.mean(np.sum(values*np.log(values / values.mean(axis=0)),axis=1)))
        expected=[information(np.column_stack([response[:,np.array(m["classes"])==c].sum(axis=1)
                    for c in range(max(m["classes"])+1)])) for m in mappings]
        for row,value in zip(rows,[*expected,information(joint)],strict=True):
            self.assertEqual(row["status"],"supported")
            self.assertAlmostEqual(row["parameter_information"],value)
        self.assertGreater(expected[3],max(expected[1],expected[2]))
        self.assertGreater(rows[-1]["parameter_information"],expected[3])

    def test_same_generation_resume_and_target_change(self):
        policy = {**self.policy,"chains":2,"warmup":3,"min_draws":8,"transitions_per_slice":3}
        payload = {**self.payload,"policy":policy}
        first = posterior.sample(payload)
        self.assertEqual((first["status"],first["generation"]),("continuation_required",0))
        self.assertEqual([c["completed"] for c in first["chains"]],[3,3])
        resumed = posterior.sample({**payload,"resume":json.loads(json.dumps(first))})
        self.assertEqual((resumed["status"],resumed["generation"]),("continuation_required",0))
        self.assertEqual([c["completed"] for c in resumed["chains"]],[6,6])
        whole = posterior.sample({**payload,"policy":{**policy,"transitions_per_slice":6}})
        self.assertEqual((resumed["target"],resumed["chains"]),(whole["target"],whole["chains"]))
        different_contract = {**self.contract,"before":[0,1],"receipt":[2]}
        self.assertNotEqual(first["target"],posterior.target_identity({**payload,"contract":different_contract}))
        for change in ({"contract":different_contract},{"schema_sha256":"b"*64}):
            with self.assertRaisesRegex(ValueError,"target, phase"):
                posterior.sample({**payload,**change,"resume":first})
        spoiled = json.loads(json.dumps(first))
        spoiled["chains"][0]["rng"] = [1]
        with self.assertRaisesRegex(ValueError,"generator checkpoint"):
            posterior.sample({**payload,"resume":spoiled})

    def test_retained_divergence_archives_without_reusing_draws(self):
        policy = {**self.policy,"chains":2,"warmup":1,"min_draws":4,"transitions_per_slice":8,
                  "step_size":100000.0,"max_energy_error":1e-8,"max_adaptation_generations":2}
        payload = {**self.payload,"policy":policy}
        first = posterior.sample(payload)
        self.assertEqual((first["status"],first["generation"]),("readaptation_required",0))
        self.assertEqual(first["failure"]["phase"],"retained")
        self.assertEqual(first["chains"][0]["divergences"],1)
        second = posterior.sample({**payload,"resume":json.loads(json.dumps(first))})
        self.assertEqual((second["status"],second["generation"]),("diagnostic_unresolved",1))
        self.assertEqual(second["reason"],"adaptation_generations_exhausted")
        self.assertEqual(second["target"],first["target"])
        self.assertEqual(second["history"],[{k:first[k] for k in ("generation","strategy","failure","chains")}])
        self.assertLess(second["strategy"]["initial_step_size"],first["strategy"]["initial_step_size"])
        self.assertNotEqual(second["chains"][0]["rng"],first["chains"][0]["rng"])
        self.assertEqual(posterior.sample({**payload,"resume":second}),second)
        self.assertTrue(math.isfinite(second["chains"][0]["step_size"]))


if __name__ == "__main__":
    unittest.main()
