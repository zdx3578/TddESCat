"""Check the construction of a binding against the two original programs."""
from scripts.v22_factor_edits import abstract, bind, induction, term
from scripts.v22_factor_uses import conflict, evaluate, evaluate_mask, mask_inputs
from scripts import v22_binding_semantics as semantics
from scripts.v22_factor_implementations import link_for, portable_program
from scripts.v22_operational import digest, require


def ancestry(review, prior):
    if prior is None:
        return []
    return [review.rules[key] for key in review.rules[prior]["lineage"]+[prior]]


def register(review, schema, portable, link, rule, out):
    verified = link_for(review, schema, portable, rule)
    require(rule["id"] not in review.rules and digest({k: link[k] for k in verified}) == digest(verified),
            "unproved or repeated editor")
    if review.version >= 7:
        proof = verified["proof"]
        review.editor_paths[proof["usage"]] = proof["path_ids"]
        review.port_programs[rule["id"]] = portable
    review.rules[rule["id"]] = review.live[schema] = rule
    if portable:
        review.published[schema] = rule
    out.update(factor_learned=1, factor_recursive_editor=int(rule["depth"] > 1))


def verify_teaching(review, teaching, p, width, out):
    b = teaching["ticket"]
    schema, prior = p["schema"], b["ancestor"]
    portable = portable_program(review, p, b, width)
    key = schema, prior
    a = review.latest.get(key)
    if review.version >= 7:
        review.portability[b["parent"], b["settled"]] = portable
        if a and review.portability[a["parent"], a["settled"]] != portable:
            portable = False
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


def verify_binding(review, paid, at, enabled, out, order=None):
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
    current = review.version >= 6
    ports = list(review.binding_ports.get(job, ())) if current else []
    samples = [(w, t) for w in (a, b) for t in w["training"]]
    operands = [w["replacement"] for w in (a, b)]
    operands.extend([[dict(symbol="input//1/0", port=i, args=[])] for i in ports])
    def observation(w, t):
        # Later refinements append columns on the teacher. Restore exactly
        # the prefix of columns on which this application was taught.
        original = review.witnesses[w["parent"]][t]
        x = original["x"]
        count = width-(2*len(x["images"])-3)
        extra = x.get("extra", [])
        require(0 <= count <= len(extra), "missing historical binding ports")
        return dict(original, x=dict(x, extra=extra[:count]))

    tables, raw, observed = [], [], []
    for w, t in samples:
        obs = observation(w, t)
        inputs = [evaluate(obs["x"], index, g)[0] for g in operands]
        tables.append((inputs, obs["truth"]))
        observed.append(mask_inputs(obs["x"], index))
        view = dict(phase="before", domain=[len(obs["truth"]), 1], headers=[1]*len(inputs),
                    roles=list(range(1, len(inputs)+1)), inputs=inputs, complete=True)
        raw.append(dict(view=view, output=1, truth=obs["truth"]))
    core = conflict(tables)
    if core:
        if not current:
            return check("reading", core=core)
        before = after = semantics.fibre_check(tables)
        key = digest([job, order["build"], order["catalog"], ports, before["conflicts"]])
        checked = 0
        role = None
        for i in range(1, width+1):
            if i in ports:
                continue
            checked += 1
            extension = semantics.fibre_check([(columns+[v[i-1]], target)
                                               for (columns, target), v in zip(tables, observed, strict=True)])
            if extension["checked"] > before["checked"]:
                after, role = extension, i
                review.binding_ports[job] = ports+[i]
                review.bindings.append(entry)
                break
        return check("reading", core=core, proof=dict(key=key, ports=ports, before=before,
                                                      after=after, checked=checked, role=role))
    proof = paid["proof"]
    exact = current and not ports
    signature = digest([raw, True, semantics.LANGUAGE] if exact else [raw, True])
    if current:
        from scripts.v22_binding_frontier import Frontier
        if job not in review.binding_frontiers:
            review.binding_frontiers[job] = Frontier(tables, exact)
        review.binding_frontiers[job].verify(proof)
        if proof["state"] != "pending":
            del review.binding_frontiers[job]
    programs = proof["programs"]
    duplicates = len(programs)-(len({semantics.signature(g) for g in programs}) if exact else int(bool(programs)))
    require(proof and proof["signature"] == signature
            and proof["tested"] == proof["classes"]+proof["aliases"]-duplicates
            and all(all(evaluate_mask(v, graph) == truth for v, truth in tables) for graph in proof["programs"]),
            "incorrect binding evidence or invalid program")
    if proof["state"] == "pending":
        require(proof["continuation"], "lost binding frontier")
        review.bindings.append(entry)
        return check("pending", proof=proof)
    require(proof["state"] == "complete" and proof["continuation"] is None and proof["programs"],
            "unproved binding failure")
    graphs, owners = [], []
    held = [observation(w, w["settled"]) for w in (a, b)]
    for program in proof["programs"]:
        graph = substitute(program, operands)
        require(all(evaluate_mask(v, graph) == truth for v, (_, truth) in zip(observed, tables, strict=True)),
                "changed inlined program")
        if all(evaluate(h["x"], index, graph)[0] == h["truth"] for h in held):
            if graph not in graphs:
                graphs.append(graph)
            owners.append(graphs.index(graph)+1)
        else:
            owners.append(0)
    chosen = 0
    if current:
        classes, codes = semantics.verify_certificate(proof, tables, ports, owners, graphs)
        if exact and review.observe_binding is not None:
            # Export only reconstructed data from the independent replay.
            from copy import deepcopy
            review.observe_binding(*deepcopy((tables, proof)))
        out["factor_binding_graphs"] += len(graphs)
        out["factor_binding_classes"] += len(classes)
        out["factor_binding_aliases"] += len(graphs)-len(classes)
        if len(classes) > 1:
            semantics.remember(review, job, schema, a, b, width, portable, graphs, classes, codes, at)
            return check("ambiguous", proof=proof, graphs=graphs)
        if classes:
            chosen = semantics.representatives(graphs, classes)[0]-1
    elif len(graphs) > 1:
        return check("ambiguous", proof=proof, graphs=graphs)
    if not graphs:
        return check("refuted", proof=proof, graphs=graphs)
    chain = ancestry(review, b["ancestor"])
    if chain:
        from python.compute.src.tddesc_compute.worker import digest as wire_digest
        body = abstract(dict(a, replacement=graphs[chosen]), dict(b, replacement=graphs[chosen]), width)
        if wire_digest(body) in [q["definition"] for q in chain]:
            return check("unchanged", proof=proof, graphs=graphs)
    rule = induction(a, b, width, chain, composition=graphs[chosen], published=at)
    link = link_for(review, schema, portable, rule)
    check("generated", proof=proof, graphs=graphs, link=link)
    register(review, schema, portable, link, rule, out)
