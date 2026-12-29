"""Recompute numeric and role subclaims from an original public game's frames."""
from collections import Counter, defaultdict
from hashlib import sha256
from math import fsum, isclose, isqrt, log
import json
from pathlib import Path
import re

from scripts.v14_public_prefix import read_public_decision_and_prediction
from scripts.check_v13_process import check_command_binding, public_response
from scripts.v21_numeric_history import check_features, history_version, numeric_predecessor
from tests.bench import measurement_audit as meter


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def load(path):
    if path.parent.name == "checks":
        from scripts.v14_public_prefix import read_public_check
        return read_public_check(path.parent.parent, path.name)
    return json.loads(path.read_bytes())


def components(frame):
    """Maximal same-pigment four-connected components of the actual frame."""
    pending = {(x, y) for y, row in enumerate(frame) for x in range(len(row))}
    groups = []
    while pending:
        x, y = pending.pop()
        color = frame[y][x]
        cells = [(x, y)]
        for u, v in cells:
            for p in ((u - 1, v), (u + 1, v), (u, v - 1), (u, v + 1)):
                if p in pending and frame[p[1]][p[0]] == color:
                    pending.remove(p)
                    cells.append(p)
        groups.append((color, frozenset(cells)))
    return groups


def shape(color, group):
    x0 = min(x for x, _ in group)
    y0 = min(y for _, y in group)
    return tuple(sorted((x - x0, y - y0, color) for x, y in group))


class ComponentIndex:
    """Compute exact geometry only for requested classes on one immutable public frame."""

    def __init__(self, groups):
        self.groups = tuple(groups)
        self.pending = defaultdict(list)
        for color, cells in self.groups:
            self.pending[color, len(cells)].append(cells)
        self.matches = defaultdict(list)

    def __iter__(self):
        return iter(self.groups)

    def matching(self, template):
        if not template or len(template[0]) != 3:
            return ()
        color = template[0][2]
        for cells in self.pending.pop((color, len(template)), ()):
            self.matches[shape(color, cells)].append(cells)
        return self.matches.get(template, ())


def matching_components(template, groups):
    if isinstance(groups, ComponentIndex):
        return groups.matching(template)
    if not template or len(template[0]) != 3:
        return ()
    return [cells for color, cells in groups if len(cells) == len(template)
            and color == template[0][2] and shape(color, cells) == template]


def binding_read(binding, frame):
    face = binding["face"]
    box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
    field = meter.rectangle(box)
    key = meter.identity(box, face["fill"], face["rim"], face["source"], binding["blank"], binding["from_end"])
    reading = meter.value(meter.read_colors(frame, box, face["rim"]), face["fill"], binding["blank"], binding["from_end"])
    return key, field, reading


def scoped_read(scope, frame, groups):
    source = scope["source"]
    if scope["family"] == "measurement":
        key, cells, reading = binding_read(source["binding"], frame)
        if scope["instance"] != key or scope["unit"] != meter.UNIT:
            raise ValueError("Meter identity and unit disagree with the original definition")
        box = source["binding"]["face"]["box"]
        if scope["capacity"] != max(box["width"], box["height"]):
            raise ValueError("Meter capacity differs from its physical window")
        return reading, [cells]
    if scope["family"] != "count" or scope["unit"] != "discrete-component" or scope["capacity"] is not None:
        raise ValueError("A discrete count requires an unbounded natural-number interpretation")
    for x, y, color in source["visibility"]:
        if not (0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color):
            return None, []
    template = tuple(map(tuple, source["template"]))
    members = list(matching_components(template, groups))
    exclusions = [binding_read(b, frame) for b in source["exclusions"]]
    if source["include_displays"]:
        identity = digest(["all-visible-component-count", template])
    else:
        identity = digest(["discrete-component-count", template, sorted(key for key, _, _ in exclusions)])
    if scope["instance"] != identity:
        raise ValueError("Count domain identity changed between dispatch and replay")
    if source["include_displays"]:
        return len(members), members
    current = {key: (box, v) for b in scope["meters"] for key, box, v in [binding_read(b, frame)]}
    if any(key not in current or current[key][1] is None for key, _, _ in exclusions):
        return None, []
    known = {key for key, _, _ in exclusions}
    if any(key not in known and any(g <= box for g in members) for key, (box, _) in current.items()):
        return None, []
    members = [g for g in members if not any(g <= box for _, box, _ in exclusions)]
    return len(members), members


def numeric_port_role(scope, frame, groups):
    _, members = scoped_read(scope, frame, groups)
    family = scope["family"]
    support = sorted((x,y,frame[y][x]) for cells in members for x,y in cells)
    if family == "count":
        template = [family,scope["unit"],scope["source"]["template"]]
    else:
        face = scope["source"]["binding"]["face"]
        template = [family,scope["unit"],face["box"]["width"],face["box"]["height"],face["fill"],face["rim"]]
    return dict(kind=family,instance=scope["instance"],support=support,template=template)


class RoleTemplateDigests:
    """Reuse only exact integer triples and their port within one numerical dispatch."""

    def __init__(self):
        self._keys = {}

    def identity(self, port, template):
        if type(port) is not int or not all(len(cell) == 3 and type(cell[0]) is type(cell[1]) is
                                             type(cell[2]) is int for cell in template):
            return digest([port, template])
        key = port, template
        if key not in self._keys:
            self._keys[key] = digest([port, template])
        return self._keys[key]


def numeric_role_template(name, role, *, digests=None):
    if (not isinstance(role, dict) or "members" in role or not isinstance(role.get("parent"), str)
            or not role["parent"] or type(role.get("port")) is not int or role["port"] < 1
            or not role.get("template")):
        raise ValueError("Numeric input lacks a published whole-component role")
    template = tuple(map(tuple, role["template"]))
    key = digest([role["port"], template]) if digests is None else digests.identity(role["port"], template)
    expected = "definition-role/" + role["parent"] + "/" + key
    if name != expected:
        raise ValueError("Published source role refers to different geometry")
    return template


def read_state(scope, frame, groups, action, previous_action, *, role_digests=None):
    v, members = scoped_read(scope, frame, groups)
    features = {"command": action["id"], "role-members": len(members)}
    slots = {}
    if v is not None:
        features["value"] = v
    has_previous = "previous-public-action" in scope["state"]["features"]
    if history_version(scope):
        # A raw preceding command alone cannot certify level continuity.
        # Dispatch, training and program readers also check both receipts.
        check_features(scope["state"]["features"], action, previous_action if has_previous else None)
    if has_previous:
        features["previous-public-action"] = previous_action
    if action["id"] == 6:
        features["selected-member"] = int(any((action["x"], action["y"]) in m for m in members))
    counts = Counter(c for c, _ in groups)
    palette = scope.get("component_palette")
    if palette is not None and palette != list(range(16)):
        raise ValueError("Color count does not describe the complete public palette")
    for color in counts if palette is None else palette:
        size = counts[color]
        key = f"component-count/color/{color}"
        features[key] = size
        if scope["family"] == "count":
            slots[key] = size
    for binding in scope["meters"]:
        key, _, x = binding_read(binding, frame)
        if x is not None:
            key = "display/" + key
            features[key] = x
            if scope["family"] == "measurement":
                slots[key] = x
    language = scope.get("language",{})
    if language and not isinstance(groups, ComponentIndex):
        groups = ComponentIndex(groups)
    for name, role in language.items():
        template = numeric_role_template(name, role, digests=role_digests)
        features[name] = len(groups.matching(template))
        if scope["family"] == "count":
            slots[name] = features[name]
    state = {"features": features, "slots": slots}
    if state != scope["state"] or scope["before"] != v:
        raise ValueError("Input of numeric expression differs from original pre-action pixels and history")
    return v, state


def integer_program(code, names, x, slots):
    """Decode the published natural-number expression using exact integers."""
    if not code:
        port = next(names, "")
        return x if not port else slots.get(port)
    payload, tag = divmod(code - 1, 8)
    if tag == 0:
        return payload // 2 if not payload % 2 else -(payload // 2 + 1)
    if tag in (1, 2):
        a = integer_program(payload, names, x, slots)
        return None if a is None else (-a if tag == 1 else abs(a))
    diag = (isqrt(8 * payload + 1) - 1) // 2
    second = payload - diag * (diag + 1) // 2
    a = integer_program(diag - second, names, x, slots)
    b = integer_program(second, names, x, slots)
    if a is None or b is None:
        return None
    return {3: lambda: a + b, 4: lambda: a - b, 5: lambda: a * b, 6: lambda: min(a, b), 7: lambda: max(a, b)}[tag]()


def term_text(term, args=None):
    kind = term["kind"]
    if kind == "Param":
        return "?#" + str(term["index"]) if args is None else args[term["index"]]
    if kind == "Slot":
        return "$" + str(term["index"])
    if kind == "Const":
        v = term["value"]
        return v if isinstance(v, str) else ("i" if term["sort"] == "Integer" else "color") + str(v)
    return "(" + " ".join([term["operator"], *(term_text(k, args) for k in term["args"])]) + ")" if term["args"] else term["operator"]


def unpack_term(text, definitions):
    """Expand both bare nullary definitions and parenthesized calls."""
    active = set()
    closed = {}

    def expand(name, args):
        definition = definitions[name]
        if name in active or definition.get("arity", len(args)) != len(args):
            raise ValueError("Cyclic definition or wrong argument count")
        if not args and name in closed:
            return closed[name]
        active.add(name)
        try:
            result = parse(term_text(definition["body"], args))
        finally:
            active.remove(name)
        if not args:
            closed[name] = result
        return result

    def parse(source):
        stream = iter(re.findall(r"[^()\s]+|[()]", source))

        def visit(token):
            if token is None or token == ")" or token.startswith("?#"):
                raise ValueError("Incomplete term or unbound definition parameter")
            if token != "(":
                return expand(token, []) if token in definitions else token
            name = next(stream, None)
            if not name or name in ("(", ")"):
                raise ValueError("Missing term operator")
            args = []
            for t in stream:
                if t == ")":
                    break
                args.append(visit(t))
            else:
                raise ValueError("Unclosed term")
            if name in definitions:
                return expand(name, args)
            return "(" + " ".join([name, *args]) + ")"

        value = visit(next(stream, None))
        if next(stream, None) is not None:
            raise ValueError("Definition has trailing source terms")
        return value

    return parse(text)

def grounded_relation(effect,slots):
    pre,post=("$"+str(x) for x in slots)
    value=effect["values"]
    family=effect["family"]
    if family=="translation":
        delta="(vec i%d i%d)"%tuple(value)
        return f"(link {pre} {post} {delta})"
    if family=="pigment":
        return f"(pigment {pre} {post} color{value[0]} color{value[1]})"
    if family=="selection":
        return f"(selection {pre} {post} (coord i{value[0]} i{value[1]}))"
    if family in ("count","measurement"):
        op="count_shift" if family=="count" else "display_shift"
        return f"({op} {pre} {post} i{value[0]})"
    raise ValueError("Unknown construction source effect")


def joint_term(terms):
    if len(terms)==1:
        return terms[0]
    middle=(len(terms)+1)//2
    return f"(pair {joint_term(terms[:middle])} {joint_term(terms[middle:])})"


def grounded_inputs(public,*,original=None):
    from scripts.v14_public_prefix import read_public_check

    source=original or public
    by_event=defaultdict(list)
    for path in (public/"learning").glob("*/observations.json"):
        a=load(path)
        for b in a.get("bindings",{}).values():
            if "role_slots" not in b:
                continue
            event=b["event_ref"]
            original=load(source/"events"/(event+".json"))
            checked=source/"checks"/(original["command_ref"]+".json")
            if not checked.is_file():
                continue
            # This consumer uses only the original effects. Authenticate all revision
            # slots and both meaning digests without copying unrelated syntax trees.
            captured=read_public_check(source, checked.name, revision_headers=True).get("evidence",{})
            if captured.get("event_ref")!=event or captured.get("before_ref")!=original["before_ref"]:
                continue
            # Local slices can omit unrelated residual effects, but every
            # compiled port must come from this actual confirmed receipt.
            if not all(e in captured.get("effects",()) for e in b["effects"]):
                continue
            terms=[grounded_relation(e,pair) for e,pair in zip(b["effects"],b["role_slots"],strict=True)]
            if terms:
                by_event[event].append([joint_term(terms),*terms])
    return by_event


def conditional_output_entropy(cells, actions, answers):
    scope = list(zip(actions, cells, strict=True))
    masses = Counter(scope)
    counts = Counter(zip(scope, answers, strict=True))
    return fsum(n / len(scope) * log(masses[cell] / n) for (cell, _), n in counts.items())


def residual_omission_witnesses(samples, rows, *, scope="observed_residual_partition/v2"):
    def conflicting_receipts(column, *, match_command):
        groups = {}
        for sample, (action, _, values, residual) in zip(samples, rows, strict=True):
            remaining = values[:column] + values[column+1:]
            key = (action, remaining) if match_command else remaining
            event, omitted, prior = groups.setdefault(key,(sample["event"],values[column],residual))
            if omitted != values[column] and prior != residual:
                return [event,sample["event"]]
        return None

    if scope not in ("observed_residual_partition/v1", "observed_residual_partition/v2"):
        raise ValueError("Unsupported residual omission witness scope")
    by_event = {s["event"]: row for s,row in zip(samples,rows,strict=True)}
    cases = {row:i for i,row in enumerate(sorted({r[2] for r in rows}))}
    omissions = []
    for column in range(len(rows[0][2])):
        events = conflicting_receipts(column,match_command=True)
        same_action = events is not None
        if not same_action:
            events = conflicting_receipts(column,match_command=False)
        if events is None:
            raise ValueError("Residual partition contains an unnecessary before column")
        witness = dict(column=column,events=events,same_action=same_action)
        if scope.endswith("/v2"):
            witness.update(cases=[cases[by_event[event][2]] for event in events],
                           action=list(by_event[events[0]][0]) if same_action else None)
        omissions.append(witness)
    return dict(scope=scope,omissions=omissions)


def partition_readers(samples, memberships, residuals):
    from tests.bench.v14_computation_process import digest as canonical_wire
    support = defaultdict(set)
    corrections, rows = {}, []
    for sample, member, residual in zip(samples, memberships, residuals, strict=True):
        if corrections.setdefault(member, residual) != residual:
            raise ValueError("Rewriting changed the observed correction")
        source = {k: sample[k] for k in ("event", "command", "previous_action", "rows", "interface_rows")}
        source["numeric_scope"] = sample.get("numeric_scope")
        support[member].add(sample["event"])
        rows.append(dict(member=member, event=sample["event"], input=canonical_wire(source),
                         output=canonical_wire(dict(expected=sample["expected"], residual=residual))))
    return dict(purpose="observed_correction", control=False, rows=rows,
                classes=[dict(sources=sorted(support[m]), correction=corrections[m]) for m in sorted(support)],
                after_withdrawal=[len(support[m])-1 for m in memberships])


def checked_partition_interface(rewrite, memberships, *, samples=None, residuals=None):
    """Derive all incidences from measured rows, up to a renaming of vertices."""
    graph = rewrite["graph"]
    events, classes, output, reader = (graph[k] for k in ("events", "classes", "output", "reader"))
    vertices = [*events, *classes, output, reader]
    if (type(rewrite["version"]) is not int or rewrite["version"] not in (1, 2) or len(classes) < 2
            or len(events) != len(memberships) or set(memberships) != set(range(1, len(classes)+1))
            or any(type(v) is not int for v in vertices) or sorted(vertices) != list(range(1,len(vertices)+1))):
        raise ValueError("Residual rewrite changed its event, class or output interface")
    edges = [[v,classes[c-1]] for v,c in zip(events,memberships,strict=True)]
    edges.extend([c,output] for c in classes)
    edges.append([output,reader])
    if digest(graph["edges"]) != digest(sorted(edges)):
        raise ValueError("Residual rewrite changed a reader or measured case")
    if rewrite["version"] == 2:
        if (samples is None or residuals is None or
                digest(rewrite.get("reader")) != digest(partition_readers(samples, memberships, residuals))):
            raise ValueError("Altered correction reader or withdrawal proof")
    elif "reader" in rewrite:
        raise ValueError("Unversioned correction reader")


