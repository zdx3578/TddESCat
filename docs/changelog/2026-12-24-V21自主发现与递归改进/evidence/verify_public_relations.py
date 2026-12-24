"""Read one archived public trajectory. No game process, imports from the solver or network."""
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def partition(frame):
    groups = defaultdict(list)
    for row, line in enumerate(frame):
        for column, value in enumerate(line):
            groups[value].append((column, row))
    return {value: tuple(points) for value, points in groups.items()}


def row_order(points):
    return tuple(sorted(points, key=lambda point: (point[1], point[0])))


def generate(before, after):
    """Finite expression language. Each numeric output can copy, negate or omit an input, then add one shared integer."""
    if not before or len(before) != len(after):
        return frozenset()
    columns = []
    for target in (0, 1):
        choices = []
        for source, sign in ((0, 0), (0, 1), (1, 1), (0, -1), (1, -1)):
            difference = after[0][target] - sign * before[0][source]
            if all(new[target] == sign * old[source] + difference
                   for old, new in zip(before, after, strict=True)):
                choices.append((source, sign, difference))
        columns.append(choices)
    return frozenset((horizontal, vertical) for horizontal in columns[0] for vertical in columns[1])


def apply(program, points):
    return tuple(tuple(sign * point[source] + difference for source, sign, difference in program)
                 for point in points)


def sample(frame, point):
    column, row = point
    return frame[row][column] if 0 <= row < len(frame) and 0 <= column < len(frame[row]) else -1


def attributes(frame, points, reader):
    # Pre-action readings only. Reader comes from the earliest prior nontrivial fitted change.
    values = {"count": len(points), "min_column": min(point[0] for point in points),
              "min_row": min(point[1] for point in points)}
    if reader is not None:
        values["projected_bag"] = tuple(sorted(sample(frame, point) for point in apply(reader, points)))
    return values


class History:
    def __init__(self):
        self.rows = []
        self.reader = None
        self.common = None
        self.blocks = {}

    def add_block(self, frame, points, compatible):
        for key, value in attributes(frame, points, self.reader).items():
            groups = self.blocks.setdefault(key, {})
            groups[value] = groups.get(value, compatible) & compatible

    def learn(self, frame, points, target):
        compatible = generate(points, target)
        self.common = compatible if self.common is None else self.common & compatible
        if self.reader is None and compatible and points != target:
            self.reader = min(compatible)
            self.blocks.clear()
            for previous in self.rows:
                self.add_block(*previous)
        self.add_block(frame, points, compatible)
        self.rows.append((frame, points, compatible))

    def frozen(self, frame, points):
        if self.common is None:
            return "new", (), ()
        if self.common:
            sources = {"shared": self.common}
        else:
            reads = attributes(frame, points, self.reader)
            valid = {key: groups for key, groups in self.blocks.items() if all(groups.values())}
            if not valid:
                return "no_single_repair", (), ()
            if any(reads[key] not in groups for key, groups in valid.items()):
                return "new_condition", (), ()
            sources = {key: groups[reads[key]] for key, groups in valid.items()}
        programs = set().union(*sources.values())
        outputs = {apply(program, points) for program in programs}
        if len(outputs) != 1:
            return "disagreement", (), ()
        result = next(iter(outputs))
        if len(set(result)) != len(points) or row_order(result) != result:
            return "binding_open", (), ()
        if any(sample(frame, point) < 0 for point in result):
            return "outside", (), ()
        return "fixed", result, tuple(sorted(sources))


def structure(points):
    # Only this probe vocabulary is declared. Each edge has source, target and direction.
    index = {point: rank for rank, point in enumerate(points)}
    edges = []
    for point, rank in index.items():
        for step in ((1, 0), (0, 1)):
            neighbor = point[0] + step[0], point[1] + step[1]
            if neighbor in index:
                edges.append((rank, index[neighbor], step))
    return edges


