"""Reconstruct multi-condition guard repairs from public predecessor incidence."""
from tests.bench.v14_numeric_process import digest


def private_omissions(rows, width, origins):
    """Each column must have its own measured negative, with all others true."""
    witnesses = [None] * width
    for i, values in rows.items():
        if len(values) != width:
            raise ValueError("Guard repair changed its arity")
        if values.count(False) == 1 and values.count(True) == width - 1:
            j = values.index(False)
            if witnesses[j] is None:
                witnesses[j] = i
    if None not in witnesses and len({origins[i] for i in witnesses}) == width:
        return witnesses


def repair_cover(positive, negative, parent, colors, origins):
    from scripts.v14_public_validation import minimal_distinction_cover

    if (not positive or not all(parent.get(i) is True for i in positive)
            or any(parent.get(i) is None or colors.get(i) is None for i in [*positive, *negative])):
        return None
    missed = [i for i in negative if parent[i]]
    if len(missed) < 2:
        return None
    common = set(range(16)).intersection(*(colors[i] for i in positive))
    distinguishing = common.difference(set.intersection(*(colors[i] for i in missed)))
    for omitted in negative:
        if parent[omitted]:
            continue
        columns = sorted(distinguishing & colors[omitted])
        if len(columns) < 2 or any(all(c not in colors[i] for i in missed) for c in columns):
            continue
        clauses = [[j for j, c in enumerate(columns, 1) if c not in colors[i]] for i in missed]
        proof = minimal_distinction_cover(clauses, missed)
        selected = {columns[j-1] for j in proof["selected"]}
        if len(selected) < 2:
            continue
        first = next(i for i in negative if not parent[i] and selected <= colors[i])
        events = [origins[omitted], *(origins[d["source"]] for d in proof["deletion"])]
        if first == omitted and origins[omitted] != origins[missed[0]] and len(set(events)) == len(events):
            return dict(version=1, columns=columns, negative=missed, omit_parent=omitted, cover=proof)


def condition_arms(root, width):
    """Only split the outer fold of the learned width. Inner joins belong to the term."""
    if type(width) is not int or not 2 <= width <= 16:
        raise ValueError("Invalid multi-condition repair width")
    left, right = root["args"]
    leaves = []
    for _ in range(1, width):
        if right["kind"] != "Call" or right["operator"] != root["operator"]:
            raise ValueError("Guard repair changed its role intersection")
        right, leaf = right["args"]
        leaves.append(leaf)
    return [left, right, *reversed(leaves)]


def check_column(node, operators, connectivity, pigment):
    def unpack(arg, kind, **layout):
        if (arg["kind"] != "Call" or
                digest(operators[arg["operator"]]["descriptor"]) != digest(dict(kind=kind, layout=layout))):
            raise ValueError("Guard repair changed the selected column or its role")
        return arg["args"]

    join, = unpack(node, "Project", columns=[0])
    adjacent, select = unpack(join, "Join", shared=[[1, 0]], distinct=[], output=[0, 1, 3])
    color, = unpack(select, "SelectEqual", left=1, value=pigment)
    for atom, kind in ((color, "color"), (adjacent, "adjacent")):
        args = unpack(atom, "Atom", phase="before", name=f"{kind}-{connectivity}")
        if digest(args) != digest([dict(kind="Param", index=0)]):
            raise ValueError("Guard repair changed the original input slot")


def checked_repair_columns(root, operators, connectivity, supplied, positive, negative, parent, colors, origins):
    expected = repair_cover(positive, negative, parent, colors, origins)
    if not expected or digest(supplied) != digest(expected):
        raise ValueError("Guard repair changed its minimal columns or their independent witnesses")
    selected = expected["cover"]["selected"]
    leaves = condition_arms(root, len(selected))[1:]
    for leaf, col in zip(leaves, selected, strict=True):
        check_column(leaf, operators, connectivity, expected["columns"][col-1])


def checked_transfer(transfer, comparisons):
    version = transfer["version"]
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unknown guard transfer version")
    fields = {"version", "status", "omissions"}
    if version == 2:
        fields.add("condition_omissions")
    witnessed = True
    for key in fields - {"version", "status"}:
        indices = transfer[key]
        if indices is None:
            witnessed = False
            continue
        if (not isinstance(indices, list) or not (len(indices) == 2 if key == "omissions" else 3 <= len(indices) <= 17)
                or any(type(i) is not int or not 0 < i <= len(comparisons)
                       or comparisons[i-1]["verdict"] != "disproven" for i in indices)
                or len({comparisons[i-1]["event_ref"] for i in indices}) != len(indices)):
            raise ValueError("Guard transfer changed its original omission witnesses")
    if set(transfer) != fields or transfer["status"] != ("witnessed" if witnessed else "unproven"):
        raise ValueError("Guard transfer lacks verified omission witnesses")
