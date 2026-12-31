"""Frozen historical method study and same-build method accounting."""
from collections import Counter
from copy import deepcopy
import gzip
import json
import subprocess
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_generated_methods import MethodReview, method_totals
from scripts import v22_method_clients as client
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_revision_schedules import review_schedules
from scripts.v22_revision_links import RevisionLinks
from scripts.v22_operational import digest, require
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment
from tests.bench.v21_common_online import classify
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_task_cut import archive


def public_fields(observation):
    fields = ("frame", "state", "levels_completed", "win_levels", "action_input", "available_actions", "full_reset")
    return {k: observation[k] for k in fields if k in observation}


def withdrawn_copy(ledger, child, *, shape=False):
    """Remove a root and every descendant, including equivalent live names."""
    copy = deepcopy(ledger)
    methods = copy.library.methods
    ancestor, visited = child, set()
    while True:
        require(ancestor in methods and ancestor not in visited, "absent or circular method parent")
        visited.add(ancestor)
        parent = methods[ancestor]["parent"]
        if parent is None:
            break
        ancestor = parent
    criterion = "arity" if shape else "definition"
    blocked = {k for k, m in methods.items() if m[criterion] == methods[ancestor][criterion]}
    disabled = sorted(blocked)
    while True:
        descendants = {k for k, m in methods.items() if m["parent"] in blocked} - blocked
        if not descendants:
            break
        blocked.update(descendants)
    copy.library.methods = {k: m for k, m in methods.items() if k not in blocked}
    copy.active = {key: u for key, u in copy.active.items() if u["method"] not in blocked}
    withdrawn = set()
    if copy.library.delayed:
        pending = copy.library.delayed
        withdrawn = {k for k, owner in pending.parents.items() if owner in blocked}
        if withdrawn:
            copy.active = {k: r for k, r in copy.active.items() if withdrawn.isdisjoint(r["dependencies"])}
        pending.gaps = {k: r for k, r in pending.gaps.items()
                        if r["parent"] not in blocked and withdrawn.isdisjoint(r.get("dependencies", ()))}
    if hasattr(copy, "ordered"):
        # The v7 reader has an independent work queue. Removing only the
        # v1-v6 declarations would leave its trial and grant dispatchable.
        queue = copy.ordered
        retired = {k for k, r in queue.requests.items() if r["parent"] in blocked}
        for k in retired:
            queue.active.pop(k, None)
            del queue.requests[k]
        queue.supported = {k: v for k, v in queue.supported.items() if k[0] in copy.active}
    if hasattr(copy, "fibre"):
        invalid = blocked | withdrawn | (ledger.active.keys() - copy.active.keys())
        source = copy.fibre.withdraw(invalid)
        if source is not None:
            history = copy.selection.history
            for key in [key for key in history if key[2] == source]:
                del history[key]
    return copy, disabled


def independent_ablation(ledger, plan, result, minimum=2, *, inputs=None):
    chosen = next((c for c in plan["calls"] if c["generation"] >= minimum), None)
    if chosen is None:
        require(result is None, "withdrawal without a descendant")
        return None
    shadow, disabled = withdrawn_copy(ledger, chosen["method"])
    remaining = [c for c in plan["calls"] if c["id"] in shadow.active]
    require(result and result["reader"] == chosen["id"] and result["child"] == chosen["method"]
            and result["disabled"] == disabled and result["removed"] == len(plan["calls"])-len(remaining) > 0
            and result["retained"] == len(remaining) and result["before"] == plan["seal"]
            and result["after"] != result["before"], "incomplete revision ablation")
    if inputs is not None:
        alt = shadow.forecast(plan["sequence"], plan["before"], plan["command"], *inputs)
        require(alt["seal"] == result["after"], "wrong ancestor deletion seal")
        if plan["version"] >= 4:
            def members(calls):
                return {(c["id"], n, tuple(c["inputs"]), c["expected"]) for c in calls for n in c["members"]}
            old, now = members(remaining), members(alt["calls"])
            require(old <= now and result["replacements"] == len(now - old),
                    "incorrect surviving obligations or alternate programs")
        else:
            require(alt["calls"] == remaining, "wrong surviving obligations")
    return shadow


def verify_tickets(decision, check, event, prior, response, boundary, reads, finite):
    require(decision["before_ref"] == event["before_ref"] and decision["action"] == event["action"] and
            decision["scoped_use_version"] == 6 and ("generated_reads" in decision) == (1 <= event["action"]["id"] <= 6),
            "replaced or unpaid method client")
    reads.verify(event, decision, check, prior, response, boundary)
    finite.verify(event, decision, check, prior, response, boundary, reads.predictions)


