"""Rebuild the editor and its bid from observations preceding arbitration."""
from scripts.v22_factor_edits import rebind
from scripts.v22_factor_implementations import legal, transfer_columns, transfer_shape
from scripts.v22_factor_uses import evaluate, unique
from scripts.v22_generated_routes import frozen_effects
from scripts.v22_operational import action, digest, require


def peers(samples, command, roots, groups, needed):
    used = set(roots)
    result = []
    for sample in reversed(samples):
        if tuple(sample.command) != command:
            continue
        group = groups.get(sample.event)
        if group is None or group in used or sample.event in used:
            continue
        used.update((group, sample.event))
        result.append(sample)
        if len(result) == needed:
            return result
    return None


def reissue(chain, inputs, columns=()):
    x = dict(images=inputs, extra=list(columns))
    result = rebind(chain, x, 2, inputs[1], None, evaluate)
    if not result or not result["different"]:
        return None
    outcomes = set(map(tuple, inputs))
    for i in range(1, len(chain)):
        outcomes.add(tuple(rebind(chain[:i], x, 2, inputs[1], None, evaluate)["image"]))
    require(result["opportunity"] == (tuple(result["image"]) not in outcomes), "wrong preimage")
    outcomes.add(tuple(result["image"]))
    return result, len(outcomes)-1


def propose(review, plan, samples, frame, commands, projections, offer, groups):
    mode, reads, anchor = plan["mode"], plan["reads"], plan["anchor"]
    if (mode in ("no_discovery", "no_retention", "shadow") or plan["protection"]["remaining"] <= 1
            or (offer and offer["kind"] in ("prepare", "continue"))):
        return None
    projections = {} if projections is None else projections
    view = frame.ravel().tolist()
    choice = best = None
    for schema, rule in review.published.items():
        headers = rule["body"]["headers"]
        program = review.port_programs.get(rule["id"], True)
        needed = transfer_shape(headers, program)
        roots = set(rule["roots"])
        history = [e for e in reads[1:] if e in roots]
        confirmations = [groups.get(e) for e in history]
        if (needed is None or rule["through"] >= 2*len(reads)
                or not history or None in confirmations or set(history+confirmations) != roots):
            continue
        chain = [review.rules[h] for h in rule["lineage"]]+[rule]
        for slot, c in enumerate(commands):
            command = list(c)
            problem = digest([anchor, command, rule["id"]])
            if not legal(c) or problem in review.examined:
                continue
            donors = peers(samples, c, roots, groups, needed)
            if not donors:
                continue
            events = [s.event for s in donors]
            if c not in projections:
                projections[c] = frozen_effects(samples, frame, command)
            initial = view.copy()
            for e in projections[c].values():
                if e["phase"] == 0:
                    for x, y in e["members"]:
                        initial[x+frame.shape[1]*y] = e["value"]
            reference = [list(map(int, s.windows[-1])) for s in donors]
            if reference[0] == initial:
                continue
            inputs = [initial, reference[0], view, *reference[1:]]
            extra = transfer_columns(program, plan, samples, inputs, groups, roots)
            if extra is None:
                continue
            columns, extra_events = extra
            evidence = unique(events+extra_events)
            origins = unique(evidence+[groups[e] for e in evidence])
            parent = digest([anchor, command, schema, origins])
            if any(parent in r["parents"] for r in chain):
                continue
            result = reissue(chain, inputs, columns)
            if not result:
                continue
            test, guaranteed = result
            image, old = test["image"], test["without"]
            sites = [i for i, (a, b) in enumerate(zip(image, old, strict=True), 1) if a != b]
            gaps = review.missing.get((anchor, c))
            failed = bool(mode != "no_failure" and gaps and any(
                not set(g["sites"]).isdisjoint(sites) for g in gaps["groups"]))
            opportunity = mode != "no_opportunity" and test["opportunity"]
            if not (opportunity or failed):
                continue
            work = (len(test["graph"])+len(columns))*len(initial)
            score = -guaranteed, work, slot
            if best is not None and score >= best:
                continue
            support = unique(history+evidence+([gaps["event"]] if failed else []))
            basis = dict(problem=problem, command=command, schema=schema, events=events, sources=support,
                         failed=failed, opportunity=opportunity, guaranteed=guaranteed, work=work,
                         sites=sites, parent=parent, id=test["id"], definition=test["definition"],
                         depth=test["depth"], graph=test["graph"], roles=digest(inputs),
                         prior=test["before"], after=test["after"], original=digest(initial),
                         without=digest(old), result=digest(image), predicted=[image[k-1] for k in sites],
                         removed=[old[k-1] for k in sites])
            if columns:
                basis.update(extension=dict(program=program, events=extra_events, columns=digest(columns)),
                             roles=digest([inputs, program, columns]))
            choice = dict(basis, binding=digest([plan["before"], basis]))
            best = score
    return choice


def probe_for(before, trial):
    identity = ["factor_experiment", trial["problem"], trial["command"]]
    return dict(before=before, question=digest(["effect_discrimination", identity]),
                command=trial["command"], problem=trial["problem"], binding=trial["binding"])


