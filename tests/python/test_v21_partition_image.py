import copy
import json
import unittest

from scripts.v14_public_validation import (
    check_role_interpretation,
    independent_support_condition_ports,
    semantic_digest,
    transition_condition_scene,
)
from tests.bench.v14_residual_process import rows


class TestMixedSupport(unittest.TestCase):
    def test_role_snapshot_matches_the_read_and_work_identity(self):
        role = dict(template=[[0, 0, 4]], reads=["first"], observed_at="first")
        reads = [["definition", semantic_digest(role)]]
        scope = [[0, 1, "profile"], 0]
        kind = "support_role_interpretation"
        row = dict(kind=kind, event="trial", before="pre", bindings={"definition": role},
                   scope=scope, reads=reads, admitted=[dict(roles=["definition"])],
                   work=semantic_digest(["trial", kind, scope, reads]))
        args = (row, dict(event_id="now", sequence=5), {"first", "trial", "pre"},
                lambda _: (dict(before_ref="pre"), None))
        check_role_interpretation(*args)
        role.update(reads=["now"], observed_at="now")
        with self.assertRaisesRegex(ValueError, "frozen input"):
            check_role_interpretation(*args)

    def setUp(self):
        self.frame = [[0] * 8 for _ in range(7)]
        self.frame[5][2:6] = [9] * 4
        self.frame[1][2:6] = [2, 4, 4, 2]
        self.term = dict(kind="relative_partition", dx=0, dy=-4, palette=[2, 4],
                         shape=json.dumps([[i, 0, 9] for i in range(4)]))
        self.parts = [[c, 9, [self.term], ["copy", 0, 4], False] for c in (2, 4)]
        self.action = {"id": 1}

    def bind(self, parts, signature=None):
        keys = ("input_color", "query_color", "selectors", "operation", "total")
        domain = dict(rule_type="JointSupportTransform",
                      rule=dict(parts=[dict(zip(keys, part)) for part in parts]))
        scene = transition_condition_scene(self.frame, self.action)
        return list(independent_support_condition_ports(domain, self.frame, scene, signature))

    def test_distinct_pigments_and_common_predecessor(self):
        expected = [[[2, 1, 1, 9], [5, 1, 1, 9]], [[3, 1, 1, 9], [4, 1, 1, 9]]]
        self.assertEqual(rows(self.frame, self.action, ["joint", self.parts], "1"), expected)
        ports = self.bind(self.parts, semantic_digest(expected))
        self.assertEqual(ports, [(("part", i, ("pixel", x, y, pos, 9)), v)
                                 for i, part in enumerate(expected, 1) for x, y, pos, v in part])
        with self.assertRaises(ValueError):
            self.bind(self.parts, semantic_digest(expected[::-1]))
        self.frame[1][2] = 4
        self.assertEqual(len(self.bind(self.parts)), 4)
        self.frame[1][5] = 4
        self.assertEqual(self.bind(self.parts), [])
        self.frame[1][2] = 7
        self.frame[1][3] = 2
        self.assertEqual(self.bind(self.parts), [])
        self.frame = self.frame[2:]
        self.assertEqual(self.bind(self.parts), [])

    def test_whole_contract_required(self):
        for parts in (self.parts[:1], self.parts[::-1], self.parts * 2):
            with self.assertRaises(ValueError):
                self.bind(parts)
        for palette in ([2, 2], [4, 2], [2, 9], [2, 17], [False, 2]):
            parts = copy.deepcopy(self.parts)
            parts[0][2][0]["palette"] = palette
            parts[0][0], parts[1][0] = palette
            with self.assertRaises(ValueError):
                self.bind(parts)
        self.parts[0][3] = ["copy", 0, 3]
        with self.assertRaises(ValueError):
            self.bind(self.parts)