def verified_residual_partition(expression, samples, proof, *, parent=None, forecasts=None, joint=None):
    from scripts.v14_public_validation import QUANTITY_OUTPUT_ATOMS, role_pair_order
    from tests.bench.v16_relation_evidence import guard_operand_rows, guard_registry

    entry = expression["definition"]
    ops, defs = guard_registry({"signature": expression["signature"], "definition_library": expression["library"]}, entry)
    body = defs[entry["stable_id"]]["body"]
    op = ops[body["operator"]]["descriptor"]
    quantity = QUANTITY_OUTPUT_ATOMS.get(expression["family"])
    binding = quantity or "open-role-pair"
    supported = {binding: ("Integer",) if quantity else ("Integer", "Integer", "Integer", "Integer", "Color"),
                 "before-public-action": ("Integer",)}
    if not quantity:
        supported["interface-component-count"] = ("Integer", "Integer", "Integer")
    version = proof["version"]
    if (type(version) is not int or (version in (4, 7)) != (joint is not None)
            or (version not in (5, 6, 7) and (version == 3) != (parent is not None))):
        raise ValueError("Unsupported residual input partition")
    if version == 1:
        attributes = [proof["attribute"]]
    elif version == 2 and len(proof["attributes"]) > 1:
        attributes = proof["attributes"]
    elif version in (3, 4, 5, 6, 7) and proof["attributes"]:
        attributes = proof["attributes"]
    else:
        raise ValueError("Unsupported residual input partition")
    pigment = expression["family"] == "pigment"
    baseline_ref = parent or binding
    if parent is not None:
        supported[parent] = ("Color",) if pigment else ("Integer",) if quantity else ("Integer", "Integer")
    if version == 5:
        if quantity or not any(a.get("atom") == "before-role-order" for a in attributes):
            raise ValueError("A relative-role partition omitted its original order relation")
    if not quantity and version in (5, 6, 7):
        supported["before-role-order"] = ("Integer", "Integer")
    allowed_atoms = set(supported) - {parent}
    if joint is not None:
        operands, measurements = joint
        baseline_ref = proof["baseline"]
        if baseline_ref not in operands or defs[baseline_ref]["result_sort"] != entry["definition"]["result_sort"]:
            raise ValueError("A joint residual changed its baseline output type")
        headers = {s["id"]: s.get("descriptor", {}).get("columns") for s in expression["signature"]["sorts"]}
        supported = {name: tuple(col[0] for col in headers[defs[name]["result_sort"]]) for name in operands}
    before = []
    if version in (6, 7):
        before = sorted({a["relation"] for a in attributes if "relation" in a})
        if not before or before != expression.get("before_relations") or not set(before) <= set(entry["definition"]["dependencies"]):
            raise ValueError("Residual partition changed its declared before relations")
        header_columns = {s["id"]: s.get("descriptor", {}).get("columns") for s in expression["signature"]["sorts"]}
        checked = set()

        def check_before(node):
            if node["kind"] == "Param":
                return
            name = node["operator"]
            if name in defs:
                if name not in checked:
                    checked.add(name)
                    check_before(defs[name]["body"])
            else:
                desc = ops[name]["descriptor"]
                if desc["kind"] == "Atom":
                    if desc["layout"]["phase"] != "before" or desc["layout"]["name"] not in allowed_atoms:
                        raise ValueError("Residual relation escaped its before binding")
                elif desc["kind"] not in ("Join", "Project", "SelectEqual", "Union", "CountDistinct"):
                    raise ValueError("Residual relation used a non-observation operation")
            for arg in node["args"]:
                check_before(arg)

        for ref in before:
            relation = defs[ref]
            header = header_columns[relation["result_sort"]]
            if (relation["parameter_sorts"] != ["SceneBefore"] or not header
                    or any(phase not in ("before", "timeless") for _, phase in header)):
                raise ValueError("Residual relation needs comparable before columns")
            check_before(relation["body"])
            supported[ref] = tuple(sort for sort, _ in header)
    columns = []
    for a in attributes:
        if (set(a) == {"definition", "column", "sort"} and
                (parent is not None and a["definition"] == parent or
                 joint is not None and a["definition"] in operands and (version == 7 or a["definition"] != baseline_ref))):
            source = a["definition"]
        elif joint is None and set(a) == {"atom", "column", "sort"} and a["atom"] in supported and a["atom"] not in defs:
            source = a["atom"]
        elif version in (6, 7) and set(a) == {"relation", "column", "sort"} and a["relation"] in before:
            source = a["relation"]
        else:
            raise ValueError("Residual partition does not read an original input")
        columns.append((source, a["column"], a["sort"]))
    declared = [(name, column, sort) for name, sorts in supported.items() for column, sort in enumerate(sorts)
                if name not in before or sort in ("Integer", "Color")]
    if any(type(column) is not int for _, column, _ in columns) or columns != [c for c in declared if c in columns]:
        raise ValueError("Residual partition does not read a declared before column")
    def readings(sample, measured):
        role, = sample["rows"]
        raw = {binding: tuple(role)}
        if sample["previous_action"] is not None:
            raw["before-public-action"] = (sample["previous_action"],)
        if len(sample["interface_rows"] or ()) == 1:
            raw["interface-component-count"] = tuple(sample["interface_rows"][0])
        if "before-role-order" in allowed_atoms:
            raw["before-role-order"] = role_pair_order(role)
        data = dict(raw) if measured is None else dict(zip(operands, measured["rows"], strict=True))
        if parent is not None:
            data[parent] = forecasts[sample["event"]]
        if before:
            tables = {name: {value} for name, value in raw.items()}
            for ref in before:
                values = guard_operand_rows(defs[ref]["body"], [None], ops, defs, tables)
                if len(values) != 1:
                    raise ValueError("Residual before relation did not have a unique original row")
                data[ref] = next(iter(values))
        return data

    context_cols = [(name, column) for name, column, _ in columns if name in before]
    inputs = [readings(s, row) for s, row in zip(samples, measurements if joint else [None] * len(samples), strict=True)]
    shared = [p for p in supported if (version != 4 or p != baseline_ref) and all(p in row for row in inputs)]
    if any(name not in shared for name, _, _ in columns):
        raise ValueError("Residual partition omitted an unread input")
    rows, cases, context = [], {}, []
    for sample, data in zip(samples, inputs, strict=True):
        if parent is not None or quantity or joint is not None:
            baseline = data[baseline_ref]
        else:
            x, y, other_x, other_y, color = data["open-role-pair"]
            baseline = (color,) if pigment else (other_x-x, other_y-y)
        expected = sample["expected"]
        residual = ((None if expected[0] == baseline[0] else expected[0],) if pigment else
                    tuple(a-b for a, b in zip(expected, baseline, strict=True)))
        values = tuple(data[name][column] for name, column, _ in columns)
        if cases.setdefault(values, residual) != residual:
            raise ValueError("One conditioned output class has conflicting original residuals")
        command = sample["command"]
        action = (command["id"], command.get("x", -1), command.get("y", -1))
        context.append(tuple(data[name][column] for name, column in context_cols))
        if version == 7:
            fine = tuple(v for p in operands for v in data[p]) + context[-1]
        else:
            fine = tuple(v for p in shared for v in data[p])
        rows.append((action, fine, values, residual))
    expected_cases = [dict(residual=list(r), **(dict(value=v[0]) if version == 1 else dict(values=list(v))))
                      for v, r in sorted(cases.items())]
    if (not 1 < len(cases) < len(samples) or len(set(cases.values())) < 2 or proof["cases"] != expected_cases):
        raise ValueError("Residual classes do not follow from the original typed outputs")
    if "rewrite" in proof:
        classes = {values:i for i,values in enumerate(sorted(cases),1)}
        checked_partition_interface(proof["rewrite"], [classes[r[2]] for r in rows],
                                    samples=samples, residuals=[r[3] for r in rows])
    scope = proof.get("minimality",{}).get("scope","observed_residual_partition/v1")
    minimality = residual_omission_witnesses(samples,rows,scope=scope)
    if "minimality" in proof and digest(proof["minimality"]) != digest(minimality):
        raise ValueError("A residual partition changed its original omission witnesses")

    def entropy(field):
        return conditional_output_entropy([r[field] for r in rows], [r[0] for r in rows], [r[-1] for r in rows])

    fine = entropy(1)
    coarse = entropy(0)
    refined = entropy(2)
    scores = dict(before=coarse-fine, after=refined-fine, recovered=coarse-refined)
    if (scores["recovered"] <= 1e-10 or set(proof["information"]) != set(scores) or
            any(not isinstance(proof["information"][k], str) or
                not isclose(float(proof["information"][k]), v, abs_tol=1e-10) for k, v in scores.items())):
        raise ValueError("Residual information changed its original comparison population")

    if joint is None:
        operands = list(dict.fromkeys([baseline_ref, *(name for name, _, _ in columns)]))
    elif version == 7:
        operands = [*operands, *before]

    def expected_operand(arg, name):
        operator = arg.get("operator")
        if arg.get("args") != [dict(kind="Param",index=0)]:
            return False
        if joint is not None or name == parent or name in before:
            return operator == name
        return ops.get(operator, {}).get("descriptor") == dict(kind="Atom",layout=dict(name=name,phase="before"))
    if (op["kind"] != "ExpectedRows" or (op["layout"]["version"] == 3) != (version in (6, 7))
            or len(body["args"]) != len(operands) or any(
            not expected_operand(arg, p)
            for arg, p in zip(body["args"], operands, strict=True))):
        raise ValueError("Residual output swapped its before binding relation")

    def scalar(node):
        if node["kind"] == "Param":
            return ("parameter", node["index"])
        if node["kind"] == "Const":
            return ("constant", node["sort"], node["value"])
        desc = ops[node["operator"]]["descriptor"]
        if desc["kind"] != "PureScalar":
            raise ValueError("Residual image used a different callable")
        return (desc["operation"], *(scalar(a) for a in node["args"]))

    offsets = {}
    width = 0
    for name in operands:
        offsets[name] = width
        width += len(supported[name])
    tests = []
    for values in sorted(cases):
        comparisons = [("equal", ("parameter", offsets[name]+column), ("constant", sort, value))
                       for (name, column, sort), value in zip(columns, values, strict=True)]
        combined = comparisons[0]
        for comparison in comparisons[1:]:
            combined = ("and", combined, comparison)
        tests.append(combined)
    constraint = tests[0]
    for match in tests[1:]:
        constraint = ("or", constraint, match)
    if parent is not None or joint is not None:
        offset = offsets[baseline_ref]
        base = [("parameter", offset+i) for i in range(len(supported[baseline_ref]))]
    elif quantity:
        base = [("parameter", 0)]
    else:
        base = [("parameter", 4)] if pigment else [
            ("subtract", ("parameter", i+2), ("parameter", i)) for i in (0, 1)
        ]
    outputs = []
    for port, value in enumerate(base):
        branches = []
        for case in expected_cases:
            correction = case["residual"][port]
            if pigment:
                branch = value if correction is None else ("constant", "Color", correction)
            else:
                branch = value if correction == 0 else ("add", value, ("constant", "Integer", correction))
            branches.append(branch)
        head = branches[-1]
        if len(set(branches)) > 1:
            for test, answer in zip(reversed(tests[:-1]), reversed(branches[:-1]), strict=True):
                head = ("choose", test, answer, head)
        outputs.append(head)
    layout = op["layout"]
    if scalar(layout["constraint"]) != constraint or list(map(scalar, layout["head"])) != outputs:
        raise ValueError("Residual image must preserve its measured classes and their closed input domain")
    return context


def quantity_scope_bindings(scope):
    if scope["family"] == "measurement":
        return (scope["source"]["binding"],)
    return (*scope["source"]["exclusions"], *scope["meters"])


def checked_quantity_calibration(public, scope, event, prior, checked, *, receipt=None):
    from scripts.v14_public_validation import receipt_boundary

    def archived(ref):
        packet = load(public / "events" / (ref + ".json"))
        return packet, public_response(public, packet)

    read = receipt or archived
    for binding in quantity_scope_bindings(scope):
        key = digest(binding)
        if key not in checked:
            face = binding["face"]
            source, start = read(face["source"])
            calibration, measured = read(binding["calibrated_at"])
            before, pre = read(calibration["before_ref"])
            box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
            profiles = [meter.read_colors(frame,box,face["rim"]) for frame in [pre["frame"][-1],*measured["frame"]]]
            directions = [end for end in (False, True)
                          if all(meter.value(row,face["fill"],binding["blank"],end) is not None for row in profiles)]
            if ((box,face["fill"],face["rim"]) not in meter.full_faces(start["frame"][-1]) or
                    source["sequence"] > before["sequence"] or before["sequence"] >= calibration["sequence"] or
                    binding["blank"] == face["rim"] or directions != [binding["from_end"]] or
                    receipt_boundary(calibration,pre,measured)!="continuous"):
                raise ValueError("Typed quantity lacks independent public calibration")
            checked[key] = (calibration["sequence"], tuple(measured[k] for k in ("guid","game_id","levels_completed")))
        sequence, scene = checked[key]
        if sequence >= event["sequence"] or scene != tuple(prior[k] for k in ("guid","game_id","levels_completed")):
            raise ValueError("Typed quantity used a calibration outside its original predecessor scope")


