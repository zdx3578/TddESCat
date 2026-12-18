"""Reconstruct planned, nominated, dispatched and reused family policies separately."""

from tests.bench.v14_computation_process import action_key, canonical


def replay_tree(nodes, proof, successors):
    if not nodes:
        return None, False
    states, goals = set(proof["states"]), set(proof["goal"])
    boundary = proof.get("projected_inputs", {}).get("contact_boundary")
    seen, ranks, valid = set(), {}, {}
    for i, node in enumerate(nodes, 1):
        belief, command = frozenset(node["belief"]), node["action"]
        edges = {b["label"]: b["child"] for b in node["branches"]}
        if (not belief or not belief <= states or len(belief) != len(node["belief"])
                or len(edges) != len(node["branches"]) or any(type(k) is not int or not 1 <= k < i for k in edges.values())
                or (command is None) != (not edges)):
            raise ValueError("Family policy has a missing, repeated or cyclic branch")
        seen.update(edges.values())
        reads = node["dependencies"]
        ok = all(proof["versions"].get(k) == v for k, v in reads.items())
        ranks[i] = 0 if not edges else 1 + max(ranks[k] for k in edges.values())
        if boundary is not None:
            for state in belief:
                row = boundary["rows"][state - 1]
                ok &= row["maintain"] is True and (command is not None or row["settled"] is True)
        if command is None:
            valid[i] = ok and belief <= goals
            continue
        expected, sources = successors(belief, tuple(command))
        valid[i] = bool(ok and expected and edges.keys() == expected.keys() and sources <= reads.keys() and all(
            valid[k] and expected[label] == set(nodes[k-1]["belief"]) and
            nodes[k-1]["dependencies"].items() <= reads.items() for label, k in edges.items()))
    if seen != set(range(1, len(nodes))):
        raise ValueError("Unreachable policy nodes")
    return ranks[len(nodes)], valid[len(nodes)] and set(nodes[-1]["belief"]) == set(proof["belief"])


def check_diagnosis(result, proof, successors, ranks):
    """Derive every observable split from separate roots, retaining their original indices."""
    inputs = proof.get("projected_inputs", {})
    deadline = inputs.get("prefix", {}).get("depth")
    if deadline is not None and (type(deadline) is not int or deadline < 0):
        raise ValueError("Invalid common-policy horizon")
    if result["status"] == "work_limit":
        if "diagnosis" not in result or result["diagnosis"] is not None:
            raise ValueError("An interrupted search cannot certify its alternatives")
        return deadline
    roots = sorted(proof["belief"], key=repr)
    menus = {r["state"]: set(map(tuple, r["actions"])) for r in proof["enabled"]}
    experiments, rejected = [], []
    if not set(roots) <= set(proof["goal"]):
        for action in sorted(set.intersection(*(menus[s] for s in roots)), key=repr):
            outcomes = [successors([s], action)[0] for s in roots]
            if not all(outcomes):
                rejected.append(list(action))
                continue
            branches = []
            for label in sorted(set().union(*outcomes)):
                survivors = [i for i, out in enumerate(outcomes, 1) if label in out]
                states = frozenset().union(*(out.get(label, ()) for out in outcomes))
                branches.append(dict(label=label, survivors=survivors, states=sorted(states, key=repr),
                                     rank=ranks.get(states)))
            experiments.append(dict(action=list(action), branches=branches,
                                    worst=max(len(b["survivors"]) for b in branches)))
    expected = dict(deadline=deadline, frontier=sorted(set(inputs.get("frontier", ())), key=repr),
                    rejected=rejected, experiments=experiments)
    if canonical(result.get("diagnosis")) != canonical(expected):
        raise ValueError("Changed the common-policy deadline, unresolved actions or observable branches")
    return deadline


