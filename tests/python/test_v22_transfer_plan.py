"""No reply can change a role plan or erase its missing claims."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_capture_identity import action_category_identity, file_digest
from scripts.v22_reader_branches import charts, proposals
from scripts.v22_transfer_scope import learn, predict, folds, digest
from scripts.v22_transfer_plan import checked, settle, verify, launch_files


def panel():
    before = [[0, 7, 7, 0, 3, 7, 7, 3]]
    rows = {1: [[0, 2, 2, 0, 3, 7, 7, 3]], 5: [[0, 7, 7, 0, 3, 4, 4, 3]]}
    return dict(frame=before, arms=[dict(command=[6, i, 0], frames=[rows.get(i, before)]) for i in range(8)])


def program(panels, request):
    models, rules = learn(panels)
    return dict(models=list(map(digest, models)), rules=rules, claims=predict(models, rules, request))


def make(root):
    def save(name, data):
        (root/name).write_text(json.dumps(data))
        return file_digest(root/name)

    panels = [panel()]
    req = dict(frame=[[0, 0, 7, 7, 0, 0]], menu=[6], commands=[[6, 2, 0], [6, 1, 0]])
    models = list(map(charts, panels))
    source = dict(training=save("panels.json", panels), application=save("binding.json", req))
    save("branch-model.json", dict(**source, structures=models, branches=[proposals(m, req) for m in models]))
    native = dict(**source, backend=action_category_identity())
    save("scope-model.json", dict(**native, **program(panels, req)))
    tests = [dict(k=k, active=ids, training=digest(train), **program(train, test), commands=test["commands"])
             for k, ids, train, test in folds(panels, req, 5)]
    save("scope-holdout.json", dict(**native, n=5, answers=tests))
    return {p.name: file_digest(p) for p in root.iterdir()}


class RolePlan(unittest.TestCase):
    def test_issued_claims_cannot_be_extended_after_the_receipt(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            ticket = make(root)
            plan = checked(root, ticket)
            self.assertEqual(set(launch_files()), set(ticket))
            issued = deepcopy(plan.commitment)
            self.assertEqual(issued["commands"], 2)
            replies = {(6, 2, 0): [[0, 0, 2, 2, 0, 0]], (6, 1, 0): None}
            result = settle(plan, issued, replies)
            self.assertEqual((result["mode"], result["summary"]["agreed"]["newly_supported"]),
                             ("precommitted", 1))
            self.assertRaisesRegex(ValueError, "commands", settle, plan, issued, {(6, 2, 0): replies[6, 2, 0]})
            self.assertRaisesRegex(ValueError, "commitment", settle, plan, dict(issued, commands=1), replies)
            plan.issued["claims"][0]["members"].reverse()
            self.assertRaisesRegex(ValueError, "commitment", settle, plan, issued, replies)

    def test_tamper_with_alternate_program_and_denominator(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            ticket = make(root)
            plan = checked(root, ticket)
            replies = {(6, 2, 0): [[0, 0, 2, 2, 0, 0]], (6, 1, 0): None}
            result = settle(plan, plan.commitment, replies)
            request = dict(generated=ticket, scope=plan.commitment)
            manifest = dict(verifier=dict(benchmarks={"v22_transfer_plan.jl": "hash"}))
            self.assertEqual(verify(root, manifest, request, result, result, replies), result)
            self.assertRaisesRegex(ValueError, "missing", verify, root, manifest, dict(generated={}), None, None, replies)
            self.assertIsNone(verify(root, dict(verifier=dict(benchmarks={})), dict(generated={}), None, None, replies))
            self.assertRaisesRegex(ValueError, "changed", verify, root, manifest, request, {}, result, replies)
            path = root/"scope-holdout.json"
            data = json.loads(path.read_text())
            data["answers"][0]["training"] = data["training"]
            path.write_text(json.dumps(data))
            self.assertRaisesRegex(ValueError, "changed", checked, root, ticket)
            ticket[path.name] = file_digest(path)
            self.assertRaisesRegex(ValueError, "misassigned", checked, root, ticket)