def verified_typed_source(public, proof, events, ref, *, output_proofs=None, joint_certificate=None):
    from scripts.check_v13_process import public_response
    from scripts.v14_public_validation import (
        QUANTITY_OUTPUT_ATOMS, checked_output_observation, output_observation_proofs,
        has_public_component, read_open_effect_value, receipt_boundary, recorded_output_observation, semantic_digest,
        typed_joint_certificate_reader,
    )
    from tests.bench.v16_relation_evidence import guard_operand_rows, guard_registry, scene_prediction_definition

    samples=proof["samples"]
    expression=proof["structure"]
    proof_version=proof["version"]
    if (type(proof_version) is not int or proof_version not in (1,2,3) or semantic_digest(samples)!=proof["evidence_ref"] or
            expression["definition"]["stable_id"]!=ref or [s["event"] for s in samples]!=events):
        raise ValueError("Typed construction changed its measured comparison domain")
    partition = proof.get("input_partition")
    if proof_version in (2,3) and (not isinstance(partition,dict) or "minimality" not in partition):
        raise ValueError("Typed source evidence lacks its required residual omission witnesses")
    if ((proof_version == 3) != ("rewrite" in (partition or {}))
            or proof_version == 3 and partition["minimality"].get("scope") != "observed_residual_partition/v2"):
        raise ValueError("Typed source evidence lost its graph rewrite")
    entry = expression["definition"]
    body = entry["definition"]["body"]
    ops, defs = guard_registry(
        {"signature": expression["signature"], "definition_library": expression["library"]}, entry)
    parents = {ref for ref, definition in defs.items() if scene_prediction_definition(definition, ops)}
    calls = [arg for arg in body.get("args", ()) if arg.get("operator") in parents]
    predictor_refs = [arg["operator"] for arg in calls]
    if any(arg["args"] != [{"kind": "Param", "index": 0}] for arg in calls):
        raise ValueError("Composition changed its original before binding")
    root_op = ops.get(body.get("operator"), {})
    root = root_op.get("descriptor", {})
    layout_version = root["layout"]["version"] if root.get("kind") == "ExpectedRows" else None
    conditioned_joint = partition is not None and partition["version"] == 7
    joint = layout_version == 2 or conditioned_joint
    if joint and (len(predictor_refs) < 2 or len(set(predictor_refs)) != len(predictor_refs)):
        raise ValueError("Joint output did not call distinct published predictions on the same binding")
    parent_sorts = [defs[ref]["result_sort"] for ref in predictor_refs]
    if (layout_version == 2 and root_op["inputs"] != parent_sorts
            or conditioned_joint and (len(body["args"]) <= len(predictor_refs)
            or root_op["inputs"][:len(predictor_refs)] != parent_sorts)):
        raise ValueError("Joint output changed the typed order of its published predictions")
    if (len(predictor_refs) > 1 and not joint or
            partition is not None and (partition["version"] in (4, 7)) != joint
            or (layout_version == 3) != (partition is not None and partition["version"] in (6, 7))
            or joint and "prediction_parent" in proof or not joint and "prediction_parents" in proof
            or not joint and any(defs[ref]["result_sort"] != entry["definition"]["result_sort"]
                                 for ref in predictor_refs)):
        raise ValueError("Output changed its original joint prediction contract")
    parent = predictor_refs[0] if len(predictor_refs) == 1 else None
    changed = []
    forecasts = {}
    readings = []
    checked = {}
    observed_classes = defaultdict(list)
    quantity = QUANTITY_OUTPUT_ATOMS.get(expression["family"])
    session = public / "learning/session.json"
    isolated = quantity and session.is_file() and history_version(load(session))

    def receipt(ref):
        packet = load(public / "events" / (ref + ".json"))
        return packet, public_response(public, packet)

    for sample in samples:
        event=load(public/"events"/(sample["event"]+".json"))
        before=load(public/"events"/(event["before_ref"]+".json"))
        prior=public_response(public,before)
        response=public_response(public,event)
        if (event["before_ref"]!=sample["before"] or event["action"]!=sample["command"] or
                event["sequence"]!=sample["cutoff"] or sample["phase"]!="final" or
                receipt_boundary(event,prior,response)!="continuous"):
            raise ValueError("Typed construction changed a source receipt, phase or cutoff")
        frame=prior["frame"][-1]
        last=response["frame"][-1]
        operand=sample["operand"]
        if semantic_digest(operand)!=sample["role"]:
            raise ValueError("Typed construction changed its bound input")
        history=numeric_predecessor(event, receipt) if isolated else prior["action_input"]["id"]
        if isolated and type(sample["previous_action"]) is not type(history):
            raise ValueError("Typed quantity changed the type of its settled predecessor")
        cache={"previous_action":history}
        scope=sample.get("numeric_scope")
        value=read_open_effect_value(expression,operand,frame,cache,numeric_scope=scope)
        expected=value if isinstance(value,list) else [value]
        tables=cache["selected_relation_tables"]
        actual_rows=sorted(tables[quantity or "open-role-pair"])
        original_interface=None if quantity else sorted(cache["selected_count_rows"])
        if (expected!=sample["expected"] or sample["previous_action"]!=history or
                sorted(map(tuple,sample["rows"]))!=actual_rows or
                (None if sample["interface_rows"] is None else sorted(map(tuple,sample["interface_rows"])))!=original_interface):
            raise ValueError("Typed construction changed an original role or output")
        if link := sample.get("output_observation"):
            if output_proofs is None:
                output_proofs = output_observation_proofs(public)
            contract, answer, decision, prediction = recorded_output_observation(public, event, link)
            group = contract["output_observation"]
            if "ports" in group and joint_certificate is None:
                joint_certificate = typed_joint_certificate_reader(public, receipt, output_proofs=output_proofs)
            status = checked_output_observation(contract, answer, decision, event, prior, response, prediction,
                output_proofs, observed_classes, receipt=receipt, joint_certificate=joint_certificate)
            if "ports" in group:
                slot = link.get("port", 0)
                if not 1 <= slot <= len(group["ports"]) or status != ("resolved", "output_class_observed"):
                    raise ValueError("Typed refinement lacks its joint output observation")
                probe = group["ports"][slot-1]
                measured = answer["output_answer"]["ports"][slot-1]
            else:
                probe, measured = group, answer["output_answer"]["value"]
            if (probe["operand"] != operand or probe.get("numeric_scope") != scope
                    or measured != value or status != ("resolved", "output_class_observed")):
                raise ValueError("Typed construction used a different output observation")
            original = output_proofs(probe["definition"], probe["evidence"], probe["origin"])
            if not {s["event"] for s in original["samples"]} <= set(events):
                raise ValueError("Typed refinement discarded its original training domain")
        if predictor_refs:
            operands = [sorted(map(list, guard_operand_rows(defs[ref]["body"], [None], ops, defs, tables)))
                        for ref in predictor_refs]
            if any(not rows for rows in operands):
                raise ValueError("Composition escaped its parent's prediction domain")
            if joint:
                if any(len(rows) != 1 for rows in operands):
                    raise ValueError("Joint output lacks unique original parent predictions")
                readings.append(dict(event=sample["event"], rows=[rows[0] for rows in operands]))
            else:
                rows = operands[0]
                if "input_partition" in proof:
                    if len(rows) != 1:
                        raise ValueError("A residual partition needs a unique original parent prediction")
                    forecasts[sample["event"]] = tuple(rows[0])
                if rows != [expected]:
                    changed.append({"event": sample["event"], "rows": rows})
        if quantity:
            checked_quantity_calibration(public,scope,event,prior,checked)
            _, before_members=scoped_read(scope,frame,cache["groups"])
            seen, after_members=scoped_read(scope,last,components(last))
            if seen!=value:
                raise ValueError("Typed quantity differs from its original response")
            points={p for group in [*before_members,*after_members] for p in group}
            points.update((x,y) for x,y,_ in scope["source"].get("visibility",()))
            if not points:
                points={(x,y) for y,row in enumerate(frame) for x in range(len(row))}
        else:
            points={(x,y) for x,y,_ in operand}
        if expression["family"]=="translation":
            dx,dy=expected
            target={(x+dx,y+dy,c) for x,y,c in operand}
            points.update((x,y) for x,y,_ in target if frame[y][x]!=last[y][x])
            if not has_public_component(last,target):
                raise ValueError("Typed translation target is absent from its source response")
        elif expression["family"]=="pigment" and any(last[y][x]!=expected[0] for x,y,_ in operand):
            raise ValueError("Typed pigment differs from its original response")
        from tests.bench.v14_residual_process import verify_published_source
        for link in sample["residual_sources"]:
            verify_published_source(public,event,link)
        windows=sample["observed_windows"]
        if len(windows)!=len(response["frame"]):
            raise ValueError("Typed evidence omitted an original public phase")
        old=frame
        for i,(window,new) in enumerate(zip(windows,response["frame"],strict=True)):
            if window["phase"]!=i or window["alignment"]!="aligned":
                raise ValueError("Typed evidence changed an original phase boundary")
            for link in window.get("proofs",()):
                if link["window"]!="indexed" or link["phase"]!=i:
                    raise ValueError("Residual evidence moved to another output phase")
                verify_published_source(public,event,link)
            rows=[[x,y,old[y][x],new[y][x]] for x,y in sorted(points)]
            refs=sorted([sample["before"],sample["event"]]) if i==0 else [sample["event"]]
            suffix=("-".join(map(str,next(iter(points)))) if len(points)==1 else semantic_digest(sorted(points)))
            name="screen_transition-"+suffix
            header=[["Integer","timeless"],["Integer","timeless"],["Color","before"],["Color","after"]]
            witnesses=[[r,"witness-"+semantic_digest(dict(kind="atom",parents=[],detail=[name,r],event_reads=refs,
                        scope=[prior["guid"],sample["event"],str(i),"receipt-source","transition"]))] for r in rows]
            witnesses.sort(key=lambda r:json.dumps(r,separators=(",",":"),ensure_ascii=False))
            digest=semantic_digest([header,True,True,True,witnesses])
            if (window["rows"]!=rows or window["sources"]!=refs or window["missing"] or
                    window["read"]!=digest):
                raise ValueError("Typed evidence differs from the original public window or address domain")
            old=new
    if any(len(values) != 2 for values in observed_classes.values()):
        raise ValueError("Typed refinement lacks two confirmed receipts in its new output class")
    context = []
    if partition is not None:
        context = verified_residual_partition(expression, samples, partition, parent=parent, forecasts=forecasts,
                                              joint=(predictor_refs, readings) if joint else None)
    if joint:
        parent_labels = [dict(definition=ref) for ref in predictor_refs]
        parent_rows = [tuple(map(tuple, r["rows"])) for r in readings]
        answers = [tuple(sample["expected"]) for sample in samples]
        if conditioned_joint:
            before_labels = [a for a in partition["attributes"] if "relation" in a]
            joint_rows = [a + b for a, b in zip(parent_rows, context, strict=True)]
            actions = [(a["id"], a.get("x", -1), a.get("y", -1)) for a in (s["command"] for s in samples)]
        else:
            before_labels = []
            joint_rows = parent_rows
            actions = [None] * len(readings)
        distinctions = []
        for port, label in enumerate(parent_labels + before_labels):
            other_outputs = {}
            for i, rows in enumerate(joint_rows):
                key = actions[i], rows[:port] + rows[port+1:]
                previous = other_outputs.setdefault(key, i)
                if answers[previous] != answers[i] and joint_rows[previous][port] != rows[port]:
                    distinctions.append(dict(label, events=[readings[previous]["event"], readings[i]["event"]]))
                    break
            else:
                kind = "input" if conditioned_joint else "parent"
                raise ValueError(f"Joint output lacks a measured distinction for each {kind}")
        derived = dict(definitions=predictor_refs, readings=readings, distinctions=distinctions[:len(parent_labels)])
        recorded = proof.get("prediction_parents")
        if conditioned_joint:
            gain = conditional_output_entropy(parent_rows, actions, answers) - conditional_output_entropy(joint_rows, actions, answers)
            if gain <= 1e-10:
                raise ValueError("A joint before relation adds no measured information within the same action")
            calculated = dict(before=gain, after=0.0, recovered=gain)
            recorded = dict(recorded or {})
            scores = recorded.pop("before_information", {})
            if (not isinstance(scores, dict) or set(scores) != set(calculated) or
                    any(not isinstance(scores[k], str) or not isclose(float(scores[k]), value, abs_tol=1e-10)
                        for k, value in calculated.items())):
                raise ValueError("Joint output changed the information recovered by its before relation")
            derived["before_readings"] = [dict(event=r["event"], values=list(c))
                                          for r, c in zip(readings, context, strict=True)]
            derived["before_distinctions"] = distinctions[len(parent_labels):]
        if recorded != derived:
            raise ValueError("Joint output changed its measured parent readings or distinctions")
    elif parent is None:
        if "prediction_parent" in proof:
            raise ValueError("Output claimed a prediction it did not call")
    elif not changed or proof.get("prediction_parent") != {"definition": parent, "changed": changed}:
        raise ValueError("Composition lacks the measured change to its parent prediction")
    return True


def construction_publication(public):
    source = public / "publication"
    from scripts.v14_public_prefix import public_library_head
    head=public_library_head(public)
    if "construction" not in head:
        return None
    key = head["construction"]
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("Malformed construction reference")
    raw = (source / f"construction-{key}.json").read_bytes()
    if sha256(raw).hexdigest() != key:
        raise ValueError("Constructed library digest differs from the publication")
    return json.loads(raw)


def construction_method_references(wire):
    if wire["kind"] == "ApplyMethod":
        return {wire["method"]}
    return {ref for child in wire.get("args", ()) for ref in construction_method_references(child)}


def guard_binding_support(default, sources, scope):
    retired = {tuple(r["operators"]) for r in sources if r["status"] == "refuted"}
    scopes = defaultdict(set)
    for row in sources:
        key = tuple(row["operators"])
        if row["status"] == "supported" and row["scope"] != scope and key not in retired:
            scopes[key].add(row["scope"])
    return [len(scopes[tuple(b)]) for b in default]


def guard_binding_order(default, sources, scope, *, version=1):
    scores = guard_binding_support(default, sources, scope)
    if version == 1:
        scores = [int(bool(s)) for s in scores]
    return sorted(range(1, len(default) + 1), key=lambda i: -scores[i-1])


def guard_binding_distinction(default, sources, scope, sequence, inputs, *, previous=None):
    """Rebuild an applicability condition from the prior calls, never the new labels."""
    from scripts.v14_public_validation import minimal_distinction_cover

    width = len(default[0])
    if width < 2:
        return None
    calls = dict(enumerate(sources, 1))
    independent = {i for i, r in calls.items()
                   if r["sequence"] < sequence and r["scope"] != scope and r["reads"]
                   and inputs.isdisjoint((r["before"], r["event"], *r["reads"]))}
    positive = [i for i in independent if calls[i]["status"] == "supported"]
    positive.sort()
    if len(positive) < 2:
        return None
    anchor = calls[positive[0]]
    peer = next((i for i in positive if calls[i]["scope"] != anchor["scope"]
                 and calls[i]["operators"] != anchor["operators"] and calls[i]["event"] != anchor["event"]
                 and calls[i]["event"] not in anchor["reads"] and anchor["event"] not in calls[i]["reads"]), None)
    confirmed = {calls[i]["event"] for i in positive}
    negatives = [i for i, r in calls.items()
                 if i in independent and r["status"] == "refuted" and r["event"] not in confirmed]
    if peer is None or not negatives:
        return None
    common = {j+1: col[0] for j, col in enumerate(zip(*(calls[i]["operators"] for i in positive), strict=True))
              if len(set(col)) == 1}
    clauses = [[j for j in common if calls[i]["operators"][j-1] != common[j]] for i in negatives]
    cover = minimal_distinction_cover(clauses, negatives)
    selected = cover["selected"]
    arguments = [common[j] for j in selected]

    def accepts(binding):
        return [binding[j-1] for j in selected] == arguments

    prior = {tuple(r["operators"]) for r in sources}
    recorded = [i for i, b in enumerate(default, 1) if tuple(b) in prior]
    if previous is None:
        previous = recorded
    if (previous != sorted(set(previous)) or not set(recorded).issubset(previous)
            or any(type(i) is not int or not 1 <= i <= len(default) for i in previous)):
        raise ValueError("Guard transfer counted a known binding as new")
    known = set(previous)
    veto, matches = [], []
    if selected:
        veto = [i for i, r in calls.items() if r["status"] == "refuted" and accepts(r["operators"])]
        if not veto:
            matches = [i for i, b in enumerate(default, 1) if i not in known and accepts(b)]
    return dict(positive=positive, witnesses=[positive[0], peer], arguments=arguments,
                previous=previous, cover=cover, veto=veto, matches=matches)


def guard_ordering_reads(search, order):
    if search["version"] < 3:
        return []
    return sorted({ref for block in search["schedules"] if block["advanced"] and order in block["attempted"]
                   for row in block["sources"] for ref in (row["event"], row["before"], *row["reads"])})


def guard_read_origin(seen, scope, port, program, purpose, event, joint):
    """Resolve the first ordinary read separately from the first read for each purpose."""
    purposes = seen.setdefault((scope, port, program), {})
    first, first_for_purpose = not purposes, purpose not in purposes
    original = purposes.setdefault(purpose, event)
    stage = "single" if joint is None else "joint" if joint["kind"] == "new" else "recheck"
    return dict(stage=stage, first=first, first_event=next(iter(purposes.values())),
                first_for_purpose=first_for_purpose, purpose_event=original)


