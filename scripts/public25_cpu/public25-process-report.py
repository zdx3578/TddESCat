#!/usr/bin/env python3
"""Read public receipts and current Linux process affinity without contacting a game."""

import argparse
from functools import lru_cache
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import native_dispatch

def mask(pid):
    try:
        return sorted(os.sched_getaffinity(pid))
    except (ProcessLookupError, PermissionError):
        return None


def read(path):
    try:
        return json.loads(path.read_bytes())
    except FileNotFoundError:
        return {}


def process_records(threads=False, owners=None):
    rows = []
    tick_rate = os.sysconf("SC_CLK_TCK")
    lookup = lru_cache(maxsize=None)(native_dispatch.generation)
    for proc in Path("/proc").iterdir():
        if not proc.name.isdigit():
            continue
        try:
            args = os.fsdecode((proc / "cmdline").read_bytes()).rstrip("\0").split("\0")
            pid = int(proc.name)
            owner, subject = None, None
            if owners is not None:
                chain = native_dispatch.lineage(pid, lookup=lookup)
                if not chain:
                    continue
                owner = next((owners[p["pid"]][1] for p in chain
                              if p["pid"] in owners and native_dispatch.is_instance(owners[p["pid"]][0],p)), None)
                if owner is None:
                    continue
                subject = chain[0]
            role = None
            if len(args) >= 8 and "_game" in args and args[1:2] == ["-u"]:
                mode = args.index("_game")
                if len(args) != mode + 6:
                    continue
                role, case = (
                    "worker",
                    Path(args[mode + 4]) / args[mode + 1] / args[mode + 5],
                )
            elif ("--work" in args and (args[1:3] == ["-m", "tddesc_env.serve"]
                  or any(arg.endswith("/python/src/tddesc_env/serve.py") for arg in args))):
                role, case = "sdk", Path(args[args.index("--work") + 1]).parent.parent
            elif (
                "--supervised" in args
                and "--public-dir" in args
                and Path(args[0]).name == "julia"
            ):
                role, case = "solver", Path(args[args.index("--public-dir") + 1]).parent
            elif Path(args[0]).name == "tddesc-stitch" and "--manifest" in args:
                manifest = Path(args[args.index("--manifest") + 1])
                pub = next((p for p in manifest.parents if p.name == "public"), None)
                if pub is None:
                    continue
                role, case = "stitch", pub.parent
            if owner is not None:
                if pid in owners and native_dispatch.is_instance(owners[pid][0],subject):
                    role, case = "worker", owner
                elif role is None:
                    role, case = "child", owner
                elif (case.parent if case.name == "transport-retry" else case) != owner:
                    continue
            elif role is None:
                continue
            scope = (proc / "cgroup").read_text().strip().splitlines()
            item = dict(pid=pid, cpus=mask(pid), cgroup=scope, role=role)
            stats = (proc / "stat").read_text().rsplit(")", 1)[1].split()
            item.update(
                start_ticks=int(stats[19]),
                cpu_ticks=int(stats[11]) + int(stats[12]),
                cpu_seconds=(int(stats[11]) + int(stats[12])) / tick_rate,
                last_processor=int(stats[36]),
                process_state=stats[0],
            )
            if subject:
                item["boot_id"] = subject["boot_id"]
                if item["start_ticks"] != subject["start_ticks"] or not native_dispatch.is_instance(subject,native_dispatch.generation(pid)):
                    continue
            for line in scope if owners is None else ():
                if line.startswith("0::/"):
                    group = line[3:]
                    counters = Path("/sys/fs/cgroup") / group.lstrip("/") / "cpu.stat"
                    if counters.exists():
                        stat = {
                            r.split()[0]: int(r.split()[1])
                            for r in counters.read_text().splitlines()
                        }
                        item.update(group=group, cgroup_usage_usec=stat["usage_usec"])
                    break
            if threads:
                worker_masks = set()
                protected = []
                for tid in (proc / "task").iterdir():
                    try:
                        actual = mask(int(tid.name))
                        if actual is None:
                            continue
                        ts = (tid / "stat").read_text().rsplit(")", 1)[1].split()
                        if int(ts[6]) & 0x04000000:
                            protected.append(
                                dict(
                                    tid=int(tid.name),
                                    comm=(tid / "comm").read_text().strip(),
                                    start_ticks=int(ts[19]),
                                    cpus=actual,
                                    cpu_ticks=int(ts[11]) + int(ts[12]),
                                    last_processor=int(ts[36]),
                                )
                            )
                        else:
                            worker_masks.add(tuple(actual))
                    except (FileNotFoundError, ProcessLookupError):
                        continue
                item["userspace_thread_masks"] = sorted(worker_masks)
                item["protected_kernel_threads"] = protected
                item["thread_masks"] = sorted(
                    worker_masks | {tuple(t["cpus"]) for t in protected}
                )
            rows.append((case.parent if case.name == "transport-retry" else case, item))
        except (PermissionError, FileNotFoundError, ProcessLookupError, IndexError):
            continue
    return rows


