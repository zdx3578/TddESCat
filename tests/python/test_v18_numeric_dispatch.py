"""Guard disclosure and sparse page mathematics without game or transport fixtures."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch
import zlib

from scripts.v18_numeric_cover import term_proofs
from scripts.v18_numeric_dispatch import (DispatchGraph, _DispatchValues, _checked_frontier, check_count_sources,
                                         check_envelope, check_frontier, count_image_reads, decoded_page,
                                         expected_proofs, frontier_proofs)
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

    def test_cover_reconstructed_from_two_axes_is_independently_checked(self):
        nodes = []

        def put(node):
            nodes.append(node)
            return ["ref", len(nodes)]

        def encode(x):
            if isinstance(x, list):
                return put(["tuple", list(map(encode, x))])
            if isinstance(x, dict):
                return put(["named", list(x), list(map(encode, x.values()))])
            return x

        proof = {k: v for k, v in self.proof.items() if k != "expression"}
        term = put(["struct", 1, [["number", 2, "0"], encode([])]])
        guards = [encode([]), encode(self.expr["guard"])] + [encode([["z", i]]) for i in range(30)]
        suffixes = [encode({}), encode(dict(numeric_cover=proof))]
        slots = [[1, j + 1, 2 if j == 1 else 1] for j in range(32)]
        known = self.answers[("0", ())]
        data = [x for e, v in known.items() for x in (e, ["symbol", v])]
        answers = put(["answer_map", put(["tuple", data])])
        table = put(["scalar_claims", [term], guards, suffixes, slots, [answers] * len(slots)])
        frontier = {7: encode(self.vocabulary), 9: table}

        def verify():
            storage = {"types": b'[["type","ScalarProgram"],["type","BigInt"]]', "page": json.dumps(nodes).encode()}
            graph = dict(root=table, nodes=len(nodes), page_size=128, types="types", pages=["page"])
            return frontier_proofs(DispatchGraph(graph, storage.__getitem__), frontier, self.rows, [self.expr])

        self.assertEqual([self.proof], verify())
        guards[1], guards[2] = guards[2], guards[1]
        with self.assertRaises(ValueError):
            verify()
        guards[1], guards[2] = guards[2], guards[1]
        data[1] = ["symbol", "outside"]
        with self.assertRaises(ValueError):
            verify()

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

    def test_requested_literal_never_substitutes_for_an_original_value_or_negative(self):
        for row in self.rows:
            row["state"]["features"].update(extra=0 if row["event"] == "p" else 1)
        candidate, = term_proofs(self.rows, "0", []).values()
        chosen = candidate["expression"]
        vocabulary = self.vocabulary + [["extra", 0]]
        attached = {digest(chosen): candidate}
        for requested in ([chosen], [chosen, self.expr], [self.expr, chosen]):
            self.assertEqual(expected_proofs(self.rows, iter(requested), vocabulary, self.answers, attached), [candidate])
        for changed in (dict(chosen, guard=[["extra", 1]]), dict(chosen, guard=[["extra", False]])):
            with self.assertRaises(ValueError):
                expected_proofs(self.rows, [changed], vocabulary, self.answers, attached)
        del self.rows[-1]["state"]["features"]["extra"]
        with self.assertRaises(ValueError):
            expected_proofs(self.rows, [chosen], vocabulary, self.answers, attached)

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


class ContrastEligibility(unittest.TestCase):
    """The unconditional assessment may follow the guarded child in either encoding."""

    @staticmethod
    def case(*, factored=True, marked=True, reason=None, basis=0, reader=DispatchGraph):
        nodes = []

        def put(row):
            nodes.append(row)
            return ["ref", len(nodes)]

        def pack(value):
            if isinstance(value, list):
                return put(["tuple", [pack(x) for x in value]])
            if isinstance(value, dict):
                return put(["named", list(value), [pack(x) for x in value.values()]])
            return value

        history = [dict(event=event, before=0, after=a, reads=[event], meters=[],
                        state=dict(slots={}, features=dict(a=a))) for event, a in [("p", 0), ("x", 1)]]
        proof, = term_proofs(history, "1", []).values()
        expression = proof["expression"]
        parent = dict(contrast_only=0) if marked else {}
        trained = dict(p="positive", x="counterexample")
        child = dict(p="positive", x="outside")
        term = put(["struct", 1, [["number", 2, "1"], pack([])]])
        guard = pack(expression["guard"])
        if factored:
            guards = [guard, *[pack([["a", j]]) for j in range(1, 31)], pack([])]
            cover = {k: v for k, v in proof.items() if k != "expression"}
            suffixes = [pack(dict(numeric_cover=cover)), pack({})]
            if marked:
                suffixes.append(pack(parent))
            slots = [[1, j, 1 if j == 1 else 2] for j in range(1, 32)] + [[1, 32, len(suffixes)]]
            claims = put(["scalar_claims", [term], guards, suffixes, slots, [pack(child)] * 31 + [pack(trained)]])
        else:
            claims = put(["dict", 4, [
                [put(["tuple", [term, guard]]), pack(dict(answers=child, numeric_cover=proof))],
                [put(["tuple", [term, pack([])]]), pack(dict(answers=trained, **parent))]]])
        source = dict(instance="test", meters=[])
        phase = "intermediate" if reason == "incomplete_training" else "final"
        frontier = [None] * 15
        frontier[4] = put(["dict", 4, [[r["event"], pack(dict(r, capacity=2, phase=phase, guard_input=source))]
                                       for r in history]])
        frontier[5] = pack(["p", "x"])
        frontier[7] = pack([["a", 0], ["a", 1]])
        frontier[9], frontier[14] = claims, pack({})
        effect = {0: "count", 1: pack([]), 4: reason != "shifted_visibility", 9: put(["struct", 3, frontier])}
        item = dict(expression=expression, value=0)
        image = pack(dict(item, reads=["p", "x"]))
        state = history[0]["state"]
        fragment = dict(family="count", instance="test", basis=basis, visibility=True, live_meters=pack([]),
                        numeric_state=pack(state), reads=pack(["p", "x"]), images=put(["array", 1, [1], [image], False]))
        scope = dict(family="count", instance="test", before=basis, state=state, capacity=2, language={}, meters=[],
                     source=dict(template=[], visibility=True),
                     guard_covers=dict(rows=[] if reason else history, proofs=[] if reason else [proof]))
        types = [["type", t] for t in ("ScalarProgram", "BigInt", "ScalarFrontier", "Dict")]
        storage = {"types": json.dumps(types).encode(), "page": json.dumps(nodes).encode()}
        graph = dict(root=claims, nodes=len(nodes), page_size=1024, types="types", pages=["page"])
        return reader(graph, storage.__getitem__), effect, fragment, [item], scope

    def test_sealed_and_plain_claims_reconstruct_the_same_receipts(self):
        for factored in (True, False):
            for reason in (None, "incomplete_training", "shifted_visibility"):
                with self.subTest(factored=factored, reason=reason):
                    plain = self.case(factored=factored, reason=reason, marked=False)
                    bound = self.case(factored=factored, reason=reason, marked=False, reader=_DispatchValues)
                    self.assertEqual(count_image_reads(*plain[:3]), count_image_reads(*bound[:3]))
                    self.assertEqual(check_frontier(*plain), check_frontier(*bound))
                    for check, limit in ((check_frontier, 5), (count_image_reads, 3)):
                        altered = self.case(factored=factored, reason=reason, reader=_DispatchValues)
                        with self.assertRaisesRegex(ValueError, "contrast-only"):
                            check(*altered[:limit])

    def counted(self, **options):
        args = self.case(reader=_DispatchValues, **options)
        args[3][0].update(predicate="predicate", reads=["p", "x"], relation_reads=[])
        sources = dict(training="p", bases=[dict(predicate="predicate", reads=["p"])])
        return args, sources

    def test_count_and_cover_observe_every_claim_in_one_expansion(self):
        for factored in (True, False):
            for reason in (None, "incomplete_training", "shifted_visibility"):
                for direct in (False, True):
                    with self.subTest(factored=factored, reason=reason, direct=direct):
                        args, source = self.counted(factored=factored, reason=reason, marked=False)
                        isolated = {} if direct else None
                        portfolio, images = count_image_reads(*args[:3], singletons=isolated)
                        count = check_count_sources("p", source["bases"], args[3], portfolio, images,
                                                    singletons=isolated)
                        expected = (*check_frontier(*args), count)
                        fresh, _ = self.counted(factored=factored, reason=reason, marked=False)
                        view = fresh[0]
                        with patch.object(view, "scalar_claims", wraps=view.scalar_claims) as walk:
                            result = _checked_frontier(*fresh, source_version=direct, **source)
                        self.assertEqual(result, expected)
                        self.assertEqual(walk.call_count, 1)

    def test_combined_reader_cannot_omit_sources_late_columns_or_an_unvoted_parent(self):
        for factored in (True, False):
            args, source = self.counted(factored=factored, marked=False)
            args[3][0]["reads"].pop()
            with self.assertRaisesRegex(ValueError, "frozen predicate"):
                _checked_frontier(*args, **source)
            args, source = self.counted(factored=factored)
            with self.assertRaisesRegex(ValueError, "contrast-only"):
                _checked_frontier(*args, **source)
            args, source = self.counted(factored=factored, marked=False)
            args[4]["guard_covers"]["proofs"].clear()
            with self.assertRaisesRegex(ValueError, "envelope"):
                _checked_frontier(*args, **source)
        args, source = self.counted(marked=False)
        view = args[0]
        table = view.node(view.root)
        table[2].append(table[2][-1])
        with self.assertRaisesRegex(ValueError, "Unused scalar claim"):
            _checked_frontier(*args, **source)
        self.assertFalse(view.contrasts)
        args, source = self.counted(marked=False)
        view = args[0]
        table = view.node(view.root)
        table[5][-1] = table[5][0]
        with self.assertRaisesRegex(ValueError, "classification"):
            _checked_frontier(*args, **source)

    def test_guard_does_not_bypass_parent_contrast(self):
        for factored in (True, False):
            for reason in (None, "incomplete_training", "shifted_visibility"):
                with self.subTest(factored=factored, reason=reason):
                    args = self.case(factored=factored, reason=reason)
                    with self.assertRaisesRegex(ValueError, "contrast-only"):
                        check_frontier(*args)
                    with self.assertRaisesRegex(ValueError, "contrast-only"):
                        count_image_reads(*args[:3])
                    for basis, marked in ((1, True), (0, False)):
                        valid = self.case(factored=factored, reason=reason, basis=basis, marked=marked)
                        self.assertEqual(check_frontier(*valid)[1], reason)
                        self.assertEqual(count_image_reads(*valid[:3])[0], {"p", "x"})


class DispatchPageMath(unittest.TestCase):
    def test_named_headers_are_graph_local_and_never_replace_a_row_check(self):
        fields = ["ref", 1]
        rows = [["tuple", [["symbol", "left"], ["symbol", "right"]]],
                ["named", fields, [1, 2]], ["named", fields, [3, 4]],
                ["named", fields, [5]], ["named", fields, [6, 7, 8]],
                ["named", ["ref", True], [9, 10]], ["named", ["ref", 1.0], [11, 12]]]
        graph = dict(root=["ref", 2], nodes=len(rows), page_size=128, types="types", pages=["page"])

        def open_graph():
            data = {"page": json.dumps(rows).encode(), "types": b"[]"}
            return _DispatchValues(graph, data.__getitem__)

        reader = open_graph()
        first = reader.named(["ref", 2])
        self.assertEqual(first, dict(left=1, right=2))
        first.clear()
        self.assertEqual(reader.named(["ref", 3]), dict(left=3, right=4))
        self.assertEqual(reader.named(["ref", 2]), dict(left=1, right=2))
        self.assertEqual(reader._names, {1: ("left", "right")})
        for pos in range(4, 8):
            with self.assertRaises(ValueError):
                reader.named(["ref", pos])
        rows[0][1].reverse()
        self.assertEqual(open_graph().named(["ref", 2]), dict(right=1, left=2))
        for invalid in (["symbol", "right"], ["symbol", 0], ["text", "left"]):
            rows[0][1][1] = invalid
            broken = open_graph()
            with self.assertRaises(ValueError):
                broken.named(["ref", 2])
            self.assertEqual(broken._names, {})

    def test_scalar_claims_check_all_ordinals_and_first_appearance_before_publishing(self):
        def ref(i):
            return ["ref", i]

        slots = [[i, j, min(i, 3)] for i in range(1, 9) for j in range(1, 5)]
        block = ["scalar_claims", list(map(ref, range(2, 10))), list(map(ref, range(10, 14))),
                 list(map(ref, range(14, 17))), slots, [ref(17)] * len(slots)]
        rows = [block] + [["struct", 1, [str(i), ref(10)]] for i in range(8)]
        rows += [["tuple", [i]] for i in range(4)]
        rows += [["named", [], []], ["named", ["cover_only"], [True]],
                 ["named", ["cover_only"], [False]], ["answer_map", ref(10)]]
        graph = dict(root=ref(1), nodes=len(rows), page_size=128, types="types", pages=["p"])

        def open_graph(table, reader=_DispatchValues):
            data = {"p": json.dumps([table, *rows[1:]]).encode(), "types": b'[["type","ScalarProgram"]]'}
            return reader(graph, data.__getitem__)

        expected = list(open_graph(block, DispatchGraph).scalar_claims(ref(1)))
        self.assertEqual(len(expected), 32)
        self.assertEqual(expected, list(open_graph(block).scalar_claims(ref(1))))
        for pos in (0, 15, 31):
            for col in range(3):
                for invalid in (False, True, float(slots[pos][col]), 0, -1, len(block[col + 1]) + 1):
                    bad = deepcopy(block)
                    bad[4][pos][col] = invalid
                    view = open_graph(bad)
                    with self.subTest(pos=pos, column=col, value=invalid), self.assertRaisesRegex(
                            ValueError, "Invalid scalar claim index"):
                        list(view.scalar_claims(ref(1)))
                    self.assertNotIn(1, view.contrasts)
        for col in range(3):
            jump = deepcopy(block)
            jump[4][0][col] = 2
            with self.assertRaisesRegex(ValueError, "Invalid scalar claim index"):
                list(open_graph(jump).scalar_claims(ref(1)))
            unused = deepcopy(block)
            unused[col + 1].append(unused[col + 1][0])
            with self.assertRaisesRegex(ValueError, "Unused scalar claim column"):
                list(open_graph(unused).scalar_claims(ref(1)))
        duplicate = deepcopy(block)
        duplicate[4][-1] = slots[0]
        with self.assertRaisesRegex(ValueError, "Repeated scalar claim"):
            list(open_graph(duplicate).scalar_claims(ref(1)))

    def test_scalar_claim_palettes_and_answer_identity(self):
        def view(rows):
            storage = {"types": b'[["type","ScalarProgram"],["type","BigInt"]]', "page": json.dumps(rows).encode()}
            graph = dict(root=["ref", 1], nodes=len(rows), page_size=128, types="types", pages=["page"])
            return DispatchGraph(graph, storage.__getitem__)

        def ref(i):
            return ["ref", i]

        cells = ["x", ["symbol", "positive"], "y", ["symbol", "counterexample"]]
        slots = [[1, i + 1, 1] for i in range(32)]
        rows = [["scalar_claims", [ref(2)], list(map(ref, range(6, 38))), [ref(3)], slots, [ref(4)] * 32],
                ["struct", 1, [["number", 2, "0"], ref(6)]], ["named", ["cover_only"], [True]],
                ["answer_map", ref(5)], ["tuple", cells]]
        rows.extend([["tuple", [i]] for i in range(32)])
        graph = view(rows)
        claims = list(graph.scalar_claims(ref(1)))
        self.assertEqual(len(claims), 32)
        sleeping = deepcopy(rows)
        sleeping[2] = ["named",["contrast_only"],[0]]
        with self.assertRaises(ValueError):
            list(view(sleeping).scalar_claims(ref(1)))
        sleeping[5] = ["tuple",[]]
        sleeping.append(["named",[],[]])
        sleeping[0][3].append(ref(len(sleeping)))
        for row in sleeping[0][4][1:]:
            row[2] = 2
        self.assertEqual(list(view(sleeping).scalar_claims(ref(1)))[0][2]["contrast_only"], 0)
        sleeping[2][2] = [False]
        with self.assertRaises(ValueError):
            list(view(sleeping).scalar_claims(ref(1)))
        self.assertEqual(claims[0], (ref(2), ref(6), dict(answers=ref(4), cover_only=True)))
        self.assertEqual(graph.value(ref(4)), dict(x="positive", y="counterexample"))
        owned = deepcopy(rows)
        owned[0].append([ref(5)])
        owned[0][5][1:] = [1] * 31
        local = view(owned)
        private = [local.value(c["answers"]) for _, _, c in local.scalar_claims(ref(1))]
        self.assertEqual(private, [graph.value(ref(4))] * 32)
        private[1]["x"] = "outside"
        self.assertEqual(private[2]["x"], "positive")
        paged = deepcopy(owned)
        first = [v for i in range(32) for v in ("e"+str(i), ["symbol", "positive"])]
        paged.extend([["tuple", first], ["tuple", ["new", ["symbol", "outside"]]]])
        tag = ["symbol", "ordered_numeric_answers_v1"]
        paged.append(["tuple", [tag, ref(38), ref(39)]])
        paged[0][6][0] = ref(40)
        reader = view(paged)
        expanded = [reader.value(c["answers"]) for _, _, c in reader.scalar_claims(ref(1))]
        self.assertEqual(expanded[0], dict(x="positive", y="counterexample"))
        self.assertEqual(list(expanded[1]), ["e"+str(i) for i in range(32)]+["new"])
        self.assertEqual(expanded[-1]["new"], "outside")
        for number, bad in ((38, first[2:]), (39, []), (39, ["e3", ["symbol", "positive"]]),
                            (39, ["new", "outside"]), (39, ["new"]), (40, [tag, ref(38)]),
                            (40, [tag, ref(38), ref(38)]), (40, first+["new", ["symbol", "positive"]])):
            broken = deepcopy(paged)
            broken[number-1][1] = bad
            with self.assertRaises(ValueError):
                list(view(broken).scalar_claims(ref(1)))
        for bad in (0, True, 1.0, 2, ref(0)):
            broken = deepcopy(owned)
            broken[0][5][1] = bad
            with self.assertRaises(ValueError):
                list(view(broken).scalar_claims(ref(1)))
        for unused in ([], [ref(5), ref(5)]):
            broken = deepcopy(owned)
            broken[0][6] = unused
            with self.assertRaises(ValueError):
                list(view(broken).scalar_claims(ref(1)))
        for bad in (True, 0, 2, 32):
            broken = deepcopy(rows)
            broken[0][4][0][1] = bad
            with self.assertRaises(ValueError):
                list(view(broken).scalar_claims(ref(1)))
        for bad in (cells[:-1], cells[:2] * 2, ["x", "wrong"], ["x", ["other", "outside"]]):
            broken = deepcopy(rows)
            broken[4][1] = bad
            with self.assertRaises(ValueError):
                view(broken).value(ref(4))

    def test_digest_column_permutation_and_authentication(self):
        from hashlib import sha256
        from struct import pack
        from scripts.v18_numeric_dispatch import digest_column
        block = {"a": b"a"*64, "b": b"b"*64 + pack("<II", 2,1)}
        wanted = block["b"][:64] + block["a"]
        owner = dict(codec="ordered-digests/1", blocks=["a","b"],
                     sha256=sha256(wanted).hexdigest())
        self.assertEqual(digest_column(owner,2,block.__getitem__),wanted)
        for changes in [dict(blocks=["b","a"]), dict(blocks=["b"]), dict(blocks=["a","a"]),
                        dict(codec="other"), dict(sha256="0"*64)]:
            with self.assertRaises(ValueError):
                digest_column(dict(owner,**changes),2,block.__getitem__)
        for positions in [(0,1),(1,1),(1,3),(1,2)]:
            block["b"] = b"b"*64 + pack("<II",*positions)
            with self.assertRaises(ValueError):
                digest_column(owner,2,block.__getitem__)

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
            def ref(i):
                return ["ref", i]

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

    def test_private_scalar_values_bind_one_graph_and_depth_without_shared_exports(self):
        from scripts.v14_public_prefix import _copy_json_tree

        root = ["ref", 2]
        child = ["ref", 1]
        nodes = [["tuple", [7, ["symbol", "before"]]], ["named", ["left", "right"], [child, child]]]
        graph = dict(root=root, nodes=len(nodes), page_size=128, types="types", pages=["part"])
        storage = {"types": b"[]", "part": json.dumps(nodes).encode()}
        original = DispatchGraph(graph, storage.__getitem__)
        bound = _DispatchValues(graph, storage.__getitem__)
        value = bound.value(root)
        self.assertEqual(value, original.value(root))
        self.assertIs(value["left"], value["right"])
        self.assertEqual(len(bound._scalars), 2)
        # One row may cite the same datum in two positions, or a second
        # scope may cite the first row. Every exported occurrence is fresh.
        first, second = _copy_json_tree([value, value])
        first["left"].append("changed")
        self.assertEqual(first["right"], [7, "before"])
        self.assertEqual(second, value)
        self.assertEqual(bound.value(root), original.value(root))
        for atom in (["ref", True], ["ref", 1.0], ["ref", 1, 2], ["foreign", 1]):
            with self.assertRaises(ValueError):
                bound.value(atom, 1)
        with self.assertRaisesRegex(ValueError, "Invalid nested"):
            bound.value(root, 23)
        storage["part"] = json.dumps([["tuple", [8]], nodes[1]]).encode()
        self.assertEqual(_DispatchValues(graph, storage.__getitem__).value(root)["left"], [8])
        del storage["part"]
        with self.assertRaises(KeyError):
            _DispatchValues(graph, storage.__getitem__).value(root)

    def test_recursive_failure_cannot_publish_a_partial_scalar(self):
        graph = dict(root=["ref", 1], nodes=1, page_size=128, types="types", pages=["loop"])
        data = {"types": b"[]", "loop": b'[["tuple",[["ref",1]]]]'}
        reader = _DispatchValues(graph, data.__getitem__)
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "Invalid nested"):
                reader.value(graph["root"])
        self.assertEqual(reader._scalars, {})

    def test_identity_reuses_only_equal_program_syntax_and_one_frozen_guard(self):
        def ref(i):
            return ["ref", i]

        nodes = [["tuple", ["x", "y"]], ["tuple", ["y", "x"]], ["tuple", [True]], ["tuple", [1]],
                 ["tuple", [ref(3)]], ["tuple", [ref(4)]]]
        for p in (1, 1, 2, 3, 4):
            nodes.append(["struct", 1, [0, ref(p)]])
        graph = dict(root=ref(7), nodes=len(nodes), page_size=128, types="types", pages=["part"])
        data = {"types": b'[["type","ScalarProgram"]]', "part": json.dumps(nodes).encode()}
        reader = _DispatchValues(graph, data.__getitem__)
        expected = DispatchGraph(graph, data.__getitem__)
        keys = []
        for t, g in [(7, 5), (8, 5), (9, 5), (7, 6), (10, 5), (11, 5)]:
            owner, key = reader.scalar_expression(ref(t), ref(g))
            self.assertEqual((owner, key), expected.scalar_expression(ref(t), ref(g)))
            self.assertEqual(key, digest(owner))
            keys.append(key)
        self.assertEqual(keys[0], keys[1])
        self.assertEqual(len(set(keys)), 5)
        self.assertEqual(len(reader._identities), 3)
        self.assertIsNone(reader.scalar_expression(ref(7), ref(5), identify=False)[1])
        for term, guard in [(ref(7.0), ref(5)), (ref(7), ref(5.0)), (ref(7), ["other", 5])]:
            with self.assertRaises(ValueError):
                reader.scalar_expression(term, guard)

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
