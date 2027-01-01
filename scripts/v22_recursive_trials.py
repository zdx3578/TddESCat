"""Audit recursive questions, their independent service and later rebinding."""
from functools import lru_cache

import numpy as np

from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, require
from scripts.v22_recursive_wholes import certificate, contrast, guard, interface, readings, substitutions


@lru_cache(maxsize=32)
def supplied(commit):
    from scripts.v22_capabilities import snapshot
    src = "julia/TddESCat/src/"
    tags = {src+"WholeTrial.jl": b"function proposal(",
            src+"ExperimentSearch.jl": b"T.RecursiveWholes.proposal(",
            src+"OnlineDriver.jl": b"TddESCat.RecursiveWholes.ballot(",
            src+"ExperimentPayment.jl": b"T.RecursiveWholes.retain!(",
            src+"ActionAgenda.jl": b"without_source(:whole_experiment)",
            src+"QuestionContracts.jl": b":whole_measured",
            "scripts/v22_search_experiments.py": b"whole_trials.propose("}
    files = snapshot(commit, tags)
    evidence = [tag in files.get(key, b"") for key, tag in tags.items()]
    require(all(evidence) or not any(evidence), "partial whole consumer")
    return all(evidence)


def restore(source, training, column, paths, budget):
    # Group replacements by their complete old and new readings. Preserve
    # jointly shared roles and all previously paid observations.
    members = sorted(set().union(*paths))
    data = readings(source, column)
    observed = [readings(s, column) for s in training]
    alternatives = {}
    for p in members:
        prior = source.prior[p-1]
        by_image = {}
        for i, key in data.items():
            if key != data[p] or source.prior[i-1] != prior or any(s.prior[i-1] != prior for s in training):
                continue
            image = tuple(grid.get(i) for grid in observed)
            if all(image):
                old = by_image.setdefault(image, i)
                if (i != p, i) < (old != p, old):
                    by_image[image] = i
        alternatives[p] = by_image
    order = sorted(members, key=lambda p: (len(alternatives[p]), p))
    # Enumerate only reachable residuals, retaining the cheapest binding.
    live = {(None,)*(2*len(training)): (0, ())}
    work = 0
    for slot in order:
        upcoming = {}
        for observed, (changes, prefix) in live.items():
            for tests, point in alternatives[slot].items():
                work += 1
                if work > budget:
                    return None
                row = list(observed)
                for i, prior in enumerate(row):
                    if slot in paths[i % 2]:
                        row[i] = tests[i//2] if prior is None else prior & tests[i//2]
                if any(s == frozenset() for s in row):
                    continue
                key = tuple(row)
                candidate = changes+int(point != slot), prefix+(point,)
                upcoming[key] = min(candidate, upcoming.get(key, candidate))
        live = upcoming
    viable = [rank for row, rank in live.items() if all(not (a & b) for a, b in zip(row[::2], row[1::2]))]
    if not viable:
        return None
    changed, best = min(viable)
    if not changed:
        return None
    binding = dict(zip(order, best, strict=True))
    return dict(paths=[[binding[p] for p in part] for part in paths], work=work,
                edits=[[p, v] for p, v in binding.items() if p != v])


def revisit(samples, frame, old, column, invalid):
    proofs, slots = old["proofs"], old["slots"]
    if (set(old["required"]) & invalid or proofs["grant"] in invalid
            or {proofs["compact"], proofs["raw"]} <= invalid):
        return None
    require([samples[i-1].event for i in slots] == old["sources"], "moved whole source")
    pos = old["source"]
    source = samples[pos-1]
    if old["status"] == "refuted":
        stage = "revised"
        fixed = restore(source, [samples[i-1] for i in slots[1:]], column, old["paths"],
                        source.prior.size*(len(samples)-slots[-1]+1))
        if fixed is None:
            return None
    else:
        if old["stage"] == "reused":
            return None
        stage = "reused"
        fixed = dict(paths=old["paths"], edits=[], work=0)
    if guard(source.prior, fixed["paths"]) != guard(frame, fixed["paths"]):
        return None
    return dict(**fixed, stage=stage, position=pos, parent=proofs["grant"], indices=slots,
                failure=old["failure"], method="expanded" if proofs["compact"] in invalid else "compact")


def propose(ledger, plan, samples, frame, commands, offer, groups, *, invalid=frozenset(), version=2):
    require(version in (1, 2), "unknown whole protocol")
    mode = plan["mode"]
    if (mode in ("no_discovery", "no_retention", "shadow") or plan["protection"]["remaining"] <= 1
            or not samples or groups.get(plan["before"]) is None or set(plan["reads"]) & invalid
            or (offer and offer["kind"] in ("prepare", "continue"))):
        return None
    latest = {tuple(sample.command): i for i, sample in enumerate(samples, 1)}
    best = winner = None
    for turn, c in enumerate(commands):
        c = tuple(c)
        if c[0] == 7 or c not in latest:
            continue
        for column in range(1, 4):
            old = ledger.get((c, column))
            trial = None
            if old and not (mode == "no_failure" and old["status"] == "refuted"):
                trial = revisit(samples, frame, old, column, invalid)
            if trial is None:
                if mode == "no_opportunity":
                    continue
                pos = latest[c]
                source = samples[pos-1]
                if len(source.words) < 3:
                    continue
                a = interface(source, column, budget=source.prior.size*(1+len(samples)-pos))
                choice = contrast(a) if a else None
                if not choice:
                    continue
                paths = [a.decompose(k) for k in choice[:2]]
                if guard(source.prior, paths) != guard(frame, paths):
                    continue
                trial = dict(stage="new", position=pos, paths=paths, parent=None, method="compact",
                             edits=[], work=0, indices=[pos], failure=None)
            sources = [samples[k-1].event for k in trial["indices"]]
            origins = [groups.get(e) for e in sources]
            if None in origins or len(set(origins)) != len(origins) or set(origins) & invalid:
                continue
            prior = guard(frame, trial["paths"])
            problem = digest([plan["anchor"], c, column, trial["paths"], prior])
            if problem in invalid or (trial["stage"] == "new" and old and old["problem"] == problem):
                continue
            score = (trial["stage"] == "new", trial["stage"] == "reused", sum(map(len, trial["paths"])), turn, column)
            if best is None or score < best:
                best = score
                winner = dict(version=version, **trial, problem=problem, command=list(c), column=column, sources=sources,
                              origins=origins, prior=prior)
    if winner is None:
        return None
    source = samples[winner["position"]-1]
    column = winner["column"]
    domain = interface(source, column)
    proof = certificate(source, column, domain, winner["paths"])
    if version == 2:
        proof["substitutions"] = substitutions(source, frame, column, domain, proof["retained"], winner["paths"])
    # Check the compressed forecast by expanding the original parameters.
    left, right = map(set, proof["outputs"])
    predicted = [bool(left), bool(right), bool(left & right)]
    abstracted = [bool(left), bool(right), bool(left and right)]
    require(predicted != abstracted, "uninformative whole probe")
    basis = dict(winner, proof=proof, predicted=predicted, abstracted=abstracted)
    if version == 2:
        losses = failed_exchanges(samples, winner, proof)
        basis["exchange_failures"] = losses
        blocked = {loss["position"] for loss in losses}
        use = next((item for item in proof["substitutions"] if item["active"] and item["position"] not in blocked
                    and (winner["method"] != "expanded" or item["raw_equal"])), None)
        basis["substituted_position"] = use["position"] if use else 0
        if use:
            child = [left, right]
            child[use["position"]-1] = set(use["output"])
            require([*map(bool, child), bool(set.intersection(*child))] == predicted,
                    "substitute changed the published promise")
    binding = digest([plan["before"], basis])
    return None if binding in invalid else dict(basis, binding=binding)


def probe_for(before, t):
    identity = ["whole_experiment", t["problem"], t["command"]]
    return dict(before=before, question=digest(["effect_discrimination", identity]),
                command=t["command"], problem=t["problem"], binding=t["binding"])


def admission(arb, plan, selected):
    offers = [(i, c) for i, c in enumerate(arb["candidates"], 1) if "whole_probe" in c]
    cuts = [r for r in (arb.get("source_replay") or {}).get("contrasts", []) if r["source"] == "whole_experiment"]
    require(len(offers) == len(cuts) == int("whole_trial" in plan), "unreplayed whole supplier")
    if not offers:
        return None
    i, offer = offers[0]
    cut, = cuts
    probe = probe_for(plan["before"], plan["whole_trial"])
    question = probe["question"]
    choice = cut["replay"]["choice"]
    without = list(action(choice["action"]))
    changed = selected != without
    changed_question = choice["question"] != arb["choice"]["question"]
    ranked = question in arb["ranking_ready"]
    served = question in arb["served"]
    require(cut["removed"] == [i] and cut["changed_command"] is changed
            and cut["changed_question"] is changed_question
            and offer["source"] == "effect_discrimination" and offer["reason"] == "test_whole_projection"
            and offer["subject"] == [probe["problem"]] and offer["control"] is False
            and offer["question"] == question and offer["whole_probe"] == probe
            and offer["ready"] is True and list(action(offer["action"])) == probe["command"]
            and (not served or ranked and selected == probe["command"]), "unbound recursive whole")
    return dict(question=question, ranked=ranked, served=served, without=without,
                changed=changed, changed_question=changed_question)


def measure(order, event, boundary, data, groups, prior):
    trial, issued = order["whole_trial"], order["whole_admission"]
    require(issued["question"] == probe_for(order["before"], trial)["question"]
            and (not issued["served"] or issued["ranked"] and trial["command"] == order["selected"])
            and set(trial["sources"]) <= set(order["reads"]) and event not in order["reads"]
            and [groups.get(ref) for ref in trial["sources"]] == trial["origins"]
            and guard(prior, trial["paths"]) == trial["prior"], "lost whole payment")
    group = groups.get(event)
    overlap = group is not None and any(groups.get(q) == group for q in order["reads"])
    separation = "overlap" if overlap else "unknown" if group is None or None in trial["origins"] else "separate"
    status = "unknown" if issued["served"] else "not_issued"
    failure = gain = None
    observed = {}
    supports = []
    if issued["served"] and boundary == "continuous":
        frames = [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]
        sample = original(dict(event_id=event, before_ref=order["before"]), order["selected"], prior.ravel(), frames)
        observed = readings(sample, trial["column"])
        rows = [frozenset.intersection(*(observed.get(p, frozenset()) for p in path)) for path in trial["paths"]]
        supports = [sorted(r) for r in [*rows, rows[0] & rows[1]]]
    actual = list(map(bool, supports))
    if supports and separation == "separate":
        gain = int(actual == trial["predicted"])-int(actual == trial["abstracted"])
        status = "supported" if actual == trial["predicted"] else "refuted"
        if status == "refuted":
            slots = [j+1 for j in (0, 1) if not actual[j]]
            failure = dict(layer="membership" if slots else "shared_witness", slots=slots,
                           affected=[trial["paths"][i-1] for i in slots] if slots else trial["paths"])
    result = dict(event=event, selected=order["selected"], binding=trial["binding"], problem=trial["problem"],
                  question=issued["question"], served=issued["served"], group=group, separation=separation,
                  status=status, actual=actual, supports=supports, failure=failure, gain=gain)
    require(trial["version"] in (1, 2), "unknown whole version")
    if trial["version"] == 2:
        result["substitutions"] = substituted(trial, prior, observed, separation, supports)
    return result


def retain(ledger, order, measured):
    receipt = measured.get("whole_trial")
    if measured["boundary"] != "continuous":
        ledger.clear()
    if not receipt or receipt["status"] not in ("supported", "refuted"):
        return
    trial = order["whole_trial"]
    key = tuple(trial["command"]), trial["column"]
    old = ledger.get(key)
    event = receipt["event"]
    require(receipt["served"] and event not in trial["sources"] and (not old or event != old["event"]) and
            (not trial["parent"] or old and old["proofs"]["grant"] == trial["parent"]), "expired whole")
    tag = "whole/use/"+digest([trial["binding"], event])
    proofs = dict(raw=tag+"/raw", compact=tag+"/compact", grant=tag+"/parent")
    required = [*trial["sources"], *trial["origins"], event, receipt["group"],
                order["seal"], trial["binding"], trial["problem"]]
    if trial["parent"]:
        required.append(trial["parent"])
    ledger[key] = dict(proofs=proofs, required=required, event=event, status=receipt["status"],
                       source=trial["position"], problem=trial["problem"], paths=trial["paths"],
                       sources=[*trial["sources"], event], slots=[*trial["indices"], len(order["reads"])],
                       failure=receipt["failure"], stage=trial["stage"])


def verify_service(decision, contract, event, check):
    order, payment = decision["search_experiment"], check["search_experiment"]
    probe = probe_for(event["before_ref"], order["whole_trial"])
    issued, receipt = order["whole_admission"], payment["whole_trial"]
    require(issued["served"] is True and issued["ranked"] is True and receipt["served"] is True
            and order["authority"] is False and receipt["binding"] == probe["binding"]
            and contract["source"] == "effect_discrimination" and contract["reason"] == "test_whole_projection"
            and contract["subject"] == [probe["problem"]] and contract["queries"] == []
            and contract["before_ref"] == order["before"] == payment["before"] == event["before_ref"]
            and contract["question"] == receipt["question"] == issued["question"] == probe["question"]
            and contract["whole_probe"] == probe and order["seal"] == payment["seal"]
            and contract["action"] == decision["action"] == event["action"]
            and receipt["problem"] == probe["problem"] and receipt["event"] == payment["event"] == event["event_id"]
            and list(action(event["action"])) == order["selected"] == receipt["selected"] == probe["command"],
            "unbound whole service")
    return (("resolved", "whole_measured") if receipt["status"] in ("supported", "refuted")
            else ("pending", "whole_unread"))


def counts(item):
    trial, issue, receipt = item["trial"], item["issued"], item["payment"]
    out = {"whole_proposed": 1, "whole_ranked": int(issue["ranked"]), "whole_served": int(issue["served"]),
           "whole_changed_command": int(issue["changed"]), "whole_changed_question": int(issue["changed_question"]),
           "whole_"+receipt["status"]: 1, "whole_column_"+str(trial["column"]): 1,
           "whole_"+trial["stage"]+"_offered": 1}
    if receipt["status"] in ("supported", "refuted"):
        out.update(whole_independent=1, whole_vs_abstracted=receipt["gain"])
        out["whole_"+trial["stage"]+"_"+receipt["status"]] = 1
        if receipt["failure"]:
            out["whole_failure_"+receipt["failure"]["layer"]] = 1
    for row in receipt.get("substitutions", []):
        name = "whole_exchange_"+row["status"]
        out[name] = out.get(name, 0)+1
    return out



@lru_cache(maxsize=32)
def trial_version(build):
    if not build or build == "build":
        return 2
    from scripts.v22_capabilities import snapshot
    name = "julia/TddESCat/src/RecursiveWholes.jl"
    code = snapshot(build, [name]).get(name, b"")
    if b"const VERSION=1\n" in code:
        return 1
    require(b"const VERSION=2\n" in code, "unknown whole trial version")
    return 2


def failed_exchanges(samples, winner, proof):
    losses = []
    def observed(paths, row):
        a,b = [frozenset.intersection(*(row.get(site, frozenset()) for site in path)) for path in paths]
        return [bool(a), bool(b), not a.isdisjoint(b)]
    for item in proof["substitutions"]:
        if not item["active"]:
            continue
        paths = winner["paths"].copy()
        paths[item["position"]-1] = item["sites"]
        for slot in winner["indices"][1:]:
            sample = samples[slot-1]
            if (guard(sample.prior, winner["paths"]) != winner["prior"]
                    or guard(sample.prior, [item["sites"]])[0] != item["prior"]):
                continue
            row = readings(sample, winner["column"])
            source = observed(winner["paths"], row)
            replacement = observed(paths, row)
            if source != replacement:
                losses.append(dict(position=item["position"], event=sample.event,
                                   original=source, replacement=replacement))
                break
    return losses


def substituted(trial, prior, observed, separation, supports):
    results = []
    for q in trial["proof"]["substitutions"]:
        paths = trial["paths"].copy()
        paths[q["position"]-1] = q["sites"]
        active = guard(prior, [q["sites"]])[0] == q["prior"]
        require(active == q["active"], "stale exchange")
        views = []
        withdrawn = any(r["position"] == q["position"] for r in trial["exchange_failures"])
        status = "outside" if not active else "withdrawn" if withdrawn else "unknown"
        if active and supports and not withdrawn:
            u, v = (frozenset.intersection(*(observed.get(k, frozenset()) for k in path)) for path in paths)
            views = [sorted(w) for w in (u, v, u & v)]
            if separation == "separate":
                status = "agrees" if list(map(bool, views)) == list(map(bool, supports)) else "differs"
        results.append(dict(position=q["position"], status=status, views=views))
    return results
