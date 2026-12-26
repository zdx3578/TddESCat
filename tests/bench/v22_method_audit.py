"""A pair-enumerating verifier. It cannot publish or modify a generator."""
from scripts.v22_operational import digest, require
from tests.bench.v22_gain_tasks import pair_table


def normal_form(wrapped):
    # A separate grammar with explicit ordered scopes. The wire graph is
    # required to reconstruct the entire method, including both inverses.
    rows = [[1, 0, 0]]
    bind = {}
    for site in (2, 3):
        if site in wrapped:
            bind[site] = len(rows)+1
            rows += [[site+3, len(rows), 0], [site+5, len(rows)+1, 0]]
        rows.append([site, len(rows), 0])
    if 3 in wrapped:
        rows.append([10, len(rows), bind[3]])
    rows.append([4, len(rows), 0])
    if 2 in wrapped:
        rows.append([9, len(rows), bind[2]])
    return rows


def scopes(graph):
    used = {k-3 for k, _, _ in graph if k in (5, 6)}
    require(graph == normal_form(used), "method changed the obligations or scope")
    return used


def revision(graph, closed, change):
    used = scopes(graph)
    profiles = [r["profile"] for r in closed]
    offers = []
    for i, (k, _, _) in enumerate(graph, 1):
        if k not in (2, 3) or k in used:
            continue
        steps = sum(n*((m-u)*4 if k == 2 else c-v) for n, m, u, c, v in profiles)
        offers.append([i, k, steps])
    best = max(offers, key=lambda t: t[-1], default=[0, 0, 0])
    picked = best[1] if best[-1] else 0
    require(change == dict(parent=digest(graph), evidence=digest(profiles), site=picked, candidates=offers,
                           graph=normal_form(used.union([picked]) if picked else used)),
            "modifier not induced by the closed parent work")


def verify(graph, q, program):
    used = scopes(graph)
    columns, aliases = q["columns"], q["origin"]
    width = len(columns) if 2 in used else len(aliases)
    labels = sorted(range(len(columns)), key=columns.__getitem__)
    ordered = {k+1: j for j, k in enumerate(labels, 1)}
    ram = [ordered[x] for x in aliases] if 2 in used else []
    terms = [(mask, i if mask & 2 else 0) for i in range(1, width+1) for mask in (1, 3, 5, 7)]
    unique = sorted(set(terms))
    nodes = {t: k for k, t in enumerate(unique, 1)}
    tam = [nodes[t] for t in terms] if 3 in used else []
    scheduled = unique if 3 in used else terms
    require(program["read_map"] == ram and program["term_map"] == tam and
            program["terms"] == list(map(list, scheduled)), "missing alias, dependency or projection")
    n = len(q["answer"])
    require(program["profile"] == [n, width, len(columns), len(scheduled), len(unique)] and
            len(program["counts"]) == len(scheduled), "invented work or missing histogram")
    work = program["work"]
    require([work["reads"], work["nodes"], work["visits"]] == [width, len(scheduled), n*len(scheduled)] and
            min(work["execution_ns"], work["generation_ns"], work["wall_ns"]) >= 0, "bad work metering")
    obligations = list(pair_table(q["group"], columns, q["answer"]))
    gains = []
    for i, original in enumerate(aliases):
        idx = ram[i]-1 if ram else i
        nodes = [tam[k]-1 if tam else k for k in range(4*idx, 4*idx+4)]
        counts = [program["counts"][k] for k in nodes]
        require(obligations[original-1] == counts, "different pair relation")
        a, b, c, d = counts
        gains.append((a-b)-(c-d))
    require(gains == program["gains"], "decision evidence changed")
    return gains
