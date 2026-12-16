"""Report the finite decision domains already reconstructed by the independent audit."""

from collections import Counter

from tests.bench.v14_computation_process import action_key


def recursive_service_step(decision, check, event, binding):
    if binding["event"] != event["event_id"] or event["completion"] != "confirmed":
        raise ValueError("Recursive service lost its confirmed intervention")
    key = action_key(event["action"])
    eligible = (binding["scope"] if key[1:] == [-1, -1] else
                binding["parameters"] and (binding["scope"] or binding.get("version", 1) >= 2))
    prior = next((r["events"] for r in binding["matches"] if r["key"] == key), [])
    domain = check["coverage"]["domain"]["context_coverage"]
    if eligible and (domain["new_binding"] != (not prior) or domain["confirmed_key"] != key):
        raise ValueError("Certified index and the actual coverage consumer disagree")
    roles = []
    answers = (check.get("public_relation_feedback") or {}).get("role_bindings", {})
    for r in decision.get("discovery_obligations", ()):
        if r["kind"] != "role_readout":
            continue
        witness, service = r["witness"], r["service"]
        proposed = witness["reader"] is not None
        receipts = [answers[q] for q in service["served"]] if proposed else []
        if any(a["scope"] != r["scope"] or a["event"] != event["event_id"] for a in receipts):
            raise ValueError("A role read changed its binding or receipt")
        roles.append(dict(scope=r["scope"], reason=witness["reason"], stage=service["stage"],
                          candidates=len(witness["origins"]), readouts=len(receipts),
                          outcomes=[a["status"] for a in receipts]))
    return dict(binding=binding, eligible=eligible, previous=prior, role_readouts=roles)


def recursive_report(steps):
    recorded = [s for s in steps if s.get("recursive_service") is not None]
    if not recorded:
        return None
    events = [s.get("event") for s in steps]
    if len(recorded) != len(steps) or None in events or len(set(events)) != len(events):
        raise ValueError("Recursive service omitted or duplicated a paid intervention")
    positions = {ref: i for i, ref in enumerate(events, 1)}
    trials, phases, stage, roles = Counter(), Counter(), Counter(), Counter()
    methods, comparisons, withdrawals, consumption, families = {}, [], [], [], []
    work = Counter()
    for i, step in enumerate(steps, 1):
        run = step["recursive_service"]
        audit = run["binding"]
        if audit["event"] != step["event"] or any(positions[ref] >= i for ref in run["previous"]):
            raise ValueError("Binding lookup leaked a current or future answer")
        for trial in audit["trials"]:
            if positions[trial["event"]] >= i:
                raise ValueError("A method was changed by the action it was about to choose")
            trials[trial["status"]] += 1
            for read in trial.get("steps", ()):
                phase = read.get("phase")
                phases[phase or read["status"]] += 1
                if phase is None:
                    continue
                result = read["result"]
                for lane in ("cold", "order", "reuse", "generated"):
                    work[lane] += result[lane]["work"]
                comparisons.append(dict(step=i, source=trial["event"], groups=trial["ancestors"],
                                        phase=phase, column=read["column"], status=read["status"],
                                        new_solution=result["new_solution"], lost=result["lost"]))
                if read.get("withdrawal"):
                    withdrawals.append(dict(step=i, **read["withdrawal"]))
        withdrawals.extend(dict(step=i, **r) for r in audit["withdrawals"])
        for epoch in audit["epochs"]:
            if epoch["definition"] is not None:
                methods[epoch["definition"]] = epoch
        if audit["scope"] or audit.get("version", 1) >= 2 and audit["parameters"]:
            consumption.append(dict(step=i, event=step["event"], action=step["action"],
                                    eligible=run["eligible"], earlier=run["previous"],
                                    matches=len(audit["matches"]), index_work=audit["work"],
                                    methods=[r["definition"] for r in audit["epochs"] if r["status"] == "certified"]))
        for role in run["role_readouts"]:
            roles[role["stage"]] += 1
            roles.update("receipt_" + status for status in role["outcomes"])
        for r in step.get("family_service", ()):
            stage[r["stage"]] += 1
            families.append(dict(step=i, **r))
    held = [r for r in comparisons if r["phase"] == "holdout"]
    return dict(actions=len(events), trials=dict(trials), phases=dict(phases), methods=list(methods.values()),
                comparisons=comparisons, holdouts=len(held), new_on_holdout=sum(r["new_solution"] for r in held),
                lost_on_holdout=sum(r["lost"] for r in held), comparison_work=dict(work),
                withdrawals=withdrawals, coverage_reads=consumption,
                eligible_commands=sum(r["eligible"] for r in consumption),
                repeated_commands=sum(bool(r["earlier"]) for r in consumption),
                role_readouts=dict(roles), family_stages=dict(stage), families=families,
                family_paid=sum(r["paid"] for r in families),
                family_reused=sum((r.get("followup") or {}).get("reused", False) for r in families))
