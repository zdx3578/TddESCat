"""Reconstruct actual consumers in each completed table from its ordered edges."""

import hashlib
import json


def require(ok, message):
    if not ok:
        raise ValueError(message)


def expand_table(edges):
    """Return physical work and original ordinals. Never assume a reused value was correct."""
    require(type(edges) is list and edges and all(type(c) is int for c in edges), "Invalid consumer list")
    groups = {}
    scope, request = 1, 0
    first = skipped = verified = observed = denied = unknown = 0
    peak = [0] * 4
    for token in edges:
        if token == -1:
            scope += 1
            request = 0
            continue
        request += 1
        if token == 0:
            groups[scope, request] = [request]
            first += 1
        elif token == 1:
            unknown += 1
        else:
            ordinal, kind = divmod(token, 4)
            require((scope, ordinal) in groups, "Unknown, non-primary or expired producer")
            consumers = groups[scope, ordinal]
            consumers.append(request)
            if len(consumers) > peak[3]:
                peak = [scope, ordinal, request, len(consumers)]
            skipped += kind == 0
            verified += kind == 1
            observed += kind == 2
            denied += kind == 3
    n = len(edges) - scope + 1
    require(n > 0 and n == unknown + sum(map(len, groups.values())), "Lost consumer")
    return [scope, n, first, skipped, verified, observed, denied, unknown, *peak,
            sum(len(xs) > 1 for xs in groups.values())]


def check_nodes(node, group):
    require(type(node) is dict and set(node) == {"patterns", "runs", "native"}, "Missing consumer graph")
    patterns = node["patterns"]
    runs = node["runs"]
    require(type(patterns) is list and patterns and type(runs) is list and runs, "Empty consumer graph")
    expected = [expand_table(pattern) for pattern in patterns]
    require(len(set(map(tuple, patterns))) == len(patterns), "Aliased consumer templates")
    require(json.dumps(expected) == json.dumps(node["native"]), "Inconsistent native node counts")
    total = dict.fromkeys("scopes requests first reused compared declined unlicensed unbound".split(), 0)
    peak = None
    prior = high = tables = repeated = 0
    for run in runs:
        require(type(run) is list and len(run) == 2 and all(type(k) is int and k > 0 for k in run),
                "Invalid table occurrence")
        k, count = run
        require(prior != k <= min(high+1, len(patterns)), "Invalid consumer table order")
        row = expected[k-1]
        if row[11] > (peak["uses"] if peak else 0):
            peak = dict(scope=total["scopes"] + row[8], source=row[9], last_use=row[10], uses=row[11])
        for name, cost in zip(total, row):
            total[name] += cost * count
        prior, high = k, max(high, k)
        repeated += row[12] * count
        tables += count
    require(high == len(expected) and peak == group["largest"] and
            total["scopes"] - tables == group["invalidations"] and
            all(group[field] == value for field, value in total.items()), "Physical work disagrees with consumer edges")
    blob = json.dumps(node, sort_keys=True, separators=(",", ":")).encode()
    return (hashlib.sha256(blob).hexdigest(),
            dict(tables=tables, nodes=total["first"], repeated_nodes=repeated,
                 consumers=total["requests"]-total["unbound"], shared_uses=total["reused"],
                 physical=total["requests"]-total["reused"], unknown=total["unbound"]))
