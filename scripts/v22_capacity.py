"""Estimate disk and review demand from a settled Public25 prefix. Never collect or score."""
import argparse
from bisect import bisect_left
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
from statistics import mean, median
import time


CUTS = tuple(range(20, 301, 10))
MODES = ("flat", "linear", "recent")
COSTS = ("verify", "windows", "category", "receipts", "native", "attempt")
PAYLOADS = ("decisions", "predictions", "checks")
HORIZONS = {"public50": 50, "public300": 300}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def project(series, target, mode):
    """Sum observed bytes or seconds and extrapolate only the remaining actions."""
    n = len(series)
    require(10 <= n <= target and all(math.isfinite(v) and v >= 0 for v in series), "Invalid trajectory")
    recent, remaining = mean(series[-10:]), target-n
    if mode == "flat":
        slope = 0
    elif mode == "linear":
        slope = recent/(n-4.5)
    else:
        require(mode == "recent", "Unknown projection")
        blocks = [mean(series[i:i+5]) for i in range(max(0, n-20), n, 5)]
        slope = max(0, median((b-a)/(5*(j-i)) for i, a in enumerate(blocks)
                              for j, b in enumerate(blocks) if j > i))
    return sum(series) + remaining*(recent+slope*(remaining+10)/2)


def metadata(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode), "Expected a regular file "+str(path))
    return info


def document(path):
    info = metadata(path)
    raw = path.read_bytes()
    after = metadata(path)
    require(len(raw) == info.st_size and len(raw) > 0 and info.st_ino == after.st_ino
            and info.st_mtime_ns == after.st_mtime_ns, "Incomplete receipt "+str(path))
    return json.loads(raw), info, sha256(raw).hexdigest()


def settled(public, game, at):
    """Read the causal prefix through its last settled journal entry, stopping before any later command."""
    events = public/"events"
    require(events.is_dir() and not events.is_symlink(), "Missing events")
    previous = last = None
    points, resets = [], 0
    paths = sorted(events.glob("*.json"), key=lambda p: p.stem.rsplit("-", 1)[-1])
    for path in paths:
        if len(points) == at:
            break
        marker = public/"learning/cognitive-journal"/(path.stem+"-settled.json")
        if not marker.exists():
            break
        seal, when, _ = document(marker)
        event, _, _ = document(path)
        cmd = event["command_ref"]
        require(re.fullmatch(r"c[0-9]+", cmd) and event["event_id"] == path.stem
                and event["sequence"] == int(cmd[1:]) and event["before_ref"] == previous
                and (last is None or event["sequence"] == last+1)
                and event["version_refs"]["game"] == game
                and re.fullmatch("[0-9a-f]{64}", seal["manifest"]), "Broken settled prefix")
        previous, last = path.stem, event["sequence"]
        action = event["action"]["id"]
        require(type(action) is int and action >= 0, "Invalid action")
        if not action:
            resets += 1
            continue
        payloads = [metadata(public/k/(cmd+".json")) for k in PAYLOADS]
        issued = metadata(public/"commands"/(cmd+".json")).st_mtime_ns
        require(all(s.st_size > 0 for s in payloads) and max(s.st_mtime_ns for s in payloads) <= when.st_mtime_ns
                and issued <= when.st_mtime_ns
                and (not points or points[-1]["closed_ns"] <= issued), "Inconsistent publication clock")
        points.append(dict(command=cmd, issued_ns=issued, closed_ns=when.st_mtime_ns,
                           manifest=seal["manifest"], payload=sum(s.st_size for s in payloads)))
    return points, resets


def numeric_work(public, points):
    """Absent or still incomplete accounting is unknown. It must not become a zero observation."""
    path = public/"learning/execution.jsonl"
    if not path.exists():
        return None
    metadata(path)
    counters = {}
    requested = {item["command"] for item in points}
    with path.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            row = json.loads(line)
            command = row["command"]
            if command in requested and row["stage"] == "persist_check":
                n = row["counters"].get("revision_numeric_claims")
                if n is None:
                    return None
                require(type(n) is int and n >= 0 and command not in counters, "Invalid numeric claim count")
                counters[command] = n
                if command == points[-1]["command"]:
                    break
    return [counters[p["command"]] for p in points] if requested == counters.keys() else None


