import unittest
from copy import deepcopy

from tests.bench.v19_guard_work import inventory


class GuardWork(unittest.TestCase):
    def setUp(self):
        self.part = dict(branches=2, postponed=8, restored=0, restore_ns=0,
                         definition_reads=4, definition_ns=7)
        schedule = dict(raw=40, attempted=40, probes=3, physical=2, preparation_ns=11)
        demand = dict(channel="count-" + "a"*64, scope=dict(meter="b"*64, absent=True),
                      terms=2, hypotheses=3, forms=5, guards=4, separated=2, representative=None,
                      deferred=[], forecast=schedule, generation_ns=23, partition=self.part)
        group = dict(version="mechanism-" + "c"*64, attempted=40, active=16, dormant=24,
                     withdrawn=0, protected=0, aliases=12, programs=2, demand=demand)
        self.vote = dict(action=[1, -1, -1], total=16, attempts=[group], projection=dict(aliases=12, programs=2),
                         meter_activation=dict(version=3, before_filter=40, dormant=24, protected=0))
        self.votes = [self.vote, dict(action=[2, -1, -1], total=0, attempts=[])]
        self.decision = dict(action=dict(id=2), scalar_work=dict(competition=self.votes),
                             count_guard_plan_version=1, count_partition_version=1)

    def test_skip_dormant_positions_only_once(self):
        costs = inventory(self.decision)["costs"]
        self.assertEqual((costs["skipped_grid_positions"], costs["delayed_live"]), (20, 8))
        self.assertEqual((costs["other_anchors"], costs["absent_built"]), (8, 8))
        self.assertEqual((costs["definition_only"], costs["no_definition"], costs["covered_ns"]), (4, 4, 41))
        self.part.pop("definition_reads")
        self.part.pop("definition_ns")
        costs = inventory(self.decision)["costs"]
        self.assertEqual((costs["definition_work_unknown"], costs["no_definition"]), (8, 0))

    def test_restored_definition_is_not_a_saving(self):
        self.decision["action"]["id"] = 1
        with self.assertRaisesRegex(ValueError, "Selected identities"):
            inventory(self.decision)
        self.part.update(restored=8, restore_ns=3)
        costs = inventory(self.decision)["costs"]
        self.assertEqual((costs["unbuilt"], costs["definition_only"], costs["covered_ns"]), (0, 0, 44))
        self.assertEqual((costs["selected_absent"], costs["other_restored"]), (16, 0))
        self.decision["action"]["id"] = 2
        costs = inventory(self.decision)["costs"]
        self.assertEqual((costs["other_anchors"], costs["other_restored"]), (8, 8))

    def test_logical_workload_preserves_multiplicity_and_action(self):
        def signature():
            return inventory(self.decision)["workload_sha256"]

        old = signature()
        empty = self.votes[1]
        self.votes.append(dict(empty, action=[5, -1, -1]))
        self.assertNotEqual(signature(), old)
        self.votes.pop()
        self.votes.reverse()
        self.assertEqual(signature(), old)
        self.vote["action"][0] = 3
        self.assertNotEqual(signature(), old)
        self.vote["action"][0] = 1
        self.vote["attempts"][0]["demand"]["partition"] = None
        self.assertEqual(signature(), old)
        other = deepcopy(self.vote)
        other["action"][0] = 4
        self.votes.append(other)
        self.assertNotEqual(signature(), old)
