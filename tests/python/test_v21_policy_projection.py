"""Frozen finite policy tables. No SDK or game controls are used."""
from copy import deepcopy
import unittest

from scripts.v21_policy_projection import checked_policy_projection, projection_material
from tests.bench.v14_computation_process import digest
from tests.bench.v14_policy_evidence import policy_history_in_scope


class PolicyProjectionTests(unittest.TestCase):
    def setUp(self):
        bits = [(False, False), (True, False), (True, True), (False, True), (False, True)]
        rows = [[a, a, b, b, not b, not a] for a, b in bits]
        answers = [a != b for a, b in bits]
        defs = [dict(kind="symbol", id=k) for k in range(1, 7)]
        events = ["r"+str(k) for k in range(1, 6)]
        self.material = rows, answers, defs, events
        self.proof = dict(projection_material(*self.material), retry=None, retry_request=None)

    def test_every_alternative_and_each_deletion_is_replayed(self):
        p = self.proof
        self.assertEqual(checked_policy_projection(p, *self.material), {"atom_1", "atom_3"})
        self.assertEqual(p["cover"]["requirements"], [
            dict(columns=[1, 2, 6], source=[1, 2]), dict(columns=[3, 4, 5], source=[2, 3])])
        self.assertEqual(p["cover"]["deletion"], [dict(column=1, source=[1, 2]), dict(column=3, source=[2, 3])])
        self.assertEqual(p["deferred"], [2, 4, 5, 6])
        rows, answers, _, _ = self.material
        samples = [dict(features=[row[0], row[2]], expected=y) for row, y in zip(rows, answers, strict=True)]
        self.assertEqual(p["request"], digest(dict(features=["atom_1", "atom_3"], samples=samples)))
        self.assertLessEqual(p["work"], p["limit"])

    def test_original_row_alias_and_source_changes_force_reopening(self):
        rows, answers, defs, events = self.material
        other = deepcopy(rows)
        other[-1][-1] = not other[-1][-1]
        for data in ((other, answers, defs, events), (rows, answers, defs, list(reversed(events))),
                     (rows, answers, list(reversed(defs)), events), (rows, answers, defs, events[1:]),
                     (rows, [*answers[:-1], False], defs, events)):
            with self.assertRaises(ValueError):
                checked_policy_projection(self.proof, *data)
        for changed in (dict(work=0), dict(limit=100000), dict(domain="all_observations"),
                        dict(selected=[True, 3]), dict(request="altered"), dict(retry="held_out_failed"),
                        dict(cover=dict(self.proof["cover"], requirements=[])),
                        dict(cover=dict(self.proof["cover"], deletion=[]))):
            with self.assertRaises(ValueError):
                checked_policy_projection(dict(self.proof, **changed), *self.material)

    def test_actual_conflicts_and_unreadable_rows_cannot_be_resolved(self):
        for rows, answers in (([[True], [True]], [True, False]), ([[None], [True]], [True, False]),
                              ([[0], [True]], [False, True]), ([[False], [True]], [True, None])):
            with self.assertRaises(ValueError):
                checked_policy_projection(self.proof, rows, answers, ["word"], ["a", "b"])

    def test_work_limit_never_licenses_a_partial_cover(self):
        rows, answers, defs, events = self.material
        data = [r[::2][:2] for r in rows], answers, defs[:2], events
        proof = dict(projection_material(*data), retry=None, retry_request=None)
        self.assertEqual(proof["status"], "work_limit")
        self.assertTrue(proof["pending"])
        self.assertEqual(checked_policy_projection(proof, *data), {"atom_1", "atom_2"})
        self.assertEqual(proof["deferred"], [])
        with self.assertRaises(ValueError):
            checked_policy_projection(dict(proof, retry="unknown"), *data)
        full = {f"atom_{i}" for i in range(1, 7)}
        retry = dict(self.proof, retry="no_solution")
        with self.assertRaises(ValueError):
            checked_policy_projection(retry, *self.material)
        payload = [dict(features=r, expected=y) for r, y in zip(rows, answers, strict=True)]
        retry["retry_request"] = digest(dict(features=sorted(full), samples=payload))
        self.assertEqual(checked_policy_projection(retry, *self.material), full)

    def test_history_remains_bound_to_the_full_original_command(self):
        proof = dict(version=3, history=dict(domain=[[6, 1, 1], [6, 1, 2]]))
        self.assertTrue(policy_history_in_scope(proof, [6, 1, 2]))
        self.assertFalse(policy_history_in_scope(proof, [6, 2, 1]))
        self.assertFalse(policy_history_in_scope(proof, None))


class PublishedGuardTests(unittest.TestCase):
    def test_original_policy_ingestion_and_retained_alternatives(self):
        from pathlib import Path
        from unittest.mock import patch

        from tests.bench.v14_construction_process import checked_policy_determinacy
        from tests.bench.v14_numeric_process import digest as atom_digest

        columns = [dict(kind="color_present", value=x) for x in (2, 5)]
        atoms = {atom_digest(a): a for a in columns}
        left, right = sorted(atoms)
        defs = [atoms[left], atoms[right]]
        concepts = [dict(extent=[i], intent=[k], possible=[i]) for i, k in enumerate([left, right], 1)]
        view = dict(attributes=[left, right], rows=["10", "01"], seeds=[[1], [2]], objects=[1, 2],
                    concepts=concepts, factors=[], negative=[[1, right], [2, left]], residual=[[1, left], [2, right]])
        operands = [dict(event="a", support=[]), dict(event="b", support=[])]
        rec = dict(atoms=atoms, operands=operands, view=view)
        projection = dict(projection_material([[True, False], [False, True]], [True, False], defs, operands),
                          retry=None, retry_request=None)
        proof = dict(version=3, domain="observed_policy_rows", initial=dict(status="determined"), history=None,
                     refined=None, projection=projection, rewrite=dict(status="verified"),
                     held_out=[dict(event="c", support=[]), dict(event="d", support=[])])
        layout = dict(incidence=rec, determinacy=proof, guard=dict(var="atom_1"), atoms=dict(atom_1=defs[0]))
        sequence = {e: i for i, e in enumerate("abcd", 1)}

        def load(path):
            return dict(event_id=path.stem, action=dict(id=1))

        def packet(root, event):
            value = defs[int(event["event_id"] in ("b", "d"))]["value"]
            return dict(frame=[[[value]]])

        def check(model):
            checked_policy_determinacy(Path("."), sequence, "d", model, training=set(sequence))

        with patch("tests.bench.v14_construction_process.load", side_effect=load), \
                patch("tests.bench.v14_construction_process.public_response", side_effect=packet):
            check(layout)
            # An equivalent formula on these particular rows is still outside
            # the actual projected grammar unless the full solver was rerun.
            forged = dict(layout, atoms=dict(atom_2=defs[1]), guard=dict(op="not", args=[dict(var="atom_2")]))
            with self.assertRaisesRegex(ValueError, "deferred"):
                check(forged)
            altered = deepcopy(layout)
            altered["incidence"]["operands"][0]["support"] = [None]
            with self.assertRaisesRegex(ValueError, "Altered"):
                check(altered)
            with self.assertRaises(ValueError):
                check(dict(layout, determinacy=dict(proof, projection=None)))
            legacy = deepcopy(layout)
            legacy["determinacy"].pop("projection")
            legacy["determinacy"]["version"] = 2
            check(legacy)
