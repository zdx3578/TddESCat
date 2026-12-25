"""Check member hand-offs and first return times on sealed forecasts using native CAP."""
import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

from scripts.v21_common_actions import require
from tests.bench.v21_ordered_audit import digest, parse_net, parse_order


def trajectories(net, windows):
    final = {(x, y): (a, b) for x, y, a, b in net}
    coords = defaultdict(list)
    for k, paths in enumerate(windows, 1):
        for x, y, a, b in paths:
            coords[x, y].append((k, a, b))
    require(final.keys() <= coords.keys(), "missing final member")
    for p, edits in coords.items():
        source = edits[0][1]
        initial, last = final.get(p, (source, source))
        phases = tuple(k for k, _, _ in edits)
        require(list(phases) == sorted(set(phases)), "two writes at a member in one phase")
        key = (initial, last, *(v for _, a, b in edits for v in (a, b)))
        yield key, phases


def expected(key):
    old, final = key[:2]
    left = (old, *key[3::2])
    right = (*key[2::2], final)
    bad = [i for i, (a, b) in enumerate(zip(left, right, strict=True), 1) if a != b]
    first = next((i for i, v in enumerate(left[1:], 1) if v == old), 0)
    return len(left) - len(bad), first, *bad


def altered(key):
    # Break only the link into the last edit. All final values stay put.
    return (*key[:-2], (key[-2]+1) % 256, key[-1])


def prepare(root):
    tasks = Counter()
    samples = {}
    per_batch = {}
    for name in ("first", "second", "third", "joint"):
        counts = Counter()
        d = root / name
        record = json.loads((d / "manifest.json").read_bytes())
        require(digest(d / "ordered.tsv") == record["phases"]["ordered.tsv"] and
                digest(d / "frozen.tsv") == record["frozen"], "ordered input changed")
        with (d / "ordered.tsv").open() as orders, (d / "frozen.tsv").open() as predictions:
            for q, p in zip(csv.DictReader(orders, delimiter="\t"),
                            csv.DictReader(predictions, delimiter="\t"), strict=True):
                require((q["capture"], q["step"]) == (p["capture"], p["step"]), "crossed commitments")
                issued = parse_order(q)
                if not issued["windows"]:
                    counts["abstained"] += 1
                    continue
                counts["issued"] += 1
                for key, phases in trajectories(parse_net(p["generated"]), issued["windows"]):
                    tasks[key] += 1
                    counts["members"] += 1
                    counts["joins"] += len(phases) + 1
                    for i, v in enumerate(key[3::2]):
                        if v == key[0]:
                            counts["returns"] += 1
                            counts["first_return_phase_sum"] += phases[i]
                            break
                    if key not in samples:
                        samples[key] = (q["capture"], q["step"], phases)
        per_batch[name] = dict(counts, frozen=record["frozen"], ordered=record["phases"]["ordered.tsv"])
    return tasks, samples, per_batch


def solve(keys, gap, roots):
    payload = "".join(" ".join(map(str, key))+"\n" for key in keys)
    driver = Path(__file__).with_name("v21_cap_order.g")
    started = time.monotonic_ns()
    run = subprocess.run([str(gap), "-l", roots, "-b", "-q", "-r", "-A", "--quitonbreak",
                          "--alwaystrace", str(driver)], input=payload, text=True, capture_output=True, check=True)
    elapsed = time.monotonic_ns()-started
    require(not run.stderr, run.stderr)
    native, *lines = run.stdout.splitlines()
    require(native.startswith("native "), "no native ordered response")
    for key, reply in zip(keys, lines, strict=True):
        label, *parts = reply.split()
        require(label == "order" and tuple(map(int, parts)) == expected(key), "incorrect native order witness")
    return dict(native=native, driver=digest(driver), requests=sha256(payload.encode()).hexdigest(),
                answers=sha256(run.stdout.encode()).hexdigest()), elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "target", "gap"):
        parser.add_argument(field, type=Path)
    parser.add_argument("roots")
    args = parser.parse_args()
    started = time.monotonic_ns()
    tasks, samples, batches = prepare(args.root)
    positive = sorted(tasks)
    probes = [altered(k) for k in positive]
    require(positive and all(len(expected(k)) == 2 for k in positive), "inconsistent change program")
    require(all(expected(k)[2:] == (len(k)//2-1,) for k in probes), "bad negative probe")
    result, elapsed = solve(positive + probes, args.gap, args.roots)
    sample = next(k for k in positive if len(k) > 4 and expected(k)[1])
    result.update(batches=batches, members=sum(tasks.values()), signatures=len(tasks), probes=len(probes),
                  witness=dict(key=sample, sample=samples[sample], count=tasks[sample],
                               accepted=expected(sample), altered=altered(sample), refused=expected(altered(sample))))
    args.target.write_text(json.dumps(result, sort_keys=True, indent=2)+"\n")
    print(json.dumps(dict(native_ns=elapsed, total_ns=time.monotonic_ns()-started, **result), sort_keys=True))


if __name__ == "__main__":
    main()
