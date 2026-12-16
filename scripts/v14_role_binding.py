"""Re-read frozen motion-role comparisons from the original public frames."""

from tests.bench.v14_numeric_process import components, shape
from tests.bench.v14_computation_process import digest
from scripts.v14_click_binding import click_partition, click_site
from scripts.v14_joint_role_binding import (checked_joint_cases, joint_census_changes, joint_projected_census,
                                            joint_vacancy_reader)


ROLE_REASONS = ("distinguish_role_bindings", "revalidate_role_binding")
ROLE_CONTROL_REASONS = ("validate_role_control", "apply_role_control")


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


def checked_single_cases(premise, frame, before, after):
    template = tuple(map(tuple, premise["template"]))
    old = set(map(tuple, template_anchors(before, template)))
    new = set(map(tuple, template_anchors(after, template)))
    if len(old - new) != 1 or len(new - old) != 1:
        raise ValueError("Training receipt does not show a single translation of the declared template")
    x, y = next(iter(old - new))
    u, v = next(iter(new - old))
    delta = [u - x, v - y]
    palette = entry_palette(before, template, (x, y), delta)
    if palette is None or premise["delta"] != delta or premise["entry_colors"] != palette:
        raise ValueError("Motion-role proposal changed the training translation or entry colors")
    anchors = template_anchors(frame, template)
    if premise["anchors"] != anchors:
        raise ValueError("Motion-role proposal changed its visible anchors")
    cases = []
    for origin in anchors:
        destination = [x + dx for x, dx in zip(origin, delta, strict=True)]
        entry = entry_palette(frame, template, origin, delta)
        forecast = "unread" if entry is None or not separate_footprint(frame, template, origin, delta) else (
            "predicted" if entry == palette else "outside_entry_scope")
        cases.append(dict(origin=origin, destination=destination, forecast=forecast))
    return cases, (template, tuple(delta), tuple(palette))


def residual_role_probe(premise, scope, trials, state, frame, version=1):
    """Rebuild public colour-loss questions from the still competing anchors."""
    from scripts.v14_public_validation import minimal_distinction_cover, semantic_digest

    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unknown role refinement contract")
    start = next((i for i, t in enumerate(trials) if "residual" in t), None)
    if start is not None:
        if not start or state["status"] != "distinguished" or version != 2:
            return None
        initial = [c["origin"] for c in premise["cases"] if c["forecast"] != "outside_entry_scope"]
        parents = trials[:start]
        child = residual_role_probe(premise, scope, parents, role_state(parents, initial), frame, version)
        if not child or any(t.get("residual_version") != 2 or t.get("residual") != child["definition"]
                            for t in trials[start:]):
            return None
        return child
    origins = sorted(state["possible"])
    if state["status"] != "ambiguous" or len(origins) < 2:
        return None
    if "joint" in premise:
        reader = joint_vacancy_reader(premise, origins, frame) if version == 2 else None
        if reader is None:
            return None
        material = dict(version=version, parent=scope, parents=[r["event"] for r in trials], origins=origins, **reader)
        return dict(definition=semantic_digest(material), material=material)
    template = premise["template"]
    colors = {p[2] for p in template}
    if len(colors) != 1:
        return None
    dx, dy = premise["delta"]
    locations = []
    for origin in origins:
        if entry_palette(frame, template, origin, premise["delta"]) != premise["entry_colors"]:
            return None
        cells = {(origin[0]+x, origin[1]+y) for x, y, _ in template}
        released = cells - {(x+dx, y+dy) for x, y in cells}
        if not released:
            return None
        locations.append(list(min(released)))
    predictions = [[i == j for j in origins] for i in origins]
    pairs, columns = [], []
    for i, left in enumerate(predictions):
        for j, right in enumerate(predictions[i+1:], i+1):
            pairs.append([i+1, j+1])
            columns.append([k for k, (a, b) in enumerate(zip(left, right), 1) if a != b])
    material = dict(parent=scope, parents=[r["event"] for r in trials], origins=origins,
                    locations=locations, color=colors.pop(), answers=predictions,
                    cover=minimal_distinction_cover(columns, pairs))
    if version == 2:
        material["version"] = version
    return dict(definition=semantic_digest(material), material=material)


