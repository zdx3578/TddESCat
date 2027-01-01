"""Independent exhaustive check of both orders of a proposed reversal."""
from collections import defaultdict

from scripts.v22_operational import require
from tests.bench import v22_finite_transports as ref
from tests.bench.v22_transport_trials import translate


def hop(indices, shape, rules):
    status, answer = ref.advance(ref.points(indices, shape), rules)
    if status == "defined":
        return sorted(1+u+shape[1]*v for u, v in answer)


def inverse(shape, rules, origin, forward, delta, lessons):
    rev = [[k, m, m-d, a, b] for k, m, d, a, b in rules]
    if any(hop(t["before"], shape, rev) != t["after"] for t in lessons):
        return
    backward = hop(origin, shape, rev)
    returned = hop(forward, shape, rev)
    if backward is None or returned is None:
        return
    restored = hop(backward, shape, rules)
    if restored is not None:
        require(restored == returned == origin, "non-inverse carrier")
        return dict(reverse=backward, returned=returned, restored=restored,
                    ordinary=translate(forward, shape, delta))


def derive(item, invalid=()):
    rows, origin, cmd, shape = (item[k] for k in ("rows", "origin", "command", "shape"))
    require(rows and rows[-1]["after"] == origin and
            all(a["after"] == b["before"] for a, b in zip(rows, rows[1:])) and
            len(set(r["event"] for r in rows)) == len(rows), "mixed history")
    questions = []

    def report(status):
        return dict(id=item["id"], lesson=item["lesson"], status=status, questions=questions)

    groups = defaultdict(list)
    for r in rows:
        groups[tuple(r["command"])].append(r)
    if any(t["event"] in invalid for t in rows):
        return report("withdrawn")
    if not origin:
        return report("empty")
    if cmd[0] not in item["menu"]:
        return report("unavailable")
    if tuple(cmd) not in groups:
        return report("unknown")
    primary = ref.derive(dict(item, rows=groups.pop(tuple(cmd))))
    rules = primary["carriers"]
    if primary["status"] != "finite":
        return report("inapplicable")
    forward = hop(origin, shape, rules)
    if forward is None:
        return report("ambiguous")
    for c in sorted(groups):
        if c[0] not in item["menu"]:
            continue
        evidence = groups[c]
        delta = ref.derive(dict(item, command=list(c), rows=evidence))["plain"]
        direct = translate(origin, shape, delta)
        if delta is None:
            continue
        witness = inverse(shape, rules, origin, forward, delta, evidence)
        if direct is None and witness is None:
            continue
        questions.append(dict(command=list(c), delta=delta, teachers=[r["event"] for r in evidence],
                              forward=forward, direct=direct, witness=witness))
    return report("defined")
