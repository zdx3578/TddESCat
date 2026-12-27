"""Reconstruct generated click readers from raw observations, without GAP."""
from itertools import chain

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
    if reading != 14:
        raise ValueError("undeclared output")
    return tuple(chain.from_iterable((i, j) for i, j, _ in tied))


def words(rows, key):
    return tuple(expected(*key, q) for q in rows)


def program(metric, reading):
    code = [[1, 0, 0], [2, 0, 0], [3, 2, 1]]
    if reading == 13:
        return code + [[13, 3, 0]]
    code.append([metric, 3, 0])
    if reading == 12:
        return code + [[12, 4, 0]]
    code.append([8, 4, 0])
    if reading == 16:
        return code + [[16, 5, 0]]
    return code + [[9, 3, 5], [reading, 6, 0]]


def policy_word(code, pattern, point):
    key = (code[3][0] if code[-1][0] != 13 else 0, code[-1][0])
    return expected(*key, {"members": [p[:2] for p in pattern], "click": point})


def generated_word(reader, pattern, point):
    # This is the class address, never a certificate of common support.
    return policy_word(reader["policies"][0]["code"], pattern, point)


def generated_sections(reader, pattern, points, outputs, probe):
    """Independently recover every supplier and all competing predictions."""
    if not reader["policies"] or len(points) != len(outputs) or not points:
        raise ValueError("empty reader family")
    claims, unknown, evidence = {}, [], []
    for index, policy in enumerate(reader["policies"], 1):
        code = policy["code"]
        x = policy_word(code, pattern, probe)
        rows = [i for i, point in enumerate(points, 1) if policy_word(code, pattern, point) == x]
        evidence.append(rows)
        if not rows:
            unknown.append(index)
            continue
        answers = {outputs[i-1] for i in rows}
        if len(answers) != 1:
            raise ValueError("reader contradicted by its own image")
        claims.setdefault(answers.pop(), []).append(index)
    clash = len(claims) > 1
    value = next(iter(claims)) if not unknown and not clash else None
    return dict(answer=value, claims=claims, missing=unknown, conflict=clash, evidence=evidence)


def reader_policy(pattern, points, outputs):
    if len(points) != len(outputs) or not points:
        raise ValueError("unaligned reader observations")
    relation = {}
    if any(relation.setdefault(x, y) != y for x, y in zip(points, outputs, strict=True)):
        return None
    members = [p[:2] for p in pattern]
    rows = [{"members": members, "click": x} for x in points]
    tested = set()
    images = set()
    winners = []

    def visit(key):
        if key in tested:
            return
        tested.add(key)
        labels = {}
        column = tuple(labels.setdefault(word, len(labels)) for word in words(rows, key))
        images.add(column)
        table = {}
        if all(table.setdefault(x, y) == y for x, y in zip(column, outputs, strict=True)):
            winners.append(dict(classes=len(labels), code=program(*key)))

    visit((4, 12))
    visit((0, 13))
    if not winners:
        for metric in METRICS:
            for read in (10, 11, 12, 14, 15, 16, 17):
                visit((metric, read))
    if not winners:
        return None
    winners.sort(key=lambda w: (w["classes"], len(w["code"]), w["code"]))
    return dict(definitions=len(tested), partitions=len(images), policies=winners)
