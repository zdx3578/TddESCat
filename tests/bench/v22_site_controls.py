"""Fresh original-action controls for frozen site probes, paired by exact public prefix."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

import numpy as np

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_guard_forks as forks
from tests.bench import v22_site_trials as trials


def schedule(entries):
    selected, tests, paired = {}, [], []
    for row in entries:
        key = row["game"], row["prefix"], tuple(row["paid"])
        require(row["command"] != row["paid"], "control must be a different command")
        if key not in selected:
            selected[key] = len(tests)
            tests.append(dict(id=len(tests), **{k: row[k] for k in
                              ("game", "horizon", "prefix", "index", "frame", "paid")}))
        ctrl = tests[selected[key]]
        require(row["frame"] == ctrl["frame"] and row["index"] == ctrl["index"], "different prefix")
        paired.append(ctrl["id"])
    return dict(tests=tests, paired=paired)


def controls(plan, long, short, baseline):
    by_game = defaultdict(list)
    for t in plan["tests"]:
        by_game[t["game"], t["horizon"]].append(t)
    for game, n, path, seal in forks.sources(long, short):
        if (game, n) not in by_game:
            continue
        stream = list(forks.records(path, n, seal))
        chain = [digest([game])]
        for item in stream:
            chain.append(digest([chain[-1], item["action"], item["response"]]))
        for t in by_game[game, n]:
            i = t["index"]
            action = t["paid"]
            require(0 < i < len(stream) and t["prefix"] == chain[i] and action == stream[i]["action"]
                    and action[0] in stream[i-1]["response"]["available_actions"] and
                    t["frame"] == trials.inv.Picture(stream[i-1]["response"]["frame"][-1]).seal,
                    "not the original public command")
            baseline[t["id"]] = digest(stream[i]["response"])
            yield dict(id=t["id"], command=action), game, stream[:i]


def compare(row, kept, changed, old, new, expected):
    counts = Counter(pairs=1)
    if kept["status"] != "aligned" or changed["status"] != "aligned":
        counts["unknown_boundary_or_prefix"] += 1
        return counts, []
    require(digest(old) == kept["receipt"] and digest(new) == changed["receipt"], "swapped receipt")
    if kept["receipt"] != expected:
        counts["different_reissue"] += 1
        return counts, []
    require(old["action_input"]["id"] == row["paid"][0] and
            new["action_input"]["id"] == row["command"][0], "crossed commands")
    a, b = np.asarray(old["frame"]), np.asarray(new["frame"])
    if a.shape[1:] != b.shape[1:]:
        counts["unknown_extent"] += 1
        return counts, []
    counts.update(aligned=1, final_different=int(not np.array_equal(a[-1], b[-1])),
                  trajectory_different=int(not np.array_equal(a, b)),
                  different_final_cells=int(np.count_nonzero(a[-1] != b[-1])),
                  different_lengths=int(len(a) != len(b)))
    lhs, rhs = a.reshape((len(a), -1)), b.reshape((len(b), -1))
    outcomes = []
    seen = set()
    for r in row["roles"]:
        require(row["command"] == r["command"], "foreign probe role")
        for n, fixed, relative, asked in r["predictions"]:
            require(0 < n <= lhs.shape[1] and n not in seen, "overlapping or foreign site")
            seen.add(n)
            if fixed == relative:
                continue
            i = n-1
            x, y = int(lhs[-1, i]), int(rhs[-1, i])
            differ = x != y
            trajectory = not np.array_equal(lhs[:, i], rhs[:, i])
            winner = "fixed" if fixed == y else "relative" if relative == y else "neither"
            counts["disagreements"] += 1
            counts["different"] += int(differ)
            counts["different_trajectory"] += int(trajectory)
            counts[winner] += 1
            counts[winner+"_different"] += int(differ)
            counts["requested"] += asked
            counts["requested_different"] += int(differ)*asked
            counts["requested_trajectory"] += int(trajectory)*asked
            counts["probe_changed_prior"] += int(y != r["prior"])
            counts["control_changed_prior"] += int(x != r["prior"])
            outcomes.append(dict(site=n, requested=bool(asked), winner=winner, control=x, probe=y,
                                 different_trajectory=trajectory))
    require(outcomes, "probe had no contested site")
    counts["any_different"] = int(bool(counts["different"]))
    return counts, outcomes


def inputs(base, seal):
    report = base/"results.json"
    require(file_digest(report) == seal, "changed original trial review")
    original = json.loads(report.read_bytes())
    root = base/"arms"
    require(original["seal"] == file_digest(root/"frozen.json") and
            original["closed"] == file_digest(root/"closed.json"), "modified original intervention")
    meta = json.loads((root/"frozen.json").read_bytes())
    meta.pop("started_ns")
    require(meta["discovery"] == file_digest(base/"discovery.json") and
            meta["authority"] is False and meta["control"] is False, "different forecast or purpose")
    entries = json.loads((base/"discovery.json").read_bytes())["entries"]
    require(len(original["reports"]) == len(entries), "unreviewed probe")
    sources = [Path(__file__), Path(forks.__file__), Path(trials.__file__),
               ROOT/"scripts"/"v21_adjacent_interventions.py"]
    code = {p.name: file_digest(p) for p in sources}
    require(all(meta["code"][p.name] == code[p.name] for p in sources[1:])
            and meta["archive"] == file_digest(forks.PINS)
            and meta["arc_agi"] == trials.version("arc-agi") and meta["arcengine"] == trials.version("arcengine"),
            "different runtime or archive")
    plan = schedule(entries)
    frozen = dict(probes=seal, schedule=digest(plan), code=code, arc_agi=meta["arc_agi"],
                  arcengine=meta["arcengine"], authority=False, formal_acceptance=False,
                  scope="original command on an identical public prefix")
    return original, entries, meta, plan, frozen


def review(args, original, entries, meta, plan, frozen):
    baseline = {}
    cases = controls(plan, args.long, args.short, baseline)
    seal, end, proof, reply = forks.inspect_arms(args.out, frozen, cases, len(plan["tests"]))
    previous = dict(entries=entries)
    cases = trials.prefixes(previous, args.long, args.short)
    _, _, issued, actual = forks.inspect_arms(args.parent, meta, cases, len(entries))
    totals, first, games, cmds = Counter(), Counter(), defaultdict(Counter), defaultdict(Counter)
    comparisons = []
    for i, j in enumerate(plan["paired"]):
        row = entries[i]
        require(original["reports"][i]["id"] == i and original["reports"][i]["proof"] == issued[i],
                "different public reissue")
        result, outcomes = compare(row, proof[j], issued[i], reply[j], actual[i], baseline[j])
        if outcomes:
            trial = original["reports"][i]["counts"]
            require(all(trial.get(k, 0) == result[k] for k in ("fixed", "relative", "neither", "disagreements")),
                    "wrong probe denominator")
        totals.update(result)
        cmds[row["command"][0]].update(result)
        games[row["game"]].update(result)
        if row["first"]:
            first.update(result)
        comparisons.append(dict(probe=i, control=j, counts=result, outcomes=outcomes))
    save(args.out/"results.json", dict(seal=seal, closed=file_digest(end), controls=proof, totals=totals,
                                       games=dict(games), commands=dict(cmds), first=first, pairs=comparisons,
                                       authority=False, formal_acceptance=False))
    print(totals)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("mode", choices=("collect", "inspect"))
    for key in ("long", "short", "parent", "out"):
        cli.add_argument(key, type=Path)
    cli.add_argument("seal")
    cli.add_argument("--bundle", type=Path)
    args = cli.parse_args()
    require(not args.out.resolve().is_relative_to(ROOT), "external evidence directory required")
    context = inputs(args.parent, args.seal)
    _, _, _, plan, frozen = context
    path = args.out/"schedule.json"
    print(frozen["schedule"], len(plan["tests"]), len(plan["paired"]), flush=True)
    if args.mode == "collect":
        require(args.bundle is not None, "missing public bundle")
        args.out.mkdir(parents=True, exist_ok=False)
        save(path, plan)
        forks.collect_arms(args.out, args.bundle, frozen, controls(plan, args.long, args.short, {}))
    else:
        require(json.loads(path.read_bytes()) == plan, "changed control schedule")
        review(args, *context)
    require(inputs(args.parent, args.seal)[-1] == frozen and json.loads(path.read_bytes()) == plan,
            "control inputs changed during observation")


if __name__ == "__main__":
    main()
