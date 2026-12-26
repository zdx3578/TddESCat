"""Seal the inputs for program discovery before evaluating a single descendant."""
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]

from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench.v22_response_audit import EXPERIMENT, observations, records

# The harness alone knows source identities. The learner receives no
# filenames, episode names, receipt labels, levels or posterior features.
ROUNDS = ("parent_training", "child_review", "child_use", "grandchild_review", "grandchild_use")


def assign(games, source):
    require(len(set(games)) == len(games) == 25, "incomplete parent population")
    order = sorted(games, key=lambda g: digest([source, g]))
    return {r: order[i::len(ROUNDS)] for i, r in enumerate(ROUNDS)}


def binding(points, grid):
    u, v = min(points)
    return dict(origin=[u, v], shape=[[x-u, y-v, grid[y][x]] for x, y in sorted(points)])


def visible(frame, shape, xy):
    u, v = xy
    return all(0 <= v+j < len(frame) and 0 <= u+i < len(frame[v+j]) and frame[v+j][u+i] == c
               for i, j, c in shape)


def rebind(frame, shape):
    # Enumeration order is part of the test contract. No origin comes from a reply.
    dx, dy, color = shape[0]
    for y, row in enumerate(frame):
        for x, c in enumerate(row):
            if c == color and visible(frame, shape, (x-dx, y-dy)):
                yield x-dx, y-dy


def row(frame, sites, xy, end=None):
    sites = sorted(sites)
    require(sites and len(set(sites)) == len(sites), "non-bijective role")
    result = dict(members=[list(pt) for pt in sites], click=list(xy),
                  before=[frame[y][x] for x, y in sites])
    if end is not None:
        result["answer"] = [end[y][x] for x, y in sites]
    return result


def fit_scope(observation):
    members, frame, trials = observation
    # Equal columns of the settled transition relation. Never assume
    # a number of objects, orientation, component or color vocabulary.
    columns = defaultdict(list)
    for x, y in members:
        before = frame[y][x]
        key = tuple((before, f[-1][y][x]) for _, f in trials)
        if any(i != j for i, j in key):
            columns[key].append((x, y))
    groups = [sorted(group) for group in columns.values() if len(group) > 1]
    groups.sort()
    require(len(groups) > 1 and all(set(g).isdisjoint(h) for i, g in enumerate(groups) for h in groups[:i]),
            "missing or overlapping training instances")
    bindings = [binding(g, frame) for g in groups]
    require(all(b["shape"] == bindings[0]["shape"] for b in bindings), "no common role")
    # Transport the intersection of tested legal parameter sets. No
    # distance, fitted reader or response is used to choose this cut.
    domain = set.intersection(*({(x-u, y-v) for (x, y), _ in trials} for (u, v), *_ in groups))
    require(domain, "no common interventions")
    rows = [row(frame, group, p, frames[-1]) for p, frames in trials for group in groups]
    return dict(rows=rows, shape=bindings[0]["shape"], origins=[b["origin"] for b in bindings],
                offsets=[list(p) for p in sorted(domain)], interventions=len(trials), frame=digest(frame))


def historical_regression(cut, observation):
    members, frame, trials = observation
    roots = [(u, v) for u, v in cut["origins"] if visible(frame, cut["shape"], (u, v)) and
             all((u+dx, v+dy) in members for dx, dy, _ in cut["shape"])]
    require(len(roots) == 1, "ambiguous historical replay")
    u, v = roots[0]
    sites = [(u+i, v+j) for i, j, _ in cut["shape"]]
    return [row(frame, sites, pt, frames[-1]) for pt, frames in trials]


def archive(game, digest_original):
    book = EXPERIMENT/"final"
    stream = records(book/"public"/(game+".jsonl.gz"), digest_original)
    for issue in stream:
        receipt, settlement = next(stream), next(stream)
        require(receipt["kind"] == "receipt" and settlement["kind"] == "settlement", "open archive command")
        command = [0, -1, -1] if issue["kind"] == "reset" else issue["value"]["action"]
        yield dict(action=command, response=receipt["value"])


def novel_scope(train, frame):
    known = {tuple(site) for site in train["origins"]}
    locations = [xy for xy in rebind(frame, train["shape"]) if xy not in known]
    # A role is tested only if its binding and every proposed command
    # are visible on the current pre-action image. Retain all alternatives.
    return [list((u, v)) for u, v in locations
            if all(0 <= v+j < len(frame) and 0 <= u+i < len(frame[v+j]) for i, j in train["offsets"])]


def prefix_plan(train, history):
    initial = history[0]
    frame = initial["response"]["frame"][-1]
    require(initial["action"] == [0, -1, -1] and 6 in initial["response"]["available_actions"],
            "no public click scope")
    roots = novel_scope(train, frame)
    require(roots, "no unused role instances")
    # A fresh branch must diverge from the archived interaction before
    # any frozen prediction is tested. It cannot be selected by its outcome.
    seen = {tuple(history[1]["action"])}
    possible = []
    for case in train["rows"]:
        cmd = (6, *case["click"])
        current = binding(case["members"], frame)
        if (cmd not in seen and case["answer"] != case["before"] and current["shape"] == train["shape"]
                and all((cmd[1]-u, cmd[2]-v) not in map(tuple, train["offsets"]) for u, v in roots)):
            possible.append(cmd)
            seen.add(cmd)
    require(possible, "no legal fresh prefix")
    return dict(reset=digest(initial["response"]), start=initial["action"], first=list(min(possible)),
                roots=roots, reserved=[list(cmd) for cmd in sorted(possible)],
                archived_next=history[1]["action"], scope="same_game_fresh_branch")


def recover():
    ancestor = EXPERIMENT/"final"/"summary.json"
    closure = EXPERIMENT/"closure-final"/"summary.json"
    population = json.loads(ancestor.read_bytes())["captures"]
    details = json.loads(closure.read_bytes())["observations"]
    require(len(details) == 2 and len({s["game"] for s in details}) == 1, "unexpected source panels")
    game = details[0]["game"]
    stream = observations()
    training = fit_scope(next(stream))
    require(training["interventions"] == 22, "unexpected training boundary")
    regression = historical_regression(training, next(stream))
    require(len(regression) == 11 and next(stream, None) is None, "wrong historical scope")
    first = archive(game, population[game])
    plan = prefix_plan(training, [next(first), next(first)])
    identity = dict(game=game, training=details[0]["sha256"], regression=details[1]["sha256"],
                    evidence=file_digest(closure), ancestor=file_digest(ancestor), prefix=population[game])
    holdouts = assign(population, identity["ancestor"])
    return dict(source=identity, train=training, historical=regression, unseen=plan, rounds=holdouts)


def freeze(output):
    data = recover()
    output.mkdir(exist_ok=False, parents=True)
    seals = {}
    for name, item in data.items():
        path = output/(name+".json")
        save(path, item)
        seals[name] = file_digest(path)
    save(output/"seal.json", seals)
    return seals


def verify(folder):
    expected = recover()
    seals = json.loads((folder/"seal.json").read_bytes())
    require(set(seals) == set(expected), "missing cut")
    for k, value in expected.items():
        path = folder/(k+".json")
        require(file_digest(path) == seals[k] and json.loads(path.read_bytes()) == value, "changed source "+k)
    return expected


if __name__ == "__main__":
    output = Path(sys.argv[1])
    freeze(output)
    x = verify(output)
    print(json.dumps(dict(seal=file_digest(output/"seal.json"), training=len(x["train"]["rows"]),
                          old=len(x["historical"]), unseen=x["unseen"], rounds=x["rounds"])))
