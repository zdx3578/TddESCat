"""Independent V22 reconstruction on public images, without calling the planner or GAP."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json

import numpy as np

from scripts.v22_reader_check import generated_sections, generated_word, reader_policy


def require(ok, message):
    if not ok:
        raise ValueError("operational domain: " + message)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def action(cmd):
    return (cmd["id"], cmd.get("x", -1), cmd.get("y", -1))


def legal(cmd, frame, menu):
    a, x, y = cmd
    return a in menu and (0 <= x < frame.shape[1] and 0 <= y < frame.shape[0]
                          if a == 6 else x == y == -1)


@lru_cache(maxsize=64)
def pixel_paths(shape, start, windows):
    """Cache only pure pixel comparisons with the complete immutable input as key."""
    prior = np.frombuffer(start, dtype=np.uint8).reshape(shape)
    paths = defaultdict(list)
    for k, image in enumerate(windows, 1):
        after = np.frombuffer(image, dtype=np.uint8).reshape(shape)
        ys, xs = np.nonzero(prior != after)
        for x, y, a, b in zip(xs, ys, prior[ys, xs], after[ys, xs], strict=True):
            paths[int(x), int(y)].append((k, int(a), int(b)))
        prior = after
    return tuple((site, (len(windows), tuple(path))) for site, path in paths.items())


def ordered_paths(r, version):
    """Read every public window. Never accept a supplied list of derived edits."""
    before, after = np.asarray(r["prior"], dtype=np.uint8), r["after"]
    frames = r.get("frames", [after]) if version == 2 else [after]
    require(len(frames) > 0, "missing phase input")
    windows = tuple(np.asarray(f, dtype=np.uint8) for f in frames)
    require(all(f.shape == before.shape for f in windows), "phase outside the bound image")
    require(np.array_equal(after, windows[-1]), "phase did not reach the declared endpoint")
    return pixel_paths(before.shape, before.tobytes(), tuple(f.tobytes() for f in windows))


def members(history, version=1):
    """Rebuild independent whole-member classes from the actual frames."""
    require(type(version) is int and version in (1, 2), "unknown member projection")
    endpoint, process = defaultdict(list), defaultdict(list)
    for i, r in enumerate(history):
        for site, trace in ordered_paths(r, version):
            _, path = trace
            p, q = path[0][1], path[-1][2]
            if p != q:
                endpoint[site].append((i, p, q))
            if version == 2:
                process[site].append((i, trace))
    views = [("endpoint", endpoint), ("participation", process if version == 2 else endpoint)]
    if version == 2:
        views.append(("process", process))
    patterns = defaultdict(dict)
    projected = {}
    for purpose, changes in views:
        cells = defaultdict(list)
        for site, sig in changes.items():
            key = tuple(s[0] for s in sig) if purpose == "participation" else tuple(sig)
            cells[key].append(site)
        for group in cells.values():
            if len(group) < 2:
                continue
            group = tuple(sorted(group))
            u, v = group[0]
            for entry in changes[u, v]:
                i = entry[0]
                key = group, i
                if key not in projected:
                    prior = history[i]["prior"]
                    pattern = tuple((x-u, y-v, int(prior[y, x])) for x, y in group)
                    projected[key] = patterns[pattern].setdefault((u, v), {})
                projected[key].setdefault(purpose, []).append(history[i]["event"])
    return patterns


def membership_proof(origins, supports, rows):
    positions = {(r["event"], origin): i for i, (r, origin) in enumerate(rows, 1)}
    return [dict(origin=list(o), sources=[
        dict(purpose=p, rows=[positions[event, o] for event in events])
        for p, events in supports[o].items()]) for o in origins]


def match(frame, pattern, origin):
    u, v = origin
    return all(0 <= y+v < frame.shape[0] and 0 <= x+u < frame.shape[1] and frame[v+y, u+x] == c
               for x, y, c in pattern)


def unique_site(frame, pattern):
    """Independent exhaustive binding, with no fixed-site permission."""
    dx, dy, color = pattern[0]
    ys, xs = np.nonzero(frame == color)
    first = None
    for x, y in zip(xs.tolist(), ys.tolist()):
        site = x-dx, y-dy
        if match(frame, pattern, site):
            if first is not None:
                return None
            first = site
    return first


def exposure_rows(history, pattern, site):
    if site is None:
        return set()
    return {r["event"] for r in history if match(r["prior"], pattern, site)
            and unique_site(r["prior"], pattern) == site}


def features(pattern, origin, command, previous, reader=None):
    a, x, y = command
    radius, word = -1, ()
    if a == 6:
        dx, dy = x-origin[0], y-origin[1]
        points = [(dx-i, dy-j) for i, j, _ in pattern]
        radius = min(abs(i) + abs(j) for i, j in points)
        word = tuple(sorted((i, j) for i, j in points if abs(i) + abs(j) == radius))
    row = dict(command=a, radius=radius, offsets=word, preceding=previous, binding=origin)
    if reader is not None:
        require(a == 6, "non-pointer command in generated reader")
        row["generated"] = generated_word(reader, pattern, (dx, dy))
    return row


def projection(row, names):
    return tuple(row[name] for name in names)


def conflict(inputs, answers, names):
    seen = {}
    for i, row in enumerate(inputs):
        j = seen.setdefault(projection(row, names), i)
        if answers[i] != answers[j]:
            return [j+1, i+1]
    return [0, 0]


def scope_deletions(inputs, answers, raw, family):
    """Separate known responses and conflict boundaries on the very same rows."""
    if None not in answers:
        return []
    # A blocked row really has two opposed observations under the entire
    # input language. A row with no observation cannot stand in for either.
    fibres = defaultdict(dict)
    rows = list(zip(inputs, answers, raw, strict=True))
    for i, (features, _, result) in enumerate(rows, 1):
        require(result is not None, "Missing raw observation")
        fibres[tuple(sorted(features.items()))].setdefault(result, i)
    opposite = {}
    for i, (features, answer, result) in enumerate(rows, 1):
        group = fibres[tuple(sorted(features.items()))]
        require((len(group) > 1 and answer is None) or (len(group) == 1 and result == answer),
                "Unsubstantiated conflict boundary")
        if answer is None:
            opposite[i] = next(n for v, n in group.items() if v != result)

    def dropped(remaining):
        observed, first = {}, {}
        change, guard = [0, 0], [0, 0, 0]
        for i, (row, answer, _) in enumerate(rows, 1):
            k = projection(row, remaining)
            initial = first.setdefault(k, i)
            blocked = answer is None
            if not guard[0] and (initial in opposite) != blocked:
                known, failed = (initial, i) if blocked else (i, initial)
                guard = [known, failed, opposite[failed]]
            if not blocked:
                prior = observed.setdefault(k, i)
                if not change[0] and answers[prior - 1] != answer:
                    change = [prior, i]
        require(change[0] or guard[0], "Non-minimal input")
        return change + guard

    return [[dropped([x for x in key if x != name]) for name in key] for key in family]


def role_scope_cuts(pattern, rows, inputs, answers, family):
    if None not in answers:
        return []
    raw = [tuple(int(r["after"][y+v, x+u]) for x, y, _ in pattern) for r, (u, v) in rows]
    return scope_deletions(inputs, answers, raw, family)


def response_frontier(pattern, rows, by_event):
    """Rebuild all minimal readings, including after deletion of a response."""
    inputs, outputs = [], []
    for r, origin in rows:
        previous = by_event.get(r["before"])
        inputs.append(features(pattern, origin, r["command"], previous["command"][0] if previous else 0))
        outputs.append(tuple(int(r["after"][y+origin[1], x+origin[0]]) for x, y, _ in pattern))
    names = ["command"]
    if any(row["command"] == 6 for row in inputs):
        names.append("radius")
    obstruction = conflict(inputs, outputs, names)
    reader = None
    if len(names) == 2 and obstruction != [0, 0]:
        if all(f["command"] == 6 for f in inputs):
            points = [(r["command"][1]-o[0], r["command"][2]-o[1]) for r, o in rows]
            reader = reader_policy(pattern, points, outputs)
            if reader:
                names.append("generated")
                for f, point in zip(inputs, points, strict=True):
                    f["generated"] = generated_word(reader, pattern, point)
        names.append("offsets")
    if conflict(inputs, outputs, names) != [0, 0]:
        names.extend(["preceding", "binding"])
    full = defaultdict(set)
    for f, out in zip(inputs, outputs):
        full[projection(f, names)].add(out)
    values = [out if len(full[projection(f, names)]) == 1 else None for f, out in zip(inputs, outputs)]
    # The production learner refines at witnesses. Exhaust all subsets of
    # the actual readings here, including equivalent names.
    minima = []
    for size in range(len(names)+1):
        for key in combinations(names, size):
            if not any(set(s) <= set(key) for s in minima) and conflict(inputs, values, key) == [0, 0]:
                minima.append(key)
    minima.sort(key=lambda k: ("binding" in k, len(k), "preceding" in k,
                               len({projection(f, k) for f in inputs}), tuple(map(names.index, k))))
    return inputs, values, obstruction, reader, minima


def check_program(p, history, patterns, by_event, *, translated_frame=None):
    pattern = tuple(map(tuple, p["pattern"]))
    origins = list(map(tuple, p["origins"]))
    require(pattern in patterns and sorted(patterns[pattern]) == origins, "invented member correspondence")
    program = {k: p[k] for k in ("pattern", "origins", "alternatives", "axes")}
    site = tuple(p["exposure"]) if "exposure" in p else None
    if translated_frame is not None:
        candidate = None if any(match(translated_frame, pattern, loc) for loc in origins) else unique_site(
            translated_frame, pattern)
        exposed = exposure_rows(history, pattern, candidate)
        require(site == (candidate if exposed else None), "missing or borrowed translation evidence")
    else:
        exposed = exposure_rows(history, pattern, site)
    if site is not None:
        require(site not in origins and exposed and len(site) == 2 and all(type(x) is int for x in site),
                "unobserved or fixed translation")
        program["exposure"] = p["exposure"]
    if "reader" in p:
        program["reader"] = p["reader"]
    if "axis_agreement" in p:
        require(type(p["axis_agreement"]) is int and p["axis_agreement"] == 1 and len(p["alternatives"]) > 1,
                "invalid agreement version")
        program["axis_agreement"] = p["axis_agreement"]
    if "scope_deletions" in p:
        program["scope_deletions"] = p["scope_deletions"]
    if "membership" in p:
        program["membership"] = p["membership"]
    require(p["version"] == digest(dict(program=program, atoms=p["atoms"])), "program version")
    rows = []
    for r in history:
        for origin in (sorted([*origins, site]) if r["event"] in exposed else origins):
            if match(r["prior"], pattern, origin):
                rows.append((r, origin))
    require(rows and [[r["event"], list(o)] for r, o in rows] == p["atoms"], "incomplete response source")
    if "membership" in p:
        require(p["membership"] == membership_proof(origins, patterns[pattern], rows), "unproven member sources")
    inputs, values, obstruction, reader, minima = response_frontier(pattern, rows, by_event)
    require(p["obstruction"] == obstruction, "wrong initial conflict")
    if reader is not None and "agreement" in p.get("reader", {}):
        require(type(p["reader"]["agreement"]) is int, "invalid reader agreement")
        reader["agreement"] = 1
    require(reader == p.get("reader") and (reader is not None) == ("reader" in p),
            "unverified reader frontier")
    require(values.count(None) == p["unresolved"], "unresolved evidence")
    if "scope_deletions" in p:
        cuts = role_scope_cuts(pattern, rows, inputs, values, minima)
        require(cuts and digest(p["scope_deletions"]) == digest(cuts), "Unverified role separation")
    axes = p["axes"]
    require(list(map(list, minima)) == p["alternatives"] and axes == p["alternatives"][0]
            and set(axes) & {"command", "radius", "offsets", "generated"}, "not minimal or missing alternatives")
    require([conflict(inputs, values, [a for a in axes if a != n]) for n in axes] == p["deletions"],
            "missing deletion witness")
    classes = {}
    cls = [classes.setdefault(projection(f, axes), len(classes)+1) for f in inputs]
    blocked = {c for c, v in zip(cls, values) if v is None}
    require(sorted(blocked) == p["conflicts"], "conflict classes")
    return pattern, origins, rows, inputs, values, classes, cls, blocked


def _axis_agreement(inputs, values, alternatives):
    """Reconstruct each reached projection once from this offer's checked history."""
    tables = {}

    def agrees(point, expected):
        for names in alternatives:
            key = tuple(names)
            if key not in tables:
                table = defaultdict(set)
                for row, value in zip(inputs, values, strict=True):
                    table[projection(row, key)].add(value)
                tables[key] = table
            # Conflicting, unobserved and unresolved fibres must all fail
            # independently, even if the other alternatives agree.
            if tables[key].get(projection(point, key)) != {expected}:
                return False
        return True

    return agrees


