"""Physically test the original unboosted command at every reranked prefix."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from v21_adjacent_interventions import Arcade, OperationMode, archive, issue, load, observations, replay, require


def changed(path):
    changes = {}
    with gzip.open(path) as stream:
        for line in stream:
            event = json.loads(line)
            if event["kind"] != "dispatch":
                continue
            route = event["value"]["route"]
            relation = route["relation"]
            selected, original = relation["selected"] - 1, relation["original"] - 1
            if selected != original:
                require(route["commands"][selected] == event["value"]["action"] and relation["plans"][selected],
                        "invalid changed decision")
                changes[event["number"]] = (route["commands"][original], relation["plans"][selected])
    return changes


def run(arguments):
    game, source, bundle, output = arguments
    capture = source / f"{game}.jsonl.gz"
    changes = changed(capture)
    rows = observations(capture)
    costs = Counter()
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle / "environment_files"),
                    recordings_dir=str(output / "sdk" / game), logger=logging.getLogger("relations"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "offline SDK required")
    path = output / capture.name
    with gzip.open(path, "xt", encoding="utf-8", compresslevel=3) as ledger:
        archive(ledger, "start", game=game, source_sha256=sha256(capture.read_bytes()).hexdigest(), count=len(changes))
        _, matched, mismatch = replay(arcade, game, rows, len(rows), "selected", costs)
        require(mismatch is None and matched == len(rows), "selected trajectory diverged")
        archive(ledger, "selected", matched=matched)
        for index, row in enumerate(rows):
            if not row["action"][0] or row["number"] not in changes:
                continue
            command, goal = changes[row["number"]]
            archive(ledger, "commit", step=row["number"], action=row["action"], original=command, goal=goal)
            environment, reached, difference = replay(arcade, game, rows, index, "original", costs)
            require(difference is None and reached == index, "original prefix diverged")
            header, images = issue(environment, command, costs, "original")
            archive(ledger, "original", step=row["number"], prefix_receipts=index, header=header, frame=images.tolist())
    return game, dict(changes=len(changes), costs=costs, ledger_sha256=sha256(path.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--bundle", type=Path, required=True)
    args = parser.parse_args()
    source, output, bundle = (path.resolve() for path in (args.capture, args.output, args.bundle))
    identity = load(source / "identity.json")
    games = identity["games"]
    require(games == tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
            and len(set(games)) == 25, "wrong suite")
    require(sha256((bundle / "offline_public_games_manifest.json").read_bytes()).hexdigest()
            == identity["catalog_sha256"], "wrong catalog")
    require({key: version(key) for key in identity["sdk"]} == identity["sdk"], "wrong SDK")
    output.mkdir(parents=True, exist_ok=False)
    with ProcessPoolExecutor(max_workers=4) as pool:
        details = dict(pool.map(run, [(game, source, bundle, output) for game in games]))
    costs = sum((item["costs"] for item in details.values()), Counter())
    report = dict(identity=identity, costs=costs, games=details)
    (output / "summary.json").write_text(json.dumps(report, separators=(",", ":")) + "\n")
    print(costs)


if __name__ == "__main__":
    main()
