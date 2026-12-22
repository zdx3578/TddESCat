from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from tests.bench.v21_position_arbitration import choose, scope_hash
from tests.bench.v21_role_functions import reference, validate_fit, weights


class FunctionTests(unittest.TestCase):
    def test_absent_and_unobserved_positions(self):
        self.assertIsNone(reference([((1, 2), None), ((2, 0), False)], (9, 9), [(0, 0)]))
        self.assertIsNone(reference([((1, 2), True), ((1, 2), False)], (9, 9), [(0, 0)]))
        result = weights(np.array([[1, 1], [1, 2], [1, 5]]), np.array([[1, 1]]), (9, 9), (4, 4))
        self.assertEqual(result[0, 0], 1)
        self.assertLess(result[2, 0], result[1, 0])

    def test_unissued_proposals_cannot_gain_priority_or_control(self):
        domain = dict(unit="observation", target=["test_position_disagreement"])
        offer = dict(action=dict(id=6, x=0, y=1), reason="test_position_disagreement",
                     source="relation", question="q", comparison_scope=scope_hash(domain),
                     comparison_domain=domain, ready=True, control=False)
        arm = dict(offer, offers=[offer], service_index=0)
        self.assertEqual(choose(arm), (6, 0, 1))
        for patch in (dict(control=True), dict(comparison_scope="wrong"), dict(ready=False),
                      dict(action=dict(id=6, x=1, y=0))):
            with self.assertRaises(ValueError):
                choose(dict(arm, offers=[dict(offer, **patch)]))

    @unittest.skipUnless(os.getenv("TDDE_POSITION_CASE"), "Requires Julia position proposals")
    def test_direct_kernel_and_all_holdouts(self):
        packet = json.loads(Path(os.environ["TDDE_POSITION_CASE"]).read_bytes())
        self.assertIsNone(validate_fit(packet["training"], packet["fast"], packet["cases"],
                                       packet["period"], packet["points"]))
        data = packet["trained"], packet["chosen"], packet["layers"], packet["period"], packet["unseen"]
        self.assertIsNotNone(validate_fit(*data))
        for key in ("width", "authority", "point", "error"):
            changed = deepcopy(data)
            if key == "width":
                changed[0]["models"][0]["choices"] = [[1, 1]]
            elif key == "authority":
                changed[1]["permission"] = "control"
            elif key == "point":
                changed[1]["point"][0] += 1
            else:
                changed[0]["losses"][0]["loss"] = 0
            with self.assertRaises(ValueError):
                validate_fit(*changed)
