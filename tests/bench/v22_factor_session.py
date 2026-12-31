"""Reopen the prefix and independently check the Julia fixed-command diagnostic.

No commands were selected here. Event ids stand in for missing confirmation
groups in this archive, so even a correct comparison is not a promotion.
"""
import gzip
import json
import sys
from collections import Counter
from hashlib import sha256
from pathlib import Path

import numpy as np

from scripts.v22_factor_trials import propose
from scripts.v22_factor_uses import Review
from scripts.v22_generated_reads import original
from scripts.v22_operational import action, digest, require


def contrast(frozen, observed, scores, counts):
    _, _, base, signed, pairs = frozen
    actual = [v for row in observed["frame"][-1] for v in row]
    images = {}
    blocked = set()
    for x, use in pairs:
        for path, row in zip(x["paths"], x["images"], strict=True):
            if path == "signed":
                continue
            writes = images.setdefault(path, {})
            for k, value in zip(x["sites"], row, strict=True):
                if writes.setdefault(k, value) != value:
                    blocked.add(path)
        for p in use["edits"]:
            if p["generated"]:
                counts["editor_distinct"] += p["generated"]["different"]
                counts["editor_matches_existing"] += p["generated"]["image"] in x["images"]
    # Same opportunity base for every role. With no offer or a conflicting
    # surface, leave the entire original commitment in force and record why.
    for path in images:
        writes = {} if path in blocked else images.get(path, {})
        baseline = [writes.get(i, v) for i, v in enumerate(signed, 1)]
        cost = sum(a != b for a, b in zip(baseline, actual, strict=True))
        counts["fixed_"+path+"_available"] += int(bool(writes))
        counts["fixed_"+path+"_conflict"] += int(path in blocked)
        counts["fixed_"+path+"_net"] += int(cost == 0)-int(scores["signed"] == 0)
        counts["fixed_"+path+"_cells"] += scores["signed"]-cost
    for arm in ("active", "removed", "proposed"):
        cost = scores[arm] if scores[arm] is not None else scores["signed"]
        counts[arm+"_preserved_exact"] += cost == 0
        counts[arm+"_preserved_errors"] += cost
        counts[arm+"_gains"] += cost == 0 < scores["signed"]
        counts[arm+"_losses"] += scores["signed"] == 0 < cost
    require(len(actual) == len(base), "changed frame extent")


def check_one(path, folder, limit):
    name = path.name.split("-")[0]
    review, groups, counts, frames = Review(), {}, Counter(), []
    history = []
    before, prefix, i, clock = None, [], 0, -1
    with gzip.open(path) as stream, gzip.open(folder/path.name) as recorded:
        raw, issued = map(json.loads, stream), map(json.loads, recorded)
        for dispatch in raw:
            if dispatch["kind"] == "window":
                require(dispatch["number"] == i, "misplaced window")
                continue
            reset = dispatch["kind"] == "reset"
            require(reset or dispatch["kind"] == "dispatch", "lost dispatch")
            i += int(not reset)
            ref = f"{name}/{i}"
            require(i == dispatch["number"] and clock < dispatch["time_ns"], "dispatch identity")
            frozen = None
            trial = None
            if not reset:
                counts["actions"] += 1
                d = dispatch["value"]
                expected, cmd = d["forecast"], d["action"]
                require(cmd == expected["command"], "changed command")
                if cmd[0] != 7 and (expected["expects_empty"] or any(k[0] == 0 for k in expected["edits"])):
                    packet = next(issued)
                    request = packet["request"]
                    order = request["search_experiment"]
                    forecast = request["adjacent_effect"]["forecast"]
                    require(packet["i"] == i and list(action(request["action"])) == cmd == order["selected"]
                            and order["reads"] == prefix and order["before"] == prefix[-1]
                            and order["anchor"] == prefix[0] and order["served"] is False
                            and digest({k: v for k, v in order.items() if k != "seal"}) == order["seal"]
                            and all(expected[k] == forecast[k] for k in ("command", "edits", "expects_empty")),
                            f"detached order {ref}")
                    frozen = review.prepare(order, np.asarray(before["frame"][-1], dtype=np.uint8), request,
                                            prefix=frames)
                    if review.published:
                        trial = propose(review, order, history, np.asarray(before["frame"][-1], dtype=np.uint8),
                                        [tuple(cmd)], {}, None, groups)
                    require(digest(request["unissued"]) == digest(trial), "wrong pre-issue experiment")
            receipt, closed = next(raw), next(raw)
            require(receipt["kind"] == "receipt" and closed["kind"] == "settlement"
                    and receipt["number"] == closed["number"] == i
                    and dispatch["time_ns"] < receipt["time_ns"] < closed["time_ns"], "detached payment")
            clock, data = closed["time_ns"], receipt["value"]
            ok = not reset and closed["value"]["continuous"]
            if not reset:
                echo = data["action_input"]
                require([echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1)] == cmd
                        and ok == (cmd[0] != 7 and not data["full_reset"]
                                   and before["state"] == data["state"] == "NOT_FINISHED"
                                   and before["levels_completed"] == data["levels_completed"]), "boundary")
            groups[ref] = ref
            counts["continuous"] += int(ok)
            if trial:
                counts["unissued"] += 1
                counts["unissued_novel"] += trial["opportunity"]
                counts["unissued_failure"] += trial["failed"]
                if ok:
                    actual = digest([v for row in data["frame"][-1] for v in row])
                    counts["unissued_exact"] += actual == trial["result"]
                    counts["unissued_removed"] += actual == trial["without"]
                    counts["unissued_initial"] += actual == trial["original"]
            if frozen is not None:
                paid = packet["payment"]
                require(paid == dict(event=ref, before=prefix[-1], selected=cmd, seal=order["seal"],
                                     boundary="continuous" if ok else "boundary"), "changed paid key")
                counts.update(review.settle(frozen, order, paid, packet["receipt"], data, groups))
                if ok:
                    scores = packet["receipt"]["surface_scores"]
                    contrast(frozen, data, scores, counts)
                    comparison = packet["receipt"]["selection"]
                    for arm in ("selected", "direct"):
                        loss = comparison[arm] if comparison else scores["signed"]
                        counts[arm+"_exact"] += loss == 0
                        counts[arm+"_errors"] += loss
                    for arm in ("signed", "unchanged", "active", "removed", "proposed"):
                        if scores[arm] is not None:
                            counts[arm+"_scored"] += 1
                            counts[arm+"_exact"] += scores[arm] == 0
                            counts[arm+"_errors"] += scores[arm]
                    for part in packet["receipt"]["checked"]:
                        for role, hit in zip(("point", "method", "computer"), part["outcome"]["verdicts"], strict=True):
                            counts[role+"_questions"] += 1
                            counts[role+"_decided"] += hit is not None
                            counts[role+"_correct"] += hit is True
            if not ok:
                review, prefix, frames = Review(), [], []
                history.clear()
            else:
                frames.append(np.asarray(before["frame"][-1], dtype=np.uint8).ravel())
                history.append(original(dict(event_id=ref, before_ref=prefix[-1]), cmd, frames[-1],
                                        [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]))
            prefix.append(ref)
            before = data
            if i == limit:
                break
        require(i == limit and next(issued, None) is None, "extra or missing dispatches")
    return counts


