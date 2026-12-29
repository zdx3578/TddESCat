"""Discover finite command regions from crossed public replies."""
import unittest

from scripts.v22_command_regions import discover, measure, withdraw


def examples(*, blocked=False):
    frame = [[2]*5 for _ in range(5)]
    a = [row[:] for row in frame]
    a[0][0] = 5
    b = [row[:] for row in frame]
    b[2][1] = 1
    arms = [dict(command=[6, 0, 0], frames=[frame])]
    for x, y in ((1, 1), (1, 3), (3, 1)):
        arms.append(dict(command=[6, x, y], frames=[a, frame]))
    arms.extend([dict(command=[6, 0, 3], frames=[b]), dict(command=[6, 0, 4], frames=[b])])
    if blocked:
        arms.append(dict(command=[6, 2, 2], frames=[frame]))
    commands = [r["command"] for r in arms]
    return dict(frame=frame, arms=arms), dict(frame=frame, exclude=commands, menu=[6])


class CommandTrials(unittest.TestCase):
    def test_discover_hidden_window_after_endpoint_loss(self):
        panel, query = examples()
        plan = discover(panel, query)
        self.assertEqual(plan["quotient"]["classes"], 3)
        self.assertEqual(plan["quotient"]["blocks"], 2)
        self.assertEqual(plan["quotient"]["conflicts"], 1)
        rows = {tuple(r["command"]): r for r in plan["proposals"]}
        self.assertEqual(rows[(6, 3, 3)]["kind"], "product")
        self.assertEqual(rows[(6, 2, 2)]["kind"], "interval")
        self.assertEqual(rows[(6, 3, 0)]["kind"], "neighbor")
        self.assertTrue(set(map(tuple, query["exclude"])).isdisjoint(rows))
        actual = {(6, 3, 3): panel["arms"][1]["frames"]}
        score = measure(plan, query["frame"], actual)
        self.assertEqual(score["endpoint"], 1)
        self.assertEqual(score["window"], 1)
        self.assertEqual(score["old_endpoint"], 1)
        self.assertEqual(score["old_window"], 0)
        score = measure(plan, query["frame"], {(6, 3, 3): [panel["frame"]]})
        self.assertEqual((score["endpoint"], score["window"], score["regressed"]), (1, 0, 1))

    def test_block_crossed_closure_and_withdraw_role(self):
        panel, query = examples(blocked=True)
        proposal = discover(panel, query)
        self.assertNotIn([6, 3, 3], [r["command"] for r in proposal["proposals"]])
        self.assertTrue(any(c["blocked"] for c in proposal["classes"]))
        panel, query = examples()
        plan = discover(panel, query)
        rows = {tuple(r["command"]): r for r in plan["proposals"]}
        changed = withdraw(plan, rows[(6, 3, 3)], plan["events"][3:4])
        self.assertEqual(changed["status"], "closed")
        self.assertEqual(measure(plan, query["frame"], {(6, 3, 3): None})["unknown"], 1)
        self.assertRaises(ValueError, discover, dict(panel, labels=[1]), query)
        self.assertRaises(ValueError, discover, panel, dict(query, exclude=[]))
        self.assertRaises(ValueError, discover, dict(panel, arms=panel["arms"]+[panel["arms"][0]]), query)

    def test_hidden_phase_and_retractions_replay_from_public_answers(self):
        from scripts.v22_region_trials import scores, challenges
        panel, query = examples()
        plan = discover(panel, query)
        frames = panel["arms"][1]["frames"]
        interior = {tuple(row["command"]): frames for row in plan["proposals"] if row["kind"] != "neighbor"}
        results = scores(plan, query["frame"], interior)
        self.assertEqual(results["total"]["window"], len(interior))
        self.assertEqual(results["total"]["old_window"], 0)
        self.assertEqual(results["total"]["temporal"], len(interior))
        self.assertEqual(set(results["by_kind"]), {"product", "interval"})
        verified = challenges(plan, interior)
        self.assertEqual(verified["checks"]["all_withdrawn"], len(interior))
        self.assertGreater(verified["checks"]["closed"], 0)
        self.assertGreater(verified["checks"]["rebound"], 0)
        for row in plan["proposals"]:
            self.assertRaises(ValueError, withdraw, plan, row, ["bogus"])
        self.assertRaisesRegex(ValueError, "unregistered", measure, plan, query["frame"], {(6, 1, 1): frames})
        self.assertRaisesRegex(ValueError, "precondition", measure, plan, [[1]], interior)
        self.assertRaisesRegex(ValueError, "answer", discover, panel, dict(query, outcomes=frames))

    def test_multiple_adjacent_explanations_remain_disputed(self):
        panel, query = examples()
        frame = panel["frame"]
        c = [row[:] for row in frame]
        c[0][1] = 4
        arms = [*panel["arms"], dict(command=[6, 4, 3], frames=[c]), dict(command=[6, 4, 4], frames=[c])]
        given = dict(query, exclude=[a["command"] for a in arms])
        plan = discover(dict(panel, arms=arms), given)
        disputed = {tuple(row["command"]): row["options"] for row in plan["disputed"]}
        self.assertIn((6, 3, 3), disputed)
        self.assertNotIn([6, 3, 3], [r["command"] for r in plan["proposals"]])
        self.assertEqual(len(disputed[(6, 3, 3)]), 2)
