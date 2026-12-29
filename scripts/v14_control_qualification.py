"""Re-read a scoped control validation or use on the original public response."""

from collections import Counter
from hashlib import sha256
import json

from tests.bench.v14_computation_process import action_key, digest, response_context
from tests.bench.v14_numeric_process import components, shape
from tests.bench.v14_preimage_evidence import PROVEN, REFUTED, UNKNOWN, joint_result


def visual_value(frame, field):
    box = field["box"]
    x, y, width, height = (box[k] for k in ("x", "y", "width", "height"))
    scale = field["scale"]
    if (scale <= 0 or width % scale or height % scale or x < 0 or y < 0 or
            y+height > len(frame) or any(x+width > len(row) for row in frame[y:y+height])):
        return None
    width, height = width//scale, height//scale
    if width*height > 64:
        return None
    pigment, mask = None, 0
    for i in range(height):
        for j in range(width):
            a, b = x+j*scale, y+i*scale
            color = frame[b][a]
            if any(frame[v][u] != color for v in range(b,b+scale) for u in range(a,a+scale)):
                return None
            if color != field["background"]:
                if pigment is not None and pigment != color:
                    return None
                pigment = color
                mask |= 1 << (i*width+j)
    return None if pigment is None else dict(width=width,height=height,mask=str(mask),pigment=pigment)


def spatial_result(target, event, prior, response):
    from scripts.v14_public_validation import receipt_boundary, spatial_role_binding

    before = prior["frame"][-1]
    templates = [target["role"], *target["orientations"]]
    if spatial_role_binding(before,templates)[1] != target["binding"]:
        raise ValueError("Control scope lost its original spatial role")
    frames = response["frame"]
    if (receipt_boundary(event,prior,response) != "continuous" or
            any(list(map(len,f))!=list(map(len,before)) for f in frames)):
        return dict(status="unread",final=None,signal=None)
    roles = [spatial_role_binding(f,templates)[1] for f in frames]
    if any(r is None for r in roles):
        return dict(status="unread",final=None,signal=None)
    final = roles[-1]
    matches = final["point"]==target["destination"] and target["orientation"] in (None,final["orientation"])
    port = target["signal"]
    reading = None if port is None else visual_value(frames[-1],port["field"])
    status = ("refuted" if not matches else "supported" if port is None else
              "unread" if reading is None else "supported" if reading==port["expected"] else "refuted")
    if "meter_motion" in target:
        from scripts.v21_metered_motion import transition
        outcome = transition(target["role"], target["binding"]["point"], target["destination"],
                             target["meter_motion"], prior, response)
        if outcome is None or len(frames) != 1:
            status = "unread"
        elif not outcome["complete"]:
            status = "refuted"
        return dict(status=status, final=final, signal=reading, meter_motion=outcome)
    return dict(status=status,final=final,signal=reading)


def preparation_value(query, raw, action, *, history=None, typed=()):
    from scripts.v14_public_validation import program_guard_truth, semantic_digest
    from tests.bench.v14_construction_process import components as grouped

    kind = query["kind"]
    frame = raw["frame"][-1]
    if kind=="joint_effect_values":
        answers = [joint_result(query["rows"],[r for r in typed if r["model"]==model])
                   for model in {r["model"] for r in typed}]
        return PROVEN if PROVEN in answers else REFUTED if answers and set(answers)=={REFUTED} else UNKNOWN
    if kind=="joint_public_rows":
        values = [frame[y][x]==color if 0<=y<len(frame) and 0<=x<len(frame[y]) else None
                  for x,y,color in query["rows"]]
        return REFUTED if False in values else PROVEN if values and None not in values else UNKNOWN
    if kind=="observed_context":
        return PROVEN if response_context(raw)==query["context"] else REFUTED
    if kind=="solid_rectangle":
        x,y,u,v=query["box"]
        pixels={(a,b) for a in range(x,u+1) for b in range(y,v+1)}
        return PROVEN if (query["color"],pixels) in components(frame) else REFUTED
    if kind=="role_output":
        role = set(map(tuple,query["role"]))
        return PROVEN if any({(x,y,color) for x,y in pixels}==role for color,pixels in components(frame)) else REFUTED
    if kind in ("template_membership","interface_query"):
        owners, groups, _ = grouped(frame,False)
        names = [semantic_digest(shape(color,cells)) for color,cells in groups]
        adjacent = {tuple(sorted((names[i],names[j]))) for (x,y),i in owners.items()
                    for p in ((x+1,y),(x,y+1)) if (j:=owners.get(p)) is not None and j!=i}
        result = program_guard_truth(query,dict(counts=Counter(names),adjacent=list(map(list,adjacent)),
                                                   previous_action=action["id"],history=history))
        return PROVEN if result is True else REFUTED if result is False else UNKNOWN
    return UNKNOWN


def goal_result(target,event,prior,response,*,history=None,typed=(),successor_history=None,receipt=None,
                contact_binding=None):
    from scripts.v14_public_validation import receipt_boundary, semantic_digest
    from tests.bench.v14_computation_process import frame_identity

    boundary=receipt_boundary(event,prior,response)
    if target["operation"]=="apply_public_goal_producer":
        advanced=(response["state"]=="WIN" or response["levels_completed"]>prior["levels_completed"]
                  ) if boundary in ("continuous","level_boundary") else None
        return dict(status="unread" if advanced is None else "supported" if advanced else "refuted",advanced=advanced)
    extent=list(map(len,response["frame"][-1]))==list(map(len,prior["frame"][-1]))
    value=preparation_value(target["preparation"],response,event["action"],history=history,typed=typed
                            ) if boundary=="continuous" and extent else UNKNOWN
    if contact_binding is not None and boundary == "continuous" and extent:
        from scripts.v21_contact_boundary import contact_receipt_value
        value = contact_receipt_value(contact_binding, response)
    if step := target.get("successor"):
        if "branches" in step:
            shape, frame = frame_identity(response["frame"][-1])
            matches = [b for b in step["branches"] if b["successor"]["frame"] == frame
                       and b["successor"]["shape"] == shape
                       and b["successor"]["level"] == response["levels_completed"]
                       and b["successor"]["actions"] == sorted(response["available_actions"])]
            if not matches or any(b["successor"] != matches[0]["successor"] for b in matches):
                status = "refuted" if not matches and boundary in ("continuous", "level_boundary") else "unread"
                return dict(status=status, preparation=value, successor=None, indices=[], next_action=None, prepares=False)
            selected = matches[0]["successor"]
            result = goal_result(dict(target, successor=selected), event, prior, response, history=history,
                                 typed=typed, successor_history=successor_history, receipt=receipt, contact_binding=contact_binding)
            return dict(result, indices=sorted({i for b in matches for i in b["indices"]}),
                        next_action=selected["next_action"], prepares=selected["prepares"])
        if boundary not in ("continuous", "level_boundary"):
            return dict(status="unread", preparation=value, successor=None)
        expected_history = step["history_version"]
        observed = successor_history if expected_history is not None else None
        read = history_evidence(observed,response,event["event_id"],receipt)
        version = semantic_digest([read["definition"],read["value"]]) if read is not None else None
        dimensions, frame = frame_identity(response["frame"][-1])
        measured = dict(frame=frame,shape=dimensions,actions=sorted(response["available_actions"]),
                        level=response["levels_completed"],state=response["state"],history=observed)
        matches = (all(measured[k]==step[k] for k in ("frame","shape","actions","level"))
                   and response["state"]=="NOT_FINISHED" and response["win_levels"]==prior["win_levels"])
        refuted = (not matches or expected_history is not None and read is not None and version!=expected_history
                   or step["prepares"] and value==REFUTED)
        unread = (expected_history is not None and read is None or step["prepares"] and value!=PROVEN)
        if "contact_boundary" in target:
            unread |= value == UNKNOWN
            refuted |= not step["prepares"] and value == PROVEN
        return dict(status="refuted" if refuted else "unread" if unread else "supported",preparation=value,successor=measured)
    return dict(status={PROVEN:"supported",REFUTED:"refuted",UNKNOWN:"unread"}[value],preparation=value)


def policy_suffix(steps, belief, command):
    """Reconstruct a continuation from the frozen graph, including shared descendants."""
    pending, seen, selected = [(tuple(belief), tuple(command))], set(), []
    for current in pending:
        if current in seen:
            continue
        seen.add(current)
        rows = [s for s in steps if (tuple(s["belief"]), tuple(s["action"])) == current]
        selected.extend(rows)
        pending.extend((tuple(r["next_belief"]), tuple(r["next_command"]))
                       for r in sorted(rows, key=lambda s: s["label"]) if r["next_command"] is not None)
    return selected


def checked_public_branches(steps, command, level, rank):
    from scripts.v14_public_validation import semantic_digest

    nodes = {}
    for step in steps:
        nodes.setdefault((tuple(step["belief"]), tuple(step["action"])), []).append(step)
    if steps != policy_suffix(steps, steps[0]["belief"], steps[0]["action"]) or steps[0]["rank"] != rank:
        raise ValueError("Unreachable or reordered policy nodes")
    for (belief, _), rows in nodes.items():
        if (not belief or list(belief) != sorted({s["before"] for s in rows})
                or len({tuple(s["action"]) for s in rows}) != 1):
            raise ValueError("Inconsistent command or incomplete input belief")
        branches, continuations = {}, {}
        for s in rows:
            target = s["successor"]
            label = semantic_digest({k: target[k] for k in ("frame", "shape", "actions")})
            if label != s["label"] or target["level"] != level:
                raise ValueError("Policy branch uses an invisible observation or another level")
            branches.setdefault(label, set()).add(s["after"])
            outcome = (s["next_command"], target["prepares"], target["next_action"])
            if continuations.setdefault(label, outcome) != outcome:
                raise ValueError("Indistinguishable successors received different continuations")
        worst = 0
        for s in rows:
            successor = s["successor"]
            states = sorted(branches[s["label"]])
            children = nodes.get((tuple(states), tuple(action_key(successor["next_action"]))), [])
            key = children[0]["action"] if children else action_key(command)
            aid, x, y = key
            if (states != s["next_belief"] or successor["prepares"] is not (not children)
                    or s["next_command"] != (key if children else None)
                    or action_key(successor["next_action"]) != key or aid not in successor["actions"]
                    or not (0 <= x < 64 and 0 <= y < 64 if aid == 6 else x == y == -1)):
                raise ValueError("Goal policy dropped a visible branch or changed its next command")
            worst = max(worst, children[0]["rank"] if children else 0)
        if any(r["rank"] != 1 + worst for r in rows):
            raise ValueError("Goal policy rank differs from its worst visible branch")


