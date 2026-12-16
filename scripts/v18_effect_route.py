"""Reconstruct pre-progress experimental routes from the original public projection."""

from scripts.v14_control_qualification import policy_suffix
from tests.bench.check_real_public import projection_guarantees
from tests.bench.v14_computation_process import action_key, canonical, response_context
from tests.bench.v14_policy_evidence import (
    observable_successor, projected_command_legal, projected_public_history, projected_state_observed,
    refutes_projected_scope, same_projected_input,
)


def concrete(command):
    aid, x, y = command
    return dict(id=aid, x=x, y=y) if aid == 6 else dict(id=aid)


def operation_and_action(cap):
    condition = cap["goal"]["condition"]
    if "route" in cap and cap["route"]["steps"]:
        return "route_observed_effect", concrete(cap["route"]["steps"][0]["action"])
    if cap["previous"] is None:
        return "prepare_observed_effect", condition["producer"]
    return "test_prepared_effect", condition["consumer"]


def served_experimental_starts(arbitration, proposals, selected, remaining):
    """Tie the rotation to actual planning tickets, independently of the winner's source."""
    starts = {key: p for key, p in proposals.items() if p["capability"]["previous"] is None}
    comparison = arbitration.get("comparison") or {}
    deadline = comparison.get("deadline")
    if not starts:
        if "deadline" in comparison:
            raise ValueError("An experimental continuation was counted as a fresh start")
        return None
    if (not deadline or type(deadline["remaining"]) is not int or deadline["remaining"] != remaining
            or len(deadline["rows"]) != len(starts) or {r["question"] for r in deadline["rows"]} != starts.keys()):
        raise ValueError("Experiment rotation lost an initial question or changed the dispatch budget")
    choice = arbitration["choice"]
    served = set(arbitration["served"])
    contracts = {c["question"]: c for c in selected}
    for row in deadline["rows"]:
        question = row["question"]
        proposal = starts[question]
        ticket = contracts.get(question)
        if ((question in served) != (ticket is not None)
                or ticket is not None and (ticket["capability"] != proposal["capability"]
                                           or ticket["action"] != choice["action"])):
            raise ValueError("Experimental service lacks the selected capability and command")
        service = ("not_served" if ticket is None else
                   "leader" if choice["question"] == question else "accompanying")
        if row["service"] != service or row["action"] != action_key(proposal["action"]):
            raise ValueError("A rotation assigned experimental credit to a different planning ticket")
    return deadline


def receipt_reads(row):
    witness = row.get("receipt_successor")
    if witness:
        for group in witness.get("partition", (witness,)):
            for source in group["sources"]:
                yield source["before"]
                yield source["event"]


def route_reads(cap):
    refs = list(cap["goal"]["reads"])
    if "route" not in cap:
        if cap["previous"] is not None:
            refs.append(cap["previous"])
    else:
        route = cap["route"]
        refs.extend(route["confirmed"])
        for step in route["steps"]:
            refs.extend(step["support_reads"])
            refs.extend(p["control_validation"]["event"] for p in step.get("control_proofs", ()))
            refs.extend(receipt_reads(step))
        if "live" in cap:
            for outcome in cap["live"]["outcomes"]:
                refs.extend(outcome["support_reads"])
                refs.extend(outcome["review_reads"])
                refs.extend(receipt_reads(outcome))
            refs.extend(r["event"] for r in cap["live"]["census"]["refuted"])
    return list(dict.fromkeys(refs))


