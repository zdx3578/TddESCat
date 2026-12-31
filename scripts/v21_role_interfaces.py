"""Recompute joint role alternatives, port identities and independent observation questions."""
from collections import defaultdict
from itertools import combinations

from scripts.v21_scoped_claims import digest


def require(valid, message):
    if not valid:
        raise ValueError(message)


def resolution(contracts):
    """Natural join on declared roles. In particular, True and 1 are different identities."""
    require(contracts, "Empty role span")
    types, refs, required, distinct = {}, set(), set(), []

    def conflict(name, reason):
        return dict(status="conflict", resolution="closed_empty", complete=True, common={}, basis=[],
                    differences=[], cases=0, distinguished=0, conflict=dict(contract=c["ref"], variable=name,
                                                                            reason=reason))

    for c in contracts:
        if c["event"] != contracts[0]["event"]:
            return conflict(c["event"], "different_event")
    for c in contracts:
        if c["ref"] in refs:
            return conflict(c["ref"], "repeated_interface")
        refs.add(c["ref"])
        names = {p["ref"] for p in c["ports"]}
        for name in (c["event"], c["before"], c["after"]):
            if name not in names:
                return conflict(name, "missing_port")
        for edge in c["incidence"]:
            for name in edge:
                if name not in names:
                    return conflict(name, "missing_endpoint")
        for p in c["ports"]:
            name, phase = p["ref"], p["phase"]
            signature = (p["sort"], phase)
            if ((name == c["event"] and signature != ("Event", "event"))
                    or (name == c["before"] and phase != "before")
                    or (name == c["after"] and phase != "after") or
                    types.setdefault(name, signature) != signature):
                return conflict(name, "sort_or_phase")
        for row in c["rows"]:
            for name in row:
                if name not in names:
                    return conflict(name, "undeclared_role")
        required.update((c["before"], c["after"]))
        distinct.extend(c.get("distinct", ()))
    for a, b in distinct:
        required.update((a, b))
    rows, complete, witness = [{}], True, None
    variables, reads = set(), []
    for c in contracts:
        require(type(c["complete"]) is bool and "guard" not in c, "Unsupported public role contract")
        reads.append(c["ref"])
        complete &= c["complete"]
        next_rows = {}
        for new in c["rows"]:
            variables.update(new)
            if None in new.values():
                complete = False
                continue
            for old in rows:
                if any(digest(old[k]) != digest(new[k]) for k in old.keys() & new.keys()):
                    continue
                joint = old | new
                if any(a in joint and b in joint and digest(joint[a]) == digest(joint[b]) for a, b in distinct):
                    continue
                next_rows.setdefault(digest(joint), joint)
        rows = list(next_rows.values())
        if not rows:
            if complete:
                witness = dict(factor=c["ref"], inputs=reads, variables=sorted(variables))
            break
    complete &= all(required <= r.keys() for r in rows)
    rows = [r for r in rows if required <= r.keys()]
    n = len(rows)
    if n == 0:
        status, kind = ("conflict", "closed_empty") if complete else ("unknown", "open_empty")
    elif n == 1:
        status, kind = ("bound", "closed_single") if complete else ("unknown", "open_single")
    else:
        status, kind = "ambiguous", "multiple"
    common, differences, basis, signatures = {}, [], [], [()] * n
    for name, (sort, phase) in sorted(types.items()):
        if not rows or any(name not in r for r in rows):
            continue
        classes = {}
        column = [classes.setdefault(digest(r[name]), len(classes)+1) for r in rows]
        if len(classes) == 1:
            if complete:
                common[name] = rows[0][name]
            continue
        differences.append(dict(ref=name, sort=sort, phase=phase, ids=column))
        extended = [(*v, x) for v, x in zip(signatures, column, strict=True)]
        if len(set(extended)) > len(set(signatures)):
            signatures = extended
            basis.append(name)
    return dict(status=status, resolution=kind, complete=complete, common=common, differences=differences,
                basis=basis, cases=n, distinguished=len(set(signatures)), conflict=witness)


def role_questions(evidence, event, prior=None, response=None):
    groups = defaultdict(list)
    supports = evidence["public_delta"].get("competing_supports", [])
    require(bool(supports) == ("competing_support_correspondences" in evidence["alternatives"]),
            "Missing competing role evidence")
    for cells in supports:
        x0, y0 = min(x for x, y, c in cells), min(y for x, y, c in cells)
        groups[tuple((x-x0, y-y0, c) for x, y, c in cells)].append(cells)
    questions = []
    for template, members in sorted(groups.items()):
        n = len(members)//2
        require(2*n == len(members) and n >= 2 and len(set(map(digest, members))) == 2*n,
                "Malformed competing supports")
        origins, targets = sorted(members[:n]), sorted(members[n:])
        if prior is not None:
            from scripts.v14_public_validation import has_public_component
            for obs, group in ((prior, origins), (response, targets)):
                require(all(has_public_component(obs["frame"][-1], set(map(tuple, shape))) for shape in group),
                        "Unseen role alternative")
        ref = "unresolved-"+digest([event["event_id"], template])
        x, y, ink = origins[0][0]
        spec = dict(kind="role_destination", point=[x, y], ink=ink, phase=-1,
                    attribute=dict(origins=origins, targets=targets))
        result = dict(status="ambiguous", resolution="multiple", cases=n, distinguished=n, complete=False,
                      common={}, conflict=None, basis=["destination"],
                      differences=[dict(ref="destination", sort="RoleAfter", phase="after", ids=list(range(1, n+1)))])
        questions.append(dict(ref=ref, event=event["event_id"], before=event["before_ref"], action=event["action"],
                              result=result, spec=spec, wake="source_without_competitors"))
    return questions


