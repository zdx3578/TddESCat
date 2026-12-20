"""Reconstruct V20 motion opportunities and conditional policy frontiers from frozen inputs."""

from collections import defaultdict
from tests.bench.v14_numeric_process import components
from tests.bench.v14_computation_process import digest


def command(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def checked_action_opportunities(decision, event, prior):
    frame = prior["frame"][-1]
    width = len(frame[0])
    owners = {}
    parts = components(frame)
    for _, cells in parts:
        root = min(y * width + x for x, y in cells)
        owners.update(dict.fromkeys(cells, root))
    arb = decision["task_arbitration"]
    selected = command(event["action"])
    menu = prior["available_actions"]
    offered = {command(p["action"]) for p in arb["candidates"]}
    ready = {command(p["action"]) for p in arb["candidates"] if p["ready"]}
    if selected not in ready or selected[0] not in menu:
        raise ValueError("No ready opportunity for the original command")
    actions = [dict(id=i, legal=4096 if i == 6 else 1, offered=sum(k[0] == i for k in offered),
                    ready=sum(k[0] == i for k in ready), selected=int(i == selected[0])) for i in sorted(menu)]
    readers, phase, addressed = [], [], set()

    def record(question, kind, scope, origin, offsets):
        x, y = origin
        roots = sorted({owners[x + u, y + v] for u, v in offsets})
        addressed.update(roots)
        readers.append(dict(question=question, kind=kind, scope=scope, origin=origin, supports=roots))

    for contract in decision["question_contracts"]:
        question = contract["question"]
        if "action_object_read" in contract:
            phase.append(question)
        role = contract.get("role_binding_probe")
        if role:
            premise = role["premise"]
            joint = premise.get("joint")
            if joint:
                offsets = []
                for port in joint["ports"]:
                    u, v, _ = joint["cohorts"][port["cohort"] - 1]["template"][0]
                    offsets.append((port["offset"][0] + u, port["offset"][1] + v))
            else:
                offsets = [premise["template"][0][:2]]
            for case in premise["cases"]:
                if case["forecast"] == "outside_entry_scope":
                    continue
                kind = ("unread" if case["forecast"] == "unread" else "bound"
                        if (role.get("validation") or {}).get("origin") == case["origin"] else "competing")
                record(question, kind, role["scope"], case["origin"], offsets)
        use = contract.get("control_use")
        if use and any(p.get("query") is None for p in use["ports"]):
            raise ValueError("Formal control has an unbound port")
        if use and use["definition"]["owner"] == "spatial":
            target, scope = use["definition"]["target"], use["scope"]
        elif "spatial_probe" in contract:
            target = contract["spatial_probe"]
            scope = target["scope"]
        else:
            continue
        binding = target["binding"]
        shape = [target["role"], *target["orientations"]][binding["orientation"] - 1]
        record(question, "bound", scope, binding["point"], [(x, y) for x, y, _ in shape])
    commands = sum(row["legal"] for row in actions)
    n = len(parts)
    expected = dict(version=1, before_ref=event["before_ref"], command=list(selected), actions=actions,
                    commands=commands, components=n, command_component_pairs=commands*n,
                    other_commands=(commands-1)*n, selected_without_motion_reader=n-len(addressed),
                    motion_readers=readers, phase_readers=phase,
                    click_partition=(decision.get("click_binding_domain") or {}).get("partition"),
                    isolated=selected[0] == 7)
    if digest(decision.get("action_opportunities")) != digest(expected):
        raise ValueError("Motion opportunity census does not match the frozen menu, components and readers")
    return expected


def checked_recheck(proposal, registry, reads, prior, context):
    from scripts.v14_public_validation import spatial_role_binding

    source = proposal["control_recheck"]
    old = registry.get(source["scope"])
    claim = proposal.get("control_use")
    target = source["definition"]
    if (not old or old["withdrawn"] or not old.get("grant") or source["grant"] != old["grant"]["id"]
            or source["event"] != old["grant"]["event"] or source["event"] not in reads
            or proposal["source"] != "spatial" or proposal["control"] or not claim
            or claim != dict(mode="validate", grant=None, scope=digest(target)) or claim["scope"] == source["scope"]
            or target["context"] != context or proposal["action"] != target["action"]):
        raise ValueError("Relative recheck lacks a live independent source or changed local permission")
    for definition in (old["definition"], target):
        t = definition["target"]
        b = t["binding"]
        delta = [x - y for x, y in zip(t["destination"], b["point"], strict=True)]
        key = digest(dict(action=definition["action"], role=t["role"], orientations=t["orientations"],
                          before=b["orientation"], after=t["orientation"], delta=delta, signal=t["signal"]))
        if (definition["owner"] != "spatial" or definition["action"]["id"] not in range(1, 6)
                or key != source["key"] or definition["ports"]):
            raise ValueError("Recheck changed the relative role, effect or signal")
    t = target["target"]
    if spatial_role_binding(prior["frame"][-1], [t["role"], *t["orientations"]])[1] != t["binding"]:
        raise ValueError("Recheck lost the independently bound role")


def checked_control_front(query, successor, ranks):
    from scripts.v21_policy_conflicts import conflict_order, conflict_reader, successor_conflicts

    version = query.get("conflict_family_version")
    if "conflict_family_version" in query and (type(version) is not int or version not in (1, 2)):
        raise ValueError("Unknown successor conflict version")
    proof = query["proof"]
    roots = proof["belief"]
    groups = query["refinement"]["groups"]
    cores = [set(g["result"]["core"]) for g in groups if g["result"]["status"] == "conflict"]
    possible = set(proof["goal"])
    reverse = defaultdict(set)
    for menu in proof["enabled"]:
        s = menu["state"]
        for a in menu["actions"]:
            cells, _ = successor([s], tuple(a))
            if cells is None:
                possible.add(s)
                continue
            for cell in cells.values():
                for t in cell:
                    reverse[t].add(s)
    queue = list(possible)
    for target in queue:
        for state in reverse[target] - possible:
            queue.append(state)
            possible.add(state)
    front = []
    read = conflict_reader(proof) if version else None
    for action in {tuple(p["action"]) for p in query["probes"]}:
        labels = {s: set(successor([s], action)[0]) for s in roots}
        branches = []
        for label, states in sorted(successor(roots, action)[0].items(), key=lambda pair: repr(pair[0])):
            live = sorted(s for s in roots if label in labels[s])
            retained = [j for j, core in enumerate(cores, 1) if core.issubset(live)]
            branches.append(dict(label=label, survivors=live, successors=sorted(states),
                                 rank=ranks.get(states), retained=retained, lost=sorted(states - possible)))
        worst = max([int(b["rank"] is None), len(b["retained"]), len(b["survivors"])] for b in branches)
        front.append(dict(action=list(action), branches=branches, ordinary=not any(b["lost"] for b in branches),
                          worst=worst, conditional=len(cores)-max(len(b["retained"]) for b in branches),
                          guaranteed=0, unread=dict(survivors=sorted(roots),
                                                   retained=list(range(1, len(cores)+1)), rank=None)))
        if version:
            costs = successor_conflicts(roots, action, branches, successor, read)
            front[-1]["conflicts"] = costs
            front[-1]["ordinary"] &= not costs["lost"]
            if version == 2:
                from scripts.v21_policy_conflicts import control_pair_separation
                front[-1]["separation"] = control_pair_separation(costs["old"], roots, branches)
    if version:
        front.sort(key=conflict_order)
    else:
        front.sort(key=lambda r: (not r["ordinary"], r["worst"], repr(tuple(r["action"]))))
    if digest(front) != digest(query["control_front"]):
        raise ValueError("Control conflict changed its visible survivors or credited a missing answer")
