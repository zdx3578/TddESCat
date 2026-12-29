"""第 46 篇固定档案。采集、匿名原生构造、保留时段的独立实收核对。"""
from collections import Counter, defaultdict
import gzip
from hashlib import sha1, sha256
from itertools import product
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.v21_action_category import ACTION_OPERATIONS  # noqa: E402
from tests.bench.v22_partition_audit import kernel, require  # noqa: E402

REVISION = "50cef03e7fe0daa6f7ccb7ed71ad5357ca828415"
ARCHIVE = Path("docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third")
OPS = [[1, 2, 2, 1], [2, 1, 0, 1, 1, 0], [3, 1, 1, 1, 0, 0, 0, 1]]


def archives():
    listing = subprocess.check_output(["git", "ls-tree", "-z", REVISION, "--", str(ARCHIVE)+"/"], cwd=ROOT)
    files = {}
    for row in listing.split(b"\0"):
        if not row:
            continue
        info, path = row.split(b"\t", 1)
        file = ROOT/path.decode()
        if not file.name.endswith(".jsonl.gz"):
            continue
        require(file.parent == ROOT/ARCHIVE, "unexpected archive member")
        data = file.read_bytes()
        require(sha1(b"blob %d\0" % len(data)+data).hexdigest() == info.split()[-1].decode(), "altered archive")
        files[file] = sha256(data).hexdigest()
    require(len(files) == len({p.name[:4] for p in files}) == 25, "wrong frozen population")
    return files


def actions(path):
    previous = None
    with gzip.open(path) as stream:
        for line in stream:
            item = json.loads(line)
            if item["kind"] not in ("reset", "dispatch"):
                continue
            receipt = json.loads(next(stream))
            require(receipt["kind"] == "receipt" and item["number"] == receipt["number"]
                    and item["time_ns"] < receipt["time_ns"], "crossed receipt")
            now = receipt["value"]
            if item["kind"] == "reset":
                yield None
            else:
                action = tuple(item["value"]["action"])
                echo = {"id": action[0], "data": dict(x=action[1], y=action[2]) if action[0] == 6 else {}}
                require(echo == now["action_input"] and action[0] in previous["available_actions"], "changed action")
                valid = (action[0] in range(1, 7) and not now["full_reset"]
                         and previous["state"] == now["state"] == "NOT_FINISHED"
                         and previous["levels_completed"] == now["levels_completed"])
                def frame(entry):
                    grid = entry["frame"][-1]
                    require(len(grid) == 64 and all(len(row) == 64 for row in grid), "wrong dimensions")
                    pixels = bytes(x for row in grid for x in row)
                    require(max(pixels) < 16, "out of palette")
                    return pixels
                yield action, frame(previous), frame(now), valid
            previous = now


def pixels(image):
    return np.frombuffer(image, dtype=np.uint8)


def first(mask):
    return (mask & -mask).bit_length()-1


