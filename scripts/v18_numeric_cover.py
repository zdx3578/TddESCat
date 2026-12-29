"""Replay the observed scalar training rows behind a frozen guard.

Insertion order belongs to the learner. Check every reported row against its
own receipt and the full conflict matrix within that order. An empty envelope
does not certify that no other training rows or possible guards exist.
"""
from collections import defaultdict
from functools import lru_cache

from tests.bench import measurement_audit as meter
from tests.bench.v14_numeric_process import (
    ComponentIndex, RoleTemplateDigests, checked_quantity_calibration, components, digest, integer_program,
    matching_components, read_state, scoped_read,
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def required_singletons(expressions):
    """Restrict only terms whose entire requested nonempty guard set consists of single literals."""
    requested = {}
    for expr in expressions:
        guard = expr["guard"]
        if not guard:
            continue
        key = expr["code"], tuple(expr["ports"])
        if len(guard) != 1:
            requested[key] = None
        elif (names := requested.setdefault(key, {})) is not None:
            literal, = guard
            require(isinstance(literal, (list, tuple)) and len(literal) == 2 and type(literal[0]) is str,
                    "Malformed scalar guard literal")
            names.setdefault(literal[0], set()).add(digest(literal[1]))
    return requested


def numeric_guard_distinctions(anchor, negatives, *, singletons=None):
    """Use only names readable at the positive anchor and at every negative."""
    from scripts.v14_public_validation import minimal_distinction_cover

    if not negatives:
        return
    rows = [r["state"]["features"] for r in negatives]
    if singletons is not None:
        # A single selected column must separate every negative by itself.
        # Its value still comes solely from the positive training anchor.
        cases = [[[k, anchor[k]]] for k in sorted(singletons) if k in anchor
                 and all(k in r and r[k] != anchor[k] for r in rows)]
        path = "singleton"
    else:
        atoms = [[k, v] for k, v in sorted(anchor.items())
                 if all(k in r for r in rows) and any(r[k] != v for r in rows)]
        singles = [[atom] for atom in atoms if all(r[atom[0]] != atom[1] for r in rows)]
        cases = singles or [atoms]
        path = "singleton" if singles else "joint_cover"
    for literals in cases:
        clauses = [[i for i, (k, v) in enumerate(literals, 1) if r[k] != v] for r in rows]
        sources = [r["event"] for r in negatives]
        cover = minimal_distinction_cover(clauses, sources)
        if cover["status"] == "covered":
            yield dict(literals=literals, negatives=sources, cover=cover, path=path)


def term_proofs(rows, code, ports, *, singletons=None):
    """Training compares raw integers. Only dispatch clips the output to capacity."""
    require(isinstance(code, str) and code.isascii() and code.isdecimal() and str(int(code)) == code and
            isinstance(ports, list) and all(isinstance(p, str) for p in ports) and (not ports or ports[-1]),
            "Invalid scalar cover term")
    positives, negatives = [], []
    for row in rows:
        if row["before"] is None or row["after"] is None:
            return {}
        names = iter(ports)
        value = integer_program(int(code), names, row["before"], row["state"]["slots"])
        require(next(names, None) is None, "Scalar guard program has unused input ports")
        if value is None:
            return {}
        (positives if value == row["after"] else negatives).append(row)
    proofs = {}
    pending = None if singletons is None else {k: set(values) for k, values in singletons.items()}
    for anchor in positives:
        features = anchor["state"]["features"]
        selected = None
        if pending is not None:
            if not pending:
                break
            selected = []
            for name in pending.keys() & features.keys():
                value = digest(features[name])
                if value in pending[name]:
                    # The same literal always sees the same negative rows.
                    # Compare it once at the earliest matching positive.
                    selected.append(name)
                    pending[name].remove(value)
                    if not pending[name]:
                        del pending[name]
        for proof in numeric_guard_distinctions(features, negatives, singletons=selected):
            guard = [proof["literals"][i - 1] for i in proof["cover"]["selected"]]
            expression = dict(code=code, ports=ports, guard=guard)
            proofs.setdefault(digest(expression), dict(expression=expression, anchor=anchor["event"], **proof))
    return proofs


def checked_expressions(rows, proofs):
    """Recover the earliest anchor independently for each published expression."""
    proofs = tuple(proofs)
    needed = required_singletons(p["expression"] for p in proofs)
    generated = {}
    last = None
    for proof in proofs:
        expr = proof["expression"]
        code, ports = expr["code"], expr["ports"]
        order = len(code), code, ports, expr["guard"]
        require(last is None or last < order, "Repeated or unordered scalar guard proof")
        last = order
        term = code, tuple(ports)
        if term not in generated:
            generated[term] = term_proofs(rows, code, ports, singletons=needed.get(term))
        expected = generated[term].get(digest(expr))
        require(expected is not None and digest(expected) == digest(proof),
                "Scalar guard differs from the original conflicts, minimal columns or private witnesses")


def meter_key(binding):
    face = binding["face"]
    box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
    return meter.identity(box, face["fill"], face["rim"], face["source"], binding["blank"], binding["from_end"])


def trial_meters(evidence):
    bindings = {meter_key(b): b for b in evidence["live_meters"]}
    for effect in evidence["effects"]:
        context = effect["context"]
        if effect["family"] == "count":
            for b in context.get("domain", {}).get("exclusions", ()):
                bindings[meter_key(b)] = b
        elif effect["family"] == "measurement":
            require(meter_key(context["binding"]) == context["instance"], "Rebound historical meter")
            bindings[context["instance"]] = context["binding"]
    return bindings


def source_bindings(scope):
    source = scope["source"]
    return [source["binding"]] if scope["family"] == "measurement" else source["exclusions"]


def meter_reads(bindings):
    return {ref for b in bindings for ref in (b["face"]["source"], b["calibrated_at"])}


def confirm_meters(scope, evidence, row, packet, prior, event, receipt, checked):
    published = {meter_key(b): b for b in row["meters"]}
    actual = trial_meters(evidence)
    require(len(published) == len(row["meters"]) and digest(published) == digest(actual),
            "Training state omitted, duplicated or substituted a meter")
    if scope["family"] == "measurement":
        instance = scope["instance"]
        require(actual.get(instance) == scope["source"]["binding"] and instance not in evidence["uncertain_meters"],
                "Scalar cover used an unread or different measurement instance")
        changes = [e["context"] for e in evidence["effects"]
                   if e["family"] == "measurement" and e["context"]["instance"] == instance]
        require((len(changes) == 1 and (changes[0]["before_value"], changes[0]["after_value"]) ==
                 (row["before"], row["after"])) or (not changes and row["before"] == row["after"]),
                "Scalar cover disagrees with the observed measurement transition")
    # Include incidental displays used in the feature vocabulary, even for
    # measurements whose own calibration covers only one binding.
    all_bindings = [*source_bindings(scope), *actual.values()]
    calibration = dict(family="count", source=dict(exclusions=[]), meters=all_bindings)
    checked_quantity_calibration(None, calibration, event, prior, checked, receipt=receipt)
    require(all(checked[digest(b)][0] <= packet["sequence"] for b in all_bindings),
            "A later calibration reinterpreted an earlier training row")
    return meter_reads(all_bindings)


def checked_state(scope, frame, groups, action, previous, *, role_digests=None):
    require(scope["component_palette"] == list(range(16)), "Scalar training changed its component vocabulary")
    x, state = read_state(scope, frame, groups, action, previous, role_digests=role_digests)
    require(type(x) is int and type(scope["before"]) is int and digest(state) == digest(scope["state"]),
            "Scalar training used a missing observation or changed a feature type")
    return x, state


def source_evidence_reader(check_at, *, maxsize=None):
    """Only retain the evidence field from each fully checked receipt in this audit."""
    @lru_cache(maxsize=maxsize)
    def evidence_at(ref):
        return check_at(ref)["evidence"]

    return evidence_at


def checked_rows(rows, scope, event, receipt, evidence_at, groups, checked, *, role_digests=None):
    from scripts.v14_public_validation import aligned_frontier_receipt

    seen, reads = set(), set()
    for row in rows:
        ref = row["event"]
        require(set(row) == {"event", "before", "after", "reads", "state", "meters"} and ref not in seen,
                "Scalar cover repeated a row or changed its training contract")
        seen.add(ref)
        packet, after = receipt(ref)
        before = packet["before_ref"]
        parent, prior = receipt(before)
        evidence = evidence_at(ref)
        require(packet["event_id"] == evidence["event_ref"] == ref and
                before == parent["event_id"] == evidence["before_ref"] and packet["completion"] == "confirmed" and
                parent["sequence"] < packet["sequence"] < event["sequence"] and
                packet["action"] == evidence["action"] and packet["action"]["id"] == event["action"]["id"] and
                evidence["frames"] == [len(prior["frame"]) - 1, len(after["frame"]) - 1] and
                aligned_frontier_receipt(packet, prior, after) and
                not {"levels_completed", "object_boundary"}.intersection(evidence["public_delta"]),
                "Scalar cover needs a continuous earlier intervention with matching evidence")
        calibration = confirm_meters(scope, evidence, row, packet, prior, event, receipt, checked)
        actual = set(row["reads"])
        extra = actual - {ref, before} - meter_reads(source_bindings(scope))
        require(len(actual) == len(row["reads"]) and {ref, before} <= actual and len(extra) <= 1,
                "Scalar cover changed its row dependencies")
        # A refined count domain may carry the original producer's event.
        for source in extra:
            origin = receipt(source)[0]
            require(scope["family"] == "count" and origin["sequence"] < packet["sequence"] and
                    origin["action"]["id"] == packet["action"]["id"], "Unrelated scalar training dependency")
        at = dict(scope, state=row["state"], before=row["before"], meters=row["meters"])
        checked_state(at, prior["frame"][-1], groups(before), packet["action"], parent["action"]["id"],
                      role_digests=role_digests)
        y, _ = scoped_read(at, after["frame"][-1], groups(ref))
        require(type(row["after"]) is int and y == row["after"], "Scalar cover changed the final observed value")
        reads.update(actual | calibration)
    return reads


def role_supported(effect, template, groups):
    """The component must belong to the cited port and be whole in the raw frame."""
    context = effect["context"]
    members = matching_components(template, groups)
    if not members:
        return False
    if effect["family"] == "measurement":
        box = context["binding"]["face"]["box"]
        window = meter.rectangle(tuple(box[k] for k in ("x", "y", "width", "height")))
        return any(cells <= window for cells in members)
    supports = context["before_members"] if effect["family"] == "count" else [effect["before"]]
    originals = {frozenset(map(tuple, support)) for support in supports}
    color = template[0][2]
    return any(frozenset((x, y, color) for x, y in cells) in originals for cells in members)


def checked_role_reads(role, event, receipt, evidence_at, groups):
    ref = role["observed_at"]
    origin = receipt(ref)[0]
    evidence = evidence_at(ref)
    reads = role["reads"]
    template = tuple(map(tuple, role["template"]))
    require(type(role["port"]) is int and 0 < role["port"] <= len(evidence["effects"]) and
            evidence["event_ref"] == ref and evidence["before_ref"] == origin["before_ref"] and
            reads == sorted(set(reads)) and
            {ref, origin["before_ref"]} <= set(reads) and
            all(receipt(source)[0]["sequence"] < event["sequence"] for source in reads) and
            role_supported(evidence["effects"][role["port"] - 1], template, groups(origin["before_ref"])),
            "Scalar guard role lacks an original whole-component support")
    return reads


def singleton_guard_columns(expr, literals, language):
    if len(literals) != 1 or literals != expr["guard"]:
        return False
    raw = set(language) | {f"component-count/color/{i}" for i in range(16)}
    features = {"value", "command", "previous-public-action", "role-members", "selected-member"}
    return literals[0][0] in raw | features and set(expr["ports"]) <= raw | {""}


def direct_singleton_source(dispatch, key, scope, proof):
    return (key in getattr(dispatch, "direct_source_scopes", ()) and scope["family"] == "count"
            and scope["source"]["include_displays"] and not scope["source"]["exclusions"]
            and proof["path"] == "singleton"
            and singleton_guard_columns(proof["expression"], proof["literals"], scope["language"]))


def checked_consumers(queries, proof, scope, operand, state, event, frozen, reads, *, singleton=None):
    expression = proof["expression"]
    features = state["features"]
    atoms = [features[name] == value if name in features else None for name, value in expression["guard"]]
    require(False not in atoms, "Frozen numerical guard is false at dispatch")
    value = integer_program(int(expression["code"]), iter(expression["ports"]), scope["before"], state["slots"])
    if value is not None and (value < 0 or scope["capacity"] is not None and value > scope["capacity"]):
        value = None
    language = scope["language"]
    parents = {language[name]["parent"] for name in [*expression["ports"], *(k for k, _ in expression["guard"])]
               if name in language}
    refs, definitions = [], []
    for q in queries:
        ref = digest(dict(definition_version=q["definition_version"],
                          obligation=dict(definition=q["definition"], port=q["port"]), binding=operand,
                          before_ref=event["before_ref"], action=event["action"], context=q["context"],
                          window="final", phase=-1))
        require(q["query_ref"] == ref and q["before_ref"] == event["before_ref"] and
                q["operand"] == operand and q["action"] == event["action"] and
                q["window"] == "final" and q["phase"] == -1 and q["expression"] == expression and
                q["channel"] == scope["family"] + "-" + scope["instance"] and
                q["numeric_scope"] == digest([q["definition_version"], q["port"], q["channel"]]),
                "Scalar guard consumer changed its command, operand or port")
        claim = frozen.get("claim-" + ref)
        require(claim and all(claim[k] == q[k] for k in (
            "holds", "value", "channel", "guard", "semantics", "context", "definition_version",
            "semantic_digest", "qualification", "port", "before_ref", "window", "phase",
            "numeric_scope", "expression", "definition_reads")), "Scalar guard is absent from the frozen claim")
        needed = singleton if singleton is not None and not q["relation_reads"] else reads
        require(digest(q["value"]) == digest(value) and parents <= set(q["definition_reads"]) and
                needed <= set(q["reads"]), "Scalar guard changed its value or omitted a source")
        if None in atoms:
            require(q["guard"] != "proven" and q["holds"] is not True,
                    "Unknown scalar condition was treated as proven")
        if value is None:
            require(q["holds"] is None, "Unknown scalar output was assigned a truth value")
        refs.append(ref)
        definitions.append(q["definition"])
    require(refs and len(refs) == len(set(refs)), "Scalar guard lacks unique original consumers")
    return dict(question=refs[0], queries=refs, method=definitions[0], definitions=list(dict.fromkeys(definitions)))


def _component_reader(receipt):
    """Preserve receipt access while reusing the exact four-connected partition of equal frames."""
    @lru_cache(maxsize=64)
    def partition(frame):
        return tuple(components(frame))

    @lru_cache(maxsize=16)
    def groups(ref):
        frame = receipt(ref)[1]["frame"][-1]
        # Preserve row lengths, order and pixel types. Malformed or legacy
        # data takes the original path, so True and 1 cannot collide.
        if type(frame) is list and all(type(row) is list and all(type(n) is int for n in row) for row in frame):
            # Shape indices consume a mutable pending table. Only the
            # immutable cells can be shared across two different events.
            return ComponentIndex(partition(tuple(map(tuple, frame))))
        return ComponentIndex(components(frame))

    return groups


def checked_numeric_covers(decision, prediction, event, receipt, check_at, *, version=0, dispatch=None,
                           numeric_history=0, evidence_at=None):
    """Return one row per proved expression and all the declarations using it."""
    from scripts.v14_public_validation import quantity_operand
    from scripts.v21_numeric_history import check_numeric_history, history_version, numeric_predecessor, reads_predecessor

    require(type(numeric_history) is int and numeric_history in (0, 1) and (not numeric_history or version),
            "Unsupported numeric history audit")
    require(type(version) is int and version in (0, 1), "Unsupported numerical guard cover protocol")
    frozen = prediction["predicted_values"]
    scopes = {k.removeprefix("numeric-scope-"): v for k, v in frozen.items() if k.startswith("numeric-scope-")}
    if not version:
        require(all("guard_covers" not in value for value in scopes.values()), "Unversioned scalar guard proof")
        return []
    claims = defaultdict(list)
    for q in decision.get("effect_declarations") or ():
        if q.get("numeric_scope"):
            claims[q["numeric_scope"]].append(q)
    require(scopes.keys() == claims.keys(), "Frozen numerical scopes differ from the declared ports")

    groups = _component_reader(receipt)
    role_digests = RoleTemplateDigests()

    results, calibrated, roles = [], {}, {}
    for key, scope in scopes.items():
        requires_guard = "state" in scope
        require(history_version(scope) == (numeric_history if requires_guard else 0),
                "Numeric port changed its session history protocol")
        require(all((set(q["expression"]) == {"code", "ports", "guard"}) == requires_guard for q in claims[key])
                and ("guard_covers" in scope) == requires_guard,
                "Only an ordinary scalar port must carry a numerical guard envelope")
        if not requires_guard:
            if numeric_history and any(reads_predecessor(q["expression"]) for q in claims[key]):
                require(numeric_predecessor(event, receipt) is not None,
                        "Typed quantity read an unavailable command")
            continue
        record = scope["guard_covers"]
        require(isinstance(record, dict) and set(record) == {"version", "rows", "proofs"} and
                type(record["version"]) is int and record["version"] == 1 and
                isinstance(record["rows"], list) and isinstance(record["proofs"], list) and
                bool(record["rows"]) == bool(record["proofs"]), "Incomplete numerical guard envelope")

    # Resolve the actual readers before considering an empty envelope. A
    # scalar scope may have been dropped in full, along with every proof.
    require(event is None or dispatch is not None, "Missing original scalar dispatch audit")
    domains = dispatch.check(event, decision, scopes) if dispatch is not None else {}
    if evidence_at is None:
        evidence_at = source_evidence_reader(check_at)
    for key, scope in scopes.items():
        if "guard_covers" not in scope:
            continue
        record = scope["guard_covers"]
        rows, proofs = record["rows"] or domains.get(key, ()), record["proofs"]
        check_numeric_history(scope, event, receipt, rows=rows)
        if not rows:
            continue
        root = checked_rows(rows, scope, event, receipt, evidence_at, groups, calibrated, role_digests=role_digests)
        checked_expressions(rows, proofs)
        previous, prior = receipt(event["before_ref"])
        frame = prior["frame"][-1]
        before_groups = groups(event["before_ref"])
        _, state = checked_state(scope, frame, before_groups, event["action"], previous["action"]["id"],
                                 role_digests=role_digests)
        operand, _ = quantity_operand(scope, frame, before_groups)
        checked_quantity_calibration(None, scope, event, prior, calibrated, receipt=receipt)
        consumers = defaultdict(list)
        for q in claims[key]:
            consumers[digest(q["expression"])].append(q)
        for proof in proofs:
            expr = proof["expression"]
            reads = root.copy()
            singleton = None
            if decision.get("source_capability_version") == 1 and direct_singleton_source(dispatch, key, scope, proof):
                singleton = {ref for row in rows for ref in row["reads"]}
            for name in [*expr["ports"], *(k for k, _ in proof["literals"])]:
                role = scope["language"].get(name)
                if role is not None:
                    identity = digest(role)
                    if identity not in roles:
                        roles[identity] = checked_role_reads(role, event, receipt, evidence_at, groups)
                    reads.update(roles[identity])
                    if singleton is not None:
                        singleton.update(roles[identity])
            require(reads <= set(prediction["event_reads"]), "Frozen scalar prediction omitted a guard dependency")
            uses = checked_consumers(consumers[digest(expr)], proof, scope, operand, state, event, frozen, reads,
                                     singleton=singleton)
            results.append(dict(event=event["event_id"], scope=key, reads=sorted(reads),
                                training=[r["event"] for r in rows], **proof, **uses))
    return results