def checked_joint_policy_edges(steps, proof, successors):
    """Match every selected node to all its original bindings, including coincident edges."""
    from scripts.v14_public_validation import semantic_digest

    inputs, targets = proof["projected_inputs"], set(proof["goal"])
    views = {v["id"]: v for v in inputs["views"]}
    bindings = {(r["state"], tuple(r["action"])): r for r in inputs["bindings"]}
    nodes = {}
    for step in steps:
        nodes.setdefault((tuple(step["belief"]), tuple(step["action"])), []).append(step)
    for (belief, action), rows in nodes.items():
        branches, _ = successors(belief, action)
        if not branches or targets.issuperset(belief):
            raise ValueError("Joint goal policy expanded a terminal or incomplete information set")
        # projected_rows walks numeric state order, then the original edge
        # vector. Several bindings can have the very same visible successor.
        edges, support_reads = [], {}
        for state in belief:
            binding = bindings[state, action]
            edges.extend((state, edge) for edge in binding["edges"])
            for support in binding["receipts"]:
                support_reads.setdefault((state, support["rule"]), set()).update(support["reads"])
        if len(edges) != len(rows):
            raise ValueError("Joint goal policy dropped or duplicated a projected binding")
        for row, (state, edge) in zip(rows, edges, strict=True):
            target, rule, evidence = edge["target"], edge["rule"], edge.get("joint_goal")
            visible = {k: views[target][k] for k in ("frame", "shape", "actions")}
            label = semantic_digest(visible)
            next_belief = sorted(branches[label])
            terminal = targets.issuperset(next_belief)
            successor = row["successor"]
            reads = sorted(support_reads[state, rule])
            if (row["before"] != state or row["after"] != target or row["rule"] != rule
                    or semantic_digest(row["expected"]) != semantic_digest(edge["expected"])
                    or row.get("support_reads") != reads or row["label"] != label
                    or row["next_belief"] != next_belief or any(successor[k] != v for k, v in visible.items())
                    or successor["history_version"] != proof["versions"].get(f"public-history-state-{target}")
                    or any(p["definition_version"] != proof["versions"][rule] for p in row.get("control_proofs", ()))
                    or semantic_digest(row.get("joint_goal")) != semantic_digest(evidence)
                    or (evidence is not None) != ("joint_goal" in inputs)
                    or evidence is not None and row.get("receipt_successor") != evidence["witness"]):
                raise ValueError("Joint goal step differs from its original edge, witness or observation")
            if (successor["prepares"] is not terminal or evidence is not None and (
                    evidence["terminal"] is not terminal or terminal and (
                        not evidence["eligible"] or successor["next_action"] != inputs["joint_goal"]["goal_action"]))):
                raise ValueError("Joint goal step changed the terminal preparation or goal action")


def checked_joint_goal_trace(decision, event, *, all_goals=False):
    """Bind the selected goal to its original graph. Older V3 sessions only require joint goals."""
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.check_real_public import checked_root_consequence

    note = decision.get("policy") or {}
    if not isinstance(note, dict) or "goal_plan" not in note:
        return
    goal = note.get("goal")
    preparation = goal.get("preparation") if isinstance(goal, dict) else None
    joint = isinstance(preparation, dict) and preparation.get("kind") == "joint_effect_values"
    if not joint and not all_goals:
        return
    plan = note["goal_plan"]
    if plan["previous"] is not None:
        # checked_goal_recheck requires the exact suffix of the confirmed parent.
        return
    arb, steps = decision["task_arbitration"], note["steps"]
    choice = arb["choice"]
    root = choice.get("root_consequence") or {}
    domain = root.get("domain") or {}
    ref = domain.get("projection")
    proof = arb.get("planning_proofs", {}).get(ref)
    action = action_key(event["action"])
    # planning_wire orders integer ids by repr. projected_belief uses numeric order.
    if (not proof or not steps or plan["root_command"] != event["command_ref"]
            or note["operation"] != "regress_public_goal" or choice["source"] != "public_goal"
            or choice["action"] != event["action"] or choice["subject"] != [goal["definition"], note["operation"], action]
            or domain["before_ref"] != event["before_ref"] or domain["goal_ref"] != goal["definition"]
            or semantic_digest(proof["projected_inputs"].get("joint_goal")) != semantic_digest(goal if joint else None)
            or root["action"] != action or steps[0]["action"] != action
            or steps[0]["belief"] != sorted(proof["belief"]) or note["projected_state"] != steps[0]["before"]
            or semantic_digest(steps) != note["projected_steps_sha256"]):
        raise ValueError("Selected joint goal lost its original planning graph, goal or command")
    cache = {}
    checked_root_consequence(root, arb, cache)
    checked_public_branches(steps, goal["goal_action"], goal["level"], plan["rank"])
    checked_joint_policy_edges(steps, proof, cache[ref][0])
    return proof


def checked_goal_plan_step(note, projection, action, prior, event, ports=()):
    from scripts.v14_public_validation import semantic_digest

    plan, steps = note["goal_plan"], note["steps"]
    if (note["operation"]!="regress_public_goal" or not steps or steps[0]["before"]!=note["projected_state"]
            or steps[0]["action"]!=action_key(action) or semantic_digest(steps)!=note["projected_steps_sha256"]
            or plan["previous"] not in (None,event["before_ref"])
            or plan["previous"] is None and plan["root_command"]!=event["command_ref"]):
        raise ValueError("Scoped goal changed its frozen preparation path")
    if "rank" in plan:
        checked_public_branches(steps, note["goal"]["goal_action"], prior["levels_completed"], plan["rank"])
    else:
        for i, step in enumerate(steps):
            last = i==len(steps)-1
            next_key = action_key(note["goal"]["goal_action"]) if last else steps[i+1]["action"]
            successor = step["successor"]
            a, x, y = next_key
            legal = (a in successor["actions"] and (0<=x<64 and 0<=y<64 if a==6 else x==y==-1))
            if (not legal or action_key(successor["next_action"])!=next_key or successor["prepares"] is not last
                    or successor["level"]!=prior["levels_completed"] or not last and step["after"]!=steps[i+1]["before"]):
                raise ValueError("Scoped goal omitted a legal next preparation or goal action")
    if choices := note.get("projected_choices"):
        if projection or len(choices) < 2 or "rank" not in plan:
            raise ValueError("A branching projection cannot also select a single outcome")
        heads = [s for s in steps if s["rank"] == plan["rank"]]
        visible = {}
        for s in heads:
            if visible.setdefault(s["label"], s["successor"]) != s["successor"]:
                raise ValueError("Visible goal outcomes disagree on the required history or command")
        branches, offset, covered = [], 0, set()
        for choice in choices:
            width = len(choice["bindings"])
            selected = ports[offset:offset+width]
            expected = {p["channel"]: p["value"] for p in selected}
            matches = [s for s in heads if s["rule"] == choice["rule"]
                       and s["expected"] == expected
                       and s["successor"]["frame"] == choice["projected_sha256"]
                       and s["successor"]["actions"] == choice["coverage"]["next_actions"]]
            if not matches or any(s["successor"] != matches[0]["successor"] or id(s) in covered
                                  for s in matches):
                raise ValueError("A joint projection changed its original successor")
            head = matches[0]["successor"]
            check_successor_projection(choice, head, prior)
            if (not width or len(selected) != width or [p["port"] for p in selected] != list(range(1, width+1))
                    or len(expected) != width
                    or any(p["definition_version"] != choice["mechanism"] for p in selected)):
                raise ValueError("Goal branch lost a bound effect or its mechanism version")
            branches.append(dict(rule=choice["rule"], mechanism=choice["mechanism"], successor=head,
                                 indices=list(range(offset+1, offset+width+1))))
            offset += width
            covered.update(id(s) for s in matches)
        if offset != len(ports) or len(covered) != len(heads):
            raise ValueError("Incomplete set of goal branch projections")
        return dict(branches=branches)
    head = steps[0]["successor"]
    if "rank" in plan and any(s["rank"] == plan["rank"] and
                              any(s[k] != steps[0][k] for k in ("rule", "expected", "successor")) for s in steps):
        raise ValueError("A single projection cannot replace distinct goal branches")
    check_successor_projection(projection, head, prior)
    return head


def check_successor_projection(projection, head, prior):
    from tests.bench.v14_computation_process import frame_identity

    coverage=projection.get("coverage") or {}
    if (not coverage.get("frame_complete") or not coverage.get("action_complete")
            or projection["status"] not in ("witnessed_base","conditioned_projection","witnessed_receipt")
            or coverage["next_actions"]!=head["actions"] or projection["projected_sha256"]!=head["frame"]):
        raise ValueError("Scoped goal lacks its complete frozen public successor")
    frame = [row.copy() for row in prior["frame"][-1]]
    seen=set()
    for x,y,old,new in projection["projected_writes"]:
        if ((x,y) in seen or not (0<=y<len(frame) and 0<=x<len(frame[y])) or frame[y][x]!=old):
            raise ValueError("Scoped goal changed the original public projection")
        seen.add((x,y))
        frame[y][x]=new
    if frame_identity(frame)!=[head["shape"],head["frame"]]:
        raise ValueError("Scoped goal cannot reproduce its projected successor")


