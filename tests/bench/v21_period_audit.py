"""Recompute a finite clock from readings alone, then open the issued claim."""
import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
import subprocess
import time


def require(value, message):
    if not value:
        raise ValueError(message)


def position(extent, ticks, phase):
    value, residue = divmod(phase*extent, ticks)
    return value + (residue*2 >= ticks)


def period_domain(extent, rows, sparse):
    return 2 * extent * next(i for i, v in enumerate(rows, 1) if v) if sparse else extent


def choices(extent, phase, q, rows, sparse=False):
    require(0 < len(rows) and 0 <= phase <= len(rows) and min(rows) >= int(not sparse)
            and 0 < sum(rows) <= extent and 0 <= q <= extent, "invalid clock readings")
    end = sum(rows)
    current = [d for d in range(len(rows), period_domain(extent, rows, sparse)+1) if position(extent, d, len(rows)) == end
               and position(extent, d, phase) == q]
    durations = [d for d in current if all(position(extent, d, k+1)-position(extent, d, k) == v
                                            for k, v in enumerate(rows))]
    changes = sorted({position(extent, d, phase+1)-q for d in durations})
    return len(current), durations, changes


def parse(line):
    head, sep, rest = line.partition(" next")
    require(sep and head.startswith("period "), "native protocol")
    remain, size, *durations = map(int, head.split()[1:])
    require(len(durations) == size, "missing duration")
    return remain, durations, list(map(int, rest.split()))


def cases(source):
    problems = {}
    issued = []
    counts = Counter()
    with gzip.open(source, "rt") as inp:
        for line in inp:
            record = json.loads(line)
            counts["tickets"] += 1
            ticket = record["ticket"]
            for sweep in ticket["generation"]["programs"]["sweeps"]:
                mode = sweep["mode"]
                if mode not in ("endpoint", "interval"):
                    continue
                sparse = mode == "interval"
                proof = sweep[mode]
                steps = tuple(proof["advances"])
                require(set(proof["sources"]) <= set(ticket["reads"])
                        and len(set(proof["sources"])) == len(steps), "unbound clock")
                stride = sweep["stride"]
                width, q, delta = sweep["axis"][4], sweep["q"], sweep["delta"]
                require(stride > 0 and not any(x % stride for x in (width, q, delta)), "inexact clock")
                span = width // stride
                key = (span, proof["phase"], q//stride, steps, sparse)
                problems.setdefault(key, len(problems))
                bounds = (proof["lo"], proof["hi"]) if sparse else (proof["ticks"],)*2
                issued.append((key, bounds, delta//stride))
                counts[mode] += 1
                # Withhold the next read in every shorter prefix to test
                # whether an ambiguous period already forces an answer.
                for k in range(1, len(steps)):
                    # Before the first advance there is no finite upper bound.
                    if not any(steps[:k]):
                        continue
                    sub = (span, k, sum(steps[:k]), steps[:k], sparse)
                    problems.setdefault(sub, len(problems))
    counts["issued"] = len(issued)
    require(issued, "no finite clocks")
    return problems, issued, counts


def audit(source, target, gap, roots):
    problems, issued, counts = cases(source)
    stream = "".join(("interval " if sparse else "") + " ".join(map(str, (m, p, q, *x)))+"\n"
                     for m, p, q, x, sparse in problems)
    program = Path(__file__).with_name("v21_cap_periods.g")
    args = [str(gap), "-l", roots, "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace", str(program)]
    started = time.monotonic_ns()
    raw = subprocess.run(args, input=stream, text=True, check=True, capture_output=True)
    elapsed = time.monotonic_ns() - started
    require(not raw.stderr, raw.stderr)
    version, *lines = raw.stdout.splitlines()
    require(version.startswith("native "), "missing native version")
    results = {}
    for key, line in zip(problems, lines, strict=True):
        result = parse(line)
        require(result == choices(*key), "native mismatch")
        results[key] = result
        counts["problems"] += 1
        counts["duration_domain"] += period_domain(key[0], key[3], key[4])
        counts["after_pullback"] += result[0]
        counts["duration_fits"] += len(result[1])
        counts["unique_move_multiple_periods"] += len(result[1]) > 1 and len(result[2]) == 1
    prior = {}
    for key, (lo, hi), change in issued:
        require(0 < lo <= hi and results[key][1:] == (list(range(lo, hi+1)), [change]), "contradicted issue")
        counts["issued_multiple_periods"] += lo < hi
        span, _, _, steps, sparse = key
        for k in range(1, len(steps)):
            if not any(steps[:k]):
                continue
            sub = (span, k, sum(steps[:k]), steps[:k], sparse)
            prior.setdefault(sub, set()).add(steps[k])
    for key, values in prior.items():
        require(values <= set(results[key][2]), "impossible withheld reading")
        counts["earlier_prefixes"] += 1
        counts["forced_earlier"] += len(results[key][2]) == 1
    summary = dict(native=version, wall_ns=elapsed, counts=dict(counts),
                   matrix=hashlib.sha256(source.read_bytes()).hexdigest(),
                   code={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (program, Path(__file__))})
    target.mkdir()
    for name, text in (("input.txt", stream), ("output.txt", raw.stdout),
                       ("report.json", json.dumps(summary, sort_keys=True, indent=2)+"\n")):
        (target/name).write_text(text)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("gap", type=Path)
    parser.add_argument("roots")
    args = parser.parse_args()
    print(audit(args.source, args.target, args.gap, args.roots)["counts"])
