"""Independent finite reference for historical two-port reads and decisions."""
from collections import Counter, defaultdict
from itertools import combinations, product


def paid_rows(first, targets):
    bins = defaultdict(set)
    for x, y in zip(first, targets, strict=True):
        bins[x].add(y)
    return [i for i, x in enumerate(first, 1) if len(bins[x]) > 1]


def signature(values):
    return sum((a == b) << i for i, (a, b) in enumerate(combinations(values, 2)))


def examples(calls):
    positive, negative = set(), set()
    for first, targets in calls:
        costs = set(paid_rows(first, targets))
        pairs = list(zip(first, targets, strict=True))
        counts = Counter(pairs)
        signs = {}
        for i, row in enumerate(pairs, 1):
            if row not in signs:
                signs[row] = frozenset(signature(row + other) for other in counts
                                       if other != row or counts[row] > 1)
            if i in costs:
                positive.add(signs[row])
            else:
                negative.update(signs[row])
    return positive, negative


def explain_reads(calls):
    # Exhaust the small language independently of conflict-guided search.
    positive, negative = examples(calls)
    answers = []
    for mask in range(64):
        if any(model["mask"] & mask == model["mask"] for model in answers):
            continue
        forbidden = {u & mask for u in negative}
        available = [{p & mask for p in group} - forbidden for group in positive]
        if all(available):
            answers.append(dict(mask=mask, allowed=sorted(set().union(*available)),
                                required=sorted({next(iter(s)) for s in available if len(s) == 1}),
                                denied=sorted(forbidden)))
    return answers


def verify_branches(positive, negative, minima, proof):
    """Verify coverage independently of any cost heuristic or rival ordering.

    A terminal mask is either a solution or a superset of one. At an
    unresolved mask the listed rivals prove that no extension can succeed
    without at least one of the supplied bits. Check the entire frontier.
    """
    todo = {0}
    seen = set()
    cuts = {b["mask"]: b for b in proof["branches"]}
    if len(cuts) != len(proof["branches"]):
        raise ValueError("Repeated search branch")
    visited = set()
    while todo:
        mask = todo.pop()
        if mask in seen:
            continue
        seen.add(mask)
        if mask in minima:
            visited.add(mask)
        if any(m & mask == m for m in minima):
            continue
        cut = cuts.pop(mask, None)
        if not cut or not 1 <= cut["group"] <= len(positive):
            raise ValueError("Unexplained branch elimination")
        bits = 0
        for pos, rival in zip(positive[cut["group"]-1], cut["against"], strict=True):
            if rival not in negative or (pos ^ rival) & mask:
                raise ValueError("Missing or distinguishable negative")
            bits |= pos ^ rival
        if bits != cut["split"]:
            raise ValueError("Incomplete alternatives for a failed group")
        todo.update(mask | (1 << i) for i in range(bits.bit_length()) if bits & (1 << i))
    if cuts or visited != set(minima) or proof["checks"] != len(minima)+len(proof["branches"]):
        raise ValueError("Unreachable proof or absent minimal answer")