def checked_goal_rejections(arb, event):
    """Link every declined plan to the original offer and any open control question."""
    rejected = arb.get("goal_rejections")
    if not isinstance(rejected, list):
        raise ValueError("Missing public goal rejection register")
    continued = []
    for entry in rejected:
        continuation = entry["continuation"]
        question, operation = entry["question"], entry["operation"]
        expected = {"root_command", "previous"}
        if operation == "regress_public_goal":
            expected.add("rank")
            if type(continuation.get("rank")) is not int or continuation["rank"] <= 0:
                raise ValueError("Declined preparation lost its remaining rank")
        elif operation != "apply_public_goal_producer":
            raise ValueError("Unknown declined public goal operation")
        if (set(continuation) != expected or not isinstance(entry["goal"], str) or not entry["goal"]
                or not isinstance(continuation["root_command"], str) or not continuation["root_command"]):
            raise ValueError("Declined goal lacks its original ticket")
        if continuation["previous"] is None:
            if continuation["root_command"] != event["command_ref"] or operation != "regress_public_goal":
                raise ValueError("Declined initial preparation belongs to a different command")
        else:
            continued.append(entry)
        subject = [entry["goal"], operation, action_key(entry["action"])]
        if entry["reason"] == "missing_qualification" and question is None:
            continue
        if entry["reason"] != "missing_control_proof" or not isinstance(question, str):
            raise ValueError("Declined goal lacks a recognized cause")
        requests = [p.get("control_request") for p in arb["candidates"] if p["question"] == question
                    and p["source"] == "public_goal" and p["subject"] == subject
                    and p["action"] == entry["action"] and not p["ready"]
                    and p["reason"] == "await_required_control_proof"]
        blocked = arb["control_blocked"].get(question)
        if not any(r and r["owner"] == "public_goal" and r["subject"] == subject and r["original"] == question
                   and r["missing"] in ("role_binding", "resource_output", "control_proof") for r in requests):
            raise ValueError("Declined goal lost the matching control request")
        if blocked is None and not any(p["ready"] and p["question"] == question for p in arb["candidates"]):
            raise ValueError("Unanswered control request disappeared from the blocked set")
        if blocked is not None and blocked not in requests:
            raise ValueError("Declined goal was blocked by a different control request")
    return continued


def confirmed_goal_branch(steps, rank, observed):
    """Rebuild the continuation from the public output shared by all compatible bindings."""
    rows = [s for s in steps if s["rank"] == rank and
            all(s["successor"][k] == observed[k] for k in ("frame", "shape", "actions", "level"))]
    if not rows or any(s["next_belief"] != rows[0]["next_belief"] or
                       s["next_command"] != rows[0]["next_command"] or
                       s["successor"] != rows[0]["successor"] for s in rows):
        raise ValueError("The observed goal branch has no unambiguous continuation")
    return rows[0]


def checked_goal_recheck(decision, prediction, event, previous, previous_decision, previous_check):
    plan = (previous_decision.get("policy") or {}).get("goal_plan")
    row = decision.get("public_goal_recheck")
    policy = decision.get("policy") or {}
    resumed = policy.get("prepared_goal") or (policy.get("goal_plan") or {}).get("previous")
    arb = decision.get("task_arbitration") or {}
    candidates = [p for p in arb.get("candidates", ()) if p.get("goal_continuation")]
    check_declined = arb.get("action_comparison_version") == 3
    declined = checked_goal_rejections(arb, event) if check_declined else []
    if plan is None:
        if row is not None or resumed or candidates or declined:
            raise ValueError("Public goal continuation has no original confirmed preparation")
        return None
    parent = previous_decision["policy"]
    previous_choice=previous_decision["task_arbitration"]["choice"]["question"]
    if "control_qualifications" in previous_check:
        prior_control, = [r for r in previous_check["control_qualifications"] if r["question"]==previous_choice
                          and r["participation"]=="dispatch"]
    else:
        prior_control=previous_check["control_qualification"]
    feedback = previous_check["policy"]["feedback"]
    suffix = parent["steps"][1:]
    next_action = parent["steps"][0]["successor"]["next_action"]
    if "rank" in plan:
        answer = prior_control["result"]
        if parent.get("projected_choices"):
            next_action = answer["next_action"] if prior_control["status"] == "supported" else None
        if feedback in ("supported", "achieved"):
            if prior_control["status"] != "supported" or not answer.get("successor"):
                raise ValueError("A public goal continued without a confirmed observation")
            branch = confirmed_goal_branch(parent["steps"], plan["rank"], answer["successor"])
            continuation = branch["successor"]
            if (next_action != continuation["next_action"] or continuation["prepares"] is not (feedback == "achieved")
                    or (next_action != parent["goal"]["goal_action"] if feedback == "achieved" else
                        branch["next_command"] != action_key(next_action))):
                raise ValueError("Public goal changed the command of the observed branch")
            if feedback == "supported":
                suffix = policy_suffix(parent["steps"], branch["next_belief"], branch["next_command"])
    link = dict(event=previous["event_id"],root_command=plan["root_command"],state=parent["projected_state"],
                goal=parent["goal"]["definition"],scope=prior_control["scope"],status=prior_control["status"],
                feedback=feedback,next_action=next_action)
    choice = arb["choice"]
    selected = {k:choice[k] for k in ("source","question","action","control")}
    selected["qualification"] = choice.get("control_use")
    if (row is None or row["link"]!=link or row["selected"]!=selected or selected["action"]!=event["action"]
            or link["event"]!=event["before_ref"] or link["event"] not in prediction["event_reads"]
            or choice not in arb["candidates"] or choice["question"] not in arb["served"]):
        raise ValueError("The next actual selection lost its original public goal outcome")
    ticket = dict(root_command=link["root_command"],previous=link["event"])
    if "rank" in plan and feedback == "supported":
        if not suffix or suffix[0]["rank"] >= plan["rank"]:
            raise ValueError("Public goal continuation has no lower-ranked suffix")
        ticket["rank"] = suffix[0]["rank"]
    reason = row["reason"]
    operation = "apply_public_goal_producer" if feedback=="achieved" else "regress_public_goal"
    if check_declined:
        offered = reason in ("offer_goal_action", "offer_next_step")
        if len(candidates) + len(declined) != int(offered):
            raise ValueError("Public goal continuation lost or duplicated its offer")
        if offered and (link["status"] != "supported" or feedback not in ("supported", "achieved")
                        or reason != ("offer_goal_action" if feedback == "achieved" else "offer_next_step")):
            raise ValueError("Public goal offered the wrong continuation")
        for rejection in declined:
            if (rejection["continuation"] != ticket or rejection["goal"] != link["goal"]
                    or rejection["operation"] != operation or rejection["action"] != next_action):
                raise ValueError("Rejected public goal changed its confirmed command or suffix")
    if reason=="interleaved_public_observation":
        if "verify_public_parameter_in_isolated_cognitive_scope" not in prediction.get("assumptions", ()) or resumed or candidates:
            raise ValueError("Public goal reported an interleaved observation without its original command")
    elif link["status"]!="supported" and (reason!=link["status"] or resumed or candidates):
        raise ValueError("Public goal continued through a refuted or unread step")
    for candidate in candidates:
        if (link["status"]!="supported" or feedback not in ("supported","achieved")
                or candidate["source"]!="public_goal" or candidate["goal_continuation"]!=ticket
                or candidate["action"]!=next_action or candidate["subject"][:2]!=[link["goal"],operation]
                or candidate["ready"] and candidate["question"] not in arb.get("branch_continuations", ())):
            raise ValueError("Candidate lost the next binding of its confirmed public goal")
    if resumed:
        binding = policy.get("prepared_goal") or policy["goal_plan"]
        prepares = "prepared_goal" not in policy
        if (choice not in candidates or binding!=ticket or policy["goal"]!=parent["goal"]
                or reason!=("offer_next_step" if prepares else "offer_goal_action")
                or prepares and (feedback!="supported" or policy["steps"]!=suffix)
                or not prepares and (feedback!="achieved" or policy["operation"]!="apply_public_goal_producer")):
            raise ValueError("Actual public goal continuation changed its frozen suffix")
    return row


def goal_binding_rows(goals, link, available):
    """Group legal complete commands, retaining every distinct reader of the command."""
    from scripts.v18_effect_route import concrete
    from tests.bench.v14_policy_evidence import projected_command_legal

    def command(action):
        key = tuple(action_key(action))
        if (all(type(i) is int for i in key) and concrete(key) == action
                and projected_command_legal(dict(actions=available), key)):
            return key

    requests = {}
    for goal in goals:
        key = command(goal["goal_action"])
        if key is not None:
            requests.setdefault(key, set()).add(goal["definition"])
    resumed = continuation = None
    if link and link["status"] == "supported" and link["feedback"] in ("supported", "achieved"):
        resumed = command(link["next_action"])
        if resumed is None:
            raise ValueError("Confirmed preparation lost its legal next command")
        requests.setdefault(resumed, set())
        continuation = dict(root_command=link["root_command"], previous=link["event"], goal=link["goal"])
    return [dict(action=concrete(k), goals=sorted(requests[k]), continuation=continuation if k == resumed else None)
            for k in sorted(requests)]


def checked_goal_menu(decision, rows):
    from scripts.v14_public_validation import semantic_digest

    if semantic_digest(rows) != semantic_digest(decision.get("public_goal_bindings")):
        raise ValueError("Goal bindings differ from their producers or confirmed branch")
    if not rows:
        return
    required = {tuple(action_key(r["action"])) for r in rows}
    counts = Counter(tuple(action_key(c["action"])) for c in decision["candidates"])
    if any(counts[k] != 1 for k in required):
        raise ValueError("Missing or duplicated complete public goal command in the ranking")
    for proof in decision["task_arbitration"]["planning_proofs"].values():
        root = next(set(map(tuple, r["actions"])) for r in proof["enabled"] if r["state"] == 1)
        if not root and 1 in proof["projected_inputs"]["frontier"] and "public-history-state-1" in proof["versions"]:
            continue  # No public history successor could be established.
        if not required <= root:
            raise ValueError("Projection omitted a goal command that had already been ranked")


