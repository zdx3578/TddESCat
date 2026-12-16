"""Reconstruct a conditional test from paid continuations, without the Julia planner."""

from scripts.v14_effect_alternatives import outside_confirmation_sources
from scripts.v14_public_prefix import receipt_boundary
from scripts.v19_context import change_readout, prefix
from tests.bench.v14_computation_process import action_key, canonical


def checked_tree(program, rows):
    """Follow all continuations in parallel. A missing edge cannot be pooled."""
    lag, field = program["lag"], program["field"]
    command, leads = program["command"], program["leads"]
    if (program["scope"] != "observed_continuations" or type(program["version"]) is not int
            or program["version"] not in (1, 2)
            or len(rows) < 4 or rows[-1]["event"] != program["before"] or rows[-1]["summary"] != program["input"]
            or type(lag) is not int or not 0 <= lag <= 3 or field not in ("command", "detail")
            or len(leads) < 2 or leads[0] <= lag or leads != [i+1 for i in range(len(rows)-2)
                if rows[i]["summary"] == program["input"] and rows[i+1]["command"] == command]):
        raise ValueError("History program omitted a known starting position")
    labels = [rows[i-1-lag][field] for i in leads]
    training = sorted([rows[0]["before"], *(r["event"] for r in rows[:-1])])
    if (labels != program["labels"] or program["training"] != training
            or rows[-1-lag][field] not in labels or len(set(map(canonical, labels))) < 2):
        raise ValueError("History program changed its original labels or trained on its live input")
    nodes = {n["id"]: n for n in program["nodes"]}
    if (len(nodes) != len(program["nodes"]) or 1 not in nodes or nodes[1]["rank"] < 2
            or len(nodes) > 2*len(rows)**2):
        raise ValueError("Invalid history tree")
    visited = set()

    def visit(index, ports, depth):
        if index in visited or index not in nodes or depth >= len(rows):
            raise ValueError("Invalid or cyclic history branch")
        visited.add(index)
        node = nodes[index]
        if node["ports"] != ports:
            raise ValueError("History branch discarded an explanation")
        if len({canonical(labels[p-1]) for p in ports}) == 1:
            if node["action"] is not None or node["branches"] or node["rank"] != 0:
                raise ValueError("History test continued past identification")
            return 0
        branches = {}
        for p in ports:
            at = leads[p-1]+depth
            if at >= len(rows)-1 or rows[at]["command"] != node["action"]:
                raise ValueError("History command unavailable in a live case")
            branches.setdefault(rows[at]["detail"], []).append(p)
        if [b["answer"] for b in node["branches"]] != sorted(branches):
            raise ValueError("Missing or duplicated history response")
        rank = 1 + max(visit(b["next"], branches[b["answer"]], depth+1) for b in node["branches"])
        if node["rank"] != rank:
            raise ValueError("Changed remaining history rank")
        return rank

    visit(1, list(range(1, len(leads)+1)), 0)
    if visited != nodes.keys():
        raise ValueError("Unreachable history test nodes")
    return nodes, rows[-1-lag][field]


def paid_history_continuation(o, before):
    paid, m = o["paid"], o["material"]
    if not paid:
        return False
    nodes = {n["id"]: n for n in m["nodes"]}
    if (o["before"] != before or paid[-1] != before or len(paid) != len(set(paid))
            or not set(paid).isdisjoint(m["training"]) or not set(paid) <= set(o["reads"])
            or not 0 < nodes[o["node"]]["rank"] < nodes[1]["rank"]):
        raise ValueError("Invalid paid history continuation")
    return m["version"] == 2


def checked_history_offer(candidate, before, receipt, registry, remaining):
    o = candidate["subject"][-1]
    m = o["material"]
    rows = prefix(m["before"], receipt)
    nodes, key = checked_tree(m, rows)
    definition = canonical(m)
    number = o["node"]
    paid = o["paid"]
    source = (registry or {}).get("conditional_history")
    paid_history_continuation(o, before)
    if (paid and source != (definition, number, before, paid) or not paid and (number != 1 or before != m["before"])):
        raise ValueError("An unserved or interrupted history program was resumed")
    node = nodes[number]
    q = canonical(["relation", ["conditional_history", definition, number, before]])
    reads = sorted([*m["training"], m["before"], *paid])
    if (candidate["question"] != q or o["definition"] != definition or o["before"] != before or o["key"] != key
            or o["reads"] != reads or candidate["source"] != "relation" or candidate["control"] is not False
            or node["action"] != action_key(candidate["action"]) or node["rank"] > remaining
            or node["action"][0] not in receipt(before)[1]["available_actions"]):
        raise ValueError("History test does not bind to the current public input")