def route_plan(proof, condition, remaining, *, level=0):
    """The producer is fixed. Subsequent commands minimize worst-case remaining steps."""
    inputs = proof["projected_inputs"]
    views = {v["id"]: v for v in inputs["views"]}
    menus = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
    root = frozenset(proof["belief"])
    action = tuple(action_key(condition["producer"]))
    consumer = action_key(condition["consumer"])
    contexts = {s: canonical([level, v["shape"], v["frame"], v["actions"]]) for s, v in views.items()}
    targets = {s for s, context in contexts.items() if context == condition["prepared"]
               and projected_command_legal(views[s], consumer)}
    work = sum(len(menu) for s, menu in menus.items() if s == 1 or s not in root)
    if (not root or any(contexts[s] != condition["origin"] for s in root)
            or action not in menus[1] and (menus[1] or 1 not in inputs["frontier"])
            or "joint_goal" in inputs or proof["goal"] != sorted(targets, key=str)
            or type(proof["max_work"]) is not int or proof["max_work"] != work + len(menus[1]) + 1):
        raise ValueError("Experimental route changed its observed preparation, origin or work limit")
    successors, ranks, missing, interrupted = projection_guarantees(proof, remaining=remaining)
    branches = successors(root, action)[0]
    if not branches:
        return "incomplete_root", []
    if len(branches) < 2:
        return "unsplit_root", []
    if not any(child <= targets for child in branches.values()):
        return "missing_demonstration", []
    if any(child not in ranks for child in branches.values()):
        if "prefix" in inputs and (interrupted or missing):
            return ("work_limit" if interrupted else "incomplete_route"), []
        return "no_common_route", []
    rank = 1 + max(ranks[child] for child in branches.values())
    if rank >= remaining:  # the final experimental command still needs one dispatch
        return "insufficient_budget", []

    def next_command(belief):
        if belief <= targets:
            return None
        for command in sorted(set.intersection(*(menus[s] for s in belief)), key=repr):
            outcomes = successors(belief, command)[0]
            if (outcomes and all(child in ranks for child in outcomes.values())
                    and 1 + max(ranks[child] for child in outcomes.values()) == ranks[belief]):
                return command
        raise ValueError("No common command for a claimed winning experimental branch")

    bindings = {(b["state"], tuple(b["action"])): b for b in inputs["bindings"]}
    pending, seen, steps = [(root, action, rank)], set(), []
    for belief, command, distance in pending:
        if (belief, command) in seen:
            continue
        seen.add((belief, command))
        outcomes = successors(belief, command)[0]
        choices = {label: next_command(child) for label, child in sorted(outcomes.items())}
        for label, following in choices.items():
            if following is not None:
                child = outcomes[label]
                pending.append((child, following, ranks[child]))
        for state in sorted(belief):
            binding = bindings[state, command]
            for edge in binding["edges"]:
                target, rule = edge["target"], edge["rule"]
                visible = {k: views[target][k] for k in ("frame", "shape", "actions")}
                label = canonical(visible)
                following = choices[label]
                follow = condition["consumer"] if following is None else concrete(following)
                successor = dict(visible, level=level, history_version=proof["versions"].get(f"public-history-state-{target}"),
                                 next_action=follow, prepares=following is None)
                refs = sorted({ref for r in binding["receipts"] if r["rule"] == rule for ref in r["reads"]})
                step = dict(before=state, after=target, action=list(command), rule=rule, expected=edge["expected"],
                            belief=sorted(belief), label=label, next_belief=sorted(outcomes[label]),
                            next_command=None if following is None else list(following), rank=distance,
                            support_reads=refs, successor=successor)
                if not isinstance(edge.get("control_proofs"), list) or "receipt_successor" not in edge:
                    raise ValueError("Experimental edge lost its original support")
                if edge["control_proofs"]:
                    if any(p["definition_version"] != proof["versions"][rule] for p in edge["control_proofs"]):
                        raise ValueError("Experimental route used another version's qualification")
                    step["control_proofs"] = edge["control_proofs"]
                if edge["receipt_successor"] is not None:
                    witness = edge["receipt_successor"]
                    if (witness["after"] != visible["frame"] or witness["next_actions"] != visible["actions"]
                            or witness["context"] != contexts[state] or witness["action"] != concrete(command)
                            or witness["before"] != views[state]["frame"] or witness["history"] != views[state]["history"]):
                        raise ValueError("Experimental route changed the original successor witness")
                    step["receipt_successor"] = witness
                steps.append(step)
    return None, steps


def route_branch(steps, observed):
    """A public answer selects one continuation, even when many original edges produced it."""
    label = canonical(observed)
    head = steps[0]
    matches = [s for s in steps if s["belief"] == head["belief"] and s["action"] == head["action"]
               and s["label"] == label]
    if not matches:
        return None
    first = matches[0]
    if any(any(s[k] != first[k] for k in ("next_command", "next_belief")) for s in matches):
        raise ValueError("Indistinguishable answers cannot select different experimental branches")
    if first["next_command"] is None:
        return []
    suffix = policy_suffix(steps, first["next_belief"], first["next_command"])
    if not suffix or suffix[0]["rank"] >= head["rank"]:
        raise ValueError("Experimental continuation lost its remaining policy")
    return suffix


