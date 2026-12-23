"""Bind the registered split to one complete set of later, official receipts."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v20_target_audit import require
from tests.bench.v21_cross_family_invention import MANIFEST, audit_batch, check_source, checksum, load, verify
from tests.bench.v21_fresh_sources import FRESH_SEAL, phase_id, preregistration

BUILD = "e4941de4da0ed3ebf919b33fdada6649e9ff4e74"
CHECKS = ("capture", "verified", "audit", "invention", "membership", "checkpoints")


def incoming_stage(ordinary, action, history, excluded):
    if action == 7:
        return "isolated"
    require(1 <= action <= 6, "Unknown action")
    if ordinary <= excluded:
        return "prefix"
    if not history:
        return "needs_start"
    return None


def classify_endpoint(event, response, ordinary, exclusion, roots, root, cutoff):
    action = event["action"]["id"]
    if not 1 <= action <= 6 or ordinary <= cutoff:
        return dict(ordinal=ordinary, endpoint="unused", phases=[])
    hashes = list(map(phase_id, response["frame"]))
    require(len(hashes) == event["frame_count"] and hashes, "Incomplete public event")
    old = not exclusion.isdisjoint(hashes)
    if not old:
        for key in hashes:
            require(roots.setdefault(key, root) == root, "Duplicate fresh image across game roots")
    return dict(ordinal=ordinary, endpoint="excluded" if old else "fresh", phases=hashes)


def check_diagnostic(report, identity, actions):
    # The generic diagnostic counts all non-RESET calls, including ACTION7.
    # The registered ordinary denominator is narrower. Audit both explicitly.
    counts = Counter(actions)
    require(actions and actions[0] == 0 and all(type(a) is int and 0 <= a <= 7 for a in actions),
            "Not a public action sequence")
    issued = len(actions) - counts[0]
    ordinary = issued - counts[7]
    state = report["member_checkpoints"]
    require(report["source_unchanged"] is True and not report["unverified_questions"]
            and report["origin"]["status"] == "verified_bounded_launch"
            and report["game_id"] == identity["game"] and report["build"] == identity
            and report["actual_actions"] == issued and ordinary <= identity["ordinary_action_budget"]
            and state["version"] == 1 and state["complete"] is True and state["head_ok"] is True
            and state["stale"] == 0 and state["distinct_actions"] == issued,
            "Missing closure of diagnostic or settlement audit")
    return dict(ordinary=ordinary, isolated=counts[7], resets=counts[0])


def seal(batch):
    reg = preregistration()
    expected = [(g["stage"], game) for g in reg["groups"] for game in g["games"]]
    old = {g["game"]: g for g in load(MANIFEST)["groups"]}
    record = load(batch/"batch.json")
    claims = load(batch/"status.json")["games"]
    jobs = record["jobs"]
    build = record["build"]
    require(record["registration"] == FRESH_SEAL and record["slots"] == 1 and build["sha"] == BUILD
            and build["inputs"]["config/v14_public25.toml"] == reg["agent_sha256"]
            and [(job["stage"], job["game"]) for job in jobs] == expected
            and set(claims) == {game for _, game in expected}, "Changed fresh batch allocation")
    groups = []
    pending = []
    for job in jobs:
        game = job["game"]
        directory = batch/"cases"/game
        public = directory/game/"public"
        logs = batch/"logs"/game
        meter = dict(game=game, stage=job["stage"], source=job["source"], budget=job["budget"])
        require(job["budget"] == reg["ordinary_budget"] and job["source"] == old[game]["source"]
                and old[game]["stage"] == job["stage"], "Substituted game")
        if claims[game] is not True:
            pending.append(game)
            groups.append(meter)
            continue
        actual = load(directory/"identity.json")
        result = load(logs/"result.json")
        require(actual["game"] == game and actual["ordinary_action_budget"] == reg["ordinary_budget"]
                and actual["agent_template"] == reg["agent_sha256"] and actual["git_commit"] == BUILD
                and result == dict(build=True, exit_codes={k: 0 for k in CHECKS}), "Different launch or failed check")
        files = sorted((public/"events").glob("*.json"))
        events = [checksum(f) for f in files]
        require(files, "Missing capture")
        report = load(logs/"verified.json")
        meter.update(check_diagnostic(report, actual, [load(f)["action"]["id"] for f in files]))
        del report
        meter.update(events=sha256("".join(events).encode()).hexdigest(), receipts=len(events),
                     build=checksum(directory/"identity.json"), checks=checksum(logs/"result.json"),
                     validation=checksum(logs/"verified.json"))
        check_source(batch/"cases", meter, fixed_receipts=False)
        groups.append(meter)
    return dict(registration=FRESH_SEAL, batch=checksum(batch/"batch.json"), status=checksum(batch/"status.json"),
                sha=BUILD, groups=groups, pending=pending)


def verify_seal(batch):
    ledger = seal(batch)
    require(not ledger["pending"] and load(batch/"sources.json") == ledger, "Missing or inconsistent source closure")
    return ledger


def verify_development(base, data):
    require(data["development"] is True and [entry["stage"] for entry in data["rows"]] == [1, 3, 5],
            "Changed development tasks")
    spec = preregistration()
    for entry in data["rows"]:
        batch = entry["result"]
        phase = entry["stage"]
        policy = dict(exclude=spec["exclude_through"], old=set(spec["old_phases"]), owners={})
        old = batch["programs"]["old"]
        state = dict(roots=set(), owners={}, order=0, library={}, grant=None, policy=policy,
                     extended=True, prior=old, program=old)
        examples = []
        stats = defaultdict(Counter)
        audit_batch(base, batch, phase, state, examples, set(), stats, defaultdict(list))
        require(examples == entry["examples"] and state["order"] > 0, "Missing or different training questions")
        print(json.dumps(dict(development=True, phase=phase, queries=state["order"], examples=len(examples),
                              stats=stats), sort_keys=True), flush=True)


def compare_repetitions(cold, hot):
    require(cold.resolve() != hot.resolve(), "Duplicate timing directory")
    for stage in range(1, 6):
        p, q = (load(directory/f"{stage}.json") for directory in (cold, hot))
        require(p.get("registration") == q.get("registration") == FRESH_SEAL, "Mixed experiments")
        for trial in (p, q):
            for batch in trial["batches"]:
                strip_cost(batch)
                for item in batch["opportunities"]:
                    for packet in item["packets"]:
                        for arm in packet["attempts"].values():
                            strip_cost(arm)
            if trial["cost"] is not None:
                strip_cost(trial["cost"])
        require(p == q, "Warm execution changed work, recovered a previous grant or changed the task")


def strip_cost(row):
    for key in ("ns", "bytes", "compilation_ns", "gc_ns"):
        v = row.pop(key)
        require(type(v) is int and v >= int(key == "ns"), "Missing execution charge")


def report_opportunities(directory):
    total = Counter()
    seen = {}
    for stage in range(1, 6):
        data = load(directory/f"{stage}.json")
        for item in data["batches"]:
            counts = Counter()
            for row in item["opportunities"]:
                counts["all_actions"] += 1
                counts[row["status"]] += 1
                counts["endpoint_"+row["boundary"]["endpoint"]] += 1
                counts["tasks"] += len(row["packets"])
            counts["budget"] = item["entry"]["budget"]
            counts["unissued"] = counts["budget"] - counts["all_actions"] + counts["isolated"]
            entry = item["entry"]
            counts["reset"] = entry["resets"]
            counts["ordinary"] = counts["all_actions"] - counts["isolated"]
            require(counts["unissued"] >= 0 and counts["ordinary"] == entry["ordinary"]
                    and counts["isolated"] == entry["isolated"]
                    and counts["all_actions"] + counts["reset"] == entry["receipts"],
                    "Changed registered action counts")
            total.update(counts)
            print(json.dumps(dict(game=item["entry"]["game"], stage=stage, counts=counts), sort_keys=True))
        structural = Counter()
        for example in data["examples"]:
            key = json.dumps(example["q"], sort_keys=True, separators=(",", ":"))
            first = seen.setdefault(key, stage)
            structural["seen_earlier_stage" if first < stage else "new_to_stage"] += 1
        print(json.dumps(dict(stage=stage, distinct_to_date=len(seen), examples=structural), sort_keys=True))
    print(json.dumps(dict(total=total), sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch", type=Path)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--report", type=Path, nargs=2, metavar=("COLD", "HOT"))
    group.add_argument("--development", type=Path)
    args = parser.parse_args()
    if args.development:
        verify_development(args.batch, load(args.development))
    elif args.report is None:
        doc = seal(args.batch)
        name = "incomplete.json" if doc["pending"] else "sources.json"
        with (args.batch/name).open("x") as stream:
            json.dump(doc, stream, indent=2, sort_keys=True)
        require(not doc["pending"], f"Unclosed games: {doc['pending']}")
    else:
        for path in args.report:
            verify(args.batch, path, fresh=True)
        compare_repetitions(*args.report)
        report_opportunities(args.report[0])