def checked_history_answer(contract, row, event, prior, response, prediction, groups):
    q = contract["question"]
    o = contract["subject"][-1]
    m = o["material"]
    question = dict(kind="conditional_history", window="ordered_receipts", question=q, obligation=o)
    if (contract.get("public_query") != question or row.get("public_query") != question
            or prediction["predicted_values"].get("question-"+q) != contract
            or not set(o["reads"]) <= set(prediction["event_reads"])):
        raise ValueError("Missing frozen history question")
    actual = change_readout(prior, response) if receipt_boundary(event, prior, response) == "continuous" else None
    answer = actual and actual["detail"]
    outside = outside_confirmation_sources(groups, event["event_id"], [*m["training"], *o["paid"]])
    nodes = {n["id"]: n for n in m["nodes"]}
    successor = None
    if not actual:
        reason = "history_program_unread"
    elif not outside:
        reason = "history_program_training_group"
    else:
        current = nodes[o["node"]]
        successor = next((b["next"] for b in current["branches"] if b["answer"] == answer), None)
        if successor is None:
            reason = "history_program_unseen"
        elif o["key"] not in [m["labels"][i-1] for i in nodes[successor]["ports"]]:
            reason = "history_program_refuted"
        else:
            reason = "history_program_supported" if nodes[successor]["rank"] == 0 else "history_branch_observed"
    observed = dict(definition=o["definition"], node=o["node"], next=successor, actual=answer, outside=outside)
    if row.get("observed") != observed:
        raise ValueError("History settlement followed an unobserved response")
    return ("resolved" if actual else "pending"), reason


def history_record(arb, candidate, event, settlement, observed):
    """Record one tested node only after its public contract and answer have been checked."""
    from scripts.v19_context import rank_dependency

    q = candidate["question"]
    o = candidate["subject"][-1]
    nodes = {n["id"]: n for n in o["material"]["nodes"]}
    served = q in arb["served"] and candidate["action"] == event["action"]
    selected = q == arb["choice"]["question"]
    ranked = q in arb.get("ranking_ready", arb["ready"])
    if (selected and not served or served != (settlement is not None) or served != (observed is not None)
            or o["before"] != event["before_ref"] or candidate["control"] is not False):
        raise ValueError("History test changed its actual participation")
    if served and (observed["definition"] != o["definition"] or observed["node"] != o["node"]):
        raise ValueError("History receipt belongs to a different program or node")
    successor = observed["next"] if served else None
    result = settlement[1] if served else "not_served"
    record = dict(definition=o["definition"], before=o["before"], question=q, key=o["key"],
                  training=o["material"]["training"], paid=o["paid"], node=o["node"],
                  rank=nodes[o["node"]]["rank"], next=successor,
                  next_rank=nodes[successor]["rank"] if successor is not None else None,
                  action=candidate["action"], dispatched=event["action"], ranking_ready=ranked,
                  protected=q in arb.get("branch_continuations", ()), selected=selected, served=served,
                  outcome=result, outside=observed["outside"] if served else None,
                  actual=observed["actual"] if served else None)
    if selected:
        record["comparison"] = rank_dependency(arb, history_question=q)
    elif not served:
        record["interruption"] = "different_command" if ranked else "outside_round"
        if ranked and candidate["action"] == event["action"]:
            record["interruption"] = "incompatible_service"
    return record


def history_report(steps):
    """Link consecutive paid branches across windows. A tested leaf is still an experiment."""
    trials = []
    active = None
    for step in steps:
        row = step.get("conditional_history")
        if active is not None and not (row and row["paid"]):
            active["status"] = "interrupted"
            active = None
        if not row:
            continue
        event = step["event"]
        current = dict(event=event, **row)
        if not row["paid"]:
            if row["node"] != 1 or row["rank"] < 2:
                raise ValueError("History trial did not start at its original root")
            active = dict(definition=row["definition"], before=row["before"], nodes=[])
            trials.append(active)
        else:
            if active is None:
                raise ValueError("History child has no preceding paid branch")
            previous = active["nodes"][-1]
            if (row["definition"] != active["definition"] or row["paid"] != [p["event"] for p in active["nodes"]]
                    or row["key"] != previous["key"] or row["training"] != previous["training"]
                    or row["before"] != previous["event"] or row["node"] != previous["next"]
                    or row["rank"] != previous["next_rank"] or event in row["paid"]
                    or row["outside"] is True and any(row["confirmation_group"] == p["confirmation_group"]
                                                    for p in active["nodes"])):
                raise ValueError("History continuation changed its paid path")
        active["nodes"].append(current)
        result = row["outcome"]
        if (row["served"] != (result != "not_served") or row["selected"] and not row["served"]
                or row["served"] and row["action"] != row["dispatched"]
                or row["next_rank"] is not None and not 0 <= row["next_rank"] < row["rank"]):
            raise ValueError("History node changed dispatch or remaining rank")
        if result in ("history_branch_observed", "history_program_supported"):
            if (row["outside"] is not True or row["actual"] is None or row["next_rank"] is None
                    or (row["next_rank"] == 0) != (result == "history_program_supported")):
                raise ValueError("A training result or intermediate branch was credited as a completed test")
        if result == "history_branch_observed":
            active["status"] = "pending"
        else:
            active["status"] = "interrupted" if row["paid"] and not row["served"] else result
            active = None
    nodes = [n for trial in trials for n in trial["nodes"]]
    return dict(offered_nodes=len(nodes), served_nodes=sum(r["served"] for r in nodes),
                selected_nodes=sum(r["selected"] for r in nodes),
                paid_continuations=sum(bool(r["paid"]) and r["served"] for r in nodes),
                supported_trials=sum(t["status"] == "history_program_supported" for t in trials),
                interrupted_trials=sum(t["status"] == "interrupted" for t in trials), trials=trials)
