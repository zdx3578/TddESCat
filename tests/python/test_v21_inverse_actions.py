import copy
import unittest

from scripts.v21_inverse_actions import verify_inverse, verify_purpose, verify_relation_windows


class InverseWitnesses(unittest.TestCase):
    def setUp(self):
        self.graph = dict(root=4, used=[1, 2], rows=[
            dict(id=1, state=[3, 4], distance=0, count="1", edges=[]),
            dict(id=2, state=[2, 3], distance=1, count="1", edges=[[2, 1]]),
            dict(id=3, state=[1, 4], distance=1, count="1", edges=[[1, 1]]),
            dict(id=4, state=[1, 2], distance=2, count="2", edges=[[1, 2], [2, 3]]),
        ])
        self.proof = dict(moves=[[3, 2, 1, 4], [1, 4, 3, 2]], initial=[1, 2],
                          targets=[3, 4], paths=[[1, 2], [2, 1]], inverse=self.graph)
        self.traces = [[[2, 3], [3, 4]], [[1, 4], [3, 4]]]
        self.timing = dict(role=1, site=3, best=1, count="1", at=[1, 2])

    def test_hidden_tie(self):
        self.assertEqual(verify_inverse(self.proof, self.traces), self.timing)
        # Internally consistent counts on a strict subset must still fail.
        self.proof["paths"].pop()
        self.traces.pop()
        self.graph["rows"].pop(2)
        self.graph["rows"][-1].update(count="1", edges=[[1, 2]])
        with self.assertRaises(ValueError):
            verify_inverse(self.proof, self.traces)

    def test_wrong_suffix(self):
        for name, value in [("count", "3"), ("distance", 4), ("edges", [[1, 2], [2, 2]])]:
            proof = copy.deepcopy(self.proof)
            proof["inverse"]["rows"][-1][name] = value
            with self.assertRaises(ValueError):
                verify_inverse(proof, self.traces)

    def test_independent_timing(self):
        stable = dict(role=1, site=3, best=1, earliest_count="1", at=1, state=[2, 3], remaining=1)
        purpose = dict(stable=stable, baseline=[1, 2], count="2", distance=2, unit="public_command",
                       without=[2], changed_first=True, changed_order=False)
        data = dict(actions=[[1], [2]], costs=[2, 2], supported=False, changes=[1, 0], proof=self.proof)
        answer = dict(timing=self.timing, traces=self.traces, selected=1, separated=[0, 0])
        control = dict(plan=dict(purpose=purpose), backend=dict(input=data, result=answer))
        self.assertEqual(verify_purpose(control), purpose)
        purpose["changed_first"] = False
        with self.assertRaises(ValueError):
            verify_purpose(control)

    def test_same_colour_does_not_prove_identity(self):
        import numpy as np
        from collections import Counter

        q = dict(start=[1, 2], targets=[2, 3], color=5)
        plan = dict(question=q, path=[1], moves=[[2, 3, 1]], trace=[[2, 3]],
                    purpose=dict(stable=None), sites=[[0, 0], [1, 0], [2, 0]])
        predicted = [dict(role=1, site=i, before=i == 2, after=True, scheduled=False, exchange_model=i == 2)
                     for i in (2, 3)]
        readings = [dict(role=1, site=i, observed=True, contact=i == 3, lost=False, retained=i == 2,
                         scheduled=False) for i in (2, 3)]
        control = dict(current=dict(relations=predicted))
        frame = np.array([[2, 5, 5]])
        verdict = dict(index=1, windows=[dict(status="compared", complete=True, references=True, assigned=True,
                                               relations=readings)], debate=None)
        totals = Counter()
        verify_relation_windows(plan, 1, control, verdict, [frame], totals)
        self.assertEqual(totals["exchange_predictions"], 1)
        self.assertEqual(totals["target_correct"], 2)
        readings[0]["retained"] = False
        with self.assertRaises(ValueError):
            verify_relation_windows(plan, 1, control, verdict, [frame], totals)
