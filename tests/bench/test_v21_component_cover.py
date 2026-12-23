from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_component_cover import certificate, check_packet, originals

DOMAINS = os.environ.get("TDDE_V21_COMPONENT_COVER")


class InclusionProof(unittest.TestCase):
    def test_lineage_direction_and_scope(self):
        ops = {}

        def operation(kind, *args, **layout):
            ref = "op_" + f"{len(ops):064x}"
            ops[ref] = dict(descriptor=dict(kind=kind, layout=layout))
            return "(" + " ".join([ref, *args]) + ")"

        def count(left, domain, field=0):
            return operation("CountDistinct", left, domain, groups=[field], distinct=[1])

        edges = operation("Atom", "$0", name="adjacent-4", phase="before")
        colors = operation("Atom", "$0", name="color-4", phase="before")
        other = operation("Atom", "$0", name="color-8", phase="before")
        domain = operation("Project", colors, columns=[0])
        selected = operation("SelectEqual", colors, left=1, value=0)
        projected = operation("Join", edges, selected, output=[1, 0, 3], shared=[[1, 0]], distinct=[])
        self.assertEqual(certificate(count(projected, domain), ops, {}), (4, 1))
        self.assertEqual(certificate(count(projected, domain, 1), ops, {}), (4, 0))
        for unsupported in (count(projected, operation("Project", other, columns=[0])),
                            count(projected, operation("Project", selected, columns=[0])),
                            count(projected, operation("Project", colors, columns=[1])),
                            count(projected, domain, 2), count(operation("Union", edges, edges), domain)):
            self.assertIsNone(certificate(unsupported, ops, {}))


@unittest.skipUnless(DOMAINS, "No original component coverage comparison mounted")
class IssuedDomainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        public, path = map(Path, DOMAINS.split(os.pathsep))
        cls.reference = json.loads((path / "1-reference.json").read_bytes())
        cls.trial = json.loads((path / "1-proof.json").read_bytes())
        cls.seen, cls.active = originals(public, cls.reference)

    def test_grant_rebinding(self):
        result = check_packet(self.trial, self.reference, self.seen, self.active, True)
        self.assertGreater(len(self.active), 0)
        self.assertEqual(result["terms_count_inclusions"], len(self.active))
        with self.assertRaises(ValueError):
            check_packet(self.trial, self.reference, self.seen, set(), True)
        with self.assertRaises(ValueError):
            check_packet(self.trial, self.reference, self.seen, self.active, False)

    def test_nested_costs(self):
        for field, change in (("input_bytes", 1), ("input_ns", self.trial["ns"]+1),
                              ("gc_ns", False), ("input_gc_ns", self.trial["gc_ns"]+1)):
            with self.assertRaises(ValueError):
                check_packet(dict(self.trial, **{field: change}), self.reference, self.seen, self.active, True)

    def test_cannot_omit_essential_work_or_substitute_a_proof(self):
        key = min(self.active)
        for change in ("domain_rows", "inputs", "inclusions", "witness"):
            trial = deepcopy(self.trial)
            for leg in ("terms", "repeated"):
                arm = trial[leg][key]["pull"]
                if change == "witness":
                    arm["result"]["witness"] = "witness-"+"0"*64
                else:
                    arm["work"]["handler"]["counts"][change] += 1
            with self.assertRaises(ValueError):
                check_packet(trial, self.reference, self.seen, self.active, True)
