"""Independently replay a failed projection and its typed descendants."""
import numpy as np

from scripts import v22_experiment_transport as roles

from scripts.v22_operational import digest, require
from scripts import v22_experiment_scope as scoped, v22_trial_domains as domains
from scripts import v22_experiment_definitions as factors, v22_experiment_applications as consumer
from scripts.v22_read_requirements import evaluate, solve
from scripts import v22_experiment_products as product, v22_experiment_challenges as challenge

READ_BUDGET = 65536
COMMAND_BUDGET = 8 * READ_BUDGET


def operands(samples, current, command, width, ports, indices):
    table = np.empty((len(indices) + 1, len(ports)), dtype=np.uint8)
    static = np.asarray(ports, dtype=np.int64) - 1

    def fill(i, frame, c):
        table[i] = frame[static]
        if ports and ports[0] == 0:
            require(c[0] == 6, "unbound command projection")
            table[i, 0] = frame[c[2] * width + c[1]]

    for i, number in enumerate(indices):
        s = samples[number-1]
        fill(i, s.prior, s.command)
    fill(-1, current, command)
    return table


def bind(ports, data, old, cold, sources, answers):
    if old is not None:
        n = old["checked"]
        require(n < len(sources) and old["event"] in sources[n:]
                and old["support"] == digest([sources[:n], answers[:n]]), "detached previous recipe")
    if cold["status"] not in ("split", "agreed"):
        return None
    if old is not None and old["program"] and set(old["program"]["sites"]).issubset(ports):
        result = evaluate(old["program"], ports, data)
        if result[:-1] == answers:
            require(result[-1] in {v for v, _ in cold["counts"]}, "lost prior recipe")
            return dict(path="reuse", program=old["program"], value=result[-1])
    if cold["status"] != "agreed":
        return None
    result = evaluate(cold["program"], ports, data)
    require(result[:-1] == answers and result[-1] == cold["counts"][0][0], "recipe substitution failed")
    return dict(path="new" if old is None else "reproof", program=cold["program"], value=result[-1])


