"""Match by actual action, resolved phase and coordinate, counting each commitment once."""

from collections import Counter
import json
from pathlib import Path
import sys

from scripts.v21_effect_tasks import canonical, require
from tests.bench.v21_effect_invention import review


def calls(image):
    cells = {}
    commands = []
    for order, row in enumerate(image["rows"], 1):
        choice = row["decision"]
        commands.append(choice["command"])
        judgment = row["judgment"]["judgment"]
        if not judgment:
            continue
        prediction, = [c["response"] for c in choice["menu"]["calls"] if c["command"] == choice["command"]]
        for grade, claims in zip(judgment["verdicts"], prediction["relations"], strict=True):
            score = grade["score"]
            if score is None:
                continue
            i = grade["phase"]["index"]
            if i is None:
                i = len(judgment["observed"]) - 1
            wrong = set(map(tuple, score["wrong"]))
            extra = set(map(tuple, score["extra"]))
            for x, y, old, value in claims["writes"]:
                key = (order, i, x, y)
                require(key not in cells, "Aliasing a phase or counting two proofs as two writes")
                code = "wrong" if (x, y) in wrong else "extra" if (x, y) in extra else "correct"
                cells[key] = (code, old, value)
    return commands, cells


def paired(left, right):
    commands, before = calls(left)
    actions, after = calls(right)
    require(commands == actions, "The arms used different public commands")
    counts = Counter()
    failures = []
    for k in sorted(set(before) | set(after)):
        a = before.get(k, ("unknown", None, None))
        b = after.get(k, ("unknown", None, None))
        counts[a[0] + "_to_" + b[0]] += 1
        if a != b and b[0] in ("extra", "wrong"):
            failures.append(dict(at=k, previous=a, current=b))
    return dict(changes=counts, new_errors=failures)


def examine(base, slot, public, *, departures=False, motion=False, boundary=False, release=False):
    evidence = {}
    expense = {}
    summary = {}
    for arm in ("baseline", "transport"):
        for run in ("first", "repeat"):
            record = json.loads((base / f"{slot}-{run}-{arm}.json").read_bytes())
            image = record["payload"]
            expected = int(arm == "transport") + (5 if release else 4 if boundary else 3 if motion else 2 if departures else 0)
            require(image.get("effect_transport_version", 0) == expected
                    and image["read_generation_version"] == 1, "Wrong paired protocols")
            cost = {k: sum(r.pop(k) for r in image["rows"])
                    for k in ("learn_ns", "eval_ns", "learn_bytes", "eval_bytes")}
            expense[f"{run}_{arm}"] = dict(seconds=record["elapsed"], allocated=record["allocation"], **cost)
            if run == "first":
                evidence[arm] = image
            else:
                require(canonical(evidence[arm]) == canonical(image), "Warm execution changed learning or claims")
        summary[arm] = review(public, evidence[arm])
        seen = Counter(v[0] for v in calls(evidence[arm])[1].values())
        require(all(seen[k] == summary[arm].get(k, 0) for k in ("correct", "extra", "wrong")),
                "Different graded totals")
    return dict(slot=slot, summary=summary, expense=expense, **paired(evidence["baseline"], evidence["transport"]))


if __name__ == "__main__":
    opt = sys.argv[1] == "--departures"
    motion = sys.argv[1] == "--motion"
    boundary = sys.argv[1] == "--boundary"
    release = sys.argv[1] == "--release"
    base, *paths = sys.argv[1 + int(opt or motion or boundary or release):]
    require(paths, "Missing paired public inputs")
    for i, path in enumerate(paths, 1):
        print(json.dumps(examine(Path(base), i, Path(path), departures=opt, motion=motion, boundary=boundary, release=release), sort_keys=True), flush=True)