def guard_search_comparison(schedule, proposals):
    """Compare the first fresh successful evaluation on the exact same program set."""
    if len(schedule["attempted"]) != len(schedule["order"]):
        return None
    by_index, outcomes = {}, {}
    for index, attempt in zip(schedule["order"], schedule["attempted"], strict=True):
        if not attempt:
            continue
        row = proposals[attempt-1]
        if row["first"] < schedule["start"]:
            continue
        if row["kind"] == "first_generation":
            if row["outcome"] not in ("supported", "counterexample", "unknown"):
                return None
            outcomes[row["program"]] = row["outcome"]
        by_index[index] = row["program"]

    def first_hit(indices):
        seen = set()
        for index in indices:
            key = by_index.get(index)
            if key is None or key in seen:
                continue
            seen.add(key)
            if outcomes[key] == "supported":
                return dict(program=key, index=index, evaluations=len(seen))
        return None

    original = first_hit(sorted(by_index))
    applied = first_hit(schedule["order"])
    delta = original["evaluations"] - applied["evaluations"] if original else None
    result = dict(original=original, applied=applied, delta=delta, evaluated=len(outcomes))
    if "exact_order" in schedule:
        exact = first_hit(schedule["exact_order"])
        result.update(exact=exact, transfer_delta=exact["evaluations"] - applied["evaluations"] if exact else None)
    return result


def checked_guard_costs(info):
    generation, comparisons, cost = (info[k] for k in ("generation", "comparisons", "cost"))
    outcomes = checked_guard_generation(generation, comparisons)
    if (bool(outcomes["supported"] and not outcomes["evaluation_error"]) != (info["certificate"] is not None)
            or outcomes["evaluation_error"] and (outcomes["evaluation_error"] != 1
                                                or generation["proposals"][-1]["outcome"] != "evaluation_error")):
        raise ValueError("Guard cost changed its completion state")
    return checked_guard_intervals(generation, cost)


def checked_guard_intervals(generation, cost):
    """Recover measured calls and time to the first hit. Never price an unexecuted order."""
    proposals = generation["proposals"]
    rows, maintenance = cost["evaluations"], cost["maintenance"]
    orders = [i for i, p in enumerate(proposals, 1) if p["outcome"] not in ("reused", "unreadable")]
    if (type(cost["version"]) is not int or cost["version"] != 1 or type(cost["elapsed_ns"]) is not int
            or any(type(r["order"]) is not int for r in rows) or [r["order"] for r in rows] != orders
            or len(maintenance) < 2 or maintenance[0]["phase"] != "eligibility" or maintenance[0]["start_ns"] != 0
            or maintenance[-1]["phase"] != "trace" or maintenance[-1]["stop_ns"] != cost["elapsed_ns"]):
        raise ValueError("Guard cost changed its actual evaluation set or enclosing fit")
    timeline = [(2*r["order"]-1, r) for r in rows]
    markers = {}
    after = 0
    for r in maintenance:
        phase, method, joint = (r[k] for k in ("phase", "method", "joint"))
        marker = phase, method, joint
        if (type(r["after"]) is not int or not after <= r["after"] <= len(proposals)
                or type(joint) is not bool or marker in markers
                or phase not in ("eligibility", "ordering", "frontier", "checkpoint", "trace")
                or (phase in ("eligibility", "trace") and (method is not None or joint
                    or r["after"] != (0 if phase == "eligibility" else len(proposals))))
                or phase not in ("eligibility", "trace") and method not in generation["available"]
                or phase in ("frontier", "checkpoint") and not joint):
            raise ValueError("Guard maintenance changed its method or search boundary")
        after = r["after"]
        timeline.append((2*after, r))
        markers[marker] = r
    end = 0
    for _, r in sorted(timeline, key=lambda pair: pair[0]):
        start, stop = r["start_ns"], r["stop_ns"]
        if type(start) is not int or type(stop) is not int or not end <= start <= stop:
            raise ValueError("Overlapping or invalid guard evaluation and maintenance intervals")
        end = stop

    def elapsed(items):
        return sum(r["stop_ns"] - r["start_ns"] for r in items)

    def hit(items, start):
        for n, r in enumerate(items, 1):
            p = proposals[r["order"]-1]
            if p["outcome"] == "supported":
                spent = elapsed(x for x in maintenance if start <= x["start_ns"] and x["stop_ns"] <= r["stop_ns"])
                return dict(order=r["order"], program=p["program"], evaluations=n,
                            elapsed_ns=r["stop_ns"]-start, maintenance_ns=spent)
        return None

    by_order = {r["order"]: r for r in rows}
    blocks = []
    for schedule in generation["search"]["schedules"]:
        method, joint = schedule["method"], schedule.get("joint", False)
        ordering = markers.get(("ordering", method, joint))
        if ordering is None or ordering["after"] + 1 != schedule["start"]:
            raise ValueError("Guard preference has no original ordering interval")
        calls = [by_order[i] for i in schedule["attempted"] if i in by_order]
        first = hit(calls, ordering["start_ns"])
        comparison = schedule["comparison"]
        if comparison is not None:
            applied = comparison["applied"]
            if (comparison["evaluated"] != len(calls) or (applied is None) != (first is None)
                    or first and any(first[k] != applied[k] for k in ("program", "evaluations"))):
                raise ValueError("Guard preference changed the first measured evaluation")
        blocks.append(dict(method=method, joint=joint, evaluations=len(calls), first=first))
    for block in generation.get("joint_bindings", {}).get("blocks", ()):
        frontier = markers.get(("frontier", block["method"], True))
        if frontier is None or frontier["after"]+1 != block["start"]:
            raise ValueError("Guard joint frontier lacks measured maintenance")
    summary = dict(evaluations=len(rows), evaluation_ns=elapsed(rows), maintenance_ns=elapsed(maintenance),
                   first=hit(rows, 0), blocks=blocks)
    if digest(summary) != digest(cost["summary"]):
        raise ValueError("Guard discovery cost differs from its executed calls")
    return dict(summary, elapsed_ns=end, phases={phase: elapsed(r for r in maintenance if r["phase"] == phase)
                                                for phase in sorted({r["phase"] for r in maintenance})})


def checked_guard_withdrawals(generation, *, evidence=None, prefix=None):
    policy = generation.get("repairs")
    if policy is None:
        return
    lineage, failures, sequence = policy["lineage"], policy["failures"], policy["sequence"]
    if (type(policy["version"]) is not int or policy["version"] != 1 or type(sequence) is not int or sequence < 0
            or not lineage or any(k not in ids or ids != sorted(set(ids)) for k, ids in lineage.items())
            or (sequence == 0) != (policy["cutoff"] is None)):
        raise ValueError("Guard repair changed its binding scope or lineage")

    def eligible(row):
        return row["method"] in lineage and row["status"] == "refuted" and 0 < row["sequence"] <= sequence

    if evidence is not None:
        expected = sorted(filter(eligible, evidence), key=lambda r: (r["sequence"], r["query"]))
        if (sequence and prefix.get(policy["cutoff"]) != sequence) or expected != failures:
            raise ValueError("Guard repair omitted earlier counterexamples")
    retired = {r["method"] for r in failures}
    if not all(map(eligible, failures)) or any(retired.intersection(lineage.get(k, ())) for k in generation["available"]):
        raise ValueError("Guard repair used a withdrawn ancestor")


def checked_guard_search(generation, comparisons, *, evidence=None, prefix=None):
    checked_guard_withdrawals(generation, evidence=evidence, prefix=prefix)
    search = generation["search"]
    if type(search["version"]) is not int or search["version"] not in (1,2,3):
        raise ValueError("Unknown guard binding preference")
    inputs = {r[k] for r in comparisons for k in ("event_ref", "before_ref")}
    seen = set()
    for schedule in search["schedules"]:
        method, sources, sequence = schedule["method"], schedule["sources"], schedule["sequence"]
        joint = schedule.get("joint", False)
        default = [tuple(b) for b in schedule["default"]]
        if (type(joint) is not bool or not sources or method not in generation["available"]
                or (method, joint) in seen or not joint and default != sorted(default)
                or len(default) != len(set(default)) or len(default) < 2 or type(sequence) is not int):
            raise ValueError("Guard search lost its original ordered binding set")
        seen.add((method, joint))

        transfer = search["version"] == 3 and len(default[0]) > 1
        if search["version"] == 3 and (not default[0] or any(len(b) != len(default[0]) for b in default)
                or any(len(r["operators"]) != len(default[0]) for r in sources)):
            raise ValueError("Guard transfer changed its parent arity")

        def eligible(row):
            return (row["method"] == method and row["port"] == generation["port"]
                    and (transfer or tuple(row["operators"]) in default) and 0 < row["sequence"] <= sequence
                    and (row["status"] == "refuted" or
                         row["status"] == "supported" and row["sequence"] < sequence
                         and row["scope"] != generation["scope"] and row["reads"]
                         and inputs.isdisjoint([row["event"], row["before"], *row["reads"]])))

        if not all(map(eligible, sources)):
            raise ValueError("Guard preference used an ineligible or overlapping observation")
        if evidence is not None:
            expected = sorted(filter(eligible, evidence), key=lambda r: (r["sequence"], r["query"]))
            if prefix.get(schedule["cutoff"]) != sequence or expected != sources:
                raise ValueError("Guard preference omitted or changed an earlier observed result")
        order = guard_binding_order(default, sources, generation["scope"], version=search["version"])
        if search["version"] == 3:
            previous = (schedule.get("distinction") or {}).get("previous")
            if transfer and evidence is not None:
                known = {tuple(r["operators"]) for r in evidence if r["method"] == method
                         and r["port"] == generation["port"] and 0 < r["sequence"] <= sequence}
                previous = [i for i, b in enumerate(default, 1) if b in known]
            condition = guard_binding_distinction(default, sources, generation["scope"], sequence, inputs,
                                                   previous=previous)
            if (digest(schedule.get("exact_order")) != digest(order) or "distinction" not in schedule
                    or digest(schedule["distinction"]) != digest(condition)):
                raise ValueError("Guard transfer changed its exact baseline or minimal binding distinction")
            support = guard_binding_support(default, sources, generation["scope"])
            preferred = set(condition["matches"]) if condition else set()
            order = sorted(order, key=lambda i: not (support[i-1] or i in preferred))
        elif "distinction" in schedule or "exact_order" in schedule:
            raise ValueError("Unversioned guard transfer")
        if (schedule["order"] != order or schedule["advanced"] != [i for j, i in enumerate(order, 1) if i > j]):
            raise ValueError("Guard preference changed the stable ordering")
        position = schedule["start"]
        if (generation["proposals"] and generation["proposals"][-1]["outcome"] == "evaluation_error"
                and schedule["attempted"] and schedule["attempted"][-1] == len(generation["proposals"])):
            order = order[:len(schedule["attempted"])]
        for i, attempt in zip(order, schedule["attempted"], strict=True):
            if attempt == 0:
                continue
            if type(attempt) is not int or not 1 <= attempt == position <= len(generation["proposals"]):
                raise ValueError("Guard search skipped a generated binding")
            proposal = generation["proposals"][attempt-1]
            if (proposal["kind"] not in ("first_generation", "equivalent_source") or
                    proposal["trace"] != dict(kind="ApplyMethod", method=method, operators=list(default[i-1]))):
                raise ValueError("Guard search did not apply its recorded order")
            position += 1
        if search["version"] >= 2:
            if (schedule["support"] != guard_binding_support(default, sources, generation["scope"])
                    or digest(schedule["comparison"]) != digest(guard_search_comparison(schedule, generation["proposals"]))):
                raise ValueError("Guard transfer changed the evidence scopes or evaluation order")
    return search["schedules"]


def checked_guard_joint_bindings(generation):
    """Replay the ordered product after removing the one-parameter proposals."""
    from itertools import islice, product

    record = generation.get("joint_bindings")
    proposals = generation["proposals"]
    marked = {i for i, p in enumerate(proposals, 1) if "joint_binding" in p}
    schedules = {(s["method"], s.get("joint", False)): s for s in generation.get("search", {}).get("schedules", ())}
    joint_schedules = {key for key, joint in schedules if joint}
    if (marked or joint_schedules) and (not record or record["version"] != 2):
        raise ValueError("Joint guard order lacks a resumable frontier")
    if record is None:
        return
    if type(record["version"]) is not int or record["version"] not in (1, 2) or not record["blocks"]:
        raise ValueError("Unknown joint guard frontier")
    seen = set()
    for block in record["blocks"]:
        method, options, sources = block["method"], block["options"], block["sources"]
        previous, work, position = (block[k] for k in ("previous", "work", "position"))
        identity = digest(["guard-joint-v1", generation["scope"], generation["port"], method, sources, options])
        if (method not in generation["available"] or method in seen or block["identity"] != identity
                or len(options) < 2 or any(not names or names != sorted(set(names)) for names in options)
                or len(sources) != 2 or any(len(s) != len(options) for s in sources)
                or any(type(block[k]) is not int for k in ("previous", "work", "position", "single_start", "start"))
                or not 0 <= previous <= position <= previous + work or work <= 0 or position <= 0
                or type(block["exhausted"]) is not bool):
            raise ValueError("Joint guard changed its operator domain or position")
        seen.add(method)
        singles = set()
        for source in sources:
            for i, names in enumerate(options):
                for name in names:
                    bound = tuple([*source[:i], name, *source[i+1:]])
                    if all(op in allowed for op, allowed in zip(bound, options)):
                        singles.add(bound)
        ordered = sorted(singles)
        schedule = schedules.get((method, False))
        if schedule is not None:
            if (ordered != list(map(tuple, schedule["default"])) or schedule["start"] != block["single_start"]
                    or schedule["attempted"] != block["single_attempted"]):
                raise ValueError("Joint guard replaced its single-parameter search")
            ordered = [ordered[i-1] for i in schedule["order"]]
        attempted = block["attempted"]
        interrupted = (attempted and attempted[-1] == len(proposals)
                       and proposals and proposals[-1]["outcome"] == "evaluation_error")
        # Read only as far as the actual proposal record plus one. The product
        # can exceed machine integer limits even for a small finite vocabulary.
        product_order = (row[::-1] for row in product(*reversed(options)) if row[::-1] not in singles)
        joint = schedules.get((method, True))
        limit = len(attempted)
        if joint is not None:
            if (previous > len(attempted) or joint["start"] != block["start"] + sum(bool(i) for i in attempted[:previous])
                    or joint["attempted"] != attempted[previous:] or previous + len(joint["default"]) != position):
                raise ValueError("Joint guard preference reopened a previous binding")
            limit = position
        prefix = list(islice(product_order, limit + 1))
        if (not attempted or len(attempted) > position
                or not interrupted and (len(attempted) != position or len(prefix) < position
                    or block["exhausted"] != (len(prefix) == position)
                    or not block["exhausted"] and position != previous + work)):
            raise ValueError("Joint guard misstated the unfinished product")
        if joint is None:
            joint_order = list(range(len(attempted)))
        else:
            if list(map(tuple, joint["default"])) != prefix[previous:position] or (
                    sorted(joint["order"]) != list(range(1, position-previous+1))):
                raise ValueError("Joint guard reordered a different product suffix")
            joint_order = [*range(previous), *(previous+i-1 for i in joint["order"])][:len(attempted)]
        if len(prefix) < limit:
            raise ValueError("Joint guard attempted a binding outside its product")
        if record["version"] == 2:
            for i, attempt in zip(joint_order, attempted, strict=True):
                if attempt == 0:
                    continue
                label = dict(kind="recheck" if i < previous else "new", position=i+1)
                if attempt not in marked or digest(proposals[attempt-1]["joint_binding"]) != digest(label):
                    raise ValueError("Joint guard promoted a recheck or lost its original position")
                marked.remove(attempt)
        cursor = block["single_start"]
        for bindings, attempts, start in ((ordered, block["single_attempted"], cursor),
                                          ([prefix[i] for i in joint_order], attempted, block["start"])):
            if not 1 <= start == cursor <= len(proposals)+1:
                raise ValueError("Joint guard changed its proposal boundary")
            for bound, attempt in zip(bindings, attempts, strict=True):
                if type(attempt) is int and attempt == 0:
                    continue
                if type(attempt) is not int or not cursor == attempt <= len(proposals):
                    raise ValueError("Joint guard skipped a binding")
                proposal = proposals[cursor-1]
                if (proposal["kind"] not in ("first_generation", "equivalent_source")
                        or proposal["trace"] != dict(kind="ApplyMethod", method=method, operators=list(bound))):
                    raise ValueError("Joint guard changed its ordered binding")
                cursor += 1
        actual = [i for i, p in enumerate(proposals, 1) if p["kind"] in ("first_generation", "equivalent_source")
                  and p["trace"].get("method") == method]
        if actual != list(range(block["single_start"], cursor)):
            raise ValueError("Joint guard omitted its original proposals")
    if marked or joint_schedules - seen:
        raise ValueError("Joint guard attributed a proposal outside the recovered product")


