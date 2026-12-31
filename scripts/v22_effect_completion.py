"""Rebuild unanswered terminal phase commitments without using a successor."""
from collections import defaultdict
from functools import lru_cache

from scripts.v22_operational import digest, require
from scripts.v22_experiment_placements import placement_permitted, promote_replacement
from scripts.v22_placement_contexts import forecast_edits
from scripts.v22_step_readings import endpoint


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    src = "julia/TddESCat/src/"
    tags = {src+"EffectCompletion.jl": b"function complete_effect_task(",
            src+"OnlineDriver.jl": b"bind_effect_completion!(decision_record,",
            src+"ExperimentPayment.jl": b"qualified=T.qualified_effects(",
            src+"TddESCat.jl": b'include("EffectCompletion.jl")',
            "scripts/v22_search_experiments.py": b"completion.verify_order(",
            "scripts/v22_effect_completion.py": b"def verify_order(",
            "scripts/v21_effect_tasks.py": b"completion.baseline(",
            "scripts/v22_step_contract.py": b"fill_effects=effect_completion_supplied("}
    path = src+"OnlineSession.jl"
    files = snapshot(commit, set(tags) | {path})
    evidence = [tag in files.get(key, b"") for key, tag in tags.items()]
    evidence.append(b"using ..TddESCat: bind_effect_completion!" in files.get(src+"OnlineDriver.jl", b""))
    evidence.extend(tag in files.get(path, b"") for tag in (b"judge_completed_effect(", b"authorize_effect_completion("))
    require(all(evidence) or not any(evidence), "partial terminal effect consumer")
    if all(evidence) and b"push!(partitions," in files[src+"EffectCompletion.jl"]:
        return 2
    return all(evidence)


def sealed(body):
    return dict(body, seal=digest(body))


def baseline(task):
    if "completion" not in task:
        return task
    base = task["completion"]["baseline"]
    old = sealed(dict(scope=task["scope"], end_count=task["end_count"],
                      relations=[base["relation"]], trace=task["trace"]))
    require(old["seal"] == base["seal"], "changed original terminal obligation")
    return old


def remember(grants, order, receipt):
    if not receipt or receipt["boundary"] != "continuous":
        grants.clear()
        return
    issue = order.get("placements")
    if (not issue or not issue["complete"] or issue["control"] or issue["state"] != "checked"
            or not order["frontier"]["eligible"] or order["mode"] in ("no_retention", "shadow", "no_discovery")
            or not placement_permitted(order["mode"], issue)):
        return
    for p, r in zip(issue["rows"], receipt["placements"], strict=True):
        if ((p["path"] in ("trial", "reproof") or promote_replacement(order, p))
                and r["status"] == "supported" and r["equal"] is True
                and r["separation"] == "separate"):
            require(r["binding"] == p["binding"] and r["group"] is not None, "changed placement source")
            grants[p["binding"]] = dict(seal=order["seal"], event=receipt["event"], group=r["group"])


def complete(task, order, forecast, frame, grants, *, extensions=True):
    if (task["end_count"] is not None or len(task["relations"]) != 1
            or task["trace"]["reason"] != "observational"):
        return task
    relation = task["relations"][0]
    if relation != dict(phase=dict(kind="final", index=None), closed=True, full=False,
                        writes=[], holds=[], proofs=[], conflicts=[]):
        return task
    issue = order.get("placements")
    if (order["authority"] or order["mode"] in ("shadow", "no_retention", "no_discovery")
            or not issue or issue["state"] != "checked" or not issue["complete"] or issue["control"]
            or not placement_permitted(order["mode"], issue)
            or (issue.get("consumer") or {}).get("state") != "changed"):
        return task
    command, scope = order["selected"], task["scope"]
    require(command == forecast["command"] == scope["command"] and scope["before"] == order["before"]
            and list(frame.shape) == scope["extent"] and command[0] != 7
            and task["seal"] == digest({k: v for k, v in task.items() if k != "seal"}),
            "unbound terminal effect obligation")
    final = {(x, y): v for x, y, _, v in endpoint(forecast, frame)}
    if not final and forecast.get("expects_empty") is not True:
        return task
    consumer = forecast_edits(order["before"], command, True, issue["rows"])
    require(consumer == issue["consumer"], "incorrect prospective endpoint")
    providers, touched, items = [], defaultdict(list), []
    for p in issue["rows"]:
        if not p["use"]:
            continue
        law = issue["programs"][p["slot"]-1]
        require(p["sites"] and all(law[k] == p[k] for k in ("problem", "prior", "value")),
                "wrong effect target")
        opening = grants.get(p["ancestor"])
        if not opening or opening["event"] not in order["reads"]:
            return task
        providers.append(dict(binding=p["binding"], ancestor=p["ancestor"], **opening))
        for k, ref in zip(p["sites"], p["final"], strict=True):
            y, x = divmod(k-1, frame.shape[1])
            require(p["prior"] == int(frame[y, x]) != p["value"] and ref == final.get((x, y), p["prior"]),
                    "wrong original signed terminal answer")
            touched[p["slot"]].append(k)
            if ref != p["value"]:
                items.append((x, y, p["prior"], p["value"], p["binding"]))
    if not 0 < len(items) < frame.size:
        return task
    partitions, claimed = [], set()
    for slot, sites in sorted(touched.items()):
        law = issue["programs"][slot-1]
        targets, prior, value = law["targets"], law["prior"], law["value"]
        if targets != sorted(set(targets)) or claimed.intersection(targets) or not set(sites) <= set(targets):
            return task
        claimed.update(targets)
        image = {y*frame.shape[1]+x+1 for (x, y), v in final.items() if v == value and frame[y, x] == prior}
        protected = sorted(image.intersection(targets))
        added = sorted(set(targets)-image)
        if not added or not set(added) <= set(sites):
            return task
        if not protected:
            continue
        proof = law.get("contrast", {})
        if (not extensions or issue.get("version", 0) < 10 or proof.get("state") not in ("extension", "proved")
                or proof["foreign"] or (proof["state"] == "extension" and proof["reference"] != protected)
                or image != set(protected)
                or any((x, y) in final for y, x in (divmod(k-1, frame.shape[1]) for k in added))):
            return task
        partitions.append(dict(slot=slot, prior=prior, value=value, targets=targets[:], protected=protected, added=added))
    writes, proofs = [], []
    for x, y, a, b, ref in sorted(items):
        writes.append([x, y, a, b])
        if not proofs or proofs[-1]["proof"] != [ref]:
            proofs.append(dict(first=[x, y], proof=[ref]))
    link = dict(version=1, control=False, baseline=dict(seal=task["seal"], relation=relation),
                experiment=order["seal"], consumer=consumer["seal"], grants=providers)
    if partitions:
        link.update(version=2, partitions=partitions)
    return sealed(dict(scope=scope, end_count=None, trace=task["trace"], completion=link,
                       relations=[dict(relation, writes=writes, proofs=proofs)]))