def checked_public_goal_sources(decision, event, prior, receipt):
    from scripts.v14_public_validation import semantic_digest

    producers = decision.get("goal_producers")
    if producers is None:
        return {}
    menu = sorted(prior["available_actions"])
    goals = {}
    if producers["before_ref"] != event["before_ref"]:
        raise ValueError("Goal producers refer to a different public input")
    for goal in producers["goals"]:
        reads, action = goal["reads"], goal["goal_action"]
        condition = goal["preparation"]
        definition = semantic_digest([prior["levels_completed"], goal["source_level"], menu,
                                      action, condition, sorted(reads)])
        if (goal["relation"] != "public_advancement" or goal["outcome_query"] != "level_increased_or_win"
                or goal["level"] != prior["levels_completed"] or definition != goal["definition"]
                or definition in goals or not reads or len(set(reads)) != len(reads)
                or any(receipt(ref)[0]["sequence"] >= event["sequence"] for ref in reads)):
            raise ValueError("Goal changed its definition, menu or original evidence")
        goals[definition] = goal
        if condition["kind"] == "admissible_contact":
            if action["id"] == 6:
                raise ValueError("A learned contact cannot supply an unobserved click")
            continue
        # Outcome relations cite their source after the producer. Rectangles
        # append the advancing intervention to the original endpoint reads.
        if len(reads) < 2:
            raise ValueError("The goal lacks both preparation and advancement evidence")
        source = reads[-1] if condition["kind"] == "solid_rectangle" else reads[1]
        trial, after = receipt(source)
        _, before = receipt(trial["before_ref"])
        if (trial["action"] != action or trial["completion"] != "confirmed"
                or before["game_id"] != prior["game_id"] or before["levels_completed"] != goal["source_level"]
                or sorted(before["available_actions"]) != menu or action["id"] not in menu
                or not (after["state"] == "WIN" or after["levels_completed"] > before["levels_completed"])
                or condition["kind"] == "observed_context" and (
                    reads != [trial["before_ref"], source] or response_context(before) != condition["context"])):
            raise ValueError("Goal command is not the original advancement intervention")
        if "slot_progress" in condition:
            from scripts.v21_slot_progress import verify_slot_goal
            verify_slot_goal(goal, trial, prior, receipt)
    return goals


def goal_counterexamples(event, prior, action, coverage, scope, receipt):
    """Only prior trials of this complete command in the same pre-action history count."""
    if coverage is None:
        raise ValueError("Goal continuation lost its ordinary visit history")
    current = event["event_id"]
    def history(ref):
        return coverage.suffix(coverage.rows[ref][0], scope)[0]

    context = response_context(prior)
    live = history(current)
    failed = []
    for ref in coverage.contexts.get(context, ()):
        if ref == current or coverage.rows[ref][1] != action_key(action) or history(ref) != live:
            continue
        trial, result = receipt(ref)
        if trial["sequence"] >= event["sequence"]:
            raise ValueError("Goal continuation used a future trial")
        if result["state"] != "WIN" and result["levels_completed"] <= prior["levels_completed"]:
            failed.append(ref)
    return failed


def checked_goal_terminal(row, preparation, failed, rejected):
    """An available, achieved endpoint must produce a ticket or a witnessed qualification failure."""
    if "live" in row:
        raise ValueError("Endpoint cannot report a new projecting step")
    if preparation != PROVEN:
        if (row["reason"] != "goal_action_unavailable"
                or row.get("change") != dict(event=row["link"]["event"], preparation=preparation)):
            raise ValueError("Endpoint changed its preparation reading")
        return
    if row["reason"] != "offer_goal_action" or "change" in row:
        raise ValueError("A proven endpoint was silently skipped")
    # A qualified action can still be blocked by the role/resource request
    # independently checked in checked_goal_rejections.
    if (failed and not rejected or any(r["reason"] != (
            "missing_qualification" if failed else "missing_control_proof") for r in rejected)):
        raise ValueError("Endpoint rejection does not match the same-context counterexamples")


def changed_goal_receipt(steps, event, visits, receipt):
    """A joint terminal must also be rechecked on an additional source of the same outcome."""
    from scripts.v18_effect_route import changed_receipt
    from tests.bench.v14_policy_evidence import observable_successor, projected_public_history

    for step in steps:
        difference = changed_receipt([step], event, visits, receipt)
        if difference:
            return difference
        witness = step.get("receipt_successor")
        if not witness or not (step.get("joint_goal") or {}).get("terminal"):
            continue
        sources, target = [], []
        for ref in visits.get(witness["context"], ()):
            trial, after = receipt(ref)
            if trial["sequence"] >= event["sequence"] or trial["action"] != witness["action"]:
                continue
            before = trial["before_ref"]
            _, origin = receipt(before)
            if (origin["game_id"] != witness["game"] or observable_successor(origin)["frame"] != witness["before"]
                    or projected_public_history(before, len(witness["history"]), receipt) != witness["history"]):
                continue
            sources.append(dict(before=before, event=ref))
            visible = observable_successor(after)
            if all(step["successor"][k] == v for k, v in visible.items()):
                target.append(sources[-1])
        if target != witness["sources"]:
            return dict(state=step["before"], action=step["action"], witness=witness, current=sources or None)
    return None


def checked_bound_suffix(row, steps, proof, remaining, decision, event, prediction, evidence):
    from scripts.v18_effect_route import checked_live_route, route_reads

    reason, rank = row["reason"], steps[0]["rank"]
    if rank >= remaining:
        if (reason != "goal_suffix_unavailable" or "live" in row
                or row.get("change") != dict(rank=rank, remaining=remaining)):
            raise ValueError("Public suffix lost its reserved final goal command")
        return
    offered = reason == "offer_next_step"
    if (not offered and reason not in ("public_history_changed", "projected_receipt_successor_changed",
                                       "dependency_changed", "projected_effect_qualification_changed",
                                       "live_successor_unproved", "frame_patch_changed")
            or ("live" in row) != offered or ("change" in row) == offered
            or not isinstance(row.get("live" if offered else "change"), dict)):
        raise ValueError("Missing or misplaced live proof for the public goal continuation")
    # Reuse the projection verifier on the exact confirmed subtree. The
    # continuation's own history is the predecessor, not a new demonstration.
    cap = dict(goal=dict(reads=[]), route=dict(steps=steps, confirmed=[row["link"]["event"]]))
    if offered:
        cap["live"] = row["live"]
        if not set(route_reads(cap)) <= set(prediction["event_reads"]):
            raise ValueError("Public continuation lost the live or previously projected supporting reads")
    elif reason == "projected_receipt_successor_changed":
        if row["change"] != changed_goal_receipt(steps, event, evidence["visits"], evidence["receipt"]):
            raise ValueError("Rejected public continuation has no changed successor evidence")
        return
    ranking = {tuple(action_key(c["action"])): c["projected_sources"] for c in decision["candidates"]}
    checked_live_route(cap, proof, {} if offered else row, ranking, event, prediction, **evidence)


def checked_public_goal_bindings(decision, prediction, event, prior, parent, row, graph,
                                 *, evidence, coverage, scope, outputs, contact_evidence=None):
    """Retain only the original graph of the selected preparation until its last live consumer."""
    from tests.bench.v14_policy_evidence import observable_successor

    receipt = evidence["receipt"]
    goals = checked_public_goal_sources(decision, event, prior, receipt)
    link = row["link"] if row else None
    blocked = row and decision.get("scoped_use_version") in (4, 5, 6) and row["reason"] in (
        "goal_permission_withdrawn", "goal_boundary_or_unavailable")
    rows = goal_binding_rows(goals.values(), None if blocked else link, prior["available_actions"])
    checked_goal_menu(decision, rows)
    arb = decision["task_arbitration"]
    if (any(p["root_consequence"]["domain"]["goal_ref"] not in goals for p in arb["candidates"]
            if p["source"] == "public_goal" and p.get("root_consequence"))
            or any(r["goal"] not in goals for r in arb["goal_rejections"] if r["continuation"]["previous"] is None)):
        raise ValueError("Public projection lost the goal whose outcome command it was preparing")
    if link:
        reason = link["status"] if link["status"] != "supported" else link["feedback"]
        if link["status"] != "supported" or link["feedback"] not in ("supported", "achieved"):
            if row["reason"] != reason or "change" in row or "live" in row:
                raise ValueError("Non-confirmation incorrectly activated a public goal binding")
        elif not graph:
            raise ValueError("Confirmed public goal lost its original projection")
        elif blocked or row["reason"] == "goal_permission_withdrawn":
            if "change" in row or "live" in row or decision.get("scoped_use_version") not in (3, 4, 5, 6):
                raise ValueError("Revoked goal carried a live binding")
        elif "contact_boundary" in (row.get("change") or {}):
            from scripts.v21_contact_boundary import canonical, checked_contact_input
            change = row["change"]
            original = graph["projected_inputs"]["contact_boundary"]["scope"]
            if (row["reason"] != "goal_action_unavailable" or change["event"] != link["event"]
                    or link["goal"] != original["goal"]["definition"] or change["contact_boundary"] != canonical(original)):
                raise ValueError("Rejected a contact continuation for another purpose")
            current = change["current"]
            if current is None:
                if link["goal"] in goals:
                    raise ValueError("Silently dropped the live contact goal")
            else:
                ready, _ = checked_contact_input(current, goals[link["goal"]], event, receipt, contact_evidence)
                if not set(current["scope"]["sources"] + current["row"]["reads"]) <= set(prediction["event_reads"]):
                    raise ValueError("Rejected a contact without its current reading")
                if (current["scope"] == original and current["row"]["maintain"] is True
                        and (link["feedback"] != "achieved" or ready is True)):
                    raise ValueError("Silently dropped a proven contact continuation")
        elif link["feedback"] == "achieved":
            # The current input is read from all actual output values. This
            # differs from qualifying a future joint terminal, which also
            # requires every witnessed port to have independent support.
            typed = [observation for observation, _, _ in outputs.get(link["event"], ())]
            preparation = preparation_value(parent["goal"]["preparation"], prior,
                                            receipt(link["event"])[0]["action"], typed=typed)
            if parent["goal"]["preparation"]["kind"] == "admissible_contact":
                from scripts.v21_contact_boundary import checked_contact_input
                current = row.get("contact_current")
                ready, _ = checked_contact_input(current, parent["goal"], event, receipt, contact_evidence)
                if (current["scope"] != graph["projected_inputs"]["contact_boundary"]["scope"]
                        or not set(current["scope"]["sources"] + current["row"]["reads"]) <= set(prediction["event_reads"])
                        or ready is not True or current["row"]["maintain"] is not True):
                    raise ValueError("Changed the preparation at contact consumption")
                preparation = PROVEN
            failed = goal_counterexamples(event, prior, link["next_action"], coverage, scope, receipt)
            rejected = [r for r in arb["goal_rejections"] if r["continuation"]["previous"] is not None]
            checked_goal_terminal(row, preparation, failed, rejected)
        else:
            observed = dict(observable_successor(prior), level=prior["levels_completed"])
            branch = confirmed_goal_branch(parent["steps"], parent["goal_plan"]["rank"], observed)
            suffix = policy_suffix(parent["steps"], branch["next_belief"], branch["next_command"])
            checked_bound_suffix(row, suffix, graph, arb["remaining_actions"], decision, event, prediction, evidence)
    policy = decision.get("policy") or {}
    if "goal_plan" not in policy:
        return None
    if policy["goal_plan"]["previous"] is not None:
        return graph  # checked_goal_recheck already matched the complete selected suffix.
    if goals.get(policy["goal"]["definition"]) != policy["goal"]:
        raise ValueError("Selected public preparation does not match its frozen goal producer")
    return checked_joint_goal_trace(decision, event, all_goals=True)


