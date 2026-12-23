from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_role_frontiers import FrontierAudit, reads
from scripts.v21_unclaimed import ObservationAudit
from tests.bench.v21_role_frontiers import verify


def picture(n, *, step=None):
    cells = [[0] * 18 for _ in range(7)]
    for x in range(1+n, 16):
        cells[2][x] = 3
    for x in range(1, 16):
        cells[4][x] = 5
    return dict(game_id="game", guid="session", frame=[cells], state="NOT_FINISHED", levels_completed=0,
                action_input=dict(id=(n if step is None else step) % 2+1, data={}), available_actions=[1, 2])


def step(n):
    return dict(event_id=f"e{n}", before_ref=f"e{n-1}", completion="confirmed", action=dict(id=n % 2+1),
                response_blob=f"r{n}", sequence=n)


def prepare(reader, n):
    event = step(n)
    return reader.predict(picture(n-1), event["before_ref"], event["action"])


def read(reader, n):
    event = step(n)
    return reader.settle(prepare(reader, n), picture(n-1), picture(n), event, event["event_id"])


class FrontierTests(unittest.TestCase):
    def test_roles_rebound_until_rejected(self):
        audit = FrontierAudit()
        read(audit, 1)
        self.assertEqual(prepare(audit, 2)["readings"][0]["mode"], "probe")
        for n in range(2, 7):
            row, = read(audit, n)["answers"]
            self.assertEqual(row["result"], "supported")
            self.assertTrue(row["check"]["split"])
            self.assertEqual(row["check"]["misses"], 0)
        self.assertEqual(row["independence"], "separate")
        frozen = prepare(audit, 7)
        bad = picture(7)
        bad["frame"][0][4][4] = 3
        payment = audit.settle(frozen, picture(6), bad, step(7), "e7")
        answer, = payment["answers"]
        self.assertEqual(answer["result"], "refuted")
        self.assertEqual(answer["check"]["misses"], 1)
        self.assertIn(answer["learned"]["definition"], audit.refuted)
        with self.assertRaises(ValueError):
            audit.settle(frozen, picture(6), bad, step(7), "e7")

    def test_sealed_forecast_and_coverage_required(self):
        original = FrontierAudit()
        read(original, 1)
        read(original, 2)
        f = prepare(original, 3)
        payment = read(deepcopy(original), 3)
        components = dict(frontier_forecast=f)
        prediction = dict(predicted_values=components, event_reads=reads(f))
        check = dict(coverage=dict(confirmation_group="e3"), role_frontiers=payment)

        def verify_record(ticket, frozen, result):
            deepcopy(original).verify(ticket, frozen, result, step(3), picture(2), picture(3))

        verify_record(components, prediction, check)
        for change in (lambda d, p, c: d.pop("frontier_forecast"),
                       lambda d, p, c: p.update(event_reads=[]),
                       lambda d, p, c: p["predicted_values"]["frontier_forecast"]["readings"][0]["roles"].pop(),
                       lambda d, p, c: d["frontier_forecast"]["readings"][0]["proof"]["groups"].reverse(),
                       lambda d, p, c: c["role_frontiers"]["answers"][0].update(result="refuted"),
                       lambda d, p, c: c["coverage"].update(confirmation_group="e2")):
            d, p, c = map(deepcopy, (components, prediction, check))
            change(d, p, c)
            with self.assertRaises(ValueError):
                verify_record(d, p, c)
        with self.assertRaisesRegex(ValueError, "Unversioned frontier"):
            ObservationAudit().verify(dict(unclaimed_version=8), dict(components, unclaimed_version=8),
                                      prediction, check, step(3), picture(2), picture(3))

    @unittest.skipUnless(os.getenv("TDDE_ROLE_FRONTIERS"), "needs public originals")
    def test_original_confirmations_and_disagreements(self):
        plan, capture = map(Path, os.environ["TDDE_ROLE_FRONTIERS"].split(os.pathsep))
        with capture.open() as stream:
            report = verify(plan, stream)
        self.assertEqual(len(report), len(json.loads(plan.read_bytes())["targets"]))
        self.assertGreater(sum(game["stats"]["separate_supported"] for game in report.values()), 0)
        self.assertGreater(sum(game["stats"]["probe_refuted"] for game in report.values()), 0)
        lines = []
        with capture.open() as stream:
            for line in stream:
                r = json.loads(line)
                if r["kind"] == "before" and r["payload"]["fronts"]:
                    r["payload"]["fronts"]["readings"][0]["roles"][0]["ink"] += 1
                    with self.assertRaisesRegex(ValueError, "frontier before"):
                        verify(plan, iter(lines+[json.dumps(r)]))
                    return
                lines.append(line)
        self.fail("Missing joint frontier")
