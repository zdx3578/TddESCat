"""Recompute the signatures and outcomes from the dispatched Rust/Julia plan."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

import numpy as np

from scripts.v21_action_category import verify_category, verify_ticket
from scripts.v21_common_actions import verify_selection


class NativeBindings(unittest.TestCase):
    def setUp(self):
        self.proof = dict(version=2, versions=["4.16.1", "2026.12-24", "2026.12-05"],
                          equalizers=[], covers=[], bindings=[
                              dict(move=[2, 3, 1], left=[1, 1, 2], right=[2, 1, 1], edges=5,
                                   agreement=[1, 2, 3], classes=[2, 2, 1], uses=1)])
        self.session = dict(common_action_version=47,
                            native_action_category=dict(version=1, binary="a"*64, program="b"*64))

    def test_linear_binding_certificate(self):
        counts = verify_category(self.proof)
        self.assertEqual(counts["cap_binding_pairs"], 5)
        self.assertEqual(counts["cap_binding_slots"], 3)
        for field, values in (("move", [[1, 2, 3], [1, 1, 2]]), ("classes", [[1, 2, 1], [1, 1, 1]]),
                              ("edges", [4, 6, True]), ("agreement", [[1, 1, 2], [1, 2]]),
                              ("left", [[1, 2, 2], [1, True, 2]]), ("uses", [False])):
            for value in values:
                proof = deepcopy(self.proof)
                proof["bindings"][0][field] = value
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    verify_category(proof)

    def test_version_and_work_are_bound(self):
        with self.assertRaises(ValueError):
            verify_ticket(dict(version=47, category=self.proof), self.session)
        review = dict(work=dict(queries=1, product=9, cache_hits=0), accepted=1)
        ticket = dict(version=47, category=self.proof, control=dict(binding_review=review))
        self.assertEqual(verify_ticket(ticket, self.session)["cap_distinct_bindings"], 1)
        for name in ("queries", "product", "cache_hits"):
            other = deepcopy(ticket)
            other["control"]["binding_review"]["work"][name] += 1
            with self.assertRaises(ValueError):
                verify_ticket(other, self.session)
        with self.assertRaises(ValueError):
            verify_ticket(dict(ticket, version=46), dict(self.session, common_action_version=46))

    @unittest.skipUnless(os.getenv("TDDE_BINDING_CASE"), "requires live GAP and Rust test")
    def test_real_worker_certificate(self):
        for suffix in ("", ".single"):
            with self.subTest(case=suffix):
                self.check_worker(json.loads(Path(os.environ["TDDE_BINDING_CASE"] + suffix).read_bytes()), suffix)

    def check_worker(self, row, suffix):
        decision = row["decision"]
        ticket = decision["adjacent_effect"]
        self.assertEqual(verify_ticket(ticket, row["session"])["cap_bindings"], 1)

        def image(raw):
            return np.array(raw, np.uint8).reshape(row["extent"], order="F")

        history = {str(i): (p["command"], image(p["before"]), image(p["after"]))
                   for i, p in enumerate(row["pairs"], 1)}
        event = dict(action=decision["action"], before_ref="2")
        verify_selection(decision, event, history=history)
        claim = ticket["control"]["plan"]["shared_bindings"][0]
        self.assertEqual(len(claim["aliases"]), 1 if suffix else 2)
        self.assertEqual(claim.get("evidence"), "repeated_coordinate" if suffix else None)
        for field, fake in (("evidence", None if suffix else "repeated_coordinate"),
                            ("aliases", claim["aliases"] * 2), ("sources", ["1", "1"])):
            changed = deepcopy(decision)
            changed["adjacent_effect"]["control"]["plan"]["shared_bindings"][0][field] = fake
            with self.subTest(field=field), self.assertRaises(ValueError):
                verify_selection(changed, event, history=history)
        if suffix:
            command, before, _ = history["2"]
            with self.assertRaises(ValueError):
                verify_selection(decision, event, history=dict(history, **{"2": (command, before, before)}))
        for altered in ("method", "move", "source", "diagram", "downgrade"):
            changed = deepcopy(decision)
            candidate = changed["adjacent_effect"]
            plan = candidate["control"]["plan"]
            if altered == "method":
                plan["shared_bindings"][0]["proof"]["method"] = "direct"
            elif altered == "move":
                plan["rules"][0]["move"].reverse()
            elif altered == "source":
                plan["shared_bindings"][0]["sources"][0] = "not-yet-seen"
            elif altered == "diagram":
                candidate["category"]["bindings"].clear()
            else:
                candidate["category"] = None
            with self.subTest(altered=altered), self.assertRaises(ValueError):
                session = dict(row["session"], native_action_category=None) if altered == "downgrade" else row["session"]
                verify_ticket(candidate, session)
                verify_selection(changed, event, history=history)