def history_evidence(h, raw, ref, receipt):
    from scripts.v14_public_validation import receipt_boundary, semantic_digest
    from tests.bench.v14_computation_process import frame_identity

    if h is None:
        return None
    scope=h.get("scope",h)
    width, using_receipts=scope["width"],scope["receipts"]
    values, reads=[], []
    for _ in range(width):
        event, output=receipt(ref)
        before=event["before_ref"]
        if not before or receipt_boundary(event,receipt(before)[1],output)!="continuous":
            break
        value=action_key(event["action"])
        if using_receipts:
            value=[value,semantic_digest([response_context(output),[frame_identity(f) for f in output["frame"][:-1]]])]
        values.append(value)
        reads.append(ref)
        ref=before
    values.reverse()
    reads.reverse()
    definition=semantic_digest(["public_pre_action_suffix",response_context(raw),width,using_receipts])
    if h["definition"]!=definition or h["value"]!=values or h["reads"]!=reads:
        raise ValueError("Control history was not read at the original public prefix")
    return dict(definition=definition,value=values)


def checked_control_ports(use, choice, decision, check, facts, windows, event, *, strict_joint_receipt=True):
    effects={q["query_ref"]:q for q in decision.get("effect_declarations",())}
    actual={r["ref"]:r["status"] for r in facts}
    tasks=(decision.get("public_relation_task") or {}).get("transitions",())
    raw=(check.get("public_relation_feedback") or {}).get("feedback") or {}
    declared_refs = {p["query"] for p in use["ports"] if p["query"] is not None}
    def index(rows):
        by_ref = {}
        for row in rows:
            ref = row.get("query_ref")
            if ref not in declared_refs:
                continue
            if not strict_joint_receipt:
                by_ref[ref] = [row]
            elif row.get("event") == event:
                by_ref.setdefault(ref, []).append(row)
        return by_ref
    effect_checks = index(check["effect_query_checks"])
    endpoint_checks = index(q for t in raw.get("transition_checks",()) for q in t.get("queries",()))
    endpoint_votes={q["query"]:q["outcome"] for q in windows}
    positive, results = True, []
    declared=use["definition"]["ports"]
    jointly_required = strict_joint_receipt and sum(p["kind"] == "effect" for p in declared) > 1
    tickets=(use.get("origin") or decision.get("policy") or {}).get("endpoint_queries",())
    if tickets and use["definition"]["target"].get("operation")=="regress_public_endpoint":
        expected=[dict(kind="endpoint",key=t["key"],version=t["version"],signature=t["signature"],
                       forecast=digest(t["expected"]),operand=p)
                  for t in tickets for p in t["required_ports"]]
        if expected!=declared:
            raise ValueError("Goal qualification omitted an original required endpoint")
    if "model_outputs" in choice and any(p["kind"]=="effect" for p in declared):
        selected={(p["port"],p["channel"],p["definition_version"]) for p in choice["model_outputs"]}
        if selected!={(p["port"],p["channel"],p["definition_version"]) for p in declared}:
            raise ValueError("Goal qualification changed its required joint output")
    if len(declared)!=len(use["ports"]):
        raise ValueError("Control qualification omitted a frozen port")
    for p, port in zip(declared,use["ports"]):
        ref=port["query"]
        if p["kind"]=="effect":
            matches={q["query_ref"] for q in effects.values() if q["guard"]=="proven" and q["holds"] is True
                     and q["window"]=="final" and all(k=="kind" or q.get(k)==v for k,v in p.items())}
            candidates=effect_checks.get(ref,())
            def legal(row):
                return row.get("applicability")=="applicable" and row["status"] in ("supported","refuted")
            verified=actual.get(ref)
            if ref is not None and not set(effects[ref]["reads"])<=set(use["training"]):
                raise ValueError("Control qualification omitted the effect training records")
        elif p["kind"]=="endpoint":
            matches={q["query_ref"] for t in tasks if all(t[k]==p[k] for k in ("key","version","signature"))
                     and digest(t["expected"])==p["forecast"]
                     for q in t.get("query_refs",()) if q["operand"]==p["operand"] and q["window"]=="final"}
            candidates=endpoint_checks.get(ref,())
            def legal(row):
                return row["agreement"] in ("established","refuted") and row["status"] in ("established","refuted")
            verified=endpoint_votes.get(ref)
        else:
            raise ValueError("Unsupported control qualification port")
        if port["kind"]!=p["kind"] or ref!=(next(iter(matches)) if len(matches)==1 else None):
            raise ValueError("Control qualification replaced its original port binding")
        readings = set()
        for row in candidates:
            if row.get("observable") is not True or row.get("independent") is not True or not legal(row):
                continue
            measured = row["status"]
            if verified is None:
                positive=False
            elif verified!=measured:
                raise ValueError("Control port disagrees with the original public receipt")
            status = "supported" if measured == "established" else measured
            if jointly_required and p["kind"]=="effect":
                joint=row.get("joint_status")
                status = "refuted" if status=="refuted" or joint=="refuted" else (
                    "supported" if joint=="established" else "unread")
            readings.add(status)
        results.append(dict(query=ref,status=next(iter(readings)) if len(readings)==1 else "unread"))
    return results,positive


def public_context_at(state, event, previous, prior, receipt):
    history = history_evidence(state, prior, event["before_ref"], receipt)
    return dict(game_id=prior["game_id"], guid=prior["guid"], scene=response_context(prior),
                previous=action_key(previous["action"]), history=history)


def preservation_context(decision, event, previous, prior, receipt):
    """A diagnostic window reads the full scene. It owns no control target."""
    state = decision.get("state_definition")
    known = state if (state or {}).get("qualification") in ("observed_public_prefix", "witnessed_successor") else None
    return public_context_at(known, event, previous, prior, receipt)


def control_context(definition, decision, event, previous, prior, receipt):
    target = definition.get("target")
    if not isinstance(target, dict):
        raise ValueError("Control definition lost its target")
    state = decision.get("state_definition") if definition["context"]["history"] is not None else None
    context = public_context_at(state, event, previous, prior, receipt)
    if "meter_motion" in target:
        from scripts.v21_metered_motion import motion_scene
        if (decision.get("metered_motion_version") != 1 or definition["owner"] != "spatial"
                or definition["ports"] or context["history"] is not None or previous["action"]["id"] in (0, 7)):
            raise ValueError("Metered control changed its protocol or input family")
        context["scene"] = motion_scene(prior, target["meter_motion"])
    return context