def check_offer(offer, p, proof, frame, menu, last, attempts, *, rejected=False):
    pattern, origins, rows, inputs, values, classes, cls, blocked = proof
    axes = p["axes"]
    origin, cmd = tuple(offer["origin"]), tuple(offer["command"])
    require(1 <= cmd[0] <= 6 and legal(cmd, frame, menu) and match(frame, pattern, origin),
            "invisible or unauthorized binding")
    basis = "fixed" if origin in origins else "translated"
    require(offer["basis"] == basis and ("exposure" not in p or tuple(p["exposure"]) == origin),
            "misreported binding")
    if basis == "translated":
        y, x = np.where(frame == pattern[0][2])
        require(not any((i, j) != origin and match(frame, pattern, (int(i), int(j))) for i, j in zip(x, y)),
                "ambiguous translation")
    prev = last["command"][0] if last else 0
    f = features(pattern, origin, cmd, prev, p.get("reader"))
    group = classes.get(projection(f, axes))
    require(group and group not in blocked and offer["group"] == group, "unseen response")
    if p.get("reader", {}).get("agreement") == 1:
        points = [(r["command"][1]-o[0], r["command"][2]-o[1]) for r, o in rows]
        current = generated_sections(p["reader"], pattern, points, values, (cmd[1]-origin[0], cmd[2]-origin[1]))
        require(current["answer"] is not None and current["answer"] == values[cls.index(group)],
                "incomplete or contradictory reader family")
    alternatives = p["alternatives"] if "axis_agreement" in p else ()
    agreement = _axis_agreement(inputs, values, alternatives)
    require(agreement(f, values[cls.index(group)]), "incompatible sufficient readings")
    positive, negative = [], []
    ref = tuple(c for _, _, c in pattern)
    if "exposure" in p:
        # No ground truth from the destination can establish that a
        # source contrast or a transferable command existed.
        contrast = {tuple(int(r["after"][y+site[1], x+site[0]]) for x, y, _ in pattern) == ref
                    for r, site in rows if site in origins and r["command"][0] in menu}
        require(contrast == {True, False}, "missing structural transfer contrast")
    inverse = False
    generated = "generated" in axes or any("generated" in k for k in alternatives)
    rivals = {}
    for i, (r, site) in enumerate(rows):
        a, x, y = r["command"]
        if cls[i] == group and a == cmd[0]:
            positive.append(i)
        same = ((x-site[0], y-site[1]) == (cmd[1]-origin[0], cmd[2]-origin[1])
                if generated
                else inputs[i]["offsets"] == f["offsets"])
        if (a == cmd[0] and same and values[i] is not None and values[i] != ref
                and site in origins):
            inverse = True
        if values[i] != ref:
            continue
        alt = (a, x+origin[0]-site[0], y+origin[1]-site[1]) if a == 6 else (a, -1, -1)
        if alt != cmd and legal(alt, frame, menu):
            if (alt, cls[i]) not in rivals:
                rival = features(pattern, origin, alt, prev, p.get("reader"))
                rivals[alt, cls[i]] = classes.get(projection(rival, axes)) == cls[i] and agreement(rival, ref)
            if rivals[alt, cls[i]]:
                negative.append((i, alt))
    require(inverse and positive and negative and offer["positive"] == len(positive)
            and offer["negative"] == len(negative), "missing preimage or rival")
    context = {rows[i][0]["before"] for i in positive}
    bindings = {rows[i][1] for i in positive}
    targets = [(x+origin[0], y+origin[1], old, new)
               for (x, y, old), new in zip(pattern, values[positive[0]])]
    require(any(old != new for x, y, old, new in targets) and digest(targets) == offer["target"], "target")
    if rejected:
        return dict(targets=targets, negative=negative)
    restores = bool(last) and all(last["prior"][y, x] == new and last["after"][y, x] == old
                                  for x, y, old, new in targets)
    tries = attempts.get(cmd, 0)
    priority = [int(tries == 0), int(len(context) > 1), int(len(bindings) > 1), int(restores),
                len(context), len(targets), -tries]
    require(offer["priority"] == priority and offer["experiment"] == (
        "local_repeat" if len(context) > 1 else "probe"), "unsupported rank or authority")
    question = digest(["operational", [p["version"], origin, group]])
    require(question == offer["question"] and digest(["operational", [question, cmd]]) == offer["supplier"],
            "crossed supplier")
    return dict(targets=targets, positive=positive, negative=negative, events=list(dict.fromkeys(
        r["event"] for r, _ in rows)), order=(tuple(-n for n in priority), cmd, origin, pattern))


