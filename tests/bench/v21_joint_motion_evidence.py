"""Prefix-only analysis of native public receipts. No solver or environment calls.

A colour-flow witness is conditional on a single colour-preserving translation.
A site permutation is conditional on an invariant, closed set of locations.
Neither grants object identity, causation or control. Frames use zero-based (x,y).
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response, replay_matches
from scripts.v14_click_binding import checked_click_binding
from scripts.v14_public_prefix import (
    continuous_history, ordered_event_paths, read_public_check, receipt_boundary,
)
from scripts.v21_effect_motion import components
from scripts.v21_effect_tasks import canonical, delta, points, require
from scripts.v21_effect_transport import colour, fibre, flow
from tests.bench.public_coverage import parameter_key


def fingerprint(value):
    return sha256(canonical(value)).hexdigest()


def shifted(point, offset):
    return point[0] + offset[0], point[1] + offset[1]


def sorted_groups(items):
    return sorted((sorted(group) for group in items), key=lambda group: group[0])


def transport_observations(before, after, counts):
    """One denominator per indexed phase and visible colour, including stationary."""
    rows = {}
    by_direction = defaultdict(dict)
    for ink in sorted({v for frame in (before, after) for row in frame for v in row}):
        fit = fibre(before, after, ink)
        choices = list(map(tuple, fit["choices"]))
        row = rows[ink] = dict(status=fit["status"], lost=fit["loss"], gained=fit["gain"],
                              directions=choices)
        counts["colour_phases"] += 1
        if len(choices) != 1:
            counts["ambiguous" if choices else fit["status"]] += 1
            continue
        counts["unique"] += 1
        direction, = choices
        source, target = colour(before, ink), colour(after, ink)
        mobile = flow(source, target, direction)
        require(mobile, "Unique nonzero translation without moving support")
        row["moving"] = sorted(mobile)
        by_direction[direction][ink] = mobile
        for arity in (4, 8):
            mixed = []
            for part in components(source, arity):
                if part & mobile and part - mobile:
                    mixed.append(dict(size=len(part), moving=sorted(part & mobile),
                                      stationary_example=min(part - mobile)))
            if mixed:
                counts[f"mixed_{arity}"] += 1
                row[f"mixed_{arity}"] = mixed
    shared = []
    for direction, parts in sorted(by_direction.items()):
        if len(parts) > 1:
            sites = set().union(*parts.values())
            shared.append(dict(direction=direction, colours=sorted(parts),
                               connected_parts=sorted_groups(components(sites, 4))))
    counts["cross_colour_directions"] += len(shared)
    return rows, shared


# A finite relational vocabulary. Every column is evaluated in the before-frame.
# No absolute coordinates, component orientation labels or game-specific constants.
NEIGHBOURS = tuple((dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy)


def offsets(direction):
    return tuple(dict.fromkeys((direction, tuple(-v for v in direction), *NEIGHBOURS)))


def signature(frame, point, steps):
    x, y = point
    ink = frame[y][x]

    def read(position):
        col, row = position
        if 0 <= col < len(frame[0]) and 0 <= row < len(frame):
            return int(frame[row][col] == ink)
        return -1

    return tuple(read(shifted(point, step)) for step in steps)


def restrict(key, selected):
    return tuple(key[index] for index in selected)


def minimal_columns(table, width):
    """Lazy conflict cuts. Find every minimum-cardinality separating projection."""
    cuts = []
    for size in range(width + 1):
        solutions = []
        for selected in combinations(range(width), size):
            if any(cut.isdisjoint(selected) for cut in cuts):
                continue
            grouped = {}
            for full, label in table.items():
                key = restrict(full, selected)
                previous = grouped.setdefault(key, full)
                if table[previous] != label:
                    cuts.append({i for i in range(width) if full[i] != previous[i]})
                    break
            else:
                solutions.append((selected, {key: table[full] for key, full in grouped.items()}))
        if solutions:
            return solutions
    raise ValueError("Distinct full signatures should separate every retained label")


class MotionScope:
    """Conjoin all constraints for one exact command, colour and indexed phase."""

    def __init__(self):
        self.possible = None
        self.observations = []
        self.training = []
        self.table = {}
        self.support = defaultdict(set)
        self.conflict = None
        self.solutions = None

    def learn(self, frame, final, ink, witness, event):
        if witness["status"] != "stationary":
            choices = set(witness["directions"])
            self.possible = choices if self.possible is None else self.possible & choices
        # Once inconsistent, this unconditional model cannot return on this segment.
        if self.possible == set() or self.conflict:
            self.observations.clear()
            return
        self.observations.append((event, frame, final))
        self.training.append(event)
        if not self.possible or len(self.possible) != 1:
            return
        direction, = self.possible
        steps = offsets(direction)
        support, table = self.support, self.table
        pending, self.observations = self.observations, []
        for event, before, after in pending:
            source = colour(before, ink)
            mobile = flow(source, colour(after, ink), direction)
            require(mobile is not None, "Lost a training constraint")
            for point in sorted(source):
                key = signature(before, point, steps)
                label = point in mobile
                if key not in table:
                    self.solutions = None
                    table[key] = label
                if table[key] != label:
                    self.conflict = dict(status="missing_distinction", offsets=steps, signature=key,
                                         opposite=sorted(support[key]), event=event, point=point)
                    return
                support[key].add(event)

    def propose(self, frame, ink):
        if self.possible == set():
            return dict(status="no_common_direction")
        if self.conflict:
            return self.conflict
        if not self.possible or len(self.possible) != 1:
            return dict(status="direction_open")
        direction, = self.possible
        steps = offsets(direction)
        support, table = self.support, self.table
        if set(table.values()) != {True, False}:
            return dict(status="no_split_evidence")
        if self.solutions is None:
            self.solutions = minimal_columns(table, len(steps))
        solutions = self.solutions
        source = colour(frame, ink)
        proposals = []
        for selected, rule in solutions:
            origins = defaultdict(set)
            for full, label in table.items():
                if label:
                    origins[restrict(full, selected)].update(support[full])
            if any(len(events) < 2 for events in origins.values()):
                return dict(status="sparse_positive")
            proposed = set()
            for point in source:
                key = restrict(signature(frame, point, steps), selected)
                if key not in rule:
                    return dict(status="unseen_projection")
                if rule[key]:
                    proposed.add(point)
            proposals.append(proposed)
        if any(group != proposals[0] for group in proposals[1:]):
            return dict(status="competing_projections", alternatives=len(solutions))
        moving = proposals[0]
        targets = {shifted(point, direction) for point in moving}
        if targets & (source - moving) or any(not (0 <= x < len(frame[0]) and 0 <= y < len(frame))
                                             for x, y in targets):
            return dict(status="infeasible_projection")
        split = sum(bool(group & moving and group - moving) for group in components(source, 4))
        return dict(status="forecast", direction=direction, moving=sorted(moving),
                    split_four=split, selections=[[steps[i] for i in cols] for cols, _ in solutions],
                    training=list(self.training), expected=sorted((source - moving) | targets))


class SitePermutation:
    """Refine the common value partition over input and output ports, without geometry.

    Equal words are interned together on both sides. For a closed support, matching
    by word is sufficient precisely when all source/destination sizes agree.
    """
    def __init__(self):
        self.inputs = {}
        self.outputs = {}
        self.active = set()
        self.events = []

    def learn(self, before, after, event):
        intern = {}
        for x, y in points(before):
            point = (x, y)
            if before[y][x] != after[y][x]:
                self.active.add(point)
            for side, frame in ((self.inputs, before), (self.outputs, after)):
                pair = (side.get(point), frame[y][x])
                side[point] = intern.setdefault(pair, len(intern))
        self.events.append(event)

    def propose(self, before):
        if len(self.events) < 2:
            return dict(status="need_repetition", regions=[])
        sources, targets, linked = defaultdict(list), defaultdict(list), defaultdict(set)
        for point in sorted(self.active):
            left, right = self.inputs[point], self.outputs[point]
            sources[left].append(point)
            targets[right].append(point)
            linked[left].add(right)
            linked[right].add(left)
        regions = []
        remaining = set(linked)
        for start in sorted(linked):
            if start not in remaining:
                continue
            remaining.remove(start)
            group = [start]
            for tag in group:
                new = linked[tag] & remaining
                group.extend(sorted(new))
                remaining.difference_update(new)
            blocks = [dict(sources=sources[tag], targets=targets[tag]) for tag in sorted(group)]
            if any(len(block["sources"]) != len(block["targets"]) for block in blocks):
                regions.append(dict(status="unbalanced_region", blocks=blocks))
                continue
            writes, unknown = [], []
            for block in blocks:
                values = {before[y][x] for x, y in block["sources"]}
                if len(values) == 1:
                    value, = values
                    writes.extend((x, y, value) for x, y in block["targets"])
                else:
                    unknown.extend(block["targets"])
            unique = all(len(block["sources"]) == 1 for block in blocks)
            regions.append(dict(status="unique" if unique else "ambiguous", blocks=blocks,
                                predicted=sorted(writes), unknown=sorted(unknown)))
        return dict(status="projected", training=list(self.events), regions=regions)


def grade_motion(proposal, final, ink, witness):
    if proposal["status"] != "forecast":
        return None
    expected, observed = set(proposal["expected"]), colour(final, ink)
    # A fibre can be predicted correctly without identifying its moving members.
    comparable = witness is not None and witness["directions"] == [proposal["direction"]]
    return dict(extra=sorted(expected - observed), missing=sorted(observed - expected),
                exact_colour=expected == observed,
                conditional_members=proposal["moving"] == witness["moving"] if comparable else None)


def grade_permutation(prediction, before, final):
    correct, extra, wrong, false_holds, holds = [], [], [], [], 0
    covered = set()
    for region in prediction["regions"]:
        for x, y, value in region.get("predicted", ()):
            require((x, y) not in covered, "Overlapping permutation targets")
            covered.add((x, y))
            old, observed = before[y][x], final[y][x]
            if value == old == observed:
                holds += 1
            elif value == old:
                false_holds.append((x, y))
            elif old == observed:
                extra.append((x, y))
            elif value != observed:
                wrong.append((x, y))
            else:
                correct.append((x, y))
    return dict(correct_changes=correct, correct_holds=holds, extra=extra, wrong=wrong,
                false_holds=false_holds, outside=sorted(set(delta(before, final)) - covered))


class PhaseHistory:
    def __init__(self):
        self.motions = defaultdict(MotionScope)
        self.sites = SitePermutation()

    def propose(self, before):
        visible = {ink for row in before for ink in row}
        return dict(motion={ink: self.motions[ink].propose(before, ink)
                            for ink in sorted(visible & self.motions.keys())},
                    permutation=self.sites.propose(before))

    def learn(self, before, after, witnesses, event):
        for ink, witness in witnesses.items():
            self.motions[ink].learn(before, after, ink, witness, event)
        self.sites.learn(before, after, event)


def evaluate(before, frames, history, plans, event, counts):
    previous = before
    result = []
    aligned = True
    for index, frame in enumerate(frames):
        aligned = aligned and list(map(len, frame)) == list(map(len, before))
        if not aligned:
            counts["unaligned_phases"] += 1
            result.append(dict(index=index, status="unaligned"))
            continue
        adjacent = len(delta(previous, frame))
        changed = len(delta(before, frame))
        counts.update(dict(indexed_phases=1, changed=changed, adjacent=adjacent,
                           eligible=len(frame) * len(frame[0])))
        witnesses, shared = transport_observations(before, frame, counts)
        plan = plans.get(index)
        graded = None
        if plan is not None:
            verdicts = {}
            for ink, proposal in plan["motion"].items():
                counts["proposal_" + proposal["status"]] += 1
                outcome = grade_motion(proposal, frame, ink, witnesses.get(ink))
                if outcome is not None:
                    verdicts[ink] = outcome
                    if proposal["split_four"]:
                        counts["forecast_split"] += 1
                        counts["forecast_split_exact_colour"] += int(outcome["exact_colour"])
                        if outcome["conditional_members"] is not None:
                            counts["forecast_split_comparable"] += 1
                            counts["forecast_split_same_members"] += int(outcome["conditional_members"])
            permutation = grade_permutation(plan["permutation"], before, frame)
            graded = dict(motion=verdicts, permutation=permutation)
        else:
            permutation = grade_permutation(dict(regions=[]), before, frame)
        for name, value in permutation.items():
            counts["permutation_" + name] += value if isinstance(value, int) else len(value)
        result.append(dict(index=index, status="aligned", changed=changed, adjacent=adjacent,
                           observations=witnesses, shared_directions=shared, verdict=graded))
        history.setdefault(index, PhaseHistory()).learn(before, frame, witnesses, event)
        previous = frame
    return result


def analyse(public):
    """Use an already released, verified native capture. Never write into it."""
    supervision = json.loads((public / "supervision.json").read_bytes())
    require(supervision["state"] == "FINISHED" and supervision["execution_mode"] == "native_host"
            and supervision["implementation_status"] == "verified", "Expected completed native run")
    source = json.loads((public / "arc-source.json").read_bytes())
    require(source["environment"] == "official_offline_http", "Expected official public capture")
    game = source["game_id"]
    counts, actions, chain = Counter(), Counter(), sha256()
    history, seen, rows, receipts = {}, set(), [], []
    previous = None
    for path in ordered_event_paths(public):
        raw = path.read_bytes()
        chain.update(sha256(raw).digest())
        event = json.loads(raw)
        ident = event["event_id"]
        require(path.stem == ident and ident not in seen and event["completion"] == "confirmed"
                and event["before_ref"] == (previous[0]["event_id"] if previous else None)
                and (not previous or event["sequence"] > previous[0]["sequence"]), "Broken public chain")
        seen.add(ident)
        command = parameter_key(event["action"])
        number = command[0]
        require(type(number) is int and 0 <= number <= 7, "Invalid command")
        prior = previous[1] if previous else None
        if number:
            require(prior is not None and number in prior["available_actions"] and event.get("dispatch"),
                    "No legal, committed predecessor")
        check_command_binding(public, event, game, previous=previous)
        # No response, outcome, phase count, role or training label goes into propose.
        before = prior["frame"][-1] if number else None
        active = history.get(command, {})
        plans = {index: model.propose(before) for index, model in sorted(active.items())}
        seal = fingerprint(plans)
        response = public_response(public, event)
        require(response["game_id"] == game and len(response["frame"]) == event["frame_count"]
                and response["frame"], "Mismatched response")
        receipts.append((ident, event["response_blob"], event["frame_count"]))
        boundary = receipt_boundary(event, prior, response)
        entry = dict(event=ident, before=event["before_ref"], command=command, boundary=boundary,
                     response=event["response_blob"], prefix_predictions=plans, prediction_digest=seal)
        label = "RESET" if not number else "ACTION" + ":".join(map(str, command))
        actions[label] += 1
        if number == 6:
            require(len(command) == 3 and all(type(v) is int and 0 <= v < 64 for v in command[1:]),
                    "Invalid public click")
            name = event["command_ref"] + ".json"
            decision = json.loads((public / "decisions" / name).read_bytes())
            check = read_public_check(public, name)
            require(check["event_ref"] == ident, "Wrong click receipt")
            checked_click_binding(decision, check, event, prior, response, required=True)
            entry["grid_mapping_recorded"] = "grid_to_screen" in decision["click_binding_domain"]
        local = Counter()
        if number == 7:
            local["isolated"] += 1
        elif number and boundary == "continuous":
            frames = response["frame"]
            entry["absent_indices"] = sorted(set(plans) - set(range(len(frames))))
            local["absent_indices"] += len(entry["absent_indices"])
            entry["phases"] = evaluate(before, frames, history.setdefault(command, {}), plans, ident, local)
        else:
            local["boundary_" + boundary] += 1
        if not continuous_history(event, prior, response):
            history.clear()
        require(fingerprint(plans) == seal, "History changed a pre-outcome prediction")
        counts.update(local)
        entry["counts"] = local
        rows.append(entry)
        previous = event, response
    require(rows and replay_matches(public, receipts), "Public replay missing or incomplete")
    require(counts["changed"] == sum(counts["permutation_" + name] for name in
                                    ("correct_changes", "outside", "wrong", "false_holds")),
            "Unaccounted phase edits")
    require(counts["colour_phases"] == sum(counts[name] for name in
            ("unique", "ambiguous", "stationary", "unbalanced", "no_ray")), "Lost a colour witness")
    windows = []
    ordinary = []

    def flush():
        if ordinary:
            windows.append(dict(events=[record["event"] for record in ordinary],
                                counts=sum((record["counts"] for record in ordinary), Counter())))
            ordinary.clear()

    for row in rows:
        if row["command"][0] in (0, 7):
            flush()
        else:
            ordinary.append(row)
            if len(ordinary) == 5 or row["boundary"] != "continuous":
                flush()
    flush()
    return dict(scope="offline_conditional_evidence_only", game=game,
                commit=supervision["implementation_commit"], chain=chain.hexdigest(),
                actions=actions, counts=counts, windows=windows, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", nargs="+", type=Path, help="Released native public directories")
    args = parser.parse_args()
    for directory in args.public:
        print(json.dumps(analyse(directory), sort_keys=True, separators=(",", ":")), flush=True)
