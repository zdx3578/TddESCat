"""Replay a verified public trace. No replay output is a dispatch or a new trial."""

import json
from pathlib import Path
import subprocess

from scripts.v14_effect_alternatives import outside_confirmation_sources
from scripts.v14_public_prefix import public_blob, read_public_file, receipt_boundary
from scripts.v19_context import change_readout, checked_prediction, checked_revision
from scripts.v19_discovery import checked_discovery_sources, checked_menu_transfer, checked_receipt_source
from scripts.v19_method_order import checked_method_order
from tests.bench.v14_computation_process import canonical


def run_discovery_julia(script, payload):
    """Use the verified native toolchain, including on hosts without juliaup."""
    from tddesc_tools.run import julia_command, julia_environment, runtime_paths

    root = Path(__file__).resolve().parents[1]
    runtime = runtime_paths(root)
    command = julia_command(root, runtime, root / "scripts" / script)
    command[1:1] = ["-t1"]
    result = subprocess.run(command, cwd=root, env=julia_environment(runtime), input=json.dumps(payload),
                            text=True, stdout=subprocess.PIPE, check=True)
    return json.loads(result.stdout)


def replay_discovery(capture):
    summary = capture["summary"]
    if summary["origin"]["status"] != "verified_bounded_launch":
        raise ValueError("Discovery replay requires an audited original run")
    public = capture["public"]
    records, receipts, groups = [], {}, {}
    for item in capture["receipts"]:
        ref = item["event"]
        raw = read_public_file(public, Path("events") / (ref+".json"))[0]
        event = json.loads(raw)
        if event["event_id"] != ref or event["response_blob"] != item["response_sha256"]:
            raise ValueError("Event changed after verification")
        response = public_blob(public, event["response_blob"]).decode()
        receipts[ref] = event, json.loads(response)
        if event["action"]["id"]:
            decision = read_public_file(public, Path("decisions") / (event["command_ref"]+".json"))[0]
            repeat = json.loads(decision).get("repeat_confirmation")
            groups[ref] = repeat["group"] if repeat else ref
        records.append(dict(event=event, response=response, group=groups.get(ref)))
    task = dict(records=records, game=summary["game_id"], extended=summary.get("learning_discovery_version", 0) >= 6)
    replay = run_discovery_julia("v19_replay_discovery.jl", task)
    validate_replay(replay, receipts, groups, extended=task["extended"])
    return dict(scope="read_only_same_commands", **replay)


def validate_replay(replay, receipts, groups, *, extended=False):
    from scripts.v19_action_category import action_category, checked_observation, projected_unit

    ordinary = [ref for ref, (event, _) in receipts.items() if event["action"]["id"]]
    positions = {ref: i for i, ref in enumerate(ordinary)}
    publications = {}
    for entry in replay["publications"]:
        source = entry["material"]
        event = receipts[source["event"]][0]
        checked_receipt_source(source, event, receipts.__getitem__)
        if checked_discovery_sources([source], ()) != [entry["definition"]]:
            raise ValueError("Invalid discovery source")
        publications[entry["definition"]] = positions[source["event"]]
    previous, offset = None, 0
    for window in replay["windows"]:
        steps = window["interventions"]
        if (not steps or [r["event"] for r in steps] != ordinary[offset:offset+5]
                or window["id"] != steps[-1]["event"] or window["start_step"] != offset+1
                or window["end_step"] != offset+len(steps) or window["phase"] != "settled"):
            raise ValueError("Replay did not retain the original action windows")
        for r in steps:
            event, after = receipts[r["event"]]
            _, before = receipts[event["before_ref"]]
            view = r["public_observation"]
            if (event["before_ref"] != r["before"] or event["action"] != r["action"] or
                    any(view[k] != {f: raw[f] for f in ("state", "available_actions")}
                        for k, raw in (("before", before), ("after", after)))):
                raise ValueError("Replay substituted a different input")
            old = before["frame"][-1]
            changes = []
            for i, frame in enumerate(after["frame"]):
                aligned = (i or receipt_boundary(event, before, after) == "continuous") and len(old) == len(frame)
                aligned = aligned and all(len(a) == len(b) for a, b in zip(old, frame))
                count = sum(x != y for a, b in zip(old, frame) for x, y in zip(a, b)) if aligned else None
                changes.append(dict(changed=count))
                old = frame
            if view["phases"] != changes:
                raise ValueError("Changed public receipt phases")
            prev = receipts[event["before_ref"]][0]
            expected = action_category(event, receipts.__getitem__, projected_unit(prev, event), extended=extended)
            checked_observation(r["category"], expected, receipts.__getitem__)
        discovery = window["discovery"]
        definitions = checked_discovery_sources(discovery["sources"], ())
        if (any(publications.get(d, offset) >= offset for d in definitions)
                or (discovery["learning"] == "generated") != (len(definitions) == 2)):
            raise ValueError("Method used an unpublished or future source")
        checked_menu_transfer(window, groups)
        checked_method_order(previous, window)
        offset += len(steps)
        previous = window
    if offset != len(ordinary):
        raise ValueError("Missing final partial window")
    registered, last = {}, -1
    for trial in replay["probes"]:
        ref, query = trial["event"], trial["query"]
        event, after = receipts[ref]
        _, prior = receipts[event["before_ref"]]
        if positions[ref] <= last:
            raise ValueError("Nonchronological replay")
        last = positions[ref]
        expected = checked_prediction(query, event["before_ref"], event["action"], receipts.__getitem__,
                                      version=6 if extended else 4)
        m = query["material"]
        scope = canonical([m["input"], m["command"]])
        if "rebound" in query and registered.get(scope) != (query["definition"], query["rebound"]):
            raise ValueError("Unregistered replay binding")
        reading = change_readout(prior, after) if receipt_boundary(event, prior, after) == "continuous" else None
        actual = reading and reading["detail"]
        outside = outside_confirmation_sources(groups, ref, m["training"])
        reason = ("context_unread" if actual is None else "context_training_group" if not outside else
                  "context_measured" if expected is None else
                  "context_supported" if expected == actual else "context_refuted")
        if trial["reason"] != reason or actual != trial["actual"]:
            raise ValueError("Replay changed its answer")
        if reason in ("context_measured", "context_refuted"):
            revision = trial["revision"]
            checked_revision(revision, query, event, receipts.__getitem__)
            registered.pop(scope, None)
            if revision["status"] == "refined":
                registered[scope] = (revision["definition"], dict(cutoff=ref, reason=reason))
        elif trial["revision"] is not None:
            raise ValueError("Unsupported revision")
        elif reason == "context_supported" and "rebound" not in query:
            registered[scope] = (query["definition"], dict(cutoff=ref, reason=reason))
