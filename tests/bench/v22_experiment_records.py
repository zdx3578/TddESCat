"""核对已封存的公开事件、指令及派发，向标准输出写入有序的 gzip JSONL。

在原证据主机执行，输出文件放在另一个目录。可在仓库根目录通过标准输入运行。
python tests/bench/v22_experiment_records.py --commit SHA captures/*/*/public > records.jsonl.gz
"""
import argparse
from gzip import GzipFile
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

ROOT = Path.cwd() if __file__ == "<stdin>" else Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

from scripts.check_v13_process import check_dispatch_seal, check_receipt_command, require
from scripts.v14_public_prefix import check_event_names, confirmed_public_response, ordered_event_paths, read_public_file
from scripts.v22_live_health import check_scorecard_open
from scripts.v22_operational import action

FORMAT = "public-experiment-admission/1"


def project(decision, previous_round, outstanding):
    """Retain full ballots only at starts of service rounds, before any new binding."""
    arb = decision.get("task_arbitration", {})
    number = arb.get("round", previous_round)
    questions = {p["question"] for p in arb.get("candidates", ()) if p["ready"]}
    fresh = bool(arb) and questions.isdisjoint(outstanding)
    require(number == previous_round+int(fresh), "changed service round")
    require("search_experiment" not in decision and not any("search_probe" in p for p in arb.get("candidates", ())),
            "historical ballot already contains an experimental vote")
    ballot = None
    if fresh:
        ballot = dict(arb)
        if "source_replay" in arb:
            ballot["source_replay"] = dict(actual=arb["source_replay"]["actual"])
    route = decision.get("generated_route")
    return dict(round=number, remaining=arb.get("remaining_actions"), ballot=ballot,
                commands=[list(action(c["action"])) for c in decision.get("candidates", ())],
                reads=(decision.get("generated_reads") or {}).get("reads"),
                route=route and dict(offer=route["offer"], rebind=route["rebind"]),
                repeat_confirmation=decision.get("repeat_confirmation"),
                effect_comparison=dict(stage=(decision.get("effect_comparison") or {}).get("stage")))


def records(public, commit, pins):
    raw = read_public_file(public, "supervision.json")[0]
    supervision = json.loads(raw)
    require(supervision["implementation_status"] == "verified" and supervision["implementation_commit"] == commit,
            "unverified historical build")
    source = json.loads(read_public_file(public, "arc-source.json")[0])
    game = source["game_id"]
    expected = pins["games"][game]
    require(source["environment"] == "official_offline_http" and source["catalog_sha256"] == pins["catalog_sha256"]
            and source["game_source_sha256"] == expected["source_sha256"]
            and source["metadata_sha256"] == expected["metadata_sha256"], "unverified public source")
    paths = ordered_event_paths(public)
    require(paths, "missing public events")
    yield dict(kind="start", game=game, count=len(paths), supervision=sha256(raw).hexdigest())
    previous, number, outstanding = None, 0, set()
    for path in paths:
        raw = read_public_file(public, path.relative_to(public))[0]
        event = json.loads(raw)
        check_event_names(event)
        sequence = previous[0]["sequence"]+1 if previous else 1
        if previous is None and event["sequence"] == 2:
            check_scorecard_open(public, event, game)
            sequence = 2
        require(event["sequence"] == sequence and event["event_id"] == path.stem and
                event["before_ref"] == (previous[0]["event_id"] if previous else None), "broken public chain")
        command = json.loads(read_public_file(public, Path("commands")/(event["command_ref"]+".json"))[0])
        check_receipt_command(command, event, game)
        data = confirmed_public_response(public, event, command)
        row = dict(kind="receipt", event_hash=sha256(raw).hexdigest(),
                   event={k: event[k] for k in ("event_id", "before_ref", "sequence", "action", "completion",
                                                 "command_ref", "response_blob")},
                   data={k: data[k] for k in ("frame", "available_actions", "state", "full_reset",
                                               "levels_completed", "win_levels")})
        if event["action"]["id"]:
            require(previous and event.get("dispatch"), "unsealed decision")
            decision = check_dispatch_seal(public, event, command, previous)
            view = project(decision, number, outstanding)
            number = view["round"]
            if arb := decision.get("task_arbitration"):
                outstanding = set(arb["ready"])-set(arb["served"])
            row.update(decision_hash=event["dispatch"]["decision_sha256"], decision=view)
        yield row
        previous = event, data


def export(paths, commit, out):
    require(re.fullmatch("[a-f0-9]{40}", commit), "expected full build identity")
    pins = json.loads((ROOT/"config/official-public25-sources.json").read_bytes())
    seen = set()
    chain = sha256()
    with GzipFile(filename="", mode="wb", fileobj=out, compresslevel=2, mtime=0) as archive:
        def write(row):
            body = (json.dumps(row, separators=(",", ":"), allow_nan=False)+"\n").encode()
            chain.update(body)
            archive.write(body)

        write(dict(format=FORMAT, commit=commit, sessions=len(paths)))
        for public in paths:
            for row in records(public, commit, pins):
                if row["kind"] == "start":
                    require(row["supervision"] not in seen, "repeated archived session")
                    seen.add(row["supervision"])
                write(row)
        require(len(seen) == len(paths), "missing session")
        write(dict(kind="end", digest=chain.hexdigest()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--commit", required=True)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    export(args.public, args.commit, sys.stdout.buffer)