def next_role_readout(premise, scope, trials, state, frame):
    from scripts.v14_public_validation import semantic_digest

    origins = sorted(state["possible"])
    parents = [r["event"] for r in trials]
    used = [r["point"] for r in trials if "point" in r]
    sites = {}
    joint = premise.get("joint")
    ports = ([(p["offset"], p["delta"], joint["cohorts"][p["cohort"]-1]["template"]) for p in joint["ports"]]
             if joint else [((0, 0), premise["delta"], premise["template"])])

    def finish(reason, child=None):
        return dict(reason=reason, parents=parents, origins=origins, used=used, reader=child and child["definition"],
                    reopen=None if child else "new_visible_binding_or_history"), child

    if not origins:
        return finish("no_viable_binding")
    for i, (x, y) in enumerate(origins):
        old, moved = set(), {}
        for (a, b), (dx, dy), template in ports:
            for u, v, color in template:
                p = x+a+u, y+b+v
                q = p[0]+dx, p[1]+dy
                if not (0 <= q[1] < len(frame) and 0 <= q[0] < len(frame[q[1]])):
                    return finish("outside_frame")
                if p in old or q in moved or frame[p[1]][p[0]] != color:
                    return finish("incompatible_binding")
                old.add(p)
                moved[q] = color
        if sorted({frame[v][u] for u, v in moved.keys()-old}) != premise["entry_colors"]:
            return finish("unverified_entry")
        for u, v in old | moved.keys():
            if moved.get((u, v)) != frame[v][u]:
                sites.setdefault((u, v), set()).add(i)
    choices = sites.keys() - set(map(tuple, used))
    if not choices:
        return finish("readouts_exhausted" if sites else "same_visible_support")
    stationary = all(len(sites[p]) == len(origins) for p in choices)
    population = len(origins) + stationary

    def worst(p):
        return max(len(sites[p]), population-len(sites[p]))

    point = min(choices, key=lambda p: (worst(p), p))
    x, y = point
    k = len(sites[point])
    material = dict(version=3, parent=scope, parents=parents, origins=origins, locations=[[x, y]],
                    colors=[frame[y][x]], answers=[[i in sites[point]] for i in range(len(origins))],
                    stationary=stationary, alternatives=len(choices), population=population, worst=worst(point),
                    guaranteed=population-worst(point),
                    unresolved_pairs=sum(a*(a-1)//2 for a in (k, population-k)))
    return finish("proposed", dict(material=material, definition=semantic_digest(material)))


def checked_role_requests(decision, history, candidates, frame, recursive):
    from scripts.v14_public_validation import semantic_digest

    required = {}
    arb = decision.get("task_arbitration") or {}
    for request in decision.get("discovery_obligations", ()):
        if request["kind"] != "role_readout":
            continue
        premise, scope = request["premise"], request["scope"]
        if not recursive or scope != semantic_digest(premise) or scope in required:
            raise ValueError("Duplicate or unbound role readout")
        cases = [c["origin"] for c in premise["cases"] if c["forecast"] != "outside_entry_scope"]
        trials = history.get(scope, [])
        state = role_state(trials, cases)
        witness, reader = next_role_readout(premise, scope, trials, state, frame)
        if (state["status"] not in ("ambiguous", "unobserved") or request["witness"] != witness
                or not set(witness["parents"]) <= set(request["reads"])):
            raise ValueError("Role readout lost a candidate, parent or reopening condition")
        if reader:
            consumers = sorted(p["question"] for p in candidates if p["role_binding_probe"]["scope"] == scope)
        else:
            consumers = sorted(p["question"] for p in arb.get("candidates", ())
                               if p["action"] == premise["action"] and p["reason"] in
                               ("test_context_suffix", "test_conditional_history", "test_context_transfer",
                                "test_history_response"))
        served = [q for q in consumers if q in arb.get("served", ())]
        stage = (("scheduled" if served else "offered") if reader else
                 ("blocked" if not consumers else "preparation_scheduled" if served else "preparation_offered"))
        if (reader and len(consumers) != 1 or request.get("service") !=
                dict(stage=stage, consumers=consumers, served=served)):
            raise ValueError("Role readout lost its ordinary consumer or preparation")
        required[scope] = reader
    if recursive and decision.get("role_readout_scopes") != list(required):
        raise ValueError("Missing role readout obligation")
    offers = {p["role_binding_probe"]["scope"]: p["role_binding_probe"]["residual"] for p in candidates
              if p["role_binding_probe"].get("residual", {}).get("material", {}).get("version") == 3}
    if offers != {k: v for k, v in required.items() if v}:
        raise ValueError("Ready role readouts and ordinary proposals disagree")
    return required


def role_evidence(trials):
    start = next((i for i, r in enumerate(trials) if r.get("residual_version") == 2), 0)
    blocked = {r["group"] for r in trials[:start]}
    return [r for r in trials[start:] if r["group"] not in blocked]


def role_state(trials, initial):
    if not trials:
        return dict(status="unobserved", possible=initial, distinct_groups=False)
    choices = [set(map(tuple, r["possible"])) for r in trials]
    points = sorted(set.intersection(*choices))
    if not points and any(choices):
        union = sorted(set.union(*choices))
        return dict(status="conflicted", possible=list(map(list, union)), distinct_groups=False)
    evidence = role_evidence(trials)
    distinguished = len(points) == 1 and bool(evidence) and all(r["status"] == "distinguished" for r in evidence)
    status = "distinguished" if distinguished else ("ambiguous" if points else "refuted")
    return dict(status=status, possible=list(map(list, points)),
                distinct_groups=distinguished and len({r["group"] for r in evidence if r["group"] is not None}) > 1)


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


def role_validation(trials, state):
    if state["status"] != "distinguished":
        return None
    groups, reads = set(), []
    for row in role_evidence(trials):
        if row["status"] == "distinguished" and row["group"] is not None and row["group"] not in groups:
            groups.add(row["group"])
            reads.append(row["event"])
        if len(reads) == 2:
            break
    return dict(origin=state["possible"][0], reads=reads) if reads else None


def role_control_definition(probe, prior, previous_action, *, object_version=False):
    premise, origin = probe["premise"], probe["validation"]["origin"]
    case, = [c for c in premise["cases"] if c["origin"] == origin and c["forecast"] == "predicted"]
    if "joint" in premise:
        expected = joint_projected_census(premise["joint"], case)
    else:
        expected = sorted([a for a in premise["anchors"] if a != origin] + [case["destination"]])
    context = dict(game_id=prior["game_id"], guid=prior["guid"], scene=premise["context"],
                   previous=[previous_action["id"], previous_action.get("x", -1), previous_action.get("y", -1)],
                   history=None)
    target = dict(binding=probe["scope"], origin=origin, expected=expected)
    read = (probe.get("action_object") or {}).get("read")
    if object_version and read is not None:
        target["interpretation"] = dict(unit=read["unit"], version=read["version"])
    if "residual" in probe:
        child = probe["residual"]
        material = child["material"]
        target["residual"] = dict(definition=child["definition"],
                                  actual=material["answers"][material["origins"].index(origin)])
    return dict(owner="relation", context=context, action=premise["action"], target=target, ports=[])


def checked_role_bindings(decision, check, event, prior, response, receipt, check_at, coverage, scopes, history, *,
                          enabled=False, control_grants=None, clicked_roles=False, joint_roles=False,
                          action_objects=None, strict_origins=False, recursive=False):
    arbitration = decision.get("task_arbitration") or {}
    relation = check.get("public_relation_feedback") or {}
    reported = relation.get("role_bindings", {})
    reasons = ROLE_REASONS + ROLE_CONTROL_REASONS
    contracts = {c["question"]: c for c in decision.get("question_contracts", ())
                 if "role_binding_probe" in c or c["reason"] in reasons}
    candidates = [p for p in arbitration.get("candidates", ())
                  if "role_binding_probe" in p or p["reason"] in reasons]
    required = checked_role_requests(decision, history, candidates, prior["frame"][-1] if recursive else None, recursive)
    if not (candidates or contracts or reported):
        return {}
    from scripts.v14_public_validation import action_object_role_obligation, receipt_boundary, semantic_digest
    from tests.bench.v14_program_process import public_context

    if not enabled or coverage is None or event["completion"] != "confirmed":
        raise ValueError("Motion-role experiment has no confirmed public prefix")
    served = {p["question"]: p for p in candidates if p["question"] in arbitration["served"]}
    shared = {p["question"] for p in candidates if p["action"] == event["action"] and p["reason"] == "apply_role_control"}
    if (len({p["question"] for p in candidates}) != len(candidates)
            or set(served) != set(contracts) or set(contracts) != set(reported)
            or set(arbitration.get("shared_role_controls", ())) != shared or not shared <= served.keys()):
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
    click_groups = None
    for p in candidates:
        probe = p["role_binding_probe"]
        premise = probe["premise"]
        action, key = p["action"], probe["scope"]
        question = p["question"]
        if (p["source"] != "relation" or not p["ready"] or key != semantic_digest(premise)
                or action != premise["action"] or action["id"] == 0
                or action["id"] not in prior["available_actions"]
                or (premise["game"], premise["level"], premise["context"], premise["history"])
                != (prior["game_id"], prior["levels_completed"], context, history_cell)):
            raise ValueError("Motion-role proposal changed its public action, context or history")
        source, source_after = receipt(premise["training"])
        parent, source_before = receipt(premise["training_before"])
        source_check = check_at(source["event_id"])
        producer = (source_check.get("public_relation_feedback") or {}).get("producer") or {}
        original_action = source["action"]
        if (source["completion"] != "confirmed" or not parent["sequence"] < source["sequence"] < event["sequence"]
                or source["before_ref"] != parent["event_id"] or original_action["id"] != action["id"]
                or source_before["game_id"] != prior["game_id"]
                or receipt_boundary(source, source_before, source_after) != "continuous"
                or producer.get("key") != premise["producer"]
                or premise["version"] != "observed-" + source["event_id"]):
            raise ValueError("Motion-role proposal changed its training receipt")
        if action["id"] == 6:
            if not clicked_roles or any(set(a) != {"id", "x", "y"} or
                    any(type(a[k]) is not int or not 0 <= a[k] < 64 for k in ("x", "y"))
                    for a in (action, original_action)):
                raise ValueError("Click-driven experiment changed its legal coordinate")
            if click_groups is None:
                click_groups = click_partition(frame)
            source_point = [original_action["x"], original_action["y"]]
            first = click_site(click_partition(source_before["frame"][-1]), source_point, semantic_digest)
            current_site = click_site(click_groups, [action["x"], action["y"]], semantic_digest)
            if ((source_check.get("click_binding") or {}).get("selected") != first
                    or first["kind"] != "object" or current_site["kind"] != "object"
                    or any(first["component"][k] != current_site["component"][k] for k in ("template", "relative"))
                    or premise.get("trigger") != dict(site=current_site, source_point=source_point)):
                raise ValueError("Click-driven experiment lost its original trigger role")
        elif original_action != action or "trigger" in premise:
            raise ValueError("Primitive motion experiment changed its original command")
        training_before, training_after = source_before["frame"][-1], source_after["frame"][-1]
        joint = premise.get("joint")
        if "joint" in premise:
            if not joint_roles or joint is None or {"template", "delta", "anchors"} & premise.keys():
                raise ValueError("Motion-role proposal used an undeclared joint comparison")
            cases, identity = checked_joint_cases(premise, frame, training_before, training_after,
                                                  source_check.get("evidence") or {})
        else:
            cases, identity = checked_single_cases(premise, frame, training_before, training_after)
        comparison = ((action["id"], action.get("x", -1), action.get("y", -1)), identity)
        if comparison in comparisons:
            raise ValueError("Equivalent motion-role comparisons voted more than once")
        comparisons.add(comparison)
        predicted = [case for case in cases if case["forecast"] == "predicted"]
        separation = (len(predicted) if joint is None else len({semantic_digest(c["changes"]) for c in predicted})) - 1
        local = key in required and required[key] is not None
        if premise["cases"] != cases or (separation <= 0 and not local) or probe["separation"] != max(0, separation):
            raise ValueError("Motion-role proposal changed the original eligible candidates")
        initial = [c["origin"] for c in cases if c["forecast"] != "outside_entry_scope"]
        trials = history.get(key, [])
        previous = role_state(trials, initial)
        validation = role_validation(trials, previous)
        version = probe.get("residual", {}).get("material", {}).get("version", 1)
        residual = required[key] if local else residual_role_probe(premise, key, trials, previous, frame, version)
        if local and (validation or previous["distinct_groups"] or not any(c["forecast"] == "unread" for c in cases)):
            raise ValueError("Local readout cannot certify an object")
        if residual is None and any("residual" in t for t in trials):
            raise ValueError("Role revalidation lost its distinguishing read")
        parents = residual["material"]["parents"] if residual else []
        if (probe["validation"] != validation or probe.get("residual") != residual
                or probe["reads"] != list(dict.fromkeys([parent["event_id"], source["event_id"], *reads, *parents]))
                or previous["status"] != "unobserved" and validation is None and residual is None
                and not (recursive and previous["status"] == "distinguished" and not previous["distinct_groups"])):
            raise ValueError("Motion-role proposal changed the evidence for revalidation")
        action_object = None if local or action_objects is None or joint is None else action_object_role_obligation(
            action_objects, probe, before_ref, joint_cover=decision.get("action_object_contract_version") == 6)
        if probe.get("action_object") != action_object:
            raise ValueError("Joint role proposal changed its independently derived action–object obligation")
        summary, definition, grant = None, None, None
        if previous["distinct_groups"] and (action_object is None or action_object["read"] is not None):
            if control_grants is None:
                raise ValueError("Motion-role control has no scoped qualification registry")
            definition = role_control_definition(probe, prior, receipt(before_ref)[0]["action"],
                object_version=decision.get("control_object_proof_version") == 1)
            control_scope = digest(definition)
            old_control = control_grants.get(control_scope)
            if old_control is not None and old_control["withdrawn"]:
                raise ValueError("Motion-role proposal reused a withdrawn qualification")
            grant = None if old_control is None else old_control["grant"]
            summary = dict(scope=control_scope, mode="validate" if grant is None else "adopt",
                           grant=None if grant is None else grant["id"])
            reason = ROLE_CONTROL_REASONS[grant is not None]
            separation = 0
            domain = dict(unit="controlled_contrast" if grant is None else "control", target=[reason, control_scope])
        else:
            reason = ROLE_REASONS[validation is not None]
            if residual:
                separation = residual["material"]["guaranteed"] if local else len(residual["material"]["origins"]) - 1
            domain = dict(unit="excluded_models", target=[reason, residual["definition"] if residual else key])
        if (p["reason"] != reason or p.get("control_use") != summary or p["control"] is not (grant is not None)
                or p["contrast"] is not (summary is not None and grant is None) or p["information"] != 0
                or p["separation"] != separation or p["unit"] != domain["unit"] or p["comparison_domain"] != domain
                or p["comparison_scope"] != digest(domain)
                or question != semantic_digest(["relation", domain["target"]])):
            raise ValueError("Motion-role proposal changed its original comparison or qualification")
        if question not in served:
            continue
        if action["id"] == 6 and (check.get("click_binding") or {}).get("selected") != current_site:
            raise ValueError("Motion-role receipt changed its confirmed click binding")
        contract = contracts[question]
        if (contract["role_binding_probe"] != probe or contract["action"] != action or action != event["action"]
                or contract["reason"] != reason or contract["source"] != "relation" or contract["before_ref"] != before_ref
                or contract.get("role_control") != summary):
            raise ValueError("Motion-role question changed the selected command or frozen comparison")
        use = contract.get("control_use")
        chosen = arbitration["choice"]["question"] == question
        if definition is not None and chosen:
            expected_training = sorted({premise["training"], *validation["reads"],
                                        *(probe["reads"] if residual else ())})
            if (use is None or use["definition"] != definition or use["grant"] != grant or
                    use["training"] != expected_training):
                raise ValueError("Motion-role control changed its two validation groups or joint output")
        elif use is not None:
            raise ValueError("An auxiliary motion-role reader claimed the selected control")
        group = (decision.get("repeat_confirmation") or {}).get("group", ref)
        covered = (check.get("coverage") or {}).get("confirmation_group")
        if strict_origins and check.get("repeat_confirmation") is None:
            group = None
        if relation["confirmation_group"] != group or (covered if strict_origins else covered or ref) != group:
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
        after = None
        compatible, refuted = [], []
        possible = initial
        status = "unread"
        observation = {}
        if readable:
            if joint is None:
                after = template_anchors(frames[-1], identity[0])
                anchors = premise["anchors"]
                removed = [a for a in anchors if a not in after]
                added = [a for a in after if a not in anchors]
            else:
                after, observed = joint_census_changes(joint, frames[-1])
            for case in predicted:
                if joint is None:
                    matched = removed == [case["origin"]] and added == [case["destination"]]
                else:
                    matched = observed == case["changes"]
                (compatible if matched else refuted).append(case["origin"])
            unknown = [c["origin"] for c in cases if c["forecast"] == "unread"]
            if residual:
                m = residual["material"]
                actual = [frames[-1][y][x] != (m["colors"][k] if joint or local else m["color"])
                          for k, (x, y) in enumerate(m["locations"])]
                survivors = [p for p, v in zip(m["origins"], m["answers"], strict=True) if v == actual]
                if local and m["stationary"] and not survivors:
                    survivors = m["origins"]
                refuted = [list(p) for p in sorted({tuple(p) for p in refuted} |
                           {tuple(p) for p in m["origins"] if p not in survivors})]
                compatible = [p for p in compatible if p in survivors]
                unknown = [p for p in unknown if p in survivors]
                observation["residual"] = dict(definition=residual["definition"], actual=actual)
            possible = sorted(compatible + unknown)
            status = "distinguished" if not local and len(compatible) == 1 and not unknown else ("ambiguous" if possible else "refuted")
        row = dict(event=ref, group=group, status=status, possible=possible)
        known_match = previous["distinct_groups"] and status == "distinguished" and possible == previous["possible"]
        new_read = status != "unread" and not known_match and not any(
            (r["group"], r["status"], r["possible"]) == (group, status, possible) and
            (not local or r.get("residual") == residual["definition"]) for r in trials)
        trial = dict(row)
        if residual:
            trial.update(residual=residual["definition"], residual_version=version)
            if local:
                trial.update(point=residual["material"]["locations"][0])
        current = role_state([*trials, trial] if new_read else trials, initial)
        answer = dict(**row, scope=key, window=window, anchors=after, compatible=compatible, refuted=refuted,
                      previous=previous, current=current, **observation)
        if answer != reported[question]:
            raise ValueError("Motion-role answer differs from its original public observation")
        if new_read:
            history.setdefault(key, []).append(trial)
        answers[question] = answer
    return answers


def checked_shared_role_control(decision, check, role_bindings, registry):
    withdrawals = []
    settled = {c["control_use"]["scope"] for c in decision.get("question_contracts", ()) if "control_use" in c}
    for contract in decision.get("question_contracts", ()):
        control = contract.get("role_control")
        if control is None or control["mode"] != "adopt" or "control_use" in contract:
            continue
        question, scope = contract["question"], control["scope"]
        if scope in settled:
            continue
        answer = role_bindings[question]
        if not answer["window"]["readable"] or contract["role_binding_probe"]["validation"]["origin"] in answer["compatible"]:
            continue
        old = registry[scope]
        grant = old["grant"]
        if old["withdrawn"] or grant["id"] != control["grant"]:
            raise ValueError("Shared role observation changed its original qualification")
        event = answer["event"]
        evidence = dict(event=event, scope=scope, question=question, answer=answer)
        withdrawal = dict(event=event, grant=grant["id"], evidence=digest(evidence))
        old["withdrawn"] = True
        old["refutation"] = withdrawal
        settled.add(scope)
        withdrawals.append(dict(scope=scope, question=question, withdrawal=withdrawal))
    if withdrawals != check.get("role_control_withdrawals", []):
        raise ValueError("Shared role observation lost its own control withdrawal")
    return withdrawals
