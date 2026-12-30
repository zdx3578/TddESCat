"""Publish separate, externally pinned intervention comparisons per cohort."""
import argparse
from pathlib import Path

from scripts.v22_guard_blind import SealedGuards
from scripts.v22_guard_signal import SealedSignals
from scripts.v22_operational import require
from tests.bench.v22_guard_next import SOURCE
from tests.bench.v22_guard_occurrences import line
from tests.bench.v22_guard_results import FROZEN


OUTPUTS = dict(SOURCE, legacy="609ff355cc9a2c2e0db6b13f83bf6fcebf071009de81888ece8fa278da8eeb13")
LATER = dict(ordinary="9dfff03b890571e5c0f836013a3ff1fb7b7f38a54698e205a1b71e8d5026a4e7",
             menu="31e1cca7a41449ae9fb9cc279440f509fff307933ccffdcd223b3723e3c96e64")


def release(directory, name):
    guard = SealedGuards(directory/(name+("-02" if name == "ordinary" else "-01")), FROZEN[name])
    later = directory/(name+"-next-02.json") if name in LATER else None
    signals = SealedSignals(directory/(name+"-delivery-01"), OUTPUTS[name], guard,
                            later=later, later_sha256=LATER.get(name))
    per_game, examples = {}, {}
    for g, detail in signals.cases.items():
        guard.read(g)
        verified = signals.read(g)
        require(verified["actions"] == detail["actions"] == guard.cases[g]["counts"]["actions"],
                "missed a signal")
        per_game[g] = dict(**detail, counts=verified["counts"])
        if g in signals.later:
            per_game[g]["later"] = signals.later[g]["counts"]
        for kind, row in verified["examples"].items():
            if kind not in examples or len(line(row)) < len(line(examples[kind])):
                examples[kind] = row
    guard.finish()
    result = signals.finish()
    return dict(summary=result["summary"], later=result["later"], counts=result["counts"], games=per_game,
                effects=signals.study["effects"], unanswered=signals.study["unanswered"], examples=examples)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("directory", type=Path)
    cli.add_argument("output", type=Path)
    opts = cli.parse_args()
    body = {n: release(opts.directory, n) for n in OUTPUTS}
    with opts.output.open("xb") as file:
        file.write(line(body))
