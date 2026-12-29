"""准备、重绑、后续条件及真实执行分开计数。"""
import unittest

from tests.bench.v22_guarded_preparations import assess, guarded


def frame(*colours):
    return dict(levels_completed=1, frame=[[list(row)] for row in colours])


class GuardedPreparations(unittest.TestCase):
    def setUp(self):
        self.effect = dict(members=[[0, 0], [1, 0]], prior=1, value=2)
        self.o = dict(effect=self.effect, plan=dict(holds=[[2, 0, 3]]))
        self.start = frame([2, 2, 3])
        self.ready = frame([1, 1, 3])
        self.finish = frame([2, 2, 4])

    def test_selects_paid_and_declined_but_only_prepare(self):
        item = dict(kind="prepare", holds=[[0, 0, 3]], served=True)
        other = dict(item, served=False)
        self.assertEqual(guarded([item, dict(item, kind="continue"), dict(item, holds=[]), other]), [item, other])

    def test_actual_trajectory_preserves_guard_only_during_preparation(self):
        result = assess(self.o, self.start, self.ready, self.finish)
        self.assertTrue(result["complete"])
        self.assertEqual(result["restored"], 2)
        self.assertFalse(result["damage"])
        self.assertEqual(result["later_guard_changes"], 1)
        self.assertEqual(result["net_outside"], 1)

    def test_unknown_precondition_and_transient_violation_cannot_be_credited(self):
        partial = frame([1, 2, 3])
        result = assess(self.o, self.start, partial, self.finish)
        self.assertTrue(result["outcome"])
        self.assertFalse(result["prepared"])
        self.assertFalse(result["complete"])
        fleeting = frame([1, 1, 4], [1, 1, 3])
        result = assess(self.o, self.start, fleeting, self.finish)
        self.assertEqual(result["damage"], [[1, 2, 0, 3, 4]])
        self.assertFalse(result["complete"])

    def test_incomplete_output_cannot_alone_confirm_a_plan(self):
        result = assess(self.o, self.start, self.ready, frame([1, 2, 3]))
        self.assertTrue(result["prepared"])
        self.assertEqual(result["target_hits"], 1)
        self.assertFalse(result["complete"])

    def test_same_members_but_reversed_result_cannot_rebind(self):
        from tests.bench.v22_guarded_preparations import binding
        self.effect.update(id="p", phase=0)
        new = dict(self.effect, id="q", value=1)
        self.assertEqual(binding(self.o, dict(a=new)),
                         dict(status="rejected", failures=[[4, 1, 1, 2], [4, 2, 1, 2]], missing=[]))
        self.assertEqual(binding(self.o, dict(a=dict(new, members=[[0, 0]]))), dict(status="missing"))
        self.assertEqual(binding(self.o, dict(a=self.effect))["status"], "natural")
