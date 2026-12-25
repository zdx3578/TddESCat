"""Independently solve the duration from clock readings and test the preceding prefixes."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import time

from scripts.v21_common_actions import require


def choices(extent, phase, q, charge, log):
    last = max(k for k, _ in log)
    latest = next(v for k, v in log if k == last)
    domain = range(max(phase+1, last), extent*min(k for k, v in log if v)+1)
    frontier = [d for d in domain if extent*last//d == latest and extent*phase//d == q]
    possible = [d for d in frontier if all(extent*k//d == v for k, v in log)]
    outputs = sorted({extent*(phase+charge)//d-q for d in possible})
    return len(domain), len(frontier), possible, outputs


def parse(line):
    head, sep, tail = line.partition(" next")
    require(sep and head.startswith("meter "), "unexpected native phase response")
    domain, remaining, n, *possible = map(int, head.split()[1:])
    require(n == len(possible), "missing durations")
    return domain, remaining, possible, list(map(int, tail.split()))


def questions(source):
    problems = {}
    issued = []
    withheld = {}
    counts = Counter()
    with gzip.open(source, "rt") as file:
        for line in file:
            row = json.loads(line)
            counts["tickets"] += 1
            ticket = row["ticket"]
            sweeps = ticket["generation"]["programs"]["sweeps"]
            if not any("quantized" in s or s["mode"] == "quantized" for s in sweeps):
                continue
            first = sweeps[0]
            proof = first["quantized"]
            unit = first["stride"]
            extent = first["axis"][4]//unit
            samples = proof["samples"]
            require(ticket["version"] >= 39 and len(sweeps) >= 2
                    and all(s["mode"] == "quantized" and s["delta"] == first["delta"] for s in sweeps)
                    and len(samples) == len(proof["sources"]) == len(set(proof["sources"]))
                    and set(proof["sources"]) <= set(ticket["reads"])
                    and first["axis"][4] % unit == first["q"] % unit == first["delta"] % unit == 0,
                    "invalid quantized source")
            log = tuple(sorted({(k, v) for *_, k, v in samples}))
            phase = samples[-1][-2]
            use = int(not proof["gated"] or row["command"][1] < 0 or proof["external"] or proof.get("trigger") is not None)
            key = extent, phase, first["q"]//unit, use, log
            issued.append((key, proof["duration"], first["delta"]//unit))
            counts["samples"] += len(samples)
            counts["distinct_readings_per_issue"] += len(log)
            counts["lag"] += proof["lag"]
            counts["gated"] += proof["gated"]
            counts["paused"] += not use
            counts["resynchronized"] += any(b[-2] > a[-2]+1 and not b[0] for a, b in zip(samples, samples[1:]))
            problems.setdefault(key, None)
            # Hold out the next actual advance. Use only earlier receipts
            # from this ticket, including each episode's own phase origin.
            if len(samples) > 1 and not samples[-1][0]:
                k, v = samples[-2][-2:]
                advance = phase-k
                if advance in (0, 1) and any(item[-1] for item in samples[:-1]):
                    prefix = tuple(sorted({(i, j) for *_, i, j in samples[:-1]}))
                    earlier = extent, k, v, advance, prefix
                    problems.setdefault(earlier, None)
                    withheld.setdefault(earlier, set()).add(samples[-1][-1]-v)
    require(issued, "no clock issues")
    return problems, issued, withheld, counts


def audit(source, target, gap, roots):
    problems, issued, withheld, counts = questions(source)
    payload = "".join(" ".join(map(str, (extent, k, q, use, *(x for p in log for x in p))))+"\n"
                      for extent, k, q, use, log in problems)
    args = [str(gap), "-l", roots, "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace",
            str(Path(__file__).with_name("v21_cap_meter.g"))]
    start = time.monotonic_ns()
    run = subprocess.run(args, text=True, input=payload, check=True, capture_output=True)
    elapsed = time.monotonic_ns()-start
    require(not run.stderr, run.stderr)
    native, *lines = run.stdout.splitlines()
    require(native.startswith("native "), "missing native version")
    for key, line in zip(problems, lines, strict=True):
        answer = parse(line)
        require(answer == choices(*key), "native and Python duration sets disagree")
        problems[key] = answer
        counts["duration_domain"] += answer[0]
        counts["after_pullback"] += answer[1]
        counts["after_equalizer"] += len(answer[2])
    for key, duration, next_reading in issued:
        require(problems[key][2:] == ([duration], [next_reading]), "unsupported clock commitment")
    for key, actual in withheld.items():
        require(actual <= set(problems[key][3]), "prior image misses observed change")
        counts["earlier_forced"] += len(problems[key][3]) == 1
    counts.update(questions=len(problems), issued=len(issued), earlier_prefixes=len(withheld))
    report = dict(native=native, counts=dict(counts), source=sha256(source.read_bytes()).hexdigest(),
                  requests=sha256(payload.encode()).hexdigest(), answers=sha256(run.stdout.encode()).hexdigest())
    target.write_text(json.dumps(report, sort_keys=True, indent=2)+"\n")
    print(json.dumps(dict(wall_ns=elapsed, **report), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("source", "target", "gap"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("roots")
    options = parser.parse_args()
    audit(options.source, options.target, options.gap, options.roots)