def admission(arb, plan, selected):
    offers = [(i, c) for i, c in enumerate(arb["candidates"], 1) if "factor_probe" in c]
    cuts = [c for c in (arb.get("source_replay") or {}).get("contrasts", []) if c["source"] == "factor_experiment"]
    require(len(offers) == len(cuts) == int("factor_trial" in plan), "unregistered or unreplayed factor bid")
    if not offers:
        return None
    probe = probe_for(plan["before"], plan["factor_trial"])
    question = probe["question"]
    index, offer = offers[0]
    cut = cuts[0]
    other = cut["replay"]["choice"]
    without = list(action(other["action"]))
    changed = selected != without
    changed_question = arb["choice"]["question"] != other["question"]
    ranked, served = question in arb["ranking_ready"], question in arb["served"]
    require(cut["removed"] == [index] and cut["changed_command"] is changed
            and cut["changed_question"] is changed_question
            and offer["source"] == "effect_discrimination" and offer["reason"] == "test_factor_program"
            and offer["subject"] == [probe["problem"]] and offer["control"] is False
            and offer["ready"] is True and offer["question"] == question and offer["factor_probe"] == probe
            and list(action(offer["action"])) == probe["command"] and "control_use" not in offer
            and not ({"generated_probe", "search_probe"} & offer.keys())
            and (not served or (ranked and selected == probe["command"] and question in arb["ready"])),
            "altered factor comparison")
    return dict(question=question, ranked=ranked, served=served, without=without,
                changed=changed, changed_question=changed_question)


def measure(order, event, boundary, data, groups):
    t, issue = order["factor_trial"], order["factor_admission"]
    group = groups.get(event)
    unknown = group is None or not t["sources"] or any(groups.get(e) is None for e in t["sources"])
    overlap = group is not None and any(groups.get(r) == group for r in order["reads"])
    separation = "overlap" if overlap else "unknown" if unknown else "separate"
    seen = issue["served"] and boundary == "continuous"
    actual = [int(v) for row in data["frame"][-1] for v in row] if seen else []
    truth = [actual[k-1] for k in t["sites"]] if seen else []
    key = digest(actual) if seen else None
    status = ("not_issued" if not issue["served"] else "unknown" if not seen or separation != "separate"
              else "supported" if key == t["result"] else "refuted")

    def errors(values):
        return sum(a != b for a, b in zip(truth, values, strict=True)) if seen else None

    return dict(event=event, selected=order["selected"], binding=t["binding"], problem=t["problem"],
                question=issue["question"], served=issue["served"], group=group, separation=separation,
                status=status, truth=truth, errors=errors(t["predicted"]), previous=errors(t["removed"]),
                exact=key == t["result"] if seen else None, removed=key == t["without"] if seen else None,
                original=key == t["original"] if seen else None)


def settle(review, order, payment, out):
    proposal, issue, receipt = order["factor_trial"], order["factor_admission"], payment["factor_trial"]
    out.update(factor_experiments=1, factor_ranked=int(issue["ranked"]), factor_served=int(issue["served"]),
               factor_changed_command=int(issue["changed"]), factor_changed_question=int(issue["changed_question"]))
    out["factor_trial_"+receipt["status"]] += 1
    if receipt["status"] not in ("supported", "refuted"):
        return
    require(proposal["problem"] not in review.examined and issue["served"] and receipt["separation"] == "separate"
            and proposal["id"] == review.published[proposal["schema"]]["id"], "repeated or stale factor test")
    review.examined.add(proposal["problem"])
    out.update(factor_trial_added=int(receipt["exact"] and not receipt["removed"]),
               factor_trial_lost=int(receipt["removed"] and not receipt["exact"]),
               factor_trial_cells=receipt["previous"]-receipt["errors"],
               factor_trial_vs_original=int(receipt["exact"])-int(receipt["original"]))


def verify_service(decision, contract, event, check):
    order, payment = decision["search_experiment"], check["search_experiment"]
    probe = probe_for(event["before_ref"], order["factor_trial"])
    issue, receipt = order["factor_admission"], payment["factor_trial"]
    require(issue["served"] is True and issue["ranked"] is True and receipt["served"] is True
            and order["authority"] is False and receipt["binding"] == probe["binding"]
            and contract["source"] == "effect_discrimination" and contract["reason"] == "test_factor_program"
            and contract["subject"] == [probe["problem"]] and contract["queries"] == []
            and contract["before_ref"] == order["before"] == payment["before"] == event["before_ref"]
            and contract["question"] == receipt["question"] == issue["question"] == probe["question"]
            and contract["factor_probe"] == probe and order["seal"] == payment["seal"]
            and contract["action"] == decision["action"] == event["action"]
            and receipt["problem"] == probe["problem"]
            and list(action(event["action"])) == order["selected"] == receipt["selected"] == probe["command"]
            and receipt["event"] == payment["event"] == event["event_id"], "unbound editor service")
    return (("resolved", "factor_measured") if receipt["status"] in ("supported", "refuted")
            else ("pending", "factor_unread"))