def check_comparison(result, proof, successors, ranks, missing, interrupted, *, require_diagnosis=False):
    prior, valid = replay_tree(result["prior"], proof, successors)
    status = result["status"]
    deadline = None
    if require_diagnosis or "diagnosis" in result:
        deadline = check_diagnosis(result, proof, successors, ranks)
        valid = valid and (deadline is None or prior <= deadline)
    certified = status == "solved"
    weighted = any(t.get("weights") is not None for t in proof["transitions"])
    limit = result["limit"]
    if (type(limit) is not int or not 0 < limit <= 10000 or not 0 <= result["work"] <= limit
            or result["prior_valid"] is not valid or result["prior_rank"] != prior
            or result["weighted"] is not weighted or result["certified"] is not certified
            or result["feasible"] is not (certified or status == "uncertified")):
        raise ValueError("Family policy changed its incumbent, proof status or budget")
    root_rank = ranks.get(frozenset(proof["belief"]))
    if certified:
        rank, ok = replay_tree(result["certified_tree"], proof, successors)
        if (not ok or rank != result["rank"] or result["certified_tree"][-1]["action"] != result["command"]
                or deadline is not None and rank > deadline):
            raise ValueError("Lost the joint policy's certified branches")
        reason = ("first_solution" if prior is None else "invalid_incumbent" if not valid else
                  "shorter" if rank < prior else "longer" if rank > prior else
                  "retained_weighted_tie" if weighted else "unweighted_tie")
    else:
        if (any(k in result for k in ("certified_tree", "command", "rank", "front", "complete"))
                or status == "work_limit" and result["work"] != limit
                or status in ("incomplete", "no_policy_in_scope") and
                (interrupted or root_rank is not None or missing != (status == "incomplete"))
                or status == "depth_limit" and
                (interrupted or deadline is None or root_rank is None or root_rank <= deadline)
                or status == "uncertified" and root_rank is None):
            raise ValueError("Uncertified family search changed its failure evidence")
        reason = "retained_after_failure" if valid else "no_certified_policy"
    chosen = reason in ("first_solution", "invalid_incumbent", "shorter", "unweighted_tie")
    if result["reason"] != reason or result["chosen"] is not chosen:
        raise ValueError("Common-policy adoption disagrees with both certified trees")


def family_ledger(decision, check, event, rows):
    arb = decision.get("task_arbitration") or {}
    scheduled = [r["task"] for r in rows]
    extra = decision.get("family_proofs", {})
    planned = arb.get("planning_proofs", {})
    candidates = [p for p in arb.get("candidates", ()) if "family_task" in p]
    direct = (decision.get("policy") or {}).get("family_task")
    if (decision.get("family_searches") != scheduled or len(scheduled) != len(set(scheduled))
            or extra.keys() != {r["projection"] for r in rows} - planned.keys()
            or not {p["family_task"] for p in candidates} <= set(scheduled)
            or direct is not None and direct not in scheduled):
        raise ValueError("Family searches lost a trigger, candidate or projection")
    if "contact_boundary_version" in decision or any("contact_boundary" in r["family"] for r in rows):
        contacts = {g["definition"] for g in (decision.get("goal_producers") or {}).get("goals", ())
                    if g["preparation"]["kind"] == "admissible_contact"}
        if (type(decision.get("contact_boundary_version")) is not int or decision["contact_boundary_version"] != 1
                or any(("contact_boundary" in r["family"]) != (r["goal"] in contacts) for r in rows)):
            raise ValueError("A contact search lost its command-boundary obligations")
    outcomes = []
    for i, row in enumerate(rows, 1):
        task, result = row["task"], row["family"]
        identity = dict(before=event["before_ref"], index=i, goal=row["goal"], projection=row["projection"])
        if task != canonical(identity) or not identity.items() <= row.items():
            raise ValueError("Changed the prefix or order of family searches")
        group = [p for p in candidates if p["family_task"] == task]
        questions = sorted(p["question"] for p in group)
        selected = task == direct or arb.get("goal_ticket_question") in questions
        eligible = result["chosen"] or result["prior_valid"]
        stage = ("not_certified" if not eligible else "selected" if selected else
                 "not_nominated" if not questions else "not_selected")
        if (row["service"] != dict(questions=questions, direct=task == direct, stage=stage)
                or not eligible and (questions or selected)):
            raise ValueError("Uncertified or misattributed family service")
        tree = result["certified_tree"] if result["chosen"] else result["prior"]
        if (any(action_key(p["action"]) != tree[-1]["action"] or p["source"] != "public_goal"
                for p in group) or selected and action_key(event["action"]) != tree[-1]["action"]):
            raise ValueError("Common policy changed its dispatch command")
        paid = selected and event["completion"] == "confirmed"
        outcomes.append(dict(task=task, stage=stage, paid=paid, chosen=result["chosen"],
                             feedback=(check.get("policy") or {}).get("feedback") if paid else None))
    return outcomes


def link_reuse(steps, decision, event):
    if not steps or steps[-1]["event"] != event["before_ref"]:
        return
    recheck = decision.get("public_goal_recheck") or {}
    policy = decision.get("policy") or {}
    previous = (policy.get("prepared_goal") or policy.get("goal_plan") or {}).get("previous")
    for r in steps[-1].get("family_service", ()):
        if r["paid"]:
            link = recheck.get("link", {})
            r["followup"] = dict(event=event["event_id"], reason=recheck.get("reason"),
                                 reused=bool(link.get("event") == previous == event["before_ref"] and
                                             event["action"] == link.get("next_action") and
                                             event["completion"] == "confirmed"))
