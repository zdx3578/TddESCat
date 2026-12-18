from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_command_windows import effect_counts
from tests.bench.v21_dimension_use import measure, port_groups, source_work


def port(value, verdict, **changes):
    return dict(dict(event="e", channel="count-a", phase=-1, window="final", actual=value,
                     observable=value is not None, status=verdict, observation_reason="read", independent=True),
                **changes)


class DimensionUse(unittest.TestCase):
    def test_same_raw_value_not_same_verdict(self):
        packets = [port(0, "supported"), port(0, "refuted"), port(0, "unknown", phase=1),
                   port(0, "unknown", window="ordered"), port(None, "unknown", channel="count-b"),
                   port(None, "inapplicable", channel="count-b")]
        report = port_groups("e", packets)
        self.assertEqual(report["families"], {"count": 6})
        self.assertEqual(report["channels"], 4)
        self.assertEqual(report["observed_channels"], 3)
        self.assertEqual(report["same_value_distinct_verdicts"], 1)
        self.assertEqual(report["largest_group"], 2)
        with self.assertRaises(ValueError):
            port_groups("other", packets)

    def test_mixed_observations_are_not_equal(self):
        report = port_groups("e", [port(0, "supported"), port(False, "refuted")])
        self.assertEqual(report["unequal_values"], 1)
        self.assertEqual(report["same_value_distinct_verdicts"], 0)
        self.assertEqual(port_groups("e", [])["largest_group"], 0)

    def test_physical_work_is_not_the_number_of_declarations(self):
        proof = dict(event="e", requests=2, eligibility=[1], construction_count=2, executions=1,
                     setup_ns=1, service_ns=10, execution_ns=4)
        check = dict(event_ref="e", effect_query_checks=[port(0, "supported"), port(0, "refuted")])
        self.assertIsNone(source_work(check))
        check["source_independence"] = proof
        self.assertEqual(source_work(check), dict(declarations=2, eligibility=1, constructions=2,
                                                  executions=1, setup_ns=1, service_ns=10, execution_ns=4))
        proof["requests"] = 1
        with self.assertRaises(ValueError):
            source_work(check)

    def test_same_group_two_receipts_and_raw_tampering(self):
        with TemporaryDirectory() as path:
            root = Path(path)
            for sub in ("checks", "decisions"):
                (root / sub).mkdir()
            trace = []
            for i, event in enumerate(("e1", "e2"), 1):
                check = dict(event_ref=event, effect_query_checks=[port(0, "supported", event=event)])
                raw = json.dumps(check).encode()
                (root / "checks" / (event + ".json")).write_bytes(raw)
                (root / "decisions" / (event + ".json")).write_bytes(b"{}")
                trace.append(dict(command=event, event=event, step=i, group="same",
                                  dispatch=sha256(b"{}").hexdigest(), check_sha256=sha256(raw).hexdigest(),
                                  effects=effect_counts(check, event)))
            session = dict(game="fixture", source=path, trace=trace, chain="test")
            report = measure(session)
            self.assertEqual(report["confirmation_groups_with_ports"], 1)
            self.assertEqual(report["totals"]["channels"], 2)
            self.assertEqual(report["totals"]["numeric_zero"], 2)
            self.assertIsNone(report["source_totals"])
            for path in [root / "checks" / "e2.json", root / "decisions" / "e1.json"]:
                original = path.read_bytes()
                path.write_bytes(original + b" ")
                with self.assertRaisesRegex(ValueError, "changed after audit"):
                    measure(session)
                path.write_bytes(original)
