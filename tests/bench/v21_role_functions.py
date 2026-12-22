"""Independent spatial-kernel reference from confirmed clicks, without complex spectra."""
from pathlib import Path
import tomllib

import numpy as np


CONFIG = tomllib.loads((Path(__file__).parents[2] / "config/v21_role_vectors.toml").read_text())["functions"]


def weights(points, inputs, period, bands):
    ratio = (points[:, None, :] - inputs[None, :, :]) / period
    result = np.ones(ratio.shape[:2])
    for axis, width in enumerate(bands):
        if width == 1:
            continue
        r = ratio[:, :, axis]
        result *= np.square(np.sinc(width * r) / np.sinc(r))
    return result


def reference(cases, period, points):
    known = [(point, int(yes)) for point, yes in cases if yes is not None]
    if len({tuple(p) for p, _ in known}) < 2 or len({v for _, v in known}) < 2:
        return None
    inputs = np.array([p for p, _ in known])
    values = np.array([v for _, v in known])
    error = CONFIG["tolerance"] * len(cases)
    losses = {}
    models = []
    for axis in (None, 0, 1):
        found = []
        for width in CONFIG["bandwidths"]:
            bands = (width if axis != 1 else 1, width if axis != 0 else 1)
            if any(2 * b - 1 > n for n, b in zip(period, bands, strict=True)):
                continue
            matrix = weights(inputs, inputs, period, bands)
            np.fill_diagonal(matrix, 0)
            support = matrix.sum(axis=1)
            if (support <= error * 3).any():
                losses[bands] = None
                continue
            losses[bands] = float(np.mean((matrix @ values / support - values)**2))
            found.append(bands)
        best = min(losses[b] for b in found)
        models.append([b for b in found if losses[b] <= best + CONFIG["tolerance"] * len(known)])
    selected = {b for model in models for b in model}
    if len(selected) == 1 or not points:
        return losses, models, None
    estimates = {}
    targets = np.array(points)
    for b in selected:
        matrix = weights(targets, inputs, period, b)
        support = matrix.sum(axis=1)
        if (support <= error).any():
            return losses, models, None
        radius = 2 * error / (support - error)
        means = (matrix @ values) / support
        estimates[b] = (np.maximum(means - radius, 0), np.minimum(means + radius, 1))
    low = np.array([np.minimum.reduce([estimates[b][0] for b in m]) for m in models])
    high = np.array([np.maximum.reduce([estimates[b][1] for b in m]) for m in models])
    gap = np.maximum(0, low.max(axis=0) - high.min(axis=0))
    max_gap = high.max(axis=0) - low.min(axis=0)
    top = int(gap.argmax())
    runner = np.delete(max_gap, top).max(initial=0)
    if gap[top] <= runner + CONFIG["tolerance"]:
        return losses, models, None
    return losses, models, dict(point=points[top], lower=gap[top], upper=max_gap[top], runner=runner)


def validate_fit(trained, proposal, cases, period, targets):
    answer = reference(cases, period, targets)
    if answer is None:
        raise ValueError("Insufficient confirmed position diversity")
    scores, models, winner = answer
    labels = ("joint", "horizontal", "vertical")
    expected = {tuple(r["width"]): r["loss"] for r in trained["losses"]}
    if (scores.keys() != expected.keys() or len(scores) != len(trained["losses"])
            or [m["family"] for m in trained["models"]] != list(labels)):
        raise ValueError("Missing or repeated bandwidth")
    for bands, value in scores.items():
        if value is None:
            if expected[bands] is not None:
                raise ValueError("Unobservable fold claimed")
        elif expected[bands] is None or abs(value - expected[bands]) > 1e-11:
            raise ValueError("Changed source-held error")
    for record, choices in zip(trained["models"], models, strict=True):
        if ([tuple(w) for w in record["choices"]] != choices
                or abs(record["best"] - min(scores[w] for w in choices)) > 1e-11):
            raise ValueError("Changed bandwidth choice")
    if (proposal is None) != (winner is None):
        raise ValueError("Lost or invented a distinct click")
    if proposal is not None:
        if (proposal["permission"] != "proposal" or tuple(proposal["point"]) != tuple(winner["point"])
                or any(abs(proposal[k] - winner[k]) > 1e-9 for k in ("lower", "upper", "runner"))):
            raise ValueError("Misranked position or changed permission")
    return winner