def check_capacity(report, frame, menu, candidates):
    commands = [action(x["action"]) for x in candidates]
    actual = set(commands)
    require(len(commands) == len(actual) and all(legal(q, frame, menu) for q in actual), "illegal ranking")
    late = list(map(tuple, report["supplements"]))
    require(late == sorted(set(late)) and set(late) <= actual and all(q[0] == 6 for q in late),
            "unreported late command")
    actual.difference_update(late)
    require({q[0] for q in actual if q[0] != 6} == set(menu)-{6}, "ordinary command exclusion")
    domain, capacity = report["domain"], report["capacity"]
    require((domain is not None) == (6 in menu) and type(capacity) is int and capacity >= 0, "menu or capacity")
    requests = report["offers"] + report["probes"]
    points = {}
    for row in requests:
        q = tuple(row["command"])
        require(legal(q, frame, menu) and row["admitted"] is (q in actual), "inconsistent admission")
        if q[0] == 6:
            points[q[1:]] = None
    if domain is None:
        return
    visible, protected, introduced = (list(map(tuple, domain[k])) for k in ("visible", "protected", "introduced"))
    require(visible and len(set(visible)) == len(visible) and len(set(protected)) == len(protected)
            and list(points) == introduced and all(legal((6, *x), frame, menu) for x in visible + protected),
            "corrupt click sources")
    eligible = set(protected)
    order = list(dict.fromkeys(introduced + visible))
    for site in order:
        if len(eligible) < capacity:
            eligible.add(site)
    require(domain["prior"] == list(map(list, dict.fromkeys(visible[:capacity]+protected))) and
            domain["dropped"] == [list(x) for x in order if x not in eligible] and
            domain["selected"] == [list(x) for x in dict.fromkeys(visible+protected+introduced) if x in eligible]
            and domain["excess"] == max(0, len(protected)-capacity) and
            {x[1:] for x in actual if x[0] == 6} == eligible, "capacity or compulsory click drift")


