"""Replay the effect-purpose ledger against public observations only."""
import json
import os
from copy import deepcopy
from pathlib import Path
import unittest

from scripts.v21_effect_readers import match_rows, projection, read_effect, read_samples, probe_for
from scripts.v21_queries import verify_batch, wire_hash
from tests.python.test_v21_dimension_evidence import FRAME, count, refusal


class EffectReaders(unittest.TestCase):
    def test_joint_rows_and_local_values(self):
        e = refusal()["evidence"]
        p = projection(e)
        self.assertFalse(p["joint_complete"])
        motion, exact, threshold, interval, maintain = p["answers"]
        self.assertEqual(motion["value"], [2, 0])
        self.assertIsNone(exact["value"])
        self.assertIsNone(threshold["value"])
        self.assertIs(threshold["guarantee"], False)
        self.assertEqual(threshold["failing"], [1])
        self.assertIs(interval["value"], True)
        self.assertEqual(maintain["gap"], "requires_phases")
        e["joint"] = dict(gap="unlinked_successors", complete=False, rows=[])
        self.assertFalse(projection(e)["joint_complete"])
        self.assertIs(projection(e)["answers"][3]["value"], True)
        e["effects"][1]["complete"] = False
        self.assertIsNone(projection(e)["answers"][3]["value"])
        e["joint"]["gap"] = "unresolved_joint_role_equality"
        self.assertIsNone(projection(e)["answers"][0]["value"])

    def test_do_not_zip_unrelated_branches(self):
        e = refusal()["evidence"]
        e["effects"] = [dict(count(), port=1), count()]
        e["joint"] = dict(gap="joint_conflict", complete=True, rows=[dict(row=[0, 1]), dict(row=[1, 0])])
        thresholds = [a for a in projection(e)["answers"] if a["requirement"]["kind"] == "threshold"]
        self.assertEqual([a["failing"] for a in thresholds], [[1], [2]])
        self.assertEqual(match_rows(e, {1: 1, 2: 1})["verdict"], "incompatible")
        self.assertEqual(match_rows(e, {1: 1, 2: 0})["matching"], [2])
        self.assertEqual(match_rows(e, {1: 0})["verdict"], "partial")

    def test_maintenance_needs_all_samples(self):
        q = projection(refusal()["evidence"])["answers"][-1]["requirement"]
        self.assertEqual(read_samples(q, [1, None, 4]), dict(value=None, absent=[1], failing=[]))
        self.assertEqual(read_samples(q, [0, None, 4]), dict(value=False, absent=[1], failing=[0]))
        self.assertEqual(read_samples(dict(q, window="indexed", phases=[2, 3]), [0, None, 4]),
                         dict(value=None, absent=[3], failing=[]))

    def test_quantity_scope_observes_every_phase(self):
        probe = probe_for(count(), FRAME)
        changed = deepcopy(FRAME)
        changed[0][-1] = 0
        result = read_effect(probe, dict(frame=[FRAME]), dict(frame=[changed, FRAME]))
        self.assertEqual(result["value"], [0, 1])
        self.assertEqual(result["status"], "separated")

    def test_pigment_and_selection_require_a_unique_binding(self):
        pigment = dict(kind="pigment", source=[[3, 0, 4]])
        self.assertEqual(read_effect(pigment, {}, dict(frame=[FRAME]))["value"], 4)
        missing = deepcopy(FRAME)
        missing[0][3] = 0
        self.assertIsNone(read_effect(pigment, {}, dict(frame=[missing]))["value"])
        enclosed = [[2, 2, 2], [2, 1, 2], [2, 2, 2]]
        self.assertEqual(read_effect(dict(kind="selection"), {}, dict(frame=[enclosed]))["value"], [1, 1])


def effect_prefix(rows):
    """Expose only the confirmed prefix of a Julia integration case to the numerical verifier."""
    initial = rows[0].get("initial")
    if initial is None:  # Legacy cases have neither a seed receipt nor the numeric history protocol.
        yield from rows
        return
    if (initial["action"] != rows[0]["prior"]["action_input"] or initial["action"]["id"] != 0
            or initial["before_ref"] is not None or initial["completion"] != "confirmed"):
        raise ValueError("Unverified effect fixture seed")
    previous = initial
    seen = {previous["event_id"]: (previous, rows[0]["prior"])}
    for item in rows:
        row = dict(item)
        row.pop("initial", None)
        event = row["event"]
        if (event["before_ref"] != previous["event_id"] or previous["sequence"] >= event["sequence"]
                or row["prior"] != seen[previous["event_id"]][1] or event["event_id"] in seen
                or event["action"] != row["response"]["action_input"]):
            raise ValueError("Broken effect fixture history")
        yield dict(row, receipt=seen.__getitem__)
        seen[event["event_id"]] = event, row["response"]
        previous = event


