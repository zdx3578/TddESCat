from pathlib import Path
import json
import os
import unittest
from unittest.mock import patch

from tests.bench.v14_construction_process import guard_reader
from tests.bench.v21_contrast_dimensions import episode_commands
from tests.python.test_v21_contrast_dimensions import guard


class GuardHistory(unittest.TestCase):
    def setUp(self):
        self.events = {n: dict(action={"id": i}, before_ref=n-1, event_id=n, completion="confirmed")
                       for n, i in enumerate([0, 2, 3, 1])}
        self.views = [dict(state="NOT_FINISHED", frame=[[[0]], [[4]], [[0]]], game_id="g", guid="episode",
                           levels_completed=0, full_reset=False) for _ in self.events]
        self.atoms = [
            dict(kind="previous_public_action", id=3),
            dict(kind="public_action_suffix", actions=[2, 3]),
            guard("command_count", shift=(0, 0), member=2, width=2),
            dict(kind="previous_response_transient_color", color=4),
        ]

    def answers(self):
        with patch("tests.bench.v14_construction_process.public_response",
                   side_effect=lambda _, event: self.views[event["event_id"]]):
            read, *_ = guard_reader(None, self.events)
            return [read(atom, 3) for atom in self.atoms]

    def test_only_the_missing_interval_is_unknown(self):
        self.assertEqual(self.answers(), [True]*4)
        self.events[1]["action"]["id"] = 1
        self.assertEqual(self.answers(), [True, False, False, True])
        for action in (0, 7):
            self.events[1]["action"]["id"] = action
            self.assertEqual(self.answers(), [True, None, None, True])
        self.events[1]["action"]["id"] = 2
        for moment in (2, 3):
            for action in (0, 7):
                self.events[moment]["action"]["id"] = action
                self.assertEqual(self.answers(), [None]*4)
            self.events[moment]["action"]["id"] = 3 if moment == 2 else 1

    def test_nothing_borrowed_across_a_level_or_session_change(self):
        for modification in (dict(levels_completed=1), dict(guid="different"), dict(game_id="foreign"),
                             dict(frame=[[[0, 0]]]), dict(full_reset=True)):
            with self.subTest(modification=modification):
                original = self.views[2]
                self.views[2] = dict(original, **modification)
                self.assertEqual(self.answers(), [None]*4)
                self.views[2] = original
        self.views[0]["levels_completed"] = -1
        self.assertEqual(self.answers(), [True, None, None, True])

    def test_malformed_or_missing_history_cannot_disprove(self):
        self.atoms = [dict(kind="public_action_suffix", actions=s) for s in ([], [0, 3], [7, 3], [True, 3])]
        self.assertEqual(self.answers(), [None]*4)
        for prev in (1, 2, "missing"):
            self.events[1]["before_ref"] = prev
            self.assertIsNone(episode_commands(self.events, self.views.__getitem__, 2, 2))
        self.events[1]["before_ref"] = 0
        self.events[1]["completion"] = "sent"
        self.assertIsNone(episode_commands(self.events, self.views.__getitem__, 2, 2))

    def test_every_predecessor_is_confirmed_with_its_own_identity(self):
        for ref in (0, 1, 2):
            for field in ("completion", "event_id", "action"):
                if ref == 0 and field == "action":
                    continue
                with self.subTest(ref=ref, field=field):
                    value = self.events[ref].pop(field)
                    self.assertIsNone(episode_commands(self.events, self.views.__getitem__, 2, 2))
                    self.events[ref][field] = value

    @unittest.skipUnless(os.environ.get("TDDE_BP35_PREFIX"), "Optional archived BP35 receipts")
    def test_adjacent_isolated_commands_are_unreadable_from_originals(self):
        public = Path(os.environ["TDDE_BP35_PREFIX"])
        events = {p.stem: json.loads(p.read_bytes()) for p in (public / "events").glob("*.json")}
        read, *_ = guard_reader(public, events)
        first, second, later = (f"e-5930c4120e399e57-c{i:09}" for i in (78, 79, 80))
        self.assertEqual(events[first]["action"], {"id": 7})
        self.assertEqual(events[second]["action"], {"id": 7})
        self.assertEqual(events[second]["before_ref"], first)
        for ref in (first, second, later):
            for atom in [*self.atoms, dict(kind="previous_public_action", id=7)]:
                self.assertIsNone(read(atom, ref))


if __name__ == "__main__":
    unittest.main()