def checked_control_ranking(decision, check, prediction, event, prior, *, receipt, registry, before_typed=(),
                            contact_evidence=None):
    from scripts.v14_public_validation import spatial_role_binding
    from tests.bench.check_real_public import frozen_history_priority
    from tests.bench.v14_program_process import select_frozen_offer

    arb = decision["task_arbitration"]
    choice, ready = arb["choice"], set(arb["ready"])
    ranked = set(arb["ranking_ready"]) if arb.get("retired_controls") else ready
    previous = receipt(event["before_ref"])[0]
    reads = set(prediction["event_reads"])
    retired, alternatives = [], []

    def check_scope(offer, scope, old):
        definition = old["definition"]
        source, subject = offer["source"], offer["subject"]
        target = definition["target"]
        context = control_context(definition,decision,event,previous,prior,receipt)
        if (definition["action"] != offer["action"] or definition["owner"] != source
                or definition["context"] != context):
            raise ValueError("Control candidate changed its original public use")
        qualified = True
        if ("meter_motion" in target) != ("metered_offer" in offer) and not offer.get("control_refutation"):
            raise ValueError("A metered service lost its fresh prefix")
        if source == "public_goal":
            if subject != [target["goal"],target["operation"],action_key(definition["action"])]:
                raise ValueError("Control candidate changed its original public goal")
            marker = offer.get("projected_distinction")
            binding = offer.get("program_binding_scope")
            identity = subject if binding is None else [subject,binding]
            if marker is not None:
                identity = [subject,marker["question"],marker["phase"],marker["digest"],marker["node"]]
            identity = [identity,scope]
            state = preparation_value(target["preparation"],prior,previous["action"],
                                      history=context["history"],typed=before_typed)
            if "contact_boundary" in target:
                from scripts.v21_contact_boundary import checked_contact_control
                ready = checked_contact_control(offer.get("contact_binding"), target, offer["action"], event,
                                                receipt, contact_evidence, reads)
                state = PROVEN if ready else REFUTED
            expected = PROVEN if target["operation"]=="apply_public_goal_producer" else REFUTED
            if state not in (expected,UNKNOWN):
                raise ValueError("Public goal candidate changed its required preparation")
            qualified = state == expected
        elif source == "spatial":
            verb = ((offer.get("spatial_service") or {}).get("origin") or decision.get("spatial_control_offer")
                    or decision.get("spatial_experiment"))
            if verb is None:
                raise ValueError("Spatial control candidate lost its original proposal")
            site = [verb["reason"],verb.get("frontier")]
            probe = verb.get("probe_scope")
            identity = site if probe is None else [*site,probe,action_key(offer["action"])]
            signal = verb.get("expected")
            frame = prior["frame"][-1]
            field = target["signal"]
            role = spatial_role_binding(frame,[target["role"],*target["orientations"]])[1]
            if (subject != (site if probe is None else [*site,probe]) or offer["action"] != {"id":verb["id"]}
                    or role != target["binding"] or role["point"] != verb["role"]
                    or target["destination"] != verb["destination"]
                    or target["orientation"] != (verb.get("pose") or {}).get("after")
                    or (None if signal is None else dict(signal,mask=str(signal["mask"]))) != (field or {}).get("expected")
                    or field is not None and visual_value(frame,field["field"]) is None):
                raise ValueError("Spatial control candidate changed its original outputs")
            identity = [identity,scope]
            visual=offer.get("visual_continuation")
            if visual is not None:
                identity=[identity,visual["previous"]["event"],visual["next"]["before"],visual["next"]["landing"]]
        elif source == "relation":
            if (offer.get("role_binding_probe") or {}).get("scope") != target["binding"]:
                raise ValueError("Role control candidate changed its original binding")
            identity = [subject[0],scope]
        else:
            raise ValueError("Unsupported scoped control candidate")
        key = json.dumps([source,identity],ensure_ascii=False,separators=(",",":")).encode()
        if sha256(key).hexdigest() != offer["question"]:
            raise ValueError("Control candidate changed its original service question")
        return qualified

    from scripts.v21_control_service import MEASURE, REVISIT, checked_spatial_service
    services = set()
    for p in arb["candidates"]:
        if "metered_offer" in p:
            from scripts.v21_metered_motion import check_metered_offer
            definition = p["metered_offer"]["definition"]
            context = control_context(definition, decision, event, previous, prior, receipt)
            check_metered_offer(p, previous, reads, context, receipt)
            if p["control"]:
                from scripts.v21_motion_settlements import check_activation
                check_activation(p, registry[p["control_use"]["scope"]], reads)
        if "return_receipt" in p and not ("metered_offer" in p and p["control"]):
            raise ValueError("A different service used a return payment")
        if "spatial_service" in p or p.get("reason") in (MEASURE, REVISIT):
            service = p.get("spatial_service")
            if not service or p["action"]["id"] in services:
                raise ValueError("Omitted or repeated spatial service")
            services.add(p["action"]["id"])
            context = control_context(service["definition"], decision, event, previous, prior, receipt)
            checked_spatial_service(p, registry, reads, prior, context, previous["sequence"], receipt)
            from scripts.v21_motion_experiments import check_experiment
            check_experiment(p, decision, registry, reads, previous, prior, receipt)
        if "control_recheck" in p:
            from scripts.v20_control import checked_recheck
            context = control_context(p["control_recheck"]["definition"], decision, event, previous, prior, receipt)
            checked_recheck(p, registry, reads, prior, context)
        retired_use = p.get("control_refutation")
        offer = p.get("control_use")
        if retired_use is not None:
            scope = retired_use["scope"]
            old = registry.get(scope)
            proof = retired_use["refutation"]
            if (old is None or not old["withdrawn"] or proof != old.get("refutation")
                    or offer is not None or p["ready"] or p["control"] or p["question"] in ready
                    or proof["event"] not in reads or receipt(proof["event"])[0]["sequence"] >= event["sequence"]):
                raise ValueError("Refuted control escaped its original public counterexample")
            check_scope(p,scope,old)
            retired.append(dict(question=p["question"],source=p["source"],action=p["action"],
                                scope=scope,refutation=proof))
        if offer is None:
            continue
        scope = offer["scope"]
        old = registry.get(scope)
        if old is not None and old["withdrawn"]:
            raise ValueError("A previously refuted control scope re-entered arbitration")
        grant = old["grant"] if old is not None else None
        if (offer["mode"] != ("adopt" if grant else "validate")
                or offer["grant"] != (grant["id"] if grant else None) or p["control"] is not bool(grant)):
            raise ValueError("Control candidate changed its active grant")
        if grant is None:
            continue
        qualified = check_scope(p,scope,old)
        if grant["event"] not in reads or grant["sequence"] > previous["sequence"]:
            raise ValueError("Control ranking did not read its original grant")
        if p["ready"] and p["question"] in ranked and old["verified"] and qualified:
            alternatives.append(dict(question=p["question"],source=p["source"],action=p["action"],
                                     scope=scope,grant=grant["id"],grant_event=grant["event"]))
    if sorted({p["question"] for p in retired}) != arb.get("retired_controls"):
        raise ValueError("Retired control was lost from the original service round")
    if retired:
        offers = [p for p in arb["candidates"] if p["ready"]]
        offered = {p["question"] for p in offers}
        priority = frozen_history_priority(dict(arb,ready=arb["ranking_ready"]))
        if (len(ranked) != len(arb["ranking_ready"]) or not ranked <= (ready & offered) - set(arb["blocked"])
                or choice["question"] not in ranked or choice["question"] not in arb["served"]
                or choice["action"] != event["action"] or choice["action"] != check["action"]
                or event["completion"] != "confirmed"
                or any(p["action"]["id"] not in prior["available_actions"] for p in offers if p["question"] in ranked)
                or choice != select_frozen_offer(offers,ranked,arb["service_index"],priority=priority,
                    compatible=arb.get("service_vote_version")==1,arbitration=arb)):
            raise ValueError("Refutation follow-up did not select its recorded public action")
    return dict(event=event["event_id"],before=event["before_ref"],retired=retired,
                available=alternatives,selected=dict(question=choice["question"],source=choice["source"],
                    action=choice["action"],control_use=choice.get("control_use")))


