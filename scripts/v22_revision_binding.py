"""Independent finite semantics of an induced projection search.

A query contains an incumbent key, visible rows and unresolved inequalities.
No future support, target values, desired arity or chosen output projection
can be supplied to the search by a caller.
"""
from scripts.v22_operational import require


def problem(rows, target, retained):
    width = len(rows[0])
    require(len(rows) == len(target) > 1 and len(retained) == len(set(retained))
            and all(len(r) == width for r in rows) and all(0 < x < width for x in retained), "invalid binding inputs")
    conflicts = [[i+1, j+1] for i in range(1, len(rows)) for j in range(i)
                 if target[i] != target[j] and all(rows[i][n] == rows[j][n] for n in (0, *retained))]
    return dict(old=["slot", 0], width=width, rows=rows, conflicts=conflicts, retained=retained)


def features(rows, retained, port):
    return [r[old] == r[port] for r in (rows[0], rows[-1]) for old in (0, *retained)]


def score(example, changed):
    """A viable alternative on the old rows failed its later independent test."""
    keys = [tuple(r[j] for j in (0, *changed)) for r in example["rows"]]
    if any(-1 in k for k in keys):
        return 0
    relation = dict(zip(keys, example["target"], strict=True))
    probe = tuple(example["query"][j] for j in (0, *changed))
    if any(relation[k] != v for k, v in zip(keys, example["target"], strict=True)):
        return 0
    return 1 if relation.get(probe) == example["actual"] else -1


def learn(a, b):
    """Infer shared addresses and equality filters that exclude failed alternative bindings."""
    examples = (a, b)
    originals = [(e["failure"] or {}).get("ports", []) for e in examples]
    keep = len(originals[0])
    n = len(a["ports"])
    if not all(len(t) == keep < len(e["ports"]) == n and t == e["ports"][:keep]
               for t, e in zip(originals, examples)):
        return None
    steps = []
    for j in range(keep, n):
        chosen = [features(e["rows"], e["ports"][:j], e["ports"][j]) for e in examples]
        negatives = set()
        alternatives = {}
        for e in examples:
            for i in set(range(1, len(e["rows"][0])))-set(e["ports"]):
                other = [*e["ports"][:j], i, *e["ports"][j+1:]]
                result = score(e, other)
                alternatives[i] = alternatives.get(i, 0)+result
                if result < 0:
                    negatives.add(tuple(features(e["rows"], e["ports"][:j], i)))
        tests = []
        for i, (va, vb) in enumerate(zip(*chosen, strict=True)):
            if va != vb:
                continue
            rejected = {x for x in negatives if x[i] != va}
            if rejected:
                tests.append((i+1) if va else -(i+1))
                negatives -= rejected
        anchor = a["ports"][j] if a["ports"][j] == b["ports"][j] else 0
        steps.append(dict(anchor=anchor, tests=tests,
                          prefer=sorted(i for i, v in alternatives.items() if v == 2),
                          postpone=sorted(i for i, v in alternatives.items() if v == -2)))
    rule = dict(keep=keep, steps=steps)
    for e, prior in zip(examples, originals):
        bound = bind(rule, problem(e["rows"], e["target"], prior))
        if not bound or bound["ports"] != list(e["ports"]):
            return None
    return rule


def bind(rule, question, *, images=None, skip=(), meter=None):
    """Probe a complete visible column at most once per slot. Never build a product."""
    rows = question["rows"]
    need = {tuple(pair) for pair in question["conflicts"]}
    selected = list(question["retained"])
    if not need or len(selected) != rule["keep"]:
        return None
    if meter is not None:
        meter["attempts"] += 1
    probes = comparisons = predicates = 0
    offers = []
    for step in rule["steps"]:
        candidates = sorted(set(range(1, question["width"]))-set(selected),
                            key=lambda i: (i != step["anchor"], i not in step["prefer"],
                                           i in step["postpone"], i))
        winner = None
        best = (0, -1)
        for port in candidates:
            if meter is not None:
                meter["local_columns"] += 1
            probes += 1
            if any(r[port] == -1 for r in rows):
                continue
            comparisons += len(need)
            covered = {(i, j) for i, j in need if rows[i-1][port] != rows[j-1][port]}
            if not covered:
                continue
            bits = features(rows, selected, port)
            predicates += len(step["tests"])
            if meter is not None:
                meter["comparisons"] += len(step["tests"])
            score = sum(bits[abs(test)-1] == (test > 0) for test in step["tests"])
            if (len(covered), score) > best:
                best = (len(covered), score)
                winner = port, covered
                if best == (len(need), len(step["tests"])):
                    break
        if winner is None:
            if images is not None and len(rule["steps"]) == 1:
                if meter is not None:
                    meter["wide_attempts"] += 1
                for site, values in enumerate(zip(*images, strict=True), 1):
                    if site in skip:
                        continue
                    if meter is not None:
                        meter["wide_columns"] += 1
                    probes += 1
                    comparisons += len(need)
                    if all(values[i-1] != values[j-1] for i, j in need):
                        return dict(ports=[*selected, question["width"]], probes=probes,
                                    comparisons=comparisons, predicates=predicates, site=site)
            return None
        selected.append(winner[0])
        offers.append(winner[1])
        need -= winner[1]
    if need:
        return None
    # Reject a redundant new projection. Incumbent arguments remain fixed.
    for j, edges in enumerate(offers, rule["keep"]):
        if not any(all(rows[x-1][k] == rows[y-1][k] for k in selected[j+1:]) for x, y in edges):
            return None
    return dict(ports=selected, probes=probes, comparisons=comparisons, predicates=predicates,
                site=0)