def checked_contacts(rows, joint, proofs, local_checks, frame):
    """Recover the competing change/hold relation from the original clicks.
    A split anywhere defeats that reader. Unobserved values abstain.
    """
    data, holds = {}, set()
    entries = iter(joint["contacts"])
    for slot, (offer, actual) in enumerate(rows, 1):
        command = tuple(offer["command"])
        if command[0] != 6:
            continue
        entry = next(entries, None)
        color = int(frame[command[2], command[1]])
        require(entry and set(entry) == {"slot", "color", "status", "witness"}
                and type(entry["slot"]) is type(entry["color"]) is int
                and entry["slot"] == slot and entry["color"] == color, "changed contact query")
        p = offer["program"]
        if p not in data:
            pattern, _, examples, *_ = proofs[p-1] if p > 0 else local_checks[-p-1]
            image, records = defaultdict(dict), {}
            for i, (row, (u, v)) in enumerate(examples, 1):
                a, x, y = row["command"]
                if a != 6:
                    continue
                value = int(row["prior"][y, x])
                changed = any(int(row["after"][v+dy, u+dx]) != old for dx, dy, old in pattern)
                image[value].setdefault(changed, i)
                records[i] = (value, changed)
            require(records, "absent contact sources")
            data[p] = image, records, any(len(v) > 1 for v in image.values())
        image, records, split = data[p]
        pair = entry["witness"]
        require(type(pair) is list and len(pair) == 2 and all(type(k) is int for k in pair),
                "invalid contact witness")
        i, j = pair
        if split:
            expected = "split" if color in image else "split_unknown"
            require(entry["status"] == expected and i in records and j in records and i < j
                    and records[i][0] == records[j][0] and records[i][1] != records[j][1],
                    "lost contact counterexample")
        elif color not in image:
            require(entry["status"] == "unknown" and i == j == 0, "invented contact")
        else:
            (changed, source), = image[color].items()
            require(entry["status"] == ("change" if changed else "hold")
                    and i == source and j == 0, "unsupported contact answer")
            if not changed:
                holds.update((command, x, y, old) for x, y, old, _ in actual["targets"])
    require(next(entries, None) is None, "extra contact query")
    return holds


