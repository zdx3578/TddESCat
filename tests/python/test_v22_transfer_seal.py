"""The source checker must notice missing, re-ordered and retrospective evidence."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from tests.bench.v22_transfer_audit import check_plan, continuous, evidence, factor, packet, verify_study


def sample(game, last):
    for n, (cmd, x) in enumerate(zip((0, 1, 1), (3, 4, last), strict=True)):
        frame = [[0]*12 for _ in range(12)]
        for y in (2, 8):
            frame[y][x] = 3
        yield dict(event=f"{game}/{n}", action=[cmd, -1, -1], response=dict(
            game_id=game, guid="abc", levels_completed=0, full_reset=not cmd, frame=[frame],
            action_input=dict(id=cmd, data={}), state="NOT_FINISHED", available_actions=[1, 2]))


class SourceIntegrity(unittest.TestCase):
    def setUp(self):
        self.games = ["alpha-one", "beta-two", "target-old"]
        self.target = "target-new"
        self.raw = {g: list(sample(g, n)) for g, n in zip(self.games, (5, 4, 3), strict=True)}
        self.records = {g: evidence(g, self.raw[g])[0] for g in self.games}
        prior, rows = packet(self.target, self.games, self.records, "sealed")
        self.assertEqual(rows, [(0, 1, 0, 15, 1), (0, 1, 0, 15, 5)])
        self.plan = dict(packet=prior, conflicts=[2, 1])
        self.study = dict(games=self.games, records=self.records, plans={self.target: self.plan})

    def test_empty_and_other_revision(self):
        cold, rows = packet(self.target, self.games, self.records, "cold")
        self.assertFalse(rows or cold["table"] or cold["sources"])
        self.assertEqual(self.plan["packet"]["table"], [[0, 1, 0, 15, 0]])
        self.assertEqual(len(self.plan["packet"]["sources"]), 2)
        before = check_plan(self.plan, self.target, self.games, self.records)
        self.records["target-old"] = []
        self.assertEqual(before, check_plan(self.plan, self.target, self.games, self.records))
        self.assertEqual(before["disputed_rows"], 2)
        self.assertEqual(before["predictions"], 0)
        with self.assertRaises(ValueError):
            packet(self.target, ["target-third"], {}, "sealed")

    def test_independent_withdrawal(self):
        same = self.records[self.games[0]][0]["row"]
        disputed = self.records[self.games[1]][0]["row"]
        self.assertEqual(factor([same, disputed, same])[0][-1], 0)
        self.assertEqual(factor([same, same]), factor([same]))
        self.assertEqual(factor([same])[0][-1], 1)
        self.assertEqual(factor([]), [])

    def test_damaged_study(self):
        verify_study(self.study, self.games, [self.target], self.raw.get)
        for damage in ("future", "source", "colour", "command", "omitted", "witness", "wrong", "order", "unknown"):
            with self.subTest(damage=damage):
                data = deepcopy(self.study)
                role = data["records"][self.games[0]][0]
                plan = data["plans"][self.target]
                if damage == "future":
                    role["origin"] = role["event"]
                elif damage == "source":
                    plan["packet"]["sources"][0]["family"] = plan["packet"]["target"]
                elif damage == "colour":
                    role["v"] = 7
                elif damage == "command":
                    role["command"] = [2, -1, -1]
                elif damage == "omitted":
                    data["records"][self.games[1]] = []
                elif damage == "witness":
                    plan["conflicts"] = [1, 2]
                elif damage == "wrong":
                    plan["packet"]["table"][0][-1] = 1
                elif damage == "order":
                    data["games"].reverse()
                else:
                    plan["packet"]["answer"] = 1
                with self.assertRaises(ValueError):
                    verify_study(data, self.games, [self.target], self.raw.get)

    def test_cut_every_boundary(self):
        game = self.games[0]
        current = self.raw[game][1]["response"]
        command = (1, -1, -1)
        self.assertTrue(continuous(current, current, command))
        for change in (dict(levels_completed=1), dict(full_reset=True), dict(state="GAME_OVER"),
                       dict(guid="other"), dict(game_id="other"), dict(frame=[[[2]]])):
            self.assertFalse(continuous(current, dict(current, **change), command))
        for action in (0, 7):
            self.assertFalse(continuous(current, current, (action, -1, -1)))
        raw = self.raw[game]
        raw[1]["response"]["full_reset"] = True
        self.assertEqual(evidence(game, raw)[0], [])


if __name__ == "__main__":
    unittest.main()
