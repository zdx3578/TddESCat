"""Prepare the isolated relation experiment from an unmodified diagnostic worker."""
from argparse import ArgumentParser
from pathlib import Path
import shutil


ROOT = Path(__file__).resolve().parents[2]


def replace_once(path, pattern, replacement):
    original = path.read_text()
    if original.count(pattern) != 1:
        raise ValueError(f"Expected one occurrence of {pattern!r} in {path}")
    path.write_text(original.replace(pattern, replacement))


def prepare(source, destination):
    destination.mkdir(parents=True, exist_ok=False)
    for directory in ("scripts", "config", "julia", "tests/bench"):
        shutil.copytree(source / directory, destination / directory,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    extension = "scripts/v21_relational_goals.jl"
    shutil.copyfile(ROOT / extension, destination / extension)
    progress = destination / "scripts/v21_progress.jl"
    replace_once(progress, "Base.@kwdef mutable struct Exploration",
                 'include(joinpath(@__DIR__,"v21_relational_goals.jl"))\n'
                 "Base.@kwdef mutable struct Exploration\n"
                 "    relations::RelationalGoals.Evidence=RelationalGoals.Evidence()")
    replace_once(progress, "    index=argmax(scores)",
                 "    relation=RelationalGoals.rank(track.relations,frame,forecasts,targets,scores)\n"
                 "    index=relation.selected")
    replace_once(progress, "commands,target,scores,", "commands,target,scores,relation,")
    worker = destination / "scripts/v21_adjacent_games.jl"
    replace_once(worker, "            actual=Set(change.endpoint)",
                 "            relation=RelationalGoals.settle!(track.relations,change.command,"
                 "pending.route.relation,frame,last(frames))\n"
                 "            actual=Set(change.endpoint)")
    replace_once(worker, "target_hit,detail))", "target_hit,relation,detail))")
    launcher = destination / "scripts/v21_adjacent_games.py"
    replace_once(launcher, "WORKER,\n", f"WORKER, ROOT / '{extension}',\n")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--source", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.source, args.destination)
