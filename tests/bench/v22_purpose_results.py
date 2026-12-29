"""Summarize verified purpose comparisons by opportunity, command and scope."""
import argparse
from collections import Counter, defaultdict
from pathlib import Path

from scripts.v21_collect import save
from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_purpose_arms import matched
from tests.bench.v22_purpose_wires import selected


def occurrences(rows):
    result = defaultdict(Counter)
    for row in rows:
        prior = row["alternate"]
        for test in row["changes"]:
            current = test["alternate"]
            key = current["purpose"]["replacement"]
            label = "withdrawn" if not key else "same" if key == prior["purpose"]["replacement"] else "redirected"
            left, right = row["vote"]["choice"], test["vote"]["choice"]
            for bucket in [k for k, _ in test["targets"]]+(["distinct"] if test["exclude"] else []):
                stats = result[bucket]
                stats.update([label])
                stats.update(total=1, changed=int(bool(left and right and left != right)),
                             unknown=int(not left or not right))
    return dict(result)


def windows(case):
    """Identical commands after different cuts share a physical comparison."""
    slots = case["labels"]
    seen = {slots["candidate"], None}
    for name, value in slots.items():
        if name.startswith("denied-") and value not in seen:
            yield "candidate", name
            seen.add(value)


def contrast(case, row, start, end):
    a, b = (case["labels"][k] for k in (start, end))
    if None in (a, b) or a == b or not row["arms"][case["labels"]["original"]]["recovered"]:
        return None
    baseline, other = row["arms"][a], row["arms"][b]
    # Both arms are independent measurements. Only the issued winner can
    # test recovery of the original payment, done once at this prefix above.
    return matched(case, dict(baseline, recovered=True), other)


def combine(target, record):
    target["distinct"] += 1
    if not record:
        target["missing"] += 1
        return
    target.update(paid=1, progress=record["progress"])
    for name, use in record["uses"].items():
        for phase in ("immediate", "terminal", "progress"):
            if use[phase] is not None:
                target[name+"_"+phase+"_pairs"] += 1
                for key, value in use[phase].items():
                    target[name+"_"+phase+"_"+key] += value
        if use["reading"]:
            target[name+"_readings"] += 1
            for category, outcome in use["reading"].items():
                for key, value in outcome.items():
                    target[name+"_"+category+"_"+key] += value


def effects(plan, summary):
    table = defaultdict(Counter)
    population = Counter()
    seen = set()
    measured = []
    for case, row in zip(plan["cases"], summary["results"], strict=True):
        key = case["game"], case["prefix"]
        require(key == (row["game"], row["prefix"]) and key not in seen and row["step"] == case["step"]
                and row["status"] == case["status"] and row["reproduced"] is
                row["arms"][case["labels"]["original"]]["recovered"], "different measured event")
        seen.add(key)
        population.update(opportunities=1, restored=int(row["reproduced"]))
        for arm, trial in zip(case["offers"], row["arms"], strict=True):
            require(arm["action"] == trial["action"] and trial["evidence"], "altered wire")
            population.update(first=1, prior_first=int(bool(arm["prior"])), issued=int(trial["issued"]),
                              progressed=int(bool(trial["progress"])))
            for cmd, proof in zip(arm["callers"], trial["follow"], strict=True):
                require(cmd["action"] == proof["caller"] and bool(proof["evidence"]) == (proof["reason"] == "eligible"),
                        "changed follow-up scope")
                population.update([proof["reason"]])
                population.update(next=1, prior_next=int(bool(cmd["prior"] and proof["evidence"])),
                                  paid_next=int(bool(proof["evidence"])), advanced_next=int(bool(proof["progress"])))
        slots = case["labels"]
        deltas = {}
        variants = [("original", "candidate"), ("removed", "candidate"), ("original", "proposed"),
                    ("previous", "proposed"), ("removed", "proposed"), *windows(case)]
        for a, b in variants:
            delta = contrast(case, row, a, b)
            if a == "original":
                require(row["difference"][b] == delta, "different branch valuation")
            if slots[a] == slots[b] or None in (slots[a], slots[b]):
                continue
            label = "deletion" if b.startswith("denied-") else a+"_to_"+b
            combine(table[label], delta)
            combine(table[case["category"]+"_"+label], delta)
            deltas[a+"_"+b] = delta
        measured.append(dict(game=case["game"], step=case["step"], category=case["category"],
                             status=case["status"], changes=deltas))
    return dict(counts=dict(population), contrasts=dict(table), measured=measured)


def outcomes(replay, folder):
    evidence = read(replay/"summary.json")
    plan = read(folder/"commit.json")
    summary = read(folder/"summary.json")
    require(evidence["verified"] and evidence["transcript"] == file_digest(replay/"observations.jsonl")
            and plan["proposals"] == digest(evidence) and summary["seal"] == file_digest(folder/"commit.json")
            and summary["results"] == read(folder/"progress.json") and not plan["credit"]
            and not plan["command_control"], "not a verified read-only comparison")
    rows = [r for g in evidence["games"].values() for r in g["rows"]]
    require([digest(r) for r in rows if selected(r)] == [c["claim"] for c in plan["cases"]],
            "unmeasured case or changed denominator")
    scopes = Counter()
    totals = Counter()
    for g in evidence["games"].values():
        totals.update(g["counts"])
        for row in g["rows"]:
            if row["audit"]:
                scopes.update(row["audit"]["reasons"])
    return dict(verified_proposals=file_digest(replay/"summary.json"), receipts=file_digest(folder/"summary.json"),
                ballot=dict(totals), claims=dict(scopes), withdrawals=occurrences(rows),
                **effects(plan, summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("review", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = outcomes(args.review, args.folder)
    if not args.output.exists():
        save(args.output, result)
    require(read(args.output) == result, "older comparison differs")
    print(file_digest(args.output), result["counts"])
