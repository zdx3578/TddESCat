import json
import os
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.v21_open_programs import checked_program
from scripts.v22_role_handoffs import read_handoffs
from tests.bench.v14_numeric_process import checked_partition_interface


class EffectDiagrams(unittest.TestCase):
    def test_residual_arrays_preserve_signed_values_and_order(self):
        from tests.bench.v14_computation_process import wire
        self.assertEqual(wire([(), (2, (-1, 0)), (2,)]), wire([[], [2, [-1, 0]], [2]]))
        self.assertNotEqual(wire((1, 2)), wire((2, 1)))
        self.assertNotEqual(wire(()), wire({}))
        with self.assertRaises(ValueError):
            wire({1, 2})

    @unittest.skipUnless(os.environ.get("TDDE_OPEN_PROGRAMS"), "Bound public programs")
    def test_sources_order_calls_and_identity(self):
        sessions = json.loads(Path(os.environ["TDDE_OPEN_PROGRAMS"]).read_bytes())
        shared = False
        for run in sessions:
            public = Path(run["public"])
            for binding in run["bindings"].values():
                event = json.loads((public / "events" / (binding["event_ref"] + ".json")).read_bytes())
                evidence = json.loads((public / "checks" / (event["command_ref"] + ".json")).read_bytes())["evidence"]
                proof = checked_program(binding, event, evidence)
                shared |= proof["inputs"] < 2*len(binding["effects"])
                for edit in ("origin", "port", "input", "value", "alias", "calls", "stale"):
                    bad = deepcopy(binding)
                    graph = bad["open_program"]["graph"]
                    if edit == "origin":
                        graph["ports"][0]["source"] = "substituted"
                    elif edit == "port":
                        graph["wires"][-1]["args"].reverse()
                    elif edit == "input":
                        graph["wires"][-1]["reads"].reverse()
                    elif edit == "value":
                        bad["open_program"]["result"] = "foreign"
                    elif edit == "alias":
                        bad["role_slots"][0][0] = bad["role_slots"][0][1]
                    elif edit == "calls":
                        bad["open_program"]["calls"] += 1
                    elif edit == "stale":
                        bad["binding_witnesses"][0][bad["interfaces"][0]["before"]] = "lost"
                    with self.subTest(edit=edit, event=binding["event_ref"]), self.assertRaises(ValueError):
                        checked_program(bad, event, evidence)
        self.assertTrue(shared)

    @unittest.skipUnless(os.environ.get("TDDE_PARTITION_READERS"), "Julia partition readers")
    def test_protected_answers_and_deletions(self):
        case = json.loads(Path(os.environ["TDDE_PARTITION_READERS"]).read_bytes())
        checked_partition_interface(**case)
        # The reconstructed partition uses tuples for grouping. Hashing
        # must still match the original ordered Julia vectors.
        restored = dict(case, residuals=[tuple(values) for values in case["residuals"]])
        checked_partition_interface(**restored)
        with self.assertRaises(ValueError):
            checked_partition_interface(**dict(case, residuals=[(7, 1), (-1,), (7, 1), (-1,)]))
        for key in ("authority", "output", "position", "same_event", "lost"):
            changed = deepcopy(case)
            reader = changed["rewrite"]["reader"]
            if key == "authority":
                reader["control"] = True
            elif key == "output":
                reader["classes"][0]["correction"] = [3]
            elif key == "position":
                changed["samples"][1]["interface_rows"] = changed["samples"][0]["interface_rows"]
            elif key == "same_event":
                reader["after_withdrawal"][0] = 1
            elif key == "lost":
                del reader["rows"][0]
            with self.subTest(key=key), self.assertRaises(ValueError):
                checked_partition_interface(**changed)


