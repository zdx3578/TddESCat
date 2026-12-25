"""Recompute paired changes and public coverage, without Julia's outcome or index."""
import argparse
from collections import Counter
import gzip
from hashlib import sha256
from itertools import zip_longest
import json
from pathlib import Path

import numpy as np


def require(value, detail):
    if not value:
        raise ValueError(detail)


def rows(path):
    with gzip.open(path, "rt") as stream:
        for line in stream:
            yield json.loads(line)


def edits(first, last):
    ys, xs = np.nonzero(first != last)
    return set(zip(xs.tolist(), ys.tolist(), first[ys, xs].tolist(), last[ys, xs].tolist()))


def grade(claims, expected_empty, initial, actual):
    writes = {tuple(row[1:]) for row in claims if row[0] == 0}
    require(len({row[:2] for row in writes}) == sum(row[0] == 0 for row in claims), "repeat writes")
    require(all(initial[y, x] == before != after for x, y, before, after in writes), "stale write")
    correct = actual & writes
    covered = bool(writes or expected_empty)
    return dict(changed=len(actual), predicted=len(writes), hits=len(correct),
                missed=len(actual - writes), wrong=len(writes - actual), covered=covered,
                exact=covered and writes == actual), correct


def check_motion(claim, history, frame, command):
    rule = claim["rule"]
    require(command == rule["command"], "unissued motion")
    sites, members = rule["sites"], rule["members"]
    require(len(sites) == len(members) and len(set(map(tuple, sites))) == len(sites), "site collision")
    coordinates = {tuple(p) for group in members for p in group}
    require(len(coordinates) == sum(map(len, members)), "member collision")
    sources = [history[i] for i in rule["sources"]]
    require(all(action == command for action, _, _ in sources), "borrowed command")
    require(len(sources) >= 2, "single transition")
    residual = max(sum(item[:2] not in coordinates for item in edits(before, after))
                   for _, before, after in sources)
    require(claim["outside"] == residual, "unwitnessed residual extent")
    seen = None if rule["condition"] is None else any(
        all(frame[y, x] == before[y, x] for x, y in sites) for _, before, _ in sources
    )
    require(claim["seen_input"] == seen, "unwitnessed conditional input")
    domains, ranges = set(), set()
    expected, unknown = set(), set()
    for block in rule["blocks"]:
        left, right = ([i - 1 for i in block[k]] for k in ("sources", "targets"))
        require(len(left) == len(right) > 0 and not domains.intersection(left)
                and not ranges.intersection(right), "invalid signature partition")
        domains.update(left)
        ranges.update(right)
        x, y = sites[left[0]]
        template = [(a - x, b - y) for a, b in members[left[0]]]
        for side, indices in enumerate((left, right)):
            for i in indices:
                u, v = sites[i]
                require([(a - u, b - v) for a, b in members[i]] == template, "inconsistent member offsets")
                for _, before, after in sources:
                    image = (before, after)[side]
                    require(all(image[b, a] == before[y, x] for a, b in members[i]), "unwitnessed edge")
        values = {int(frame[sites[i][1], sites[i][0]]) for i in left}
        for j in right:
            if len(values) != 1:
                unknown.update(map(tuple, members[j]))
                continue
            value, = values
            expected.update((a, b, int(frame[b, a]), value) for a, b in members[j] if frame[b, a] != value)
    require(domains == ranges == set(range(len(sites))), "incomplete bijection")
    require(expected == set(map(tuple, claim["writes"])) and not claim["assumed"]
            and unknown == set(map(tuple, claim["suppressed"])), "non-consensus prediction")


