"""Audit every serialized V22 domain on the historical public 25 by 50 archive."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.v22_operational import audit_domain
from scripts.v22_projection import Projections
from v22_role_prefix import EXPERIMENT, frame_text, records, require


def replay(proc, output):
    source = EXPERIMENT / "final"
    games = json.loads((source / "summary.json").read_bytes())["captures"]
    summary = {}
    step = 0
    for game, checksum in sorted(games.items()):
        events = records(source / "public" / (game + ".jsonl.gz"), checksum)
        counts = Counter()
        for issue in events:
            if issue["kind"] == "reset":
                before = next(events)["value"]
                require(next(events)["kind"] == "settlement", "missing reset settlement")
                fresh, current, known, attempts = True, None, [], Counter()
                projections = Projections()
                continue
            step += 1
            menu = before["available_actions"]
            image = before["frame"][-1]
            print(int(fresh), *menu, file=proc.stdin)
            print(frame_text(image), file=proc.stdin, flush=True)
            data = json.loads(proc.stdout.readline())
            require(data["number"] == step, "crossed decision")
            current = current or f"root-{step}"
            report = data["report"]
            require(report["events"] == [r["event"] for r in known], "missing trial")
            start = time.monotonic_ns()
            checked = audit_domain(report, known, image, data["candidates"],
                                   before=current, menu=menu, attempts=attempts)
            status = projections.verify(report, known, image, data["projection"])
            counts["work_"+status] += 1
            if data["projection"]:
                counts.update(data["projection"]["summary"])
            duration = time.monotonic_ns() - start
            counts.update(offers=len(checked), programs=len(report["programs"]), probes=len(report["probes"]),
                          drops=sum(not r["admitted"] for r in report["offers"]), steps=1,
                          opportunities=int(bool(checked)), producer_ns=data["elapsed"], checker_ns=duration)
            print(json.dumps(dict(game=game, checker_ns=duration, **data), separators=(",", ":")), file=output)
            action = issue["value"]["action"]
            result = next(events)["value"]
            continuous = next(events)["value"]["aligned"]
            frames = result["frame"] if continuous else []
            print(*action, len(frames), *result["available_actions"], file=proc.stdin)
            for frame in frames:
                print(frame_text(frame), file=proc.stdin)
            proc.stdin.flush()
            if continuous:
                counts["eligible"] += 1
                known.append(dict(before=current, event=str(step), command=action, prior=image, after=frames[-1], frames=frames))
                current = str(step)
                attempts[tuple(action)] += 1
            else:
                current = None
            before = result
            fresh = False
        print(game, dict(counts), file=sys.stderr, flush=True)
        summary[game] = counts
    print("end", file=proc.stdin, flush=True)
    require(not proc.stdout.read() and proc.wait(timeout=60) == 0, "abnormal replay")
    totals = sum(summary.values(), Counter())
    require(totals["steps"] == 1250 and totals["eligible"] == 1235 and len(summary) == 25, "incomplete replay")
    return dict(games=summary, totals=totals)


def review(root, path):
    from tddesc_tools.run import julia_environment, julia_command, runtime_paths

    runtime = runtime_paths(root)
    argv = julia_command(root, runtime, "-O0", str(Path(__file__).with_suffix(".jl")))
    with gzip.open(path, "xt") as output, subprocess.Popen(
            argv, cwd=root, env=julia_environment(runtime), text=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            return replay(proc, output)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    directory = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(directory / "python/src"))
    print(json.dumps(review(directory, args.output), indent=2))
