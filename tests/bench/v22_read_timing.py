"""Independently audit every timed pair. The report never grants runtime authority."""
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median
import sys

from scripts.v21_effect_invention import require

ARMS = ("parent", "child")


def verdict(rows, games, group):
    members = games if group == "total" else [group]
    expected = [(i, side, game) for i in range(1, 13)
                for side in (ARMS if i % 2 else ARMS[::-1]) for game in games]
    require([(r["trial"], r["arm"], r["game"]) for r in rows] == expected and
            all(type(r["trial"]) is int and type(r["bytes"]) is int and r["time"] > 0 and
                all(type(r[k]) in (int, float) and isfinite(r[k]) and r[k] >= 0
                    for k in ("time", "bytes", "gctime", "compile_time")) for r in rows),
            "Missing, reordered or invalid timings")
    totals = {}
    for arm in ARMS:
        samples = [r for r in rows if r["arm"] == arm and r["game"] in members]
        totals[arm] = {k: [sum(r[k] for r in samples if r["trial"] == i) for i in range(1, 13)]
                       for k in ("time", "bytes")}
    before, after = (totals[k]["time"] for k in ARMS)
    ratio = median(after) / median(before)
    return dict(group=group, pairs_faster=sum(b < a for a, b in zip(before, after, strict=True)),
                child_over_parent=ratio, faster=ratio < 1,
                **{k: {metric: median(obs) for metric, obs in data.items()} for k, data in totals.items()})


def verify(original, material, inputs, results):
    expected = json.loads(material)
    rows = json.loads(inputs)
    trial = json.loads(results)
    require(expected.pop("panel_sha256") == trial["input"] == sha256(inputs).hexdigest() and
            trial["report"] == sha256(material).hexdigest() and expected == json.loads(original) and
            expected["mode"] == "shadow" and expected["grant"] == trial["grant"], "Unbound transfer")
    games = [task["game"] for task in expected["tasks"]]
    require(games and len(games) == len(set(games)) and "total" not in games, "Invalid game set")
    calls = [(task["game"], r) for task in expected["tasks"] for r in task["records"] if r["questions"]]
    stream = [(game, r["event"], r["order"], j) for game, r in calls for j in range(1, r["questions"]+1)]
    require(len(calls) == trial["transactions"] and len(stream) == trial["uses"] and
            stream == [(r["game"], r["event"], r["order"], r["position"]) for r in rows],
            "Unmatched timed request")
    groups = [*games, "total"]
    bills = {(r["group"], r["arm"]): r for r in trial["summary"]}
    require(len(bills) == len(trial["summary"]) == 2*len(groups), "Missing or repeated timing summary")
    ratings = []
    for group in groups:
        choice = verdict(trial["times"], games, group)
        for arm in ARMS:
            summary = bills[group, arm]
            bill = summary["bill"]
            work = [r["work"][arm] for game, r in calls if group in (game, "total")]
            require(all(bill[k] == sum(r[m] for r in work)
                        for k, m in (("states", "states"), ("extensions", "extensions"), ("executed", "rounds")))
                    and bill["rounds"] == sum(len(r["rounds"]) for r in rows if group in (r["game"], "total"))
                    and all(type(v) is int and v >= 0 for v in bill.values()), "Changed transfer work")
            if group == "total":
                require(all(v == sum(bills[g, arm]["bill"][k] for g in games) for k, v in bill.items()),
                        "Changed pooled work")
            require(isclose(summary["seconds"], choice[arm]["time"], rel_tol=1e-12)
                    and summary["bytes"] == choice[arm]["bytes"], "Changed timing medians")
        ratings.append(choice)
    return dict(grant=trial["grant"], ratings=ratings, pooled_speedup=ratings[-1]["faster"],
                all_games_faster=all(r["faster"] for r in ratings), runtime_authority=False)


if __name__ == "__main__":
    print(json.dumps(verify(*(Path(p).read_bytes() for p in sys.argv[1:])), sort_keys=True))