def checked_guard_generation(generation, comparisons, candidates=None):
    """Reconstruct first producers before attributing a method to a guard."""
    if (type(generation["version"]) is not int or generation["version"] != 1
            or type(generation["port"]) is not int or generation["port"] < 1):
        raise ValueError("Unknown guard generation contract or port")
    proposals = generation["proposals"]
    if "search" in generation:
        checked_guard_search(generation, comparisons)
    checked_guard_joint_bindings(generation)
    available = set(generation["available"])
    first, accepted, outcomes = {}, {}, Counter()
    for order, row in enumerate(proposals, 1):
        kind, program, outcome = row["kind"], row["program"], row["outcome"]
        prior = first.setdefault(program, order)
        reuse = kind in ("definition_compression", "equivalent_source")
        if (not re.fullmatch(r"[a-f0-9]{64}", program) or type(row["order"]) is not int
                or type(row["first"]) is not int or (row["order"], row["first"]) != (order, prior)
                or row["connectivity"] not in (4, 8)
                or kind not in ("ordinary", "first_generation", "method_composition",
                                "definition_compression", "equivalent_source", "published_relation_join")
                or reuse != (prior != order) or reuse != (outcome == "reused")
                or outcome not in ("reused", "supported", "counterexample", "unknown", "unreadable", "evaluation_error")):
            raise ValueError("Guard proposal changed its first producer or repeated an evaluation")
        if "repair_cover" in row and (kind != "method_composition" or len(row.get("parents", ())) != 1
                or outcome == "supported" and "omissions" not in row):
            raise ValueError("A multi-condition repair must originate from one failed method")
        if kind == "method_composition":
            parents = row.get("parents", ())
            if not parents or any(type(p) is not int or not 0 < p < order
                                  or proposals[p-1]["kind"] != "first_generation"
                                  or proposals[p-1]["outcome"] != "counterexample" for p in parents):
                raise ValueError("Guard join omitted the failed method terms that supplied its clauses")
        if reuse or kind == "first_generation" or "trace" in row:
            methods = construction_method_references(row["trace"])
            if not methods or not methods <= available:
                raise ValueError("Guard generation used an unavailable method")
        for reason in ("counterexample", "unknown"):
            if reason not in row:
                if reason == outcome:
                    raise ValueError("Failed guard proposal lacks its source comparison")
                continue
            failed = row[reason]
            index = failed["index"]
            if type(index) is not int or not 0 < index <= len(comparisons):
                raise ValueError("Guard failure escaped the frozen example set")
            source = comparisons[index-1]
            actual, expected = failed["observed"], source["verdict"]
            if (expected not in ("proven", "disproven") or actual == expected
                    or actual not in ("proven", "disproven", "unknown_truth")
                    or (reason == "unknown") != (actual == "unknown_truth")
                    or outcome not in (reason, "counterexample")
                    or "dag" in source and failed["witness"] is not None and failed["witness"] not in source["dag"]):
                raise ValueError("Guard failure changed the observed source or treated unknown as false")
        if outcome == "supported":
            accepted[program] = row
        outcomes[outcome] += 1
    if candidates is None:
        return outcomes
    if set(accepted) != {sha256(c["program"].encode()).hexdigest() for c in candidates}:
        raise ValueError("Guard publication changed the successfully evaluated programs")
    for candidate in candidates:
        program = sha256(candidate["program"].encode()).hexdigest()
        original = accepted[program]
        generators = set(candidate["generators"])
        use = candidate.get("construction_method")
        if (original["connectivity"] != candidate["connectivity"]
                or original["kind"] == "ordinary" and original["generator"] not in generators
                or ("typed_construction_method" in generators) != (use is not None)):
            raise ValueError("Guard generation changed its source or connectivity")
        if use is None:
            continue
        attribution = use.get("generation") or {}
        order = attribution.get("order")
        if type(order) is not int or not 0 < order <= len(proposals):
            raise ValueError("Guard method lost its proposal order")
        row = proposals[order-1]
        body = candidate["entry"]["definition"]["body"]
        expected_origin = dict(version=1, kind=row["kind"], order=order, first=first[program])
        if "joint_binding" in row:
            expected_origin["joint_binding"] = row["joint_binding"]
        if "repair_transfer" in row:
            transfer = row["repair_transfer"]
            from tests.bench.v18_guard_repair import checked_transfer
            if row["kind"] != "first_generation":
                raise ValueError("Only an original guard application can claim repair transfer")
            checked_transfer(transfer, comparisons)
            expected_origin["repair_transfer"] = transfer
        if (row["program"] != program or row.get("trace") != use["term"]
                or use["port"] != generation["port"] or term_text(body, ["$0"]) != candidate["program"]
                or attribution != expected_origin
                or (original["kind"] == "ordinary") != bool(generators - {"typed_construction_method"})
                or original["kind"] != "ordinary" and order != first[program]):
            raise ValueError("Guard application changed its original generation or bound expression")
        if row["kind"] == "definition_compression":
            def size(wire):
                return len(json.dumps(wire, ensure_ascii=False, separators=(",", ":")).encode())
            if size(use["term"]) >= size(body):
                raise ValueError("A guard rewrite did not shorten its original definition")
        if row["kind"] == "method_composition":
            parents = [proposals[p-1]["trace"] for p in row["parents"]]
            if parents != [arg for arg in use["term"]["args"] if construction_method_references(arg)]:
                raise ValueError("Composed guard changed the traces of its method operands")
    return outcomes


def guard_role_order(cert):
    """Map original positions to actual occurrence positions. Equal event ids are not unique."""
    report = cert["role_recall"]
    fields = {"query", "positions", "order", "ties", "prior_events", "first_valid", "control"}
    rows, choices = cert["comparison"], cert["candidates"]
    if type(report) is not dict or set(report) != fields or report["control"] is not False:
        raise ValueError("Unexpected guard reranking grant")
    positions, order, query, sizes = (report[k] for k in ("positions", "order", "query", "ties"))
    prior = report["prior_events"]
    if (type(query) is not int or not 1 <= query <= len(rows)
            or not all(type(xs) is list and xs and all(type(n) is int and n > 0 for n in xs)
                       for xs in (positions, order, sizes))
            or query in positions or positions != sorted(set(positions)) or positions[-1] > len(rows)
            or sorted(order) != list(range(1, len(positions) + 1)) or order == sorted(order)
            or sum(sizes) != len(order) or type(prior) is not list or len(prior) != len(rows)
            or not choices or report["first_valid"] != choices[0]["entry"]["stable_id"]):
        raise ValueError("Incomplete guard reranking")
    mapping = list(range(len(rows)))
    cursor = 0
    for size in sizes:
        chunk = order[cursor:cursor + size]
        if chunk != sorted(chunk):
            raise ValueError("Reordered guard tie")
        cursor += size
    for dest, j in zip(positions, order, strict=True):
        mapping[positions[j-1]-1] = dest-1
    domain = [rows[i] for i in mapping]
    selected = [domain[i-1] for i in positions]
    if (prior != [r["event_ref"] for r in domain]
            or cert["recalled_events"] != list(dict.fromkeys(r["event_ref"] for r in rows))
            or any(row["before_ref"] == domain[query-1]["before_ref"]
                   or row["event_ref"] == prior[query-1] for row in selected)
            or not {"proven", "disproven"} <= {row["verdict"] for row in selected}):
        raise ValueError("Changed guard query or lost competition")
    return mapping


def check_guard_witness_closure(cert):
    """Replay all retained guard dependencies, including failed generation paths."""
    if "role_recall" in cert:
        guard_role_order(cert)
    if "witness_closure" not in cert:
        return  # Historical packets kept the unfiltered evaluation table.
    account = cert["witness_closure"]
    if (type(account) is not dict or set(account) != {"version", "offered", "retained"}
            or not all(type(v) is int for v in account.values()) or account["version"] != 1
            or not 0 <= account["retained"] <= account["offered"]):
        raise ValueError("Invalid guard witness accounting")
    comparisons = cert["comparison"]
    missing = [[] for _ in comparisons]
    for proposal in cert.get("guard_generation", {}).get("proposals", ()):
        for kind in ("counterexample", "unknown"):
            if kind not in proposal:
                continue
            failure = proposal[kind]
            index = failure["index"]
            if type(index) is not int or not 1 <= index <= len(comparisons):
                raise ValueError("Invalid failed guard source")
            if failure["witness"] is not None:
                missing[index - 1].append(failure["witness"])
    retained = 0
    for row, pending in zip(comparisons, missing, strict=True):
        dag = row["dag"]
        if type(dag) is not dict or len(row["witnesses"]) != len(cert["candidates"]):
            raise ValueError("Changed guard witness population")
        pending.extend(w for w in row["witnesses"] if w is not None)
        reached = set()
        while pending:
            ref = pending.pop()
            if type(ref) is not str or ref not in dag:
                raise ValueError("Omitted guard witness dependency")
            if ref in reached:
                continue
            reached.add(ref)
            node = dag[ref]
            if (type(node) is not dict or ref != "witness-" + digest(node)
                    or type(node.get("parents")) is not list
                    or not all(type(p) is str for p in node["parents"])
                    or node["parents"] != sorted(set(node["parents"]))):
                raise ValueError("Changed guard witness dependency")
            pending.extend(node["parents"])
        if reached != dag.keys():
            raise ValueError("Unreferenced guard witness")
        retained += len(reached)
    if retained != account["retained"]:
        raise ValueError("Incomplete guard witness accounting")


def guard_method_packet(public, ref):
    if not re.fullmatch(r"[0-9a-f]{64}", ref):
        raise ValueError("Invalid guard certificate identity")
    packet = load(public / "publication/constructed" / (ref + ".json"))
    if packet["certificate_sha256"] != ref or digest(packet["certificate"]) != ref:
        raise ValueError("Construction method changed its guard certificate")
    cert = packet["certificate"]
    check_guard_witness_closure(cert)
    if "guard_generation" in cert:
        checked_guard_generation(cert["guard_generation"], cert["comparison"], cert["candidates"])
    elif any("generation" in c.get("construction_method", {}) for c in cert["candidates"]):
        raise ValueError("Guard method generation lost its original proposal history")
    return packet


def guard_repair_source(packet, candidate, position, receipt):
    """Recover an actual false positive and both missing-arm counterexamples."""
    use = candidate.get("construction_method", {})
    origin = use.get("generation", {})
    if origin.get("kind") != "method_composition":
        return None
    cert = packet["certificate"]
    generation = cert["guard_generation"]
    order = origin["order"]
    proposal = generation["proposals"][order-1]
    if "omissions" not in proposal or not isinstance(generation["scope"], str):
        return None
    wire = candidate["entry"]["definition"]["body"]
    trace = use["term"]
    omissions = proposal["omissions"]
    if (proposal["kind"] != "method_composition" or proposal["outcome"] != "supported"
            or proposal["first"] != order or proposal["trace"] != trace or trace["kind"] != "Call"
            or len(wire["args"]) != 2 or len(trace["args"]) != 2 or len(omissions) != 2
            or trace["operator"] != wire["operator"] or use["port"] != generation["port"]):
        raise ValueError("Guard repair lost its original first composition")
    slots = [i for i,arg in enumerate(trace["args"]) if arg["kind"] == "ApplyMethod"]
    if not slots:
        raise ValueError("Guard repair lacks an applied parent")
    for slot, prior in zip(slots, proposal["parents"], strict=True):
        parent = generation["proposals"][prior-1]
        original = term_text(wire["args"][slot], ["$0"])
        if (not 0 < prior < order or parent["first"] != prior or parent["kind"] != "first_generation"
                or parent["outcome"] != "counterexample" or parent["trace"] != trace["args"][slot]
                or parent["program"] != sha256(original.encode()).hexdigest()
                or parent["connectivity"] != proposal["connectivity"]
                or parent["counterexample"]["index"] != omissions[1-slot]
                or parent["counterexample"]["observed"] != "proven"):
            raise ValueError("Guard repair parent did not generate the original false positive")
    events = []
    for index in omissions:
        if type(index) is not int or not 1 <= index <= len(cert["comparison"]):
            raise ValueError("Guard omission lies outside the original comparison")
        c = cert["comparison"][index-1]
        if c["verdict"] != "disproven" or c["witnesses"][position] is None:
            raise ValueError("Guard correction did not exclude a measured negative")
        events.append(c["event_ref"])
    if len(set(events)) != 2:
        return None
    repair = dict(port=use["port"], scope=generation["scope"], order=order,
                  parents=proposal["parents"], omissions=events)
    if "repair_cover" in proposal:
        cover = proposal["repair_cover"]
        indices = [cover["omit_parent"], *(d["source"] for d in cover["cover"]["deletion"])]
        if (slots != [0] or trace["args"][1] != wire["args"][1]
                or omissions != [cover["omit_parent"], cover["negative"][0]]
                or any(type(i) is not int or not 0 < i <= len(cert["comparison"])
                       or cert["comparison"][i-1]["verdict"] != "disproven"
                       or cert["comparison"][i-1]["witnesses"][position] is None for i in indices)
                or len({cert["comparison"][i-1]["event_ref"] for i in indices}) != len(indices)):
            raise ValueError("Guard repair failed to identify the parent and each private omission")
        repair["repair_cover"] = cover
    if receipt is not None:
        from tests.bench.v14_construction_process import checked_guard_omissions
        checked_guard_omissions(packet, candidate, omissions, receipt, cover=repair.get("repair_cover"))
    return repair


def guard_repair_dependencies(ref, methods):
    relevant = set()
    pending = [ref]
    while pending:
        current = pending.pop()
        if current in relevant:
            continue
        relevant.add(current)
        pending.extend(construction_method_references(methods[current]["body"]))
    repairs = {key for key in relevant if "repair" in methods[key]}
    while True:
        dependents = {k for k in relevant-repairs if construction_method_references(methods[k]["body"]) & repairs}
        if not dependents:
            return sorted(repairs)
        repairs.update(dependents)


def verify_guard_repair_use(generation, refs, methods):
    for ref in refs:
        lineage = guard_repair_dependencies(ref, methods)
        if not lineage:
            continue
        policy = generation.get("repairs") or {}
        if (ref not in generation["available"] or not isinstance(generation["scope"], str)
                or policy.get("lineage", {}).get(ref) != lineage
                or any(r["method"] in lineage for r in policy["failures"])
                or any(s["port"] != generation["port"] or s["scope"] == generation["scope"]
                       for key in lineage for s in methods[key].get("repair", {}).get("sources", ()))):
            raise ValueError("Guard repair used a withdrawn or nonindependent ancestor")


