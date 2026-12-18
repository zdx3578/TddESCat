"""Recompute every regressed slot and bind it to a fresh public pre-state."""
from collections import Counter
from hashlib import sha256

from scripts.v14_public_prefix import receipt_boundary
from scripts.v20_target_audit import load, require
from scripts.v21_queries import continuous
from scripts.v21_slot_progress import _view, verify_slot_progress
from tests.bench.v14_numeric_process import components, rectangles


def slot_preparation(proof):
    fields = proof["fields"]
    if proof["status"] != "hypothesis" or any(len(f["sources"]) != 1 for f in fields):
        return None
    counts = Counter(f["color"] for f in fields)
    anchors = [i for i, f in enumerate(fields, 1) if counts[f["color"]] == 1 and f["color"] not in f["negative"]]
    if len(anchors) != 1:
        return None
    column, = anchors
    f = fields[column-1]
    source, = f["sources"]
    if source == column:
        return None
    return {"status": "observed_alignment", "proof": proof["id"], "window": "final",
            "before": proof["refs"][-3], "event": proof["refs"][-2], "source": source, "column": column,
            "from": fields[source-1]["box"], "to": f["box"], "color": f["color"]}


def prior_routes(public, session):
    sources = {}
    if not session.get("slot_progress_sources"):
        return sources
    require(not session.get("prior_relation_policies_only"), "Policy-only target received progress hypotheses")
    prior_rows = load(public / "prior-events.json")
    prior = {e["event_id"]: e for e in prior_rows}
    order = sorted(prior)
    require(len(order) == len(prior_rows), "Repeated source event")
    previous = dict(zip(order[1:], order))
    for item in session["slot_progress_sources"]:
        archive = {}
        for event in item["events"]:
            ref = event["event_id"]
            prefix = "e-" + sha256(event["intervention_group"].encode()).hexdigest()[:16] + "-"
            prev = previous.get(ref, "")
            require(ref in prior and ref not in archive and event["completion"] == "confirmed"
                    and ref == prefix + f'c{event["sequence"]:09d}'
                    and all(event[k] == v for k, v in prior[ref].items())
                    and event["before_ref"] == (prev if prev.startswith(prefix) else None)
                    and (not archive or event["before_ref"] == next(reversed(archive))),
                    "Unverified source event or broken slot prefix")
            blob = event["response_blob"]
            raw = load(public / "blobs" / blob, blob)
            reply = raw["action_input"]
            action = event["action"]
            require(raw["guid"] == event["intervention_group"] and raw["game_id"] == event["version_refs"]["game"]
                    and reply["id"] == action["id"]
                    and (reply["id"] != 6 or all(reply["data"][k] == action[k] for k in ("x", "y"))),
                    "Unbound source action")
            archive[ref] = event, raw
        proof = item["proof"]
        verify_slot_progress(proof, item["events"][-1], archive.__getitem__)
        require(slot_preparation(proof) and proof["id"] not in sources, "Changed or repeated slot source")
        sources[proof["id"]] = proof, "prior", archive[proof["refs"][-2]][1]
    return sources


def observe_outcome(sources, outcome, event, receipt):
    if "slot_progress" not in outcome:
        require("slot_preparation" not in outcome, "Preparation lacks an outcome comparison")
        return
    proof = outcome["slot_progress"]
    verify_slot_progress(proof, event, receipt)
    if "slot_preparation" in outcome:
        anchor = slot_preparation(proof)
        require(anchor and anchor == outcome["slot_preparation"] and proof["id"] not in sources,
                "Changed local slot preparation")
        sources[proof["id"]] = proof, "local", receipt(event["before_ref"])[1]


