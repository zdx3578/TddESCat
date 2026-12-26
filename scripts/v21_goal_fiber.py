"""Check the actual command preimage, occurrence binding and control quotient."""
from scripts.v21_action_category import integer, require


def labels(columns):
    seen = {}
    return [seen.setdefault(tuple(column), len(seen)+1) for column in columns]


def vector(seq):
    return type(seq) is list and all(map(integer, seq))


def traffic(part, native):
    if not native:
        return 0, 0
    n, count = len(part["allowed"]), len(part["columns"])
    request = [f"5 {n}", str(count)]
    request.extend(" ".join(map(str, v)) for v in [part["allowed"], *part["columns"]])
    fields = [len(part["selected"]), *part["counts"], *part["classes"], *part["selected"]]
    return (sum(len(line)+1 for line in request), len("preimage\n")+sum(len(str(v))+1 for v in fields))


def verify_projection(proof, access, answers, *, native):
    n = len(answers)
    require(n and len(access) == n and all(type(b) is bool for b in access), "bad authorization")
    m = len(answers[0])
    require(m and all(len(row) == m and all(integer(v) and v in (-1, 0, 1) for v in row) for row in answers),
            "bad purpose answers")
    require(type(native) is bool and type(proof) is dict and
            set(proof) == {"version", "native", "block", "pieces", "classes", "selected"} and
            type(proof["pieces"]) is list and vector(proof["classes"]) and vector(proof["selected"]),
            "malformed goal certificate")
    width = proof["block"]
    require(integer(proof["version"]) and proof["version"] == 1 and proof["native"] is native
            and integer(width) and 1 <= width <= 32
            and len(proof["pieces"]) == (n+width-1)//width, "bad goal partition")
    selected = []
    for offset, part in zip(range(0, n, width), proof["pieces"], strict=True):
        vectors = {"binding", "allowed", "classes", "selected", "counts"}
        require(type(part) is dict and set(part) == vectors | {"columns", "sent", "received"} and
                all(vector(part[key]) for key in vectors) and
                type(part["columns"]) is list and all(map(vector, part["columns"])),
                "malformed local preimage")
        flags = [int(v)+1 for v in access[offset:offset+width]]
        table = answers[offset:offset+width]
        seen = list(dict.fromkeys(tuple(x+2 for x in v) for v in zip(*table, strict=True)))
        columns = sorted(seen, key=lambda col: col.count(3))
        binding = {v: i for i, v in enumerate(columns, 1)}
        require(flags == part["allowed"] and list(map(list, columns)) == part["columns"] and
                part["binding"] == [binding[tuple(x+2 for x in v)] for v in zip(*table, strict=True)],
                "wrong occurrence binding")
        domain = {i for i, flag in enumerate(flags, 1) if flag == 2}
        counts = []
        for col in columns:
            domain.intersection_update(i for i, x in enumerate(col, 1) if x == 3)
            counts.append(len(domain))
        classes = labels([[flag, *values] for flag, values in zip(flags, table, strict=True)])
        actual = part["classes"]
        require(counts == part["counts"] and sorted(domain) == part["selected"]
                and set(actual) == set(classes)
                and labels([[v] for v in actual]) == classes, "invalid local goal quotient")
        sent, received = part["sent"], part["received"]
        require(integer(sent) and integer(received) and (sent, received) == traffic(part, native),
                "bad projection traffic")
        selected.extend(offset+i for i in sorted(domain))
    keys = [[flag, *votes] for flag, votes in zip(access, answers, strict=True)]
    require(labels(keys) == proof["classes"] and selected == proof["selected"] ==
            [i for i, (flag, votes) in enumerate(zip(access, answers, strict=True), 1)
             if flag and all(x == 1 for x in votes)], "changed global goal preimage")
    return selected

def control_answers(target, models):
    """Only read the requested positions, preserving the difference between unknown and contrary."""
    source = {}
    for x, y, old, new in target:
        require(all(map(integer, (x, y, old, new))) and min(x, y, old, new) >= 0 and max(old, new) <= 255
                and old != new and (x, y) not in source, "invalid control purpose")
        source[x, y] = old
    require(source, "empty control purpose")
    table = []
    for model in models:
        held = model["hold"]
        require(type(held) is bool and not (held and model["edits"]), "ambiguous control outcome")
        read = {}
        for same, values in [(False, model["edits"]), (True, model["held"])]:
            for x, y, old, new in values:
                require(all(map(integer, (x, y, old, new))) and min(x, y, old, new) >= 0
                        and max(old, new) <= 255 and ((old == new) == same)
                        and (x, y) not in read and source.get((x, y), old) == old, "conflicting control read")
                read[x, y] = new
        row = []
        for x, y, old, new in target:
            value = read.get((x, y), old if held else None)
            row.append(0 if value is None else 1 if value == new else -1)
        table.append(row)
    return table


def verify_vote(target, models, anchor, opponent, vote, *, native):
    """Recompute the stable vote from the model values, independent of its projection."""
    commands = [r["command"] for r in models]
    require(len(commands) == len(set(map(tuple, commands))) and
            all(vector(c) and len(c) == 3 and 1 <= c[0] <= 6 and
                (min(c[1:]) >= 0 and max(c[1:]) < 64 if c[0] == 6 else c[1:] == [-1, -1]) for c in commands)
            and vector(anchor) and vector(opponent) and anchor != opponent
            and anchor in commands and opponent in commands, "unbound control alternatives")
    rows = control_answers(target, models)
    ids = verify_projection(vote["projection"], [c != opponent for c in commands], rows, native=native)
    rival = rows[commands.index(opponent)]
    scores = []
    for c, v in zip(commands, rows, strict=True):
        hit, wrong = v.count(1), v.count(-1)
        distinct = sum(a == 1 and b == -1 for a, b in zip(v, rival, strict=True))
        shared = sum(a == b == 1 for a, b in zip(v, rival, strict=True))
        status = ("comparison" if c == opponent else "covered" if hit == len(target)
                  else "opposed" if wrong else "unknown")
        scores.append(dict(hit=hit, contradicted=wrong, distinct=distinct, shared=shared,
                           unknown=v.count(0), status=status))
    accepted = [commands[k-1] for k in ids]
    if anchor in accepted:
        selected, reason = anchor, "covered"
    elif not accepted:
        selected = anchor
        reason = "no_complete_substitute" if -1 in rows[commands.index(anchor)] else "unresolved"
    else:
        def distance(c):
            delta = [abs(a-b) for a, b in zip(c, anchor, strict=True)]
            return len(delta)-delta.count(0), sum(delta), c
        selected, reason = min(accepted, key=distance), "complete_substitute"
    score = scores[commands.index(selected)]
    strict = ("refuted" if score["status"] == "opposed" or 1 in rival else
              "supported" if score["distinct"] == len(target) else "unknown")
    require(vector(vote["selected"]) and selected == vote["selected"] and reason == vote["reason"]
            and strict == vote["strict"] and scores == vote["scores"] and
            all(integer(v) for row in vote["scores"] for k, v in row.items() if k != "status"), "invalid control vote")
    return ids