def joint_images(report, accepted, programs, proofs, source, patterns, events, frame, menu, last, attempts):
    """Rebuild every pre-rank supplier from public frames, including removed rows."""
    joint = report["joint"]
    contact = "contact_uses" in report["counts"]
    fields = {"version", "order", "programs", "rejected", "proofs"}
    if contact:
        fields.add("contacts")
    require(set(joint) == fields and type(joint["version"]) is int and joint["version"] == (2 if contact else 1)
            and not report["stamp"]["locked"],
            "invalid joint image")
    expected = list(range(1, len(accepted)+1)) + list(range(-len(joint["rejected"]), 0))
    require(expected and all(type(k) is int for k in joint["order"])
            and sorted(joint["order"]) == sorted(expected), "changed inverse image domain")
    # Supplemental programs have no ranked consumer. They cannot issue.
    local = joint["programs"]
    for p in [*programs, *local]:
        require(("membership" in p) == (report.get("member_version", 1) == 2)
                and ("axis_agreement" in p) == (len(p["alternatives"]) > 1)
                and ("reader" not in p or p["reader"].get("agreement") == 1),
                "joint evidence downgraded")
    rejected = []
    target = frame if report.get("translation_review") else None
    require(target is not None or not any("exposure" in p for p in local), "unaccounted rejected exposure")
    local_checks = [check_program(p, source, patterns, events, translated_frame=target) for p in local]
    used = set()
    for r in joint["rejected"]:
        index = r["program"]
        require(set(r) == {"program", "origin", "basis", "command", "group", "positive", "negative", "target"}
                and type(index) is int and index and -len(local) <= index <= len(programs), "rejected right")
        if index < 0:
            used.add(-index)
            p, proof = local[-index-1], local_checks[-index-1]
        else:
            p, proof = programs[index-1], proofs[index-1]
        rejected.append((r, check_offer(r, p, proof, frame, menu, last, attempts, rejected=True)))
    require(used == set(range(1, len(local)+1)) and len({p["version"] for p in [*programs, *local]})
            == len(programs)+len(local), "repeated or unused response source")
    rows = [(report["offers"][k-1], accepted[report["offers"][k-1]["supplier"]]) if k > 0
            else rejected[-k-1] for k in joint["order"]]
    require(len({(r["program"], tuple(r["origin"]), r["group"], tuple(r["command"])) for r, _ in rows})
            == len(rows), "repeated preimage supplier")
    holds = set()
    if contact:
        n = report["counts"]["contact_uses"]
        require(type(n) is int and n == len(joint["contacts"]), "lost contact readings")
        holds = checked_contacts(rows, joint, proofs, local_checks, frame)
    verify_joint_images(rows, joint, report["counts"], holds)


