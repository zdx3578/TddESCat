import unittest
import json
from pathlib import Path
import tempfile

from tests.bench.v21_join_replay import digest
from scripts.v21_membership import MembershipAudit, inspect_use, stamped


class MembershipTransaction(unittest.TestCase):
    def test_seal(self):
        record = dict(before="e2", sequence=3, trials=[], counters=dict(eligible=1))
        record["seal"] = digest(record)
        self.assertEqual(stamped(record, "seal"), record["seal"])
        record["counters"]["eligible"] += 1
        with self.assertRaises(ValueError):
            stamped(record, "seal")

    def test_approval_requires_later_group_and_cell(self):
        program = dict(source=[dict(group="discovery")])
        auth = dict(approved=[dict(key=[False])], source=[dict(group="validation")],
                    roots=[dict(group="handler")], through=8)
        inspect_use("demand", "demand", [False], auth, program, "fresh", 9)
        for origin, step, cell in (("handler", 9, False), ("validation", 9, False),
                                   ("discovery", 9, False), ("fresh", 8, False), ("fresh", 9, True),
                                   (None, 9, False)):
            with self.subTest(origin=origin, step=step, cell=cell), self.assertRaises(ValueError):
                inspect_use("demand", "demand", [cell], auth, program, origin, step)
        with self.assertRaises(ValueError):
            inspect_use("demand", "demand", [False], None, None, "fresh", 9)
        with self.assertRaises(ValueError):
            inspect_use("demand", "direct", [False], auth, program, "fresh", 9)


    def test_transaction_cutoff_and_zero_opportunities(self):
        contract = dict(member_observer_version=1, confirmation_source_version=2)
        with self.assertRaises(ValueError):
            MembershipAudit({**contract, "frozen": True})
        with self.assertRaises(ValueError):
            MembershipAudit({**contract, "member_observer_version": True})
        with self.assertRaises(ValueError):
            MembershipAudit({**contract, "confirmation_source_version": 1})
        parent = dict(sequence=2, event_id="e2")
        event = dict(before_ref="e2", event_id="e3", sequence=3, action=dict(id=1),
                     command_ref="c000000003", completion="confirmed")
        d = dict(version=1, before="e2", sequence=3, counters={}, trials=[], uses=[], methods=[],
                 handler=None, origin=None, samples=digest([]))
        d["seal"] = digest(d)
        row = dict(kind="settlement", event="e3", sequence=3, before="e2", ns=227,
                   counters=dict(settlement_ns=227))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "learning"
            path.mkdir()
            (path / "execution.jsonl").write_text(json.dumps(dict(member_activity=[row], counters={})))
            ledger = MembershipAudit(contract, Path(folder))
            ledger.verify(event, d, None, parent)
            report = ledger.report()
            self.assertEqual(report["entry_status"], "no_request_recorded")
            self.assertEqual(report["unused_activity"], 0)
            self.assertEqual(report["paid_check_ns"], 227)
            with self.assertRaises(ValueError):
                ledger.verify(event, d, None, parent)
        for data in ([], [row, row], [{**row, "sequence": 4}], [{**row, "ns": 239}]):
            with self.assertRaises(ValueError):
                MembershipAudit(contract).verify(event, d, None, parent, activity=data)
        for change in (dict(sequence=4), dict(samples=digest([{}])), dict(methods=[dict(through=4)]),
                       dict(counters={"eligible": 1}), dict(before="e1"), dict(handler="unpublished")):
            altered = {**d, **change}
            altered.pop("seal")
            altered["seal"] = digest(altered)
            with self.subTest(change=change), self.assertRaises(ValueError):
                MembershipAudit(contract).verify(event, altered, None, parent, activity=[row])


if __name__ == "__main__":
    unittest.main()
