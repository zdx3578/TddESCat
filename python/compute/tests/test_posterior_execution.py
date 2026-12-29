"""An independent unfolded CirKit execution must produce identical HMC states."""
from pathlib import Path
import tomllib
import unittest
from unittest.mock import patch

import torch

from tddesc_compute import posterior
from tddesc_compute.circuit_adapter import Mixture, product_structure


def request():
    dimensions = [7, 1, 4, 2, 3, 2, 2, 4, 1, 2, 3, 2]
    contract = dict(version=posterior.CONTRACT, missing=posterior.MISSING,
                    before=[0, 1, 2], receipt=list(range(3, len(dimensions))))
    samples = []
    for i in range(13):
        row = [(j+i) % size for j, size in enumerate(dimensions)]
        if i % 3 == 0:
            row[:3] = [None]*3
        if i % 4 == 0:
            row[5] = None
        samples.append(dict(event=f"r{i}", values=row))
    samples.append(dict(event="repeated", values=list(samples[0]["values"])))
    samples.append(dict(event="no-receipt", values=[0, 0, 1]+[None]*(len(dimensions)-3)))
    policy = tomllib.loads((Path(__file__).resolve().parents[3]/"config/circuit-posterior.toml").read_text())
    policy.update(chains=2, transitions_per_slice=5, warmup=2, min_draws=4)
    return dict(artifact=Mixture(dimensions, 3).artifact(), samples=samples, contract=contract,
                policy=policy, threads=1, schema_sha256="b"*64)


def target(data):
    return posterior.CircuitTarget(data["artifact"], data["samples"], data["contract"],
                                   data["policy"]["prior_scale"])


class PosteriorExecution(unittest.TestCase):
    def setUp(self):
        torch.set_num_threads(1)

    def test_permutation_marginal_masks_and_gradients(self):
        payload = request()
        original, batched = target(payload), target(payload)
        state = torch.random.get_rng_state()
        batched.prepare_sampling()
        self.assertTrue(torch.equal(state, torch.random.get_rng_state()))
        self.assertEqual(original.layout, batched.layout)
        self.assertEqual(original.dimension, batched.dimension)
        self.assertLess(len(batched.params), len(original.params))
        permute, inverse = batched.permutation
        self.assertTrue(torch.equal(permute[inverse], torch.arange(original.dimension)))
        self.assertFalse(torch.equal(permute, torch.arange(original.dimension)))
        with self.assertRaises(ValueError):
            batched.set_position(torch.zeros(original.dimension+1))
        generator = torch.Generator().manual_seed(20261229)
        for _ in range(5):
            position = torch.randn(original.dimension, generator=generator, dtype=torch.float64)
            logp, grad = original.potential(position)
            got, derivative = batched.potential(position)
            self.assertEqual(logp, got)
            self.assertTrue(torch.equal(derivative, grad))
            self.assertEqual(original.diagnostic_prediction(), batched.diagnostic_prediction())

    def test_continuation_in_both_directions_is_byte_identical(self):
        payload = request()
        move = posterior.hmc_move

        def unbatched(target, position, epsilon, policy, rng, current):
            return move(target, position, epsilon, policy, rng)

        with patch.object(posterior.CircuitTarget, "prepare_sampling", lambda self: None), \
                patch.object(posterior, "hmc_move", unbatched):
            first = posterior.sample(payload)
            second = posterior.sample(dict(payload, resume=first))
        self.assertEqual(first["status"], "continuation_required")
        self.assertEqual(second["chains"][0]["completed"], 10)
        potential = posterior.CircuitTarget.potential
        with patch.object(posterior.CircuitTarget, "potential", autospec=True, side_effect=potential) as instrument:
            folded = posterior.sample(payload)
        self.assertEqual(instrument.call_count, 2*(1+5*payload["policy"]["leapfrog_steps"]))
        self.assertEqual(posterior.stable_bytes(folded), posterior.stable_bytes(first))
        resumed = posterior.sample(dict(payload, resume=first))
        self.assertEqual(posterior.stable_bytes(resumed), posterior.stable_bytes(second))
        with patch.object(posterior.CircuitTarget, "prepare_sampling", lambda self: None):
            other = posterior.sample(dict(payload, resume=folded))
        self.assertEqual(posterior.stable_bytes(other), posterior.stable_bytes(second))

    def test_shared_parameters_and_nested_sums_keep_original_graph(self):
        payload = request()
        dimensions = payload["artifact"]["dimensions"]
        product = product_structure([dict(kind="category", variable=i) for i in range(len(dimensions))])
        shared = dict(kind="shared", id="p", child=product)
        for tree in (dict(kind="sum", children=[shared, shared]),
                     dict(kind="sum", children=[product, dict(kind="sum", children=[product, product])])):
            payload["artifact"] = Mixture(dimensions, 1, tree).artifact()
            direct, prepared = target(payload), target(payload)
            prepared.prepare_sampling()
            self.assertIsNone(prepared.permutation)
            position = torch.linspace(-1, 1, direct.dimension, dtype=torch.float64)
            expected, grad = direct.potential(position)
            actual, derivative = prepared.potential(position)
            self.assertEqual(expected, actual)
            self.assertTrue(torch.equal(grad, derivative))


if __name__ == "__main__":
    unittest.main()
