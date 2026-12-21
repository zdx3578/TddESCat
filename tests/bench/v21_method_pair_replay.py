"""Validate published one-field comparisons on Julia-produced finite problems."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from scripts.v19_method_order import checked_generator, checked_method_order
from scripts.v21_method_pairs import checked_pair_window, checked_pairs


def mutations(pair):
    yield dict(pair, seal="altered")
    yield dict(pair, reads=pair["reads"]+[0])
    yield dict(pair, elapsed_ns=-1)
    yield dict(pair, version=True)
    if pair["alternatives"]:
        for field, value in [("mode", "not_observed"), ("attempt", -1), ("reads", [-1])]:
            altered = deepcopy(pair)
            altered["alternatives"][0][field] = value
            yield altered
        altered = deepcopy(pair)
        peer = altered["alternatives"][0]
        peer["accepted"] = not peer["accepted"]
        yield altered


def verify(rows):
    cases = changes = windows = 0
    session = dict(method_pair_version=1, recursive_discovery_version=7)
    for record in rows:
        if "current" in record:
            previous, current = record["previous"], record["current"]
            checked_pair_window(session, previous)
            checked_pair_window(session, current)
            checked_method_order(previous, current)
            windows += 1
            continue
        task, audit = record["problem"], record["audit"]
        checked_generator(task, audit, audit["execution"]["generator"]["body"],
                          budget=1 if audit["status"] == "work_limit" else 10000)
        data = checked_pairs(task, audit)
        cases += 1
        for pair in mutations(data):
            try:
                checked_pairs(task, dict(audit, pairs=pair))
            except ValueError:
                changes += 1
            else:
                raise ValueError("An edited fold observation passed")
    if not cases or not windows:
        raise ValueError("No complete method-pair test")
    return dict(cases=cases, windows=windows, tamper_rejected=changes)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    print(json.dumps(verify(map(json.loads, parser.parse_args().log.read_text().splitlines()))))