def repair_width(source):
    return len(source["repair_cover"]["cover"]["selected"]) if "repair_cover" in source else 0


def guard_method_source(row, defs, read_guard, receipt, methods):
    cert = row.get("guard_certificate")
    if cert is None or read_guard is None:
        return None
    packet = read_guard(cert)
    certificate = packet["certificate"]
    match = next(((i, c) for i, c in enumerate(certificate["candidates"])
                  if c["entry"]["stable_id"] == row["stable_id"]), None)
    if match is None:
        raise ValueError("Guard method lacks its original compiled program")
    index, candidate = match
    definition = candidate["entry"]["definition"]
    if defs[row["stable_id"]] != definition or any(text != candidate["program"] for text in row["inputs"]):
        raise ValueError("Guard method changed its original compiled program")
    compared = {}
    for comparison in certificate["comparison"]:
        if comparison["verdict"] in ("proven", "disproven") and comparison["witnesses"][index] is not None:
            compared.setdefault(comparison["event_ref"], comparison)
    if list(compared) != row["events"] or {r["verdict"] for r in compared.values()} != {"proven", "disproven"}:
        raise ValueError("Guard method lacks actual positive and negative comparisons")
    if receipt is not None:
        from tests.bench.v16_relation_evidence import verify_guard_method_examples

        verify_guard_method_examples(packet, candidate, compared.values(), receipt)
    use = candidate.get("construction_method")
    if use and "repair_transfer" in use.get("generation", {}):
        transfer = use["generation"]["repair_transfer"]
        left, right = methods[use["term"]["method"]]["repair"]["sources"]
        width = repair_width(left)
        indices = transfer.get("condition_omissions")
        if (width != repair_width(right) or transfer["version"] != (2 if width else 1)
                or indices is not None and (len(indices) != width+1 or
                    any(certificate["comparison"][i-1]["witnesses"][index] is None for i in indices))):
            raise ValueError("Guard transfer changed its learned repair width or original witnesses")
        if receipt is not None:
            from tests.bench.v14_construction_process import checked_guard_omissions
            checked_guard_omissions(packet, candidate, transfer["omissions"], receipt, transfer=transfer, width=width)
    ports = row["ports"]
    if (use != row.get("guard_method_application") or use and any(p != use["port"] for p in ports)
            or "composition" in candidate and any(p != candidate["composition"]["port"] for p in ports)):
        raise ValueError("Guard method changed its effect port or application")
    result = definition["result_sort"]
    header = "guard_" + digest([definition["parameter_sorts"], result, certificate.get("count_domain"),
                               candidate["connectivity"]])
    refs = [cert, *candidate.get("composition", {}).get("certificates", ())]
    reads = {row[k] for ref in refs for row in read_guard(ref)["certificate"]["comparison"]
             for k in ("event_ref", "before_ref")}
    row_ref = digest([row["stable_id"], cert, row["events"], ports])
    source = dict(header=header, question=cert, reads=reads, wires=[definition["body"]], results=[result],
                  generation=certificate.get("guard_generation"),
                  repair=guard_repair_source(packet, candidate, index, receipt))
    return row_ref, source, [dict(use, root=1)] if use else []


def construction_path(method, selected):
    """Resolve only the branch named by this use, including legacy first-path uses."""
    if method["id"] not in selected:
        return method
    ref = method["id"]
    for path in method.get("support_paths", ()):
        if digest([ref, path["sources"]]) == selected[ref]:
            return path
    raise ValueError("Unpublished construction method support")


def construction_derivations(published):
    primary = dict(published)
    paths = primary.pop("support_paths", None)
    yield primary
    if "support_paths" not in published:
        return
    if not isinstance(paths, list) or not paths:
        raise ValueError("Empty construction proofs")
    fields = {"sources", "reads", "questions", "bindings", "repair"}
    program = {k: v for k, v in primary.items() if k not in fields}
    for path in paths:
        if not isinstance(path, dict) or set(path) - fields or not {"sources", "reads", "questions"} <= path.keys():
            raise ValueError("Construction proof changed its program or omitted sources")
        yield {**program, **path}


def verify_construction_methods(record, defs, *, read_guard=None, receipt=None):
    from scripts.v14_public_validation import typed_publication_training_reads

    methods, rows = record.get("methods", ()), record["evidence"]
    if not methods and not any("method_applications" in row.get("typed_evidence", {}) or
                               "guard_method_application" in row for row in rows):
        return
    guarded_sources = set()
    operators = {op["symbol"]: op for op in record["signature"]["operators"]}
    operators.update({ref: dict(inputs=d["parameter_sorts"], output=d["result_sort"]) for ref, d in defs.items()})
    columns = {s["id"]: s["descriptor"]["columns"] for s in record["signature"]["sorts"]
               if s.get("descriptor", {}).get("kind") == "relation"}
    pending = defaultdict(list)
    claimed = set()
    for ordinal, method in (pair for m in methods for pair in enumerate(construction_derivations(m))):
        if len(method["sources"]) != 2:
            raise ValueError("Construction method needs two source traces")
        for origin in method["sources"]:
            key = origin["row"], origin["root"]
            if key in claimed:
                raise ValueError("A construction trace contributes savings to two methods")
            claimed.add(key)
            if method["header"].startswith("guard_"):
                guarded_sources.add(origin["row"])
        pending[method["sources"][-1]["row"]].append((ordinal, method))
    revealed, sources, checked_domains = {}, {}, set()

    def ports(name):
        op = operators[name]
        return {k: op[k] for k in ("inputs", "output")}

    def before_wire(wire):
        if wire["kind"] == "Param":
            return True
        if wire["kind"] != "Call":
            return False
        name = wire["operator"]
        op = operators[name]
        if any(sort != "SceneBefore" and (sort not in columns or any(c[1] not in ("before", "timeless")
               for c in columns[sort])) for sort in [*op["inputs"], op["output"]]):
            return False
        if name in defs:
            legal = before_wire(defs[name]["body"])
        else:
            desc = op.get("descriptor", {})
            kind = desc.get("kind")
            legal = (desc["layout"]["phase"] == "before" if kind == "Atom"
                     else kind in ("Join", "Project", "Union", "SelectEqual", "CountDistinct"))
        return legal and all(map(before_wire, wire["args"]))

    def expand(wire, header, args=()):
        def resolve(ref):
            return args[ref - 1] if type(ref) is int and 0 < ref <= len(args) else ref
        if wire["kind"] == "Call":
            return dict(kind="Call", operator=resolve(wire["operator"]),
                        args=[expand(child, header, args) for child in wire["args"]])
        if wire["kind"] == "ApplyMethod":
            method = revealed[wire["method"]]
            bound = [resolve(ref) for ref in wire["operators"]]
            if header != method["header"] or [ports(ref) for ref in bound] != method["parameters"]:
                raise ValueError("Construction method changed its bound operator contract")
            return expand(method["body"], header, bound)
        return wire

    def fit(pattern, original, parameters):
        values = {}

        def bind(ref, name):
            if type(ref) is int:
                return (0 < ref <= len(parameters) and parameters[ref - 1] == ports(name)
                        and values.setdefault(ref, name) == name)
            return ref == name

        def matches(p, x):
            kind = p["kind"]
            if kind != x["kind"]:
                return False
            if kind == "ApplyMethod":
                return (p["method"] == x["method"] and len(p["operators"]) == len(x["operators"])
                        and all(bind(a, b) for a, b in zip(p["operators"], x["operators"])))
            if kind == "Call":
                return (bind(p["operator"], x["operator"]) and len(p["args"]) == len(x["args"])
                        and all(matches(a, b) for a, b in zip(p["args"], x["args"])))
            return p == x

        if not matches(pattern, original) or len(values) != len(parameters):
            raise ValueError("Construction method does not preserve its original call positions")
        return [values[i] for i in range(1, len(parameters) + 1)]

    def length(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode())

    for row in rows:
        proof = row.get("typed_evidence")
        if proof is None:
            needed = "guard_method_application" in row or ("guard_certificate" in row
                and digest([row["stable_id"], row["guard_certificate"], row["events"], row["ports"]]) in guarded_sources)
            guarded = guard_method_source(row, defs, read_guard if needed else None, receipt, revealed)
            if guarded is None:
                if "guard_method_application" in row:
                    raise ValueError("Construction method lacks its original guard publication")
                continue
            row_ref, source, uses = guarded
            if not before_wire(source["wires"][0]):
                raise ValueError("Guard method source is outside the before-relation language")
        else:
            op = operators[defs[row["stable_id"]]["body"]["operator"]]
            layout = op["descriptor"]["layout"]
            header = "rel_" + digest(dict(kind="relation", version="relation-columns-v1",
                                         columns=[c for sort in op["inputs"] for c in columns[sort]]))
            source = dict(header=header, question=proof["question"], reads=typed_publication_training_reads(proof),
                          wires=[*layout["head"], layout["constraint"]],
                          results=[c[0] for c in columns[op["output"]]] + ["Boolean"])
            uses = proof.get("method_applications", ())
            row_ref = digest([row["stable_id"], proof["question"], proof["evidence_ref"], proof.get("catalog"),
                              proof["structure"].get("role_layout"), uses])
        header, question, reads, wires = (source[k] for k in ("header", "question", "reads", "wires"))
        traces, replaced, supports = wires.copy(), set(), {}
        for use in uses:
            root = use["root"] - 1
            deps = construction_method_references(use["term"])
            selected = use.get("supports", {})
            if "supports" in use and (not isinstance(selected, dict) or not selected or set(selected) - deps
                                      or header.startswith("guard_")):
                raise ValueError("Construction proof changed its applied method")
            supports[root] = {ref: construction_path(revealed[ref], selected) for ref in deps}
            if (type(use["root"]) is not int or not 0 <= root < len(wires) or root in replaced or not deps
                    or any(question in path["questions"] or reads.intersection(path["reads"])
                           for ref in deps for path in (revealed[ref], *revealed[ref].get("support_paths", ())))
                    or expand(use["term"], header) != wires[root]):
                raise ValueError("Construction method used its own sources or changed the actual query")
            if header.startswith("guard_") and use["reads"] != sorted({r for ref in deps for r in revealed[ref]["reads"]}):
                raise ValueError("Guard method changed its source dependencies")
            if header.startswith("guard_"):
                verify_guard_repair_use(source["generation"], deps, revealed)
                if source["generation"] and question not in checked_domains:
                    for block in source["generation"].get("joint_bindings", {}).get("blocks", ()):
                        method = revealed[block["method"]]
                        if method["bindings"] != block["sources"] or any(ports(op) != parameter
                                for parameter, names in zip(method["parameters"], block["options"], strict=True)
                                for op in names):
                            raise ValueError("Joint guard changed an original method port")
                    checked_domains.add(question)
                origin = use.get("generation", {})
                direct = (origin.get("kind") == "first_generation" and use["term"]["kind"] == "ApplyMethod"
                          and "repair" in revealed[use["term"]["method"]])
                if direct != ("repair_transfer" in origin):
                    raise ValueError("Guard method changed the transfer credit of its first producer")
            traces[root] = use["term"]
            replaced.add(root)
        sources[row_ref] = dict(source, traces=traces, supports=supports)
        for ordinal, method in pending.pop(row_ref, ()):
            body, params = method["body"], method["parameters"]
            identity = "method_" + digest([method["header"], method["result"], params, body])
            previous = revealed.get(identity)
            if (identity != method["id"] or not params or
                    ordinal != (1 + len(previous.get("support_paths", ())) if previous else 0)):
                raise ValueError("Construction method identity changed")
            parents = construction_method_references(body)
            required_reads, questions = set(), set()
            samples, refits, bound = [], [], []
            for origin in method["sources"]:
                source = sources[origin["row"]]
                port = origin["root"] - 1
                if (type(origin["root"]) is not int or not 0 <= port < len(source["wires"])
                        or source["header"] != header or source["results"][port] != method["result"]
                        or (samples and (source["reads"] & samples[0]["reads"]
                                         or source["question"] == samples[0]["question"]))):
                    raise ValueError("Construction method lacks independent compatible sources")
                trace = source["traces"][port]
                for parent in parents:
                    chosen = source["supports"][port][parent]
                    required_reads.update(chosen["reads"])
                    questions.update(chosen["questions"])
                operators_bound = fit(body, trace, params)
                if expand(body, header, operators_bound) != source["wires"][port]:
                    raise ValueError("Construction method fails ordinary source reconstruction")
                samples.append(source)
                refits.append(trace)
                bound.append(operators_bound)
                required_reads.update(source["reads"])
                questions.add(source["question"])
            substitutions = list(zip(*bound))
            a, b = (sample.get("repair") for sample in samples)
            repair = (a and b and a["port"] == b["port"] and a["scope"] != b["scope"]
                      and repair_width(a) == repair_width(b))
            if repair:
                if (not parents or body["kind"] != "Call" or not isinstance(body["operator"],str)
                        or operators[body["operator"]]["descriptor"]["kind"] != "Join"
                        or digest(method.get("repair")) != digest(dict(version=1,sources=[a,b]))):
                    raise ValueError("Guard repair lost the independent failed parent applications")
            elif "repair" in method:
                raise ValueError("A compressed expression alone does not establish a repair")
            encoded = length(method) + sum(length(dict(kind="ApplyMethod", method=identity, operators=values))
                                           for values in bound)
            if (any(a == b for a, b in substitutions) or len(set(substitutions)) != len(params)
                    or method["reads"] != sorted(required_reads) or method["questions"] != sorted(questions)
                    or header.startswith("guard_") and method.get("bindings") != bound
                    or not repair and encoded >= sum(map(length, refits))):
                raise ValueError("Construction method changed its shared bindings, evidence, or cost")
            if not ordinal:
                revealed[identity] = method
            else:
                earlier = [previous, *previous.get("support_paths", ())]
                if (not required_reads or ("repair" in previous) != ("repair" in method)
                        or any(required_reads.intersection(p["reads"]) or questions.intersection(p["questions"])
                               for p in earlier)):
                    raise ValueError("Construction method reused a dependent support")
                previous.setdefault("support_paths", []).append(method)
    if pending:
        raise ValueError("Construction method lacks its original published source traces")


