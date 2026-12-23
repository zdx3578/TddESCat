"""Independent count, witness-prefix and continuation checks for v21_handler_replay.jl."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import json

from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import digest, proof
from tests.bench.v21_recursive_references.reference import rebuild


def decide(code, condition, n, phase):
    lower, limit = condition["lower"], condition["past"]
    flags = dict(lower_met=n >= lower, past_limit=0 < limit <= n, unbounded=limit == 0,
                 unread=phase == "read", closed=phase == "end", numeric=condition["numeric"],
                 can_wake=phase == "wake")
    i = len(code)
    while i > 0:
        row = code[i - 1]
        test = row["test"]
        if test not in flags:
            require(test in ("yes", "no", "more", "unknown", "wait", "number")
                    and row["left"] == row["right"] == 0, "Unknown decision")
            return test
        new = row["left"] if flags[test] else row["right"]
        require(0 < new < i, "Nonterminating decision")
        i = new
    raise ValueError("No exit")


def reference_reply(index, n, phase):
    # n and two larger completions represent every answer to these three uses.
    domain = [n] if phase == "end" else [n, n + 1, n + 2]
    possible = {(m > 0, m == 1, m)[index] for m in domain}
    if len(possible) == 1:
        return "number" if index == 2 else "yes" if possible.pop() else "no"
    return {"read": "more", "wake": "wait", "gap": "unknown"}[phase]


CONDITIONS = [dict(lower=1, past=0, numeric=False), dict(lower=1, past=2, numeric=False),
              dict(lower=0, past=0, numeric=True)]


def check_code(evidence):
    program = evidence["program"].copy()
    identity = program.pop("definition")
    require(identity == digest(program) and program["version"] == 1
            and sorted(program["conditions"], key=digest) == sorted(CONDITIONS, key=digest),
            "Changed handler domain")
    require(program["plan"] == dict(insert="union", remove="dependent", close="reopen", measure="distinct"),
            "Submission did not preserve row justifications")
    code = program["code"]
    for index, c in enumerate(CONDITIONS):
        for n in range(5):
            for phase in ("read", "wake", "gap", "end"):
                require(decide(code, c, n, phase) == reference_reply(index, n, phase), "Invalid decision")
    for trial in evidence["rejected"]:
        r = trial["witness"]
        observed = decide(trial["code"], r["c"], r["n"], r["phase"])
        require(trial["actual"] == observed != r["reply"] ==
                reference_reply(CONDITIONS.index(r["c"]), r["n"], r["phase"]), "Invented counterexample")
    return code


def check_signature(details, sizes):
    expected = {(n, index, "yes" if (n > 0, n == 1)[index] else "no")
                for n in sizes for index in (0, 1)}
    seen = {(c["base"][0], CONDITIONS.index(c["condition"]), c["allowed"][0]) for c in details["calls"]}
    require(len(details["calls"]) == len(expected) and seen == expected and any(n > 1 for n in sizes)
            and all(len(c["allowed"]) == 1 and c["complete"] for c in details["calls"]),
            "Missing common-answer conflict")
    require(details["initial"] == "insufficient_reads" and details["extra"] == ["past"]
            and details["category"] == "expressive" and details["baseline"]["category"] == "shared_reply"
            and details["removed"] == [{"name": "past", "cuts": [[]]}], "Wrong discovery attribution")
    for row, answer in zip(details["calls"], details["baseline"]["assignment"], strict=True):
        require(answer in [*row["allowed"], "table"], "Unlicensed alternative")
        if row["base"][0] >= 2:
            require(answer == "table", "Only a table is common to both interfaces here")


def verify(public, source, report):
    require(sha256(source.read_bytes()).hexdigest() == report["source"], "Source changed")
    code = check_code(report["evidence"])
    cases = json.loads(source.read_bytes())["cases"]
    groups = sorted({c["event"] for c in cases})
    inputs = iter(rebuild(public, source))
    deliveries = {r["request"]: r for r in report["trials"]}
    require(len(deliveries) == len(report["trials"]) == len(cases), "Missing or repeated request")
    stats, sizes = {x: Counter() for x in ("discovery", "confirmation", "later")}, set()
    for case in cases:
        item = deliveries[case["request"]]
        event = case["event"]
        group = "discovery" if event in groups[:4] else "confirmation" if event in groups[4:8] else "later"
        require(item["group"] == group and item["event"] == event and len(item["phases"]) == 9,
                "Phase crossed an event boundary")
        tally = stats[group]
        tally["requests"] += 1
        for s in item["phases"]:
            rec, keys = next(inputs)
            removed = sorted(proof(rec["scope"], "atom", detail=["adjacent-" + str(case["connectivity"]), row],
                                   events=[event]) for row in rec["cut"])
            require(s["phase"] == rec["stage"] and s["limit"] == rec["bound"] and s["removed"] == removed
                    and s["complete"] == rec["complete"] and rec["request"] == case["request"],
                    "Wrong withdrawal or truncated prefix")
            live = [(k, digest(b["nodes"])) for k, b in zip(keys, rec["reads"], strict=True) if k != "-"]
            n = len({k for k, _ in live})
            if group == "discovery" and s["complete"]:
                sizes.add(n)
            for index, (c, call) in enumerate(zip(CONDITIONS, s["calls"], strict=True)):
                prefix, seen = [], set()
                for k, ref in live:
                    if reference_reply(index, len(seen), "read") != "more":
                        break
                    seen.add(k)
                    prefix.append(ref)
                phase = "end" if s["complete"] else "gap"
                expected = reference_reply(index, n, phase)
                require(decide(code, c, n, phase) == expected == call["reply"]
                        and call["number"] == (n if expected == "number" else None)
                        and prefix == call["consumed"] and len(prefix) == call["visited"], "Bad prefix or reply")
                tally["calls"] += 1
                tally["unknown"] += expected == "unknown"
                tally["full_occurrences"] += len(live)
                tally["consumed"] += len(prefix)
                tally["short"] += len(prefix) < len(live)
    require(next(inputs, None) is None, "Missing challenge")
    check_signature(report["evidence"]["signature"], sizes)
    return stats


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, args.inputs, json.loads(args.report.read_bytes())), sort_keys=True))