@unittest.skipUnless(os.environ.get("TDDE_EFFECT_CASES"), "Julia integration output not requested")
class IntegratedEffectReaders(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(Path(os.environ["TDDE_EFFECT_CASES"]).read_bytes())

    def replay(self):
        heads = {}
        return [list(verify_batch(**r, heads=heads).values()) for r in effect_prefix(self.rows)]

    def test_public_prefix(self):
        self.assertEqual(self.rows[0]["response"], self.rows[1]["prior"])
        self.assertEqual(self.replay(), [[("pending", "partial")], [("resolved", "observed")]])

    def test_numeric_history_requires_the_previous_receipt(self):
        if "initial" not in self.rows[0]:
            return
        batch = self.rows[1]["decision"]["query_batch"]
        row, = batch["attempts"]
        binding, = row["bindings"]
        effect = binding["rejections"][0]["evidence"]["effects"][-1]
        features = effect["contract"]["state"]["features"]
        self.assertEqual(features.pop("previous-public-action"), self.rows[0]["event"]["action"]["id"])
        row["version"] = wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"]))
        with self.assertRaisesRegex(ValueError, "settled predecessor"):
            self.replay()

    def test_projection_and_history(self):
        for mutate in ("threshold", "coverage", "omit", "previous", "attempt", "reader", "phase"):
            with self.subTest(mutate=mutate):
                self.setUp()
                b = self.rows[1]["decision"]["query_batch"]
                row = b["attempts"][0]
                binding = row["bindings"][0]
                projection = binding["rejections"][0]["plan"]["projection"]
                if mutate == "threshold":
                    projection["answers"][2]["requirement"]["lower"] = 0
                elif mutate == "coverage":
                    projection["joint_complete"] = True
                elif mutate == "omit":
                    binding["duties"].pop()
                elif mutate == "previous":
                    binding["duties"][0]["previous"] = "future"
                elif mutate == "attempt":
                    binding["duties"][-1]["attempt"] = "changed"
                elif mutate == "reader":
                    binding["readers"] = []
                else:
                    binding["history"]["receipt"] = "wrong"
                row["version"] = wire_hash(dict(context=b["context"], bindings=row["bindings"], reason=row["reason"]))
                with self.assertRaises(ValueError):
                    self.replay()

    def test_rechecked_value_is_bound_to_original_public_read(self):
        if self.rows[1]["decision"]["query_batch"]["effect_query_version"] == 1:
            self.assertTrue(all("rechecked" not in d for a in self.rows[1]["decision"]["query_batch"]["attempts"]
                                for b in a["bindings"] for d in b["duties"]))
            return
        for key, value in (("value", True), ("event", "foreign"), ("verdict", "supported"), ("seal", "foreign")):
            with self.subTest(key=key):
                self.setUp()
                batch = self.rows[1]["decision"]["query_batch"]
                row = batch["attempts"][0]
                binding = row["bindings"][0]
                saved = binding["duties"][0]["rechecked"]
                self.assertNotEqual(saved[key], value)
                saved[key] = value
                if key != "seal":
                    saved["seal"] = wire_hash({k: v for k, v in saved.items() if k != "seal"})
                row["version"] = wire_hash(dict(context=batch["context"], bindings=row["bindings"], reason=row["reason"]))
                with self.assertRaises(ValueError):
                    self.replay()

    def test_cannot_credit_an_interrupted_or_unread_sample(self):
        for mutate in ("unknown", "erased", "phase", "interruption", "bool_integer", "status"):
            with self.subTest(mutate=mutate):
                self.setUp()
                r = self.rows[0]
                q = r["check"]["query_results"][0]
                answer = q["outcomes"][0]
                if mutate == "unknown":
                    answer["checks"][-1]["value"] = True
                elif mutate == "erased":
                    answer["remaining"].clear()
                elif mutate == "phase":
                    r["response"]["frame"].reverse()
                elif mutate == "interruption":
                    r["response"]["full_reset"] = True
                elif mutate == "bool_integer":
                    answer["checks"][2]["value"] = 1
                else:
                    q["status"] = "separated"
                with self.assertRaises(ValueError):
                    self.replay()


@unittest.skipUnless(os.environ.get("TDDE_EFFECT_REPLAY_OUT"), "No archived prefix selected")
class HistoricalEffectReaders(unittest.TestCase):
    def test_rebuild_paid_command_readings(self):
        from scripts.v14_public_prefix import public_blob
        from scripts.v20_target_audit import context
        from scripts.v21_effect_readers import verify_binding
        from scripts.v21_queries import components, read_probe, request_outcome, verify_dimension_evidence
        public = Path(os.environ["TDDE_EFFECT_REPLAY"])
        def receipt(event):
            record = json.loads((public / "events" / (event + ".json")).read_bytes())
            return record, json.loads(public_blob(public, record["response_blob"]))
        events = set()
        for line in Path(os.environ["TDDE_EFFECT_REPLAY_OUT"]).read_text().splitlines():
            batch = json.loads(line)
            event, response = receipt(batch["event"])
            self.assertEqual(event["before_ref"], batch["before"])
            _, prior = receipt(event["before_ref"])
            self.assertEqual(context(prior), batch["context"])
            self.assertNotIn(batch["event"], events)
            events.add(batch["event"])
            row = batch["row"]
            b, = row["bindings"]
            self.assertEqual(event["action"], b["action"])
            self.assertEqual(event["completion"], "confirmed")
            for rejected in b["rejections"]:
                verify_dimension_evidence(rejected, prior["frame"][-1], components(prior["frame"][-1]),
                                          event["action"], prior["action_input"]["id"], batch["before"])
            readers = {r["id"]: r for r in batch["readers"]}
            self.assertEqual(sorted(readers), b["readers"])
            for key, reader in readers.items():
                self.assertEqual(key, wire_hash(dict(before=batch["before"], action=event["action"],
                                                     probe=reader["probe"])))
            verify_binding(b, batch, prior, readers, {})
            readings = [dict(id=k, **read_probe(readers[k]["probe"], event, prior, response)) for k in b["readers"]]
            self.assertEqual(wire_hash(readings), wire_hash(batch["observations"]))
            answer = request_outcome(row, event["action"], readings, None)
            self.assertEqual(wire_hash(answer), wire_hash(batch["outcome"]))
        self.assertTrue(events)
