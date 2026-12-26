"""Typed, closed programs for offline V21 readings. Definitions contain no instance data."""
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
import json
from math import gcd
from time import perf_counter_ns

from scripts.v21_receipt_dimensions import UNITS


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False, ensure_ascii=False)


def identify(value):
    return sha256(encode(value).encode()).hexdigest()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


# The input adapter binds each port to the indicated public record. In particular the
# two occupancy ports use different sources, even when their values happen to coincide.
PORTS = {}


def fields(role, phase, **units):
    for name, unit in units.items():
        require(name not in PORTS and name not in UNITS, "ambiguous reading")
        PORTS[name] = (role, phase, unit)


fields("offer", "before", issued="command", available="command-set", click_value="color",
       previous_command="command", previous_changes="pixel", candidate_count="count", frontier_count="count",
       rule_count="count", command_without="command", command_offered="command", adopted="boolean")
fields("forecast", "before", writes="pixel", answerable="boolean", motion_ambiguous="boolean",
       motion_conditional="boolean", motion_validated="boolean", suppressed="pixel",
       sites="count", pixels="pixel", control_method="category", shortest_length="command-count",
       stable_at="command-count", stable_remaining="command-count", baseline_path="command-sequence",
       selected_path="command-sequence", alternatives="count", control_step="command-count",
       shortest_count="count", timing_without="command", earliest_stable="command-count",
       first_arrival="command-count", plan_method="category", current_goal_supported="boolean")
fields("transfer", "before", occupancy="site-set", transfer="bijection", protected_site="site",
       goal_sites="site-set")
fields("outcome", "final", held_pixels="pixel", restored_pixels="pixel", observed_occupancy="site-set",
       correct_writes="pixel", exact_nonempty="boolean", member_match="boolean", structure_holds="boolean",
       target_holds="boolean", goal_effect="boolean", outside_errors="pixel", was_advanced="boolean",
       motion_match="boolean", successor="category")
fields("distance", "final", hold_step="boolean")
fields("term", "before", projected_features="feature-set", basis_features="feature-set")
fields("cost", "before", planner_ns="nanosecond", worker_ns="nanosecond", wire_bytes="byte",
       stable_count="count", separated_pairs="count", untested_pairs="count")
fields("fit", "before", baseline_ns="nanosecond", response_ns="nanosecond", response_bytes="byte",
       base_writes="pixel", introduced_writes="pixel", rule_cycles="count")
fields("learning", "final", maintenance_ns="nanosecond", maintenance_bytes="byte", history_candidates="count",
       evaluated="count", frontier="count", splits="count", repairs="count", baseline_hits="pixel")
fields("condition", "before", last_action="count", last_column="slot-or-absent", last_row="slot-or-absent",
       last_delta="slot-or-absent", menu_code="count", contrast_first="color", contrast_second="color")
# Keep receipt descriptions distinct from the same readings on a proposed
# binding. The identical computation graph can be compiled for either phase.
for prefix, instant in (("settled", "final"), ("proposed", "before")):
    fields("effect", instant, **{prefix+"_"+name: unit for name, unit in (
        ("origin", "screen-coordinate"), ("offset", "screen-offset"), ("members", "relative-support"),
        ("substrate", "color"), ("content", "color"), ("pitch", "count"),
        ("old_port", "count"), ("new_port", "count"), ("menu_size", "count"),
        ("capacity", "pixel"), ("previous_edit_count", "pixel"))})
# Restrict future uses of derived values even if another operand exists earlier.
USES = ("experiment", "filter", "plan", "predict", "recall", "verify")
RECEIPT_USES = ("experiment", "predict", "verify")
POST_CHOICE = {"issued", "command_without", "adopted", "click_value", "writes", "answerable"}
PHASES = {"before": 0, "indexed": 1, "final": 2}


