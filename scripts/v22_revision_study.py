"""Frozen historical method study and same-build method accounting."""
from collections import Counter
import gzip
import json
import subprocess
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_generated_methods import MethodReview, method_totals
from scripts.v22_operational import digest, require
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment
from tests.bench.v21_common_online import classify
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_task_cut import archive


def independent_ablation(ledger, plan, result):
    """Withhold the entire ancestral method, including equivalent live names."""
    chosen = next((c for c in plan["calls"] if c["generation"] > 1), None)
    if chosen is None:
        require(result is None, "withdrawal without a descendant")
        return False
    methods = ledger.library.methods
    ancestor = chosen["method"]
    while methods[ancestor]["parent"] is not None:
        ancestor = methods[ancestor]["parent"]
    blocked = {k for k, m in methods.items() if m["definition"] == methods[ancestor]["definition"]}
    disabled = sorted(blocked)
    for key, row in methods.items():
        if row["parent"] in blocked:
            blocked.add(key)
    remaining = [c for c in plan["calls"] if c["method"] not in blocked]
    require(result and result["reader"] == chosen["id"] and result["child"] == chosen["method"]
            and result["disabled"] == disabled and result["removed"] == len(plan["calls"])-len(remaining) > 0
            and result["retained"] == len(remaining) and result["before"] == plan["seal"]
            and result["after"] != result["before"], "incomplete revision ablation")
    return True


def replay_game(game, source, transact, trace):
    ledger, renamed = MethodReview(), MethodReview()
    readings = []
    costs = Counter()
    prior = before = None
    inspected = False
    for i, row in enumerate(archive(game, source)):
        cmd = row["action"]
        response = dict(game_id=game, guid=source) | row["response"]
        event = digest([source, i])
        if not cmd[0]:
            ready = transact(dict(op="start", fresh=i == 0, event=event, frame=response["frame"][-1]))
            require(ready == dict(ready=event), "missing cold start or crossed archive")
        else:
            require(prior and cmd[0] in prior["available_actions"], "unavailable method command")
            # Do not send labels, game, level, posterior phase count, deadline
            # or a failure marker in the generation request.
            answer = transact(dict(op="issue", command=cmd, sequence=i))
            plan = answer["plan"]
            expected = ledger.forecast(i, before, cmd, prior["frame"][-1])
            require(expected == plan, "method changed the pre-action domain")
            if not inspected:
                inspected = independent_ablation(ledger, plan, answer["withdrawal"])
            else:
                require(answer["withdrawal"] is None, "repeated ablation")
            continuous = classify(prior, {"action": {"id": cmd[0]}}, response) == "continuous"
            # This older corpus identifies paid command receipts only. No
            # confirmation or independence across games is inferred from it.
            reply = transact(dict(op="close", event=event, group=event, boundary=continuous,
                                  frame=response["frame"][-1]))
            start = perf_counter_ns()
            report = ledger.verify(i, before, event, event, cmd, prior["frame"][-1],
                                   response["frame"], continuous, plan, reply["receipt"])
            alt_plan, alt_payment = renamed.simulate(i, str(i-1), str(i), str(i), cmd,
                                                     prior["frame"][-1], response["frame"], continuous)
            def outputs(issue, paid):
                return ([tuple(c[k] for k in ("generation", "purpose", "inputs", "expected", "members"))
                         for c in issue["calls"]],
                        [(x["origin"], x["ports"], x["unseen"], x["new_role"]) for x in paid["repairs"]],
                        [(x["generation"], x["status"]) for x in paid["publications"]])
            require(outputs(alt_plan, alt_payment) == outputs(plan, reply["receipt"]),
                    "origin labels changed a method decision")
            costs["renamed_checks"] += 1
            readings.append(report)
            costs["independent_settlement_ns"] += perf_counter_ns()-start
            costs.update(reply["paid"])
            for key in ("freeze_ns", "freeze_bytes", "withdrawal_ns"):
                costs[key] += answer[key]
            print(json.dumps(dict(event=event, issue=answer, closed=reply, checked=report),
                             separators=(",", ":")), file=trace)
        prior, before = response, event
    check = transact(dict(op="end"))
    require(check["verified"] and len(readings) == 50, "open proof or incomplete archive")
    costs["restore_ns"] += check["restore_ns"]
    costs["ablations"] = int(inspected)
    return readings, costs


