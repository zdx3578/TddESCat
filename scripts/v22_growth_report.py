"""Reconstruct search histories and game-cluster comparisons from public V22 evidence only."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from math import ceil, fsum
from pathlib import Path
from random import Random
from statistics import mean
import sys
from time import time_ns
import tomllib

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--run",type=Path)
    source.add_argument("--diagnostic",type=Path)
    parser.add_argument("--measured-tree",type=Path,default=ROOT,
                        help="Clean original checkout containing the receipt verifiers")
    parser.add_argument("--stage",choices=("public50","public300"))
    parser.add_argument("--controls",action="store_true")
    parser.add_argument("--output",required=True,type=Path)
    options = parser.parse_args()
    measured = options.measured_tree.resolve(strict=True)
    sys.path[:0] = [str(measured/"python/src"),str(measured),str(measured/"scripts")]

from scripts import v22_capabilities as cap, v22_chain_review as chain
from scripts import v22_growth_controls as controls, v22_growth_evidence as evidence
from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import require
from scripts.v14_public_prefix import read_public_file
from scripts.v22_unified_search import count_chains
from scripts.v22_search_experiments import summary as experiments
from scripts.v22_forks import select
from tests.bench.v22_transfer_evidence import verify_receipt_files


def interval(scores, *, seed=220526, repeats=10000):
    """Resample the game as one cluster, preserving all within-game dependence."""
    pairs = sorted((k,v) for k,v in scores.items() if v is not None)
    unavailable = sorted(k for k,v in scores.items() if v is None)
    n = len(pairs)
    result = dict(unit="game", seed=seed, games=n, missing=unavailable, replicates=0,
                  mean=None, worst=None, removed=None, without_largest=None, interval95=None, stable_gain=None)
    if not pairs:
        return result
    values = [v for k,v in pairs]
    result.update(mean=mean(values),worst=min(pairs,key=lambda t:t[1]))
    if n == 1:
        return result
    largest = max(pairs,key=lambda t:t[1])
    rng = Random(seed)
    samples = sorted(fsum(values[rng.randrange(n)] for _ in range(n))/n for _ in range(repeats))
    result.update(removed=largest,without_largest=mean(v for k,v in pairs if k != largest[0]),
                  replicates=repeats,interval95=[samples[ceil(0.025*repeats)-1],samples[ceil(0.975*repeats)-1]])
    return result


def score(counts, peer, *, first=False):
    prefix = ("first_port_" if first else "")+peer+"_"
    values = {k:counts.get(prefix+k,0) for k in ("both_right","both_wrong","improved","regressed",
              "added_correct","added_wrong","lost_correct","lost_wrong","both_missing")}
    denominator = sum(values.values())
    require(denominator == counts.get("independent" if first else "single_answer",0),
            "lost forecast opportunities")
    delta = values["improved"]-values["regressed"]
    full = delta+values["added_correct"]-values["lost_correct"]
    return dict(counts=values,common_net=delta,net=full,eligible=denominator,
                difference=full/denominator if denominator else None)


def step_of(row):
    return {field:row[field] for field in ("step","prefix","action","after_prefix")}


def align(left, right):
    """Never pair the suffix after either action or public observation diverges."""
    matched = 0
    if left["earlier"] or right["earlier"]:
        return dict(matched=0, stop="earlier_charges", hidden_equivalence=None)
    for a,b in zip(left["prefixes"],right["prefixes"]):
        require(a["step"] == b["step"] == matched+1, "noncontiguous public actions")
        reason = next((k for k in ("prefix","action","after_prefix") if a[k] != b[k]),None)
        if reason:
            return dict(matched=matched,stop=reason,step=matched+1,full=a,other=b,hidden_equivalence=None)
        matched += 1
    reason = "identical" if len(left["prefixes"]) == len(right["prefixes"]) else "end"
    return dict(matched=matched, stop=reason, hidden_equivalence=None)


def action_windows(rows):
    """Use only the frozen first endpoint and group all members of its obligation."""
    windows, paid, settled = [], set(), {}
    for offset in range(0,len(rows),5):
        counts = Counter()
        by_action, by_trigger, by_previous = {}, {}, {}
        part = rows[offset:offset+5]
        for row in part:
            arm = str(row["action"][0])
            units = by_action.setdefault(arm,Counter())
            units["actions"] += 1
            q = row.get("search_experiment")
            if not q or not q.get("binding"):
                units["no_bound_proposal"] += 1
                continue
            direction = by_trigger.setdefault(q["trigger"],Counter())
            if q["status"] == "shadow":
                require(not any(q[k] for k in ("ranked", "served", "changed", "changed_question"))
                        and q["result"] == "not_issued", "shadow candidate reached the arbiter")
                for totals in (counts, direction, units):
                    totals.update(bound=1, shadow=1)
                continue
            require(q["status"] == "proposal", "binding without a proposal or shadow")
            origin = None
            serving = bool(q["served"])
            local = Counter(bound=1, proposals=1, ranked=int(q["ranked"]),served=int(serving),
                            changed=int(q["changed"]),changed_question=int(q["changed_question"]))
            if q.get("companion"):
                require(serving and not q["ranked"] and not q["changed"] and not q["changed_question"],
                        "passive search changed competition")
                local["companion"] = 1
            if not serving:
                local["not_served"] = 1
            elif q["result"] == "unknown":
                local["truth_unavailable"] = 1
            else:
                key = q["problem"],q["confirmation"]
                if key in paid:
                    local["duplicate_confirmation"] = 1
                else:
                    paid.add(key)
                    actual, sites = q["actual"],q["sites"]
                    require(actual and len(sites) == len(actual) == len(set(sites))
                            and q["separation"] == "separate" and q["confirmation"]
                            and q["confirmation"] not in q["origins"]
                            and q["errors"] == [sum(v != a for a in actual) for v in q["values"]],
                            "missing, dependent or incomplete experiment membership")
                    error = q["errors"][0]
                    fallback = q["fallback"]
                    require((q["result"] == "supported") == (error == 0)
                            and q["peers"]["original"] == sum(v != q["reference"] for v in actual)
                            and q["peers"]["unchanged"] == sum(v != q["prior"] for v in actual)
                            and q["feedback"] == (None if fallback is None else
                                                  sum(v != fallback for v in actual)-error),
                            "changed reference or withdrawal comparison")
                    local.update(independent=1,correct=int(error==0),members=len(sites),wrong_members=error,
                                 single=int(len(q["values"])==1),multi_site=int(len(sites)>1),
                                 unchanged_group=int(q["peers"]["unchanged"]==0))
                    previous = q["previous"]
                    require((fallback is None) == (previous is None) == (q["path"] == "new"),
                            "unbound same-problem comparison")
                    local["withdrawn"] = int(q["withdrawn"] is not None)
                    local["retained"] = int(q["retained"] is not None)
                    if fallback is None:
                        local["same_problem_unavailable"] = 1
                    else:
                        # This changes the selected problem's first port only.
                        # Removing retention from the whole arbiter can change
                        # the problem or command too. That needs its own run.
                        local["same_problem_compared"] = 1
                        local["first_value_changed"] = int(q["values"][0] != fallback)
                        local["same_problem_"+evidence.comparison(error, q["feedback"]+error)] = 1
                        local["same_problem_net_members"] = q["feedback"]
                        prior = settled.get((q["problem"], previous["event"]))
                        if prior is None:
                            local["previous_unpriced"] = 1
                        else:
                            require(prior["binding"] == previous["binding"]
                                    and prior["confirmation"] != q["confirmation"]
                                    and q["binding"] != prior["binding"], "foreign previous grant")
                            origin = by_previous.setdefault(prior["trigger"],Counter())
                            linked = previous["event"] in q["sources"]
                            if q["path"] == "reuse":
                                require(linked and prior["retained"] == q["ports"][0], "unproved reuse")
                                local["reused_retained_port"] = 1
                            else:
                                require(q["path"] == "reproof", "unknown reproof path")
                                local["reproof_attempt"] = 1
                                local["reproved"] = int(linked and not error)
                            if prior["withdrawn"] is not None:
                                local["after_withdrawal"] = 1
                                local["after_withdrawal_correct"] = int(linked and not error)
                    settled[q["problem"],row["event"]] = q
            if origin is not None:
                origin.update(local)
            counts.update(local)
            direction.update(local)
            units.update(local)
        windows.append(dict(first=offset+1,last=offset+len(part),tail=len(part)<5,counts=counts,
                            by_trigger=by_trigger,by_previous_trigger=by_previous,by_issued_action=by_action))
    return windows


def usage(windows):
    measures = Counter()
    for window in windows:
        measures.update(window["counts"])
    n = measures["independent"]
    require(measures["bound"] == measures["proposals"]+measures["shadow"]
            and measures["proposals"] == measures["served"]+measures["not_served"]
            and n == measures["same_problem_unavailable"]+measures["same_problem_compared"],
            "missing proposal, shadow or fallback comparison")
    require(n+measures["truth_unavailable"]+measures["duplicate_confirmation"] == measures["served"],
            "lost served opportunities")
    return dict(counts=dict(measures),paid_accuracy=measures["correct"]/n if n else None,
                complete_coverage=None,fulfillment=None)


def requests_for_review(rows, states):
    """Keep a pointer to each real proposal, including unserved and superseded ones."""
    records = {}
    for s in states:
        key = s["family"],s["problem"]
        records[key] = dict(s,history=[])
    for row in rows:
        loc = evidence.locate(row)
        scope = row.get("unified_search",{})
        if scope.get("status") == "checked":
            for request in scope["queries"]:
                key = "evidence",request["problem"]
                records[key]["history"].append(dict(at=loc,request=request))
            key = "partition",scope["problem"]
            if key in records:
                records[key]["history"].append(dict(at=loc,**{k:scope.get(k) for k in
                    ("trigger","catalog","reason","witness","alternatives","published","chain","revoked",
                     "tested","prior_method","method","counts")}))
        proposal = row.get("search_experiment")
        if not proposal:
            continue
        for item in proposal["candidates"]:
            key = "experiment",item["problem"]
            choice = None
            if item["problem"] == proposal["problem"]:
                choice = {k:v for k,v in proposal.items() if k != "candidates"}
            records[key]["history"].append(dict(at=loc,candidate=item,choice=choice))
    require(all(record["history"] and record["history"][-1]["at"] == record["last"]
                for record in records.values()),"missing evidence for an open or closed demand")
    return list(records.values())


def directional_chains(rows, account):
    """One first paid pair per (problem, initiating trigger). Never add these to the primary count."""
    pairs, first = {}, {}
    for row in rows:
        q = row.get("search_experiment")
        if not q or not q.get("previous"):
            continue
        key = q["problem"]
        prior = account.independent.get((key, q["previous"]["event"]))
        later = account.independent.get((key, row["event"]))
        if not prior or not later or q["previous"]["binding"] != prior["binding"]:
            continue
        if (prior["trigger"] in ("failure","opportunity") and later["path"] == "reuse"
                and prior["issue"]["event"] in later["sources"] and prior["issue"]["step"] < row["step"]
                and prior["binding"] != later["binding"] and prior["confirmation"] != later["confirmation"]
                and prior["retained"] == later["ports"][0] and not prior["changed"] and not later["changed"]
                and prior["result"] == later["result"] == "supported" and later["peers"]["original"] > 0
                and later["feedback"] is not None and later["feedback"] > 0):
            pair = dict(first=prior, reuse=later)
            first.setdefault(key,pair)
            pairs.setdefault((key,prior["trigger"]),pair)
    require(first == account.chains, "different primary growth witnesses")
    return list(pairs.values())


def extension(name):
    """Only the analysis extension comes from this reader. Its base checks use the measured build."""
    from importlib.util import module_from_spec, spec_from_file_location

    require(name in ("value_continuity","growth_votes"),"unknown growth reader")
    spec = spec_from_file_location(name,ROOT/"scripts"/("v22_"+name+".py"))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def review_values(rows,public):
    return extension("value_continuity").analyze(rows,public)


def valuation_summary(reports):
    states, totals, followup = Counter(),Counter(),Counter()
    first, longest = {},0
    for r in reports:
        detail = r.get("valuation")
        if detail is None:
            states["not_reviewed"] += 1
            continue
        states[detail["status"]] += 1
        totals.update(detail["counts"])
        for key in ("first_mismatch","first_unpriced","first_blocked"):
            if detail[key]:
                first.setdefault(key,dict(game=r["game"],**detail[key]))
        for case in detail["cases"]:
            longest = max(longest,case["longest_unrecovered"])
            if case["first_unpriced"]:
                followup[case["after_unpriced"]] += 1
    return dict(states=states,counts=totals,first=first,after_unpriced=followup,longest_unrecovered=longest)


def admission_at(row, arb, plan, offers, active):
    """Re-rank one sealed round, holding the other seed questions fixed. Never pay a simulated vote."""
    from scripts.v21_permutation_routes import replay
    from scripts.v22_operational import action, digest
    from scripts.v22_search_experiments import probe_for

    paid = row["search_experiment"]
    choice = plan["choice"]
    key = probe_for(row["before"],choice)
    q = key["question"]
    actual = arb["source_replay"]["actual"]
    seeds = set(actual["seeds"])
    ranked = q in actual["eligible"]
    served = q in arb["served"]
    same = choice["command"] == list(row["action"])
    passive = paid.get("companion", False)
    if passive:
        from scripts.v22_search_experiments import passive_search
        require(passive_search(plan, arb), "unpaid passive search")
    sources = [o for o in offers if "search_probe" in o]
    require(plan["question"] == q and paid["seal"] == plan["seal"]
            and paid["offered"] == choice["command"]
            and all(paid[k]==choice[k] for k in ("binding","problem","trigger"))
            and len(sources)==1 and sources[0]["question"]==q and sources[0]["search_probe"]==key
            and list(action(sources[0]["action"]))==paid["offered"]
            and passive is plan.get("companion", False) and passive is (served and not ranked)
            and paid["ranked"] is ranked and paid["served"] is served and (not served or same),
            "unbound service round")
    original = replay(arb,offers,seeds,active,"actual",observed=actual)
    require(digest(original)==digest(actual) and actual["eligible"]==sorted(arb["ranking_ready"])
            and actual["choice"]=={k:arb["choice"][k] for k in ("question","action")},
            "unreproduced ranking")
    hypothetical = None
    counts = Counter(proposals=1,ranked=int(ranked),served=int(served),coincident=int(same and not served))
    if passive:
        counts["companion"] += 1
    if not ranked:
        require(active and q not in seeds and q not in active, "unexplained deferral outside an active round")
        counts["deferred"] += 1
        # Only a new legal visit could answer a changed permutation branch.
        altered = replay(arb,offers,seeds | {q},active,"actual",require_new_visit=True)
        require(q in altered["eligible"], "comparison did not admit the question")
        alternative = altered["choice"]
        changed = different = won = matching = None
        if alternative is None:
            counts["hypothetical_unknown"] += 1
        else:
            changed = alternative["action"] != original["choice"]["action"]
            different = alternative["question"] != original["choice"]["question"]
            won = alternative["question"] == q
            matching = list(action(alternative["action"])) == choice["command"]
            counts.update(hypothetical_change=int(changed),hypothetical_question=int(different),
                          hypothetical_win=int(won),hypothetical_matching=int(matching))
        hypothetical = dict(replay=digest(altered),choice=alternative,changed=changed,
                            changed_question=different,won=won,matching=matching,outcome=None)
    elif not served:
        counts["ranked_unserved"] += 1
    return counts, dict(step=row["step"],event=row["event"],command=row["command"],decision=row["decision"],
                        problem=paid["problem"],trigger=paid["trigger"],question=q,binding=paid["binding"],
                        offered=choice["command"],
                        round=arb["round"],active=sorted(active),origin=digest(original),seed=q in seeds,
                        propagated=q in actual["propagated"],priority=q in actual["priority"],
                        reopened=q in actual["reopened"],ranked=ranked,served=served,same_command=same,
                        winner=actual["choice"],hypothetical=hypothetical,**({"companion":True} if passive else {}))


def round_windows(rows, public, *, removals=False):
    """Follow outstanding questions across paid decisions, including steps without search trials."""
    from scripts.v22_operational import action

    replay = extension("growth_votes").Removals(public,rows) if removals else None
    pending, number = set(), 0
    totals, directions, trials, periods = Counter(), {}, [], []
    for offset in range(0,len(rows),5):
        counts = Counter()
        for i,row in enumerate(rows[offset:offset+5],offset+1):
            raw,_ = read_public_file(public,"decisions/"+row["command"]+".json")
            require(row["step"]==i and sha256(raw).hexdigest()==row["decision"], "changed round decision")
            data = json.loads(raw)
            arb = data.get("task_arbitration") or {}
            plan = data.get("search_experiment") or {}
            paid = row.get("search_experiment") or {}
            require(data["command_id"]==row["command"] and list(action(data["action"]))==list(row["action"])
                    and plan.get("status")==paid.get("status"), "different round dispatch")
            removal = replay.consume(row,data) if replay else None
            counts["actions"] += 1
            if "service_index" not in arb:
                require(plan.get("status")!="proposal", "missing round for proposal")
                counts["outside_round"] += 1
                continue
            offers = [o for o in arb["candidates"] if o["ready"]]
            questions = {o["question"] for o in offers}
            active = pending & questions
            number += int(not active)
            ready, served = set(arb["ready"]), set(arb["served"])
            pending = ready - served
            if phase := arb.get("phase_companion"):
                require(phase["source"]=="relation" and phase["reason"]=="test_phase_response"
                        and phase["action"]==data["action"] and phase["question"] in served
                        and phase["question"] not in arb["ranking_ready"], "invalid phase companion")
                questions.add(phase["question"])
                counts["phase_companion"] += 1
            require(arb["round"]==number and arb["choice"]["action"]==data["action"]
                    and served<=ready<=questions,
                    "different paid round or outstanding question")
            counts["continued_round" if active else "new_round"] += 1
            if plan.get("status")!="proposal":
                require(not any("search_probe" in o for o in arb["candidates"]), "unreported search proposal")
                counts["shadow" if plan.get("status")=="shadow" else "no_proposal"] += 1
                continue
            items, trial = admission_at(row,arb,plan,offers,active)
            if replay:
                require(removal is not None, "no removal disposition")
                trial["deletion"] = removal
                items["deletion_"+removal["stage"]] += 1
                if removal["stage"]!="unknown":
                    items["deletion_verified"] += 1
                    items["deletion_late_differs"] += int(removal["late"]!=removal["without"])
            directions.setdefault(trial["trigger"],Counter()).update(items)
            trials.append(trial)
            counts.update(items)
        periods.append(dict(first=offset+1,last=offset+counts["actions"],counts=dict(counts)))
        totals.update(counts)
    require(len(trials)==totals["proposals"]==totals["deferred"]+totals["ranked"]
            and totals["companion"]<=totals["deferred"] and totals["companion"]<=totals["served"]
            and totals["ranked"]+totals["companion"]==totals["served"]+totals["ranked_unserved"],
            "lost an admission stage")
    if replay:
        require(totals["deletion_verified"]+totals["deletion_unknown"]==len(trials),
                "incomplete removal history")
    return dict(scope="verified_rounds_conditional_on_other_seeds",trials=trials,counts=dict(totals),
                removals_checked=removals,removal_stop=replay.stop if replay else None,
                directions={k:dict(v) for k,v in directions.items()},windows=periods,
                unique_questions=len({t["question"] for t in trials}),
                unique_problems=len({t["problem"] for t in trials}),control_gain=None)


def analyze(rows, game, public, earlier=0, *, prices=False, ballots=False):
    account = evidence.Growth()
    periods = []
    for row in rows:
        account.ingest(row)
        if account.step%5 == 0:
            periods.append(account.close())
    if account.step%5:
        periods.append(account.close())
    growth = account.result()
    issued = action_windows(rows)
    accounting = usage(issued)
    require(accounting["counts"].get("independent",0) == growth["counts"].get("independent",0),
            "different first-port and service denominators")
    activity = experiments(rows)
    require(all(accounting["counts"].get(k,0) == activity.get("all_"+v,0) for k,v in
                (("proposals","proposed"),("bound","verified"),("ranked","ranked"),("served","served"))),
            "different proposal and arbiter denominators")
    rounds = round_windows(rows,public,removals=True) if ballots else None
    if rounds is not None:
        require(all(rounds["counts"].get(k,0)==accounting["counts"].get(k,0)
                    for k in ("proposals","ranked","served")), "changed paid service denominator")
    costs = count_chains(rows)
    peers = {k:score(growth["counts"],k) for k in evidence.PEERS}
    primary = {k:score(growth["counts"],k,first=True) for k in evidence.PEERS}
    return dict(game=game,public=str(public),selected=len(rows),earlier=earlier,
                charged=earlier+len(rows),windows=periods,growth=growth,search=costs,
                experiments=activity,rounds=rounds,single=peers,first_port=primary,
                demands=requests_for_review(rows,account.states.values()),recoveries=list(account.recoveries.values()),
                by_issued_action=issued,served=accounting,
                by_problem_direction=directional_chains(rows,account),
                valuation=review_values(rows,public) if prices else None,
                local=list(account.chains.values()),prefixes=[step_of(r) for r in rows])


def pool(reports):
    counts, search, trials, directions, recovered = (Counter() for _ in range(5))
    games = {}
    issues = {key:{} for key in ("by_trigger","by_previous_trigger","by_issued_action")}
    paid, problem_directions = Counter(), Counter()
    covered = [r["rounds"] for r in reports if r.get("rounds") is not None]
    require(not covered or len(covered)==len(reports),"partial round comparison")
    ballot_counts = Counter()
    for group in covered:
        ballot_counts.update(group["counts"])
        ballot_counts.update(unique_questions=group["unique_questions"],unique_problems=group["unique_problems"])
    for r in reports:
        g = r["game"]
        require(g not in games,"repeated game in a comparison group")
        games[g] = dict({k:r[k] for k in ("selected","earlier","charged","single","first_port")},
                        address=r.get("address"),growth=r["growth"],peak=r.get("peak"),
                        served=r["served"],search=r["search"])
        growth = r["growth"]
        for k in ("unique","actions","local_chains"):
            counts[k] += growth[k]
        counts.update(growth["counts"])
        directions.update(growth["causes"])
        problem_directions.update(p["first"]["trigger"] for p in r["by_problem_direction"])
        recovered.update(growth["recovery"])
        search.update(r["search"])
        trials.update(r["experiments"])
        paid.update(r["served"]["counts"])
        for window in r["by_issued_action"]:
            for key, table in issues.items():
                for label, counters in window[key].items():
                    table.setdefault(label, Counter()).update(counters)
    peer = {}
    for track in ("single","first_port"):
        peer[track] = {name:dict(pooled=score(counts,name,first=track=="first_port"),
                    by_game=interval({g:report[track][name]["difference"] for g,report in games.items()}))
                       for name in evidence.PEERS}
    return dict(games=games,counts=dict(counts),rounds=dict(ballot_counts) if covered else None,directions=dict(directions),recoveries=dict(recovered),
                service=dict(counts=dict(paid),**issues),problem_directions=dict(problem_directions),
                valuation=valuation_summary(reports),
                distribution=interval({g:game["growth"]["local_chains"] for g,game in games.items()}),
                search=dict(search),experiments=dict(trials),charged=sum(x["charged"] for x in games.values()),
                comparisons=peer,closure_rate=None,control_gain=None,stable_gain=None,
                first_recovery=next((dict(game=r["game"],**r["growth"]["first_recovery"]) for r in reports
                                     if r["growth"]["first_recovery"]),None),
                first_success=next((dict(game=r["game"],**r["growth"]["first_success"]) for r in reports
                                    if r["growth"]["first_success"]),None),
                first_unresolved=next((dict(game=r["game"],**r["growth"]["first_unresolved"]) for r in reports
                                       if r["growth"]["first_unresolved"]),None))


def compare(main, peer):
    other = {r["game"]:r for r in peer}
    require(len(other)==len(main)==len(peer) and set(other)=={r["game"] for r in main}, "unmatched public games")
    fields = ("used","restricted","served","independent","correct","local_chains","added_ns")
    matched = {}
    for r in main:
        g = r["game"]
        alternative = other[g]
        p = align(r, alternative)
        count = p["matched"]
        def measures(sample):
            require(len(sample["at"]) == sample["selected"], "missing paired opportunity")
            scoped = sample["at"][:count]
            return {k:sum(q[k] for q in scoped) for k in fields}
        matched[g] = dict(paired=p,full=measures(r),control=measures(alternative),
                          full_charged=r["charged"],control_charged=alternative["charged"])
    effects = {k:interval({game:(m["full"][k]-m["control"][k]) / m["paired"]["matched"]
                           if m["paired"]["matched"] else None for game,m in matched.items()}) for k in fields}
    return dict(games=matched,calibration="observable_prefix_only",control_gain=None,
                paired_actions=sum(v["paired"]["matched"] for v in matched.values()),
                unit="difference_per_paired_action_by_game",estimates=effects,
                selection_effect=None,hidden_equivalence=None)


def verify_summary(review,receipt):
    require(cap.digest(review["growth"])==cap.digest(receipt["growth"])
            and cap.digest(review["search"])==cap.digest(receipt["unified_search"])
            and cap.digest(review["experiments"])==cap.digest(receipt["search_experiment"])
            and cap.digest(review["windows"])==cap.digest([w["growth"] for w in receipt["windows"]]),
            "different growth evidence or altered windows")


def group_case(path, seal, game):
    case = path/"checks"/game
    status, row = chain.read(case,"status.json")
    require(row["game"]==game and row["status"]=="audited" and row["commit"]==seal["commit"],
            "wrong public ledger or failed attempt")
    receipt = row["receipts"]
    verify_receipt_files(case,seal,receipt)
    public,ledger = select(path,seal,row)
    require(not receipt["partial"] and len(ledger.rows)==receipt["actions"], "partial public receipt")
    _, prior = chain.read(case/"receipts","steps.json")
    require(len(prior)==len(ledger.rows), "incomplete persisted stream")
    for recorded,raw in zip(prior,ledger.rows,strict=True):
        for name in ("step","event","command","action","prefix","after_prefix","decision","search_experiment",
                     "unified_search"):
            require(cap.digest(recorded.get(name))==cap.digest(raw.get(name)), "search history changed in "+name)
    del prior
    paid = sum(q["charged_actions"] for q in row["original"]["attempts"] if not q["selected"])
    review = analyze(ledger.rows,game,public,paid,prices=True,ballots=True)
    verify_summary(review,receipt)
    verify_receipt_files(case,seal,receipt)
    require(file_digest(case/"status.json")==status, "case changed during recheck")
    review.update(status=status,authority=receipt["commitments"],last_prefix=ledger.prefix,peak=receipt["peak"])
    review["at"] = []
    completed = Counter(c["reuse"]["issue"]["step"] for c in review["local"])
    observed = set()
    for r in ledger.rows:
        counts = r.get("unified_search",{}).get("counts",{})
        proposal = r.get("search_experiment") or {}
        key = proposal.get("problem"), proposal.get("confirmation")
        paid = proposal.get("result") in ("supported","refuted") and key not in observed
        if paid:
            observed.add(key)
        review["at"].append(dict(used=counts.get("applied",0),restricted=counts.get("restricted",0),
                           served=int(bool(proposal.get("served"))), independent=int(paid),
                           correct=int(paid and proposal["result"] == "supported"),
                           local_chains=completed[r["step"]],added_ns=counts.get("added_ns",0)))
    require(len(observed) == review["growth"]["counts"].get("independent",0),"lost paired receipt")
    return review


def registration(root, stage, compare_controls):
    from scripts import v22_autonomous_growth as schedule
    stamp, reg = chain.read(root, "registration.json")
    _, status = chain.read(root, "status.json")
    build = reg["build"]
    require(stage in ("public50", "public300") and (not compare_controls or stage == "public50"),
            "wrong public horizon")
    require(status["registration"] == stamp and status["build"] == build
            and reg["verifier"]["dirty"] is False and reg["verifier"]["commit"] == build
            and len(build) == 40 and cap.git("rev-parse","HEAD").decode().strip() == build
            and cap.git("rev-parse",build+"^{tree}").decode().strip() == reg["tree"]
            and Path(reg["root"]) == cap.ROOT and not cap.git("status","--porcelain")
            and status["formal_acceptance"] is False and reg["registered_ns"] < status["started_ns"],
            "mismatched registration or source checkout")
    config = cap.git("show",build+":config/v22_autonomous_growth.toml")
    require(sha256(config).hexdigest() == reg["settings_sha256"] and schedule.settings() == reg["settings"]
            == tomllib.loads(config.decode()) and reg["profile"] == file_digest(schedule.main.PROFILE)
            and reg["games"] == chain.settings(build)["games"], "settings differ from registered build")
    papers = Path(reg["commands"]["review"][8])
    bundle = Path(reg["bundle"])
    require(reg["plan"] == schedule.PLAN and reg["articles"] == {
        str(n):file_digest(schedule.reference(papers,n)) for n in schedule.REFERENCES}
        == {str(k):v for k,v in schedule.REFERENCES.items()} and
        reg["public_files"] == file_digest(bundle/"offline_public_games_manifest.json"), "changed public inputs")
    planned = schedule.commands(root, bundle, papers, build, reg["jobs"], reg.get("dispatch_plan"))
    # Resolve a symlinked Python executable but keep every argv field in its original spelling.
    require(Path(reg["native"]).samefile(sys.executable), "different runtime")
    for key in planned:
        require(Path(reg["commands"][key][0]).samefile(sys.executable), "foreign launch executable")
        planned[key][0] = reg["commands"][key][0]
    require(list(planned) == reg["order"] and planned == reg["commands"], "changed stage arguments")
    waves = controls.waves(reg["games"],reg["settings"])
    require(reg["schedule"] == waves and [list(w) for w in waves] == reg["control_order"],
            "unregistered comparison order")
    through = "review" if compare_controls else stage
    names = reg["order"][:reg["order"].index(through)+1]
    roots = [root/n for n in names if n in chain.ORDER]
    stages = chain.sequence(build, roots)
    require(stages == status["stages"][:len(stages)],"unsealed stage or changed prefix")
    spans = {s["stage"]:(s["start"],s["end"]) for s in stages}
    last = status["started_ns"]
    for name in names:
        _, cmd = chain.read(root,name+".command.json",status["commands"][name])
        require(cmd["returncode"] == 0 and cmd["argv"] == planned[name] and last < cmd["start_ns"] < cmd["end_ns"]
                and file_digest(root/(name+".log")) == cmd["log"], "failed, overlapping or altered stage")
        if name in schedule.main.PUBLIC:
            schedule.check_queue(root/name, reg["games"], reg.get("dispatch_plan"))
        if name in spans:
            begin,end = spans[name]
            require(cmd["start_ns"] <= begin < end <= cmd["end_ns"], "outside registered command time")
        last = cmd["end_ns"]
    if compare_controls:
        _, reviewed = chain.read(root/"review","review.json",status["review"])
        require(status["complete"] is True and status["ended_ns"] > last and set(status["controls"]) == set(controls.MODES)
                and reviewed["build"] == build and reviewed["sealed_chain_complete"] is True and not reviewed["pending"]
                and reviewed["formal_acceptance"] is False, "incomplete controls or unsealed review")
    return dict(registration=stamp,build=build,stages=stages,games=reg["games"],last=last,
                controls=status["controls"] if compare_controls else {},
                commands={k:status["commands"][k] for k in names})


def control_seal(path, mode, identity, main):
    _, record = chain.read(path, "status.json",identity["controls"][mode])
    _, manifest = chain.read(path,"manifest.json",record["manifest"])
    expected = dict(control=mode,registration=identity["registration"],formal=False)
    require(record["complete"] is True and record["stage"] == "comparison"
            and identity["last"] < record["started_ns"] < record["ended_ns"]
            and record["research"] == manifest["research"] == expected and manifest["stage"] == "public50",
            "changed comparison group")
    controls.validate_peer(main,manifest["launch"],mode)
    return manifest["launch"]


def collection(path, seal):
    from scripts.v22_collection_io import CollectionPublication
    _, status = chain.read(path,"status.json")
    summary = status["summary"]
    _, launch = chain.read(path/"captures","collection-start.json")
    require(status["complete"] is True and launch == seal, "incomplete or changed opening")
    for name,key in (("collection-evidence","collection_evidence"),("review-latency","review_latency"),
                     ("health","step_health")):
        require(read_public_file(path,"checks/"+name+".json",digest=True)[0] == summary[key],
                "changed collection artifact "+name)
    # Stream large status records once to verify the three archived copies.
    rows = (chain.read(path/"checks"/g,"status.json")[1] for g in seal["games"])
    publication = CollectionPublication(path,seal,rows)
    publication.closing(path/"captures",seal)
    closed = publication.read_batch()
    require(closed["charged_actions"] == summary["actual"] and closed["actions"] == summary["selected"]
            and summary["games"] == len(seal["games"]), "wrong closing charges")
    return publication.statuses,summary


def group(path, seal, games, out):
    require(seal["games"] == games and len(games) == len(set(games)) == 25, "changed public game set")
    statuses,summary = collection(path,seal)
    out.mkdir()
    reports = []
    for game in games:
        r = group_case(path,seal,game)
        require(r["status"] == statuses[game], "different published game report")
        address = chain.write(out,game+".json",r)
        print(out.name, game, r["selected"], address, flush=True)
        reports.append(dict({k:r[k] for k in ("game","selected","earlier","charged","single","first_port","growth",
                                  "search","experiments","prefixes","at","served","peak","by_issued_action",
                                  "by_problem_direction","valuation")},address=address))
        del r
    require(summary["actual"] == sum(r["charged"] for r in reports) and
            summary["selected"] == sum(r["selected"] for r in reports), "different game totals")
    return reports


def decisions(summary):
    counts = summary["counts"]
    return dict(registered_primary="independently_confirmed_local_chains",
                observed_local=counts["local_chains"],directions=summary["directions"],
                observed_recoveries=summary["recoveries"],problem_directions=summary["problem_directions"],
                missing_directions=[t for t in ("failure","opportunity") if not summary["problem_directions"].get(t)],
                earliest_order="registration_within_group_then_event_sequence",
                first_recovery=summary.get("first_recovery"),independent_baseline_repeat=None,
                human_review=["consumer_coverage","changed_command_forks","independent_repeat",
                              "protection_cost_and_transfer"],
                control_gain=None,stable_gain=None,long_term_exit=None)


def examine(root,stage,compare_controls,out):
    identity = registration(root,stage,compare_controls)
    _, manifest = chain.read(root/stage, "manifest.json",
                             next(r["manifest"] for r in identity["stages"] if r["stage"] == stage))
    main = manifest["launch"]
    output = dict(stage=stage,run=str(root),identity=identity,groups={},comparisons={})
    full = group(root/stage,main,identity["games"],out/"full")
    output["groups"]["full"] = pool(full)
    output["review"] = decisions(output["groups"]["full"])
    for mode in identity["controls"]:
        path = root/"controls"/mode
        launch = control_seal(path,mode,identity,main)
        peer = group(path,launch,identity["games"],out/mode)
        output["groups"][mode] = pool(peer)
        output["comparisons"][mode] = compare(full,peer)
    require(registration(root,stage,compare_controls) == identity, "source changed during reconstruction")
    return output


def diagnostic(public, out):
    from scripts.v22_receipts import inspect
    before = read_public_file(public,"learning/session.json")[0]
    session = json.loads(before)
    require(session["unified_search_version"] == 2 and session["frozen"] is False
            and session["search_experiment_mode"] == session["unified_search_mode"], "not a live diagnostic")
    receipt = inspect(public, out/"rechecked", require_projections=True, require_native=True)
    _, rows = chain.read(out/"rechecked","steps.json")
    review = analyze(rows,receipt["game"],public,prices=True,ballots=True)
    verify_summary(review,receipt)
    require(read_public_file(public,"learning/session.json")[0] == before, "changed session")
    return dict(stage="diagnostic",mode=session["unified_search_mode"],session=sha256(before).hexdigest(),
                result=review,commitments=receipt["commitments"],control_gain=None)


def reader_identity(strict):
    """Pin the external reader independently from the measured package and its verifiers."""
    build = cap.git("-C",str(ROOT),"rev-parse","HEAD").decode().strip()
    sources = {name:file_digest(ROOT/"scripts"/name)
               for name in ("v22_growth_report.py","v22_value_continuity.py","v22_growth_votes.py")}
    digest = sources["v22_growth_report.py"]
    modified = any(d != sha256(cap.git("-C",str(ROOT),"show",build+":scripts/"+name)).hexdigest()
                   for name,d in sources.items())
    if strict:
        require(not modified, "uncommitted growth reader")
    return dict(reader_build=build,reader=digest,reader_modified=modified,sources=sources,
                verifier_build=cap.git("rev-parse","HEAD").decode().strip(),verifier_root=str(cap.ROOT))


def run(args):
    source = (args.run or args.diagnostic).resolve(strict=True)
    destination = args.output.resolve()
    require(getattr(args,"measured_tree",cap.ROOT).resolve(strict=True) == cap.ROOT,
            "wrong verifier tree, invoke the reader by its file path")
    reject = [ROOT,cap.ROOT,source]
    if args.run:
        _, plan = chain.read(source,"registration.json")
        reject.extend([Path(plan["bundle"]),Path(plan["commands"]["review"][8])])
    else:
        require(not args.controls and not args.stage, "diagnostic cannot be a public batch")
    require(all(not destination.is_relative_to(root) for root in reject), "use a separate review directory")
    reader_seal = reader_identity(bool(args.run))
    start = time_ns()
    destination.mkdir(parents=True,exist_ok=False)
    report = (examine(source,args.stage or "public50",args.controls,destination)
              if args.run else diagnostic(source,destination))
    require(reader_identity(bool(args.run)) == reader_seal, "reader or verifier changed during review")
    report.update(schema=2,**reader_seal,
                  started_ns=start,ended_ns=time_ns(),formal_acceptance=False)
    digest = chain.write(destination,"growth.json",report)
    print(destination/"growth.json",digest)
    return report


if __name__ == "__main__":
    run(options)
