"""Independent reconstruction from the issued prefix, including failed reads.

Coordinates in public commands and displacement vectors are (x, y). Sites in
certificates are one based, row major. Neither a local match nor fitting the
training table is a confirmation of an intervention.
"""
from collections import Counter
from itertools import combinations, product

import numpy as np

from scripts.v22_operational import digest, require
from scripts import v22_motion_composition as images, v22_part_coordinates as relative, v22_guard_choices as guards
from scripts.v22_generated_reads import Sample
from scripts.v22_motion_equations import member_equations, member_issuer

ZERO = (0, 0)


def partition(values):
    names = {}
    return tuple(names.setdefault(v, len(names) + 1) for v in values)


def project(rows, answers, query, *, limit=4096):
    """Index complete columns only. Replay obstructions and issue a deletion
    witness for every coordinate. The lifted factor is unique on its image."""
    require(type(limit) is int and limit > 0, "invalid joint work allowance")
    require(rows and len(rows) == len(answers) and all(len(r) == len(query) for r in rows),
            "misaligned motion comparison")
    groups, omitted, checked = {}, [], 0
    for i, column in enumerate(zip(*rows, query, strict=True), 1):
        if None in column:
            omitted.append(i)
        elif len(set(column[:-1])) > 1:
            groups.setdefault(partition(column), []).append(i)
    columns = list(groups)
    alternatives = []

    def certificate(status, answer=None, conflict=None):
        return dict(status=status, answer=answer, conflict=conflict, aliases=list(groups.values()),
                    omitted=omitted, checked=checked, alternatives=alternatives)

    def lookup(key, i):
        return tuple(columns[k][i] for k in key)

    def obstruction(key, earliest=False):
        by_label = {}
        best = None
        for i, value in enumerate(answers):
            ref = by_label.setdefault(lookup(key, i), i)
            if answers[ref] != value:
                if not earliest:
                    return ref + 1, i + 1
                if best is None or ref < best[0] - 1:
                    best = ref + 1, i + 1
                    if ref == 0:
                        return best
        return best

    if len(set(answers)) == 1:
        checked += 1
        alternatives.append(dict(key=[], answer=answers[0], support=list(range(1, len(rows) + 1)), deletions=[]))
        return certificate("defined", answers[0])
    queue = [()]
    minimal, seen, first = [], set(queue), None
    for key in queue:
        if any(set(sub) <= set(key) for sub in minimal):
            continue
        if checked >= limit:
            return certificate("limited", conflict=first)
        checked += 1
        pair = obstruction(key, earliest=True)
        if pair is None:
            minimal.append(key)
            continue
        first = first or pair
        i, j = pair
        splitters = [k for k, column in enumerate(columns) if column[i - 1] != column[j - 1]]
        if not splitters:
            return certificate("missing_read" if omitted else "inseparable", conflict=pair)
        for k in splitters:
            new = tuple(sorted((*key, k)))
            if new not in seen and not any(set(sub) <= set(new) for sub in minimal):
                seen.add(new)
                queue.append(new)

    for key in sorted(minimal, key=lambda k: (len(k), k)):
        target = lookup(key, -1)
        support = [i + 1 for i in range(len(answers)) if lookup(key, i) == target]
        deletions = [obstruction(tuple(k for k in key if k != omit)) for omit in key]
        require(all(deletions) and len({answers[i - 1] for i in support}) <= 1,
                "redundant or inconsistent motion variables")
        alternatives.append(dict(key=[i + 1 for i in key], support=support, deletions=deletions,
                                 answer=answers[support[0] - 1] if support else None))
    options = {p["answer"] for p in alternatives}
    if len(options - {None}) > 1:
        return certificate("disagreement")
    if None in options:
        return certificate("outside_image")
    return certificate("defined", options.pop()) if options else certificate("unresolved")


def plus(p, q):
    return p[0] + q[0], p[1] + q[1]


def delta(p, q):
    return p[0] - q[0], p[1] - q[1]


