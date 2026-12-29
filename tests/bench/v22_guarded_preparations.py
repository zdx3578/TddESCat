"""Check true continuous preparation holds and the original caller after both branches."""
import argparse
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_forks import run  # noqa: E402
from scripts.v22_generated_routes import frozen_effects, verify_subgoal  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from scripts.v22_route_scope import totals  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402
from tests.bench.v22_generated_prefix import raw_samples  # noqa: E402
from tests.bench.v22_route_scope import inspect, verified_decision  # noqa: E402


def guarded(plans):
    return [p for p in plans if p["kind"] == "prepare" and p["holds"]]


def assess(offer, start, first, second):
    e, holds = offer["effect"], offer["plan"]["holds"]
    members = e["members"]
    before, mid, final = [np.asarray(row["frame"][-1]) for row in (start, first, second)]
    require(before.shape == mid.shape == final.shape, "shifted joint comparison")
    damage = [[i, x, y, v, frame[y][x]] for i, frame in enumerate(first["frame"], 1)
              for x, y, v in holds if frame[y][x] != v]
    inputs = [mid[y, x] == e["prior"] for x, y in members]
    hits = [final[y, x] == e["value"] for x, y in members]
    restored = sum(int(before[y, x] != mid[y, x] and before[y, x] == final[y, x]) for x, y in members)
    difference = final != before
    for x, y in members:
        difference[y, x] = False
    prepared = all(inputs) and not damage
    return dict(members=len(members), input_hits=int(sum(inputs)), target_hits=int(sum(hits)), prepared=prepared,
                outcome=all(hits), complete=prepared and all(hits), restored=restored,
                guard_visits=len(first["frame"])*len(holds), damage=damage,
                later_guard_changes=sum(int(final[y, x] != v) for x, y, v in holds),
                net_outside=int(difference.sum()), progress=second["levels_completed"]-start["levels_completed"])


def projection(history, i, anchor, cmd):
    start = next(j for j, r in enumerate(history[:i]) if r["event"] == anchor)
    samples = raw_samples(history[start:i])
    frame = np.asarray(history[i-1]["response"]["frame"][-1], dtype=np.uint8)
    return samples, frame, frozen_effects(samples, frame, cmd)


def binding(offer, table):
    """Compare all generators on exactly the same prior, sites, phase and outcome."""
    a = offer["effect"]
    for b in table.values():
        if a["phase"] != b["phase"] or a["members"] != b["members"]:
            continue
        errors = []
        for slot, key in ((2, "prior"), (4, "value")):
            if a[key] != b[key]:
                errors.extend([slot, j, 1, 2] for j in range(1, len(a["members"])+1))
        return dict(status="natural" if a["id"] == b["id"] and not errors else "rejected",
                    failures=errors, missing=[])
    return dict(status="missing")


def assignment(seed, archive):
    history = seed["history"]
    authenticate(seed, len(history)-1)
    seed["plans"] = guarded(seed["plans"])
    issued = {r["event"]: r for r in seed["issued"]}
    scheduled = []
    for p in seed["plans"]:
        i = p["step"]
        decision = verified_decision(seed, p, archive)
        issue = decision["generated_route"]
        offer = issue["offer"]
        require(issue["served"] == p["served"] and offer["kind"] == "prepare"
                and offer["scope"] == p["family"] and offer["proof"] == p["proof"]
                and offer["command"] == p[p["generated_arm"]], "changed protected request")
        anchor = decision["generated_reads"]["anchor"]
        samples, frame, table = projection(history, i, anchor, offer["command"])
        verify_subgoal(offer["plan"], offer["effect"], offer["command"], frame, samples, table)
        caller = offer["plan"]["caller"]
        next_step = None
        if p["served"]:
            row, following = history[i:i+2]
            source, successor = issued[row["event"]], issued[following["event"]]
            record = verified_decision(seed, dict(command=following["command"],
                                                decision_sha256=following["decision"]), archive)
            next_issue = record["generated_route"]
            status = next_issue["rebind"]
            require(source["handoff"] == "ready" and successor["opened"] == row["event"] == status["event"],
                    "different or unsuccessful opening action")
            _, _, forecast = projection(history, i+1, anchor, caller)
            expected = dict(binding(offer, forecast), event=row["event"])
            require(status == expected, "invalid naturality report")
            executed = successor["handoff"] == "executed"
            if executed:
                require(status["status"] == "natural" and successor["served"]
                        and successor["kind"] == "continue" and caller == successor["selected"],
                        "unbound reissue")
            next_step = dict(action=successor["selected"], event=following["event"], step=i+1,
                             served=successor["served"], kind=successor["kind"], rebind=status,
                             handoff=successor["handoff"], executed=executed, command=following["command"],
                             decision=following["decision"])
        scheduled.append(dict(step=i, pair=p["id"], command=offer["command"], caller=caller, anchor=anchor,
                              witnesses=offer["effect"].get("guard_witnesses", []), successor=next_step))
    return dict(game=seed["game"], prefix=seed["prefix"], plans=seed["plans"], cases=scheduled)


