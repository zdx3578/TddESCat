"""Prefix-only anti-unification over public endpoint edits. Standard Python 3.11+."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from operator import itemgetter
import argparse
import json
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def frame(record):
    cells = bytes(int(symbol, 16) for symbol in record["x"])
    require(len(cells) == record["w"] * record["h"], "wrong extent")
    return cells, record["w"], record["h"]


def episodes(path):
    # Do not execute site scripts. Only command, progress boundaries and public grids enter this reader.
    text = path.read_text()
    prefix = 'window.AWM_REPLAY=window.AWM_REPLAY||{};window.AWM_REPLAY["' + path.stem[7:] + '"]='
    require(text.startswith(prefix), "unexpected envelope")
    payload = json.loads(text[len(prefix):].rstrip(";\n"))
    old, width, height = frame(payload["f0"])
    previous_progress = None
    for number, record in enumerate(payload["steps"], 1):
        if "p" in record:
            old, width, height = frame(record["p"])
        if previous_progress is not None:
            require(previous_progress == record["l"] or "p" in record, "progress gap")
        previous_progress = record["L"]
        command = record["a"]
        if command == "RESET":
            parsed = (0, None, None)
        else:
            match = re.fullmatch(r"ACTION([1-7])(?::(\d+),(\d+))?", command)
            require(match is not None, "action syntax")
            parsed = tuple(None if part is None else int(part) for part in match.groups())
            require((parsed[0] == 6) == (parsed[1] is not None), "click parameters")
            if parsed[0] == 6:
                require(parsed[1] < width and parsed[2] < height, "click outside")
        # Yield the input before decoding any returned pixels for this event.
        yield ("prepare", number, "p" in record, old, width, height, parsed)
        patch = record["n"]
        if isinstance(patch, list):
            current = bytearray(old)
            for value in patch:
                require(0 <= value >> 4 < len(old), "invalid patch")
                current[value >> 4] = value & 15
            new = bytes(current)
            columns, rows = width, height
        else:
            new, columns, rows = frame(patch)
        reason = ("reset" if parsed[0] == 0 else "isolated" if parsed[0] == 7
                  else "boundary" if record["l"] != record["L"] or (width, height) != (columns, rows)
                  else "ordinary")
        yield ("settle", reason, new)
        old, width, height = new, columns, rows


# A predicate names one pre-action read. A removed condition is absent from the guard.
FIELDS = ("command", "click_column", "click_row", "clicked_value", "prior_command")
COLUMNS = ("column", "row", "before", "after")
MASKS = sorted(range(16), key=lambda mask: (4 - mask.bit_count(), -mask))


class Input:
    def __init__(self, number, old, width, height, command, previous):
        self.number, self.old, self.width, self.height = number, old, width, height
        kind, column, row = command
        self.clicked = None if column is None else old[row * width + column]
        self.features = (*command, self.clicked, previous)
        # Independent pre-state readers, not a choice of location from the unseen difference.
        totals = {}
        for address, pigment in enumerate(old):
            group = totals.setdefault(pigment, [0, 0, 0])
            group[0] += address % width
            group[1] += address // width
            group[2] += 1
        self.anchors = {pigment: (horizontal // count, vertical // count)
                        for pigment, (horizontal, vertical, count) in totals.items()}
        if column is not None:
            self.anchors[-1] = (column, row)


class Fragment:
    def __init__(self, event, indices):
        self.event = event
        points = [(index % event.width, index // event.width) for index in indices]
        self.column = sum(point[0] for point in points) // len(points)
        self.row = sum(point[1] for point in points) // len(points)
        self.shape = tuple((horizontal-self.column, vertical-self.row) for horizontal, vertical in points)
        self.before = bytes(event.old[index] for index in indices)
        self.after = bytes(event.new[index] for index in indices)
        self.whole = len(indices) == len(event.changed)


def summarize(event, new):
    event.new = new
    event.changed = tuple(index for index, pair in enumerate(zip(event.old, new, strict=True))
                          if pair[0] != pair[1])
    facts = [(index % event.width, index // event.width, event.old[index], new[index])
             for index in event.changed]
    # A lossless sorted multiset under each retained subset, including multiplicity.
    event.projections = {}
    for mask in MASKS:
        columns = [index for index in range(4) if mask & (1 << index)]
        if not columns:
            event.projections[mask] = len(facts)
        else:
            take = itemgetter(*columns)
            event.projections[mask] = tuple(sorted(map(take, facts)))
    # The whole effect competes with its relational projections. Never assign an entity ID.
    groups = defaultdict(list)
    for index in event.changed:
        for key in ((), (0, event.old[index]), (1, new[index]), (2, event.old[index], new[index])):
            groups[key].append(index)
    event.parts = [Fragment(event, indices) for indices in dict.fromkeys(map(tuple, groups.values()))]


def pair_distance(left, right):
    action_differences = sum(left.features[index] != right.features[index] for index in range(3))
    if len(left.changed) != len(right.changed):
        return action_differences + 5, abs(len(left.changed)-len(right.changed)), -1
    for mask in MASKS:
        if left.projections[mask] == right.projections[mask]:
            return action_differences + 4-mask.bit_count(), 0, mask
    raise ValueError("lost empty projection")


def minimal_masks(left, right):
    accepted = []
    for mask in MASKS:
        if any(mask & prior == mask for prior in accepted):
            continue
        if left.projections[mask] == right.projections[mask]:
            accepted.append(mask)
    return [[COLUMNS[index] for index in range(4) if not mask & (1 << index)] for mask in accepted]


# Literal values are nonnegative. Negative values refer to an input role by rank.
# The extra token for the click color is always below the negative rank interval.
def color_terms(left, right):
    if left.before == right.before and left.after == right.after:
        return left.before, left.after
    bindings = {}
    before, after = [], []
    for rank, (old_left, old_right) in enumerate(zip(left.before, right.before, strict=True)):
        if old_left == old_right:
            before.append(old_left)
        else:
            before.append(bindings.setdefault((old_left, old_right), -rank-1))
    clicked = (left.event.clicked, right.event.clicked)
    for new_left, new_right in zip(left.after, right.after, strict=True):
        if new_left == new_right:
            after.append(new_left)
        elif (new_left, new_right) in bindings:
            after.append(bindings[new_left, new_right])
        elif (new_left, new_right) == clicked:
            after.append(-len(before)-1)
        else:
            return None
    return tuple(before), tuple(after)


def addresses(left, right):
    # Derive displacement only from two completed examples. The same pre-read must reproduce it.
    delta = right.column-left.column, right.row-left.row
    if delta == (0, 0):
        yield (None, False, False, left.column, left.row)
        return
    for source, first in left.event.anchors.items():
        second = right.event.anchors.get(source)
        if second is None:
            continue
        if all(not difference or difference == second[axis]-first[axis]
               for axis, difference in enumerate(delta)):
            vary_column, vary_row = bool(delta[0]), bool(delta[1])
            yield (source, vary_column, vary_row, left.column - first[0]*vary_column,
                   left.row - first[1]*vary_row)


@dataclass(frozen=True)
class Program:
    reader: tuple
    shape: tuple
    before: object
    after: object

    def apply(self, event):
        source, vary_column, vary_row, base_column, base_row = self.reader
        if source is not None:
            if source not in event.anchors:
                return None
            horizontal, vertical = event.anchors[source]
            base_column += horizontal * vary_column
            base_row += vertical * vary_row
        indices = []
        width, height, cells = event.width, event.height, event.old
        for rank, (horizontal, vertical) in enumerate(self.shape):
            column, row = base_column+horizontal, base_row+vertical
            if not (0 <= column < width and 0 <= row < height):
                return None
            index = row * width + column
            indices.append(index)
            token = self.before[rank]
            if cells[index] != (token if token >= 0 else cells[indices[-token-1]]):
                return None
        if isinstance(self.after, bytes):
            return tuple(zip(indices, self.after))
        writes = []
        for index, token in zip(indices, self.after):
            value = (token if token >= 0 else event.clicked if token == -len(indices)-1
                     else cells[indices[-token-1]])
            if value is None or value == cells[index]:
                return None
            writes.append((index, value))
        return tuple(writes)


def fits(event, writes):
    return all(event.new[index] == value for index, value in writes)


def guard_allows(guard, event):
    return all(event.features[index] == value for index, value in guard)


def readings(features):
    return tuple(enumerate(features))


def resolve(proposals):
    # Unopposed writes are local hypotheses. Omitted addresses are held only for full-difference scoring.
    writes, conflict = {}, set()
    for subset in proposals:
        for index, value in subset:
            if index in writes and writes[index] != value:
                conflict.add(index)
            else:
                writes[index] = value
    for index in conflict:
        del writes[index]
    return writes, conflict


class Concept:
    """Shared program with multiple incomparable, removable guard conditions."""
    def __init__(self, program, archive):
        self.program = program
        self.failures = []
        self.positive = []
        self.rules = {}
        self.tried = set()
        for event in archive:
            writes = program.apply(event)
            if writes is not None:
                (self.positive if fits(event, writes) else self.failures).append(event)

    def revise(self, event, writes, metrics):
        if fits(event, writes):
            self.positive.append(event)
            return
        self.failures.append(event)
        for guard in list(self.rules):
            if guard_allows(guard, event):
                metrics["guard_retired"] += 1
                del self.rules[guard]

    def generalize(self, left, right, metrics):
        left_keys, right_keys = readings(left.features), readings(right.features)
        shared = tuple(field for field in left_keys if field in right_keys)
        if shared in self.tried:
            return
        self.tried.add(shared)
        if any(all(condition in shared for condition in guard) for guard in self.rules):
            return
        # Keep all negative cases, even holds. No condition may be removed if a false write enters.
        blocked = [prior for prior in self.failures if guard_allows(shared, prior)]
        if blocked:
            metrics["pair_blocked"] += 1
            return
        # Each link removes one field. Since the final common guard excludes every negative,
        # the intermediate (stronger) guards do too.
        removed = tuple(index for index, value in left_keys if (index, value) not in shared)
        metrics["paired_guard_steps"] += len(removed)
        # Continue through the partial order. A common read can go when history actually
        # contains another admissible value, or when it is auxiliary to the command.
        frontier, visited = [(shared, removed)], {shared}
        for guard, path in frontier:
            minimal = True
            for offset, (index, value) in enumerate(guard):
                weaker = guard[:offset] + guard[offset+1:]
                if weaker in visited:
                    minimal = False
                    continue
                if any(guard_allows(weaker, prior) for prior in self.failures):
                    metrics["necessary_guard"] += 1
                    continue
                if index < 3 and not any(prior.features[index] != value and guard_allows(weaker, prior)
                                         for prior in self.positive):
                    continue
                metrics["further_guard_steps"] += 1
                minimal = False
                visited.add(weaker)
                frontier.append((weaker, path+(index,)))
            if minimal and not any(all(term in guard for term in other) for other in self.rules):
                for other in list(self.rules):
                    if all(term in other for term in guard):
                        del self.rules[other]
                self.rules[guard] = (left.number, right.number, path)
                metrics["admitted"] += 1


def reader_name(source):
    return "absolute" if source is None else "click" if source == -1 else "pre_value_mean"


def describe(program, guard, origin):
    source, horizontal, vertical, column, row = program.reader
    first, second, path = origin
    return dict(pair=[first,second], guard={FIELDS[index]: value for index,value in guard},
                stepwise_removed=[FIELDS[index] for index in path],
                source=reader_name(source), source_value=source if source is not None and source>=0 else None,
                coordinate_terms=[["relative" if horizontal else "constant", column],
                                  ["relative" if vertical else "constant", row]],
                members=len(program.shape), examples=[list(entry) for entry in
                    list(zip(program.shape,program.before,program.after))[:4]],
                value_parameter=any(value<0 for value in program.after))


def measure(meter, guess, conflict, event):
    changed = event.changed
    correct = sum(event.new[index] == value and event.old[index] != value for index, value in guess.items())
    meter["actions"] += 1
    meter["actual"] += len(changed)
    meter["writes"] += len(guess)
    meter["correct"] += correct
    meter["conflict_cells"] += len(conflict)
    meter["some"] += int(correct > 0)
    if not changed:
        meter["empty"] += 1
        meter["empty_false"] += int(bool(guess or conflict))
    else:
        meter["nonempty"] += 1
        meter["issued"] += int(bool(guess))
        meter["exact"] += int(not conflict and len(guess) == correct == len(changed))
        meter["clean_partial"] += int(0 < correct == len(guess) < len(changed) and not conflict)
    return correct


class Learner:
    def __init__(self, stats):
        self.history = []
        self.groups = defaultdict(list)
        self.concepts = {}
        self.stats = stats
        self.raw = {}
        self.seen = set()

    def forecast(self, event):
        assessments, offered, unique = [], [], set()
        for concept in self.concepts.values():
            writes = concept.program.apply(event)
            if writes is None:
                continue
            assessments.append((concept, writes))
            for guard, source in concept.rules.items():
                if guard_allows(guard, event):
                    offered.append((concept.program, guard, source, writes))
                    unique.add(writes)
                    break
        event.assessments, event.offered = assessments, offered
        event.guess, event.conflict = resolve(unique)
        event.baseline = self.raw.get(event.features[:3], {})
        event.known = (event.features[:3],event.old) in self.seen

    def settle(self, event, new):
        summarize(event, new)
        metrics = self.stats
        for concept, writes in event.assessments:
            concept.revise(event, writes, metrics)
        del event.assessments
        self.seen.add((event.features[:3], event.old))
        self.raw[event.features[:3]] = {index: new[index] for index in event.changed}
        # Compute whole-receipt comparisons for *every* prior member of this continuous segment.
        pairs = {prior.number: pair_distance(prior,event) for prior in self.history}
        metrics["pairs"] += len(pairs)
        for cost, remainder, mask in pairs.values():
            metrics["equal_cardinality" if mask >= 0 else "different_cardinality"] += 1
        # Local alignments are independent of sorting the whole difference. No location is privileged.
        queue = []
        for part in event.parts:
            for prior in self.groups.get(part.shape, ()):
                old = prior.event
                removed = (int(prior.column != part.column) + int(prior.row != part.row)
                           + int(prior.before != part.before) + int(prior.after != part.after)
                           + sum(old.features[k]!=event.features[k] for k in range(3)))
                unmatched = len(event.changed)+len(old.changed)-2*len(part.shape)
                order = (removed, unmatched, *pairs[old.number][:2],old.number)
                queue.append((order, prior, part))
        metrics["local_comparisons"] += len(queue)
        self.history.append(event)
        for order, prior, part in sorted(queue,key=itemgetter(0)):
            old = prior.event
            ready = None
            for reader in addresses(prior, part):
                if ready is None:
                    ready = color_terms(prior,part)
                    if ready is None:
                        metrics["unbound_output"] += 1
                        break
                program = Program(reader, part.shape, *ready)
                concept = self.concepts.get(program)
                if concept is None:
                    concept = self.concepts[program] = Concept(program, self.history)
                    for example in (old,event):
                        proposal = program.apply(example)
                        require(proposal is not None and fits(example,proposal), "invalid substitution")
                    metrics["programs"] += 1
                concept.generalize(old, event, metrics)
        for part in event.parts:
            self.groups[part.shape].append(part)
        return min(pairs.items(), key=lambda item:item[1][:2]) if pairs else None

def run_game(path):
    counts, science, discovery = Counter(), defaultdict(Counter), Counter()
    examples, record = {}, []
    previous = None
    learner = Learner(discovery)
    for item in episodes(path):
        if item[0] == "prepare":
            _, number, reset, old, width, height, action = item
            if reset:
                learner, previous = Learner(discovery), None
            event = Input(number,old,width,height,action,previous)
            if 1 <= action[0] <= 6:
                learner.forecast(event)
            continue
        _, reason, new = item
        counts[reason] += 1
        counts["action_" + str(action[0])] += 1
        if reason != "ordinary":
            learner, previous = Learner(discovery), None
            continue
        nearest = learner.settle(event,new)
        previous = action[0]
        truth = dict((index,new[index]) for index in event.changed)
        baseline = {index:value for index,value in event.baseline.items() if old[index]!=value}
        correct = measure(science["all"],event.guess,event.conflict,event)
        measure(science["last_same_command"],baseline,(),event)
        measure(science["command_"+str(action[0])],event.guess,event.conflict,event)
        measure(science["seen" if event.known else "unseen"],event.guess,event.conflict,event)
        passed = bool(truth) and event.guess == truth and not event.conflict
        effects = Counter()
        winners = set()
        for program, guard, origin, writes in event.offered:
            kind = reader_name(program.reader[0])
            hit = all(truth.get(index) == value for index,value in writes)
            effects[kind+"_tried"] += 1
            if hit:
                effects[kind+"_confirmed"] += 1
                winners.add(kind)
            if hit and any(value<0 for value in program.after):
                winners.add("variable_value")
            label = kind+("_hit" if hit else "_miss")
            if label not in examples or (passed and not examples[label]["full_exact"]):
                examples[label] = dict(step=number, command=list(action), full_exact=passed,
                                       predicted=len(event.guess), correct=correct, changed=len(event.changed),
                                       **describe(program,guard,origin))
        for kind in winners:
            discovery["actions_with_" + kind + "_witness"] += 1
        if nearest is not None:
            prior, (cost,remainder,mask) = nearest
            if "nearest" not in examples and mask>=0 and len(truth) and cost:
                prior_event = next(h for h in learner.history if h.number==prior)
                examples["nearest"] = dict(pair=[prior,number],cost=cost,
                         drops=minimal_masks(prior_event,event))
        record.append([number,len(truth),len(event.guess),correct,len(event.conflict),
                       int(passed),int(event.known),nearest[0] if nearest else None,dict(effects)])
        del event.offered, event.baseline, event.conflict, event.guess
    return dict(game=path.stem[7:], sha256=sha256(path.read_bytes()).hexdigest(), coverage=counts,
                scores=dict(science), discovery=discovery, examples=examples, actions=record)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    options=parser.parse_args()
    options.destination.mkdir(exist_ok=True,parents=True)
    paths=[options.source] if options.source.is_file() else sorted(options.source.glob("replay-*.js"))
    require(paths,"no replay files")
    for path in paths:
        result=run_game(path)
        (options.destination/(result["game"]+".json")).write_text(json.dumps(result,sort_keys=True)+"\n")
        print(result["game"],dict(result["scores"]["all"]),flush=True)


if __name__ == "__main__":
    main()
