"""Extract public confirmation sets, then check Julia replay and its actual price."""
from collections import Counter
import json
from pathlib import Path
import sys

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v19_source_capability import _assessment, _STEPS
from scripts.v21_origin_derivations import checked_calls
from tests.bench.v14_computation_process import canonical


def collect(paths):
    for public in paths:
        groups = ConfirmationGroups()
        for i, f in enumerate(sorted((public/"checks").glob("c*.json"))):
            check = json.loads(f.read_bytes())
            event = check["event_ref"]
            group = (check.get("repeat_confirmation") or {}).get("origin")
            if group != check["coverage"]["confirmation_group"]:
                raise ValueError("Changed confirmation group")
            groups[event] = group
            proofs = check["source_independence"]["proofs"]
            if any(_assessment(groups, event, p["reads"]) != p for p in proofs):
                raise ValueError("Unverified source epoch")
            yield dict(game=public.parent.name, event=event, first=not i, group=group, proofs=proofs)


def check(rows, results):
    stats = Counter()
    for row, output in zip(rows, results, strict=True):
        saved = output["record"]
        if (saved["event"] != row["event"] or saved["group"] != row["group"] or
                canonical(saved["proofs"]) != canonical(row["proofs"])):
            raise ValueError("Detached origin computation")
        stats.update(checked_calls(saved, _STEPS))
        stats["events"] += 1
        stats["games"] += row["first"]
        stats["occupied"] += bool(saved["proofs"])
        prices = output["prices"]
        if [p["routed"] for p in prices] != [False, True, True, False]:
            raise ValueError("Missing comparison")
        for key, price in zip(["first_base", "first_new", "second_new", "second_base"], prices, strict=True):
            for m in ("ns", "allocated", "compile_ns"):
                n = price[m]
                if type(n) is not int or n < 0:
                    raise ValueError("Invalid inclusive counter")
                stats[f"{key}_{m}"] += n
    return dict(stats)


if __name__ == "__main__":
    src = Path(sys.argv[2])
    if sys.argv[1] == "collect":
        rows = list(collect(map(Path, sys.argv[3:])))
        with src.open("x") as f:
            json.dump(rows, f)
    elif sys.argv[1] == "check":
        print(json.dumps(check(json.loads(src.read_bytes()), json.loads(Path(sys.argv[3]).read_bytes()))))
    else:
        raise ValueError("Expected collect or check")
