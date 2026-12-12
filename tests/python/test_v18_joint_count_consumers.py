"""Finite relational algebra. No environment or recorded attempts are used."""
from unittest import TestCase

from tests.bench.v16_relation_evidence import guard_operand_rows
from tests.bench.v18_joint_count_consumers import checked_joint_ranges, joint_count_terms


def call(name, *args):
    return dict(kind="Call", operator=name, args=list(args))


def op(kind, inputs, output, **layout):
    return dict(descriptor=dict(kind=kind, layout=layout), inputs=inputs, output=output)


class JointCountConsumers(TestCase):
    def setUp(self):
        self.ops = {
            "roles": op("Atom", ["SceneBefore"], 2, name="roles", phase="before"),
            "groups": op("Project", [2], 1, columns=[0]),
            "count": op("CountDistinct", [2, 1], 2, groups=[0], distinct=[1]),
            "single": op("SelectEqual", [2], 2, left=1, value=1),
        }
        self.arg = dict(kind="Param", index=0)
        self.roles = call("roles", self.arg)
        self.defs = {"cardinality": dict(body=call("count", self.roles, call("groups", self.roles)))}
        self.signature = dict(sorts=[dict(id=w, descriptor=dict(kind="relation", columns=["Integer"]*w))
                                     for w in (1, 2)])
        self.count = self.expression(call("single", call("cardinality", self.arg)))
        self.direct = self.expression(call("groups", self.roles))

    def expression(self, body):
        return dict(definition=dict(definition=dict(body=body)), signature=self.signature)

    def test_repeated_definition_preserves_slots_and_mixed_reader(self):
        terms = joint_count_terms([self.count, self.direct, self.count], self.ops, self.defs, role_bound=True)
        self.assertEqual(len(terms), 2)
        tables = {(0, "roles"): {(1, 5), (1, 4)}, (2, "roles"): {(1, 5)}}
        for slot in (0, 2):
            owners = terms[f"(count (roles ${slot}) (groups (roles ${slot})))"]
            self.assertEqual(set(owners), {slot+1})
            source, domain = owners[slot+1]["operands"]
            args = [("before-role", slot)]
            self.assertEqual(guard_operand_rows(source, args, self.ops, self.defs, tables), tables[slot, "roles"])
            self.assertEqual(guard_operand_rows(domain, args, self.ops, self.defs, tables), {(1,)})

    def test_joint_ranges_do_not_mix_direct_and_streamed_siblings(self):
        terms = joint_count_terms([self.count, self.count], self.ops, self.defs, role_bound=True)
        a, b = terms
        whole, streamed = {"[null,null]"}, {"[null,1]"}
        for ranges in (whole, streamed):
            checked_joint_ranges(terms, {a:ranges, b:ranges})
        for seen in ({a:whole}, {a:streamed,b:whole}, {a:whole,b:whole,"other":whole}):
            with self.assertRaises(ValueError):
                checked_joint_ranges(terms, seen)

    def test_shared_before_scene_preserves_two_consumers(self):
        other = self.expression(call("groups", call("cardinality", self.arg)))
        terms = joint_count_terms([self.count, other], self.ops, self.defs, role_bound=False)
        term, = terms
        self.assertEqual(set(terms[term]), {1, 2})
        self.assertTrue(checked_joint_ranges(terms, {term:{"[null,null]"}}))
        self.assertFalse(checked_joint_ranges(terms, {term:{"[null,null]", "[null,1]"}}))
        with self.assertRaises(ValueError):
            checked_joint_ranges(terms, {term:{"[null,1]"}})
