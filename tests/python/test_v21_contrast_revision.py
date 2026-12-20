"""Independently check frozen commitments and their public receipt lineage."""

from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.check_v13_process import public_response
from scripts.v21_contrast_attribution import committed_inputs, frozen_versions, verify_contrast, verify_isolated_ranking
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
    def test_followup_uses_frozen_arms_and_actual_training_prefix(self):
        # A small hand-built receipt chain exercises the follow-up path even
        # when the official prefix never issues the same command again.
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        public = Path(temporary.name)
        (public/"blobs").mkdir()
        (public/"events").mkdir()
        frames = [[[1, 0]], [[0, 1]], [[1, 0]]]
        for i, frame in enumerate(frames):
            raw = json.dumps(dict(game_id="g", guid="s", state="NOT_FINISHED", levels_completed=0,
                                  available_actions=[1], frame=[frame])).encode()
            name = sha256(raw).hexdigest()
            (public/"blobs"/name).write_bytes(raw)
            event = dict(event_id=str(i), sequence=i+2, before_ref=str(i-1) if i else None,
                         response_blob=name, action=dict(id=int(i > 0)))
            (public/"events"/f"{i}.json").write_text(json.dumps(event))

        def freeze(i, model):
            verdict = dict(truth="unknown_truth", eligible=False, ports=[], outputs=[], partial=[])
            data = dict(model=model, port_revision=canonical([]), frame=frame_digest(frames[i]),
                        command=[1, -1, -1], question="q", history=[0, 1][:i+1], before=str(i), verdict=verdict,
                        bindings=[])
            return dict(data, commitment=canonical(data))

        def actual(i, packet):
            return dict(question="q", event=str(i+1), after=frame_digest(frames[i+1]), status="abstained",
                        commitment=packet["commitment"], local_checks=[])

        def comparison(i):
            return {"none": dict(packet=freeze(i, "without"), answer_changed=False, binding_changed=False)}
        old, new, next_full = freeze(0, "old"), freeze(0, "new"), freeze(1, "new")
        case = dict(old=old, explanation=new, rule="r", actual=actual(0, old), definitions={},
                    port_proofs={canonical([]): []}, comparison=comparison(0), later=[])
        ranking = dict(status="no_fitted_contrast")
        followup = dict(frozen=next_full, fresh=True, ranking=ranking, actual=actual(1, next_full),
                        comparison=comparison(1))
        stages = [dict(game="g", stage="old", sequence=3, rule="r", packets=dict(none=old)),
                  dict(game="g", stage="revision", case=case),
                  dict(game="g", stage="later", sequence=4, rule="r", ranking=ranking,
                       packets=dict(full=next_full, none=freeze(1, "without"))),
                  dict(game="g", stage="later_receipt", rule="r", record=followup)]
        summary = dict(game="g", public=str(public), version=2, report={}, cases=[dict(case, later=[followup])])
        self.check_prefix(summary, stages)
        followup["fresh"] = False
        with self.assertRaises(AssertionError):
            self.check_prefix(summary, stages)
        followup["fresh"] = True
        replaced = freeze(1, "retrained")
        # The new packet has a valid digest and matching answers but was
        # produced by a different model than the arm fitted on the conflict.
        stages[2]["packets"]["none"] = replaced
        followup["comparison"]["none"]["packet"] = replaced
        with self.assertRaises(AssertionError):
            self.check_prefix(summary, stages)

    def test_independent_effect_revisions_are_not_shared_by_joint_identity(self):
        full = dict(model="same", port_revision=canonical([{"support": ["e"]}]))
        prior = dict(model="same", port_revision=canonical([]))
        proofs = {full["port_revision"]: [{"support": ["e"]}], prior["port_revision"]: []}
        arms = {"none": dict(packet=prior)}
        versions = frozen_versions(full, arms, proofs)
        self.assertNotEqual(versions["full"], versions["none"])
        with self.assertRaisesRegex(ValueError, "port evidence"):
            frozen_versions(prior, arms, proofs)
        proofs[full["port_revision"]][0]["support"].clear()
        with self.assertRaisesRegex(ValueError, "port evidence"):
            frozen_versions(full, arms, proofs)

    def test_version_changes_and_repeated_proofs_do_not_change_an_answer(self):
        q = dict(query_ref="full", channel="a", port=1, guard="proven", value=[1, 0], holds=True)
        v = dict(truth="unknown_truth", eligible=False, partial=[q], ports=[], outputs=[None])
        full = dict(before="b", frame="s", history=[0], question="q", command=[1, -1, -1],
                    verdict=v, bindings=["a"])
        removed = dict(full, verdict=dict(v, partial=[dict(q, query_ref="new"), q]))
        arm = dict(packet=removed, answer_changed=False, binding_changed=False)
        verify_contrast(full, {"none": arm}, [])
        with self.assertRaisesRegex(ValueError, "extra ablation"):
            verify_contrast(full, {"none": arm}, ["derived"])
        with self.assertRaisesRegex(ValueError, "input"):
            verify_contrast(full, {"none": dict(arm, packet=dict(removed, history=[0, 4]))}, [])
        removed["verdict"]["partial"][0]["holds"] = False
        with self.assertRaisesRegex(ValueError, "contribution"):
            verify_contrast(full, {"none": arm}, [])
        arm["answer_changed"] = True
        removed["bindings"] = ["b"]
        with self.assertRaisesRegex(ValueError, "contribution"):
            verify_contrast(full, {"none": arm}, [])
        verify_contrast(full, {"none": dict(arm, binding_changed=True)}, [])

    def test_isolated_ranking_must_preserve_menu_and_recorded_command(self):
        source = [1, -1, -1]
        target = [2, -1, -1]
        full = dict(candidates=2, menu="both", selected=source, recorded_rank=1)
        other = dict(full, selected=target, recorded_rank=2, changed=True)
        def check(row):
            removed = {"none": row, "d": dict(full, changed=False)}
            r = dict(status="isolated_public_ranker", removed=removed, full=full)
            verify_isolated_ranking(r, ["d"], source, [1, 2])
        check(other)
        for bad in (dict(changed=False), dict(menu="other"), dict(recorded_rank=1),
                    dict(candidates=1), dict(selected=[3, -1, -1])):
            with self.assertRaises(ValueError):
                check(dict(other, **bad))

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
            self.assertNotIn(event["sequence"], events)
            events[event["sequence"]] = event
        version = summary.get("version", 1)
        self.assertIn(version, (1, 2))
        queries = [r for r in stages if r["stage"] in ("old", "later")]
        revised = {r["case"]["old"]["commitment"] for r in stages if r["stage"] == "revision"}
        cutoffs = {r["sequence"] for r in queries if r["stage"] == "old"
                   and r["packets"]["none"]["commitment"] in revised}
        inputs = committed_inputs(public, events, {r["sequence"] for r in queries}, cutoffs)
        revisions_by_rule = {}
        frozen = {}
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
                    self.assertEqual("port_revision" in packet, version == 2)
                    self.assertEqual(packet["history"], inputs[row["sequence"]][0])
                primary = packets["none" if row["stage"] == "old" else "full"]
                self.assertNotIn(primary["commitment"], commitments)
                frozen[primary["commitment"]] = row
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
            request = frozen[actual["commitment"]]
            key = (request["rule"], packet["question"])
            if row["stage"] == "revision":
                self.assertEqual(request["stage"], "old")
                self.assertEqual(request["rule"], case["rule"])
                full = case["explanation"]
                verify_packet(full, packet["before"], packet["command"], prior)
                self.assertEqual(full["history"], packet["history"])
                names = set(case["definitions"])
                proofs = case.get("port_proofs")
                self.assertEqual(proofs is not None, version == 2)
                versions = frozen_versions(full, case["comparison"], proofs) if version == 2 else None
                revisions_by_rule[key] = (names, set(inputs[request["sequence"]][1]), request["sequence"],
                                          proofs, versions)
            else:
                self.assertEqual(request["stage"], "later")
                self.assertEqual(request["rule"], row["rule"])
                names, seen, cutoff, proofs, versions = revisions_by_rule[key]
                self.assertGreater(request["sequence"], cutoff)
                self.assertIs(case["fresh"], packet["frame"] not in seen)
                seen.add(packet["frame"])
                full = packet
                if version == 2:
                    self.assertEqual(frozen_versions(full, case["comparison"], proofs), versions)
                self.assertEqual(request["packets"], {"full": full, **{
                    name: arm["packet"] for name, arm in case["comparison"].items()}})
                self.assertEqual(request["ranking"], case["ranking"])
                verify_isolated_ranking(case["ranking"], names, packet["command"], prior["available_actions"])
            verify_contrast(full, case["comparison"], names)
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
