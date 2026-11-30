"""Exercise milestone reuse with native protocol assertions and production receipt sealing."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

from tddesc_tools.contracts import Contracts, schema_id
from tddesc_tools.run import KIND_IDS, MODULES, append_status, write_json
from tddesc_tools.suite import learning_source_digest, run_suite, verified_prerequisite


REPO = Path(__file__).resolve().parents[2]
CHECKS = ("protocol.manifest_schema", "protocol.lock_matches")
LOCK_FILES = {"python":"python/uv.lock", "julia":"julia/TddESCat/Manifest.toml", "rust":"Cargo.lock"}


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def check_protocol(case):
    """The test process only checks the real manifest schema and its lock files."""
    manifest = json.loads((case / "public/manifest.json").read_bytes())
    contracts = Contracts(Path("protocol/v1"))
    contracts.validate(schema_id("v1", "manifest"), manifest)
    sealed = json.loads((case / "grade/manifest.json").read_bytes())
    if manifest != sealed:
        return 1
    locks = {key:digest(Path(path)) for key, path in LOCK_FILES.items()}
    if locks != manifest["locks"]:
        return 1
    write_json(case / "grade/checked/locks.json", locks)
    append_status(case, CHECKS[0], "PASS", ["grade/manifest.json"])
    append_status(case, CHECKS[1], "PASS", ["grade/checked"])
    return 0


class PhasePrerequisite(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.config = self.root / "config/acceptance"
        self.config.mkdir(parents=True)
        self.contracts = Contracts(REPO / "protocol/v1")
        (self.root / "protocol").symlink_to(REPO / "protocol", target_is_directory=True)
        for relative in (*LOCK_FILES.values(), "python/compute/uv.lock"):
            path = self.root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / relative, path)
        (self.root / "python/src").symlink_to(REPO / "python/src", target_is_directory=True)
        self.policy = self.root / "config/stitch.toml"
        self.policy.write_text("max_arity = 4\n")
        self.source = self.root / "julia/TddESCat/src/Reader.jl"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("const schema = 1\n")
        (self.root / ".gitignore").write_text("runs/\n")
        (self.config / "agent.toml").write_text("# Unit runner reads the manifest and lockfiles.\n")
        self.case_config = self.config / "case.toml"
        self.case_config.write_text('schema_version = 1\nkind = "real_public"\n'
                                    'output_name = "unit_manifest_contract"\nagent_config = "agent.toml"\n')
        self.stages = ("phase1", "phase2", "phase3")
        previous = ""
        for stage in self.stages:
            (self.config / f"{stage}.toml").write_text(
                f'schema_version = 1\nsuite_id = "{stage}"\nartifact_root = "../../runs"\n{previous}'
                '[observation_tasks]\n"protocol.lock_matches" = "case"\n'
                '[[tasks]]\nid = "case"\nconfig = "case.toml"\nrequired = true\ndepends_on = []\n'
            )
            previous = f'prerequisite_suite = "{stage}"\n'
        subprocess.run(["git", "init", "--quiet"], cwd=self.root, check=True)
        subprocess.run(["git", "add", "."], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Unit test", "-c", "user.email=test@localhost",
                        "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "protocol unit inputs"],
                       cwd=self.root, check=True)
        self.runtime = {"python":{"executable":sys.executable}}
        self.enterContext(patch("tddesc_tools.suite.learning_build_identity", side_effect=self.identity))
        self.enterContext(patch.dict(KIND_IDS, {"real_public": CHECKS}))

        def make_receipt_directories(root, runtime, directory):
            for name in ("public", "grade"):
                (directory / name).mkdir(parents=True, exist_ok=True)
        self.enterContext(patch("tddesc_tools.isolation.prepare_native_case", make_receipt_directories))
        native_popen = subprocess.Popen

        def protocol_only(command, *args, **kwargs):
            if command[1:3] == ["-m", MODULES["real_public"]]:
                command = [sys.executable, str(Path(__file__).resolve()), "--check-contract", command[-1]]
            return native_popen(command, *args, **kwargs)
        self.enterContext(patch("subprocess.Popen", protocol_only))

    def identity(self, *_):
        return {"source_sha256":learning_source_digest(self.root), "policy_sha256":digest(self.policy),
                "locks":{path:digest(self.root / path) for path in (*LOCK_FILES.values(), "python/compute/uv.lock")}}

    def run_stage(self, stage, run_id, previous=None, *, expected=0):
        location = self.root / "runs" / run_id
        status = run_suite(self.root, self.config / f"{stage}.toml", location, self.runtime, previous)
        self.assertEqual(status, expected)
        return location / "public/acceptance.json"

    def eligible(self, receipt, stage="phase1"):
        return verified_prerequisite(self.contracts, self.config / "phase2.toml",
                                     receipt, stage, self.identity())

    def test_source_and_policy_changes_block_reuse(self):
        receipt = self.run_stage("phase1", "before")
        self.assertTrue(self.eligible(receipt))
        (self.root / "docs").mkdir()
        (self.root / "docs/report.md").write_text("# 本地运行记录\n")
        self.assertTrue(self.eligible(receipt))
        original = self.policy.read_bytes()
        self.policy.write_text("max_arity = 8\n")
        self.assertFalse(self.eligible(receipt))
        self.policy.write_bytes(original)
        self.source.write_text("const schema = 2\n")
        self.assertFalse(self.eligible(receipt))
        rejected = self.run_stage("phase2", "after", receipt, expected=3)
        row, = [t for t in json.loads(rejected.read_bytes())["tasks"] if t["id"] == "prerequisite.phase1"]
        self.assertEqual(row["status"], "BLOCKED")

    def test_incomplete_malformed_or_tampered_receipts_are_ineligible(self):
        receipt = self.run_stage("phase1", "sealed")
        root = receipt.parents[1]
        child = root / "tasks/case"
        acceptance = child / "public/acceptance.json"
        manifest = child / "public/manifest.json"
        raw = child / "grade/assertions.jsonl"
        index = child / "grade/evidence-index.json"
        origin = receipt.with_name("provenance.json")
        artifacts = [receipt, origin, acceptance, manifest, raw, index, child / "grade/manifest.json",
                     child / "grade/source-identity.json", child / "public/source-identity.json",
                     child / "grade/checked/locks.json"]
        saved = {path:path.read_bytes() for path in artifacts}

        def update(path, fn):
            value = json.loads(path.read_bytes())
            fn(value)
            write_json(path, value)

        def reseal_member():
            def replace_hashes(data):
                for key, path in (("acceptance", acceptance), ("manifest", manifest),
                                  ("assertions", raw), ("evidence_index", index)):
                    data["case"][f"{key}_sha256"] = digest(path)
            update(origin, replace_hashes)

        def raw_change(field, value):
            rows = [json.loads(line) for line in raw.read_bytes().splitlines()]
            rows[0][field] = value
            raw.write_text("".join(json.dumps(r) + "\n" for r in rows))

        cases = {
            "malformed JSON":lambda: receipt.write_text("{"),
            "schema-invalid report":lambda: write_json(receipt, {"status":"PASS"}),
            "unsealed raw bytes":lambda: raw.write_bytes(raw.read_bytes().rstrip() + b"  \n"),
            "unsealed index bytes":lambda: index.write_bytes(index.read_bytes() + b"\n"),
            "old manifest":lambda: write_json(manifest, {"fixture":"legacy"}),
            "not sealed":lambda: (child / "grade/manifest.json").unlink(),
            "stale sealed build":lambda: write_json(child / "grade/source-identity.json", {}),
            "public source disagreement":lambda: write_json(child / "public/source-identity.json", {}),
            "unsealed raw assertions":lambda: update(origin, lambda v: v["case"].pop("assertions_sha256")),
            "missing raw assertion":lambda: raw.write_text(raw.read_text().splitlines()[0] + "\n"),
            "duplicate registered ID":lambda: update(acceptance, lambda v: v["tasks"].append(v["tasks"][0])),
            "positive verdict with negative raw observation":lambda: raw_change("status", "FAIL"),
            "evidence path exits run":lambda: raw_change("evidence", ["../../public/provenance.json"]),
            "unindexed cited evidence":lambda: update(index, lambda v: v.pop("grade/checked/locks.json")),
            "unused index entry":lambda: update(index, lambda v: v.update({"public/manifest.json":digest(manifest)})),
            "artifact content differs":lambda: (child / "grade/checked/locks.json").write_text("{}"),
            "wrong child identity":lambda: update(acceptance, lambda v: v.update(run_id="wrong")),
            "missing registered observation":lambda: update(receipt, lambda v: v["tasks"].pop()),
            "wrong observation owner":lambda: update(receipt, lambda v: v["tasks"][-1].update(
                assertion_refs=["tasks/other/grade/assertions.jsonl"])),
        }
        for description, damage in cases.items():
            with self.subTest(description=description):
                try:
                    damage()
                    if description not in {"unsealed raw assertions", "unsealed raw bytes", "unsealed index bytes"}:
                        reseal_member()
                    self.assertFalse(self.eligible(receipt))
                finally:
                    for path, content in saved.items():
                        path.write_bytes(content)
        self.assertTrue(self.eligible(receipt))

    def test_nested_prerequisites_keep_the_original_chain(self):
        first = self.run_stage("phase1", "first")
        second = self.run_stage("phase2", "second", first)
        self.run_stage("phase3", "third", second)
        self.assertTrue(self.eligible(second, "phase2"))
        (first.parents[1] / "tasks/case/grade/assertions.jsonl").unlink()
        self.assertFalse(self.eligible(second, "phase2"))
        for label, prior in (("damaged_chain", second), ("not_supplied", None), ("missing_file", first.with_suffix(".absent"))):
            with self.subTest(label=label):
                blocked = self.run_stage("phase3", label, prior, expected=3)
                result = json.loads(blocked.read_bytes())
                self.assertEqual(result["status"], "BLOCKED")
                self.assertEqual({r["id"]:r["status"] for r in result["tasks"]},
                                 {"case":"PASS", CHECKS[1]:"PASS", "prerequisite.phase2":"BLOCKED"})

    def test_invalid_task_config_is_reported(self):
        self.case_config.write_text('schema_version = 1\nkind = "planning"\noutput_name = "obsolete"\n')
        result = self.run_stage("phase1", "invalid", expected=1)
        rows = json.loads(result.read_bytes())["tasks"]
        self.assertTrue(all(row["status"] == "FAIL" for row in rows))
        self.assertIn("no native checker", rows[0]["reason"])


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--check-contract":
        sys.exit(check_protocol(Path(sys.argv[2])))
    unittest.main()