def check_generators(sizes, observed_sizes, component, columns, observed_columns, fixed):
    """Finite instance isomorphism on a common schema of total generating arrows.
    Columns keyed by (domain, arrow, codomain) contain row indices in the codomain.
    Instances must already satisfy any separately declared path equations.
    """
    require(sizes.keys() == observed_sizes.keys() == component.keys(), "sorts")
    require(columns.keys() == observed_columns.keys(), "generators")
    for sort, count in sizes.items():
        image = component[sort]
        if len(image) != count or count != observed_sizes[sort] or set(image) != set(range(count)):
            return ("not_bijective", sort)
        if sort in fixed and tuple(image) != tuple(range(count)):
            return ("changed_literal", sort)
    for key, column in columns.items():
        domain, arrow, codomain = key
        target = observed_columns[key]
        require(len(column) == sizes[domain] and len(target) == observed_sizes[domain], "totality")
        for row, endpoint in enumerate(column):
            mapped = target[component[domain][row]]
            require(0 <= endpoint < sizes[codomain] and 0 <= mapped < observed_sizes[codomain], "typing")
            if component[codomain][endpoint] != mapped:
                return ("square_failure", arrow, row, component[codomain][endpoint], mapped)
    return None


def instance(points, edges):
    sizes = dict(member=len(points), relation=len(edges), direction=2)
    columns = {("relation", "source", "member"): [edge[0] for edge in edges],
               ("relation", "target", "member"): [edge[1] for edge in edges],
               ("relation", "axis", "direction"): [edge[2][1] for edge in edges]}
    return sizes, columns


def naturality(before, after, member_map):
    if len(member_map) != len(before) or set(member_map) != set(range(len(after))) or len(before) != len(after):
        return "member_count"
    expected, observed = structure(before), structure(after)
    lookup = {edge: index for index, edge in enumerate(observed)}
    image = []
    for source, target, direction in expected:
        key = member_map[source], member_map[target], direction
        if key not in lookup:
            return "port_failure"
        image.append(lookup[key])
    if len(image) != len(observed):
        return "extra_relation"
    left, columns = instance(before, expected)
    right, observed_columns = instance(after, observed)
    component = dict(member=member_map, relation=image, direction=(0, 1))
    failure = check_generators(left, right, component, columns, observed_columns, {"direction"})
    require(failure is None, str(failure))
    return "preserved" if expected else "no_edges"


def inspect_projection(seen, predictors, sequence, action, value, points, target):
    # Check two purposes on the same input partition. Only actual historical transitions are used.
    key = action, value, len(points), tuple(structure(points))
    outputs = {"structure": (len(target), tuple(structure(target))),
               "effect": tuple((end[0] - start[0], end[1] - start[1])
                               for start, end in zip(points, target)) if len(points) == len(target)
                         else ("changed_size", len(target))}
    for purpose, output in outputs.items():
        previous = seen.setdefault((purpose, key), (sequence, output))
        if previous[0] == sequence:
            predictors[purpose + "_classes"] += 1
        elif previous[1] != output and (purpose + "_blocked", key) not in seen:
            seen[purpose + "_blocked", key] = True
            predictors[purpose + "_conflicts"].append((previous[0], sequence, action, value))
        if purpose == "effect" and previous[0] != sequence and ("repeated", key) not in seen:
            seen["repeated", key] = True
            predictors["repeated_classes"] += 1


def boundary(first, last, command):
    if first is None or not 1 <= command <= 6:
        return True
    return (first["state"] != "NOT_FINISHED" or last["state"] != "NOT_FINISHED"
            or last.get("full_reset", False) or first["levels_completed"] != last["levels_completed"]
            or tuple(map(len, first["frame"][-1])) != tuple(map(len, last["frame"][-1])))


def checked(public, relative, index):
    raw = (public / relative).read_bytes()
    entry = index["public/" + relative]
    digest = hashlib.sha256(raw).hexdigest()
    require(len(raw) == entry["bytes"] and digest == entry["sha256"], relative)
    return json.loads(raw), digest

