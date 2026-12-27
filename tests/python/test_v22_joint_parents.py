from copy import deepcopy
import unittest

from scripts.v14_public_validation import (
    check_joint_selection, checked_output_observation_gain, joint_port_evidence,
    joint_reopened_ports, output_observation_proofs, semantic_digest,
)
from tests.bench.replay_quantity_effects import quantity_semantics
from tests.bench.v22_joint_tasks import parent_reference


class TypedParents(unittest.TestCase):
    def setUp(self):
        action = {"id": 1}
        self.records = {}
        eligible = []
        for i in range(1, 5):
            ref, before = f"e{i}", f"b{i}"
            eligible.append(ref)
            response = dict(game_id="sample", guid="s", levels_completed=1, state="NOT_FINISHED", frame=[[[1, 2]]])
            self.records[before] = dict(event_id=before, sequence=2*i, completion="confirmed"), response
            self.records[ref] = dict(event_id=ref, sequence=2*i+1, completion="confirmed", action=action,
                                     before_ref=before), dict(response)
        definitions = ["same"] * 2
        expression = dict(selectors=["left"], role_layout=None)
        domain, ports = ["sample", 1, [1, 2]], ["small", "large"]
        problem = semantic_digest([domain, action, ports])
        evidence, parents = [], []
        for i, group in enumerate((eligible[:2], eligible[2:]), 1):
            samples = [dict(event=r) for r in group]
            authority = dict(question=f"q{i}", catalog="c", evidence_ref=semantic_digest(samples))
            proof = dict(**authority, samples=samples, structure=expression)
            evidence.append(dict(stable_id="same", typed_evidence=proof))
            binding = semantic_digest(["same", expression["selectors"], expression["role_layout"]])
            origin = f"o{i}"
            references = [group[0], "same"]
            occurrence = semantic_digest([binding, origin, authority, group, group, references])
            parents.append(dict(port=i, origin=origin, authority=authority, reads=group, sources=group,
                                occurrence=occurrence, binding=binding, references=references,
                                refuted=["e3"] if i == 2 else [], pending=["e4"] if i == 2 else []))
        identities = [parent["occurrence"] for parent in parents]
        owner = "constructed-joint-parents1-" + semantic_digest([problem, identities, 2])
        selection = dict(version=1, eligible=eligible, compared=eligible[:2], problem=problem, ports=ports,
                         stamp="1"*64, lineage=parents)
        self.proof = dict(owner=owner, version=3, domain=domain, action=action, selection=selection,
                          definitions=definitions, expressions=[expression]*2,
                          sources=[dict(event=ref) for ref in eligible[:2]])
        self.lookup = output_observation_proofs(None, evidence=evidence)

    def check(self, proof):
        check_joint_selection(proof, self.records.__getitem__, self.lookup)

    def test_compare_meaning(self):
        question = dict(definition_version="old", operand=[[1, 3, 2]], value=2, port=1, holds=True)
        reading = dict(status="supported", raw_value=2, observable=True)
        trace = dict(event="e1", decision=dict(adopted_proofs=[], effect_declarations=[question]),
                     check=dict(action=dict(id=3), effect_query_checks=[reading]))
        packet = dict(traces=[trace], packets=[])
        other = deepcopy(packet)
        other["traces"][0]["decision"]["effect_declarations"][0]["definition_version"] = "new"
        self.assertEqual(quantity_semantics(packet), quantity_semantics(other))
        for field, value in (("holds", False), ("port", 2), ("operand", [[2, 3, 2]])):
            mutated = deepcopy(other)
            mutated["traces"][0]["decision"]["effect_declarations"][0][field] = value
            self.assertNotEqual(quantity_semantics(packet), quantity_semantics(mutated))
        other["traces"][0]["check"]["action"] = dict(id=4)
        self.assertNotEqual(quantity_semantics(packet), quantity_semantics(other))

    def test_joint_rebinding(self):
        def row(x, y, z, u, v):
            a, b, c, d, e = ([[p, 0, 1]] for p in (x, y, z, u, v))
            ports = [dict(port=1, family="translation", operand=a, expected=[1, 0]),
                     dict(port=2, family="pigment", operand=b, expected=2),
                     dict(port=3, family="pigment", operand=c, expected=2),
                     dict(port=4, family="count", operand=dict(instance="c", support=d, count=1), expected=1),
                     dict(port=5, family="pigment", operand=e, expected=2),
                     dict(port=6, family="measurement", operand=dict(instance="a", value=2), expected=1),
                     dict(port=7, family="measurement", operand=dict(instance="b", value=2), expected=2)]
            return ports, [[2, 0], 2, 2, 1, 2, 2, 2]

        first, second = row(0, 1, 2, 4, 5), row(9, 4, 3, 4, 1)
        a, b = joint_port_evidence(*first), joint_port_evidence(*second)
        self.assertEqual(joint_reopened_ports([a]), {1, 2, 3, 6})
        self.assertEqual(joint_reopened_ports([b]), {1, 6})
        self.assertEqual(joint_reopened_ports([a, b]), {1, 2, 3, 4, 6})
        self.assertEqual(joint_reopened_ports([b, a]), {1, 2, 3, 4, 6})

        def original(*_):
            return dict(structure=dict(selectors=[]), sources=[dict(event="training")])

        history = {}
        for n, (ports, values) in enumerate((first, second)):
            for p in ports:
                p.update(origin="o", definition="d", evidence="e")
            probe = dict(ports=ports, scope="scope", previous=[] if not n else ["alfa"], certificate="previous")
            contract = dict(question="question", source="actor", output_observation=probe)
            answer = dict(event=("alfa", "beta")[n], before="prior", value=values, ports=values)
            gain = checked_output_observation_gain(contract, dict(output_answer=answer), history, original, original)
            if n == 0:
                self.assertEqual(gain["consumer"]["kind"], "output_observation")
                first[0][0]["expected"] = None
                self.assertEqual(joint_reopened_ports([joint_port_evidence(*first)]), {1, 3, 6})
        self.assertEqual(gain["consumer"]["kind"], "joint_output_construction")
        self.assertEqual([p["port"] for p in gain["consumer"]["parents"]], [1, 2, 3, 4, 6])

    def test_alternative_parents(self):
        self.check(self.proof)
        self.check({"owner": "constructed-joint-old"})
        for change in (lambda p: p.pop("selection"),
                       lambda p: p["selection"]["lineage"].reverse(),
                       lambda p: p["selection"]["eligible"].append("e3"),
                       lambda p: p["selection"]["compared"].reverse(),
                       lambda p: p["selection"]["compared"].append("e3"),
                       lambda p: p["selection"]["lineage"][0].update(port=True),
                       lambda p: p["selection"]["lineage"][0].update(reads=[]),
                       lambda p: p["selection"]["lineage"][1].update(origin="o1"),
                       lambda p: p["selection"]["lineage"][1].update(references=["same"]),
                       lambda p: p["selection"]["lineage"][1].pop("references"),
                       lambda p: p["selection"]["lineage"][1].update(refuted=["e4"]),
                       lambda p: p["selection"]["lineage"][1]["authority"].update(catalog="forgotten"),
                       lambda p: p["selection"]["ports"].reverse(),
                       lambda p: p["expressions"][0].update(selectors=["right"])):
            changed = deepcopy(self.proof)
            change(changed)
            with self.assertRaises(ValueError):
                self.check(changed)

    def test_rebuild_changes_authority(self):
        fresh = deepcopy(self.proof)
        selection = fresh["selection"]
        old = dict(owner=self.proof["owner"], certificate=semantic_digest(self.proof))
        selection["replaces"] = old
        name = [selection["problem"], [p["occurrence"] for p in selection["lineage"]], 2, old]
        fresh["owner"] = "constructed-joint-parents1-" + semantic_digest(name)
        check_joint_selection(fresh, self.records.__getitem__, self.lookup, {old["certificate"]: self.proof}.__getitem__)
        with self.assertRaises(ValueError):
            check_joint_selection(fresh, self.records.__getitem__, self.lookup, lambda ref: fresh)
        fresh["owner"] = self.proof["owner"]
        with self.assertRaises(ValueError):
            check_joint_selection(fresh, self.records.__getitem__, self.lookup, lambda ref: self.proof)

    def test_same_command_and_receipt_intersection(self):
        def offer(name, x, *refs):
            return dict(supplier=name, command=[6, x, 1], sources=[[r, i] for i, r in enumerate(refs)])

        targets = {"a": [offer("a", 2, "s1", "s2"), offer("alias", 2, "s1", "s2"),
                         offer("repeat", 2, "s2", "s2")],
                   "b": [offer("b", 2, "s1", "s2"), offer("other", 3, "s1", "s2")]}
        members = {"a": {(1, 2): (3, 3)}, "b": {(1, 2): (3, 6)}}
        evidence = parent_reference(targets, members)
        self.assertEqual(evidence["positions"], [[1, 2, 1, 1], [1, 2, 2, 1]])
        self.assertEqual(evidence["same_command"], 3)
        self.assertEqual(evidence["incompatible"], 2)

    def test_later_rows_and_observation_boundary(self):
        self.records["e4"][0]["action"] = {"id": 2}
        with self.assertRaises(ValueError):
            self.check(self.proof)
        self.records["e4"][0]["action"] = {"id": 1}
        self.records["e3"][1]["guid"] = "another"
        with self.assertRaises(ValueError):
            self.check(self.proof)