def summarize(root, threads):
    plan = read(root / "plan.json")
    direct = plan.get("launcher_mode") == "direct_native_process"
    launches = read(root / "launcher.json").get("submitted", {})
    records, owners = {}, {}
    if direct:
        for key in plan["cpu_assignment"]:
            records[key] = native_dispatch.records(root / key / "grade", launches.get(key, {}))
            if records[key].get("worker_live"):
                owner = records[key]["worker"]["process"]
                owners[owner["pid"]] = owner, root / key
    processes = process_records(threads, owners if direct else None)
    rows = {}
    for key, cpu in plan["cpu_assignment"].items():
        case = root / key
        attempt = (
            case / "transport-retry" if (case / "transport-retry").exists() else case
        )
        grade = attempt / "grade"
        pub = attempt / "public"
        cmd = pub / "commands"
        reset = read(cmd / "c000000002.json")
        action = read(cmd / "c000000003.json")
        matched = [item for p, item in processes if p == case]
        for item in matched:
            item["pinned"] = item["cpus"] == [cpu] and all(
                list(m) == [cpu] for m in item.get("thread_masks", [])
            )
            item["userspace_pinned"] = item["cpus"] == [cpu] and all(
                list(m) == [cpu] for m in item.get("userspace_thread_masks", [])
            )
        receipts = {}
        for record in sorted(grade.glob("sdk-admission-*.json")):
            admission = read(record)
            receipts[record.name] = {
                k: admission[k]
                for k in (
                    "state",
                    "admitted",
                    "ready_at",
                    "startup_seconds",
                    "assigned_cpu",
                    "live_cpu_masks",
                )
                if k in admission
            }
        rows[key] = dict(
            cpu=cpu,
            processes=matched,
            worker_start=read(case / "grade/runner-started.json").get("started"),
            sdk_receipts=receipts,
            first_command=read(cmd / "c000000001.json").get("completion"),
            reset_confirmed=reset.get("kind") == "reset"
            and reset.get("completion") == "confirmed",
            first_action_confirmed=action.get("kind") == "action"
            and action.get("completion") == "confirmed",
            final_verdict=read(case / "grade/runner-result.json").get("verdict"),
        )
        if direct:
            record = records[key]
            rows[key]["native_dispatch"] = record
            result = read(case / "grade/runner-result.json")
            if record.get("status") != "EXITED" or record.get("launch_id") != result.get("launch_id"):
                rows[key]["final_verdict"] = None
            elif record["exit"]["worker_exit"] != 0:
                rows[key]["final_verdict"] = "UNVERIFIED"
    per_arm = {}
    for arm in plan["arms"]:
        selected = [r for k, r in rows.items() if k.startswith(arm + "/")]
        counts = {}
        for role in ("worker", "sdk", "solver", "stitch"):
            counts["live_" + role + "_cases"] = sum(
                any(p["role"] == role for p in row["processes"]) for row in selected
            )
        for field in (
            "worker_start",
            "first_command",
            "reset_confirmed",
            "first_action_confirmed",
            "final_verdict",
        ):
            counts[field] = sum(bool(row[field]) for row in selected)
        counts["cases_with_mismatching_affinity"] = sum(
            any(not p["pinned"] for p in row["processes"]) for row in selected
        )
        if threads:
            counts["cases_with_mismatching_userspace_affinity"] = sum(
                any(not p["userspace_pinned"] for p in row["processes"])
                for row in selected
            )
            counts["kernel_affinity_protected_threads"] = sum(
                len(p["protected_kernel_threads"])
                for row in selected
                for p in row["processes"]
            )
        per_arm[arm] = counts
    return dict(
        schema_version=1,
        cpu_accounting="native_process_generations" if direct else "archived_cgroups",
        affinity_observation="all_threads" if threads else "process_leaders",
        clock_ticks_per_second=os.sysconf("SC_CLK_TCK"),
        observed_at=time.time(),
        campaign=str(root),
        runner_sha256=plan["runner_sha256"],
        host_cpus=sorted(os.sched_getaffinity(0)),
        summary=per_arm,
        cases=rows,
    )


