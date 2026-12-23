import unittest
import json
from collections import Counter
from pathlib import Path
import tempfile

from tests.bench.v21_join_replay import digest
from tests.bench.v21_member_session import count_reference
from tests.bench.v21_field_plan import compare
from tests.bench.v21_member_live import require_closed, trace_identity
from scripts.v21_membership import (
    MembershipAudit, checked_estimate, inspect_use, price_diagnosis, stamped, verify_pair_costs, window_prices,
)


class CountSelector(unittest.TestCase):
    def test_contact_query_is_selected_without_counting_components(self):
        frame = [[1, 1, 3, 2, 3, 3, 0, 0]]
        a, b = [count_reference(frame, "p", contact) for contact in (False, True)]
        self.assertEqual((a[0], a[2]), (b[0], b[2]))
        self.assertEqual((a[1], a[3]), (0, "disproven"))
        self.assertEqual((b[1], b[3]), (1, "proven"))
        two = count_reference([[2, 2, 9, 2, 2]], "q", True)
        self.assertEqual((two[1], two[3], len(two[4][-1])), (2, "disproven", 2))
        zero = count_reference([[3, 3]], "r", True)
        self.assertEqual((zero[1], zero[3], len(zero[4][-1])), (3, "disproven", 0))

    def test_contact_is_part_of_the_comparison(self):
        with self.assertRaisesRegex(ValueError, "Different probe selectors"):
            compare(None, {}, dict(contact=1))


class MembershipTransaction(unittest.TestCase):
    def test_commit_before_close_is_still_a_prefix(self):
        contract = dict(member_observer_version=1, confirmation_source_version=2)
        with tempfile.TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case / "learning").mkdir()
            log = case / "learning/execution.jsonl"
            log.write_text('{"stage":"learning"}\n')
            old = trace_identity(log)
            stage = MembershipAudit(contract, case).last_stage
            self.assertEqual(stage, "learning")
            for mark in (stage, "failed", "cancelled", None):
                with self.assertRaises(ValueError):
                    require_closed(mark, old, old)
            with log.open("a") as stream:
                stream.write('{"stage":"closed"}\n')
            end = trace_identity(log)
            stage = MembershipAudit(contract, case).last_stage
            require_closed(stage, end, end)
            with self.assertRaises(ValueError):
                require_closed(stage, old, end)

    def test_prior_prices_and_consumption_gaps(self):
        program = dict(fields=["indexed_input"], cells=[dict(key=[True], ns=17), dict(key=[False], ns=-2)])
        permit = dict(approved=[dict(key=[True], ns=9)])
        checked_estimate(program, permit, [True], "demand", 9)
        checked_estimate(program, permit, [False], "direct", -2)
        checked_estimate(program, dict(approved=[]), [True], "unverified", None)
        for values, choice, price in (([True], "demand", 17), ([False], "demand", 9),
                                      ([], "uncovered", None), ([True], "demand", True), ([1], "demand", 9)):
            with self.subTest(values=values, choice=choice, price=price), self.assertRaises(ValueError):
                checked_estimate(program, permit, values, choice, price)
        probe = dict(name="edge", pattern=[7, None])
        activity = dict(price=dict(family="f", caller="effect_condition", event="e8", group="g8",
                                   direct_ns=37, demand_ns=32, observe_ns=11),
                        input=dict(rights=["edge"]), route="demand", choice="demand", estimate_ns=9,
                        direct=dict(work=dict(first=None)), pull=dict(work=dict(first=None,
                            handler=dict(deliveries=1, waits=0, first=probe, examined=4, probes=5))))
        sample = price_diagnosis(activity, 9, "review")
        self.assertEqual((sample["outcome"], sample["saving_ns"], sample["first"]), ("observation", -6, probe))
        counts = Counter(eligible=7, route_demand=3, audited=1, local_difference_ns=-6,
                         comparison_ns=100, settlement_ns=80, synthesis_ns=53)
        actual = window_prices(["c9"], counts, [sample])
        self.assertEqual((actual["next_check"], actual["unpriced_selections"], actual["paid_check_ns"]),
                         ("observer_cost", 2, 180))
        self.assertEqual(window_prices(["c9"], Counter(), [])["status"], "no_opportunity")
        self.assertEqual(window_prices(["c9"], Counter(eligible=1), [])["status"], "no_independent_price")
        with self.assertRaises(ValueError):
            window_prices(["c9"], counts, [])
        activity["input"]["rights"] = ["another"]
        with self.assertRaises(ValueError):
            price_diagnosis(activity, 9, "review")

    def test_pair_view_receipt(self):
        cost = dict(version=1, atoms=8, reachable=1, available=100, loaded=4, retained=3,
                    full_ns=350, full_bytes=1200, full_compile_ns=0, view_ns=80, view_bytes=250,
                    view_compile_ns=0, compile_ns=0)
        row = dict(input=dict(rights=["x", "x"]), cost=cost, ns=560, bytes=1501,
                   direct=dict(ns=39, compile_ns=0), pull=dict(ns=52, compile_ns=0))
        self.assertEqual(verify_pair_costs(row)["pair_loaded"], 4)
        for change in (dict(loaded=101), dict(loaded=True), dict(reachable=2), dict(view_bytes=333),
                       dict(view_ns=900), dict(full_compile_ns=-1), dict(added=3), dict(version=2)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_pair_costs({**row, "cost": {**cost, **change}})
        for bad in (dict(member_pair_version=True), dict(member_pair_version=1)):
            with self.assertRaises(ValueError):
                MembershipAudit(bad)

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


    def test_receipt_review_is_not_a_second_dispatch(self):
        contract = dict(member_observer_version=1, confirmation_source_version=2, member_review_version=1)
        parent = dict(event_id="e2", sequence=2)
        event = dict(event_id="e3", sequence=3, before_ref="e2", response_blob="b3", command_ref="c3",
                     completion="confirmed", action=dict(id=1))
        d = dict(version=1, review_version=1, before="e2", sequence=3, methods=[], handler=None, origin=None,
                 trials=[], uses=[], counters={}, samples=digest([]))
        d["seal"] = digest(d)
        data = dict(replayed=False, parent=d["seal"], order=3, event="e3", before="e2", response="b3", ordinary=True,
                    prefix=0, trials=[], uses=[], counters={}, samples=digest([]))
        record = dict(kind="settlement", event="e3", sequence=3, before="e2", ns=9, counters=dict(settlement_ns=9),
                      review_version=1, seal=d["seal"], samples=digest([]))

        def observe(**edits):
            changed = {**data, **edits}
            row = dict(record, review=dict(changed, seal=digest(changed)))
            ledger = MembershipAudit(contract)
            ledger.verify(event, d, None, parent, activity=[row])
            return ledger.counts

        self.assertEqual(observe()["review_commands"], 1)
        self.assertEqual(observe(replayed=True)["review_replayed"], 1)
        with self.assertRaises(ValueError):
            observe(replayed=True, counters=dict(eligible=2))
        for invalid in (dict(order=4), dict(prefix=-1), dict(prefix=1), dict(parent="other"), dict(response="b4"),
                        dict(event="e4"), dict(samples=digest(["extra"])), dict(ordinary=False), dict(before="e1")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                observe(**invalid)
        with self.assertRaises(ValueError):
            MembershipAudit(contract).verify(event, d, None, parent, activity=[record])
        with self.assertRaises(ValueError):
            MembershipAudit(dict(contract, member_review_version=True))


if __name__ == "__main__":
    unittest.main()
