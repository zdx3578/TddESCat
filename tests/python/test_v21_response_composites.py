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
