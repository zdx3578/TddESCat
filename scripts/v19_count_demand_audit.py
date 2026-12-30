"""Replay selected outer count guards from the original dispatch, never from later fits.

One structural pass over the chosen frozen forecasts catches hidden omissions.
Only groups that really deferred branches need a numerical proof, feedback
lookup and receipt comparison. No event, grant or verdict is produced for
an unasked question.
"""
import argparse
from collections import Counter, defaultdict
from itertools import chain
from math import gcd
from hashlib import sha256
import json
from pathlib import Path

from scripts.v22_ranking_attempts import expand_ranking_attempts
from scripts.v14_public_prefix import (
    committed_action_verdicts, effect_declaration_rows, expand_effect_verdicts,
    inspect_ledger_work, ordered_event_paths, public_blob, read_public_file, receipt_boundary,
)
from scripts.v18_numeric_dispatch import DispatchGraph, count_image_reads
from scripts.v18_scalar_work import action_key, checked_attempts, require
from tests.bench import measurement_audit as meter
from tests.bench.v14_numeric_process import (
    binding_read, components, digest, integer_program, read_state, scoped_read, shape,
)


def encoded(value):
    # The Julia expression is an ordered named tuple (code, ports, guard).
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


def selected_attempts(decision, *, session=None):
    for name in ("count_branch_demand_version", "count_guard_plan_version", "count_partition_version", "count_plan_version", "count_pair_version", "count_capability_version"):
        flag = decision.get(name, 0)
        require(type(flag) is int and flag in (0, 1)
                and (session is None or type(session.get(name, 0)) is int and session.get(name, 0) == flag),
                "Session and dispatch count protocols differ")
    if session is not None:
        require(decision["count_branch_demand_version"] == 1 and session.get("meter_activation_version") == 3,
                "Unsupported count-demand scope")
    votes = list(expand_ranking_attempts(decision)["scalar_work"]["competition"])
    if decision.get("scalar_supplement"):
        votes.extend(decision["scalar_supplement"]["work"]["competition"])
    chosen = [v for v in votes if tuple(v["action"]) == action_key(decision["action"])]
    require(len(chosen) == 1, "Missing or duplicated selected action")
    for vote in votes:
        checked_attempts(vote)
        for a in vote["attempts"]:
            require("demand" in a, "Missing count inventory")
            row = a["demand"]
            from tddesc_tools.generation_diagnosis import verify_forecast_version
            verify_forecast_version(a, decision)
            if row is not None:
                require(("forecast" in row) == ("generation_ns" in row)
                        == (decision.get("count_guard_plan_version") == 1), "Missing or unversioned forecast")
    return {a["version"]: a for a in chosen[0]["attempts"] if a["active"]}, votes


def guard_sets(view, guard):
    atoms = view.vector(guard[0])
    if len(atoms) == 1:
        _, tag, fields = view.node(atoms[0], "struct")
        if view.type_name(tag) == "CompetingGuards":
            return [view.vector(ref) for ref in view.vector(fields[0])]
    return [atoms]


def component_atom(view, ref):
    _, tag, fields = view.node(ref, "struct")
    kind = view.type_name(tag)
    if kind == "EffectPortPredicate":
        port, inner = fields
        return dict(kind="effect_port", port=port, predicate=component_atom(view, inner))
    require(kind == "ComponentColor", "Deferred guard has an additional reader")
    at, offsets, ink = map(view.value, fields)
    # Julia JSON ordering of these two predicate records is lexicographic.
    return dict(color=ink, kind="component_color", offsets=offsets, position=at)


def verify_guard_set(row, branches, groups, support, local):
    """Check the component's complete connected footprint as well as its ink."""
    require(branches and not branches[0] and all(len(b) == 1 for b in branches[1:]),
            "Missing unconditional representative or unsupported competing guard")
    expected = [row["representative"], *row["deferred"]]
    require([digest(b) for b in branches] == expected and len(set(expected)) == len(expected),
            "Missing, reordered or fabricated outer guard")
    seen = {(c, pts) for c, pts in groups}
    witnesses = None
    for branch in branches:
        require(not branch or branch[0].get("port", 1) == 1, "Deferred guard reads a different port")
        # guard_identity hashes sorted predicate *strings*, whereas the
        # question predicate hashes the array of predicate *objects*.
        identity = digest(sorted(encoded(atom).decode() for atom in branch))
        refs = list(dict.fromkeys([*support, *local.get(identity, [])]))
        if witnesses is None:
            witnesses = refs
            continue
        require(refs == witnesses, "A deferred guard owns different witnesses")
        atom = branch[0].get("predicate", branch[0])
        x, y = atom["position"]
        points = frozenset((x+u, y+v) for u, v in atom["offsets"])
        require((atom["color"], points) in seen and (x, y) in points
                and (min(u for u, _ in points), min(v for _, v in points)) == (x, y)
                and sorted((u-x, v-y) for u, v in points) == list(map(tuple, atom["offsets"])),
                "Unproved or separated outer guard")
    return witnesses


def meter_extent(template, bindings, frame, groups):
    """A unique calibrated rectangle plus an independent *global* absence test."""
    pixels = tuple(map(tuple, template))
    if not pixels or any(shape(ink, cells) == pixels for ink, cells in groups):
        return None
    w = max(x for x, _, _ in pixels) + 1
    h = max(y for _, y, _ in pixels) + 1
    ink = pixels[0][2]
    if w*h != len(pixels) or pixels != tuple((x, y, ink) for x in range(w) for y in range(h)):
        return None
    matches = []
    for binding in bindings:
        identity, _, n = binding_read(binding, frame)
        if n is None:
            return None
        face = binding["face"]
        width, height = face["box"]["width"], face["box"]["height"]
        axis, thick = (w, h) if width > height else (h, w)
        capacity = max(width, height)
        if (ink not in (face["fill"], binding["blank"]) or axis > capacity
                or thick != min(width, height)):
            continue
        if axis == (n if ink == face["fill"] else capacity - n):
            return None
        matches.append(identity)
    return matches[0] if len(matches) == 1 else None


