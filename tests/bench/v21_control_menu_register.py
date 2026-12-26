"""A separate, post-execution one-step domain audit. Never feed these cases to a proposal generator."""

import argparse
from collections import Counter
from pathlib import Path

from tests.bench.v21_control_archive import load_game
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_limits_bounds import Menus
from tests.bench.v21_control_protocol import JOINT_SHA256, digest, identity, require, save, target_hits
from tests.bench.v21_control_register import environment


CHECKED = "eae1bd44bac4621026cb9ae31d9089950a9eb88d653b0959e664fe77bfd30711"
VERSION = "fixed-menu.enumerate.v1"


def drivers():
    folder = Path(__file__).parent
    return {name: digest(folder/name) for name in ("v21_control_menu_register.py", "v21_control_menu_dispatch.py",
                                                   "v21_control_limits_bounds.py", "v21_control_cap_inputs.py")}


def eligibility(root):
    require(digest(root/"checked.json") == CHECKED, "unexpected menu bounds")
    audit = read(root/"checked.json")
    folder = root/"findings"
    result = read(folder/"bounds.json")
    require(audit["bounds"] == digest(folder/"bounds.json") and result["readings"] == digest(folder/"openings.jsonl.gz")
            and result["native"]["proof"] == digest(folder/"proof.json"), "incorrect prior membership")
    return audit["families"]["observed"], folder/"openings.jsonl.gz"


def unresolved(row):
    if row["status"] != "fixed":
        return False
    view = row["panels"]["observed"]
    return view["verdict"] == "unknown" and not view["counts"]["missing"] and not view["counts"]["boundaries"]


def openings(joint, meta, reference, menus):
    stream = records(reference)
    rows = []
    for game in meta["games"]:
        frames, items = load_game(joint, game, meta["ordinary_actions"])
        for item in items:
            r = next(stream)
            require((r["game"], r["step"], r["prefix"]) == (game, item.step, frames[item.index-1].chain),
                    "shifted public stream")
            if not unresolved(r):
                continue
            commands = [tuple(v["command"]) for v in r["commands"]]
            known = menus.coverage(item.before, commands)
            require(item.comparable and r["target"] == list(map(list, item.target))
                    and r["baseline"] == list(item.baseline) and not target_hits(item.target, item.rival)
                    and r["menu"] == item.before.menu and item.baseline in commands
                    and all(c["status"] == "continuous" and len(c["hits"]) < len(item.target) for c in r["commands"])
                    and known == r["panels"]["observed"]["coverage"] and known["untried_click"] > 0
                    and known["untried_simple"] == 0, "not an unresolved public click problem")
            rows.append(dict(game=game, step=item.step, prefix=r["prefix"], length=item.index, identity=stamp(r),
                             baseline=item.baseline, target=item.target, menu=item.before.menu,
                             known=commands, remaining=known["untried_click"]))
    require(next(stream, None) is None, "extra public opening")
    return sorted(rows, key=lambda r: (r["length"], r["remaining"], r["game"], r["step"]))


def remaining(row, points):
    known = set(map(tuple, row["known"]))
    result = [c for c in points if c not in known]
    require(len(result) == row["remaining"] and len(set(result)) == len(result), "incorrect complement")
    return result


def plan(args):
    archive = identity(args.joint)
    runtime = environment(args.bundle, archive)
    counts, reference = eligibility(args.bounds)
    menus = Menus()
    cases = openings(args.joint, archive, reference, menus)
    threshold = (90*counts["groups"]+99)//100
    deficit = counts["optimistic"]-threshold+1
    require(counts["lower"] < threshold <= counts["optimistic"] and deficit <= len(cases),
            "no unresolved cutoff or insufficient domain")
    first = Counter()
    for row in cases[:deficit]:
        first.update(sessions=row["remaining"], prefix_receipts=row["remaining"]*row["length"])
    result = dict(schema=VERSION, code=drivers(), registration=CHECKED, agenda=JOINT_SHA256, runtime=runtime,
                  menu=menus.schema, order=["length", "remaining", "game", "step"], groups=cases,
                  threshold=threshold, lower=counts["lower"], optimistic=counts["optimistic"],
                  denominator=counts["groups"], deficit=deficit, first=first, sample=8,
                  stop=["covered", "boundary", "unverified", "exhausted"])
    save(args.output, result)
    print(digest(args.output), len(cases), first, threshold, deficit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "bounds", "bundle", "output"):
        parser.add_argument(key, type=Path)
    plan(parser.parse_args())
