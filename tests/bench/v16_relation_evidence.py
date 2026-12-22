"""Evaluate a composed relation guard from its published body and public predecessor."""

from collections import defaultdict
from itertools import product
import operator

from scripts.check_v13_process import public_response
from tests.bench.v14_numeric_process import digest, load, term_text, unpack_term


def scene_prediction_definition(definition, ops):
    root = ops.get(definition["body"].get("operator"), {}).get("descriptor", {})
    return definition["parameter_sorts"] == ["SceneBefore"] and root.get("kind") == "ExpectedRows"


def guard_registry(packet, entry):
    ops = {op["symbol"]: op for op in packet["signature"]["operators"]}
    entries = [*packet.get("definition_library", ()), entry]
    pending = {item["stable_id"]: item["definition"] for item in entries}
    definitions = {}
    visiting = set()

    def register(ref):
        if ref in definitions:
            return definitions[ref]
        if ref in visiting:
            raise ValueError("Cyclic relation definition")
        visiting.add(ref)
        definition = pending[ref]
        names, meanings, expanded = set(), set(), set()

        def visit(node, scalar=False, expand=False):
            kind = node["kind"]
            if kind == "Param":
                return
            if kind == "Const" and scalar:
                name = term_text(node)
            elif kind == "Call":
                name = node["operator"]
            else:
                raise ValueError("Relation guard uses a nonrelational operand")
            if name in pending:
                prerequisite = register(name)
                names.add(name)
                meanings.add(prerequisite["semantic_digest"])
                if expand and name not in expanded:
                    expanded.add(name)
                    visit(prerequisite["body"], True, True)
            else:
                op = ops[name]
                desc = op.get("descriptor")
                material = ["operator-v1", op["inputs"], op["output"], op["read_rule"],
                            op["semantic_version"], desc]
                if desc is None:
                    if kind != "Const" or not scalar or op["inputs"] or node["sort"] != op["output"]:
                        raise ValueError("Expected a registered scalar constant")
                    meanings.add(digest([name, material]))
                else:
                    if name != "op_" + digest(material):
                        raise ValueError("Relation operator meaning changed")
                    meanings.add(digest(material))
                    if scalar and desc["kind"] != "PureScalar":
                        raise ValueError("Non-scalar operation in a predicted row")
                    if desc["kind"] == "ExpectedRows":
                        layout = desc["layout"]
                        for wire in [*layout["head"], layout["constraint"]]:
                            visit(wire, True, True)
            for arg in node.get("args", []):
                visit(arg, scalar, expand)

        # A scalar helper can itself refer to a registered typed constant.
        visit(definition["body"], definition["result_sort"] in ("Integer", "Color", "Boolean"))
        material = [definition["parameter_sorts"], definition["result_sort"],
                    term_text(definition["body"]), digest(sorted(meanings))]
        if (definition["semantic_digest"] != material[-1] or ref != "lib_" + digest(material)
                or definition["dependencies"] != sorted(names)):
            raise ValueError("Guard body differs from its published dependencies")
        visiting.remove(ref)
        definitions[ref] = definition
        return definition

    for item in entries:
        register(item["stable_id"])
    return ops, definitions


