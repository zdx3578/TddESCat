"""Re-issue competing binary probes on exact public SDK prefixes, one step per arm."""
import argparse
from collections import Counter, defaultdict
import gzip
from importlib.metadata import version
import json
import logging
from pathlib import Path
from time import time_ns

import numpy as np

from scripts import v22_motion_revisions as motion
from scripts.v21_capture_identity import file_digest
from scripts.v21_collect import save
from scripts.v22_guard_choices import choices
from scripts.v22_operational import digest, require
from tests.bench.v21_quotient_live import PINS, verify_bundle
from tests.bench.v22_terminal_archive import population, unpack

SHORT = "941255ff3b2dfdd4d47f378ede8c497a5846fead406bc8b29e03d1094e975ad9"


def sources(long, short):
    path = short.parent/"summary.json"
    require(file_digest(path) == SHORT, "different short population")
    populations = [(long, 300, population(long)), (short, 50, json.loads(path.read_bytes())["captures"])]
    games = set(json.loads(PINS.read_bytes())["games"])
    for root, length, catalog in populations:
        require(set(catalog) == games, "game population mismatch")
        for game, seal in sorted(catalog.items()):
            yield game, length, root/(game+".jsonl.gz"), seal


def records(path, horizon, seal):
    require(file_digest(path) == seal, "changed history")
    with gzip.open(path, "rb") as stream:
        yield from unpack(map(json.loads, stream), horizon)
    require(file_digest(path) == seal, "changed history")


def offers(review, prior, counts):
    """Public menu, previous complete commands and bound supports only."""
    if prior is None or prior["state"] != "NOT_FINISHED":
        return
    for model_id, model in review.models.items():
        seed = model["seed"]
        if seed["kind"] != "anchor":
            continue
        known = defaultdict(set)
        for row in model["rows"]:
            if row["step"] is not None:
                known[row["command"]].add(row["step"] != motion.ZERO)
        if all(len(values) < 2 for values in known.values()):
            continue
        body = motion.bind(seed, review.frame, review.positions)
        if not body:
            continue
        counts["conflict"] += 1
        commands = [c for c, values in sorted(known.items())
                    if c[0] in prior["available_actions"] and True in values]
        if len(commands) < 2:
            continue
        calls = []
        for c in commands:
            call = motion.predict(model, review.history, review.frame, model["rows"], body, c, "full")
            if call is not None:
                calls.append(call)
        tests = sum(c["purpose"] == "moves" and c["guaranteed"] == 1 for c in calls)
        if tests >= 2:
            counts["multiple"] += 1
            score = choices(calls)
            if not score:
                counts["incomparable"] += 1
                continue
            counts["ranked"] += 1
            counts["different"] += len({r["worst"] for r in score["ranking"]}) > 1
            yield dict(model=model_id, seed=seed, origin=body["origin"], commands=commands,
                       guards=[(c["command"], c["guard"]) for c in calls if not c["outside"]], score=score)


def scan(game, horizon, history, counts):
    review, prior = motion.MotionReview(), None
    serial = 0
    prefix = digest([game])
    for index, item in enumerate(history):
        cmd, reply = tuple(item["action"]), item["response"]
        if cmd[0]:
            serial += 1
            require(cmd[0] in prior["available_actions"], "command outside public menu")
            counts["actions"] += 1
            for offer in offers(review, prior, counts):
                yield dict(game=game, horizon=horizon, index=index, number=serial,
                           prefix=prefix, paid=cmd, **offer)
        ok = (cmd[0] not in (0, 7) and not reply["full_reset"] and
              prior["levels_completed"] == reply["levels_completed"] and
              prior["state"] == reply["state"] == "NOT_FINISHED")
        if ok:
            review.observe(str(serial), cmd, np.asarray(prior["frame"][-1], dtype=np.uint8),
                           np.asarray(reply["frame"][-1], dtype=np.uint8))
        else:
            review = motion.MotionReview()
        prefix = digest([prefix, cmd, reply])
        prior = reply


def schedule(entries):
    """Collapse shared physical probes across repeated prefixes and different supports."""
    tests, selected, seen = {}, {}, {}
    for j, entry in enumerate(entries):
        key = entry["game"], entry["prefix"]
        support = key, entry["model"]
        score = entry["score"]
        seal = digest([entry[x] for x in ("seed", "origin", "guards", "score")])
        require(seen.setdefault(support, seal) == seal, "inconsistent problem on a repeated prefix")
        if len({tuple(r["worst"]) for r in score["ranking"]}) == 1:
            continue
        if support in selected:
            selected[support]["copies"].append(j)
            continue
        case = dict(index=j, copies=[], arms=[])
        selected[support] = case
        for row in score["ranking"]:
            command = tuple(row["command"])
            arm = tests.setdefault((key, command), dict(index=j, command=command, id=len(tests)))
            case["arms"].append(arm["id"])
    return dict(unique=len(seen), cases=list(selected.values()), tests=list(tests.values()))