def reproduce(pool, history, choice, predictions, forecast, *, definitions=False, application_history=None,
              products=False, challenges=False, scopes=False, trial_reuse=False, transport=False):
    samples, command = pool.samples, pool.command
    prefix, fixed = pool.domain
    width = prefix.width
    seen = set(choice["sites"] if choice else [])
    if pool.offer:
        seen.update(1 + y * width + x for x, y in pool.offer["effect"]["members"])
    if predictions:
        for row in predictions["rows"]:
            seen.update(row["sites"])
    gaps = sorted((g for g in pool.gaps if seen.isdisjoint(g["sites"])), key=lambda g: g["sites"][0])
    if not gaps:
        return None
    ports = ([0] if command[0] == 6 else []) + sorted((1 + fixed).tolist())
    recent = next((s for s in reversed(samples) if list(s.command) == command), None)
    endpoint = {}
    if forecast is not None:
        require(list(forecast["command"]) == command, "wrong command for final endpoint")
        endpoint = {1 + y * width + x: v for phase, x, y, _, v in forecast["edits"] if not phase}
    covered = bool(endpoint) or (forecast is not None and forecast.get("expects_empty") is True)
    remaining = COMMAND_BUDGET
    matrices = {}

    def search(indices, answers, excluded):
        nonlocal remaining
        budget = min(remaining, READ_BUDGET)
        if budget == 0 or (len(ports)-len(excluded))*(len(indices)+1) > budget:
            return dict(budget=budget, status="incomplete" if budget else "deferred", spent=0, calls=0,
                        classes=None, solutions=None, counts=[], program=None)
        key = tuple(indices)
        if key not in matrices:
            matrices[key] = operands(samples, prefix.current, command, width, ports, indices)
        visible = [j for j, k in enumerate(ports) if k not in excluded]
        result = solve([ports[j] for j in visible], matrices[key][:, visible], answers, budget)
        remaining -= result["spent"] if result["status"] != "incomplete" else budget
        return dict(budget=budget, **result)

    numbers = {s.event: i for i, s in enumerate(samples, 1)}
    requests, pending, by_request = [], [], {}
    for g in gaps:
        sources, answers, sites = g["sources"], g["answers"], g["sites"]
        indices = [numbers[s] for s in sources]
        key = tuple(indices), tuple(answers)
        if key not in by_request:
            cold = search(indices, answers, [])
            requests.append(dict(indices=indices, answers=answers, cold=cold))
            by_request[key] = len(requests)
        index = by_request[key]
        old = None if pool.mode == "no_retention" else history.get((g["problem"], tuple(command)))
        trial = bind(ports, matrices.get(tuple(indices)), old, requests[index-1]["cold"], sources, answers)
        latest = None if recent is None else int(recent.windows[-1][sites[0]-1])
        issued = covered if application_history is not None else forecast is not None
        final = [endpoint.get(j, g["prior"]) for j in sites] if issued else None
        body = {k: v for k, v in g.items() if k != "answers"}
        if application_history is not None:
            body["explicit"] = covered and (forecast.get("expects_empty") is True or all(i in endpoint for i in sites))
        pending.append(dict(**body, index=index, origins=[pool.groups.get(s) for s in sources],
                            latest=latest, final=final, previous=old, trial=trial))
    applications, generated = [], []
    available = product.COMMAND_BUDGET
    contrast_budget = COMMAND_BUDGET
    scope_budget = COMMAND_BUDGET
    projection = dict(left=COMMAND_BUDGET, cache={}, proofs={})
    require(not transport or trial_reuse, "missing transport input")
    guard_budget = COMMAND_BUDGET
    require(not trial_reuse or scopes, "missing source projection")
    require(not scopes or challenges, "missing scope input")
    diagram = scoped.basis(pool) if scopes else None
    require(not challenges or products, "missing intervention input")
    require(not products or (definitions and application_history is not None), "missing product input")
    if definitions:
        for request in requests:
            key = tuple(request["indices"])
            if key not in matrices:
                matrices[key] = operands(samples, prefix.current, command, width, ports, key)
            applications.append(factors.rebuild(samples, command, ports, matrices[key], request))
            if products:
                plan = request["cold"]
                witness = (dict(program=plan["program"], value=plan["counts"][0][0])
                           if plan["status"] == "agreed" else None)
                canonical = factors.operand_image(ports, matrices[key], witness, applications[-1]["exact"],
                                                  request["answers"])
                result = product.problem(ports, matrices[key], request, applications[-1], canonical,
                                         min(available, product.READ_BUDGET))
                if result is not None:
                    available -= result["budget"] if result["status"] == "incomplete" else result["spent"]
                generated.append(result)
    masks, rows, by_mask = [], [], {}
    for p in pending:
        tests = []
        index = p["index"]
        request = requests[index-1]
        if p["trial"]:
            leaves = p["trial"]["program"]["sites"]
            for excluded in dict.fromkeys([(k,) for k in leaves] + [tuple(leaves)]):
                key = index, excluded
                if key not in by_mask:
                    result = search(request["indices"], request["answers"], excluded)
                    masks.append(dict(index=index, excluded=list(excluded), result=result))
                    by_mask[key] = len(masks)
                tests.append(by_mask[key])
        body = dict(**p, tests=tests)
        if definitions:
            data = matrices[tuple(request["indices"])]
            body["operand_image"] = factors.operand_image(ports, data, p["trial"], applications[index-1]["exact"],
                                                         request["answers"])
            if application_history is not None:
                body["application"] = consumer.forecast(ports, application_history, pool.mode, command, data,
                                                        request, applications[index-1], body, products=products,
                                                        joint=generated[index-1] if products else None,
                                                        diagram=diagram, trial_reuse=trial_reuse)
        if challenges:
            probe = challenge.solve(pool, ports, data, request, applications[index-1], body, contrast_budget)
            if probe:
                contrast_budget -= probe["spent"]
            body["challenge"] = probe
        if scopes:
            test = scoped.restrict(diagram, pool, ports, data, request, applications[index-1], body, scope_budget)
            if test:
                scope_budget -= test["spent"]
            body["scope"] = test
        if trial_reuse:
            guard = domains.obligations(body, ports, data, request["answers"], guard_budget)
            body["domains"] = guard
            if guard:
                guard_budget -= guard["spent"]
        if transport:
            body["transport"] = roles.forecast(projection, pool, application_history, request, body,
                                                applications[index-1], diagram)
        rows.append(dict(**body, binding=digest([samples[-1].event, command, request, body])))
    return dict(ports=ports, requests=requests, masks=masks, rows=rows, remaining=remaining,
                **({"definitions": applications} if definitions else {}), **({"products": generated} if products else {}),
                **({"basis": diagram} if scopes else {}))