def route_outcome(cap, event, prior, response):
    from scripts.v14_public_validation import transition_condition_continuous

    route, condition = cap["route"], cap["goal"]["condition"]
    path = route["confirmed"]
    if (event["action"] != operation_and_action(cap)[1] or len(path) != len(set(path))
            or not set(path + [event["event_id"]]).isdisjoint(cap["goal"]["reads"])
            or event["event_id"] in path or (path[-1] if path else None) != cap["previous"]
            or (path and path[-1] != event["before_ref"])
            or not path and response_context(prior) != condition["origin"]):
        raise ValueError("Experimental route lost its original command, chronology or demonstration")
    if response["state"] != "NOT_FINISHED" or not transition_condition_continuous(event, prior, response):
        return "effect_boundary", None
    if not route["steps"]:
        if not path or response_context(prior) != condition["prepared"]:
            raise ValueError("The final experiment has no confirmed preparation")
        if response_context(response) != condition["expected"]:
            return "effect_mismatch", None
        return ("effect_repeated" if len(path) == 1 else "effect_transferred"), None
    suffix = route_branch(route["steps"], observable_successor(response))
    if suffix is None or (not suffix) != (response_context(response) == condition["prepared"]):
        return "effect_mismatch", None
    successor = dict(route, steps=suffix, confirmed=path + [event["event_id"]])
    return ("effect_routed" if suffix else "effect_prepared"), successor


def qualification_change(steps, ledger):
    from scripts.v14_public_validation import active_effect_control

    for step in steps:
        for port in step.get("control_proofs", ()):
            evidence = ledger.get((port["definition"], port["qualification"]))
            current = active_effect_control(evidence)
            pending = []
            for dep in port["output_reads"]:
                loss = ledger.get((dep["definition"], dep["scope"]))
                if loss and (not current or loss["sequence"] > current["sequence"]):
                    pending.append(dict(dep, event=loss["event"], query=loss["query"]))
            if current != port["control_validation"] or pending:
                withdrawn = evidence["event"] if evidence and evidence["status"] == "refuted" else None
                return dict(state=step["before"], action=step["action"], proof=port, current=current,
                            refutations=pending, withdrawal=withdrawn)
    return None


def changed_receipt(steps, event, visits, receipt):
    from scripts.v14_public_validation import transition_condition_continuous

    for step in steps:
        witness = step.get("receipt_successor")
        if not witness:
            continue
        history, sources, labels = witness["history"], [], set()
        for ref in visits.get(witness["context"], ()):
            earlier, result = receipt(ref)
            if earlier["sequence"] >= event["sequence"] or earlier["action"] != witness["action"]:
                continue
            before = earlier["before_ref"]
            _, origin = receipt(before)
            if (origin["game_id"] != witness["game"] or observable_successor(origin)["frame"] != witness["before"]
                    or projected_public_history(before, len(history), receipt) != history):
                continue
            sources.append(dict(before=before, event=ref))
            observed = observable_successor(result)
            labels.add(canonical(observed) if result["state"] == "NOT_FINISHED"
                       and transition_condition_continuous(earlier, origin, result)
                       and observed["shape"] == step["successor"]["shape"] else None)
        required = {canonical({k: row[k] for k in ("frame", "shape", "actions")})
                    for row in witness.get("partition", ())} or {step["label"]}
        if required != labels or not all(r in sources for r in witness["sources"]):
            return dict(state=step["before"], action=step["action"], witness=witness, current=sources or None)
    return None


def check_binding_change(reason, change, ranking, heads, receipt_checker):
    census, outcomes = change["census"], change["outcomes"]
    command = concrete(heads[0]["action"])
    def key(row):
        return row["rule"], canonical(row["expected"])
    candidates = {key(row) for row in ranking}
    admitted = {key(row) for row in outcomes}
    excluded = {r["rule"] for r in census["refuted"]}
    if (census["candidates"] != ranking or not admitted <= candidates
            or any(not any(r["rule"] == row["rule"] and r["mechanism"] == row["mechanism"]
                           for r in ranking) for row in census["refuted"])
            or not census["unresolved"] and admitted != {c for c in candidates if c[0] not in excluded}):
        raise ValueError("Experimental route changed its current public alternatives")
    partitions = []
    for row in outcomes:
        witness = row["receipt_successor"]
        if witness:
            receipt_checker(witness, command)
            if witness.get("partition"):
                partitions.append(witness["partition"])
            if (witness["after"], witness["next_actions"]) != (row["frame"], row["actions"]):
                raise ValueError("Experimental route substituted a different current successor")
    if reason == "live_successor_unproved":
        if outcomes and not census["unresolved"]:
            raise ValueError("A complete live projection was declared unproved")
        return
    if (census["unresolved"] or not outcomes
            or any(p != census.get("partition") for p in partitions)
            or bool(partitions) != bool(census.get("partition"))):
        raise ValueError("A claimed change has no complete live projection")

    def signature(row, visible):
        witness = row.get("receipt_successor") or {}
        partition = None
        if witness.get("partition"):
            labels = sorted(canonical({k: g[k] for k in ("frame", "shape", "actions")}) for g in witness["partition"])
            partition = [witness["source"], witness["context"], witness["history"], labels]
        return canonical([row["rule"], row["expected"], visible["frame"], visible["shape"], visible["actions"],
                          row.get("control_proofs", []), partition])

    matches = {signature(r, r) for r in outcomes} == {signature(s, s["successor"]) for s in heads}
    if matches != (reason is None):
        raise ValueError("Experimental route acceptance disagrees with its current alternatives")