def review_gaps(watches, views):
    for watch in watches:
        for view in views:
            watch["gap_phases"] += 1
            if any(set(line).intersection(watch["absent"]) for line in view):
                watch["phases_with_original_values_anywhere"] += 1
            if any(sample(view, point) in watch["absent"] for point in watch["points"]):
                watch["phases_with_original_values_locally"] += 1


def watch_return(watches, pending, actual, frame, event, observed, log):
    """A conditional question. No assumption that replacement is a physical cover."""
    remaining = []
    endpoint = observed["frame"][-1]
    for watch in watches:
        points = watch["points"]
        if any(sample(endpoint, point) == value for point, value in zip(points, watch["replacement"], strict=True)):
            remaining.append(watch)
            continue
        got = tuple(sample(endpoint, point) for point in points)
        union = row_order(point for ink in watch["absent"] for point in actual.get(ink, ()))
        same = union == points and got == watch["values"]
        compare = naturality(points, union, tuple(range(len(points))))
        log.append(dict(**watch, revealed=event["sequence"], got=got, relation=compare, revealed_size=len(union),
                        result="restored" if same else "different"))
    absent = tuple(sorted(set(pending) - set(actual)))
    if absent:
        points = row_order(point for ink in absent for point in pending[ink][0])
        values = tuple(sample(frame, point) for point in points)
        replacement = tuple(sample(endpoint, point) for point in points)
        phases = sum(all(sample(view, point) == value for point, value in zip(points, replacement, strict=True))
                     for view in observed["frame"])
        remaining.append(dict(lost=event["sequence"], absent=absent, points=points, values=values,
                              replacement=replacement, stable_phases=phases, edges=len(structure(points)),
                              gap_phases=0, phases_with_original_values_anywhere=0,
                              phases_with_original_values_locally=0))
    review_gaps(remaining, observed["frame"])
    return remaining


def verify_edits(public, index, replay):
    previous = None
    for applied in replay["applied_events"]:
        observed, _ = checked(public, "blobs/" + applied["response_blob"], index)
        transitions = []
        for frame in observed["frame"]:
            if previous is not None:
                require(tuple(map(len, previous)) == tuple(map(len, frame)), "frame domain")
                diff = [(column, row, old, new)
                        for row, (left, right) in enumerate(zip(previous, frame, strict=True))
                        for column, (old, new) in enumerate(zip(left, right, strict=True)) if old != new]
                transitions.append(sorted(diff))
            previous = frame
        actual = [sorted((edit["x"], edit["y"], edit["before"], edit["after"]) for edit in edits)
                  for edits in applied["transitions"]]
        require(actual == transitions, "phase edits " + applied["event_id"])


