import unittest

from scripts.v21_response_operator import Screen
from tests.bench.v21_domain_choices import difference, refresh


class WithdrawalChoice(unittest.TestCase):
    def test_only_paid_quiet_pair_reopens_and_restore_is_independent(self):
        history = [dict(command=[6, i, 1], quiet=True, edits=0, signal="clock_held",
                        before=str(i-1), event=str(i)) for i in (1, 2)]
        prior = dict(levels_completed=0, available_actions=[2, 6])
        previous = dict(question="q", action=dict(id=2), source="intervention", ready=True,
                        control=False, reason="sample_action_alternative", operator_probe=dict(version=999))

        def run(rows):
            return refresh([previous], rows, "2", ([], Screen([[0]*4]*2)), {}, prior, 2)[0]

        active = run(history)
        self.assertEqual([s["event"] for s in active["operator_probe"]["source"]], ["1", "2"])
        self.assertNotIn("operator_probe", run([dict(history[0], quiet=False), history[1]]))
        self.assertEqual(active, run(history))
        self.assertEqual(previous["operator_probe"], dict(version=999))

    def test_service_fork_is_not_a_different_command(self):
        original = dict(probes=[], reopened=[], vote_domain="v", scope="s", question="q", command=(2, -1, -1))
        annotation = difference(original, dict(original, probes=["extra"]))
        self.assertFalse(annotation["stop"] or annotation["diverged"])
        service = difference(original, dict(original, question="different"))
        self.assertTrue(service["stop"])
        self.assertFalse(service["diverged"])
        command = difference(original, dict(original, command=(3, -1, -1)))
        self.assertTrue(command["stop"] and command["diverged"])
        self.assertIsNone(command["unissued_outcome"])
