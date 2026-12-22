import unittest

from scripts.v21_count_observations import count_origin, negative_count
from tests.bench.v14_numeric_process import components, digest


class CountObservations(unittest.TestCase):
    def setUp(self):
        template = [[0, 0, 9]]
        self.key = digest(["discrete-component-count", template, []])
        self.scope = dict(family="count", instance=self.key, unit="discrete-component", capacity=None, meters=[],
                          source=dict(template=template, include_displays=False, exclusions=[], visibility=[[1, 0, 3]]))
        self.origin = dict(before_ref="pre", event_id="post", action=dict(id=1))
        self.before = dict(game_id="g", guid="s", levels_completed=0, state="NOT_FINISHED", frame=[[[9, 3]]])
        self.after = dict(self.before, frame=[[[3, 3]]])
        self.effect = dict(family="count", before=[[0, 0, 9]], after=[], changed=[[0, 0]], values=[-1],
                           context=dict(prototype=template, domain=dict(include_displays=False, exclusions=[]),
                                        before_count=1, after_count=0))
        self.evidence = dict(action=self.origin["action"], before_ref="pre", event_ref="post", effects=[self.effect],
                             alternatives=[], live_meters=[], uncertain_meters=[], public_delta={}, complete=True)

    def test_count_slice_uses_the_actual_departing_component(self):
        def verify(evidence=self.evidence, after=self.after):
            return count_origin(self.origin, self.before, after, evidence, self.scope)

        self.assertEqual(verify(), dict(event="post", before="pre", entry=None, phase=0, reads=[],
                                        query=digest(["count", self.key, [[0, 0, 9]], [], [-1]])))
        for field in ("live_meters", "uncertain_meters", "alternatives", "public_delta"):
            self.assertIsNone(verify(dict(self.evidence, **{field: [1]})))
        self.assertIsNone(verify(after=dict(self.after, levels_completed=1)))
        self.assertIsNone(verify(after=self.before))
        coupled = dict(family="translation", before=[], after=[], changed=[[0, 0]])
        self.assertIsNone(verify(dict(self.evidence, effects=[coupled, self.effect])))
        self.assertIsNone(verify(dict(self.evidence, effects=[self.effect, self.effect])))
        with self.assertRaises(ValueError):
            verify(dict(self.evidence, event_ref="later"))
        for wrong in (dict(before=[]), dict(values=[1]), dict(changed=[])):
            with self.assertRaises(ValueError):
                verify(dict(self.evidence, effects=[dict(self.effect, **wrong)]))

    def test_negative_total_and_independence(self):
        support = [[0, 0, 9]]
        q = dict(value=0, guard="disproven", semantics="total", holds=False,
                 operand=dict(instance=self.key, count=1, support=support),
                 binding=digest([self.key, 1, support, [[1, 0, 3]]]))
        row = dict(raw_value=0, raw_effect=True, actual=0, applicability="inapplicable", observable=True,
                   status="refuted", agreement="refuted", observation_reason="observed", independent=True)
        frame = self.before["frame"][-1]

        def verify(query=q, answer=row):
            return negative_count(query, answer, self.scope, 0, frame, components(frame))

        self.assertEqual(verify(), "refuted")
        self.assertEqual(verify(dict(q, value=1), dict(row, raw_effect=False, status="supported",
                                                      agreement="supported")), "supported")
        for wrong in (dict(semantics="sufficient"), dict(guard="unknown"), dict(holds=True),
                      dict(binding="other"), dict(operand={})):
            with self.assertRaises(ValueError):
                verify(query=dict(q, **wrong))
        for wrong in (dict(independent=False), dict(raw_effect=False), dict(status="supported"),
                      dict(actual=False), dict(raw_value=False), dict(observable=False)):
            with self.assertRaises(ValueError):
                verify(answer=dict(row, **wrong))

    def test_visible_sibling_stays_unresolved_only_in_its_own_joint_forecast(self):
        from scripts.v21_count_observations import dependent_count, joint_group

        q = dict(definition_version="version", semantic_digest="digest", context="context", predicate="condition",
                 port=2, channel="second", guard="proven", holds=True, semantics="total", value=0,
                 binding=None, source_slice=None)
        row = dict(actual=0, raw_value=0, observable=True, raw_effect=True, observation_reason="observed",
                   joint_status="unresolved", status="unknown", agreement="unknown",
                   applicability="applicable", independent=False)
        gaps = {joint_group(q): {(1, "first")}}
        self.assertEqual(dependent_count(q, row, 0, gaps), "unknown")
        negative = dict(q, guard="disproven", holds=False)
        self.assertEqual(dependent_count(negative, dict(row, applicability="inapplicable"), 0,
                                         {joint_group(negative): {(1, "first")}}), "unknown")
        for mutation in (dict(port=1), dict(channel="first"), dict(semantics="sufficient"), dict(holds=None),
                         dict(definition_version="other"), dict(semantic_digest="other"), dict(context="other"),
                         dict(predicate="other"), dict(binding="elsewhere"), dict(source_slice={"event": "p"})):
            self.assertIsNone(dependent_count(dict(q, **mutation), row, 0, gaps))
        self.assertIsNone(dependent_count(q, row, 0, {}))
        for mutation in (dict(raw_value=False), dict(actual=False), dict(independent=True), dict(status="supported"),
                         dict(joint_status="established"), dict(agreement="refuted"), dict(raw_effect=False),
                         dict(observable=False), dict(applicability="inapplicable"), dict(observation_reason="other")):
            with self.assertRaises(ValueError):
                dependent_count(q, dict(row, **mutation), 0, gaps)
        with self.assertRaises(ValueError):
            dependent_count(q, row, 1, gaps)
