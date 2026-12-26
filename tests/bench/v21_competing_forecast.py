"""Freeze public guards and per-window predictions for a finite decision tree."""

from copy import deepcopy
from hashlib import sha256

import numpy as np

from tests.bench.v21_competing_graphs import layout, mass, normalize, unique
from tests.bench.v21_competing_policy import before, condition, occupancy
from tests.bench.v21_control_cap_pixels import next_side
from tests.bench.v21_unseen_protocol import require


def conditional(op, source, target):
    """The public return refines the same bijection, even when a command repeats."""
    blocks = []
    seen = set()
    for x, y in op:
        seen.update(x)
        for color in set(source[i-1] for i in x):
            left = [i for i in x if source[i-1] == color]
            right = [i for i in y if target[i-1] == color]
            require(len(left) == len(right), "impossible colour observation")
            blocks.append((left, right))
    require(all(i in seen or a == b for i, (a, b) in enumerate(zip(source, target, strict=True), 1)),
            "changed a fixed role")
    return normalize(blocks)


def transport(values, move):
    out = list(values)
    for i, j in enumerate(move):
        out[j-1] = values[i]
    return tuple(out)


def propagate(sets, op):
    result = list(sets)
    for left, right in op:
        colors = frozenset().union(*(sets[i-1] for i in left))
        for j in right:
            result[j-1] = colors
    return tuple(result)


def span(node):
    if node["kind"] == "read":
        return 1+max(span(f["next"]) for f in node["children"])
    return len(node.get("keys", ()))


class Forecast:
    """Keep all candidate outcomes separate. Only a signed read can select a child."""

    def __init__(self, plan, event):
        self.raw = plan
        self.frame = event
        self.cells = [[x+y*event.width for x, y in group] for group in plan["members"]]
        self.zone = {n for group in self.cells for n in group}
        self.sides = [("initial", bytearray(event.image))]
        self.residual = plan["residual"]
        self.ticks = self.residual.get("counts", [])[:]
        self.cursor = self.residual.get("next")
        self.q = plan["question"]
        self.ops = layout(plan)

    def side(self, at):
        while len(self.sides) <= at:
            last, image = self.sides[-1]
            current = image.copy()
            mode = "unknown"
            if last != "unknown":
                mode, self.cursor = next_side(current, self.frame, self.ticks, self.cursor, self.zone, self.residual)
            self.sides.append((mode, current))
        return self.sides[at]

    def record(self, at, values, certain, common):
        mode, background = self.side(at)
        image = background.copy()
        for pixels, value in zip(self.cells, values, strict=True):
            for index in pixels:
                image[index] = value
        return dict(values=list(values), occupied=list(occupancy(values, self.q["color"])),
                    side=mode, screen=sha256(image).hexdigest(), certain=certain, common=common)

    def tail(self, node, ops, values, offset, certify=True):
        moves = [condition(op, move) for op, move in zip(ops, self.raw["moves"], strict=True)]
        projected = occupancy(values, self.q["color"])
        sets = tuple(frozenset([v]) for v in values)
        common = True
        result = []
        for delta, key in enumerate(node["keys"], 1):
            j = key-1
            nxt = unique(ops[j], projected)
            common = common and nxt is not None
            if certify:
                require(common and list(nxt) == node["occupied"][delta-1], "not a common successor")
            values = transport(values, moves[j])
            sets = propagate(sets, ops[j])
            projected = occupancy(values, self.q["color"])
            require(not common or projected == nxt, "bad projected occupancy")
            result.append(self.record(offset+delta, values, all(len(s) == 1 for s in sets), common))
        require(list(projected) == self.q["targets"], "tail misses the target")
        return result

    def freeze(self, node, ops, values, offset):
        kind = node["kind"]
        if kind == "tail":
            node["steps"] = self.tail(node, ops, values, offset)
        elif kind == "read":
            j = node["key"]-1
            preferred = transport(values, condition(ops[j], self.raw["moves"][j]))
            common = unique(ops[j], occupancy(values, self.q["color"])) is not None
            node["prediction"] = self.record(offset+1, preferred, len(node["children"]) == 1, common)
            found = set()
            total = 0
            for row in node["children"]:
                y = tuple(row.pop("values"))
                require(y not in found, "repeated predicted return")
                split = conditional(ops[j], values, y)
                found.add(y)
                total += mass(split)
                row["reading"] = self.record(offset+1, y, len(node["children"]) == 1, common)
                self.freeze(row["next"], (*ops[:j], split, *ops[j+1:]), y, offset+1)
            require(total == mass(ops[j]) and preferred in found, "incomplete measurement")
        else:
            require(kind == "unresolved" and not node["covered"], "unexpected plan node")

    def register(self, summary):
        plan = self.raw
        values = before(plan)
        frozen = deepcopy(summary)
        uniform = frozen["uniform"]
        self.freeze(uniform, self.ops, values, 0)
        if frozen["selected"] is not uniform:
            self.freeze(frozen["selected"], self.ops, values, 0)
        incumbent = dict(kind="tail", keys=plan["path"], stable=plan["purpose"].get("stable"))
        incumbent["steps"] = self.tail(incumbent, self.ops, values, 0, certify=False)
        for step, signed in zip(incumbent["steps"], plan["steps"], strict=True):
            require(step["values"] == signed["values"] and step["side"] == signed["side"],
                    "incumbent differs from the frozen plan")
        q = {k: self.q[k] for k in ("color", "start", "targets", "refs")}
        return dict(**frozen, question=q, members=plan["members"], bindings=plan["bindings"],
                    extent=plan["extent"], incumbent=incumbent, reference=sha256(self.frame.image).hexdigest())


def observed(contract, image):
    h, w = contract["extent"]
    if image.shape != (h, w):
        return None
    values = []
    for g in contract["members"]:
        value = int(image[g[0][1], g[0][0]])
        if not all(image[y, x] == value for x, y in g):
            return None
        values.append(value)
    for ref in contract["question"]["refs"]:
        color = ref.get("color", contract["question"]["color"])
        if any(image[y, x] != color for x, y in ref["pixels"]):
            return None
    return values


class GuardedCommands:
    """Iterator consumed by the unmodified official dispatch adapter.

    A fresh public response is bound to this iterator by the caller. The
    runtime cannot choose any action not listed in the signed tree.
    """

    def __init__(self, contract):
        self.contract = contract
        self.executed = []
        self.reading = None
        self.verdict = None

    def __len__(self):
        return span(self.contract["selected"])

    def __getitem__(self, index):
        return self.executed[index]

    def observe(self, frames):
        self.reading = np.asarray(frames[-1])

    def __iter__(self):
        item = self.contract["selected"]
        require(not self.executed, "reused public return")
        bindings = self.contract["bindings"]
        while item["kind"] == "read":
            self.reading = None
            self.executed.append(bindings[item["key"]-1])
            yield self.executed[-1]
            require(self.reading is not None, "missing measured return")
            values = observed(self.contract, self.reading)
            child = next((r for r in item["children"] if r["reading"]["values"] == values), None)
            if child is None:
                self.verdict = "counterexample"
                return
            item = child["next"]
        if item["kind"] == "unresolved":
            self.verdict = "no_suffix"
            return
        self.verdict = "licensed_suffix"
        for key in item["keys"]:
            self.executed.append(bindings[key-1])
            yield self.executed[-1]
