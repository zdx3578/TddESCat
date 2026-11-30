"""Exercise native E-Stitch and its supervisor on two authenticated public corpora."""

import json
import os
from pathlib import Path
import signal
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "python/src"))
from tddesc_tools.contracts import Contracts
from tddesc_tools.public_run import (
    archive_search_attempt, process_jobs, retained_search_roots, search_obligation_handoff,
)
from tddesc_tools.stitch import frozen_search_job, verified_search_exit


def read(path):
    return json.loads(path.read_bytes())


def identity(frozen):
    return {"manifest": frozen[1], "scope": frozen[2]}


def search(binary, job, output, *, checkpoints=(), pause=None):
    output.mkdir()
    args = [binary, "--manifest", job / "input/manifest.json", "--output", output]
    if pause is not None:
        args += ["--pause-search-after", str(pause)]
    for root in checkpoints:
        args += ["--resume-search", root]
    with output.with_suffix(".worker.log").open("xb") as log:
        return subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=False).returncode


def interrupted_archive(public, job):
    frozen = frozen_search_job(public, job / "input", Contracts(ROOT / "protocol"))
    original = os.rename

    def interrupt_after_move(*args, **kwargs):
        original(*args, **kwargs)
        os.kill(os.getpid(), signal.SIGKILL)

    # Interrupt a real coordinator after its directory move but before the log
    # and completion record. Both generations of checksummed data are on disk.
    os.rename = interrupt_after_move
    archive_search_attempt(public, job, identity(frozen), start=True)
    raise AssertionError("The archive process did not reach its native rename")


def audit(public, binary):
    contracts = Contracts(ROOT / "protocol")
    first, second = sorted((public / "learning").glob("job-*"))
    a, b = (frozen_search_job(public, job / "input", contracts) for job in (first, second))
    source = read(public / "recorded-sources.json")
    assert len(source["guids"]) == len(set(source["guids"])) >= 2
    assert a[1] != b[1] and a[2]["programs"] != b[2]["programs"]
    assert a[2]["policy"] == b[2]["policy"] and a[2]["binary"] == b[2]["binary"]
    handoff = search_obligation_handoff(public, second, b, contracts)
    transition = read(second / "search-obligation-handoff.json")
    assert handoff and transition["continued_obligations"] and transition["new_obligations"]
    assert transition["search_state_transfer"] == "none"
    output = first / "output"
    assert search(binary, first, output, pause=1) == 22
    assert verified_search_exit(public, output, a, contracts) == (22, "search_incomplete")
    archive = subprocess.run(
        [sys.executable, "-I", __file__, "--interrupt-archive", str(public), str(first)], check=False,
    )
    assert archive.returncode == -signal.SIGKILL and not output.exists()
    assert read(first / "worker-attempt-handoff.json")["phase"] == "archiving"
    archive_search_attempt(public, first, identity(a))
    roots = retained_search_roots(public, first, identity(a))
    assert len(roots) == 1 and next(iter(roots)).parent.joinpath("worker.log").is_file()
    assert search(binary, first, output, checkpoints=roots, pause=2) == 22
    resume1 = first / "output.worker.log"
    assert "resume round=1 heap_pops=1" in resume1.read_text()
    archive_search_attempt(public, first, identity(a), start=True)
    roots = retained_search_roots(public, first, identity(a))
    assert sorted(read(next(root.glob("round-*/latest.json")))["heap_pops"] for root in roots) == [1, 2]
    assert search(binary, first, output, checkpoints=roots) == 0
    assert "resume round=1 heap_pops=2" in resume1.read_text()
    resumed = verified_search_exit(public, output, a, contracts)
    reference = public / "first-uninterrupted"
    assert search(binary, first, reference) == 0
    assert resumed == verified_search_exit(public, reference, a, contracts)
    assert read(output / "learning-summary.json") == read(reference / "learning-summary.json")
    cross = public / "second-with-old-heap"
    assert search(binary, second, cross, checkpoints=roots) == 20
    assert read(cross / "learning-summary.json")["termination_reason"] == "invalid_input"
    cross_log = cross.with_suffix(".worker.log").read_text()
    assert "frozen input or build" in cross_log and "resume round=" not in cross_log
    try:
        verified_search_exit(public, output, b, contracts)
    except ValueError as error:
        assert "frozen input" in str(error)
    else:
        raise AssertionError("The supervisor credited a different scientific job with the old output")
    assert retained_search_roots(public, second, identity(b)) == {}
    assert search(binary, second, second / "output") == 0
    process_jobs(ROOT, public, binary, a[2]["binary"], a[2]["policy"], None, None, set())
    for job, frozen in ((first, a), (second, b)):
        status = read(job / "worker-status.json")
        assert status["code"] == 0 and status["failure"] is None and status["frozen_search"]["manifest"] == frozen[1]
    assert read(second / "worker-status.json")["frozen_search"]["obligation_handoff"] == handoff
    report = {
        "engine": source["engine"], "guids": source["guids"], "inputs": [a[1], b[1]],
        "programs": [row["programs"] for row in source["jobs"]],
        "obligation_handoff": transition, "archive_signal": -archive.returncode,
        "retained": [read(next(path.glob("round-*/latest.json"))) for path in roots],
        "resumed_pops": 2, "cross_input_exit": 20, "terminal_reattach": 2,
        "first_final": read(output / "learning-summary.json")["last_checkpoint"],
        "second_final": read(second / "output/learning-summary.json")["last_checkpoint"],
    }
    (public / "search-restart-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--interrupt-archive":
        interrupted_archive(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve())
    elif len(sys.argv) == 3:
        audit(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    else:
        raise SystemExit("v14_recorded_stitch_restart.py FROZEN_RECORDED_DIRECTORY NATIVE_STITCH_BINARY")
