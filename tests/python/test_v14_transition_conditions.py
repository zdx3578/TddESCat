import copy
import json
import unittest

from scripts.v14_public_validation import (
    check_transition_condition,
    semantic_digest,
    transition_condition_scene,
    transition_condition_truth,
)


def screen(marker=True, offset=0):
    grid = [[0] * 16 for _ in range(10)]
    for y in (2, 3):
        grid[y][2:6 + offset] = [3] * (4 + offset)
    if marker:
        grid[6][1] = 4
    return grid


def response(frame):
    return dict(frame=[frame], state="NOT_FINISHED", game_id="one", guid="native",
                levels_completed=0, available_actions=[3])


def event(ref, source, action=3):
    return dict(event_id=ref, before_ref=source, action={"id": action})


class TransitionConditionEvidence(unittest.TestCase):
    def test_original_row_effects_are_read(self):
        rule = dict(key="edge", rule_type="EdgeDisplacement", phase=0, guard=[],
                    rule=dict(color=3, edge=3, fixed=[2, 2, 0, 3], delta=1))
        terms = [dict(atom=["rectangle", [1, 6, 1, 6], 4], required=True)]
        digest = semantic_digest([json.dumps(terms[0], separators=(",", ":"), sort_keys=True)])
        first, second = screen(), screen()
        second[8][14] = 9
        changed = screen(offset=1)
        changed_second = copy.deepcopy(changed)
        changed_second[8][14] = 9
        rows = {}
        for letter, old, new in (("a", first, changed), ("b", second, changed_second), ("c", screen(False), screen(False))):
            rows[f"before-{letter}"] = event(f"before-{letter}", None, 0), response(old)
            rows[letter] = event(letter, f"before-{letter}"), response(new)
        proof = dict(id=digest, terms=terms, support=["a", "b"], excluded=["c"],
                     unresolved=[], qualified=True, definition=rule)
        trial = dict(key="edge", scope="inferred_context", condition_proof=proof, reads=sorted(rows))
        frozen = {"transition-condition-edge": proof}
        check_transition_condition(trial, frozen, event("next", "original"), response(screen()), set(rows), rows.__getitem__)
        rows["a"] = event("a", "before-a"), response(first)
        with self.assertRaisesRegex(ValueError, "original support row"):
            check_transition_condition(trial, frozen, event("next", "original"), response(screen()), set(rows), rows.__getitem__)

    def test_unknown_history_and_outside_extent_remain_unknown_under_negation(self):
        frame = screen()
        scene = transition_condition_scene(frame, {"id": 3})
        for atom in (["public_action_suffix", [3]], ["color_count", [11, 16], 4, 0]):
            self.assertIsNone(transition_condition_truth([dict(atom=atom, required=False)], frame, scene, []))
        self.assertTrue(transition_condition_truth(
            [dict(atom=["color_count", [10, 16], 15, 0], required=True)], frame, scene, []))


if __name__ == "__main__":
    unittest.main()
