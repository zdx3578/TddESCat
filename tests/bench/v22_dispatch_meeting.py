"""Summarize already verified dual-arm receipts, separating matching observations and missing readers."""
import argparse
from collections import Counter
from pathlib import Path

from scripts.v22_forks import file_digest, read
from scripts.v22_operational import digest, require
from tests.bench.v22_dispatch_continuations import sealed
from tests.bench.v22_dispatch_paths import comparison
from tests.bench.v22_dispatch_schedule import attest


def agreement(left, right):
    """Use complete normalized observations, not just equal final pixel colours."""
    chains = [[r["proof"]["receipt"]]+[t["certificate"]["receipt"] for t in r["trace"]]
              for r in (left, right)]
    equal = [x == y for x, y in zip(*chains, strict=True)]
    a, b = [r["result"]["final"]["reading"] for r in (left, right)]
    same_input, same_actual = a["input"] == b["input"], a["actual"] == b["actual"]
    require(len(equal) >= 2 and (same_input or not equal[-2]) and (same_actual or not equal[-1]),
            "changed member image under equal receipt")
    return dict(aligned=equal, same_context=all(equal[-2:]), same_input=same_input, same_actual=same_actual,
                same_output=a["output"] == b["output"], same_censored=a["single"]["output"] == b["single"]["output"])


def cohort(branches):
    scores = Counter(complete=0, unavailable=0)
    for r in branches:
        if r["status"] != "complete":
            scores["unavailable"] += 1
            continue
        first, end = r["first"], r["result"]
        last, final = end["whole"], end["final"]
        scores.update(complete=1, members=first["total"], initial=first["initial"], first=first["hits"],
                      first_outside=first["outside"], first_drift=first["drift"],
                      hits=last["hits"], net=last["net"], intact=int(last["complete"]),
                      outside=last["outside"], visits=last["visits"], drift=last["drift"],
                      errors=final["errors"], progress=end["progress"],
                      same_role=int(final["same_role"]), same_members=int(final["same_members"]))
        if final["same_members"]:
            scores.update(measured=first["total"], member_errors=final["member_errors"])
        else:
            require(final["member_errors"] is None, "unavailable member was scored")
    return dict(scores)


def audit(folder, case, pair, name, schedule):
    r = pair[name]
    before = r["proof"]
    seq = case["continuation"]
    require(r["opening"] == case["arms"][name]["action"] and before == case["arms"][name]["proof"]
            and len(r["trace"]) <= len(seq), "different or unplanned path")
    for k, event in enumerate(r["trace"], 1):
        visit = seq[k-1]
        require(event["action"] == visit["action"] and event["visit"] == visit["event"], "changed caller")
        if "forecast" not in event:
            require(event["permission"] != "eligible" and k == len(r["trace"]), "missing forecast")
            break
        key = digest([case["game"], case["question"]["prefix"], name, k])
        claim = folder/(key+".json")
        record = read(claim)
        issued = record["forecast"]
        require(file_digest(claim) == event["forecast"] and record["arm"] == name
                and record["source"] == schedule and record["previous"] == before["sha256"]
                and issued["command"] == visit["action"] and issued["input"] == before["receipt"]
                and record["event"] == visit["event"] and issued["billed"] is False,
                "publication bound to the other arm or not the previous response")
        before = event["certificate"]
    if r["status"] == "complete":
        require(seq and len(seq) == len(r["trace"]) and issued["output"] == r["result"]["final"]["reading"]["output"]
                and issued["same_members"] == r["result"]["final"]["same_members"]
                and issued["same_role"] == r["result"]["final"]["same_role"], "incomplete final reading")


def analyze(folder, expected):
    result = attest(folder, expected)
    schedule = file_digest(folder/"commit.json")
    require(result["seal"] == schedule and result["pairs"] == read(folder/"progress.json")
            and not result["controls"] and not result["official_credit"], "changed credit or plan")
    rows, totals = [], {}
    for case, pair in zip(read(folder/"commit.json")["jobs"], result["pairs"], strict=True):
        require(all(case[k] == pair[k] for k in ("game", "step", "category")), "changed population")
        for name in ("selected", "alternative"):
            audit(folder, case, pair, name, schedule)
        a, b = pair["selected"], pair["alternative"]
        require(pair["delta"] == comparison(a, b), "different measured contrast")
        context = agreement(a, b) if pair["delta"] else None
        rows.append(dict(game=case["game"], step=case["step"], prefix=case["question"]["prefix"],
                         status=case["category"], context=context, delta=pair["delta"]))
    for choice in ("same_members", "same_command", "none"):
        group = [p for p in result["pairs"] if p["category"] == choice]
        totals[choice] = {side: cohort([p[side] for p in group]) for side in ("selected", "alternative")}
    require(len(rows) == sum(r["selected"]["complete"]+r["selected"]["unavailable"] for r in totals.values()),
            "unreported opportunity")
    return dict(source=expected, seal=schedule, totals=totals, rows=rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--summary", required=True)
    args = p.parse_args()
    result = analyze(args.folder, args.summary)
    print(sealed(args.output, result, not args.output.exists()))
