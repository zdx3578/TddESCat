"""Recompute physical reader settlement from the sealed count demand and timing columns."""

import json


def expected_producers(rows):
    """Recover the registered reader contracts from the original attempts."""
    scheduled = sum(row["reason"] != "withdrawn" for row in rows)
    schedule = dict(
        name="mixed_identity_schedule", version=1, inputs=["shape", "prior", "required"],
        output="identity_schedule", kind="improvement_method", effect="pure", calls=scheduled,
        meaning=dict(algebra="integer_bounds", unit="identity_evaluations", domain="count_shape",
                     quantifier="covered_range", missing="ordinary_path", proof="checked_forecast",
                     purpose="physical_schedule"))
    settlement = dict(
        name="check_count_delivery", version=1, inputs=["physical", "observed"],
        output="identity_settlement", kind="executable_algorithm", effect="pure", calls=len(rows),
        meaning=dict(algebra="integer_accounting", unit="identity_evaluations", domain="observed_count",
                     quantifier="all_readers", missing="unsettled", proof="reconcile_recovery",
                     purpose="physical_settlement"))
    return dict(schedule=schedule if scheduled else None, settlement=settlement if rows else None)


def verify_count_settlement(state, decision, *, frame=None):
    """Call in dispatch order with an empty state after each process restart."""
    from scripts.v18_scalar_work import action_key, natural, require
    from tddesc_tools.generation_diagnosis import count_recovery_version

    sealed = decision.get("count_settlement")
    require(isinstance(sealed, dict) and set(sealed) == {"ledger", "monitoring_ns", "previous_maintenance"}
            and natural(sealed["monitoring_ns"]), "Missing or malformed count settlement")
    version = count_recovery_version(decision)
    require(state.get("version", version) == version, "Count settlement protocol changed within a process")
    producers = decision.get("count_capability_version", 0)
    require(type(producers) is int and producers in (0, 1) and (not producers or decision.get("count_pair_version"))
            and state.get("producers", producers) == producers, "Unsupported count producer receipt")
    previous = sealed["previous_maintenance"]
    if state:
        require(isinstance(previous, dict) and set(previous) == {"command", "history_ns"}
                and previous["command"] == state["previous"] and natural(previous["history_ns"]),
                "Count maintenance does not refer to the preceding command")
    else:
        require(previous is None, "Count settlement imported another process's timings")
    selected = list(action_key(decision["action"]))
    stages = [decision["scalar_work"]]
    if decision.get("scalar_supplement"):
        stages.append(decision["scalar_supplement"]["work"])
    rows = []
    requested = []
    protocol = decision.get("count_pair_version", 0)
    require(type(protocol) is int and protocol in (0, 1) and (not protocol or version == 2)
            and state.get("pair_version", protocol) == protocol, "Unsupported definition comparison")
    prior_shapes = state.get("shapes", set())
    shapes = set()
    first_difference = None
    for stage_index, stage in enumerate(stages, 1):
        for vote_index, vote in enumerate(stage["competition"], 1):
            for attempt, group in enumerate(vote["attempts"], 1):
                demand = group["demand"]
                if not demand or not demand["physical"]:
                    continue
                plan = demand["physical"]
                require(version == 2 or "recovery_mix" not in plan, "Unversioned count recovery fraction")
                part = demand["partition"]
                shape = (vote["action"][0], demand["forms"], demand["guards"], demand["separated"],
                         group["active"] // demand["guards"], plan["direct_reads"])
                shapes.add(shape)
                reader = dict(stage=stage_index, vote=vote_index, attempt=attempt, action=vote["action"],
                              version=group["version"], channel=demand["channel"])
                recovery = None if part is None else {k: part[k] for k in ("restored", "postponed")}
                actual = group["active"] if part is None else 4 + part["restored"]
                require(vote["action"] != selected or actual == group["active"],
                        "Physical plan omitted a selected identity")
                generation = demand["generation_ns"]
                preparation = demand["forecast"]["preparation_ns"]
                require(plan["planning_ns"] <= generation, "Planning exceeded its enclosing generation stage")
                definitions = part["definition_ns"] if part else 0
                restore = part["restore_ns"] if part else 0
                elapsed = generation + definitions + restore
                costs = dict(preparation_ns=preparation, generation_ns=generation, planning_ns=plan["planning_ns"],
                             definition_ns=definitions, restore_ns=restore, total_ns=elapsed + preparation)
                identity_error = None if part is None or plan["expected"] is None else actual - plan["expected"]
                time_error = None if plan["expected_ns"] is None else elapsed - plan["expected_ns"]
                reason = None
                if identity_error:
                    reason = "restore" if identity_error > 0 else "unused_at_delivery"
                elif time_error:
                    reason = "elapsed_at_delivery"
                if first_difference is None and reason:
                    first_difference = dict(reader=reader, reason=reason)
                delivery = dict(required=4 if part else group["active"], possible=group["active"], actual=actual,
                                recovery=recovery, identity_error=identity_error, time_error_ns=time_error,
                                first_deviation=reason, costs=costs)
                rows.append(dict(reader=reader, shape=shape, first_shape=shape not in prior_shapes,
                                 reason=plan["reason"], expected=plan["expected"], expected_ns=plan["expected_ns"],
                                 delivery=delivery))
                if protocol and part is not None and part["definition_reads"]:
                    requested.append((len(rows), group))
    expected = dict(version=version, before=decision["before_ref"], command=decision["command_id"], selected=selected,
                    rows=rows, first_deviation=first_difference,
                    comparison=dict(equivalent=None, first_difference="unpaired", gross_ns=None, net_ns=None))
    if producers:
        expected["capabilities"] = expected_producers(rows)
    if protocol:
        from scripts.v21_count_pairs import verify_count_pairs
        expected["definition_pairs"] = verify_count_pairs(sealed["ledger"], requested, frame=frame)
    require(json.dumps(sealed["ledger"], sort_keys=True) == json.dumps(expected, sort_keys=True),
            "Count settlement changed its scope, first deviation, coverage or cost")
    if protocol:
        require(sealed["monitoring_ns"] >= sum(p["monitoring_ns"] for p in expected["definition_pairs"]["readers"]),
                "Definition comparison cost outside settlement")
        state["pair_version"] = protocol
    state.update(version=version, producers=producers, previous=decision["command_id"], shapes=prior_shapes | shapes)
    return dict(definition_pairs=len(requested), groups=len(rows), shapes=len(shapes), first_shapes=len(shapes - prior_shapes),
                first_groups=sum(r["first_shape"] for r in rows),
                forecasts=sum(r["delivery"]["identity_error"] is not None for r in rows),
                recoveries=sum(bool((r["delivery"]["recovery"] or {}).get("restored")) for r in rows),
                first_deviation=first_difference, total_ns=sum(r["delivery"]["costs"]["total_ns"] for r in rows),
                monitoring_ns=sealed["monitoring_ns"], previous_maintenance=previous)
