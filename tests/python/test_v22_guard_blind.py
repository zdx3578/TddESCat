"""Individual erasures require an independently sealed real source."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v22_blind_reads import Measurements, review
from scripts.v22_guard_blind import Decisive, SealedGuards, stamp, validate_pair
from scripts.v22_operational import digest


def charge(trial):
    return dict(step=1, before="before", event="e1", command=[1, -1, -1], seal="p1",
                status="settled", groups=[trial], revisits=[], windows=[])


def claim(sites, value, **extra):
    return dict(id=digest([sites, 0, 0, value]), n=len(sites), cuts=[], orders=[], **extra)


def example():
    old = claim([1, 2], 0, paid=dict(correct=1, wrong=1, both_wrong=1, to_hold_wrong=0, to_hold_right=0))
    first = charge(old)
    path = [[0, 0, 4225]]
    shared = dict(step=1, event="e1", before="before", seal="p1")
    failure = dict(kind="split", sites=[1, 2], value=0, prior=0, path=path, actual=[0, 1], id=old["id"], **shared)
    left = claim([1], 0, paid=dict(correct=1, wrong=0, both_wrong=0, to_hold_wrong=0, to_hold_right=0))
    right = claim([2], 1, paid=dict(correct=1, wrong=0, both_wrong=0, to_hold_wrong=1, to_hold_right=0))
    read = dict(id="new", port=[0, 3], conflict=["earlier", "e1"], primary=True)
    right["cuts"] = [dict(key=1, guard=1, test=[0, 3, 2], observed=7, status="alias", complete=True,
                          alias=[0, 4, 2], alternative=None, support=2, witness=1, loss="output")]
    parts = [dict(id=left["id"], sites=[1], status="known", value=0, added=[]),
             dict(id=right["id"], sites=[2], status="known", value=1, added=[read])]
    trial = dict(failure=failure, overlap=True, parts=parts, predicted=[0, 1], observed=[0, 1],
                 losses=dict(current=0, frozen=1, uniform=1), status="paid")
    second = dict(first, step=2, event="e2", before="e1", seal="p2", groups=[left, right], revisits=[trial])
    return first, second


class Blind(TestCase):
    def test_class_erasure_has_its_own_denominator(self):
        first, second = example()
        out = Decisive("s")
        out.prior["earlier"] = dict(step=0)
        out.visit(first)
        out.visit(second)
        self.assertEqual(out.counts["split.class_required"], 1)
        self.assertEqual(out.counts["split.single_required"], 0)
        self.assertEqual(out.counts["split.strict"], 1)
        self.assertEqual(out.counts["split.class_fixed"], 1)
        self.assertEqual(out.counts["new_distinct_members"], 1)

    def test_same_event_changed_claim_or_unsupported_superiority_is_rejected(self):
        first, second = example()
        for fields in (dict(observed=[1, 1]), dict(predicted=[1, 1]), dict(failure=dict(
                       second["revisits"][0]["failure"], event="e2"))):
            invalid = deepcopy(second)
            invalid["revisits"][0].update(fields)
            out = Decisive("s")
            out.prior["earlier"] = dict(step=0)
            out.visit(first)
            with self.assertRaises(ValueError):
                out.visit(invalid)

    def test_reverse_recovery_failure_needs_an_actual_second_witness(self):
        case = dict(strict=True, key=[1, 2], blocks=[1, 2, 2, 3], support=3, omitted=0,
                    witnesses=[dict(retained=1, omitted=2, events=["a", "b"], values=[[0, 0], [0, 1]]),
                               dict(retained=2, omitted=1, events=["a", "c"], values=[[0, 0], [1, 0]])])
        validate_pair(case, set("abc"))
        for change in (dict(witnesses=case["witnesses"][:1]), dict(blocks=[1, 2, 2, 4])):
            self.assertRaises(ValueError, validate_pair, dict(case, **change), set("abc"))

    def test_study_cannot_supply_its_own_expected_checksum(self):
        self.assertRaises(ValueError, review, None, None, None, guards="untrusted")
        with TemporaryDirectory() as d:
            root = Path(d)
            batch = root/"summary.json"
            trace = root/"s.jsonl.gz"
            source = dict(game="s-0", commitments="signatures", receipt_evidence="whole")
            trial, _ = example()
            row = dict(step=1, event="e1", before="before", action=[1, -1, -1],
                       generated_reads=dict(status="settled", seal="p1"))
            with gzip.open(trace, "wb") as out:
                out.write(json.dumps(trial).encode()+b"\n")
            case = dict(game="s", schedule="summary", issued="whole", trace=stamp(trace),
                        commitments="signatures", counts=dict(actions=1), case="ordinary")
            (root/"s.json").write_text(json.dumps(case))
            batch.write_text(json.dumps(dict(games=["s"], case="ordinary", commitments=digest([case]))))
            frozen = stamp(batch)
            study = SealedGuards(root, frozen)
            study.attach(Measurements(), source, "summary", [row])
            study.finish()
            self.assertRaises(ValueError, study.read, "s")
            other = SealedGuards(root, frozen)
            self.assertRaises(ValueError, other.finish)
            for bad in (dict(source, receipt_evidence="elsewhere"), dict(source, commitments="new"),
                        dict(source, trusted_source="archived_dispatch_only")):
                self.assertRaises(ValueError, other.attach, Measurements(), bad, "summary", [row])
            self.assertRaises(ValueError, other.attach, Measurements(), source, "summary", [dict(row, before="new")])
            trace.write_bytes(b"")
            self.assertRaises(ValueError, other.read, "s")
            batch.write_text(batch.read_text()+" ")
            self.assertRaises(ValueError, SealedGuards, root, frozen)

    def test_alternate_binding_does_not_receive_class_necessity(self):
        first, second = example()
        second["groups"][1]["cuts"][0]["alternative"] = 2
        out = Decisive("s")
        out.prior["earlier"] = dict(step=0)
        out.visit(first)
        out.visit(second)
        self.assertEqual(out.counts["split.strict"], 1)
        self.assertEqual(out.counts["split.class_required"], 0)
        self.assertNotIn("partition", out.examples)
        self.assertNotIn("split_gain", out.examples)
