"""破坏原件、完整命令和结算绑定，仅用于离线历史对照。"""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from tests.bench.v22_generated_reads import check_binding, verify_counts, replay


class HistoricalAudit(unittest.TestCase):
    def test_binding_is_to_two_consecutive_raw_packets(self):
        command = [6, 2, 1]
        packet = dict(kind="dispatch", number=5, time_ns=10, value=dict(action=command))
        decision = dict(number=5, command=command, issue=None)
        receipt = dict(kind="receipt", number=5, time_ns=11, value=dict(action_input=dict(id=6, data=dict(x=2, y=1))))
        line = json.dumps(receipt).encode() + b"\n"
        event = dict(event_id="event-11", before_ref="event-9", sequence=5, completion="confirmed",
                     action=dict(id=6, x=2, y=1), response_blob=sha256(line[:-1]).hexdigest())
        result = dict(number=5, event=event, result=None)
        check_binding(packet, decision, result, "event-9", line)
        for owner, name, value in (("decision", "number", 6), ("decision", "command", [6, 1, 2]),
                                   ("event", "before_ref", "event-10"), ("event", "event_id", "event-12"),
                                   ("event", "sequence", 4), ("event", "completion", "unknown"),
                                   ("event", "action", dict(id=6, x=1, y=2))):
            changed, after = deepcopy(decision), deepcopy(result)
            (changed if owner == "decision" else after["event"])[name] = value
            self.assertRaises(ValueError, check_binding, packet, changed, after, "event-9", line)
        self.assertRaises(ValueError, check_binding, packet, decision, result, "event-9", line.replace(b"11", b"12"))

    def test_time_measurement_is_not_a_substitute_for_any_count(self):
        totals = dict(dispatches=1, freeze_ns=1, update_ns=2, settlement_ns=3, comparable=0, boundary=1)
        verify_counts(totals, dict(dispatches=1, boundary=1))
        self.assertRaises(ValueError, verify_counts, totals, dict(dispatches=1))
        self.assertRaises(ValueError, verify_counts, totals, dict(dispatches=1, boundary=1, extra=1))

    def test_refuse_unsigned_input_or_game_outside_archive(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            self.assertRaises(ValueError, replay, dict(source="../dummy", digest="x"), root, root)
            self.assertRaises(ValueError, replay, dict(source="cd82-fb555c5d.jsonl.gz", digest="x"), root, root)


if __name__ == "__main__":
    unittest.main()
