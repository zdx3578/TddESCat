"""Independent public-prefix and counterfactual checks for ordered contrast revisions."""
from scripts.check_v13_process import public_response
from tests.bench.v14_computation_process import canonical
from tests.bench.v14_policy_evidence import frame_digest


def committed_inputs(public, events, requested, revisions):
    """Recreate command history and frames available to a refit at this receipt."""
    history, seen, inputs = [], set(), {}
    previous = before = None
    cutoff = max(requested, default=0)
    for seq, event in sorted(events.items()):
        if seq > cutoff:
            break
        command = event["action"]["id"]
        if command and before != event["before_ref"]:
            raise ValueError("Nonconsecutive contrast prefix")
        current = public_response(public, event)
        if seq in requested:
            inputs[seq] = (history.copy() if 1 <= command <= 6 else [], None)
        continuous = (previous is not None and command and current.get("full_reset") is not True
                      and previous["state"] == "NOT_FINISHED"
                      and all(previous[k] == current[k] for k in ("game_id", "guid", "levels_completed")))
        if continuous:
            frame = previous["frame"][-1]
            same = [len(f) == len(frame) and len(f[0]) == len(frame[0]) for f in current["frame"]]
            if same[-1]:
                seen.add(frame_digest(frame))
                if seq in revisions:
                    inputs[seq] = (inputs[seq][0], frozenset(seen))
            else:
                seen.clear()
            if command != 7 and (current["state"] != "NOT_FINISHED" or not all(same)):
                history.clear()
            else:
                history.append(command)
        else:
            seen.clear()
            history.clear()
            if not command:
                history.append(0)
        previous, before = current, event["event_id"]
    return inputs


def semantic_answer(packet):
    """Equivalent queries can have different versioned ids and repeated witnesses."""
    v = packet["verdict"]
    partial = frozenset(canonical([part[k] for k in ("channel", "port", "guard", "value", "holds")])
                        for part in v["partial"])
    return canonical([v[k] for k in ("truth", "eligible", "ports", "outputs")]), partial


def verify_contrast(full, arms, names):
    if set(arms) != {"none", *names}:
        raise ValueError("Omitted or extra ablation")
    for arm in arms.values():
        packet = arm["packet"]
        if any(canonical(packet[k]) != canonical(full[k])
               for k in ("before", "frame", "history", "question", "command")):
            raise ValueError("Ablation changed the input")
        if (arm["answer_changed"] is not (semantic_answer(packet) != semantic_answer(full))
                or arm["binding_changed"] is not (canonical(packet["bindings"]) != canonical(full["bindings"]))):
            raise ValueError("Incorrect contribution attributed to dimension")


def frozen_versions(full, arms, proofs):
    """Keep a version for each arm, sharing only identical port material."""
    packets = {"full": full, **{k: a["packet"] for k, a in arms.items()}}
    versions = {k: (p["model"], p["port_revision"]) for k, p in packets.items()}
    if (set(proofs) != {ports for _, ports in versions.values()}
            or any(not isinstance(body, list) or canonical(body) != digest for digest, body in proofs.items())):
        raise ValueError("Missing or changed port evidence")
    return versions


def verify_isolated_ranking(ranking, names, command, available):
    if not names:
        if ranking != {"status": "no_fitted_contrast"}:
            raise ValueError("Ranking without fitted contrast")
        return
    if ranking["status"] != "isolated_public_ranker" or set(ranking["removed"]) != {"none", *names}:
        raise ValueError("Unmatched ranking arms")
    base = ranking["full"]
    for row in [base, *ranking["removed"].values()]:
        rank, n, selected = row["recorded_rank"], row["candidates"], row["selected"]
        if (row["menu"] != base["menu"] or n != base["candidates"] or type(n) is not int or n < 1
                or (rank is not None and (type(rank) is not int or not 1 <= rank <= n))
                or len(selected) != 3 or any(type(x) is not int for x in selected)
                or (rank == 1) != (selected == command) or selected[0] not in available):
            raise ValueError("Inconsistent ranking or public menu")
    for row in ranking["removed"].values():
        if row["changed"] is not (row["selected"] != base["selected"]):
            raise ValueError("Incorrect first choice attribution")
