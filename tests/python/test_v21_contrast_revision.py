"""Independently check frozen commitments and their public receipt lineage."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.check_v13_process import public_response
from tests.bench.v14_computation_process import action_key, canonical
from tests.bench.v14_policy_evidence import frame_digest
from tests.bench.v14_program_process import components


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


def visible_displacements(frame):
    # The channel anchor uses independent minima on each axis. It need
    # not itself be occupied. Never pick an arbitrary matching component.
    by_anchor, by_template = {}, {}
    for cells in components(frame)[1].values():
        x = min(u for u, _ in cells)
        y = min(v for _, v in cells)
        key = f"translation-{x}-{y}"
        shape = frozenset((u-x, v-y, frame[v][u]) for u, v in cells)
        by_anchor.setdefault(key, []).append(((x, y), shape))
        by_template.setdefault(shape, []).append((x, y))
    return by_anchor, by_template


def verify_displacements(packet, checks, prior, response):
    claims = packet["verdict"]["partial"]
    by_ref = {item["query_ref"]: item for item in claims}
    if (len(by_ref) != len(claims) or len(checks) != len(claims) or
            {row["query_ref"] for row in checks} != set(by_ref)):
        raise ValueError("Repeated or missing displacement reading")
    if not claims:
        return
    origins, _ = visible_displacements(prior["frame"][-1])
    _, targets = visible_displacements(response["frame"][-1])
    for row in checks:
        q = by_ref[row["query_ref"]]
        channel = q["channel"]
        port = q["port"]
        if (row["joint_status"] != "unresolved" or row["channel"] != channel
                or type(port) is not int or not 1 <= port <= len(packet["bindings"])
                or packet["bindings"][port-1] != channel):
            raise ValueError("Independent readings changed their sources or established joint support")
        value = row["raw_value"]
        if value is not None:
            sources = origins.get(channel, [])
            if len(sources) != 1:
                raise ValueError("No unique anchor for partial motion")
            (x, y), shape = sources[0]
            ends = targets.get(shape, [])
            if len(ends) != 1:
                raise ValueError("No unique destination for partial motion")
            u, v = ends[0]
            if not all(type(i) is int for i in value) or value != [u-x, v-y]:
                raise ValueError("Measured displacement differs from public components")
        if q["holds"] is None:
            expected = "inapplicable" if q["guard"] == "disproven" else "unknown"
        elif value is None or q["value"] is None:
            expected = "unknown"
        else:
            expected = "supported" if (value == q["value"]) is q["holds"] else "refuted"
        if row["status"] != expected:
            raise ValueError("Wrong partial motion verdict")


def verify_motion_reading(packet, actual, prior, response):
    verdict = packet["verdict"]
    if (verdict["reason"] != "competing_measurement_successors" or verdict["eligible"]
            or actual["status"] != "abstained" or actual["binding"] != "unknown_truth"):
        raise ValueError("Joint promotion from independent component")
    origins, types = visible_displacements(prior["frame"][-1])
    _, targets = visible_displacements(response["frame"][-1])
    observed = 0
    for label, channel, expected in zip(actual["observed_ports"], packet["bindings"], verdict["outputs"], strict=True):
        if label == "unknown_truth":
            continue
        if not channel or not channel.startswith("translation-") or len(origins.get(channel, ())) != 1:
            raise ValueError("Unbound or nonmotion reading")
        (x, y), shape = origins[channel][0]
        if len(types[shape]) != 1 or len(targets.get(shape, ())) != 1:
            raise ValueError("Nonunique motion endpoint")
        u, v = targets[shape][0]
        if (not isinstance(expected, list) or len(expected) != 2 or not all(type(i) is int for i in expected)
                or label != ("proven" if [u-x, v-y] == expected else "disproven")):
            raise ValueError("Changed observed displacement")
        observed += 1
    if not observed:
        raise ValueError("No observed motion port")


def verify_record(packet, actual, event, response, prior):
    if (actual["commitment"] != packet["commitment"] or packet["question"] != actual["question"]
            or event["event_id"] != actual["event"] or packet["before"] != event["before_ref"]
            or packet["command"] != action_key(event["action"])
            or actual["after"] != frame_digest(response["frame"][-1])):
        raise ValueError("Settlement is not the committed question on the executed action")
    if not packet["verdict"]["eligible"] and actual["status"] != "abstained":
        raise ValueError("Abstention promoted to a forecast")
    verify_displacements(packet, actual["local_checks"], prior, response)


class ContrastChecks(unittest.TestCase):
    def test_meter_competition_never_grants_joint_support(self):
        prior = dict(frame=[[[0, 1, 0, 0]]])
        response = dict(frame=[[[0, 0, 1, 0]]])
        packet = dict(verdict=dict(reason="competing_measurement_successors", eligible=False,
                                   outputs=[None, [1, 0]]), bindings=["measurement-m", "translation-1-0"])
        actual = dict(status="abstained", binding="unknown_truth", observed_ports=["unknown_truth", "proven"])
        verify_motion_reading(packet, actual, prior, response)
        for bad in (dict(actual, status="supported"), dict(actual, binding="proven"),
                    dict(actual, observed_ports=["proven", "proven"]),
                    dict(actual, observed_ports=["unknown_truth", "disproven"])):
            with self.assertRaises(ValueError):
                verify_motion_reading(packet, bad, prior, response)
        with self.assertRaises(ValueError):
            verify_motion_reading(packet, actual, prior, dict(frame=[[[1, 0, 1, 0]]]))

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

    def test_recompute_motion_before_crediting_independent_checks(self):
        prior = dict(frame=[[[5, 0, 0]]])
        response = dict(frame=[[[0, 5, 0]]])
        claim = dict(query_ref="ref", port=1, channel="translation-0-0", holds=True, value=[1, 0])
        packet = dict(verdict=dict(partial=[claim]), bindings=[claim["channel"]])
        check = dict(query_ref="ref", channel=claim["channel"], raw_value=[1, 0],
                     status="supported", joint_status="unresolved")
        verify_displacements(packet, [check], prior, response)
        for checks in ([check, check], [dict(check, raw_value=[0, 0], status="refuted")],
                       [dict(check, status="refuted")], [dict(check, joint_status="established")],
                       [dict(check, channel="translation-1-0")]):
            with self.assertRaises(ValueError):
                verify_displacements(packet, checks, prior, response)
        with self.assertRaises(ValueError):
            verify_displacements(packet, [check], prior, dict(frame=[[[5, 0, 5]]]))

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
        readings = set()
        labels = []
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
            if row["stage"] == "motion_reading":
                actual = row["actual"]
                self.assertNotIn(actual["commitment"], readings)
                readings.add(actual["commitment"])
                event, packet, prior = commitments[actual["commitment"]]
                response = public_response(public, event)
                verify_record(packet, actual, event, response, prior)
                verify_motion_reading(packet, actual, prior, response)
                labels.extend(actual["observed_ports"])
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
            verify_record(packet, actual, event, public_response(public, event), prior)
            for arm in case["comparison"].values():
                check = arm["packet"]
                self.assertEqual(check["question"], packet["question"])
                verify_packet(check, packet["before"], packet["command"], prior)
        self.assertEqual(len(readings), summary["report"].get("meter_partial", 0))
        for label in ("proven", "disproven"):
            self.assertEqual(labels.count(label), summary["report"].get("motion_"+label, 0))
        self.assertEqual(revisions, [dict(case, later=[]) for case in summary["cases"]])
        self.assertCountEqual(later, [item for case in summary["cases"] for item in case["later"]])
