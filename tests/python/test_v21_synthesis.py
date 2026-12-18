"""Pure relation checks. No environment events or action outcomes."""

import unittest

from scripts.v14_public_validation import check_slot_program


class LandmarkTests(unittest.TestCase):
    def test_competing_mappings_must_reconstruct_their_coordinates(self):
        points = [(0, 0), (1, 0), (2, 0), (2, 1), (2, 2), (1, 2), (0, 2), (0, 1)]
        boxes = [[x, y, x, y] for x, y in points]
        for step in (1, -1):
            for start in (3, 7):
                mapping = [(start-1 + step*k) % 8 + 1 for k in range(8)]
                program = dict(source=mapping[:2], target=[1, 2])
                rule = dict(boxes=boxes, source=list(range(1, 9)), target=mapping, program=program)
                trial = dict(slot_program=program, supported_here=False)
                check_slot_program(trial, rule)
                for bad in (dict(target=mapping[::-1]), dict(program=None),
                            dict(boxes=boxes[:-1] + [[2, 8, 2, 8]])):
                    with self.assertRaises(ValueError):
                        check_slot_program(trial, dict(rule, **bad))
                with self.assertRaises(ValueError):
                    check_slot_program(dict(trial, supported_here=True), rule)
