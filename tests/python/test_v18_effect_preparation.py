"""Pure finite relation and overlap checks, without a session or receipts."""

from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_effect_chain_goal


class EffectChainTest(unittest.TestCase):
    def test_common_edge_and_every_earlier_comparison(self):
        def link(i):
            return dict(condition=dict(origin=i, prepared=i+1, expected=i+2, producer=[i,0], consumer=[i+1,0],
                                       first=i, second=i+1, baseline=None), reads=[],
                        controls=[dict(origin=j, anchor=j, baseline=None) for j in range(1,i+1)])

        chain = [link(1), link(2)]
        goal = checked_effect_chain_goal(chain, [])
        self.assertEqual(goal["stage"], 0)
        self.assertEqual(goal["condition"], chain[0]["condition"])
        for edit in (dict(producer=[2,1]), dict(first=5), dict(origin=4), dict(expected=1), dict(baseline=3)):
            broken = deepcopy(chain)
            broken[-1]["condition"].update(edit)
            with self.assertRaises(ValueError):
                checked_effect_chain_goal(broken, [])
        for controls in (chain[1]["controls"][1:], chain[1]["controls"][::-1]):
            with self.assertRaises(ValueError):
                checked_effect_chain_goal([chain[0], dict(chain[1], controls=controls)], [])