def verify_joint_images(rows, joint, counts, holds=()):
    # Different observations of one site remain visible before deciding
    # whether any candidate has a simultaneous solution.
    scopes, writes = defaultdict(list), defaultdict(set)
    for i, (offer, actual) in enumerate(rows):
        scopes[tuple(t[:3] for t in actual["targets"])].append(i)
        for x, y, _, value in actual["targets"]:
            writes[tuple(offer["command"]), x, y].add(value)
    for command, x, y, old in holds:
        writes[command, x, y].add(old)
    evidence = iter(joint["proofs"])
    physical, chosen, totals = set(), set(), Counter()
    for domain, group in scopes.items():
        choices, rivals = {}, set()
        for i in group:
            record = rows[i][1]
            choices.setdefault(tuple(t[3] for t in record["targets"]), i)
            rivals.update(cmd for _, cmd in record["negative"])
        for target, first in choices.items():
            proof = next(evidence, None)
            require(proof and set(proof) == {"anchor", "selected", "unknown", "core"}
                    and type(proof["anchor"]) is int and proof["anchor"] == first+1, "wrong joint source")
            matrix = []
            for i in group:
                command = tuple(rows[i][0]["command"])
                matrix.append(tuple(1 if writes[command, x, y] == {t} else -1
                                    for (x, y, _), t in zip(domain, target, strict=True)))
            matrix.extend([tuple(1 if old == t else -1 for (_, _, old), t in zip(domain, target, strict=True))]
                          * len(rivals))
            # No permissions from a neighbouring writer or a different command.
            confirmed = [i for i, row in enumerate(matrix, 1) if all(k == 1 for k in row)]
            require(all(type(i) is int for i in proof["selected"]) and proof["selected"] == confirmed
                    and proof["unknown"] == [] and all(i <= len(group) for i in confirmed),
                    "changed joint solution")
            chosen.update(group[i-1] for i in confirmed)
            core = proof["core"]
            require(all(type(k) is int and 1 <= k <= len(domain) for k in core)
                    and core == sorted(set(core)) and bool(core) == (not confirmed), "invalid conflict core")
            if core:
                require(all(any(row[k-1] < 0 for k in core) for row in matrix)
                        and all(any(all(row[k-1] >= 0 for k in core if k != omit)
                                    for row in matrix) for omit in core), "nonminimal joint conflict")
                totals["joint_conflicts"] += 1
            distinct = tuple(sorted(dict.fromkeys(zip(*matrix)), key=lambda col: col.count(1)))
            physical.add(distinct)
            totals.update(joint_uses=1, joint_members=len(target), joint_commands=len(matrix),
                          joint_columns=len(distinct))
    totals["joint_computations"] = len(physical)
    require(next(evidence, None) is None and chosen == {i for i, k in enumerate(joint["order"]) if k > 0}
            and counts.get("incompatible", 0) == len(rows)-len(chosen), "wrong joint admission")
    require({k: v for k, v in counts.items() if k.startswith("joint_")} == dict(totals),
            "unbound preimage workload")


