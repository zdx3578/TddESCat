"""Bind state invention to native finite sets, then independently prove every selected separation."""
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from itertools import islice
import time

from scripts import v21_information_state as info
from scripts.v21_information_state import require
from tests.bench.v21_history_cap import Native, assess, digest


class StateCuts(Native):
    """Separate the conflicting part of a native self-pullback, never the full history square."""
    def __init__(self, executable, roots, log):
        super().__init__(executable, roots, 2, 0, log)
        source = Path(info.__file__).with_name("v21_state_cuts.g")
        self.command[-1] = str(source)
        self.metadata.update(script=digest(source), bridge=digest(Path(__file__)), operations=digest(Path(info.__file__)))

    def solve(self, edges, columns, costs, limit):
        n, m, k = len(columns[0]), len(edges), len(columns)
        require(all(len(row) == n and 1 <= min(row) <= max(row) <= n for row in columns)
                and type(limit) is int and limit > 0 and 0 < n <= 2*m and k <= 8192 and m <= 65536
                and len(costs) == k and tuple(costs) == tuple(sorted(costs))
                and all(type(x) is int and x > 0 for row in (*columns, costs) for x in row)
                and all(type(i) is int and type(j) is int and 0 <= i < n and 0 <= j < n and i != j
                        for i, j in edges), "invalid state problem")
        started = time.perf_counter_ns()
        lines = [(n, m, k, limit), [i+1 for i, _ in edges], [j+1 for _, j in edges], costs, *columns]
        self.send(("".join(" ".join(map(str, row))+"\n" for row in lines)).encode())
        chosen = tuple(int(x)-1 for x in self.read("solution"))
        residual = tuple(int(x)-1 for x in self.read("unresolved"))
        labels = tuple(int(x) for x in self.read("classes"))
        names = ("complete", "nodes", "masks", "cost", "equalizers", "agreements", "products", "gap_ms")
        work = Counter(dict(zip(names, map(int, self.read("work")), strict=True)))
        work["native_ns"] = time.perf_counter_ns()-started
        require(all(0 <= j < k for j in chosen) and tuple(sorted(set(chosen))) == chosen
                and work["complete"] in (0, 1) and 0 <= work["nodes"] <= limit
                and work["equalizers"] == k+1 and work["products"] == max(len(chosen)-1, 0)
                and work["cost"] == sum(costs[i] for i in chosen), "invalid state solution certificate")
        start = time.perf_counter_ns()
        cuts = [sum(1 << t for t, (i, j) in enumerate(edges) if row[i] != row[j]) for row in columns]
        direct = info.canonical_labels(tuple(columns[j][i] for j in chosen) for i in range(n))
        require(info.canonical_labels(labels) == direct and work["masks"] == len(set(cuts)-{0})
                and work["agreements"] == k*m-sum(bits.bit_count() for bits in cuts)
                and residual == tuple(t for t, (i, j) in enumerate(edges) if direct[i] == direct[j]),
                "state product differs from direct comparison")
        minimum, steps = info.independently_minimize(cuts, costs, m, limit)
        work["verification_nodes"] = steps
        work["verified"] = int(minimum is not None and work["complete"])
        if work["verified"]:
            require(minimum == (len(chosen), work["cost"], chosen), "different minimum state")
        work["direct_ns"] = time.perf_counter_ns()-start
        self.measure.update(work)
        self.measure["questions"] += 1
        if not work["verified"]:
            return (), tuple(range(m)), work
        return chosen, residual, work


def propose(engine, stream, pairs, *, depth=4, period=8, limit=100000, max_pairs=65536):
    if not pairs:
        return (), dict(status="sufficient", pairs=0)
    if len(pairs) > min(65536, max_pairs):
        return (), dict(status="pair_budget", pairs=len(pairs))
    endpoints = sorted(set(i for pair in pairs for i in pair))
    back = {i: j for j, i in enumerate(endpoints)}
    edges = [(back[i], back[j]) for i, j in pairs]
    programs, columns, inventory = info.candidates(stream, endpoints, depth, period)
    if not programs:
        return (), dict(status="unseparated", pairs=len(pairs), inventory=inventory)
    chosen, unknown, work = engine.solve(edges, columns, [p.cost() for p in programs], limit)
    program = tuple(programs[j] for j in chosen)
    status = "budget" if not work["verified"] else "unseparated" if unknown else "separated"
    note = dict(status=status, pairs=len(pairs), unresolved=len(unknown), inventory=inventory,
                program=[asdict(p) for p in program], native={k: v for k, v in work.items()
                if not k.endswith(("_ns", "_ms"))})
    return program, note


def refine(engine, solver, records, stream, **limits):
    """Sufficiency includes the complete outcome AND the recursively reached register."""
    require(len(records) == len(stream), "misaligned history registers")
    require(all(s is not None and c is not None and a is not None for s, c, a in records),
            "a missing receipt must interrupt the stream")
    cap = limits.get("max_pairs", 65536)
    require(type(cap) is int and 0 < cap <= 65536, "invalid pair budget")
    base = assess(engine, records)
    total = (base.counts["ordered_pairs"]-base.counts["equal_pairs"]) // 2
    edges = info.witnesses(base.input_classes, base.refined_classes)
    pairs = list(islice(edges, cap))
    if total > cap:
        return (), dict(status="pair_budget", pairs=total, sampled=len(pairs)), base, base, pairs, pairs
    require(len(pairs) == total, "missing answer witnesses")
    program, proof = propose(solver, stream, pairs, **limits)
    if program:
        queries = [((s, state), c, (outcome, successor))
                   for (s, c, outcome), (state, successor)
                   in zip(records, info.evaluate(program, stream), strict=True)]
        refined = assess(engine, queries)
        remaining = list(info.witnesses(refined.input_classes, refined.refined_classes))
        require(len(remaining) == proof["unresolved"], "recurrent state lost a retained distinction")
    else:
        refined = base
        remaining = pairs
    return program, proof, base, refined, pairs, remaining