def discover(long, short, out):
    out.mkdir()
    counts, entries, pins = defaultdict(Counter), [], []
    for game, horizon, path, seal in sources(long, short):
        history = records(path, horizon, seal)
        entries.extend(scan(game, horizon, history, counts[horizon]))
        pins.append((game, horizon, seal))
        print(game, horizon, len(entries), flush=True)
    save(out/"discovery.json", dict(counts=counts, entries=entries, sources=pins, **schedule(entries)))
    print(dict(counts), file_digest(out/"discovery.json"))


def identity(long, short, out, native):
    discovery = out/"discovery.json"
    value = json.loads(discovery.read_bytes())
    pins = [(g, n, s) for g, n, _, s in sources(long, short)]
    require(digest(pins) == digest(value["sources"]) and
            all(value[k] == json.loads(json.dumps(v)) for k, v in schedule(value["entries"]).items()),
            "incomplete physical schedule")
    fields = ("game", "horizon", "index", "number", "model", "seed", "origin", "guards", "score")
    with native.open("rb") as proof:
        checked = Counter(digest(json.loads(row)) for row in proof)
    require(checked == Counter(digest({k: r[k] for k in fields}) for r in value["entries"]),
            "native disagreement or missing query")
    return value, dict(discovery=file_digest(discovery), proof=file_digest(native), games=file_digest(PINS),
                       arc_agi=version("arc-agi"), arcengine=version("arcengine"),
                       scope="same-prefix one-step movement experiments only")


def prefixes(long, short, value):
    targets = defaultdict(list)
    for arm in value["tests"]:
        e = value["entries"][arm["index"]]
        targets[e["game"], e["horizon"]].append((arm, e))
    for game, horizon, path, seal in sources(long, short):
        if (game, horizon) not in targets:
            continue
        stream = list(records(path, horizon, seal))
        chain = [digest([game])]
        for r in stream:
            chain.append(digest([chain[-1], r["action"], r["response"]]))
        for arm, e in targets[game, horizon]:
            stop, c = e["index"], arm["command"]
            require(0 < stop < len(stream) and chain[stop] == e["prefix"] and
                    c[0] in stream[stop-1]["response"]["available_actions"] and
                    any(row["action"] == c for row in stream[:stop]) and
                    c in [row["command"] for row in e["score"]["ranking"]], "unbound public probe")
            yield arm, game, stream[:stop]


def collect(long, short, out, native, bundle):
    value, meta = identity(long, short, out, native)
    collect_arms(out, bundle, meta, prefixes(long, short, value))


def collect_arms(out, bundle, meta, cases):
    """Use a fresh official session for each frozen alternative command."""
    from scripts.v21_adjacent_interventions import Arcade, OperationMode, issue, public_data

    verify_bundle(bundle, json.loads(PINS.read_bytes())["games"])
    root = out/"arms"
    root.mkdir()
    save(root/"frozen.json", dict(meta, started_ns=time_ns()))
    seal = file_digest(root/"frozen.json")
    print("frozen", seal, flush=True)
    arcade = Arcade(operation_mode=OperationMode.OFFLINE, environments_dir=str(bundle/"environment_files"),
                    recordings_dir=str(root/"sdk"), logger=logging.getLogger("guard_forks"))
    require(arcade.operation_mode == OperationMode.OFFLINE, "not an offline SDK instance")
    costs = Counter()
    for arm, game, prefix in cases:
        dest = root/f'{arm["id"]}.jsonl.gz'
        with gzip.open(dest, "xt", compresslevel=2) as stream:
            print(json.dumps(dict(seal=seal, arm=arm, game=game)), file=stream, flush=True)
            env = None
            for i, row in enumerate([*prefix, dict(action=arm["command"])]):
                command = row["action"]
                probe = i == len(prefix)
                print(json.dumps(dict(sent=command, time_ns=time_ns())), file=stream, flush=True)
                if i == 0:
                    require(command == [0, -1, -1], "missing opening reset")
                    env = arcade.make(game)
                    require(env is not None, "failed SDK creation")
                    header, images = public_data(env.observation_space)
                    costs["sessions"] += 1
                else:
                    header, images = issue(env, command, costs, "probe" if probe else "prefix")
                reply = dict(header, frame=images.tolist())
                print(json.dumps(dict(response=reply, time_ns=time_ns()), separators=(",", ":")),
                      file=stream, flush=True)
                if not probe and digest(reply) != digest(row["response"]):
                    costs["divergent"] += 1
                    break
        require(file_digest(root/"frozen.json") == seal, "modified intervention seal")
        print(arm["id"], game, arm["command"], dict(costs), flush=True)
    save(root/"closed.json", dict(seal=seal, costs=costs, finished_ns=time_ns(),
                                captures={p.name: file_digest(p) for p in sorted(root.glob("*.jsonl.gz"))}))