def audit_domain(report, history, frame, candidates, *, before, menu, attempts=None):
    frame = np.asarray(frame, dtype=np.uint8)
    stamp = report["stamp"]
    ids = report["events"]
    if "translation_review" in report:
        require(type(report["translation_review"]) is int and report["translation_review"] == 1
                and ids and not stamp["locked"], "invalid translated scope")
    require(report["version"] == 1 and stamp["before"] == before and stamp["menu"] == menu
            and stamp["extent"] == list(frame.shape) and stamp["frame"] == sha256(frame.tobytes(order="F")).hexdigest(),
            "wrong prefix")
    require(stamp["settled"] == len(ids) <= stamp["trials"] and stamp["previous"] == (ids[-1] if ids else None)
            and len(set(ids)) == len(ids), "stale or repeated event")
    ids_set = set(ids)
    source = [r for r in history if r["event"] in ids_set]
    require([r["event"] for r in source] == ids, "post-cutoff or foreign history")
    member_version = report.get("member_version", 1)
    multi = (report.get("census") or {}).get("multi_window")
    require((member_version == 1 and multi is None or member_version == 2
             and type(multi) is int and multi > 0 and multi == sum(len(r.get("frames", [])) > 1 for r in source))
            and all(("membership" in p) == (member_version == 2) for p in report["programs"]),
            "ordered interaction evidence missing or downgraded")
    if stamp["locked"]:
        require(not report["offers"] and not report["probes"] and not report["programs"], "locked expansion")
    check_capacity(report, frame, menu, candidates)
    attempts = attempts or {}
    by_event = {r["event"]: r for r in source}
    for row in report["probes"]:
        a, x, y = row["command"]
        require(a == 6 and frame[y, x] == row["prior"] != row["value"] and
                0 <= row["value"] <= 255 and not attempts.get((a, x, y)) and row["witness"] is not None,
                "spurious probe")
        witness = row["witness"]
        dx, dy = witness["offset"]

        def read_at(image, u, v):
            u, v = u+dx, v+dy
            return int(image[v][u]) if 0 <= v < len(image) and 0 <= u < len(image[v]) else None

        require(witness["support"] >= 2 and witness["alternate"] != witness["reading"] and
                witness["opposite"] != row["value"] and read_at(frame, x, y) == witness["reading"],
                "invalid relative reading")
        for ref, field, target in (("source", "reading", row["value"]),
                                   ("obstruction", "alternate", witness["opposite"])):
            e = by_event.get(witness[ref])
            require(e and e["command"][0] == 6, "invalid point witness")
            u, v = e["command"][1:]
            require(ref != "source" or int(e["prior"][v][u]) == row["prior"], "wrong source colour")
            if target == 256:  # The evidence alphabet uses 256 for identity, including colour zero.
                target = int(e["prior"][v][u])
            require(read_at(e["prior"], u, v) == witness[field] and int(e["after"][v][u]) == target,
                    "wrong point effect")
    require(("joint" in report) == any(k.startswith("joint_") for k in report.get("counts", {})),
            "missing joint computation")
    if not report["offers"] and "joint" not in report:
        require(not report["programs"], "unused program")
        return {}
    for r in source:
        r["prior"] = np.asarray(r["prior"], dtype=np.uint8)
        r["after"] = np.asarray(r["after"], dtype=np.uint8)
        require(r["prior"].shape == r["after"].shape == frame.shape and 1 <= r["command"][0] <= 6,
                "invalid response domain")
    patterns = members(source, member_version)
    programs = report["programs"]
    target = frame if report.get("translation_review") else None
    require(target is not None or not any("exposure" in p for p in programs), "unaccounted exposure")
    proofs = [check_program(p, source, patterns, by_event, translated_frame=target) for p in programs]
    offers = {}
    ordered = []
    writes = {}
    used = set()
    for i, row in enumerate(report["offers"], 1):
        index = row["program"] - 1
        require(row["slot"] == i and 0 <= index < len(programs) and row["supplier"] not in offers,
                "duplicate or unknown supplier")
        used.add(index)
        checked = check_offer(row, programs[index], proofs[index], frame, menu, by_event.get(before), attempts)
        ordered.append(checked["order"])
        for x, y, old, value in checked["targets"]:
            require(writes.setdefault((tuple(row["command"]), x, y), value) == value, "incompatible targets")
        offers[row["supplier"]] = checked
    require(ordered == sorted(ordered) and len(used) == len(programs), "priority or program orphan")
    if "joint" in report:
        joint_images(report, offers, programs, proofs, source, patterns, by_event,
                     frame, menu, by_event.get(before), attempts)
    return offers


