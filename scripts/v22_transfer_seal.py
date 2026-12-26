"""Seal disjoint role programs before any new target instance is opened."""
from pathlib import Path
import json
import subprocess
import sys
from time import time_ns

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v14_public_prefix import ordered_event_paths, public_blob
from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment, runtime_paths
from tests.bench.v21_common_online import binding, classify
from tests.bench.v22_transfer_audit import verify_frozen, verify_study


def public_stream(game, public):
    previous = None
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        data = json.loads(public_blob(public, event["response_blob"]))
        cmd = binding(event["action"])
        require(event["completion"] == "confirmed" and event["event_id"] == path.stem
                and data["game_id"] == game and data["guid"], "incomplete or foreign source")
        if cmd[0]:
            require(previous and event["before_ref"] == previous, "crossed source predecessor")
            decision = public/"decisions"/(event["command_ref"]+".json")
            require(file_digest(decision) == event["dispatch"]["decision_sha256"], "unsealed source dispatch")
        yield dict(event=path.stem, action=cmd, response=data)
        previous = path.stem


def source_rows(game, stream):
    previous = None
    for r in stream:
        full = r["response"]
        # SDK archives omit the session fields. Actual captures must carry
        # both the session and game identities in the raw observations.
        public = dict(game_id=game, guid=r["archive"]) | full if "archive" in r else full
        require(public["game_id"] == game and public["guid"], "missing source session")
        event = {"action": {"id": r["action"][0]}}
        eligible = previous is not None and classify(previous, event, public) == "continuous"
        yield dict(game=game, event=r["event"], command=r["action"], continuous=eligible,
                   frame=public["frame"][-1])
        previous = public


def extract(directory, games, targets, read, runtime):
    require(games and len(set(games)) == len(games) and targets and len(set(targets)) == len(targets),
            "empty or repeated transfer population")
    directory.mkdir(parents=True, exist_ok=False)
    data = directory/"study.json"
    argv = julia_command(ROOT, runtime, "-O0", str(ROOT/"scripts/v22_transfer_seal.jl"), str(data), *targets)
    registration = dict(started_ns=time_ns(), games=games, targets=targets, command=argv)
    save(directory/"registration.json", registration)
    with (directory/"native.log").open("xb") as log:
        with subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                              env=julia_environment(runtime)) as proc:
            with watch_resources(directory, proc.pid, "transfer-source"):
                with proc.stdin as pipe:
                    for game in games:
                        for item in source_rows(game, read(game)):
                            pipe.write(json.dumps(item, separators=(",", ":")).encode()+b"\n")
                require(proc.wait() == 0, "native transfer extraction failed")
    result = json.loads(data.read_bytes())
    checks = verify_study(result, games, targets, read)
    save(directory/"review.json", checks)
    registered = {}
    for game in targets:
        foreign = result["plans"][game]["packet"]
        packets = dict(sealed=foreign, cold=dict(foreign, arm="cold", table=[], sources=[]))
        registered[game] = {}
        for arm, model in packets.items():
            path = directory/(game+"-"+arm+".json")
            save(path, model)
            registered[game][arm] = file_digest(path)
    seal = dict(registration=file_digest(directory/"registration.json"), study=file_digest(data),
                review=file_digest(directory/"review.json"), packets=registered, sealed_ns=time_ns())
    save(directory/"seal.json", seal)
    return seal, verify_frozen(directory, seal, games, targets)


def archive_sources():
    from tests.bench.v22_response_audit import EXPERIMENT
    from tests.bench.v22_task_cut import archive
    summary = EXPERIMENT/"final/summary.json"
    require(file_digest(summary) == json.loads((EXPERIMENT/"closure-final/summary.json").read_bytes())["source"],
            "unbound historical archive")
    hashes = json.loads(summary.read_bytes())["captures"]

    def stream(game):
        for i, turn in enumerate(archive(game, hashes[game])):
            yield dict(turn, archive=hashes[game], event=digest([hashes[game], i]))
    return list(hashes), stream


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Historical sealed-source regression only")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    games, stream = archive_sources()
    _, report = extract(args.output.resolve(), games, games, stream, runtime_paths(ROOT))
    print(json.dumps(report["source"]))