def sites(frame):
    yx = np.asarray(frame)
    return {int(c): [(int(x), int(y)) for y, x in zip(*np.where(yx == c), strict=True)]
            for c in np.unique(yx)}


def ordered(points):
    return sorted(points, key=lambda p: (p[1], p[0]))


def footprint(frame, positions, colors):
    points = ordered(p for c in colors for p in positions.get(c, ()))
    if not points:
        return None
    origin = min(x for x, _ in points), min(y for _, y in points)
    return dict(origin=origin, offsets=[delta(p, origin) for p in points],
                paint=[int(frame[y, x]) for x, y in points])


def components(points, arity=4):
    seen = set(points)
    steps = [p for p in product((-1, 0, 1), repeat=2)
             if p != ZERO and (arity == 8 or 0 in p)]
    for start in ordered(seen):
        if start not in seen:
            continue
        seen.remove(start)
        part = [start]
        for location in part:
            for step in steps:
                end = plus(location, step)
                if end in seen:
                    part.append(end)
                    seen.remove(end)
        yield tuple(ordered(part))


def displacement(left, right, color):
    a, b = left.get(color), right.get(color)
    if a and b and len(a) == len(b):
        diff = delta(b[0], a[0])
        if all(plus(p, diff) == q for p, q in zip(a, b, strict=True)):
            return diff
    return None


def discover(before, after, left, right, *, event="", evidence=None, audit=None):
    evidence = [] if evidence is None else evidence
    records = member_equations(before, after, event)
    if audit is not None:
        audit.extend(records)
    changed = None
    for result in records:
        if not result["classes"]:
            continue
        issue = member_issuer(result)
        step = result["step"]
        colors = [cs[0] for cs in result["classes"] if len(cs) == 1]
        if colors:
            if changed is None:
                changed = {(int(x), int(y)) for y, x in zip(*np.nonzero(before != after), strict=True)}
            translated = [p for p in changed if (q := plus(p, step)) in changed
                          and before[p[1], p[0]] == after[q[1], q[0]]]
            members = {p: part for part in components(translated) for p in part}
            for c in colors:
                support = left[c]
                part = members.get(support[0])
                if part and all(members.get(p) is part for p in support):
                    marker = footprint(before, left, [c])
                    evidence.append(issue("anchor", [c]))
                    yield dict(kind="anchor", colors=[c], marker=marker["offsets"],
                               offsets=[delta(p, marker["origin"]) for p in part],
                               paint=[int(before[y, x]) for x, y in part])
        unions = [("parallel", list(pair)) for pair in combinations(colors, 2)]
        if len(colors) > 2:
            unions.append(("parallel", colors))
        unions.extend(("minimal", group) for group in result["classes"] if len(group) > 1)
        for method, group in unions:
            shape = footprint(before, left, group)
            target = footprint(after, right, group)
            require(shape and target and shape["offsets"] == target["offsets"] and
                    delta(target["origin"], shape["origin"]) == step, "member support does not translate")
            evidence.append(issue(method, group))
            yield dict(kind="union", colors=group, marker=[], offsets=shape["offsets"], paint=shape["paint"])


def inside(shape, p):
    return 0 <= p[0] < shape[1] and 0 <= p[1] < shape[0]


def bind(seed, frame, positions):
    body = footprint(frame, positions, seed["colors"])
    if not body:
        return None
    if seed["kind"] == "union":
        return body if seed["offsets"] == body["offsets"] else None
    if seed["marker"] != body["offsets"]:
        return None
    for offset, c in zip(seed["offsets"], seed["paint"], strict=True):
        x, y = plus(offset, body["origin"])
        if not inside(frame.shape, (x, y)) or frame[y, x] != c:
            return None
    return dict(origin=body["origin"], offsets=seed["offsets"], paint=seed["paint"])


