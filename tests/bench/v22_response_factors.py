"""Check exact observed outputs against native FinSet factors on shared tables."""
import argparse
from collections import defaultdict, Counter
import json
from pathlib import Path
import subprocess
import tempfile

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from tests.bench import v22_inverse_reads as inv
from tests.bench import v22_member_responses as member
from tests.bench import v22_response_bundles as bundles


def signature(events, a, b, dx, dy):
    # Group addresses only after retaining every (condition,answer) at each.
    rows = defaultdict(set)
    for r in events:
        before = r.before
        for bit in inv.indices(before.role(a)):
            y, x = divmod(bit, before.stride)
            u, v = x+dx, y+dy
            condition = (0 <= u < before.width and 0 <= v < before.height and
                         before.pixels[u+v*before.width] == b)
            rows[bit].add((int(condition), r.after.pixels[before.site(bit)-1]))
    return tuple(sorted({tuple(sorted(pairs)) for pairs in rows.values()}))


def measure(table):
    cell = [dict(s) for s in table]
    exact = all(len(c) == len(s) for c, s in zip(cell, table, strict=True))
    fixed = all(len({y for _, y in s}) == 1 for s in table)
    read = all(len({y for s in table for x, y in s if x == bit}) <= 1 for bit in range(2))
    count = member.Classes([(c.get(0, -1), c.get(1, -1)) for c in cell]).count if exact else -1
    return [int(fixed), int(read), int(exact), count]


def prove(tables, gap):
    with tempfile.TemporaryDirectory() as folder:
        code = Path(folder)/"verify.g"
        with code.open("w") as stream:
            print("Read("+json.dumps(str(Path(__file__).resolve().with_suffix(".g")))+");;", file=stream)
            for i, table in enumerate(tables):
                print(f"ResponseCheck({i},"+json.dumps(table)+");;", file=stream)
            print("QUIT_GAP(0);", file=stream)
        proof = subprocess.run([str(gap), "-A", "-q", "-b", "--quitonbreak", str(code)],
                               check=True, stdout=subprocess.PIPE, text=True)
    lines = proof.stdout.strip().splitlines()
    require(lines and lines[0].startswith("gap ") and len(lines) == len(tables)+1,
            "incomplete native factor record")
    for i, (row, table) in enumerate(zip(lines[1:], tables, strict=True)):
        require(list(map(int, row.split())) == [i, *measure(table)], "wrong native factor or class count")
    print(proof.stdout, end="")


def checks(item, result, totals):
    events = list(map(bundles.occurrence, item["rows"]))
    a, b = item["prior"], item["target"]
    old = {tuple(d) for d in result["old"]}
    eligible = {}
    attempts = set(old)
    if result["mode"] in ("read", "response", "unresolved"):
        active, _ = member.separate(events, a, b, Counter())
        if active is not None:
            feasible = set(inv.offset_list(active, events[-1].before))
            if feasible.isdisjoint(old):
                attempts.update(feasible)
        for d in sorted(attempts):
            trial = signature(events, a, b, *d)
            score = measure(trial)
            if score[2]:
                eligible[d] = score[3]
            totals["candidates"] += 1
            yield trial
        amount = min(eligible.values(), default=None)
        require(amount == result["classes"] and len(eligible) == result["admitted"] and
                {d for d, k in eligible.items() if k == amount} == set(map(tuple, result["best"])),
                "missing or nonminimal competitor")
    else:
        for d in sorted(old):
            totals["unchanged"] += 1
            yield signature(events, a, b, *d)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("lessons", "forecasts", "gap"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    pins = {p: file_digest(p) for p in (args.lessons, args.forecasts)}
    totals = Counter()
    tables = set()
    with args.lessons.open() as left, args.forecasts.open() as right:
        for item, row in zip(map(json.loads, left), map(json.loads, right), strict=True):
            require(row["id"] == item["id"] and row["lesson"] == item["lesson"] == digest(
                {k: v for k, v in item.items() if k != "lesson"}) and
                digest(row["result"]) == digest(bundles.composed(item, Counter())), "unverified record")
            tables.update(checks(item, row["result"], totals))
            totals["cases"] += 1
    require(tables and all(file_digest(p) == v for p, v in pins.items()), "missing or changed evidence")
    prove(sorted(tables), args.gap)
    print(dict(totals), len(tables), digest(sorted(tables)))


if __name__ == "__main__":
    main()
