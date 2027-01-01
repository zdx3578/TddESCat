"""Independently verify finite readouts actually returned to the live learner."""
from collections import Counter
import re

# BEGIN generated from gap/ActionCognition/protocol.tsv
ACTION_PROTOCOL = 27
ACTION_OPERATIONS = ["matches", "cover", "binding", "visible", "preimage", "projection", "factor", "finite", "minima", "partitions", "incidence", "rebuild", "offsets", "inverse", "rebind", "restrict", "trial_order", "obligations", "synthesize", "interpret", "derive", "consume", "retire", "constructions", "squares", "glue", "scope_train", "scope_apply", "leaders", "service_plan", "service_order", "service_front", "deadline", "round", "duties", "comparison", "preserve_scope", "preserve", "tied_probes", "transfer", "gain_program", "modify_generator", "authority", "gain_select", "reader_policy", "information_orders", "role_review", "history_paths", "history_feedback", "projection_review", "role_witnesses", "revision_roots", "revision_trial", "concepts", "rational_rank", "joint_search", "join_support", "integer_expressions", "wire_schedule", "producer_nodes", "window_order", "window_demand", "unclaimed", "observation_agenda", "anti_unify", "order_bounds", "order_covers", "measure_intervals", "occupied_gap", "numeric_roles", "role_pushout", "window_review", "construction_slice", "fit_role", "public_domain", "finite_terms", "search_inventory", "member_quotients", "predicate_regions"]
ACTION_SHAPES = ((1, 0, 0, 2), (1, 0, 0, 8), (1, 0, 1, 0), (1, 64, 0, 1), (1, 0, 0, 1), (1, 0, 1, 0), (1, 0, 1, 0), (0, 0, 1, 0), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 0, 4), (1, 0, 1, 0), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 10), (1, 0, 0, 1), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 1), (1, 0, 0, 3), (1, 0, 0, 1), (1, 2, 0, -1), (1, 0, 0, 1), (1, 0, 1, 0), (1, 0, 0, 4), (1, 0, 0, 4), (1, 0, 0, 2), (1, 0, 0, 1), (1, 0, 6, 0), (1, 0, 0, 7), (1, 0, 0, 3), (1, 0, 3, 0), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 0, 2), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 0, 1), (1, 0, 6, 0), (1, 0, 0, 2), (1, 0, 0, 3), (1, 0, 0, 1), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 2, 0), (1, 0, 0, 3), (1, 0, 0, 1), (1, 0, 0, 6), (1, 0, 0, 1), (1, 0, 1, 0), (1, 0, 0, 3), (1, 0, 1, 0), (1, 0, 0, 6), (1, 0, 0, 1), (1, 0, 0, 9), (1, 0, 0, 5), (1, 0, 0, 2), (1, 0, 0, 2), (1, 0, 1, 1), (1, 0, 0, 10), (1, 0, 0, 2), (1, 0, 1, 0), (1, 0, 0, 3), (1, 1, 0, 8), (1, 0, 0, 2), (1, 0, 0, 2), (1, 7, 0, 7), (1, 0, 0, 6), (1, 1, 0, -1), (1, 0, 0, 3), (1, 0, 0, 1))
ACTION_AUTHORITY_WIDTHS = (11, 14, 7, 8, 11, 10, 7, 4, 5, 3, 2, 9, 13, 9, 3, 9, 3, 17, 6, 8, 9, 14, 7, 3, 10, 11, 13, 6, 4, 3, 5)
# END generated protocol


def require(test, message):
    if not test:
        raise ValueError(message)


def integer(x):
    return type(x) is int


def positive(x):
    return integer(x) and x > 0


def ordered_rows(rows, arity):
    require(isinstance(rows, list) and rows and all(isinstance(row, list) and len(row) == arity
            and all(map(integer, row)) for row in rows) and all(a < b for a, b in zip(rows, rows[1:])),
            "Noncanonical native action input")
    return tuple(map(tuple, rows))


def minimal(rows):
    # Exhaustive subset order, forward incidence index and no GAP masks.
    for i, mask in enumerate(sorted(range(128), key=lambda v: (v.bit_count(), v)), 1):
        classes = {}
        keep = [k for k in range(7) if mask & (1 << k)]
        for row in rows:
            key = tuple(row[k] for k in keep)
            sign = row[7]
            prev = classes.setdefault(key, row)
            if prev != row and (sign == 3 or prev[7] != sign):
                break
        else:
            return mask, len(classes), i
    raise ValueError("Inconsistent finite row indices")


