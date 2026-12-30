"""External interpreter for a partial program retained on a prior public prefix."""
from scripts.v22_operational import digest, require
from scripts.v22_read_requirements import evaluate
from scripts.v22_experiment_definitions import operand_image
from scripts import v22_experiment_products as product, v22_trial_domains as domains
from scripts import v22_experiment_transport as roles


def applications(spec, trial, operands, cold):
    choices = []

    def add(kind, key, proof):
        if proof["eligible"] and proof["body"] is not None:
            program = dict(kind=kind, input=key, body=proof["body"])
            choices.append(dict(program=program, value=proof["local_value"], support=proof["eligible"]))

    for x in spec["ordered"]["trace"]:
        add("relation", x["depth"], x["proof"])
    for x in spec["inputs"]:
        add("factor", x["sites"][0], x["proof"])
    if trial and operands["eligible"] and cold["status"] == "agreed":
        program = dict(kind="expression", input=0, body=trial["program"])
        choices.append(dict(program=program, value=trial["value"], support=operands["eligible"]))
    return choices


def rebind(ports, spec, request, data, program):
    kind, arg, body = program["kind"], program["input"], program["body"]
    answers = request["answers"]
    if kind == "expression":
        if not set(body["sites"]).issubset(ports):
            return "missing"
        computed = evaluate(body, ports, data)
        if computed[:-1] != answers:
            return "conflict"
        value = computed[-1]
        keys = [tuple(int(x) for x in r) for r in data[:, [ports.index(k) for k in body["sites"]]]]
    else:
        if kind == "product":
            keys = product.rebind(arg, ports, data, answers)
            if keys is None:
                return "missing"
        elif kind == "factor":
            if arg not in ports:
                return "missing"
            keys = [(int(x),) for x in data[:, ports.index(arg)]]
        else:
            require(kind == "relation" and 0 < arg <= len(answers), "unknown terminal program")
            keys = [tuple(answers[i-j] if i >= j else -1 for j in range(1, arg+1)) for i in range(len(answers)+1)]
        rule = {tuple(k): v for k, v in zip(body["domain"], body["values"], strict=True)}
        require(len(rule) == len(body["domain"]), "repeated partial key")
        value = rule.get(keys[-1])
        if any(rule.get(k, y) != y for k, y in zip(keys[:-1], answers, strict=True)):
            return "conflict"
        if value is None:
            return "outside"
    support = [i for i in spec["exact"] if keys[i-1] == keys[-1]]
    if not support:
        return "unsupported"
    require(all(answers[j-1] == value for j in support), "unverified finite image")
    return dict(program=program, value=value, support=support)


def estimate(candidate):
    program = candidate["program"]
    kind, arg, body = program["kind"], program["input"], program["body"]
    if kind == "expression":
        return len(body["sites"]), len(body["ops"])
    return len(arg) if kind == "product" else arg if kind == "relation" else 1, len(body["domain"])


def eligible(granted, candidates):
    regular = [g for g in granted if "experiment" not in g["grant"]]
    if regular:
        return regular
    values = {p["value"] for p in candidates}
    if len(values) == 1:
        return regular
    return granted


def pick(granted, candidates):
    granted = eligible(granted, candidates)
    values = {x["value"] for x in granted or candidates}
    return next(iter(values)) if len(values) == 1 else None


def forecast(ports, history, mode, command, data, request, spec, row, *, products=False, joint=None,
             diagram=None, trial_reuse=False):
    old = None if mode == "no_retention" else history.get((row["problem"], tuple(command)))
    active, probes = [], []
    if old:
        n = old["checked"]
        require(old["event"] in row["sources"][n:] and
                old["support"] == digest([row["sources"][:n], request["answers"][:n]]), "orphaned use")
        for g in old["grants"]:
            require(g["event"] in row["sources"], "orphaned grant")
            check = rebind(ports, spec, request, data, g["program"])
            if isinstance(check, dict):
                state = "usable"
                if g.get("experiment"):
                    if diagram and (diagram["status"] != "reconstructed" or None in row["origins"]):
                        state = "unverified"
                    else:
                        state = domains.status(g["guard"], ports, data, request["answers"])
                if state == "usable":
                    active.append(dict(**check, grant=g))
                probes.append(dict(binding=g["binding"], state=state, value=check["value"]))
            else:
                probes.append(dict(binding=g["binding"], state=check, value=None))
    plan = request["cold"]
    witness = (dict(program=plan["program"], value=plan["counts"][0][0]) if plan["status"] == "agreed" else None)
    canonical = operand_image(ports, data, witness, spec["exact"], request["answers"])
    candidates = applications(spec, witness, canonical, plan)
    if joint:
        require(not candidates, "redundant product")
        for r in joint["alternatives"]:
            program = dict(kind="product", input=r["inputs"], body=r["proof"]["body"])
            candidates.append(dict(program=program, value=r["proof"]["value"], support=r["proof"]["eligible"]))
    values = sorted({p["value"] for p in candidates})
    cold = values[0] if len(values) == 1 else None
    families = []
    for kind in (("relation", "factor", "expression", "product") if products else ("relation", "factor", "expression")):
        branch = [p for p in candidates if p["program"]["kind"] == kind]
        others = [p for p in candidates if p["program"]["kind"] != kind]
        exempt = sorted({p["value"] for p in others})
        keep = pick([p for p in active if p["program"]["kind"] != kind], others)
        families.append(dict(kind=kind, image=sorted({p["value"] for p in branch}),
                             rows=sorted({j for p in branch for j in p["support"]}), without=exempt, retained=keep))
    shared = sorted(set(families[0]["rows"]).intersection(families[1]["rows"]))
    active = eligible(active, candidates)
    chosen = grant = None
    if pick(active, candidates) is not None:
        if active:
            chosen = min(active, key=estimate).copy()
            grant = chosen.pop("grant")
        else:
            selected = min(candidates, key=estimate)
            chosen = rebind(ports, spec, request, data, selected["program"])
            require(chosen == selected, "altered terminal selection")
    if grant:
        path = "reuse"
    elif chosen:
        path = "new" if not old or not old["authorized"] else "reproof"
    elif active or len(values) > 1:
        path = "split"
    elif row["trial"] or any(x["proof"]["local_value"] is not None for x in
                             spec["ordered"]["trace"]+spec["inputs"]):
        path = "unsupported"
    else:
        path = "unanswered"
    use = None if not chosen else dict(**chosen, identity=digest(chosen["program"]),
                                       sources=[row["sources"][i-1] for i in chosen["support"]])
    return dict(path=path, previous=digest(old) if old else None, probes=probes, cold=cold, use=use,
                values=values, families=families, shared=shared, canonical=canonical,
                revisit=old["event"] if old else None,
                ancestors=[*grant["ancestors"], grant["binding"]] if grant else [], control=False,
                **(dict(experiment=grant and grant.get("experiment"), guard=grant and grant.get("guard"))
                   if trial_reuse else {}))