def checked_control_use(decision, check, prediction, event, prior, response, facts, windows, *, receipt,
                        registry, groups, before_typed, typed, role_bindings=None, frozen=False, required=False,
                        evaluation=None, contact_evidence=None):
    from scripts.v14_public_validation import checked_spatial_templates, outside_confirmation_sources

    arb=decision.get("task_arbitration") or {}
    winner=arb.get("choice",{})
    choice=winner
    if evaluation is None:
        contracts=[c for c in decision.get("question_contracts",()) if "control_use" in c]
        reported=check.get("control_qualification")
    else:
        contract, reported=evaluation
        contracts=[contract]
        question=contract["question"]
        if winner["question"]!=question:
            choice=next((p for p in arb["candidates"] if p["question"]==question and p.get("ready",True)
                         and p["action"]==event["action"]),None)
        if (choice is None or question not in arb["served"] or contract["control_use"]["participation"]!=
                ("dispatch" if question==winner["question"] else "accompanying_validation")):
            raise ValueError("A formal control use did not belong to the selected command")
    if not contracts:
        if reported is not None or choice.get("control_use") or (required and choice.get("control") and
                choice["source"] in ("spatial","public_goal")):
            raise ValueError("Control attempt lost its frozen scoped qualification")
        return None
    if len(contracts)!=1:
        raise ValueError("More than one selected scoped control use")
    c=contracts[0]
    use=c["control_use"]
    d=use["definition"]
    ref, scope = event["event_id"], use["scope"]
    previous=receipt(event["before_ref"])[0]
    context=control_context(d,decision,event,previous,prior,receipt)
    history=context["history"]
    training=use["training"]
    if (not training or training!=sorted(set(training)) or any(receipt(r)[0]["sequence"]>previous["sequence"] for r in training)
            or scope!=digest(d) or use["cutoff"]!=previous["sequence"] or use["before_ref"]!=event["before_ref"]
            or d["context"]!=context or d["action"]!=event["action"] or d["owner"]!=choice["source"]
            or use["question"]!=c["question"] or c["question"]!=choice["question"]
            or prediction["predicted_values"].get("question-"+c["question"])!=c
            or not set(training)<=set(prediction["event_reads"])):
        raise ValueError("Control use changed its original declaration or evidence cutoff")
    old=registry.get(scope)
    grant=None if old is None or old["withdrawn"] else old["grant"]
    if (grant!=use["grant"] or choice["control"] is not (grant is not None) or choice.get("control_use")!=
            dict(scope=scope,mode="validate" if grant is None else "adopt",grant=None if grant is None else grant["id"])
            or grant is not None and (grant["sequence"]>use["cutoff"] or grant["event"] not in prediction["event_reads"])):
        raise ValueError("Control selection has no active source-out qualification")
    t=d["target"]
    prior_verified=True
    if d["owner"]=="spatial":
        verb=use["origin"] if evaluation is not None else decision["spatial_experiment"]
        if evaluation is not None and (verb["reason"]!=choice["reason"] or verb["id"]!=choice["action"]["id"]):
            raise ValueError("Spatial control changed its individual proposal")
        service = choice.get("spatial_service")
        if service and (service["origin"] != verb or service["definition"] != d or verb["reads"] != training):
            raise ValueError("Spatial service changed after ranking")
        sources=sorted((receipt(r) for r in training),key=lambda pair: pair[0]["sequence"])
        checked_spatial_templates([t["role"],*t["orientations"]],
                                  {origin["event_id"]:(origin,raw) for origin,raw in sources})
        signal=verb.get("expected")
        if (d["ports"] or t["binding"]["point"]!=verb["role"] or t["destination"]!=verb["destination"] or
                t["orientation"]!=(verb.get("pose") or {}).get("after") or not set(verb["reads"])<=set(training)
                or verb.get("executes_contact") or verb.get("survey") or verb.get("region_probe")
                or (None if signal is None else dict(signal,mask=str(signal["mask"])))!=(t["signal"] or {}).get("expected")):
            raise ValueError("Spatial control changed its required outputs")
        if use.get("return_receipt") != choice.get("return_receipt"):
            raise ValueError("Return receipt changed at dispatch")
        if "meter_motion" in t:
            if (choice.get("metered_offer") != dict(definition=d, training=training, proof=use.get("replication"))
                    or not use.get("replication")):
                raise ValueError("Metered control lost its pre-action proof")
        result=spatial_result(t,event,prior,response)
    elif d["owner"]=="public_goal":
        note=use["origin"] if evaluation is not None else decision["policy"]
        if evaluation is not None and use["participation"] == "dispatch":
            dispatched = decision.get("policy") or {}
            if ("goal_plan" in note or "goal_plan" in dispatched) and any(
                    note.get(key) != dispatched.get(key) for key in ("goal", "operation", "goal_plan", "steps",
                        "projected_state", "projected_steps_sha256", "projected_choices")):
                raise ValueError("Dispatched public goal replaced its frozen branch proof")
        g=note["goal"]
        if evaluation is not None and choice["subject"][:2]!=[g["definition"],note["operation"]]:
            raise ValueError("Goal control changed its individual proposal")
        expected=dict(goal=g["definition"],operation=note["operation"],preparation=g["preparation"],goal_action=g["goal_action"])
        successor_history=None
        if "goal_plan" in note:
            projection=decision.get("projection") or {}
            expected["successor"]=checked_goal_plan_step(note,projection,event["action"],prior,event,d["ports"])
            reads=[ref for candidate in note.get("projected_choices", [projection])
                   for ref in [candidate["rule_training_event"], *candidate["condition_reads"], *candidate["coverage"]["reads"]]]
            if not set(reads)<=set(training):
                raise ValueError("Scoped goal omitted its public successor sources")
            successor_history=((reported or {}).get("result", {}).get("successor") or {}).get("history")
        contact = use.get("contact_binding")
        if g["preparation"]["kind"] == "admissible_contact":
            from scripts.v21_contact_boundary import checked_contact_control
            ready = checked_contact_control(contact, t, event["action"], event, receipt, contact_evidence, training, g)
            expected["contact_boundary"] = contact["version"]
            if grant and choice.get("contact_binding") != contact:
                raise ValueError("Dispatch changed the ranked contact reading")
        elif contact is not None:
            raise ValueError("Contact evidence on a different public goal")
        if (t!=expected
                or not set(note["event_reads"])<=set(training) or note.get("counterexamples")):
            raise ValueError("Public goal qualification changed its original purpose or sources")
        apply=t["operation"]=="apply_public_goal_producer"
        if apply and (t["goal_action"]!=event["action"] or d["ports"]):
            raise ValueError("Public advancement changed its goal action")
        before_value=preparation_value(t["preparation"],prior,previous["action"],history=history,typed=before_typed)
        if contact is not None:
            before_value = PROVEN if ready else REFUTED
        if before_value!=(PROVEN if apply else REFUTED):
            if before_value!=UNKNOWN:
                raise ValueError("Public goal qualification changed its original preparation state")
            prior_verified=False
        after_history=history_evidence((check.get("policy") or {}).get("public_goal_feedback",{}).get("history"),
                                       response,ref,receipt)
        result=goal_result(t,event,prior,response,history=after_history,typed=typed,
                           successor_history=successor_history,receipt=receipt,contact_binding=contact)
        if contact is not None and not apply and (evaluation is None or use["participation"] == "dispatch"):
            answer = (check.get("policy") or {}).get("public_goal_feedback") or {}
            status = {PROVEN: "preparation_observed", REFUTED: "preparation_absent", UNKNOWN: "preparation_unknown"}
            if (answer.get("scope") != t["goal"] or answer.get("event") != ref
                    or answer.get("action") != event["action"] or answer.get("query_status") != status[result["preparation"]]):
                raise ValueError("Changed the observed contact preparation")
    elif d["owner"]=="relation":
        role=(role_bindings or {}).get(c["question"])
        if role is None or role["scope"]!=t["binding"] or d["ports"]:
            raise ValueError("Role control lost its independently measured joint output")
        matches = role["anchors"] == t["expected"] and role.get("residual") == t.get("residual")
        status="unread" if not role["window"]["readable"] else ("supported" if matches else "refuted")
        result=dict(status=status,window=role["window"],anchors=role["anchors"])
    else:
        raise ValueError("Unsupported scoped control owner")
    independently_read=True
    if (result["status"]=="unread" and d["owner"]=="public_goal" and "successor" not in t and t["preparation"]["kind"] in (
            "joint_effect_values","interface_query") and reported and reported["result"]["status"]!="unread"):
        # Some production reads still need a public certificate for the composed input.
        independently_read=False
        result=reported["result"]
    if "branches" in t.get("successor", {}):
        ports, ports_verified = [], True
        for branch in t["successor"]["branches"]:
            indices = [i-1 for i in branch["indices"]]
            selected = dict(use, ports=[use["ports"][i] for i in indices],
                            definition=dict(d, ports=[d["ports"][i] for i in indices]))
            readings, valid = checked_control_ports(selected, choice, decision, check, facts, windows, ref,
                strict_joint_receipt=arb.get("control_use_collection_version", 0) >= 2)
            if set(branch["indices"]) <= set(result["indices"]):
                ports.extend(readings)
                ports_verified &= valid
    else:
        ports, ports_verified=checked_control_ports(use,choice,decision,check,facts,windows,ref,
            strict_joint_receipt=arb.get("control_use_collection_version",0)>=2)
    statuses=[result["status"],*[p["status"] for p in ports]]
    status="refuted" if "refuted" in statuses else "supported" if set(statuses)=={"supported"} else "unread"
    group=groups.get(ref,ref)
    outside=outside_confirmation_sources(groups,ref,training)
    outcome=dict(event=ref,scope=scope,question=c["question"],result=result,ports=ports,
                 status=status,group=group,source_outside=outside)
    from scripts.v19_spatial_replication import checked_replication
    replication_use=use
    if decision.get("unified_cognition_version") == 1 and d["owner"] == "spatial":
        from scripts.v21_control_paths import spatial_replication_basis
        basis=spatial_replication_basis(use,receipt)
        if basis!=use.get("replication_basis") or not set(basis)<=set(prediction["event_reads"]):
            raise ValueError("Spatial replication lost an original pre-action predecessor")
        replication_use=dict(use,training=basis)
    outcome.update(checked_replication(replication_use, decision.get("spatial_replication_version", 0), receipt))
    verified=prior_verified and independently_read and ports_verified
    if evaluation is not None:
        if "successor" in t and use["participation"]=="dispatch":
            check_selected_goal_feedback(decision, check, t, status, ref, result)
        return dict(outcome=outcome, verified=verified and (grant is None or old["verified"]))
    admitted=rejection=withdrawal=None
    if not frozen and old is None and status=="supported" and outside:
        material=dict(scope=scope,event=ref,before=use["before_ref"],sequence=event["sequence"],
                      group=group,response=event["response_blob"],proof=digest(outcome))
        admitted=dict(material,id=digest(material))
        registry[scope]=dict(grant=admitted,withdrawn=False,verified=verified,definition=d)
    elif not frozen and old is None and status=="refuted":
        rejection=dict(event=ref,evidence=digest(outcome))
        registry[scope]=dict(grant=None,withdrawn=True,verified=verified,definition=d,refutation=rejection)
    elif not frozen and grant is not None and status=="refuted":
        withdrawal=dict(event=ref,grant=grant["id"],evidence=digest(outcome))
        old["withdrawn"]=True
        old["refutation"]=withdrawal
    expected=dict(outcome,grant=grant,admitted=admitted,rejection=rejection,withdrawal=withdrawal)
    if reported!=expected:
        raise ValueError("Control qualification did not follow the original receipt and scoped observations")
    if "successor" in t:
        check_selected_goal_feedback(decision, check, t, status, ref, result)
    return dict(receipt=expected,verified=verified and (grant is None or old["verified"]))


def check_selected_goal_feedback(decision, check, target, status, ref, result):
    settled = check["policy"]
    feedback = ("withdrawn_public_goal_step" if status=="refuted" else
                "suspended_public_goal_step" if status=="unread" else
                "achieved" if result.get("prepares",target["successor"].get("prepares")) else "supported")
    original = decision["policy"]
    if (settled.get("feedback")!=feedback or settled.get("goal_plan")!=original["goal_plan"]
            or settled.get("steps")!=original["steps"]):
        raise ValueError("Public goal settlement changed its frozen path or disposition")
    invalidation = settled.get("invalidation")
    if status=="refuted":
        root,state = original["goal_plan"]["root_command"], original["projected_state"]
        origin = f"condition:{root}:{state}"
        starts = original["steps"][0].get("belief", [state])
        invalidated = {f"{kind}:{root}:{s}" for s in starts for kind in ("condition","pending_action")}
        invalidated.update(f"{kind}:{root}:{step['before']}" for step in original["steps"]
                           if step.get("rank", step["before"]) != original["steps"][0].get("rank", state)
                           for kind in ("binding","relation","condition","pending_action"))
        if (not invalidation or invalidation.get("event_ref")!=ref or invalidation.get("origin")!=origin
                or invalidation.get("invalidated")!=sorted(invalidated)):
            raise ValueError("A public goal counterexample did not withdraw just the affected suffix")
    elif invalidation is not None:
        raise ValueError("Public goal invalidated a step without a confirmed counterexample")