class Prefix:
    """固定对照。按编辑史共享位置，冲突时只读首个可分端口。"""
    def __init__(self):
        self.history = []
        self.splits = {}
        self.actions = defaultdict(int)
        self.index = {}
        self.latest = {}
        self.groups = [{}]
        self.labels = np.zeros(4096, dtype=np.int32)

    def distinguish(self, left, right):
        if (left, right) not in self.splits:
            a, x = self.history[left]
            b, y = self.history[right]
            if a != b:
                key = -1
            elif x != y:
                key = int(np.flatnonzero(pixels(x) != pixels(y))[0])
                if key not in self.index:
                    postings = self.index[key] = defaultdict(int)
                    for i, (_, image) in enumerate(self.history):
                        postings[image[key]] |= 1 << i
            else:
                key = None
            self.splits[left, right] = key
        return self.splits[left, right]

    def forecast(self, action, image, *, trace=False):
        def predict(group):
            mask = (1 << len(self.history))-1
            while mask:
                left = first(mask)
                code, same = next((k, v) for k, v in group.items() if v & (1 << left))
                if not mask & ~same:
                    return code
                key = self.distinguish(left, first(mask & ~same))
                if key is None:
                    return 0
                mask &= self.actions.get(action, 0) if key < 0 else self.index[key].get(image[key], 0)
            return 0

        def apply(codes):
            source = pixels(image)
            return np.where((codes != 0) & (codes//16 == source), codes % 16, source)
        edits = np.array([predict(group) for group in self.groups], dtype=np.uint8)[self.labels]
        both = apply(edits), apply(self.latest[action]) if action in self.latest else pixels(image)
        return (*both, edits) if trace else both

    def settle(self, action, image, actual):
        before, after = pixels(image), pixels(actual)
        edit = np.where(before == after, 0, 16*before+after)
        flag = 1 << len(self.history)
        self.actions[action] |= flag
        for key, postings in self.index.items():
            postings[image[key]] |= flag
        self.history.append((action, image))
        self.latest[action] = edit
        keys, self.labels = np.unique(256*self.labels+edit, return_inverse=True)
        groups = []
        for key in keys.tolist():
            parent, code = divmod(key, 256)
            group = self.groups[parent].copy()
            group[code] = group.get(code, 0) | flag
            groups.append(group)
        self.groups = groups


def collect(files):
    observed, weights = {}, Counter()
    for path in files:
        model, step = Prefix(), 0
        for item in actions(path):
            if item is None:
                model = Prefix()
                continue
            action, before, actual, valid = item
            step += 1
            if not valid:
                model = Prefix()
            else:
                a, b = model.forecast(action, before)
                raw = 256*a.astype(int)+16*b+pixels(actual)
                keys, positions, counts = np.unique(raw, return_index=True, return_counts=True)
                for key, pos, count in zip(keys.tolist(), positions.tolist(), counts.tolist(), strict=True):
                    observed.setdefault(key, [path.name, step, pos])
                    weights[key] += count
                model.settle(action, before, actual)
            if step == 50:
                break
        require(step == 50, "truncated training")
    labels = []
    for k in observed:
        a, b, c = k//256, k//16 % 16, k % 16
        # Isolated label collection. No program or task ID goes to GAP.
        labels.append([a, b, c, int(a == c != b), int(b == c != a), int(a != c != b)])
    return labels, {k: [*v, weights[k]] for k, v in observed.items()}


def construct(talk, rows, operations, work=64, token=0):
    body = [[2, 3, 3, len(operations), token, work], [2, 16], [2, 2, 2], [1, 1, 1]]
    for op in operations:
        body.extend([[len(op)], op])
    answer = talk(ACTION_OPERATIONS.index("finite_terms")+1, len(rows), "finite_terms", [*body, *rows])
    version, token, n, seen, count, routes, cursor, attempts = answer[:8]
    require(version == 1 and 0 <= seen <= n and (token or seen), "invalid finite result")
    if token:
        require(len(answer) == 8 and (not seen or cursor < count), "partial publication")
        return dict(cursor=cursor, token=token)
    stream = iter(answer[8:])
    def matrix(height, width):
        return [[next(stream) for _ in range(width)] for _ in range(height)]
    program = dict(projection=matrix(len(rows), 1), domain=matrix(n, 3), nodes=matrix(count, 4),
                   aliases=matrix(routes, 4), roots=matrix(3, 4), seen=seen, attempts=attempts)
    require(cursor == count and next(stream, None) is None, "truncated native frontier")
    return program


def check(program, operations, rows):
    universe = np.array(list(product(range(16), repeat=3)), dtype=int)
    values, types = [None], [None]

    def evaluate(op, a, b, index):
        if op == 0:
            require(1 <= a <= 3 and not b, "false input")
            return 2, universe[:, a-1]
        require(1 <= op <= len(operations) and 0 < a < index, "missing operator or cyclic input")
        kind, x, y, result, *table = operations[op-1]
        require(types[a] == x and (0 < b < index and types[b] == y if y else b == 0), "bad operand type")
        if kind == 1:
            return result, (values[a] == values[b]).astype(int)
        key = values[a] if kind == 2 else values[a]*2+values[b]
        return result, np.asarray(table)[key]

    distinct = set()
    for i, (op, a, b, sort) in enumerate(program["nodes"], 1):
        typ, value = evaluate(op, a, b, i)
        key = typ, value.tobytes()
        require(typ == sort and key not in distinct, "wrong sort or duplicate semantic term")
        distinct.add(key)
        values.append(value)
        types.append(typ)
    require(types.count(1) == 32 and len(program["domain"]) == 5, "incomplete predicate algebra")
    for k, op, a, b in program["aliases"]:
        typ, value = evaluate(op, a, b, len(types))
        require(0 < k < len(types) and types[k] == typ and np.array_equal(values[k], value), "false alias")
    outputs = []
    for root, count, u, v in program["roots"]:
        require(0 < root < len(types) and types[root] == 1 and (count, u, v) == (1, 0, 0), "unproven root")
        outputs.append(values[root])
    table = np.stack(outputs, axis=1)
    for row, (code,) in zip(rows, program["projection"], strict=True):
        palette = list(dict.fromkeys(row[:3]))
        require(1 <= code <= 5 and program["domain"][code-1] == [palette.index(c) for c in row[:3]],
                "misplaced witness")
        require(table[row[0]*256+row[1]*16+row[2]].tolist() == row[3:], "wrong training factor")
    return table


def run(settings):
    files = archives()
    rows, witnesses = collect(files)
    require(len(rows) == 198 and sum(w[-1] for w in witnesses.values()) == 4784128, "training drift")
    with kernel(settings) as (talk, traffic):
        program = construct(talk, rows, OPS)
        table = check(program, OPS, rows)
        permuted = construct(talk, rows[::-1], OPS[::-1], work=2)
        require("token" in permuted, "missing cursor")
        other = construct(talk, rows[::-1], OPS[::-1], token=permuted["token"])
        require(np.array_equal(table, check(other, OPS[::-1], rows[::-1])), "order affected interpretation")
        for shape in range(1, 6):
            subset = [r for r, key in zip(rows, program["projection"], strict=True) if key != [shape]]
            partial = construct(talk, subset, OPS)
            require(partial["seen"] == 4 and all(root[1] == 2 for root in partial["roots"]), "uncovered fibre")
        conflict = rows[0].copy()
        conflict[-1] ^= 1
        bad = construct(talk, rows+[conflict], OPS)
        require(bad["roots"][-1] == [0, 0, 1, len(rows)+1], "silent corruption")
    fibres = table.reshape(256, 16, 3)
    needs = (fibres != fibres[:, :1]).any(axis=1)
    compare, audit = needs[:, :2].any(axis=1), needs[:, 2]
    require((compare.sum(), audit.sum()) == (240, 256), "over-pruned audit")
    games, total, fresh = {}, Counter(), set()
    controls, populations = Counter(), {}
    seen = np.zeros(4096, dtype=bool)
    seen[list(witnesses)] = True
    for path in files:
        issued = balance = direct = 0
        model, scores = Prefix(), Counter()
        fixed = Counter()
        credit = np.zeros(4096, dtype=np.int32)
        for item in actions(path):
            if item is None:
                model, balance, direct = Prefix(), 0, 0
                credit.fill(0)
                continue
            issued += 1
            action, before, actual, valid = item
            if not valid:
                model, balance, direct = Prefix(), 0, 0
                credit.fill(0)
                continue
            a, b, proposed = model.forecast(action, before, trace=True)
            # 第 39 篇对照覆盖全部可比动作。比较器仍只在第 50 步之后调用。
            # 每个旧组内的信用相等，分组时子组继承旧信用，按实际编辑码更新。
            prior = pixels(before)
            gated = np.where(credit > 0, a, prior)
            truth = pixels(actual)
            disagreement = a != b
            fixed.update(comparable=1, moving=int(not np.array_equal(prior, truth)), cells=len(truth),
                         source=int(np.count_nonzero(prior != truth)), plain=int(np.count_nonzero(a != truth)),
                         last=int(np.count_nonzero(b != truth)), gated=int(np.count_nonzero(gated != truth)),
                         questions=int(disagreement.sum()), favors_first=int(np.count_nonzero(disagreement & (a == truth))),
                         favors_last=int(np.count_nonzero(disagreement & (b == truth))))
            edits = np.where(prior == truth, 0, 16*prior+truth)
            credit += (proposed == edits).astype(np.int32) - (edits == 0)
            if issued > 50:
                prefix = a.astype(int)*16+b
                ask, inspect = compare[prefix], audit[prefix]
                chosen = a if balance > 0 else b
                require(np.array_equal(chosen, a if direct > 0 else b), "changed prefix selection")
                triples = prefix*16+truth
                fresh.update(triples[~seen[triples]].tolist())
                answers = table[prefix*16].copy()
                answers[ask, :2] = table[triples[ask], :2]
                answers[inspect, 2] = table[triples[inspect], 2]
                one, two = a != truth, b != truth
                expected = np.stack([~one & two, one & ~two, one & two], axis=1)
                require(np.array_equal(answers, expected), "wrong future judgment")
                balance += int(answers[:, 0].sum())-int(answers[:, 1].sum())
                direct += int(two.sum())-int(one.sum())
                require(direct == balance, "unearned decision credit")
                scores.update(steps=1, cells=len(truth), questions=int(ask.sum()), inspect=int(inspect.sum()),
                              blind=int(answers[~ask, 2].sum()), both=int(answers[:, 2].sum()),
                              different=int(not np.array_equal(chosen, b)), selected=int((chosen != truth).sum()),
                              first=int(one.sum()), second=int(two.sum()), fresh=int((~seen[triples]).sum()))
            model.settle(action, before, actual)
        require(issued == 300, "truncated holdout")
        fixed.update(issued=issued, incomparable=issued-fixed["comparable"])
        controls.update(fixed)
        populations[path.name] = fixed
        games[path.name] = scores
        total.update(scores)
    require(total == Counter(steps=5786, cells=23699456, questions=42248, inspect=23699456,
                             both=141831, blind=141744, different=991, first=148222, second=177601,
                             selected=148853, fresh=4559) and len(fresh) == 78, "holdout drift")
    require(controls == Counter(issued=7500, incomparable=546, comparable=6954, moving=5753, cells=6954*4096,
                                source=237899, plain=180102, last=213819, gated=188425, questions=48658,
                                favors_first=41128, favors_last=7411), "fixed-program control drift")
    return dict(fixed=dict(totals=controls, games=populations), source=REVISION, archives={p.name: h for p, h in files.items()}, training=witnesses,
                program=program, functions=32, operations=OPS, checks=total, games=games, fresh=sorted(fresh),
                traffic=traffic)


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), sort_keys=True))
