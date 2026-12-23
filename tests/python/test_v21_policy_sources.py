"""Confirmation-root admission, including indirect and withheld-only aliases."""
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v21_policy_sources import check_partition, check_policy_branch
from tests.bench.v14_policy_evidence import policy_history_in_scope


class PolicySourceTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.public = Path(tmp.name)
        for name in ("events", "checks"):
            (self.public / name).mkdir()
        self.sequence = {}
        self.roots = {}
        for i in range(1, 15):
            ref, command = f"r{i}", f"c{i}"
            self.sequence[ref] = i
            action = {"id": 1}
            root = {5: "r2", 7: "r6", 10: "r8"}.get(i, ref)
            self.roots[ref] = root
            before = f"r{i-1}"
            event = dict(event_id=ref, before_ref=before, completion="confirmed", action=action, command_ref=command)
            check = dict(event_ref=ref, coverage=dict(confirmation_group=root, before=before, action=action))
            (self.public / "events" / (ref+".json")).write_text(json.dumps(event))
            (self.public / "checks" / (command+".json")).write_text(json.dumps(check))
        rows = [dict(event=f"r{i-1}", steps=[f"r{i}"], at=0, positive=i <= 10,
                     edges=[], controls=[], outcomes=[], reads=sorted([f"r{i-1}", f"r{i}"]))
                for i in range(2, 15, 2)]
        self.part = dict(version=1, snapshot="r14", rows=rows, roots=self.roots, components=[1, 2, 1, 1, 1, 6, 7],
                         status="separate", training=[2, 6], held=[5, 7, 1, 3, 4], missing=[])

    def verify(self, part):
        return check_partition(self.public, self.sequence, "r14", part, training=self.sequence)

    def test_indirect_links_and_two_separate_holdouts(self):
        train, held = self.verify(self.part)
        self.assertEqual([r["event"] for r in train], ["r3", "r11"])
        self.assertEqual([r["event"] for r in held], ["r9", "r13", "r1", "r5", "r7"])
        with self.assertRaises(ValueError):
            check_partition(self.public, self.sequence, "r14", self.part, training=set(self.sequence) - {"r1"})

    def test_missing_confirmation_or_relabelled_prefix_never_licenses(self):
        for changed in (dict(snapshot="r13"), dict(components=list(range(1, 8))),
                        dict(training=[2, 3, 6]), dict(held=[5, 7]), dict(held=[4, 7, 1, 3, 5]),
                        dict(training=[True, 6]), dict(roots=dict(self.roots, r7="r7"))):
            with self.assertRaises(ValueError):
                self.verify(dict(self.part, **changed))
        for changed in (dict(reads=["r10"]), dict(event="r10"), dict(at=1), dict(positive=1),
                        dict(steps=["r7", "r10"]), dict(reads=["r10", "r8", "r9"])):
            p = deepcopy(self.part)
            p["rows"][4].update(changed)
            with self.assertRaises(ValueError):
                self.verify(p)
        (self.public / "checks/c2.json").unlink()
        with self.assertRaises(ValueError):
            self.verify(self.part)

    def test_actual_branch_has_to_read_an_unrelated_confirmation(self):
        ref = "r15"
        self.sequence[ref] = 15
        present = {"action_input": {"id": 1}, "available_actions": [1, 2], "frame": [[[1, 0], [0, 0]]]}
        raw = json.dumps(present).encode()
        digest = sha256(raw).hexdigest()
        (self.public / "blobs").mkdir()
        (self.public / "blobs" / digest).write_bytes(raw)
        event = dict(event_id=ref, before_ref="r14", command_ref="c15", action={"id": 1},
                     response_blob=digest, completion="confirmed")
        (self.public / "events/r15.json").write_text(json.dumps(event))
        check = dict(event_ref=ref, coverage=dict(confirmation_group=ref, before="r14", action=event["action"]))
        file = self.public / "checks/c15.json"
        file.write_text(json.dumps(check))
        layout = dict(determinacy=dict(version=4, partition=self.part, history=None),
                      guard={"var": "x"}, atoms={"x": dict(kind="previous_action", value=1)})
        frozen = dict(event=ref, root=ref, writer=None, support=[])

        def evaluate(source, value=True):
            return check_policy_branch(self.public, self.sequence, ref, layout,
                                       dict(source=source, outcome=value), "branch")

        self.assertTrue(evaluate(frozen))
        for altered in (dict(writer="r10", support=[None]), dict(event="r14"), dict(root="r9"), dict(writer="r1")):
            with self.assertRaises(ValueError):
                evaluate(dict(frozen, **altered))
        for outcome in (False, 1, None):
            with self.assertRaises(ValueError):
                evaluate(frozen, outcome)
        check["coverage"]["confirmation_group"] = "r8"
        file.write_text(json.dumps(check))
        with self.assertRaises(ValueError):
            evaluate(dict(frozen, root="r8"))

    def test_command_domain_is_not_open_on_the_new_proof(self):
        proof = dict(version=4, history=dict(domain=[[3, -1, -1]]))
        self.assertFalse(policy_history_in_scope(proof, None))
        self.assertFalse(policy_history_in_scope(proof, [3, 0, 0]))
        self.assertTrue(policy_history_in_scope(proof, [3, -1, -1]))

    @unittest.skipUnless(os.environ.get("TDDE_POLICY_SOURCES"), "Frozen policy inputs were not configured")
    def test_recheck_recorded_policy_inputs(self):
        from tests.bench.v21_policy_sources import audit
        result = audit(*map(Path, os.environ["TDDE_POLICY_SOURCES"].split(os.pathsep)))
        self.assertTrue(result["unique_refused_partitions"] > 0)
        self.assertGreater(result["policy_sources/missing_sources"], 0)
        self.assertGreater(result["policy_sources/insufficient_groups"], 0)
        self.assertGreater(result["policy_determinacy/held_out_failed"], 0)