def transfer(frame, body, step):
    source = [plus(body["origin"], p) for p in body["offsets"]]
    require(len(set(source)) == len(source) == len(body["paint"]) and
            all(inside(frame.shape, (x, y)) and frame[y, x] == c
                for (x, y), c in zip(source, body["paint"], strict=True)), "unbound moving support")
    target = [plus(p, step) for p in source]
    occupied, destination = set(source), set(target)
    return dict(target=target,
                outside=[j for j, p in enumerate(target, 1) if not inside(frame.shape, p)],
                entering=[j for j, p in enumerate(target, 1) if p not in occupied and inside(frame.shape, p)],
                leaving=[j for j, p in enumerate(source, 1) if p not in destination])


def variables(frame, body, step, depth, context):
    ops, values = ["step", "origin"], [step, body["origin"]]
    details = []
    for k in range(4):
        trace = transfer(frame, body, step)
        pixels = tuple((j, int(frame[trace["target"][j - 1][::-1]])) for j in trace["entering"])
        outside = tuple(trace["outside"])
        ops.append(f"histogram(enter(turn{k}))")
        values.append((outside, tuple(sorted(Counter(c for _, c in pixels).items()))))
        if depth > 1:
            details.append((outside, pixels))
        step = -step[1], step[0]
    for k, item in enumerate(details):
        ops.append(f"align(enter(turn{k}))")
        values.append(item)
    if depth >= 3:
        ops.append("predecessor(command)")
        values.append(context)
    return ops, values


def past_read(model, history, r, step, depth):
    slot = r["slot"]
    cache = model["readings"]
    key = slot, step, depth
    if key not in cache:
        body = dict(origin=r["origin"], offsets=model["seed"]["offsets"], paint=r["prior"])
        previous = history[slot - 2][1] if slot > 1 else None
        cache[key] = variables(history[slot - 1][0], body, step, depth, previous)[1]
    return cache[key]


def conditions(model, history, frame, rows, body, step):
    seen, steps = {}, {}
    basis = None
    for row in rows:
        if row["step"] is None:
            continue
        cmd = row["command"]
        first = seen.setdefault(cmd, row)
        if (row["step"] == ZERO) != (first["step"] == ZERO) and not basis:
            basis = first["slot"], row["slot"]
        if row["step"] != ZERO:
            steps.setdefault(cmd, row["step"])
    if basis is None:
        return None
    eligible = [r for r in rows if r["command"] in steps and r["step"] is not None]
    answers = [1 if r["step"] == ZERO else 2 for r in eligible]
    count = 0
    for depth in range(1, 4):
        past = [past_read(model, history, r, steps[r["command"]], depth) for r in eligible]
        ops, query = variables(frame, body, step, depth, history[-1][1])
        result = project(past, answers, query)
        count += result["checked"]
        if result["status"] != "inseparable" or depth == 3:
            result.update(basis=basis, depth=depth, ops=ops, slots=[r["slot"] for r in eligible], checked=count)
            return result


def displacement_program(model, history, frame, peers, body, nominal):
    moving = [r for r in peers if r["step"] != ZERO]
    steps = list(dict.fromkeys(r["step"] for r in moving))
    if len(steps) < 2:
        return None
    rows = [past_read(model, history, r, nominal, 2) for r in moving]
    ops, query = variables(frame, body, nominal, 2, None)
    result = project(rows, [steps.index(r["step"]) + 1 for r in moving], query)
    if result["answer"] is not None:
        result["answer"] = steps[result["answer"] - 1]
    return dict(steps=steps, slots=[r["slot"] for r in moving], ops=ops, **result)


def transported(offsets, rows, command, step):
    if step == ZERO:
        return None
    assignments = set()
    for swap, a, b in product((False, True), (-1, 1), (-1, 1)):
        def apply(p):
            x, y = reversed(p) if swap else p
            return x * a, y * b

        image = list(map(apply, offsets))
        origin = min(x for x, _ in image), min(y for _, y in image)
        inverse = {delta(p, origin): i for i, p in enumerate(image)}
        if set(inverse) != set(offsets):
            continue
        for r in rows:
            if r["command"] != command and r["step"] is not None and apply(r["step"]) == step:
                assignments.add(tuple(r["paint"][inverse[p]] for p in offsets))
                if len(assignments) > 1:
                    return None
    return list(assignments.pop()) if assignments else None


