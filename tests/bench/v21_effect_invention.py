"""Rebuild every learned guard and evaluate every later call from raw frames."""

import argparse
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v21_effect_invention import InventionAudit, require


def review(public, image, *, compare_reads=False):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    if image is not None:
        require(image["game"] == game, "Wrong effect invention source")
        rows = iter(image["rows"])
        session = dict(frozen=False, effect_invention_version=1, confirmation_source_version=2,
                       effect_transport_version=image.get("effect_transport_version", 0),
                       phase_branch_version=image.get("phase_branch_version", 0),
                       read_generation_version=image.get("read_generation_version", 0),
                       read_factor_version=image.get("read_factor_version", 0),
                       read_opportunity_version=image.get("read_opportunity_version", 0))
    else:
        session = json.loads((public / "learning/session.json").read_bytes())
    audit = InventionAudit(compare_reads=compare_reads)
    from scripts.v22_phase_lineage import PhaseLineage, replay_uses
    lineage = PhaseLineage()
    previous = None
    for path in sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.split("-c")[-1])):
        event = json.loads(path.read_bytes())
        require(event["before_ref"] == (previous[0]["event_id"] if previous else None), "Broken prefix")
        check_command_binding(public, event, game, previous=previous)
        response = public_response(public, event)
        require(response["game_id"] == game, "Wrong game")
        if not event["action"]["id"]:
            audit.reset()
            lineage.reset()
        else:
            ref = event["command_ref"] + ".json"
            check = json.loads((public / "checks" / ref).read_bytes())
            require(check["event_ref"] == event["event_id"], "Changed confirmation origin")
            if image is not None:
                row = next(rows, None)
                require(row is not None, "Missing forecast")
                decision = dict(effect_invention=row["decision"],
                                effect_transport_version=session["effect_transport_version"],
                                phase_branch_version=session["phase_branch_version"],
                                read_generation_version=session["read_generation_version"],
                                read_factor_version=session.get("read_factor_version", 0),
                                read_opportunity_version=session.get("read_opportunity_version", 0))
                check["effect_invention"] = row["judgment"]
            else:
                decision = json.loads((public / "decisions" / ref).read_bytes())
            audit.verify(session, decision, check, event, previous, response, lineage=lineage)
            if session.get("phase_branch_version") and not session["frozen"]:
                ticket, result = decision["effect_invention"], check["effect_invention"]
                uses = replay_uses(event, ticket, result)
                group = (check.get("repeat_confirmation") or {}).get("group")
                lineage.record(event, ticket, result, uses, group, previous[1], response)
        previous = event, response
    require(image is None or next(rows, None) is None, "Unknown receipt")
    report = dict(game=game, **audit.report())
    if compare_reads and audit.reader is not None:
        from scripts.v22_read_health import measured_methods, method_counts
        methods, report["read_generation_comparisons"] = measured_methods(audit)
        report["read_health"] = dict(**methods, populations=method_counts(methods), fixed_replay=image is not None)
    if session.get("phase_branch_version") and not session["frozen"]:
        report["phase_lineage"] = dict(**lineage.report(), fixed_replay=image is not None)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--compare-reads", action="store_true")
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    images = json.loads(args.replay.read_bytes()) if args.replay else [None] * len(args.public)
    for source, sequence in zip(args.public, images, strict=True):
        print(json.dumps(review(source, sequence, compare_reads=args.compare_reads), sort_keys=True), flush=True)
