from copy import deepcopy
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v21_endpoint_repetition import check_frozen_repetition, check_repetition


def case():
    boxes = [[x, y, x, y] for x, y in [(1, 1), (2, 1), (2, 2), (1, 2)]]
    colors, target = [1, 2, 3, 4], [4, 1, 2, 3]
    frame = [[0] * 4 for _ in range(4)]
    for (x, y, _, _), c in zip(boxes, colors):
        frame[y][x] = c
    variable = ["slot", boxes[0], "final", -1]
    probe = dict(before="current", definition="rule", version="v", signature=semantic_digest(colors),
                 program=dict(target=[1, 2], source=[4, 1]), observed=[[semantic_digest([2, 3, 4, 1]), "current"]],
                 boxes=boxes, target=target, input=colors, variable=variable)
    scope = dict(endpoint_variable=variable, models=[dict(definition="rule", version="v", value=4)])
    offer = dict(endpoint_repetition=probe, endpoint_ready=True, control=False, ready=True, action=dict(id=1),
                 subject=[None] * 4 + [scope], source="endpoint", reason="test_endpoint_transform")
    trial = dict(key="rule", version="v", signature=probe["signature"], slot_program=probe["program"],
                 expected=dict(boxes=boxes, known=4, total=4, colors=[4, 1, 2, 3],
                               ports=[dict(sources=[i]) for i in target]),
                 joint_applicable=True, supported_here=False, scope="hypothesis")
    return offer, dict(before_ref="current"), dict(frame=[frame], action_input=dict(id=1)), trial


class TestRepetition(unittest.TestCase):
    def test_current_changed_target(self):
        offer, event, prior, trial = case()
        check_repetition(offer, event, prior)
        check_frozen_repetition(offer, [trial])
        for update in (dict(control=True), dict(ready=False), dict(action=dict(id=2)), dict(endpoint_ready=False)):
            with self.assertRaises(ValueError):
                check_repetition(dict(offer, **update), event, prior)
        for update in (dict(before="past"), dict(target=[1, 2, 3, 4]), dict(observed=[]),
                       dict(observed=[[trial["signature"], "current"]]), dict(target=[4, 3, 2, 1])):
            changed = deepcopy(offer)
            changed["endpoint_repetition"].update(update)
            with self.assertRaises(ValueError):
                check_repetition(changed, event, prior)
        prior["frame"][0][1][1] = 0
        with self.assertRaises(ValueError):
            check_repetition(offer, event, prior)

    def test_every_output_is_frozen(self):
        offer, _, _, trial = case()
        for trials in ([], [trial, trial], [dict(trial, supported_here=True)], [dict(trial, signature="x")],
                       [dict(trial, expected=dict(trial["expected"], colors=[4, 1, 2, 0]))]):
            with self.assertRaises(ValueError):
                check_frozen_repetition(offer, trials)
