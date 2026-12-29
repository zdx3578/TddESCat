"""Removing the same question at two places can yield different commands."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_dispatch_rounds import expose, totals


def issued():
    action = dict(id=6, x=1, y=2)
    question = "first"
    choice = dict(question=question, action=action, source="effect_discrimination",
                  reason="test_generated_route", control=False, generated_probe={}, ready=True)
    late = dict(question="other", action=action)
    other = dict(question="old", action=dict(id=6, x=2, y=1))
    contrast = dict(source="generated_route", removed=[1], late=late, replay=dict(choice=other),
                    changed_question=True, changed_command=True, changed_candidates=True)
    replay = dict(contrasts=[contrast], actual=dict(choice=dict(question=question, action=action)))
    return dict(choice=choice, served=[question], candidates=[choice], source_replay=replay,
                ranking_ready=[question], native_agenda=dict(version=1, commands=1, diagrams=1))


class RoundTests(TestCase):
    def test_early_and_late_removals_keep_click_arguments_and_changed_questions_separate(self):
        arb = issued()
        row = expose(arb, arb["choice"]["action"])
        self.assertEqual(row["action"], [6, 1, 2])
        self.assertFalse(row["control"])
        delta = row["suppliers"]["generated_route"]
        self.assertTrue(delta["early"])
        self.assertFalse(delta["late"])
        self.assertEqual(delta["without"], [6, 2, 1])
        self.assertTrue(delta["question"])
        result = totals([dict(row, progress=0), dict(row, progress=1)])
        self.assertEqual(result["suppliers"]["generated_route"]["paid_progress"], 1)
        self.assertNotIn("attributed", result["suppliers"]["generated_route"])

    def test_different_echo_swapped_source_and_extra_credit_are_rejected(self):
        arb = issued()
        self.assertRaises(ValueError, expose, arb, dict(id=6, x=2, y=1))
        for k, v in (("removed", [2]), ("source", "query"), ("changed_command", False),
                     ("changed_question", False)):
            wrong = deepcopy(arb)
            wrong["source_replay"]["contrasts"][0][k] = v
            self.assertRaises(ValueError, expose, wrong, arb["choice"]["action"])
        arb["source_replay"]["contrasts"].append(arb["source_replay"]["contrasts"][0])
        self.assertRaises(ValueError, expose, arb, arb["choice"]["action"])

    def test_transport_retry_has_the_same_game_and_source_diagnostic(self):
        from pathlib import Path
        from tests.bench.v22_dispatch_rounds import diagnostic_basis

        main = Path("captures/game-code/game-code/public")
        retry = main.parent/"transport-retry"/"public"
        self.assertEqual(diagnostic_basis(main), main)
        self.assertEqual(diagnostic_basis(retry), main)
        self.assertEqual(diagnostic_basis(retry).parent.name, "game-code")
        self.assertEqual(diagnostic_basis(retry).parents[1], Path("captures/game-code"))