def verify_order(decision, order, frame, grants, enabled):
    observed = decision.get("action_effect_task")
    if not enabled:
        require(not observed or "completion" not in observed, "retrofitted historical effect")
        return
    require(observed is not None, "missing original action effect consumer")
    original = baseline(observed)
    expected = complete(original, order, decision["adjacent_effect"]["forecast"], frame, grants, extensions=enabled == 2)
    require(digest(expected) == digest(observed), "missing or changed terminal effect resolution")


def payment(task, order, paid):
    issue = order["placements"]
    use = task["completion"]
    require(use["experiment"] == order["seal"] and use["consumer"] == issue["consumer"]["seal"]
            and [g["binding"] for g in use["grants"]] == issue["consumer"]["refs"],
            "changed terminal application")
    clients = []
    for p, result in zip(issue["rows"], paid["placements"], strict=True):
        if p["use"]:
            require(result["binding"] == p["binding"], "changed terminal settlement")
            if use["version"] == 2 and paid["boundary"] == "continuous":
                actual = result["actual"]
                require(len(actual) == len(p["sites"]), "missing terminal result")
                new = [i for i, v in enumerate(p["final"]) if v != p["value"]]

                def errors(v):
                    return None if v is None else sum(actual[i] != (v[i] if isinstance(v, list) else v) for i in new)

                result = dict(result, errors=dict(predicted=errors(p["value"]), original=errors(p["reference"]),
                              unchanged=errors(p["prior"]), latest=errors(p["latest"]), cold=errors(p["cold"]),
                              final=errors(p["final"]), domain_last=errors(p["domain_last"])))
            clients.append(result)
    require(clients, "empty terminal settlement")
    delta = None
    if paid["boundary"] != "continuous":
        status = "boundary"
    elif any(r["status"] == "withdrawn" for r in clients):
        status = "withdrawn"
    elif any(r["separation"] != "separate" or r["status"] == "unknown" for r in clients):
        status = "unknown"
    else:
        status = "supported" if all(r["status"] == "supported" and r["equal"] for r in clients) else "refuted"
        costs = [r["errors"] for r in clients]
        delta = {k: None if any(c[k] is None for c in costs) else sum(c[k]-c["predicted"] for c in costs)
                 for k in ("original", "unchanged", "latest", "domain_last", "final", "cold")}
    return dict(version=use["version"], control=False, baseline=use["baseline"]["seal"], status=status, delta=delta)


def grade_use(decision, order, paid, prior, data, event):
    from scripts.v14_public_prefix import receipt_boundary
    from scripts.v21_effect_tasks import grade

    contract = decision["action_effect_task"]
    report = payment(contract, order, paid)
    require(paid["event"] == event["event_id"], "crossed terminal outcome")
    task = baseline(contract) if report["delta"] is None else contract
    result, changes = grade(prior["frame"][-1], task["relations"], data["frame"], receipt_boundary(event, prior, data),
                            None, False)
    result.update(completion=report, seal=contract["seal"], event=event["event_id"])
    return result, changes


def verify_use(decision, order, paid, prior, data, event, check):
    task = decision.get("action_effect_task") or {}
    if "completion" in task:
        expected, _ = grade_use(decision, order, paid, prior, data, event)
        require(digest(expected) == digest(check["action_effect_task"]), "incorrect independent terminal judgment")
    else:
        require("completion" not in check.get("action_effect_task", {}), "unsolicited terminal payment")