def construction_sources(public,*,original=None):
    from scripts.v14_public_validation import output_observation_proofs, typed_joint_certificate_reader

    record = construction_publication(public)
    if record is None:
        return {}, {}
    defs = {}
    for e in record["entries"]:
        d, ref = e["definition"], e["stable_id"]
        identity = digest([d["parameter_sorts"], d["result_sort"], term_text(d["body"]), d["semantic_digest"]])
        if ref != "lib_" + identity or set(d["dependencies"]) - defs.keys():
            raise ValueError("Definition or its dependencies changed")
        defs[ref] = d
    sources = defaultdict(list)
    paths = grounded_inputs(public,original=original)
    tables={(e["stable_id"],e["typed_evidence"]["evidence_ref"]):e for e in record["evidence"] if "typed_evidence" in e}
    output_proofs = output_observation_proofs(public, evidence=record["evidence"], methods=record.get("methods", ()))
    typed_ids = {ref for ref, _ in tables}
    archive = original or public

    def receipt(identity):
        event = load(archive / "events" / (identity + ".json"))
        return event, public_response(archive, event)

    verify_construction_methods(record, defs, read_guard=lambda ref: guard_method_packet(public, ref), receipt=receipt)
    joint_reader = typed_joint_certificate_reader(public, receipt, source_public=archive, output_proofs=output_proofs)
    checked=set()
    def verified(parent):
        key=id(parent)
        if key not in checked:
            verified_typed_source(original or public,parent["typed_evidence"],parent["events"],parent["stable_id"],
                                  output_proofs=output_proofs,joint_certificate=joint_reader)
            checked.add(key)
        return True
    for e in record["evidence"]:
        events, ref = e["events"], e["stable_id"]
        proof = e.get("typed_evidence", {})
        partition = proof.get("input_partition", {})
        if partition.get("version") in (6, 7) and any(
                a["relation"] not in defs for a in partition["attributes"] if "relation" in a):
            raise ValueError("Residual before relation lacks published source evidence")
        parent = proof.get("prediction_parent")
        parents = set(proof.get("prediction_parents", {}).get("definitions", ()))
        if parent is not None:
            parents.add(parent["definition"])
        if not parents <= typed_ids:
            raise ValueError("Composition lacks its parent's published source evidence")
        if len(events) < 2 or len(set(events)) != len(events):
            raise ValueError("Definition lacks distinct confirmed source interventions")
        grounded=True
        for event,t,args,port in zip(events,e["inputs"],e["substitutions"],e["ports"],strict=True):
            if term_text(defs[ref]["body"], args) != t or port < 0:
                raise ValueError("Definition does not replay its original typed relation")
            text=unpack_term(t,defs)
            grounded &= any(port<len(row) and text==row[port] for row in paths.get(event,()))
        if ("typed_evidence" in e or "derived_head" in e) and all(
                ((original or public)/"events"/(event+".json")).is_file() for event in events):
            if "derived_head" in e:
                h=e["derived_head"]
                parent=tables[h["output"],h["evidence_ref"]]
                if {"input_partition", "prediction_parent", "prediction_parents"} & parent["typed_evidence"].keys():
                    raise ValueError("Conditioned output published a scalar without its input constraint")
                ops={o["symbol"]:o for o in record["signature"]["operators"]}
                layout=ops[defs[h["output"]]["body"]["operator"]]["descriptor"]["layout"]
                def rebound(w):
                    if w["kind"]=="Param":
                        return dict(kind="Param",index=h["columns"].index(w["index"]))
                    return {**w,"args":[rebound(x) for x in w["args"]]} if w["kind"]=="Call" else w
                if (parent["events"]!=events or h["columns"]!=sorted(set(h["columns"])) or
                        rebound(layout["head"][h["port"]-1])!=defs[ref]["body"] or
                        [layout["parameter_sorts"][i] for i in h["columns"]]!=defs[ref]["parameter_sorts"]):
                    raise ValueError("Learned scalar lost its original output ports")
                grounded=verified(parent)
            else:
                grounded=verified(e)
        if "joint_evidence" in e and all(((original or public)/"events"/(event+".json")).is_file() for event in events):
            joint = e["joint_evidence"]
            certificate = joint_reader(joint["certificate"])
            compiled = certificate["compiled"]["definition"]
            samples = [{k: sample[k] for k in ("event", "before", "inputs", "row")} for sample in certificate["sources"]]
            if (certificate["version"] not in (2, 3) or compiled["stable_id"] != ref or compiled["definition"] != defs[ref]
                    or not set(joint["definitions"]) <= typed_ids or joint["definitions"] != certificate["definitions"]
                    or events != [sample["event"] for sample in samples] or joint["samples"] != samples):
                raise ValueError("Published joint effect changed its original source certificate")
            grounded = True
        if grounded:
            sources[ref].append(events)
    return defs, sources


def edge_value(claim, before, after, groups):
    color, old, new = claim["color"], tuple(claim["source"]), tuple(claim["box"])
    def rect(b):
        left, top, right, bottom = b
        return {(x, y) for x in range(left, right+1) for y in range(top, bottom+1)}
    a, b = rect(old), rect(new)
    if any(y < 0 or y >= len(f) or x < 0 or x >= len(f[y]) for x, y in a | b for f in (before, after)):
        return None
    if not any(c == color and s == b for c, s in groups):
        return False
    exclusion, smaller = (a - b, after) if len(a)>len(b) else (b - a, before)
    return all(smaller[y][x] != color for x,y in exclusion)


def rectangles(groups):
    found = {}
    for color, cells in groups:
        left, right = min(x for x, _ in cells), max(x for x, _ in cells)
        top, bottom = min(y for _, y in cells), max(y for _, y in cells)
        if len(cells) == (right - left + 1) * (bottom - top + 1):
            found[left, top, right, bottom] = color
    return found


def endpoint_port_matches(claim, q, edge):
    operand, expected, variable = q["operand"], q["expected"], q.get("variable")
    window, phase = q["window"], q["phase"]
    if window == "recovery":
        return phase == -1 and any(r["operand"] == operand and r["expected"] == expected
                                   and (claim["kind"] != "joint_support" or r.get("independent") is q["independent"])
                                   for r in claim.get("recovery", ()))
    if operand[0] == "part":
        claim, operand = claim["claims"][operand[1] - 1], operand[2]
    kind = operand[0]
    if kind == "edge":
        source, target, color = operand[1:]
        return (claim["kind"] == "edge_displacement" and expected is True and
                (source, target, color) == (claim["source"], claim["box"], claim["color"]) and
                (variable is None or (1 <= edge <= 4 and variable == [kind, source, color, edge, window, phase]
                                      and q["predicted_value"] == target[edge - 1])))
    if kind == "slot":
        index, target, sources = operand[1:]
        port = claim["ports"][index - 1]
        return (target == port["box"] and sources == port["sources"] and expected == port["expected"] and
                (variable is None or (len(sources) == 1 and q["predicted_value"] == expected and
                 variable in ([kind, target, window, phase],
                              [kind, claim["ports"][sources[0] - 1]["box"], target, window, phase]))))
    if kind == "pixel":
        x, y, sign, color = operand[1:]
        return (claim["query_color"] == color and
                ([x, y, sign, expected] in claim["cells"] or expected is None and [x, y] in claim["missing"])
                and (variable is None or (sign == 1 and expected is not None and
                     variable == ["pixel_color", x, y, window, phase] and q["predicted_value"] == expected)))
    return kind == "role" and claim.get("unbound") is True and operand[1] == claim["source_color"] and expected is None


def read_endpoint_port(query, before, frame, before_boxes, after_boxes):
    operand = query["operand"]
    if operand[0] == "part":
        operand = operand[2]
    kind = operand[0]
    measured = None
    if kind in ("pixel", "color"):
        x, y = operand[1:3]
        raw = frame[y][x] if 0 <= y < len(frame) and 0 <= x < len(frame[y]) else None
        if query.get("variable"):
            measured = raw
    elif kind in ("slot", "rectangle"):
        raw = after_boxes.get(tuple(operand[2] if kind == "slot" else operand[1]))
        if variable := query.get("variable"):
            # Older archives encoded the source in the comparison key.
            source = tuple(variable[1] if len(variable)==5 else query["slot"]["box"])
            raw = raw if source in before_boxes else None
            measured = raw
    elif kind == "edge":
        source, target, color = operand[1:]
        groups = [(ink, frozenset((x, y) for x in range(left, right + 1) for y in range(top, bottom + 1)))
                  for (left, top, right, bottom), ink in after_boxes.items() if ink == color]
        if variable := query.get("variable"):
            edge = variable[3] - 1
            candidates = [box for box, ink in after_boxes.items() if ink == color and
                          all(v == source[i] for i, v in enumerate(box) if i != edge)]
            if (before_boxes.get(tuple(source)) == color and len(candidates) == 1 and
                    edge_value({"source": source, "box": candidates[0], "color": color}, before, frame, groups) is True):
                measured = candidates[0][edge]
            raw = None if measured is None else measured == query["predicted_value"]
        else:
            raw = edge_value({"source": source, "box": target, "color": color}, before, frame, groups)
    else:
        raw = None
    return raw, measured


def support_phase_aligned(plane, frames, stage):
    return 0 <= stage < len(frames) and all(
        len(frame) == len(plane) and len(frame[0]) == len(plane[0]) for frame in frames[:stage+1])


def checked_unbound_role(claim, q, result):
    """An empty role has no readable before-frame recovery colour either."""
    op = q["operand"]
    if op[0] == "part":
        index = op[1]
        if type(index) is not int or not 1 <= index <= len(claim["claims"]):
            raise ValueError("Unknown support role index")
        claim, op = claim["claims"][index-1], op[2]
    if (claim.get("unbound") is not True or op != ["role", claim["source_color"]]
            or q["expected"] is not None or result.get("applicability") != "unknown"
            or result.get("observable") is not False or result.get("raw_value") is not None
            or result.get("raw_effect") is not None or result["independent"] is not False
            or q["independent"] is not False):
        raise ValueError("Endpoint support presented an unbound role as an observation")
    return "unresolved"


def joint_recovery_ports(claim, before):
    """Derive recovery ownership once per trial, including missing and unbound peers."""
    owners = Counter()
    values = {}
    absent = False
    for index, part in enumerate(claim["claims"], 1):
        cells, missing = part["cells"], part["missing"]
        if (part["kind"] != "support_transform" or type(part["unbound"]) is not bool
                or part["unbound"] != (not cells and not missing)
                or part["known"] != len(cells)
                or part["total"] != len(cells) + len(missing) + int(part["unbound"])):
            raise ValueError("Joint recovery changed its role membership")
        absent |= part["unbound"]
        for j, (x, y) in enumerate([c[:2] for c in cells] + missing):
            if (type(x) is not int or type(y) is not int or not 0 <= y < len(before)
                    or not 0 <= x < len(before[y]) or before[y][x] != part["source_color"]
                    or (index, x, y) in values):
                raise ValueError("Joint recovery lost its original role or pixel")
            owners[x, y] += 1
            values[index, x, y] = j < len(cells)
    if (claim["overlap"] != sorted([x, y] for (x, y), n in owners.items() if n > 1)
            or claim["write_set"] != sorted(map(list, owners))):
        raise ValueError("Joint recovery changed its shared writes")
    return {(i, x, y): (before[y][x], known and not absent and owners[x, y] == 1)
            for (i, x, y), known in values.items()}


def recovery_question_vote(claim, q, result, before, boxes, raw, scoped, *, joint=None):
    """Reconstruct the final recovery reading from its own before-frame port."""
    operand=q["operand"]
    kind=claim["kind"]
    if result.get("observation_reason")=="unbound_action_role":
        return None
    if operand[0] == "part" and kind == "joint_support":
        if (len(operand) != 3 or type(operand[1]) is not int or len(operand[2]) != 3
                or operand[2][0] != "color" or any(type(x) is not int for x in operand[2][1:])):
            raise ValueError("Invalid joint recovery port")
        key = operand[1], *operand[2][1:]
        if joint is None:
            joint = joint_recovery_ports(claim, before)
        if key not in joint:
            raise ValueError("Joint recovery color is outside its original role")
        expected, independent = joint[key]
    elif operand[0]=="color" and kind=="support_transform":
        point=operand[1:]
        if point not in [cell[:2] for cell in claim["cells"]] and point not in claim["missing"]:
            raise ValueError("Recovery color is outside the frozen support")
        x,y=point
        if not (0<=y<len(before) and 0<=x<len(before[y])):
            raise ValueError("Recovery color lacks its before-frame coordinate")
        expected=before[y][x]
        independent=point not in claim["missing"]
    elif operand[0]=="rectangle" and kind=="edge_displacement":
        if operand[1]!=claim["source"] or boxes.get(tuple(operand[1]))!=claim["color"]:
            raise ValueError("Recovery rectangle differs from its original component")
        expected=claim["color"]
        independent=True
    else:
        return None
    if expected!=q["expected"] or q["independent"] is not independent:
        raise ValueError("Recovery forecast changed its original measurement")
    if (result["independent"] is not independent or result.get("raw_value")!=raw or
            result["observable"] is not (raw is not None) or
            result["applicability"]!=("applicable" if scoped else "unknown")):
        raise ValueError("Recovery result differs from its scoped final reading")
    if not independent or not scoped or raw is None:
        return "unresolved"
    return "established" if raw==expected else "refuted"


def _independent_pixel(claim, operand, expected):
    if expected is None:
        return False
    if operand[0] != "part":
        return True
    parts, index, point = claim["claims"], operand[1]-1, operand[2][1:3]
    return point not in claim["overlap"] and not any(
        i != index and part["unbound"] and part["source_color"] == parts[index]["source_color"]
        for i, part in enumerate(parts))