def valid(unit, raw):
    def integer(n):
        return type(n) is int

    def integers(xs):
        return type(xs) is list and all(map(integer, xs))

    if unit == "boolean":
        return type(raw) is bool
    if unit == "slot-or-absent":
        return integer(raw) and raw >= -1
    if unit == "condition-key":
        return integers(raw) and all(x >= -1 for x in raw)
    if unit in ("screen-offset", "screen-coordinate", "direction"):
        return integers(raw) and len(raw) == 2 and (unit != "screen-coordinate" or min(raw) >= 0)
    if unit == "relative-support":
        return (isinstance(raw, list) and bool(raw) and all(valid("screen-offset", p) for p in raw)
                and raw == sorted(raw) and len(set(map(tuple, raw))) == len(raw))
    if unit in ("game-state", "category"):
        return isinstance(raw, str) and bool(raw)
    if unit == "command":
        return integers(raw) and len(raw) == 3 and 0 <= raw[0] <= 7 and (
            min(raw[1:]) >= 0 if raw[0] == 6 else raw[1:] == [-1, -1])
    if unit == "command-set":
        return integers(raw) and raw == sorted(set(raw)) and all(1 <= k <= 7 for k in raw)
    if unit == "site-set":
        return integers(raw) and raw == sorted(set(raw)) and all(i > 0 for i in raw)
    if unit == "bijection":
        return integers(raw) and bool(raw) and sorted(raw) == list(range(1, len(raw)+1))
    if unit in ("pixel-sequence", "command-sequence"):
        return integers(raw) and all(i >= int(unit == "command-sequence") for i in raw)
    if unit == "feature-set":
        return isinstance(raw, list) and all(isinstance(s, str) and s for s in raw) and raw == sorted(set(raw))
    if "/" in unit:
        return integers(raw) and len(raw) == 2 and raw[1] > 0
    if unit in ("level", "response-phase"):
        return integer(raw)
    return integer(raw) and raw >= int(unit == "site")


def result_unit(op, units):
    spatial = {
        "position_delta": (["screen-coordinate", "screen-coordinate"], "screen-offset"),
        "relative_offset": (["screen-offset", "screen-offset"], "screen-offset"),
        "primitive_direction": (["screen-offset"], "direction"),
        "step_count": (["screen-offset"], "count"),
        "member_count": (["relative-support"], "pixel"),
        "along_extent": (["relative-support", "direction"], "count"),
        "across_extent": (["relative-support", "direction"], "count"),
    }
    if op in spatial:
        expected, unit = spatial[op]
        require(units == expected, "incompatible spatial operands")
        return unit
    if op == "project":
        require(units and set(units) <= {"slot-or-absent", "count", "color"}, "invalid condition")
        return "condition-key"
    if op in ("equal", "different"):
        require(len(units) == 2 and units[0] == units[1], "incomparable values")
        return "boolean"
    if op == "all":
        require(len(units) > 1 and set(units) == {"boolean"}, "conjunction requires predicates")
        return "boolean"
    if op == "rate":
        require(len(units) == 2 and units[0] in ("pixel", "count", "nanosecond", "byte")
                and units[1] in ("pixel", "count", "command-count"), "incompatible rate")
        return "/".join(units)
    if op == "move":
        require(units == ["site-set", "bijection"], "expected occupied sites and their permutation")
        return "site-set"
    if op in ("fixed", "unfixed_other"):
        require(units == (["site", "bijection"] if op == "fixed" else ["site-set", "site", "bijection"]),
                "missing site or transfer")
        return "boolean"
    if op == "contains":
        require(units == ["site-set", "site"], "expected site membership")
        return "boolean"
    if op == "proper_subset":
        require(units == ["feature-set", "feature-set"], "incompatible projection")
        return "boolean"
    raise ValueError(f"unknown operation {op}")


