"""Observer handoff tests with archived public images and existing Julia contract exports."""
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import gzip
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
from types import SimpleNamespace
import unittest

import numpy as np

from scripts.v22_health import identity
from scripts.v22_health_review import Review, batch_health
from scripts.v22_health_watch import describe, snapshots
from scripts.v22_live_health import LiveHealth, feedback, root_for
from scripts.v22_operational import audit_domain
from scripts.v22_receipts import prediction, window_edges
from scripts.v22_step_readings import assess_claims, layers, read_step, score_programs
from tddesc_tools.public_run import atomic_json
from tddesc_tools.window_observer import PublicWindowObserver

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT/"tests/fixtures"


def digest(raw):
    return sha256(raw).hexdigest()


def write_json(path, value):
    raw = json.dumps(value).encode()
    path.write_bytes(raw)
    return digest(raw)


def contract(events, public, game, maximum, *, scorecard=False):
    """Package historical dispatches as protocol test inputs. No SDK calls or policy outputs."""
    previous = None
    previous_blob = None
    prior = None
    guid = "historical-test-input"
    if scorecard:
        result = json.dumps(dict(card_id="test-card")).encode()
        (public/"blobs"/digest(result)).write_bytes(result)
        write_json(public/"commands/c000000001.json", dict(command_id="c000000001", sequence=1, before_ref=None,
            kind="open_scorecard", path="/api/scorecard/open", completion="confirmed", http_status=200,
            request_body="{}", request_sha256=digest(b"{}"), response_blob=digest(result)))
    for sequence, issue in enumerate(events, 2 if scorecard else 1):
        reply, _ = next(events), next(events)
        data = dict(reply["value"], guid=guid, game_id=game)
        blob = json.dumps(data).encode()
        ref = f"c{sequence:09d}"
        event_id = "e-"+digest(guid.encode())[:16]+"-"+ref
        launched = issue["kind"] == "dispatch"
        binding = issue["value"].get("action", [0, -1, -1])
        action = dict(id=binding[0])
        if action["id"] == 6:
            action.update(x=binding[1], y=binding[2])
        body = json.dumps(dict(action, game_id=game))
        if scorecard and not launched:
            body = json.dumps(dict(card_id="test-card", game_id=game))
        command = dict(command_id=ref, event_id=event_id, sequence=sequence, expected_game_id=game,
                       expected_guid=guid, request_body=body, request_sha256=digest(body.encode()),
                       before_ref=previous, response_blob=digest(blob), completion="confirmed",
                       kind="action" if launched else "reset", path="/api/cmd/"+("ACTION"+str(binding[0]) if launched else "RESET"))
        event = dict(event_id=event_id, before_ref=previous, command_ref=ref, completion="confirmed", sequence=sequence,
                     action=action, version_refs=dict(game=game), intervention_group=guid,
                     request_sha256=command["request_sha256"], response_blob=digest(blob),
                     frame_count=len(data["frame"]), frame_shapes=[[64, 64] for _ in data["frame"]])
        decision = None
        if launched:
            original = issue["value"]["decision"]
            local, final = (set(map(tuple, original[name])) for name in ("edits", "composed"))
            def wire(edits):
                return [[0, *entry] for entry in sorted(edits)]
            ticket = dict(before=previous, forecast=dict(command=binding, edits=wire(final), expects_empty=False),
                          generation=dict(proposed=wire(final-local), removed=wire(local-final),
                                          ordered=dict(windows=[], status="unknown_net")),
                          registration=None, transport=None)
            decision = dict(command_id=ref, action=action, before_ref=previous, adjacent_effect=ticket)
            dispatch = dict(format="public-action-dispatch/v1",
                            decision_sha256=write_json(public/"decisions"/(ref+".json"), decision),
                            prediction_sha256=write_json(public/"predictions"/(ref+".json"),
                                dict(action=action, created_before_command=dict(command_id=ref, sequence=sequence))),
                            before_frame_sha256=digest(np.array(prior["frame"][-1], dtype=np.uint8).tobytes(order="F")),
                            before_response=previous_blob)
            command["dispatch"] = event["dispatch"] = dispatch
        (public/"blobs"/digest(blob)).write_bytes(blob)
        write_json(public/"commands"/(ref+".json"), command)
        write_json(public/"events"/(event_id+".json"), event)
        yield event, decision, prior, data
        previous, previous_blob, prior = event_id, digest(blob), data
        if issue["number"] >= maximum:
            return