def verify_bindings(proof, counts):
    diagrams = proof.get("bindings", [])
    require(isinstance(diagrams, list), "Missing native bindings")
    catalogs = set()
    for diagram in diagrams:
        require(isinstance(diagram, dict) and set(diagram) == {
            "move", "left", "right", "edges", "agreement", "classes", "uses"
        } and positive(diagram["uses"]) and positive(diagram["edges"]), "Malformed native binding")
        require(isinstance(diagram["move"], list), "Missing native map")
        n = len(diagram["move"])
        for key in ("move", "left", "right", "agreement", "classes"):
            v = diagram[key]
            require(isinstance(v, list) and len(v) == n > 0 and all(map(positive, v)),
                    "Incomplete native member projection")
        move, left, right = sig = tuple(tuple(diagram[k]) for k in ("move", "left", "right"))
        require(sig not in catalogs, "Duplicate native binding")
        catalogs.add(sig)
        whole = list(range(1, n+1))
        require(sorted(move) == whole and diagram["agreement"] == whole
                and all(left[i] == right[j-1] for i, j in enumerate(move)), "Partial binding agreement")
        # Under full agreement the transported right projection identifies
        # exactly the members with equal input signatures.
        sizes = Counter(left)
        labels = set(range(1, len(sizes)+1))
        require(set(left) == labels == set(diagram["classes"])
                and len(set(zip(left, diagram["classes"], strict=True))) == len(labels),
                "Wrong quotient of the translated pullback")
        require(diagram["edges"] == sum(v*v for v in sizes.values()), "Wrong binding pullback size")
        counts.update(cap_bindings=diagram["uses"], cap_distinct_bindings=1,
                      cap_binding_pairs=diagram["edges"], cap_binding_slots=n)


def check_plan_diagrams(ticket, native):
    control = ticket.get("control") or {}
    plan = control.get("plan") or {}
    claims = plan.get("shared_bindings", [])
    review = control.get("binding_review")
    diagrams = ticket["category"]["bindings"] if native else []
    if review or claims or diagrams:
        require(native and review, "Shared control requires native correspondence proofs")
        work = review["work"]
        require(work["queries"] == len(diagrams) == sum(d["uses"] for d in diagrams)
                and work["product"] == sum(len(d["move"])**2 for d in diagrams)
                and work["queries"] + work["cache_hits"] == review["accepted"],
                "Changed native binding workload")
        if claims:
            require(len(claims) == review["accepted"], "Incomplete binding review")
    if not claims:
        return
    catalog = {(tuple(d["move"]), tuple(d["left"]), tuple(d["right"])): d
               for d in ticket["category"]["bindings"]}
    rules = {tuple(rule["command"]): rule for rule in plan["rules"]}
    for entry in claims:
        command = tuple(entry["command"])
        require(command in rules, "Shared control lacks a rule")
        rule = rules[command]
        move = tuple(rule["move"])
        left, right = [0]*len(move), [0]*len(move)
        for label, block in enumerate(rule["blocks"], 1):
            for field, leg in (("sources", left), ("targets", right)):
                for k in block[field]:
                    require(positive(k) and k <= len(move) and not leg[k-1], "Overlapping signature")
                    leg[k-1] = label
        key = (move, tuple(left), tuple(right))
        require(key in catalog, "No native proof for the frozen map")
        diagram = catalog[key]
        require(entry["proof"] == dict(method="callback", pairs=diagram["edges"],
                                       agreement=len(move), classes=len(rule["blocks"])),
                "Binding claim not justified by the native reply")



def verify_category(proof):
    counts = Counter()
    require(isinstance(proof, dict) and integer(proof.get("version")) and proof["version"] in (1, 2),
            "Invalid native action proof")
    keys = {"version", "versions", "covers", "equalizers"}
    if proof["version"] == 2:
        keys.add("bindings")
    require(set(proof) == keys, "Invalid native action proof fields")
    verify_bindings(proof, counts)
    versions = proof["versions"]
    require(isinstance(versions, list) and len(versions) == 3 and all(
        isinstance(v, str) and re.fullmatch(r"[0-9]+([.-][0-9]+)+", v) for v in versions), "Invalid CAP versions")
    require(isinstance(proof["covers"], list) and isinstance(proof["equalizers"], list),
            "Missing finite action questions")
    seen = set()
    for p in proof["covers"]:
        require(isinstance(p, dict) and set(p) == {"rows", "mask", "unresolved", "classes", "diagrams", "uses"}
                and all(integer(p[k]) for k in ("mask", "unresolved", "classes", "diagrams", "uses"))
                and p["uses"] > 0, "Invalid action cover")
        rows = ordered_rows(p["rows"], 8)
        require(rows not in seen and all(a[:-1] != b[:-1] for a, b in zip(rows, rows[1:])),
                "Repeated native cover or polarity sample")
        seen.add(rows)
        signs = Counter(row[7] for row in rows)
        pos, neg = signs[1]+signs[3], signs[2]+signs[3]
        require(set(signs) <= {1, 2, 3} and pos and neg, "Missing cover polarity")
        mask, classes, limit = minimal(rows)
        require((p["mask"], p["unresolved"], p["classes"]) == (mask, signs[3], classes)
                and 1 <= p["diagrams"] <= limit, "Wrong native action separation")
        counts.update(cap_covers=p["uses"], cap_distinct_covers=1, cap_pairs=pos*neg*p["uses"],
                      cap_inseparable=signs[3]*p["uses"], cap_quotient_diagrams=p["diagrams"])
    seen.clear()
    for p in proof["equalizers"]:
        require(isinstance(p, dict) and set(p) == {"basis", "selected", "weights", "uses"}
                and positive(p["uses"]), "Invalid action equalizer")
        rows = ordered_rows(p["basis"], 2)
        require(rows not in seen, "Repeated native equalizer")
        seen.add(rows)
        weights, chosen = p["weights"], p["selected"]
        require(isinstance(weights, list) and len(weights) == len(rows)
                and all(integer(w) and w >= p["uses"] for w in weights), "Invalid action multiplicity")
        require(isinstance(chosen, list) and all(map(positive, chosen))
                and chosen == [i for i, (a, b) in enumerate(rows, 1) if a == b], "Wrong native agreement")
        counts.update(cap_equalizers=p["uses"], cap_distinct_equalizers=1, cap_compared=sum(weights),
                      cap_projected=len(rows), cap_agreed=sum(weights[i-1] for i in chosen))
    return counts


