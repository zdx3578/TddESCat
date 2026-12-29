"""The comparison is the command actually selected with and without this proposal."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_dispatch_probes import partition, receipts, branch_key


def case(*, direct=True, changed=True):
    selected, other = [6, 1, 2], [6, 1, 3] if changed else [6, 1, 2]
    return dict(game="g", step=10, command="c", prefix="p", decision="d", receipt="r",
                selected=selected, without=other, proposed=selected if direct else [6, 2, 4], direct=direct and changed,
                changed=changed, contract="seal", plan="a")


class Partition(TestCase):
    def test_freeze_every_changed_command_even_when_the_proposal_lost(self):
        original = case(direct=False)
        wires = {branch_key("g", "p", original["without"]): ("old", "sha", {"sha256": "body"})}
        frozen = partition([original], wires)
        self.assertEqual(len(frozen), 2)
        self.assertEqual([r["action"] for r in frozen], [original["selected"], original["without"]])
        self.assertIsNone(frozen[0]["prior"])
        self.assertEqual(frozen[1]["prior"]["sha256"], "body")
        self.assertNotIn(original["proposed"], [r["action"] for r in frozen])
        self.assertEqual(partition([case(changed=False)], {}), [])

    def test_no_repeated_claim_no_rebound_to_other_coordinate_or_other_game(self):
        source = case()
        self.assertRaises(ValueError, partition, [source, deepcopy(source)], {})
        self.assertRaises(ValueError, partition, [dict(source, changed=False)], {})
        self.assertRaises(ValueError, partition, [dict(source, direct=True, proposed=[6, 4, 5])], {})
        all_wires = {branch_key(g, p, c): ("old", "sha", {"sha256": "body"})
                     for g, p, c in [("g", "p", [6, 2, 1]), ("g2", "p", [6, 1, 2]), ("g", "p2", [6, 1, 2])]}
        self.assertTrue(all(not r["prior"] for r in partition([source], all_wires)))

    def test_same_card_cannot_pay_two_commands_or_another_case(self):
        a = dict(guid="q", card="x", verified=1, status="aligned")
        known = set()
        receipts(known, a, 1)
        self.assertRaises(ValueError, receipts, known, dict(a, guid="another"), 1)
        self.assertRaises(ValueError, receipts, known, dict(a, card="another"), 1)
        self.assertRaises(ValueError, receipts, set(), dict(a, verified=0), 1)
        receipts(set(), dict(a, verified=0, status="divergent", first=0), 1)
