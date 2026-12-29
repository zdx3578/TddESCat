"""Check expired and used successors against the actual competing complete command."""
import argparse
from contextlib import nullcontext
import gzip
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_routes import binding_proof, verify_subgoal  # noqa: E402
from scripts.v22_operational import action, legal, require  # noqa: E402
from scripts.v22_route_scope import bound  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402
from tests.bench.v22_guarded_preparations import assess, projection  # noqa: E402
from tests.bench.v22_route_scope import verified_decision  # noqa: E402


def branch(caller, issue):
    """Keep signed removal, arbitration loss and failed rebind as separate interventions."""
    selected, offer = issue["selected"], issue["offer"]
    if issue["rebind"]["status"] != "natural":
        require(not offer or offer["kind"] != "continue", "non-natural continuation awarded")
        return "rejected", caller
    require(offer and offer["kind"] == "continue" and offer["command"] == caller,
            "original caller differs from rebound program")
    if issue["served"]:
        require(selected == caller, "unserved continuation")
        return "issued", issue["without"]
    return "declined", caller


def result(left, right):
    if left is None or right is None:
        return "incomparable"
    return ("both" if right else "selected_only") if left else ("alternative_only" if right else "neither")


def prior_arms(roots):
    """Index requests only. The first exact trace is used irrespective of its answer."""
    collected = {}
    for root in roots:
        seals = {file_digest(p) for name in ("commit.json", "scheduled.json") for p in root.rglob(name)}
        for wire in sorted(root.rglob("*.jsonl.gz")):
            with gzip.open(wire) as stream:
                first = json.loads(next(stream))
                require(first["path"] == "/api/scorecard/open" and first["seal"] in seals, "unsealed old arm")
                next(stream)
                path, game = [], None
                for line in stream:
                    request = json.loads(line)
                    next(stream)
                    require(request["seal"] == first["seal"], "crossed archived commitment")
                    command = request["path"]
                    if command == "/api/scorecard/close":
                        break
                    data = request["request"]
                    game = game or data["game_id"]
                    require(game == data["game_id"], "crossed games")
                    cmd = 0 if command == "/api/cmd/RESET" else int(command.removeprefix("/api/cmd/ACTION"))
                    path.append((cmd, data.get("x", -1), data.get("y", -1)))
            entry = dict(path=str(wire), seal=first["seal"], sha256=file_digest(wire))
            collected.setdefault((game, tuple(path)), entry)
    return collected


def assign(seed, i, archive, cached):
    game, history = seed["game"], seed["history"]
    opening, following = history[i-1:i+1]
    plans = {p["step"]: p for p in seed["plans"]}
    start = verified_decision(seed, plans[i-1], archive)
    current = verified_decision(seed, plans[i], archive)
    offer = start["generated_route"]["offer"]
    issue = current["generated_route"]
    before = opening["event"]
    require(start["generated_route"]["served"] and offer["kind"] == "prepare"
            and offer["command"] == list(opening["action"]) and issue["before"] == before
            and issue["selected"] == list(following["action"]), "unpaid opening or different action")
    samples, frame, table = projection(history, i-1, start["generated_reads"]["anchor"], offer["command"])
    verify_subgoal(offer["plan"], offer["effect"], offer["command"], frame, samples, table)
    caller = offer["plan"]["caller"]
    _, mid, table = projection(history, i, current["generated_reads"]["anchor"], caller)
    valid = legal(caller, mid, opening["response"]["available_actions"])
    admitted = valid and any(action(r["action"]) == tuple(caller) for r in current["candidates"])
    live = dict(offer, event=before, sources={before, *offer["plan"]["sources"]})
    proof = binding_proof(live, before, set(current["generated_reads"]["reads"]), admitted, mid, lambda: table)
    require(proof == issue["rebind"], "incorrect replacement evidence")
    mode, other = branch(caller, issue)
    require(valid and other and issue["selected"] != other
            and legal(other, mid, opening["response"]["available_actions"]),
            "unavailable original or comparison command")
    row = next(r for r in seed["issued"] if r["event"] == following["event"])
    require(row["opened"] == before and (row["handoff"] in ("executed", "refuted") if mode == "issued"
                                          else row["handoff"] == "expired"),
            "unbound successor receipt")
    scope = bound(current, plans[i], mid)
    choice = current["task_arbitration"]["choice"]
    actions = dict(selected=issue["selected"], alternative=other)
    ancestor = tuple(item["action"] for item in history[:i])
    reuse = {k: cached.get((game, (*ancestor, tuple(cmd)))) for k, cmd in actions.items()}
    return dict(game=game, step=i, before=before, prefix=following["prefix"], command=following["command"],
                decisions=[opening["decision"], following["decision"]], caller=caller,
                mode=mode, actions=actions, arbitration=choice["source"], reason=choice["reason"],
                binding=proof, endpoint=scope["endpoint"], reads=scope["reads"], reuse=reuse)


