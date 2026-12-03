"""Read bound displacement and revision evidence from the public solver or a retained fixture."""

import argparse
import json
from pathlib import Path

from tddesc_tools.contracts import Contracts, schema_id
from scripts.v14_public_prefix import read_public_file
from scripts.v14_public_validation import audit_game


def verify_current(public, game):
    audit = audit_game(public, game)
    bound = []
    translations = set()
    for step in audit["obligation_ledger"]:
        event = json.loads(read_public_file(public, "events/" + step["event"] + ".json")[0])
        decision = json.loads(read_public_file(public, "decisions/" + event["command_ref"] + ".json")[0])
        declarations = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
        for row in step["verified_ports"]:
            query = declarations.get(row["ref"])
            if query and query["channel"].startswith("translation-"):
                translations.add(row["ref"])
                bound.append(dict(event=step["event"], before=step["before"], action=step["action"],
                                  definition=row["version"], query=row["ref"], support=row["support"],
                                  adopted=row["adopted"], status=row["status"]))
    changes = [w for w in audit["P24_confirmed_revisions"] if w["old_query"] in translations]
    later = [w for w in audit["P45_confirmed_revisions"] if w["adopted_query"] in translations
             and w["refuted_query"] in translations and w["prior_query"] in translations]
    return dict(game=game, ordinary_actions=audit["ordinary_actions"], bound_displacements=bound,
                changed_next_commands=changes, later_revised_uses=later)


def records(folder):
    return [json.loads(path.read_bytes()) for path in sorted(folder.glob("*.json"))]


def verify_legacy(root, public, routed, by_variant):
    contracts = Contracts(root / "protocol/v1")
    training = public / "training"
    recorded = [
        event for path in training.iterdir() for event in records(path / "events")
    ]
    event_ids = {e["event_id"] for e in recorded if e["action"]["id"] == 1}
    manifest = json.loads((public / "learn-input/manifest.json").read_bytes())
    origins = json.loads((public / "learn-input/origins.json").read_bytes())
    assert {origin["event_ref"] for origin in origins} == event_ids
    assert len(event_ids) == manifest["program_count"] == 8
    assert len({event["intervention_group"] for event in recorded}) == 8
    checkpoints = [
        json.loads((path / "result.json").read_bytes())
        for path in sorted((public / "learn-output").glob("round-*"))
    ]
    discovery = checkpoints[0]
    assert int(discovery["cost"]["final_total"]) < int(
        discovery["cost"]["pre_rewrite_input"]
    )
    assert discovery["definitions"] and len(discovery["calls"]) == len(event_ids)
    from scripts.v14_public_prefix import public_library_head
    pointer = public_library_head(public)["publication"]
    published = json.loads((public / "publication" / (pointer + ".json")).read_bytes())
    library = published["library"]
    assert len(library) == 1
    identity = library[0]["stable_id"]
    assert all(item["definition_ref"] == identity for item in published["calls"])
    assert all("fn_" not in program for program in published["rewritten_programs"])

    episode = public / "control"
    events = records(episode / "events")
    commands = records(episode / "commands")
    predictions = records(episode / "predictions")
    decisions = records(episode / "decisions")
    for event in events:
        contracts.validate(schema_id("v1", "event"), event)
    for command in commands:
        contracts.validate(schema_id("v1", "command"), command)
    for prediction in predictions:
        contracts.validate(schema_id("v1", "prediction"), prediction)
    assert [event["action"]["id"] for event in events] == [0, 1, 5, 1]
    assert [entry["selected"] for entry in decisions] == [1, 5, 1]
    for event, frame in zip(events, routed["panel-toggle"], strict=True):
        response = json.loads((episode / "blobs" / event["response_blob"]).read_bytes())
        assert response["frame"] == [frame]
    checks = records(episode / "checks")
    first, experiment, verified = checks
    assert first["frozen_expected"] == [2, 0] and first["actual"] == [0, 0]
    assert first["status"] == "revised"
    revision = first["revision"]
    assert revision["invalidated"] and revision["event_ref"] == first["event_ref"]
    for step in (experiment, verified):
        assert step["model_version"] == revision["replacement"]
        assert step["definition_ref"] == identity
    assert decisions[1]["candidates"][-1]["reason"] == "condition_false"
    assert verified["status"] == "supported" and verified["actual"] == [2, 0]
    assert predictions[-1]["guard_truth"] is True
    final = json.loads((public / "motion-summary.json").read_bytes())
    assert final["publication"] == pointer
    assert final["evaluation_model_before"] == final["evaluation_model_after"]
    mechanism = final["final_claim"]
    assert mechanism["query_scope"] == ["bound_support_displacement"]
    assert (
        mechanism["counterexamples"]
        == mechanism["excluded_counterexamples"]
        == [first["event_ref"]]
    )
    assert first["event_ref"] in mechanism["outstanding"]
    condition = mechanism["condition"]
    assert len(condition) == 1 and condition[0]["kind"] == "component_color"
    panel = by_variant["panel-toggle"].switch.panel
    assert condition[0]["position"] == [8 + panel[0] * 2, 12 + panel[1] * 2]
    assert len(condition[0]["offsets"]) == 16
    heldout, cropped = final["evaluation"]
    assert heldout["status"] == "supported" and heldout["actual"] == [2, 0]
    assert (
        cropped["status"] == "unknown"
        and cropped["reason"] == "condition_evidence_unavailable"
    )
    assert len(records(public / "evaluation-02/events")) == 1
    return {
        "definition": identity,
        "learned_cost": discovery["cost"],
        "independent_training_events": len(event_ids),
        "selected_public_actions": [d["selected"] for d in decisions],
        "counterexample": first["event_ref"],
        "withdrawn_claim": revision["withdrawn"],
        "active_claim": revision["replacement"],
        "condition": condition,
        "heldout": heldout["status"],
        "cropped": cropped["status"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--game")
    source.add_argument("--archived-fixture", type=Path, metavar="SCENARIOS")
    args = parser.parse_args()
    if args.game:
        report = verify_current(args.public, args.game)
    else:
        from tddesc_env.bench.build import read_plan, scenes
        plan = read_plan(args.archived_fixture)
        by_variant = {s.variant: s for s in scenes(plan, plan["training_seeds"][0])}
        trace = json.loads((args.public.parent / "private/traces/panel-toggle.json").read_bytes())
        routed = {"panel-toggle": [row["response"]["frame"][-1] for row in trace if row["path"].startswith("/api/cmd/")]}
        root = Path(__file__).resolve().parents[2]
        report = verify_legacy(root, args.public, routed, by_variant)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
