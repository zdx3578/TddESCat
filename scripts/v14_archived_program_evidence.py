"""Verify an archived public program adoption, withdrawal, and later reuse."""

from functools import cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import require
from scripts.v14_public_prefix import read_public_file
from tests.bench.autonomous_audit import locate_role
from tests.bench.program_audit import audit_live_goal_programs, frame_sha


def archived_program_evidence(public, source_catalog):
    from scripts.v14_public_validation import audit_game

    index_bytes, _ = read_public_file(public, "artifact-index.json")
    entries = json.loads(index_bytes)["files"]
    index = {row["path"]: (row["bytes"], row["sha256"]) for row in entries}
    require(len(index) == len(entries), "Duplicate path in the archived program evidence index")
    artifacts = {}

    @cache
    def read(path):
        raw, _ = read_public_file(public, path)
        digest = sha256(raw).hexdigest()
        require(index.get(f"public/{path}") == (len(raw), digest), f"Archived program evidence changed at {path}")
        artifacts[path] = digest
        return json.loads(raw)

    source = read("arc-source.json")
    manifest = read("manifest.json")
    game = source["game_id"]
    edition = source_catalog["games"].get(game)
    require(source["environment"] == manifest["environment"] == "official_offline_http"
            and edition is not None and source["catalog_sha256"] == source_catalog["catalog_sha256"]
            and source["game_source_sha256"] == edition["source_sha256"]
            and source["metadata_sha256"] == edition["metadata_sha256"],
            "Archived program evidence uses a different public edition")
    game_report = audit_game(public, game)
    audited = audit_live_goal_programs(public)
    require(not audited["errors"], f"Invalid original program use: {audited['errors'][:1]}")
    receipts = {row["event"]: row for row in game_report["receipt_hashes"]}
    order = {ref: i for i, ref in enumerate(receipts)}
    next_events = dict(zip(receipts, list(receipts)[1:]))
    refutations = [r for r in audited["dispositions"]
                   if r["status"] == "goal_projection_refuted" and r["withdrawn_suffix"]]
    result = dict(manifest=manifest, source=source, artifact_index_sha256=sha256(index_bytes).hexdigest(),
                  ordinary_actions=game_report["ordinary_actions"], public_events=len(receipts),
                  state=game_report["state"], completed_calls=len(audited["uses"]),
                  completed_steps=sum(len(r["steps"]) for r in audited["uses"]),
                  projection_refutations=len(refutations), chain=None, artifacts=artifacts)

    def receipt_file(ref, folder):
        return read(f"{folder}/{receipts[ref]['command']}.json")

    def descriptor(ref):
        return read(f"events/{ref}.json")

    def response(ref):
        return read(f"blobs/{receipts[ref]['response_sha256']}")

    def program(ref):
        return receipt_file(ref, "decisions")["program"]

    def identity(ref):
        note = program(ref)
        return note["definition"], note["publication"]

    def action_record(ref):
        event = descriptor(ref)
        before = event["before_ref"]
        decision, prediction, check = [receipt_file(ref, folder) for folder in ("decisions", "predictions", "checks")]
        prior, after = response(before), response(ref)
        action, command = event["action"], event["command_ref"]
        receipt_file(ref, "commands")
        require(decision["command_id"] == command and decision["before_ref"] == before and check["event_ref"] == ref
                and action == decision["action"] == prediction["action"] == check["action"]
                and prediction["created_before_command"] == dict(command_id=command, sequence=event["sequence"])
                and action["id"] in prior["available_actions"] and before in prediction["event_reads"]
                and all(order.get(r, order[ref]) < order[ref] for r in prediction["event_reads"]),
                f"Program action lost its original selection or prediction at {ref}")
        trace = dict(event=ref, before=before, command=command, sequence=event["sequence"], action=action,
                     available_before=prior["available_actions"], request_sha256=event["request_sha256"],
                     response_sha256=event["response_blob"], before_response_sha256=descriptor(before)["response_blob"],
                     dispatch_seal=event.get("dispatch"), query_scope=prediction["query_scope"],
                     prediction_reads=prediction["event_reads"], reason=decision["reason"],
                     candidates=[c["action"] for c in decision["candidates"]],
                     levels=[prior["levels_completed"], after["levels_completed"]],
                     states=[prior["state"], after["state"]])
        return trace, decision, prediction, check, [prior["frame"][-1], *after["frame"]]

    def program_step(ref):
        trace, decision, prediction, check, frames = action_record(ref)
        selected, settled = decision["program"], check["program"]
        qualifiers = ("definition", "publication", "available_after", "training_events", "index", "length", "goal")
        require(all(selected[k] == settled[k] for k in qualifiers), f"Program settlement changed the selected use at {ref}")
        planned = selected["goal"]["steps"][0]
        queries = planned["queries"]
        require(set(queries) <= set(trace["query_scope"])
                and all(prediction["predicted_values"].get(k) == value for k, value in queries.items())
                and {selected["available_after"], *selected["training_events"]} <= set(prediction["event_reads"]),
                f"Program scope lost its original prediction or publication reads at {ref}")
        meters = [effect["context"] for effect in check["evidence"]["effects"] if effect["family"] == "measurement"]
        measurements = {m["instance"]: [m["before_value"], *m["response_values"]] for m in meters
                        if f"measurement-{m['instance']}" in queries}
        require(measurements and all(
            len(values) == len(frames) and check["actual"][f"measurement-{meter}"] == values[-1]
            and (check["assessments"][f"measurement-{meter}"] == "supported")
                == (queries[f"measurement-{meter}"] == values[-1])
            for meter, values in measurements.items()), f"Program metering does not follow its raw receipt at {ref}")
        role = selected["goal"]["role"]
        positions = [locate_role(frame, role) for frame in frames]
        return dict(trace, definition=selected["definition"], publication=selected["publication"],
                    available_after=selected["available_after"], training_events=selected["training_events"],
                    mechanism=planned["mechanism"], index=selected["index"], length=selected["length"],
                    goal=dict(contract=selected["goal"]["contract"], target=selected["goal"]["target"], role=role),
                    positions=positions, planned=queries, measurements=measurements,
                    read_outputs=check["actual"], settlements=check["assessments"],
                    expected_frame=planned["frame_sha256"], actual_frame=frame_sha(frames[-1]),
                    feedback=settled["feedback"], withdrawn_suffix=settled.get("withdrawn_suffix", []),
                    ordinary_action=selected["ordinary_action"], baseline_action=selected["baseline_action"])

    uses = [(identity(call["steps"][0]["event"]), call["steps"]) for call in audited["uses"]]
    for failure in refutations:
        ref = failure["last"]
        if ref not in next_events:
            continue
        key = identity(ref)
        earlier = next((steps for version, steps in uses if version == key and order[steps[-1]["event"]] < order[ref]), None)
        if earlier is None:
            continue
        later = next((steps for version, steps in uses
                      if version == key and order[steps[0]["event"]] > order[ref]
                      and steps[0]["level"] != earlier[0]["level"]
                      and set(steps[0]["measurements"]).isdisjoint(earlier[0]["measurements"])), None)
        if later is None:
            continue
        following, later_decision, _, later_check, _ = action_record(next_events[ref])
        require(following["before"] == ref and following["before_response_sha256"] == receipts[ref]["response_sha256"],
                "Program withdrawal lost its actual public successor")
        later_program, later_feedback = later_decision.get("program"), later_check.get("program")
        require(bool(later_program) == bool(later_feedback) and
                (not later_program or all(later_program[k] == later_feedback[k] for k in ("definition", "publication", "index"))),
                "Program withdrawal successor changed its adopted use between decision and receipt")
        following["program_adopted"] = bool(later_program)
        if later_program:
            following["control_program"] = {k: later_program[k] for k in ("definition", "publication", "index")}
        following["settlements"] = later_check["assessments"]
        before_failure = [program_step(step["event"]) for step in earlier]
        after_failure = [program_step(step["event"]) for step in later]
        rejected = program_step(ref)
        for steps in (before_failure, after_failure):
            for first, second in zip(steps, steps[1:]):
                require(second["before"] == first["event"]
                        and second["before_response_sha256"] == first["response_sha256"]
                        and first["positions"][-1] is not None and first["positions"][-1] == second["positions"][0]
                        and first["measurements"].keys() == second["measurements"].keys()
                        and all(values[-1] == second["measurements"][meter][0]
                                for meter, values in first["measurements"].items()),
                        "Program execution lost a measured intermediate value")
        note = program(ref)
        publication = read(f"publication/{note['publication']}.json")
        activations = [path.parent.relative_to(public) for path in sorted((public / "learning").glob("job-*/program-publication.json"))
                       if read(path.relative_to(public).as_posix())["publication"] == note["publication"]]
        require(len(activations) == 1, "Archived program has no unique publication activation")
        job, = activations
        provenance = [(job / name).as_posix() for name in
                      ("program-publication.json", "program-verification.json", "program-submission.json",
                       "sequence-corpus.json", "input/manifest.json")]
        for path in provenance:
            read(path)
        training = [dict(event=r, command=receipts[r]["command"], response_sha256=descriptor(r)["response_blob"])
                    for r in note["training_events"]]
        activation = dict(event=note["available_after"], sequence=descriptor(note["available_after"])["sequence"])
        result["chain"] = dict(publication=dict(definition=note["definition"], publication=note["publication"],
            input_sha256=publication["input_sha256"], available_after=activation, training=training, artifacts=provenance),
            earlier_use=before_failure, counterexample=rejected, next_choice=following, rebound_use=after_failure)
        break
    return result
