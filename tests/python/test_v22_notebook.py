"""Notebook ZIP boundaries, dependencies, and clean vs full evidence."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT/"scripts"), str(ROOT)]
from scripts.v22_notebook import archive, notebook, report_files, sequence
from scripts.v22_notebook_bootstrap import Session, checkout, fingerprint, git, read, save, unpack


def sample():
    stages = ["regression", "replay", "intervention", "readers", "derived", "constructions", "refine", "methods",
              "public50", "public300", "transfer"]
    order, edges = sequence(stages)
    return dict(commit="a", versions={"python": "3.12.9"}, stages=order, dependencies=edges)


class Package(unittest.TestCase):
    def test_cell_order(self):
        pin = sample()
        cells = notebook(pin)["cells"]
        steps = [line for c in cells for line in c["source"] if line.startswith("session.stage")]
        self.assertEqual(steps, [f'session.stage("{name}")' for name in pin["stages"]])
        self.assertIn("methods", pin["stages"])
        self.assertEqual(pin["dependencies"]["transfer"], "public300")
        self.assertEqual(pin["dependencies"]["intervention"], "public50")
        self.assertEqual(len({c["id"] for c in cells}), len(cells))
        for c in cells:
            if c["cell_type"] == "code":
                compile("".join(c["source"]), "test", "exec")
        with self.assertRaises(ValueError):
            sequence(pin["stages"][:-1])
        with self.assertRaises(ValueError):
            sequence(pin["stages"]+["public50"])

    def test_fresh_clone(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root/"original"
            repo.mkdir()
            git(repo, "init", "-q")
            (repo/".gitignore").write_text("/target" + chr(10))
            git(repo, "add", ".gitignore")
            git(repo, "-c", "user.name=V22", "-c", "user.email=test@example.invalid", "commit", "-qm", "fixture")
            native, official, standalone = root/"native", root/"official", root/"fresh"
            for path in (native, official, standalone):
                path.mkdir()
            configuration = native/"runtime.local.toml"
            configuration.write_text("[python]" + chr(10) + "executable = " + json.dumps(sys.executable))
            (native/"cargo-target").mkdir()
            source = standalone/"source.bundle"
            git(repo, "bundle", "create", str(source), "HEAD")
            info = dict(commit=git(repo, "rev-parse", "HEAD"), tree=git(repo, "rev-parse", "HEAD^{tree}"),
                        runtime_sha256=fingerprint(configuration))
            save(standalone/"manifest.json", dict(identity=info))
            checkout(standalone, native, official, 2)
            clone = standalone/"checkout"
            self.assertEqual(git(clone, "rev-parse", "HEAD"), info["commit"])
            self.assertEqual(git(clone, "status", "--porcelain"), "")
            self.assertEqual((standalone/".runtime/TddESCat").resolve(), native)
            self.assertEqual((clone/"target").resolve(), native/"cargo-target")
            self.assertEqual(read(standalone/"local.json")["jobs"], 2)
            with self.assertRaises(FileExistsError):
                checkout(standalone, native, official, 2)

    def test_untrusted_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("__main__.py", "V22.ipynb", "README.md", "source.bundle"):
                (root/name).write_text("test")
            entries = {p.name: p for p in root.iterdir()}
            archive(root/"one.pyz", sample(), entries)
            unpack(root/"one.pyz", root/"valid")
            self.assertEqual((root/"valid/source.bundle").read_text(), "test")
            with self.assertRaises(FileExistsError):
                unpack(root/"one.pyz", root/"valid")
            with zipfile.ZipFile(root/"one.pyz", "a") as z:
                z.writestr("../outside", b"x")
            with self.assertRaises(ValueError):
                unpack(root/"one.pyz", root/"bad")
            self.assertFalse((root/"outside").exists())
            archive(root/"two.pyz", sample(), dict(entries, **{"../outside": root/"README.md"}))
            with self.assertRaises(ValueError):
                unpack(root/"two.pyz", root/"bad2")

    def test_pilot_cannot_claim_full(self):
        pin = sample()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            save(root/"manifest.json", dict(identity=pin))
            save(root/"local.json", dict(jobs=1, bundle="official"))
            session = Session(root, "check")
            with self.assertRaises(ValueError):
                session.stage("public50")
            with self.assertRaises(ValueError):
                session.finish()
            with patch.object(session, "call") as invoke:
                session.done.append("preflight")
                for stage in pin["stages"]:
                    session.stage(stage)
                invoke.assert_not_called()
            with patch("scripts.v22_notebook_bootstrap.git", return_value=""):
                result = session.finish()
            self.assertEqual(result["completed"], [])
            self.assertFalse(result["all_stages"])
            self.assertEqual(read(session.output/"run.json"), result)

    def test_cross_build_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pin = dict(sample(), tree="t", profile="profile")
            save(root/"status.json", dict(stage="public300", complete=False, started_ns=19))
            data = dict(stage="public300", verifier=dict(commit="a", dirty=False), source_tree="t", profile="profile")
            save(root/"manifest.json", data)
            result = report_files([root], pin)
            self.assertIn("evidence/public300-19/status.json", result)
            with self.assertRaises(ValueError):
                report_files([root, root], pin)
            data["verifier"]["commit"] = "b"
            (root/"manifest.json").write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                report_files([root], pin)
