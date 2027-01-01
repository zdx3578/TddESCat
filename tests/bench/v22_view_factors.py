"""Verify the generated decoder obligations through the project's finite-set kernel."""
import argparse
from collections import Counter
from itertools import combinations, product
import json
from hashlib import sha256
from pathlib import Path
import subprocess
from scripts import v22_view_construction as views
from scripts.v22_relational_learner import Descent, numbered
from tests.bench.v22_relational_process import Lines, NATIVE, require


def relation_key(row):
    """Independent encoding by the full equality relation on column positions."""
    return tuple(row[left] == row[right] for left, right in combinations(range(len(row)), 2))


def obligations():
    # Enumerate all Boolean tables on partitions, including rules pruned by discovery.
    for width in (1, 2):
        rows = tuple(product(range(width + 2), repeat=width + 1))
        keys = tuple(relation_key(row) for row in rows)
        classes = tuple(dict.fromkeys(keys))
        valid, _, outside = views.derive_views(width)
        require(not outside, "an invertible rule needs a stronger projection language")
        legal = set()
        for plan in valid:
            written = tuple(plan.test.accepts(row) for row in rows)
            rule = dict(zip(keys, written, strict=True))
            require(all(rule[key] == yes for key, yes in zip(keys, written, strict=True)),
                    "a selector depends on field values")
            for row, selected in zip(rows, written, strict=True):
                if selected:
                    supplied = tuple(row[column] for column in plan.payload)
                    values = row[:-1] + supplied
                    recovered = values[plan.present.index(values)]
                else:
                    require(plan.missing is not None, "lost record without a decoder")
                    recovered = row[:-1][plan.missing.index(row[:-1])]
                require(recovered == row[-1], "generated decoder does not recover the target")
            legal.add((tuple(rule[key] for key in classes), plan.payload))
        require(len(legal) == len(valid), "duplicate generated decisions")
        for flags in product((False, True), repeat=len(classes)):
            rule = dict(zip(classes, flags, strict=True))
            for mask in range(1 << (width + 1)):
                fields = tuple(column for column in range(width + 1) if mask & (1 << column))
                inputs = tuple((row[:-1], rule[key],
                                tuple(row[column] for column in fields) if rule[key] else ())
                               for row, key in zip(rows, keys, strict=True))
                targets = tuple(row[-1] for row in rows)
                yield width, inputs, targets, (flags, fields) in legal

    # With three references audit every generated legal rule, not all rejected tables.
    valid, _, outside = views.derive_views(3)
    require(not outside, "decoder incompleteness for three known columns")
    seen = set()
    rows = tuple(product(range(5), repeat=4))
    targets = tuple(row[-1] for row in rows)
    for plan in valid:
        flags = {}
        inputs = []
        for row in rows:
            keep = plan.test.accepts(row)
            key = relation_key(row)
            require(flags.setdefault(key, keep) == keep, "non-equivariant rule")
            payload = tuple(row[index] for index in plan.payload) if keep else ()
            values = row[:-1] + payload
            program = plan.present if keep else plan.missing
            require(program is not None, "missing decoder")
            index = program.index(values)
            require(index is not None and values[index] == row[-1], "invalid contextual decoder")
            inputs.append((row[:-1], keep, payload))
        identity = (tuple(sorted(flags.items())), plan.payload)
        require(identity not in seen, "repeated decision")
        seen.add(identity)
        yield 3, tuple(inputs), targets, True
    # There are 2, 3, 3, 3, 4 choices of omitted class by known equality relation.
    # Include the target and an arbitrary subset of known fields.
    require(len(seen) == 2 * 3**3 * 4 * 2**3, "incomplete three-reference family")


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
