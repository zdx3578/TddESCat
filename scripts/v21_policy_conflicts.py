"""Re-solve every examined information cell from the original finite public projection."""

from collections import defaultdict
from functools import cache


def minimal_cores(inspect, states, limit=128):
    pending, seen, answers, cores = [tuple(sorted(states))], set(), {}, []

    def finish(status):
        return dict(status=status, cores=cores, examined=len(answers))

    def visit(cell):
        if cell not in answers:
            if len(answers) >= limit:
                return "work_limit"
            answers[cell] = inspect(cell)
        return answers[cell]

    while pending:
        cell = pending.pop()
        if not cell or cell in seen:
            continue
        if len(seen) >= limit:
            return finish("work_limit")
        seen.add(cell)
        core = next((c for c in cores if set(c).issubset(cell)), None)
        if core is None:
            status = visit(cell)
            if status == "solved":
                continue
            if status != "conflict":
                return finish(status)
            core = cell
            for dropped in cell:
                if len(core) == 1:
                    break
                remainder = tuple(s for s in core if s != dropped)
                status = visit(remainder)
                if status == "conflict":
                    core = remainder
                elif status != "solved":
                    return finish(status)
            cores.append(list(core))
        pending.extend(tuple(s for s in cell if s != dropped) for dropped in core)
    return finish("closed")


def conflict_reader(proof):
    from tests.bench.check_real_public import projection_guarantees
    wire = {k: v for k, v in proof.items() if k != "projected_inputs"}

    @cache
    def inspect(cell):
        _, ranks, missing, stopped = projection_guarantees(dict(wire, belief=list(cell), max_work=4096))
        return ("solved" if frozenset(cell) in ranks else "work_limit" if stopped else
                "open" if missing else "conflict")

    @cache
    def read(cell):
        return minimal_cores(inspect, cell)
    return read


def successor_conflicts(roots, action, branches, successor, read):
    old = read(tuple(sorted(roots)))
    source = defaultdict(set)
    for state in roots:
        outcomes, _ = successor([state], action)
        for group in outcomes.values():
            for target in group:
                source[target].add(state)

    def recheck(states):
        family = read(tuple(sorted(states)))
        rows = []
        for core in family["cores"]:
            parents = set().union(*(source[s] for s in core))
            inherited = [i for i, c in enumerate(old["cores"], 1) if parents.issuperset(c)]
            added = False if inherited else True if old["status"] == "closed" else None
            rows.append(dict(core=core, parents=sorted(parents), inherited=inherited, added=added))
        return dict(status=family["status"], examined=family["examined"], rows=rows)

    visible = [dict(label=b["label"], **recheck(b["successors"])) for b in branches]
    unread = recheck(source)
    cells = [*visible, unread]
    return dict(version=1, old=old, visible=visible, unread=unread,
                open=any(row["status"] != "closed" for row in [old, *cells]),
                added=max(sum(r["added"] is True for r in b["rows"]) for b in cells),
                remaining=max(len(b["rows"]) for b in cells),
                lost=any(len(r["core"]) == 1 for b in cells for r in b["rows"]))


def control_pair_separation(old, roots, branches):
    pairs = [p for p in old["cores"] if len(p) == 2]
    retained = [[i for i, (a, b) in enumerate(pairs, 1)
                 if a in branch["survivors"] and b in branch["survivors"]] for branch in branches]
    closed = old["status"] == "closed"
    n = len(roots)
    upper = len(pairs) if closed else n*(n-1)//2
    return dict(closed=closed, pairs=pairs, retained=retained, upper=upper, unread=upper, guaranteed=0,
                conditional=len(pairs)-max(map(len, retained)) if closed else None, bits_log2=[n, n],
                readable_bits_log2=[n, max(len(b["survivors"]) for b in branches)])


def conflict_order(row):
    cost = row["conflicts"]
    if "separation" in row:
        sep = row["separation"]
        return (not row["ordinary"], row["worst"][0], cost["open"], cost["added"], cost["remaining"],
                row["worst"][1], -(sep["conditional"] or 0), sep["readable_bits_log2"][1],
                row["worst"][2], repr(tuple(row["action"])))
    return (not row["ordinary"], row["worst"][0], cost["open"], cost["added"], cost["remaining"],
            *row["worst"][1:], repr(tuple(row["action"])))
