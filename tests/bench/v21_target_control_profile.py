"""Aggregate only sealed observations, preserving distinct openings and repeated role queries separately."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_target_control_check as check
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_protocol import digest, require, save


def confirm(outcome, members, final, multiplicity):
    answer = outcome["answer"]
    if outcome["status"] != "comparable":
        require("proof" not in outcome and not answer.get("strict", 0), "unknown member credited")
        return
    proof = outcome["proof"]
    raw = [members[i] for i in proof["atoms"]]
    attained = {i for i, (b, move, rival) in enumerate(raw) if move == b}
    opposed = {i for i, (b, move, rival) in enumerate(raw) if rival == b}
    n = len(raw)
    position = proof["relation"]
    entry = final["queries"][position]
    verdict = final["symbols"][position]
    require(entry == [n, len(attained), int(not opposed)]
            and (verdict == "5") == bool(answer["strict"]) == (not opposed and len(attained) == n)
            and len(attained & opposed) == answer["shared_sites"]
            and bool(answer["joint"]) == (verdict == "5" and bool(answer["exact"])),
            "actual common state differs")
    multiplicity[position] += 1


def counters(measurement):
    status = measurement["status"]
    return Counter(questions=1, nominated=int(status != "unresolved"), comparable=int(status == "comparable"),
                   strict=measurement["answer"].get("strict", 0), joint=measurement["answer"].get("joint", 0),
                   reached=measurement["answer"].get("reached", 0))


def run(root, destination):
    frozen = read(root/"frozen"/"frozen.json")
    verify = read(root/"verified.json")
    final = read(root/"audit"/"summary.json")
    require(final["verified"] == digest(root/"verified.json") and verify["frozen"] == digest(root/"frozen"/"frozen.json")
            and frozen["proposals"] == digest(root/"queries"/"index.json")
            and read(root/"queries"/"index.json")["artifact"] == digest(root/"queries"/"questions.jsonl.gz")
            and frozen["files"]["agenda.jsonl.gz"] == digest(root/"frozen"/"agenda.jsonl.gz")
            and final["evidence"] == digest(root/"audit"/"outcomes.jsonl.gz")
            and final["native"]["artifact"] == digest(root/"audit"/"observed.json"), "changed interventions")
    verified = read(root/"audit"/"observed.json")
    triples = check.verify_member_file(verified["members"])
    check.verify_group_file(verified["goals"])
    destination.mkdir(parents=True)
    totals, metrics, firsts = Counter(), defaultdict(Counter), {}
    multiplicity = Counter()
    paths = (root/"queries"/"questions.jsonl.gz", root/"frozen"/"agenda.jsonl.gz", root/"audit"/"outcomes.jsonl.gz")
    changes = destination/"nominations.jsonl.gz"
    with writer(changes) as emit:
        for entry, plan, settled in zip(*map(records, paths), strict=True):
            totals["prefixes"] += 1
            require((entry["game"], entry["step"], entry["prefix"], stamp(plan)) ==
                    (settled["game"], settled["step"], settled["prefix"], settled["plan"]), "mixed prefix")
            counts = Counter()
            by_command = {}
            for query, claim, row in zip(entry["queries"], plan["answers"], settled["observations"], strict=True):
                kind, result = row["kind"], row["observation"]
                confirm(result, triples, verified["goals"], multiplicity)
                if kind == "fixed":
                    confirm(row["local"], triples, verified["goals"], multiplicity)
                else:
                    c = counters(result)
                    counts.update(c)
                    command = tuple(claim["command"] or [])
                    if command:
                        group = by_command.setdefault(command, Counter())
                        group.update(c)
                if claim["reason"] not in ("literal", "translated", "palette"):
                    continue
                selected = next(x for x in query["extra"] if x["command"] == claim["command"] and
                                "rejected" not in x)
                lane = "fixed" if kind == "fixed" else "new"
                tally = counters(result)
                label = "prior_command" if selected["prior"] else "new_command"
                for bucket in (lane, lane+"."+label, lane+"."+kind+"."+claim["reason"],
                               lane+"."+entry["game"], lane+".physical."+row.get("physical", "new_with_old")):
                    metrics[bucket].update(tally)
                order = "unresolved" if not tally["comparable"] else "success" if tally["strict"] else "failure"
                firsts.setdefault(lane+"."+order, [entry["game"], entry["step"], kind, claim["command"]])
                emit(dict(game=entry["game"], step=entry["step"], purpose=row["purpose"], kind=kind,
                          method=claim["reason"], fixed_comparable=bool(row.get("old_comparable")),
                          prior_problem=any(r["kind"] == "fixed" for r in entry["queries"]),
                          command=selected["command"], prior=selected["prior"], supporting=selected["source"],
                          mapping=selected["offset"], explicit=claim["strict"], status=result["status"],
                          metrics=tally, first_missed=result.get("first_missed"),
                          first_rival=result.get("first_rival"), active=result.get("active")))
            totals.update({"openings_"+k: int(v > 0) for k, v in counts.items()})
            totals.update({"relations_"+k: v for k, v in counts.items()})
            for evidence in by_command.values():
                totals.update({"pairs_"+k: int(v > 0) for k, v in evidence.items()})
    require({str(k): n for k, n in multiplicity.items()} == verified["multiplicity"]
            and totals["relations_questions"] == final["groups"]["new"]["goals"]
            and totals["relations_strict"] == final["groups"]["new"]["strict"]
            and metrics["new"]["questions"] == final["groups"]["new.history"]["goals"],
            "different multiplicity")
    result = dict(summary=digest(root/"audit"/"summary.json"), code=digest(Path(__file__)),
                  changes=digest(changes), first=firsts, metrics=metrics, generation=totals)
    save(destination/"summary.json", result)
    print(totals, digest(destination/"summary.json"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    run(options.root, options.output)
