from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_common_actions import controls_without_proposal, verify_selection, verify_worker
from tests.bench.v14_program_process import wire_hash
from tests.bench.v21_common_online import check_basis, check_edges


def worker_ticket():
    commands = [[1, -1, -1], [2, -1, -1]]
    proof = dict(moves=[[2, 3, 1], [3, 2, 1]], bindings=commands, paths=[[1, 1], [2]], initial=[1], targets=[3])
    data = dict(actions=commands, costs=[2, 1], changes=[0, 1], supported=False, proof=proof,
                predictions=[[[1, 1], [1, 1]], [[2, 2], [1, 2]], [[1, 1], [1, 1]], [None, [1, 3]]])
    scope = dict(protocol="compute/v2", operation="common_experiment", backend_pin="test", request_id=4,
                 snapshot="before", evidence_cutoff="before", input_digest=wire_hash(data))
    result = dict(classes=3, separated=[1, 0], unknown=[1, 0], selected=1, tied=[1], traces=[[[2], [3]], [[3]]])
    return dict(status="completed", elapsed_ns=12, input=data, result=result, pin="test", scope=scope,
                read_dependencies=[dict(field=k, sha256=wire_hash(v)) for k, v in data.items()])


class ReceiptAudit(unittest.TestCase):
    def test_duplicate_answers_unknowns_and_worker_identity(self):
        example = worker_ticket()
        self.assertEqual(verify_worker(example, "before"), [1, -1, -1])
        for section, name, value in (("input", "changes", [2, 3]), ("scope", "evidence_cutoff", "after"),
                                     ("result", "separated", [3, 0]), ("result", "unknown", [0, 0]),
                                     ("result", "selected", 2), ("result", "traces", [[[1], [3]], [[3]]])):
            changed = deepcopy(example)
            changed[section][name] = value
            with self.assertRaises(ValueError):
                verify_worker(changed, "before")

    def test_replaced_proposal_has_no_credit(self):
        command = [1, -1, -1]
        probe = dict(command=command)
        candidate = dict(source="intervention", action=dict(id=1), reason="sample_action_alternative",
                         common_probe=probe, control=False)
        event = dict(before_ref="before", action=dict(id=2))
        control = dict(status="offered", issued=[2, -1, -1], before="before", command=command, probe=probe,
                       backend=worker_ticket(), matched=False, adopted=False, sources=["real"], plan=None)
        ticket = dict(version=3, before="before", reads=["real"], control=control)
        arb = dict(candidates=[candidate], choice=dict(action=event["action"]))
        decision = dict(action=event["action"], adjacent_effect=ticket, task_arbitration=arb)
        verify_selection(decision, event)
        control["adopted"] = True
        with self.assertRaises(ValueError):
            verify_selection(decision, event)
        control["adopted"] = False
        candidate["control"] = True
        with self.assertRaises(ValueError):
            verify_selection(decision, event)
        candidate.update(ready=True, control=False)
        with self.assertRaisesRegex(ValueError, "counterfactual"):
            controls_without_proposal(arb, None, set())

    def test_directed_adjacency_and_first_split(self):
        group = [[0, 0], [0, 1]]
        members = [group, [[2, 0], [2, 1]]]
        proof = dict(version=1, roles=2, vertices=4, templates=1, rows=4, template_rows=2,
                     generators=4, status="commutes", bindings="unique", first_conflict=None)
        rule = dict(structure=proof, alternatives="1", sites=[g[0] for g in members], members=members,
                    move=[2, 1], blocks=[dict(sources=[1], targets=[2]), dict(sources=[2], targets=[1])])
        check_basis(rule)
        proof["rows"] = 2
        with self.assertRaises(ValueError):
            check_basis(rule)
        image = np.array([[3, 0, 4], [4, 0, 4]])
        conflict = dict(role=1, p=[0, 0], q=[0, 1], d=[0, 1], a=3, b=4)
        record = dict(status="split", rows=4, broken=2, split=[1], first_conflict=conflict)
        check_edges(members, image, record)
        conflict["q"] = [2, 0]
        with self.assertRaises(ValueError):
            check_edges(members, image, record)
