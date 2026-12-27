"""Independent admission of a pure gain continuation, including unpaid requests."""
import json
from pathlib import Path
from statistics import median
import sys

if __name__ == "__main__":
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]),
                    str(Path(__file__).resolve().parents[1]/"python/src")]

from scripts.v22_operational import digest, require
from scripts.v22_publish_pairs import proof as parent_proof
from tests.bench.v22_extension_audit import ARMS, BASE, FOLDER, PACKAGE, ROOT, ROUNDS, SOURCES, STAGES, implementation, inputs


def derive(parent):
    # Re-evaluate the complete signed basis. Quantify over both possible
    # equalities of a candidate column. An invariant but nonzero summand
    # also blocks reuse of the *score*.
    raw, *costs = [list(map(int, line.split())) for line in parent.splitlines()]
    require(len(costs) == 3 and raw and raw[0] > 0, "missing pair computation")
    count, *body = raw[3*raw[0]+1:]
    require(count > 0 and len(body) == 2*count+16, "incorrect parent shape")
    terms = list(zip(body[:count], body[count:2*count], strict=True))
    values = [sum(c for c, m in terms if x & m == m) for x in range(8)]
    require(values == body[-16:-8], "wrong coefficient table")
    support = [i for i, v in enumerate(values, 1) if v]
    shared = [1+((i-1) & 1)+2*((i-1) >> 2) for i in support]
    blocked = sorted(set(shared))
    require(blocked in ([2], [3]), "no common key dependency")
    key = blocked[0]-1
    return [*raw, *sum(costs, []), key, 3-key, len(support), *support, *shared, len(blocked), *blocked]


def reference(text):
    tag, n, count, width, *rest = text.split()
    n, count, width = int(n), int(count), int(width)
    numeric = list(map(int, rest[:-n]))
    group, answers, origins = numeric[:n], numeric[n:2*n], numeric[2*n:2*n+count]
    data = numeric[2*n+count:]
    require(len(data) == n*width and set(origins) == set(range(1, width+1)), "uncovered column")
    columns = [tuple(data[k:k+n]) for k in range(0, n*width, n)]
    rows = list(zip(rest[-n:], group, answers, strict=True))
    require(len(set(rest[-n:])) == n and len(set(columns)) == width, "repeated event or column")
    # Direct enumeration uses neither the GAP projection nor the Julia
    # incremental index. Keep every original name even under equal images.
    conflicts = [(i, j) for i in range(n) for j in range(i)
                 if group[i] == group[j] and answers[i] != answers[j]]
    scores = [sum(col[i] != col[j] for i, j in conflicts) for col in columns]
    best = max(scores)
    winning = [i for i, col in enumerate(origins, 1) if scores[col-1] == best]
    return tag, rows, columns, conflicts, best, winning


def trace(batch, active, charges=None):
    slots = {}
    visits = suffix = 0
    out = []
    for i, (_, _, text) in enumerate(batch, 1):
        tag, rows, cols, conflicts, score, winners = reference(text)
        if tag not in slots:
            slots[tag] = (len(slots)+1, 0, [], [], None)
        slot, rev, old, columns, high = slots[tag]
        n = len(old)
        prefixes = [c[:n] for c in cols]
        # A projection can drop columns, but cannot duplicate a predecessor
        # or lose every previous winner. Test fresh pairs by enumeration.
        reusable = (active and 0 < n < len(rows) and rows[:n] == old and score == high
                    and all(x < n for x, _ in conflicts) and len(set(prefixes)) == len(prefixes)
                    and set(prefixes) <= set(columns))
        if active:
            visits += len(rows)-(n if 0 < n < len(rows) and rows[:n] == old else 0)
            if reusable:
                suffix += len(rows)-n
        if not reusable:
            rev += 1
            slots[tag] = (slot, rev, rows, cols, score)
        out.append([i, int(not reusable), slot, rev, len(slots[tag][2]), int(active), score, *winners])
    if charges is not None:
        charges.extend((visits, suffix))
    return out


def verify(data, blocks, mode):
    require(data.get("files") == implementation(ROOT), "untested producer")
    require(mode in ("trial", "installed", "withdrawn") and data.get("mode") == mode
            and data.get("source") == SOURCES and data.get("parent") == BASE
            and list(data["stages"]) == list(blocks) == list(STAGES), "unbound extension report")
    receipts = []
    for name, queries in blocks.items():
        item = data["stages"][name]
        require(set(item) == {"actions", "timings"} and all(set(v) == set(ARMS) for v in item.values()),
                "unpaired computation")
        n = len(queries)
        work, elapsed, native = [], [], []
        for arm in ARMS:
            active = mode != "withdrawn" and arm == "extension"
            charges = []
            expected = trace(queries, active, charges)
            actions = item["actions"][arm]
            require(actions == expected and all(type(x) is int for row in actions for x in row),
                    "different request, activation, source, score or alias")
            work.append(sum(row[1] for row in expected))
            names = sum(len(row)-7 for row in expected)
            times = item["timings"][arm]
            require(len(times) == ROUNDS+1, "missing timing trial")
            for row in times:
                require(len(row) == 22 and all(type(x) is int and x >= 0 for x in row)
                        and row[0:2] == [n, work[-1]] and row[2] >= row[4] > 0
                        and min(row[3], row[5], row[6]) > 0 and row[11] == names
                        and row[12] == 2*(row[7]+row[8]-row[15]+row[16]-row[17])
                        and row[19] == n-work[-1] and row[20:22] == charges,
                        "unmeasured or inconsistent work")
            elapsed.append(int(median(row[2] for row in times[1:])))
            native.append(int(median(row[4] for row in times[1:])))
        if mode != "withdrawn":
            require(work[1] < work[0] and elapsed[1] < elapsed[0] and native[1] < native[0],
                    "unverified extension benefit in "+name)
        else:
            require(work == [n, n], "extension used after withdrawal")
        receipts.append([n, *work, *elapsed, n-work[1], int(digest([BASE, data["files"], name, queries, item]), 16)])
    return receipts


def proof(folder=FOLDER):
    parent = parent_proof(folder.parent/"v22_pairs")
    require(parent == (ROOT/PACKAGE/"gap/pairs.proof").read_bytes(), "different published ancestor")
    report = json.loads((folder/"trial.json").read_bytes())
    receipts = verify(report, inputs(folder), "trial")
    return "".join(" ".join(map(str, row))+"\n" for row in [derive(parent), *receipts]).encode("ascii")


if __name__ == "__main__":
    sys.stdout.buffer.write(proof(Path(sys.argv[1])))