def search_proof(positive, negative, minima):
    """Reproduce the work ledger, with solutions supplied by full enumeration."""
    groups = sorted(tuple(sorted(g)) for g in positive)
    forbidden = sorted(negative)
    pending = [0]
    learned, branches = {}, []
    inspected = reused = probes = second = 0
    for mask in pending:
        if any(a & mask == a for a in minima):
            continue
        index = defaultdict(list)
        for rival in forbidden:
            index[rival & mask].append(rival)
        best = None
        for i, group in enumerate(groups, 1):
            if any((peer & mask) not in index for peer in group):
                continue
            split, against = 0, []
            for peer in group:
                old, rivals = learned.get(peer, (-1, ()))
                rival = None
                if old & mask == old:
                    for position, n in enumerate(rivals):
                        probes += 1
                        if not (peer ^ n) & mask:
                            rival = n
                            second += position
                            break
                if rival is not None:
                    reused += 1
                else:
                    candidates = index[peer & mask]
                    ranked = sorted(candidates, key=lambda n: (n ^ peer).bit_count())[:2]
                    rival = ranked[0]
                    inspected += candidates.index(peer)+1 if peer == rival else len(candidates)
                    learned[peer] = mask, ranked
                against.append(rival)
                split |= peer ^ rival
            if best is None or split.bit_count() < best["split"].bit_count():
                best = dict(mask=mask, group=i, against=against, split=split)
            if best["split"].bit_count() <= 1:
                break
        if best is None:
            raise ValueError("An enumerated failure lacks a collision")
        branches.append(best)
        for k in range(best["split"].bit_length()):
            child = mask | (1 << k)
            if best["split"] & (1 << k) and child not in pending:
                pending.append(child)
    result = dict(version=1, branches=branches, checks=len(branches)+len(minima),
                  inspected=inspected, reused=reused, probes=probes, second=second)
    verify_branches(groups, negative, minima, result)
    return result


def equivalent(h):
    if h["allowed"] != h["required"] or len(h["allowed"]) + len(h["denied"]) != 2**h["mask"].bit_count():
        return False
    return all(((signature((a, b, c, d)) & h["mask"]) in h["allowed"]) == (a == c and b != d)
               for a, b, c, d in product(range(4), repeat=4))


def plan_order(observed, holes):
    if len({t for k, t in observed}) < 2:
        return None
    groups = defaultdict(list)
    for k, t in observed:
        groups[k].append(t)
    pure = [(len(g), g[0]) for g in groups.values() if len(set(g)) == 1]
    paid = len(observed)
    base = paid + holes - sum(n for n, _ in pure)

    def weight(target, cap):
        others = [n for n, t in pure if t != target]
        target_group = sorted((n for n, t in pure if t == target), reverse=True)
        return base + sum(sorted(others + target_group[:cap], reverse=True)[:holes])

    upper = weight(None, 0)
    thresholds = []
    if base < paid <= upper:
        for t in sorted({t for n, t in pure}):
            # Binary search for the first admissible class capacity.
            lo, hi = 0, holes
            while lo < hi:
                mid = (lo + hi) // 2
                if weight(t, mid) >= paid:
                    hi = mid
                else:
                    lo = mid + 1
            if lo:
                thresholds.append((t, holes - lo + 1))
    return dict(holes=holes, paid=paid, base=base, upper=upper, thresholds=thresholds)


def decide(plan, read):
    if plan is None:
        return None
    seen = Counter()
    accessed = []
    while True:
        left = plan["holes"] - len(accessed)
        if plan["upper"] < plan["paid"] or any(seen[t] >= k for t, k in plan["thresholds"]):
            return dict(swap=True, accessed=accessed)
        if all(seen[t] + left < k for t, k in plan["thresholds"]):
            return dict(swap=False, accessed=accessed)
        v = read(len(accessed))
        accessed.append(v)
        seen[v] += 1


def slot_route(source, own, neighbour, targets, *, certified_search=False):
    calls = [(own, targets), (neighbour, targets)]
    paid, other = (paid_rows(*c) for c in calls)
    models = explain_reads(calls)
    correct = [p["mask"] for p in models if equivalent(p)]
    sealed = sorted(set(range(len(own))) - {i - 1 for i in paid})
    certified = correct[0] if len(correct) == 1 else None
    plan = None if certified is None else plan_order(
        [(neighbour[i - 1], targets[i - 1]) for i in paid], len(sealed))
    order = decide(plan, lambda index: targets[sealed[index]])
    result = dict(training=source, paid=paid, other=other, alternatives=models, certified=certified,
                  plan=plan, order=order)
    if certified_search:
        result["search"] = search_proof(*examples(calls), [p["mask"] for p in models])
    return result