def internal_program(model, rows, peers, command, body, step, mode):
    rigid = body["paint"]
    prior = peers[-1]["paint"]
    broken = next((r["slot"] for r in peers if r["prior"] != r["paint"]), None)
    changed = next((r["slot"] for r in peers if r["paint"] != peers[0]["paint"]), None)
    cross = None if mode == "no_opportunity" else transported(model["seed"]["offsets"], rows, command, step)
    permits = [k for k, ok in zip(("identity", "repeat", "transport"),
                                  (not broken, not changed, cross is not None), strict=True) if ok]
    if mode == "no_failure":
        method, paint = "identity", rigid
    elif cross is not None and not changed and cross == prior:
        method, paint = "transport", cross
    elif cross is not None and ((not broken and cross != rigid) or (not changed and cross != prior)):
        method, paint = "disagreement", None
    elif not broken:
        method, paint = "identity", rigid
    elif not changed:
        method, paint = "repeat", prior
    elif cross is not None:
        method, paint = "transport", cross
    else:
        method, paint = "missing_transform", None
    return dict(method=method, paint=paint, permits=permits, prior=prior, cross=cross,
                broken=broken, changed=changed)


def predict(model, history, frame, rows, body, command, mode):
    peers = [r for r in rows if r["command"] == command and r["step"] is not None]
    if not peers:
        return None
    anchor = model["seed"]["kind"] == "anchor"
    nominal = next((r["step"] for r in peers if r["step"] != ZERO), None) if anchor else peers[-1]["step"]
    if nominal is None:
        return None
    step, moves = nominal, nominal != ZERO
    guard = motion = assignment = None
    if anchor and mode != "no_failure":
        guard = conditions(model, history, frame, rows, body, nominal)
        if guard:
            moves = None if guard["answer"] is None else guard["answer"] == 2
            step = None if moves is None else nominal if moves else ZERO
        if moves:
            motion = displacement_program(model, history, frame, peers, body, nominal)
            if motion:
                step = motion["answer"]
    elif not anchor:
        assignment = internal_program(model, rows, peers, command, body, nominal, mode)
    paint = body["paint"] if not assignment else assignment["paint"]
    trace = transfer(frame, body, nominal)
    del trace["target"]
    if trace["outside"]:
        moves = step = None
    elif step is not None and step != nominal and transfer(frame, body, step)["outside"]:
        step = None
    failure = guard is not None or motion is not None or bool(assignment and assignment["broken"])
    purpose, options = "none", set()
    if assignment:
        purpose = "assignment"
        values = dict(identity=body["paint"], repeat=assignment["prior"], transport=assignment["cross"])
        options = {tuple(values[k]) for k in assignment["permits"]}
    elif motion and motion["status"] == "disagreement":
        purpose = "displacement"
        options = {a["answer"] for a in motion["alternatives"] if a["answer"] is not None}
    elif guard:
        purpose = "moves"
        options = {a["answer"] for a in guard["alternatives"] if a["answer"] is not None}
    guaranteed = 0 if trace["outside"] else max(0, len(options) - 1)
    return dict(command=command, nominal=nominal, moves=moves, step=step, paint=paint, guard=guard,
                motion=motion, assignment=assignment, failure=failure, purpose=purpose, guaranteed=guaranteed, **trace)


def shapes(positions, colors):
    if all(c in positions for c in colors):
        return tuple(tuple(delta(p, positions[c][0]) for p in positions[c]) for c in colors)
    return None


