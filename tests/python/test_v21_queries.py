"""Denominator and provenance checks using the immutable pre-upgrade record."""
from pathlib import Path
import json
import unittest

from scripts.v21_queries import check_protocol, historical
from tests.bench.v14_numeric_process import digest, numeric_role_template


class BlockedQueries(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2]
        source, = (root / "docs/changelog").glob("2026-12-17-V20*/验收/ls20-bindings.json")
        self.archive = json.loads(source.read_bytes())

    def test_outline_does_not_publish_a_partition(self):
        template = [[0, 0, 4], [1, 0, 4]]
        original = dict(parent="schema", port=2, template=template)
        name = "definition-role/schema/" + digest([2, template])
        self.assertEqual(numeric_role_template(name, original), ((0, 0, 4), (1, 0, 4)))
        part = dict(template=template, members=[[0, 0]], witness={"event": "split"})
        for key, data in ((name, part), (name, dict(original, **part)), (name, dict(original, port=True)),
                          (name, dict(original, port=1)), ("partition-role/example", original)):
            with self.subTest(key=key, data=data), self.assertRaises(ValueError):
                numeric_role_template(key, data)

    def test_first_binding_wakes_original_consumers(self):
        result = historical(self.archive)
        self.assertEqual((result["requests"], result["attempts"], result["interventions"]), (40, 24, 0))
        self.assertEqual(result["refusals"], dict(missing_target_producer=9, competing_measurement_successors=15))
        self.assertEqual(result["expression_branches"], "unavailable")
        transitions = [(c["command"], c["first_bound"], c["variants"][0]) for c in result["changes"]]
        self.assertEqual(transitions, [((1,), 2, 0), ((2,), 3, 0), ((4,), 7, 0)])

    def test_duplicate_and_future_support_rejected(self):
        self.archive["checks"].append(self.archive["checks"][0])
        with self.assertRaisesRegex(ValueError, "Duplicated"):
            historical(self.archive)
        self.archive["checks"].pop()
        row = next(c for c in self.archive["checks"] if c["primary"])
        row["primary"]["support"].append(row["step"])
        with self.assertRaisesRegex(ValueError, "future"):
            historical(self.archive)

    def test_one_live_protocol_and_offline_history(self):
        key = "unified_cognition_version"
        check_protocol({}, {})
        check_protocol({key: 1}, {key: 1}, raw=True)
        check_protocol({key: 1}, {key: 1, "query_batch": {"transfer": False}})
        with self.assertRaises(ValueError):
            check_protocol({key: 1, "frozen": True, "frozen_relation_version": 1}, {key: 1})
        for value in (True, False, 0, None, "1", 2, 1.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_protocol({key: value}, configured=1)
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_protocol({key: 1}, {key: value}, raw=True)
        with self.assertRaises(ValueError):
            check_protocol({}, configured=1)


def verify_recorded_probes(public):
    """Tamper only with copies of pre-action projections. Receipts remain read-only."""
    from copy import deepcopy
    from scripts.v14_public_prefix import public_blob
    from scripts.v21_queries import audit, components, load, matches_effect, verify_quantity

    checked = audit(public)
    checks = 0
    for row in checked["trace"]:
        event = load(public / "events" / (row["event"] + ".json"))
        decision = load(public / "decisions" / (event["command_ref"] + ".json"), event["dispatch"]["decision_sha256"])
        batch = decision["query_batch"]
        previous = load(public / "events" / (event["before_ref"] + ".json"))
        response = json.loads(public_blob(public, previous["response_blob"]))
        frame = response["frame"][-1]
        probes = {r["id"]: r["probe"] for r in batch["readers"]}
        for attempt in batch["attempts"]:
            for binding in attempt["bindings"]:
                for rejection in binding["rejections"]:
                    for effect in (rejection["evidence"] or {}).get("effects", []):
                        if "value_conflict" not in effect["gaps"] or "contract" not in effect:
                            continue
                        for key in binding["readers"]:
                            probe = probes[key]
                            if not matches_effect(probe, effect):
                                continue
                            case = unittest.TestCase()
                            case.assertFalse(matches_effect(dict(probe, alternatives=probe["alternatives"][:-1]), effect))
                            for field in ("raw", "definition", "applicable"):
                                damaged = deepcopy(effect)
                                damaged["branches"][0][field] = "damaged"
                                with case.assertRaisesRegex(ValueError, "expression"):
                                    verify_quantity(damaged, frame, components(frame), binding["action"],
                                                    response["action_input"]["id"])
                            checks += 4
    if not checks:
        raise ValueError("No recorded conflicting quantity to verify")
    return checks


if __name__ == "__main__":
    import sys
    print(verify_recorded_probes(Path(sys.argv[1])))
