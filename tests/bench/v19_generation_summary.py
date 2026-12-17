"""Join same-head native reports and recompute all generation denominators.

python -m tests.bench.v19_generation_summary DIRECTORY NAME RUN OUTPUT
NAME denotes NAME-cost, -source, -health, -domains (and optional -contrast,
-readings) JSON reports. RUN denotes the RUN-verified.json terminal receipt.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(message)


def counts_for_sources(observed, rows):
    totals, seen = Counter(), set()
    for i, (claim, row) in enumerate(zip(observed, rows, strict=True), 1):
        require(row["step"] == i and row["group"] == claim["confirmation_group"]
                and row["event"] == claim["event"] and row["event"] not in seen, "Source order or identity")
        seen.add(row["event"])
        require(all(type(v) is int and v >= 0 for v in row["actual"].values())
                and set(row["actual"]) <= {"overlap", "separate", "unknown"}
                and sum(row["actual"].values()) == claim["queries"], "Invalid source counts")
        totals.update(row["actual"])
    return totals


def ledger(counts):
    require(all(type(counts[k]) is int and counts[k] >= 0 for k in
                ("due", "verified", "inconclusive", "violated"))
            and counts["due"] == sum(counts[k] for k in ("verified","inconclusive","violated"))
            and not counts["violated"], "Incomplete or violated checks")


def combine(source, name, run):
    refs = {}
    def load(suffix):
        filename = (run if suffix == "verified" else name) + "-" + suffix + ".json"
        data = (source / filename).read_bytes()
        refs[filename] = sha256(data).hexdigest()
        return json.loads(data)
    end, health, counts, reads, domains = map(load, ["verified", "health", "cost", "source", "domains"])
    through = end["through"]
    require(end["provenance"]["implementation_commit"] == domains["build"] == health["implementation"]
            and health["through"] == through and through["manifest"] == counts["manifest"]
            and domains["origin"]["manifest"] == through["manifest"]
            and refs[run+"-verified.json"] == health["terminal_sha256"], "Mixed execution")
    observed = counts["actions"]
    n = len(observed)
    require(health["ordinary"] == domains["ordinary"] == reads["actions"] == n ==
            counts["profiled_actions"] == counts["confirmed_at_snapshot"] == end["ordinary_action_budget"],
            "Incomplete sequence")
    require(n and counts_for_sources(observed,reads["steps"]) == Counter(reads["totals"]["actual"])
            and observed[-1]["event"] == through["event"], "Mismatched source ledger")
    require(health["status"] == "verified" and health["service"]["on_duty"] and not health["backlog"]["pending"]
            and len(health["windows"]) == (n+4)//5, "Unfinished inspection")
    residuals, reader = Counter(), Counter()
    for k,w in enumerate(health["windows"]):
        require((w["start"],w["end"]) == (5*k+1,min(n,5*k+5)), "Window coverage")
        ledger(w["terminal_residuals"])
        ledger(w["structural"])
        residuals.update(w["terminal_residuals"])
        reader.update({key:w["reader"][key] for key in ("requests","executions")})
    for checks in (health["structural"], health["rechecked"], residuals):
        ledger(checks)
    x = counts["execution"]
    work, compare, increments, stages, checkpoints = (Counter() for _ in range(5))
    details, programs = [], Counter()
    for i, (r,s) in enumerate(zip(observed,reads["steps"],strict=True),1):
        gen = Counter(r["generation"]["counts"])
        votes = list(r["scalar_ranking"]["competition"])
        if r["scalar_supplement"]:
            # The compact cost report retains counts only for extra coordinate votes.
            file = source / run / domains["game"] / "public" / "decisions" / (r["event"].rsplit("-",1)[1]+".json")
            blob = file.read_bytes()
            require(sha256(blob).hexdigest()==r["decision_sha256"], "Supplement digest")
            votes.extend(json.loads(blob)["scalar_supplement"]["work"]["competition"])
        raw = [a for v in votes for a in v["attempts"]]
        action = r["action"]
        key = [action["id"],action.get("x",-1),action.get("y",-1)]
        require(sum(v["action"] == key for v in votes)==1, "No unique chosen program scope")
        for v in votes:
            picked = v["action"] == key
            live = sum(g["programs"] for g in v["attempts"] if g["active"])
            p = v.get("projection", {})
            reused = p.get("transferred", 0)
            require(p.get("programs",0) == live and type(reused) is int and 0 <= reused <= live,
                    "Unaccounted program or transfer")
            programs["candidate"] += live
            programs["transferred"] += reused
            programs["selected" if picked else "outside_action"] += live
            if picked:
                programs["selected_transfers"] += reused
                programs["selected_forms"] += sum(g["demand"]["forms"] for g in v["attempts"] if g["demand"])
        require(all(sum(g[k] for g in raw)==gen[k] for k in ("attempted","active","dormant","withdrawn"))
                and gen["active"] == gen["bodies"]+sum(g["aliases"] for g in raw)
                and gen["attempted"] == gen["active"]+gen["dormant"]+gen["withdrawn"]
                and gen["selected"] == r["queries"] == sum(s["actual"].values())
                and not gen["absolute_error"] and gen["physical_probes"] <= gen["probes"], "Generation ledger")
        work.update(gen)
        compare.update({k:v for k,v in r["comparison"].items() if type(v) is int})
        cid = r["event"].rsplit("-",1)[-1]
        times = x["stage_ns"][cid]
        stages.update(times)
        ck = r["checkpoints"]["source_semantics"]
        inc = ck["incremental"]
        require(sum(inc[k] for k in ("new_slots","changed_slots","unchanged_slots")) == ck["examined"],
                "Checkpoint count mismatch")
        increments.update({k:v for k,v in inc.items() if type(v) is int})
        for phase, c in r["checkpoints"].items():
            if isinstance(c,dict) and c.get("examined") is not None:
                checkpoints.update({phase+"_examined":c["examined"],
                                    phase+"_walk_ns":c["reported_stages_ns"]["walk_and_evidence_refs_ns"]})
        details.append(dict(i=i, action=r["action"], generation={k:gen[k] for k in
            ("avoided_combinations","attempted","dormant","active","bodies","selected","selected_count",
             "absent_active","tested_conditions","different_conditions","physical_probes","probes")},
            count=r["families"].get("count",0), verdicts=r["statuses"], origin=s["actual"],
            unresolved_sets=s["unknown_sets"], source_examined=ck["examined"], settle_ns=times["settle_queries"]))
    require(compare["evaluations"]+compare["same"] == 2*compare["pairs"], "Semantic recovery count")
    require(sum(reads["totals"]["actual"].values())==work["selected"]==counts["queries"],
            "Missing classification")
    digest = dict(implementation=domains["build"],game=domains["game"],through=through,config=health["config"],
        checker=health["checker"],host=health["host"], files=refs, ordinary=n,state=end["state"],win=end["win"],
        progress=end["progress"], work=work, programs=programs, comparison=compare, source=reads["totals"]["actual"],
        reasons=counts["group_evidence"]["direct_read_reasons"], unresolved=reads["totals"]["unknown_origins"],
        service=reads["totals"]["ordinary"], reader=reader, controls=domains["controls"],
        control_opportunities=domains["control_opportunities"],
        work_counters=x["work"], increments=increments, checkpoints=checkpoints, stage_ns=stages,
        structural=health["structural"],rechecked=health["rechecked"],terminal_residuals=residuals,
        sampling=health["sampling"],backlog=health["backlog"],windows=len(health["windows"]),
        rotation_checks=health["service"]["rotation_checks"],
        rechecks_after_route=sum(w["subsequent_recheck"] is True for w in health["computation_windows"]),
        cold_seconds=end["cold_seconds"],public_bytes=end["cost"]["stored_public_bytes"],
        solver=end["cost"]["solver_usage"],details=details, review_methods=counts.get("review_methods"))
    if (source / (name+"-contrast.json")).exists():
        original, revived = load("contrast"), load("readings")
        require(original["prefix"]["ordinary"]==n and all(s["after"]["event"]==r["event"] and
                s["after"]["decision"]==r["decision_sha256"] for s,r in zip(original["steps"],observed,strict=True))
                and not original["prefix"]["changed_commands"] and not original["prefix"]["changed_observations"]
                and not original["totals"]["lost"] and not original["totals"]["added"]
                and 1 <= revived["step"] <= n
                and revived["decisions"][-1] == observed[revived["step"]-1]["decision_sha256"]
                and not revived["still_missing"] and not revived["formerly_present_now_missing"],"Readout divergence")
        digest.update(projections=original["totals"],branches=original["branch_totals"],prefix=original["prefix"],
                      reopened=len(revived["missing"]))
    return digest


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("name")
    p.add_argument("run")
    p.add_argument("destination",type=Path)
    args = p.parse_args()
    d = combine(args.source, args.name, args.run)
    with args.destination.open("x") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print(d["game"], d["ordinary"], d["work"]["attempted"], d["work"]["selected"])
