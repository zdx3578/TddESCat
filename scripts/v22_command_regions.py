"""Propose unresolved command combinations from verified windows on one unchanged prefix."""
from collections import Counter, defaultdict
from itertools import product

from scripts.v22_operational import digest, require
from scripts.v22_whole_role import edits


def signature(before, frames):
    require(frames, "missing trajectory")
    return edits(before, frames[-1]), [edits(a, b) for a, b in zip([before]+frames[:-1], frames, strict=True)]


def ranges(commands, members):
    x, y = zip(*(commands[i-1][1:] for i in members), strict=True)
    return [min(x), min(y), max(x), max(y)]


def binding(commands, members, cmd):
    """Witness an axis product, a bracket or a single paid boundary neighbor."""
    if len(members) < 2:
        return None
    by_axis = [{}, {}]
    for i in members:
        x, y = commands[i-1][1:]
        by_axis[0].setdefault(x, i)
        by_axis[1].setdefault(y, i)
    proof = set()
    kind = "product"
    for axis, p in zip(by_axis, cmd[1:], strict=True):
        if p in axis:
            proof.add(axis[p])
        elif min(axis) < p < max(axis):
            proof.update((min(i for v, i in axis.items() if v < p), min(i for v, i in axis.items() if v > p)))
            kind = "interval"
        else:
            for i in members:
                x, y = commands[i-1][1:]
                if abs(x-cmd[1])+abs(y-cmd[2]) == 1:
                    return dict(kind="neighbor", witness=[i])
            return None
    return dict(kind=kind, witness=sorted(proof))


def discover(panel, request):
    require(set(panel) == {"frame", "arms"} and set(request) == {"frame", "menu", "exclude"} and
            panel["frame"] == request["frame"] and panel["arms"] and
            all(set(a) == {"command", "frames"} for a in panel["arms"]), "unexpected answer or panel")
    frame = request["frame"]
    w, h = len(frame[0]), len(frame)
    before = digest(frame)
    excluded = set(map(tuple, request["exclude"]))
    commands = [a["command"] for a in panel["arms"]]
    events = [digest([before, a]) for a in panel["arms"]]
    require(len(set(map(tuple, commands))) == len(set(events)) == len(commands) and
            all(a == 6 and a in request["menu"] and 0 <= u < min(w, 64) and 0 <= v < min(h, 64)
                for a, u, v in commands) and set(map(tuple, commands)) <= excluded,
            "reused, illegal or unobserved command")
    paths = {}
    members = defaultdict(list)
    split = defaultdict(set)
    shared = None
    representatives, endpoint_keys = [], []
    for i, arm in enumerate(panel["arms"], 1):
        end, phases = signature(frame, arm["frames"])
        key = digest([before, end, phases])
        endpoint_keys.append(digest(end))
        split[endpoint_keys[-1]].add(key)
        paths[key] = end, phases
        members[key].append(i)
        representatives.append(members[key][0])
        outcomes = set(map(tuple, end))
        shared = outcomes if shared is None else shared & outcomes
    common = list(map(list, sorted(shared, key=lambda t: (t[1], t[0]))))
    quotient = dict(blocks=len(split), classes=len(paths), common=len(events)-len(paths),
                    conflicts=sum(len(v) > 1 for v in split.values()), representative=representatives,
                    failed=[int(len(split[k]) > 1) for k in endpoint_keys])
    classes = []
    cases = defaultdict(list)
    for ident, indices in members.items():
        endpoint, windows = paths[ident]
        bounds = left, top, right, bottom = ranges(commands, indices)
        blocked = [i for i, (_, x, y) in enumerate(commands, 1)
                   if left <= x <= right and top <= y <= bottom and representatives[i-1] != indices[0]]
        status = ("baseline" if windows == [common] else "unreplicated" if len(indices) < 2 else
                  "blocked" if blocked else "active")
        classes.append(dict(id=ident, members=indices, bounds=bounds, endpoint=endpoint, windows=windows,
                            blocked=blocked, status=status))
        if status != "active":
            continue
        # Independent search over an expanded box. Non-neighbors fail binding.
        for x, y in product(range(max(0, left-1), min(right+2, w, 64)), range(max(0, top-1), min(bottom+2, h, 64))):
            cmd = (commands[indices[0]-1][0], x, y)
            if cmd in excluded:
                continue
            support = binding(commands, indices, cmd)
            if support:
                cases[cmd].append(dict(program=ident, **support))
    proposals = [dict(command=list(cmd), **opts[0]) for cmd, opts in sorted(cases.items()) if len(opts) == 1]
    disputed = [dict(command=list(cmd), options=opts) for cmd, opts in sorted(cases.items()) if len(opts) > 1]
    return dict(before=before, commands=commands, events=events, common=common, quotient=quotient,
                classes=classes, proposals=proposals, disputed=disputed)


def withdraw(plan, proposal, retired):
    """Do not silently relax an old product to a bracket or a probe."""
    index = {r["id"]: r for r in plan["classes"]}
    require(set(retired) <= set(plan["events"]) and proposal in plan["proposals"], "foreign support")
    cls = index[proposal["program"]]
    left = [i for i in cls["members"] if plan["events"][i-1] not in retired]
    remaining = binding(plan["commands"], left, proposal["command"])
    if not remaining or remaining["kind"] != proposal["kind"]:
        return dict(status="closed")
    status = "retained" if remaining["witness"] == proposal["witness"] else "rebound"
    return dict(status=status, **remaining)


def measure(plan, frame, answers):
    require(digest(frame) == plan["before"], "changed precondition")
    issued = {tuple(r["command"]): r for r in plan["proposals"]}
    index = {r["id"]: r for r in plan["classes"]}
    require(set(answers) <= set(issued), "unregistered command")
    result = Counter(attempted=len(answers), paid=0, unknown=0, endpoint=0, window=0, old_endpoint=0, old_window=0,
                     errors=0, old_errors=0, improved=0, regressed=0, restored=0, lost=0, temporal=0)
    for cmd, frames in answers.items():
        if frames is None:
            result["unknown"] += 1
            continue
        actual, phases = signature(frame, frames)
        row = index[issued[cmd]["program"]]
        expected = row["endpoint"]
        old = plan["common"]
        net = actual == expected
        now = phases == row["windows"]
        then = phases == [old]
        result.update(paid=1, endpoint=net, window=now, old_endpoint=actual == old, old_window=then,
                      improved=now and not then, regressed=then and not now, restored=net and actual != old,
                      lost=not net and actual == old, temporal=now and actual == old and not then,
                      errors=error_count(expected, actual), old_errors=error_count(old, actual))
    return dict(result)


def error_count(expected, actual):
    a, b = ({(x, y): end for x, y, old, end in edits} for edits in (expected, actual))
    return sum(a.get(k) != b.get(k) for k in a.keys() | b.keys())