def caller_trial(seed, task, index, folder, archive, used, seal, bundle):
    game, history = seed["game"], seed["history"]
    p = seed["plans"][index]
    i = p["step"]
    offer = verified_decision(seed, p, archive)["generated_route"]["offer"]
    caller = task["caller"]
    root = folder/game/"generated"
    pair_seal = file_digest(root/"scheduled.json")
    out = folder/game/("caller-"+str(i))
    results = {}
    with ExitStack() as stack:
        if bundle is not None:
            out.mkdir()
            endpoint = stack.enter_context(official(bundle, out))
        for label in ("selected", "alternative"):
            arm, first = read_arm(game, history[:i], p[label], root/label/(str(index)+".jsonl.gz"), pair_seal)
            results[label] = dict(status=arm["status"], second=None, comparison=None)
            if arm["status"] != "aligned":
                continue
            if caller[0] not in first["available_actions"]:
                results[label]["status"] = "unavailable"
                continue
            prefix = history[:i]+[dict(action=tuple(p[label]), response=first, event=arm["sha256"])]
            wire = out/(label+".jsonl.gz")
            require(file_digest(folder/"commit.json") == seal and file_digest(root/"scheduled.json") == pair_seal,
                    "changed plan or caller")
            if bundle is not None:
                capture_arm(endpoint, game, prefix, caller, wire, seal)
            second, reply = read_arm(game, prefix, caller, wire, seal)
            for field in ("guid", "card"):
                key = field, second[field]
                require(key[1] and key not in used, "repeated caller identity")
                used.add(key)
            result = results[label]
            result.update(status=second["status"], second=second)
            if second["status"] != "aligned":
                continue
            metrics = assess(offer, history[i-1]["response"], first, reply)
            if metrics["prepared"]:
                _, _, forecast = projection(prefix, i+1, task["anchor"], caller)
                metrics["rebind"] = binding(offer, forecast)
            else:
                metrics["rebind"] = None
            metrics["eligible_sequence"] = bool(metrics["complete"] and metrics["rebind"]["status"] == "natural")
            actual = task["successor"]
            if label == "selected" and actual["action"] == caller:
                require(reply == history[i+1]["response"], "different original caller reply")
            result.update(comparison=metrics)
    return dict(game=game, step=i, issued=task["successor"], arms=results)


def trial(sources, folder, decisions, collect):
    with gzip.open(decisions) as stream:
        archive = json.load(stream)
    jobs, manifest = [], []
    for source in sources:
        with gzip.open(source) as stream:
            [seed] = json.load(stream)
        selected = assignment(seed, archive)
        jobs.append(seed)
        manifest.append(dict(selected, source=file_digest(source)))
    require(jobs and len({item["game"] for item in jobs}) == len(jobs), "duplicate study game")
    expected = {p["decision_sha256"] for item in manifest for p in item["plans"]}
    expected.update(c["successor"]["decision"] for item in manifest for c in item["cases"] if c["successor"])
    require(expected == set(archive), "missing or extra decisions")
    precommit = dict(jobs=manifest, decisions=file_digest(decisions), caller_policy="both branches of paid prepares")
    bundle = None
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(all(j["game"] in games for j in jobs), "unlisted game")
        folder.mkdir(parents=True)
        save(folder/"commit.json", precommit)
    require(read(folder/"commit.json") == precommit, "changed study assignment")
    seal = file_digest(folder/"commit.json")
    used, scope, calls = set(), [], []
    for seed, schedule in zip(jobs, manifest, strict=True):
        root = folder/seed["game"]
        require(file_digest(folder/"commit.json") == seal, "changed commitments")
        if collect:
            root.mkdir()
            save(root/"scheduled.json", [])
            run(bundle, root, seed["game"], seed["history"], seed["plans"])
        scope.extend(inspect(seed, folder, [], used, archive))
        for index, task in enumerate(schedule["cases"]):
            if task["successor"]:
                calls.append(caller_trial(seed, task, index, folder, archive, used, seal, bundle))
    report = dict(seal=seal, identifier_count=len(used), evidence=scope, totals=totals(scope), callers=calls)
    report = json.loads(json.dumps(report))
    if collect:
        save(folder/"summary.json", report)
    require(read(folder/"summary.json") == report and file_digest(folder/"commit.json") == seal,
            "changed protection or caller report")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["collect", "review", "check"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("decisions", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    if args.mode == "check":
        with gzip.open(args.decisions) as stream:
            archive = json.load(stream)
        for path in args.sources:
            with gzip.open(path) as stream:
                [sample] = json.load(stream)
            item = assignment(sample, archive)
            print(item["game"], len(item["plans"]), sum(bool(r["successor"]) for r in item["cases"]))
    else:
        print(json.dumps(trial(args.sources, args.folder, args.decisions, args.mode == "collect"), sort_keys=True))