def calculate(op, values):
    if op in ("position_delta", "relative_offset"):
        return [a-b for a, b in zip(*values, strict=True)]
    if op in ("primitive_direction", "step_count"):
        count = gcd(*values[0])
        if op == "step_count":
            return count
        return None if count == 0 else [x//count for x in values[0]]
    if op == "member_count":
        return len(values[0])
    if op in ("along_extent", "across_extent"):
        dx, dy = values[1]
        if op == "across_extent":
            dx, dy = -dy, dx
        projections = [dx*x+dy*y for x, y in values[0]]
        return max(projections)-min(projections)+1
    if op == "project":
        return values
    if op == "equal":
        return values[0] == values[1]
    if op == "different":
        return values[0] != values[1]
    if op == "all":
        return all(values)
    if op == "contains":
        return values[1] in values[0]
    if op == "proper_subset":
        return set(values[0]) < set(values[1])
    if op == "rate":
        if not values[1]:
            return None
        q = Fraction(*values)
        return [q.numerator, q.denominator]
    positions = [values[0]] if op == "fixed" else values[0]
    move = values[-1]
    require(all(1 <= site <= len(move) for site in positions), "unbound site")
    if op == "fixed":
        return move[positions[0]-1] == positions[0]
    if op == "unfixed_other":
        require(values[1] in positions, "missing protected occupancy")
        return any(move[i-1] != i for i in positions if i != values[1])
    require(op == "move", "unknown transfer")
    return sorted(move[i-1] for i in positions)


@dataclass(frozen=True)
class Reading:
    value: object
    reason: str | None
    elapsed_ns: int


class Catalog:
    """Content-addressed definitions in topological order. One refinement adds one node."""

    def __init__(self):
        self.nodes = {}
        self.inputs = {}
        self.by_name = {}

    def add(self, name, role, unit, phase, program, uses, version=1):
        require(isinstance(name, str) and name.isidentifier()
                and type(version) is int and version > 0, "invalid versioned name")
        primitive = "inputs" not in program
        response = program["op"] == "public_receipt"
        spatial = role == "effect" or any(self.nodes[k]["role"] == "effect"
                                         for k in program.get("inputs", ()))
        frame = "screen" if response or spatial else "subject"
        if unit in ("relative-support", "screen-offset", "direction"):
            frame = "screen-relative"
        signature = dict(name=name, role=role, unit=unit, phase=phase, program=program, version=version,
                         comparison="none" if primitive else "projection" if program["op"] == "project" else "refines",
                         clock="response" if response or (spatial and phase == "final") else "command",
                         frame=frame, uses=sorted(uses))
        key = identify(signature)
        require(self.by_name.get((name, version), key) == key, "definition version conflict")
        self.by_name[name, version] = key
        self.nodes[key] = signature
        self.inputs[key] = tuple(program.get("inputs", ()))
        return key

    def port(self, name):
        if name in UNITS:
            phase = "indexed" if name in ("onset", "last_edit", "phase_changes") else "final"
            return self.add(name, "response", UNITS[name], phase, dict(op="public_receipt", field=name), RECEIPT_USES)
        require(name in PORTS, "unknown public reading")
        role, phase, unit = PORTS[name]
        reusable = phase == "before" and role not in ("cost", "fit") and name not in POST_CHOICE
        return self.add(name, role, unit, phase, dict(op="binding", field=name),
                        USES if reusable else ("recall", "verify"))

    def combine(self, name, op, *parents, version=1):
        require(parents and all(k in self.nodes for k in parents), "unbound computation")
        if op in ("all", "equal", "different"):
            parents = tuple(sorted(parents))
        if op == "all":
            require(len(set(parents)) == len(parents), "duplicate condition")
        basis = [self.nodes[k] for k in parents]
        unit = result_unit(op, [p["unit"] for p in basis])
        phase = max((p["phase"] for p in basis), key=PHASES.get)
        uses = set.intersection(*(set(p["uses"]) for p in basis))
        # Response dimensions have an established prediction use at later prefixes.
        # A derived reading of them is still unavailable for the present dispatch.
        if phase != "before":
            uses &= {"recall", "verify"}
        require(uses, "no common use")
        return self.add(name, "derived", unit, phase, dict(op=op, inputs=list(parents)), uses, version)

    def export(self):
        return json.loads(encode(list(self.nodes.values())))

    @classmethod
    def restore(cls, materials):
        catalog = cls()
        for material in materials:
            program = material["program"]
            if "inputs" in program:
                key = catalog.combine(material["name"], program["op"], *program["inputs"],
                                      version=material["version"])
            else:
                key = catalog.port(material["name"])
            require(encode(material) == encode(catalog.nodes[key]), "noncanonical or mislabelled definition")
        require(len(materials) == len(catalog.nodes), "repeated definition")
        return catalog

    def select(self, use, phase, unit=None):
        return [key for key, node in self.nodes.items()
                if use in node["uses"] and PHASES[node["phase"]] <= PHASES[phase]
                and (unit is None or node["unit"] == unit)]

    def bind(self, fields, *, unknown=None):
        return Evaluation(self, fields, {} if unknown is None else unknown)


class Evaluation:
    """Each binding owns its cache. Compute only required ancestors of a requested use."""

    def __init__(self, catalog, fields, unknown):
        self.catalog = catalog
        self.fields = fields
        self.unknown = unknown
        self.readings = {}
        self.requests = Counter()

    def get(self, key, use="verify", phase="final"):
        node = self.catalog.nodes[key]
        require(use in node["uses"] and PHASES[node["phase"]] <= PHASES[phase], "reading beyond its use or cutoff")
        self.requests[key, use] += 1
        return self.read(key)

    def read(self, key):
        if key in self.readings:
            return self.readings[key]
        node = self.catalog.nodes[key]
        program = node["program"]
        args = [self.read(parent) for parent in self.catalog.inputs[key]]
        start = perf_counter_ns()
        if not args:
            value = self.fields.get(node["name"])
            reason = self.unknown.get(node["name"], "unread") if value is None else None
        elif any(x.reason for x in args):
            value, reason = None, "missing_input"
        else:
            value = calculate(program["op"], [x.value for x in args])
            reason = ("zero_displacement" if program["op"] == "primitive_direction"
                      else "nonpositive_denominator") if value is None else None
        require((value is None and reason) or (reason is None and valid(node["unit"], value)),
                f"invalid input for {node['name']} ({node['unit']})")
        result = Reading(value, reason, perf_counter_ns()-start)
        self.readings[key] = result
        return result
