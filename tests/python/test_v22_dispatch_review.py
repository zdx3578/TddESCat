"""Independent real branch, formal source and missing contrast boundaries."""
from unittest import TestCase

from tests.bench.v22_dispatch_review import aggregate, branch_label, parser_for, reject_modes


class Review(TestCase):
    def test_signed_increments_are_not_truncated_when_combining_games(self):
        first = dict(counts=dict(requests=2, paired_progress=-1),
                     cuts=dict(one=dict(tests=3, retained=0, outside=-10)), kinds={})
        second = dict(counts=dict(requests=1), cuts=dict(one=dict(tests=3, retained=1, outside=3)), kinds={})
        total = aggregate([first, second])
        self.assertEqual(total["counts"]["paired_progress"], -1)
        self.assertEqual(total["counts"]["requests"], 3)
        self.assertEqual(total["cuts"]["one"]["outside"], -7)
        self.assertEqual(total["cuts"]["one"]["tests"], 6)

    def test_loss_of_the_offered_command_can_change_a_third_winner(self):
        plan = dict(selected=[1, -1, -1], alternative=[2, -1, -1], without=[3, -1, -1])
        self.assertEqual(branch_label(plan), "different_alternative")
        self.assertEqual(branch_label(dict(plan, without=plan["alternative"])), "removal")
        self.assertEqual(branch_label(dict(plan, without=plan["selected"])), "no_change")

    def test_never_launch_new_branches_as_formal_actions(self):
        args = ["source", "report", "--build", "a"*40]
        parser = parser_for()
        for options in (["--collect"], ["--probes", "x"], ["--preview", "--reuse", "x"],
                        ["--preview", "--intervention", "x"], ["--preview", "--collect"]):
            self.assertRaises(ValueError, reject_modes, parser.parse_args([*args, *options]))
        reject_modes(parser.parse_args([*args, "--preview", "--probes", "x", "--collect"]))
        reject_modes(parser.parse_args([*args, "--intervention", "x"]))
        reject_modes(parser.parse_args(args))
