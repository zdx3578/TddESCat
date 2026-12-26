"""Test a withdrawn command and its actual replacement on two fresh public prefixes."""
import argparse
import gzip
import json
from pathlib import Path
import sys
import tomllib
from tests.bench.v21_quotient_intervene import Issue, RESET, arm, digest, read_trial, require, save, verify_bundle
from tests.bench.v21_quotient_live import visible_truth


def run(config, live, output):
    config = config.resolve(strict=True)
    settings = tomllib.loads(config.read_text())["live"]
    summary = json.loads((live / "summary.json").read_bytes())
    require(summary["complete"] and summary["mode"] == "live" and digest(config) == summary["identity"]["config"]
            and summary["counts"]["commands"] == 1250, "different trial")
    bundle = (config.parent / settings["bundle"]).resolve(strict=True)
    verify_bundle(bundle, settings["games"])
    sys.path.insert(0, str((config.parent / settings["python_site"]).resolve(strict=True)))
    output.mkdir()
    results = []
    for game in settings["games"]:
        source = live / "public" / (game + ".jsonl.gz")
        require(summary["captures"][game] == digest(source), "modified source")
        events = read_trial(source, settings["steps"])
        for index, (issue, _, original) in enumerate(events):
            if issue.command == RESET:
                continue
            for conflict in issue.record["decision"]["rejected"]:
                targets = {tuple(row[1:]) for row in conflict["targets"] if row[0] == 0}
                require(targets and len(targets) == len(conflict["targets"]), "not a complete endpoint goal")
                path = output / f"{game}-{issue.step:02}.jsonl.gz"
                record = dict(game=game, step=issue.step, proposed=conflict["proposal"], actual=issue.command,
                              targets=sorted(targets), missing=conflict["missing"], arms={})
                with gzip.open(path, "xb", compresslevel=3) as stream:
                    for name, command in (("proposed", tuple(conflict["proposal"])), ("actual", issue.command)):
                        status, reply = arm(game, events[:index], Issue(issue.step, command, dict(action=list(command))),
                                            bundle, output, stream, name)
                        require(status["status"] == "aligned", "incomparable prefix")
                        require(name != "actual" or reply == original, "different issued outcome")
                        effects = visible_truth(events[index-1][2], reply)
                        record["arms"][name] = dict(**status, hits=len(effects & targets), complete=targets <= effects)
                record.update(archive=path.name, digest=digest(path))
                results.append(record)
                print(game, issue.step, len(targets), {name: arm_record["hits"] for name, arm_record in record["arms"].items()})
    save(output / "summary.json", dict(complete=True, mode="withdrawn_versus_issued",
         source=digest(live / "summary.json"), cases=results))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("config", "live", "output"):
        parser.add_argument(field, type=Path)
    run(**vars(parser.parse_args()))
