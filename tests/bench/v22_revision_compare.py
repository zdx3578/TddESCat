"""Compare two native method transcripts on a common original request stream."""
import argparse
from collections import Counter
from contextlib import ExitStack
import gzip
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from tests.bench import v22_terminal_archive as native


# Only @timed observations in the driver and its explicit recursive probes
# may vary. In strict mode visits, cache hits, answers and request counts remain.
METERS = dict(
    start=(),
    issue=("freeze_ns", "freeze_bytes", "withdrawal_ns", "clients_ns", "clients_bytes",
           "schedule_ns", "schedule_bytes"),
    close=("settle_ns", "settle_bytes", "client_payment_ns", "client_payment_bytes",
           "recovery_ns", "recovery_bytes", "bridge_ns"),
    end=("restore_ns",),
)


def remove_meters(reply, operation):
    costs = {}
    source = reply["paid"] if operation == "close" else reply
    for key in METERS[operation]:
        require(key in source and type(source[key]) is int and source[key] >= 0, "missing or invalid cost")
        costs[key] = source.pop(key)
    if operation == "issue":
        # The driver times each schedule inside schedule_ns. Do not charge
        # the inner time again. Keep the same order as the retained probes.
        for group in reply["schedules"]:
            for probe in group["schedules"]:
                for key in ("ns", "bytes"):
                    require(key in probe and type(probe[key]) is int and probe[key] >= 0, "invalid probe cost")
                    name = "probe_"+probe["scheme"]+"_"+key
                    costs[name] = costs.get(name, 0)+probe.pop(key)
    if operation == "close":
        require(type(source["requests"]) is int and source["requests"] >= 0, "missing native request count")
        costs["requests"] = source["requests"]
    return costs


def compare(streams, requests, prefix=None, *, explain_traffic=False):
    """Strict by default. In a traffic diagnosis retain every unequal count and disallow other changes."""
    require(len(streams) == 2 and (prefix is None or type(prefix) is int and 0 < prefix <= native.HORIZON),
            "need two sources and a valid comparison boundary")
    counts = Counter()
    costs = [Counter(), Counter()]
    windows = []
    part = [Counter(), Counter()]
    canonical = sha256()
    observed = [sha256(), sha256()]
    changes = []
    ended = False
    for q in requests:
        op = q["op"]
        encoded = None
        traffic = []
        for i, stream in enumerate(streams):
            reply = native.exchange(stream, q)
            meters = remove_meters(reply, op)
            if op == "close" and explain_traffic:
                traffic.append(reply["paid"].pop("requests"))
            observed[i].update(native.encode(meters))
            costs[i].update(meters)
            if op in ("issue", "close"):
                part[i].update(meters)
            if op == "end":
                require(reply["verified"] is True, "unverified final state")
            if op == "start":
                require(reply == {"ready": q["event"]}, "wrong start acknowledgement")
            wire = native.encode(reply)
            require(encoded is None or encoded == wire,
                    f"changed {op} after {counts['close']} settled actions")
            encoded = wire
        counts[op] += 1
        if traffic and traffic[0] != traffic[1]:
            changes.append(dict(step=counts["close"], requests=traffic))
        canonical.update(native.encode(q))
        canonical.update(encoded)
        if op == "close":
            n = counts["close"]
            if n % 5 == 0 or (prefix or native.HORIZON) == n:
                windows.append(dict(through=n, costs=part))
                part = [Counter(), Counter()]
            if n == prefix:
                break
        if op == "end":
            ended = True
    require(counts["issue"] == counts["close"] == (prefix or native.HORIZON), "short comparison")
    if prefix is None:
        require(ended and counts["end"] == 1 and all(not stream.read(1) for stream in streams),
                "unverified or trailing original data")
    result = dict(messages=counts, windows=windows, measurements=[h.hexdigest() for h in observed],
                  costs=costs, control=False, formal_acceptance=False)
    if explain_traffic:
        return dict(result, scope="traffic_diagnostic", complete=ended, changed_requests=changes,
                    same_counts=not changes, excluding_requests=canonical.hexdigest())
    return dict(result, scope="native_messages" if ended else "prefix_only", semantic=canonical.hexdigest())


def predecessors(registration, game, captures):
    """The prefix *within a kernel* determines available syntax caches."""
    groups = native.kernel_sessions(captures, registration["jobs"], registration.get("sessions"))
    require(registration["scope"] == "long_native_stream" and registration["captures"] == captures
            and registration["schedule"] == json.loads(json.dumps(groups)), "changed cache context")
    for group in groups:
        games = [g for g, _ in group]
        if game in games:
            return games[:games.index(game)]
    raise ValueError("game missing from schedule")


def registered_context(path, game, captures):
    reg = path.parent/"registration.json"
    stamp = path.parent/(game+".json")
    registration = reg.read_bytes()
    info = json.loads(registration)
    record = json.loads(stamp.read_bytes())
    require(path.name == game+".jsonl.gz" and record["registration"] == sha256(registration).hexdigest() and
            record["source"] == captures[game] and record["wire"] == file_digest(path),
            "wrong original or cache context")
    return dict(registration=record["registration"], parent=info["parent"], jobs=info["jobs"],
                predecessors=predecessors(info, game, captures), wire=record["wire"])


def run(root, game, paths, prefix, *, explain_traffic=False):
    captures = native.population(root)
    source = captures[game]
    contexts = [registered_context(p, game, captures) for p in paths] if explain_traffic else None
    original = root/(game+".jsonl.gz")
    sequence = native.requests(source, native.inputs(root, game, source))
    require(len(paths) == 2 and not paths[0].samefile(paths[1]), "need separate measurements")
    with ExitStack() as stack:
        streams = [stack.enter_context(gzip.open(path)) for path in paths]
        result = compare(streams, sequence, prefix, explain_traffic=explain_traffic)
    require(file_digest(original) == source, "changed public archive")
    result.update(game=game, capture=source, checker=file_digest(Path(__file__)))
    if prefix is None:
        result["transcripts"] = list(map(file_digest, paths))
    if contexts:
        require(contexts == [registered_context(p, game, captures) for p in paths], "changed cache context")
        result.update(contexts=contexts, same_predecessors=contexts[0]["predecessors"] == contexts[1]["predecessors"])
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("game")
    p.add_argument("files", nargs=2, type=Path)
    p.add_argument("--prefix", type=int)
    p.add_argument("--explain-traffic", action="store_true",
                   help="compare registered captures and report original request counts at each difference")
    args = p.parse_args()
    print(json.dumps(run(args.archive, args.game, args.files, args.prefix,
                         explain_traffic=args.explain_traffic), sort_keys=True))
