"""Finite scalar programs and their conflict matrices. No environment receipts."""
from copy import deepcopy
from itertools import product
import unittest
from unittest.mock import patch

from scripts.v18_numeric_cover import (
    _component_reader, checked_expressions, checked_numeric_covers, required_singletons, role_supported,
    source_evidence_reader, term_proofs,
)
from tests.bench.v14_numeric_process import RoleTemplateDigests, components, digest, numeric_role_template


def scalar_row(label, x, y, *, slots=None, **features):
    return dict(event=label, before=x, after=y, state=dict(features=features, slots=slots or {}))


def proofs(rows, code="0", *ports):
    return list(term_proofs(rows, code, list(ports)).values())


class TestNumericCover(unittest.TestCase):
    def test_role_reuse_preserves_exact_pixels_port_order_and_parent(self):
        memo = RoleTemplateDigests()
        points = [[0, 0, 1], [1, 0, 1]]
        role = dict(parent="definition", port=1, template=points)
        key = "definition-role/definition/" + digest([1, points])
        with patch("tests.bench.v14_numeric_process.digest", wraps=digest) as signed:
            expected = numeric_role_template(key, role, digests=memo)
            self.assertEqual(numeric_role_template(key, deepcopy(role), digests=memo), expected)
            self.assertEqual(signed.call_count, 1)
            for changed in (dict(role, parent="another"), dict(role, port=True), dict(role, port=2),
                            dict(role, template=points[::-1]), dict(role, members=[])):
                with self.assertRaises(ValueError):
                    numeric_role_template(key, changed, digests=memo)
            for value in (True, 1.0, 2):
                points[0][-1] = value
                with self.assertRaises(ValueError):
                    numeric_role_template(key, role, digests=memo)
            points[0][-1] = 1
            count = signed.call_count
            self.assertEqual(numeric_role_template(key, role, digests=memo), expected)
            self.assertEqual(signed.call_count, count)
            self.assertEqual(numeric_role_template(key, role, digests=RoleTemplateDigests()), expected)
            self.assertEqual(signed.call_count, count + 1)

    def test_partition_reuse_preserves_receipt_reads_and_private_geometry(self):
        touched = []
        frames = {i: [[1, 1], [0, 1]] for i in range(20)}

        def receipt(ref):
            touched.append(ref)
            return dict(event_id=ref), dict(frame=[frames[ref]])

        groups = _component_reader(receipt)
        with patch("scripts.v18_numeric_cover.components", wraps=components) as split:
            first = groups(0)
            self.assertIs(first, groups(0))
            for i in range(1, 20):
                self.assertEqual(list(groups(i)), components(frames[i]))
            first.pending.clear()
            self.assertTrue(groups(19).pending)
            # The original table of the sixteen latest receipt reads has
            # evicted this reference. Recheck it even if all pixels match.
            self.assertEqual(list(groups(0)), components(frames[0]))
            self.assertEqual(touched, [*range(20), 0])
            self.assertEqual(split.call_count, 1)
            frames[1][0][0] = 2
            self.assertEqual(list(groups(1)), components(frames[1]))
            frames[2] = [[True, 1], [0, 1]]
            self.assertEqual(list(groups(2)), components(frames[2]))
            frames[3] = [[1, 1, 0, 1]]
            self.assertEqual(list(groups(3)), components(frames[3]))
            self.assertEqual(split.call_count, 4)
            self.assertEqual(list(_component_reader(receipt)(0)), components(frames[0]))
            self.assertEqual(split.call_count, 5)
            del frames[4]
            with self.assertRaises(KeyError):
                groups(4)

    def test_only_cited_evidence_is_shared_for_one_dispatch(self):
        visits = []
        version = 1

        def read_check(ref):
            visits.append(ref)
            return dict(evidence=dict(event_ref=ref, version=version), effect_query_checks=[ref])

        first = source_evidence_reader(read_check)
        self.assertEqual([], visits)
        for ref in "abcdef" * 3:
            self.assertEqual(dict(event_ref=ref, version=1), first(ref))
        self.assertEqual(list("abcdef"), visits)
        version = 2
        self.assertEqual(dict(event_ref="a", version=2), source_evidence_reader(read_check)("a"))
        self.assertEqual(list("abcdefa"), visits)

    def setUp(self):
        self.rows = [
            scalar_row("p2", 1, 1, a=1, b=2, c=3, missing=7),
            scalar_row("n3", 2, 1, a=1, b=1, c=2, missing=1),
            scalar_row("p1", 3, 3, a=1, b=2, c=3),
            scalar_row("n1", 2, 3, a=2, b=2, c=3),
            scalar_row("n2", 2, 4, a=1, b=1, c=3),
        ]

    def test_joint_preserves_unused_candidates_and_insertion_order(self):
        proof, = proofs(self.rows)
        self.assertEqual("joint_cover", proof["path"])
        self.assertEqual("p2", proof["anchor"])
        self.assertEqual(["n3", "n1", "n2"], proof["negatives"])
        self.assertEqual([["a", 1], ["b", 2], ["c", 3]], proof["literals"])
        self.assertEqual([["a", 1], ["b", 2]], proof["expression"]["guard"])
        self.assertEqual([dict(source="n3", columns=[2, 3]), dict(source="n1", columns=[1]),
                          dict(source="n2", columns=[2])], proof["cover"]["requirements"])
        self.assertEqual([dict(column=1, source="n1"), dict(column=2, source="n3")], proof["cover"]["deletion"])
        checked_expressions(self.rows, [proof])

    def test_each_singleton_beats_joint_and_keeps_its_own_witness(self):
        for row in self.rows:
            same = row["before"] == row["after"]
            row["state"]["features"].update(z=int(same), e=int(not same))
        found = proofs(self.rows)
        self.assertEqual([[["e", 0]], [["z", 1]]], [p["literals"] for p in found])
        checked_expressions(self.rows, found)
        for proof in found:
            self.assertEqual("singleton", proof["path"])
            self.assertEqual([1], proof["cover"]["selected"])
            self.assertEqual([dict(column=1, source="n3")], proof["cover"]["deletion"])
        with self.assertRaises(ValueError):
            checked_expressions(self.rows, found[::-1])

    def test_requested_singletons_match_full_enumeration_on_missing_and_repeated_values(self):
        expressions = [dict(code="0", ports=[], guard=[["k", n]]) for n in (0, 1)]
        requested = required_singletons(expressions)["0", ()]
        wanted = set(map(digest, expressions))
        for values in product((None, 0, 1), repeat=4):
            rows = [scalar_row(str(i), 0, i // 2, **({} if v is None else {"k": v}), other=i)
                    for i, v in enumerate(values)]
            full = term_proofs(rows, "0", [])
            filtered = term_proofs(rows, "0", [], singletons=requested)
            self.assertEqual(filtered, {k: v for k, v in full.items() if k in wanted})
        bad = dict(expressions[0], guard=[[]])
        with self.assertRaisesRegex(ValueError, "Malformed"):
            required_singletons([bad])

    def test_project_only_cited_singletons_and_keep_joint_fallback_for_the_whole_term(self):
        from scripts.v14_public_validation import minimal_distinction_cover

        proof, = proofs(self.rows)
        single = dict(proof["expression"], guard=[["missing", 7]])
        for entries in ([single, proof["expression"]], [proof["expression"], single]):
            self.assertIsNone(required_singletons(entries)["0", ()])
        for row in self.rows:
            row["state"]["features"].update({str(index): int(row["before"] == row["after"]) for index in range(40)})
        full = proofs(self.rows)
        self.assertEqual(len(full), 40)
        with patch("scripts.v14_public_validation.minimal_distinction_cover", wraps=minimal_distinction_cover) as replay:
            checked_expressions(self.rows, iter(full[:1]))
            self.assertEqual(replay.call_count, 1)
        changed = deepcopy(full[0])
        changed["anchor"] = "p1"
        with self.assertRaises(ValueError):
            checked_expressions(self.rows, [changed])
        with self.assertRaises(ValueError):
            checked_expressions(self.rows, [proof])

    def test_confirmed_counterexample_is_not_an_unreadable_feature(self):
        rows = [scalar_row("p", 0, 0, a=3, b=1), scalar_row("n", 1, 2, a=2),
                scalar_row("n2", 2, 3, a=3, b=2)]
        self.assertEqual([], proofs(rows))
        self.assertEqual([], proofs(rows[:1]))
        self.assertEqual([], proofs(rows[1:]))
        for value in [scalar_row("?", None, 0), scalar_row("?", 1, None)]:
            self.assertEqual([], proofs([*self.rows, value]))

    def test_integer_outputs_are_not_clipped_during_training(self):
        # Code 5 computes the named slot minus the ordinary input.
        rows = [scalar_row("ok", 3, 2, slots={"d": 5}, k=1),
                scalar_row("bad", 2, 0, slots={"d": 1}, k=0)]
        proof, = proofs(rows, "5", "d")
        self.assertEqual(["bad"], proof["negatives"])
        self.assertEqual(["d"], proof["expression"]["ports"])
        self.assertEqual([], proofs(rows, "5", "absent"))
        self.assertEqual([], proofs(rows + [scalar_row("unknown", 2, 4, k=0)], "5", "d"))

    def test_recomputed_entire_proof_is_required(self):
        proof, = proofs(self.rows)
        for change in (
            lambda p: p.update(anchor="p1"),
            lambda p: p.update(path="singleton"),
            lambda p: p["literals"].pop(),
            lambda p: p["negatives"].reverse(),
            lambda p: p["expression"]["guard"].reverse(),
            lambda p: p["cover"]["selected"].__setitem__(0, True),
            lambda p: p["cover"]["requirements"][0]["columns"].pop(),
            lambda p: p["cover"]["deletion"][1].update(source="n2"),
        ):
            edited = deepcopy(proof)
            change(edited)
            with self.assertRaises(ValueError):
                checked_expressions(self.rows, [edited])
        with self.assertRaises(ValueError):
            checked_expressions(self.rows, [proof, proof])
        with self.assertRaises(ValueError):
            checked_expressions([*self.rows, scalar_row("n4", 0, 1, a=1, b=2, c=3)], [proof])

    def test_noncanonical_terms_cannot_create_distinct_methods(self):
        for code, ports in [("00", []), ("-1", []), ("1", ["unused"]), ("0", [""])]:
            with self.assertRaises(ValueError):
                term_proofs(self.rows, code, ports)

    def test_role_must_be_a_whole_component_of_the_original_port(self):
        template = ((0, 0, 4), (1, 0, 4))
        group = [(4, frozenset(((3, 2), (4, 2))))]
        points = [[3, 2, 4], [4, 2, 4]]
        count = dict(family="count", context=dict(before_members=[points]))
        other = dict(family="translation", context={}, before=[[0, 0, 4], [1, 0, 4]])
        box = dict(x=3, y=2, width=2, height=1)
        display = dict(family="measurement", context=dict(binding=dict(face=dict(box=box))))
        self.assertTrue(role_supported(count, template, group))
        self.assertFalse(role_supported(other, template, group))
        self.assertTrue(role_supported(display, template, group))
        points.pop()
        box["width"] = 1
        self.assertFalse(role_supported(count, template, group))
        self.assertFalse(role_supported(display, template, group))

    def test_envelope_versions_and_typed_scope_are_separate(self):
        def check(scope, version, *, typed=False):
            expr = dict(kind="typed_before_rows") if typed else dict(code="0", ports=[], guard=[])
            declarations = [dict(numeric_scope="key", expression=expr)]
            values = {"numeric-scope-key": scope}
            return checked_numeric_covers(dict(effect_declarations=declarations), dict(predicted_values=values),
                                          None, None, None, version=version)

        empty = dict(version=1, rows=[], proofs=[])
        self.assertEqual([], check(dict(state={}), 0))
        self.assertEqual([], check(dict(state={}, guard_covers=empty), 1))
        self.assertEqual([], check({}, 1, typed=True))
        with self.assertRaises(ValueError):
            check(dict(guard_covers=empty), 1, typed=True)
        with self.assertRaises(ValueError):
            check(dict(state={}, guard_covers=empty), 0)
        with self.assertRaises(ValueError):
            check(dict(state={}), 1)
        for invalid in (None, dict(empty, version=True), dict(empty, rows=self.rows),
                        dict(empty, proofs=proofs(self.rows))):
            with self.assertRaises(ValueError):
                check(dict(state={}, guard_covers=invalid), 1)
