import copy
import json
import os
from pathlib import Path
import unittest

from scripts.v20_joint_role_methods import JointMethodAudit, check_program, method_service, observed
from tests.bench.v14_computation_process import digest


class JointReaderTest(unittest.TestCase):
    def test_occupied_groups_and_necessary_fields(self):
        cases = {
            f"a{i}": dict(before=f"b{i}", point=[i, 0], cells=i % 2 + 1, answer=bool(i % 2), groups={f"g{i}"})
            for i in range(4)
        }
        cols = ["relative", "cells", "pigment", "template", "previous", "point"]
        body = dict(version=1, generator=dict(columns=cols, costs=[1] * 6, failures=[]),
                    fields=["cells"], sources=list(cases), reads=sorted([*cases, *(r["before"] for r in cases.values())]),
                    repairs=[dict(left=f"a{i}", right=f"a{i+1}", distinction=dict(kind="query", left=False, right=True))
                             for i in (0, 2)], deletion=[dict(field="cells", left="a0", right="a1")],
                    query=dict(variables=[[0], [1]], ports=[2], facts=[dict(name="equal", ports=[2])]),
                    bindings=[dict(key=[1], answer=False), dict(key=[2], answer=True)])

        def verify(material, rows):
            return check_program(dict(material=material, definition=digest(material)), rows, [])

        self.assertEqual(verify(body, cases), body)
        for changes in [dict(fields=["point"]), dict(sources=["a0"]), dict(query={}),
                        dict(bindings=body["bindings"][1:]), dict(deletion=[])]:
            with self.assertRaises(ValueError):
                verify(dict(body, **changes), cases)
        cases["a3"]["groups"] = cases["a1"]["groups"]
        with self.assertRaises(ValueError):
            verify(body, cases)

    def test_undispatched_and_unread(self):
        site = dict(kind="object", alternatives=[], point=[1, 2], component={})
        trace = dict(selected=site, phases=[dict(component="changed"), dict(component="held")])
        action = dict(id=6, x=1, y=2)
        event = dict(action=action, before_ref="p")
        subject = [dict(before="p", binding=site, expected=True, window="ordered_receipt")]
        self.assertEqual(method_service(subject, trace, event), ("resolved", "joint_role_supported"))
        trace["phases"][0]["component"] = "unread"
        self.assertIsNone(observed(trace))
        self.assertEqual(method_service(subject, trace, event), ("pending", "joint_role_unread"))
        with self.assertRaises(ValueError):
            method_service(subject, trace, dict(event, action=dict(action, x=2)))
        with self.assertRaises(ValueError):
            JointMethodAudit().verify(dict(joint_role_method_version=1, frozen=False), {}, {}, event,
                                      dict(available_actions=[6, 3]), dict(id=1), {})

    @unittest.skipUnless(os.getenv("TD_JOINT_METHOD_CASES"), "Needs Julia's complete public trace fixture")
    def test_native_reader_roundtrip(self):
        rows = json.loads(Path(os.environ["TD_JOINT_METHOD_CASES"]).read_bytes())

        def verify(steps):
            audit = JointMethodAudit()
            for row in steps:
                audit.verify(dict(joint_role_method_version=1, frozen=False), **row)
            return audit.counts

        counts = verify(rows)
        self.assertEqual((counts["certified"], counts["changed_command"], counts["refuted"]), (1, 2, 1))
        for i, field, value in ((6, "check", {"status": "missing_origin"}),
                                (9, "decision", {"expected": False}),
                                (10, "check", {"release": "invalid"}),
                                (11, "decision", {"influence": None}),
                                (12, "check", {"withdrawal": None})):
            mutant = copy.deepcopy(rows)
            mutant[i][field]["joint_role_method"].update(value)
            with self.assertRaises(ValueError):
                verify(mutant)