def verify_calibration(binding, event, earlier, read):
    """Replay the full face and the ordered cross-sections that fixed direction."""
    face = binding["face"]
    origin, at = face["source"], binding["calibrated_at"]
    require(origin in earlier and at in earlier
            and earlier[origin]["sequence"] < earlier[at]["sequence"] < event["sequence"]
            and earlier[at]["action"]["id"] != 0, "Unconfirmed meter calibration")
    before = earlier[at]["before_ref"]
    require(before in earlier, "Missing meter calibration predecessor")
    source, start, end = (read(earlier[key]["response_blob"]) for key in (origin, before, at))
    box = tuple(face["box"][key] for key in ("x", "y", "width", "height"))
    fill, rim = face["fill"], face["rim"]
    require((box, fill, rim) in meter.full_faces(source["frame"][-1]), "Invented meter face")
    rows = [meter.read_colors(frame, box, rim) for frame in (start["frame"][-1], *end["frame"])]
    blank = binding["blank"]
    require(None not in rows and blank != rim and {c for r in rows for c in r} - {fill} == {blank}
            and [direction for direction in (False, True)
                 if all(meter.value(r, fill, blank, direction) is not None for r in rows)] == [binding["from_end"]],
            "Missing or ambiguous meter calibration")


def history_cell(view, item):
    if item.get("state_history") is not None:
        cell = view.named(item["state_history"])
        if view.value(cell.get("qualification")) in ("observed_public_prefix", "witnessed_successor"):
            return [view.value(cell["definition"]), view.value(cell["value"])], view.value(cell["reads"])
    return None, []


def check_schedule(ledger, branches, forms, present):
    """A suppressed group cannot disguise itself by dropping its demand row."""
    row = ledger["demand"]
    require(row and row["forms"] == forms and row["guards"] == len(branches),
            "Count ledger omitted a branch or a formula")
    scheduled = branches[:1] if row["deferred"] else branches
    require(ledger["attempted"] == 2 * forms * len(scheduled),
            "Missing scheduled conditions or undeclared suppression")
    if not ledger["withdrawn"]:
        require({digest(b) for b in scheduled} == present, "A live guard was erased from the ticket")


def count_channel(template, exclusions, visible):
    if visible:
        return "count-" + digest(["all-visible-component-count", template])
    relevant = []
    if template:
        ink = template[0][2]
        w = max(x for x, _, _ in template) + 1
        h = max(y for _, y, _ in template) + 1
        if w*h == len(template) and all(c == ink for _, _, c in template):
            for binding in exclusions:
                face = binding["face"]
                box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
                axis, thick = (w, h) if box[2] > box[3] else (h, w)
                if (ink in (face["fill"], binding["blank"]) and thick == min(box[2:])
                        and axis <= max(box[2:])):
                    relevant.append(meter.identity(box, face["fill"], face["rim"], face["source"],
                                                   binding["blank"], binding["from_end"]))
    return "count-" + digest(["discrete-component-count", template, sorted(relevant)])