def commitment(pool, history, choice, predictions, forecast, signed, *, definitions=False, application_history=None,
              products=False, challenges=False, scopes=False, trial_reuse=False, transport=False):
    data = (reproduce(pool, history, choice, predictions, forecast, definitions=definitions,
                      application_history=application_history, products=products, challenges=challenges, scopes=scopes,
                      trial_reuse=trial_reuse, transport=transport)
            if pool and pool.gaps else None)
    if data is None:
        require(signed is None, "unsolicited recursive evidence")
        return None
    require(isinstance(signed, dict), "missing recursive evidence")
    cost = signed.get("cost")
    require(isinstance(cost, dict) and set(cost) == {"elapsed_ns", "allocated", "compile_ns"} and
            all(type(v) is int and v >= 0 for v in cost.values()), "unpriced composition")
    expected = dict(version=1, control=False, **data, cost=cost)
    require(digest(expected) == digest(signed), "altered recursive solution")
    return expected


def measure(order, event, boundary, image, groups):
    claim = order["recursive"]
    group = groups.get(event)
    overlap = group is not None and any(groups.get(s) == group for s in order["reads"])
    ancestry = None
    if boundary == "continuous":
        missing_prefix = group is None or len(order["reads"]) < 2 or any(
            groups.get(r) is None for r in order["reads"][1:])
        ancestry = "overlap" if overlap else "unknown" if missing_prefix else "separate"
    restricted = scoped.separation(claim.get("basis"), order["reads"], event, boundary, groups)
    results = []
    for p in claim["rows"]:
        trial = p["trial"]
        request = claim["requests"][p["index"]-1]
        require(p["sources"] == [order["reads"][i] for i in request["indices"]] and
                p["origins"] == [groups.get(r) for r in p["sources"]], "detached recursive sources")
        status = "unknown" if trial else "unanswered"
        separation = errors = withdrawn = None
        actual = []
        if boundary == "continuous":
            missing = group is None or None in p["origins"]
            separation = "overlap" if overlap else "unknown" if missing else "separate"
            actual = [int(image[k-1]) for k in p["sites"]]
            cold = request["cold"]
            methods = dict(predicted=trial and trial["value"], original=p["reference"], unchanged=p["prior"],
                           latest=p["latest"], domain_last=request["answers"][-1],
                           cold=cold["counts"][0][0] if cold["status"] == "agreed" else None)
            errors = {k: None if v is None else sum(v != y for y in actual) for k, v in methods.items()}
            errors["final"] = None if p["final"] is None else sum(x != y for x, y in zip(p["final"], actual, strict=True))
            if trial and separation == "separate" and order["mode"] != "shadow":
                status = "refuted" if errors["predicted"] else "supported"
                if errors["predicted"]:
                    withdrawn = p["binding"]
        results.append(dict(binding=p["binding"], status=status, separation=separation, group=group,
                            actual=actual, errors=errors, withdrawn=withdrawn))
        if "application" in p:
            results[-1]["application"] = consumer.measure(p, actual, ancestry, order["mode"])
        if "challenge" in p:
            results[-1]["challenge"] = challenge.measure(p["challenge"], actual, ancestry, order["mode"])
        if "transport" in p:
            results[-1]["transport"] = roles.measure(p["transport"], actual, restricted or ancestry, order["mode"])
        if "scope" in p:
            results[-1]["scope"] = scoped.measure(p["scope"], actual, restricted, order["mode"])
    return results


def retain(history, order, paid, event):
    if order["mode"] in ("shadow", "no_retention", "no_discovery"):
        return
    claim = order["recursive"]
    for p, r in zip(claim["rows"], paid, strict=True):
        if r["status"] not in ("supported", "refuted"):
            continue
        key = p["problem"], tuple(order["selected"])
        require(history.get(key) == p["previous"], "expired recipe")
        answers = claim["requests"][p["index"]-1]["answers"]
        history[key] = dict(event=event, binding=p["binding"], status=r["status"], retired=r["withdrawn"],
                            checked=len(answers), support=digest([p["sources"], answers]),
                            program=p["trial"]["program"] if r["status"] == "supported" else None)
