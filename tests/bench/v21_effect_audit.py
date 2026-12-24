"""Reconcile five fixed-prefix comparisons. No SDK access required."""
import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from v21_cap_stream import require

ROOT = Path(__file__).resolve().parents[2]
HISTORY = ROOT / "docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence"
SUITE = tomllib.loads((ROOT / "config/acceptance/arc_public25.toml").read_text())["game_ids"]
PRIOR = ("first", "second", "third")


def verify_conflicts(folder, baseline, numbered):
    original = (baseline / "conflicts.tsv").read_text().splitlines()
    current = (folder / "conflicts.tsv").read_text().splitlines()
    if numbered:
        for number in range(1, len(original)):
            index, record = original[number].split("\t", 1)
            require(1 <= int(index) <= len(SUITE), "capture number")
            original[number] = SUITE[int(index)-1] + "\t" + record
    require(current == original, "solver witnesses changed")
    return len(current)-1


def reference_rows(batch, baseline):
    if batch in PRIOR:
        with gzip.open(baseline / "sequence.tsv.gz", "rt") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                yield row
    else:
        # Frontier was collected before the clock was added. Compare its
        # commands and observed counts, not its old pre-clock predictions.
        for game in SUITE:
            with gzip.open(baseline / (game+".jsonl.gz")) as source:
                for event in map(json.loads, source):
                    value = event["value"]
                    if event["kind"] == "dispatch":
                        action, column, row = value["action"]
                    if event["kind"] == "settlement" and value and value["continuous"]:
                        yield dict(capture=game, step=event["number"], action=action, column=column, row=row,
                                   changed=value["changed"], hits=value["hits"],
                                   wrong=value["predicted"]-value["hits"], exact=int(value["exact"]))


def audit(folder, batch):
    baseline = HISTORY / "sequence" / batch if batch in PRIOR else HISTORY / batch
    problems = verify_conflicts(folder, baseline, batch not in PRIOR)
    rows = reference_rows(batch, baseline)
    path = folder / "effects.tsv.gz"
    totals = Counter()
    actions = defaultdict(Counter)
    seen = set()
    with gzip.open(path, "rt") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            game = row.pop("capture")
            values = {key: int(value) for key, value in row.items()}
            original = next(rows)
            require(original["capture"] == game and game in SUITE and
                    all(values[key] == int(original[key]) for key in ("step","action","column","row","changed")),
                    "prefix changed")
            identity = (game, values["step"])
            require(identity not in seen and 1 <= identity[1] <= 300 and 1 <= values["action"] <= 6,
                    "duplicate or invalid action")
            seen.add(identity)
            column, row_number = values["column"], values["row"]
            require((0 <= column < 64 and 0 <= row_number < 64) if values["action"] == 6
                    else (column, row_number) == (-1, -1), "invalid binding")
            if batch != "frontier":
                require(all(values["base_"+key] == int(original[key]) for key in ("hits","wrong","exact")),
                        "pre-transfer prediction differs")
            hits, wrong = values["hits"], values["wrong"]
            extra = hits-values["base_hits"]
            errors = wrong-values["base_wrong"]
            count = values["changed"]
            require(0 <= extra <= hits <= count and 0 <= errors <= wrong and
                    extra+errors == values["inserted"] and
                    0 <= values["disputed_hits"] <= min(extra, values["disputed"]) and
                    values["disputed"]-values["disputed_hits"] <= errors, "unexplained changes")
            if values["inserted"]:
                require(values["witnesses"] and 0 <= values["distance"] < values["inserted"] ==
                        values["candidates"], "proposal not justified")
            increment = Counter(continuous=1, changed=count, hits=hits, wrong=wrong,
                                base_hits=values["base_hits"], base_wrong=values["base_wrong"],
                                inserted_hits=extra, inserted_wrong=errors,
                                disputed=values["disputed"], disputed_hits=values["disputed_hits"],
                                extended=int(values["inserted"] > 0))
            if count:
                full = int(hits == count and not wrong)
                previous = int(values["base_hits"] == count and not values["base_wrong"])
                require(full == values["exact"] and previous == values["base_exact"], "bad exact count")
                increment.update(nonempty=1, full=full, base_full=previous, gained=int(full>previous),
                                 lost=int(full<previous), multiple=int(count>1),
                                 multiple_full=full*int(count>1), base_multiple_full=previous*int(count>1))
            totals.update(increment)
            actions["ACTION"+str(values["action"])].update(increment)
    require(next(rows, None) is None and set(game for game, _ in seen) == set(SUITE), "missing prefixes")
    return dict(totals=totals, actions=actions, problems=problems, sha256=sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    root = parser.parse_args().root
    print(json.dumps({name: audit(root/name, name) for name in (*PRIOR, "frontier", "integrated")},
                     indent=2, sort_keys=True))