class LiveHealthTests(unittest.TestCase):
    def setUp(self):
        self.public = Path(self.enterContext(TemporaryDirectory()))/"public"
        for directory in ("events", "commands", "predictions", "decisions", "blobs", "learning"):
            (self.public/directory).mkdir(parents=True)
        config = ROOT/"config/v22_public25.toml"
        archive = config.parent/tomllib.loads(config.read_text())["tests"]["archive"]
        self.game = "sc25-f9b21a2f"
        self.source = archive/"public"/(self.game+".jsonl.gz")
        (self.public/"agent.toml").write_text('[environment]\ngame_id="'+self.game+'"\n')
        write_json(self.public/"learning/session.json", dict(self_diagnosis_version=3, common_action_version=56))
        self.enterContext(redirect_stdout(StringIO()))

    def feed(self, limit=14):
        stream = self.enterContext(gzip.open(self.source))
        return contract(map(json.loads, stream), self.public, self.game, limit)

    def test_confirmed_scorecard_before_first_reset_only(self):
        stream = self.enterContext(gzip.open(self.source))
        packets = list(contract(map(json.loads, stream), self.public, self.game, 2, scorecard=True))
        observer = PublicWindowObserver(self.public, atomic_json)
        observer.observe(final=True)
        self.assertIsNone(observer.last_error)
        self.assertIsNone(observer.health.fault)
        self.assertEqual((observer.health.sequence, observer.health.monitor.steps), (4, 2))
        replay = LiveHealth(self.public, None, self.game, 5, verify=True)
        for packet in packets:
            replay.consume(*packet)
        self.assertEqual(replay.chain, observer.health.chain)
        path = self.public/"commands/c000000001.json"
        opening = json.loads(path.read_bytes())
        other = json.dumps(dict(card_id="other")).encode()
        (self.public/"blobs"/digest(other)).write_bytes(other)
        for field, value in dict(kind="reset", sequence=2, completion="sent", request_sha256="0"*64,
                                 response_blob=digest(other), event_id="hidden").items():
            write_json(path, dict(opening, **{field: value}))
            with self.subTest(field=field), self.assertRaises(ValueError):
                LiveHealth(self.public, None, self.game, 5, verify=True).consume(*packets[0])
        write_json(path, opening)
        with self.assertRaises(ValueError):
            LiveHealth(self.public, None, self.game, 5, verify=True).consume(*packets[1])
        probe = LiveHealth(self.public, None, self.game, 5, verify=True)
        probe.consume(*packets[0])
        with self.assertRaises(ValueError):
            probe.consume(*packets[2])

    def test_every_archived_final_public_action(self):
        # Only local and final forecasts survive in this archive. Do not credit intermediate stages.
        originals = sorted(self.source.parent.glob("*.jsonl.gz"))
        self.assertEqual(len(originals), 25)
        totals = Counter()
        for source in originals:
            game = source.name.split(".")[0]
            with self.subTest(game=game), TemporaryDirectory() as tmp, gzip.open(source) as stream:
                public = Path(tmp)/"public"
                for directory in ("events", "commands", "predictions", "decisions", "blobs", "learning"):
                    (public/directory).mkdir(parents=True)
                (public/"agent.toml").write_text('[environment]\ngame_id="'+game+'"\n')
                write_json(public/"learning/session.json", dict(self_diagnosis_version=3, common_action_version=56))
                observer = PublicWindowObserver(public, atomic_json)
                for event, _, _, _ in contract(map(json.loads, stream), public, game, 50):
                    observer.observe()
                    if observer.health.sequence != event["sequence"]:
                        observer.ingest_receipts(final=True)
                    self.assertIsNone(observer.health.fault)
                    self.assertEqual(observer.health.sequence, event["sequence"])
                observer.observe(final=True)
                self.assertIsNone(observer.last_error)
                root = root_for(public)
                latest = json.loads((root/"latest.json").read_bytes())
                self.assertEqual((latest["steps"], len(list(root.glob("step-*.json")))), (50, 50))
                totals.update(latest["totals"])
        metrics = ("issued", "continuous", "final_multi", "local_multi_exact", "final_multi_exact",
                   "local_to_final_multi_gain", "local_to_final_multi_loss", "final_multi_worsening_twice")
        self.assertEqual([totals[key] for key in metrics], [1250, 1235, 717, 324, 564, 242, 2, 2])
        self.assertEqual([totals["final_multi_error_"+kind] for kind in ("silent", "partial", "overwritten", "mixed")],
                         [64, 64, 11, 14])
        groups = ("first_action", "new_parameter", "known_command_new_input", "same_query")
        self.assertEqual([(totals[name+"_multi_exact"], totals[name+"_multi"]) for name in groups],
                         [(5, 75), (75, 107), (471, 522), (13, 13)])

    def test_published_before_window_and_independent_recheck(self):
        observer = PublicWindowObserver(self.public, atomic_json)
        root = root_for(self.public)
        items = []
        for event, decision, prior, data in self.feed():
            items.append((event, decision, prior, data))
            observer.observe(final=False)
            if decision:
                observer.ingest_receipts(final=True)  # include same-timestamp file systems
                latest = json.loads((root/"latest.json").read_bytes())
                self.assertEqual(latest["steps"], event["sequence"]-1)
                self.assertEqual(latest["last_receipt"], event["event_id"])
        observer.observe(final=True)
        self.assertIsNone(observer.last_error)
        self.assertIsNone(observer.health.fault)
        original = (root/"latest.json").read_bytes()
        self.assertEqual(list(snapshots(self.public.parent)), [root/"latest.json"])
        self.assertIn("最终多格", describe(json.loads(original)))
        self.assertIn("Full-Frame Reconstruction", describe(json.loads(original), "23"))
        special = json.loads((root/"step-000014.json").read_bytes())
        self.assertEqual(special["counts"]["local_to_final_multi_loss"], 1)
        self.assertEqual(special["details"]["layers"]["final"]["omitted"], 4)
        self.assertTrue(any(row["metric"] == "preserve_local_multi" for row in special["feedback"]))
        resumed = PublicWindowObserver(self.public, atomic_json, recovered=True)
        resumed.observe(final=True)
        self.assertIsNone(resumed.health.fault)
        self.assertEqual((root/"latest.json").read_bytes(), original)
        audit = Review(self.public, 5)
        expected = Counter()
        for event, decision, prior, data in items:
            if not decision:
                audit.check(event, decision, None, prior, data, None)
                continue
            truth, windows, restored = window_edges(prior, data)
            _, baseline = prediction(decision["adjacent_effect"], truth)
            independent = dict(event=event["event_id"], step=event["sequence"]-1,
                               decision=event["dispatch"]["decision_sha256"], boundary="continuous",
                               changes=windows, restored=restored, prediction=baseline, payments=[])
            expected.update(continuous=1, restored=restored)
            audit.check(event, decision, dict(adjacent_effect=dict(ordered=dict(status="unknown"))), prior, data,
                        SimpleNamespace(rows=[independent], uses=[]))
        summary = dict(game=self.game, actions=14, counts=expected)
        report = audit.finish(summary)
        self.assertEqual(report["chain"], json.loads(original)["chain"])
        self.assertEqual(batch_health([dict(health=report, game=self.game, receipts=summary)])["totals"]["issued"], 14)
        write_json(root/"step-000014.json", dict(special, step=3))
        reread = PublicWindowObserver(self.public, atomic_json, recovered=True)
        with redirect_stderr(StringIO()) as errors:
            reread.observe(final=True)
        self.assertIn("changed recovered step", errors.getvalue())
        self.assertEqual(json.loads((root/"latest.json").read_bytes())["status"], "monitor_gap")

    def test_growth_is_visible_before_concluding_benefit(self):
        for adopted, expected in ((0, "growing_without_scored_use"), (1, "growing_with_lower_rate")):
            observer = LiveHealth(self.public, atomic_json, self.game, 5)
            for step in range(1, 11):
                counts = Counter(final_multi=1, final_multi_exact=int(step <= 5), program_compared=adopted)
                observer.recent.append((step, counts))
                result = observer.watch_size(step, dict(endpoint_rules=step, member_rules=0), counts)
                if step < 10:
                    self.assertEqual(result["state"], "insufficient")
            self.assertEqual(result["state"], expected)
            message, = feedback(dict(step=10, signals={}, details=dict(capacity_watch=result)))
            self.assertEqual((message["origin"], message["trend"]), (1, expected))
            observer.clear()
            self.assertFalse(observer.recent)

    def test_dense_replay_stops_bad_step_before_feedback(self):
        from unittest.mock import patch

        rows = list(self.feed(2))
        observer = LiveHealth(self.public, atomic_json, self.game, 5)
        observer.consume(*rows[0])
        from scripts.v22_step_readings import read_step

        def broken(*args):
            result = read_step(*args)
            result[1]["contact_correct"] += 1
            return result

        with patch("scripts.v22_live_health.read_step", side_effect=broken):
            with self.assertRaisesRegex(ValueError, "foundation count contact_correct"):
                observer.consume(*rows[1])
        self.assertEqual(observer.monitor.steps, 0)
        self.assertIsNone(observer.last_check)

    def test_gap_and_altered_prediction_cannot_resume(self):
        rows = list(self.feed(3))
        observer = LiveHealth(self.public, atomic_json, self.game, 5)
        observer.consume(*rows[0])
        with self.assertRaises(ValueError):
            observer.consume(*rows[2])
        decision = rows[1][1]
        decision["before_ref"] = "other"
        with self.assertRaises(ValueError):
            observer.consume(*rows[1])
        self.assertEqual(observer.monitor.steps, 0)

    def test_transport_and_view_not_credited_to_member(self):
        before = np.asarray([[0, 1, 2, 3]])
        ticket = dict(forecast=dict(edits=[[0, 0, 0, 0, 5], [0, 1, 0, 1, 2], [0, 2, 0, 2, 3]]),
                      generation=dict(removed=[[0, 3, 0, 3, 6]], proposed=[[0, 0, 0, 0, 4]]),
                      registration=dict(changes=[[0, 0, 4, 5]]), transport=dict(extra=[[2, 0, 2, 3]]))
        outputs, _ = layers(ticket, before)
        self.assertEqual(outputs["local"], {(3, 0, 3, 6), (1, 0, 1, 2)})
        self.assertEqual(outputs["generated"], {(0, 0, 0, 4), (1, 0, 1, 2)})
        ticket["registration"]["changes"][0][-1] = 4
        with self.assertRaises(ValueError):
            layers(ticket, before)

    def test_program_aliases_and_restored_holds(self):
        sample = json.loads((FIXTURES/"v22_scoped_programs.json").read_bytes())
        decision = sample["decision"]
        before, after = [np.array(frame["frame"][-1]) for frame in sample["frames"]]
        counts, rows = score_programs(decision, decision["scoped_uses"]["applications"], before, after, {(1, 0, 1, 2)})
        self.assertEqual((counts["applications"], counts["program_compared"], counts["program_hits"]), (4, 3, 3))
        self.assertEqual(len(rows), 3)

    def test_one_response_cannot_confirm_itself_and_control_is_separate(self):
        case = json.loads((FIXTURES/"v22_admission.json").read_bytes())
        proof = audit_domain(**case, before="u", menu=[1, 2, 5, 6, 7])
        report = case["report"]
        offer = report["offers"][0]
        supplier = offer["supplier"]
        targets = [list(item) for item in proof[supplier]["targets"]]
        self.assertEqual(identity(targets), offer["target"])
        cmd = offer["command"]
        claim = dict(kind="operational", command=cmd, targets=targets, supplier=supplier, slot=1,
                     question=offer["question"])
        frozen = dict(primary=supplier, changed_by_supplier=True, claims=[claim])
        before = np.array(case["frame"])
        after = before.copy()
        for column, row, _, colour in targets:
            after[row, column] = colour
        laws = {}
        outcomes = []
        for number, actual in enumerate((after, before, after), 1):
            outcomes.append(assess_claims(report, frozen, cmd, 0, before, actual, set(), False, laws, number)[0])
        self.assertEqual(outcomes[0]["repeat_compared"], 0)
        self.assertEqual(outcomes[0]["local_hit_frame_missed"], 1)
        self.assertEqual(outcomes[1]["object_all_held"], 1)
        self.assertEqual(outcomes[1]["stable_compared"], 1)
        self.assertEqual(outcomes[1]["stable_hits"], 0)
        self.assertEqual(outcomes[2]["retest_hits"], 1)
        self.assertEqual(outcomes[2]["translated_hits"], 1)

    def test_level_and_isolation_censor_forecasts(self):
        initial, item = list(self.feed(1))
        event, decision, prior, current = deepcopy(item)
        changed = dict(current, levels_completed=1)
        status, counts, signals, _ = read_step(event, decision, prior, changed, 0, {}, 1)
        self.assertEqual((status, counts["progress"], signals), ("level_boundary", 1, {}))
        prior["available_actions"].append(7)
        event["action"] = decision["action"] = dict(id=7)
        del decision["adjacent_effect"]
        status, counts, signals, _ = read_step(event, decision, prior, current, 0, {}, 1)
        self.assertEqual((status, counts["continuous"], signals), ("isolated", 0, {}))
