"""Check body contacts using only pre-action components and settled displacements."""
from collections import defaultdict

from scripts.v20_target_audit import require


def separators(columns, outcomes, limit=4096):
    """A binary outcome needs every opposite pair separated. Rebuild the work counters."""
    pending = [()]
    visited = {()}
    minimal = []
    checked = scans = 0
    first = []
    status = "complete"

    def solved(key):
        return any(set(s).issubset(key) for s in minimal)

    for key in pending:
        if solved(key):
            continue
        checked += 1
        blocks = defaultdict(list)
        for i in range(len(outcomes)):
            blocks[tuple(columns[j][i] for j in key)].append(i)
        best = None
        for block in blocks.values():
            if len({outcomes[i] for i in block}) < 2:
                continue
            for u, i in enumerate(block):
                for k in block[:u]:
                    if outcomes[k] == outcomes[i]:
                        continue
                    scans += 1
                    split = tuple(j for j, c in enumerate(columns) if c[k] != c[i])
                    if best is None or len(split) < len(best[0]):
                        best = split, k+1, i+1
                    if len(split) <= 1:
                        break
                if best and len(best[0]) <= 1:
                    break
            if best and len(best[0]) <= 1:
                break
        if best is None:
            minimal.append(key)
            continue
        split, a, b = best
        if not key:
            first = [a, b]
        if not split:
            status = "inseparable"
            break
        for j in split:
            extension = tuple(sorted((*key, j)))
            if extension in visited or solved(extension):
                continue
            if len(visited) >= limit:
                status = "limited"
                break
            visited.add(extension)
            pending.append(extension)
        if status == "limited":
            break
    found = [[k+1 for k in keys] for keys in sorted(minimal)] if status == "complete" else []
    return dict(status=status, first_conflict=first, checked=checked, pairs_scanned=scans, minimal=found)


def decide(past, target, sizes, moved, *, require_all=True):
    groups = defaultdict(list)
    columns = list(zip(*past, target, strict=True))
    for i, column in enumerate(columns, 1):
        groups[column].append(i)
    missing = []
    start = 0
    for index, size in enumerate(sizes, 1):
        if not any(col[-1] in col[:-1] for col in columns[start:start+size]):
            missing.append(index)
        start += size
    require(start == len(columns), "Body footprint was split or duplicated")
    aliases = list(groups.values())
    search = separators([col[:-1] for col in groups], moved)
    readings, answers = [], set()
    for solution in search["minimal"]:
        positions = [aliases[k-1][0] for k in solution]
        matches = [i+1 for i, row in enumerate(past) if all(row[k-1] == target[k-1] for k in positions)]
        labels = {moved[i-1] for i in matches}
        require(len(labels) <= 1, "Ambiguous projection was promoted")
        answers.update(labels)
        readings.append(dict(positions=positions, matches=matches))
    suggestion = "move" if answers == {True} else "hold" if answers == {False} else None
    result = dict(aliases=aliases, unbound=missing, search=search, readings=readings,
                  mode="unknown" if missing or not suggestion else suggestion)
    if require_all:
        unmatched = [i for i, r in enumerate(readings, 1) if not r["matches"]]
        reason = (search["status"] if search["status"] != "complete" else
                  "unbound_body" if missing else "unbound_projection" if unmatched else
                  "disagreement" if len(answers) > 1 else "no_evidence" if not suggestion else "unanimous")
        result.update(suggestion=suggestion, unmatched=unmatched, reason=reason,
                      mode=suggestion if reason == "unanimous" else "unknown")
    return result


def anchor(screen, boxes):
    if any(b[2:] not in screen.unique for b in boxes):
        return None
    deltas = {(screen.unique[b[2:]][0]-b[0], screen.unique[b[2:]][1]-b[1]) for b in boxes}
    return deltas.pop() if len(deltas) == 1 else None


def apply(parts, history, screen, command, *, require_all=True):
    moving = [i for i, p in enumerate(parts, 1) if p["kind"] == "translation"]
    if not 1 <= command[0] <= 5 or len(moving) < 2:
        return None
    group = [parts[i-1] for i in moving]
    boxes = [p["box"] for p in group]
    shifts = {p["shift"] for p in group}
    sizes = [w*h for _, _, w, h, _ in boxes]
    sites = [p for b in boxes for p in screen.cells(b)]
    xs, ys = zip(*sites)
    if len(shifts) != 1 or (max(xs)-min(xs)+1)*(max(ys)-min(ys)+1) != sum(sizes):
        return None

    def contact(old, dx, dy):
        board = old.pixels
        if any(not 0 <= x+dx < len(board[0]) or not 0 <= y+dy < len(board) for x, y in sites):
            return None
        return [board[y+dy][x+dx] for x, y in sites]

    records, laws = [], {}
    for ref, action, old, new in history:
        if not 1 <= action[0] <= 5:
            continue
        prior, after = anchor(old, boxes), anchor(new, boxes)
        if prior is None or after is None:
            return None
        vector = after[0]-prior[0], after[1]-prior[1]
        moved = vector != (0, 0)
        if moved and laws.setdefault(action, vector) != vector:
            return None
        records.append((ref, old, prior, action, moved))
    if len(set(laws.values())) < 2 or laws.get(command) != shifts.pop():
        return None
    current = contact(screen, *laws[command])
    if current is None:
        return None
    examples, sources, modes = [], [], []
    for ref, old, (x, y), action, moved in records:
        if action not in laws:
            continue
        dx, dy = laws[action]
        sample = contact(old, dx+x, dy+y)
        if sample is None:
            return None
        examples.append(sample)
        modes.append(moved)
        sources.append(dict(event_id=ref, delta=(dx, dy), moved=moved))
    decision = decide(examples, current, sizes, modes, require_all=require_all)
    mode = decision["mode"]
    baseline = [p["mode"] for p in group]
    if (mode == "move" and set(baseline) != {"move"} or
            mode == "hold" and any(m and a == current for a, m in zip(examples, modes, strict=True))):
        mode = "unknown"
    if mode != "move":
        for part in group:
            part.update(mode=mode, underlay=None, writes=[])
    return dict(moving=moving, sources=sources, baseline=baseline, decision=decision, mode=mode)
