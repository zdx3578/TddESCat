"""Open three frozen observer datasets and produce a compact, reproducible appendix."""

import argparse
from pathlib import Path

from scripts.v22_guard_blind import SealedGuards
from scripts.v22_operational import digest, require
from tests.bench.v22_guard_occurrences import line, totals


FROZEN = dict(legacy="cff51db734b70715046b1e8b757d62283ea0c4954e7000e7022b2cb55379e42a",
              ordinary="fa487b9c7214414c72478652d56488f9a9402d3b37e9d7e7dfd56f109559d6cb",
              menu="5279a123a1ffe7f9351ba65566f75b7082eaaa85b0e48f03e16d4cf88db608ba")


def aggregate(name, path):
    batch = SealedGuards(path, FROZEN[name])
    require(batch.study["case"] == name and not batch.study["selected"], "unexpected scope")
    verified = totals(batch.cases.values())
    require(all(digest(batch.study[k]) == digest(v) for k, v in verified.items()), "different grouping")
    by_game, witnesses = {}, {}
    for game, case in batch.cases.items():
        row = batch.read(game)
        by_game[game] = dict(**{k: v for k, v in case.items() if k != "effects"},
                             unique=case["effects"].get("unique_groups", {}), measured=row["counts"])
        for kind, sample in row["examples"].items():
            if kind not in witnesses or len(line(sample)) < len(line(witnesses[kind])):
                witnesses[kind] = sample
    fields = batch.finish()
    charges = fields["measurements"]
    n = verified["counts"]
    require(n["primary"] == charges["family_alternative"]+charges["family_required"]+charges["partial"] and
            n["strict"]-n["incomplete_support"] == sum(v for k, v in charges.items() if k.startswith("width_")),
            "lost a class withdrawal or order witness")
    for arm in ("split", "uniform"):
        old = verified["objects"][arm]
        require(old["same_fixed"] == charges[arm+".new_fixed"] and old["same_harmed"] == charges[arm+".new_harmed"]
                and old["same_served"] == charges[arm+".new_members"], "wrong member-level effect count")
    return dict(summary=fields["summary"], measurements=charges, **verified, games=by_game, examples=witnesses)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for cohort in FROZEN:
        cli.add_argument("--"+cohort, required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    result = {k: aggregate(k, getattr(args, k)) for k in FROZEN}
    with args.output.open("xb") as target:
        target.write(line(result))
