"""Finite incidence and typed expression checks for multi-condition repair."""
from itertools import product
import unittest

from tests.bench.v18_guard_repair import (
    checked_transfer, check_column, condition_arms, private_omissions, repair_cover,
)


class GuardRepairTests(unittest.TestCase):
    def setUp(self):
        self.parent = {1: True, 2: True, 3: False, 4: True, 5: True}
        self.colors = {1: {1, 2, 3, 5}, 2: {1, 3, 5}, 3: {1, 2, 3}, 4: {2, 5}, 5: {5}}
        self.origins = {i: str(i) for i in self.parent}

    def derive(self):
        return repair_cover([1], [2, 3, 4, 5], self.parent, self.colors, self.origins)

    def test_minimal_joint_with_alternate_column(self):
        result = self.derive()
        self.assertEqual([1, 2, 3], result["columns"])
        self.assertEqual([2, 4, 5], result["negative"])
        self.assertEqual(3, result["omit_parent"])
        self.assertEqual([1, 2], result["cover"]["selected"])
        self.assertEqual([dict(column=1, source=4), dict(column=2, source=2)], result["cover"]["deletion"])

    def test_missing_parent_or_condition(self):
        for i in self.parent:
            parent, colors = self.parent[i], self.colors[i]
            self.parent[i] = None
            self.assertIsNone(self.derive())
            self.parent[i] = parent
            self.colors[i] = None
            self.assertIsNone(self.derive())
            self.colors[i] = colors
        self.colors[3] = {1}
        self.assertIsNone(self.derive())

    def test_singleton_precedes_composition(self):
        self.colors[1].add(9)
        self.colors[3].add(9)
        self.assertIsNone(self.derive())

    def test_duplicate_provenance(self):
        for i in (2, 4):
            self.origins[i] = self.origins[3]
            self.assertIsNone(self.derive())
            self.origins[i] = str(i)

    def test_deletion_cube_and_unknowns(self):
        for width in range(2, 7):
            cube = dict(enumerate(product([False, True], repeat=width), 1))
            origin = {i: str(i) for i in cube}
            witnesses = private_omissions(cube, width, origin)
            for j, i in enumerate(witnesses):
                self.assertEqual([k != j for k in range(width)], list(cube[i]))
                damaged = cube.copy()
                damaged[i] = [None if k == j else True for k in range(width)]
                self.assertIsNone(private_omissions(damaged, width, origin))
            origin[witnesses[1]] = origin[witnesses[0]]
            self.assertIsNone(private_omissions(cube, width, origin))

    def test_top_pair_does_not_certify_columns(self):
        labels = [dict(event_ref=i, verdict="disproven") for i in range(3)]
        transfer = dict(version=2, omissions=[1, 2], condition_omissions=None, status="unproven")
        checked_transfer(transfer, labels)
        transfer["status"] = "witnessed"
        with self.assertRaises(ValueError):
            checked_transfer(transfer, labels)
        transfer["condition_omissions"] = [1, 2, 3]
        checked_transfer(transfer, labels)
        for bad in ([1, 2, 2], [1, 2, True], [1, 2], [1, 2, 4]):
            with self.assertRaises(ValueError):
                checked_transfer(dict(transfer, condition_omissions=bad), labels)

    def test_typed_column_and_outer_fold(self):
        ops = {}
        def call(op, *args, **layout):
            ops[op] = dict(descriptor=dict(kind=op.split("_")[0], layout=layout))
            return dict(kind="Call", operator=op, args=list(args))

        slot = dict(kind="Param", index=0)
        color = call("Atom_color", slot, phase="before", name="color-8")
        edge = call("Atom_edge", slot, phase="before", name="adjacent-8")
        select = call("SelectEqual", color, left=1, value=3)
        join = call("Join_edge", edge, select, shared=[[1, 0]], output=[0, 1, 3], distinct=[])
        leaf = call("Project", join, columns=[0])
        root = call("Join", join, call("Join", call("Join", leaf, edge), select))
        self.assertEqual([join, leaf, edge, select], condition_arms(root, 3))
        check_column(leaf, ops, 8, 3)
        for args in ((4, 3), (8, 2)):
            with self.assertRaises(ValueError):
                check_column(leaf, ops, *args)
        with self.assertRaises(ValueError):
            condition_arms(root, 4)
        slot["index"] = 1
        with self.assertRaises(ValueError):
            check_column(leaf, ops, 8, 3)
