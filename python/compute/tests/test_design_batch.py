"""End-to-end posterior projections versus independent one-design evaluations."""
import json
from pathlib import Path
import subprocess
import sys
import tomllib
import unittest
from unittest.mock import patch

import numpy as np
import torch

from tddesc_compute import design_batch, posterior, worker
from tddesc_compute.circuit_adapter import Mixture, QUERY_WIDTH, QueryMass, stable_bytes
from tddesc_compute.service_work import measured_work


def request(indicators=False):
    torch.manual_seed(14)
    policy = tomllib.loads((Path(__file__).resolve().parents[3]/"config/circuit-posterior.toml").read_text())
    # Deliberately small constructed chain fixture only.
    policy.update(chains=2, warmup=4, min_draws=8, step_size=0.05, transitions_per_slice=16,
                  leapfrog_steps=1, max_rhat=1000., min_ess=1., max_probability_mcse=2.)
    tree = None
    if indicators:
        tree = dict(kind="product", children=[dict(kind="indicator", variable=i, value=0)
                    if i in (0, 3) else dict(kind="category", variable=i) for i in range(5)])
    model = Mixture([2, 3, 1, 2, 2], 2 if tree is None else 1, tree)
    contract = dict(version=posterior.CONTRACT, missing=posterior.MISSING, before=[0, 1, 2], receipt=[3, 4])
    common = dict(contract=contract, artifact=model.artifact(), schema_sha256="a"*64)
    data = [dict(values=[0, j, 0, 0, j % 2], event=str(j)) for j in range(3)]
    state = posterior.sample(dict(common, policy=policy, threads=1, samples=data))
    if state["status"] != "qualified":
        raise ValueError(state["status"])
    inputs = [[0, 2, 0], [1, 1, 0], [0, 2, None], [None, 1, None],
              [0, 2, 0], [0, 2, 0], [None]*3, [1, 1, 0]]
    return dict(common, posterior=state, target=[4, 3], evidence=[row+[None, None] for row in inputs],
                random_evidence=[[0, 1], [0], [], [], [1, 0], [], [], []],
                projections=[[1], dict(position=0, classes=[0, 1]), dict(classes=[0, 1, 1, 2])])


def isolated(payload):
    return [posterior.query(dict(payload, evidence=[row], random_evidence=[cols]))["rows"][0]
            for row, cols in zip(payload["evidence"], payload["random_evidence"], strict=True)]