def allocation(public, closures):
    """Physical blocks retained by the latest modification time. Never open blob or decision contents."""
    known, skipped, linked = [0]*len(closures), 0, set()
    pending = [public]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    skipped += 1
                    continue
                if stat.S_ISDIR(info.st_mode):
                    pending.append(entry.path)
                    continue
                if not stat.S_ISREG(info.st_mode) or info.st_mtime_ns > closures[-1]:
                    continue
                if info.st_nlink > 1:
                    token = info.st_dev, info.st_ino
                    if token in linked:
                        continue
                    linked.add(token)
                known[bisect_left(closures, info.st_mtime_ns)] += 512*info.st_blocks
    return known, skipped


def estimate(series, mode, target, reference):
    amount = {k: project(values, target, mode) for k, values in series.items()}
    result = dict(public_bytes=round(amount["allocated"]), payload_bytes=round(amount["payload"]),
                  observation_seconds=amount["elapsed"], numeric_claims=amount.get("numeric"))
    if reference is not None:
        factor = amount["payload"]/reference["payload_bytes"]
        claims = amount.get("numeric")
        ratio = claims/reference["numeric_claims"] if reference["numeric_claims"] and claims is not None else None
        # State both volume assumptions. No historical throughput can certify the new run.
        windows = round(reference["window_bytes"]*factor)
        other = round(reference["other_bytes"]*factor)
        result.update(window_bytes=windows, other_bytes=other, projected_bytes=round(amount["allocated"])+windows+other,
                      window_by_claims_bytes=None if ratio is None else round(reference["window_bytes"]*ratio),
                      review_seconds={k: reference["review_seconds"][k]*factor for k in COSTS})
    return result


def one_game(root, game, at, target, reference, *, latest=False):
    case = root/"captures"/game/game
    retry = case/"transport-retry/public"
    public = retry if retry.is_dir() else case/"public"
    if not public.is_dir():
        return dict(status="not_started", settled=0)
    require(public.resolve() == public, "Unbound public directory")
    points, resets = settled(public, game, at)
    if latest and CUTS[0] <= len(points) < at:
        # Do not include trailing RESETs after the last paid action. A newer
        # receipt can arrive while scanning but the chosen prefix is fixed.
        at = len(points)
        observed, resets = settled(public, game, at)
        require(points == observed, "Prefix changed before calibration")
    data = dict(status="waiting", settled=len(points), resets=resets,
                attempt="transport-retry" if public == retry else "initial")
    if len(points) < at:
        return data
    closures = [item["closed_ns"] for item in points]
    blocks, skipped = allocation(public, closures)
    elapsed = [(b-a)/1e9 for a, b in zip([points[0]["issued_ns"], *closures[:-1]], closures, strict=True)]
    series = dict(payload=[p["payload"] for p in points], allocated=blocks, elapsed=elapsed)
    claims = numeric_work(public, points)
    if claims is not None:
        series.update(numeric=claims)
    require(settled(public, game, at) == (points, resets) and (public == retry) == retry.is_dir(),
            "Prefix changed while scanning")
    data.update(status="observed", last=points[-1], disappeared=skipped, series=series,
                projected={m: estimate(series, m, target, reference) for m in MODES},
                holdout={m: {k: project(seq[:-10], at, m)-sum(seq) for k, seq in series.items()} for m in MODES})
    return data


