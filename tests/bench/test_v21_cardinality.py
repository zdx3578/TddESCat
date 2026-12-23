import copy
import unittest

from scripts.v21_cardinality import (
    CardinalityAudit, ProfileSources, check_clauses, check_retraction, verify_cut, verify_uses,
)
from scripts.v21_membership import MembershipAudit
from tests.bench.v21_handler_replay import CONDITIONS


class CardinalityIntegrity(unittest.TestCase):
    def setUp(self):
        self.sources = ProfileSources(None)

        def lookup(scope, d):
            keys = ["a", "b"] if scope == ("a",) else ["t"]
            return "s", len(keys), ["closed-e", "closed-c"], {
                3: [dict(key=[k], ref="edge-" + k, roots=["edge-" + k, "paint-" + k]) for k in keys]}

        self.sources.lookup = lookup
        self.pair = dict(source=self.sources.support(["a"], 4, 3), anchor=self.sources.support(["b"], 4, 3),
                         reader="distinct_count", conditions=copy.deepcopy(CONDITIONS[:2]), answers=[True, False])
        self.uses = [dict(args=["neighbor-pigment", [4, "s", 3], p], seen=i + 1, complete=False, truth=i == 0)
                     for i, p in enumerate((0, 2))]

    def test_protocol_and_replay_boundaries(self):
        ready = dict(member_observer_version=1, confirmation_source_version=2, member_review_version=1,
                     member_pair_version=1, member_checkpoint_version=1, member_revision_version=1,
                     cardinality_request_version=1)
        self.assertTrue(MembershipAudit(ready).profile.enabled)
        for extra in (dict(member_revision_version=0), dict(cardinality_request_version=True),
                      dict(cardinality_request_version=2)):
            with self.assertRaises(ValueError):
                MembershipAudit({**ready, **extra})
        with self.assertRaises(ValueError):
            CardinalityAudit({}, None).accept({}, {}, {"cardinality_update": {}}, {})
        audit = CardinalityAudit(ready, None)
        window = dict(version=1, parents=[], sample=None)
        rates = dict(profile_batches=1, profile_same=1, profile_screen_ns=4)
        d = dict(cardinality=window, counters=rates)
        s = dict(**d, review=dict(**d, ordinary=True, replayed=True),
                 cardinality_update=dict(status="empty"))
        s["counters"] = dict(rates, profile_settlement_ns=1, settlement_ns=2,
                             profile_settlement_bytes=1, settlement_bytes=20)
        e = dict(sequence=6, action=dict(id=1))
        audit.accept(e, d, s, {})
        for change in (dict(review={**s["review"], "cardinality": {**window, "sample": {}}}),
                       dict(cardinality={**window, "parents": ["future"]}),
                       dict(counters={**s["counters"], "profile_settlement_ns": 10}),
                       dict(cardinality_update=dict(status="approved")),
                       dict(cardinality_update=dict(status="withdrawn"))):
            with self.assertRaises(ValueError):
                audit.accept(e, d, {**s, **change}, {})

    def test_authority(self):
        self.assertEqual(2, self.sources.pair(self.pair))
        for change in (lambda p: p["source"]["rows"]["proofs"].pop(),
                       lambda p: p["anchor"]["rows"].update(closed=False),
                       lambda p: p["anchor"]["closure"].reverse(),
                       lambda p: p["source"]["operand"].update(who="foreign"),
                       lambda p: p["source"]["rows"]["proofs"][0]["roots"].pop(),
                       lambda p: p.update(reader="full_table"),
                       lambda p: p["answers"].reverse(),
                       lambda p: p["conditions"][1].update(past=3)):
            bad = copy.deepcopy(self.pair)
            change(bad)
            with self.assertRaises(ValueError):
                self.sources.pair(bad)

    def test_prefix(self):
        verify_uses(self.pair, self.uses)
        for field, value in (("seen", 2), ("seen", True), ("complete", True), ("truth", 1)):
            rows = copy.deepcopy(self.uses)
            rows[0][field] = value
            with self.assertRaises(ValueError):
                verify_uses(self.pair, rows)
        with self.assertRaises(ValueError):
            verify_uses(self.pair, self.uses[::-1])

    def test_independent_cut(self):
        good = dict(removed="edge-a", retained="edge-b", remaining=1, restored=2)
        verify_cut(self.pair["source"], good)
        for wrong in (dict(remaining=0), dict(removed="edge-b"), dict(restored=3)):
            with self.assertRaises(ValueError):
                verify_cut(self.pair["source"], {**good, **wrong})

    def test_withdrawal_is_scoped_to_an_actual_source(self):
        entry = dict(pair=self.pair, roots=[dict(event="event", group="group", order=1)])
        for member in ("event", "group", "edge-a", "paint-b", "closed-c"):
            check_retraction(entry, dict(reason="invalid", ref=member))
        check_retraction(entry, dict(reason="group", ref="event"))
        for bad in (dict(reason="invalid", ref="other"), dict(reason="group", ref="group"),
                    dict(reason="invalid", ref="paint-t2")):
            with self.assertRaises(ValueError):
                check_retraction(entry, bad)

    def test_no_capture_or_cycle(self):
        code = [dict(test="yes", left=0, right=0), dict(test="no", left=0, right=0),
                dict(test="closed", left=1, right=2)]
        check_clauses(code)
        for wrong in (dict(left=3), dict(left=2), dict(right=True), dict(test="value"), dict(escape="name")):
            with self.assertRaises(ValueError):
                check_clauses(code[:2] + [{**code[2], **wrong}])
        with self.assertRaises(ValueError):
            check_clauses(code[:2])
