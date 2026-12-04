"""Re-read frozen motion-role comparisons from the original public frames."""

from tests.bench.v14_numeric_process import components, shape
from tests.bench.v14_computation_process import digest


ROLE_REASONS = ("distinguish_role_bindings", "revalidate_role_binding")


def template_anchors(frame, template):
    return sorted(
        [min(x for x, _ in cells), min(y for _, y in cells)]
        for color, cells in components(frame)
        if len(cells) == len(template) and shape(color, cells) == template
    )


def entry_palette(frame, template, origin, delta):
    x, y = origin
    dx, dy = delta
    old = {(x + u, y + v) for u, v, _ in template}
    moved = {(u + dx, v + dy) for u, v in old}
    if any(not (0 <= v < len(frame) and 0 <= u < len(frame[v])) for u, v in moved):
        return None
    return sorted({frame[v][u] for u, v in moved - old})


def separate_footprint(frame, template, origin, delta):
    x, y = origin
    dx, dy = delta
    old = {(x + u, y + v) for u, v, _ in template}
    moved = {(u + dx, v + dy) for u, v in old}
    perimeter = {(u + i, v + j) for u, v in moved for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))}
    cells = (moved | perimeter) - old
    return all(frame[v][u] != template[0][2] for u, v in cells
               if 0 <= v < len(frame) and 0 <= u < len(frame[v]))


def role_state(trials, initial):
    if not trials:
        return dict(status="unobserved", possible=initial, distinct_groups=False)
    choices = [set(map(tuple, r["possible"])) for r in trials]
    points = sorted(set.intersection(*choices))
    if not points and any(choices):
        union = sorted(set.union(*choices))
        return dict(status="conflicted", possible=list(map(list, union)), distinct_groups=False)
    distinguished = len(points) == 1 and all(r["status"] == "distinguished" for r in trials)
    status = "distinguished" if distinguished else ("ambiguous" if points else "refuted")
    return dict(status=status, possible=list(map(list, points)),
                distinct_groups=distinguished and len({r["group"] for r in trials}) > 1)


def role_outcome(probe, answer):
    status = answer["status"]
    if status == "unread":
        return "pending", "role_binding_unread"
    if answer["current"]["status"] == "conflicted":
        return "resolved", "role_binding_conflicted"
    if status == "refuted":
        return "resolved", "role_motion_refuted"
    if status == "ambiguous":
        return "pending", "role_binding_ambiguous"
    if probe["validation"] is None:
        return "resolved", "role_binding_distinguished"
    if answer["current"]["distinct_groups"]:
        return "resolved", "role_binding_confirmed"
    return "pending", "awaiting_distinct_role_confirmation"


