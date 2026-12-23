"""Rebuild availability, grouping, prices, retained read fields and later choices from public inputs."""
import argparse
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from statistics import mean

from scripts.v20_target_audit import require
from tests.bench.v21_handler_replay import check_code
from tests.bench.v21_join_replay import digest, proof, source_table
from scripts.check_v13_process import public_response
from tests.bench.v21_recursive_references.reference import rebuild


FIELDS = ("retained_term", "indexed_input", "observed_input", "active_cut", "repeated_input")
ARMS = ["baseline", "observe", "coarse", "combined", "restored"]


def origin(public, ref):
    event = json.loads((public / "events" / (ref+".json")).read_bytes())
    check = json.loads((public / "checks" / (event["command_ref"]+".json")).read_bytes())
    require(event["event_id"] == check["event_ref"] == ref, "Wrong confirmation origin")
    group = check["repeat_confirmation"]["group"]
    require(group, "Unknown confirmation group")
    return dict(event=ref, order=event["sequence"], group=group)


def average(rows):
    buckets = defaultdict(list)
    for r in rows:
        buckets[r["group"]].append(r["direct_ns"] - r["demand_ns"] - r["observe_ns"])
    return dict(ns=round(mean(Fraction(sum(v), len(v)) for v in buckets.values())),
                samples=len(rows), groups=len(buckets))


def cells(rows, fields):
    result = defaultdict(list)
    for r in rows:
        result[tuple(r["features"][FIELDS.index(f)] for f in fields)].append(r)
    return [dict(key=list(k), **average(result[k])) for k in sorted(result)]


def learn_fields(rows):
    raw = cells(rows, FIELDS)
    # Independent exhaustive search over at most five binary, pre-call reads.
    for n in range(len(FIELDS)+1):
        for indices in combinations(range(len(FIELDS)), n):
            labels = {}
            for cell in raw:
                key = tuple(cell["key"][i] for i in indices)
                value = cell["ns"] > 0
                if labels.setdefault(key, value) != value:
                    break
            else:
                return [FIELDS[i] for i in indices]
    raise ValueError("Unresolved observer")


def sources(rows):
    return [dict(event=e, group=g) for e, g in sorted({(r["event"], r["group"]) for r in rows})]


def verify_permit(permit, evidence, discovery, validation, seeds, coarse=False):
    program, approval = permit["program"].copy(), permit["approval"].copy()
    uid, auth = program.pop("definition"), approval.pop("definition")
    fields = [] if coarse else learn_fields(discovery)
    origin = discovery[0]
    require(uid == digest(program) == approval["observer"] and auth == digest(approval), "Changed observer")
    require(program == dict(version=1, family=origin["family"], handler=origin["handler"],
                            caller="effect_condition", fields=fields, cells=cells(discovery, fields),
                            source=sources(discovery), through=max(r["order"] for r in discovery)),
            "Observer used a future, redundant or unpriced input")
    trained = [cell["key"] for cell in program["cells"] if cell["ns"] > 0]
    verified = [s for s in cells(validation, fields) if s["ns"] > 0 and s["key"] in trained]
    require(verified and approval["approved"] == verified and approval["source"] == sources(validation)
            and approval["roots"] == sources(seeds) and approval["through"] == max(r["order"] for r in validation),
            "Independent validation missing")
    if not coarse:
        require(evidence["program"] == permit["program"] and evidence["old"] == average(discovery)
                and evidence["raw"] == cells(discovery, FIELDS), "Wrong discovery ledger")


def proof_options(case, rec, keys, base):
    target = case["subject"]
    witnesses = set()
    for path, key in zip(rec["reads"], keys, strict=True):
        if key != target:
            continue
        x, y, z = path["nodes"]
        p, q, color = path["parents"]
        inner = proof(rec["scope"], "and", [p, q], [[[1, 0]], [0, 3], [], [x, y, y, z]])
        witnesses.add(proof(rec["scope"], "and", [inner, color], [[[1, 0]], [0], [], [x, z, z, case["pigment"]]]))
    if witnesses:
        return "proven", witnesses
    if not rec["complete"]:
        return "unknown_truth", {None}
    ref, edges, colors = base
    request = digest([rec["scope"], 1, 0, ["SceneBefore"], "observation", ref, [target]])
    condition = dict(lower=1, past=0, numeric=False)
    return "disproven", {proof(rec["scope"], "demand_complete", [edges[1], colors[1]], [request, condition])}


