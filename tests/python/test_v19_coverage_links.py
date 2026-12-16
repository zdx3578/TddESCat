from unittest import TestCase
from scripts.v14_public_prefix import continuous_history
from tests.bench.v14_program_process import CoverageHistory, public_context, semantic_digest


class CoverageTest(TestCase):
    def test_coverage_survives_isolation_but_learning_does_not(self):
        obs = dict(game_id="game", guid="run", levels_completed=0, state="NOT_FINISHED",
                   available_actions=[1, 7], frame=[[[0]]])
        ctx = public_context(obs)
        history = CoverageHistory()
        history.rows["first"] = (None, [1, -1, -1], "first-observation")
        history.previous = "first"
        event = dict(event_id="last", before_ref="first", action=dict(id=7))
        key = [7, -1, -1]
        cell = dict(definition=semantic_digest(["public_pre_action_suffix", ctx, 1, False]),
                    scope=dict(width=1, receipts=False), value=[[1, -1, -1]], reads=["first"])
        frozen = dict(context=ctx, level=0, available=[1, 7], history=cell,
                      previous=[], domain=2, unvisited=2, next_unvisited=[1, -1, -1])
        dec = dict(coverage_predecessor_version=1, context_coverage=frozen)
        final = dict(frozen, confirmed_key=key, event="last", new_binding=True, remaining=1)
        relation = dict(event="last", before="first", prior=None, coverage_prior="first")
        check = dict(coverage=dict(domain=dict(context_coverage=final)), public_relation_feedback=relation)
        for bad in (dict(prior="first"), dict(coverage_prior=None)):
            with self.assertRaises(ValueError):
                history.consume(event, dec, dict(check, public_relation_feedback=dict(relation, **bad)), obs, obs)
        self.assertEqual(history.consume(event, dec, check, obs, obs)["history"], cell)
        self.assertIsNone(history.previous)
        self.assertEqual(history.rows["last"][0], "first")
        ordinary = dict(event, action=dict(id=1))
        self.assertTrue(continuous_history(ordinary, obs, obs))
        for change in (dict(frame=[[[0, 0]]]), dict(guid="new"), dict(levels_completed=1),
                       dict(state="WIN"), dict(full_reset=True)):
            self.assertFalse(continuous_history(ordinary, obs, dict(obs, **change)))
