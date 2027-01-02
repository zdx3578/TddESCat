"""Read finished observer intervals without writing to an ongoing experiment."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import os
import sys
import time


def check(condition):
    if not condition:
        raise ValueError("inconsistent public timing prefix")


def intervals(links, ledger, limit, windows=None):
    """Read through the last paid anchor only. Reset and isolated commands break a pair."""
    status, times = Counter(), []
    end = None
    previous = pending = None
    digest = sha256()
    last_hash = digest.hexdigest()
    for raw in links:
        if status["receipts"] >= limit or not raw.endswith(b"\n"):
            break
        link = json.loads(raw)
        row = None
        while digest.hexdigest() != link["transcript"]:
            line = ledger.readline()
            if not line.endswith(b"\n"):
                # An anchor is flushed on every receipt. The full ledger
                # may still be buffered until the following issue. Never
                # include this interval or allow an interior hash mismatch.
                check(link["kind"] == "receipt" and link["step"] == limit and pending)
                status["unverified_tail"] += 1
                break
            digest.update(line)
            event = json.loads(line)
            if event["kind"] != "review":
                check(row is None)
                row = event
        if status["unverified_tail"]:
            break
        if link["kind"] == "reset":
            check(not pending and row is None)
            status["resets"] += 1
            previous = None
            continue
        check(row and row["kind"] == link["kind"] and row["step"] == link["step"] == status["receipts"] + 1)
        if link["kind"] == "issue":
            check(not pending)
            pending = link, row["record"]["command"][0]
            continue
        check(pending and link["kind"] == "receipt")
        issued, action = pending
        check(issued["command"] == link["command"] and 1 <= action <= 7)
        pending = None
        status["receipts"] += 1
        last_hash = digest.hexdigest()
        end = link["time_ns"]
        if action == 7:
            status["isolated"] += 1
            previous = None
            continue
        if previous is not None:
            interval = end - previous
            before = issued["time_ns"] - issued["elapsed_ns"] - previous
            dispatch = end - link["elapsed_ns"] - issued["time_ns"]
            check(min(before, dispatch, issued["elapsed_ns"], link["elapsed_ns"]) >= 0)
            times.append(interval)
            if windows is not None:
                windows.append((previous, previous+before))
            status.update(pairs=1, wall=interval, pre_issue=before, dispatch_gap=dispatch,
                          issue=issued["elapsed_ns"], receipt=link["elapsed_ns"])
        previous = end
    status["unobserved"] = limit - status["receipts"]
    check(status["wall"] == sum(status[k] for k in ("pre_issue", "dispatch_gap", "issue", "receipt")))
    return status, times, end, last_hash


def arbitration(file, end, windows):
    phases, count, longest, stages = Counter(), 0, (0,), Counter()
    interval, last = 0, None
    for raw in file:
        if not raw.endswith(b"\n"):
            break
        entry = json.loads(raw)
        if end is None or entry["monotonic_ns"] > end:
            break
        if last is not None:
            start, stop = last["monotonic_ns"], entry["monotonic_ns"]
            check(stop >= start)
            if entry["previous_ns"] is not None and entry["generation"] == last["generation"]:
                check(stop - start == entry["previous_ns"])
                while interval < len(windows) and windows[interval][1] <= start:
                    interval += 1
                i = interval
                while i < len(windows) and windows[i][0] < stop:
                    left, right = windows[i]
                    stages[last["stage"]] += min(right, stop) - max(left, start)
                    i += 1
        last = entry
        clock = entry.get("arbitration")
        if not clock or not clock["complete"]:
            continue
        previous = clock["start_ns"]
        for part in clock["phases"]:
            ns = part["wall_ns"]
            check(ns >= 0 and ns == part["end_ns"] - previous)
            phases[part["phase"]] += ns
            previous = part["end_ns"]
            longest = max(longest, (ns, entry["command"], part["phase"]))
        check(previous == entry["monotonic_ns"])
        count += 1
    return dict(count=count, phases=phases, longest=longest, pre_issue_stages=stages)


def measure(directory):
    limit = json.loads((directory/"play-clock.json").read_bytes())["paid"]
    root = directory/"method-observer"
    windows = []
    with (root/"bindings.jsonl").open("rb") as bindings, (root/"ledger.jsonl").open("rb") as ledger:
        status, times, end, digest = intervals(bindings, ledger, limit, windows)
    with (directory/"learning/execution.jsonl").open("rb") as log:
        arb = arbitration(log, end, windows)
    missing = status["pre_issue"] - sum(arb["pre_issue_stages"].values())
    check(missing >= 0)
    arb["pre_issue_stages"]["untraced"] = missing
    return dict(counts=status, arbitration=arb, hash=digest, cap=limit), times


def report(root):
    paths, rows = {}, {}
    for day in sorted(root.glob("day-*")):
        path = day/("public25" if (day/"public25").is_dir() else "retest")
        if not (path/"manifest.json").exists():
            continue
        manifest = json.loads((path/"manifest.json").read_bytes())
        for game in manifest["game_ids"]:
            directory = path/game/"public"
            supervisor = json.loads((directory/"supervision.json").read_bytes())
            check(supervisor["implementation_commit"] == manifest["commit"])
            if game in paths:
                check(paths[game][2] == "FAILED")
            paths[game] = (directory, manifest["commit"], supervisor["state"])
    total, subtotals, stages, times = Counter(), Counter(), Counter(), []
    for game, (path, commit, status) in paths.items():
        try:
            row, intervals_ns = measure(path)
        except ValueError as err:
            raise ValueError(game) from err
        total.update(row["counts"])
        subtotals.update(row["arbitration"]["phases"])
        stages.update(row["arbitration"]["pre_issue_stages"])
        times.extend(intervals_ns)
        rows[game] = dict(batch=path.parents[2].name, state=status, commit=commit, **row)
    times.sort()
    quantiles = [times[int((len(times)-1)*p)] for p in (0.5, 0.95, 1)] if times else []
    return dict(host=os.uname().nodename, at=time.time(), costs_ns=total, completed_phases_ns=subtotals,
                pre_issue_stages_ns=stages,
                p50_p95_max_ns=quantiles, games=rows)


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), sort_keys=True))
