"""Sufficient readings on indistinguishable origins. Preserve the whole relation, not a chosen bijection."""

from collections import defaultdict
from pathlib import Path
import subprocess

from tests.bench.v21_control_protocol import digest, require


def class_code(record):
    n, m, left, right = record
    require(0 < len(left) <= n and m > 0 and len(right) <= m and min((*left, *right)) >= 0
            and max((*left, *right)) < 256 and len(set(left)) == len(left) and len(set(right)) == len(right),
            "invalid signature quotient")
    return int(n == m)+2*bool(set(left) & set(right or left))+4*(len(set(left) | set(right)) > 1)


def native(atoms, gap, root):
    """Each side of a query carries distinct readings only, with exact physical cardinalities separate."""
    batches = []
    current = []
    a = b = largest = 0
    require(atoms and len(atoms) == len(set(atoms)), "empty or duplicated relation classes")
    for n, m, left, right in atoms:
        if current and (a+len(left))*(b+len(right or left)) > 256*256:
            batches.append(current)
            current = []
            a = b = 0
        current.extend((n, m, len(left), len(right), *left, *right))
        a += len(left)
        b += len(right or left)
        largest = max(largest, a*b)
    batches.append(current)
    script = Path(__file__).with_suffix(".g")
    argv = [gap, "-l", root, "-K", "704m", "-o", "608m", "-b", "-q", "-r", "-A", "--quitonbreak",
            "--alwaystrace", script]
    text = "\n".join([" ".join(map(str, batch)) for batch in batches]+["end", ""])
    answer = subprocess.run(argv, input=text, capture_output=True, text=True)
    require(answer.returncode == 0 and not answer.stderr, "relation proof failed "+answer.stderr[:1600])
    header, *body = answer.stdout.splitlines()
    codes = [int(symbol) for line in body for symbol in line.split()]
    require(header.startswith("native ") and len(body) == len(batches)
            and codes == [class_code(a) for a in atoms], "different relation preimage")
    return dict(driver=digest(script), inputs=atoms, codes=codes, calls=len(body), largest=largest,
                versions=header.split()[1:], sent=len(text), received=len(answer.stdout))


def profiles(cmd, ledger, menu, frame):
    examples = [e for e in ledger.by_command.get(cmd, ()) if e.menu == menu]
    if len(examples) >= 2:
        yield "same_command", examples
        linked = [e for e in examples if e.before[e.origin] == frame[e.origin]]
        if 2 <= len(linked) < len(examples):
            yield "same_trigger", linked


def relation(examples, frame, target, atoms):
    """Index only active sites. For each label retain exact source and recipient members."""
    active = set().union(*(e.edits for e in examples))
    if not set(target) <= active:
        return dict(missing=sorted(set(target)-active), labels=[])
    sources, destinations = defaultdict(list), defaultdict(list)
    for site in sorted(active):
        sources[bytes(e.before[site] for e in examples)].append(site)
        destinations[bytes(e.after[site] for e in examples)].append(site)
    labels = []
    for word in sorted(set(sources) | set(destinations)):
        a = sources[word]
        b = destinations[word]
        key = None
        if a and b:
            seen = tuple(sorted({frame[i] for i in a}))
            desired = tuple(sorted({target[j][1] for j in b if j in target}))
            # Outside the target, a self-fibre tests whether the predicted
            # value descends to the quotient regardless of the source chosen.
            comparison = (len(a), len(b), seen, desired)
            key = atoms.setdefault(comparison, len(atoms))
        labels.append(dict(word=word.hex(), donors=a, sinks=b, atom=key))
    return dict(labels=labels, missing=[])


def closed(labels, codes):
    """Isolate incompatible parts before applying any class to the next screen."""
    origin = {i: k for k, row in enumerate(labels) for i in row["donors"]}
    recipient = {i: k for k, row in enumerate(labels) for i in row["sinks"]}
    require(origin.keys() == recipient.keys(), "missing endpoint correspondence")
    bad = {k for k, row in enumerate(labels) if row["atom"] is None or not codes[row["atom"]] & 1}
    pending = list(bad)
    while pending:
        k = pending.pop()
        neighbours = {recipient[i] for i in labels[k]["donors"]} | {origin[j] for j in labels[k]["sinks"]}
        pending.extend(sorted(neighbours-bad))
        bad.update(neighbours)
    return set(range(len(labels)))-bad


def restore(record, codes, frame, target):
    labels = record["labels"]
    retained = closed(labels, codes)
    resolved = {}
    disputed = []
    for k in sorted(retained):
        row = labels[k]
        if codes[row["atom"]] != 3:
            disputed.append(k)
            continue
        values = {frame[i] for i in row["donors"]}
        require(len(values) == 1, "ambiguous value on an admitted class")
        value = values.pop()
        resolved.update((j, value) for j in row["sinks"])
    reached = all(resolved.get(j) == b for j, (_, b) in target.items())
    return dict(retained=sorted(retained), disputed=disputed, complete=reached,
                resolved=[[j, resolved[j]] for j in sorted(resolved)])