def check_renamed(renamed, i, cmd, prior, response, continuous, decision, check, plan, receipt):
    """Opaque event, definition and issue identities cannot affect a search choice."""
    other = {}
    review = {}
    for key in ("generated_reads", "capability"):
        if key in decision:
            other[key] = dict(decision[key], before=str(i-1))
            review[key] = dict(check[key], event=str(i))
    if "capability" in other:
        q, a = other["capability"], review["capability"]
        title = q["proof"]["definition"]
        title = digest([title, "name"]) if title else None
        q["proof"] = dict(q["proof"], definition=title, question="unnamed")
        q["seal"] = str(i)
        a.update(before=str(i-1), seal=str(i), definition=title)
    alt_plan, alt_payment = renamed.simulate(i, str(i-1), str(i), str(i), cmd, prior["frame"][-1], response["frame"],
                                             continuous, other, review)

    def maps(issue, paid):
        return ([tuple(t[k] for k in ("member", "expected", "guard", "port"))
                 for name in ("probes", "choices") for t in issue.get("visible", {}).get(name, ())],
                [(v["guard"], v["value"], v["port"], v["at"], len(v["events"]))
                 for v in paid.get("visible", {}).get("proposed", ())],
                [(v["member"], v["at"]) for v in paid.get("visible", {}).get("published", ())],
                [(v["member"], v["expected"], v["actual"], v["published"])
                 for v in paid.get("visible", {}).get("withdrawn", ())],
                [(v["member"], v["expected"], v["actual"], v["status"], v["fresh"])
                 for v in paid.get("visible", {}).get("results", ())])

    def ordered(issue, paid):
        return ([tuple(c[k] for k in ("member", "expected")) for label in ("probes", "choices")
                 for c in issue.get("ordered", {}).get(label, ())],
                [c["program"] for c in paid.get("ordered", {}).get("derived", ())],
                [(c["member"], c["expected"], c["actual"], c["probe"], c["status"])
                 for c in paid.get("ordered", {}).get("results", ())])

    def outputs(issue, paid):
        info, actual = issue.get("fibre", {}), paid.get("fibre", {})
        fibres = ([(c["purpose"],c["member"],c["probe"]) for c in info.get("probes",())],
                  [(c["member"],c["generation"],c["programs"],c["answer"]) for c in info.get("calls",())],
                  [(u["member"],u["actual"],u["status"]) for u in actual.get("uses",())],
                  [v["term"] for v in actual.get("revisions",())], (actual.get("publication") or {}).get("term"))
        return (fibres, maps(issue, paid), ordered(issue, paid), [tuple(c[k] for k in ("generation", "purpose", "inputs", "expected", "members"))
                 for c in issue["calls"]],
                [(x["origin"], x["ports"], x["unseen"], x["new_role"]) for x in paid["repairs"]],
                [(x["generation"], x["status"]) for x in paid["publications"]],
                [(x["expected"], x["actual"], x["status"], x.get("cross_purpose")) for x in paid["uses"]],
                [(x["members"], x["expected"], x["answer"], x["reason"]) for x in issue.get("challenges", ())],
                [(x["members"], x["actual"], x["status"], x["replacement"]) for x in paid.get("challenges", ())])
    require(outputs(alt_plan, alt_payment) == outputs(plan, receipt), "origin labels changed a method decision")


def replay_game(game, source, transact, trace, *, version=4):
    # The registered methods population is always the original fifty-action archive.
    return replay_stream(game, source, transact, trace, archive(game, source), 50, version=version)


