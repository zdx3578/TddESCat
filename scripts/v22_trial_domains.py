"""Common domain of minimal descriptions without enumerating the covers."""
from scripts.v22_operational import require
from scripts import v22_experiment_products as product


def minimal_union(edges):
    unique = set(map(frozenset, edges))
    require(frozenset() not in unique, "inseparable trial domain")
    return set().union(*(e for e in unique if not any(h < e for h in unique)))


def compile_guard(fields, term, answers):
    program = term["program"]
    domain, = program["body"]["domain"]
    require(domain == [fields[k][-1] for k in program["input"]], "detached trial query")
    hits = {k: {i for i, x in enumerate(values[:-1], 1) if x == values[-1]}
            for k, values in fields.items()}
    population = set(range(1, len(answers)+1))
    accepted = population.intersection(*(hits[k] for k in program["input"]))
    require(term["support"] and set(term["support"]) <= accepted, "unbound trial fibre")
    eligible = [k for k, rows in hits.items() if accepted <= rows]
    needed = minimal_union([[k for k in eligible if i not in hits[k]] for i in population-accepted])
    require(set(program["input"]) <= needed, "nonminimal trial description")
    inputs = [k for k in fields if k in needed]
    return dict(accepted=sorted(accepted), inputs=inputs, target=[fields[k][-1] for k in inputs])


def obligations(row, ports, table, answers, budget):
    scope, test = row["scope"], row["challenge"]
    if scope and scope["status"] == "tested":
        terms = scope["programs"]
    elif test and test["status"] == "checked" and test["origins"]:
        terms = test["programs"]
    else:
        return None
    if not terms:
        return None
    n = len(answers)
    spent = len(terms)*(n+1)**2*(len(ports)+n)
    if spent > budget:
        return dict(status="incomplete", spent=0)
    fields = {k: col.tolist() for k, col in zip(ports, table.T, strict=True)}
    for lag in range(1, n):
        fields[-lag] = [-1]*lag+answers[:n+1-lag]
    return dict(status="checked", spent=spent, guards=[compile_guard(fields, term, answers) for term in terms])


def status(guard, ports, table, answers):
    if (len(answers)+1)*len(guard["inputs"]) > product.READ_BUDGET:
        return "deferred"
    keys = product.rebind(guard["inputs"], ports, table, answers)
    if keys is None:
        return "missing"
    return "usable" if list(keys[-1]) == guard["target"] else "diverged"