def component_relations(frame, grouping, connectivity, binding, count_domain):
    owner, parts, _ = grouping
    support = binding.get("support")

    def owners(cells):
        cells = cells or []
        pixels = {(x, y) for x, y, pigment in cells if (x, y) in owner and frame[y][x] == pigment}
        ids = {owner[p] for p in pixels}
        return ids if len(pixels) == len(cells) and sum(len(parts[i][1]) for i in ids) == len(cells) else None

    if support is None:
        return None, {}
    ids = owners(support)
    groups = list(range(len(parts)))
    interpretation = binding.get("grouping")
    members = []
    if count_domain is None:
        if interpretation is not None:
            if (interpretation["phase"] != "before" or interpretation["event"] != binding.get("before")
                    or not interpretation["members"]):
                raise ValueError("Member source escaped its before-frame")
            for part in interpretation["members"]:
                points = {(x, y) for x, y, color in part if (x, y) in owner and frame[y][x] == color}
                if not points or len(points) != len(part) or points in members:
                    raise ValueError("Invalid member binding")
                members.append(points)
            union = set().union(*members)
            if len(union) != len(support) or union != {(x, y) for x, y, c in support
                                                      if (x, y) in owner and frame[y][x] == c}:
                raise ValueError("Member coverage changed")
            subject = len(parts)
        elif not ids:
            return None, {}
        else:
            subject = next(iter(ids)) if len(ids) == 1 else len(parts)
            if len(ids) > 1:
                members = [parts[i][1] for i in sorted(ids)]
            for i in ids:
                groups[i] = subject
    else:
        if binding.get("count_domain") != count_domain or "members" not in binding:
            return None, {}
        support_ids = ids
        ids = set()
        for member in binding["members"]:
            match = owners(member)
            if not match or len(match) != 1 or ids & match:
                return None, {}
            ids.update(match)
        if ids != support_ids:
            raise ValueError("Count role support differs from its bound members")
        subject = len(parts)
    offsets = [(1, 0), (0, 1)] + ([(1, 1), (-1, 1)] if connectivity == 8 else [])
    edges = set()
    for (x, y), index in owner.items():
        for dx, dy in offsets:
            other = owner.get((x + dx, y + dy))
            if other is not None and groups[index] != groups[other]:
                edges.update(((groups[index], groups[other]), (groups[other], groups[index])))
    tables = {"color": {(groups[i], color) for i, (color, _) in enumerate(parts)}, "adjacent": edges}
    if members:
        union = set().union(*members)
        directions = offsets + [(-dx, -dy) for dx, dy in offsets]
        tables.update({"member": set(), "member-color": set(), "member-contact": set()})
        for points in members:
            key = "member-" + digest(sorted((x, y, frame[y][x]) for x, y in points))
            tables["member"].add((subject, key))
            for x, y in points:
                tables["member-color"].add((key, frame[y][x]))
                if interpretation is not None:
                    tables["color"].add((subject, frame[y][x]))
                for dx, dy in directions:
                    target = x + dx, y + dy
                    if target in owner and target not in union:
                        tables["member-contact"].add((key, frame[y + dy][x + dx]))
                        if interpretation is not None:
                            edges.add((subject, owner[target]))
    if count_domain is not None:
        edges.update({(subject, j) for i, j in edges if i in ids and j not in ids})
        tables.update({"count-domain": {(subject,)}, "member": {(subject, i) for i in ids}})
    return subject, {f"{name}-{connectivity}": rows for name, rows in tables.items()}


def row_scalar(node, params, ops, definitions):
    kind = node["kind"]
    if kind == "Param":
        return params[node["index"]]
    if kind == "Const":
        return node["value"]
    if kind != "Call":
        raise ValueError("Invalid row scalar")
    name = node["operator"]
    args = [row_scalar(child, params, ops, definitions) for child in node["args"]]
    if name in definitions:
        return row_scalar(definitions[name]["body"], args, ops, definitions)
    desc = ops[name]["descriptor"]
    if desc["kind"] != "PureScalar":
        raise ValueError("A predicted scalar escaped its before-row binding")
    operations = {"true": lambda: True, "false": lambda: False, "not": operator.not_,
                  "and": operator.and_, "or": operator.or_, "choose": lambda c, a, b: a if c else b,
                  "add": operator.add, "subtract": operator.sub, "multiply": operator.mul,
                  "equal": operator.eq, "less": operator.lt, "less_equal": operator.le}
    value = operations[desc["operation"]](*args)
    if not -(2**63) <= value < 2**63:
        raise ValueError("Scalar result exceeds the declared integer domain")
    return value


def guard_operand_rows(node, params, ops, defs, tables):
    if node["kind"] == "Param":
        return params[node["index"]]
    name = node["operator"]
    args = [guard_operand_rows(arg, params, ops, defs, tables) for arg in node["args"]]
    if name in defs:
        return guard_operand_rows(defs[name]["body"], args, ops, defs, tables)
    desc = ops[name]["descriptor"]
    kind, layout = desc["kind"], desc["layout"]
    if kind == "Atom" and layout["phase"] == "before":
        if args == [None]:
            return tables[layout["name"]]
        if len(args) == 1 and isinstance(args[0], tuple) and len(args[0]) == 2 and args[0][0] == "before-role":
            return tables[args[0][1], layout["name"]]
    if kind == "ExpectedRows":
        version = layout.get("version")
        if (layout["result_role"] != "prediction" or type(version) is not int
                or version not in (1, 2, 3) or len(args) < (1 if version == 1 else 2)):
            raise ValueError("Row image has no prediction contract")
        if version in (2, 3) and any(len(rows) != 1 for rows in args):
            return set()
        rows = {sum(combo, ()) for combo in product(*args)}
        return {tuple(row_scalar(w, row, ops, defs) for w in layout["head"]) for row in rows
                if row_scalar(layout["constraint"], row, ops, defs) is True}
    if kind == "Union":
        return args[0] | args[1]
    if kind == "Project":
        return {tuple(row[i] for i in layout["columns"]) for row in args[0]}
    if kind == "SelectEqual":
        return {row for row in args[0] if row[layout["left"]] == (
            row[layout["right"]] if layout.get("right") is not None else layout["value"])}
    if kind == "Join":
        pairs = layout["shared"]
        index = defaultdict(list)
        for right in args[1]:
            index[tuple(right[j] for _, j in pairs)].append(right)
        return {tuple(row[i] for i in layout["output"]) for left in args[0]
                for right in index.get(tuple(left[i] for i, _ in pairs), ())
                for row in [left + right] if all(row[a] != row[b] for a, b in layout["distinct"])}
    if kind == "CountDistinct":
        counts = defaultdict(set)
        for row in args[0]:
            counts[tuple(row[i] for i in layout["groups"])].add(tuple(row[i] for i in layout["distinct"]))
        return {row + (len(counts[row]),) for row in args[1]}
    raise ValueError(f"Cannot independently evaluate relation operator {kind}")


