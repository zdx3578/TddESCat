"""Physical follow-ups on confirmed review outputs. These never issue a game action."""
from hashlib import sha256
import json


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def reset_boundary(public, reset, first, successor, issued):
    """Use the RESET result as the source of the next paid dispatch, never as a paid action."""
    from tddesc_tools.deep_review import _event

    require(first["status"] == issued["status"] == "verified" and first["action"] == {"id": 0}
            and type(first["action"]["id"]) is int and issued["action"]["id"] != 0, "Unverified reset pair")
    origin, _, reply = _event(public, reset)
    event, _, _ = _event(public, successor)
    frame = reply["frame"][-1]
    pixels = bytes(row[x] for x in range(len(frame[0])) for row in frame)
    digest = sha256(pixels).hexdigest()
    require(origin["action"] == first["action"] and origin["command_ref"] == first["command"]
            and first["response"] == origin["response_blob"] == event["dispatch"]["before_response"]
            and origin["sequence"] + 1 == event["sequence"] and event["before_ref"] == issued["before"] == reset
            and issued["command"] == event["command_ref"] and issued["response"] == event["response_blob"]
            and issued["action"] == event["action"] and issued["available"] == reply["available_actions"]
            and issued["action"]["id"] in reply["available_actions"]
            and digest == issued["before_frame"] == event["dispatch"]["before_frame_sha256"],
            "Dispatch did not use the confirmed reset boundary")
    return dict(reset=reset, successor=successor, response=first["response"], before_frame=digest,
                legal_action=event["action"], boundary="initial" if origin["before_ref"] is None else "restart")


def _edge(value, target):
    if not isinstance(value, list):
        return False
    if len(value) == 2 and value[0] == "ref":
        return type(value[1]) is int and value[1] == target
    return any(_edge(child, target) for child in value)


def owner_followup(public, task, result):
    """The owner diagnosis determines which graph pages and which identity proof to read next."""
    from scripts.v14_public_prefix import public_blob
    from scripts.v18_numeric_dispatch import DispatchGraph

    require(result["status"] == "verified" and task["kind"] == "owners", "Unverified owner follow-up")
    manifest = json.loads(public_blob(public, task["manifest"]))
    require(manifest["changes"]["phase"] == "source_semantics" and manifest["event"] == task["event"]
            and result["reachable"] == manifest["changes"]["reachable"] == sum(result["kinds"].values()),
            "Changed checkpoint owner population")
    graph = DispatchGraph(manifest["graph"], lambda key: public_blob(public, key))
    target, owners = (result["followup"][k] for k in ("target", "owners"))
    ref = ["ref", target]
    node = graph.node(ref)
    require(type(target) is int and type(owners) is list and all(type(i) is int for i in owners)
            and len(owners) == len(set(owners)), "Invalid or repeated mutable owner")
    repeated = result["answer_maps"] - result["ordered_snapshot_slots"]
    dominates = 2 * repeated > result["reachable"]
    require(result["dominant_repeated_answers"] is dominates and result["repeated_snapshot_uses"] == repeated,
            "Wrong snapshot pressure")
    if dominates:
        require(result["next_review"] == "factor_repeated_answers" and node[0] == "tuple" and len(owners) == 2
                and all(graph.node(["ref", i], "answer_map") == ["answer_map", ref] for i in owners),
                "Selected answer maps do not share one immutable tuple")
        # The snapshot can be read once. The two mutable map identities stay distinct.
        proof = dict(shared_reads=1, distinct_maps=len(owners), ordered_slots=result["ordered_snapshot_slots"])
    else:
        expected = min(result["kinds"], key=lambda k: (-result["kinds"][k], k))
        require(result["next_review"] == "trace_owners_of_dominant_node_type" and node[0] == expected,
                "Wrong dominant checkpoint node")
        if owners:
            source = graph.node(["ref", owners[0]])
            require(len(owners) == 1 and _edge(source, target), "Disconnected dominant checkpoint owner")
            proof = dict(owner_kind=source[0], target_kind=node[0], instances=result["kinds"][expected])
        else:
            require(graph.root == ref, "Only the original graph root can lack a parent")
            proof = dict(owner_kind="root", target_kind=node[0], instances=result["kinds"][expected])
    return dict(event=task["event"], manifest=task["manifest"], operation=result["next_review"],
                target=target, owners=owners, pages=sorted(graph.visited), proof=proof)
