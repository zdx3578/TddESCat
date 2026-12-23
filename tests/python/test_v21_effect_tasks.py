from copy import deepcopy
from hashlib import sha256
import unittest

from scripts.v21_effect_tasks import EffectAudit, canonical, grade, interpret, learn, phase


class PhaseEffects(unittest.TestCase):
    def test_no_response_crosses_the_forecast_boundary(self):
        frame = [[1, 1], [2, 3]]
        previous = (dict(event_id="a", sequence=4, response_blob="before"), dict(frame=[frame], available_actions=[6]))
        action = dict(id=6, x=31, y=45)
        audit = EffectAudit()
        contract = dict(scope=dict(before="a", cutoff=4, source="before", command=[6, 31, 45],
                                   extent=[2, 2], frame=sha256(bytes([1, 2, 1, 3])).hexdigest(),
                                   purpose="public_phase", version=1),
                        end_count=None, relations=[], trace=dict(reason="need_repetition", gap="start", sources=[]))

        def read(example):
            return audit.prepare(dict(example, seal=sha256(canonical(example)).hexdigest()), previous, action)

        self.assertEqual(read(contract), ((6, 31, 45), [], None))
        for bad in (dict(cutoff=5), dict(before="b"), dict(command=[6, 31, 44]), dict(frame="future")):
            with self.assertRaises(ValueError):
                read(dict(contract, scope=dict(contract["scope"], **bad)))
        with self.assertRaises(ValueError):
            read(dict(contract, end_count=1))
        with self.assertRaises(ValueError):
            read(dict(contract, trace=dict(contract["trace"], sources=["future"])))

    def test_full_training_rechecked_before_using_the_guard(self):
        before = [[1, 1], [5, 5]]
        after = [[2, 2], [5, 5]]
        history = [(None, None, before, [after])] * 2
        p = dict(old=1, status="solved", selected=[], witnesses=[], distinct=2)
        rule = dict(old=1, ports=[], guard=[], value=2, sources=[1, 2])
        task = dict(paths=[p], rules=[rule], read_count=16, proposed=1, phase=phase(0))
        self.assertEqual(learn(task, history, 0), [rule])
        for change in (dict(sources=[1, 1]), dict(value=3), dict(ports=[1])):
            with self.assertRaises(ValueError):
                learn(dict(task, rules=[dict(rule, **change)]), history, 0)
        with self.assertRaises(ValueError):
            learn(task, [*history, (None, None, before, [before])], 0)

    def test_end_and_first_phase_are_distinct(self):
        before = [[1, 1], [5, 5]]
        changed = [[2, 2], [3, 5]]
        rel, _ = interpret(before, [dict(old=1, ports=[], guard=[], value=2)], 0)
        v = grade(before, [rel], [changed, before], "continuous", 2, False)[0]
        self.assertEqual(v["status"], "undecided")
        self.assertEqual(v["verdicts"][0]["score"]["outside"], [(0, 1)])
        last = deepcopy(rel)
        last["phase"] = phase(None)
        final = grade(before, [last], [changed, before], "continuous", None, False)[0]
        self.assertEqual(final["status"], "refuted")
        incomplete = grade(before, [last], [[[0]]], "continuous", None, False)[0]
        self.assertIsNone(incomplete["verdicts"][0]["score"])
        self.assertEqual(grade(before, [], [before], "continuous", None, True)[0]["status"], "isolated")