def decompose(model, positions, commands, invalid, start, mode, *, refine_parts=True):
    if model["seed"]["kind"] != "union":
        return None
    valid = [r for r in model["pieces"] if r["slot"] >= start and r["event"] not in invalid]
    if not valid:
        return None
    positive = [r["slot"] for r in valid if len(set(r["parts"])) == 1]
    negative = [r["slot"] for r in valid if len(set(r["parts"])) > 1]
    geometry = shapes(positions, model["seed"]["colors"])
    hypotheses = []
    for command in commands:
        peers = [r for r in valid if r["shapes"] == geometry and r["command"] == command]
        if not peers:
            continue
        steps = {r["parts"] for r in peers}
        coupled = {len(set(item)) == 1 for item in steps}
        conditional = coupled.pop() if len(coupled) == 1 else None
        if len(steps) > 1 and refine_parts and mode not in ("no_failure", "no_discovery", "no_retention"):
            update = relative.refine(identifier(model["seed"]), model["seed"]["colors"], peers, positions, command,
                                     conditional)
            if not {update["refinement"]["ref"], update["refinement"]["source"]}.intersection(invalid):
                hypotheses.append(update)
                continue
        hypotheses.append(dict(command=command, slots=[r["slot"] for r in peers],
                               conditional=conditional, parts=steps.pop() if len(steps) == 1 else None))
    return dict(positive=positive, negative=negative, unconditional=not negative or mode == "no_failure",
                hypotheses=hypotheses)


def identifier(seed):
    return digest([seed["kind"], seed["colors"], seed["marker"], seed["offsets"],
                   seed["paint"] if seed["kind"] == "anchor" else None])


class MotionReview:
    def __init__(self, *, refine_parts=True, rank_guards=True):
        self.rank_guards = rank_guards
        self.refine_parts = refine_parts
        self.models = {}
        self.history = []
        self.samples = []
        self.events = []
        self.frame = self.positions = None

    def observe(self, event, command, before, after):
        require(event and event not in self.events and (self.frame is None or np.array_equal(self.frame, before))
                and before.shape == after.shape, "motion evidence is not consecutive")
        left = self.positions or sites(before)
        right = sites(after)
        evidence = []
        seeds = discover(before, after, left, right, event=event, evidence=evidence)
        self._record(event, command, before, after, left, right,
                     ((seed, evidence[-1]) for seed in seeds), components=True)

    def _record(self, event, command, before, after, left, right, proofs, *, components):
        slot = len(self.history) + 1
        for seed, origin in proofs:
            model = self.models.setdefault(identifier(seed), dict(seed=seed, roots={}, origins={}, rows=[],
                                                                  pieces=[], readings={}))
            require(slot not in model["roots"], "duplicate support")
            model["roots"][slot] = seed
            model["origins"][slot] = origin
        for model in self.models.values():
            seed = model["seed"]
            source = bind(seed, before, left)
            parts = tuple(displacement(left, right, c) for c in seed["colors"]) if components else None
            if components and seed["kind"] == "union" and None not in parts:
                model["pieces"].append(dict(slot=slot, event=event, command=command, parts=parts,
                                            positions=[left[c][0] for c in seed["colors"]],
                                            shapes=shapes(left, seed["colors"])))
            if source:
                target = bind(seed, after, right)
                model["rows"].append(dict(slot=slot, event=event, command=command, origin=source["origin"],
                                          prior=source["paint"], parts=parts,
                                          step=delta(target["origin"], source["origin"]) if target else None,
                                          paint=target["paint"] if target else []))
        prior = before.copy() if self.frame is None else self.frame
        self.frame = after.copy()
        self.history.append((prior, command))
        self.samples.append(Sample(event, self.events[-1] if self.events else "", list(command),
                                   prior.reshape(-1), [self.frame.reshape(-1)], {}, {}))
        self.events.append(event)
        self.positions = right

    def plan(self, anchor, before, frame, commands, groups, invalid=(), *, mode="full", remaining=2,
             protected=False, clock="consensus", rebuild=None):
        require(before == (self.events[-1] if self.events else anchor) and
                (self.frame is None or np.array_equal(self.frame, frame)), "unbound movement prefix")
        candidates = list(dict.fromkeys(tuple(c) for c in commands if
                          (1 <= c[0] <= 5 and c[1] == c[2] == -1)
                          or (c[0] == 6 and min(c[1:]) >= 0 and max(c[1:]) < 64)))
        models = []
        best = trial = None
        for key, model in self.models.items():
            roots = [i for i in model["roots"] if self.events[i - 1] not in invalid
                     and model["origins"][i]["ref"] not in invalid]
            start = roots[0] if roots else len(self.events) + 1
            evidence = model["origins"].get(start)
            seed = model["roots"].get(start, model["seed"])
            born = self.events[start - 1] if roots else None
            body = bind(seed, frame, self.positions)
            rows = [r for r in model["rows"] if r["slot"] >= start and r["event"] not in invalid]
            state = "withdrawn" if not roots or key in invalid else "ready" if body else "unbound"
            slots = [r["slot"] for r in rows]
            coupling = None if state == "withdrawn" else decompose(
                model, self.positions, candidates, invalid, start, mode, refine_parts=self.refine_parts)
            predictions = []
            if state == "ready":
                known = {r["command"] for r in rows}
                for j, c in enumerate(candidates, 1):
                    if c not in known:
                        continue
                    call = predict(model, self.history, frame, rows, body, c, mode)
                    if call is None:
                        continue
                    predictions.append(call)
                    if (not call["guaranteed"] or protected or remaining <= 1 or mode in
                            ("shadow", "no_retention", "no_discovery",
                             "no_failure" if call["failure"] else "no_opportunity")):
                        continue
                    sources = [r["event"] for r in rows]
                    origins = {groups.get(e) for e in sources}
                    if None in origins or len(origins) < 2:
                        continue
                    score = -call["guaranteed"], len(seed["offsets"]), j, key
                    if best is None or score < best:
                        best = score
                        problem = digest([anchor, key, c])
                        trial = dict(problem=problem, binding=digest([before, problem, slots, sources, evidence, call]),
                                     id=key, command=c, guaranteed=call["guaranteed"], kind=call["purpose"],
                                     sources=sources, proof_paths=[sources.copy()], forecast=[])
                images.extend(predictions, self.samples, frame, key, model, rows, body, roots, invalid,
                              mode, clock, rebuild)
            models.append(dict(id=key, born=born, roots=roots, evidence=evidence, seed=seed, state=state, slots=slots,
                               coupling=coupling, predictions=predictions))
        if self.rank_guards:
            trial = guards.refine_trial(trial, models, anchor, before, invalid)
        return dict(version=2, control=False, models=models, trial=trial)


