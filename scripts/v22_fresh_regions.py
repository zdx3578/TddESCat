"""A single fresh game experiment selected outside the learner. Only the first public frame reaches seed()."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from scripts.v21_capture_identity import file_digest
from scripts.v22_command_regions import discover
from scripts.v22_operational import digest, require
from scripts.v22_reader_isolation import interval, load
from scripts.v22_region_trials import challenges, scores
from scripts.v22_sdk_branches import TrialEnvironments, read_arm, versions
from scripts.v22_whole_trials import ROOT, charge, compile_plan, native, seal


def seed(frame, menu):
    """Probe extrema and a center of each visible component; never treat those as object labels."""
    require(6 in menu and frame and 0 < len(frame) <= 64 and 0 < len(frame[0]) <= 64 and
            len({len(row) for row in frame}) == 1, "no comparable public click frame")
    unseen = {(x, y) for y, row in enumerate(frame) for x in range(len(row))}
    positions = len(unseen)
    commands = set()
    count = 0
    while unseen:
        group = [unseen.pop()]
        count += 1
        for x, y in group:
            for u, v in ((x-1, y), (x+1, y), (x, y-1), (x, y+1)):
                if (u, v) in unseen and frame[v][u] == frame[y][x]:
                    unseen.remove((u, v))
                    group.append((u, v))
        n = len(group)
        sx, sy = map(sum, zip(*group, strict=True))
        center = min(group, key=lambda z: ((z[0]*n-sx)**2 + (z[1]*n-sy)**2, z))
        commands.update((6, *p) for p in (min(group), center, max(group)))
    return dict(components=count, positions=positions, commands=list(map(list, sorted(commands))))


def select(program):
    """A single representative per proof, no repeated payment for equivalent hypotheses."""
    covered = {}
    for item in sorted(program["proposals"], key=lambda row: digest(row["command"])):
        key = item["program"], item["kind"], tuple(item["witness"])
        covered.setdefault(key, item["command"])
    return sorted(covered.values())


def collect(game, out, compiler, sdk):
    fresh = compiler is not None
    require(fresh == (sdk is not None), "partial trial")
    commit = (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
              if fresh else load(out, "intent")["generator"])
    intent = dict(generator=commit, game=game, sdk=versions(), authority=False, ordinary_credit=False)
    stamp = seal(out/"intent.json", intent, fresh)
    initial = (0, -1, -1)
    start = out/"start.jsonl.gz"
    if fresh:
        sdk.capture(game, [], initial, start, stamp)
    original, reply = read_arm(game, [], initial, start, stamp)
    ended = interval(start)[1]
    prefix = [dict(action=list(initial), response=reply)]
    require(reply["state"] == "NOT_FINISHED", "unavailable new game")
    frame, menu = reply["frame"][-1], reply["available_actions"]
    setup = seed(frame, menu)
    intro = seal(out/"sampling.json", dict(opening=original, prefix=digest(prefix), **setup), fresh)
    if fresh:
        (out/"sample").mkdir()
    paid, arms, _ = charge(out/"sample", sdk, game, prefix, setup["commands"],
                           dict(intent=stamp, sampling=intro), ended)
    attempts = [*setup["commands"]]
    stages = {}
    for name in ("first", "renewed"):
        if len(arms) < 2:
            stages[name] = dict(status="insufficient", eligible=len(arms))
            break
        live = out/name
        if fresh:
            live.mkdir()
        panel = dict(frame=frame, arms=arms)
        request = dict(frame=frame, menu=menu, exclude=sorted(attempts))
        plan, files = compile_plan(live, compiler, panel, request, generate=discover)
        commands = select(plan)
        require(set(map(tuple, commands)).isdisjoint(map(tuple, attempts)), "seen command used as a new question")
        details = dict(files=files, previous=paid, status="proposed" if commands else "no_offer",
                       classes=dict(Counter(r["status"] for r in plan["classes"])),
                       offered=len(plan["proposals"]), selected=len(commands), disputed=len(plan["disputed"]))
        stages[name] = details
        if not commands:
            break
        later, data, _ = charge(live, sdk, game, prefix, commands,
                                dict(intent=stamp, previous=paid, **files), paid["end"])
        actual = {tuple(c): None for c in commands}
        actual.update({tuple(a["command"]): a["frames"] for a in data})
        details.update(paid=later, scores=scores(plan, frame, actual), dependence=challenges(plan, actual))
        require(all(file_digest(live/(k+".json")) == value for k, value in files.items()), "modified release")
        paid = later
        arms = [*arms, *data]
        attempts.extend(commands)
    require(stamp == file_digest(out/"intent.json") and original["sha256"] == file_digest(start) and
            intro == file_digest(out/"sampling.json"), "changed initial frame")
    result = dict(**intent, opening=original, sampling=intro, components=setup["components"], stages=stages,
                  attempts=len(attempts), comparable=len(arms))
    seal(out/"summary.json", result, fresh)
    return result


def run(game, out):
    from scripts.v22_acceptance import plan, verify_bundle

    games, bundle = plan()
    verify_bundle(bundle, games)
    require(game in games and not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT),
            "unofficial game or dirty inputs")
    out.mkdir(parents=True)
    with native(out, program="v22_command_regions.jl") as worker, TrialEnvironments(bundle, out) as sdk:
        return collect(game, out, worker, sdk)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    delivery = collect(args.game, args.output, None, None) if args.inspect else run(args.game, args.output)
    print(json.dumps(dict(comparable=delivery["comparable"], results=[
        v.get("scores", {}).get("total") for v in delivery["stages"].values()])))