def live_support(binding, head, proof, event, receipt, history_version, refutations):
    """Link this dispatch's alternatives and exclusions to their earlier public evidence."""
    from scripts.v14_public_validation import transition_condition_continuous

    census = binding["census"]
    command = concrete(head["action"])
    _, prior = receipt(event["before_ref"])
    state = next(v for v in proof["projected_inputs"]["views"] if v["id"] == head["before"])
    scope = dict(state, action=command, game=prior["game_id"], level=prior["levels_completed"],
                 history_version=history_version)
    if not projected_state_observed(state, event["before_ref"], prior, receipt):
        raise ValueError("Current experimental step lost its visible input or history")
    def refuted(ref, row):
        fact = refutations.get(ref)
        if (not fact or receipt(ref)[0]["sequence"] >= event["sequence"]
                or any(fact[k] != scope[k] for k in ("game", "level", "action"))
                or not any(same_projected_input(s, scope) and s["versions"].get(row["rule"]) == row["mechanism"]
                           for s in fact["scopes"])):
            raise ValueError("Experimental exclusion lost the original contradictory reading")
    for row in census["refuted"]:
        refuted(row["event"], row)
    for row in binding["outcomes"]:
        output = {k: row[k] for k in ("frame", "shape", "actions")}
        source = next(c for c in census["candidates"] if c["rule"] == row["rule"] and c["expected"] == row["expected"])
        if (row["review_reads"] != sorted(set(row["review_reads"]))
                or any(p["definition_version"] != source["mechanism"] for p in row["control_proofs"])
                or any(refutes_projected_scope(f, scope, row["rule"], source["mechanism"], output)
                       for f in refutations.values())):
            raise ValueError("Experimental outcome changed its active version or reused a counterexample")
        for ref in row["review_reads"]:
            refuted(ref, source)
        witness, refs = row["receipt_successor"], row["support_reads"]
        if witness:
            if (witness["context"] != response_context(prior) or witness["cutoff"] != event["sequence"]
                    or witness["history"] and state["history"][-len(witness["history"]):] != witness["history"]
                    or refs != sorted(set(receipt_reads(row))) or not row["control_proofs"]
                    or any(p["control_validation"]["event"] != witness["source"] for p in row["control_proofs"])):
                raise ValueError("Live successor changed the proof cutoff, scope or comparable receipts")
            continue
        pairs = set()
        for ref in refs:
            trial, after = receipt(ref)
            before_ref = trial["before_ref"]
            if trial["sequence"] >= event["sequence"] or trial["action"] != command or before_ref not in refs:
                continue
            _, before = receipt(before_ref)
            if (trial["completion"] == "confirmed" and before["game_id"] == scope["game"]
                    and before["levels_completed"] == scope["level"] and after["state"] == "NOT_FINISHED"
                    and projected_state_observed(state, before_ref, before, receipt)
                    and transition_condition_continuous(trial, before, after) and observable_successor(after) == output):
                pairs.update((before_ref, ref))
        if not pairs or sorted(pairs) != refs:
            raise ValueError("Experimental branch lost or substituted its matching receipt pair")


