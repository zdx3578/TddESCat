"""Confine a re-bound progress experiment to the original public prefix."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v14_public_validation import minimal_distinction_cover
from scripts.v21_queries import read_probe
from scripts.v21_slot_progress import digest, slot_material
from scripts.v21_slot_routes import observe_outcome, prior_routes, slot_preparation, slot_route, verify_route


class SlotRoutes(unittest.TestCase):
    def scene(self, colors, level=0):
        row = [0] * (2*len(colors)-1)
        row[::2] = colors
        return dict(frame=[[row, [0]*len(row)]], game_id="g", guid="s", levels_completed=level,
                    state="NOT_FINISHED", available_actions=[1], full_reset=False)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "blobs").mkdir()
        self.rows = {}
        scenes = [self.scene(colors) for colors in ([1, 1, 2, 2, 3], [3, 1, 1, 2, 2], [2, 3, 1, 1, 2])]
        scenes.append(self.scene([5, 5, 5, 5, 5], 1))
        before = None
        prefix = "e-" + sha256(b"s").hexdigest()[:16]
        for seq, scene in enumerate(scenes, 1):
            ref = prefix + f"-c{seq:09d}"
            action = {"id": int(seq != 1)}
            scene["action_input"] = action
            data = json.dumps(scene).encode()
            blob = sha256(data).hexdigest()
            (self.root / "blobs" / blob).write_bytes(data)
            event = dict(event_id=ref, before_ref=before, sequence=seq, action=action, response_blob=blob,
                         request_sha256="a"*64, intervention_group="s", version_refs={"game": "g"},
                         completion="confirmed")
            self.rows[ref] = event, scene
            before = ref
        self.events = [e for e, _ in self.rows.values()]
        (self.root / "prior-events.json").write_text(json.dumps([
            {k: e[k] for k in ("event_id", "response_blob", "request_sha256")} for e in self.events]))
        material, clauses = slot_material(event, self.rows.__getitem__)
        self.proof = dict(material, status="hypothesis", id=digest(material),
                          basis=minimal_distinction_cover(clauses, material["refs"][1:-1]),
                          factored=dict(factors=[[1, 2, 4], [3, 5]], covers=[[1]], represented="3", visited=2),
                          deletions=[dict(at=1, factor=1, event=material["refs"][1])])
        self.session = dict(slot_progress_sources=[dict(proof=self.proof, events=self.events)])
        self.sources = prior_routes(self.root, self.session)
        self.scenes = [dict(s, guid="target") for s in scenes]
        self.source = self.sources[self.proof["id"]]
        self.probes = [slot_route(*self.source, s) for s in self.scenes]
        self.anchor = slot_preparation(self.proof)
        self.action = {"id": 1}

    def test_regression_and_original_reader(self):
        self.assertEqual([p["columns"] for p in self.probes[:3]], [[2, 1, 5], [2, 1], [2]])
        self.assertIsNone(self.probes[3])
        for i in range(3):
            response = read_probe(self.probes[i], dict(action=self.action), self.scenes[i], self.scenes[i+1])
            self.assertEqual(response["excluded"], ["persistence" if i < 2 else "no_progress"])
        for i in [0, 2]:
            stayed = read_probe(self.probes[i], dict(action=self.action), self.scenes[i], self.scenes[i])
            self.assertEqual(stayed["excluded"], ["route"])
        self.assertEqual(read_probe(self.probes[0], dict(action=self.action), self.scenes[0],
                                    self.scenes[-1])["status"], "interrupted")
        other = dict(self.scene([1, 2, 1, 2, 3]), guid="target")
        self.assertIsNone(slot_route(*self.source, other))
        for change in (dict(guid="s"), dict(game_id="different"), dict(available_actions=[1, 2]),
                       dict(levels_completed=1), dict(state="WIN")):
            self.assertIsNone(slot_route(*self.source, dict(self.scenes[0], **change)))

    def test_sealed_sources(self):
        for index, key, replacement in ((1, "before_ref", None), (1, "action", {"id": 2}),
                                        (2, "response_blob", "a"*64), (3, "completion", "rejected")):
            altered = deepcopy(self.session)
            altered["slot_progress_sources"][0]["events"][index][key] = replacement
            with self.subTest(key=key), self.assertRaises(ValueError):
                prior_routes(self.root, altered)
        for altered in (dict(self.session, prior_relation_policies_only=True),
                        dict(slot_progress_sources=2*self.session["slot_progress_sources"])):
            with self.assertRaises(ValueError):
                prior_routes(self.root, altered)
        outcome = dict(slot_progress=self.proof, slot_preparation=self.anchor)
        local = {}
        observe_outcome(local, outcome, self.events[-1], self.rows.__getitem__)
        self.assertEqual(local[self.proof["id"]][1], "local")
        with self.assertRaises(ValueError):
            observe_outcome({}, dict(outcome, slot_preparation=dict(self.anchor, source=3)),
                            self.events[-1], self.rows.__getitem__)

    def test_no_imported_control_or_false_reopening(self):
        probe = self.probes[0]
        request = dict(use="slot_route", level=0, action=self.action, window="final", proof=self.proof["id"])
        batch = dict(before="target", transfer=True)
        reader = dict(action=self.action, id="r", probe=probe)
        binding = dict(action=self.action, producers=[], rejections=[], reason="unverified_slot_route",
                       readers=["r"], reads=["target"])
        row = dict(request=request, consumers=[dict(owner="progress")], pending_since=None, bindings=[binding],
                   reason="unverified_slot_route", owner="measurement", wake="slot_or_outcome_reading")

        def verify():
            verify_route(row, binding, reader, batch, self.scenes[0], self.sources, {"target"})

        verify()
        for obj, key, value in ((binding, "producers", ["foreign"]), (binding, "reads", self.proof["refs"]),
                                (probe, "columns", [2, 5]), (probe, "witness", "later"),
                                (row, "pending_since", "earlier"), (probe, "expected", [1]),
                                (probe, "origin", "local"), (reader, "action", {"id": 2})):
            old = obj[key]
            obj[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                verify()
            obj[key] = old

    def test_additional_equal_slot_excludes_old_assignment(self):
        fields = deepcopy(self.proof)
        fields["shape"] = [4, 11]
        scene = deepcopy(self.scenes[0])
        frame = scene["frame"][-1]
        frame[:] = [r+[0, 0] for r in frame] + [[0]*11, [0]*11]
        self.assertIsNotNone(slot_route(fields, "prior", self.source[2], scene))
        frame[3][10] = 4
        self.assertIsNone(slot_route(fields, "prior", self.source[2], scene))

    def test_local_source_cutoff_and_scoped_counterexample(self):
        from scripts.v21_slot_routes import retire_routes
        sources = {}
        observe_outcome(sources, dict(slot_progress=self.proof, slot_preparation=self.anchor),
                        self.events[-1], self.rows.__getitem__)
        probe = slot_route(*sources[self.proof["id"]], self.scenes[0])
        request = dict(use="slot_route", level=0, action=self.action, window="final", proof=self.proof["id"])
        reader = dict(action=self.action, id="r", probe=probe)
        refs = self.proof["refs"]

        def verify(before):
            binding = dict(action=self.action, producers=[], rejections=[], reason="unverified_slot_route",
                           readers=["r"], reads=sorted(set(refs) | {before}))
            row = dict(request=request, consumers=[dict(owner="progress")], pending_since=None, bindings=[binding],
                       reason="unverified_slot_route", owner="measurement", wake="slot_or_outcome_reading")
            verify_route(row, binding, reader, dict(before=before, transfer=False), self.scenes[0],
                         sources, set(refs) | {before})

        for before in [*refs, refs[0][:-9] + "000000000"]:
            with self.subTest(before=before), self.assertRaises(ValueError):
                verify(before)
        verify(refs[0][:-9] + "000000005")
        sources["other"] = object()
        retire_routes(sources, {"r": reader}, [dict(observations=[dict(id="r", excluded=["persistence"])])])
        self.assertEqual(len(sources), 2)
        retire_routes(sources, {"r": reader}, [dict(observations=[dict(id="r", excluded=["route"])])])
        self.assertEqual(set(sources), {"other"})
        with self.assertRaises(ValueError):
            verify(refs[0][:-9] + "000000006")
