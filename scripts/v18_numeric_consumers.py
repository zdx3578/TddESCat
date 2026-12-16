"""Attribute guarded scalar predictions and shared arithmetic to confirmed decisions."""

from collections import Counter


def measured_consumers(proofs, declarations, votes, selected, direct, controls, event, groups):
    """One entry per scope and guarded expression, irrespective of predicate expansion."""
    from scripts.v14_public_validation import semantic_digest
    from scripts.v18_capability_evidence import checked_cover_use

    result = []
    seen = set()
    here = event["event_id"]
    for row in proofs:
        ids = set(row["queries"])
        identity = (row["scope"], semantic_digest(row["expression"]))
        if (row["event"] != here or identity in seen or not ids or len(ids) != len(row["queries"])
                or any(q not in declarations or declarations[q]["numeric_scope"] != row["scope"]
                       or declarations[q]["expression"] != row["expression"]
                       or declarations[q]["before_ref"] != event["before_ref"]
                       or declarations[q]["action"] != event["action"] for q in ids)):
            raise ValueError("Numerical guard proof lost a unique, matching declared reader")
        seen.add(identity)
        basis = {row["anchor"], *row["negatives"]}
        training = set(row["training"])
        if (not basis <= training <= set(row["reads"]) or len(training) != len(row["training"])
                or here in row["reads"]):
            raise ValueError("Guard application depends on the answer or lost its training examples")
        cover = checked_cover_use(row["cover"])
        if ([c["source"] for c in row["cover"]["requirements"]] != row["negatives"]
                or [row["literals"][i-1] for i in cover["selected"]] != row["expression"]["guard"]
                or row["path"] != ("joint_cover" if len(cover["selected"]) > 1 else "singleton")):
            raise ValueError("Numerical condition no longer matches the checked conflict")
        measured = {q for q in ids if votes.get(q) in ("supported", "refuted")}
        counts = Counter(votes[q] for q in measured)
        outcome = ("mixed" if len(counts) > 1 else next(iter(counts), "unread"))
        prior_groups = {groups.get(e) for e in training}
        group = groups.get(here)
        outside = None if None in prior_groups or group is None else group not in prior_groups
        result.append(dict(event=here, before=event["before_ref"], scope=row["scope"], path=row["path"],
                           syntax=identity[1], anchor=row["anchor"], negatives=row["negatives"],
                           literals=row["literals"], training=row["training"], reads=row["reads"],
                           group=group, outside=outside,
                           requirements=cover["requirements"], selected=cover["selected"], deletion=cover["deletion"],
                           proof=cover["proof"], queries=len(ids), query_digest=semantic_digest(sorted(ids)),
                           status=outcome, supported=counts["supported"], refuted=counts["refuted"],
                           unread=len(ids) - len(measured), selected_queries=sorted(measured & selected),
                           accompanying=sorted(measured & (direct - selected)), action_inputs=sorted(measured & controls),
                           votes={k: votes[k] for k in sorted(measured)}))
    return result


def guard_totals(rows):
    """Confirmation groups, syntax, and predicate counts have different denominators."""
    result = {}
    for kind in ("singleton", "joint_cover"):
        cohort = [r for r in rows if r["path"] == kind]
        if cohort:
            measured = [r for r in cohort if r["status"] != "unread"]
            result[kind] = dict(proofs=len(cohort), measured=len(measured),
                                queries=sum(r["queries"] for r in cohort),
                                syntax=len({r["syntax"] for r in cohort}),
                                selected=sum(bool(r["selected_queries"]) for r in measured),
                                accompanying=sum(bool(r["accompanying"]) for r in measured),
                                action_inputs=sum(bool(r["action_inputs"]) for r in measured),
                                outcomes=dict(Counter(r["status"] for r in cohort)),
                                outside_groups=len({r["group"] for r in measured if r["outside"] is True}),
                                unknown_origin=sum(r["outside"] is None for r in measured))
    return result


