"""Read only archived public dispatches and paired controls. Run from the experiment checkout."""
from collections import Counter, defaultdict
import gzip
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "tests/bench"))
from v21_progress_audit import require
from v21_rival_audit import audit


def observations(path):
    with gzip.open(path, "rt") as stream:
        yield from map(json.loads, stream)


def cross_tab(root, verified):
    live = root / "live"
    paired = root / "paired"
    tables = defaultdict(Counter)
    examples = {}
    for game in json.loads((live / "identity.json").read_text())["games"]:
        ledger = (entry for entry in observations(paired / (game + ".jsonl.gz"))
                  if entry["kind"] == "intervention")
        pending = previous = None
        for event in observations(live / (game + ".jsonl.gz")):
            if event["kind"] == "dispatch":
                pending = event["value"]
                continue
            if event["kind"] != "receipt":
                continue
            receipt = event["value"]
            before, previous = previous, receipt
            if pending is None:
                continue
            command = pending["action"]
            goal = pending["route"]["target"]
            forecast = {tuple(edit[1:]) for edit in pending["forecast"]["edits"] if edit[0] == 0}
            pending = None
            first = before["frame"][-1]
            last = receipt["frame"][-1]
            continuous = (command[0] != 7 and receipt["state"] == "NOT_FINISHED" and
                          not receipt["full_reset"] and receipt["levels_completed"] == before["levels_completed"]
                          and len(first) == len(last) and len(first[0]) == len(last[0]))
            row = Counter(issued=1, continuous=int(continuous), proposed=int(bool(goal)))
            if not goal:
                row["unpaired_continuous"] = int(continuous)
            else:
                trial = next(ledger)
                require(trial["step"] == event["number"] and trial["action"] == command, "wrong trial")
                if trial["status"] == "boundary":
                    row["boundary"] = 1
                else:
                    require(continuous, "incomparable input")
                    actual = {(col, vertical, prior, value)
                              for vertical, (old, new) in enumerate(zip(first, last, strict=True))
                              for col, (prior, value) in enumerate(zip(old, new, strict=True)) if prior != value}
                    selected = {index for index, (_, col, vertical, _, value) in enumerate(goal)
                                if last[vertical][col] == value}
                    rival = {index for index, (_, col, vertical, _, value) in enumerate(goal)
                             if trial["frame"][-1][vertical][col] == value}
                    strict = len(selected) == len(goal) and not rival
                    predicted = "exact" if forecast == actual else "inexact"
                    control = "strict" if strict else "not_strict"
                    cell = predicted + "_" + control
                    row.update(comparable=1, sites=len(goal), common_sites=len(selected & rival),
                               strict=int(strict), unique_sites=len(selected - rival),
                               alternative_sites=len(rival - selected), neither_sites=len(goal) - len(selected | rival))
                    row[cell] += 1
                    row["empty_actual"] += int(not actual)
                    examples.setdefault(cell, dict(game=game, step=trial["step"], selected=command,
                                                   alternative=trial["baseline"], targets=len(goal),
                                                   hits=len(selected), rival_hits=len(rival),
                                                   missed=len(actual-forecast), wrong=len(forecast-actual)))
            for key in ("total", "ACTION" + str(command[0])):
                tables[key].update(row)
        require(next(ledger, None) is None, "unconsumed trial")
    for key, measured in tables.items():
        group = verified["totals"] if key == "total" else verified["by_action"][key]
        require((measured["strict"], measured["comparable"], measured["unique_sites"]) ==
                (group["strict_unique"], group["comparable"], group["selected_only_sites"]), "control mismatch")
    return dict(cross_tab=tables, first_witness=examples, comparison_size=verified["by_size"],
                contrast=verified["by_contrast"])


if __name__ == "__main__":
    joint = Path(sys.argv[1])
    result = cross_tab(joint, audit(joint/"live", joint/"paired"))
    print(json.dumps(result, indent=2, sort_keys=True))
