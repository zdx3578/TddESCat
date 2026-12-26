"""Notebook ZIP boundaries, dependencies, and clean vs full evidence."""
from copy import deepcopy
from hashlib import sha256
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
from tests.bench.v22_notebook_review import compare_probe, performance, plan, resource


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


def readings():
    return [dict(kind="start", role="python", time_ns=2),
            dict(kind="sample", time_ns=3, values={"tree.rss_bytes": 91}),
            dict(kind="end", time_ns=4, coverage=dict(samples=1, status="observed"), alerts=0, samples=1,
                 peaks={"tree.rss_bytes": 91})]


class NotebookReview(unittest.TestCase):
    def test_repetition_or_unbound_stage(self):
        pin = sample()
        book = notebook(pin)
        self.assertEqual(plan(book, pin), pin["stages"])
        broken = deepcopy(book)
        broken["cells"].insert(4, broken["cells"][4])
        with self.assertRaises(ValueError):
            plan(broken, pin)
        altered = deepcopy(book)
        altered["cells"][1]["source"].insert(0, 'V22_MODE = "all"\n')
        with self.assertRaises(ValueError):
            plan(altered, pin)
        for stage in ("transfer", "intervention", "refine", "constructions"):
            unbound = deepcopy(pin)
            del unbound["dependencies"][stage]
            with self.assertRaises(ValueError):
                plan(book, unbound)
        removed = deepcopy(pin)
        removed["stages"].remove("methods")
        with self.assertRaises(ValueError):
            plan(notebook(removed), removed)

    def test_sample_clock_and_peak(self):
        self.assertEqual(resource(readings(), "python", 1, 5)["coverage"]["samples"], 1)
        for index, changes in ((0, dict(role="julia")), (1, dict(time_ns=1)),
                               (2, dict(samples=2)), (2, dict(peaks={"tree.rss_bytes": 90}))):
            rows = readings()
            rows[index].update(changes)
            with self.assertRaises(ValueError):
                resource(rows, "python", 1, 5)

    def test_probe_receipts(self):
        argv = ["python", "-c", "test_v22_acceptance test_v22_transfer_runtime"]
        start = dict(command=argv, start_ns=1, interpreter="python")
        result = dict(start, returncode=0, end_ns=5, log=sha256(b"unaltered").hexdigest())
        files = {"preflight/python.command.json": json.dumps(start).encode(),
                 "preflight/python.result.json": json.dumps(result).encode(),
                 "preflight/python.log": b"unaltered",
                 "preflight/resources-python-sample.jsonl":
                     b"\n".join(json.dumps(row).encode() for row in readings())}

        def validate(inputs):
            return compare_probe(inputs, inputs.__getitem__, "python", 0, 6)

        self.assertEqual(validate(files)[1], 5)
        for name, content in (("python.log", b"other"), ("resources-python-second.jsonl", b""),
                              ("python.result.json", json.dumps(dict(result, returncode=1)).encode())):
            with self.assertRaises(ValueError):
                validate(files | {"preflight/"+name: content})

    def test_clean_start_cannot_claim_formal_actions(self):
        pin = sample()
        run = dict(mode="check", commit=pin["commit"], clean_start=True, planned=pin["stages"],
                   completed=["public300"], all_stages=False)
        with self.assertRaisesRegex(ValueError, "formal run"):
            performance([], lambda name: json.dumps(run).encode(), pin, {})


if __name__ == "__main__":
    unittest.main()
