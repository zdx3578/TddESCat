"""Independently score committed endpoints and actual replacement receipts."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path


def require(test, reason):
    if not test:
        raise ValueError(reason)


def read_ledger(path, digest):
    require(sha256(path.read_bytes()).hexdigest() == digest, "changed ledger")
    with gzip.open(path) as stream:
        for line in stream:
            yield json.loads(line)


def score(prior, header, frame, action, targets):
    echo = header["action_input"]
    require(echo["id"] == action[0] and action[0] in prior["available_actions"], "action binding")
    if action[0] == 6:
        require([echo["data"]["x"], echo["data"]["y"]] == action[1:], "click binding")
    first = prior["frame"][-1]
    if (action[0] == 7 or header["full_reset"] or header["state"] != "NOT_FINISHED"
            or prior["levels_completed"] != header["levels_completed"]
            or len(first) != len(frame) or len(first[0]) != len(frame[0])):
        return None
    require(targets and all(phase == 0 and first[row][column] == before
                            for phase, column, row, before, after in targets), "unbound edit")
    return sum(frame[row][column] == after for _, column, row, before, after in targets)


def check_game(game, raw, replacements, report, counts, contrasts, unique):
    affected = {}
    dispatch = prior = None
    receipts = 0
    for entry in read_ledger(raw, report["source_sha256"]):
        if entry["kind"] == "dispatch":
            dispatch = entry["value"]
        if entry["kind"] != "receipt":
            continue
        current = entry["value"]
        if dispatch and dispatch["route"]["changed"]:
            affected[entry["number"]] = (receipts, prior, current, dispatch)
        receipts += 1
        prior = current
        dispatch = None
    require(receipts == report["matched"] == report["expected"], "original run differs")
    ledger = read_ledger(replacements, report["ledger_sha256"])
    start = next(ledger)
    require(start["kind"] == "start" and start["game"] == game and start["source_sha256"] == report["source_sha256"]
            and start["count"] == len(affected), "original source mismatch")
    selected = next(ledger)
    require(selected["kind"] == "selected" and selected["matched"] == receipts, "replay incomplete")
    results = Counter()
    for commitment in ledger:
        require(commitment["kind"] == "commit", "missing commitment")
        observed = next(ledger)
        require(observed["kind"] == "intervention" and commitment["step"] == observed["step"]
                and commitment["time_ns"] < observed["time_ns"], "missing intervention")
        position, prior, current, dispatch = affected.pop(commitment["step"])
        chosen = dispatch["action"]
        baseline = dispatch["route"]["baseline"]
        targets = dispatch["route"]["target"]
        require(position == observed["prefix_receipts"] and chosen == observed["action"] == commitment["action"]
                and baseline == observed["baseline"] == commitment["baseline"] and targets == commitment["targets"]
                and len(targets) == observed["target_count"] and chosen != baseline, "changed intervention")
        actual = score(prior, current, current["frame"][-1], chosen, targets)
        other = score(prior, observed["header"], observed["frame"][-1], baseline, targets)
        require(actual == observed["selected_hits"] and other == observed["baseline_hits"], "wrong edit total")
        if actual is None or other is None:
            result = "boundary"
        elif actual == len(targets):
            result = "both" if other == len(targets) else "selected_only"
        else:
            result = "baseline_only" if other == len(targets) else "neither"
        require(result == observed["status"], "wrong action attribution")
        results[result] += 1
        contrasts[str(chosen[0])][result] += 1
        signature = (game, prior["levels_completed"], tuple(prior["available_actions"]),
                     bytes(cell for row in prior["frame"][-1] for cell in row),
                     tuple(chosen), tuple(baseline), tuple(sorted(map(tuple, targets))))
        unique[signature].add(result)
    require(not affected and results == Counter(report["counts"]), "missing altered command")
    counts.update(results)


def verify(batch, directory):
    report = json.loads((directory / "summary.json").read_bytes())
    require(json.loads((batch / "identity.json").read_bytes()) == report["identity"], "build mismatch")
    counts, contrasts, unique = Counter(), defaultdict(Counter), defaultdict(set)
    for game in report["identity"]["games"]:
        name = game + ".jsonl.gz"
        check_game(game, batch / name, directory / name, report["games"][game], counts, contrasts, unique)
    require(counts == Counter(report["counts"]), "batch mismatch")
    return dict(counts=counts, by_action=contrasts, distinct=len(unique),
                disagreements=sum(len(results) > 1 for results in unique.values()),
                unique=Counter(next(iter(results)) for results in unique.values() if len(results) == 1))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("interventions", type=Path)
    options = parser.parse_args()
    print(json.dumps(verify(options.batch, options.interventions), indent=2))
