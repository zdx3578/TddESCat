"""Build a separate first-encounter experiment on top of the novelty worker."""
from argparse import ArgumentParser
from pathlib import Path
import shutil

from v21_relational_run import ROOT, prepare, replace_once


def attach(source, destination):
    prepare(source, destination)
    module = "tests/bench/v21_relational_contact.jl"
    controls = "tests/bench/v21_relational_controls.py"
    for name in (module, controls):
        shutil.copyfile(ROOT / name, destination / name)
    progress = destination / "scripts/v21_progress.jl"
    replace_once(progress, "Base.@kwdef mutable struct Exploration",
                 'include(joinpath(@__DIR__,"..","tests","bench","v21_relational_contact.jl"))\n'
                 "Base.@kwdef mutable struct Exploration\n"
                 "    contacts::ContactProbes.History=ContactProbes.History()")
    replace_once(progress, "    index=relation.selected",
                 "    contact=ContactProbes.rank(track.contacts,frame,forecasts,scores,relation)\n"
                 "    index=contact.selected")
    replace_once(progress, "commands,target,scores,relation,", "commands,target,scores,relation,contact,")
    worker = destination / "scripts/v21_adjacent_games.jl"
    replace_once(worker, "pending.route.relation,frame,last(frames))",
                 "merge(pending.route.relation,(selected=pending.route.contact.selected,)),frame,last(frames))\n"
                 "            contact=ContactProbes.settle!(track.contacts,change.command,pending.route.contact,"
                 "frame,frames,change.endpoint,pending.route.clock,parse(Int,number))")
    replace_once(worker, "target_hit,relation,detail))", "target_hit,relation,contact,detail))")
    replace_once(destination / "scripts/v21_adjacent_games.py", "WORKER, ROOT / 'scripts/v21_relational_goals.jl',",
                 f"WORKER, ROOT / 'scripts/v21_relational_goals.jl', ROOT / '{module}',")
    replace_once(destination / controls, 'relation = route["relation"]', 'relation = route["contact"]')


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    attach(args.source, args.destination)
