"""Directed predictions have their own evidence and never supply exploration."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from tests.bench.v22_transfer_audit import Target, digest
from tests.bench.v22_transfer_receipts import interface_band, score
from tests.bench.v22_transfer_review import check_game_usage
from tests.bench.v22_transfer_sequences import Sequences, directed


def frame(*sites, source=False):
    image = np.full((6, 8), 5, np.uint8)
    image[2, 1:-1] = 2 if source else 9
    image[2, list(sites)] = 7 if source else 3
    return image


def prefix(arm="sealed"):
    target = Target(dict(arm=arm, table=[]), "a"*64)
    for i, (a, b) in enumerate(zip("pq", "qr")):
        target.observe(frame(*range(5-i, 5), source=True), frame(*range(4-i, 5), source=True),
                       a, b, (6, 1, i), 0)
    target.boundary()
    target.observe(frame(), frame(6), "a", "b", (6, 0, 4), 1)
    return target


COMMAND = (6, 7, 3)


def question(target, event="b", image=None):
    values = target.sequence.assignments(frame(6) if image is None else image, event, COMMAND, 1)
    return [q[-1] for q in values]


def ticket(target):
    trials = question(target)
    trial, = trials
    changes = trial["changes"]
    items = [dict(slot=1, providers=["level"], changes=changes)]
    prior = digest([])
    library = target.checksum
    old = ["q", "r"]
    proof = dict(version=2, library=library, arm="sealed", before="b", command=COMMAND, active=digest(["b"]),
                 archived=old, levels=[], prior=prior, reads=trial["reads"], probe=None, trials=trials,
                 program=digest([library, old, []]), items=items, extra=changes, reasons=["bound"])
    return json.loads(json.dumps(dict(before="b", transport=proof, reads=proof["reads"], registration=None,
                                      coverage=None, generation=dict(removed=[], programs=dict(bindings=[], exterior=None)),
                                      forecast=dict(command=COMMAND, edits=[[0, *changes[0]]], expects_empty=False,
                                                    confirmed=[]),
                                      route=dict(commands=[(6, 2, 2), COMMAND], changed=False, target=[],
                                                 scores=[(0,), (0,)]))))


class SequenceChecks(unittest.TestCase):
    def test_local_witness_and_different_parameter(self):
        t = prefix()
        claim, = question(t)
        self.assertEqual(claim["changes"], [(5, 2, 9, 3)])
        self.assertEqual(claim["reads"], ["a", "b", "p", "q", "r"])
        self.assertEqual(claim["sources"], ["r"])
        self.assertEqual(claim["origins"], [(4, 2)])
        with self.assertRaises(ValueError):
            question(t, image=frame())
        self.assertEqual(claim["providers"], ["level"])
        self.assertEqual(claim["level"]["status"], 1)
        self.assertNotEqual(COMMAND[1:], (0, 4))
        self.assertFalse(question(t, "a"))
        self.assertFalse(list(t.sequence.assignments(frame(6), "b", (1, -1, -1), 1)))
        self.assertFalse(question(prefix("cold")))
        t.boundary()
        self.assertFalse(question(t))

    def test_missing_successor_is_negative_and_does_not_bridge_a_gap(self):
        t = prefix()
        t.observe(frame(6), frame(6), "b", "c", COMMAND, 1)
        t.observe(frame(6), frame(6, 4), "c", "d", COMMAND, 1)
        blocked, = question(t, "d", frame(6, 4))
        self.assertEqual((blocked["level"]["status"], blocked["level"]["blockers"]), (9, ["c"]))
        self.assertFalse(blocked["providers"] or blocked["changes"])
        s = Sequences()
        s.observe(frame(), frame(6), "p", "q", COMMAND, 0)
        s.observe(frame(6), frame(6, 5), "skipped", "r", COMMAND, 0)
        s.observe(frame(), frame(6), "a", "b", COMMAND, 1)
        self.assertEqual(list(s.assignments(frame(6), "b", COMMAND, 1)), [])

    def test_target_sufficiency_and_independent_wrong_mapping(self):
        t = prefix()
        t.observe(frame(6), frame(6, 5), "b", "c", COMMAND, 1)
        known, = question(t, "c", frame(6, 5))
        self.assertEqual((known["level"]["status"], known["target_sources"]), (10, ["c"]))
        self.assertFalse(known["changes"] or known["providers"])
        self.assertFalse(directed(frame(6), frame(5), "a", "b", COMMAND))

    def test_same_receipt_keeps_both_origins_and_negative_answer(self):
        s = Sequences()
        first = frame(source=True)
        first[3, 2:5] = 4
        left = first.copy()
        left[2, 5] = 7
        left[3, 3] = 8
        right = left.copy()
        right[2, 4] = 7
        s.observe(first, left, "p", "q", COMMAND, 0)
        s.observe(left, right, "q", "r", COMMAND, 0)
        s.boundary()
        s.observe(frame(), frame(6), "a", "b", COMMAND, 1)
        _, _, _, claim = next(s.assignments(frame(6), "b", COMMAND, 1))
        self.assertEqual(claim["sources"], ["r", "r"])
        self.assertEqual(claim["origins"], [(3, 3), (5, 2)])
        self.assertEqual((claim["level"]["status"], claim["peer"], claim["peer_origin"]), (3, "r", (5, 2)))
        self.assertFalse(claim["providers"] or claim["changes"])

    def test_frozen_audit_includes_negative_and_positive_sources(self):
        t = prefix()
        valid = ticket(t)

        def prepare(signed):
            return t.prepare(signed, "b", COMMAND, "base", frame(6), 1)

        self.assertIsNone(prepare(valid)["probe"])
        for key, value in (("reads", ["a", "b"]), ("sources", []), ("sources", ["future"]),
                           ("target_sources", ["r"]), ("origins", [[1, 0]]),
                           ("kind", "probe"), ("providers", ["game"])):
            changed = deepcopy(valid)
            changed["transport"]["trials"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                prepare(changed)
        for name, value in (("probe", dict(issued=True)), ("archived", ["q"]), ("extra", [])):
            changed = deepcopy(valid)
            changed["transport"][name] = value
            with self.subTest(name=name), self.assertRaises(ValueError):
                prepare(changed)
        t.boundary()
        with self.assertRaises(ValueError):
            prepare(valid)

    def test_other_family_is_required_for_game_credit(self):
        fixture = json.loads((ROOT/"tests/fixtures/v22_transfer.json").read_bytes())
        packet = fixture["packet"]
        proof = fixture["test"]["transport"]
        before = np.full((12, 12), 2, np.uint8)
        after = before.copy()
        before[[3, 7], 5] = 9
        after[[3, 7], 6] = 9
        paid = dict(status="settled", program=proof["program"], hits=0, added=0, confirmed=[True])
        counts, sides, groups = score(proof, before, after, True, paid)
        self.assertEqual((counts["game_queries"], counts["game_used"], counts["correct"]), (1, 1, 0))
        unknown, _, _ = score(proof, before, after, False, dict(status="boundary", program=proof["program"]))
        self.assertEqual((unknown["game_queries"], unknown["game_used"]), (1, 0))
        key = dict(game_key=proof["trials"][0]["game"]["key"], game=1)
        row = dict(groups=groups, valid=True, counts=counts, keys=[key])
        audit = dict(game="target-new", arm="sealed", providers=sides, counts=counts, rows=[row])
        self.assertEqual(check_game_usage(audit, packet), dict(game_queries=1, game_used=1))
        with self.assertRaises(ValueError):
            check_game_usage(audit, dict(packet, table=[]))
        with self.assertRaises(ValueError):
            check_game_usage(audit, dict(packet, sources=[dict(family=packet["target"])]))
        for bad in (dict(row, valid=False), dict(row, groups=groups*2),
                    dict(row, counts=dict(counts, game_queries=2)),
                    dict(row, keys=[dict(kind="continuation", game=2)])):
            with self.assertRaises(ValueError):
                check_game_usage(dict(audit, rows=[bad]), packet)

    def test_effects_already_made_by_local_or_reciprocal_sources(self):
        proof = ticket(prefix())["transport"]
        report = dict(status="settled", program=proof["program"], hits=1, added=1, confirmed=[True])
        before, after = frame(6), frame(6, 5)
        counts, domains, rows = score(proof, before, after, True, report)
        self.assertEqual((counts["continuation_added"], counts["interface_band_correct"]), (1, 1))
        self.assertEqual((counts["game_queries"], counts["game_used"]), (0, 0))
        self.assertEqual((domains["level"]["correct"], domains["game"]["queries"]), (1, 0))
        self.assertTrue(rows[0]["interface_band"])
        self.assertFalse(rows[0]["control_credit"] or counts["paid_exploration"] or counts["continuation_control"])
        before[3, 2] = 0
        self.assertFalse(interface_band(proof["trials"][0], before))
        before = frame(6)
        local, _, _ = score(dict(proof, extra=[]), before, after, True, dict(report, hits=0, added=0))
        self.assertFalse(local["continuation_added"] or local["interface_band_correct"])
        failed, _, _ = score(proof, before, before, True, dict(report, hits=0, confirmed=[False]))
        self.assertEqual((failed["continuation_wrong"], failed["interface_band_wrong"]), (1, 1))
        unknown, _, _ = score(proof, before, before, False, dict(status="boundary", program=proof["program"]))
        self.assertEqual(unknown["continuation_unknown"], 1)
        self.assertFalse(unknown["continuation_correct"] or unknown["continuation_wrong"])
        other = deepcopy(proof["trials"][0])
        del other["kind"]
        other["game"]["status"] = 1
        proof["trials"].append(other)
        proof["items"].append(dict(proof["items"][0], slot=2, providers=["game"]))
        shared, sides, _ = score(proof, before, after, True, dict(report, confirmed=[True, True]))
        self.assertEqual(shared["correct"], 1)
        self.assertEqual((shared["game_queries"], shared["game_used"]), (1, 1))
        self.assertFalse(shared["continuation_added"] or sides["game"]["correct"] or sides["level"]["correct"])


if __name__ == "__main__":
    unittest.main()
