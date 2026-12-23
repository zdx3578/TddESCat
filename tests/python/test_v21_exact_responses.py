from collections import Counter
from copy import deepcopy
from fractions import Fraction
import json
import os
from pathlib import Path
import unittest

from scripts.v21_exact_responses import (
    ExactAudit, check_response_budget, distribution, integers, project,
)
from tests.bench.v21_exact_responses import verify


def step(n):
    action = dict(id=6, x=1, y=1) if n >= 3 else dict(id=n)
    return dict(event_id=f"e{n}", before_ref=f"e{n-1}", action=action,
                sequence=n, completion="confirmed", response_blob=f"r{n}")


def picture(n):
    frame = [[2, 0, 0], [0, 3, 3], [0, 0, n % 3]]
    echo = dict(id=n) if n < 3 else dict(id=6, data=dict(x=1, y=1))
    return dict(game_id="game", guid="session", action_input=echo, available_actions=[1, 2, 6],
                frame=[frame], levels_completed=0, state="NOT_FINISHED")


def read(reader, n, *, after=None, alias=None):
    event = step(n)
    prior = picture(n-1)
    ticket = reader.prepare(prior, event["before_ref"], event["action"])
    receipt = reader.settle(ticket, prior, after or picture(n), event, alias or event["event_id"])
    return ticket["contract"], receipt


class ExactResponses(unittest.TestCase):
    def test_marginal_and_group_payments(self):
        row = [2, 3, 5, 6, 1, 2]
        p = distribution(row, True)
        self.assertEqual(project(p, None), distribution(row, False))
        self.assertEqual(sum(project(p, False)), 1)
        self.assertEqual(p[2]/(p[1]+p[2]), Fraction(5, 8))
        self.assertEqual(integers(p), ["40", "21", "35", "88", "104"])
        audit = ExactAudit()
        cold, first = read(audit, 1)
        self.assertEqual(cold["prediction"]["masses"], ["1"]*4)
        self.assertEqual(first["status"], "initial")
        _, paid = read(audit, 2, alias="e1")
        self.assertEqual(paid["status"], "same_group")
        self.assertEqual(first["version"], paid["version"])
        _, missing = read(deepcopy(audit), 3, after=dict(picture(3), frame=[[[1]]]))
        self.assertIsNone(missing["overlap"])
        _, inside = read(deepcopy(audit), 3, after=dict(picture(3), frame=[[[0]*3 for _ in range(3)],
                                                                           *picture(3)["frame"]]))
        self.assertIs(inside["overlap"], True)
        contract, third = read(audit, 3)
        self.assertIs(third["overlap"], False)
        self.assertEqual(contract["prediction"]["samples"], 1)
        self.assertEqual(contract["reads"], ["e0", "e1", "e2"])
        self.assertNotEqual(third["weights"], first["weights"])
        later, _ = read(audit, 4)
        self.assertEqual(later["prediction"]["weights"], third["weights"])
        with self.assertRaises(ValueError):
            read(audit, 4)

    def test_boundaries_and_protocol(self):
        session = dict(frozen=False, exact_response_version=1, unclaimed_version=9, paid_check_version=1)
        check_response_budget(dict(max_ordinary_actions=4), session)
        for change in (dict(frozen=True), dict(exact_response_version=True),
                       dict(unclaimed_version=8), dict(paid_check_version=0)):
            with self.assertRaises(ValueError):
                check_response_budget(dict(max_ordinary_actions=4), dict(session, **change))
        for n in (None, 0, True, -1):
            with self.assertRaises(ValueError):
                check_response_budget(dict(max_ordinary_actions=n), session)
        audit = ExactAudit()
        read(audit, 1)
        read(audit, 2)
        with self.assertRaises(ValueError):
            audit.prepare(dict(picture(2), levels_completed=1), "e2", step(3)["action"])
        contract, payment = read(deepcopy(audit), 3)
        d = dict(exact_response_version=1, exact_response=contract["prediction"])
        p = dict(predicted_values=dict(exact_response=contract["prediction"]), event_reads=contract["reads"])
        c = dict(coverage=dict(confirmation_group="e3"), exact_response=payment)

        def review(d, p, c, s=session):
            deepcopy(audit).verify(s, d, p, c, step(3), picture(2), picture(3))

        review(d, p, c)
        with self.assertRaises(ValueError):
            review(d, p, c, {})
        with self.assertRaises(ValueError):
            review(dict(exact_response=d["exact_response"]), p, c, {})
        for mutate in (lambda d, p, c: d.pop("exact_response"),
                       lambda d, p, c: d.update(exact_response_version=True),
                       lambda d, p, c: p.update(event_reads=["e2"]),
                       lambda d, p, c: p["predicted_values"]["exact_response"]["masses"].pop(),
                       lambda d, p, c: d["exact_response"].update(weights=payment["weights"]),
                       lambda d, p, c: d["exact_response"]["rows"][0].pop(),
                       lambda d, p, c: d["exact_response"].update(samples=3),
                       lambda d, p, c: c["exact_response"].update(weights=["1"]*3),
                       lambda d, p, c: c["coverage"].update(confirmation_group="e2")):
            args = list(map(deepcopy, (d, p, c)))
            mutate(*args)
            with self.assertRaises(ValueError):
                review(*args)

    @unittest.skipUnless(os.getenv("TDDE_EXACT_RESPONSES"), "needs ordered response capture")
    def test_public_samples_and_changed_input(self):
        plan, capture = map(Path, os.environ["TDDE_EXACT_RESPONSES"].split(os.pathsep))
        with capture.open() as stream:
            report = verify(plan, stream)
        self.assertEqual(len(report), len(json.loads(plan.read_bytes())["targets"]))
        totals = sum((Counter(d["stats"]) for d in report.values()), Counter())
        self.assertEqual(totals["receipts"], sum(totals[k] for k in (
            "initial", "scored", "same_group", "isolated", "boundary", "unconfirmed")))
        for k in ("same_group", "unconfirmed", "scored", "changed", "consumed_versions", "click"):
            self.assertGreater(totals[k], 0)
        for model in ("flat", "pooled", "action", "context", "mixture"):
            self.assertEqual(totals["scored"], sum(t["loss"].get("response_"+model, {}).get("n", 0)
                                                   for t in report.values()))
        lines = []
        with capture.open() as stream:
            for line in stream:
                r = json.loads(line)
                if r["kind"] == "before" and r["payload"]["contract"]:
                    r["payload"]["contract"]["prediction"]["weights"][0] = "0"
                    with self.assertRaisesRegex(ValueError, "response before"):
                        verify(plan, iter(lines+[json.dumps(r)]))
                    return
                lines.append(line)
        self.fail("No forecast in recorded tests")
