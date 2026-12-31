"""Independent finite-table audit of the paid minimum program layer.

Replay only the proposals charged to the binding queue, including empty
partitions. A rejected alternative or a dropped tied winner is observable.
This does not require enumerating the infinitely many programs in the grammar.
"""
from collections import defaultdict
from itertools import count, product

from scripts.v22_binding_semantics import TABLES, indices
from scripts.v22_operational import digest, require


def _grammar(width):
    for i in range(width):
        yield "input", (), 1, i+1
    for level in (0, 1):
        yield "complement", (level,), level, 0
        if level:
            yield "image", (level,), 0, 0
        for high in range(level, 2):
            yield "meet", (level, high), high, 0
        for op in ("union", "difference"):
            yield op, (level, level), level, 0


def _arguments(children, cost, buckets):
    if not children:
        yield () if cost == 1 else None
        return
    if cost <= len(children):
        yield None
        return
    if len(children) == 1:
        parts = [(cost-1,)]
    else:
        parts = ((i, cost-i-1) for i in range(1, cost-1))
    for part in parts:
        choices = [buckets[k, n] for k, n in zip(children, part, strict=True)]
        if all(choices):
            yield from product(*choices)
        else:
            yield None


def _table(op, args, cells):
    # Scalars are represented by their broadcast on each nonempty carrier.
    if op == "image":
        return tuple(any(a[lo:hi]) for a in args for lo, hi in cells for _ in range(hi-lo))
    if op == "complement":
        return tuple(not x for x in args[0])
    operation = {"meet": lambda x, y: x and y, "union": lambda x, y: x or y,
                 "difference": lambda x, y: x and not y}[op]
    return tuple(operation(u, v) for u, v in zip(*args, strict=True))


def _program(root, nodes):
    edges, ids = [], {}

    def use(index):
        if index not in ids:
            name, port, operands, _ = nodes[index]
            edges.append(dict(symbol=name, port=port, args=[use(i) for i in operands]))
            ids[index] = len(edges)
        return ids[index]

    use(root)
    return edges


class Frontier:
    def __init__(self, tables, exact):
        self.tested = self.aliases = 0
        self.nodes, self.witnesses, self.programs = [], [], []
        self.queue = self.traverse(tables, exact)

    def traverse(self, tables, exact):
        width = len(tables[0][0])
        raw = TABLES if exact else [list(zip(*columns, strict=True)) for columns, _ in tables]
        inputs = list(zip(*(row for table in raw for row in table), strict=True))
        cells, offset = [], 0
        for table in raw:
            cells.append((offset, offset+len(table)))
            offset += len(table)
        observations = {}
        for j, (columns, target) in enumerate(tables, 1):
            lo, hi = cells[j-1] if not exact else (None, None)
            locations = [i-1 for i in indices(columns)] if exact else range(lo, hi)
            for row, (i, bit) in enumerate(zip(locations, target, strict=True), 1):
                observations.setdefault(i, (j, row, bit))
        buckets = defaultdict(list)
        seen = set()
        for size in count(1):
            if self.programs:
                return
            for op, sorts, result, port in _grammar(width):
                name = f"{op}/" + ".".join(map(str, sorts)) + f"/{result}/{int(op == 'image')}"
                for operands in _arguments(sorts, size, buckets):
                    if operands is None or (op in ("meet", "union") and sorts[0] == sorts[1]
                                            and operands[0] > operands[1]):
                        yield
                        continue
                    values = inputs[port-1] if port else _table(op, [self.nodes[i][3] for i in operands], cells)
                    self.tested += 1
                    duplicate = (result, values) in seen
                    self.aliases += duplicate
                    miss = next((check for i, check in observations.items() if values[i] != check[2]), None)
                    winner = result == 1 and miss is None
                    if not duplicate and result == 1 and miss:
                        sample, at, expected = miss
                        self.witnesses.append(dict(test=self.tested, sample=sample, at=at, expected=expected))
                    if not duplicate or winner:
                        index = len(self.nodes)
                        self.nodes.append((name, port, operands, values))
                        if winner:
                            self.programs.append(_program(index, self.nodes))
                        if not duplicate:
                            seen.add((result, values))
                            buckets[result, size].append(index)
                    yield

    def verify(self, proof, budget=4096):
        state = "pending"
        for _ in range(budget):
            try:
                next(self.queue)
            except StopIteration:
                state = "complete"
                break
        expected = dict(state=state, programs=self.programs, witnesses=self.witnesses,
                        tested=self.tested, aliases=self.aliases, classes=len(self.nodes))
        require(digest(expected) == digest({k: proof[k] for k in expected}),
                "dropped or changed minimum binding layer, charge or witness")
