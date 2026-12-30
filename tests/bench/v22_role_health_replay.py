"""Read sealed historical public streams. Never run the agent or contact the SDK."""
from collections import Counter
from functools import lru_cache
import argparse
import json
from pathlib import Path
from time import perf_counter

from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
from scripts.v14_public_prefix import check_event_names, confirmed_public_response, ordered_event_paths, read_public_file
from scripts.v22_health import identity, require
from scripts.v22_live_health import check_scorecard_open
from scripts.v22_receipts import position_inputs
from scripts.v22_role_health import RoleHealth
from scripts.v22_step_readings import boundary


def replay(public, *, full_rebuild=False):
    pins = json.loads((Path(__file__).parents[2]/"config/official-public25-sources.json").read_bytes())
    source = json.loads(read_public_file(public, "arc-source.json")[0])
    game = source["game_id"]
    expected = pins["games"][game]
    require(source["environment"] == "official_offline_http" and source["catalog_sha256"] == pins["catalog_sha256"]
            and source["game_source_sha256"] == expected["source_sha256"]
            and source["metadata_sha256"] == expected["metadata_sha256"], "unknown public source")
    roles = RoleHealth(public)
    if full_rebuild:
        roles.project = lru_cache(maxsize=0)(position_inputs)
    previous = None
    counts = Counter()
    rows = []
    seconds = 0
    calls = Counter()
    for path in ordered_event_paths(public):
        event = json.loads(read_public_file(public, path.relative_to(public))[0])
        check_event_names(event)
        sequence = previous[0]["sequence"]+1 if previous else 1
        if not previous and event["sequence"] == 2:
            check_scorecard_open(public, event, game)
            sequence = 2
        require(event["sequence"] == sequence and event["event_id"] == path.stem
                and event["before_ref"] == (previous[0]["event_id"] if previous else None), "broken public chain")
        command = json.loads(read_public_file(public, Path("commands")/(event["command_ref"]+".json"))[0])
        check_receipt_command(command, event, game)
        data = confirmed_public_response(public, event, command)
        if event["action"]["id"]:
            decision = check_dispatch_seal(public, event, command, previous)
            prior = previous[1]
            status = boundary(event, prior, data, decision.get("adjacent_effect"))
            metrics, signals = Counter(), {}
            before = roles.project.cache_info()
            start = perf_counter()
            detail = roles.consume(event, decision, prior, data, status, metrics, signals)
            seconds += perf_counter()-start
            after = roles.project.cache_info()
            calls.update(projected=after.misses-before.misses, shared=after.hits-before.hits)
            rows.append(dict(event=path.stem, decision=event["dispatch"]["decision_sha256"],
                             response=event["response_blob"], counts=dict(metrics), status=status,
                             signals=signals, detail=detail))
            counts.update(metrics)
            if status != "continuous":
                roles.clear(isolated=(event, prior, data) if status == "isolated" else None)
        else:
            roles.clear()
        previous = event, data
    return dict(public=str(public), game=game, steps=len(rows), chain=identity(rows), counts=dict(counts),
                cost=dict(calls, seconds=seconds), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full-rebuild", action="store_true")
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    for folder in args.public:
        print(json.dumps(replay(folder, full_rebuild=args.full_rebuild), separators=(",", ":")), flush=True)