def audit(public):
    entries = read_json(public / "artifact-index.json")["files"]
    index = {item["path"]: item for item in entries}
    require(len(index) == len(entries), "duplicate artifact")
    paths = sorted(key[7:] for key in index if key.startswith("public/events/"))
    totals, codes, verdicts, changes, temporal = (Counter() for _ in range(5))
    history = defaultdict(History)
    last_bound, seen = {}, {}
    projections = dict(repeated_classes=0, structure_classes=0, effect_classes=0, structure_conflicts=[], effect_conflicts=[])
    previous = predecessor = None
    trace, events, watches, returns = [], [], [], []
    for relative in paths:
        event, _ = checked(public, relative, index)
        command, _ = checked(public, "commands/" + event["command_ref"] + ".json", index)
        for field in ("before_ref", "event_id", "sequence", "completion", "request_sha256", "response_blob"):
            require(event[field] == command[field], field)
        require(event["completion"] == "confirmed" and event["before_ref"] == predecessor
                and command["command_id"] == event["command_ref"], "chain")
        action = event["action"]["id"]
        require(action in (0, 1, 2, 3, 4, 5, 7) and set(event["action"]) == {"id"},
                "parameterized actions require a complete parameter reader")
        pending = {}
        if previous is not None and 1 <= action <= 5:
            require(action in previous["available_actions"], "command unavailable")
            frame = previous["frame"][-1]
            for ink, points in partition(frame).items():
                pending[ink] = (points, history[action, ink].frozen(frame, points))
        # Only now read the real returned pixels. The event file itself is an archival envelope.
        observed, digest = checked(public, "blobs/" + event["response_blob"], index)
        require(digest == event["response_blob"] and observed["action_input"]["id"] == action
                and len(observed["frame"]) == event["frame_count"], "receipt")
        events.append((event["event_id"], digest, event["frame_count"]))
        totals["events"] += 1
        totals["frames"] += len(observed["frame"])
        totals["action_" + str(action)] += 1
        if boundary(previous, observed, action):
            returns.extend(dict(**watch, result="interrupted") for watch in watches)
            watches.clear()
            history.clear()
            last_bound.clear()
            seen.clear()
            totals["boundary_or_reset"] += 1
        else:
            totals["continuous"] += 1
            actual = partition(observed["frame"][-1])
            totals["new_ink_scopes"] += len(set(actual) - set(pending))
            watches = watch_return(watches, pending, actual, frame, event, observed, returns)
            next_bound = {}
            for ink, (points, plan) in pending.items():
                status, expected, features = plan
                target = actual.get(ink, ())
                inspect_projection(seen, projections, event["sequence"], action, ink, points, target)
                codes[status] += 1
                if status == "fixed":
                    same = expected == target
                    moving = expected != points
                    name = ("change" if moving else "hold") + ("_hit" if same else "_miss")
                    tier = "shared" if features == ("shared",) else "refined"
                    verdicts[tier + "_" + name] += 1
                    mapping = tuple(range(len(points)))
                    relation = naturality(points, target, mapping)
                    changes[name + "_" + relation] += 1
                    if len(expected) == len(target):
                        require((set(expected) == set(target)) == same, "row ordering")
                    if relation == "preserved":
                        next_bound[ink] = points, target, mapping, moving, same
                        if ink in last_bound:
                            first, middle, earlier_map, moved, correct = last_bound[ink]
                            require(middle == points, "different middle occurrence")
                            composed = tuple(mapping[rank] for rank in earlier_map)
                            require(naturality(first, target, composed) == "preserved", "composition")
                            temporal["composable"] += 1
                            if moving or moved:
                                temporal["with_change_forecast"] += 1
                                temporal["both_right" if correct and same else "effect_failure"] += 1
                    if moving or target != points:
                        probe = history[action, ink].reader
                        bag = Counter(sample(frame, point) for point in apply(probe, points)) if probe else {}
                        trace.append(dict(sequence=event["sequence"], action=action, value=ink, read_bag=bag,
                                          members=len(points), start=points[0], forecast=expected[0],
                                          observed=target[0] if target else None, hits=same, tests=features,
                                          relation=relation, missed=len(set(expected)-set(target)),
                                          extra=len(set(target)-set(expected)), edges=len(structure(points))))
                history[action, ink].learn(frame, points, target)
            last_bound = next_bound
        previous, predecessor = observed, event["event_id"]
    returns.extend(dict(**watch, result="pending") for watch in watches)
    replay, _ = checked(public, "replay.json", index)
    require(events == [(entry["event_id"],entry["response_blob"],entry["frame_count"])
                       for entry in replay["applied_events"]], "replay")
    verify_edits(public, index, replay)
    classes = {purpose: {(first, command, ink) for first, _, command, ink
                         in projections[purpose + "_conflicts"]} for purpose in ("structure", "effect")}
    projections["effect_only"] = len(classes["effect"] - classes["structure"])
    projections["structure_only"] = len(classes["structure"] - classes["effect"])
    projections["both"] = len(classes["structure"] & classes["effect"])
    return dict(totals=totals, codes=codes, verdicts=verdicts, relations=changes,
                temporal=temporal, trace=trace, returns=returns, projections=projections)


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), sort_keys=True))
