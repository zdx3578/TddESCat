"""Counterfactual checkpoint integrity checks use only small public graph fixtures."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v19_checkpoint_growth import Snapshot, audit_checkpoint_growth, compare, forecast_alias


def ref(i):
    return ["ref", i]


def vector(*values, kind=1):
    return ["array", kind, [len(values)], list(values), False]


def counters(new_slots, changed_slots, unchanged_slots, **additional):
    return dict(dict(new_slots=new_slots, changed_slots=changed_slots, unchanged_slots=unchanged_slots,
                     full_walk=False, new_leaf_slots=0, new_leaf_prior_matches=0, proof_references=0,
                     proof_reuses=0, dispatch_forecasts=0), **additional)


class Graphs:
    def __init__(self):
        self.blobs = {}
        self.types = self.blob([["type", label] for label in ("Any", "Int64", "String", "FrozenReceiptClaims")])

    def blob(self, value):
        data = json.dumps(value).encode()
        key = sha256(data).hexdigest()
        self.blobs[key] = data
        return key

    def record(self, rows, examined, reachable, incremental, *, prior=None, hits=0, vectors=0):
        pages = [self.blob(rows[i:i+128]) for i in range(0, len(rows), 128)]
        dirty = [i for i, key in enumerate(pages, 1)
                 if prior is None or prior["graph"]["pages"][i-1] != key]
        phase = "dispatch" if prior is None else "source_semantics"
        return dict(parent=None if prior is None else self.blob(prior), event="event", graph=dict(
            types=self.types, root=ref(1), page_size=128, pages=pages, nodes=len(rows)),
            changes=dict(phase=phase, examined=examined, reachable=reachable, changed_pages=dirty,
                         reused_pages=len(pages)-len(dirty), sealed=hits, unchanged_vectors=vectors,
                         incremental=incremental))

    def snapshots(self, parent, current):
        base = Snapshot(parent, self.blobs.__getitem__)
        return base, Snapshot(current, self.blobs.__getitem__, base)


class GrowthTest(unittest.TestCase):
    def setUp(self):
        self.store = Graphs()
        # The unreachable slot is dirty data left behind by an earlier root.
        root = [vector(ref(2), ref(3), ref(129)), vector(1, 2, kind=2), ["named", ["x"], [2]]]
        root += [None] * 124 + [vector(ref(999)), vector(3, kind=2)]
        self.first = self.store.record(root, 4, 4, counters(4, 0, 0, new_leaf_slots=2))
        root[:5] = [vector(ref(2), ref(3), ref(4), ref(5), ref(129)), vector(2, 1, kind=2), root[2],
                    vector(1, 2, kind=2), vector(2, 1, kind=2)]
        self.stats = counters(2, 2, 1, new_leaf_slots=2, new_leaf_prior_matches=1)
        self.second = self.store.record(root, 5, 6, self.stats, prior=self.first, hits=1, vectors=1)

    def test_slot_counts_include_retired_leaf_values_but_not_new_equal_rows(self):
        a, b = self.store.snapshots(self.first, self.second)
        row = compare(a, b, require_incremental=True)
        self.assertEqual((b.decoded, row["new_leaf_prior_matches"]), (1, 1))
        self.assertEqual(row["new_slots"] + row["changed_slots"] + row["unchanged_slots"], 5)
        for key, altered in (("new_leaf_prior_matches", 2), ("new_leaf_slots", 1), ("new_slots", True),
                             ("proof_references", 1), ("unchanged_slots", 0), ("dispatch_forecasts", 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                b.stats["incremental"] = dict(self.stats, **{key: altered})
                compare(a, b)
        b.stats["incremental"] = dict(self.stats, new_slots=1, changed_slots=3, new_leaf_slots=1)
        with self.assertRaisesRegex(ValueError, "new_slots"):
            compare(a, b)

    def test_pinned_chain_and_scope(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            (directory / "learning").mkdir()
            (directory / "blobs").mkdir()
            head = self.store.blob(self.second)
            for key, payload in self.store.blobs.items():
                (directory / "blobs" / key).write_bytes(payload)
            (directory / "learning/cognitive-current.json").write_text(json.dumps(dict(manifest=head)))
            data = audit_checkpoint_growth(directory, steps=[1])
            self.assertEqual((data["head"], data["verified"], data["sources"]), (head, 1, 1))
            self.assertEqual(audit_checkpoint_growth(directory, all_phases=True)["verified"], 2)
            with self.assertRaisesRegex(ValueError, "absent"):
                audit_checkpoint_growth(directory, steps=[2])
            (directory / "blobs" / self.second["graph"]["pages"][0]).write_bytes(b"[]")
            with self.assertRaisesRegex(ValueError, "blob"):
                audit_checkpoint_growth(directory)

    def test_legacy_cannot_claim_incremental_verification(self):
        self.second["changes"].pop("incremental")
        before, after = self.store.snapshots(self.first, self.second)
        self.assertFalse(compare(before, after)["reported_incremental"])
        with self.assertRaises(ValueError):
            compare(before, after, require_incremental=True)

    def test_exclusive_means_all_root_paths_pass_the_cut(self):
        rows = [vector(ref(2), ref(3)), vector(ref(4)), vector(ref(4)), vector(ref(5)), vector()]
        graph = self.store.record(rows, 5, 5, counters(5, 0, 0))
        view = Snapshot(graph, self.store.blobs.__getitem__)
        self.assertEqual(view.held(dict(left={2}, right={3}, joint={2, 3}, leaf={4})),
                         dict(left={2}, right={3}, joint={2, 3, 4, 5}, leaf={4, 5}))

    def test_sealed_proof_slot_counts_each_reference_but_never_creates_an_extra_slot(self):
        rows = [vector(ref(2), ref(2)), ["named", ["numeric_cover"], [ref(3)]],
                ["named", ["anchor", "negatives", "path", "literals", "cover"],
                 ["p", ref(4), "singleton", ref(5), ref(6)]],
                ["proof_column", 3, ["n"]], ["proof_column", 3, []],
                ["named", ["status", "selected", "requirements", "deletion", "unresolved"],
                 ["covered", ref(7), None, None, None]], ["proof_column", 2, [1]]]
        first = self.store.record(rows, 7, 7, counters(7, 0, 0, proof_references=2, proof_reuses=1))
        second = self.store.record(rows, 1, 7, counters(0, 0, 1, proof_references=2, proof_reuses=2),
                                   prior=first, hits=2)
        before, after = self.store.snapshots(first, second)
        self.assertEqual(compare(None, before)["proof_reuses"], 1)
        self.assertEqual(compare(before, after)["proof_reuses"], 2)
        after.stats["incremental"]["proof_reuses"] = 1
        with self.assertRaisesRegex(ValueError, "proof_reuses"):
            compare(before, after)

    def test_dispatch_reference_requires_the_same_certificate_and_physical_forecast(self):
        rows = [["named", ["run"], [ref(2)]], ["named", ["ticket", "intervention"], [ref(3), None]],
                ["named", ["kind", "decision_sha256", "item"], [["symbol", "action"], "decision", ref(4)]],
                ["named", ["forecasts"], [ref(5)]], vector(ref(6)), ["named", ["claims"], [ref(7)]],
                ["struct", 4, [ref(8)]], vector()]
        first = self.store.record(rows, 8, 8, counters(8, 0, 0))
        rows[1] = ["named", ["ticket", "intervention"], [None, ref(9)]]
        rows.append(["named", ["ticket", "event"], [ref(3), "event"]])
        second = self.store.record(rows, 5, 9, counters(1, 1, 3, dispatch_forecasts=1), hits=1, prior=first)
        anchor = dict(dispatch=second["parent"], decision="decision")
        second["cognitive_progress"] = dict(open={"event": anchor})
        before, after = self.store.snapshots(first, second)
        self.assertEqual(compare(before, after)["dispatch_forecasts"], 1)
        for key in anchor:
            with self.subTest(key=key), self.assertRaises(ValueError):
                wrong = deepcopy(second)
                wrong["cognitive_progress"]["open"]["event"][key] = "unrelated"
                compare(*self.store.snapshots(first, wrong))
        after.rows[5] = vector(ref(7))
        self.assertEqual(forecast_alias(before, after), 0)

    def test_receipt_reader_revisits_mutable_action_and_rejects_mutable_columns(self):
        self.store.types = self.store.blob([["type", "Any"], ["type", "NamedTuple"], ["type", "String"],
                                           ["apply", "Dict", [["type", "String"], ["type", "Any"]]]])
        rows = [vector(ref(2)), ["named", ["origin", "reads", "watches", "proofs"], list(map(ref, (3, 5, 6, 7)))],
                ["named", ["kind", "action"], [["symbol", "effect_adjudication"], ref(4)]],
                ["dict", 4, [["id", 1]]], ["read_column", 3, ["source"]],
                ["read_column", 2, []], ["read_column", 3, []]]
        first = self.store.record(rows, 7, 7, counters(7, 0, 0, retained_readers=0, reader_actions=0))
        rows[3][2][0][1] = 4
        second = self.store.record(rows, 2, 7, counters(0, 1, 1, retained_readers=1, reader_actions=1),
                                   prior=first, hits=1)
        a, b = self.store.snapshots(first, second)
        self.assertEqual(compare(None, a)["retained_readers"], 0)
        self.assertEqual(compare(a, b)["changed_slots"], 1)
        b.stats["incremental"]["reader_actions"] = 0
        with self.assertRaisesRegex(ValueError, "reader_actions"):
            compare(a, b)
        rows[5][2] = [ref(3)]  # the nested action map would make this column mutable
        bad = self.store.record(rows, 2, 7, counters(0, 1, 1), prior=first, hits=1)
        with self.assertRaisesRegex(ValueError, "receipt column"):
            compare(*self.store.snapshots(first, bad))
