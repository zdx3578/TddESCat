"""Recompute the sparse GAP relation from raw frames and a dense independent implementation."""
import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
from itertools import chain
import json
from pathlib import Path
import random
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from v22_partition_audit import ROOT, canonical, kernel, require

EXPERIMENT = ROOT/"docs/changelog/2026-12-26-V21共同程序与参照系/多维偏序递归商算子实发/evidence"


def reference(matrix, rows, cols, edges):
    def profiles(table, roles):
        return canonical((role, tuple(word), 0 if any(x > 0 for x in word) else i+1)
                         for i, (role, word) in enumerate(zip(roles, table, strict=True)))
    n, m = len(rows), len(cols)
    left = profiles(matrix, rows)
    right = profiles(zip(*matrix, strict=True), cols)
    adjacency = defaultdict(list)
    for a, b, role in edges:
        adjacency[a].append((role, b))
        adjacency[b].append((-role, a))
    for _ in range(n+m):
        def points(i):
            return tuple(sorted((role, left[j-1] if j > 0 else -right[-j-1]) for role, j in adjacency[i]))
        a = canonical((k, points(i+1)) for i, k in enumerate(left))
        b = canonical((k, points(-i-1)) for i, k in enumerate(right))
        if (a, b) == (left, right):
            return a, b
        left, right = a, b
    raise ValueError("unbounded response refinement")


def examine(talk, matrix, default, row_roles=None, col_roles=None, premises=None, edges=()):
    n, m = len(matrix), len(matrix[0])
    rows = row_roles or [1]*n
    cols = col_roles or [1]*m
    pre = premises or list(range(1, m+1))
    changed = [(i+1, j+1, x) for i, row in enumerate(matrix)
               for j, x in enumerate(row) if x != default]
    body = [[m, default, len(changed), len(edges)], rows, cols, pre]
    for parts in (changed, edges):
        if parts:
            body.append(list(chain.from_iterable(parts)))
    data = talk(11, n, "incidence", body)
    l, r, rounds, visits, known, missing, hidden, mixed, splits, blocks, disputes = data[:11]
    left = tuple(data[11:11+n])
    right = tuple(data[11+n:11+n+m])
    require((left, right) == reference(matrix, rows, cols, edges), "incorrect member/command fibres")
    require(max(left) == l and max(right) == r and splits == l+r-len(set(rows))-len(set(cols)),
            "missing separation witness")
    require((not edges and rounds == visits == 0) or (edges and 1 <= rounds <= n+m), "closure bound")
    flat = list(chain.from_iterable(matrix))
    require((known, missing, hidden, mixed) == (sum(x > 0 for x in flat), flat.count(0),
                                                flat.count(-1), flat.count(-2)), "lost mask")
    offset = 11+n+m
    for _ in range(splits):
        side, kind, a, b, k = data[offset:offset+5]
        offset += 5
        projection = left if side == 1 else right
        require(side in (1, -1) and projection[a-1] != projection[b-1], "missing split")
        if kind in (1, 2):
            table = matrix if side == 1 else list(zip(*matrix, strict=True))
            old, new = table[a-1][k-1], table[b-1][k-1]
            require(k > 0 and old != new and (kind == 1) == (min(old, new) > 0), "wrong separation")
        else:
            require((kind == 3 and k == 0) or (kind == 4 and 1 <= k <= rounds), "unknown split")
    rectangles = {}
    for _ in range(blocks):
        a, b, x, area = data[offset:offset+4]
        offset += 4
        require(1 <= a <= l and 1 <= b <= r and area == left.count(a)*right.count(b)
                and x != default and (a, b) not in rectangles, "non-rectangular proof")
        rectangles[a, b] = x
    restored = [[rectangles.get((i, j), default) for j in right] for i in left]
    require(restored == matrix, "original bindings lost")
    seen = set()
    for _ in range(disputes):
        i, j, k = (v-1 for v in data[offset:offset+3])
        offset += 3
        require(pre[j] == pre[k] and matrix[i][j] != matrix[i][k] and min(matrix[i][j], matrix[i][k]) > 0,
                "unwitnessed conflict")
        seen.add((i, pre[j]))
    want = {(i, g) for i, row in enumerate(matrix) for g in set(pre)
            if len({x for x, v in zip(row, pre, strict=True) if x > 0 and v == g}) > 1}
    require(offset == len(data) and seen == want and len(want) == disputes, "missing or redundant conflict")
    return left, right, dict(known=known, missing=missing, hidden=hidden, mixed=mixed,
                             witnesses=splits, conflicts=disputes, rounds=rounds, visits=visits)


