from copy import deepcopy
import unittest

from scripts.v21_response_operator import OperatorAudit, Screen, forecast, settle


def screen(x, shape):
    frame = [[0]*17 for _ in range(8)]
    for y, row in enumerate(shape, 2):
        frame[y][x:x+3] = row
    return Screen(frame)


def obs(value):
    return dict(frame=[value.pixels], state="NOT_FINISHED", game_id="test", guid="g", levels_completed=0)


class ResponseComposites(unittest.TestCase):
    def test_pose_overlap_and_provenance(self):
        for shape in ([[0, 4, 0], [4, 2, 4], [0, 4, 0]],
                      [[7, 7, 7], [7, 0, 7], [7, 7, 7]],
                      [[4, 3, 3]]*3):
            for shift in [1, 2, 4]:
                with self.subTest(shape=shape, shift=shift):
                    a, b, c = (screen(1+i*shift, shape) for i in range(3))
                    history = [("b", (2, -1, -1), a, b)]
                    plan = forecast(history, "b", b, (2, -1, -1), version=3)
                    event = dict(event_id="c", before_ref="b", action=dict(id=2))
                    result = settle(plan, event, obs(b), obs(c))
                    self.assertEqual(result["status"], "supported")
                    self.assertEqual([p["kind"] for p in plan["parts"]], ["rigid"])
                    self.assertEqual(plan["parts"][0]["support"], ["b"])
                    self.assertEqual(forecast([], "b", b, (2, -1, -1), version=3)["status"], "unseen")
                    verifier = OperatorAudit()
                    verifier.history = history.copy()
                    packet = (dict(response_operator_version=3),
                              dict(query_batch=dict(transfer=False), response_operator=plan),
                              dict(response_operator=result), event, obs(b), obs(c))
                    verifier.verify(*packet)
                    for key in ["pose", "support", "target", "writes"]:
                        damaged = deepcopy(packet)
                        damaged[1]["response_operator"]["parts"][0][key] = []
                        verifier.history = history.copy()
                        with self.assertRaises(ValueError):
                            verifier.verify(*damaged)
                    new = history+[("c", (2, -1, -1), b, b)]
                    conflict = forecast(new, "c", b, (2, -1, -1), version=3)
                    self.assertEqual(conflict["status"], "partial")

    def test_members_before_and_after_detachment(self):
        from scripts.v21_response_operator import encoded
        first, before = (screen(i, [[0, 4, 0], [4, 6, 4], [0, 4, 0]]) for i in (1, 5))
        blocked = deepcopy(before)
        blocked.pixels[3][10] = 8
        cmd = (2, -1, -1)
        history = [("b", cmd, first, before), ("u", (3, -1, -1), before, blocked)]
        old = forecast(history, "u", blocked, cmd, version=49)
        self.assertEqual([p["kind"] for p in old["parts"]], ["rigid"])
        plan = forecast(history, "u", blocked, cmd, version=50)
        self.assertEqual(plan["status"], "partial")
        local, whole = plan["parts"]
        self.assertEqual(whole["mode"], "unknown")
        self.assertEqual(whole["members"][0]["hypothesis"], local)
        self.assertTrue(whole["members"][0]["independent"])
        current = deepcopy(blocked)
        for x, y, previous, new in local["writes"]:
            self.assertEqual(current.pixels[y][x], previous)
            current.pixels[y][x] = new
        event = dict(event_id="e", before_ref="u", action=dict(id=2))
        result = settle(plan, event, obs(blocked), obs(current))
        self.assertIsNone(result["score"])
        self.assertEqual([p["status"] for p in result["parts"]], ["supported", "undecided"])
        self.assertEqual(result["parts"][1]["members"][0]["status"], "supported")
        isolated = forecast(history[:1], "b", before, cmd, version=50)
        part, = isolated["parts"]
        self.assertEqual(part["members"][0]["relation"], "covered")
        target = deepcopy(before)
        for x, y, _, new in part["writes"]:
            target.pixels[y][x] = new
        paid = settle(isolated, event, obs(before), obs(target))
        self.assertEqual(paid["status"], "supported")
        self.assertEqual(paid["score"]["correct"], len(part["writes"]))
        broken = settle(isolated, event, obs(before), obs(current))
        self.assertEqual(broken["status"], "refuted")
        self.assertTrue(broken["parts"][0]["members"][0]["reopen"])
        session = dict(response_operator_version=50)
        packet = dict(query_batch=dict(transfer=False), response_operator=plan)
        review = dict(response_operator=result)
        saved = encoded(plan)
        for key, value in (("relation", "covered"), ("independent", False), ("counterexample", "b")):
            fake = deepcopy(packet)
            fake["response_operator"]["parts"][1]["members"][0][key] = value
            audit = OperatorAudit()
            audit.history = history.copy()
            with self.assertRaisesRegex(ValueError, "Changed response operator"):
                audit.verify(session, fake, review, event, obs(blocked), obs(current))
        self.assertEqual(encoded(plan), saved)

    def test_retained_conflict_needs_earlier_equal_input(self):
        shape = [[4, 3, 3]]*3
        a, b = screen(1, shape), screen(3, shape)
        cmd = (2, -1, -1)
        plan = forecast([("b", cmd, a, b)], "b", b, cmd, version=50)
        body, = plan["parts"]
        self.assertEqual([m["counterexample"] for m in body["members"]], ["b", "b"])
        self.assertTrue(all(m["relation"] == "competing" for m in body["members"]))

    def test_julia_members(self):
        import json
        import os
        from pathlib import Path
        from scripts.v21_response_operator import encoded

        name = os.getenv("TDDE_COMPOSITE_MEMBERS")
        if not name:
            self.skipTest("Julia component and rigid-body declarations")
        data = json.loads(Path(name).read_bytes())
        first, before, blocked = (Screen(data[k]) for k in ("first", "before", "blocked"))
        cmd = (2, -1, -1)
        history = [("p1", cmd, first, before), ("p2", (3, -1, -1), before, blocked)]
        for n, key, verdict, end in [(1, "plain", "rejection", "split"), (2, "unknown", "answer", "partial")]:
            current = history[n-1][3]
            plan = forecast(history[:n], "p"+str(n), current, cmd, version=50)
            self.assertEqual(encoded(plan), encoded(data[key]))
            event = dict(event_id="opaque", before_ref=plan["before"], action=dict(id=2))
            result = settle(plan, event, obs(current), obs(Screen(data[end])))
            self.assertEqual(encoded(result), encoded(data[verdict]))
