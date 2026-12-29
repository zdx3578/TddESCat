"""Rebuild the joint result when only some component ports are independent."""

from collections import defaultdict

from scripts.v21_question_readings import count_owner, _recolored_support, _translated_support
from scripts.v21_revisit_proofs import _visible_trace
from scripts.v22_health import require
from scripts.v22_joint_settlement import _dispatch, dispatched_groups
from tests.bench.v14_numeric_process import components, shape


class ComponentObservations:
    def __init__(self, event, evidence, prior, after):
        require(evidence["action"] == event["action"] and evidence["before_ref"] == event["before_ref"]
                and evidence["event_ref"] == event["event_id"] and _visible_trace(evidence, prior, after)
                and not {"object_boundary", "levels_completed"}.intersection(evidence["public_delta"]),
                "different partial component trace")
        self.tables = []
        for frame in (prior["frame"][-1], after["frame"][-1]):
            groups = defaultdict(set)
            for color, cells in components(frame):
                groups[shape(color, cells)].add(cells)
            self.tables.append(groups)
        self.final_shapes = {cells: tag[0][2] for tag, supports in self.tables[1].items() for cells in supports}
        self.effects = defaultdict(list)
        for effect in evidence["effects"]:
            if effect["family"] in ("translation", "pigment"):
                self.effects[effect["family"], tuple(map(tuple, effect["before"]))].append(effect)
        self.readings = {}

    def read(self, family, basis):
        require(basis and all(len(entry) == 3 and all(type(v) is int for v in entry) for entry in basis),
                "invalid frozen coordinates")
        key = family, tuple(map(tuple, basis))
        if key in self.readings:
            return self.readings[key]
        cells = frozenset((x, y) for x, y, _ in basis)
        color = basis[0][2]
        require(basis == [[x, y, color] for x, y in sorted(cells)], "invalid frozen member")
        old, new = (table.get(shape(color, cells), set()) for table in self.tables)
        require(cells in old, "unbound frozen member")
        matches = self.effects.get(key, ())
        require(len(matches) <= 1, "duplicate local component payment")
        if matches:
            effect, = matches
            if family == "translation":
                require(_translated_support(effect, self.tables), "ambiguous local motion source")
                result = effect["values"]
            else:
                _recolored_support(effect, self.tables)
                result = effect["values"][1]
        else:
            # A complete, unique departure and arrival cannot be erased to
            # manufacture a missing sibling. Returning and competing copies
            # have no unique motion on an incomplete multi-frame receipt.
            if family == "translation":
                require(cells in new or len(old-new) != 1 or len(new-old) != 1
                        or not cells.isdisjoint(next(iter(new-old))), "lost unique local motion")
            else:
                require(self.final_shapes.get(cells, color) == color, "lost visible recoloring")
            result = None
        self.readings[key] = result
        return result


def exact(observed, value):
    if type(observed) is not type(value) or observed != value:
        return False
    if isinstance(observed, list):
        return all(type(v) is int for v in observed)
    return observed is None or type(observed) is int


def validate_group(view, observations, members, fragments):
    ports = {}
    for index, ref in enumerate(fragments, 1):
        part = view.named(ref)
        family = view.value(part["family"])
        if family not in ("translation", "pigment") or not part.get("basis"):
            return set()
        basis, expected = view.value(part["basis"]), view.value(part["expected"])
        if expected is None or not basis:
            return set()
        actual = observations.read(family, basis)
        channel = f"{family}-{min(p[0] for p in basis)}-{min(p[1] for p in basis)}"
        ports[index] = channel, basis, expected, actual
    require(set(ports) == {q["port"] for q, _, _ in members}, "lost local component port")
    require(any(actual is None for _, _, _, actual in ports.values()), "manufactured component abstention")
    contrary = any(actual is not None and expected != actual for _, _, expected, actual in ports.values())
    joint = "refuted" if contrary else "unresolved"
    pending = set()
    for q, row, independent in members:
        channel, basis, expected, actual = ports[q["port"]]
        present = actual is not None
        require(q["channel"] == channel and q["operand"] == basis and exact(q["value"], expected)
                and type(q["port"]) is int and (q["holds"] is None or type(q["holds"]) is bool)
                and type(independent) is bool and row["independent"] is independent
                and row["joint_status"] == joint and row["observable"] is present
                and row["observation_reason"] == ("observed" if present else "local_receipt_incomplete")
                and exact(row["raw_value"], actual) and exact(row["actual"], actual),
                "changed partial component outcome")
        effect = expected == actual if present else None
        applicability = {"proven": "applicable", "disproven": "inapplicable"}.get(q["guard"], "unknown")
        verdict = "unknown"
        if q["holds"] is None:
            if applicability == "inapplicable" and q["semantics"] == "sufficient":
                verdict = "inapplicable"
        elif present and independent:
            verdict = "supported" if q["holds"] is effect else "refuted"
        elif present:
            pending.add(q["query_ref"])
        require(row["applicability"] == applicability and row["raw_effect"] is effect
                and row["status"] == row["agreement"] == verdict, "changed independent component judgment")
    return pending


def pending_component_refs(public, event, check, queries, rows, prior, data, targets, ticket):
    if not targets or len(data["frame"]) <= 1:
        return frozenset()
    owners = {count_owner(q) for q in queries if q["query_ref"] in targets}
    # Skip unrelated and scalar groups before opening dispatch pages.
    supported = set()
    other = set()
    for q in queries:
        owner = count_owner(q)
        if owner not in owners:
            continue
        if not q["channel"].startswith(("translation-", "pigment-")) or q.get("joint_prediction"):
            other.add(owner)
        if q.get("binding") is not None and q.get("source_slice") is not None:
            supported.add(owner)
    owners = supported - other
    if not owners:
        return frozenset()
    claims = {q["query_ref"]: q for q in queries if count_owner(q) in owners}
    view = _dispatch(public, event)
    observations = ComponentObservations(event, check["evidence"], prior, data)
    pending = set()
    for members, fragments in dispatched_groups(view, event, claims, rows, ticket["predicted_values"], visual=True):
        if not any(q["query_ref"] in targets for q, _, _ in members):
            continue
        pending.update(validate_group(view, observations, members, fragments) & targets)
    return frozenset(pending)