class OperationalAudit:
    """Histories are level and extent specific. Attempts follow the public reset contract."""
    def __init__(self):
        self.attempts = Counter()
        self.histories = defaultdict(list)
        self.blobs = {}
        self.roots = {}

    def reset(self, prior, current):
        if not prior or prior["state"] == "GAME_OVER" or prior["levels_completed"] != current["levels_completed"]:
            self.attempts.clear()

    def verify(self, decision, prior, event, current, continuous, check):
        from scripts.v22_commitment import audit_commitment
        frame = prior["frame"][-1]
        history = self.histories[prior["levels_completed"], len(frame), len(frame[0])]
        key = action(event["action"])
        report = decision.get("operational_domain")
        ticket = decision.get("adjacent_effect")
        if ticket is None and decision.get("isolated_probe") is not None:
            require(report is None and not supplier_inventory(decision["task_arbitration"]),
                    "isolated probe consumed operational authority")
            result = {}
        else:
            require(isinstance(report, dict), "missing V22 domain")
            result = audit_domain(report, history, frame, decision["candidates"], before=event["before_ref"],
                                  menu=prior["available_actions"], attempts=self.attempts)
            require(decision["tried_after_previous"] == self.attempts[key], "attempt history")
            audit_commitment(report, decision["task_arbitration"], ticket, decision["question_contracts"], result,
                             check.get("adjacent_effect"), event, frame, current["frame"][-1], continuous, self.roots)
        eid, before = event["event_id"], event["before_ref"]
        self.roots[eid] = ["action-object/"+eid, before, eid, self.blobs[before], event["response_blob"],
                           event["dispatch"]["decision_sha256"]]
        self.attempts[key] += 1
        if continuous:
            history.append(dict(event=event["event_id"], before=event["before_ref"], command=key,
                                prior=frame, after=current["frame"][-1], frames=current["frame"]))
        return result


def supplier_inventory(arb, report=None, *, removed=()):
    """Preserve every supported source, count one vote per complete target."""
    live = {}
    for p in arb["candidates"]:
        if p["source"] != "operational":
            require(not ({"operational_vote", "operational_probe"} & p.keys()), "borrowed operational vote")
            continue
        probe = p.get("operational_probe") or {}
        cmd = action(p["action"])
        question = digest(["operational", p["subject"]])
        key = digest(["operational", [question, cmd]])
        require(p["reason"] == "test_operational_effect" and p["ready"] is True and p["control"] is False
                and p["contrast"] is True and p["unit"] == "controlled_contrast" and p["information"] == 0
                and p["separation"] == 0 and p["unvisited"] is False
                and p["comparison_domain"] == dict(unit="controlled_contrast", target=None)
                and not ({"planning_service", "scientific_question", "control_use"} & p.keys())
                and question == p["question"] and 1 <= cmd[0] <= 6 and probe.get("supplier") == key
                and key not in live and p.get("operational_vote") == probe["target"], "unbound trial vote")
        live[key] = p
    if report is not None:
        expected = {o["supplier"]: o for o in report["offers"] if o["admitted"]}
        removed = list(removed)
        require(len(removed) == len(set(removed)) and set(removed) <= expected.keys()
                and expected.keys()-set(removed) == live.keys(), "supplier omission or reentry")
        for key, p in live.items():
            row = expected[key]
            program = report["programs"][row["program"]-1]
            subject = [program["version"], row["origin"], row["group"]]
            marker = {k: row[k] for k in ("slot", "supplier", "priority", "experiment", "target")}
            require(p["subject"] == subject and list(action(p["action"])) == row["command"]
                    and p["operational_probe"] == marker, "changed program or priority")
    return live
