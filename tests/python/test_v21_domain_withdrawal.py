import unittest

from scripts.v21_operator_monitor import judge
from tests.bench.v21_domain_withdrawal import compare_arm, semantic


class MaskAudit(unittest.TestCase):
    def setUp(self):
        self.pred = dict(before="b", command=[6, 2, 3], status="unseen", version=42, parts=[], scope=[])
        self.j = judge([], self.pred)
        self.v = dict(event="e", status="abstained", changed=0)
        self.f = dict(self.j, event="e", status="abstained", changed=False, edits=0, quiet=False,
                      history_loss=None, conditioned_loss=None)
        self.raw = dict(mode="masked", mask=["a"], freeze_ns=20, allocated=44,
                        predicted=dict(self.pred, version=44), verdict=self.v, judgment=self.j, result=self.f)

    def test_misbound_source_or_write(self):
        def check(**changes):
            compare_arm(dict(self.raw, **changes), "masked", {"a"}, self.pred, self.f, self.v)
        check()
        for patch in (dict(mask=[]), dict(mask=["b"]), dict(allocated=None), dict(freeze_ns=-1),
                      dict(predicted=dict(self.pred, version=44, scope=["a"])),
                      dict(predicted=dict(self.pred, version=44, command=[6, 3, 2])),
                      dict(judgment=dict(self.j, history=dict(changes=1, observations=1))),
                      dict(result=dict(self.f, quiet=True)), dict(verdict=dict(self.v, changed=1))):
            with self.assertRaises(ValueError):
                check(**patch)

    def test_phase_and_position_proofs_use_the_original_release(self):
        predicted = dict(self.pred, version=49, domain=dict(deletions=[1, 2]))
        raw = dict(self.raw, predicted=predicted)
        compare_arm(raw, "masked", {"a"}, predicted, self.f, self.v)
        for prior in (dict(predicted, version=48), dict(predicted, version=46), self.pred,
                      dict(predicted, domain=dict(deletions=[1]))):
            with self.assertRaises(ValueError):
                compare_arm(raw, "masked", {"a"}, prior, self.f, self.v)

    def test_costs_are_separate_but_answers_are_material(self):
        v = dict(price=dict(allocated=8, elapsed_ns=12), call=dict(reduction_ns=2, inner=[dict(elapsed_ns=8, rows=2)]))
        self.assertEqual(semantic(v), dict(call=dict(inner=[dict(rows=2)])))
        self.assertNotEqual(semantic(v), semantic(dict(v, active=dict(claims=["q"]))))