def checked_live_route(cap, proof, rejected, ranking, event, prediction, *, history_version, receipt,
                       visits, ledger, decision_at, receipt_checker, refutations):
    from scripts.v14_public_validation import checked_projected_effect_steps

    steps = cap["route"]["steps"]
    if not steps:
        if rejected:
            raise ValueError("A confirmed final input lost its experimental command")
        return
    head = steps[0]
    heads = [s for s in steps if s["rank"] == head["rank"]]
    versions = proof["versions"]
    observed = ranking.get(tuple(head["action"]))
    reason = rejected.get("reason")
    change = rejected.get("change")
    expected = {s: versions[f"public-history-state-{s}"] for s in head["belief"]
                if f"public-history-state-{s}" in versions and versions[f"public-history-state-{s}"] != history_version}
    if expected:
        if reason != "public_history_changed" or not any(
                change == dict(state=s, version=v, current=history_version) for s, v in expected.items()):
            raise ValueError("Route lost the historical distinction required by its next command")
        return
    if reason == "projected_receipt_successor_changed":
        if not change or change != changed_receipt(steps, event, visits, receipt):
            raise ValueError("No changed public successor for an experimental route")
        return
    if reason == "dependency_changed":
        source = change["source"]
        keys = {(s["before"], tuple(s["action"])) for s in steps}
        dependencies = {r for t in proof["transitions"] if (t["state"], tuple(t["action"])) in keys for r in t["reads"]}
        visible = {c["mechanism"] for rows in ranking.values() for c in rows if c["rule"] == source}
        if (source not in dependencies or versions[source] != change["version"] or change["current"] == change["version"]
                or visible and visible != {change["current"]}):
            raise ValueError("Declined route has no matching changed dependency")
        return
    difference = qualification_change(steps, ledger)
    if difference:
        if reason != "projected_effect_qualification_changed" or change != difference:
            raise ValueError("Route failed to retire the changed typed output")
        return
    if observed is None:
        if reason != "live_binding_unproved" or change:
            raise ValueError("Experimental command has no current ranked binding")
        return
    binding = change if rejected else cap.get("live")
    if not binding or rejected and reason not in ("live_successor_unproved", "frame_patch_changed"):
        raise ValueError("Experimental continuation lacks a live recheck")
    check_binding_change(reason, binding, observed, heads, receipt_checker)
    live_support(binding, head, proof, event, receipt, history_version, refutations)
    if rejected:
        return
    if any(not any((r["rule"], r["mechanism"], r["expected"]) ==
            (s["rule"], versions[s["rule"]], s["expected"]) for r in observed) for s in heads):
        raise ValueError("An experimental continuation changed its current alternatives or rejection")
    # Ordinary projected checks use the actual forecast reads for a selected
    # experiment. For other offers only the declared preparation is checked.
    checked_projected_effect_steps(steps, prediction, event, ledger, decision_at, include_head=True,
                                   receipt_checker=receipt_checker, declared_reads=route_reads(cap))


def checked_routes(expected, pending_proof, decision, event, remaining, scopes, prediction, evidence, *, level=0):
    """Rebuild all opportunities before matching the candidates selected by the arbiter."""
    arb = decision["task_arbitration"]
    rejected = arb.get("effect_route_rejections")
    if not isinstance(rejected, list):
        raise ValueError("Missing experimental route rejection register")
    declines = {(r["definition"], r["previous"]): r for r in rejected}
    if len(declines) != len(rejected):
        raise ValueError("Repeated experimental rejection")
    if not expected and not declines:
        return {}
    ranking = {tuple(action_key(c["action"])): c["projected_sources"] for c in decision["candidates"]}
    offered = {p["capability"]["goal"]["definition"]: p["capability"]
               for p in arb["candidates"] if "route" in (p.get("capability") or {})}
    proofs = {}
    for definition, cap in list(expected.items()):
        goal, previous = cap["goal"], cap["previous"]
        condition = goal["condition"]
        fresh = previous is None
        if fresh:
            if ("chain" in goal or "rebound" in condition or "use_history" in condition or remaining <= 2
                    or not ranking.get(tuple(action_key(condition["producer"])))):
                continue
        elif "route" not in cap:
            continue
        denial = declines.pop((definition, previous), {})
        proposal = offered.get(definition, {})
        digest = (denial or proposal.get("route", {})).get("proof")
        proof = arb.get("planning_proofs", {}).get(digest) if fresh else pending_proof
        if not proof or digest != canonical(proof):
            raise ValueError("Experimental route lost its original planning proof")
        if fresh:
            reason, steps = route_plan(proof, condition, remaining, level=level)
            cap = dict(cap, route=dict(root_command=event["command_ref"], confirmed=[], steps=steps, proof=digest))
        else:
            steps = cap["route"]["steps"]
            reason = ("refined_effect_history" if condition["prepared"] in scopes else
                      "insufficient_budget" if steps and steps[0]["rank"] >= remaining else None)
        if reason:
            if denial != dict(definition=definition, previous=previous, proof=digest, reason=reason):
                raise ValueError("A declined experimental route changed its guarantee or required budget")
        else:
            if steps and not denial:
                cap = dict(cap, live=proposal.get("live"))
            checked_live_route(cap, proof, denial, ranking, event, prediction, **evidence)
        if denial:
            if not fresh:
                del expected[definition]
        else:
            expected[definition] = cap
            proofs[definition] = proof
    if declines:
        raise ValueError("Declined an experimental route outside the frozen opportunities")
    return proofs
