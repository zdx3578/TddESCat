"""Post-hoc checks against the full public opportunity set, never a source of action grants."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tomllib

import numpy as np

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

from scripts import v22_capabilities as capabilities
from scripts.v22_chain_review import fields, write
from scripts.v22_health import identity, rate, require

# A known eligible opportunity stays in the denominator even if no check was scheduled.
DUE = ("fulfilled", "violated", "unknown", "missing_read", "missing_check", "incomplete", "refused")
STATES = DUE + ("not_due", "no_opportunity", "scope_unknown")
WIDTH = 5


def population(results):
    counts = Counter(results)
    require(set(counts) <= set(STATES) and all(type(n) is int and n >= 0 for n in counts.values()),
            "invalid opportunity disposition")
    comparable = sum(counts[k] for k in DUE)
    judged = counts["fulfilled"] + counts["violated"]
    return dict(counts={k: counts[k] for k in STATES}, eligible=comparable,
                coverage=rate(judged, comparable), conditional=rate(counts["fulfilled"], judged),
                fulfilled_share=rate(counts["fulfilled"], comparable))


def conjunct(results):
    """A false conjunct settles a conjunction even when a different proof is unavailable."""
    statuses = set(results)
    require(statuses and statuses <= set(STATES), "invalid composite obligation")
    if "violated" in statuses:
        return "violated"
    if statuses == {"fulfilled"}:
        return "fulfilled"
    return next(k for k in ("missing_check", "missing_read", "incomplete", "unknown", "refused",
                            "scope_unknown", "not_due", "no_opportunity") if k in statuses)


def frame(raw):
    a = np.asarray(raw)
    require(a.ndim == 2 and a.size and a.dtype.kind in "ui" and a.min() >= 0 and a.max() <= 255,
            "invalid public frame")
    return a.astype(np.uint8, copy=False)


def valid(cmd, menu, shape):
    require(len(cmd) == 3 and all(type(n) is int for n in cmd)
            and len(menu) == len(set(menu)) and all(type(i) is int and 1 <= i <= 7 for i in menu)
            and cmd[0] in menu, "command outside public menu")
    _, x, y = cmd
    require((0 <= x < shape[1] and 0 <= y < shape[0]) if cmd[0] == 6 else (x, y) == (-1, -1),
            "unbound public coordinates")


def changes(rows, before):
    out = {}
    for x, y, old, new in rows:
        require(all(type(v) is int for v in (x, y, old, new)) and 0 <= x < before.shape[1]
                and 0 <= y < before.shape[0] and int(before[y, x]) == old and old != new
                and 0 <= new <= 255 and (x, y) not in out, "unbound, repeated or vacuous change")
        out[x, y] = (old, new)
    return out


def difference(a, b):
    y, x = np.where(a != b)
    return {(i, j): (int(a[j, i]), int(b[j, i])) for i, j in zip(x.tolist(), y.tolist(), strict=True)}


def grade(expected, actual):
    keys = expected.keys() & actual.keys()
    hits = sum(expected[k] == actual[k] for k in keys)
    return dict(predicted=len(expected), actual=len(actual), hits=hits, wrong_value=len(keys)-hits,
                omitted=len(actual)-len(keys), spurious=len(expected)-len(keys))


def sequence(before, frames, ordered, extent):
    """Replay proposed and observed paths independently, including every surplus phase."""
    first = site = None
    actual, forecast = {}, {}
    expected = before.copy()
    previous = before
    sizes = []
    matched = transitions = 0
    issued = len(ordered or ())
    if issued:
        require(issued == extent, "ordered commitment length")
    for i in range(1, max(issued, len(frames))+1):
        if i <= len(frames):
            right = frames[i-1]
            truth = difference(previous, right)
            previous = right
            sizes.append(len(truth))
            for x, y in truth:
                if before[y, x] == right[y, x]:
                    actual.setdefault((x, y), i)
        if i <= issued:
            claim = changes(ordered[i-1], expected)
            for (x, y), (_, value) in claim.items():
                expected[y, x] = value
                if value == before[y, x]:
                    forecast.setdefault((x, y), i)
            if i <= len(frames):
                transitions += int(claim == truth)
                equal = np.array_equal(expected, right)
                matched += int(equal)
                if not equal and first is None:
                    first = i
                    # Julia matrices use column-major order to break ties between incorrect positions.
                    x, y = (int(z[0]) for z in np.nonzero((expected != right).T))
                    site = [x, y, int(expected[y, x]), int(right[y, x])]
    if issued and first is None and issued != len(frames):
        first = min(issued, len(frames))+1
    timeline = ("missing_check" if ordered is None else "unknown" if not issued
                else "violated" if first is not None else "fulfilled")
    reading = dict(status="scored" if issued else "unknown", actual=len(frames), expected=extent,
                   missing=None if extent is None else max(0, len(frames)-extent),
                   extra=None if extent is None else max(0, extent-len(frames)), returns=len(actual))
    if issued:
        hits = len(actual.items() & forecast.items())
        reading.update(exact=first is None, matched=matched, transitions=transitions, first_error=first,
                       site=site, endpoint=np.array_equal(expected, frames[-1]), returned=hits,
                       missed_returns=len(actual)-hits, false_returns=len(forecast)-hits)
    restored = sum(int(before[y, x] == frames[-1][y, x]) for x, y in actual)
    return dict(received=len(frames), transitions=sum(sizes), changes=sizes, ordered=timeline, restored=restored,
                promised=issued, first_error=first, sequence=reading)


def compare(before, frames, predicted, held, ordered, extent=None):
    """Rebuild transitions including unchanged frames. Never infer a hold from a silent forecast."""
    require(len(frames) and all(f.shape == before.shape for f in frames), "incomparable phase domain")
    expected = changes(predicted, before)
    require(type(held) is bool and not (expected and held), "incompatible endpoint commitments")
    truth = difference(before, frames[-1])
    mode = "write" if expected else "hold" if held else "unknown"
    endpoint = "unknown" if mode == "unknown" else "fulfilled" if expected == truth else "violated"
    return dict(mode=mode, endpoint=endpoint, sites=grade(expected, truth),
                **sequence(before, frames, ordered, extent))


def command_reading(step, segment, cmd, before, replies, menu, status, edits, held, *,
                    ordered=None, extent=None, opportunities=None):
    valid(cmd, menu, before.shape)
    require(type(step) is int and step > 0 and type(segment) is int and segment > 0, "invalid paid step")
    ledger = {}
    for i in menu:
        maximum = int(before.size) if i == 6 else 1
        ledger[str(i)] = dict(menu=1, legal=maximum, selected=int(i == cmd[0]), reported=0)
    if opportunities is not None:
        require(len(opportunities) == len(menu) and {x["id"] for x in opportunities} == set(menu),
                "missing or repeated action opportunity")
        for value in opportunities:
            item = ledger[str(value["id"])]
            require(all(type(value[k]) is int for k in ("id", "legal", "selected", "offered", "ready"))
                    and (item["selected"], item["legal"]) == (value["selected"], value["legal"])
                    and item["selected"] <= value["ready"] <= value["offered"] <= value["legal"],
                    "wrong action opportunity partition")
            item.update(reported=1, offered=value["offered"], ready=value["ready"],
                        not_offered=value["legal"]-value["offered"],
                        not_ready=value["offered"]-value["ready"], ready_unused=value["ready"]-value["selected"])
    row = dict(step=step, segment=segment, action=cmd, menu=ledger, boundary=status,
               endpoint="no_opportunity", ordered="no_opportunity", mode=None)
    if status == "continuous":
        require(cmd[0] != 7, "isolated undo in continuous population")
        row.update(compare(before, [frame(f) for f in replies], edits, held, ordered, extent))
    return row


def report(rows, menu):
    counts = Counter()
    sites = Counter()
    for row in rows:
        if row["boundary"] != "continuous":
            continue
        counts[row["mode"]] += 1
        counts["restored_holds"] += int(row["mode"] == "hold" and row["endpoint"] == "fulfilled"
                                        and row["restored"] > 0)
        if row["endpoint"] == "fulfilled":
            counts[row["mode"]+"_correct"] += 1
        sites.update(row["sites"])
    endpoint = population(r["endpoint"] for r in rows)
    ordered = population(r["ordered"] for r in rows)
    joint = population(conjunct([r["endpoint"], r["ordered"]]) for r in rows)
    comparable = endpoint["eligible"]
    require(comparable == ordered["eligible"] == sum(counts[k] for k in ("write", "hold", "unknown"))
            and counts["write_correct"]+counts["hold_correct"] == endpoint["counts"]["fulfilled"]
            and counts["unknown"] == endpoint["counts"]["unknown"]
            and comparable+endpoint["counts"]["no_opportunity"] == len(rows), "unbalanced command obligations")
    controlled = {k: population((r.get("plan") or {}).get(k, "no_opportunity") for r in rows)
                  for k in ("prefix", "screen", "target")} if any("plan" in r for r in rows) else None
    return dict(issued=len(rows), continuous=comparable, menu=menu, endpoint=endpoint, ordered=ordered,
                endpoint_and_path=joint, control=controlled, unanswered_probes=sum(r.get("unanswered_probe", 0) for r in rows),
                boundaries=Counter(r["boundary"] for r in rows),
                commitments={k: counts[k] for k in ("write", "write_correct", "hold", "hold_correct",
                                                     "restored_holds", "unknown")},
                sites=sites, precision=rate(sites["hits"], sites["predicted"]),
                recall=rate(sites["hits"], sites["actual"]))


def aggregate(rows, *, coordinates=False):
    groups, menus, params = defaultdict(list), defaultdict(Counter), defaultdict(list)
    for row in rows:
        for i, value in row["menu"].items():
            menus[i].update(value)
        cmd = row["action"]
        groups[str(cmd[0])].append(row)
        if coordinates and cmd[0] == 6:
            params[",".join(map(str, cmd[1:]))].append(row)
    require(all(m["selected"] == len(groups[i]) for i, m in menus.items()), "lost command identity")
    total = Counter()
    for item in menus.values():
        total.update(item)
    summary = dict(whole=report(rows, total),
                   actions={i: report(groups[i], menus[i]) for i in sorted(menus)},
                   unavailable_actions=sorted(set(map(str, range(1, 8)))-menus.keys()))
    if coordinates:
        # A repeated coordinate denotes a parameter only, never an object identity across games.
        summary["issued_clicks"] = {key: report(values, None) for key, values in sorted(params.items())}
    return summary


def game_reading(game, rows):
    require(all(r["step"] == i for i, r in enumerate(rows, 1)), "missing or repeated ordinary step")
    result = aggregate(rows, coordinates=True)
    panels = []
    for offset in range(0, len(rows), WIDTH):
        window = rows[offset:offset+WIDTH]
        panels.append(dict(first=offset+1, last=offset+len(window), tail=len(window) < WIDTH,
                           **aggregate(window)))
    return dict(result, game=game, windows=panels, steps=rows, confidence=None,
                causal_gain=None, formal_acceptance=False)


def historical_boundary(prior, data, action):
    if data["full_reset"]:
        return "reset"
    if data["levels_completed"] != prior["levels_completed"]:
        return "level_boundary"
    if prior["state"] != "NOT_FINISHED" or data["state"] != "NOT_FINISHED":
        return "terminal"
    return "isolated" if action == 7 else "continuous"


def archived_steps(encoded):
    """The older public recorder counted commands, not resets, in its number column."""
    rows = []
    previous = None
    segment = last = 0
    with gzip.GzipFile(fileobj=BytesIO(encoded)) as stream:
        for record in stream:
            packets = [json.loads(raw, object_pairs_hook=fields) for raw in (record, stream.readline(), stream.readline())]
            item, receipt, payment = packets
            reset = item["kind"] == "reset"
            number = len(rows)+int(not reset)
            require((reset or item["kind"] == "dispatch") and receipt["kind"] == "receipt"
                    and payment["kind"] == "settlement"
                    and all(type(p["number"]) is int and p["number"] == number for p in packets),
                    "lost or mistyped command, receipt or payment")
            for p in packets:
                require(type(p["time_ns"]) is int and p["time_ns"] >= last, "late or reversed archive payment")
                last = p["time_ns"]
            data = receipt["value"]
            if reset:
                require(item["value"]["initial"] is (previous is None) and payment["value"]["aligned"] is False
                        and data["action_input"] == {"id": 0, "data": {}}, "invalid reset")
                segment += 1
            else:
                require(previous is not None, "lost initial response")
                stamp = item["value"]
                decision = stamp["decision"]
                cmd = stamp["action"]
                before = frame(previous["frame"][-1])
                action, x, y = cmd
                params = dict(x=x, y=y) if action == 6 else {}
                status = historical_boundary(previous, data, action)
                require(decision["command"] == cmd and stamp["changed"] is (decision["base"] != cmd)
                        and data["action_input"] == dict(id=action, data=params) and before.shape == (64, 64)
                        and stamp["input"] == sha256(before.tobytes()).hexdigest()
                        and payment["value"]["aligned"] is (status == "continuous"),
                        "foreign dispatch, response or endpoint eligibility")
                row = command_reading(number, segment, cmd, before, data["frame"], previous["available_actions"],
                                      status, decision["edits"], decision["held"])
                if status == "continuous":
                    targets = changes(decision["targets"], before)
                    require(targets.items() <= changes(decision["edits"], before).items(), "foreign target")
                    observed = difference(before, frame(data["frame"][-1]))
                    row["target"] = ("no_opportunity" if not targets else "fulfilled"
                                     if targets.items() <= observed.items() else "violated")
                else:
                    segment += 1
                row.update(level=previous["levels_completed"], before_image=stamp["input"],
                           decision=identity(decision), paid_ns=payment["time_ns"]-receipt["time_ns"])
                rows.append(row)
            previous = data
    return rows


def archive():
    """Read every source from the same Git commit. This cohort has no issued phase schedule."""
    commit = capabilities.git("rev-parse", "HEAD").decode().strip()

    def source(path):
        return capabilities.git("show", commit+":"+path)

    config = tomllib.loads(source("config/v22_public25.toml").decode())
    games = tomllib.loads(source("config/"+config["suite"]).decode())["game_ids"]
    directory = (capabilities.ROOT/"config"/config["tests"]["archive"]/"public").resolve()
    relative = str(directory.relative_to(capabilities.ROOT))
    names = capabilities.git("ls-tree", "--name-only", commit+":"+relative).decode().splitlines()
    require(len(games) == len(set(games)) == 25 and set(names) == {g+".jsonl.gz" for g in games},
            "incomplete historical public cohort")
    reports = {}
    for game in games:
        encoded = source(relative+"/"+game+".jsonl.gz")
        rows = archived_steps(encoded)
        require(len(rows) == config["stages"]["public50"], "truncated historical game")
        reports[game] = dict(game_reading(game, rows), source_sha256=sha256(encoded).hexdigest())
    return dict(aggregate([r for value in reports.values() for r in value["steps"]]), games=reports,
                read_from=commit, source=relative, scope="historical_public_endpoint",
                formal_acceptance=False, causal_gain=None, confidence=None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true", required=True, help="read the pinned V21 public traces")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = archive()
    seal = write(args.output.parent.resolve(strict=True), args.output.name, result)
    print(json.dumps(dict(whole=result["whole"], sha256=seal), sort_keys=True))


if __name__ == "__main__":
    main()
