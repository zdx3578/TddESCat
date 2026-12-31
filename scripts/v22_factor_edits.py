"""Reconstruct a paid editor from two independently observed graph repairs."""
from scripts.v22_operational import digest, require


def term(graph):
    expressions = []
    for node in graph:
        if node["port"]:
            expressions.append(("slot", node["port"] - 1))
        else:
            expressions.append(("call", node["symbol"], tuple(expressions[i-1] for i in node["args"])))
    return expressions[-1]


def parent(graph, n):
    return ("call", "parent", (term(graph), *(("slot", i) for i in range(n))))


def abstract(a, b, n):
    assigned, occurrences, sorts = {}, [], []

    def visit(x, y):
        if x[0] == y[0] == "call" and x[1] == y[1]:
            return ["call", x[1], [visit(i, j) for i, j in zip(x[2], y[2], strict=True)]]

        def output(t):
            return "1" if t[0] == "slot" else t[1].split("/")[2]

        require(output(x) == output(y), "mixed variable types")
        if (x, y) not in assigned:
            assigned[x, y] = len(assigned)
            sorts.append("finite/"+output(x))
        slot = assigned[x, y]
        occurrences.append(slot+1)
        return ["parameter", slot]

    def edit(t):
        return "call", "edit", (parent(t["old"], n), term(t["replacement"]))

    pattern = visit(edit(a), edit(b))
    return dict(version=1, phase="before", headers=[1]*n, output=1, pattern=pattern,
                sorts=sorts, occurrences=occurrences)


def bind(body, graph):
    """Reconstruct on a fresh program. No source coordinates or answers."""
    args, keys, result = {}, {}, []

    def match(t, v):
        if t[0] == "parameter":
            return args.setdefault(t[1], v) == v
        return v[:2] == tuple(t[:2]) and len(v[2]) == len(t[2]) and all(
            match(i, j) for i, j in zip(t[2], v[2], strict=True))

    def build(t):
        if t[0] == "parameter":
            return build(args[t[1]])
        if t[0] == "slot":
            op, port, refs = "input//1/0", t[1]+1, ()
        else:
            op, port, refs = t[1], 0, tuple(map(build, t[2]))
        key = op, port, refs
        if key not in keys:
            result.append(dict(symbol=op, port=port, args=list(refs)))
            keys[key] = len(result)
        return keys[key]

    before, after = body["pattern"][2]
    if not match(before, parent(graph, len(body["headers"]))) or len(args) != len(body["sorts"]):
        return None
    build(after)
    return result


def induction(a, b, n, ancestors, *, composition=None, published=None, decisions=()):
    # Use the published wire encoder only for the outer digest.
    from python.compute.src.tddesc_compute.worker import digest as wire_digest
    require(a["parent"] != b["parent"] and set(a["roots"]).isdisjoint(b["roots"])
            and a["ancestor"] == b["ancestor"], "non-independent repairs")
    if ancestors:
        prior = ancestors[-1]
        for w in (a, b):
            require(prior["through"] < min(w["training"]) and set(prior["roots"]).isdisjoint(w["roots"])
                    and bind(prior["body"], w["predecessor"]) == w["old"], "unproved recursive repair")
    if composition is not None:
        a, b = (dict(w, replacement=composition) for w in (a, b))
    body = abstract(a, b, n)
    for w in (a, b):
        require(bind(body, w["old"]) is not None, "unbound repair variable")
    definition = wire_digest(body)
    keys = [q["definition"] for q in ancestors]
    require(definition not in keys, "repeated editor")
    through = max(a["settled"], b["settled"])
    require(published is None or published >= through, "early binding")
    claim = dict(definition=definition, parents=sorted((a["parent"], b["parent"])),
                 through=published or through, depth=len(ancestors)+1, prior=b["ancestor"],
                 lineage=[q["id"] for q in ancestors], definitions=keys,
                 roots=sorted(set(a["roots"]+b["roots"]+(ancestors[-1]["roots"] if ancestors else []))))
    for d in decisions:
        require(d["parent"] not in claim["parents"] and set(claim["roots"]).isdisjoint(d["roots"]),
                "dependent binding witness")
        claim["roots"] = sorted(set(claim["roots"]+d["roots"]))
        claim["parents"] = sorted(claim["parents"]+[d["parent"]])
    return dict(**claim, id="relation-editor/"+digest(claim), body=body)


def rebind(chain, x, index, old, tested, evaluate):
    graph = [dict(symbol="input//1/0", port=1, args=[])]
    alternatives = list(dict.fromkeys(map(tuple, x["images"])))
    if old is not None and tuple(old) not in alternatives:
        alternatives.append(tuple(old))
    without = old
    for i, rule in enumerate(chain):
        graph = bind(rule["body"], graph)
        if not graph:
            return None
        image = evaluate(x, index, graph)[1]
        if i == len(chain)-1:
            novel = tuple(image) not in alternatives
            return dict(id=rule["id"], definition=rule["definition"], depth=rule["depth"], graph=graph,
                        image=image, without=without, different=image != without, before=digest(alternatives),
                        after=digest(alternatives + ([tuple(image)] if novel else [])),
                        opportunity=tested != rule["id"] and novel)
        without = image
        if tuple(image) not in alternatives:
            alternatives.append(tuple(image))
    return None
