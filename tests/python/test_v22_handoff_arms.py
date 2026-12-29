from unittest import TestCase

from tests.bench.v22_handoff_arms import after_use, during, eligible


class FixedUse(TestCase):
    def setUp(self):
        self.item = dict(goals=[[0, 0, 2], [1, 0, 2]], holds=[[2, 0, 5]], program="procedure",
                         output=[[0, 0, 1], [1, 0, 1]], consumer=[1, -1, -1])
        self.initial = [[1, 1, 5, 0]]
        self.middle = [[2, 2, 5, 3]]
        self.table = {"procedure": dict(id="procedure", members=[[0, 0], [1, 0]], phase=0, prior=2, value=1)}
        self.first = dict(frame=[self.middle], state="NOT_FINISHED", levels_completed=0,
                          available_actions=[1, 2], full_reset=False)

    def test_preservation_only_during_preparation_and_not_when_the_consumer_writes(self):
        initial = dict(self.first, frame=[self.initial])
        self.assertEqual(eligible(self.item, initial, self.first, self.table)["status"], "natural")
        broken = dict(self.first, frame=[[[2, 2, 9, 3]], self.middle])
        self.assertEqual(eligible(self.item, initial, broken, self.table)["status"], "violated")
        first = during(self.item, initial, self.first)
        self.assertEqual((first["hits"], first["outside"], first["protected"]), (2, 1, 1))
        last = dict(initial, frame=[[[1, 1, 7, 3]]])
        result = after_use(self.item, initial, self.first, last)
        self.assertEqual((result["achieved"], result["net"], result["consumer_inputs_changed"]), (2, 0, 1))
        self.assertEqual(result["net_outside"], 2)

    def test_missing_ineligible_or_changed_consumer_is_not_authorized(self):
        start = dict(self.first, frame=[self.initial])
        table = {"other": dict(self.table["procedure"], value=8, id="other")}
        self.assertEqual(eligible(self.item, start, self.first, table)["status"], "rejected")
        self.assertEqual(eligible(self.item, start, self.first, {})["status"], "missing")
        for fields, expected in ((dict(available_actions=[2]), "unavailable"), (dict(levels_completed=1), "boundary"),
                                 (dict(full_reset=True), "boundary"), (dict(state="WIN"), "boundary"),
                                 (dict(frame=[[[1, 2, 5, 3]]]), "refuted")):
            observed = eligible(self.item, start, dict(self.first, **fields), self.table)
            self.assertEqual(observed["status"], expected)
