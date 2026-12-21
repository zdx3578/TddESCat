"""Recover missing edits by connectivity in the signed difference of each supporting pair."""
from collections import Counter


def footprint(before, after, screen, part):
    x, y, *role = part["box"]
    source = before.unique.get(tuple(role))
    if source is None:
        return None
    dx, dy = x - source[0], y - source[1]
    edits = {(u + dx, v + dy): (old, new)
             for v, (left, right) in enumerate(zip(before.pixels, after.pixels, strict=True))
             for u, (old, new) in enumerate(zip(left, right, strict=True)) if old != new}
    seeds = {w[:2]: w[2:] for w in map(tuple, part["writes"])}
    if any(edits.get(position) != pair for position, pair in seeds.items()):
        return None
    todo, seen = set(seeds), set()
    while todo:
        u, v = todo.pop()
        seen.add((u, v))
        todo.update(p for p in ((u - 1, v), (u + 1, v), (u, v - 1), (u, v + 1)) if p in edits and p not in seen)
    if Counter(edits[p][0] for p in seen) != Counter(edits[p][1] for p in seen):
        return None
    extra = sorted((u, v, *edits[u, v]) for u, v in seen - seeds.keys())
    if any(not (0 <= v < len(screen.pixels) and 0 <= u < len(screen.pixels[v]) and screen.pixels[v][u] == old)
           for u, v, old, _ in extra):
        return None
    return extra or None


def extend(parts, history, screen):
    parents = [(i, part) for i, part in enumerate(parts, 1)
               if part["kind"] == "translation" and part["mode"] == "move"]
    if len(parents) != 1:
        return
    parent, part = parents[0]
    if not part["writes"]:
        return
    support = set(part["support"])
    sources, writes = [], None
    for event, _, before, after in history:
        if event not in support:
            continue
        patch = footprint(before, after, screen, part)
        if not patch or writes is not None and patch != writes:
            return
        sources.append(event)
        writes = patch
    occupied = {tuple(w[:2]) for p in parts for w in p["writes"]}
    if writes and sources == part["support"] and all(w[:2] not in occupied for w in writes):
        parts.append(dict(kind="companion", mode="move", parent=parent, sources=sources, writes=writes))
