"""Compile supported program parameters with GAP CAP, then independently check them."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess

from scripts.v21_dimension_program import encode, identify, require
from tests.bench.v21_rebound_sources import read_training

NATIVE = Path(__file__).with_name("v21_rebound_actions.g")


def transitions(directory, exclude):
    positive = defaultdict(lambda: defaultdict(list))
    for source, features, turn, matched in read_training(directory, exclude):
        if matched:
            key = features["old_port"], features["new_port"], turn
            positive[key][source[1].split("-")[0]].append(source)
    return positive


def independent(atoms, wire):
    """Compare multiplicities, legs, equalizer, image, quotient, and fibres."""
    fields = wire.split()
    require(fields and fields[0] == "arrows", "missing GAP CAP result")
    values = iter(map(int, fields[1:]))
    count, n, size = next(values), next(values), next(values)
    require(0 <= size <= n <= count <= len(atoms)**2, "unbounded proof")
    support = [next(values) for _ in atoms]
    rows = [next(values)-1 for _ in range(n)]
    pairs = [(x, next(values)-1) for x in rows]
    image = [next(values)-1 for _ in range(size)]
    labels = [next(values) for _ in image]
    require(next(values, None) is None, "trailing native answer")
    both = [(i, j) for i, (x, y, _) in enumerate(atoms)
            for j, (s, t, _) in enumerate(atoms) if (x, y) == (t, s)]
    expected = [(i, j) for i, j in both if (atoms[i][2] + atoms[j][2]) % 4 == 0]
    require(len(both) == count and sorted(pairs) == expected and sorted(image) == sorted(set(rows)),
            "wrong reciprocal relation")
    for kinds, tags in ((list(range(len(atoms))), support), (image, labels)):
        require(set(tags) == set(range(1, len(set(tags))+1)) and
                all((atoms[i][:2] == atoms[j][:2]) == (a == b)
                    for i, a in zip(kinds, tags, strict=True) for j, b in zip(kinds, tags, strict=True)),
                "wrong native quotient")
    return dict(possible=count, inverse=pairs, image=image, classes=labels, support=support)


def executable(family, atoms, proof, witnesses):
    """Keep witnesses of both legs. Ambiguity in the quotient is not a vote."""
    classes = dict(zip(proof["image"], proof["classes"], strict=True))
    by_class = defaultdict(list)
    effects = {}
    for left, right in proof["inverse"]:
        a, b = witnesses[atoms[left]], witnesses[atoms[right]]
        # Require an independent positive instance for the inverse direction.
        distinct = [(min(a[x]), min(b[y])) for x in a for y in b if x != y]
        if not distinct:
            continue
        old, new, power = atoms[left]
        by_class[classes[left]].append((old, new, power, min(distinct)))
    for entries in by_class.values():
        if len(entries) != 1:
            continue
        old, new, power, references = entries[0]
        require(all(x[1].split("-")[0] != family and x[2] > 1 for x in references), "foreign fold changed")
        record = dict(family=family,
                      sources=sorted({(s, g, step-offset) for s, g, step in references for offset in (1, 0)}),
                      bindings=dict(old_port=old, new_port=new, quarter_turns=power),
                      conditions=dict(complete_members=True, inverse_from_distinct_family=True,
                                      free_menu_rank=True, current_values=True))
        effects[old, new] = dict(record, id=identify(record))
    return list(effects.values())


def compile_all(directory, destination, gap, roots, *, extra_families=()):
    manifest = json.loads((directory/"manifest.json").read_text())
    families = sorted({r["game"].split("-")[0] for r in manifest["sources"]}.union(extra_families))
    refs = {family: transitions(directory, family) for family in families}
    queries = {family: tuple(sorted(rows)) for family, rows in refs.items()}
    questions = sorted(set(queries.values()) - {()})
    request = "".join(" ".join(str(k+1) for a in q for k in a)+"\n" for q in questions)+"0\n"
    cap = subprocess.run([gap, "-l", roots, "-K", "640m", "-o", "576m", "-b", "-q", "-r", "-A",
                          "--quitonbreak", "--alwaystrace", NATIVE], input=request, text=True,
                         stdout=subprocess.PIPE, check=True)
    lines = cap.stdout.splitlines()
    require(lines[0].startswith("versions ") and lines[-1] == "done", "incomplete native output")
    answers = {q: independent(q, line) for q, line in zip(questions, lines[1:-1], strict=True)}
    proofs = {identify(q): dict(atoms=q, **r) for q, r in answers.items()}
    result = {}
    for family, q in queries.items():
        programs = executable(family, q, answers[q], refs[family]) if q else []
        result[family] = dict(proof=identify(q) if q else None, programs=programs)
        print(family, len(q), len(programs), " ".join("".join(map(str, p["bindings"].values())) for p in programs))
    archive = dict(versions=lines[0].split()[1:], folds=result, diagrams=proofs, sources=identify(manifest),
                   request_bytes=len(request.encode()), reply_bytes=len(cap.stdout.encode()))
    with destination.open("x") as stream:
        stream.write(encode(archive)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("gap")
    parser.add_argument("roots")
    args = parser.parse_args()
    compile_all(args.sources, args.output, args.gap, args.roots)
