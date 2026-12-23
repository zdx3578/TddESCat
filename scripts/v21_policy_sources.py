"""Reconstruct the confirmation graph from original policy receipts."""
from collections import defaultdict
from functools import cache
import json

from scripts.v21_order_knowledge import _confirmation


def _check(value, reason):
    if not value:
        raise ValueError("Policy evidence: " + reason)


def _components(rows, roots):
    # Bipartite traversal independent of the producer's union/find.
    groups = defaultdict(list)
    for i, row in enumerate(rows, 1):
        for ref in row["reads"]:
            if (origin := roots[ref]) is not None:
                groups[origin].append(i)
    components = [None] * len(rows)
    for first in range(1, len(rows) + 1):
        if components[first-1]:
            continue
        pending = [first]
        while pending:
            i = pending.pop()
            if components[i-1]:
                continue
            components[i-1] = first
            for ref in rows[i-1]["reads"]:
                pending.extend(groups.pop(roots[ref], ()))
    return components


def _split(rows, components):
    by_sign = [[i for i, row in enumerate(rows, 1) if row["positive"] is sign] for sign in (True, False)]
    pos, neg = [{components[i-1] for i in part} for part in by_sign]
    if min(len(pos), len(neg)) < 2:
        return [], []
    # Prefer the latest two admissible examples, without trying their features.
    for i in reversed(by_sign[0]):
        a = components[i-1]
        if len(neg) == 2 and a in neg:
            continue
        for j in reversed(by_sign[1]):
            b = components[j-1]
            if a == b or (len(pos) == 2 and b in pos):
                continue
            train, held = [], [i, j]
            for k, c in enumerate(components, 1):
                if k not in (i, j):
                    (held if c in (a, b) else train).append(k)
            return train, held
    return [], []