def click_role(shape, point, local):
    cells = {(x, y): c for x, y, c in shape}
    unit = 0
    for (x, y), ink in cells.items():
        for dx, dy in ((1, 0), (0, 1)):
            if cells.get((x-dx, y-dy)) == ink:
                continue
            width = 1
            while cells.get((x+dx*width, y+dy*width)) == ink:
                width += 1
            unit = gcd(unit, width)
    left = min(x for x, _ in cells)
    top = min(y for _, y in cells)
    normalized = {((x-left)//unit, (y-top)//unit, c) for x, y, c in shape}
    if len(normalized) * unit**2 != len(shape):
        unit = 1
        normalized = {(x-left, y-top, c) for x, y, c in shape}
    delta = point[0]-left, point[1]-top
    divisor = gcd(unit, *delta)
    click = dict(offset=[v//divisor for v in delta], denominator=unit//divisor)
    return [[(x, y) for x, y, _ in sorted(normalized)], click, None if local else [left, top]]


def mechanism_ports(view, ref):
    """Recompute the published relation key and every port before binding or filtering."""
    model = view.active_mechanism(ref)
    rule = view.struct(model[0], "JointMechanism", 11)
    click = None if rule[10] is None else view.struct(rule[10], "ClickBinding", 4)
    local = click is not None and click[2]
    effects = [view.struct(e, "EffectModel", 11) for e in view.vector(rule[2])]
    structures, ports, terms = [], [], []
    for e in effects:
        family = view.value(e[0])
        template = view.value(e[1])
        channel = None
        if family == "count":
            excluded, visible = view.struct(e[7], "CountDomain", 2)
            channel = count_channel(template, view.value(excluded), visible)
        ports.append(channel)
        layout = None
        if e[6] is not None:
            face = view.value(e[6])["face"]
            box = [face["box"][k] for k in ("x", "y", "width", "height")]
            w, h = box[2:]
            layout = [[1 if w > h else 2, min(w, h), max(w, h), view.value(e[6])["from_end"]], box, face["fill"]]
        if e[10] is not None:
            values = view.value(e[3])[:1] if family == "pigment" else []
            structures.append(view.value(view.named(e[10])["structure"]))
        else:
            values = [] if family in ("selection", "measurement", "count") else view.value(e[3])
            structures.append(None)
        terms.append([family, template, None if local else view.value(e[2]), values, view.value(e[4]),
                      None if channel is None else channel[6:], e[5], layout])
    meaning = [rule[1], terms, view.value(rule[5]) if any(ports) else [],
               view.value(rule[6]), entry_colors(view, rule[7]), rule[8] is None]
    if click is not None:
        meaning.append(click_role(view.value(click[0]), view.value(click[1]), local))
    if any(x is not None for x in structures):
        meaning.append(structures)
    patch = None
    if rule[9] is not None and any(e[9] is None for e in effects):
        patch = list(map(view.value, view.struct(rule[9], "FramePatch", 3)))
    key = digest([sha256(encoded([*meaning, patch])).hexdigest(), None if click is None else view.value(click[3])])
    return key, rule[1], ports, model


def inventory(active, observed):
    """Keep all active ports. An observed rule participates unless its relation is published."""
    published = {key for key, _, _, _ in active}
    ordered, channels = defaultdict(list), Counter()
    for key, action, ports, model in chain(active, (item for item in observed if item[0] not in published)):
        ordered[action].append((ports, model))
        channels.update((action, c) for c in ports if c is not None)
    return ordered, channels


def entry_colors(view, ref):
    _, tag, dims, data, _ = view.node(ref, "array")
    colors = bytes.fromhex(data) if isinstance(data, str) else view.blob(data["blob"])
    require(view.type_name(tag) == "UInt8" and dims == [len(colors)], "Invalid entry palette")
    return list(colors)


def component_verdict(tree, cells):
    """An unreadable position or changed footprint is unknown, not a negative pixel."""
    if tree.get("port", 1) != 1:
        return "unknown_truth"
    atom = tree.get("predicate", tree)
    before = cells.get(tuple(atom["position"]))
    if before is None or before[1] != tuple(map(tuple, atom["offsets"])):
        return "unknown_truth"
    return "proven" if before[0] == atom["color"] else "disproven"


def component_index(groups):
    seen = {}
    for color, points in groups:
        x, y = min(a for a, _ in points), min(b for _, b in points)
        if (x, y) in points:
            seen[x, y] = color, tuple(sorted((u-x, v-y) for u, v in points))
    return seen


def probe_cost(branches, seen):
    hits = 0
    for branch in branches[1:]:
        tree, = branch
        atom = tree.get("predicate", tree)
        wrapped = "port" in tree
        if wrapped and tree["port"] != 1:
            continue
        key = wrapped, tuple(atom["position"]), tuple(map(tuple, atom["offsets"])), atom["color"]
        hits += key in seen
        seen.add(key)
    return len(branches)-1, len(branches)-1-hits


def verify_estimate(ledger, relation, probes, physical):
    row = ledger["demand"]
    plan = row.get("forecast")
    require(type(plan) is dict and "generation_ns" in row, "Missing forecast or generation costs")
    raw = None if relation else 2*row["guards"]*row["forms"]
    expected = None if relation else raw - 2*row["forms"]*len(row["deferred"])
    require((plan["raw"], plan["attempted"]) == (raw, expected)
            and (relation or ledger["attempted"] == expected),
            "Preflight estimate is missing or contradicts the typed guard")
    require((plan["probes"], plan["physical"]) == (probes, physical),
            "Guard work crossed a candidate or used an unvisited key")


def atom_kind(view, ref):
    _, tag, fields = view.node(ref, "struct")
    if view.type_name(tag) == "EffectPortPredicate":
        return view.type_name(view.node(fields[1], "struct")[1])
    return view.type_name(tag)


def inspect_candidates(view, knowledge, votes, decision, cells):
    """Replay the candidate-local cache in original model order, before declaration admission."""
    active = [mechanism_ports(view, ref) for ref in view.vector(knowledge[1])]
    observed = []
    for key, ref in view.mapping(knowledge[2]).items():
        actual, action, ports, model = mechanism_ports(view, ref)
        require(key == actual, "Observed rule lost its publication identity")
        observed.append((key, action, ports, model))
    ordered, counts = inventory(active, observed)
    from scripts.v21_count_pairs import check_origin, proof_sources
    pairs = proof_sources(decision)
    report = Counter(candidates=len(votes))
    selected = {}
    version = decision.get("count_guard_plan_version", 0)
    for vote in votes:
        action = vote["action"][0]
        attempts = vote["attempts"]
        seen = set()
        require(len(ordered[action]) == len(attempts), "Action lost a model before the demand pass")
        for ledger, (ports, model) in zip(attempts, ordered[action], strict=True):
            row = ledger["demand"]
            chosen = tuple(vote["action"]) == action_key(decision["action"])
            if chosen and ledger["active"]:
                selected[ledger["version"]] = model
            if row is None:
                continue
            require(ports == [row["channel"]], "Preflight used a different model or count channel")
            guard = view.count_guard(model, paired=decision.get("count_pair_version"))
            alternatives = guard_sets(view, guard)
            require(len(alternatives) == row["guards"], "Changed guard inventory")
            probes = physical = 0
            if row["separated"] is not None:
                require(counts[action, row["channel"]] == 1 and len(alternatives) > 1 and not alternatives[0]
                        and all(len(b) == 1 for b in alternatives[1:]) and ledger["active"]
                        and row["scope"] and row["scope"]["absent"],
                        "Probe used a competing, incomplete or present target")
                branches = [[]] + [[component_atom(view, b[0])] for b in alternatives[1:]]
                separated = sum(component_verdict(b[0], cells) != "proven" for b in branches[1:])
                require(row["separated"] == separated, "Actual component disagreement was hidden")
                probes, physical = probe_cost(branches, seen)
                report["separated_conditions"] += separated
                part = row.get("partition")
                if part is not None or row.get("physical") is not None:
                    require(all(component_verdict(b[0], cells) in ("proven", "unknown_truth")
                                for b in branches[1:]), "Mixed partition hid a negative guard")
                    common, local = view.value(guard[1]), view.value(guard[8])
                    def witnesses(branch):
                        key = digest(sorted(encoded(atom).decode() for atom in branch))
                        return list(dict.fromkeys([*common, *local.get(key, [])]))
                    require(all(witnesses(b) == witnesses([]) for b in branches),
                            "Mixed partition hid a different witness")
                if part is not None:
                    require(not chosen or part["postponed"] == part["restored"],
                            "Selected identity column was still deferred")
                    if decision.get("count_pair_version") and part["definition_reads"]:
                        rule = view.struct(model[0], "JointMechanism", 11)
                        key = (tuple(vote["action"]), ledger["version"], row["channel"])
                        require(key in pairs, "The definition probe has no matching mechanism")
                        check_origin(pairs[key], rule[0], row["channel"], branches)
                    report["partition_groups"] += 1
                    report["postponed_rows"] += part["postponed"]
                    report["restored_rows"] += part["restored"]
            if version:
                relation = any(atom_kind(view, ref) == "RelationPredicate" for b in alternatives for ref in b)
                verify_estimate(ledger, relation, probes, physical)
                report["unestimated" if relation else "estimated"] += 1
                report["probes"] += probes
                report["physical"] += physical
                if chosen:
                    report["selected_probes"] += probes
                    report["selected_physical"] += physical
    return selected, dict(report)


def verify_wake(ledger, branches, cells, frozen, present):
    """Every re-opened branch must retain both semantics, especially an unresolved total."""
    verdicts = {digest(b): component_verdict(b[0], cells) if b else "proven" for b in branches}
    require(len(verdicts) == len(branches) and set(verdicts) == present,
            "A separated condition lost its forecast")
    n, remainder = divmod(ledger["active"], 2*len(branches))
    require(n > 0 and not remainder and not ledger["withdrawn"], "Incomplete re-opened port")
    counts = Counter()
    for q in frozen:
        key, semantic = q["predicate"], q["semantics"][1]
        truth = verdicts[key]
        holds = True if truth == "proven" else False if truth == "disproven" and semantic == "total" else None
        require(q["guard"] == truth and q["holds"] is holds and type(q["value"]) is int and q["value"] == 0,
                "Re-opened condition changed guard applicability or universal semantics")
        counts[key, semantic] += 1
    require(counts == {(k, s): n for k in verdicts for s in ("sufficient", "total")},
            "Re-opened condition lost a semantic or borrowed another branch")
    return Counter({truth: 2*n*sum(v == truth for v in verdicts.values()) for truth in set(verdicts.values())})


def dispatch_plan(view, forecasts, decision, groups, session):
    """Compare the selected inventory to live mechanisms, even if demand was erased."""
    attempts, votes = selected_attempts(decision, session=session)
    run = view.named(view.named(view.root)["run"])
    item = view.named(view.named(run["ticket"])["item"])
    state = view.named(run["state"])
    knowledge = view.struct(state["knowledge"], "OnlineKnowledge", 25)
    cells = component_index(groups)
    models, costs = inspect_candidates(view, knowledge, votes, decision, cells)
    planned = []
    wakes = Counter()
    active_order = iter(attempts.copy())
    n = 0
    for forecast in forecasts:
        group = view.named(forecast)
        first = next(view.receipt_claims(group["claims"]))
        require(next(active_order, None) == first["definition_version"], "Changed selected forecast order")
        ledger = attempts.pop(first["definition_version"], None)
        require(ledger is not None, "Unexpected or repeated forecast")
        row = ledger["demand"]
        choice = view.named(group["choice"])
        rule = view.struct(choice["model"], "JointMechanism", 11)
        effects = view.vector(rule[2])
        partial = group["qualification"] in (
            "incomplete_effect_binding", "unresolved_joint_output", "competing_joint_outputs")
        if partial or len(effects) != 1 or view.value(view.struct(effects[0], "EffectModel", 11)[0]) != "count":
            require(row is None, "Deferred an ineligible port")
            continue
        effect = view.struct(effects[0], "EffectModel", 11)
        part = view.named(view.vector(choice["fragments"])[0])
        channel = "count-" + part["instance"]
        require(row and row["channel"] == first["channel"] == channel,
                "Missing or reassigned count demand")
        model = models.get(first["definition_version"])
        require(model and model[0] == choice["model"], "Reassigned active mechanism for dispatched count")
        guard = view.count_guard(model, paired=decision.get("count_pair_version"))
        alternatives = guard_sets(view, guard)
        forms = len(view.vector(part["images"])) if part.get("images") is not None else 1
        require(row["forms"] == forms and row["guards"] == len(alternatives),
                "Count ledger omitted a branch or a formula")
        # A relation can split into several rows. An absolute component
        # colour guard always has exactly one answer.
        if len(alternatives) > 1 and not alternatives[0] and all(
                len(b) == 1 and atom_kind(view, b[0]) == "ComponentColor"
                for b in alternatives[1:]):
            branches = [[]] + [[component_atom(view, b[0])] for b in alternatives[1:]]
            _, tag, fields = view.node(group["claims"], "struct")
            templates = view.vector(fields[0])
            present = {view.named(t)["predicate"] for t in templates}
            length = len(templates) if view.type_name(tag) == "FrozenReceiptClaims" else len(view.vector(fields[1]))
            require(length == ledger["active"], "Count inventory lost a retained claim")
            check_schedule(ledger, branches, forms, present)
            if row["separated"]:
                wakes.update(verify_wake(ledger, branches, cells, view.receipt_claims(group["claims"]), present))
        n += 1
        if row["deferred"]:
            require(rule[1] == decision["action"]["id"] and guard[5] is True and effect[10] is None
                    and part.get("joint_prediction") is None and part.get("images") is not None,
                    "Ineligible model for outer guard deferral")
            planned.append((ledger, group, choice, rule, effect, part, guard, alternatives))
    require(not attempts, "Missing live forecast")
    return dict(ports=n, planned=planned, item=item, state=state, knowledge=knowledge, costs=costs, wakes=dict(wakes))


def proof_key(rule, channel, branch, expression, semantics, ticket, cell):
    term = {key: expression[key] for key in ("code", "ports", "guard")}
    definition = sha256(encoded([rule, channel, branch, term, semantics])).hexdigest()
    qualification = digest([ticket["semantic_digest"], definition, ticket["context"], cell, ticket["operand"]])
    return definition, qualification


def check_feedback(rule, channel, branches, images, ticket, cell, feedback):
    """Probe the actual feedback index, without materializing missing rows.

    Encode each formula and each branch once. Qualification depends on the
    operand and history, so inspect those only after a definition hit.
    """
    if not feedback:
        return
    suffixes = []
    for expression, _, _ in images:
        term = encoded({k: expression[k] for k in ("code", "ports", "guard")})
        suffixes.extend([term + b',"sufficient"]', term + b',"total"]'])
    for branch in branches:
        prefix = sha256(encoded([rule, channel, branch])[:-1] + b",")
        for suffix in suffixes:
            h = prefix.copy()
            h.update(suffix)
            key = h.hexdigest()
            if key in feedback:
                q = digest([ticket["semantic_digest"], key, ticket["context"], cell, ticket["operand"]])
                require(q not in feedback[key], "Deferred a protected prior qualification")


def verify_predictions(scope, part, images, frame, groups, action, previous):
    x, state = read_state(scope, frame, groups, action, previous)
    require(x == part["basis"] == 0, "A present or unreadable target was deferred")
    for expression, value, applicable in images:
        require(applicable and type(value) is int and value == 0
                and integer_program(int(expression["code"]), iter(expression["ports"]), x, state["slots"]) == 0
                and all(state["features"].get(k) == v for k, v in expression["guard"]),
                "A counterexample, unreadable port or uncertain numeric guard was deferred")
    return state


def _motion_residual(evidence, before, frames, displays):
    """Recover exactly which endpoint changes are outside uniquely paired whole components."""
    effects = evidence["effects"]
    if not effects or any(e["family"] != "translation" for e in effects):
        return None
    changed = {(x, y) for y, (left, right) in enumerate(zip(before, frames[-1], strict=True))
               for x, (a, b) in enumerate(zip(left, right, strict=True)) if a != b}
    phases = [set(components(f)) for f in frames]

    def index(groups):
        by_shape = defaultdict(set)
        for color, cells in groups:
            if not any(cells <= display for display in displays):
                by_shape[shape(color, cells)].add(cells)
        return by_shape

    old, new = index(components(before)), index(phases[-1])
    covered, expected, outputs = set(), [], {}
    for key in old.keys() & new.keys():
        if old[key] == new[key] or len(old[key]) != len(new[key]):
            continue
        if len(old[key] - new[key]) != 1:
            return None
        left, = old[key] - new[key]
        right, = new[key] - old[key]
        color = key[0][2]
        source = [[x, y, color] for x, y in sorted(left)]
        target = [[x, y, color] for x, y in sorted(right)]
        offset = [b-a for a, b in zip(min(left), min(right), strict=True)]
        # A support may split from, or merge into, a larger same-color region.
        # Only pixels which actually changed can cover the observed difference.
        touched = changed & (left | right)
        covered.update(touched)
        expected.append(dict(family="translation", before=source, after=target, values=offset,
                             changed=sorted(map(list, touched)),
                             context=dict(unmatched_before=1, stationary=len(old[key])-1)))
        ref = digest(["translation", None, source, target, offset])
        values = []
        for groups in phases:
            at_source, at_target = (color, left) in groups, (color, right) in groups
            values.append(None if at_source == at_target else offset if at_target else [0, 0])
        outputs[ref] = values
    reported = evidence["public_delta"].get("phase_outputs", [])
    residual = sorted(map(list, changed - covered))
    require(len(outputs) == len(reported) == len(expected)
            and sorted(map(digest, effects)) == sorted(map(digest, expected))
            and digest({r["query"]: r["values"] for r in reported}) == digest(outputs)
            and digest(evidence["residual"]) == digest(residual), "Unproved count residual or motion history")
    return dict(residual=residual, translations=len(expected))


def count_frame_gap(scope, event, evidence, before, frames):
    """Prove a multi-transition count abstention from all original frames.

    Only the local visibility contract can remain unresolved. A terminal
    count is still reported separately, including opposite raw readings.
    """
    source = scope["source"]
    if (source["include_displays"] is not False or not source["exclusions"]
            or not evidence or len(frames) < 2 or evidence["complete"] is not False
            or any(r["family"] == "count" for r in evidence["effects"])):
        return None
    require(evidence["action"] == event["action"] and evidence["event_ref"] == event["event_id"]
            and evidence["before_ref"] == event["before_ref"]
            and evidence["frames"] == [0, len(frames)-1], "Wrong source for incomplete count")
    changes = []
    previous = before
    for frame in frames:
        n = sum(x != y for left, right in zip(previous, frame, strict=True)
                for x, y in zip(left, right, strict=True))
        changes.append(dict(response_frame=len(changes), changed_pixels=n))
        previous = frame
    delta = evidence["public_delta"]
    if sum(r["changed_pixels"] > 0 for r in changes) < 2:
        return None
    require(delta.get("response_trace") == changes
            and set(delta) <= {"response_trace", "phase_outputs", "unresolved_meter_windows"},
            "Count animation differs from original transitions")
    live = scope["meters"]
    require(sorted(map(digest, live)) == sorted(map(digest, evidence["live_meters"]))
            and all(b in live for b in source["exclusions"]), "Changed count exclusion binding")
    gaps, known, displays = {}, set(), []
    for binding in live:
        key, display, initial = binding_read(binding, before)
        require(initial is not None and key not in known, "Missing or repeated count meter before the action")
        known.add(key)
        readings = [binding_read(binding, frame)[2] for frame in frames]
        hidden = [i for i, value in enumerate(readings) if value is None]
        if not hidden and readings[-1] == initial:
            displays.append(display)
        elif evidence["residual"]:
            return None
        if hidden:
            box = binding["face"]["box"]
            gaps[key] = ([box[k] for k in ("x", "y", "width", "height")], hidden)
    alternatives = ["intermediate_frames_require_separate_interpretation"]
    if gaps:
        alternatives.append("measurement_visibility_unresolved")
    require(sorted(evidence["alternatives"]) == alternatives
            and sorted(evidence["uncertain_meters"]) == sorted(gaps)
            and sorted(delta.get("unresolved_meter_windows", ())) == sorted(v[0] for v in gaps.values()),
            "Unproven local count visibility gap")
    proof = dict(changed=[r["changed_pixels"] for r in changes], unreadable={k: v[1] for k, v in gaps.items()})
    if evidence["residual"] or (len(displays) == len(live) and evidence["effects"]
                                and all(e["family"] == "translation" for e in evidence["effects"])):
        motion = _motion_residual(evidence, before, frames, displays)
        if motion is None:
            return None
        if motion["residual"]:
            proof.update(motion)
    return proof


def verify_receipt(q, verdict, event, raw, continuous, *, gap=None, scope=None):
    require(verdict["query_ref"] == q["query_ref"] and verdict["event"] == event["event_id"]
            and all(verdict[k] == q[k] for k in ("definition", "definition_version", "qualification",
                                                "semantic_digest", "channel", "context")),
            "Forecast lost its individual receipt")
    if continuous and raw is not None and gap is not None:
        from scripts.v21_question_readings import missing_count

        # A translation residue cannot hide a positive terminal counterexample
        # to the retained zero forecast. Keep the separate occlusion path intact.
        require(type(raw) is int and raw >= 0 and ("residual" not in gap or raw == 0)
                and verdict.get("independent") is True
                and q["window"] == "final" and q["phase"] == -1
                and verdict["window"] == "final" and verdict["phase"] == -1 and missing_count(q, verdict, scope),
                "A partial count acquired a vote or lost its own missing-evidence reason")
    elif continuous and raw is not None:
        require(verdict["observable"] is True and type(verdict["raw_value"]) is int and verdict["raw_value"] == raw
                and verdict["raw_effect"] is (raw == 0)
                and verdict["agreement"] == ("supported" if raw == 0 else "refuted"),
                "A retained count prediction lost a possible counterexample")
    else:
        require(verdict["observable"] is False and verdict["agreement"] == "unknown"
                and verdict["raw_value"] is None and verdict["raw_effect"] is None
                and verdict.get("actual") is None and verdict.get("status", "unknown") == "unknown",
                "A cross-boundary or unreadable count acquired evidence")
    return verdict["agreement"]


def verify_reads(reads, base, formula, earlier):
    """The history maps event references to receipts; membership is by key."""
    actual = set(reads)
    require(actual == base | formula and len(actual) == len(reads) and all(r in earlier for r in actual),
            "Lost, duplicate or future evidence on a retained formula")


def live_formulas(images, scope, state, frame, groups):
    """Only independently absent named inputs can sleep behind an ordinary zero."""
    dormant = []
    absent = {}
    for expression, _, _ in images:
        names = [name for name in expression["ports"] if name]
        for name in names:
            if name not in absent:
                role = scope["language"].get(name)
                absent[name] = (state["slots"].get(name) == 0 and role is not None
                                and meter_extent(role["template"], scope["meters"], frame, groups) is not None)
        dormant.append(bool(names) and all(absent[name] for name in names))
    if all(dormant):
        return images
    return [image for image, sleep in zip(images, dormant, strict=True) if not sleep]


def replay_group(view, plan, proof, environment, claims, verdicts):
    ledger, group, choice, rule, effect, part, guard, alternatives = proof
    row = ledger["demand"]
    event, frame, groups = environment["event"], environment["frame"], environment["groups"]
    branches = [[component_atom(view, ref) for ref in atoms] for atoms in alternatives]
    witnesses = verify_guard_set(row, branches, groups, view.value(guard[1]), view.value(guard[8]))
    cell, history = history_cell(view, plan["item"])
    base = {rule[4], *witnesses, *view.value(guard[2]), *history}
    template = view.value(effect[1])
    meters = view.value(part["live_meters"])
    meter = meter_extent(template, meters, frame, groups)
    require(meter and row["scope"] == dict(absent=True, meter=meter)
            and sorted(map(digest, meters)) == environment["meters"],
            "Target is present, uncalibrated or attributed to the wrong display")

    scope_key = digest([ledger["version"], 1, row["channel"]])
    scope = environment["prediction"]["numeric-scope-" + scope_key]
    exclusions, visible = view.struct(effect[7], "CountDomain", 2)
    source = scope["source"]
    frontier = view.struct(effect[9], "ScalarFrontier", 15)
    require(scope["family"] == "count" and source["template"] == template
            and source["include_displays"] is visible and scope["meters"] == meters
            and source["visibility"] == view.value(part["visibility"])
            and scope["state"] == view.value(part["numeric_state"])
            and scope["language"] == view.value(frontier[14])
            and scope["instance"] == part["instance"], "Reassigned numerical port")
    images = []
    for ref in view.vector(part["images"]):
        entry = view.named(ref)
        truth = entry["applicable"]
        require(truth[0] == "enum" and view.type_name(truth[1]) == "Truth", "Missing applicability")
        images.append((view.value(entry["expression"]), entry["value"], truth[2] == 0))
    state = verify_predictions(scope, part, images, frame, groups, event["action"], environment["previous"])
    retained = live_formulas(images, scope, state, frame, groups)
    require(len(retained) * 2 == ledger["active"] == len(claims)
            and ledger["dormant"] == 2 * (len(images) - len(retained)), "Incorrect count sleep or lost reader")
    bases = view.value(choice.get("count_bases"))
    direct = visible and not view.vector(exclusions)
    require((bases is not None) == direct, "Incorrect count-source projection")
    if direct:
        require(len(bases) == 1 and bases[0]["predicate"] == row["representative"]
                and set(bases[0]["reads"]) == base, "Missing proof of representative reads")
    singletons = {} if environment["singleton"] else None
    portfolio, sources = count_image_reads(view, effect, part, singletons=singletons)
    frozen = view.receipt_claims(group["claims"])
    seen = set()
    actual, _ = scoped_read(scope, environment["after"], environment["post_groups"])
    gap = None
    if (environment["continuous"] and actual is not None
            and any(verdicts[q["query_ref"]]["observable"] is False for q in claims)):
        require(source["exclusions"] == view.value(exclusions), "Changed frozen count exclusions")
        # Every retained formula under the same calibrated display sees
        # the same original frame sequence. Reconstruct its visibility once.
        gaps = environment.setdefault("gaps", {})
        binding = encoded([source["include_displays"], source["exclusions"], scope["meters"]])
        if binding not in gaps:
            gaps[binding] = count_frame_gap(scope, event, environment["evidence"], frame, environment["frames"])
        gap = gaps[binding]
    results = Counter()
    for (expression, _, _), semantics in ((image, s) for image in retained for s in ("sufficient", "total")):
        q = claims[len(seen)]
        key = proof_key(rule[0], row["channel"], [], expression, semantics, q, cell)
        refs = (singletons or {}).get(digest(expression), sources[digest(expression)]) if direct else portfolio
        verify_reads(q["reads"], base, refs, environment["earlier"])
        saved = next(frozen, None)
        require(saved and key not in seen and key == (q["definition"], q["qualification"])
                and q["semantics"] == semantics and q["expression"] == expression and q["holds"] is True
                and q["guard"] == "proven" and type(q["value"]) is int and q["value"] == 0
                and not q["relation_reads"] and q["predicate"] == row["representative"]
                and q["numeric_scope"] == scope_key and q["channel"] == row["channel"]
                and q["operand"] == dict(instance=scope["instance"], count=0, support=[])
                and q["definition_version"] == ledger["version"] and q["before_ref"] == event["before_ref"]
                and q["action"] == event["action"]
                and all(view.value(saved[k]) == q[k] for k in (
                    "query_ref", "definition", "qualification", "definition_version", "semantic_digest", "context",
                    "predicate", "semantics", "value", "holds", "guard", "reads", "definition_reads")),
                "Guard projection changed a value, identity, read set or qualification")
        seen.add(key)
        status = verify_receipt(q, verdicts[q["query_ref"]], event, actual, environment["continuous"],
                                gap=gap, scope=scope)
        results[status] += 1
    require(next(frozen, None) is None, "Missing retained count identity")
    ticket = claims[0]
    require(all((q["semantic_digest"], q["context"]) == (ticket["semantic_digest"], ticket["context"])
                for q in claims), "Count proof changed scope")
    # A new condition cannot suppress an old refutation. Check the actual
    # keys, independently of the solver's transient digest index.
    check_feedback(rule[0], row["channel"], branches, images, ticket, cell, environment["feedback"])
    result = dict(channel=row["channel"], meter=meter, guards=len(branches)-1, forms=len(images),
                  avoided=(len(branches)-1)*len(images)*2, live=len(claims), receipts=dict(results))
    if gap is not None:
        result["local_gap"] = dict(gap, terminal=actual, predicted=0, affected=len(claims),
                                   raw_disagreements=len(claims) if actual else 0)
    return result


def audit_dispatch(view, event, decision, forecasts, frame, *, public, earlier, previous, prior, session):
    """Audit one selected action, loading claim storage only for actual omissions."""
    require(type(decision.get("count_branch_demand_version")) is int and decision["count_branch_demand_version"] == 1
            and event["action"] == decision["action"], "Missing or incompatible count-demand version")
    groups = components(frame)
    plan = dispatch_plan(view, forecasts, decision, groups, session)
    summary = dict(event=event["event_id"], ports=plan["ports"], groups=[],
                   candidates=plan["costs"], woken_claims=plan["wakes"])
    if not plan["planned"]:
        return summary
    filename = event["command_ref"] + ".json"
    prediction = read_public_file(public, Path("predictions") / filename)[0]
    require(sha256(prediction).hexdigest() == event["dispatch"]["prediction_sha256"], "Unsealed count prediction")
    check = json.loads(read_public_file(public, Path("checks") / filename)[0])
    declarations = list(effect_declaration_rows(public, decision))
    check = expand_effect_verdicts(check, declarations, event["dispatch"]["decision_sha256"], revision_headers=True)
    actual = check["effect_query_checks"]
    chosen = {entry[0]["version"]: [] for entry in plan["planned"]}
    verdicts = {}
    for q, result in zip(declarations, actual, strict=True):
        if q["definition_version"] in chosen:
            chosen[q["definition_version"]].append(q)
            require(q["query_ref"] not in verdicts, "Repeated count receipt")
            verdicts[q["query_ref"]] = result
    response = json.loads(view.blob(event["response_blob"]))
    after = response["frame"][-1]
    meter_map = view.struct(plan["state"]["measurement"], "MeterContext", 3)[1]
    bindings = [view.value(v) for _, v in view.node(meter_map, "dict")[2]]
    for binding in bindings:
        verify_calibration(binding, event, earlier, lambda key: json.loads(view.blob(key)))
    feedback = {}
    for (definition, qualification), _ in view.digest_pairs(plan["knowledge"][16]):
        feedback.setdefault(definition, []).append(qualification)
    env = dict(event=event, frame=frame, groups=groups, earlier=earlier, previous=previous,
               after=after, post_groups=components(after), continuous=receipt_boundary(event, prior, response) == "continuous",
               meters=sorted(map(digest, bindings)), frames=response["frame"], evidence=check.get("evidence"),
               prediction=json.loads(prediction)["predicted_values"], singleton=decision.get("source_capability_version") == 1,
               feedback=feedback)
    for proof in plan["planned"]:
        summary["groups"].append(replay_group(view, plan, proof, env, chosen[proof[0]["version"]], verdicts))
    return summary


def audit_count_history(history, decision):
    """Independently reconstruct the bounded model from earlier sealed decisions."""
    from tddesc_tools.generation_diagnosis import count_recovery_version, decision_demand

    totals = decision_demand(decision)["counts"]
    additions = defaultdict(list)
    expired = set()
    mixed = count_recovery_version(decision) == 2
    stages = [decision["scalar_work"]]
    if decision.get("scalar_supplement"):
        stages.append(decision["scalar_supplement"]["work"])
    for stage_index, stage in enumerate(stages):
        for vote in stage["competition"]:
            for group in vote["attempts"]:
                row = group["demand"]
                if row is None or row["physical"] is None:
                    continue
                plan = row["physical"]
                if plan["reason"] == "withdrawn":
                    continue
                shape = (vote["action"][0], row["forms"], row["guards"], row["separated"],
                         group["active"] // row["guards"], plan["direct_reads"])
                prior = history.get(shape, [])
                # An old sealed history contains only all-or-none outcomes.
                # New plans retain the distinct-reader counts for mixed
                # prefixes, never weighting one prefix by its reader count.
                require(all(mixed == (len(v) == 3) for v in prior),
                        "Count recovery protocol changed within a history")
                require((plan["samples"], plan["complete"]) == (len(prior), sum(v[0] for v in prior)),
                        "Recovery model used the wrong prefix or counted duplicate same-step candidates")
                if mixed:
                    fractions = [dict(sample=i, restored=v[2][0], readers=v[2][1])
                                 for i, v in enumerate(prior, 1) if v[2] is not None]
                    require(plan.get("recovery_mix", []) == fractions,
                            "Count recovery fraction disagrees with the sealed readers")
                require((plan["reason"] == "selected") == bool(stage_index),
                        "Unproved mandatory supplement")
                if stage_index:
                    continue
                if plan["reason"] == "prior_full":
                    expired.add(shape)
                    continue
                if len(prior) >= 2:
                    warm = sorted(v[1] for v in prior[1:])
                    require(plan["expected_ns"] == warm[(len(warm)-1)//2],
                            "Elapsed-time estimate used unobserved or mismatched costs")
                work = row["partition"]
                elapsed = row["generation_ns"] + work["restore_ns"] + work["definition_ns"]
                reader = (tuple(vote["action"]), group["version"], row["channel"])
                additions[shape].append((work["restored"] == work["postponed"], elapsed, reader))
    for shape in expired:
        history.pop(shape)
    for shape, observed in sorted(additions.items()):
        if shape not in history and len(history) >= 256:
            del history[next(iter(history))]
        window = history.setdefault(shape, [])
        sample = (all(v[0] for v in observed), sum(v[1] for v in observed) // len(observed))
        if mixed:
            ratio = None
            if not sample[0] and any(v[0] for v in observed):
                restored = {reader for full, _, reader in observed if full}
                ratio = (len(restored), len({v[2] for v in observed}))
            sample += (ratio,)
        window.append(sample)
        del window[:-8]
    return {k:v for k,v in totals.items() if k.startswith(("physical_", "estimated_", "observed_identities",
                                                          "observed_ns", "planning_", "identity_", "fixed_identity_", "time_absolute_"))}


def audit(public, *, after=0, through=None):
    """Ranges use ordinary action numbers. Unsettled receipts never count as success."""
    from scripts.v21_count_settlement import verify_count_settlement

    public = Path(public)
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    require(session.get("meter_activation_version") == 3 and session.get("count_branch_demand_version") == 1,
            "Not a count-demand session")
    head = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
    closed = committed_action_verdicts(public, head)
    earlier = {}
    history = {}
    settlement_state = {}
    settle = session.get("unified_cognition_version") == 1 and session.get("count_plan_version") == 1
    resumes = {p.stem for p in (public / "learning/online-resumes").glob("*.json")}
    steps = []
    ordinal = 0
    for path in ordered_event_paths(public):
        event = json.loads(read_public_file(public, Path("events") / path.name)[0])
        require(path.stem == event["event_id"] and path.stem not in earlier, "Wrong event identity")
        if event["action"]["id"]:
            ordinal += 1
            if event["command_ref"] in resumes:
                history.clear()
                settlement_state.clear()
            if ordinal <= after and session.get("count_plan_version"):
                raw = read_public_file(public, Path("decisions") / (event["command_ref"] + ".json"))[0]
                require(path.stem in closed and sha256(raw).hexdigest() == event["dispatch"]["decision_sha256"],
                        "Missing prefix for physical forecast")
                decision = expand_ranking_attempts(json.loads(raw))
                audit_count_history(history, decision)
                if settle:
                    verify_count_settlement(settlement_state, decision)
            if ordinal > after:
                if ordinal > (through or ordinal) or path.stem not in closed:
                    break
                seal = inspect_ledger_work(public, event, closed[path.stem], committed=True)
                def blob(key):
                    return public_blob(public, key)

                epoch = json.loads(blob(seal["dispatch"]))
                raw = read_public_file(public, Path("decisions") / (event["command_ref"] + ".json"))[0]
                previous = earlier[event["before_ref"]]
                require(epoch["sequence"] < event["sequence"] and sha256(raw).hexdigest() == seal["decision_sha256"]
                        and epoch["response"] == event["dispatch"]["before_response"] == previous["response_blob"],
                        "Unsealed or mismatched original dispatch")
                view = DispatchGraph(epoch["graph"], blob, indexed=True)
                forecasts = view.forecasts(event, seal["decision_sha256"])
                prior = json.loads(blob(previous["response_blob"]))
                decision = expand_ranking_attempts(json.loads(raw))
                row = audit_dispatch(view, event, decision, forecasts, prior["frame"][-1], public=public,
                                     earlier=earlier, previous=previous["action"]["id"], prior=prior, session=session)
                if session.get("count_plan_version"):
                    row["physical"] = audit_count_history(history, decision)
                if settle:
                    row["settlement"] = verify_count_settlement(settlement_state, decision, frame=prior["frame"][-1])
                steps.append(dict(step=ordinal, dispatch=seal["dispatch"], **row))
        earlier[path.stem] = event
    require(after >= 0 and (through is None or through > after and len(steps) == through - after),
            "Requested actions are not all settled")
    require(steps, "No new settled count-demand opportunities")
    totals = Counter(actions=len(steps), ports=sum(s["ports"] for s in steps))
    receipts = Counter()
    for step in steps:
        for row in step["groups"]:
            totals.update({k: row[k] for k in ("guards", "forms", "avoided", "live")})
            receipts.update(row["receipts"])
            if gap := row.get("local_gap"):
                totals.update(local_unresolved=gap["affected"], local_raw_disagreements=gap["raw_disagreements"],
                              local_groups=1, local_opposite_groups=int(gap["raw_disagreements"] > 0))
        if any("local_gap" in r for r in step["groups"]):
            totals["local_gap_actions"] += 1
    return dict(head=head, steps=steps, totals=dict(totals), receipts=dict(receipts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--after", type=int, default=0)
    parser.add_argument("--through", type=int)
    args = parser.parse_args()
    print(json.dumps(audit(args.public, after=args.after, through=args.through), separators=(",", ":")))
