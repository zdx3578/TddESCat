"""Recover round-trip writes independently from adjacent public frames."""
from itertools import pairwise

from scripts.v21_response_clocks import face, section, trace


def reversible(parts, history, screen, command):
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

    bound = None
    for first, second in pairwise(history):
        if first[1] == second[1] or command not in (first[1], second[1]):
            continue
        a, b = (first, second) if command == first[1] else (second, first)
        patch = edits(a) & reverse(edits(b))
        if not patch or not applicable(screen, patch) or not admits(a, patch) or not admits(b, reverse(patch)):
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