def commitment(plan, command):
    command = tuple(command)
    require(plan["version"] == 2 and plan["control"] is False and
            ((1 <= command[0] <= 5 and command[1:] == (-1, -1)) or
             (command[0] == 6 and len(command) == 3 and min(command[1:]) >= 0 and max(command[1:]) < 64)),
            "invalid image request")
    options, paths = [], []
    for model in plan["models"]:
        for call in model["predictions"]:
            c = call.get("composition")
            if tuple(call["command"]) != command or c is None:
                continue
            if c["status"] == "disagreement":
                return None
            if c["status"] != "defined" or not c["sources"]:
                continue
            if options and options[0][2] != c["forecast"]:
                return None
            options.append((model["id"], c["ref"], c["forecast"], c["sources"], c.get("refs", []),
                            images.decomposition(c) if "corrected" in c else None))
            if c["sources"] not in paths:
                paths.append(c["sources"].copy())
    if not options:
        return None
    sources = list(dict.fromkeys(e for path in paths for e in path))
    forecast = options[0][2].copy()
    binding = digest([command, [o[:2] for o in options], forecast, paths])
    witnesses = []
    for name, ref, _, reads, refs, region in options:
        w = dict(id=name, ref=ref, sources=reads.copy(), refs=refs.copy())
        if region is not None:
            from copy import deepcopy
            w["decomposition"] = deepcopy(region)
        witnesses.append(w)
    return dict(id=options[0][0], binding=binding, kind="composition",
                sources=sources, proof_paths=paths, forecast=forecast, witnesses=witnesses)