def measure(row, actual, separation, mode):
    application = row["application"]
    use = application["use"]
    status = "unknown" if use else "unanswered"
    misses = cold = withdrawn = None
    if actual:
        if application["cold"] is not None:
            cold = sum(y != application["cold"] for y in actual)
        if use:
            misses = sum(y != use["value"] for y in actual)
            if separation == "separate" and mode != "shadow":
                status = "refuted" if misses else "supported"
                if misses:
                    withdrawn = row["binding"]
    return dict(status=status, separation=separation, misses=misses, cold=cold, withdrawn=withdrawn)


def next_grant(p, r, event):
    a = p["application"]
    if r["application"]["status"] == "supported":
        grant = dict(event=event, binding=p["binding"], ancestors=a["ancestors"], program=a["use"]["program"])
        if a.get("experiment"):
            grant.update(experiment=a["experiment"], guard=a["guard"])
        return grant
    if "experiment" not in a:
        return None
    if r.get("scope") and r["scope"]["verdict"] == "supported":
        experiment = "scope"
    elif not a["use"] and r.get("challenge") and r["challenge"]["verdict"] == "supported":
        experiment = "challenge"
    else:
        return None
    index = r[experiment]["survivor"]-1
    proof = p[experiment]["programs"][index]
    program = proof["program"]
    value, = program["body"]["values"]
    require(program["body"]["restricted"] and len(program["body"]["domain"]) == 1 and proof["support"]
            and r["actual"] and set(r["actual"]) == {value} and r["group"] and r["group"] not in p["origins"],
            "unbounded or unconfirmed trial")
    if a["use"] and a["use"]["value"] != value:
        return None
    if a["experiment"]:
        return dict(event=event, binding=p["binding"], ancestors=a["ancestors"],
                    program=a["use"]["program"], experiment=a["experiment"], guard=a["guard"])
    if not p["domains"] or p["domains"]["status"] != "checked":
        return None
    return dict(event=event, binding=p["binding"], ancestors=[], program=program, experiment=experiment,
                guard=p["domains"]["guards"][index])


def retain(history, order, paid, event):
    if order["mode"] in ("shadow", "no_retention", "no_discovery"):
        return
    claim = order["recursive"]
    for p, r in zip(claim["rows"], paid, strict=True):
        key = p["problem"], tuple(order["selected"])
        a, m = p["application"], r["application"]
        old = history.get(key)
        require((digest(old) if old else None) == a["previous"], "expired application")
        if m["status"] == "withdrawn":
            continue
        confirmed = m["status"] in ("supported", "refuted")
        retired = [u["binding"] for u in a["probes"] if u["state"] == "conflict" or
                   (u["value"] is not None and (any(y != u["value"] for y in r["actual"])
                   if "challenge" in p else m["status"] == "refuted"))]
        acquired = next_grant(p, r, event)
        grants = [g for g in old["grants"] if g["binding"] not in retired and
                  (not acquired or (g["binding"] not in acquired["ancestors"] and
                   ("experiment" not in a or g["program"] != acquired["program"])))] if old else []
        if acquired:
            grants.append(acquired)
        answers = claim["requests"][p["index"]-1]["answers"]
        roles.retain(history, p, r, answers, event, order["selected"])
        status = m["status"] if confirmed else "tested" if acquired else "restricted" if retired else "observed"
        authorized = confirmed or bool(acquired) or bool(old and old["authorized"])
        history[key] = dict(event=event, binding=p["binding"], status=status, authorized=authorized,
                            retired=retired, grants=grants, checked=len(answers), support=digest([p["sources"], answers]))
