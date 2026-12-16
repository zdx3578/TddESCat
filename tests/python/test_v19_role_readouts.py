"""A local movement read must stay bound to an ordinary public question."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v14_role_binding import checked_role_requests, next_role_readout, role_state


class RoleReadouts(unittest.TestCase):
    def setUp(self):
        self.frame = [[1, 0, 1, 0, 1, 0]]
        self.origins = [[0, 0], [2, 0], [4, 0]]
        self.premise = dict(template=[[0, 0, 1]], delta=[1, 0], entry_colors=[0], action={"id": 1},
                            cases=[dict(origin=o, forecast="unread") for o in self.origins])
        self.scope = semantic_digest(self.premise)

    def next_read(self, trials=()):
        return next_role_readout(self.premise, self.scope, trials, role_state(trials, self.origins), self.frame)

    def test_minimax_and_frozen_consumer(self):
        witness, r = self.next_read()
        m = r["material"]
        self.assertEqual((m["guaranteed"], m["worst"], m["unresolved_pairs"]), (1, 2, 1))
        self.assertEqual(m["locations"], [[0, 0]])
        c = dict(question="q", role_binding_probe=dict(scope=self.scope, residual=r))
        record = dict(kind="role_readout", scope=self.scope, premise=self.premise, witness=witness, reads=[],
                      service=dict(stage="offered", consumers=["q"], served=[]))
        d = dict(discovery_obligations=[record], role_readout_scopes=[self.scope])
        checked_role_requests(d, {}, [c], self.frame, True)
        bad = deepcopy(c)
        bad["role_binding_probe"]["residual"]["material"]["worst"] = 1
        for decision, offers in ((d, [bad]), (d, []), (dict(d, discovery_obligations=[]), []),
                                 (dict(d, task_arbitration={"served": ["q"]}), [c])):
            with self.assertRaises(ValueError):
                checked_role_requests(decision, {}, offers, self.frame, True)

    def test_single_origin_and_history_preparation(self):
        trials = [dict(group="g", possible=[[0, 0]], event="a", status="ambiguous", point=[0, 0])]
        _, r = self.next_read(trials)
        self.assertEqual(r["material"]["locations"], [[1, 0]])
        self.assertTrue(r["material"]["stationary"])
        trials.append(dict(trials[0], event="b", point=[1, 0]))
        w, r = self.next_read(trials)
        self.assertIsNone(r)
        self.assertEqual(w["reason"], "readouts_exhausted")
        row = dict(kind="role_readout", scope=self.scope, premise=self.premise, witness=w, reads=["a", "b"],
                   service=dict(stage="preparation_scheduled", consumers=["h"], served=["h"]))
        arb = dict(candidates=[dict(question="h", reason="test_conditional_history", action={"id": 1})],
                   served=["h"])
        d = dict(discovery_obligations=[row], task_arbitration=arb, role_readout_scopes=[self.scope])
        checked_role_requests(d, {self.scope: trials}, [], self.frame, True)
        arb["candidates"][0]["action"] = {"id": 2}
        with self.assertRaises(ValueError):
            checked_role_requests(d, {self.scope: trials}, [], self.frame, True)

    def test_joint_mapping_and_boundaries(self):
        self.premise.update(joint=dict(cohorts=[dict(template=self.premise["template"])],
                                       ports=[dict(cohort=1, offset=[i, 0], delta=[1, 0]) for i in (0, 2)]))
        self.assertEqual(self.next_read()[0]["reason"], "outside_frame")
        self.origins.pop()
        self.assertEqual(self.next_read()[1]["material"]["answers"], [[True], [False]])
        self.premise["joint"]["ports"][1]["offset"] = [0, 0]
        self.assertEqual(self.next_read()[0]["reason"], "incompatible_binding")

    def test_empty_independent_evidence_is_never_a_proof(self):
        trial = dict(group="g", possible=[[0, 0]], status="distinguished")
        state = role_state([trial, dict(trial, residual_version=2)], self.origins)
        self.assertEqual(state["status"], "ambiguous")
        self.assertFalse(state["distinct_groups"])
