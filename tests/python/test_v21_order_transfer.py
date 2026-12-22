from copy import deepcopy
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v21_order_transfer import Sample, check_vote, minimal_keys, relation, role_inputs


class OrderTransfer(unittest.TestCase):
    def test_open_axes_and_ordered_witnesses(self):
        self.assertEqual(relation(None, None), "unknown")
        self.assertEqual(relation(("a", "b"), ("b", "a")), "incomparable")
        self.assertEqual(relation(("a",), ("a", "b")), "strictly_finer")
        self.assertEqual(relation(frozenset({1, 2}), frozenset({2})), "strictly_coarser")

    @staticmethod
    def center(color=2, pos=1, history=(), readings=None, actions=(1, 6)):
        prior = dict(frame=[[[0]*5 for _ in range(3)]], available_actions=actions)
        prior["frame"][0][1][pos] = color
        return role_inputs(prior, dict(id=6, x=pos, y=1), history, readings or {})[pos, 1]

    def test_relative_roles_and_complete_command_history(self):
        a = self.center(history=[1, 6])
        b = self.center(3, 2, history=[2, 6])
        different = self.center(3, 2, history=[6, 1])
        self.assertEqual(a.axes, b.axes)
        self.assertEqual(a.key, b.key)
        self.assertEqual(a.axes[-1], ('"same_port"', '"other_button"'))
        self.assertNotEqual(a.axes, different.axes)
        self.assertIsNone(a.axes[4])
        self.assertIsNotNone(self.center(readings={(a.key, 6): {"retained"}}).axes[4])
        with self.assertRaisesRegex(ValueError, "illegal intervention"):
            self.center(actions=(1, 7))

    def test_no_marginal_replaces_joint_proof(self):
        rows = []
        for i in (1, 2):
            for j in (1, 2):
                a = self.center(actions=(6,) if i == 1 else (1, 6), history=[6]*j)
                rows.append(Sample("source", str(i), str(j), a, "retained" if i == j else "replaced"))
        self.assertEqual(minimal_keys(rows), ("missing_read", [[3, 6]]))
        self.assertEqual(minimal_keys(rows + [Sample("different", "o", "c", rows[0].role, "partial")]),
                         ("missing_read", []))
        self.assertEqual(minimal_keys([]), ("missing_output", []))

    def test_held_out_sources_and_proof_tampering(self):
        role = self.center()
        sample = Sample("old-22", "root", "event", role, "partial")
        keys = minimal_keys([sample])
        address = semantic_digest(["new-01", 6, role.key, [], [], "partial"])
        axes = ["equivalent"]*6
        axes[4] = "unknown"
        h = dict(key=[], hits=[1], roots=["root"], games=["old"], address=address, value="partial", withdrawn=[])
        p = dict(key=role.key, site=[1, 1], observed=1, comparisons=[1]*6, counts=[dict(axes=axes, n=1)],
                 exact=[], compatible=[1], minimal=[[]], separation="complete", hypotheses=[h],
                 expected="partial", status="probe")

        def check(proposal, game="new-01", revoked=None):
            check_vote(proposal, game, role, {1: sample}, keys, revoked or {}, 6)

        check(p)
        with self.assertRaisesRegex(ValueError, "target rows"):
            check(p, "old-23")
        with self.assertRaisesRegex(ValueError, "withdrawals"):
            check(p, revoked={address: {"prior"}})
        for mutate in (lambda z: z["comparisons"].pop(), lambda z: z["counts"][0].update(n=2),
                       lambda z: z.update(minimal=[]), lambda z: z.update(expected="replaced"),
                       lambda z: z["hypotheses"][0].update(roots=[]), lambda z: z.update(exact=[1])):
            changed = deepcopy(p)
            mutate(changed)
            with self.assertRaisesRegex(ValueError, "Held-out order"):
                check(changed)
