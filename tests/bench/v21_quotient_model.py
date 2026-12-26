"""Finite public read signatures, control labels and the support of each suffix."""

from collections import Counter
from itertools import combinations
from pathlib import Path
import subprocess

from tests.bench.v21_competing_graphs import unique
from tests.bench.v21_competing_forecast import conditional
from tests.bench.v21_competing_policy import occupancy
from tests.bench.v21_control_cap_inputs import stamp
from tests.bench.v21_unseen_protocol import require


NATIVE = Path(__file__).with_name("v21_quotient_control.g")


def codes(objects):
    names = {}
    return [names.setdefault(x, len(names)+1) for x in objects]


def control(node):
    """Preserve every target step and hold obligation, not just the first action."""
    if node["kind"] == "unresolved":
        return {"kind": "unresolved"}
    if node["kind"] == "tail":
        return {k: node.get(k) for k in ("kind", "keys", "occupied", "stable")}
    require(node["kind"] == "read", "unknown contingent policy")
    # A further conditional observation cannot be selected on weakened evidence.
    return dict(kind="read", key=node["key"], continuation=stamp(node))


def basis(rows, labels, limit=65536):
    """Minimal transversals of the conflicting pairs left by complete occupancy.

    Dominated partial sets are discarded after adding each new constraint.
    A budget overflow refuses certification rather than selecting a shortcut.
    """
    by_pose = {}
    for i, row in enumerate(rows):
        by_pose.setdefault(tuple(row["occupied"]), []).append(i)
    constraints = set()
    for group in by_pose.values():
        for i, k in combinations(group, 2):
            if labels[i] != labels[k]:
                conflict = frozenset(j for j, (x, y) in enumerate(zip(
                    rows[i]["values"], rows[k]["values"], strict=True), 1) if x != y)
                require(conflict, "same reading requires incompatible controls")
                constraints.add(conflict)
    transversals = [frozenset()]
    work = 0
    for conflict in sorted(constraints, key=lambda x: (len(x), sorted(x))):
        candidates = set()
        for key in transversals:
            if conflict & key:
                candidates.add(key)
            else:
                candidates.update(key | {j} for j in conflict)
            require(len(candidates) <= limit, "signature frontier exceeded")
        work += len(candidates)
        transversals = []
        for key in sorted(candidates, key=lambda x: (len(x), sorted(x))):
            if not any(other <= key for other in transversals):
                transversals.append(key)
    return [sorted(k) for k in transversals], len(constraints), work


def feature(pose, values, retained):
    return tuple(pose), tuple(values[i-1] for i in retained)


def split_labels(readings, retained):
    return codes(feature(r["occupied"], r["values"], retained) for r in readings)


def decode(line, size):
    name, *body = line.split()
    require(name == "diagram", "no native quotient")
    seq = iter(map(int, body))
    n, m, k = next(seq), next(seq), next(seq)
    require(0 < m <= n <= size*size and 0 <= k <= size, "bad CAP lengths")
    row = {f: [next(seq) for _ in range(s)] for f, s in (
        ("left", n), ("right", n), ("equal", m), ("projection", size), ("factor", k))}
    require(next(seq, None) is None, "trailing quotient wire")
    return row


