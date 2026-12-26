"""Check a learned local click reading on its current public fibre and one-step boundary."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path
import sys
import tomllib
from tests.bench.v21_quotient_intervene import arm, read_trial
from tests.bench.v21_quotient_live import Issue, RESET, digest, require, save, verify_bundle, visible_truth


def inspect(game, events, index, witness, bundle, output):
    issue, _, _ = events[index]
    before = events[index-1][2]
    width, height = before.width, before.height
    horizontal, vertical = witness["offset"]
    sites = {(position % width - horizontal, position // width - vertical)
             for position, value in enumerate(before.image) if value == witness["reading"]}
    sites = {(column, row) for column, row in sites if 0 <= column < width and 0 <= row < height}
    require(issue.command[1:] in sites, "unbound click witness")
    # No assumption that a connected colour patch is an operational object.
    adjacent = {(column + side, row + up) for column, row in sites
                for side, up in ((0, 1), (0, -1), (1, 0), (-1, 0))
                if 0 <= column + side < width and 0 <= row + up < height} - sites
    path = output / f"{game}-{issue.step:02}.jsonl.gz"
    records, groups, endpoints = [], defaultdict(list), defaultdict(list)
    target = tuple(witness["target"])
    with gzip.open(path, "xb", compresslevel=3) as stream:
        for column, row in sorted(sites | adjacent):
            command = (6, column, row)
            click = Issue(issue.step, command, dict(action=list(command)))
            status, after = arm(game, events[:index], click, bundle, output, stream, f"click-{column}-{row}")
            record = dict(site=[column, row], matches=(column, row) in sites, **status)
            records.append(record)
            if status["status"] != "aligned":
                continue
            truth = visible_truth(before, after)
            projected = tuple(sorted(edit for edit in truth if edit[:2] in sites))
            record.update(target_hit=target in truth, projected=projected)
            groups[projected].append((column, row))
            endpoints[after.image].append((column, row))
    aligned = [item for item in records if item["status"] == "aligned"]
    return dict(game=game, step=issue.step, target=target, offset=witness["offset"],
                reading=witness["reading"], candidates=len(sites), boundary=len(adjacent),
                aligned=len(aligned), attempts=len(records),
                hits=sum(item["target_hit"] for item in aligned if item["matches"]),
                boundary_hits=sum(item["target_hit"] for item in aligned if not item["matches"]),
                projected_classes=list(groups.values()), endpoint_classes=list(endpoints.values()),
                archive=path.name, sha256=digest(path), evidence=records)


def run(config, live, output):
    config = config.resolve(strict=True)
    profile = tomllib.loads(config.read_text())["live"]
    summary = json.loads((live / "summary.json").read_bytes())
    require(summary["mode"] == "live" and summary["complete"] and summary["identity"]["config"] == digest(config)
            and summary["counts"]["commands"] == 1250, "different source")
    bundle = (config.parent / profile["bundle"]).resolve(strict=True)
    verify_bundle(bundle, profile["games"])
    sys.path.insert(0, str((config.parent / profile["python_site"]).resolve(strict=True)))
    output.mkdir()
    records = []
    for game in profile["games"]:
        if not summary["by_game"][game]["counts"].get("invented_control"):
            continue
        path = live / "public" / (game + ".jsonl.gz")
        require(digest(path) == summary["captures"][game], "source changed")
        events = read_trial(path, profile["steps"])
        for index, (issue, _, _) in enumerate(events):
            if issue.command == RESET:
                continue
            decision = issue.record["decision"]
            for witness in decision["distinctions"]:
                if witness["target"] in decision["lift_targets"]:
                    records.append(inspect(game, events, index, witness, bundle, output))
    save(output / "summary.json", dict(mode="public_click_reading_neighbourhood",
         source=digest(live / "summary.json"), complete=all(row["aligned"] == row["attempts"] for row in records),
         observations=records))
    for row in records:
        print({key: value for key, value in row.items() if key not in ("evidence", "endpoint_classes")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("config", "live", "output"):
        parser.add_argument(field, type=Path)
    run(**vars(parser.parse_args()))
