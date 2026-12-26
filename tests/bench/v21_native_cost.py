"""Stream a fixed set of authentic cover questions through the actual GAP worker."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from time import monotonic_ns

from scripts.v21_action_category import require, verify_category


def compare(native, julia):
    seen = set()
    conflicts = set()
    equalizers = set()
    active = 0
    totals = Counter()
    by_game = {}
    digest = sha256()
    versions = None
    with gzip.open(native) as a, gzip.open(julia) as b:
        for x, y in zip(a, b, strict=True):
            left, right = json.loads(x), json.loads(y)
            key = (left["game"], left["number"])
            require(key not in seen, "Repeated commitment")
            seen.add(key)
            proof = left["ticket"].pop("category")
            require(right["ticket"].pop("category") is None, "Comparison backend is not local")
            require(left == right, "Different prefix, command, forecast, or generated evidence")
            counts = verify_category(proof)
            active += bool(proof["covers"] or proof["equalizers"])
            for problem in proof["covers"]:
                conflicts.update((key[0], tuple(row[:-1])) for row in problem["rows"] if row[-1] == 3)
            equalizers.update(tuple(map(tuple, row["basis"])) for row in proof["equalizers"])
            if versions is None:
                versions = proof["versions"]
            require(versions == proof["versions"], "Changed native backend")
            counts.update(checked=1)
            totals.update(counts)
            by_game.setdefault(key[0], Counter()).update(counts)
            digest.update(json.dumps(left, sort_keys=True, separators=(",", ":")).encode() + b"\n")
    require(seen, "Empty matrix")
    return dict(versions=versions, paired=digest.hexdigest(), totals=totals, by_game=by_game,
                active=active, distinct_mixed_rows=len(conflicts), distinct_bases=len(equalizers))


def measure(matrix, gap, roots, program, output):
    sizes = []
    questions = []
    with gzip.open(matrix) as rows:
        for raw in rows:
            item = json.loads(raw)
            proof = item["ticket"]["category"]
            verify_category(proof)
            for case in proof["covers"]:
                data = ["2 " + str(len(case["rows"]))]
                data.extend(" ".join(map(str, r)) for r in case["rows"])
                answer = (case["mask"], case["unresolved"], case["classes"], case["diagrams"])
                questions.append(("\n".join(data)+"\n", answer, len(case["rows"])))
    cmd = [gap, "-l", roots, "-b", "-q", "-r", "-A", "--quitonbreak", "--alwaystrace", program]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as worker:
        versions = worker.stdout.readline().split()
        require(versions[0] == "ready", "CAP not ready")
        for line, target, n in questions:
            start = monotonic_ns()
            worker.stdin.write(line)
            worker.stdin.flush()
            result = worker.stdout.readline().split()
            elapsed = monotonic_ns()-start
            require(len(result) == 5 and result[0] == "cover" and tuple(map(int, result[1:])) == target,
                    "cover differs from validated CAP projection")
            sizes.append([n, int(result[-1]), elapsed])
        worker.stdin.write("0 0\n")
        worker.stdin.close()
        totals = worker.stdout.readline().split()
        require(totals and totals[0] == "finished" and len(totals) in (1, 3)
                and not worker.wait(), "unfinished CAP")
        blocks = [int(x) for x in totals[1:]]
    print(len(sizes), sum(s[2] for s in sizes)/1e9, max(sizes, key=lambda q: q[-1]))
    with output.open("x") as stream:
        json.dump(dict(versions=versions[1:], work=sizes, quotient_counts=blocks), stream)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    modes = p.add_subparsers(dest="mode", required=True)
    costs = modes.add_parser("measure")
    for f in ("matrix", "gap", "roots", "program", "output"):
        costs.add_argument(f, type=str if f == "roots" else Path)
    paired = modes.add_parser("compare")
    paired.add_argument("native", type=Path)
    paired.add_argument("julia", type=Path)
    args = p.parse_args()
    if args.mode == "compare":
        print(json.dumps(compare(args.native, args.julia), sort_keys=True))
    else:
        measure(args.matrix, args.gap, args.roots, args.program, args.output)
