"""Retrospective scope audit. Reads an existing comparison, never starts an SDK."""
import argparse
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v14_public_prefix import read_public_file  # noqa: E402
from scripts.v22_forks import file_digest, read, read_arm, timeline  # noqa: E402
from scripts.v22_generated_forks import requests, review  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from scripts.v22_route_scope import bound, inverse, measure, totals  # noqa: E402
from tests.bench.v22_fork_review import review_game  # noqa: E402
from tests.bench.v22_generated_experiments import select  # noqa: E402
from tests.bench.v22_generated_partial import authenticate  # noqa: E402


def verified_decision(job, p, archive):
    signature = p["decision_sha256"]
    if archive is None:
        raw = read_public_file(Path(job["public"]), Path("decisions")/(p["command"]+".json"))[0]
    else:
        raw = archive[signature].encode()
    require(sha256(raw).hexdigest() == signature, "different original dispatch")
    record = json.loads(raw)
    require(record["command_id"] == p["command"], "unbound original dispatch")
    return record


def cases(source, folder, subset):
    with gzip.open(source) as stream:
        for seed in json.load(stream):
            authenticate(seed, len(seed["history"])-1)
            if subset:
                seed["plans"] = select(seed["plans"])
            yield folder, seed, []


def formal(folder, identities):
    schedule = read(folder/"schedule.json")
    require(file_digest(folder/"schedule.json") == read(folder/"summary.json")["schedule"],
            "unbound formal schedule")
    for job in schedule["attempts"]:
        if "generated" not in job:
            continue
        game = job["game"]
        history = timeline(Path(job["public"]), game)
        _, legacy = review_game(folder/game, game, history, job["plans"], identities)
        yield folder, dict(job, plans=job["generated"], history=history), legacy


def inspect(job, folder, legacy, identities, archive):
    game = job["game"]
    history, plans = job["history"], job["plans"]
    base = folder/game
    root = base/"generated"
    tasks = requests(history, plans, legacy)
    scopes = [bound(verified_decision(job, task["plan"], archive), task["plan"],
                    history[task["index"]-1]["response"]["frame"][-1]) for task in tasks]
    verified = review(base, game, history, plans, legacy, identities)
    result = []
    for n, (task, scope, recorded) in enumerate(zip(tasks, scopes, verified["cases"], strict=True)):
        i, p = task["index"], task["plan"]
        slot = task["reuse"]
        path, index = (root, n) if slot is None else (base, slot)
        seal = file_digest(path/"scheduled.json")
        before = history[i-1]["response"]["frame"][-1]
        arms = {}
        for k, label in enumerate(("selected", "alternative")):
            wire = path/label/(str(index)+".jsonl.gz")
            proof, reply = read_arm(game, history[:i], p[label], wire, seal)
            require(proof == verified["receipts"][n]["arms"][label], "different comparison replies")
            arms[label] = None
            if recorded["comparable"]:
                a = measure(scope, p, before, reply["frame"], label)
                require(a["goal"] == recorded["own_goal"][k]
                        and a["external"]["changed"] == recorded["outside"][k],
                        "different original target or outside change")
                # In the older comparison, optional forced conservation of an
                # input and a real preparatory obligation shared one field.
                observed = sorted(a["throughout"]["violations"]+[
                    [t, x, y, v, frame[y][x]] for t, frame in enumerate(reply["frame"], 1)
                    for x, y, v in scope["reads"] if frame[y][x] != v])
                require(observed == sorted(recorded["damage"][k]), "changed originally recorded guard effects")
                arms[label] = a
        result.append(dict(game=game, step=p["step"], prefix=p["prefix"], command=p["command"],
                           decision=p["decision_sha256"], mode=p["mode"], kind=p["kind"], scope=scope,
                           generated_arm=p["generated_arm"], served=p["served"], arms=arms,
                           inverse=inverse(p, scope, arms)))
    return result


def report(args):
    identities = set()
    source = {}
    jobs = []
    if args.formal:
        require(not args.cases and not args.experiments and not args.decisions, "crossed evidence packages")
        source["schedule"] = file_digest(args.formal/"schedule.json")
        jobs = list(formal(args.formal, identities))
    for subset, files in ((False, args.cases), (True, args.experiments)):
        for seed, folder in files:
            source[seed.name] = file_digest(seed)
            jobs.extend(cases(seed, folder, subset))
    require(jobs and len(jobs) == len({j["game"] for _, j, _ in jobs}), "empty or repeated games")
    archive = None
    if args.decisions:
        source["decisions"] = file_digest(args.decisions)
        with gzip.open(args.decisions) as stream:
            archive = json.load(stream)
        requested = {p["decision_sha256"] for _, j, _ in jobs for p in j["plans"]}
        require(requested == set(archive), "missing or unrequested decisions")
    rows = [row for folder, job, legacy in jobs for row in inspect(job, folder, legacy, identities, archive)]
    return dict(source=source, identities=len(identities), totals=totals(rows), cases=rows,
                by_game={job["game"]: totals([r for r in rows if r["game"] == job["game"]])
                         for _, job, _ in jobs},
                by_kind={kind: totals([r for r in rows if r["kind"] == kind])
                         for kind in ("experiment", "prepare", "continue")},
                causal_credit=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, action="append", nargs=2, default=[])
    parser.add_argument("--experiments", type=Path, action="append", nargs=2, default=[])
    parser.add_argument("--decisions", type=Path, help="gzip of SHA-256 to unmodified decision JSON")
    parser.add_argument("--formal", type=Path, help="completed and verified v22 intervention folder")
    print(json.dumps(report(parser.parse_args()), sort_keys=True))