def checked_role_bindings(decision, check, event, prior, response, receipt, check_at, coverage, scopes, history, *,
                          enabled=False):
    arbitration = decision.get("task_arbitration") or {}
    relation = check.get("public_relation_feedback") or {}
    reported = relation.get("role_bindings", {})
    contracts = {c["question"]: c for c in decision.get("question_contracts", ())
                 if "role_binding_probe" in c or c["reason"] in ROLE_REASONS}
    candidates = [p for p in arbitration.get("candidates", ())
                  if "role_binding_probe" in p or p["reason"] in ROLE_REASONS]
    if not (candidates or contracts or reported):
        return {}
    from scripts.v14_public_validation import receipt_boundary, semantic_digest
    from tests.bench.v14_program_process import public_context

    if not enabled or coverage is None or event["completion"] != "confirmed":
        raise ValueError("Motion-role experiment has no confirmed public prefix")
    served = {p["question"]: p for p in candidates if p["question"] in arbitration["served"]}
    if (len({p["question"] for p in candidates}) != len(candidates)
            or set(served) != set(contracts) or set(contracts) != set(reported)):
        raise ValueError("Motion-role experiment lost a frozen candidate, reader or answer")
    ref, before_ref = event["event_id"], event["before_ref"]
    context = public_context(prior)
    scope = scopes.get(context, {"width": 1, "receipts": False})
    value, reads = coverage.suffix(coverage.previous, scope)
    history_cell = dict(**scope, value=value, definition=semantic_digest(
        ["public_pre_action_suffix", context, scope["width"], scope["receipts"]]))
    frame = prior["frame"][-1]
    answers = {}
    comparisons = set()
    for p in candidates:
        probe = p["role_binding_probe"]
        premise = probe["premise"]
        action, key = p["action"], probe["scope"]
        question = p["question"]
        if (p["source"] != "relation" or p["control"] or not p["ready"] or key != semantic_digest(premise)
                or question != semantic_digest(["relation", [p["reason"], key]])
                or action != premise["action"] or action["id"] in (0, 6)
                or action["id"] not in prior["available_actions"]
                or (premise["game"], premise["level"], premise["context"], premise["history"])
                != (prior["game_id"], prior["levels_completed"], context, history_cell)):
            raise ValueError("Motion-role proposal changed its public action, context or history")
        source, source_after = receipt(premise["training"])
        parent, source_before = receipt(premise["training_before"])
        producer = (check_at(source["event_id"]).get("public_relation_feedback") or {}).get("producer") or {}
        if (source["completion"] != "confirmed" or not parent["sequence"] < source["sequence"] < event["sequence"]
                or source["before_ref"] != parent["event_id"] or source["action"] != action
                or source_before["game_id"] != prior["game_id"]
                or receipt_boundary(source, source_before, source_after) != "continuous"
                or producer.get("key") != premise["producer"]
                or premise["version"] != "observed-" + source["event_id"]
                or probe["reads"] != list(dict.fromkeys([parent["event_id"], source["event_id"], *reads]))):
            raise ValueError("Motion-role proposal changed its training receipt")
        template = tuple(map(tuple, premise["template"]))
        old = set(map(tuple, template_anchors(source_before["frame"][-1], template)))
        new = set(map(tuple, template_anchors(source_after["frame"][-1], template)))
        if len(old - new) != 1 or len(new - old) != 1:
            raise ValueError("Training receipt does not show a single translation of the declared template")
        x, y = next(iter(old - new))
        u, v = next(iter(new - old))
        delta = [u - x, v - y]
        palette = entry_palette(source_before["frame"][-1], template, (x, y), delta)
        if palette is None or premise["delta"] != delta or premise["entry_colors"] != palette:
            raise ValueError("Motion-role proposal changed the training translation or entry colors")
        anchors = template_anchors(frame, template)
        comparison = (action["id"], template, tuple(delta), tuple(palette))
        if comparison in comparisons:
            raise ValueError("Equivalent motion-role comparisons voted more than once")
        comparisons.add(comparison)
        cases = []
        for origin in anchors:
            destination = [x + dx for x, dx in zip(origin, delta, strict=True)]
            entry = entry_palette(frame, template, origin, delta)
            forecast = "unread" if entry is None or not separate_footprint(frame, template, origin, delta) else (
                "predicted" if entry == palette else "outside_entry_scope")
            cases.append(dict(origin=origin, destination=destination, forecast=forecast))
        predicted = [case for case in cases if case["forecast"] == "predicted"]
        separation = len(predicted) - 1
        domain = dict(unit="excluded_models", target=[p["reason"], key])
        if (premise["anchors"] != anchors or premise["cases"] != cases or separation <= 0
                or probe["separation"] != separation or p["separation"] != separation
                or p["unit"] != domain["unit"] or p["comparison_domain"] != domain
                or p["comparison_scope"] != digest(domain)):
            raise ValueError("Motion-role proposal changed the original eligible candidates or comparison")
        initial = [c["origin"] for c in cases if c["forecast"] != "outside_entry_scope"]
        trials = history.get(key, [])
        previous = role_state(trials, initial)
        validation = None
        if previous["status"] == "distinguished" and not previous["distinct_groups"]:
            validation = dict(origin=previous["possible"][0],
                              reads=[r["event"] for r in trials if r["status"] == "distinguished"])
        reason = ROLE_REASONS[validation is not None]
        if probe["validation"] != validation or p["reason"] != reason or (
                previous["status"] != "unobserved" and validation is None):
            raise ValueError("Motion-role proposal changed the evidence for revalidation")
        if question not in served:
            continue
        contract = contracts[question]
        if (contract["role_binding_probe"] != probe or contract["action"] != action or action != event["action"]
                or contract["reason"] != reason or contract["source"] != "relation" or contract["before_ref"] != before_ref):
            raise ValueError("Motion-role question changed the selected command or frozen comparison")
        group = (decision.get("repeat_confirmation") or {}).get("group", ref)
        if relation["confirmation_group"] != group or ((check.get("coverage") or {}).get("confirmation_group") or ref) != group:
            raise ValueError("Motion-role observation changed its confirmation group")
        frames = response["frame"]
        boundary = receipt_boundary(event, prior, response)
        if not frames:
            boundary = "missing_phase"
        elif boundary == "continuous":
            boundary = ("observed" if (len(frame), len(frame[0])) == (len(frames[-1]), len(frames[-1][0]))
                        else "changed_global_extent")
        readable = boundary == "observed"
        window = dict(readable=readable, reason=boundary, index=len(frames) - 1)
        after = template_anchors(frames[-1], template) if readable else None
        compatible, refuted = [], []
        possible = initial
        status = "unread"
        if readable:
            removed = [a for a in anchors if a not in after]
            added = [a for a in after if a not in anchors]
            for case in predicted:
                matched = removed == [case["origin"]] and added == [case["destination"]]
                (compatible if matched else refuted).append(case["origin"])
            unknown = [c["origin"] for c in cases if c["forecast"] == "unread"]
            possible = sorted(compatible + unknown)
            status = "distinguished" if len(compatible) == 1 and not unknown else ("ambiguous" if possible else "refuted")
        row = dict(event=ref, group=group, status=status, possible=possible)
        new_read = status != "unread" and not any(
            (r["group"], r["status"], r["possible"]) == (group, status, possible) for r in trials)
        current = role_state([*trials, row] if new_read else trials, initial)
        answer = dict(**row, scope=key, window=window, anchors=after, compatible=compatible, refuted=refuted,
                      previous=previous, current=current)
        if answer != reported[question]:
            raise ValueError("Motion-role answer differs from its original public observation")
        if new_read:
            history.setdefault(key, []).append(row)
        answers[question] = answer
    return answers
