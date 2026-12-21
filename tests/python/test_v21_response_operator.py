from copy import deepcopy
from itertools import product
import unittest

from scripts.v21_read_routing import paid_rows, plan_order, decide, slot_route
from scripts.v21_response_operator import OperatorAudit, Screen, forecast, settle, attempt


class ResponseOperatorTest(unittest.TestCase):
    def test_verifier_binds_prediction_and_scores_all_omissions(self):
        session = dict(response_operator_version=1)
        batches = []
        history = []

        def scene(x, level=0):
            pixels = [[0]*8 for _ in range(5)]
            pixels[1][x] = pixels[2][x] = 3
            pixels[4][1:x+1] = [9]*x
            return dict(frame=[pixels], game_id="a", guid="g", levels_completed=level, state="NOT_FINISHED")

        prior = scene(6)
        for i, (x, level) in enumerate(((5, 0), (4, 0), (3, 0), (2, 1)), 1):
            event = dict(event_id=str(i), before_ref=str(i-1), action=dict(id=1))
            response = scene(x, level)
            if i == 3:
                response["frame"][-1][0][1] = 7
            current = Screen(prior["frame"][-1])
            p = forecast(history, event["before_ref"], current, (1, -1, -1))
            k = settle(p, event, prior, response)
            d = dict(query_batch=dict(transfer=False), response_operator=p)
            batches.append((session, d, dict(response_operator=k), event, prior, response))
            history.append((event["event_id"], (1, -1, -1), current, Screen(response["frame"][-1])))
            prior = response
        audit = OperatorAudit()
        for b in batches:
            audit.verify(*b)
        self.assertFalse(audit.history)
        checks = [b[2]["response_operator"] for b in batches]
        self.assertEqual([k["status"] for k in checks], ["abstained", "supported", "refuted", "boundary"])
        self.assertEqual(checks[2]["score"]["missed"], 1)
        for mutate in (
                lambda s, d, c: s.update(response_operator_version=True),
                lambda s, d, c: d.pop("response_operator"),
                lambda s, d, c: c.pop("response_operator"),
                lambda s, d, c: d["response_operator"].update(sources=["2"]),
                lambda s, d, c: d["response_operator"].update(command=[6, 0, 1]),
                lambda s, d, c: d["response_operator"]["parts"][0]["writes"].pop(),
                lambda s, d, c: c["response_operator"]["score"].update(correct=True),
                lambda s, d, c: c["response_operator"].update(status="refuted")):
            audit = OperatorAudit()
            audit.verify(*batches[0])
            test = deepcopy(batches[1])
            mutate(*test[:3])
            with self.assertRaises(ValueError):
                audit.verify(*test)
        OperatorAudit().verify({}, {}, {}, *batches[0][3:])

    def test_comparable_equality_rules_require_independent_validation(self):
        own = [1, 1, 2, 3, 3, 2, 3, 1]
        neighbour = own[1:] + own[:1]
        proposal = slot_route("a", own, neighbour, neighbour)
        self.assertIn(18, [p["mask"] for p in proposal["alternatives"]])
        self.assertFalse(proposal["other"])
        self.assertEqual(proposal["certified"], 18)
        self.assertFalse(proposal["order"]["swap"])
        self.assertEqual(proposal["order"]["accessed"], [3])
        own.extend([3, 3])
        neighbour = own[1:] + own[:1]
        proposal = slot_route("c", own, neighbour, neighbour)
        self.assertTrue(proposal["order"]["swap"])
        self.assertEqual(proposal["order"]["accessed"], [3, 3])
        self.assertIsNone(slot_route("b", [1, 2], [2, 1], [1, 2])["certified"])

    def test_complete_hidden_cases(self):
        for flat in product(range(4), repeat=4):
            known = [(x//2, x % 2) for x in flat]
            plan = plan_order(known, 2)
            if plan is None:
                self.assertEqual(len({t for k, t in known}), 1)
                continue
            values, targets = zip(*known)
            for missing in product(range(2), repeat=2):
                actual = max(len(paid_rows(values+ext, targets+missing))
                             for ext in product(range(3), repeat=2))
                self.assertEqual(decide(plan, missing.__getitem__)["swap"], actual < 4)

    def test_order_conflict_on_new_pairs(self):
        ring = [(0, 0), (0, 2), (2, 2), (2, 0)]

        def board(colors):
            pixels = [[0]*3 for _ in range(3)]
            for (x, y), c in zip(ring, colors):
                pixels[y][x] = c
            return Screen(pixels)

        a, b = board(range(1, 5)), board([2, 1, 4, 3])
        rows = [("x", (1, -1, -1), a, b)]
        self.assertEqual(attempt(rows, b, ring, 1, True)["status"], "order_conflict")
        self.assertEqual(forecast(rows, "x", b, (1, -1, -1))["status"], "partial")


if __name__ == "__main__":
    unittest.main()