def bridges(before, frames, *, version=2):
    require(type(version) is int and version in (1, 2) and
            all(f.shape == before.shape for f in frames), "invalid temporary component domain")
    found = []
    if len(frames) < 2:
        return found
    final = frames[-1]
    middle = np.asarray(frames[:-1])
    if version == 1:
        # Historical sealed outcomes tracked a return somewhere in the image.
        temporary = (middle != before) & (before == final)
        restored = set(map(int, before[temporary.any(axis=0)]))
        colors = restored | set(map(int, middle[temporary]))
    else:
        contact = (middle != before) & (middle != final)
        colors = set(map(int, middle[contact]))
    if not colors:
        return found

    def indices(points):
        return [1 + x + y * before.shape[1] for x, y in points]

    def pixels(frame, color):
        return [(int(x), int(y)) for y, x in zip(*np.where(frame == color), strict=True)]

    for color, arity in product(sorted(colors), (4, 8)):
        original = list(components(pixels(before, color), arity))
        if len(original) < 2:
            continue
        retained = set(components(pixels(final, color), arity))
        stable = [part for part in original if part in retained]
        if len(stable) < 2:
            continue
        for phase, image in enumerate(middle, 1):
            if version == 2 and not np.any((image == color) & contact[phase-1]):
                continue
            for union in components(pixels(image, color), arity):
                present = set(union)
                legs = [part for part in stable if present.issuperset(part)]
                if len(legs) < 2:
                    continue
                extra = ordered(present.difference(*legs))
                item = dict(color=color, arity=arity, phase=phase, groups=[indices(p) for p in legs],
                            added=indices(extra), fresh=indices(p for p in extra if before[p[::-1]] != color))
                if version == 1:
                    item["restored"] = color in restored
                else:
                    require(item["fresh"], "no new contact")
                    missing = [i for i in item["fresh"] if before.flat[i-1] != final.flat[i-1]]
                    item.update(restored=not missing, unrestored=missing)
                found.append(item)
    return found


def bridge_evidence(before, frames, rows):
    """Recompute the entire incidence matrix only on the demanded sites."""
    ends = {}
    for b in rows:
        k = (b["arity"], b["color"], tuple(map(tuple, b["groups"])), tuple(b["added"]))
        ends.setdefault(k, []).append(b)
    episodes = []
    for batch in ends.values():
        b = batch[0]
        positions = sorted([i for part in b["groups"] for i in part] + b["added"])
        require(len(set(positions)) == len(positions) and b["fresh"], "aliased support")
        selected = np.asarray(positions)-1
        initial = before.flat[selected]
        values = np.stack([f.flat[selected] for f in frames])
        matches = values == b["color"]
        same = values == initial

        def windows(mask):
            return (np.flatnonzero(mask)+1).tolist()

        phases = [item["phase"] for item in batch]
        common = windows(matches.all(axis=1))
        original = windows(same.all(axis=1))
        require(phases == sorted(set(phases)) and set(phases) <= set(common)
                and len(frames) not in common, "invalid bridge phases")
        ports = {}
        for j, p in enumerate(positions):
            left, right = int(initial[j]), int(values[-1, j])
            active, prior = windows(matches[:, j]), windows(same[:, j])
            key = left, right, tuple(active), tuple(prior)
            ports.setdefault(key, dict(sites=[], initial=left, final=right, present=active, returned=prior))["sites"].append(p)
        record = {k: v for k, v in b.items() if k != "phase"}
        require(all({k: v for k, v in t.items() if k != "phase"} == record for t in batch), "mixed bridge")
        episodes.append(dict(record, phases=phases, ports=list(ports.values()), common=common, original=original,
                             complete=bool(same[-1].all())))
    return dict(version=2, control=False, episodes=episodes)


