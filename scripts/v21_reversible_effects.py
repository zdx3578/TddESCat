"""Recover round-trip writes independently from adjacent public frames."""
from itertools import pairwise

from scripts import v21_response_composites as masks
from scripts.v21_response_clocks import face, section, trace


def reversible(parts, history, screen, command, *, selectors=False):
    if len(history) < 2 or any(p["kind"] not in ("strip", "clock") for p in parts):
        return
    covered = {face(p["box"], p["edge"]) for p in parts}
    changes = {}

    def edits(row):
        event, _, old, new = row
        if event not in changes:
            changes[event] = {(x, y, v, new.pixels[y][x]) for y, line in enumerate(old.pixels)
                              for x, v in enumerate(line) if v != new.pixels[y][x]}
        return changes[event]

    def admits(row, expected):
        delta = edits(row)
        if not expected <= delta:
            return False
        rest = delta - expected
        if not rest:
            return True
        _, _, old, new = row
        candidates = [key for key, (n, ink) in trace(old, new).items()
                      if set(old.paint(section(old.faces[key], key[0], n), ink)) == rest]
        return len(candidates) == 1 and candidates[0] in covered

    def reverse(writes):
        return {(x, y, post, pre) for x, y, pre, post in writes}

    def applicable(image, writes):
        return all(image.pixels[y][x] == ink for x, y, ink, _ in writes)

    def unconditioned():
        bound = None
        for first, second in pairwise(history):
            if first[1] == second[1] or command not in (first[1], second[1]):
                continue
            a, b = (first, second) if command == first[1] else (second, first)
            patch = edits(a) & reverse(edits(b))
            if not patch:
                continue
            if not applicable(screen, patch) or not admits(a, patch) or not admits(b, reverse(patch)):
                continue
            if bound:
                if patch != bound[0]:
                    return
                continue
            if any(u <= x < u+w and v <= y < v+h for u, v, w, h, _ in (p["box"] for p in parts)
                   for x, y, _, _ in patch):
                continue
            bound = patch, b[1], a[0], b[0]
        if not bound:
            return
        body, opposite, source, undo = bound
        answers = {command: body, opposite: reverse(body)}
        sites = {w[:2] for w in body}
        scope = []
        for row in history:
            if row[1] not in answers:
                continue
            if applicable(row[2], answers[row[1]]):
                if not admits(row, answers[row[1]]):
                    return
            elif sites.isdisjoint(w[:2] for w in edits(row)) and not admits(row, set()):
                return
            scope.append(row[0])
        parts.append(dict(kind="reversible", mode="replace", writes=sorted(body), opposite=opposite,
                          source=source, undo=undo))
        return scope

    result = unconditioned()
    if result or not selectors or len(history) < 5:
        return result
    opposites = set()
    for a, b in pairwise(history):
        if a[1] == b[1] or command not in (a[1], b[1]):
            continue
        match = edits(a) & reverse(edits(b))
        if match and admits(a, match) and admits(b, reverse(match)):
            opposites.add(b[1] if a[1] == command else a[1])
    choices = []
    for other in opposites:
        for cue in _returns(history, {other, command}):
            plan = _selected_patch(history, screen, command, other, cue, edits, admits, reverse, applicable)
            if plan and not any(x <= i < x+w and y <= j < y+h for x, y, w, h, _ in (p["box"] for p in parts)
                                for i, j, _, _ in plan["writes"]):
                choices.append(plan)
    if len(choices) == 1:
        parts.append(choices[0])
        return [r[0] for r in history]


def _returns(history, excluded):
    """Group exact translations by the moving shape, not by the action being tested."""
    moves = {}
    used = set()
    for event, command, before, after in history:
        if command in excluded:
            continue
        for background, poses, target, (dx, dy) in masks.infer(before, after):
            key = background, target
            if poses[0] != target or key in used:
                continue
            if (key, -dx, -dy) in moves:
                used.add(key)
                yield background, poses, moves[key, -dx, -dy], event
            moves.setdefault((key, dx, dy), event)


def _selected_patch(history, screen, command, opposite, cue, edits, admits, reverse, applicable):
    background, poses, outbound, back = cue
    current = masks.locate(screen, background, poses)
    if not current or current[1] != poses[0]:
        return
    origin, pose = current
    shape = {(x, y) for x, y, _ in pose}
    right, bottom = map(max, zip(*shape))

    def inside(row, point):
        u, v = point
        return {(x, y, a, b) for x, y, a, b in edits(row)
                if 0 <= x-u <= right and 0 <= y-v <= bottom and (x-u, y-v) not in shape}

    groups = {}
    examples = []
    actual = []
    for order, row in enumerate(history):
        event, action, before, after = row
        if action not in (command, opposite):
            if inside(row, origin):
                return
            continue
        site = masks.locate(before, background, poses)
        if not site or site[1] != pose or site != masks.locate(after, background, poses):
            return
        changes = inside(row, site[0])
        if not changes or not admits(row, changes):
            return
        if action == command and site[0] == origin:
            x, y = origin
            if all(before.pixels[j][x:x+right+1] == screen.pixels[j][x:x+right+1] for j in range(y, y+bottom+1)):
                actual.append(changes)
        groups.setdefault(site[0], []).append((order, event, action, changes))
    if len(groups) < 2 or origin not in groups:
        return
    for group in groups.values():
        for (_, a, first, left), (i, b, second, right_changes) in pairwise(group):
            if first != second:
                if reverse(left) != right_changes:
                    return
                examples.append((i, a, b) if command == first else (i, b, a))
    _, writer, action, changes = groups[origin][-1]
    if not examples or action != opposite or not applicable(screen, reverse(changes)):
        return
    if any(observed != reverse(changes) for observed in actual):
        return
    _, source, undo = min(examples)
    binding = dict(origin=origin, pose=pose, background=background, outbound=outbound, back=back, writer=writer)
    return dict(kind="reversible", mode="replace", writes=sorted(reverse(changes)), opposite=opposite,
                source=source, undo=undo, binding=binding)