def scalar_totals(work):
    """Sum within-call work only. The same expression can be computed anew at the next decision."""
    if not work:
        return None
    fields = ("requests", "hits", "evaluations", "bypassed", "bound_requests", "bound_hits",
              "paired_bound_hits", "declared_queries", "projection_ns", "evaluation_ns", "maintenance_ns", "wall_ns")
    result = {k: sum(row[k] for row in work) for k in fields}
    measured = [w for w in work if w.get("version") == 2]
    if measured:
        # Per-call totals include work outside the replay sample. No reuse
        # credit carries over to another frame, ranking or window.
        def totals(rows, keys):
            return {key: sum(r[key] for r in rows) for key in keys}

        competitors = [candidate for row in measured for candidate in row["competition"]]
        result["verified_work"] = dict(
            rankings=len(measured), replayed=sum(row["replayed"] for row in measured),
            physical=totals([w["physical"] for w in measured],
                            ("calls", "evaluations", "reused", "checks", "saved", "aliases", "unshared")),
            projection=totals([w["projection"] for w in measured],
                              ("requests", "covered", "templates", "verified", "rejected", "reused")),
            routes=dict(Counter(w["route"] for w in measured)),
            competition=dict(candidates=len(competitors),
                             **totals(competitors, ("total", "expanded", "deferred", "disputed"))))
        frames = [w["projection"] for w in measured if "scans" in w["projection"]]
        if frames:
            result["verified_work"]["frames"] = dict(
                rankings=len(frames), **totals(frames, ("scans", "inputs", "meter_reads", "meter_reuses")))
    return dict(result, rankings=len(work), nonempty=sum(bool(w["requests"]) for w in work))


def numeric_window(actions):
    audit = [a.get("audit") or {} for a in actions]
    guards = guard_totals([r for a in audit for r in a.get("numeric_guards", ())])
    arithmetic = scalar_totals([a["scalar_work"] for a in audit if "scalar_work" in a])
    declared = declared_totals([a["declared_scalars"] for a in audit if "declared_scalars" in a])
    return {k: v for k, v in (("numeric_guards", guards), ("scalar_work", arithmetic),
                              ("declared_scalars", declared)) if v}


def declared_scalar_inputs(decision, prediction, event, prior, previous_action):
    """Census of actual declarations. This cannot infer how an old build evaluated them."""
    from scripts.v18_revision_readings import scalar_expression
    from scripts.v18_scalar_work import scalar_columns, replay_scalar
    from tests.bench.v14_numeric_process import components, digest, read_state

    scopes, arithmetic, outputs, guards, skipped = {}, {}, {}, set(), 0
    frozen = prediction.get("predicted_values", {})
    frame, groups = None, None
    n = 0
    for q in decision.get("effect_declarations", ()):
        key = q.get("numeric_scope")
        if not key or not scalar_expression(q) or q["window"] != "final" or q["phase"] != -1:
            continue
        expr = q["expression"]
        code, ports = expr["code"], tuple(expr["ports"])
        if (len(code) > 39 or int(code).bit_length() > 128 or len(ports) > 32
                or sum(len(p.encode()) for p in ports) > 1024):
            skipped += 1
            continue
        scope = frozen["numeric-scope-"+key]
        if (key != digest([q["definition_version"], q["port"], q["channel"]])
                or q["channel"] != scope["family"]+"-"+scope["instance"]
                or q["action"] != event["action"] or q["before_ref"] != event["before_ref"]):
            raise ValueError("Scalar input census moved a claim outside its original scope")
        if key not in scopes:
            if frame is None:
                frame = prior["frame"][-1]
                groups = components(frame)
            scopes[key] = read_state(scope, frame, groups, event["action"], previous_action)
        x, state = scopes[key]
        term = key, code, ports
        if term not in arithmetic:
            names = scalar_columns(code, ports)
            values = tuple(state["slots"].get(name) if name else x for name in names)
            arithmetic[term] = (code, ports, values)
        args = arithmetic[term]
        if args not in outputs:
            outputs[args] = replay_scalar(*args)
        value, upper = outputs[args], scope["capacity"]
        if value is not None and (value < 0 or upper is not None and value > upper):
            value = None
        if value != q["value"]:
            raise ValueError("Declared scalar result differs from the original operands")
        guards.add((key, tuple(tuple(a) for a in expr["guard"])))
        n += 1
    if not n and not skipped:
        return None
    # Keep only mathematical multiplicities, never label these as runtime hits.
    return dict(declarations=n, skipped=skipped, scopes=len(scopes), scoped_programs=len(arithmetic),
                input_classes=len(outputs), missing_classes=sum(x is None for x in outputs.values()),
                scoped_guards=len(guards))


def declared_totals(rows):
    # Distinctness is local to the decision even in a long shared prefix.
    fields = ("declarations", "skipped", "scopes", "scoped_programs", "input_classes",
              "missing_classes", "scoped_guards")
    if rows:
        return dict(decisions=len(rows), **{k: sum(r[k] for r in rows) for k in fields})