def check_role_pushout(interfaces, vertices, span):
    """Reconstruct the exact two injections from public effect incidence.

    The command, before scene, after scene and predecessor prefix are four
    occurrences of the same public event in every piece. All remaining
    incidences are private occurrences, even for equal endpoints.
    """
    edges, legs = [], []
    for piece, contract in enumerate(interfaces):
        row = []
        for index, (u, v) in enumerate(contract["incidence"]):
            direction = [vertices[u], vertices[v]]
            if piece and index < 4:
                require(edges[index] == direction, "Reversed or detached shared role edge")
                row.append(index+1)
            else:
                edges.append(direction)
                row.append(len(edges))
        require(len(row) >= 4, "Missing event boundary")
        legs.append(row)
    require(legs and digest(span) == digest(dict(version=2, edges=edges, legs=legs)),
            "Missing or changed role edge injections")


def check_ports(binding, event, evidence, *, shared=False):
    """Reconstruct all incidence, including command, phase, prefix, count members and injectivity."""
    from scripts.v19_count_demand_audit import count_channel
    before, ref = event["before_ref"], event["event_id"]
    root, action, prefix = "event-"+ref, "action-"+ref, "public-prefix-through-"+before
    require(binding["frames"] == evidence["frames"], "Changed phase of bound effect")
    frame_before, frame_after = evidence["frames"]
    left, right = "state-"+before, "state-"+ref
    expected = {root: ref, action: digest(event["action"]), left: [before, frame_before],
                right: [ref, frame_after], prefix: before}
    types = {root: ["Event", "event"], action: ["PublicCommand", "event"],
             left: ["SceneBefore", "before"], right: ["SceneAfter", "after"],
             prefix: ["PublicHistoryPrefix", "before"]}
    subjects = {}
    for i, (effect, recorded) in enumerate(zip(binding["effects"], binding["interfaces"], strict=True), 1):
        ctx, family = effect["context"], effect["family"]
        ids, edges, distinct = [], [[root, action], [root, left], [root, right], [prefix, left]], []
        for phase, state in (("before", left), ("after", right)):
            def component(name, cells):
                identity = digest(sorted(cells))
                key = phase, identity
                require(subjects.setdefault(key, name) == name and
                        name.startswith(phase+"-component-") and name.split("-")[-1].isdigit(),
                        "Changed shared public component")
                require(expected.setdefault(name, identity) == identity, "Overwritten public component")
                types[name] = ["Role"+phase.title(), phase]

            name = recorded[phase]
            if phase+"_variable" in ctx:
                require(name == phase+"-declared-"+str(ctx[phase+"_variable"]), "Changed declared role")
            elif family == "measurement":
                require(name == phase+"-measurement-"+ctx["instance"], "Changed measurement")
            elif family == "count":
                domain = ctx["domain"]
                require(name == phase+"-"+count_channel(ctx["prototype"], domain["exclusions"],
                                                       domain["include_displays"]), "Changed count universe")
            else:
                component(name, effect[phase])
            ids.append(name)
            edges.append([state, name])
            types[name] = [("Measure" if family == "measurement" else "Role")+phase.title(), phase]
            value = digest(sorted(effect[phase]))
            require(expected.setdefault(name, value) == value, "Contradictory shared role")
            members = []
            for shape in ctx.get(phase+"_members", ()):
                child = recorded["incidence"][len(edges)][1]
                component(child, shape)
                edges.append([name, child])
                members.append(child)
            if family == "count":
                distinct.extend([a, b] for a, b in combinations(members, 2))
        edges.append(ids)
        require(recorded == dict(ref=f"{root}-effect-{i}", before=ids[0], after=ids[1],
                                 incidence=edges, distinct=distinct), "Substituted role incidence")
    vertices = binding["variable_map"]
    require(set(vertices) == types.keys() and binding["variable_types"] == types
            and all(type(x) is int for x in vertices.values())
            and set(vertices.values()) == set(range(1, len(vertices)+1))
            and binding["catlab_event"] == vertices[root] and binding["binding_witnesses"] == [expected],
            "Incomplete public role binding")
    if shared or "role_pushout" in binding:
        check_role_pushout(binding["interfaces"], vertices, binding.get("role_pushout"))