def inspect_arm(lines, arm, game, prefix, seal, since, until):
    require(next(lines) == dict(seal=seal, arm=arm, game=game), "wrong intervention")
    result = dict(verified=0, actions=0, status="unknown")
    response = None
    clock = since
    for i, row in enumerate([*prefix, dict(action=arm["command"])]):
        request, actual = next(lines), next(lines)
        c = row["action"]
        require(request["sent"] == c and clock < request["time_ns"] < actual["time_ns"] < until,
                "crossed command or response")
        clock = actual["time_ns"]
        data = actual["response"]
        echo = dict(id=c[0], data=dict(x=c[1], y=c[2]) if c[0] == 6 else {})
        require(data["action_input"] == echo, "changed command or coordinates")
        if i == len(prefix):
            before = prefix[-1]["response"]
            aligned = (before["state"] == data["state"] == "NOT_FINISHED" and
                       before["levels_completed"] == data["levels_completed"] and not data["full_reset"])
            result.update(status="aligned" if aligned else "boundary", receipt=digest(data))
            response = data
        elif digest(data) != digest(row["response"]):
            result.update(status="divergent", first=i)
            break
        else:
            result["verified"] += 1
            result["actions"] += int(c[0] != 0)
    require(next(lines, None) is None, "trailing request after probe or prefix mismatch")
    return result, response


def measure(entry, record, reply):
    if record["status"] != "aligned":
        return dict(status=record["status"])
    seed = dict(entry["seed"])
    for key in ("marker", "offsets"):
        seed[key] = [tuple(x) for x in seed[key]]
    require(motion.identifier(seed) == entry["model"], "changed binding")
    frame = np.asarray(reply["frame"][-1], dtype=np.uint8)
    body = motion.bind(seed, frame, motion.sites(frame))
    if body is None:
        return dict(status="unbound")
    actual = 1 if tuple(entry["origin"]) == body["origin"] else 2
    return dict(status="observed", value=actual, origin=body["origin"])


def inspect(long, short, out, native):
    value, meta = identity(long, short, out, native)
    seal, end, proofs, replies = inspect_arms(out, meta, prefixes(long, short, value), len(value["tests"]))
    reports = []
    for case in value["cases"]:
        entry = value["entries"][case["index"]]
        score, results = entry["score"], []
        for arm, row in zip(case["arms"], score["ranking"], strict=True):
            observed = measure(entry, proofs[arm], replies[arm])
            if observed["status"] == "observed":
                branch = row["outcomes"][observed["value"]-1]
                observed.update(cost=branch["cost"], survivors=branch["survivors"])
            results.append(dict(arm=arm, command=row["command"], worst=row["worst"], **observed))
        report = dict(game=entry["game"], number=entry["number"], model=entry["model"],
                      before=score["before"], preferred=score["preferred"], paid=entry["paid"],
                      first=score["ranking"][0]["command"], results=results)
        print(json.dumps(report, separators=(",", ":")))
        reports.append(report)
    save(out/"results.json", dict(seal=seal, closed=file_digest(end), proofs=proofs, reports=reports))


def inspect_arms(out, meta, cases, count):
    root = out/"arms"
    frozen, end = root/"frozen.json", root/"closed.json"
    seal, receipt = file_digest(frozen), json.loads(end.read_bytes())
    identity_fields = json.loads(frozen.read_bytes())
    since = identity_fields.pop("started_ns")
    require(identity_fields == meta and receipt["seal"] == seal, "different fork input or binary")
    proofs, replies = {}, {}
    for arm, game, prefix in cases:
        i = arm["id"]
        path = root/f"{i}.jsonl.gz"
        require(receipt["captures"][path.name] == file_digest(path), "changed arm")
        with gzip.open(path, "rb") as stream:
            proofs[i], replies[i] = inspect_arm(map(json.loads, stream), arm, game, prefix, seal,
                                               since, receipt["finished_ns"])
    require(len(receipt["captures"]) == len(proofs) == count, "missing intervention")
    return seal, end, proofs, replies


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["discover", "collect", "inspect"])
    for name in ("long", "short", "out"):
        p.add_argument(name, type=Path)
    p.add_argument("--proof", type=Path)
    p.add_argument("--bundle", type=Path)
    args = p.parse_args()
    common = args.long, args.short, args.out
    if args.mode == "discover":
        discover(*common)
    elif args.mode == "collect":
        require(args.bundle and args.proof, "missing SDK or native proof")
        collect(*common, args.proof, args.bundle)
    else:
        require(args.proof, "missing native proof")
        inspect(*common, args.proof)


if __name__ == "__main__":
    main()