ENTRY_SHIFTS = {"left": (-1, 0), "right": (1, 0), "above": (0, -1), "below": (0, 1)}


def entry_program(candidate, ops):
    direction = candidate.get("entry_direction")
    pigment = candidate.get("pigment")
    if (candidate.get("generators") != ["directional_entry"] or direction not in ENTRY_SHIFTS
            or type(pigment) is not int or not 0 <= pigment < 16 or candidate["connectivity"] != 4):
        raise ValueError("Changed directional guard domain")
    label = f"focus-entry-{direction}-4"
    root = candidate["entry"]["definition"]["body"]
    if candidate["program"] != term_text(root, ["$0"]):
        raise ValueError("Changed directional guard program")
    expected = (("Project", {"columns": [0]}), ("SelectEqual", {"left": 1, "value": pigment}),
                ("Atom", {"name": label, "phase": "before"}))
    for kind, layout in expected:
        if (root["kind"] != "Call" or len(root["args"]) != 1 or
                ops[root["operator"]]["descriptor"] != {"kind": kind, "layout": layout}):
            raise ValueError("Directional guard does not read its claimed leading edge")
        root = root["args"][0]
    if root != {"kind": "Param", "index": 0}:
        raise ValueError("Directional guard changed its role")
    return label


def entry_colors(frame, support, direction):
    dx, dy = ENTRY_SHIFTS[direction]
    cells = {(x, y) for x, y, _ in support}
    if not cells or len(cells) != len(support):
        return None
    edge = {(x + dx, y + dy) for x, y in cells} - cells
    if any(not (0 <= y < len(frame) and 0 <= x < len(frame[y]) and 0 <= frame[y][x] < 16) for x, y in edge):
        return None
    return {frame[y][x] for x, y in edge}


def guard_method_replay(packet, candidate, frame, binding, components):
    connectivity = candidate["connectivity"]
    domain = packet["certificate"].get("count_domain")
    grouping = components(frame, domain is None and connectivity == 8)
    subject, tables = component_relations(frame, grouping, connectivity, binding, domain)
    if subject is None:
        return "unknown_truth"
    if "same_member_contact" in candidate.get("generators", ()) and f"member-contact-{connectivity}" not in tables:
        return "unknown_truth"
    ops, defs = guard_registry(packet, candidate["entry"])
    root = candidate["entry"]["definition"]["body"]
    if "entry_direction" in candidate or "directional_entry" in candidate.get("generators", ()):
        name = entry_program(candidate, ops)
        colors = entry_colors(frame, binding["support"], candidate["entry_direction"])
        if colors is None:
            return "unknown_truth"
        tables[name] = {(subject, color) for color in colors}
    return "proven" if (subject,) in guard_operand_rows(root, [None], ops, defs, tables) else "disproven"


def verify_guard_method_examples(packet, candidate, comparisons, receipt):
    from tests.bench.v14_construction_process import components

    certificate = packet["certificate"]
    view = next((v for v in certificate["incidence_views"] if v["connectivity"] == candidate["connectivity"]), None)
    if view is None:
        raise ValueError("Guard method lacks its original bound source operands")
    bindings = {(b["event"], b["before"]): b for b in view["operands"]}
    for row in comparisons:
        event, before = row["event_ref"], row["before_ref"]
        original, _ = receipt(event)
        prior, response = receipt(before)
        binding = bindings.get((event, before))
        if (binding is None or original["completion"] != "confirmed" or original["before_ref"] != before
                or prior["sequence"] >= original["sequence"]):
            raise ValueError("Guard method used another original source binding")
        if guard_method_replay(packet, candidate, response["frame"][-1], binding, components) != row["verdict"]:
            raise ValueError("Guard method training truth differs from the original bound predecessor")


