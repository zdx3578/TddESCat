"""Check whether a missed target reappeared on the next use of the same caller."""
import argparse
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import file_digest, read  # noqa: E402
from scripts.v22_generated_routes import use_key  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_experiments import continuation, follow_measurement  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402
from tests.bench.v22_generated_successors import trial  # noqa: E402
from tests.bench.v22_guarded_preparations import projection  # noqa: E402
from tests.bench.v22_route_scope import verified_decision  # noqa: E402


def next_matching(history, first, caller):
    level = history[first]["response"]["levels_completed"]
    for j in range(first+1, len(history)):
        cmd, reply = history[j]["action"], history[j]["response"]
        if (cmd[0] in (0, 7) or reply["full_reset"] or reply["state"] != "NOT_FINISHED"
                or reply["levels_completed"] != level):
            break
        if list(cmd) == caller:
            return j
    return None


def same_use(caller, prior, current):
    return bool(current and current["id"] == prior["id"]
                and use_key(caller, prior) == use_key(caller, current))


def identify(p, result, seed, archive):
    history, i, caller = seed["history"], p["step"], p["caller"]
    first = verified_decision(seed, dict(command=p["command"], decision_sha256=p["decisions"][1]), archive)
    anchor = first["generated_reads"]["anchor"]
    effect = first["generated_route"]["offer"]["effect"]
    key = use_key(caller, effect)
    j = next_matching(history, i, caller)
    entry = dict(game=p["game"], step=i, closed=j, program=effect["id"], key=key,
                 caller=caller, original=result["members"], start=next(r["step"] for r in history if r["event"] == anchor))
    if j is None:
        return dict(entry, status="no_later_command")
    active = projection(history, j, anchor, caller)[2].get(effect["id"])
    if not same_use(caller, effect, active):
        return dict(entry, status="different_use")
    # Recheck the actual signed successor, including its input domain. A
    # matching effect inferred from history alone does not prove consumption.
    issued = verified_decision(seed, dict(command=history[j]["command"], decision_sha256=history[j]["decision"]), archive)
    owner = issued["generated_route"]
    require(issued["generated_reads"]["anchor"] == anchor and owner["selected"] == caller
            and any(active == current for row in owner["predictions"] if row["command"] == caller
                    for current in row["effects"]), "unpaid delayed use")
    entry.update(status="same_use", actions=p["actions"], decision=history[j]["decision"],
                 owner=(owner["offer"] or {}).get("kind"), paid=owner["served"],
                 commands=[list(r["action"]) for r in history[i+1:j+1]],
                 members=effect["members"], value=effect["value"], guards=effect["guards"])
    observed = follow_measurement(history, entry)
    require(observed["matched"] and observed["program"] == entry["program"], "different procedure")
    entry["payoff"] = dict(current_program=entry["program"], actual=observed["errors"], prior=observed["prior_errors"])
    return entry


def delay(sources, decisions, original, roots, folder, collect):
    evidence = trial(sources, decisions, original, roots, "review")
    cases = read(original/"commit.json")["cases"]
    identities = {(field, r["evidence"][field]) for case in evidence["results"]
                  for r in case["arms"].values() for field in ("guid", "card")}
    with gzip.open(decisions) as stream:
        archive = json.load(stream)
    games = {}
    for source in sources:
        with gzip.open(source) as stream:
            [seed] = json.load(stream)
        authenticate(seed, len(seed["history"])-1)
        games[seed["game"]] = seed
    entries, tasks = [], []
    for p, result in zip(cases, evidence["results"], strict=True):
        if p["mode"] != "declined":
            continue
        e = identify(p, result, games[p["game"]], archive)
        entries.append(e)
        if e["status"] == "same_use" and e["original"] == "alternative_only":
            tasks.append((e, p, result))
    manifest = dict(commit=evidence["seal"], prior=file_digest(original/"summary.json"), entries=entries)
    bundle = None
    if collect:
        menu, bundle = plan()
        verify_bundle(bundle, menu)
        require(set(games) <= set(menu), "unknown game")
        folder.mkdir(parents=True)
        save(folder/"commit.json", manifest)
    require(read(folder/"commit.json") == manifest, "changed extension")
    seal = file_digest(folder/"commit.json")
    outcomes = []
    for e, p, result in tasks:
        game, i = e["game"], e["step"]
        first = {}
        for label, saved in p["reuse"].items():
            path = Path(saved["path"]) if saved else original/f"{game}-{i}-{label}.jsonl.gz"
            first[label] = (path, saved["seal"] if saved else evidence["seal"])
        if collect:
            (folder/game).mkdir(exist_ok=True)
        later = continuation(folder, games[game], e, e["actions"], None, identities, seal, bundle, inputs=first)
        require(all(arms[0] == result["arms"][k]["evidence"] for k, arms in later["arms"].items()),
                "different starting arms")
        outcomes.append(dict(later, game=game))
    report = dict(seal=seal, extensions=outcomes, new_identifiers=len(identities)-evidence["identifiers"])
    if collect:
        save(folder/"summary.json", report)
    require(read(folder/"summary.json") == report and file_digest(folder/"commit.json") == seal,
            "altered delay report")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("collect", "review"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("original", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--reuse", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    output = delay(args.sources, args.decisions, args.original, args.reuse, args.folder, args.mode == "collect")
    print(json.dumps(output, sort_keys=True))