def verify_ticket(ticket, session, *, isolated=False):
    native = session.get("native_action_category")
    version = session.get("common_action_version", 0)
    if version < 45:
        require(native is None and (not ticket or "category" not in ticket), "Unversioned category backend")
        return Counter()
    if version >= 54:
        require(native is not None, "Missing required native CAP identity")
    if native is not None:
        fields = {"version", "program", "binary"}
        if version >= 54:
            fields.update(("settings", "versions"))
        if version >= 56:
            fields.update(("protocol", "operations"))
            protocol, operations = (22, ACTION_OPERATIONS[:75]) if version == 56 else (ACTION_PROTOCOL, ACTION_OPERATIONS)
            if version == 57 and isinstance(native, dict) and native.get("protocol") == 23 and "unified_search_version" not in session:
                protocol, operations = 23, ACTION_OPERATIONS[:76]
            if version == 57 and isinstance(native, dict) and native.get("protocol") == 25 and "unified_search_version" in session:
                # The producer's sealed protocol.tsv is checked at session
                # configuration. Legacy orders had no member operation.
                protocol, operations = 25, ACTION_OPERATIONS[:77]
            require(version in (56, 57) and isinstance(native, dict) and native.get("protocol") == protocol
                    and native.get("operations") == operations, "Invalid action kernel contract")
        require(isinstance(native, dict) and set(native) == fields and integer(native["version"])
                and native["version"] == (3 if version >= 56 else 2 if version >= 54 else 1) and all(
                    isinstance(native[k], str) and re.fullmatch("[0-9a-f]{64}", native[k])
                    for k in fields - {"version", "versions", "protocol", "operations"}), "Unsealed category program")
        if version >= 54:
            require(isinstance(native["versions"], list) and len(native["versions"]) == 3
                    and all(isinstance(v, str) and re.fullmatch(r"[0-9]+([.-][0-9]+)+", v)
                            for v in native["versions"]), "Invalid native CAP version pin")
    if ticket is None:
        require(isolated, "Missing live category commitment")
        return Counter()
    require(ticket.get("version") == version and "category" in ticket
            and (native is None) == (ticket["category"] is None), "Changed category backend")
    if native:
        require(ticket["category"]["version"] == (2 if version >= 47 else 1),
                "Wrong native binding protocol")
    counts = verify_category(ticket["category"]) if native else Counter()
    if version >= 54:
        from scripts.v21_projection import verify_continuation
        require(ticket["category"]["versions"] == native["versions"], "Native CAP runtime version drift")
        verify_continuation((ticket.get("control") or {}).get("plan") or {})
    if version >= 47:
        check_plan_diagrams(ticket, native)
    if version >= 48 and "forecast" in ticket:
        from scripts.v21_transport_audit import contract
        if type(session.get("transport_library")) is dict and session["transport_library"].get("version") == 2:
            from tests.bench.v22_transfer_audit import verify_contract
            verify_contract(session, ticket)
        else:
            require(session.get("transport_library") == contract() and "transport" in ticket
                    and (ticket["transport"] is None or ticket["transport"]["version"] == 1),
                    "unsealed transport protocol")
        if ticket["transport"] is not None:
            require(ticket["transport"]["library"] == session["transport_library"]["library"],
                    "changed transfer program")
            counts["transport_programs"] = len(ticket["transport"]["items"])
            counts["transport_added"] = len(ticket["transport"]["extra"])
    if version >= 49 and "forecast" in ticket:
        from scripts.v21_viewport_audit import verify_native
        require("registration" in ticket, "missing view protocol")
        if ticket["registration"] is not None:
            counts.update(verify_native(ticket["registration"], native is not None))
    if version >= 50 and "forecast" in ticket:
        require("holding" in ticket, "missing hold protocol")
        if ticket["holding"] is not None:
            counts["induced_holds"] += 1
    if version >= 51 and "forecast" in ticket:
        require("coverage" in ticket, "missing coverage commitment")
        if ticket["coverage"] is not None:
            counts["coverage_offers"] += 1
            counts["coverage_issued"] += int(ticket["coverage"]["issued"])
            counts["coverage_base_issued"] += int(ticket["coverage"]["issued"] and ticket["coverage"]["base"])
    return counts
