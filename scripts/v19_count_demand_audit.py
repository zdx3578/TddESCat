"""Replay selected outer count guards from the original dispatch, never from later fits.

One structural pass over the chosen frozen forecasts catches hidden omissions.
Only groups that really deferred branches need a numerical proof, feedback
lookup and receipt comparison. No event, grant or verdict is produced for
an unasked question.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v14_public_prefix import (
    committed_action_verdicts, effect_declaration_rows, expand_effect_verdicts,
    inspect_ledger_work, public_blob, read_public_file, receipt_boundary,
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


def selected_attempts(decision):
    votes = list(decision["scalar_work"]["competition"])
    if decision.get("scalar_supplement"):
        votes.extend(decision["scalar_supplement"]["work"]["competition"])
    chosen = [v for v in votes if tuple(v["action"]) == action_key(decision["action"])]
    require(len(chosen) == 1, "Missing or duplicated selected action")
    checked_attempts(chosen[0])
    items = chosen[0]["attempts"]
    require(all("demand" in a for a in items), "Missing count inventory")
    return {a["version"]: a for a in items if a["active"]}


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
        require(port == 1, "Deferred guard reads a different port")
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


def dispatch_plan(view, forecasts, decision):
    """Compare the selected inventory to live mechanisms, even if demand was erased."""
    attempts = selected_attempts(decision)
    run = view.named(view.named(view.root)["run"])
    item = view.named(view.named(run["ticket"])["item"])
    state = view.named(run["state"])
    knowledge = view.struct(state["knowledge"], "OnlineKnowledge", 25)
    models = {}
    for ref in view.vector(knowledge[1]) + list(view.mapping(knowledge[2]).values()):
        model = view.struct(ref, "ActiveMechanism", 5)
        models.setdefault(model[0][1], model)
    planned = []
    channels = Counter()
    n = 0
    for forecast in forecasts:
        group = view.named(forecast)
        first = next(view.receipt_claims(group["claims"]))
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
        channels[channel] += 1
        require(row and row["channel"] == first["channel"] == channel,
                "Missing or reassigned count demand")
        model = models.get(choice["model"][1])
        require(model, "No active mechanism for dispatched count")
        guard = view.struct(model[1], "GuardSearch", 9)
        alternatives = guard_sets(view, guard)
        forms = len(view.vector(part["images"])) if part.get("images") is not None else 1
        require(row["forms"] == forms and row["guards"] == len(alternatives),
                "Count ledger omitted a branch or a formula")
        # A relation can split into several rows. An absolute component
        # colour guard always has exactly one answer.
        if len(alternatives) > 1 and not alternatives[0] and all(
                len(b) == 1 and view.type_name(view.node(b[0], "struct")[1]) == "ComponentColor"
                for b in alternatives[1:]):
            branches = [[]] + [[component_atom(view, b[0])] for b in alternatives[1:]]
            _, tag, fields = view.node(group["claims"], "struct")
            templates = view.vector(fields[0])
            present = {view.named(t)["predicate"] for t in templates}
            length = len(templates) if view.type_name(tag) == "FrozenReceiptClaims" else len(view.vector(fields[1]))
            require(length == ledger["active"], "Count inventory lost a retained claim")
            check_schedule(ledger, branches, forms, present)
        n += 1
        if row["deferred"]:
            require(rule[1] == decision["action"]["id"] and guard[5] is True and effect[10] is None
                    and part.get("joint_prediction") is None and part.get("images") is not None,
                    "Ineligible model for outer guard deferral")
            planned.append((ledger, group, choice, rule, effect, part, guard, alternatives))
    require(not attempts, "Missing live forecast")
    require(all(channels[p[0]["demand"]["channel"]] == 1 for p in planned), "Competing target lost a prediction")
    return dict(ports=n, planned=planned, item=item, state=state, knowledge=knowledge)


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


def verify_receipt(q, verdict, event, raw, continuous):
    require(verdict["query_ref"] == q["query_ref"] and verdict["event"] == event["event_id"]
            and all(verdict[k] == q[k] for k in ("definition", "definition_version", "qualification",
                                                "semantic_digest", "channel", "context")),
            "Forecast lost its individual receipt")
    if continuous and raw is not None:
        require(verdict["observable"] is True and verdict["raw_value"] == raw
                and verdict["raw_effect"] is (raw == 0)
                and verdict["agreement"] == ("supported" if raw == 0 else "refuted"),
                "A retained count prediction lost a possible counterexample")
    else:
        require(not verdict["observable"] and verdict["agreement"] not in ("supported", "refuted"),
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
        results[verify_receipt(q, verdicts[q["query_ref"]], event, actual, environment["continuous"])] += 1
    require(next(frozen, None) is None, "Missing retained count identity")
    ticket = claims[0]
    require(all((q["semantic_digest"], q["context"]) == (ticket["semantic_digest"], ticket["context"])
                for q in claims), "Count proof changed scope")
    # A new condition cannot suppress an old refutation. Check the actual
    # keys, independently of the solver's transient digest index.
    check_feedback(rule[0], row["channel"], branches, images, ticket, cell, environment["feedback"])
    return dict(channel=row["channel"], meter=meter, guards=len(branches)-1, forms=len(images),
                avoided=(len(branches)-1)*len(images)*2, live=len(claims), receipts=dict(results))


def audit_dispatch(view, event, decision, forecasts, frame, *, public, earlier, previous, prior):
    """Audit one selected action, loading claim storage only for actual omissions."""
    require(type(decision.get("count_branch_demand_version")) is int and decision["count_branch_demand_version"] == 1
            and event["action"] == decision["action"], "Missing or incompatible count-demand version")
    plan = dispatch_plan(view, forecasts, decision)
    summary = dict(event=event["event_id"], ports=plan["ports"], groups=[])
    if not plan["planned"]:
        return summary
    filename = event["command_ref"] + ".json"
    prediction = read_public_file(public, Path("predictions") / filename)[0]
    require(sha256(prediction).hexdigest() == event["dispatch"]["prediction_sha256"], "Unsealed count prediction")
    check = json.loads(read_public_file(public, Path("checks") / filename)[0])
    declarations = list(effect_declaration_rows(public, decision))
    check = expand_effect_verdicts(check, declarations, event["dispatch"]["decision_sha256"])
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
    env = dict(event=event, frame=frame, groups=components(frame), earlier=earlier, previous=previous,
               after=after, post_groups=components(after), continuous=receipt_boundary(event, prior, response) == "continuous",
               meters=sorted(map(digest, bindings)),
               prediction=json.loads(prediction)["predicted_values"], singleton=decision.get("source_capability_version") == 1,
               feedback=feedback)
    for proof in plan["planned"]:
        summary["groups"].append(replay_group(view, plan, proof, env, chosen[proof[0]["version"]], verdicts))
    return summary


def audit(public, *, after=0, through=None):
    """Ranges use ordinary action numbers. Unsettled receipts never count as success."""
    public = Path(public)
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    require(session.get("meter_activation_version") == 3 and session.get("count_branch_demand_version") == 1,
            "Not a count-demand session")
    head = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
    closed = committed_action_verdicts(public, head)
    earlier = {}
    steps = []
    ordinal = 0
    for path in sorted((public / "events").glob("*.json")):
        event = json.loads(read_public_file(public, Path("events") / path.name)[0])
        require(path.stem == event["event_id"] and path.stem not in earlier, "Wrong event identity")
        if event["action"]["id"]:
            ordinal += 1
            if ordinal > after:
                if ordinal > (through or ordinal) or path.stem not in closed:
                    break
                seal = inspect_ledger_work(public, event, closed[path.stem], committed=True)
                blob = lambda key: public_blob(public, key)
                epoch = json.loads(blob(seal["dispatch"]))
                raw = read_public_file(public, Path("decisions") / (event["command_ref"] + ".json"))[0]
                previous = earlier[event["before_ref"]]
                require(epoch["sequence"] < event["sequence"] and sha256(raw).hexdigest() == seal["decision_sha256"]
                        and epoch["response"] == event["dispatch"]["before_response"] == previous["response_blob"],
                        "Unsealed or mismatched original dispatch")
                view = DispatchGraph(epoch["graph"], blob)
                forecasts = view.forecasts(event, seal["decision_sha256"])
                prior = json.loads(blob(previous["response_blob"]))
                row = audit_dispatch(view, event, json.loads(raw), forecasts, prior["frame"][-1], public=public,
                                     earlier=earlier, previous=previous["action"]["id"], prior=prior)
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
    return dict(head=head, steps=steps, totals=dict(totals), receipts=dict(receipts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--after", type=int, default=0)
    parser.add_argument("--through", type=int)
    args = parser.parse_args()
    print(json.dumps(audit(args.public, after=args.after, through=args.through), separators=(",", ":")))