def split_problem(seed, parts):
    if None in parts or len(set(parts)) <= 1:
        return None
    edges, separate, protect, cut = [], [], [], []
    for i, j in combinations(range(1, len(parts) + 1), 2):
        edges.append([i, j, len(edges) + 1])
        if parts[i - 1] == parts[j - 1]:
            protect.append([i, j])
        else:
            separate.append([i, j])
            cut.append(len(edges))
    # Every pair with distinct targets is a one-link obligation.
    proof = dict(status="complete", checked=1, first_path=dict(ends=separate[0], path=cut[:1]), solutions=[cut])
    return dict(colors=seed["colors"], edges=edges, separate=separate, protect=protect, split=proof)


def component_outcome(plan, command, parts):
    if plan is None:
        return None
    call = next((p for p in plan["hypotheses"] if tuple(p["command"]) == command), None)
    known = None not in parts
    observed = len(set(parts)) == 1 if known else None
    coupled = call["conditional"] == observed if known and call and call["conditional"] is not None else None
    separate = call["parts"] == parts if known and call and call["parts"] is not None else None
    result = dict(parts=parts, observed=observed, same=observed if plan["unconditional"] else None,
                  coupled=coupled, separate=separate)
    if call and "refinement" in call:
        result["refined"] = relative.outcome(call, known, parts, coupled, separate)
    return result


def assess(row, command, before, after, left, right):
    seed = row["seed"]
    require(identifier(seed) == row["id"], "motion identity mismatch")
    source = bind(seed, before, left)
    parts = tuple(displacement(left, right, c) for c in seed["colors"])
    coupling = component_outcome(row["coupling"], command, parts)
    if not source or row["state"] != "ready":
        return dict(id=row["id"], status=row["state"], coupling=coupling)
    target = bind(seed, after, right)
    actual = delta(target["origin"], source["origin"]) if target else None
    group = "lost_support" if not target else "rigid" if target["paint"] == source["paint"] else "rearranged"
    result = dict(id=row["id"], group=group, actual=actual, parts=parts, coupling=coupling,
                  loss=None if target else split_problem(seed, parts))
    p = next((p for p in row["predictions"] if tuple(p["command"]) == tuple(command)), None)
    if p is None:
        return dict(result, status="unseen_command")
    trace = transfer(before, source, p["nominal"])
    require(all(trace[k] == p[k] for k in ("entering", "leaving", "outside")), "changed displacement sites")
    assignment = p["assignment"]
    assigned = p["paint"] == target["paint"] if target and p["paint"] is not None else None
    moves = p["moves"] == (actual != ZERO) if actual is not None and p["moves"] is not None else None
    position = p["step"] == actual if p["step"] is not None else None
    correct = position and assigned is True if position is not None and p["paint"] is not None else None
    rigid = actual == p["nominal"] and target["paint"] == source["paint"]
    repeat = actual == p["nominal"] and target["paint"] == assignment["prior"] if assignment else None
    cross = (actual == p["nominal"] and target["paint"] == assignment["cross"]
             if assignment and assignment["cross"] is not None else None)
    failed = ("support" if not target else "condition" if moves is False else "displacement" if position is False
              else "assignment" if assigned is False else None)
    status = "refuted" if failed else "unknown" if correct is None else "supported"
    details = dict(result, status=status, moves=moves, position=position, assigned=assigned, correct=correct,
                   rigid=rigid, repeat=repeat, cross=cross, failed=failed)
    if "composition" in p:
        details["composition"] = images.score(p["composition"], before, after)
    return details


def measure(plan, command, before, frames, *, bridge_version=2):
    require(plan["version"] == 2 and plan["control"] is False and len(frames) and
            all(f.shape == before.shape for f in frames), "bad movement commitment")
    after = frames[-1]
    details = []
    if plan["models"]:
        left, right = sites(before), sites(after)
        details = [assess(m, command, before, after, left, right) for m in plan["models"]]
    rows = bridges(before, frames, version=bridge_version)
    measured = dict(details=details, bridges=rows)
    if rows and bridge_version == 2:
        measured["recovery"] = bridge_evidence(before, frames, rows)
    return measured