def _check_paths(rows, event):
    # Decode the public actions of the arms independently of feature synthesis.
    actions = {tuple(row["steps"]): tuple(event(ref)["action"]["id"] for ref in row["steps"]) for row in rows}
    if any(row["at"] == len(row["steps"]) for row in rows):
        seen = defaultdict(list)
        for row in rows:
            seen[tuple(row["steps"])].append((row["at"], row["positive"]))
        width = min(at for path in seen.values() for at, _ in path if at > 0)
        unit = next(iter(actions.values()))[:width]
        for refs, boundaries in seen.items():
            size = len(refs)
            _check(size >= width*2 and size % width == 0 and actions[refs] == unit * (size//width)
                   and sorted(boundaries) == [(i, i < size) for i in range(0, size+1, width)],
                   "changed repeat evidence or stop condition")
    else:
        _check(len({row["at"] for row in rows}) == 1, "mixed branch boundaries")
        for sign in (True, False):
            _check(len({actions[tuple(row["steps"])] for row in rows if row["positive"] is sign}) == 1,
                   "branch labels disagree with source commands")


def check_partition(public, sequence, cutoff, part, *, training=None):
    snapshot = part["snapshot"]
    _check(type(part["version"]) is int and part["version"] == 1 and snapshot in sequence
           and sequence[snapshot] <= sequence[cutoff], "snapshot escapes the original cutoff")

    @cache
    def event(ref):
        _check(type(ref) is str and ref in sequence and sequence[ref] <= sequence[snapshot],
               "source outside the frozen trajectory")
        original = json.loads((public / "events" / (ref+".json")).read_bytes())
        _check(original["event_id"] == ref and original["completion"] == "confirmed", "not a real receipt")
        return original

    @cache
    def group(ref):
        return _confirmation(public, event(ref))

    roots = {}
    rows = part["rows"]
    _check(rows and all(type(row["positive"]) is bool for row in rows)
           and {row["positive"] for row in rows} == {False, True}
           and [row["positive"] for row in rows] == sorted((row["positive"] for row in rows), reverse=True),
           "noncanonical or empty labels")
    for row in rows:
        at, steps, reads = row["at"], row["steps"], row["reads"]
        _check(type(at) is int and steps and 0 <= at <= len(steps) and sorted(set(reads)) == reads,
               "invalid source path")
        current = set(reads)
        for ref in reads:
            root = group(ref)
            if root is not None and (root not in sequence or sequence[root] > sequence[ref] or group(root) != root):
                root = None
            roots[ref] = root
        before = event(steps[0])["before_ref"]
        _check(row["event"] == (steps[at-1] if at else before), "moved observation")
        # Rebuild all intervening receipts, even those omitted by compression.
        path, cursor = [], steps[-1]
        while cursor != before:
            _check(cursor in current, "unreported intervening evidence")
            path.append(cursor)
            previous = event(cursor)["before_ref"]
            _check(previous in sequence and sequence[previous] < sequence[cursor], "broken continuation")
            cursor = previous
        members = set(steps)
        _check([ref for ref in reversed(path) if ref in members] == steps, "changed action path")
        used = {*path, before}
        pairs = set(zip(steps, steps[1:]))
        for edge in row["edges"]:
            _check((edge["from"], edge["to"]) in pairs and edge["reads"] == sorted(set(edge["reads"]))
                   and edge["reads"], "unrelated edge inputs")
            used.update(edge["reads"])
        for control in row["controls"]:
            _check(control not in path, "repeated control")
            used.update((control, event(control)["before_ref"]))
        for result in row["outcomes"]:
            _check(result in current and sequence[result] > sequence[steps[-1]], "unrelated outcome")
            used.add(result)
        _check(used == current, "unexplained or missing read")
    _check_paths(rows, event)
    _check(roots == part["roots"], "changed confirmation ancestry")
    missing = sorted(ref for ref, origin in roots.items() if origin is None)
    components = _components(rows, roots)
    train, held = ([], []) if missing else _split(rows, components)
    status = "missing_sources" if missing else "separate" if held else "insufficient_groups"
    _check(part["status"] == status and part["missing"] == missing, "changed admission")
    for name, expected in (("components", components), ("training", train), ("held", held)):
        _check(all(type(n) is int for n in part[name]) and part[name] == expected, "changed " + name)
    if training is not None:
        _check(status == "separate" and (set(roots) | set(roots.values())) <= set(training),
               "omitted a label or confirmation dependency")
    return [rows[i-1] for i in train], [rows[i-1] for i in held]


def check_policy_source_result(public, sequence, cutoff, body, *, rejected=None, training=None):
    """Check a refusal before synthesis, or a no-solver shape condition."""
    part = body["partition"]
    train, held = check_partition(public, sequence, cutoff, part, training=training)
    if not held:
        _check(rejected == part["status"] and "guard" not in body, "unsupported publication")
        return
    from scripts.check_v13_process import public_response
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v14_program_process import components

    @cache
    def shapes(ref):
        raw = json.loads((public / "events" / (ref+".json")).read_bytes())
        frame = public_response(public, raw)["frame"][-1]
        result = set()
        for cells in components(frame)[1].values():
            if len(cells)*4 > len(frame)*len(frame[0]):
                continue
            x0, y0 = min(x for x, y in cells), min(y for x, y in cells)
            result.add(semantic_digest(sorted((x-x0, y-y0, frame[y][x]) for x, y in cells)))
        return result

    a, b = [[shapes(r["event"]) for r in train if r["positive"] is sign] for sign in (True, False)]
    positive = set.intersection(*a) - set.union(*b)
    negative = set.intersection(*b) - set.union(*a)
    if not (positive or negative):
        _check(rejected == "no_separator" and "guard" not in body, "no common shape")
        return
    guard = body["guard"] if rejected else body
    feature, present = min(positive or negative), bool(positive)
    _check(guard["feature"] == feature and guard["present"] is present, "changed shape condition")
    passed = all(((feature in shapes(row["event"])) == present) == row["positive"] for row in held)
    _check(rejected == (None if passed else "held_out_failed"), "shape validation changed")

def check_policy_branch(public, sequence, ref, layout, choice, definition):
    """Resolve the actual branch and any input ports from earlier paid checks."""
    from scripts.check_v13_process import public_response
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v14_construction_process import policy_atom_reader
    from tests.bench.v14_policy_evidence import guard_value, logic

    part = layout.get("determinacy", layout)["partition"]
    origins = set(part["roots"].values())

    def independent(event_ref):
        _check(event_ref in sequence and sequence[event_ref] <= sequence[ref], "future branch input")
        raw = json.loads((public / "events" / (event_ref+".json")).read_bytes())
        _check(raw["event_id"] == event_ref and raw["completion"] == "confirmed", "unconfirmed branch")
        root = _confirmation(public, raw)
        _check(root in sequence and sequence[root] <= sequence[event_ref] and root not in origins
               and event_ref not in part["roots"], "branch shares a confirmation ancestor")
        ancestor = json.loads((public / "events" / (root+".json")).read_bytes())
        _check(ancestor["event_id"] == root and _confirmation(public, ancestor) == root, "unknown branch origin")
        return raw, root

    source = choice["source"]
    current, root = independent(ref)
    _check(source["event"] == ref and source["root"] == root, "changed branch receipt")
    support, writer = source["support"], source["writer"]
    _check(isinstance(support, list) and bool(support) == (writer is not None), "unbound output ports")
    if writer is not None:
        row, _ = independent(writer)
        check = json.loads((public / "checks" / (row["command_ref"]+".json")).read_bytes())
        feedback = check["relation_policy_feedback"]
        hashes = [None if s is None else semantic_digest(s) for s in support]
        _check(feedback["definition"] == definition and feedback["event"] == writer
               and feedback["claim_scope"]["outputs"] == hashes, "changed role binding")
    packet = public_response(public, current)
    if "determinacy" in layout:
        from tests.bench.v14_policy_evidence import policy_history_in_scope, previous_command

        _check(policy_history_in_scope(layout["determinacy"], previous_command(packet)), "unknown command")
        value = policy_atom_reader(public, {ref: current}, source)
        truth = logic(layout["guard"], {name: value(atom) for name, atom in layout["atoms"].items()})
    else:
        truth = guard_value(layout, packet, None, consumed=True)
    _check(type(truth) is bool and choice["outcome"] is truth, "unreadable or refuted branch")
    return truth