class Diagrams:
    """Share one GAP process. Cache identical problems by both finite maps."""

    def __init__(self, emit):
        self.emit = emit
        self.known = {}
        self.cost = Counter()

    def start(self, gap, root, versions):
        self.worker = subprocess.Popen([gap, "-l", root, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A",
                                        "--quitonbreak", "--alwaystrace", NATIVE],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        require(self.worker.stdout.readline().split() == ["versions", *versions], "GAP package mismatch")

    def finish(self):
        self.worker.stdin.write("0\n")
        self.worker.stdin.close()
        require(self.worker.stdout.read() == "done\n" and self.worker.wait() == 0, "GAP did not finish")
        self.worker.stdout.close()

    def run(self, x, y):
        self.cost["requested"] += 1
        question = dict(readings=x, controls=y)
        address = stamp(question)
        if address in self.known:
            self.cost["reused"] += 1
            return address, self.known[address]
        stream = self.worker.stdin
        for row in (x, y):
            stream.write(" ".join(map(str, row))+"\n")
        stream.flush()
        result = decode(self.worker.stdout.readline(), len(x))
        self.known[address] = result
        self.emit(dict(id=address, **question, result=result))
        self.cost.update(native=1, pairs=len(result["left"]), agreement=len(result["equal"]),
                         descended=int(bool(result["factor"])), projected=len(set(result["projection"])))
        return address, result


def route(ops, source, key, reading, node, color):
    """Identify the old source blocks used by the actual goal-coloured contents.

    No power-set of completions is enumerated. A touched block is usable iff
    its whole source set is occupied. Then its whole image is occupied too.
    For the measured command, protect the full unsplit block of each use.
    """
    current = set(reading["occupied"])
    changed = conditional(ops[key-1], source, tuple(reading["values"]))
    refined = (*ops[:key-1], changed, *ops[key:])
    before = set(occupancy(source, color))
    require(unique(changed, before) == tuple(sorted(current)), "incompatible observed occupancy")
    required = before | current
    touched = set(before)
    if node["kind"] != "tail":
        return None
    for action, after in zip(node["keys"], node["occupied"], strict=True):
        op = refined[action-1]
        successor = unique(op, current)
        require(successor is not None and list(successor) == after, "suffix lacks common occupation")
        if action == key:
            touched.update(current)
        required.update(after)
        current = set(after)
    for left, right in ops[key-1]:
        if touched.intersection(left):
            required.update(right)
    return sorted(required)


def compile_model(model, ops, source, native, stats):
    color = model["question"]["color"]
    require(list(occupancy(source, color)) == model["question"]["start"], "wrong initial projection")
    proofs = {}

    def visit(node, maps, values):
        if node["kind"] != "read":
            return
        key = node["key"]
        children = node["children"]
        rows = [r["reading"] for r in children]
        labels = codes(stamp(control(r["next"])) for r in children)
        minimal, constraints, work = basis(rows, labels)
        keep = minimal[0]
        varied = [j for j, column in enumerate(zip(*(r["values"] for r in rows), strict=True), 1)
                  if len(set(column)) > 1]
        baseline, raw = native.run(split_labels(rows, []), labels)
        chosen, diagram = native.run(split_labels(rows, keep), labels)
        require(diagram["factor"], "control cannot descend")
        removals = []
        for i in keep:
            dropped = [v for v in keep if v != i]
            digest, result = native.run(split_labels(rows, dropped), labels)
            require(not result["factor"], "unnecessary read in minimal separator")
            removals.append(digest)
        required = []
        for i, child in enumerate(children):
            y = rows[i]
            required.append(route(maps, values, key, y, child["next"], color))
            branch = child["next"]
            if branch["kind"] == "read":
                new = conditional(maps[key-1], values, tuple(y["values"]))
                visit(branch, (*maps[:key-1], new, *maps[key:]), tuple(y["values"]))
        record = dict(base=baseline, chosen=chosen, minimal=minimal, removals=removals,
                      labels=labels, varied=varied, required=required,
                      classes=diagram["projection"], factor=diagram["factor"])
        address = stamp(node)
        require(proofs.setdefault(address, record) == record, "inconsistent control proof")
        stats.update(reads=1, sources=len(rows), controls=len(set(labels)), minimal_sets=len(minimal),
                     occupancy_sufficient=int(bool(raw["factor"])), conflicts=constraints, work=work,
                     variable=len(varied), retained=len(keep), role_columns=len(values),
                     classes=len(set(diagram["projection"])), rejected_removals=len(removals),
                     projected_rows=sum(r is not None for r in required))

    visit(model["selected"], ops, source)
    return proofs