def compiled_guard(public, packet, candidate):
    ops, defs = guard_registry(packet, candidate["entry"])
    root = candidate["entry"]["definition"]["body"]
    layout = ops[root["operator"]]["descriptor"]
    compose = candidate["composition"]
    if (layout != {"kind": "Join", "layout": {"distinct": [], "shared": [[0, 0]], "output": [0]}}
            or len(root["args"]) != 2 or candidate["program"] != term_text(root, ["$0"])
            or compose["operands"] != [term_text(arg, ["$0"]) for arg in root["args"]]):
        raise ValueError("Composed guard changed its binding or frozen operands")
    refs = [arg["operator"] for arg in root["args"] if arg.get("operator") in defs]
    if (not refs or refs != compose["definitions"] or len(refs) != len(compose["certificates"])
            or any(arg["args"] != [{"kind": "Param", "index": 0}] for arg in root["args"]
                   if arg.get("operator") in defs)):
        raise ValueError("Guard did not call its declared parent on the predecessor")
    for arg, certificate in zip((arg for arg in root["args"] if arg.get("operator") in defs),
                                compose["certificates"], strict=True):
        if len(certificate) != 64 or any(c not in "0123456789abcdef" for c in certificate):
            raise ValueError("Invalid parent guard certificate")
        source = load(public / "publication/constructed" / (certificate + ".json"))
        previous = source["certificate"]
        if digest(previous) != certificate or source["certificate_sha256"] != certificate:
            raise ValueError("Parent guard certificate changed")
        older = {e["stable_id"]: e["definition"] for e in source.get("definition_library", ())}
        expanded = unpack_term(term_text(arg, ["$0"]), defs)
        if previous.get("count_domain") != packet["certificate"].get("count_domain") or not any(
            r["connectivity"] == candidate["connectivity"] and unpack_term(r["program"], older) == expanded
            for r in previous["candidates"]
        ):
            raise ValueError("Parent call has a different scoped meaning from its source guard")

    domain = packet["certificate"].get("count_domain")

    def replay(frame, grouping, binding):
        subject, tables = component_relations(frame, grouping, candidate["connectivity"], binding, domain)
        if subject is None:
            return ["unknown_truth", "unknown_truth"], "unknown_truth"
        results = [(subject,) in guard_operand_rows(arg, [None], ops, defs, tables) for arg in root["args"]]
        return [("proven" if v else "disproven") for v in results], ("proven" if all(results) else "disproven")

    return replay


def composed_guard_evidence(public, packet, rec, events, calls, grouped, components):
    cert = packet["certificate"]
    evidence = []
    for candidate in cert["candidates"]:
        if "composition" not in candidate or candidate["connectivity"] != rec["connectivity"]:
            continue
        ref = candidate["entry"]["stable_id"]
        compose = candidate["composition"]
        replay = compiled_guard(public, packet, candidate)
        domain = cert.get("count_domain")

        def read(before, role):
            key = before, 4 if domain is not None else rec["connectivity"]
            if key not in grouped:
                frame = public_response(public, events[before])["frame"][-1]
                grouped[key] = frame, components(frame, key[1] == 8)
            return replay(*grouped[key], role)

        failures = set()
        positives = 0
        for role, label, operands in zip(rec["operands"], cert["comparison"], compose["comparisons"], strict=True):
            event, before = role["event"], role["before"]
            if (event != operands["event"] or event != label["event_ref"] or before != operands["before"]
                    or before != label["before_ref"] or events[event]["before_ref"] != before):
                raise ValueError("Composed guard used a different source intervention")
            votes, truth = read(before, role)
            if votes != [operands["left"], operands["right"]]:
                raise ValueError("Parent answers differ from original pre-action role")
            if label["verdict"] == "unknown_truth":
                continue
            if truth != label["verdict"]:
                raise ValueError("Joined guard does not separate its declared examples")
            positives += truth == "proven"
            if truth == "disproven":
                failures.update(i for i, status in enumerate(votes) if status == "proven")
        if not positives or failures != {0, 1}:
            raise ValueError("Single guard already explains the labelled examples")
        uses = []
        for event, query, binding in calls.get(ref, ()):
            if binding["certificate"] != packet["certificate_sha256"]:
                continue
            if any(events[s]["sequence"] >= events[event]["sequence"] for s in cert["recalled_events"]):
                raise ValueError("A frozen guard contains later construction evidence")
            _, truth = read(events[event]["before_ref"], binding)
            if truth != binding["truth"]:
                raise ValueError("Frozen composed guard differs from the actual predecessor")
            uses.append(dict(event=event, query=query, truth=truth))
        evidence.append(dict(definition=ref, parents=compose["definitions"], sources=cert["recalled_events"], uses=uses))
    return evidence
