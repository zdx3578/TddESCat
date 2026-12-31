"""Check the construction of a binding against the two original programs."""
from scripts.v22_factor_edits import abstract, bind, induction, term
from scripts.v22_factor_uses import conflict, evaluate, evaluate_mask
from scripts.v22_operational import digest, require


def ancestry(review, prior):
    if prior is None:
        return []
    return [review.rules[key] for key in review.rules[prior]["lineage"]+[prior]]


def register(review, schema, portable, link, rule, out):
    require(rule["id"] not in review.rules and all(link[k] == v for k, v in rule.items() if k != "body"),
            "unproved or repeated editor")
    review.rules[rule["id"]] = review.live[schema] = rule
    if portable:
        review.published[schema] = rule
    out.update(factor_learned=1, factor_recursive_editor=int(rule["depth"] > 1))


def verify_teaching(review, teaching, p, width, out):
    b = teaching["ticket"]
    schema, prior = p["schema"], b["ancestor"]
    portable = not (p.get("extension") or {}).get("ports")
    key = schema, prior
    a = review.latest.get(key)
    independent = a and a["parent"] != b["parent"] and set(a["roots"]).isdisjoint(b["roots"])
    if not independent:
        require(teaching["state"] == "waiting" and teaching["reason"] == ("overlap" if a else "source"),
                "missing independent parent")
        if not a or set(a["roots"]).isdisjoint(b["roots"]):
            review.latest[key] = b
        return
    chain = ancestry(review, prior)
    if chain:
        for w in (a, b):
            if min(w["training"]) <= chain[-1]["through"] or not set(w["roots"]).isdisjoint(chain[-1]["roots"]):
                require(teaching["state"] == "waiting" and teaching["reason"] == "dependent", "shared ancestor")
                review.latest[key] = b
                return
            require(bind(chain[-1]["body"], w["predecessor"]) == w["old"], "unproved parent")
    pattern = abstract(a, b, width)
    if any(bind(pattern, w["old"]) is None for w in (a, b)):
        roots = sorted(set(a["roots"]+b["roots"]))
        job = digest([schema, prior, a["parent"], b["parent"], a["settled"], b["settled"], roots])
        require(teaching["state"] == "binding" and teaching["job"] == job and teaching["left"] == a["parent"],
                "dropped or changed unbound edit")
        review.bindings.append((job, schema, a, b, width, p["index"], portable))
        out["factor_binding_demand"] += 1
    else:
        if teaching["state"] == "waiting":
            from python.compute.src.tddesc_compute.worker import digest as wire_digest
            require(teaching["reason"] == "unchanged" and wire_digest(pattern) in [q["definition"] for q in chain],
                    "suppressed eligible editor")
            review.latest[key] = b
            return
        require(teaching["state"] == "generated", "skipped common editor")
        register(review, schema, portable, teaching, induction(a, b, width, chain), out)
    del review.latest[key]


def substitute(program, operands):
    """Substitute both DAGs and rematerialize only live nodes, preserving shared edges."""
    seen, nodes = {}, []

    def write(t):
        if t[0] == "slot":
            symbol, port, args = "input//1/0", t[1]+1, ()
        else:
            symbol, port, args = t[1], 0, tuple(write(v) for v in t[2])
        key = symbol, port, args
        if key not in seen:
            nodes.append(dict(symbol=symbol, port=port, args=list(args)))
            seen[key] = len(nodes)
        return seen[key]

    parts = []
    for op in program:
        parts.append(term(operands[op["port"]-1]) if op["port"] else
                     ("call", op["symbol"], tuple(parts[i-1] for i in op["args"])))
    write(parts[-1])
    return nodes


def verify_binding(review, paid, at, enabled, out):
    if not enabled or not review.bindings:
        require(paid is None, "unsolicited binding")
        return
    entry = review.bindings.pop(0)
    job, schema, a, b, width, index, portable = entry
    require(paid and paid["id"] == job, "crossed binding queue")

    def check(state, *, core=None, proof=None, graphs=None, link=None):
        expected = dict(id=job, state=state, core=core or [], proof=proof, graphs=graphs or [], link=link)
        require(digest(expected) == digest(paid), "changed binding result")
        out["factor_binding_"+state] += 1

    if schema in review.live and review.live[schema]["id"] != b["ancestor"]:
        return check("superseded")
    samples = [(w, t) for w in (a, b) for t in w["training"]]
    operands = [w["replacement"] for w in (a, b)]
    tables, raw = [], []
    for w, t in samples:
        obs = review.witnesses[w["parent"]][t]
        inputs = [evaluate(obs["x"], index, g)[0] for g in operands]
        tables.append((inputs, obs["truth"]))
        view = dict(phase="before", domain=[len(obs["truth"]), 1], headers=[1, 1],
                    roles=[1, 2], inputs=inputs, complete=True)
        raw.append(dict(view=view, output=1, truth=obs["truth"]))
    core = conflict(tables)
    if core:
        return check("reading", core=core)
    proof = paid["proof"]
    require(proof and proof["signature"] == digest([raw, True])
            and proof["tested"] == proof["classes"]+proof["aliases"]-sum(
                1 for i, _ in enumerate(proof["programs"]) if i > 0)
            and all(all(evaluate_mask(v, graph) == truth for v, truth in tables) for graph in proof["programs"]),
            "incorrect binding evidence or invalid program")
    if proof["state"] == "pending":
        require(proof["continuation"], "lost binding frontier")
        review.bindings.append(entry)
        return check("pending", proof=proof)
    require(proof["state"] == "complete" and proof["continuation"] is None and proof["programs"],
            "unproved binding failure")
    graphs = []
    for program in proof["programs"]:
        graph = substitute(program, operands)
        held = [review.witnesses[w["parent"]][w["settled"]] for w in (a, b)]
        if graph not in graphs and all(evaluate(h["x"], index, graph)[0] == h["truth"] for h in held):
            graphs.append(graph)
    if len(graphs) != 1:
        return check("ambiguous" if graphs else "refuted", proof=proof, graphs=graphs)
    chain = ancestry(review, b["ancestor"])
    if chain:
        from python.compute.src.tddesc_compute.worker import digest as wire_digest
        body = abstract(dict(a, replacement=graphs[0]), dict(b, replacement=graphs[0]), width)
        if wire_digest(body) in [q["definition"] for q in chain]:
            return check("unchanged", proof=proof, graphs=graphs)
    rule = induction(a, b, width, chain, composition=graphs[0], published=at)
    link = {k: v for k, v in rule.items() if k != "body"}
    check("generated", proof=proof, graphs=graphs, link=link)
    register(review, schema, portable, link, rule, out)
