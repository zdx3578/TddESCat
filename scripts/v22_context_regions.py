"""Use paid contradictions to rebind the next questions on two prefix-qualified frames."""
from collections import defaultdict
from itertools import combinations

from scripts.v22_command_regions import discover as learn, signature
from scripts.v22_operational import digest, require
from scripts.v22_whole_role import edits, project, shared


def axes(commands, labels):
    require(len(commands) == len(labels) and len(set(map(tuple, commands))) == len(commands),
            "duplicate or missing command")
    pairs = {}
    for i, j in combinations(range(len(commands)), 2):
        if labels[i] != labels[j]:
            edge = tuple(k for k in (1, 2) if commands[i][k] != commands[j][k])
            pairs.setdefault(edge, (i+1, j+1))
    keys = []
    for candidate in ([], [1], [2], [1, 2]):
        if all(set(candidate).intersection(edge) for edge in pairs) and not any(set(k) <= set(candidate) for k in keys):
            keys.append(candidate)
    deletions = [[[k, *next(w for edge, w in pairs.items() if set(key).intersection(edge) == {k})]
                  for k in key] for key in keys]
    return dict(keys=keys, deletions=deletions)


def apply(frame, changes):
    result = [list(row) for row in frame]
    used = set()
    for x, y, prior, after in changes:
        require((x, y) not in used and after != prior and 0 <= y < len(frame) and
                0 <= x < len(frame[y]) and frame[y][x] == prior, "expired role input")
        used.add((x, y))
        result[y][x] = after
    return result


def transport(first, second, old, new, role):
    """Reconstruct each source frame; accept a unique correspondence on the disjoint common effect."""
    require(old and len(old) == len(new) and apply(first, old) == second, "different predecessor")
    replacements = {}
    for item in old:
        matches = [t for t in new if t[2:] == item[2:]]
        require(len(matches) == 1, "nonunique replacement")
        replacements[tuple(item)] = matches[0]
    require(len(set(map(tuple, replacements.values()))) == len(old), "shared replacement")
    protected = set((x, y) for x, y, p, q in old+new)
    before, after = first, second
    crossed = set()
    responses = []
    for window in role["windows"]:
        before = apply(before, window)
        translated = []
        for row in window:
            marker = tuple(row)
            if marker in replacements:
                require(marker not in crossed, "repeated interaction")
                translated.append(replacements[marker])
                crossed.add(marker)
            else:
                require(tuple(row[:2]) not in protected, "conflicting external effect")
                translated.append(row)
        after = apply(after, translated)
        responses.append(after)
    require(crossed == replacements.keys() and edits(first, before) == role["endpoint"], "incomplete role")
    final, changes = signature(second, responses)
    return dict(id=role["id"], endpoint=final, windows=changes)


def crossing(plan, row):
    x, y = row["command"][1:]
    i, = row["witness"]
    _, u, v = plan["commands"][i-1]
    direction = (x-u, y-v)
    require(sum(map(abs, direction)) == 1, "not a neighboring probe")
    return row["program"], *direction, x*direction[0]+y*direction[1]


def choose(past, now):
    by_command = {tuple(c): i for i, c in enumerate(now["commands"], 1)}
    labels = {i: r["id"] for r in now["classes"] for i in r["members"]}
    boundary = defaultdict(list)
    for row in past["proposals"]:
        cmd = tuple(row["command"])
        if row["kind"] == "neighbor" and cmd in by_command:
            boundary[crossing(past, row)].append(by_command[cmd])
    rows = {}
    rival_queries = {}
    for question in sorted(now["disputed"], key=lambda r: digest(r["command"])):
        options = tuple(sorted(set(r["program"] for r in question["options"])))
        if options not in rival_queries and len(options) > 1:
            c = question["command"]
            rival_queries[options] = c
            rows[tuple(c)] = dict(command=c, kind="disputed", expected=list(options), prior=[], teachers=[])
    unchanged, corrected = [], []
    default = sorted(now["proposals"], key=lambda r: (r["kind"] == "neighbor", digest(r["command"])))
    for row in default:
        c, kind = row["command"], row["kind"]
        expected = prior = [row["program"]]
        teachers = []
        if kind == "neighbor":
            sources = boundary[crossing(now, row)]
            answers = sorted({labels[i] for i in sources})
            if len(sources) >= 2 and len(answers) == 1 and answers != prior:
                teachers = sorted(sources)
                expected, kind = answers, "revised"
                corrected.append(c)
        else:
            unchanged.append(c)
        rows[tuple(c)] = dict(command=c, kind=kind, prior=prior, expected=expected, teachers=teachers)
    chosen = [*rival_queries.values(), *corrected, *unchanged][:len(default)]
    without = [r["command"] for r in default[:len(chosen)]]
    combined = dict.fromkeys(map(tuple, chosen+without))
    return dict(selected=chosen, without=without, rows=[rows[c] for c in combined])


def discover(training, request):
    require(set(training) == {"panel", "history", "count"} and set(request) ==
            {"frame", "following", "menu", "exclude"}, "foreign input")
    panel, n = training["panel"], training["count"]
    require(0 < n < len(panel["arms"]), "missing feedback")
    query = {k: request[k] for k in ("frame", "menu", "exclude")}
    old = learn(dict(frame=panel["frame"], arms=panel["arms"][:n]), query)
    query["exclude"] = [*query["exclude"], *(a["command"] for a in panel["arms"][n:])]
    current = learn(panel, query)
    policy = choose(old, current)
    proof = axes(current["commands"], current["quotient"]["representative"])
    rules = shared(training["history"])
    first, second = request["frame"], request["following"]
    a, b = project(rules, first), project(rules, second)
    require(not a["missing"] and not b["missing"] and current["common"] == a["edits"], "incomplete common rule")
    next_rows = [transport(first, second, a["edits"], b["edits"], r) for r in current["classes"]]
    return dict(original=digest(old), current=current, policy=policy, proof=proof,
                source=[r["id"] for r in rules], before=a["edits"], after=b["edits"], advanced=next_rows)


def grade(frame, claim, frames):
    if frames is None:
        return None
    trajectory = []
    target = frame
    for delta in claim["windows"]:
        target = apply(target, delta)
        trajectory.append(target)
    require(edits(frame, target) == claim["endpoint"], "invalid endpoint")
    errors = sum(a != b for left, right in zip(target, frames[-1], strict=True) for a, b in zip(left, right, strict=True))
    return dict(endpoint=not errors, window=frames == trajectory, errors=errors)
