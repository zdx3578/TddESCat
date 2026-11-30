import copy
import itertools
import math
import unittest

from tddesc_compute.circuit_adapter import query_model, train
from tddesc_compute.history_adapter import learn_history


def entry(kind, **kwargs):
    return dict(kind=kind, **kwargs)


class StateLearning(unittest.TestCase):
    def test_joint_query_xor_and_optimizer_dependencies(self):
        indicators = []
        for x, y in itertools.product(range(2), repeat=2):
            indicators.append(entry("product", children=[
                entry("indicator", variable=0, value=x),
                entry("indicator", variable=1, value=y),
                entry("category", variable=2),
            ]))
        examples = [
            {"event": str(i), "values": [x, y, x ^ y]}
            for i, (x, y) in enumerate(list(itertools.product(range(2), repeat=2)) * 4)
        ]
        payload = dict(dimensions=[2, 2, 2], units=1, steps=96, schema_sha256="a" * 64,
                       samples=examples + [examples[0]], structure=entry("sum", children=indicators))
        result = train(payload)
        self.assertEqual(result["sample_count"], 16)
        rows = query_model(dict(artifact=result["artifact"], target=2, evidence=[[0, 0, None], [1, 0, None]]))["rows"]
        self.assertGreater(rows[0]["probabilities"][0], 0.95)
        self.assertGreater(rows[1]["probabilities"][1], 0.95)
        joint = query_model(dict(artifact=result["artifact"], target=[1, 2], evidence=[[1, None, None]]))["rows"][0]
        self.assertAlmostEqual(sum(joint["probabilities"]), 1, places=5)
        self.assertGreater(sum(joint["probabilities"][1:3]), 0.95)
        with self.assertRaisesRegex(ValueError, "changed encoding"):
            train({**payload, "resume": result, "schema_sha256": "b" * 64})
        bad = dict(result["artifact"], format="preview")
        with self.assertRaisesRegex(ValueError, "Unknown circuit"):
            query_model(dict(artifact=bad, target=2, evidence=[[0, 0, None]]))

    def test_singleton_scalar_and_scope_validation(self):
        for dims, values in (([], []), ([1], [0])):
            p = dict(dimensions=dims, samples=[{"event": "only", "values": values}], units=1, steps=1)
            model = train(p)
            self.assertEqual(model["normalization"], 1)
        bad = entry("product", children=[entry("category", variable=0), entry("category", variable=0)])
        with self.assertRaisesRegex(ValueError, "partition"):
            train(dict(dimensions=[2], samples=[{"event": "e", "values": [1]}], units=1, steps=1, structure=bad))
        tree = entry("indicator", variable=0, value=0)
        fitted = train(dict(dimensions=[2], samples=[{"event": "e", "values": [0]}], units=1, steps=1, structure=tree))
        self.assertEqual(query_model(dict(artifact=fitted["artifact"], evidence=[[None]], target=0))["rows"][0]["probabilities"], [1, 0])

        corrupted = copy.deepcopy(fitted["artifact"])
        key = next(k for k in corrupted["parameters"] if k.endswith("._ptensor"))
        corrupted["parameters"][key] = [[[0, 1]]]
        with self.assertRaisesRegex(ValueError, "fixed structural buffer"):
            query_model(dict(artifact=corrupted, evidence=[[None]], target=0))
        bad = train(dict(dimensions=[2], samples=[{"event": "other", "values": [1]}], units=1, steps=1, structure=tree))
        self.assertEqual((bad["status"], bad["read_events"]), ("conflict", ["other"]))

    def test_controlled_spectral_and_missing_shifted_tests(self):
        def episode(idx, seq):
            return {"origin": "reset", "steps": [
                {"input": "A", "output": str(bit), "event": f"{idx}/{j}"} for j, bit in enumerate(seq)
            ]}
        sequences = list(itertools.product(range(2), repeat=3))
        data = [episode(i, seq) for i, seq in enumerate(sequences + sequences[:2])]
        reply = learn_history({"episodes": data})
        self.assertEqual(reply["status"], "conflict")
        psr = reply["spectral_research"]
        self.assertEqual(psr["status"], "validated_observed_tests")
        self.assertEqual(psr["rank"], 1)
        self.assertAlmostEqual(psr["heldout_log_loss"], math.log(2))
        self.assertTrue(set(psr["training_events"]).isdisjoint(psr["validation_events"]))
        self.assertTrue(all(abs(op["matrix"][0][0] - .5) < 1e-8 for op in psr["operators"]))
        active = set(psr["measured_basis_columns"])
        self.assertEqual({len(psr["tests"][j]["steps"]) for j in active}, {1, 2})
        deferred = psr["basis_selection"]["deferred_columns"]
        self.assertEqual({row["column"] for row in deferred}, set(range(len(psr["tests"]))) - active)
        self.assertTrue(deferred)
        self.assertTrue(all(len(psr["tests"][row["column"]]["steps"]) == 3 and
                            row["missing_root_shifts"] == ["A"] for row in deferred))
        self.assertEqual(psr["intervention_control"], "unqualified")
        reply = learn_history({"episodes": [episode(0, [0]), episode(1, [1])]})
        self.assertEqual(reply["spectral_research"]["status"], "incomplete")
        with self.assertRaisesRegex(ValueError, "Duplicate event"):
            learn_history({"episodes": [episode(0, [0]), episode(0, [0])]})


if __name__ == "__main__":
    unittest.main()
