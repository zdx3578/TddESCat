"""One-factor policies in a fresh experimental tree, with exact source checks.

These transformations preserve the forecasting and scoring instrumentation.
Only the action ranking consumes the intervention. Use the same runner on
the copy and on the source. Never mutate the deployed solver in place.
"""
import argparse
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]
CHANGES = {
    "no_bound_repeat": ("track.last[1]==6 && track.last_gain>1", "false"),
    "no_continuation": ("Int(continuing)", "0"),
    "no_prediction_bonus": ("+round(Int,300*log1p(new)+100*log1p(count(edit->!haskey(track.usage,site(Base.tail(edit))),target)))", ""),
    "no_separation": ("+round(Int,300*log1p(new)+100*log1p(count(edit->!haskey(track.usage,site(Base.tail(edit))),target)))",
                      "+round(Int,300*log1p(count(edit->edit[1]==0 && !haskey(track.usage,site(Base.tail(edit))),proposal.edits)))"),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("arm", choices=CHANGES)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    directory = args.destination.resolve()
    directory.mkdir(exist_ok=False)
    for location in ("scripts", "config", "tests/bench", "julia/TddESCat/src"):
        shutil.copytree(ROOT / location, directory / location, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    script = directory / "scripts/v21_progress.jl"
    original = script.read_text()
    before, after = CHANGES[args.arm]
    if original.count(before) != 1:
        raise ValueError("controller revision differs")
    script.write_text(original.replace(before, after))


if __name__ == "__main__":
    main()