class HandoffMonitor(unittest.TestCase):
    """Ordered public jobs whose receipts are reconstructed independently."""
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.write("learning/session.json", dict(role_resolution_version=1, open_program_version=1,
                                                   unclaimed_version=2))
        self.entry(0, reset=True)

    def write(self, name, obj):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")))
        return path

    def entry(self, i, *, reset=False, submit=True):
        from scripts.v21_open_programs import reconstruct
        from scripts.v21_scoped_claims import digest
        before, ref, command = f"e-c{i-1}", f"e-c{i}", f"c{i}"
        old, new = 2-i % 2, 1+i % 2
        action = dict(id=0 if reset else 1)
        response = dict(frame=[[[new, new]]], guid="session", game_id="test", state="NOT_FINISHED",
                        levels_completed=0)
        receipt = digest(response)
        self.write(f"blobs/{receipt}", response)
        event = dict(event_id=ref, action=action, before_ref=None if reset else before,
                     response_blob=receipt, command_ref=command, completion="confirmed")
        self.write(f"events/{ref}.json", event)
        if reset:
            return
        effects = [dict(family="pigment", before=[[x, 0, old]], after=[[x, 0, new]], changed=[[x, 0]],
                        values=[old, new], context={}) for x in range(2)]
        evidence = dict(event_ref=ref, before_ref=before, frames=[0, 0], action=action, effects=effects,
                        alternatives=[], public_delta={}, complete=True, residual=[])
        self.write(f"checks/{command}.json", dict(evidence=evidence))
        if not submit:
            return
        root, op, prefix = "event-"+ref, "action-"+ref, "public-prefix-through-"+before
        left, right = "state-"+before, "state-"+ref
        witness = {root: ref, op: digest(action), left: [before, 0], right: [ref, 0], prefix: before}
        types = {root: ["Event", "event"], op: ["PublicCommand", "event"], left: ["SceneBefore", "before"],
                 right: ["SceneAfter", "after"], prefix: ["PublicHistoryPrefix", "before"]}
        edges, queries = [], []
        for n, row in enumerate(effects, 1):
            pre, post = f"before-component-{n}", f"after-component-{n}"
            types[pre], types[post] = ["RoleBefore", "before"], ["RoleAfter", "after"]
            witness[pre], witness[post] = digest(row["before"]), digest(row["after"])
            queries.append(digest(["pigment", None, row["before"], row["after"], row["values"]]))
            edges.append(dict(ref=f"{root}-effect-{n}", before=pre, after=post, distinct=[],
                              incidence=[[root, op], [root, left], [root, right], [prefix, left],
                                         [left, pre], [right, post], [pre, post]]))
        binding = dict(evidence, qualified_queries=queries, omitted_queries=[], binding_witnesses=[witness],
                       interfaces=edges, role_slots=[[0, 1], [2, 3]], catlab_event=1,
                       variable_types=types, variable_map={k: n for n, k in enumerate(types, 1)},
                       catlab_role_vertices=[[6, 7], [8, 9]])
        binding["open_program"] = reconstruct(binding, event, evidence)
        job = dict(dispositions={ref: "compiled"}, events=[evidence], open_program_version=1,
                   role_resolution_version=1, bindings={"effects-"+ref: binding}, interface_failures={},
                   role_questions={}, scope_complete=True)
        folder = f"learning/job-{i:06d}"
        self.write(folder+"/batch.json", dict(inputs=[[before, ref, receipt]]))
        path = self.write(folder+"/observations.json", job)
        return path, job, event

    def test_source_order_rebuilt_after_an_otherwise_valid_permutation(self):
        from scripts.v21_open_programs import reconstruct
        path, job, event = self.entry(1)
        report = read_handoffs(self.root)
        self.assertEqual(report["totals"]["consumed"], 1)
        self.assertEqual(report["totals"]["reads"], 4)
        self.assertEqual(report["totals"]["wire_occurrences"], 10)
        self.assertEqual(report["totals"]["wire_reordered"], 5)
        self.assertEqual(report["rows"][0]["eligible"], [1, 2])
        bad = deepcopy(job)
        b = bad["bindings"]["effects-e-c1"]
        for key in ("effects", "qualified_queries", "interfaces", "catlab_role_vertices", "role_slots"):
            b[key] = list(reversed(b[key]))
        for i, edge in enumerate(b["interfaces"], 1):
            edge["ref"] = f"event-e-c1-effect-{i}"
        b["open_program"] = reconstruct(b, event, bad["events"][0])
        self.write(path, bad)
        with self.assertRaisesRegex(ValueError, "occurrences"):
            read_handoffs(self.root)
        self.write(path, job)
        changed = deepcopy(job["events"][0])
        changed["effects"][0]["after"][0][2] = 5
        self.write("checks/c1.json", dict(evidence=changed))
        with self.assertRaisesRegex(ValueError, "e-c1.*member"):
            read_handoffs(self.root)

    def test_coverage_windows_restart_and_exclude_unknown_answers(self):
        for i in range(1, 16):
            self.entry(i, submit=i not in (9, 13, 14))
        self.entry(16, reset=True)
        self.entry(17, submit=False)
        report = read_handoffs(self.root)
        a, b = report["segments"]
        self.assertEqual(a["attempts"]["trend"], "worsening_twice")
        self.assertEqual(b["attempts"]["trend"], "insufficient")
        self.assertNotIn("availability", b)
        self.assertEqual(report["totals"]["pending"], 4)
        self.assertEqual(report["totals"]["consumed"], 12)
        self.write("learning/job-000001/batch.json", dict(inputs=[["e-c16", "e-c1", "other"]]))
        with self.assertRaisesRegex(ValueError, "different role job evidence"):
            read_handoffs(self.root)

    def test_duplicate_attempt_has_no_duplicate_effect_credit(self):
        path, job, event = self.entry(1)
        batch = json.loads((path.parent / "batch.json").read_bytes())
        self.write("learning/job-000002/batch.json", batch)
        self.write("learning/job-000002/observations.json", job)
        report = read_handoffs(self.root)
        self.assertEqual(report["totals"]["consumed"], 1)
        self.assertEqual(report["totals"]["outputs"], 2)
        self.assertEqual(len(report["rows"][0]["attempts"]), 2)
        self.assertEqual(report["verification"]["programs"], 2)
        self.write("learning/job-000001/assessment.json", dict(complete=True))
        with self.assertRaisesRegex(ValueError, "duplicate completed"):
            read_handoffs(self.root)

    def test_session_and_sequence_are_the_only_exchange_width_correction(self):
        from tests.bench.v22_binding_replay import compare_sequences
        original, replayed = [], []
        for number in range(1, 11):
            initial, probe = number, number*2-1
            old, new = 14+len(str(initial)), 15+len(str(probe))
            base = dict(number=number, game="g", status="bound", traffic=[1, old+4, old+5, 10], interfaces=1,
                        pushout=[0, 0, 0, 0], sources=f"s-{number}")
            audit = dict(session_digits=15, after_join=probe, after_replay=probe+1, traffic=[1, 100, 100, 4],
                         counters=dict(role_port_fetches=2, role_port_reuses=0, role_program_verified=1,
                                       role_wire_occurrences=5, role_wire_reordered=0),
                         outputs=1, withdrawn=False)
            original.append(base)
            replayed.append(dict(base, traffic=[1, new+4, new+5, 7], handoff=audit))
        totals = compare_sequences(original, replayed, 14)
        self.assertEqual((totals["baseline_requests"], totals["replay_requests"]), (10, 20))
        for mutation in ("ordinal", "request", "reply", "source", "counter"):
            bad = deepcopy(replayed)
            if mutation == "ordinal":
                bad[5]["handoff"]["after_join"] += 1
            elif mutation == "source":
                bad[5]["sources"] = "other"
            elif mutation == "counter":
                bad[5]["handoff"]["counters"]["role_wire_reordered"] = 6
            else:
                bad[5]["traffic"][1 if mutation == "request" else 2] += 1
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                compare_sequences(original, bad, 14)