def checked_endpoint_windows(decision, check, prediction, event, prior, response, earlier, *, support_questions=False):
    """Bind endpoint ports to dispatch and independently read the original ordered frames."""
    task = decision.get("public_relation_task") or {}
    feedback = (check.get("public_relation_feedback") or {}).get("feedback") or {}
    trials = task.get("transitions", ())
    if not trials:
        return []
    action, previous = event["action"], event["before_ref"]
    if (decision.get("action") != action or decision.get("before_ref") != previous or
            check.get("event_ref") != event["event_id"]):
        raise ValueError("Endpoint trial is unrelated to the confirmed command")
    before, frames = prior["frame"][-1], response["frame"]
    height, width = len(before), len(before[0])
    frame_hash = sha256(bytes(before[y][x] for x in range(width) for y in range(height))).hexdigest()
    context = digest([prior["levels_completed"], [height, width], frame_hash, sorted(prior["available_actions"])])
    continuous = (action["id"] != 0 and response.get("full_reset") is not True and
                  prior["state"] == "NOT_FINISHED" and all(prior[k] == response[k] for k in
                  ("game_id", "guid", "levels_completed")))
    frozen = prediction.get("predicted_values", {})
    responses = {(r["key"], r["version"]): r for r in feedback.get("transition_checks", ())}
    boxes = {}

    def at(index):
        if index not in boxes:
            boxes[index] = rectangles(components(before if index < 0 else frames[index]))
        return boxes[index]

    checked = []
    projected = {p["query_ref"] for c in decision.get("question_contracts", ())
                 if (observation := c.get("observation")) and observation["variable"][:1] == ["support"]
                 for p in observation["predictions"]}
    for trial in trials:
        identity = (trial["key"], trial["version"])
        claim = trial["expected"]
        support = claim["kind"] in ("support_transform", "joint_support") and (
            support_questions or bool(projected) and any(q["query_ref"] in projected for q in trial.get("query_refs", ()))
        )
        known = bool(claim.get("known"))
        if not trial.get("query_refs") or not trial["reads"] or set(trial["reads"]) - earlier or not (known or support):
            continue
        if known and frozen.get("endpoint-" + trial["key"]) != claim:
            raise ValueError("Endpoint expectation differs from the frozen prediction")
        results = {r["query_ref"]: r for r in responses.get(identity, {}).get("queries", ())}
        joint_ports = recovery = None
        for q in trial.get("query_refs", ()):
            ref, operand, expected = q["query_ref"], q["operand"], q["expected"]
            window, phase = q["window"], q["phase"]
            if window not in ("indexed", "final", "recovery"):
                raise ValueError("Invalid endpoint observation window")
            computed_ref = digest(dict(definition_version=trial["version"],
                obligation=[trial["key"], operand, expected], binding=[trial["signature"], operand],
                before_ref=previous, action=action, context=context, window=window, phase=phase))
            if (ref != computed_ref or q["definition_version"] != trial["version"] or
                    q["semantic_digest"] != trial["key"] or q["before_ref"] != previous or q["context"] != context or
                    not endpoint_port_matches(claim, q, trial.get("edge", 0))):
                raise ValueError("Endpoint query has no matching frozen predecessor")
            stage = phase if window == "indexed" else len(frames) - 1
            if window != "recovery" and (claim.get("frame_index", -1) != phase or (phase >= 0) != (window == "indexed")):
                raise ValueError("Endpoint query changed the declared frame ordinal")
            r = results.get(ref)
            if not r:
                continue
            if (any(r.get(k) != q.get(k) for k in ("operand", "expected", "window", "phase", "definition_version",
                    "semantic_digest", "before_ref", "context", "variable", "predicted_value")) or
                    r.get("event") != event["event_id"]):
                raise ValueError("Endpoint feedback differs from the dispatched query")
            applicable = r.get("applicability") == "applicable"
            aligned = not trial.get("support_relation") or support_phase_aligned(before, frames, stage)
            if continuous and aligned and 0 <= stage < len(frames):
                raw, measured = read_endpoint_port(q, before, frames[stage], at(-1), at(stage))
            else:
                raw, measured = None, None
            if window == "indexed" and 0 <= stage < len(frames) and r.get("observation_reason") == "missing_phase":
                raise ValueError("Existing endpoint phase was reported missing")
            if r.get("observable") is True or applicable:
                if (r.get("raw_value") != raw or r.get("observable") != (raw is not None) or
                        q.get("variable") and r.get("observed_value") != measured):
                    raise ValueError("Endpoint result differs from the original frame window")
            op = operand[2] if operand[0] == "part" else operand
            effect = None if raw is None or expected is None else raw == expected
            if effect is not None and op[0] == "pixel" and op[3] == 0:
                effect = not effect
            if r.get("observable") is True and r.get("raw_effect") is not effect:
                raise ValueError("Endpoint truth differs from the original frame window")
            agreement = r.get("agreement")
            if agreement in ("established", "refuted") and (not applicable or effect is not (agreement == "established")):
                raise ValueError("Endpoint agreement has no observable support")
            question_vote = None
            if support and op[0] == "role":
                question_vote = checked_unbound_role(claim, q, r)
            elif support_questions and window=="recovery" and continuous and aligned and 0<=stage<len(frames):
                if claim["kind"] == "joint_support" and recovery is None:
                    recovery = joint_recovery_ports(claim, before)
                question_vote=recovery_question_vote(claim,q,r,before,at(-1),raw,
                    trial.get("numeric_applicability","proven")=="proven", joint=recovery)
            elif support and op[0] == "pixel" and window == "indexed" and stage >= len(frames):
                # A short receipt (including a terminal one) proves the phase
                # absent. The dispatched port remains in the denominator.
                if (type(stage) is not int or q.get("independent") is not _independent_pixel(claim, operand, expected)
                        or r.get("observation_reason") != "missing_phase" or r.get("observable") is not False
                        or r.get("independent") is not False or r.get("applicability") != "unknown"
                        or r.get("raw_value", False) is not None or r.get("raw_effect", False) is not None
                        or r.get("observed_value") is not None or r.get("status") != "unresolved"
                        or r.get("joint_status") != "unresolved"):
                    raise ValueError("Missing endpoint phase has a fabricated reading or vote")
                question_vote = "unresolved"
            elif support and window != "recovery" and continuous and raw is not None and op[0] == "pixel" and r.get("observable") is True:
                independent = _independent_pixel(claim, operand, expected)
                if r["independent"] is not independent or q["independent"] is not independent:
                    raise ValueError("Endpoint support changed its joint independence")
                use = expected is not None and trial.get("numeric_applicability", "proven") == "proven"
                if applicable is not use:
                    raise ValueError("Endpoint support changed its scoped applicability")
                if independent or agreement == "unresolved":
                    question_vote = "unresolved" if not (independent and use) else ("established" if effect else "refuted")
                elif support_questions and claim["kind"] == "joint_support":
                    from scripts.v21_question_readings import established_joint_ports

                    if joint_ports is None:
                        joint_ports = established_joint_ports(trial, results, before, frames[stage])
                    if ref in joint_ports:
                        question_vote = "established"
            if question_vote is not None and agreement != question_vote:
                raise ValueError("Endpoint support settlement differs from its original observation")
            observation = None
            if ref in projected:
                if not support or op[0]!="pixel" or expected is None or window=="recovery" or not q["independent"]:
                    raise ValueError("Support observation lacks an independently declared pixel predicate")
                _,x,y,positive,query_color=op
                color=query_color if positive==1 else expected
                observation=dict(variable=["support",x,y,color,window,phase],
                                 predicted=positive==1 and expected==color,
                                 measured=None if raw is None else raw==color)
            checked.append(dict(query=ref,key=trial["key"],version=trial["version"],window=window,phase=phase,stage=stage,
                kind=op[0],variable=q.get("variable"),measured=measured,predicted=q.get("predicted_value"),
                context=q["context"],source=trial["reads"],outcome=agreement,observable=r.get("observable") is True,
                applicable=applicable,independent=r.get("independent") is True,
                **({"support_observation": observation} if observation is not None else {}),
                **({"support_vote": question_vote, "operand": operand} if question_vote is not None else {}),
                first_frame_unchanged=continuous and bool(frames) and frames[0] == before,
                later_effect=window == "indexed" and continuous and stage > 0 and stage < len(frames) and frames[stage] != before))
    return checked


def joint_writes(claim, before, after):
    parts = []
    masks = defaultdict(lambda: 65535)
    for p in claim["claims"]:
        writes = set()
        for x, y, positive, ink in p["cells"]:
            if before[y][x] != p["source_color"]:
                raise ValueError("Fitted role was bound to a different input color")
            allowed = 1 << ink if positive else 65535 ^ (1 << ink)
            masks[x,y] &= allowed
            if positive and before[y][x] != after[y][x] and ink == after[y][x]:
                writes.add((x,y))
        parts.append(((p["source_color"], p["query_color"]), writes))
    conflicts = {p for p,x in masks.items() if x == 0}
    if conflicts != {tuple(w["point"]) for w in claim["conflicts"]} or bool(conflicts) != claim["conflict"]:
        raise ValueError("Simultaneous write constraints disagree with the frozen joint role")
    complementary = any(c == d and x - y and y - x for i,(c,x) in enumerate(parts) for d,y in parts[i+1:])
    return bool(complementary and not conflicts and not claim["pending"] and
                all(mask & (1 << after[y][x]) for (x,y),mask in masks.items()))


def observe(public: Path):
    meter_competition = set()
    verified, endpoint_checked, combined, reused = [], [], [], []
    defs, proofs = construction_sources(public)
    head = load(public / "arc-source.json")
    if head["environment"] != "official_offline_http":
        raise ValueError("Expected the original public SDK/game archive")
    previous = None
    earlier = set()
    latest_action = None
    for path in sorted((public / "events").glob("*.json"), key=lambda p:load(p)["sequence"]):
        event = load(path)
        action, ref = event["action"], event["event_id"]
        check_command_binding(public,event,head["game_id"])
        response = public_response(public,event)
        if event["before_ref"] != (previous[0]["event_id"] if previous else None):
            raise ValueError("Public prefix is discontinuous")
        cmd = event["command_ref"] + ".json"
        pred_file, decision_file, check_file = (public / name / cmd for name in ("predictions","decisions","checks"))
        if previous and action["id"] and all(p.is_file() for p in (pred_file,decision_file,check_file)):
            decision, pred = read_public_decision_and_prediction(public, cmd)
            checks = load(check_file)
            prior = previous[1]
            if decision["before_ref"] != event["before_ref"] or checks["event_ref"] != ref or decision["action"] != action:
                raise ValueError("Pre-action choice and resulting event are unrelated")
            frozen = pred.get("predicted_values",{})
            before, _ = prior["frame"][-1], response["frame"][-1]
            qs = {q["query_ref"]:q for q in decision.get("effect_declarations",()) if q.get("numeric_scope")}
            stages = {}
            def groups(idx):
                if idx not in stages:
                    stages[idx] = components(before if idx==-1 else response["frame"][idx])
                return stages[idx]
            local = {}
            values = defaultdict(set)
            for result in checks.get("effect_query_checks",()):
                if (q := qs.get(result["query_ref"])) is None:
                    continue
                compare_numeric(q,result,pred,earlier,prior,response,action,latest_action,groups,local)
                scope = frozen["numeric-scope-"+q["numeric_scope"]]
                if result["agreement"] in ("supported","refuted"):
                    verified.append({"event":ref,"family":scope["family"],"scope":scope["instance"],
                                     "query":q["query_ref"],"guard":q["expression"]["guard"],"status":result["agreement"]})
                    if q["holds"] is True:
                        values[scope["family"],scope["instance"]].add(q["value"])
                    if q["holds"] and result["agreement"]=="supported":
                        for name in q.get("definition_reads",()):
                            source = next((s for s in proofs.get(name,()) if set(s)<=earlier),None)
                            if source:
                                reused.append({"definition":name,"sources":source,"query":q["query_ref"],"event":ref})
            meter_competition.update(k[0] for k,v in values.items() if len(v)>1)
            for q in checked_endpoint_windows(decision, checks, pred, event, prior, response, earlier):
                if (q["kind"] == "edge" and q["later_effect"] and q["first_frame_unchanged"] and
                        q["outcome"] == "established" and q["independent"]):
                    endpoint_checked.append({**q, "event": ref})
            trials = (decision.get("public_relation_task") or {}).get("transitions",[])
            feedback = (checks.get("public_relation_feedback") or {}).get("feedback") or {}
            responses = {(r["key"],r["version"]):r for r in feedback.get("transition_checks",())}
            same_scene = prior["levels_completed"]==response["levels_completed"] and not response.get("full_reset")
            if same_scene:
                for t in trials:
                    c = t["expected"]
                    r = responses.get((t["key"],t["version"]))
                    if not r or frozen.get("endpoint-"+t["key"]) != c:
                        continue
                    stage = c.get("frame_index",len(response["frame"])-1)
                    if not 0<=stage<len(response["frame"]):
                        continue
                    frame = response["frame"][stage]
                    if c["kind"] == "joint_support" and r["query_status"]=="established" and joint_writes(c,before,frame):
                        combined.append({"key":t["key"],"event":ref,"source":t["reads"],"stage":stage})
        earlier.add(ref)
        latest_action = action["id"]
        previous = event,response
    return {
        "P18.joint_support":(bool(combined),{"joint_writes":combined}),
        "P20.numeric_domain":(meter_competition=={"count","measurement"} and any(r["guard"] for r in verified)
            and {r["status"] for r in verified}=={"supported","refuted"},
            {"families_with_competing_outputs":sorted(meter_competition),"verified_queries":verified}),
        "P21.numeric_phase":(bool(endpoint_checked),{"delayed_queries":endpoint_checked}),
        "P25.constructed_definition":(bool(reused),{"definition_count":len(defs),"prospective_uses":reused}),
    }


def compare_numeric(q,r,pred,earlier,prior,response,action,latest_action,groups,local):
    from scripts.v14_public_validation import read_open_effect_value

    ref = q["query_ref"]
    frozen = pred["predicted_values"]
    if q["before_ref"] not in earlier or set(q["reads"]) - earlier or q["action"] != action:
        raise ValueError("Numeric declaration depends on an unconfirmed future row")
    pre = frozen["claim-"+ref]
    if any(pre[k]!=q[k] for k in ("expression","value","holds","numeric_scope","definition_reads","window","phase","before_ref")):
        raise ValueError("Receipt's numeric statement differs from the frozen declaration")
    key = q["numeric_scope"]
    scope = frozen["numeric-scope-"+key]
    if key != digest([q["definition_version"],q["port"],q["channel"]]) or q["channel"] != scope["family"]+"-"+scope["instance"]:
        raise ValueError("Scope definition differs between numerical consumers")
    expr = q["expression"]
    typed = expr.get("kind") == "typed_before_rows"
    if typed:
        calibration = {ref for b in quantity_scope_bindings(scope) for ref in (b["face"]["source"],b["calibrated_at"])}
        if not calibration <= set(q["reads"]):
            raise ValueError("Typed quantity declaration omitted its original calibration")
    if key not in local:
        before, steps = prior["frame"][-1], response["frame"]
        x, state = (None, None) if typed else read_state(scope,before,groups(-1),action,latest_action)
        raw,_ = scoped_read(scope,steps[-1],groups(len(steps)-1))
        local[key] = x,state,raw
    x,state,raw = local[key]
    if typed:
        cache = dict(previous_action=latest_action,groups=groups(-1))
        value = read_open_effect_value(expr,q["operand"],prior["frame"][-1],cache,numeric_scope=scope)
    else:
        value = integer_program(int(expr["code"]),iter(expr["ports"]),x,state["slots"])
    if value is not None and (value<0 or (scope["capacity"] is not None and value>scope["capacity"])):
        value = None
    if value != q["value"]:
        raise ValueError("Frozen arithmetic does not run on the original role/input")
    atoms = [] if typed else [state["features"].get(k)==v if k in state["features"] else None for k,v in expr["guard"]]
    if not all(b is True for b in atoms) and q["guard"]=="proven":
        raise ValueError("A missing or false numeric condition acquired support")
    if r["observable"]:
        if raw is None or r["raw_value"]!=raw:
            raise ValueError("Numeric observation is not the original domain reading")
    if r["agreement"] in ("supported","refuted"):
        if not r["observable"] or q["holds"] is None or value is None:
            raise ValueError("Unknown numeric evidence changed model qualification")
        if ("supported" if (value==raw)==q["holds"] else "refuted")!=r["agreement"]:
            raise ValueError("Query verdict differs from the original numerical output")


def replay_diagnostics(path):
    """Verify values from a native run over archived prefixes, separately from a capture."""
    by_game = defaultdict(lambda: {"queries": 0, "events": set(), "role_queries": 0})
    archives = {}
    rows = {}
    last = None
    with Path(path).open() as source:
        for line in source:
            record = json.loads(line)
            public = Path(record["public"])
            if public not in archives:
                entries = sorted((load(p) for p in (public/"events").glob("*.json")), key=lambda r:r["sequence"])
                archives[public] = {r["event_id"]:r for r in entries}
            index = archives[public]
            event = index[record["event"]]
            prev = index[event["before_ref"]]
            identity = public, event["event_id"]
            if identity != last:
                prior = public_response(public,prev)
                response = public_response(public,event)
                groups_by_frame = {}
                def groups(i):
                    if i not in groups_by_frame:
                        groups_by_frame[i] = components((prior if i==-1 else response)["frame"][i])
                    return groups_by_frame[i]
                earlier = {key for key,v in index.items() if v["sequence"]<event["sequence"]}
                last = identity
                rows, scopes = {}, {}
            q, r = record["query"],record["result"]
            key = q["numeric_scope"]
            if record.get("scope") is not None:
                scopes[key] = record["scope"]
            values = {"claim-"+q["query_ref"]:record["frozen_value"],"numeric-scope-"+key:scopes[key]}
            compare_numeric(q,r,{"predicted_values":values},earlier,prior,response,event["action"],prev["action"]["id"],groups,rows)
            report = by_game[response["game_id"]]
            report["queries"]+=1
            report["events"].add(event["event_id"])
            expr = q["expression"]
            names = list(expr.get("ports", ())) + [k for k,_ in expr.get("guard", ())]
            report["role_queries"]+=any(k.startswith("definition-role/") for k in names)
    return {k:{**v,"events":len(v["events"])} for k,v in by_game.items()}


if __name__=="__main__":
    import argparse
    cli = argparse.ArgumentParser()
    group=cli.add_mutually_exclusive_group(required=True)
    group.add_argument("--public",type=Path)
    group.add_argument("--replay-queries",type=Path)
    args=cli.parse_args()
    print(json.dumps(observe(args.public) if args.public else replay_diagnostics(args.replay_queries),sort_keys=True))
