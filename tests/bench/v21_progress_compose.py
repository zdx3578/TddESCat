"""Join reduced advances without a reset. Verify public boundaries and test single deletions."""
import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys

from arc_agi import Arcade, OperationMode

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/bench"))
from v21_progress_transfer import PublicRuns, sources
from v21_progress_causes import digest, fingerprint, history
from v21_adjacent_interventions import archive, load, require


def compose(game, stages, rows, runner):
    actions, expected, boundaries = [], [], []
    for stage, archived in stages:
        anchor = rows[stage["fixed_prefix_receipts"] - 1]
        header = anchor["header"]
        source_level = header["levels_completed"]
        boundaries.append(dict(start=len(actions), end=len(actions)+len(stage["actions"]),
                               level=stage["level"], source_level=source_level,
                               source_step=anchor["step"], source_menu=header["available_actions"],
                               source_state=header["state"], source_screen=fingerprint({}, anchor["images"][-1:]).hex()))
        actions.extend(stage["actions"])
        expected.extend(archived)
    goal = stages[-1][0]["level"]
    archive(runner.ledger, "concatenation", game=game, actions=actions, boundaries=boundaries)
    checks = [runner.run(game, goal, actions, "whole") for _ in range(3)]
    status, trace = checks[0]
    stable = all(check == checks[0] for check in checks)
    for point in boundaries:
        start, end = point["start"], point["end"]
        point["observed"] = end < len(trace)
        if point["observed"]:
            current, target = trace[start], trace[end]
            point.update(same_screen=runner.last_images[current] == point["source_screen"],
                         same_menu=runner.menus[current] == point["source_menu"],
                         same_state=runner.states[current] == point["source_state"],
                         starts_at_level=runner.levels[current] == point["source_level"],
                         first_arrival=runner.levels[target] == point["level"] and
                         all(runner.levels[mark] < point["level"] for mark in trace[start:end]),
                         same_receipts=trace[start+1:end+1] == expected[start:end])
    verified = (stable and status == "reached" and all(
        all(point.get(field) for field in ("same_screen", "same_menu", "same_state", "starts_at_level",
                                            "first_arrival", "same_receipts")) for point in boundaries))
    removals = Counter()
    if verified:
        for index in range(len(actions)):
            subset = actions[:index] + actions[index+1:]
            result, _ = runner.run(game, goal, subset, dict(removed=index+1), trace, index+1)
            removals[result] += 1
    return dict(game=game, target=goal, actions=actions, checkpoints=boundaries, verified=verified,
                statuses=[check[0] for check in checks], stable=stable, deletion_counts=removals)


class BoundaryRuns(PublicRuns):
    def __init__(self, arcade, ledger):
        super().__init__(arcade, ledger)
        self.last_images, self.levels, self.states = {}, {}, {}

    def store(self, header, images):
        mark = super().store(header, images)
        self.last_images[mark] = fingerprint({}, images[-1:]).hex()
        self.levels[mark] = header["levels_completed"]
        self.states[mark] = header["state"]
        return mark


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("causes", type=Path)
    for name in ("capture", "bundle", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    summary = load(args.causes / "summary.json")
    require(digest(args.bundle / "offline_public_games_manifest.json") == summary["catalog_sha256"] ==
            load(ROOT / "config/official-public25-sources.json")["catalog_sha256"], "different catalog")
    require({name: version(name) for name in summary["sdk"]} == summary["sdk"], "different SDK")
    plans = defaultdict(list)
    for case, _, marks in sources(args.causes, summary):
        plans[case["game"]].append((case, marks))
    args.output.mkdir(parents=True, exist_ok=False)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(args.bundle / "environment_files"),
                    recordings_dir=str(args.output / "sdk"), logger=logging.getLogger("compose"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline public SDK required")
    path = args.output / "composition.jsonl.gz"
    results = []
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=6) as ledger:
        runner = BoundaryRuns(arcade, ledger)
        for game, stages in plans.items():
            if len(stages) < 2:
                continue
            source = args.capture / (game + ".jsonl.gz")
            require(digest(source) == summary["inputs"][game], "different public trajectory")
            rows, goals, _, _ = history(source)
            require(all((stage["fixed_prefix_receipts"]-1, stage["step"], stage["level"]) in
                        {(anchor, rows[end]["step"], level) for anchor, end, level in goals}
                        for stage, _ in stages), "wrong level anchor")
            result = compose(game, stages, rows, runner)
            archive(ledger, "result", **result)
            results.append(result)
    report = dict(causes_sha256=digest(args.causes/"summary.json"), composition_sha256=digest(path),
                  sdk=summary["sdk"], catalog_sha256=summary["catalog_sha256"], costs=runner.costs,
                  confirmed_chains=sum(map(len,plans.values())), results=results)
    (args.output/"summary.json").write_text(json.dumps(report, indent=2)+"\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