def slot_route(proof, origin, source, scene):
    action = proof["action"]
    frame = scene["frame"][-1]
    anchor = slot_preparation(proof)
    if (not anchor or (origin == "prior" and source["guid"] == scene["guid"]) or
            scene["game_id"] != proof["game"] or scene["levels_completed"] != proof["level"] or
            action["id"] not in scene["available_actions"] or scene["state"] != "NOT_FINISHED" or
            sorted(source["available_actions"]) != sorted(scene["available_actions"]) or
            [len(frame), len(frame[0])] != proof["shape"]):
        return None
    role, view = _view(scene, action)
    boxes = [f["box"] for f in proof["fields"]]
    if role != proof["role"] or any(tuple(b) not in view for b in boxes):
        return None
    shapes = {(r-left, b-t) for left, t, r, b in boxes}
    if sum((r-left, b-t) in shapes for left, t, r, b in view) != len(boxes):
        return None
    values = [view[tuple(b)] for b in boxes]
    target = [f["color"] for f in proof["fields"]]
    indices = [f["sources"][0]-1 for f in proof["fields"]]
    require(sorted(indices) == list(range(len(indices))), "Non-invertible slot assignment")
    # Replay forward from the live input to check the inverse route.
    predicted = values
    columns = [anchor["column"]]
    for distance in range(len(proof["refs"])-1):
        if predicted == target:
            return dict(kind="slot_route", origin=origin, proof=proof["id"], witness=proof["refs"][-1-distance],
                        operation="test_placement" if distance else "test_advancement", anchor=anchor,
                        columns=columns, boxes=boxes, values=values,
                        expected=[values[i] for i in indices] if distance else None)
        predicted = [predicted[i] for i in indices]
        columns.append(indices[columns[-1]-1]+1)


def verify_route(row, binding, reader, batch, scene, sources, local):
    probe = reader["probe"]
    require(sources and probe["proof"] in sources, "Slot hypothesis lacks a confirmed source")
    proof, origin, source = sources[probe["proof"]]
    request = dict(use="slot_route", level=proof["level"], action=proof["action"], window="final", proof=proof["id"])
    reads = {batch["before"]}
    if origin == "local":
        event = proof["refs"][-1]
        prefix = event[:-9]
        require(not batch["transfer"] and local is not None and set(proof["refs"]) <= local
                and batch["before"] not in proof["refs"]
                and (not prefix.endswith("-c") or not batch["before"].startswith(prefix) or batch["before"] > event),
                "Future or unverified progress reads")
        reads.update(proof["refs"])
    require(probe == slot_route(proof, origin, source, scene) and row["request"] == request
            and row["consumers"] == [{"owner": "progress"}] and row["pending_since"] is None
            and row["owner"] == "measurement" and row["wake"] == "slot_or_outcome_reading"
            and row["bindings"] == [binding] and binding["readers"] == [reader["id"]]
            and binding["action"] == reader["action"] == proof["action"]
            and binding["reason"] == row["reason"] == "unverified_slot_route"
            and binding["reads"] == sorted(reads) and binding["producers"] == [] and binding["rejections"] == [],
            "Slot producer, current input or direction changed")


def read_route(probe, event, prior, response):
    interrupted = dict(status="interrupted", value=None, excluded=[])
    if probe["operation"] == "test_advancement":
        if receipt_boundary(event, prior, response) not in ("continuous", "level_boundary"):
            return interrupted
        advanced = response["levels_completed"] > prior["levels_completed"] or response["state"] == "WIN"
        return dict(status="separated", value=advanced, excluded=["no_progress" if advanced else "route"])
    if not continuous(event, prior, response):
        return interrupted
    view = rectangles(components(response["frame"][-1]))
    if any(tuple(b) not in view for b in probe["boxes"]):
        return dict(status="unread", value=None, excluded=[])
    value = [view[tuple(b)] for b in probe["boxes"]]
    excluded = [name for name, colors in [("persistence", probe["values"]), ("route", probe["expected"])]
                if value != colors]
    return dict(status="separated" if len(excluded) == 1 else "neither", value=value, excluded=excluded)


def retire_routes(sources, readers, verified):
    for result in verified:
        for reading in result["observations"]:
            probe = readers[reading["id"]]["probe"]
            if probe["kind"] == "slot_route" and "route" in reading["excluded"]:
                sources.pop(probe["proof"])
