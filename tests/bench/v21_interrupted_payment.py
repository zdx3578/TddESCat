"""Reopen a sealed payment after native process death, and independently read its full history."""
import argparse
from hashlib import file_digest, sha256
import json
from pathlib import Path
import os
import socket
import subprocess
import time
import tomllib

from scripts.v14_public_prefix import (
    checked_payment_index, checked_payment_seal, live_cognitive_progress, read_public_file,
)
from scripts.v20_target_audit import require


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


def launch(source, root, output, julia, mode):
    require(mode in ("sealed", "published") and not output.exists() and not output.is_relative_to(source),
            "Choose a fresh destination apart from the source")
    supervision = read(source / "supervision.json")
    config = tomllib.loads((source / "agent.toml").read_text())
    code = Path(__file__).resolve().with_suffix(".jl")
    program = digest(code)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    require(revision == supervision["implementation_commit"] and supervision["implementation_status"] == "verified"
            and not subprocess.check_output(["git", "status", "--porcelain"], cwd=root)
            and digest(source / "agent.toml") == supervision["config_sha256"]
            and digest(Path(config["learning"]["policy_file"])) == supervision["policy_sha256"]
            and digest(Path(config["learning"]["engine"])) == supervision["engine_identity"]["binary_sha256"],
            "Reader is not using the original solver build and policy")
    backends = {k: digest(Path(v)) for k, v in config["compute"].items()}
    build = supervision["learning_build"]["compute_backends"]
    require(backends.keys() == build.keys() and backends["factor_kernel"] == build["factor_kernel"],
            "Different numeric engine")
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
    report.update(original_build=revision, script=program, processes=jobs, backends=backends,
                  different_binaries=sorted(k for k in build if backends[k] != build[k]))
    with (output / "verified.json").open("x") as fd:
        json.dump(report, fd, sort_keys=True)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("checkout", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("mode", choices=("sealed", "published"))
    cli.add_argument("--julia", default=os.environ.get("J", "julia"))
    args = cli.parse_args()
    print(json.dumps(launch(args.source.resolve(), args.checkout.resolve(), args.output.resolve(), args.julia, args.mode)))