def main(root, folder, limit):
    paths = sorted(Path(root).glob("*.jsonl.gz"))
    catalogue = "".join(f"{p.name}:{sha256(p.read_bytes()).hexdigest()}\n" for p in paths)
    require(len(paths) == 25 and sha256(catalogue.encode()).hexdigest()
            == "eb1c2b8fba189c265847c1c156a914e65a152f6a40f7ddb061eb00d17b48f2d9", "wrong source")
    total, games = Counter(), {}
    for path in paths:
        name = path.name.split("-")[0]
        try:
            games[name] = check_one(path, Path(folder), int(limit))
        except Exception:
            print(name, file=sys.stderr)
            raise
    # Preserve the original on every opportunity missing a role. Include
    # every observed port, even if it exists in only one of the games.
    ports = sorted({key.removesuffix("_net") for r in games.values() for key in r
                    if key.startswith("fixed_") and key.endswith("_net")})
    for row in games.values():
        for port in ports:
            row[port+"_exact"] = row["signed_exact"]+row[port+"_net"]
            row[port+"_errors"] = row["signed_errors"]-row[port+"_cells"]
        total.update(row)
    arms = ["signed", "unchanged", *ports]

    def score(net):
        known = [a for a in arms if not a.startswith("fixed_") or net[a+"_available"]]
        return max(known, key=lambda arm: (net[arm+"_exact"], -net[arm+"_errors"]))

    # Include the baseline selected WITHOUT looking at the held-out game.
    comparison = {}
    for name, row in games.items():
        net = total.copy()
        net.subtract(row)
        best = score(net)
        comparison[name] = dict(arm=best, frames=row["active_preserved_exact"]-row[best+"_exact"],
                                cells=row[best+"_errors"]-row["active_preserved_errors"],
                                selected_net=row["selected_exact"]-row[best+"_exact"],
                                selected_cells=row[best+"_errors"]-row["selected_errors"])
    def robustness(values):
        return dict(net=sum(values), without_largest=sum(values)-max(values),
                    wins=sum(n > 0 for n in values), losses=sum(n < 0 for n in values))

    deltas = dict(fixed=robustness([v["selected_net"] for v in comparison.values()]),
                  direct=robustness([r["selected_exact"]-r["direct_exact"] for r in games.values()]))
    print(json.dumps(dict(total=total, games=games, control=False, confirmation_groups=False, deltas=deltas,
                          strongest_fixed=score(total), held_out=comparison), sort_keys=True))


if __name__ == "__main__":
    main(*sys.argv[1:])
