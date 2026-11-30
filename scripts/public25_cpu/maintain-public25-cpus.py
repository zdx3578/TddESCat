#!/usr/bin/env python3
"""Keep active native case threads on their assigned CPU and read archived bindings."""

import argparse
import json
import os
from pathlib import Path
import runpy
import time
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_dispatch


def correct_case_affinity(case):
    receipt = case.get("native_dispatch", {})
    if not receipt.get("worker_live"):
        return 0
    owner = receipt["worker"]["process"]
    cpu = case["cpu"]
    if receipt["assigned_cpu"] != cpu or owner["cpus"] != [cpu]:
        raise ValueError("CPU assignment differs from the native worker launch")
    corrected = 0
    for process in case["processes"]:
        if process["userspace_pinned"]:
            continue
        pid = process["pid"]
        try:
            chain = native_dispatch.lineage(pid)
            if not chain or not native_dispatch.is_instance(process, chain[0]) or not any(
                    native_dispatch.is_instance(owner, ancestor) for ancestor in chain):
                continue
            for entry in (Path("/proc") / str(pid) / "task").iterdir():
                tid = int(entry.name)
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
                if int(fields[6]) & 0x04000000 or os.sched_getaffinity(tid) == {cpu}:
                    continue
                thread = native_dispatch.generation(tid)
                if (thread and thread["start_ticks"] == int(fields[19]) and entry.exists()
                        and native_dispatch.is_instance(process, native_dispatch.generation(pid))):
                    os.sched_setaffinity(tid, {cpu})
                    corrected += 1
        except (FileNotFoundError, ProcessLookupError):
            continue
    return corrected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    root = args.output.resolve(strict=True)
    report = runpy.run_path(str(Path(__file__).with_name("public25-process-report.py")))
    previous = None
    while True:
        sampled = report["summarize"](root, True)
        changed = sum(correct_case_affinity(case) for case in sampled["cases"].values())
        if changed:
            sampled = report["summarize"](root, True)
        summary = dict(mode="native_affinity" if changed else "read_only", corrected_threads=changed,
                       cpu_accounting=sampled["cpu_accounting"], arms=sampled["summary"])
        if summary != previous:
            print(json.dumps(summary, sort_keys=True), flush=True)
            previous = summary
        if args.once or report["read"](root / "launcher.json").get("status", "").startswith("CLOSED"):
            return
        time.sleep(2)


if __name__ == "__main__":
    main()
