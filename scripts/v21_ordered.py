"""Independently reconstruct a frozen ordered forecast and check its public images."""
import numpy as np

from scripts.v21_common_actions import require


ISSUED = {"shared", "repeat", "direct", "bound", "separated", "process", "registered", "induced_hold"}
UNRESOLVED = {"isolated", "no_source", "unknown_net", "conflict", "uncertain",
              "transient_conflict", "timing_conflict", "ambiguous", "incomplete_view"}


def net_edits(prior, after):
    ys, xs = np.nonzero(prior != after)
    return {(int(x), int(y), int(prior[y, x]), int(after[y, x])) for x, y in zip(xs, ys, strict=True)}


def check_order(order, prior, net, hold, available, command, history=None):
    """Consume no reply here. Net commitments have phase zero stripped."""
    require(order["version"] == 1, "unsupported ordered forecast")
    windows, count = order["windows"], order["count"]
    status = order["status"]
    require(isinstance(windows, list) and (count is None or type(count) is int and count > 0),
            "bad number of phases")
    unknown = "duration_and_content" if count is None else "content" if not windows else "none"
    require(order["unknown"] == unknown and status in (ISSUED if windows else UNRESOLVED),
            "inconsistent phase scope")
    sources = order["sources"]
    if status == "induced_hold":
        require(len(sources) == 3 and hold and not net and not any(windows), "invalid induced hold")
    rejected = order["counterexamples"]
    if status == "process":
        require(len(sources) >= 2, "missing process witnesses")
    for labels in (sources, rejected):
        require(isinstance(labels, list) and len(set(labels)) == len(labels)
                and set(labels) <= available, "unbound phase source")
    require((status == "isolated") == (command[0] == 7) and
            (status in ("isolated", "no_source")) == (not sources) and
            (status == "ambiguous") == bool(rejected), "invalid phase evidence")
    if history is not None:
        require(set(sources + rejected) <= history.keys(), "missing phase witness")
        for key in sources + rejected:
            cmd, start, frames = history[key]
            require(start.shape == prior.shape and 1 <= cmd[0] <= 6 and frames, "ineligible source")
            if status == "repeat":
                require(tuple(cmd) == tuple(command) and np.array_equal(start, prior) and count == len(frames)
                        and all(np.array_equal(f, prior) for f in frames), "unwitnessed hold")
        if windows:
            cmd, _, frames = history[sources[0]]
            require(count == len(frames) and (status == "shared" or cmd[0] == command[0]),
                    "unwitnessed length or command")
            if status == "shared":
                require(count == 1 and set(sources) == history.keys()
                        and all(len(item[2]) == 1 for item in history.values()), "unsupported common duration")
    if not windows:
        return []
    require(len(windows) == count and (status not in ("shared", "direct") or count == 1), "missing phase")
    require(net or hold or any(windows) or status in ("repeat", "process"), "silent forecast credited as a hold")
    image = prior.copy()
    height, width = image.shape
    predicted = []
    for changes in windows:
        positions = set()
        for x, y, a, b in changes:
            require(all(type(v) is int for v in (x, y, a, b)) and 0 <= x < width and 0 <= y < height
                    and 0 <= b <= 255 and (x, y) not in positions and image[y, x] == a and a != b,
                    "unbound or repeated phase edit")
            positions.add((x, y))
            image[y, x] = b
        predicted.append(image.copy())
    require(net_edits(prior, image) == net, "ordered result contradicts net commitment")
    if status == "process" and history is not None:
        for key in sources:
            cmd, start, frames = history[key]
            require(tuple(cmd) == tuple(command) and np.array_equal(start, prior)
                    and count == len(frames) and all(np.array_equal(x, y)
                    for x, y in zip(predicted, frames, strict=True)), "unwitnessed process")
    return predicted


def recoveries(prior, frames):
    """First return time per site, including returns followed by another departure."""
    result = set()
    away = np.zeros(prior.shape, dtype=bool)
    done = away.copy()
    for index, image in enumerate(frames, 1):
        home = image == prior
        back = away & home & ~done
        if back.any():
            ys, xs = np.nonzero(back)
            result.update((int(x), int(y), index) for x, y in zip(xs, ys, strict=True))
            done |= back
        away |= ~home
    return result


def settle_order(order, prior, predicted, frames, continuous):
    n = len(frames)
    require(n > 0, "empty reply")
    if not continuous:
        return dict(status="boundary", actual=n)
    require(all(f.shape == prior.shape for f in frames), "bad aligned image")
    count = order["count"]
    truth = recoveries(prior, frames)
    missing = None if count is None else max(0, n-count)
    extra = None if count is None else max(0, count-n)
    result = dict(actual=n, expected=count, missing=missing, extra=extra, returns=len(truth))
    if not predicted:
        return dict(result, status="unknown")
    require(len(predicted) == count, "truncated prediction")
    first = witness = None
    matches = transitions = 0
    previous = prior
    for k, (a, b) in enumerate(zip(predicted, frames), 1):
        matches += int(np.array_equal(a, b))
        transitions += int(set(map(tuple, order["windows"][k-1])) == net_edits(previous, b))
        previous = b
        if first is None and not np.array_equal(a, b):
            first = k
            x, y = map(int, np.argwhere(a.T != b.T)[0])
            witness = [x, y, int(a[y, x]), int(b[y, x])]
    if first is None and n != count:
        first = min(n, count)+1
    proposed = recoveries(prior, predicted)
    return dict(result, status="scored", exact=first is None, matched=matches, transitions=transitions,
                first_error=first, site=witness, endpoint=bool(np.array_equal(frames[-1], predicted[-1])),
                returned=len(truth & proposed), missed_returns=len(truth - proposed),
                false_returns=len(proposed - truth))
