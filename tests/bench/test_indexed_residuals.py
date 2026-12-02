import unittest

from scripts.v14_public_validation import checked_transient_questions, semantic_digest


class IndexedResidualTest(unittest.TestCase):
    def test_required_questions_come_from_the_original_phase(self):
        event = dict(event_id="B", before_ref="A", action={"id": 1}, response_blob="blob-B")
        prior = dict(game_id="game", guid="run", levels_completed=0, state="NOT_FINISHED",
                     available_actions=[1], frame=[[[0, 1]]])
        response = dict(prior, frame=[[[2, 1]], [[0, 1]]])
        body = dict(game="game", level=0, shape=[1, 2], available=[1], action={"id": 1},
                    before_ref="A", event="B", window="indexed", phase=0, blob="blob-B",
                    old=0, new=2, points=[[0, 0]])
        question = dict(body, id=semantic_digest(body))
        self.assertEqual(checked_transient_questions(event, prior, response, [question]), 1)
        for wrong in ([], [question, question], [dict(question, phase=1)], [dict(question, window="final")]):
            with self.assertRaises(ValueError):
                checked_transient_questions(event, prior, response, wrong)
        for changed in (dict(response, full_reset=True), dict(response, frame=[[[2]], [[0, 1]]]),
                        dict(response, frame=[[[0, 1]], [[0, 1]]])):
            self.assertEqual(checked_transient_questions(event, prior, changed, []), 0)
            with self.assertRaises(ValueError):
                checked_transient_questions(event, prior, changed, [question])
