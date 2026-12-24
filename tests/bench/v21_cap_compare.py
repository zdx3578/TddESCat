"""Check the entire actual-command ablation, one pair of ledgers at a time."""
from collections import Counter
import csv
import json
from pathlib import Path
import sys

def verify(history, independent):
    if (independent / "parallel.tsv").read_bytes() != (history / "conflicts.tsv").read_bytes():
        raise ValueError("independent projections disagree with GAP")
    reference = json.loads((history / "report.json").read_bytes())["total"]
    fields = ("exact", "hits", "wrong", "missed", "added", "added_correct", "removed", "removed_correct")
    arms = ("unrestricted", "veto", "full")
    totals = {arm: Counter() for arm in arms}
    with (independent / "controls.tsv").open() as stream, (history / "prefixes.tsv").open() as raw:
        rows = iter(csv.DictReader(stream, delimiter="\t"))
        for observation in csv.DictReader(raw, delimiter="\t"):
            if observation["continuous"] == "0":
                continue
            trial = {}
            for arm in arms:
                row = next(rows)
                if row["arm"] != arm or any(row[field] != observation[field] for field in
                                             ("capture", "step", "action", "changed")):
                    raise ValueError("misaligned action")
                trial[arm] = {key:int(row[key]) for key in fields}
                totals[arm].update(trial[arm])
            for name in ("hits", "wrong", "missed", "exact"):
                original = int(observation["complete_" + name])
                if name == "exact" and observation["changed"] == "0":
                    original = 0
                if original != trial["full"][name]:
                    raise ValueError("independent prediction disagrees with native replay")
            for arm in arms:
                values = trial[arm]
                if (values["hits"] + values["added_correct"] - values["removed_correct"] != trial["full"]["hits"]
                    or values["wrong"] + values["added"] - values["added_correct"] -
                    values["removed"] + values["removed_correct"] != trial["full"]["wrong"]
                    or values["hits"] + values["missed"] != int(observation["changed"])):
                    raise ValueError("unreconciled intervention")
                totals[arm].update(continuous=1,
                                   full_gained=int(trial["full"]["exact"] > values["exact"]),
                                   full_lost=int(trial["full"]["exact"] < values["exact"]),
                                   changed_writes=int(values["added"] + values["removed"] > 0))
        if next(rows,None) or totals["full"]["continuous"] != reference["continuous"]:
            raise ValueError("incomplete coverage")
    return totals

if __name__ == "__main__":
    print(json.dumps(verify(*map(Path,sys.argv[1:])),indent=2))
