"""Independently enumerate small decoder keys over the ordered operand."""

from itertools import combinations


def _minimal_covers(width, clauses):
    # Enumerate by size and retained position, including the empty subset.
    # A hitting set is minimal iff every selected position has a private clause.
    for size in range(width + 1):
        for positions in combinations(range(1, width + 1), size):
            chosen = set(positions)
            hits = [chosen & clause for clause in clauses]
            if all(hits) and all({p} in hits for p in positions):
                yield positions


def _measure(ordered, columns, residual):
    first = {}
    for index, row in enumerate(ordered, 1):
        key = tuple(row[c] for c in columns)
        prior = first.setdefault(key, index)
        if prior != index and any(ordered[prior - 1][c] != row[c] for c in residual):
            return dict(columns=columns, collision=[prior, index], entries=None)
    return dict(columns=columns, collision=None, entries=len(first))


def choose_decoder(ordered, retained, residual, determinant, decoder):
    """Keep the seed on ties and distinguish an unsearched family from exhaustion."""
    winner = list(determinant)
    seed = _measure(ordered, winner, residual)
    if seed["collision"] is not None:
        raise ValueError("The seed decoder merges unequal residuals")
    baseline = dict(columns=winner.copy(), entries=seed["entries"],
                    cells=seed["entries"] * (len(winner) + len(residual) + 1))
    best = baseline["cells"]
    limited = len(retained) > 6 or len(ordered) * (1 << len(retained)) > 32768
    trials = []
    if not limited:
        clauses = [set(row["columns"]) for row in decoder["requirements"]]
        tested = {tuple(i for i, c in enumerate(retained, 1) if c in winner)}
        while True:
            pending = (s for s in _minimal_covers(len(retained), clauses) if s not in tested)
            positions = next(pending, None)
            if positions is None:
                break
            tested.add(positions)
            columns = [retained[p - 1] for p in positions]
            trial = _measure(ordered, columns, residual)
            trials.append(trial)
            if trial["collision"] is not None:
                left, right = (ordered[i - 1] for i in trial["collision"])
                clauses.append({i for i, c in enumerate(retained, 1) if left[c] != right[c]})
                continue
            cells = trial["entries"] * (len(columns) + len(residual) + 1)
            if cells < best:
                winner, best = columns, cells
    order = list(retained) if winner == baseline["columns"] else winner + [c for c in retained if c not in winner]
    return winner, dict(status="work_limit" if limited else "complete", order=order, seed=baseline, trials=trials)