def replay_stream(game, source, transact, trace, records, horizon, *, version, projection=None):
    """Issue and verify one stream. Separate studies supply their own sealed capture and horizon."""
    require(type(horizon) is int and horizon > 0, "missing method horizon")
    ledger, renamed = MethodReview(version), MethodReview(version)
    links, withdrawal = RevisionLinks(), dict(republished={}, reapplied={})
    reads, finite = GeneratedReadAudit(strict_regions=True, strict_projection=True, strict_availability=True), FiniteAudit()
    readings = []
    costs = Counter()
    peak = dict(snapshots=0, pixels=0, pending=0)
    prior = before = shadow = None
    disabled, rebuilt, seen = set(), set(), set()
    checked = False
    for i, row in enumerate(records):
        cmd = row["action"]
        response = dict(game_id=game, guid=source) | row["response"]
        event = digest([source, i])
        if not cmd[0]:
            start = dict(op="start", fresh=i == 0, event=event, visible=public_fields(response))
            if version >= 5:
                start["method_protocol"] = version
            ready = transact(start)
            require(ready == dict(ready=event), "missing cold start or crossed archive")
            reads.reset()
        else:
            require(prior and cmd[0] in prior["available_actions"], "unavailable method command")
            answer = transact(dict(op="issue", command=cmd, sequence=i))
            plan, decision = answer["plan"], answer["ticket"]
            issue = client.clients(decision, before, cmd, prior["frame"][-1], bounded=version >= 5)
            expected = ledger.forecast(i, before, cmd, prior["frame"][-1], *issue)
            require(expected == plan, "method changed the pre-action domain")
            costs.update(review_schedules(seen, ledger, plan, answer["schedules"]))
            if not checked:
                checked = independent_ablation(ledger, plan, answer["withdrawal"],
                                               inputs=(prior["frame"][-1], *issue)) is not None
                if checked:
                    withdrawal["descendant"] = dict(answer["withdrawal"], sequence=i, prefix=before)
            else:
                require(answer["withdrawal"] is None, "repeated descendant ablation")
            if shadow is None:
                shadow = independent_ablation(ledger, plan, answer["initial"], minimum=1,
                                              inputs=(prior["frame"][-1], *issue))
                if shadow:
                    disabled.update(answer["initial"]["disabled"])
                    withdrawal["initial"] = dict(answer["initial"], sequence=i, prefix=before)
                    require(answer["other"]["seal"] == answer["initial"]["after"], "changed ablated program")
            else:
                require(answer["initial"] is None, "repeated initial ablation")
            if shadow:
                require(answer["other"] == shadow.forecast(i, before, cmd, prior["frame"][-1], *issue),
                        "withdrawn program still offered")
            else:
                require(answer["other"] is None, "unrequested alternative")
            action = dict(id=cmd[0])
            if cmd[0] == 6:
                action.update(x=cmd[1], y=cmd[2])
            entry = dict(event_id=event, before_ref=before, sequence=i, action=action)
            boundary = classify(prior, entry, response)
            continuous = boundary == "continuous"
            # This historical corpus has distinct paid receipt identities.
            # It does not establish independent confirmation groups.
            reply = transact(dict(op="close", event=event, group=event, visible=public_fields(response)))
            start = perf_counter_ns()
            require(reply["boundary"] == boundary, "different public domain")
            verify_tickets(decision, reply["check"], entry, prior, response, boundary, reads, finite)
            inputs = (i, before, event, event, cmd, prior["frame"][-1], response["frame"], continuous)
            report = ledger.verify(*inputs, plan, reply["receipt"], decision, reply["check"])
            links.note(ledger, plan, reply["receipt"])
            refs = {e for item in ledger.active.values() if ledger.version >= 4 or item["method"] or item.get("sensors") for e in item["events"]}
            waiting = ledger.library.delayed.gaps
            refs.update(e for question in waiting.values() for e in question["events"])
            retained = dict(snapshots=len(refs), pixels=sum(len(ledger.library.delayed.history[e][1]) for e in refs),
                            pending=len(waiting))
            require(retained == reply["retained"], "incomplete evidence or retained unused images")
            peak = {k: max(peak[k], v) for k, v in retained.items()}
            check_renamed(renamed, i, cmd, prior, response, continuous, decision, reply["check"], plan, reply["receipt"])
            if shadow:
                paid = reply["alternative"]
                shadow.verify(*inputs, answer["other"], paid, decision, reply["check"])
                for call in paid["uses"]:
                    require(call["method"] not in disabled, "revived a withdrawn authorization")
                    if call["method"] in rebuilt and call["status"] != "unknown":
                        costs["after_rebuild"] += len(call["members"])
                        costs["rebuilt_" + call["status"]] += len(call["members"])
                        withdrawal["reapplied"].setdefault(call["status"], dict(call, sequence=i, event=event))
                for publication in paid["publications"]:
                    old = {ledger.library.methods[k]["definition"] for k in disabled}
                    if publication["definition"] in old:
                        require(publication["id"] not in disabled and event in publication["support"],
                                "reinstated a rule without a fresh witness")
                        rebuilt.add(publication["id"])
                        withdrawal["republished"].setdefault(publication["id"], dict(publication, sequence=i))
            else:
                require(reply["alternative"] is None, "surplus alternative payment")
            costs["renamed_checks"] += 1
            costs["windows"] += len(response["frame"])
            readings.append(report)
            costs["independent_settlement_ns"] += perf_counter_ns()-start
            costs.update(reply["paid"])
            for key in ("freeze_ns", "freeze_bytes", "withdrawal_ns", "clients_ns", "clients_bytes",
                        "schedule_ns", "schedule_bytes"):
                costs[key] += answer[key]
            payload = dict(event=event, issue=answer, closed=reply, checked=report)
            if projection is not None:
                payload = projection(payload)
            print(json.dumps(payload, separators=(",", ":")), file=trace)
        prior, before = response, event
    check = transact(dict(op="end"))
    require(check["verified"] and len(readings) == horizon, "open proof or incomplete archive")
    costs["restore_ns"] += check["restore_ns"]
    costs["ablations"] = int(checked)
    costs["initial_ablations"] = int(shadow is not None)
    costs["rebuilt"] = len(rebuilt)
    chains = links.finish()
    require(chains["descendant_outputs"] == sum(r["successor"] for r in readings), "lost generation from archive")
    costs["after_cross_purpose"] = chains["after_cross_purpose"]
    return readings, costs, dict(chains, withdrawal=withdrawal, peak=peak)


