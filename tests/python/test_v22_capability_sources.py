"""An additional signature is mandatory only when that build actually wrote it."""
from copy import deepcopy
from hashlib import sha256
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import v22_capabilities as C, v22_capability_sources as sources
from scripts.v22_reader_receipts import source_binding


class DerivedSources(unittest.TestCase):
    def setUp(self):
        self.area = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.build = C.git("rev-parse", "HEAD").decode().strip()
        self.manifest = dict(verifier=dict(commit=self.build, dirty=False), source_sha256="s", source_tree="tree",
                             profile="prod", tools={"python": "native"}, backend={"versions": [1]}, runtime="p",
                             agent="a", suite="sdk", games=["example"], config={}, official={"game": "v"}, machine="m")
        self.parent = self.stage("derived", 1)
        self.panel = {"frame": [[1]], "arms": [{"command": [6, 0, 0], "frames": [[[2]], [[3]]]}]}
        self.core = dict(commit=self.build, source=self.parent["status"], seal="s", arms="a")
        self.parent.update(derivation=self.core, interventions=C.digest(self.panel))

    def stage(self, kind, start):
        root = self.area/kind
        root.mkdir()
        manifest = self.write(root, "manifest", dict(self.manifest, stage=kind))
        status = self.write(root, "status", dict(stage=kind, complete=True, manifest=manifest,
                                                started_ns=start, ended_ns=start+1))
        return dict(root=str(root), stage=kind, build=self.build, status=status, manifest=manifest,
                    start=start, end=start+1)

    @staticmethod
    def write(root, name, data):
        raw = json.dumps(data).encode()
        (root/(name+".json")).write_bytes(raw)
        return sha256(raw).hexdigest()

    def child(self, kind):
        row = self.stage(kind, 3)
        origin = dict(self.core, binding=source_binding(self.parent["root"], row["root"], kind))
        if kind == "refine":
            origin["interventions"] = C.digest(self.panel)
        row["issued_source"] = origin
        return row

    def inputs(self, row, origin, panels=None):
        root = Path(row["root"])
        if row["stage"] == "constructions":
            self.write(root, "maps", {"source": origin})
            return {k: origin[k] for k in ("source", "binding") if k in origin}
        self.write(root, "source", origin)
        start = self.write(root, "start", {"inputs": origin})
        panel = self.write(root, "panels", [None, self.panel] if panels is None else panels)
        plan = self.write(root, "plan", {"seal": start, "generated": {"panels.json": panel}})
        return dict(source=origin, entry=start, plan=plan)

    def test_old_and_transitional_writers_reject_invented_signatures(self):
        for kind in sources.WRITERS:
            row = self.child(kind)
            full = row["issued_source"]
            for keys in (sources.CORE, set(full)-{"binding"}, set(full)):
                origin = {k: full[k] for k in keys}
                with patch.object(sources, "schema", return_value=keys):
                    self.assertEqual(sources.issued(row, self.inputs(row, origin)), origin)
                    for wrong in (dict(origin, extra="fake"), {k: v for k, v in origin.items() if k != "seal"},
                                  full if keys != set(full) else self.core):
                        self.assertRaises(ValueError, sources.issued, row, self.inputs(row, wrong))

    def test_schema_from_writer_not_receipt(self):
        for kind in sources.WRITERS:
            code = b'inputs = {k: data[k] for k in ("source", "commit", "seal", "arms")}'
            if kind == "constructions":
                code = code.replace(b"data[", b"source[")
            with patch.object(sources, "git", return_value=code):
                self.assertEqual(sources.schema("x", kind), sources.CORE)
            with patch.object(sources, "git", return_value=code+b'\ninputs["interventions"]=f()'):
                expected = sources.CORE | ({"interventions"} if kind == "refine" else set())
                self.assertEqual(sources.schema("x", kind), expected)
            self.assertEqual(sources.schema("HEAD", kind), set(self.child(kind)["issued_source"]))

    def test_bound_signatures_are_independently_reopened_before_linking(self):
        children = [self.child(k) for k in sources.WRITERS]
        for row in children:
            original = row["issued_source"]
            self.assertEqual(sources.issued(row, self.inputs(row, original)), original)
            alone = deepcopy(row)
            sources.link([alone])
            self.assertNotIn("derivation", alone)
            for key in original["binding"]:
                bad = deepcopy(row)
                bad["issued_source"]["binding"][key] = "wrong"
                self.assertRaises(ValueError, sources.link, [bad, self.parent])
            for key in ("seal", "arms", "commit"):
                bad = deepcopy(row)
                bad["issued_source"][key] = "wrong"
                self.assertRaises(ValueError, sources.link, [bad, self.parent])
        sources.link(children+[self.parent])
        for row in children:
            self.assertEqual(row["derivation"], self.core)
            self.assertIn("binding", row["issued_source"])
        (Path(self.parent["root"])/"trial-002.jsonl.gz").write_bytes(b"unregistered")
        self.assertRaises(ValueError, sources.link, [self.parent]+children)

    def test_refinement_cannot_sign_a_different_intermediate_frame(self):
        row = self.child("refine")
        original = row["issued_source"]
        altered = deepcopy(self.panel)
        altered["arms"][0]["frames"][0] = [[4]]
        self.assertRaises(ValueError, sources.issued, row, self.inputs(row, original, [None, altered]))
        forged = dict(original, interventions=C.digest(altered))
        row["issued_source"] = sources.issued(row, self.inputs(row, forged, [None, altered]))
        self.assertRaises(ValueError, sources.link, [row, self.parent])
        summary = self.inputs(row, original)
        self.write(Path(row["root"]), "start", {"inputs": forged})
        self.assertRaises(ValueError, sources.issued, row, summary)

    def test_panel_uses_full_sdk_prefix_and_every_returned_frame(self):
        root = Path(self.parent["root"])
        reset = dict(action=[0, -1, -1], response={"frame": [self.panel["frame"]]})
        command = self.panel["arms"][0]["command"]
        schedule = self.write(root, "schedule", dict(commands=[command], prefix=C.digest([reset])))
        name = "trial-001.jsonl.gz"
        final = dict(action=command, response={"frame": self.panel["arms"][0]["frames"]})
        events = []
        for n, item in enumerate((reset, final)):
            ticket = dict(step=n, arm=name, source="PublicSDK", game="g", command=item["action"], seal=schedule)
            events.extend((dict(ticket=ticket, sent_ns=1), dict(received_ns=2, reply=item["response"],
                                                               digest=C.digest(item["response"]))))
        wire = gzip.compress(b"\n".join(json.dumps(e).encode() for e in events))
        (root/name).write_bytes(wire)
        trial = dict(arm=name, sha256=sha256(wire).hexdigest(), verified=1, status="aligned",
                     receipt=events[-1]["digest"])
        self.write(root, "outcomes", dict(trials=[trial], answers=[[3]]))
        result = C.interventions(root, "derived", dict(schedule=schedule, confirmed=1, verified_prefix=1),
                                 lambda *args, **kwargs: None)
        self.assertEqual(result, C.digest(self.panel))
