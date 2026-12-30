"""Recover and review a fixed opening segment without granting public50 status.

The partial export is deliberately separate from the sealed public50 reader.
Use the same raw M2/M3 audit, complete-command pair scheduler and HTTP reread.
"""
import argparse
import gzip
import json
import re
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2] if __file__ != "<stdin>" else Path.cwd()
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import digest, file_digest, read  # noqa: E402
from scripts.v22_generated_forks import requests, review, run, statistics  # noqa: E402
from scripts.v22_generated_reads import GeneratedReadAudit  # noqa: E402
from scripts.v22_generated_routes import RouteReview  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from scripts.v22_receipts import observation  # noqa: E402
from tests.bench.v21_common_online import audit, binding, classify  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402


def extract(public, count):
    """Stop at the predetermined boundary even if more outcomes now exist."""
    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public)
    m2, m3 = GeneratedReadAudit(strict_regions=strict, strict_projection=projected, strict_availability=available), RouteReview()
    game = public.parent.name
    history, signed = [], {}
    prefix = digest([game])

    def each(event, decision, check, prior, data):
        nonlocal prefix
        command = event["command_ref"]
        step = len(history)
        action = tuple(binding(event["action"]))
        require((not step) == (action[0] == 0), "expected a single opening episode")
        actual = observation(data)
        seal = (event.get("dispatch") or {}).get("decision_sha256")
        identity = event["event_id"]
        history.append(dict(command=command, event=identity, step=step, prefix=prefix,
                            action=action, response=actual, decision=seal))
        signed[identity] = file_digest(public/"events"/(identity+".json"))
        if step:
            require(seal == file_digest(public/"decisions"/(command+".json")), "unbound decision")
            boundary = classify(prior, event, data)
            if not decision.get("adjacent_effect") and boundary == "continuous":
                boundary = "isolated_probe"
            m3.verify(event, decision, check, prior, data, boundary, m2.samples, step, prefix)
            m2.verify(event, decision, check, prior, data, boundary)
        prefix = digest([prefix, action, actual])

    result = audit(public, partial=True, on_receipt=each, event_limit=count+1)
    require(result["version"] >= 57 and len(history) == count+1 and len(signed) == len(history),
            "missing original actions")
    return dict(game=game, public=str(public), signed=signed, source=result, history=history,
                prefix=prefix, plans=m3.scheduled, issued=m3.issued)


def authenticate(row, count):
    game = row["game"]
    prefix = digest([game])
    require(len(row["history"]) == count+1 == len(row["signed"])
            and set(row["signed"]) == {item["event"] for item in row["history"]}
            and all(re.fullmatch("[0-9a-f]{64}", tag) for tag in row["signed"].values()),
            "missing actions or signatures")
    for step, action in enumerate(row["history"]):
        expected = action["response"]["action_input"]
        echo = (expected["id"], expected["data"].get("x", -1), expected["data"].get("y", -1))
        require(action["step"] == step and action["event"] in row["signed"] and action["prefix"] == prefix
                and tuple(action["action"]) == echo, "different opening segment or command")
        action["action"] = echo
        prefix = digest([prefix, echo, action["response"]])
    require(prefix == row["prefix"] and [p["id"] for p in row["plans"]] ==
            [r["pair"] for r in row["issued"] if r["pair"]], "changed public schedule")
    requests(row["history"], row["plans"], [])
    return dict(game=game, plans=row["plans"], prefix=prefix)


def pairs(source, folder, *, collect=False, archived=False):
    with gzip.open(source) as stream:
        rows = json.load(stream)
    require(rows and len(rows) == len({r["game"] for r in rows}), "repeated game")
    count = len(rows[0]["history"])-1
    schedule = [authenticate(r, count) for r in rows]
    frozen = dict(source=file_digest(source), schedule=schedule, limit=count)
    target = folder/"commit.json"
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(all(r["game"] in games for r in rows), "unknown public game")
        folder.mkdir(parents=True)
        save(target, frozen)
    require(read(target) == frozen, "changed comparison selection")
    seal = file_digest(target)
    ids, cases = set(), []
    for row in rows:
        require(seal == file_digest(target), "precommitment changed")
        game = row["game"]
        root = folder/game
        if collect:
            root.mkdir()
            save(root/"scheduled.json", [])
            run(bundle, root, game, row["history"], row["plans"])
        cases.append(review(root, game, row["history"], row["plans"], [], ids))
        if collect:
            save(folder/"progress.json", cases)
    stages = tomllib.loads((ROOT/"config/v22_public25.toml").read_text())["stages"]
    report = statistics(cases, stages)
    require(read(folder/"progress.json") == cases and seal == file_digest(target)
            and len(ids) == 4*report["counts"]["planned"], "missing or repeated evidence")
    summary = dict(seal=seal, identifier_count=len(ids), metrics=report)
    if collect:
        save(folder/"summary.json", summary)
    published = read(folder/"summary.json")
    comparable = json.loads(json.dumps(summary))
    if archived:
        # The 3498f432 output predates the split into experimental uses
        # and the passive observer. Compare every field that build emitted.
        require(not collect, "old measurement format is read-only")
        metrics = comparable["metrics"]
        for key in ("by_kind", "by_kind_mode", "exercised"):
            del metrics[key]
        for bucket in [metrics["counts"], *metrics["by_action"].values(), *metrics["by_game"].values(),
                       *metrics["by_mode"].values(), *(c["counts"] for c in metrics["coordinates"])]:
            bucket.pop("companions", None)
            bucket.pop("paid_change", None)
    require(comparable == published, "summary differs from raw replies")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="task", required=True)
    export = commands.add_parser("export")
    export.add_argument("--steps", type=int, required=True)
    export.add_argument("public", type=Path, nargs="+")
    for operation in ("collect", "review"):
        task = commands.add_parser(operation)
        task.add_argument("source", type=Path)
        task.add_argument("folder", type=Path)
        if operation == "review":
            task.add_argument("--archived-3498f432", action="store_true")
    args = parser.parse_args()
    if args.task == "export":
        require(args.steps > 0, "empty opening")
        raw = json.dumps([extract(p, args.steps) for p in args.public], separators=(",", ":")).encode()
        sys.stdout.buffer.write(gzip.compress(raw, mtime=0))
    else:
        result = pairs(args.source, args.folder, collect=args.task == "collect",
                       archived=getattr(args, "archived_3498f432", False))
        print(json.dumps(result, sort_keys=True))