def aggregate(rows, mode):
    group = [v for v in rows if v["status"] == "observed"]
    if not group:
        return None
    predicted = [g["projected"][mode] for g in group]
    public = sum(p["public_bytes"] for p in predicted)
    ref = all("review_seconds" in p for p in predicted)
    pooled = dict(games=len(group), observed_bytes=sum(sum(g["series"]["allocated"]) for g in group),
                  projected_public_bytes=public,
                  longest_observation_seconds=max(p["observation_seconds"] for p in predicted))
    if ref:
        totals = {k: sum(p["review_seconds"][k] for p in predicted) for k in COSTS}
        phases = (COSTS[:4], ("native",), ("attempt",))
        critical = sum(max(sum(p["review_seconds"][k] for k in phase) for p in predicted) for phase in phases)
        pooled.update(projected_bytes=sum(p["projected_bytes"] for p in predicted),
                      review_worker_seconds=totals, review_ideal_seconds=critical)
        comparable = [p for p in predicted if p["window_by_claims_bytes"] is not None]
        pooled.update(claim_games=len(comparable),
                      projected_bytes_claim_sensitivity=pooled["projected_bytes"]+sum(
                          p["window_by_claims_bytes"]-p["window_bytes"] for p in comparable))
    held = {}
    for key in sorted(set().union(*(g["series"] for g in group))):
        items = [g for g in group if key in g["series"]]
        truth = sum(sum(g["series"][key]) for g in items)
        err = [g["holdout"][mode][key] for g in items]
        held[key] = dict(games=len(items), bias=sum(err)/truth if truth else None,
                         wape=sum(map(abs, err))/truth if truth else None)
    return dict(pooled, last_ten_holdout=held)


def calibrate(root, at, target, selected=(), reference=None):
    root = root.resolve(strict=True)
    data, _, digest = document(root/"manifest.json")
    seal = data["launch"]
    latest = at == "latest"
    limit = seal["budget"] if latest else at
    require(data["stage"] in HORIZONS and type(limit) is int and limit in CUTS and
            limit <= seal["budget"] == HORIZONS[data["stage"]] <= target
            and re.fullmatch("[0-9a-f]{40}", seal["commit"]), "Unsupported public horizon")
    opening = root/"captures/collection-start.json"
    if opening.exists():
        require(document(opening)[0] == seal, "Changed collection opening")
    games = list(selected or seal["games"])
    require(games and len(games) == len(set(games)) and all(g in seal["games"]
            and re.fullmatch("[a-zA-Z0-9_-]+", g) for g in games), "Unknown or repeated game")
    baseline, pinned = {}, None
    if reference is not None:
        ref, _, sha = document(reference)
        require(ref["scope"] == "measured_public50_review_costs_v1" and ref["actions_per_game"] == 50
                and set(games) <= ref["games"].keys(), "Incompatible capacity reference")
        storage = seal["window_storage"]
        require(storage in ("json-gzip-v1", "json-gzip-v2"), "Unsupported storage for cost calibration")
        for game in games:
            b = ref["games"][game]
            payload = b["payload_bytes"][storage]
            values = (b["numeric_claims"], b["other_bytes"], b["window_bytes"], *b["review_seconds"].values())
            require(type(payload) is int and payload > 0 and set(b["review_seconds"]) == set(COSTS)
                    and all(math.isfinite(v) and v >= 0 for v in values), "Invalid capacity reference")
            baseline[game] = dict(b, payload_bytes=payload)
        pinned = dict(sha256=sha, commit=ref["commit"], source=ref["source"], payload_basis=storage)
    measurements = {}
    for game in games:
        try:
            measurements[game] = one_game(root, game, limit, target, baseline.get(game), latest=latest)
        except (OSError, KeyError, TypeError, ValueError) as error:
            measurements[game] = dict(status="unknown", error=str(error))
    ready = [g for g, v in measurements.items() if v["status"] == "observed"]
    return dict(scope="capacity_estimate_only", manifest=digest, source=str(root), commit=seal["commit"],
                stage=data["stage"], at=at, target=target, reference=pinned, checked_ns=time.time_ns(),
                disk_free_bytes=shutil.disk_usage(root).free, observed_games=ready,
                missing_games=[g for g in games if g not in ready], games=measurements,
                observed_projection={m: aggregate(measurements.values(), m) for m in MODES})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    when = parser.add_mutually_exclusive_group(required=True)
    when.add_argument("--at", type=int, choices=CUTS)
    when.add_argument("--latest", action="store_const", dest="at", const="latest",
                      help="Use each game's own last settled paid action after at least 20 steps")
    parser.add_argument("--target", type=int, default=300)
    parser.add_argument("--game", action="append", default=[])
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--brief", action="store_true", help="Omit per-action measurements")
    args = parser.parse_args()
    result = calibrate(args.archive, args.at, args.target, args.game, args.reference)
    if args.brief:
        result["games"] = {game: row for game, row in result["games"].items() if row["status"] != "observed"}
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