def revision_trials(ctx, pop):
    root = ctx.output/"revisions"
    root.mkdir()
    command = julia_command(ROOT, ctx.runtime, "-O0", str(ROOT/"scripts/v22_revision_trials.jl"))
    cases = pop["captures"]
    registration = dict(command=command, captures=cases, source=pop["archive"], scope="paid_receipts_only",
                        answers="raw_frames_after_issue", reset_per_capture=True, authority="pure_calculation")
    save(root/"frozen.json", registration)
    seal = file_digest(root/"frozen.json")
    games, detail = {}, {}
    book = root/"review.jsonl.gz"
    with (root/"kernel.log").open("xb") as log, gzip.open(book, "xt", encoding="utf-8") as trace:
        with subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=log, env=julia_environment(ctx.runtime)) as proc:
            with watch_resources(root, proc.pid, "method-replay"):
                with proc.stdin as send:
                    def transact(row):
                        msg = json.dumps(row, separators=(",", ":")).encode()+b"\n"
                        send.write(msg)
                        send.flush()
                        output = proc.stdout.readline()
                        require(output, "missing native revision response")
                        service.update(sent=len(msg), received=len(output))
                        return json.loads(output)

                    for game, source in sorted(cases.items()):
                        service = Counter()
                        rows, costs = replay_game(game, source, transact, trace)
                        games[game] = rows
                        detail[game] = costs+service
                require(not proc.stdout.read() and proc.wait() == 0, "native method replay failed")
    require(pop == population() and seal == file_digest(root/"frozen.json"), "changed method population")
    metrics = method_totals(games)
    totals = metrics["totals"]
    costs = sum(detail.values(), Counter())
    require(len(games) == 25 and totals["payments"] == 1250 and totals["published"] > 0
            and totals["used"] and totals["unseen"] and totals["revised"]
            and totals["successor"] and costs["ablations"] and costs["requests"],
            "missing observed generational link")
    report = dict(scope=registration["scope"], seal=seal, trace=file_digest(book),
                  metrics=metrics, costs=detail, total_cost=costs,
                  without_macros="closed_set_of_observed_rules", automatic_promotion=False)
    save(root/"report.json", report)
    return dict(totals=totals, ablations=costs["ablations"], report=file_digest(root/"report.json"),
                scope=registration["scope"], control=False)


def verified_methods(receipt, stored, actual):
    """Recheck the selected physical attempt before any cross-game aggregation."""
    from scripts.v22_generated_methods import checked_counts

    def signature(rows):
        return [(r["event"], r.get("generated_methods")) for r in rows]

    require(receipt["actions"] == len(stored) == len(actual) == len({r["event"] for r in actual})
            and digest(signature(stored)) == digest(signature(actual)), "changed method transfer ledger")
    counts = sum((Counter(r.get("generated_methods", {})) for r in actual), Counter())
    require(digest(counts) == digest(receipt["generated_methods"]), "inconsistent method transfer population")
    return checked_counts(counts)


def target_methods(public, dossier, receipt):
    """Independent accounting on the same-build cold or sealed branch."""
    from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_check
    from scripts.v22_generated_methods import review_method_payment
    from tests.bench.v21_common_online import binding
    from tests.bench.v22_transfer_receipts import signed

    review = MethodReview()
    cases, prior = [], None
    for path in ordered_event_paths(public):
        event = json.loads(path.read_bytes())
        current = json.loads(public_blob(public, event["response_blob"]))
        cmd = binding(event["action"])
        if cmd[0]:
            name = event["command_ref"]+".json"
            decision, seal = signed(public, "decisions/"+name)
            require(seal == event["dispatch"]["decision_sha256"], "unsigned target method invocation")
            check = read_public_check(public, name)
            result = review_method_payment(review, event, decision, check, prior, current, cmd,
                                           classify(prior, event, current) == "continuous")
            row = dict(event=event["event_id"])
            if result is not None:
                row["generated_methods"] = result
            cases.append(row)
        prior = current
    saved = json.loads((dossier/"receipts"/"steps.json").read_bytes())
    return verified_methods(receipt, saved, cases)