def verify_arms(row, admission, expected, witnesses, offset):
    decisions, trial = row["decisions"], row["trial"]
    i = offset % len(ARMS)
    require([d["arm"] for d in decisions] == ARMS[i:] + ARMS[:i], "Changed arm order")
    for d in decisions:
        arm = d["arm"]
        plan = admission["coarse" if arm == "coarse" else "full"]
        if arm in ("baseline", "restored"):
            prediction, values, observer, approval, estimated = arm, [], None, None, None
        else:
            program = plan["program"]
            observer, approval = program["definition"], plan["approval"]["definition"]
            values = [trial["row"]["features"][FIELDS.index(k)] for k in program["fields"]]
            match = next((s for s in program["cells"] if s["key"] == values), None)
            approved = next((s for s in plan["approval"]["approved"] if s["key"] == values), None)
            if not match:
                prediction, estimated = "uncovered", None
            elif match["ns"] <= 0:
                prediction, estimated = "direct", match["ns"]
            elif not approved:
                prediction, estimated = "unverified", None
            else:
                prediction, estimated = "demand", approved["ns"]
        active = prediction == "demand" and arm in ("coarse", "combined")
        require(d["result"]["verdict"] == expected and d["route"] == ("demand" if active else "direct")
                and d["values"] == values and d["estimate_ns"] == estimated and d["choice"] == prediction
                and d["observer"] == observer and d["approval"] == approval
                and d["definition"] == (trial["row"]["handler"] if observer else None), "Unlicensed route")
        if active:
            require(d["result"]["witness"] in witnesses, "Wrong selected proof")
        else:
            require(d["result"] == trial["direct"]["result"], "Changed direct result")
        require(d["ns"] >= d["total_ns"] >= d["execution_ns"] + d["checks_ns"] + d["observation_ns"],
                "Double-counted nested observation")


def summarize(calls):
    summary = Counter()
    groups = defaultdict(list)
    for row in calls:
        raw = row["trial"]["row"]
        summary["calls"] += 1
        summary["pair_ns"] += row["paired_ns"]
        summary["setup_ns"] += row["setup_ns"]
        if row["stage"] != "later":
            continue
        arms = {a["arm"]: a for a in row["decisions"]}
        p = arms["combined"]
        actual = raw["direct_ns"] - raw["demand_ns"] - p["observation_ns"]
        chose = p["route"] == "demand"
        summary["later"] += 1
        summary["selected"] += chose
        summary["missed"] += not chose and actual > 0
        summary["mistaken"] += chose and actual <= 0
        summary["observed_ns"] += p["observation_ns"]
        summary["uncovered"] += p["choice"] in ("uncovered", "unverified")
        for arm, a in arms.items():
            summary[arm + "_ns"] += a["ns"]
            summary[arm + "_bytes"] += a["bytes"]
        groups[raw["group"]].append(arms["baseline"]["ns"] - p["ns"])
    if groups:
        summary["equal_group_saving_ns"] = round(mean(mean(v) for v in groups.values()))
        summary["groups"] = len(groups)
    return summary


def windows(public, calls):
    # These bins use actual ordinary input events, not positions in a
    # synthetic list of challenges or the number of confirmation groups.
    orders = sorted(r["sequence"] for r in
                    (json.loads(f.read_bytes()) for f in (public/"events").glob("*.json")) if r["action"]["id"])
    grouped = defaultdict(list)
    for item in calls:
        grouped[item["trial"]["row"]["order"]].append(item)
    require(set(grouped).issubset(orders), "A reset was treated as an action")
    report = []
    for start in range(0, len(orders), 5):
        steps = orders[start:start+5]
        inspected = [r for k in steps for r in grouped.get(k, ())]
        first = None
        for item in inspected:
            if not item["decisions"]:
                continue
            picked = next(r for r in item["decisions"] if r["arm"] == "combined")
            trial = item["trial"]
            raw = trial["row"]
            saved = raw["direct_ns"] - raw["demand_ns"] - picked["observation_ns"]
            if (picked["route"] == "demand") != (saved > 0):
                first = dict(sequence=raw["order"], phase=item["phase"], request=item["request"],
                             expected=picked["route"], node=picked["first"], saved_ns=saved,
                             observer_ns=picked["observation_ns"], direct_ns=raw["direct_ns"],
                             demand_ns=raw["demand_ns"])
                break
        stats = summarize(inspected)
        report.append(dict(steps=steps, sources=sum(k in grouped for k in steps), stats=stats,
                           first_error=first, state="tested" if stats["later"] else
                           "pre_approval" if inspected else "no_opportunity"))
    return report