def sample_cpu(before, after):
    seconds = after["observed_at"] - before["observed_at"]
    if seconds <= 0:
        raise ValueError("CPU sample needs a positive elapsed interval")
    direct = after.get("cpu_accounting") == "native_process_generations"
    if direct != (before.get("cpu_accounting") == "native_process_generations") or before["campaign"] != after["campaign"]:
        raise ValueError("CPU sample crosses campaigns or accounting methods")
    summary = {}
    for key, row in after["cases"].items():
        if direct:
            def process_ticks(case):
                return {(p["boot_id"],p["pid"],p["start_ticks"]):p["cpu_ticks"] for p in case["processes"]}
            old = process_ticks(before["cases"][key])
            new = process_ticks(row)
            common = old.keys() & new.keys()
            ticks = sum(new[k] - old[k] for k in common)
            if any(new[k] < old[k] for k in common):
                raise ValueError("Native CPU counters decreased for the same process generation")
            proc_seconds = ticks / after["clock_ticks_per_second"]
            row["native_cpu_sample"] = dict(seconds=seconds, matched_generations=len(common),
                new_generations=len(new.keys()-old.keys()), ended_generations=len(old.keys()-new.keys()),
                matched_cpu_seconds=proc_seconds, sampled_cores=proc_seconds/seconds if common else None)
            continue
        previous = {
            p["group"]: p["cgroup_usage_usec"]
            for p in before["cases"][key]["processes"]
            if "group" in p
        }
        current = {
            p["group"]: p["cgroup_usage_usec"] for p in row["processes"] if "group" in p
        }
        deltas = {
            g: (usec - previous[g]) / 1e6
            for g, usec in current.items()
            if g in previous and usec >= previous[g]
        }

        def kernel_ticks(record):
            return {
                (t["tid"], t["start_ticks"]): t["cpu_ticks"]
                for p in record["processes"]
                for t in p.get("protected_kernel_threads", [])
            }

        ticks_before = kernel_ticks(before["cases"][key])
        ticks_after = kernel_ticks(row)
        kernel_seconds = [
            (n - ticks_before[k]) / after["clock_ticks_per_second"]
            for k, n in ticks_after.items()
            if k in ticks_before
        ]
        row["cgroup_cpu_sample"] = dict(
            seconds=seconds,
            matched_groups=deltas,
            sampled_kernel_helpers=len(kernel_seconds),
            kernel_helper_cpu_seconds=sum(kernel_seconds),
            sampled_cores=sum(deltas.values()) / seconds if deltas else None,
        )
    for arm in after["summary"]:
        samples = [
            row["native_cpu_sample" if direct else "cgroup_cpu_sample"]
            for key, row in after["cases"].items()
            if key.startswith(arm + "/")
        ]
        cores = [r["sampled_cores"] for r in samples if r["sampled_cores"] is not None]
        if direct:
            summary[arm] = dict(sampled_cases=len(cores), cases_with_cpu_time=sum(c>0 for c in cores),
                                aggregate_host_cores=sum(cores), matched_generations=sum(r["matched_generations"] for r in samples),
                                new_generations=sum(r["new_generations"] for r in samples),
                                ended_generations=sum(r["ended_generations"] for r in samples), seconds=seconds)
            continue
        summary[arm] = {
            "sampled_cases": len(cores),
            "cases_with_cpu_time": sum(c > 0 for c in cores),
            "aggregate_host_cores": sum(cores),
            "sampled_kernel_helpers": sum(r["sampled_kernel_helpers"] for r in samples),
            "kernel_helper_cpu_seconds": sum(
                r["kernel_helper_cpu_seconds"] for r in samples
            ),
            "seconds": seconds,
        }
    after["cpu_sample"] = summary
    return after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--threads", action="store_true")
    parser.add_argument("--save", type=Path)
    parser.add_argument("--sample-seconds", type=float, default=0.0)
    args = parser.parse_args()
    if args.sample_seconds < 0:
        parser.error("sample duration must be nonnegative")
    report = summarize(args.output.resolve(strict=True), args.threads)
    if args.sample_seconds:
        time.sleep(args.sample_seconds)
        report = sample_cpu(
            report, summarize(args.output.resolve(strict=True), args.threads)
        )
    if args.save:
        args.save.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        print(json.dumps(report["summary"], sort_keys=True))
    else:
        print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
