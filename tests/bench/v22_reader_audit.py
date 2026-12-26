"""Independent exhaustive reconstruction of the type-correct reader frontier."""
import argparse
from collections import defaultdict
from itertools import chain
import json
from pathlib import Path
import random
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/"python/src"), str(ROOT), str(ROOT/"scripts")]
from scripts.v22_operational import digest, require
from tests.bench.v22_partition_audit import canonical, kernel
from tests.bench.v22_task_cut import recover

NAMES = ("", "members", "click", "subtract", "L1", "max_norm", "abs_x", "abs_y", "minimizers",
         "restrict", "projection_x", "projection_y", "minimum", "intervals", "coordinates",
         "magnitudes", "indices", "marked")
METRICS = {4: lambda x, y: abs(x)+abs(y), 5: lambda x, y: max(abs(x), abs(y)),
           6: lambda x, y: abs(x), 7: lambda x, y: abs(y)}


def signature(metric, reading):
    # Construct the typed expression from its output demand, independently
    # of node order. No dependence on the implementation's graph enumeration.
    delta = (3, (2,), (1,))
    if reading == 13:
        return (reading, delta)
    cost = (metric, delta)
    if reading == 12:
        return (reading, cost)
    select = (8, cost)
    return (reading, select if reading == 16 else (9, delta, select))


def expected(metric, reading, q):
    x, y = q["click"]
    offsets = [(x-i, y-j) for i, j in q["members"]]
    if reading == 13:
        return (sum(max(0, min(col), -max(col)) for col in zip(*offsets)),)
    distances = [METRICS[metric](*p) for p in offsets]
    d = min(distances)
    if reading == 12:
        return (d,)
    positions = tuple(k for k, value in enumerate(distances, 1) if value == d)
    if reading == 16:
        return positions
    tied = sorted((*offsets[k-1], k) for k in positions)
    if reading == 17:
        return tuple(chain.from_iterable(tied))
    if reading in (10, 11):
        return tuple(sorted(r[reading-10] for r in tied))
    if reading == 15:
        return tuple(chain.from_iterable(sorted((abs(i), abs(j)) for i, j, _ in tied)))
    require(reading == 14, "undeclared output")
    return tuple(chain.from_iterable((i, j) for i, j, _ in tied))


def words(rows, key):
    return tuple(expected(*key, q) for q in rows)


def question_matrix(rows):
    groups = {}
    examples = []
    for r in rows:
        members = tuple(map(tuple, r["members"]))
        require(members and sorted(set(members)) == list(members), "unordered binding")
        examples.append([groups.setdefault(members, len(groups)+1), *r["click"]])
    data = []
    for g in groups:
        data.extend([[len(g)], list(chain.from_iterable(g))])
    data.extend(examples)
    return len(groups), data


def matrix(rows, code=()):
    count, body = question_matrix(rows)
    data = [[count, len(code)], *body]
    if code:
        data.extend(code)
    else:
        data.append(canonical(tuple(r["answer"]) for r in rows))
    return data


def run(talk, code, rows):
    # Only public member coordinates and the proposed point can cross
    # this boundary. Neither training answers nor a source ID are sent.
    data = matrix(rows, code)
    raw = iter(talk(20, len(rows), "interpret", data))
    out = []
    for _ in rows:
        length = next(raw)
        require(length >= 1, "missing reading")
        out.append(tuple(next(raw) for _ in range(length)))
    require(next(raw, None) is None, "trailing program output")
    return tuple(out)


def subprogram(graph, node):
    used = {}
    def mark(i):
        require(1 <= i <= len(graph), "bad reference")
        op, a, b = graph[i-1]
        require(0 < op < len(NAMES) and 0 <= a < i and 0 <= b < i, "posterior or unknown operation")
        if i not in used:
            used[i] = (op, *(mark(k) for k in (a, b) if k))
        return used[i]
    tree = mark(node)
    renumber = {old: n for n, old in enumerate(sorted(used), 1)}
    renumber[0] = 0
    program = [(op, renumber[a], renumber[b]) for i, (op, a, b) in enumerate(graph, 1) if i in used]
    return tree, program, set(used)


def table(values, answers):
    mapping = {}
    for value, y in zip(values, answers, strict=True):
        if mapping.setdefault(value, y) != y:
            return None
    return mapping