def stress(talk):
    rng = random.Random(220103)
    population = 0
    max_rounds = 0
    # A chain forces a succession of new neighbour tests. Domain and
    # orientation matter even if all effects agree.
    for m in (2, 5, 11):
        edges = [(i, -i, 1) for i in range(1, m+1)] + [(-i, i+1, 2) for i in range(1, m)]
        a, b, stats = examine(talk, [[1]*m for _ in range(m)], 1, edges=edges)
        require(max(a) == max(b) == m, "undistinguished endpoints")
        max_rounds = max(max_rounds, stats["rounds"])
    require(max_rounds > 2, "alternation did not propagate")
    for _ in range(240):
        n, m = rng.randint(1, 8), rng.randint(1, 7)
        domain = [*range(1, n+1), *range(-m, 0)]
        edges = [(rng.choice(domain), rng.choice(domain), rng.randint(1, 3)) for _ in range(rng.randint(0, 9))]
        default = rng.choice([0, -1, 1])
        def labels(size):
            return [rng.randint(1, 2) for _ in range(size)]
        matrix = [[rng.choice([-2, -1, 0, 1, 2, 3] + [default]*7) for _ in range(m)] for _ in range(n)]
        examine(talk, matrix, default, labels(n), labels(m), labels(m), edges)
        population += n*m
    return dict(diagrams=243, random_cells=population, longest_chain_rounds=max_rounds)


def digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                             allow_nan=False).encode()).hexdigest()


def records(path, checksum):
    require(sha256(path.read_bytes()).hexdigest() == checksum, "archive mismatch")
    with gzip.open(path) as stream:
        yield from map(json.loads, stream)


def observations():
    archived = EXPERIMENT/"closure-final"
    original = EXPERIMENT/"final"
    setup = json.loads((archived/"summary.json").read_bytes())
    data = (original/"summary.json").read_bytes()
    require(setup["source"] == sha256(data).hexdigest(), "unbound branch")
    for sample in setup["observations"]:
        game = sample["game"]
        stream = records(original/"public"/(game+".jsonl.gz"), json.loads(data)["captures"][game])
        prefix = []
        for issue in stream:
            receipt, settlement = next(stream), next(stream)
            require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement", "missing settlement")
            if issue["kind"] == "dispatch" and issue["number"] == sample["step"]:
                break
            command = [0, -1, -1] if issue["kind"] == "reset" else issue["value"]["action"]
            before = receipt["value"]
            prefix.append((command, digest(before)))
        grid = before["frame"][-1]
        dx, dy = sample["offset"]
        require(any(p["offset"] == [dx, dy] and p["reading"] == sample["reading"]
                    for p in issue["value"]["decision"]["distinctions"]), "unbound reading")
        # Only use the recorded pre-action read. Neither a response nor
        # the grouping in the archive selects the points to be tested.
        members = sorted((x-dx, y-dy) for y, row in enumerate(grid) for x, byte in enumerate(row)
                         if byte == sample["reading"] and 0 <= x-dx < len(row) and 0 <= y-dy < len(grid))
        branches = records(archived/sample["archive"], sample["sha256"])
        trials = []
        for trial in sample["evidence"]:
            x, y = trial["site"]
            name = f"click-{x}-{y}"
            for i, (command, checksum) in enumerate(prefix):
                entry = next(branches)["value"]
                require(entry["equal"] and (entry["arm"], entry["index"], entry["command"], entry["receipt_sha256"])
                        == (name, i, command, checksum), "changed prefix")
            request, result = next(branches), next(branches)
            event = result["value"]["value"]
            require(request["value"] == dict(arm=name, command=[6, x, y]) and result["value"]["arm"] == name
                    and digest(event) == trial["receipt_sha256"]
                    and event["action_input"] == dict(id=6, data=dict(x=x, y=y)) and not event["full_reset"]
                    and event["levels_completed"] == before["levels_completed"], "invalid arm")
            trials.append(((x, y), event["frame"]))
        require(next(branches, None) is None, "extra receipts")
        yield members, grid, trials