def object_control_path(contract, check, event):
    """Independently reconstruct the required binding from a frozen purpose."""
    use = contract["control_use"]
    probe = contract.get("role_binding_probe") or {}
    joint = "joint" in probe.get("premise", {})
    read = (probe.get("action_object") or {}).get("read") if joint else contract.get("action_object_read")
    requirement = None
    if joint or read is not None:
        requirement = dict(kind="joint_role" if joint else "phase", missing=read is None)
        if read is not None:
            requirement.update({k: read[k] for k in ("source", "unit", "version", "scope", "before_ref", "action")})
    if use.get("object_requirement") != requirement:
        raise ValueError("Changed mandatory object binding")
    target = use["definition"]["target"]
    if requirement is None:
        if "interpretation" in target:
            raise ValueError("Missing joint object question")
        return ()
    if read is None:
        return None
    if (read["before_ref"] != event["before_ref"] or read["action"] != event["action"] or
            joint and (target.get("interpretation") != dict(unit=read["unit"], version=read["version"])
                       or read["scope"] != target["binding"])):
        raise ValueError("Object control changed its prefix or generation")
    unit = check["action_object_unit"]
    question = contract["question"]
    rows = [r for r in unit["stability"]["rows"] if r["question"] == question]
    if len(rows) != 1:
        raise ValueError("Missing or repeated required stability answer")
    row = rows[0]
    if (row["event"] != event["event_id"] or any(row[k] != read[k] for k in ("source", "scope", "version", "action"))):
        raise ValueError("Detached stable object answer")
    if row["missing"] or not row["source_outside"] or row["result"] != "supported":
        return None
    consumer = row["consumer"]
    readers = [r for r in unit["interpretation_uses"] if r["consumer"] == consumer]
    if (len(readers) != 1 or readers[0]["response_blob"] != event["response_blob"] or
            any(readers[0][k] != row[k] for k in ("event", "question", "source", "scope", "version", "result")) or
            readers[0]["unit"] != read["unit"]):
        raise ValueError("Missing original object reader")
    return read["version"], consumer


def retire_object_controls(registry, unit):
    withdrawn = {w["consumer"] for r in unit["revisions"] for w in r.get("withdrawals", ())}
    retired = []
    if not withdrawn:
        return retired
    for scope, row in registry.items():
        if row.get("object_paths") and not row["withdrawn"]:
            old = row["object_paths"]
            row["object_paths"] = [p for p in old if withdrawn.isdisjoint(p)]
            if not row["object_paths"]:
                row.update(withdrawn=True, invalidated_by_object=True)
                if row.get("grant"):
                    retired.append(dict(grant=row["grant"]["id"], scope=scope,
                                        lost=sorted(withdrawn.intersection(set().union(*old)))))
    return retired


def checked_control_uses(decision, check, prediction, event, prior, response, facts, windows, *, receipt,
                         registry, groups, before_typed, typed, role_bindings=None, frozen=False, contact_evidence=None):
    from scripts.v14_effect_alternatives import ConfirmationGroups, outside_confirmation_sources

    arbitration=decision["task_arbitration"]
    contracts={c["question"]:c for c in decision["question_contracts"] if "control_use" in c}
    reported=check.get("control_qualifications")
    if (not isinstance(reported,list) or "control_qualification" in check or
            [r["question"] for r in reported]!=sorted(contracts)):
        raise ValueError("Formal control results do not correspond one-to-one to the frozen uses")
    chosen=arbitration["choice"]
    goal=arbitration.get("goal_ticket_question")
    if (decision.get("policy") or {}).get("goal_plan") and (goal!=chosen["question"] or goal not in contracts):
        raise ValueError("A following question took ownership of the public goal cursor")
    if chosen.get("control_use") and chosen["question"] not in contracts:
        raise ValueError("The selected control lost its original scoped use")
    scopes={}
    for row in reported:
        c=contracts[row["question"]]
        use=c["control_use"]
        evaluated=checked_control_use(decision,check,prediction,event,prior,response,facts,windows,receipt=receipt,
            registry=registry,groups=groups,before_typed=before_typed,typed=typed,role_bindings=role_bindings,
            frozen=frozen,evaluation=(c,row),contact_evidence=contact_evidence)
        scopes.setdefault(use["scope"],[]).append((use,evaluated,row))
    pending, results={},{}
    ref=event["event_id"]
    for scope, rows in scopes.items():
        use, evaluated, _ = next((r for r in rows if r[0]["participation"]=="dispatch"),rows[0])
        aliases=[r[0]["question"] for r in rows]
        compatible=all(u["definition"]==use["definition"] and u["ports"]==use["ports"] and
                       e["outcome"]["result"]==evaluated["outcome"]["result"] and
                       e["outcome"]["ports"]==evaluated["outcome"]["ports"] for u,e,_row in rows)
        paths = []
        if decision.get("control_object_proof_version") == 1:
            paths = [object_control_path(contracts[q], check, event) for q in aliases]
        if decision.get("unified_cognition_version") == 1:
            from scripts.v21_control_paths import control_proof_paths
            proofs = control_proof_paths([u for u, _, _ in rows], paths, event, groups,
                check["action_object_unit"]["stability"]["rows"]) if compatible else []
            verdict = dict(source_outside=bool(proofs), proof_paths=proofs)
            paths = [p["reads"] for p in proofs]
        else:
            # Reconstruct historical archives with their original source rule.
            training=sorted({source for r in rows for source in r[0]["training"]})
            outside=outside_confirmation_sources(groups,ref,training)
            if isinstance(groups, ConfirmationGroups):
                if not outside and all(u.get("replication") for u, _, _ in rows):
                    outside = all(groups.get(u["replication"]["boundary"]) is None
                                  and outside_confirmation_sources(groups, ref, u["replication"]["reads"])
                                  for u, _, _ in rows)
                issued = use["grant"]
                if issued is not None:
                    outside = (outside and groups.get(issued["event"]) == issued["group"]
                               and outside_confirmation_sources(groups, ref, [issued["event"]]))
                for reading in check["action_object_unit"]["stability"]["rows"]:
                    if reading["question"] in aliases:
                        if reading["event"] != ref or reading["group"] != groups[ref]:
                            raise ValueError("Stale action-object evidence for control")
                        outside = outside and reading["source_outside"] and reading["result"] == "supported"
            verdict = dict(source_outside=outside and None not in paths)
        evidence=dict(evaluated["outcome"],**verdict)
        outside=verdict["source_outside"]
        old, grant=registry.get(scope),use["grant"]
        admitted=rejection=withdrawal=None
        verified=compatible and all(e["verified"] for _u,e,_row in rows)
        if not frozen and compatible:
            if old is None and evidence["status"]=="supported" and outside:
                material=dict(scope=scope,event=ref,before=use["before_ref"],sequence=event["sequence"],
                              group=evidence["group"],response=event["response_blob"],proof=digest(evidence))
                admitted=dict(material,id=digest(material))
                pending[scope]=dict(grant=admitted,withdrawn=False,verified=verified,definition=use["definition"],
                                    control_training=use["training"])
                if use["definition"]["owner"]=="spatial":
                    from scripts.v21_motion_experiments import register_experiment
                    register_experiment(pending[scope], use)
                if any(paths):
                    pending[scope]["object_paths"] = paths
            elif old is None and evidence["status"]=="refuted":
                rejection=dict(event=ref,evidence=digest(evidence))
                pending[scope]=dict(grant=None,withdrawn=True,verified=verified,definition=use["definition"],refutation=rejection)
            elif grant is not None and evidence["status"]=="refuted":
                withdrawal=dict(event=ref,grant=grant["id"],evidence=digest(evidence))
                pending[scope]=dict(old,withdrawn=True,refutation=withdrawal)
        change=admitted or rejection or withdrawal
        for frozen_use, answer, actual in rows:
            representative=frozen_use["question"]==use["question"]
            outcome=dict(answer["outcome"],**verdict)
            expected=dict(outcome, grant=grant, aliases=aliases, representative=use["question"],
                          participation=frozen_use["participation"], evidence_ref=digest(outcome),
                          qualification_change_ref=digest(change) if change else None, scope_conflict=not compatible,
                          admitted=admitted if representative else None, rejection=rejection if representative else None,
                          withdrawal=withdrawal if representative else None)
            if expected!=actual:
                raise ValueError("Scoped control did not follow the original receipt and all its required ports")
            results[frozen_use["question"]]=dict(receipt=expected,verified=verified)
    registry.update(pending)
    return results


def checked_control_results(decision,check,prediction,*args,required=False,**kwargs):
    if (decision.get("task_arbitration") or {}).get("control_use_collection_version",0)>=1:
        return checked_control_uses(decision,check,prediction,*args,**kwargs)
    answer=checked_control_use(decision,check,prediction,*args,required=required,**kwargs)
    return {} if answer is None else {answer["receipt"]["question"]:answer}


def primary_control_receipt(decision,check):
    if "control_qualifications" not in check:
        return check.get("control_qualification")
    question=decision["task_arbitration"]["choice"]["question"]
    return next((r for r in check["control_qualifications"] if r["question"]==question and r["participation"]=="dispatch"),None)