def assignments(sources, archive, roots):
    cached = prior_arms(roots)
    seeds, cases = {}, []
    for source in sources:
        with gzip.open(source) as stream:
            [seed] = json.load(stream)
        history = seed["history"]
        game = seed["game"]
        require(game not in seeds, "duplicate game")
        authenticate(seed, len(history)-1)
        seeds[game] = seed
        steps = {h["event"]: h["step"] for h in history}
        for row in seed["issued"]:
            if row["handoff"] == "ready":
                i = steps[row["event"]]+1
                require(i < len(history), "unresolved last preparation")
                cases.append(assign(seed, i, archive, cached))
    require(cases and len({(c["game"], c["prefix"]) for c in cases}) == len(cases)
            and set(archive) == {h for p in cases for h in p["decisions"]}, "incomplete or duplicated opportunities")
    return cases, seeds

def compare(seed, p, archive, folder, seal, endpoint, used):
    game, i = p["game"], p["step"]
    history = seed["history"]
    start, mid, actual = [row["response"] for row in history[i-2:i+1]]
    opening = next(x for x in seed["plans"] if x["step"] == i-1)
    offer = verified_decision(seed, opening, archive)["generated_route"]["offer"]
    arms, goals, protected = {}, [], []
    for key, command in p["actions"].items():
        require(file_digest(folder/"commit.json") == seal, "changed study assignment")
        previous = p["reuse"][key]
        if previous:
            path, tag = Path(previous["path"]), previous["seal"]
            require(file_digest(path) == previous["sha256"], "changed reusable wire")
        else:
            path, tag = folder/f"{game}-{i}-{key}.jsonl.gz", seal
            if endpoint:
                capture_arm(endpoint, game, history[:i], command, path, tag)
        evidence, reply = read_arm(game, history[:i], command, path, tag)
        for name in ("guid", "card"):
            identity = name, evidence[name]
            require(identity[1] and identity not in used, "duplicate arm identity")
            used.add(identity)
        metrics = None
        if evidence["status"] == "aligned":
            metrics = assess(offer, start, mid, reply)
            require(metrics["prepared"], "unpaid preparation gate")
            final = reply["frame"][-1]
            metrics["end_violations"] = [[x, y, value, final[y][x]] for x, y, value in p["endpoint"]
                                         if final[y][x] != value]
            metrics["changed_inputs"] = sum(final[y][x] != v for x, y, v in p["reads"])
            if key == "selected":
                require(reply == actual, "unreproduced actual intervention")
        goals.append(metrics and metrics["complete"])
        protected.append(metrics and metrics["complete"] and not metrics["end_violations"])
        arms[key] = dict(evidence=evidence, comparison=metrics)
    return dict(game=game, step=i, mode=p["mode"], arms=arms,
                members=result(*goals), with_endpoint=result(*protected))


def trial(sources, decisions, folder, roots, mode):
    with gzip.open(decisions) as stream:
        archive = json.load(stream)
    cases, seeds = assignments(sources, archive, roots)
    old = sum(bool(wire) for p in cases for wire in p["reuse"].values())
    task = dict(sources=[file_digest(s) for s in sources], decisions=file_digest(decisions), cases=cases,
                reused=old, new=2*len(cases)-old)
    if mode == "check":
        return task
    if mode == "collect":
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(set(seeds) <= set(games), "unlisted game")
        folder.mkdir(parents=True)
        save(folder/"commit.json", task)
    require(read(folder/"commit.json") == task, "changed original assignment")
    seal = file_digest(folder/"commit.json")
    context = official(bundle, folder) if mode == "collect" and task["new"] else nullcontext(None)
    used = set()
    with context as endpoint:
        results = [compare(seeds[p["game"]], p, archive, folder, seal, endpoint, used) for p in cases]
    names = {f"{p['game']}-{p['step']}-{key}.jsonl.gz" for p in cases for key, wire in p["reuse"].items() if not wire}
    require(names == {p.name for p in folder.glob("*.jsonl.gz")} and len(used) == len(cases)*4,
            "missing or extra arm")
    report = dict(seal=seal, reused=old, new=task["new"], identifiers=len(used), results=results)
    if mode == "collect":
        save(folder/"summary.json", report)
    require(read(folder/"summary.json") == report and file_digest(folder/"commit.json") == seal,
            "altered successor assessment")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("check", "collect", "review"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("--reuse", nargs="+", type=Path, default=[])
    args = parser.parse_args()
    print(json.dumps(trial(args.sources, args.decisions, args.folder, args.reuse, args.mode), sort_keys=True))
