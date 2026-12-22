import copy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_response_operator import Screen
from scripts.v21_timing_effects import TimingAudit, compare
from tests.bench.v21_timing_prefix import verify_step


class TimingEffects(unittest.TestCase):
    def test_unobserved_and_repeated_writes_are_distinct(self):
        write = (1, 3, 4, 2)
        extra = (1, 3, 4, 3)
        result = compare([{write}, {write, extra}, None], {write})
        self.assertEqual(result["pairs"], [dict(shared=1, confirmed=1, different=1), None, None])
        self.assertEqual(result["unexplained"], 0)
        self.assertIsNone(result["scores"][2])
        self.assertEqual(result["scores"][1]["missing"], 1)
        for version in (True, 2, "1", -1):
            with self.assertRaises(ValueError):
                TimingAudit.inputs(dict(timing_effect_version=version), {}, {}, True, 50)
        with self.assertRaises(ValueError):
            TimingAudit.inputs(dict(timing_effect_version=1), {}, {}, True, 50)
        with self.assertRaises(ValueError):
            TimingAudit.inputs({}, dict(timing_effects={}), {}, True, 50)

    @staticmethod
    def verify(archive):
        history = []
        audit = TimingAudit()
        groups = {}
        previous = None
        for i, row in enumerate(archive["wire"]):
            event = row["event"]
            groups[event["event_id"]] = row["group"]
            response = dict(frame=row["frames"], state="NOT_FINISHED", levels_completed=0, full_reset=False,
                            game_id="g", guid="s")
            if previous:
                screen = history[-1][3] if history else Screen(previous["frame"][-1])
                verify_step(audit, history, screen, archive["answers"][i-1], event, previous, response, groups)
            previous = response
        return audit.report()

    @unittest.skipUnless(os.getenv("TDDE_TIMING_OUT"), "requires Julia timing fixtures")
    def test_public_phase_and_group_reconstruction(self):
        samples = [json.loads(line) for line in Path(os.environ["TDDE_TIMING_OUT"]).read_bytes().splitlines()]
        verified = [self.verify(a) for a in samples]
        self.assertGreater(verified[0]["windows"]["overlapping_windows"], 0)
        self.assertGreater(verified[1]["windows"]["divergent_windows"], 0)
        self.assertGreater(verified[1]["models"]["lag"]["overlap"], 0)
        self.assertEqual(verified[-1]["windows"]["boundary"], 1)
        for change in (lambda a: a["contract"]["direct"].update(endpoint=None),
                       lambda a: a["contract"]["lag"].update(phases=[]),
                       lambda a: a["contract"]["cadence"]["sources"].pop(),
                       lambda a: a["contract"]["pool"].append(""),
                       lambda a: a["judgment"].update(control=True),
                       lambda a: a["judgment"]["origins"].pop(),
                       lambda a: a["judgment"]["phases"][0].update(unexplained=1)):
            item = copy.deepcopy(samples[0])
            change(item["answers"][-1])
            with self.assertRaises(ValueError):
                self.verify(item)
