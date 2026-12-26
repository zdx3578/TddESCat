"""Independently replay closed public recordings while later games are still in progress."""
from pathlib import Path
import argparse
import gzip
import json
import time
import tomllib

from tests.bench.v21_quotient_live import DRIVER, ROOT, canonical, digest, play, require, save, worker


def verify(config, source, output):
    config = config.resolve(strict=True)
    settings = tomllib.loads(config.read_text())
    games = settings["live"]["games"]
    attempt = json.loads((source / "attempt.json").read_bytes())
    identity = attempt["identity"]
    require(attempt["mode"] == "live" and attempt["games"] == games and len(set(games)) == len(games) == 25,
            "different official cohort")
    require(identity["driver"] == digest(ROOT / DRIVER) and identity["config"] == digest(config)
            and identity["runner"] == digest(Path(__file__).with_name("v21_quotient_live.py")),
            "different protocol")
    for file, expected in identity["implementation"].items():
        require(digest(ROOT / "julia/TddESCat/src" / file) == expected, "different learner")
    manifest = source / "summary.json"
    output.mkdir()
    command = [str((config.parent / settings["runtime"]["julia"]).resolve(strict=True)),
               "--startup-file=no", str(DRIVER), str(config)]
    results, fingerprints = {}, {}
    with worker(command, output) as send:
        for index, game in enumerate(games):
            successor = source / "public" / (games[index+1] + ".jsonl.gz") if index+1 < len(games) else manifest
            while not successor.exists() and not manifest.exists():
                time.sleep(1)
            path = source / "public" / (game + ".jsonl.gz")
            fingerprints[game] = digest(path)
            with gzip.open(path, "rb") as stream:
                results[game] = play(game, 50, None, send, stream)
            print(game, results[game]["counts"]["commands"], flush=True)
    original = json.loads(manifest.read_bytes())
    require(original["identity"] == identity and original["complete"] and original["mode"] == "live"
            and original["captures"] == fingerprints and canonical(results) == canonical(original["by_game"]),
            "different closed recordings")
    save(output / "summary.json", dict(mode="independent_prefix_replay", complete=True,
         source=digest(manifest), captures=fingerprints, games=len(results),
         identical_commands=sum(row["counts"]["commands"] for row in results.values()),
         identical_scores=True, identical_counters=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("config", "source", "output"):
        parser.add_argument(field, type=Path)
    verify(**vars(parser.parse_args()))
