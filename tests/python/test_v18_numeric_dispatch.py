"""Guard disclosure and sparse page mathematics without game or transport fixtures."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
import zlib

from scripts.v18_numeric_cover import term_proofs
from scripts.v18_numeric_dispatch import DispatchGraph, check_envelope, decoded_page, expected_proofs
from tests.bench.v14_numeric_process import digest


class GuardDisclosure(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(event=name, before=0, after=y, state=dict(features=dict(a=a, b=b), slots={}))
                     for name, a, b, y in [("p", 0, 0, 0), ("x", 0, 1, 1), ("y", 1, 0, 1)]]
        self.answers = {("0", ()): {"p": "positive", "x": "counterexample", "y": "counterexample"}}
        self.proof, = term_proofs(self.rows, "0", []).values()
        self.expr = self.proof["expression"]
        self.vocabulary = [["a", 0], ["b", 0], ["a", 1], ["b", 1]]
        self.attached = {digest(self.expr): self.proof}

    def test_no_duplicates_from_repeated_readers(self):
        actual = expected_proofs(self.rows, [self.expr] * 3, self.vocabulary, self.answers, self.attached)
        self.assertEqual(actual, [self.proof])
        check_envelope(dict(rows=self.rows, proofs=actual), self.rows, actual)

    def test_loss_can_include_the_original_attachment(self):
        with self.assertRaises(ValueError):
            expected_proofs(self.rows, [self.expr], self.vocabulary, self.answers, {})
        with self.assertRaises(ValueError):
            check_envelope(dict(rows=[], proofs=[]), self.rows, [self.proof])

    def test_redacted_or_reordered_domain(self):
        for changed in (self.rows[:2], self.rows[::-1], self.rows + self.rows[:1]):
            with self.assertRaises(ValueError):
                check_envelope(dict(rows=changed, proofs=[self.proof]), self.rows, [self.proof])

    def test_unvoted_alternatives_and_grammar_order(self):
        different_order = dict(self.expr, guard=self.expr["guard"][::-1])
        for requested in ([], [different_order], [dict(self.expr, guard=[])]):
            self.assertEqual([], expected_proofs(self.rows, requested, self.vocabulary, self.answers, {}))
        check_envelope(dict(rows=[], proofs=[]), self.rows, [])

    def test_still_running_is_not_a_completed_distinction(self):
        partial = deepcopy(self.answers)
        partial["0", ()].pop("y")
        self.assertEqual([], expected_proofs(self.rows, [self.expr], self.vocabulary, partial, {}))
        with self.assertRaises(ValueError):
            expected_proofs(self.rows, [self.expr], self.vocabulary, partial, self.attached)

    def test_invented_unknowns_and_extra_conflicts(self):
        for event in ("x", "extra"):
            changed = deepcopy(self.answers)
            changed["0", ()][event] = "unresolved"
            with self.assertRaises(ValueError):
                expected_proofs(self.rows, [self.expr], self.vocabulary, changed, {})


class DispatchPageMath(unittest.TestCase):
    def test_digest_pairs_keep_both_keys_and_reject_corruption(self):
        def decode(raw, slots):
            rows = [["digest_pairs", 1, "keys", slots, [["ref", 2], ["ref", 3]]], ["named"], ["named"]]
            storage = {"types": b'[["type","Dict"]]', "keys": raw, "page": json.dumps(rows).encode()}
            graph = dict(root=["ref", 1], nodes=3, page_size=128, types="types", pages=["page"])
            return dict(DispatchGraph(graph, storage.__getitem__).digest_pairs(graph["root"]))

        keys = b"".join(i.to_bytes(64, "big") for i in range(64))
        slots = [1, 2] * 32
        self.assertEqual(decode(keys, slots), {("0" * 64, f"{i:064x}"): ["ref", 2 + i % 2] for i in range(64)})
        for broken in (keys[:-1], keys[:64] + keys[:64] + keys[128:]):
            with self.assertRaises(ValueError):
                decode(broken, slots)
        for bad in ([1] * 64, [True] + slots[1:], [2] + slots[1:], [0] + slots[1:]):
            with self.assertRaises(ValueError):
                decode(keys, bad)

    def test_shared_receipt_identity_and_layout(self):
        def recover(slots, refs, *, value=3):
            ref = lambda i: ["ref", i]
            keys = ["definition", "qualification", "query_ref", "value", "operand_digest"]
            rows = [["struct", 1, list(map(ref, range(2, 7)))]]
            for column in ([ref(7)], slots, ["a", "b"], ["g1", "g2"], refs):
                rows.append(["array", 2, [len(column)], column, False])
            rows.append(["named", keys, ["", "", "", value, "port"]])
            storage = {"types": b'[["type","SharedReceiptClaims"]]', "page": json.dumps(rows).encode()}
            graph = dict(root=ref(1), nodes=7, page_size=128, types="types", pages=["page"])
            return list(DispatchGraph(graph, storage.__getitem__).receipt_claims(ref(1)))
        rows = recover([1, 1], ["r1", "r2"])
        self.assertEqual([(r["query_ref"], r["definition"], r["qualification"]) for r in rows],
                         [("r1", "a", "g1"), ("r2", "b", "g2")])
        for slots, refs in (([0, 1], ["r1", "r2"]), ([1, True], ["r1", "r2"]), ([1, 1], ["r1"])):
            with self.assertRaises(ValueError):
                recover(slots, refs)
        with self.assertRaises(ValueError):
            recover([1, 1], ["r1", "r2"], value=True)

    def test_random_access_does_not_read_unrelated_pages(self):
        storage = {"types": b"[]", "last": b'[["tuple",[1,2,3]]]'}
        graph = dict(root=["ref", 129], nodes=129, page_size=128, types="types", pages=["unread", "last"])
        reader = DispatchGraph(graph, storage.__getitem__)
        self.assertEqual([1, 2, 3], reader.value(reader.root))
        self.assertEqual([1, 2, 3], reader.value(reader.root))
        self.assertEqual({1}, reader.visited)
        self.assertEqual(1, reader.decodes)
        for bad in (0, True, -1, 130):
            with self.assertRaises(ValueError):
                reader.node(["ref", bad])

    def test_mixed_chunks_are_bound_to_their_exact_page(self):
        left, right = b'[["tuple",', b'[1,2,3]]]'
        storage = {"a": zlib.compress(left), "b": right}
        page = dict(codec="gear-v2", chunks=["a", "b"], raw_chunks=[2], bytes=len(left + right),
                    sha256=sha256(left + right).hexdigest())
        self.assertEqual(json.loads(left + right), decoded_page(page, storage.__getitem__))
        for wrong in (dict(page, bytes=1), dict(page, raw_chunks=[3]), dict(page, codec="zlib-gear-v1"),
                      dict(page, sha256=sha256(right).hexdigest())):
            with self.assertRaises(ValueError):
                decoded_page(wrong, storage.__getitem__)
        storage["a"] += zlib.compress(b"[]")
        with self.assertRaises(ValueError):
            decoded_page(page, storage.__getitem__)

    def test_alternating_pages_read_each_once_and_check_each_slot(self):
        page = json.dumps([["tuple", [i]] for i in range(128)]).encode()
        store = {"types": b"[]", **{str(i): page for i in range(13)}}
        manifest = dict(root=["ref", 1], nodes=13*128, page_size=128,
                        types="types", pages=[str(i) for i in range(13)])
        reader = DispatchGraph(manifest, store.__getitem__)
        for i in range(13):
            reader.node(["ref", 128*i+1])
        # A second pass visits different nodes from every page.
        for i in range(13):
            self.assertEqual(reader.value(["ref", 128*i+2]), [1])
        self.assertEqual([0], reader.value(reader.root))
        self.assertEqual(reader.decodes, 13)
        with self.assertRaises(ValueError):
            reader.node(reader.root, "struct")
        store["changed"] = json.dumps([["tuple", [i+1]] for i in range(128)]).encode()
        other = DispatchGraph(dict(manifest, pages=["changed", *manifest["pages"][1:]]), store.__getitem__)
        self.assertEqual(other.value(other.root), [1])
        self.assertEqual(reader.value(reader.root), [0])
        self.assertEqual(other.decodes, 1)