class ProspectiveBatch(unittest.TestCase):
    def test_fixed_shapes_cover_boundaries_and_charge_each_physical_lane(self):
        def probe(inputs):
            self.assertEqual(tuple(inputs.shape), (QUERY_WIDTH, 1))
            return inputs

        for size in (1, QUERY_WIDTH-1, QUERY_WIDTH, QUERY_WIDTH+1, 2*QUERY_WIDTH+1):
            data = torch.arange(size).reshape(-1, 1)
            counts = {}
            token = measured_work.set(counts)
            try:
                output = QueryMass(probe, data)()
                constant = QueryMass(lambda: torch.tensor(3.), None)()
            finally:
                measured_work.reset(token)
            self.assertTrue(torch.equal(output, data[:, 0]))
            self.assertEqual(constant.item(), 3.)
            blocks = (size + QUERY_WIDTH - 1) // QUERY_WIDTH
            self.assertEqual(counts, dict(mass_calls=blocks+1, mass_blocks=blocks,
                                          mass_values=size+1, mass_padding=blocks*QUERY_WIDTH-size))

    def test_wide_products_keep_the_exact_frozen_distribution_and_receipt(self):
        # The batch axis changes a Torch sum's numerical path for a wide
        # product, even when the queried row, parameters and targets agree.
        for units in (1, 2):
            policy = request()["posterior"]["policy"]
            torch.manual_seed(124)
            model = Mixture([6]+[2]*27+[4], units)
            contract = dict(version=posterior.CONTRACT, missing=posterior.MISSING,
                            before=list(range(27)), receipt=[27, 28])
            common = dict(artifact=model.artifact(), contract=contract, schema_sha256="e"*64)
            samples = [dict(event=str(i), values=[i]+[None]*26+[i%2, i%4]) for i in range(6)]
            state = posterior.sample(dict(common, policy=policy, threads=1, samples=samples))
            self.assertEqual(state["status"], "qualified")
            rows = [[i]+[None]*28 for i in range(6)]
            query = dict(common, posterior=state, target=[27, 28], evidence=rows)
            sealed = stable_bytes(query)
            issued = posterior.query(query)["rows"]
            self.assertTrue(all(a["status"] == "supported" for a in issued))
            projection = [dict(classes=[0, 1]*4)]
            single = dict(query, evidence=[rows[2]], projections=projection)
            check = posterior.query(single)["rows"][0]
            projected = check.pop("projections")
            self.assertEqual(stable_bytes(check), stable_bytes(issued[2]))
            for limit in (1, 1 << 20):
                order = [5, 2, 4, 3, 2, 0, 1]
                with patch.object(design_batch, "MASS_CELLS", limit):
                    mixed = posterior.query(dict(query, projections=projection,
                                                evidence=[rows[i] for i in order]))["rows"]
                self.assertEqual(mixed[1]["projections"], projected)
                for row, i in zip(mixed, order, strict=True):
                    row.pop("projections")
                    self.assertEqual(stable_bytes(row), stable_bytes(issued[i]))
            for update in (False, True):
                receipt = dict(query, outcome_evidence=[[None, 1]]*6, predict_after_outcome=update)
                paid = posterior.query(receipt)["rows"][2]
                frozen = posterior.query(dict(receipt, outcome_evidence=[[None, 1]], evidence=[rows[2]]))
                self.assertEqual(stable_bytes(paid), stable_bytes(frozen["rows"][0]))
                self.assertIn("receipt_prediction" if update else "event_probability", paid)
            self.assertEqual(stable_bytes(query), sealed)

    def test_fresh_query_process_reapplies_the_checkpoint_thread_count(self):
        query = request()
        encoded = stable_bytes(query)
        expected = stable_bytes(posterior.query(query))
        original = torch.get_num_threads()
        try:
            # Sampling and design queries can belong to different workers.
            torch.set_num_threads(2)
            self.assertEqual(stable_bytes(posterior.query(query)), expected)
            self.assertEqual(torch.get_num_threads(), 1)
            self.assertEqual(stable_bytes(query), encoded)
            with patch.object(torch, "set_num_threads", wraps=torch.set_num_threads) as change:
                self.assertEqual(stable_bytes(posterior.query(query)), expected)
                change.assert_not_called()
        finally:
            torch.set_num_threads(original)

    def test_invalid_query_threads_are_not_forwarded_to_the_runtime(self):
        query = request()
        with patch.object(torch, "set_num_threads") as change:
            for bad in (True, 0, -1, 1.0, "1", None):
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "posterior thread count"):
                    posterior.query(dict(query, posterior=dict(query["posterior"], threads=bad)))
            change.assert_not_called()

    def test_every_draw_and_projection_with_rebinding(self):
        for indicators in (False, True):
            query = request(indicators)
            original = stable_bytes(query)
            expected = isolated(query)
            for limit in (1, 1 << 20):
                counts = {}
                token = measured_work.set(counts)
                try:
                    with patch.object(design_batch, "MASS_CELLS", limit):
                        answers = posterior.query(query)["rows"]
                finally:
                    measured_work.reset(token)
                self.assertEqual(stable_bytes(answers), stable_bytes(expected))
                self.assertEqual(stable_bytes(query), original)
                self.assertEqual(counts["distinct_designs"], 7)
                self.assertEqual(counts["batch_groups"], 7 if limit == 1 else 1)
                self.assertEqual(counts["requested_outcomes"], 4*8*24)
                self.assertLessEqual(counts["evaluated_masses"], counts["design_bindings"])
                self.assertLess(counts["draw_updates"], counts["requested_draws"])
                if indicators:
                    self.assertEqual(answers[1]["status"], "excluded_by_evidence")
                    self.assertEqual(answers[-1]["status"], "out_of_domain")
                self.assertIsNot(answers[0], answers[4])
                answers[0]["status"] = "changed"
                self.assertEqual(answers[4], expected[4])

    def test_unfolded_predictions_conditioning_and_projection_match_exactly(self):
        for indicators in (False, True):
            batch = request(indicators)
            single = dict(batch, evidence=batch["evidence"][:1], random_evidence=[[0, 1]])
            observed = dict(batch, projections=[], outcome_evidence=[
                [0, None], [None, 1], {"disjoint": [[0, 1], [1, None]]}, [0, 1]]*2)
            for query in (batch, single, observed, dict(observed, predict_after_outcome=True)):
                before = stable_bytes(query)
                with patch.object(posterior.CircuitTarget, "prepare_coordinates", lambda model: None):
                    expected = posterior.query(query)
                actual = posterior.query(query)
                self.assertEqual(stable_bytes(actual), stable_bytes(expected))
                self.assertEqual(stable_bytes(query), before)

    def test_use_only_admissible_columns_at_the_exact_matrix_limit(self):
        query = request(indicators=True)
        query.update(evidence=[[0, j, 0, None, None] for j in range(3)], random_evidence=[[]]*3)
        expected = stable_bytes(isolated(query))
        # Four declared outcomes, two supported cells and the bound input.
        # Twenty-four draws times nine physical columns fit exactly.
        original = design_batch.Marginals.run
        for limit, sizes in ((216, [216]), (215, [144, 72]), (72, [72]*3), (1, [72]*3)):
            counts = {}
            allocated = []

            def measured(image, target, draws, work):
                values = original(image, target, draws, work)
                allocated.append(values.size)
                return values

            token = measured_work.set(counts)
            try:
                with patch.object(design_batch, "MASS_CELLS", limit), patch.object(
                        design_batch.Marginals, "run", measured):
                    result = posterior.query(query)["rows"]
            finally:
                measured_work.reset(token)
            self.assertEqual(stable_bytes(result), expected)
            self.assertEqual(allocated, sizes)
            self.assertEqual(counts["batch_groups"], len(sizes))
            self.assertEqual(counts["draw_updates"], 24*len(sizes))
            self.assertEqual(counts["requested_outcomes"], 24*4*3)
            self.assertEqual(counts["evaluated_masses"], 216)
            self.assertEqual(counts["design_bindings"], 216)

    def test_unit_axes_share_columns_only_after_support_checks(self):
        query = request(indicators=True)
        query.update(evidence=[[0, 1, unit, None, None] for unit in (None, 0)], random_evidence=[[], []])
        expected = stable_bytes(isolated(query))
        counts = {}
        token = measured_work.set(counts)
        try:
            with patch.object(design_batch, "MASS_CELLS", 72):
                result = posterior.query(query)["rows"]
        finally:
            measured_work.reset(token)
        self.assertEqual(stable_bytes(result), expected)
        self.assertEqual(counts["distinct_designs"], 2)
        self.assertEqual(counts["batch_groups"], 1)
        self.assertEqual(counts["design_bindings"], 144)
        self.assertEqual(counts["evaluated_masses"], 72)
        self.assertIsNot(result[0], result[1])

    def test_invalid_evidence_before_projection(self):
        q = request()
        for delta in (dict(target=[0]), dict(schema_sha256="0"*64), dict(random_evidence=[[]]),
                      dict(outcome_evidence=[None]), dict(random_evidence=[[0, 0]]*8),
                      dict(evidence=[[1, 1, 0, 1, None]]*8), dict(evidence=[[1, False, 0, None, None]]*8)):
            with self.assertRaises(ValueError):
                posterior.query(dict(q, **delta))

    def test_native_transport_keeps_stats_outside_the_prediction(self):
        payload = request()
        body = dict(protocol=worker.PROTOCOL, request_id=3, snapshot="test", operation="query_circuit",
                    backend_pin=worker.backend_pin(), input_digest=worker.digest(payload), payload=payload,
                    config_digest="a"*64, evidence_cutoff="test")
        wire = subprocess.run([sys.executable, "-I", "-B", str(Path(worker.__file__).with_name("launch.py"))],
                              text=True, input=json.dumps(body)+"\n", capture_output=True, check=True)
        out = json.loads(wire.stdout)
        self.assertGreater(out.pop("service_ns"), 0)
        measured = out.pop("service_work")
        self.assertEqual(measured["draws"], 24)
        self.assertEqual(measured["draw_updates"], 24)
        self.assertEqual(measured["designs"], len(payload["evidence"]))
        self.assertEqual(out, worker.handle(body))

    def test_initial_positive_sequence_matches_full_diagnostics(self):
        rng = np.random.default_rng(99)
        for n in (4, 7, 12, 33, 64):
            for x in (rng.normal(size=(4, n, 3)), np.ones((4, n, 3)), np.cumsum(rng.normal(size=(4, n, 3)), axis=1)):
                actual = posterior.chain_diagnostics(x)
                # Force every lag, including those eliminated by the positive sequence.
                class Alive(np.ndarray):
                    def any(self, *args, **kwargs):
                        return True
                original = np.ones_like

                def full(values, *args, **kwargs):
                    arr = original(values, *args, **kwargs)
                    return arr.view(Alive) if kwargs.get("dtype") is bool else arr

                with patch.object(np, "ones_like", side_effect=full):
                    reference = posterior.chain_diagnostics(x)
                self.assertEqual(actual, reference)