def audit(source, path, *, on_receipt=None):
    records = (row for row in rows(source) if row["kind"] in ("dispatch", "receipt"))
    totals = Counter()
    prior = issued = None
    menu, levels = [], None
    history = {}
    confirmed = {}
    first_damage = first_gain = None
    for actual, logged in zip_longest(records, rows(path)):
        require(actual and logged and logged["n"] == actual["number"], "detached evidence")
        value, n = actual["value"], actual["number"]
        if actual["kind"] == "dispatch":
            require(issued is None and logged["kind"] == "forecast" and value["action"] == logged["command"],
                    "wrong forecast binding")
            issued = logged
            totals["routing_" + issued["combination"]] += 1
            base = set(map(tuple, issued["old"]))
            combined = set(map(tuple, issued["new"]))
            require(base <= combined, "removed baseline commitment")
            if issued["combination"] == "compatible":
                addition = {(0, *e) for e in issued["common"]["writes"]}
                require(combined == base | addition, "incorrect composition")
            else:
                require(combined == base, "unauthorised replacement")
            if issued["common"] is not None:
                claim = issued["common"]
                check_motion(claim, history, prior, issued["command"])
                if claim.get("validation") is not None:
                    key = claim["validation"]
                    rule = claim["rule"]
                    require(key in rule["sources"] and confirmed.get(key) ==
                            (rule["command"], rule["members"], rule["move"]), "missing forward validation")
                    totals["validated"] += 1
                else:
                    require(issued["old"] == issued["new"], "unvalidated model override")
                totals["used"] += issued["old"] != issued["new"]
                totals["motion"] += 1
            else:
                require(issued["old"] == issued["new"], "unbound change")
            totals.update({k: issued[k] for k in ("base_time", "common_time", "common_bytes")})
            continue
        require(logged["kind"] == "actual", "missing actual")
        info = logged["counts"]
        frames = np.asarray(value["frame"], dtype=np.uint8)
        action = value["action_input"]
        command = [action["id"], action["data"].get("x", -1), action["data"].get("y", -1)]
        if command[0] == 0:
            require(issued is None, "missing control result")
            prior = None
            totals["resets"] += 1
        else:
            require(issued["command"] == command and command[0] in menu, "illegal command")
            totals["actions"] += 1
        require(info["command"] == command, "wrong echoed command")
        current, changed = prior, set()
        amounts = []
        for frame in frames:
            if current is None or current.shape != frame.shape:
                amounts.append(None)
                totals["anchors"] += 1
            else:
                pixels = edits(current, frame)
                amounts.append(len(pixels))
                changed.update(e[:2] for e in pixels)
                totals["windows"] += 1
            current = frame
        require(amounts == info["counts"], "window counts")
        if prior is not None and None not in amounts:
            delta = edits(prior, current)
            require((len(delta), len(changed) - len(delta), prior.size - len(changed)) ==
                    (info["net"], info["restored"], info["held"]), "net / reversal drift")
            totals["restored"] += info["restored"]
            totals["held"] += info["held"]
        boundary = (prior is None or command[0] == 7 or value["state"] != "NOT_FINISHED"
                    or levels != value["levels_completed"] or None in amounts)
        require(boundary == (info["boundary"] != "continuous"), "boundary classification")
        if boundary:
            history.clear()
            confirmed.clear()
            totals[info["boundary"]] += 1
        else:
            require(logged["audited"], "unaudited incremental partition")
            totals["continuous"] += 1
            totals["nonempty"] += bool(delta)
            totals["empty"] += not delta
            claim = issued["common"]
            if claim:
                rule = claim["rule"]
                region = {tuple(p) for group in rule["members"] for p in group}
                local = {edit for edit in delta if edit[:2] in region}
                if (claim["writes"] and not claim["suppressed"]
                        and local == set(map(tuple, claim["writes"]))):
                    confirmed[str(n)] = (command, rule["members"], rule["move"])
            scores = []
            for i, arm in enumerate(("old", "new")):
                grade_row, correct = grade(issued[arm], issued["expects_empty"][i], prior, delta)
                require(all(logged[arm][key] == count for key, count in grade_row.items()), "incorrect grade")
                scores.append(correct)
                totals.update({f"{arm}_{k}": v for k, v in grade_row.items()})
                totals[arm + "_nonempty_exact"] += bool(delta) and grade_row["exact"]
                totals[arm + "_abstain"] += not grade_row["covered"]
            gain = scores[1] - scores[0]
            damage = scores[0] - scores[1]
            totals["gained"] += len(gain)
            totals["damaged"] += len(damage)
            totals["gained_actions"] += bool(gain)
            totals["damaged_actions"] += bool(damage)
            totals["newly_exact"] += logged["new"]["exact"] and not logged["old"]["exact"]
            totals["lost_exact"] += logged["old"]["exact"] and not logged["new"]["exact"]
            if gain and first_gain is None:
                first_gain = (n, min(gain))
            if damage and first_damage is None:
                first_damage = (n, min(damage))
            history[str(n)] = (command, prior, current)
            totals.update({k: logged[k] for k in ("maintenance", "allocated", "candidates",
                                                   "frontier", "evaluated", "corrections", "splits")})
        if on_receipt is not None:
            on_receipt(actual, issued, logged, prior, frames, menu)
        prior = current
        menu = value["available_actions"]
        levels = value["levels_completed"]
        issued = None
    require(issued is None and totals["actions"] > 0, "incomplete input")
    return dict(totals=totals, first_gain=first_gain, first_damage=first_damage,
                source=sha256(source.read_bytes()).hexdigest(), output=sha256(path.read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    identity = json.loads((args.source / "identity.json").read_text())
    games = {}
    totals = Counter()
    for game in identity["games"]:
        file = game + ".jsonl.gz"
        row = audit(args.source / file, args.results / file)
        require(row["totals"]["actions"] == identity["ordinary_actions"], "incomplete run")
        games[game] = row
        totals.update(row["totals"])
    args.out.write_text(json.dumps(dict(games=games, totals=totals), indent=2) + "\n")
    print(json.dumps(totals, indent=2))


if __name__ == "__main__":
    main()
