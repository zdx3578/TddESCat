from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_effect_invention import InventionAudit, digest, wire_hash
from scripts.v21_effect_boundary import decision, minimum
from scripts.v21_effect_motion import components, evaluate, partitions, reader, separate
from scripts.v21_effect_transport import (
    departure, departure_sample, fibre, flow, reconstruct, separate_frontier,
)


class TransportTests(unittest.TestCase):
    def test_finite_flow_and_coincidences(self):
        self.assertEqual(fibre([[0, 1, 1]], [[1, 1, 0]], 1)["choices"], [[-2, 0], [-1, 0]])
        self.assertEqual(fibre([[1, 0], [0, 0]], [[0, 0], [0, 1]], 1)["choices"], [[1, 1]])
        self.assertEqual(fibre([[0, 1, 1, 0]], [[1, 0, 0, 1]], 1)["status"], "no_ray")
        self.assertEqual(fibre([[0, 1, 1]], [[0, 0, 1]], 1)["status"], "unbalanced")
        self.assertIsNone(flow({(0, 0), (1, 0)}, {(1, 0), (2, 0)}, (-1, 0)))
        with self.assertRaises(ValueError):
            flow(set(), set(), (0, 0))

    def test_negative_coverage_is_required(self):
        rows = [(None, None, [[0, 1, 1, 0]], [[[1, 1, 0, 0]]]),
                (None, None, [[0, 0, 1, 1]], [[[0, 1, 1, 0]]])]
        result = reconstruct(rows, 0, 0, 1, {})
        self.assertEqual(result["good"], [[-1, 0]])
        self.assertEqual(result["exclusions"], [dict(d=[-2, 0], conflict=2, actual=1, predicted=2, matched=1)])
        rows.append((None, None, [[0, 1, 0, 0]], [[[0, 1, 0, 0]]]))
        self.assertEqual(reconstruct(rows, None, 0, 1, {})["status"], "projection_conflict")

    def test_negative_preimage_requires_an_explanation_on_every_frame(self):
        rows = [(None, None, [[1, 1, 0, 0, 0]], [[[2, 1, 1, 0, 0]]]),
                (None, None, [[0, 1, 0, 0, 0]], [[[0, 2, 1, 0, 0]]])]
        before = reconstruct(rows, 0, 1, 2, {}, 2)
        result = reconstruct(rows, None, 1, 2, {}, 3)
        self.assertEqual(before, result["arrival"])
        self.assertEqual(result["status"], "candidate")
        self.assertEqual((result["good"], result["origins"], result["costs"]),
                         ([[1, 0]], [1, 2], [dict(sites=3)]))
        self.assertEqual(departure([[1, 1, 1], [0, 1, 0], [0, 1, 1]], 1, (0, -1)),
                         {(0, 0), (2, 0), (1, 2), (2, 2)})
        self.assertEqual(departure([[1, 1, 0], [0, 1, 0]], 1, (1, 1)), {(0, 0), (1, 0)})
        rows.append((None, None, [[1, 0, 0, 1, 0]], [[[2, 1, 0, 1, 0]]]))
        blocked = reconstruct(rows, 0, 1, 2, {}, 3)
        self.assertEqual(blocked["status"], "departure_conflict")
        self.assertEqual(blocked["samples"][-1]["status"], "fractional")
        self.assertEqual(blocked["samples"][-1]["tested"], 0)

    def test_whole_source_is_necessary_but_integral_moment_is_insufficient(self):
        def examine(a, b):
            return departure_sample([a], [b], 1, 2)["status"]

        self.assertEqual(examine([1, 0, 1], [2, 1, 1]), "fractional")
        self.assertEqual(examine([1, 0, 1, 0, 0], [2, 0, 1, 0, 1]), "constrained")
        self.assertEqual(examine([1, 0, 0, 1, 0, 0], [2, 0, 1, 1, 0, 0]), "no_cover")
        self.assertEqual(examine([1, 0], [1, 0]), "unmoved_source")
        self.assertEqual(examine([0, 0], [0, 0]), "stationary")
        self.assertEqual(examine([1, 0, 0, 1], [2, 1, 1, 2]), "zero_moment")
        self.assertEqual(examine([1, 0, 1], [2, 1, 2]), "unbalanced")
        self.assertEqual(examine([1, 0, 1, 0], [2, 1, 3, 1]), "mixed_target")

    def test_joint_repair_and_minimal_conflicts(self):
        def example(colour, move):
            before = [1, 0, 1, colour, 0, 0]
            after = [0, 1, 1, colour, 0, 0] if move else before
            return None, None, [before], [[after]]

        rows = [example(3, True), example(4, False), example(3, True)]
        old = reconstruct(rows, None, 0, 1, {})
        new = reconstruct(rows, None, 0, 1, {}, 2)
        self.assertEqual(old["status"], "projection_conflict")
        self.assertEqual(new["status"], "candidate")
        proof = new["refinement"]
        self.assertEqual(proof["readers"], [dict(kind="presence", colour=3)])
        self.assertEqual(proof["guards"], [dict(g=[[1]], origins=[1, 3])])
        self.assertEqual(proof["witnesses"][0]["cut"], [1, 2])
        failed = reconstruct([*rows, example(3, False)], None, 0, 1, {}, 2)
        self.assertEqual(failed["refinement"]["status"], "missing_observation")
        split = separate_frontier([{1: 2, 2: 1}, {1: 1, 2: 1}, {1: 2, 2: 1}], [True, False, True])
        self.assertEqual(split["first_alias"], [1, 2])
        self.assertEqual(split["readers"], [dict(kind="count", colour=1)])

    def test_subsets_inferred_from_whole_phases(self):
        rows = [(None, None, [[1, 0, 0, 1, 0], [1, 0, 0, 0, 0]], [[[2, 1, 0, 1, 0], [2, 1, 0, 0, 0]]]),
                (None, None, [[1, 1, 0, 1, 0], [0]*5], [[[2, 1, 1, 1, 0], [0]*5]])]
        for old, value in ((0, 1), (1, 2)):
            prior = reconstruct(rows, 0, old, value, {}, 3)
            proof = reconstruct(rows, 0, old, value, {}, 4)
            self.assertEqual(proof["base"], prior)
            self.assertEqual(prior["status"], "departure_conflict")
            self.assertEqual(proof["good"], [[1, 0]])
            fit, = proof["selection"]["trials"]
            self.assertEqual(fit["guards"], [dict(g=[[2]], origins=[1, 2])])
            p = dict(readers=[reader(proof)], guards=fit["guards"], old=old)
            for _, _, frame, frames in rows:
                sites, cells, projected, updates = evaluate(frame, p)
                self.assertEqual((len(sites), projected, updates), (3, 2, 3))
                self.assertEqual(cells, [[x, y, 1] for x in range(5) for y in range(2)
                                         if frame[y][x] == old and frames[0][y][x] == value])
            for bad in ([[1, 1, 0, 1, 1], [0]*5], [[1, 1, 0, 1, 1], [0, 0, 0, 1, 0]]):
                self.assertEqual(evaluate(bad, p)[1], [])
            p["readers"][0]["fixed"].append([2])
            with self.assertRaisesRegex(ValueError, "Ambiguous"):
                evaluate(rows[0][2], p)
        self.assertEqual(reconstruct(rows[1:]*2, 0, 1, 2, {}, 4)["selection"]["status"],
                         "unresolved_direction")

    def test_partition_conflicts_and_set_information(self):
        horizontal = {(0, 0), (1, 0)}
        vertical = {(2, 1), (2, 2)}
        self.assertEqual(components(horizontal | vertical, 4), [horizontal, vertical])
        self.assertEqual(components(horizontal | vertical, 8), [horizontal | vertical])
        conflict, = partitions([(vertical, {(2, 1), (3, 2)})], (1, 0))
        self.assertEqual(conflict["status"], "mixed_component")
        examples = [(j, pts, pts == horizontal) for j in (1, 2) for pts in (horizontal, vertical)]
        learned = separate(examples, 4)
        self.assertEqual(learned["selected"], [2])
        self.assertEqual(learned["witnesses"][0]["cut"], [2, 3])
        self.assertEqual(separate(examples[:2], 4)["status"], "sparse_motion")
        self.assertEqual(separate([*examples, (3, horizontal, False)], 4)["status"], "unseparated_components")
        self.assertEqual(reader(dict(good=[[1, 0]], selection=dict(source=1, arrival=True, trials=[learned])))
                         ["fields"][0]["algebra"]["merge"], "union")

    def test_destination_handler_and_repeated_source_conflict(self):
        first = [[1, 0, 0, 1, 0], [1, 0, 0, 0, 0]]
        stopped = [[1, 4, 0, 1, 0], [1, 4, 0, 0, 0]]
        rows = [(None, None, first, [[[2, 1, 0, 1, 0], [2, 1, 0, 0, 0]]]),
                (None, None, [[1, 1, 0, 1, 0], [0]*5], [[[2, 1, 1, 1, 0], [0]*5]]),
                (None, None, stopped, [stopped])]
        self.assertEqual(reconstruct(rows, 0, 1, 2, {}, 4)["selection"]["status"], "unseparated_components")
        proof = reconstruct(rows, 0, 1, 2, {}, 5)
        result = proof["selection"]["trials"][-1]
        self.assertEqual(result["selected"], [1, 4])
        self.assertEqual(result["code"], decision(["presence"]))
        program = dict(readers=[reader(proof)], guards=result["guards"], old=1)
        work = {}
        self.assertEqual(evaluate(first, program, work)[1], [[0, 0, 1], [0, 1, 1]])
        self.assertEqual(work, dict(existence=2, numeric=0, positions=3, examined=2, short=1, replies=2))
        self.assertEqual(evaluate(stopped, program, {})[1], [])
        with self.assertRaisesRegex(ValueError, "meter"):
            evaluate(first, program)
        clash = reconstruct([*rows[:2], (None, None, first, [first]), rows[2]], 0, 1, 2, {}, 5)
        result = clash["selection"]["trials"][-1]
        self.assertEqual((result["status"], result["sites"], result["observations"]), ("equal_destination", 4, 2))
        # Two geometric reads and a single destination projection tie on
        # cost. Pick fewer terms, including a single shared gather charge.
        self.assertEqual(minimum([dict(cut=[1, 4]), dict(cut=[2, 4])]), (4,))
        self.assertEqual(minimum([dict(cut=[4]), dict(cut=[5])]), (4, 5))

    def test_existence_is_too_weak_for_same_set_different_counts(self):
        a = [[1, 0], [1, 0], [1, 4]]
        b = [[1, 0], [1, 4], [1, 4]]
        out = [[2, 1]]*3
        rows = [(None, None, a, [out]), (None, None, a[::-1], [out]), (None, None, b, [b])]
        proof = reconstruct(rows, None, 1, 2, {}, 5)
        fit = proof["selection"]["trials"][-1]
        self.assertEqual(fit["ambiguity"], [1, 3])
        self.assertEqual(fit["code"], decision(["count"]))
        both = decision(["presence", "count"])
        self.assertIn("numeric", {node["test"] for node in both})
        for x, expected in ((a, 3), (b, 0)):
            work = {}
            result = evaluate(x, dict(readers=[reader(proof)], guards=fit["guards"], old=1), work)
            self.assertEqual(len(result[1]), expected)
            self.assertEqual(work, dict(existence=0, numeric=1, positions=3, examined=3, short=0, replies=1))

    def test_untriggered_guard_distinguishes_missing_coverage(self):
        before = [[1, 0, 1, 4]]
        image = dict(program=dict(transport_version=2, phase=dict(index=0), old=0, value=1))
        audit = InventionAudit()
        audit.live["ref"] = image
        verdict = [dict(definition="ref", status="no_targets")]
        self.assertEqual(audit.graduate({}, verdict, before, [before])[0]["status"], "awaiting_recurrence")
        self.assertEqual(audit.live, {"ref": image})
        self.assertEqual(audit.graduate({}, verdict, before, [[[0, 1, 1, 4]]])[0]["status"], "new_obligation")
        self.assertFalse(audit.live or audit.admitted)

    def test_protocol_downgrade_and_unchecked_dispatch(self):
        session = dict(frozen=False, effect_invention_version=1, effect_transport_version=1,
                       confirmation_source_version=2)
        for bad in ({}, {"effect_transport_version": True}, {"effect_transport_version": 3}):
            with self.assertRaisesRegex(ValueError, "transport protocol"):
                InventionAudit().verify(session, bad, {}, {}, None, None)

    @unittest.skipUnless(os.getenv("TDDE_TRANSPORT"), "Needs public originals and a transport replay")
    def test_regenerate_from_receipts_after_resigning(self):
        from tests.bench.v21_effect_invention import review
        original, replay = os.environ["TDDE_TRANSPORT"].split(":")
        root = Path(original)
        run = json.loads(Path(replay).read_bytes())[0]
        self.assertGreater(review(root, run)["transport_used"], 0)
        changes = ["direction", "selection", "moment", "support"]
        component_changes = ("adjacency", "component_summary", "fixed", "guard", "direction_proof")
        boundary_changes = ("schedule", "trial_arity", "observations", "operand")
        if run.get("effect_transport_version") in (5, 6):
            self.assertGreater(review(root, run)["boundary_versions"], 0)
            changes.extend(boundary_changes)
        if run.get("effect_transport_version") in (4, 5, 6):
            self.assertGreater(review(root, run)["motion_versions"], 0)
            changes.extend(component_changes)
        if run.get("effect_transport_version") in (3, 4, 5, 6):
            self.assertGreater(review(root, run)["departure_versions"], 0)
            changes.extend(("polarity", "source", "discarded", "replaced"))
        for change in changes:
            edited = deepcopy(run)
            lowering = ("fibre_difference_1" if change in ("polarity", "source", "discarded", "replaced")
                        else "transport_1")
            if change in boundary_changes:
                lowering = "guarded_flow_1"
            if change in component_changes:
                lowering = "component_flow_1"
            gen, image = next((g, i) for row in edited["rows"] for g in [row["judgment"]["generation"]]
                              for i in g["accepted"] if i["lowering"] == lowering)
            old = image["definition"]
            path = image["path"]
            proof = path["route"]["transport"]
            p = image["program"]
            if change == "schedule":
                p["readers"][0]["code"][-1]["left"] = 0
            if change == "trial_arity":
                proof["selection"]["trials"][-1]["arity"] = 0
            if change == "observations":
                proof["selection"]["trials"][-1]["observations"] += 1
            if change == "operand":
                next(f for f in p["readers"][0]["fields"] if "colour" in f)["colour"] += 1
            if change == "adjacency":
                p["readers"][0]["arity"] = 12 - p["readers"][0]["arity"]
            if change == "component_summary":
                p["readers"][0]["fields"][0]["algebra"]["merge"] = "max"
            if change == "fixed":
                p["readers"][0]["fixed"].pop()
            if change == "guard":
                proof["selection"]["trials"][-1]["guards"][0]["origins"].pop()
            if change == "direction_proof":
                proof["base"]["status"] = "candidate"
            if change == "polarity":
                p["readers"][0]["member"] = True
            if change == "source":
                p["readers"][0]["source"] = p["value"]
            if change == "discarded":
                proof.pop("arrival")
            if change == "replaced":
                proof["arrival"]["status"] = "candidate"
            if change == "direction":
                p["readers"][0]["direction"][0] += 1
            if change == "selection":
                r = p["readers"][0]
                r["orientation"] = "pull" if r["orientation"] == "scatter" else "scatter"
            if change == "moment":
                next(a["moment"] for a in proof["samples"] if a["moment"])[0] += 1
            if change == "support":
                proof["origins"].pop()
            path.pop("definition")
            path["definition"] = wire_hash(dict(**path, program=p))
            core = {k: image[k] for k in ("binding", "program", "interface", "lowering")}
            image["definition"] = digest(dict(**core, path=path["definition"]))
            next(a for a in gen["paths"] if a.get("definition") == old)["definition"] = image["definition"]
            if "instances" in gen:
                # Re-sign the executable as well as the path. A stale token
                # would mask failures in independent reconstruction.
                instance = next(v for v in gen["instances"] if v["definition"] == old)
                instance.update(definition=image["definition"], program=digest(dict(p, guards=[g["g"] for g in p["guards"]])))
            with self.assertRaisesRegex(ValueError, "Wrong transport reconstruction|Changed program"):
                review(root, edited)
