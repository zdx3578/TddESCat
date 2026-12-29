"""Fault injection into an actual frozen proposal produced by v22_response_admission.jl."""
from copy import deepcopy
import json
from itertools import product
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from scripts.v22_operational import _axis_agreement, audit_domain, digest, members, projection, verify_joint_images

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/v22_admission.json"


def verify(sample):
    return audit_domain(**sample, before="u", menu=[1, 2, 5, 6, 7])


class TestOperational(unittest.TestCase):
    def setUp(self):
        self.sample = json.loads(FIXTURE.read_text())

    def test_axis_index_agrees_with_raw_history_for_every_unresolved_and_conflicting_fibre(self):
        rows = [dict(command=cmd, radius=r, offsets=((cmd, r),))
                for cmd, r in ((1, 0), (1, 0), (1, 1), (2, 0))]
        points = [*rows, dict(command=3, radius=2, offsets=())]
        for keys in ([], [["command"]], [["radius"], ["command", "offsets"]]):
            for values in product((None, (0,), (1,)), repeat=len(rows)):
                agrees = _axis_agreement(rows, values, keys)
                for point, expected in product(points, ((0,), (1,))):
                    exact = all({v for r, v in zip(rows, values, strict=True)
                                 if projection(r, k) == projection(point, k)} == {expected} for k in keys)
                    self.assertIs(agrees(point, expected), exact)

    def test_only_reached_axes_are_indexed_and_repeated_commands_keep_every_row(self):
        rows = [dict(command=i, radius=1) for i in range(8)]
        values = [(i,) for i in range(8)]
        agrees = _axis_agreement(rows, values, [["command"], ["radius"]])
        with patch("scripts.v22_operational.projection", wraps=projection) as read:
            self.assertFalse(agrees(rows[0], (1,)))
            self.assertEqual(read.call_count, len(rows)+1)
            self.assertFalse(agrees(rows[0], (0,)))
            self.assertEqual(read.call_count, 2*len(rows)+3)
            self.assertFalse(agrees(rows[1], (1,)))
            self.assertEqual(read.call_count, 2*len(rows)+5)
        with self.assertRaises(ValueError):
            _axis_agreement(rows, values[:-1], [["command"]])(rows[0], (0,))

    def test_translation_needs_its_own_unambiguous_preimage(self):
        from scripts.v22_projection import Projections
        stored = json.loads(FIXTURE.with_name("v22_admission_translated.json").read_bytes())
        projection = stored.pop("projection")
        sample = deepcopy(stored)
        payments = verify(sample)
        paid, = payments.values()
        self.assertEqual(paid["targets"], [(4, 1, 4, 7), (5, 1, 2, 2)])
        self.assertEqual(paid["events"], ["e1", "e2", "e3", "e4", "e5"])
        self.assertEqual(Projections().verify(sample["report"], sample["history"], sample["frame"], projection),
                         "not_forecast")
        for damage in ("ambiguous", "withdrawn", "wrong_origin", "missing", "fixed", "downgrade", "dropped_atom"):
            with self.subTest(damage=damage):
                altered = deepcopy(stored)
                report = altered["report"]
                program, = report["programs"]
                if damage == "ambiguous":
                    # Keep the response at the tested site and add a second
                    # visible binding elsewhere on the prior image only.
                    altered["history"][3]["prior"][1][0:2] = [4, 2]
                elif damage == "withdrawn":
                    altered["history"].pop(3)
                elif damage == "wrong_origin":
                    program["exposure"] = [0, 1]
                elif damage == "missing":
                    program.pop("exposure")
                elif damage == "fixed":
                    report["offers"][0]["basis"] = "fixed"
                elif damage == "downgrade":
                    report.pop("translation_review")
                else:
                    # Re-sign the smaller set. The independent raw frame
                    # check must still find the missing destination row.
                    program["atoms"].pop(3)
                    definition = {k: v for k, v in program.items() if k in
                                  ("pattern", "origins", "alternatives", "axes", "reader",
                                   "axis_agreement", "membership", "exposure")}
                    program["version"] = digest(dict(program=definition, atoms=program["atoms"]))
                with self.assertRaises(ValueError):
                    verify(altered)

    def test_conflicting_origin_cannot_delegate_to_the_destination(self):
        sample = json.loads(FIXTURE.with_name("v22_admission_conflicting_origin.json").read_bytes())
        sample.pop("projection")
        self.assertEqual(sample["report"]["programs"][0]["unresolved"], 2)
        with self.assertRaisesRegex(ValueError, "missing preimage"):
            verify(sample)

    def test_destination_cannot_originate_a_transferred_action(self):
        from scripts.v22_operational import check_offer, check_program
        sample = json.loads(FIXTURE.with_name("v22_admission_translated.json").read_bytes())
        source = sample["history"]
        for row in source:
            for key in ("prior", "after"):
                row[key] = np.asarray(row[key], dtype=np.uint8)
        program, = sample["report"]["programs"]
        offer, = sample["report"]["offers"]
        frame = np.asarray(sample["frame"], dtype=np.uint8)
        proof = check_program(program, source, members(source), {r["event"]: r for r in source},
                              translated_frame=frame)

        def audit():
            return check_offer(offer, program, proof, frame, [1, 2, 5, 6, 7], None, {}, rejected=True)

        self.assertEqual(audit()["targets"][-1], (5, 1, 2, 2))
        # Mutate only the input to the inverse verifier. The destination
        # still has a legal witness of each sign throughout.
        source[0]["command"][0] = 1
        with self.assertRaisesRegex(ValueError, "missing preimage"):
            audit()
        source[0]["after"] = source[0]["prior"]
        with self.assertRaisesRegex(ValueError, "missing structural"):
            audit()

    def test_raw_members(self):
        proof = verify(self.sample)
        self.assertEqual(len(proof), 2)
        self.assertEqual({k for k in proof}, {s["supplier"] for s in self.sample["report"]["offers"]})
        for p in proof.values():
            self.assertEqual(p["events"], ["a", "b"])
            self.assertEqual(p["targets"], [(3, 2, 1, 0), (3, 3, 1, 0)])
            self.assertEqual(p["negative"], [(1, (6, 5, 2))])

    def test_joint_image_tampering(self):
        for name, value in (("anchor", 2), ("anchor", True), ("selected", [1]), ("selected", [1, 2, 3]),
                            ("selected", [True, 2]), ("unknown", [2]), ("core", [1])):
            sample = deepcopy(self.sample)
            sample["report"]["joint"]["proofs"][0][name] = value
            with self.subTest(name=name, value=value), self.assertRaises(ValueError):
                verify(sample)
        for key in ("order", "proofs", "erased", "work", "version"):
            sample = deepcopy(self.sample)
            report = sample["report"]
            if key == "erased":
                report.pop("joint")
            elif key == "work":
                report["counts"]["joint_columns"] += 1
            else:
                report["joint"][key] = {"order": [1, 1], "proofs": [], "version": 1}[key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify(sample)

    def test_disagreement_about_hold_cannot_borrow_a_solution(self):
        def row(command, end):
            return (dict(command=[command, -1, -1]), dict(targets=[(0, 0, 0, 1), (1, 0, 0, end)], negative=[]))

        rows = [row(1, 0), row(1, 2), row(2, 0)]
        joint = dict(order=[-1, -2, 1], proofs=[
            dict(anchor=1, selected=[3], unknown=[], core=[]),
            dict(anchor=2, selected=[], unknown=[], core=[2])])
        counts = dict(joint_commands=6, joint_members=4, joint_conflicts=1, joint_computations=2,
                      joint_uses=2, joint_columns=4, incompatible=2)
        verify_joint_images(rows, joint, counts)
        for order in ([1, -1, 2], [1, -1, -2]):
            with self.assertRaises(ValueError):
                verify_joint_images(rows, dict(joint, order=order), counts)
        for core in ([], [1], [1, 2], [2, 2]):
            trial = deepcopy(joint)
            trial["proofs"][1]["core"] = core
            with self.assertRaises(ValueError):
                verify_joint_images(rows, trial, counts)

    def test_ordered_classes_and_restriction(self):
        old = np.array([[1, 1, 1, 9]], dtype=np.uint8)
        middle = np.array([[2, 2, 3, 9]], dtype=np.uint8)
        r = dict(event="a", prior=old, after=old, frames=[middle, old])
        pair = ((0, 0, 1), (1, 0, 1))
        triple = (*pair, (2, 0, 1))
        self.assertEqual(members([r]), {})
        self.assertEqual(members([r], 2), {
            pair: {(0, 0): {"process": ["a"]}},
            triple: {(0, 0): {"participation": ["a"]}}})
        # Same endpoint and participation but a different path order.
        other = np.array([[2, 3, 3, 9]], dtype=np.uint8)
        r["frames"] = [middle, other, old]
        self.assertEqual(members([r], 2), {triple: {(0, 0): {"participation": ["a"]}}})
        r["frames"] = [other, old]
        self.assertEqual(members([r], 2)[pair], {(1, 0): {"process": ["a"]}})
        r["frames"] = [middle, old]
        self.assertEqual(members([r], 2)[pair], {(0, 0): {"process": ["a"]}})
        for frames in ([], [middle], [old[:, :-1], old]):
            with self.assertRaises(ValueError):
                members([dict(r, frames=frames)], 2)

    def test_ordered_receipt_and_forged_membership(self):
        sample = json.loads(FIXTURE.with_name("v22_admission_phases.json").read_text())
        self.assertEqual(len(verify(deepcopy(sample))), 2)
        for bad in ("phase", "source", "duplicate", "downgrade", "window"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                changed = deepcopy(sample)
                report = changed["report"]
                p, = report["programs"]
                if bad == "phase":
                    changed["history"][0]["frames"][0][1][2] = 5
                if bad == "source":
                    p["membership"][0]["sources"][0]["rows"].append(2)
                if bad == "duplicate":
                    p["membership"][0]["sources"].append(p["membership"][0]["sources"][0])
                if bad == "downgrade":
                    report.pop("member_version")
                    p.pop("membership")
                if bad == "window":
                    report["census"]["multi_window"] = 1
                # Re-sign everything. The independent relation must still reject this proof.
                program = {k: p[k] for k in ("pattern", "origins", "alternatives", "axes", "membership") if k in p}
                p["version"] = digest(dict(program=program, atoms=p["atoms"]))
                for offer in report["offers"]:
                    offer["question"] = digest(["operational", [p["version"], offer["origin"], offer["group"]]])
                    offer["supplier"] = digest(["operational", [offer["question"], offer["command"]]])
                verify(changed)

    def test_post_selection_cannot_buy_credit(self):
        self.sample["report"]["supplements"] = [[6, 4, 3]]
        self.sample["candidates"].append(dict(action=dict(id=6, x=4, y=3)))
        self.assertEqual(len(verify(self.sample)), 2)
        self.sample["report"]["offers"][1]["admitted"] = True
        with self.assertRaises(ValueError):
            verify(self.sample)

    def test_ambiguous_translation(self):
        from hashlib import sha256

        self.sample["frame"][0][:] = self.sample["frame"][1][:] = [1, 9, 9, 9, 9, 9, 9]
        stamp = self.sample["report"]["stamp"]
        stamp["frame"] = sha256(np.asarray(self.sample["frame"], dtype=np.uint8).tobytes(order="F")).hexdigest()
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            verify(self.sample)

    def test_tampering(self):
        edits = {
            "history.1.after.2.2": 0, "history.0.prior.2.2": 7, "history.1.event": "later",
            "candidates.3.action.x": 2, "frame.0.0": 1, "report.capacity": 2, "report.events": ["b", "a"],
            "report.stamp.before": "x", "report.stamp.locked": True, "report.stamp.extent": [7, 6],
            "report.stamp.previous": "a", "report.stamp.menu": [1], "report.stamp.trials": 1,
            "report.programs.0.origins": [[1, 2]], "report.programs.0.atoms": [["a", [2, 1]]],
            "report.programs.0.obstruction": [1, 2], "report.programs.0.deletions": [[0, 0]],
            "report.programs.0.axes": ["offsets"], "report.programs.0.unresolved": 1,
            "report.programs.0.conflicts": [2], "report.programs.0.alternatives": [],
            "report.offers.0.group": 2, "report.offers.0.negative": 0, "report.offers.0.priority.0": 0,
            "report.offers.0.experiment": "verified", "report.offers.0.positive": 2,
            "report.offers.0.target": "other", "report.offers.0.basis": "fixed",
            "report.offers.0.supplier": "other", "report.offers.0.question": "wrong",
            "report.offers.0.command": [6, 3, 2], "report.offers.0.admitted": False,
            "report.domain.dropped": [], "report.domain.introduced": [], "report.domain.selected": [],
            "report.domain.protected": [[3, 2]], "report.domain.prior": [], "report.domain.excess": 1,
        }
        for key, value in edits.items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                sample = deepcopy(self.sample)
                ref = sample
                path = [int(t) if t.isdigit() else t for t in key.split(".")]
                for item in path[:-1]:
                    ref = ref[item]
                ref[path[-1]] = value
                verify(sample)

    def test_identity_witness(self):
        sample = self.sample
        r = sample["report"]
        r["offers"] = []
        r["programs"] = []
        # This point proposal has a zero-colour hold as its rival.
        sample["history"][0]["command"] = [6, 2, 1]
        sample["history"][1]["command"] = [6, 0, 1]
        sample["history"][1]["prior"][1][0] = sample["history"][1]["after"][1][0] = 0
        r["probes"] = [dict(command=[6, 4, y], prior=9, value=0, admitted=y == 2,
                            witness=dict(source="a", obstruction="b", offset=[-1, 0], reading=1,
                                         alternate=None, opposite=256, support=2)) for y in (2, 3)]
        sample["history"][0]["prior"][1][1:3] = [1, 9]
        # A point-only request has no role inverse image. Carrying a
        # certificate from the original two offers must fail.
        with self.assertRaisesRegex(ValueError, "inverse image domain"):
            verify(deepcopy(sample))
        r.pop("joint")
        r["counts"] = {k: v for k, v in r["counts"].items() if not k.startswith("joint_")}
        self.assertEqual(verify(sample), {})
        r["probes"][0]["witness"]["alternate"] = 0
        with self.assertRaises(ValueError):
            verify(sample)
