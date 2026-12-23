"""Reopen a sealed payment after native process death, and independently read its full history."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import os
import socket
import shutil
import subprocess
import time
import tomllib

from scripts.v14_public_prefix import (
    checked_payment_index, checked_payment_seal, live_cognitive_progress, read_public_file,
)
from scripts.v20_target_audit import require
from tddesc_tools.run import runtime_paths
from tddesc_tools.suite import learning_build_identity


def digest(path):
    with path.open("rb") as fd:
        return file_digest(fd, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def locked_prefix(public):
    """Bind each ordinary event to its own seal; keep RESET and administrative commands separate."""
    session = read(public / "learning/session.json")
    require(session.get("paid_check_version") == 1 and not session["frozen"], "No paid learning ledger")
    result = live_cognitive_progress(public, verify_receipts=True)
    require(result and result["committed_counts_match"] and not result["unconfirmed_commands"]
            and not result["unregistered_receipt"] and not result["open"] and not result["ingestion_failure"]
            and result["confirmed"] == result["completed"] == result["latest"]["event"],
            "The source must be a finished, fully paid prefix")
    paid = result["confirmed_actions"]
    verified = result["receipt_verification"]
    require(len(paid) == result["counts"]["N"] == verified["sealed_dispatches"] == verified["final_verdicts"]
            and len(paid) + len(result["confirmed_resets"]) == verified["receipts"],
            "An intervention is missing from the final ledger")
    checked_payment_index(public, session, [r["command"] for r in paid])
    for row in paid:
        name = row["command"] + ".json"
        e = read(public / "events" / (row["event"] + ".json"))
        d = read(public / "decisions" / name)
        hashes = row["evidence"]
        checked_payment_seal(public, session, d, e, hashes["decision_sha256"], hashes["check_sha256"])
        require(row["source"] == "committed_verdict" and hashes["verdict_proof"], "Missing verdict proof")
    return result


def frozen(public):
    trees = ("commands", "events", "checks", "decisions", "predictions", "learning/paid-checks")
    files = ["agent.toml", "supervision.json", "learning/session.json"]
    for folder in trees:
        files.extend(str(p.relative_to(public)) for p in sorted((public / folder).iterdir()))
    return {name: read_public_file(public, name, digest=True)[0] for name in files}


def compare_prefix(a, b):
    # Closed is an epoch-local delta. Flat, verified event records must
    # match exactly even when a new writer made fewer intermediate commits.
    fields = ("counts", "confirmed", "completed", "latest", "open", "confirmed_actions", "confirmed_resets",
              "unconfirmed_commands", "unregistered_receipt", "committed_counts_match", "ingestion_failure")
    for k in fields:
        require(a[k] == b[k], f"Recovered payment changed {k}")
    return sha256(json.dumps(a["confirmed_actions"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def check_reports(last, crash, receipt, opened):
    expected = {"prices", "groups", "receipts", "generator", "invalid", "claims", "verdicts", "queue", "publications"}
    require(crash["mode"] in ("sealed", "published") and receipt["mode"] == "resume" and opened["mode"] == "reopen"
            and len({crash["pid"], receipt["pid"], opened["pid"]}) == 3
            and crash["event"] == receipt["watermark"] == opened["watermark"] == last["event"]
            and crash["command"] == last["command"] and crash["decision"] == last["evidence"]["decision_sha256"]
            and crash["digest"] == last["evidence"]["check_sha256"] and crash["dispatch"] == receipt["start"]
            and receipt["reprocessed"] == [crash["event"]] and receipt["commits"].count("settlement") == 1
            and opened["start"] == opened["checkpoint"] == receipt["checkpoint"] != crash["dispatch"]
            and not opened["reprocessed"] and not opened["commits"] and receipt["sent"] == opened["sent"] == 0
            and crash["inode"] == receipt["inode"] == opened["inode"] and set(opened["compared"]) == expected
            and all(receipt[k] == opened[k] for k in ("groups", "windows", "paid")),
            "Interrupted service was reassigned, reissued or repaid")


def compare(source, output):
    copy = output / "replica"
    crash, receipt, opened = (read(output / (name + ".json")) for name in ("interrupted", "resumed", "reopened"))
    a, b = locked_prefix(source), locked_prefix(copy)
    check_reports(a["confirmed_actions"][-1], crash, receipt, opened)
    rows = frozen(source)
    require(rows == frozen(copy), "Changed original commands, payments or seals on restart")
    for name, key in (("checks", "inode"), ("learning/paid-checks", "seal_inode")):
        path = Path(name, crash["command"] + ".json")
        require((copy / path).stat().st_ino == crash[key] != (source / path).stat().st_ino, "Replaced paid file")
    require(a["receipt_verification"]["manifest"] == crash["head"]
            and b["receipt_verification"]["manifest"] == opened["checkpoint"]
            and crash["dispatch"] == a["latest"]["dispatch"] and receipt["paid"] == len(a["confirmed_actions"])
            and rows["learning/paid-checks/" + crash["command"] + ".json"] == crash["seal"],
            "Different original ancestor or final head")
    return dict(host=socket.gethostname(), mode=crash["mode"], original=crash["head"], recovered=opened["checkpoint"],
                command=crash["command"], file_count=len(rows), ledger=compare_prefix(a, b), counts=a["counts"],
                check=crash["digest"], price_windows=opened["windows"], groups=opened["groups"],
                paid=opened["paid"], extra_dispatches=receipt["sent"] + opened["sent"],
                reopen_commits=len(opened["commits"]), compared=opened["compared"])


def verify_build(recorded, actual):
    # The configured Python backends publish the launcher's --identity.
    # A byte digest of the interpreter is a different measurement.
    require(set(recorded) == set(actual) and "runtime_config" in actual and "compute_backends" in actual
            and all(actual[k] == recorded[k] for k in recorded if k != "runtime_config"),
            "Original solver, toolchain or compute identity changed")
    return dict(backend_identities=actual["compute_backends"], recorded_runtime=recorded["runtime_config"],
                reader_runtime=actual["runtime_config"], same_runtime=recorded["runtime_config"] == actual["runtime_config"])


def reader_build(source, root, julia):
    supervision = read(source / "supervision.json")
    config = tomllib.loads((source / "agent.toml").read_text())
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    require(revision == supervision["implementation_commit"] and supervision["implementation_status"] == "verified"
            and not subprocess.check_output(["git", "status", "--porcelain"], cwd=root)
            and digest(source / "agent.toml") == supervision["config_sha256"]
            and digest(Path(config["learning"]["policy_file"])) == supervision["policy_sha256"]
            and digest(Path(config["learning"]["engine"])) == supervision["engine_identity"]["binary_sha256"],
            "Reader is not using the original solver build and policy")
    runtime = runtime_paths(root)
    target = shutil.which(julia)
    require(target and Path(target).samefile(runtime["julia"]["executable"]), "Reader Julia differs from host runtime")
    current = learning_build_identity(root, runtime, compute_paths=config["compute"])
    result = verify_build(supervision["learning_build"], current)
    executables = {k: digest(Path(v)) for k, v in config["compute"].items()}
    return dict(result, original_build=revision, executable_sha256=executables, julia_sha256=digest(Path(target)))


def recheck(source, root, output, julia):
    # Bind an earlier report without writing back over its process evidence.
    old = read(output / "verified.json")
    identity = reader_build(source, root, julia)
    report = compare(source, output)
    executable = old.get("executable_sha256", old.get("backends"))
    require(all(old[k] == report[k] for k in report) and old["original_build"] == identity["original_build"]
            and old["script"] == digest(Path(__file__).resolve().with_suffix(".jl"))
            and executable == identity["executable_sha256"]
            and [r["phase"] for r in old["processes"]] == [report["mode"], "resume", "reopen"]
            and [r["exit"] for r in old["processes"]] == [86 if report["mode"] == "sealed" else 87, 0, 0],
            "Interrupted report no longer matches its original files or stages")
    if "backend_identities" in old:
        require(all(old[k] == value for k, value in identity.items()), "Recheck used a different reader identity")
    return dict(report, **identity, prior=digest(output / "verified.json"), script=old["script"], processes=old["processes"])


def launch(source, root, output, julia, mode):
    require(mode in ("sealed", "published") and not output.exists() and not output.is_relative_to(source),
            "Choose a fresh destination apart from the source")
    code = Path(__file__).resolve().with_suffix(".jl")
    program = digest(code)
    identity = reader_build(source, root, julia)
    baseline = frozen(source)
    locked_prefix(source)
    output.mkdir()
    copy = output / "replica"
    jobs = []
    for phase, name, expected in ((mode, "interrupted", 86 if mode == "sealed" else 87),
                                  ("resume", "resumed", 0), ("reopen", "reopened", 0)):
        log = output / (name + ".log")
        record = output / (name + ".json")
        require(digest(code) == program, "Interruption harness changed")
        start = time.monotonic()
        with log.open("xb") as fd:
            work = subprocess.run([julia, "--threads=2", "--startup-file=no", "--project=julia/TddESCat", "-O0",
                                   "--compiled-modules=existing", code, phase, source, copy, record],
                                  cwd=root, stdout=fd, stderr=subprocess.STDOUT)
        jobs.append(dict(phase=phase, seconds=time.monotonic()-start, exit=work.returncode))
        print(json.dumps(jobs[-1]), flush=True)
        require(work.returncode == expected and record.is_file(), f"Interrupted payment failed at {phase}, see {log}")
        if phase == mode:
            crash = read(record)
            file = crash["command"]
            published = copy / "checks" / (file + ".json")
            staged = copy / "learning/paid-checks" / (file + ".pending")
            head = read(copy / "learning/cognitive-current.json")
            entry = published if mode == "published" else staged
            require(crash["mode"] == mode and head["manifest"] == crash["dispatch"]
                    and (published.is_file(), staged.is_file()) == (mode == "published", mode == "sealed")
                    and entry.stat().st_ino == crash["inode"] and digest(entry) == crash["digest"]
                    and not list((copy / "learning/cognitive-journal").glob(crash["event"] + "-*")),
                    "The interrupted writer exposed a later checkpoint")
    report = compare(source, output)
    require(frozen(source) == baseline and digest(code) == program, "Source changed during restart")
    require(identity == reader_build(source, root, julia), "Solver changed during restart")
    report.update(identity, script=program, processes=jobs)
    with (output / "verified.json").open("x") as fd:
        json.dump(report, fd, sort_keys=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("checkout", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=("sealed", "published", "recheck"))
    cli.add_argument("--julia", default=os.environ.get("J", "julia"))
    args = cli.parse_args()
    paths = args.source.resolve(), args.checkout.resolve(), args.output.resolve(), args.julia
    print(json.dumps(recheck(*paths) if args.mode == "recheck" else launch(*paths, args.mode)))