def verify(public, source, learned, data):
    check_code(learned["evidence"])
    require(data["origin"] == learned["source"] == sha256(source.read_bytes()).hexdigest()
            and data["handler"] == learned["evidence"]["program"]["definition"], "Foreign source")
    cases = json.loads(source.read_bytes())["cases"]
    events = sorted((origin(public, ref) for ref in {c["event"] for c in cases}), key=lambda r: r["order"])
    require(events == data["events"], "Changed source order")
    groups = list(dict.fromkeys(e["group"] for e in events))
    seeds = [e for e in events if e["group"] in groups[:3]]
    require({e["event"] for e in seeds} == {r["event"] for r in learned["trials"] if r["group"] == "discovery"},
            "Training leaked across a confirmation group")
    records = iter(rebuild(public, source))
    by_case = {}
    for c in cases:
        parts = [next(records) for _ in range(9)]
        by_case[c["request"]] = [parts[0], *parts[2:]]
    calls = iter(data["calls"])
    samples = defaultdict(list)
    offset = 0
    for event in events:
        i = groups.index(event["group"])
        stage = "seed" if i < 3 else "discovery" if i < 6 else "validation" if i < 8 else "later"
        ref = event["event"]
        frame = public_response(public, json.loads((public / "events" / (ref+".json")).read_bytes()))["frame"][-1]
        for c in cases:
            if c["event"] != ref:
                continue
            _, edges, colors = source_table(frame, c["scope"], c["connectivity"])
            op = json.loads((public / "learning/operations" / (c["outer"][0]+".json")).read_bytes())
            term = op["body"]["join"]["maintenance"]["request"]["program"]
            for rec, keys in by_case[c["request"]]:
                expected, witnesses = proof_options(c, rec, keys, (term, edges, colors))
                for preparation in ("cold", "column", "term"):
                    hot = preparation == "term"
                    item, offset = next(calls), offset + 1
                    require(item["preparation"] == preparation and item["setup_ns"] >= 0, "Wrong index state")
                    trial = item["trial"]
                    r, direct, pull = trial["row"], trial["direct"], trial["pull"]
                    require((item["stage"], item["request"], item["phase"], item["hot"]) ==
                            (stage, c["request"], rec["stage"], hot), "Wrong window")
                    require(all(r[k] == event[k] for k in event) and r["handler"] == data["handler"]
                            and r["caller"] == "effect_condition" and r["equivalent"] and trial["status"] == "measured"
                            and r["family"] == data["generation"]["program"]["family"]
                            and trial["demand_first"] == bool((offset // 2) % 2), "Interleaving or identity")
                    require((r["direct_ns"], r["demand_ns"]) == (direct["ns"], pull["ns"])
                            and item["paired_ns"] >= r["direct_ns"] + r["demand_ns"] + r["observe_ns"]
                            and min(r["direct_ns"], r["demand_ns"], r["observe_ns"]) > 0, "Unpriced work")
                    require(direct["result"]["verdict"] == pull["result"]["verdict"] == expected
                            and pull["result"]["witness"] in witnesses, "Wrong membership answer")
                    require(r["features"] == [hot, preparation != "cold", True, bool(rec["cut"]), True],
                            "Unexpected pre-call observations")
                    if stage == "later":
                        verify_arms(item, data["approval"], expected, witnesses, offset)
                    else:
                        require(item["decisions"] is None, "Using trial data before validation")
                    samples[stage].append(r)
    require(next(calls, None) is None and next(records, None) is None, "Extra sample")
    for key in ("full", "coarse"):
        verify_permit(data["approval"][key], data["generation"], samples["discovery"],
                      samples["validation"], seeds, coarse=key == "coarse")
    return dict(overall=summarize(data["calls"]), windows=windows(public, data["calls"]),
                cold=summarize([x for x in data["calls"] if x["preparation"] == "cold"]),
                column=summarize([x for x in data["calls"] if x["preparation"] == "column"]),
                hot=summarize([x for x in data["calls"] if x["hot"]]),
                fields=learn_fields(samples["discovery"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "source", "learned", "result"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, args.source, json.loads(args.learned.read_bytes()),
                            json.loads(args.result.read_bytes())), sort_keys=True))