def discover(talk, rows):
    raw = iter(talk(19, len(rows), "synthesize", matrix(rows)))
    nodes, roots, groups, baseline, wins, evaluated = (next(raw) for _ in range(6))
    graph = [tuple(next(raw) for _ in range(3)) for _ in range(nodes)]
    refs = [tuple(next(raw) for _ in range(3)) for _ in range(roots)]
    proofs = [tuple(next(raw) for _ in range(next(raw))) for _ in range(groups)]
    require(next(raw, None) is None and evaluated == nodes*len(rows) and baseline == 2
            and len(set(graph)) == nodes, "noncanonical discovery")
    answers = canonical(tuple(r["answer"]) for r in rows)
    base = [(4, 12), (0, 13)]
    expected_programs = {signature(*key): key for key in base}
    if not any(table(words(rows, key), answers) for key in base):
        expected_programs.update({signature(k, p): (k, p)
                                  for k in METRICS for p in (10, 11, 12, 14, 15, 16, 17)})
    require(len(expected_programs) == roots, "missing competitor")
    aliases = {}
    live, recipes = set(), []
    for n, (root, slot, size) in enumerate(refs):
        tree, code, used = subprogram(graph, root)
        live |= used
        key = expected_programs.pop(tree)
        require(len(code) == size and (key in base) == (n < baseline), "wrong cut")
        truth = words(rows, key)
        classes = canonical(truth)
        require(aliases.setdefault(classes, len(aliases)+1) == slot, "shared the wrong task")
        k, left, right, *proof = proofs[slot-1]
        require(k == max(classes) and tuple(proof[:len(rows)]) == classes, "partition mismatch")
        image = table(classes, answers)
        if image is None:
            require(1 <= left < right <= len(rows) and classes[left-1] == classes[right-1]
                    and answers[left-1] != answers[right-1] and len(proof) == len(rows), "false obstruction")
        else:
            require(left == right == 0 and proof[len(rows):] == list(image.values()), "failed commuting triangle")
        recipes.append(dict(key=key, code=code, typed=tree, slot=slot, sufficient=image is not None,
                            obstruction=[left, right], classes=k, definition=digest(tree)))
    usable = [r for r in recipes if r["sufficient"]]
    require(live == set(range(1, nodes+1)) and not expected_programs and len(aliases) == groups
            and len(usable) == wins, "unaccounted program")
    return dict(nodes=nodes, recipes=recipes, partitions=groups, evaluated=evaluated, sufficient=wins)


def frozen(talk, train):
    result = discover(talk, train)
    for r in result["recipes"]:
        observed = run(talk, r["code"], train)
        require(observed == words(train, r["key"]), "incorrect training interpreter")
        if r["sufficient"]:
            image = table(observed, [q["answer"] for q in train])
            r["action"] = [[list(k), v] for k, v in sorted(image.items())]
    return result


def predict(talk, model, questions):
    require(all(set(q) <= {"click", "members", "before"} for q in questions), "future answer in query")
    predictions = []
    for r in model["recipes"]:
        if not r["sufficient"]:
            continue
        readings = run(talk, r["code"], questions)
        require(readings == words(questions, r["key"]), "incorrect unseen interpretation")
        action = {tuple(k): v for k, v in r["action"]}
        predictions.append(dict(definition=r["definition"], key=r["key"],
                                guesses=[action.get(value) for value in readings]))
    return predictions


def check_history(talk):
    split = recover()
    training = split["train"]["rows"]
    model = frozen(talk, training)
    seal = digest(model)
    old = split["historical"]
    queries = [{k: v for k, v in q.items() if k != "answer"} for q in old]
    predictions = predict(talk, model, queries)
    scores = []
    for p in predictions:
        outcomes = [(x == q["answer"], q["before"] == q["answer"], x is None)
                    for x, q in zip(p["guesses"], old, strict=True)]
        scores.append(dict(key=p["key"], changes=sum(hit and not hold for hit, hold, _ in outcomes),
                           holds=sum(hit and hold for hit, hold, _ in outcomes), unknown=sum(z for _, _, z in outcomes)))
    require(seal == digest(model) and all(not r["sufficient"] for r in model["recipes"][:2]),
            "altered model or sufficient baseline")
    require(any(s["key"] == (4, 14) and (s["changes"], s["holds"], s["unknown"]) == (9, 2, 0)
                for s in scores), "tied vector reading did not survive")
    return dict(seal=seal, model=model, scores=scores)


def validate(talk, rounds=80):
    rng = random.Random(220526)
    totals = defaultdict(int)
    for i in range(rounds):
        shape = sorted(rng.sample([(x, y) for x in range(5) for y in range(5)], 1+i%8))
        rows = [dict(members=shape, click=[rng.randrange(6), rng.randrange(6)], answer=[rng.randrange(3)])
                for _ in range(3+i%17)]
        if i % 2 == 0:
            for q in rows:
                q["answer"] = [int(expected(4, 12, q)[0] > 1)]
        result = discover(talk, rows)
        for r in result["recipes"]:
            require(run(talk, r["code"], rows) == words(rows, r["key"]), "wrong generated word")
        totals["recipes"] += len(result["recipes"])
        totals["partitions"] += result["partitions"]
        totals["stopped"] += len(result["recipes"]) == 2
        totals["no_solution"] += result["sufficient"] == 0
    return dict(rounds=rounds, **totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    args = parser.parse_args()
    with kernel(args.settings) as (ask, timings):
        historical = check_history(ask)
        cases = validate(ask)
    print(json.dumps(dict(**historical, cases=cases, timings=timings), indent=2))