def revision_trials(ctx, pop, *, version=4):
    require(type(version) is int and version in (4, 5, 6, 7, 8), "invalid study method protocol")
    root = ctx.output/"revisions"
    root.mkdir()
    command = julia_command(ROOT, ctx.runtime, "-O0", str(ROOT/"scripts/v22_revision_trials.jl"))
    cases = pop["captures"]
    registration = dict(command=command, phase_region_version=1, phase_projection_version=1,
                        phase_availability_version=1, method_protocol=version,
                        captures=cases, source=pop["archive"], scope="paid_receipts_only",
                        answers="all_public_windows_after_issue", clients=["generated_reads", "capability"],
                        reset_per_capture=True, authority="pure_calculation", early_withdrawal="first_use",
                        ancestor_withdrawal="first_descendant", schedules="first_issue_per_shape")
    save(root/"frozen.json", registration)
    seal = file_digest(root/"frozen.json")
    games, detail, lineages = {}, {}, {}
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
                        rows, costs, lineages[game] = replay_game(game, source, transact, trace, version=version)
                        games[game] = rows
                        detail[game] = costs+service
                require(not proc.stdout.read() and proc.wait() == 0, "native method replay failed")
    require(pop == population() and seal == file_digest(root/"frozen.json"), "changed method population")
    metrics = method_totals(games)
    totals = metrics["totals"]
    costs = sum(detail.values(), Counter())
    require(len(games) == 25 and totals["payments"] == 1250 and totals["published"] > 0
            and totals["used"] and totals["unseen"] and totals["revised"]
            and totals["successor"] and costs["ablations"] and costs["requests"]
            and costs["rebuilt"] and costs["after_rebuild"] and totals["cross_purpose"] and costs["after_cross_purpose"]
            and costs["schedules"] == 9*costs["schedule_programs"] > 0,
            "missing observed generational link")
    save(root/"lineages.json", lineages)
    report = dict(scope=registration["scope"], method_protocol=version, seal=seal, trace=file_digest(book),
                  lineages=file_digest(root/"lineages.json"),
                  peak={k: max(r["peak"][k] for r in lineages.values()) for k in ("snapshots", "pixels", "pending")},
                  metrics=metrics, costs=detail, total_cost=costs,
                  without_macros="closed_set_of_observed_rules", automatic_promotion=False)
    save(root/"report.json", report)
    return dict(totals=totals, ablations=costs["ablations"], report=file_digest(root/"report.json"),
                after_cross_purpose=costs["after_cross_purpose"], after_rebuild=costs["after_rebuild"],
                schedules=costs["schedules"],
                scope=registration["scope"], control=False)


def verified_methods(receipt, stored, actual):
    """Recheck the selected physical attempt before any cross-game aggregation."""
    from scripts.v22_generated_methods import checked_counts

    evidential = any("method_evidence" in r for r in stored) or any("wakes" in r.get("generated_methods", {}) for r in actual)

    def signature(rows):
        return [(r["event"], r.get("generated_methods"), r.get("method_evidence") if evidential else None) for r in rows]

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
                row["method_evidence"] = review.evidence
            cases.append(row)
        prior = current
    saved = json.loads((dossier/"receipts"/"steps.json").read_bytes())
    return verified_methods(receipt, saved, cases)
