import json
import os
import unittest
from copy import deepcopy
from pathlib import Path

from scripts.v14_public_validation import semantic_digest
from tests.bench.v21_contrast_dimensions import ground_contrast, read_contrast


def guard(op="entry_count", shift=(1, 0), member=4, width=1, minimum=1, positive=True):
    code = dict(op=op, shift=list(shift), width=width, minimum=minimum, positive=positive, member=member)
    temporal = op == "command_count"
    definition = dict(name="contrast_" + semantic_digest(code), role="history" if temporal else "support",
                      unit="command" if temporal else "placement" if op.endswith("_offsets") else "pixel",
                      version=1, comparison="implies",
                      program=code, clock="command", frame="episode" if temporal else "subject",
                      phase="before", uses=["experiment", "plan", "predict", "verify"])
    return dict(kind="contrast_dimension", definition=definition)


class Contrast(unittest.TestCase):
    def test_peer_requires_whole_component_and_signed_distance(self):
        frame = [[4, 0, 0, 4, 4], [0, 0, 0, 0, 0]]
        support = [[3, 0, 4], [4, 0, 4]]

        def read(cells, **params):
            return read_contrast(guard("peer_edge", **params), frame, cells, [])

        self.assertIs(read(support, shift=(-1, 0), minimum=-3), True)
        self.assertIs(read(support, shift=(-1, 0), minimum=-2), False)
        self.assertIsNone(read(support[:-1]))
        self.assertIsNone(read(support, member=0))
        for bad in (dict(shift=(0, 0)), dict(shift=(1, 1)), dict(width=2), dict(minimum=False)):
            with self.assertRaises(ValueError):
                read(support, **bad)

    @unittest.skipUnless(os.environ.get("TDDE_PEER_CASE"), "Julia peer conditions")
    def test_derived_peer_on_unseen_binding(self):
        packet = json.loads(Path(os.environ["TDDE_PEER_CASE"]).read_bytes())
        self.assertTrue(packet["atoms"])
        for atom in packet["atoms"]:
            self.assertEqual(atom["definition"]["program"]["op"], "peer_edge")
            for name, label in (("first", True), ("other", False)):
                scene = packet[name]
                self.assertIs(read_contrast(atom, scene["frame"], scene["support"], []), label)
                self.assertIsNone(read_contrast(atom, scene["frame"], scene["support"][:-1], []))

    def test_public_boundary_and_origin(self):
        frame = [[1, 1, 4], [1, 1, 0], [0, 0, 0]]
        cells = [[x, y, 1] for x in range(2) for y in range(2)]

        def read(*args, **kwargs):
            return read_contrast(guard(*args, **kwargs), frame, cells, [])

        self.assertIs(read(), True)
        self.assertIs(read(minimum=2), False)
        self.assertIs(read(member=1), False)
        self.assertIs(read(shift=(-1, 0)), None)
        self.assertIs(read("first_contact", width=2), True)
        self.assertIs(read("first_contact", width=2, member=2), None)
        frame[0][0] = 3
        with self.assertRaises(ValueError):
            read()

    def test_scope_and_semantic_identity(self):
        for field, value in (("phase", "after"), ("frame", "other"), ("unit", "command"),
                             ("uses", ["predict"]), ("version", True), ("name", "else")):
            atom = deepcopy(guard())
            atom["definition"][field] = value
            with self.assertRaises(ValueError):
                read_contrast(atom, None, None, [])
        for atom in (guard("first_contact", shift=(2, 0)), guard(shift=(0, 0)),
                     guard("command_count", shift=(0, 0), member=7), guard(width=False)):
            with self.assertRaises(ValueError):
                read_contrast(atom, None, None, [])

    def test_placement_across_sections(self):
        frame = [[0] * 16 for _ in range(10)]
        frame[4][3] = frame[5][3] = 3
        frame[4][4] = frame[5][5] = 7
        support = [(3, 4, 3), (3, 5, 3)]

        def read(op, width, shift=(1, 0)):
            return read_contrast(guard(op, width=width, member=7, shift=shift), frame, support, [])

        self.assertIs(read("landing_offsets", 1), True)
        self.assertIs(read("landing_offsets", 2), True)
        self.assertIs(read("corridor_offsets", 2), False)
        frame[5][5], frame[4][5] = 0, 7
        self.assertIs(read("corridor_offsets", 2), True)
        self.assertIsNone(read("corridor_offsets", 4, (-1, 0)))
        with self.assertRaises(ValueError):
            read("landing_offsets", 2, (1, 1))

    def test_history_must_end_at_the_frozen_predecessor(self):
        atom = guard("command_count", shift=(0, 0), member=2, width=2)
        events = {i: dict(before_ref=i - 1, action=dict(id=i), completion="confirmed", event_id=i) for i in (0, 1, 2, 3)}
        levels = [0, 0, 0, 0]

        def read():
            return ground_contrast(atom, events, lambda i: dict(levels_completed=levels[i], game_id="g", guid="s",
                                   state="NOT_FINISHED", frame=[[[0]]]), 2, None, None)

        self.assertIs(read(), True)
        levels[2] = 1
        self.assertIsNone(read())
        levels[2] = 0
        events[1]["action"]["id"] = 7
        self.assertIsNone(read())
        events[1]["action"]["id"] = 0
        self.assertIsNone(read())