def nearest(binding, point):
    delta = [(point[0]-x, point[1]-y) for x, y in binding]
    cost = min(abs(x)+abs(y) for x, y in delta)
    return tuple(sorted((x, y) for x, y in delta if abs(x)+abs(y) == cost))


def public(talk, fixture):
    summary = []
    library = defaultdict(set)
    frozen = []
    changes = holds = windows = restorations = 0
    for members, grid, trials in observations():
        active = [group for group in frozen if set(group) <= set(members)]
        if frozen:
            require(len(active) == 1, "ambiguous pre-action binding")
        if fixture:
            print(len(members), len(trials), len(grid), len(grid[0]), file=fixture)
            print(*chain.from_iterable(members), file=fixture)
            print(*chain.from_iterable(grid), file=fixture)
        matrix = [[] for _ in members]
        for command, frames in trials:
            before = grid
            changed = set()
            if fixture:
                print(*command, len(frames), file=fixture)
            for current in frames:
                a, b = [list(chain.from_iterable(frame)) for frame in (before, current)]
                actual = talk(12, len(a), "rebuild", [a, b])
                require(actual == [i+1 for i, (x, y) in enumerate(zip(a, b, strict=True)) if x != y],
                        "invalid public frame equalizer")
                changed.update(actual)
                before = current
                windows += 1
                if fixture:
                    print(*b, file=fixture)
            restorations += sum(grid[(k-1)//len(grid[0])][(k-1) % len(grid[0])] == b[k-1] for k in changed)
            for row, (x, y) in zip(matrix, members, strict=True):
                old, new = grid[y][x], before[y][x]
                row.append(1 if old == new else 2+old*256+new)
        left, right, baseline = examine(talk, matrix, 1)
        for j in range(len(trials)):
            masked = [row[:j]+[0]+row[j+1:] for row in matrix]
            _, _, stats = examine(talk, masked, 1)
            require(stats["missing"] == len(members) and stats["known"] == baseline["known"]-len(members),
                    "untested receipt turned into hold")
            require(examine(talk, matrix, 1) == (left, right, baseline), "irreversible withdrawal")
        groups = [tuple(p for p, k in zip(members, left, strict=True) if k == g) for g in sorted(set(left))]
        if not frozen:
            frozen = groups
            require(list(map(len, frozen)) == [3, 3] and max(right) == 3, "wrong observed objects")
            active = groups
        for group in active:
            for j, (point, _) in enumerate(trials):
                reading = nearest(group, point)
                answer, = {matrix[members.index(site)][j] for site in group}
                if not summary:
                    library[reading].add(answer)
                else:
                    require(library.get(reading) == {answer}, "incorrect held-out action")
                    changes += answer != 1
                    holds += answer == 1
        summary.append(dict(members=groups, effects=max(right), hidden_once=len(trials), **baseline))
    require((changes, holds) == (9, 2), "missing changing or holding interventions")
    return dict(samples=summary, changes=changes, holds=holds, ordered_frames=windows, restored_sites=restorations)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    parser.add_argument("--fixture", type=Path)
    args = parser.parse_args()
    with kernel(args.settings) as (ask, metrics):
        test = stress(ask)
        if args.fixture:
            with args.fixture.open("w") as file:
                real = public(ask, file)
        else:
            real = public(ask, None)
    print(json.dumps(dict(test=test, historical=real, transport=metrics), indent=2))
