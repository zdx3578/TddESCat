import copy
import unittest

from scripts.v14_public_validation import semantic_digest as digest, transition_condition_scene
from scripts.v21_role_scale import scaled_syntax, verify_scaled_trial


def representation(n, color):
    def role(pigment, size, offsets, vertical):
        shape = [[0, i, pigment] if vertical else [i, 0, pigment] for i in range(size)]
        return dict(area=size, color=pigment, template=digest(shape), offsets=offsets)

    roles = [role(7, 1, [[n, n]], False), role(color, n, [[0, n]], False),
             role(color, n, [[n, 0], [n, n+1]], True)]
    return sorted(roles, key=lambda item: item["template"])


def original():
    writes = [[2, 2], [2, 4], [2, 7], [4, 2], [7, 2]]
    term = dict(kind="group_translation", dx=0, dy=-1, roles=representation(4, 2), fill_color=4, writes=writes)
    return [[a, b, [dict(term, pair=[a, b])], ["constant", 0, 0] if b == 4 else ["copy", 0, 1], False]
            for a, b in writes]


class TestScale(unittest.TestCase):
    def setUp(self):
        self.frame = [[4] * 12 for _ in range(12)]
        for i in range(1, 4):
            self.frame[6+i][6] = self.frame[6-i][6] = self.frame[6][6-i] = 9
        self.frame[6][6] = 7
        self.scene = transition_condition_scene(self.frame, {"id": 1})

    def test_pivot_and_unique_size(self):
        result = scaled_syntax(original(), self.scene, self.frame, digest)
        self.assertEqual(result["syntax"][1][0][2][0]["roles"], representation(3, 9))
        for y, x, color in ((0, 0, 7), (2, 6, 1), (7, 6, 4), (8, 5, 9)):
            frame = copy.deepcopy(self.frame)
            frame[y][x] = color
            scene = transition_condition_scene(frame, {"id": 1})
            self.assertIsNone(scaled_syntax(original(), scene, frame, digest))

    def test_trial_requires_source_and_exact_substitution(self):
        trigger = [0, 1, "1"]
        source = digest([trigger, 0, "support-expression", ["joint", original()]])
        keys = ("input_color", "query_color", "selectors", "operation", "total")

        def rule(parts):
            return {"parts": [dict(zip(keys, p, strict=True)) for p in parts]}

        result = scaled_syntax(original(), self.scene, self.frame, digest)
        domain = dict(phase=0, rule=rule(original()), key=source, restricted=False)
        rebound = dict(definition=domain, domain_ref=digest(domain), source=source, level=0)
        transfer = dict(rule=rule(result["syntax"][1]), layout=result["binding"][0], binding=result["binding"],
                        trigger=trigger, source_level=0, source=source, source_reads=["a", "b"])
        ticket = dict(transfer=transfer, reads=["a", "b"], rebound=rebound,
                      domain_definition=dict(phase=0, rule=transfer["rule"]),
                      key=digest(["rebound-intension", source, 0, result["binding"]]))
        args = (dict(frame=[self.frame], levels_completed=0), dict(action={"id": 1}), self.scene, digest)
        verify_scaled_trial(ticket, *args)
        for invalid in (dict(reads=["a"]), dict(key=source), dict(transfer=dict(transfer, source_level=1)),
                        dict(transfer=dict(transfer, layout={})), dict(rebound=dict(rebound, domain_ref="altered"))):
            with self.assertRaises(ValueError):
                verify_scaled_trial(dict(ticket, **invalid), *args)
