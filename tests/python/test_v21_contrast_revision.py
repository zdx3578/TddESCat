"""Independently check frozen commitments and their public receipt lineage."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.check_v13_process import public_response
from tests.bench.v14_computation_process import action_key, canonical
from tests.bench.v14_policy_evidence import frame_digest


def verify_packet(packet, before, command, prior):
    plain = dict(packet)
    commitment = plain.pop("commitment")
    if canonical(plain) != commitment:
        raise ValueError("Changed pre-receipt commitment")
    if (packet["command"] != command or packet["before"] != before or
            frame_digest(prior["frame"][-1]) != packet["frame"]):
        raise ValueError("Changed action or predecessor")
    if command[0] == 7 and packet["history"]:
        raise ValueError("Isolated intervention borrowed history")


def verify_record(packet, actual, event, response):
    if (actual["commitment"] != packet["commitment"] or packet["question"] != actual["question"]
            or event["event_id"] != actual["event"] or packet["before"] != event["before_ref"]
            or packet["command"] != action_key(event["action"])
            or actual["after"] != frame_digest(response["frame"][-1])):
        raise ValueError("Settlement is not the committed question on the executed action")
    if not packet["verdict"]["eligible"] and actual["status"] != "abstained":
        raise ValueError("Abstention promoted to a forecast")
    refs = {item["query_ref"] for item in packet["verdict"]["partial"]}
    checks = actual["local_checks"]
    if ({row["query_ref"] for row in checks} != refs or
            any(row["joint_status"] != "unresolved" for row in checks)):
        raise ValueError("Independent readings changed their sources or established joint support")


class ContrastChecks(unittest.TestCase):
    def test_full_pointer_and_isolated_history(self):
        prior = dict(frame=[[[1, 2]]])
        packet = dict(before="before", command=[6, 1, 2], frame=frame_digest(prior["frame"][-1]), history=[2])
        frozen = dict(packet, commitment=canonical(packet))
        verify_packet(frozen, "before", [6, 1, 2], prior)
        with self.assertRaisesRegex(ValueError, "action"):
            verify_packet(frozen, "before", [6, 1, 3], prior)
        changed = deepcopy(frozen)
        changed["history"].append(1)
        with self.assertRaisesRegex(ValueError, "commitment"):
            verify_packet(changed, "before", [6, 1, 2], prior)
        isolated = dict(packet, command=[7, -1, -1])
        with self.assertRaisesRegex(ValueError, "Isolated"):
            verify_packet(dict(isolated, commitment=canonical(isolated)), "before", isolated["command"], prior)

    @unittest.skipUnless(os.environ.get("TDDE_CONTRAST_REVISION_AUDIT"), "set the ordered Julia audit stream")
    def test_original_receipt_stream(self):
        stages = []
        complete = 0
        with Path(os.environ["TDDE_CONTRAST_REVISION_AUDIT"]).open() as stream:
            for line in stream:
                row = json.loads(line)
                if row["stage"] != "summary":
                    stages.append(row)
                    continue
                self.check_prefix(row, stages)
                stages = []
                complete += 1
        self.assertFalse(stages)
        self.assertGreater(complete, 0)

    def check_prefix(self, summary, stages):
        public = Path(summary["public"])
        events = {}
        for path in (public/"events").glob("*.json"):
            event = json.loads(path.read_bytes())
            events[event["sequence"]] = event
        commitments = {}
        revisions = []
        later = []
        for row in stages:
            self.assertEqual(row["game"], summary["game"])
            if row["stage"] in ("old", "later"):
                event = events[row["sequence"]]
                before = event["before_ref"]
                prior_event = json.loads((public/"events"/(before+".json")).read_bytes())
                prior = public_response(public, prior_event)
                self.assertLess(prior_event["sequence"], event["sequence"])
                packets = row["packets"]
                for packet in packets.values():
                    verify_packet(packet, before, action_key(event["action"]), prior)
                primary = packets["none" if row["stage"] == "old" else "full"]
                commitments[primary["commitment"]] = (event, primary, prior)
                continue
            if row["stage"] == "revision":
                case = row["case"]
                actual, packet = case["actual"], case["old"]
                self.assertEqual(case["explanation"]["question"], packet["question"])
                self.assertEqual(case["explanation"]["before"], packet["before"])
                self.assertFalse(case["later"])
                self.assertEqual(set(case["comparison"]), {"none", *case["definitions"]})
                revisions.append(case)
            else:
                self.assertEqual(row["stage"], "later_receipt")
                case = row["record"]
                actual, packet = case["actual"], case["frozen"]
                self.assertIn(packet["question"], {r["old"]["question"] for r in revisions})
                later.append(case)
            event, committed, prior = commitments[actual["commitment"]]
            self.assertEqual(committed, packet)
            verify_record(packet, actual, event, public_response(public, event))
            for arm in case["comparison"].values():
                check = arm["packet"]
                self.assertEqual(check["question"], packet["question"])
                verify_packet(check, packet["before"], packet["command"], prior)
        self.assertEqual(revisions, [dict(case, later=[]) for case in summary["cases"]])
        self.assertCountEqual(later, [item for case in summary["cases"] for item in case["later"]])
