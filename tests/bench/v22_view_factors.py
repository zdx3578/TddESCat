"""Check the generated finite decoder obligations in the existing GAP/CAP process."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from scripts import v22_view_construction as views
from scripts.v22_relational_learner import numbered


def obligations():
    for width in (1, 2, 3):
        valid, rejected = views.compile_views(width)
        legal = {(plan.test, plan.payload) for plan in valid}
        refused = {(test, fields) for test, fields, _ in rejected}
        for test in views.patterns(width, True):
            for fields in views.subsets(width + 1):
                identity = test, fields
                if (identity in legal) == (identity in refused):
                    raise ValueError("unclassified or contradictory obligation")
                observations, targets = zip(*views.factor_rows(width, *identity))
                inputs, outputs = numbered(observations), numbered(targets)
                request = " ".join(map(str, [len(inputs), *inputs, *outputs]))
                expected = "factor " + " ".join(map(str, outputs)) if identity in legal else "reject"
                yield width, request, expected


def check(transcript, expected):
    lines = transcript.splitlines()
    if not lines or len(lines[0].split()) != 4 or lines[0].split()[0] != "ready":
        raise ValueError("missing GAP/CAP/FinSetsForCAP handshake")
    if len(lines) != len(expected) + 1:
        raise ValueError("missing or extra finite relation certificate")
    counts = Counter()
    for index, (actual, (width, answer)) in enumerate(zip(lines[1:], expected, strict=True)):
        if actual.split() != answer.split():
            raise ValueError(f"finite factorization mismatch at request {index}")
        counts[f"{width}/{answer.split()[0]}"] += 1
    return dict(versions=lines[0].split()[1:], counts=counts)


def native(gap):
    tables = list(obligations())
    requests = "".join(request + "\n" for _, request, _ in tables) + "end\n"
    checker = Path(__file__).with_name("v22_observed_colift.g").resolve()
    result = subprocess.run([str(gap), "-A", "-q", "-b", "--quitonbreak", str(checker)],
                            input=requests, stdout=subprocess.PIPE, check=True, text=True)
    return check(result.stdout, [(width, answer) for width, _, answer in tables])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gap", type=Path)
    print(json.dumps(native(parser.parse_args().gap), sort_keys=True))
