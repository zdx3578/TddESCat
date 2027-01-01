"""Verify the generated decoder obligations through the project's finite-set kernel."""
import argparse
from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
import subprocess
from scripts import v22_view_construction as views
from scripts.v22_relational_learner import Descent, numbered
from tests.bench.v22_relational_process import Lines, NATIVE, require


def obligations():
    for width in (1, 2, 3):
        valid, rejected = views.compile_views(width)
        legal = {(plan.test, plan.payload) for plan in valid}
        refused = {(test, fields) for test, fields, _ in rejected}
        for test in views.patterns(width, True):
            for fields in views.subsets(width + 1):
                identity = test, fields
                require((identity in legal) != (identity in refused), "unclassified obligation")
                inputs, targets = zip(*views.factor_rows(width, *identity))
                yield width, inputs, targets, identity in legal


def verify(channel):
    versions = channel.read().split()
    require(len(versions) == 4 and versions[0] == "ready", "missing native handshake")

    def factor(inputs, targets):
        channel.send(" ".join(map(str, (len(inputs), *inputs, *targets))))
        answer = channel.read().split()
        if answer == ["reject"]:
            return None
        require(answer == ["factor", *map(str, targets)], "false or incomplete factor")
        return targets

    descent = Descent(factor)
    counts, meter = Counter(), Counter()
    for width, inputs, targets, legal in obligations():
        witness = descent.check(inputs, targets, meter)
        require((witness is None) == legal, "candidate classification contradicted")
        if witness is not None:
            left, right = witness
            require(inputs[left] == inputs[right] and targets[left] != targets[right],
                    "obstruction does not refer to conflicting rows")
        counts[f"{width}/" + ("factor" if legal else "reject")] += 1
    channel.send("end")
    return dict(versions=versions[1:], counts=counts, meter=meter,
                native_diagrams=len(descent.new), certificates=descent.new)


def compact(gap):
    with subprocess.Popen([str(gap), "-A", "-q", "-b", "--quitonbreak", str(NATIVE)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as process:
        try:
            report = verify(Lines(process))
            process.stdin.close()
            require(process.stdout.read() == "" and process.wait() == 0, "unsealed native audit")
            return report
        finally:
            if process.poll() is None:
                process.terminate()


def full_tables(gap):
    requests = []
    expected = []
    for width, inputs, targets, legal in obligations():
        codes, values = numbered(inputs), numbered(targets)
        requests.append(" ".join(map(str, (len(inputs), *codes, *values))))
        expected.append((width, codes, values, legal))
    checker = Path(__file__).with_suffix(".g").resolve()
    run = subprocess.run([str(gap), "-A", "-q", "-b", "--quitonbreak", str(checker)],
                         input="\n".join([*requests, "end", ""]), text=True,
                         check=True, stdout=subprocess.PIPE)
    return check_full(run.stdout, expected)


def check_full(transcript, expected):
    lines = transcript.splitlines()
    require(len(lines) == len(expected) + 1, "unsealed direct audit")
    greeting = lines[0].split()
    require(len(greeting) == 4 and greeting[0] == "ready", "missing native handshake")
    counts = Counter()
    checks = 0
    for line, (width, inputs, targets, legal) in zip(lines[1:], expected, strict=True):
        fields = line.split()
        require(fields, "missing direct verdict")
        if legal:
            require(fields[0] == "factor" and len(fields) == 1 + len(set(inputs)),
                    "missing finite decoder")
            decoder = tuple(map(int, fields[1:]))
            require(tuple(decoder[item-1] for item in inputs) == targets, "incorrect whole map")
        else:
            require(fields[0] == "reject" and len(fields) == 3, "missing collision")
            first, second = (int(code) - 1 for code in fields[1:])
            require(0 <= first < second < len(inputs), "foreign witness")
            require(inputs[first] == inputs[second] and targets[first] != targets[second],
                    "nonconflicting witness")
        counts[f"{width}/" + fields[0]] += 1
        checks += len(inputs)
    return dict(versions=greeting[1:], counts=counts, rows=checks,
                transcript_sha256=sha256(transcript.encode()).hexdigest())


def native(gap):
    direct = full_tables(gap)
    factored = compact(gap)
    require(direct["counts"] == factored["counts"] and direct["versions"] == factored["versions"]
            and direct["rows"] == factored["meter"]["checked_rows"], "contradictory audits")
    return dict(direct=direct, compact=factored)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("gap", type=Path)
    print(json.dumps(native(parser.parse_args().gap), sort_keys=True))
