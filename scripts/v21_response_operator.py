"""Independent reconstruction of final-frame hypotheses from the public prefix.

The replay verifier knows neither the solver's component labels nor its lookup
tables. It builds its own role bindings, recomputes both possible read orders,
and checks the exact dispatch before inspecting the corresponding receipt.
"""
from collections import defaultdict
from functools import cached_property

from scripts.v14_public_prefix import continuous_history, receipt_boundary
from scripts.v20_target_audit import require
from scripts.v21_operator_monitor import OperatorMonitorAudit
from scripts.v21_read_routing import paid_rows, slot_route
from scripts.v21_receipt_dimensions import encoded
from scripts import v21_response_clocks as clocks
from scripts.v21_guide_transfer import guide_template
from scripts.v21_repaint_transfer import advancing_repaint
from scripts.v21_pulse_probes import pulse_bounds, repaint_response
from scripts import v21_placement_effects
from scripts.v21_click_domains import click_domain, domain_sources
from scripts.v21_reversible_effects import reversible
from scripts.v21_sweep_probes import measure_sweep
from scripts import v21_response_composites as composite
from scripts import v21_permutation_effects as permutations
from scripts import v21_contact_guards as guards
from scripts import v21_motion_companions as companions
from tests.bench.v14_numeric_process import components


class Screen:
    def __init__(self, pixels):
        self.pixels = pixels
        self.phases = self.ticks = self.pulse = self.sweep = None

    @cached_property
    def faces(self):
        return {clocks.face(box, k): box for box in self.boxes for k in range(1, 5)}

    @cached_property
    def boxes(self):
        boxes = []
        for color, cells in components(self.pixels):
            xs, ys = zip(*cells)
            w = max(xs) - min(xs) + 1
            h = max(ys) - min(ys) + 1
            if w*h == len(cells):
                boxes.append((min(xs), min(ys), w, h, color))
        return sorted(boxes)

    @cached_property
    def unique(self):
        groups = defaultdict(list)
        for box in self.boxes:
            groups[box[2:]].append(box)
        return {k: v[0] for k, v in groups.items() if len(v) == 1}

    def cells(self, region):
        x, y, w, h = region[:4]
        if x < 0 or y < 0 or y+h > len(self.pixels) or x+w > len(self.pixels[0]):
            return None
        return {(u, v): self.pixels[v][u] for u in range(x, x+w) for v in range(y, y+h)}

    def single(self, region):
        cells = self.cells(region)
        if cells and len(colors := set(cells.values())) == 1:
            return colors.pop()
        return None

    def paint(self, region, color):
        return [(x, y, old, color) for (x, y), old in self.cells(region).items() if old != color]

    def read(self, ring):
        return [self.pixels[y][x] for x, y in ring]


def strips(row, current):
    def faces(box):
        x, y, w, h, c = box
        return [(x+w, y, h, c), (x, y, h, c), (y+h, x, w, c), (y, x, w, c)]

    def section(box, k, n):
        x, y, w, h, _ = box
        return [(x, y, n, h), (x+w-n, y, n, h), (x, y, w, n), (x, y+h-n, w, n)][k]

    def index(screen):
        lookup = defaultdict(list)
        for b in screen.boxes:
            for key in enumerate(faces(b)):
                lookup[key].append(b)
        return lookup

    _, _, before, after = row
    dest, live = index(after), index(current)
    for old in before.boxes:
        for k, key in enumerate(faces(old)):
            if len(dest[k, key]) != 1 or len(live[k, key]) != 1:
                continue
            b = live[k, key][0]
            axis = 2 + k//2
            n = old[axis] - dest[k, key][0][axis]
            if not 0 < n <= b[axis]:
                continue
            v = after.single(section(old, k, n))
            if v is not None and v != old[-1]:
                yield dict(kind="strip", box=b, edge=k+1, size=n, color=v, mode="advance",
                           writes=current.paint(section(b, k, n), v))


def rings(row):
    _, _, before, after = row
    stable = {b[:4] for b in before.boxes} & {b[:4] for b in after.boxes}
    shapes = defaultdict(set)
    for x, y, w, h in stable:
        shapes[w, h].add((x, y))
    for size, points in sorted(shapes.items()):
        if len(points) < 4:
            continue
        distances = set()
        for rev in (False, True):
            lines = defaultdict(list)
            for x, y in points:
                i, j = (x, y) if rev else (y, x)
                lines[i].append(j)
            for line in lines.values():
                seq = sorted(line)
                distances.update(v-u for u, v in zip(seq, seq[1:]))
        if not distances:
            continue
        d = min(distances)
        edges = {p: {(x+d, y), (x-d, y), (x, y+d), (x, y-d)} & points
                 for p in points for x, y in [p]}
        seen = set()
        for start in sorted(points):
            if start in seen:
                continue
            group, pending = set(), {start}
            while pending:
                p = pending.pop()
                group.add(p)
                pending.update(edges[p] - group)
            seen.update(group)
            if any(len(edges[p]) != 2 for p in group):
                continue
            ring = [start, min(edges[start])]
            while len(ring) < len(group):
                ring.append(next(iter(edges[ring[-1]] - {ring[-2]})))
            yield size, ring


def shifted(values, d):
    return values[d:] + values[:d]


def evaluate(data, current, d, swapped):
    def split(seq):
        neighbour = shifted(seq, d)
        return (neighbour, seq) if swapped else (seq, neighbour)

    reads = []
    _, own, target = data[-1]
    first, second = split(own)
    paid = paid_rows(first, target)
    double = {first[i-1] for i in paid}
    mapping = {}
    for a, b, out in zip(first, second, target, strict=True):
        if mapping.setdefault((a, b if a in double else None), out) != out:
            return paid, dict(status="collision", result=None, reads=reads)

    def apply(source, seq):
        secondary, colors = [], []
        for i, (a, b) in enumerate(zip(*split(seq), strict=True), 1):
            if a in double:
                secondary.append(i)
            key = a, b if a in double else None
            if key not in mapping:
                if a not in double:
                    secondary.append(i)
                reads.append(dict(source=source, through=i, secondary=secondary, stop="absent_pair"))
                return None
            colors.append(mapping[key])
        reads.append(dict(source=source, through=len(seq), secondary=secondary, stop="complete"))
        return dict(result=colors, secondary=secondary)

    result = apply(None, current)
    if result is None:
        status = "new_input"
    elif any((apply(event, src) or {}).get("result") != out for event, src, out in data[:-1]):
        status = "history_conflict"
    else:
        status = "fitted"
    return paid, dict(status=status, result=result, reads=reads)


def attempt(rows, current, ring, direction, route, *, certified_search=False, protect_order=True):
    data = [(e, a.read(ring), b.read(ring)) for e, _, a, b in rows]
    proposal = None
    if len(rows) > 1:
        _, src, target = data[-2]
        proposal = slot_route(rows[-2][0], src, shifted(src, direction), target, certified_search=certified_search)
    swap = bool(route and proposal and proposal["order"] and proposal["order"]["swap"])
    ports = current.read(ring)
    paid, primary = evaluate(data, ports, direction, swap)
    paired_paid, paired = evaluate(data, ports, direction, not swap)
    # Keep charges in the actual call order and report both proof trees in
    # the original semantic order. The paired path can veto a disagreement
    # but cannot create permission to predict on an unseen reference input.
    base, other = (paired, primary) if protect_order and swap else (primary, paired)
    status = base["status"]
    fitted = status == "fitted", other["status"] == "fitted"
    if all(fitted) and base["result"]["result"] != other["result"]["result"]:
        status = "order_conflict"
    record = dict(direction=direction, proposal=proposal, swap=swap, training=rows[-1][0], paid=paid,
                  paired_paid=paired_paid, status=status, result=base["result"], reads=base["reads"], paired=other)
    if protect_order:
        def cost(path):
            return dict(first=sum(r["through"] for r in path["reads"]),
                        second=sum(len(r["secondary"]) for r in path["reads"]))

        kind = {(True, False): "reference_only", (False, True): "alternative_only",
                (False, False): "neither", (True, True): "different" if status == "order_conflict" else "same"}[fitted]
        record["order_check"] = dict(kind=kind, reference=base["status"], primary_lookup=cost(primary),
                                     paired_lookup=cost(paired))
    return record


def cycles(rows, current, route, *, certified_search=False, protect_order=True):
    boxes = {b[:4] for b in current.boxes}
    for size, ring in rings(rows[-1]):
        if not all(p+size in boxes for p in ring) or rows[-1][2].read(ring) == rows[-1][3].read(ring):
            continue
        examples = [row for row in rows if all(s.single(p+size) is not None for p in ring for s in row[2:])]
        attempts = [attempt(examples, current, ring, d, route, certified_search=certified_search,
                            protect_order=protect_order) for d in (-1, 1)]
        choices = {tuple(a["result"]["result"]) for a in attempts if a["status"] == "fitted"}
        writes = []
        mode = "unknown"
        if len(choices) == 1 and not any(a["status"] == "order_conflict" for a in attempts):
            mode = "copy"
            for p, color in zip(ring, choices.pop(), strict=True):
                writes.extend(current.paint(p+size, color))
        yield dict(kind="cycle", shape=size, ring=ring, mode=mode, attempts=attempts, writes=writes)


def displacement(b, a):
    return a[0]-b[0], a[1]-b[1]


def underlay(history, box, role):
    color = box[4]
    for event, _, before, after in reversed(history):
        if after.single(box) != color:
            break
        prior = before.cells(box)
        if set(prior.values()) == {color}:
            continue
        if color in prior.values() or role not in before.unique:
            break
        return event, [(x, y, color, value) for (x, y), value in prior.items()]
    return None, []


def translate(history, rows, current, key, delta):
    box = current.unique[key]

    def destination(b):
        return (b[0]+delta[0], b[1]+delta[1], *key[:2])

    def vacated(b):
        x, y, w, h, c = b
        dx, dy = delta
        if abs(dx) >= w or abs(dy) >= h:
            return b
        if dx:
            return (x if dx > 0 else x+w+dx, y, abs(dx), h, c)
        return (x, y if dy > 0 else y+h+dy, w, abs(dy), c)

    def contact(s, b):
        colors = s.cells(destination(b))
        return tuple(colors.values()) if colors else None

    site = contact(current, box)
    if site is None:
        return None
    support, stopped, unknown = [], [], []
    disagreement = False
    modes, reveals = set(), set()
    for event, _, before, after in rows:
        source = before.unique.get(key)
        dest = after.unique.get(key)
        outcome = "unknown"
        if not source or not dest:
            unknown.append(event)
        elif displacement(source, dest) == delta:
            support.append(event)
            outcome = "move"
            if (color := after.single(vacated(source))) is not None:
                reveals.add(color)
        elif source == dest:
            stopped.append(event)
            outcome = "hold"
        else:
            disagreement = True
        if source and contact(before, source) == site:
            modes.add(outcome)
    if not support:
        return None
    mode = "move"
    if stopped or disagreement:
        mode = modes.pop() if len(modes) == 1 else "unknown"
    writes = []
    reveal = None
    if mode == "move":
        reveal, writes = underlay(history, vacated(box), key)
        if reveal is None:
            if len(reveals) != 1:
                return None
            writes.extend(current.paint(vacated(box), reveals.pop()))
        writes.extend(current.paint(destination(box), box[-1]))
    return dict(kind="translation", box=box, shift=delta, mode=mode, underlay=reveal,
                support=support, stopped=stopped, unknown=unknown, writes=writes)


def primary_parts(history, rows, screen, route, version):
    parts = []
    if rows:
        parts.extend(cycles(rows, screen, route, certified_search=version >= 14, protect_order=version >= 45))
        slots = {p+t["shape"] for t in parts for p in t["ring"]}
        parts.extend(strips(rows[-1], screen))
        used = set()
        for _, _, old, new in reversed(rows):
            for k in sorted((old.unique.keys() & new.unique.keys() & screen.unique.keys()) - used):
                delta = displacement(old.unique[k], new.unique[k])
                overlap = abs(delta[0]) < k[0] and abs(delta[1]) < k[1]
                axial = (delta[0] == 0) != (delta[1] == 0)
                if old.unique[k][:4] in slots or overlap and (version < 8 or not axial):
                    continue
                used.add(k)
                if (part := translate(history, rows, screen, k, delta)) is not None:
                    parts.append(part)
        if not parts and all(a.pixels == b.pixels == screen.pixels for _, _, a, b in rows):
            parts.append(dict(kind="same_image", mode="hold", writes=[]))
    return parts


def forecast(history, before, screen, command, *, route=True, contacts=True, companion=True, rank_duration=True,
             repaint=True, shared_clock=True, inverse=True, placement=True, domains=True, transfer=True, version=1,
             domain_excluded=(), complete_contacts=True, timing=None):
    """Version declares available mechanisms. An ablation disables only its own mechanism."""
    rank_duration = version >= 15 and rank_duration
    rows = [row for row in history if row[1] == command and 1 <= command[0] <= 6]
    parts = primary_parts(history, rows, screen, route, version)
    if timing is not None:
        # Contact guards can revise a part in place after the raw
        # hypotheses have been sealed. Keep only the original operands.
        timing.extend(dict(mode=p["mode"], writes=tuple(tuple(w) for w in p["writes"])) for p in parts)
    extra = clocks.extend(parts, history, screen, command, spatial=version >= 4, integral=version >= 7,
                          rank_duration=rank_duration,
                          legacy_scope=version < 42 or not domains or bool(rows), exact=version >= 48) if version >= 2 else {}
    if version >= 3:
        composite.extend(parts, history, screen, command, member_evidence=version >= 50)
    if version >= 5 and (sources := permutations.extend(
            parts, history, screen, command, independent=version >= 7, lattice=version >= 11, rank_duration=rank_duration,
            parallel=version >= 17, chain=version >= 35, shared_clock=version >= 21 and shared_clock)):
        extra = dict(scope=sources, phase=None)
    if repaint and version >= 20 and (not rows or version >= 26) and (sources := repaint_response(
            parts, history, screen, command, fresh=not rows, repeat=version >= 26, variable=version >= 36,
            multicolor=version >= 40,
            precedent=getattr(screen, "precedent", None) if version >= 44 and transfer else None)):
        extra = dict(scope=sources, phase=None)
    if (inverse and version >= 23 and rows and extra.get("phase") is None
            and (sources := reversible(parts, history, screen, command, selectors=version >= 32))):
        extra = dict(scope=sources, phase=None)
    if (placement and version >= 41 and extra.get("phase") is None
            and (sources := v21_placement_effects.placement(parts, history, screen, command))):
        extra.update(scope=sources)
    if version >= 6:
        extra["contact"] = guards.apply(
            parts, history, screen, command, require_all=version >= 46 and complete_contacts) if contacts else None
    if companion and version >= 12:
        companions.extend(parts, history, screen)
    if (version >= 42 and domains and command[0] == 6 and not rows and extra["phase"] is None
            and parts and all(p["kind"] == "clock" for p in parts)):
        domain = click_domain(history, screen, command, parts, excluded=domain_excluded, proofs=version >= 49)
        extra["scope"] = domain_sources(domain)
        if domain is not None:
            extra["domain"] = domain
    sites = [w[:2] for p in parts for w in p["writes"]]
    status = ("isolated" if command[0] == 7 else "unseen" if not rows and not extra.get("scope") else "unbound" if not parts
              else "overlap" if len(sites) != len(set(sites))
              else "partial" if any(p["mode"] == "unknown" or any(
                  m["independent"] for m in p.get("members", ())) for p in parts) else "forecast")
    return dict(version=version, before=before, command=command, sources=[r[0] for r in rows],
                status=status, parts=parts, **extra)


def settle(prediction, event, prior, response):
    b = prior["frame"][-1]
    after = Screen(response["frame"][-1])
    same = receipt_boundary(event, prior, response) == "continuous" and all(
        list(map(len, f)) == list(map(len, b)) for f in response["frame"])
    actual = {(x, y, c, after.pixels[y][x]) for y, row in enumerate(b) for x, c in enumerate(row)
              if c != after.pixels[y][x]} if same else None
    checks, expected = [], set()
    for p in prediction["parts"]:
        if not same or p["mode"] == "unknown":
            checks.append(dict(status="undecided" if same else "boundary", correct=None))
            continue
        writes = set(map(tuple, p["writes"]))
        expected.update(writes)
        ok = writes <= actual
        if p["kind"] == "clock" or prediction["version"] >= 7 and p["kind"] == "strip":
            ok = ok and clocks.retained(after, p)
        if p["kind"] == "rigid":
            ok = ok and composite.retained(after, p)
        if p["kind"] == "translation" and (p["mode"] == "hold" or prediction["version"] >= 8):
            x, y, w, h, c = p["box"]
            dx, dy = (0, 0) if p["mode"] == "hold" else p["shift"]
            ok = ok and after.single((x+dx, y+dy, w, h)) == c
        if p["kind"] == "placement":
            ok = ok and after.single(p["destination"]) == p["destination"][-1]
        if p["kind"] == "same_image":
            ok = not actual
        if p["kind"] == "permutation":
            ok = all(after.single((*pos, *p["shape"])) == c
                     for pos, c in zip(p["ring"], p["colors"], strict=True))
        if p["kind"] == "cycle":
            colors = next(a["result"]["result"] for a in p["attempts"] if a["status"] == "fitted")
            ok = all(after.single((*pos, *p["shape"])) == c for pos, c in zip(p["ring"], colors, strict=True))
        checks.append(dict(status="supported" if ok else "refuted", correct=len(writes & actual)))
    for part, check in zip(prediction["parts"], checks, strict=True):
        if "members" in part:
            check["members"] = composite.member_results(part, after, actual, check["status"])
    status = "abstained" if same else "boundary"
    score = None
    if same and prediction["status"] == "forecast":
        score = dict(predicted=len(expected), correct=len(expected & actual), extra=len(expected - actual),
                     missed=len(actual - expected))
        ok = actual == expected and all(r["status"] == "supported" for r in checks)
        status = "supported" if ok else "refuted"
    result = dict(event=event["event_id"], status=status, changed=len(actual) if same else None, score=score, parts=checks)
    if prediction["version"] >= 2:
        phase = prediction["phase"]
        result["phase"] = (None if not phase else "boundary" if not same else "supported"
                           if phase["phases"] == clocks.phase_changes(prior, response) else "refuted")
    return result


class OperatorAudit:
    def __init__(self):
        self.history = []
        self.domain_excluded = ()
        self.monitor = OperatorMonitorAudit()
        self.guides = []
        self.precedent = None
        from scripts.v21_timing_effects import TimingAudit
        self.timing = TimingAudit()
        self.last_reset = None
        self.groups = None
        self.commands = {}

    def reset(self, prior, response, event=None):
        self.last_reset = event
        # Mirrors the public failure/level boundary in OnlineSession.
        # A voluntary same-level retry breaks the image trace but does not
        # release pending primitives. Retain committed advancement guides.
        self.history.clear()
        self.domain_excluded = ()
        self.monitor.rows.clear()
        self.precedent = None
        if prior is None or prior["state"] == "GAME_OVER" or prior["levels_completed"] != response["levels_completed"]:
            self.monitor.deadlines.clear()

    def verify(self, session, decision, check, event, prior, response, *, groups=None):
        key = "response_operator"
        version = session.get(key+"_version")
        if key+"_version" in session:
            require(type(version) is int and 1 <= version <= 50, "Invalid response operator version")
        required = version is not None and "query_batch" in decision and not decision["query_batch"]["transfer"]
        timing = self.timing.inputs(session, decision, check, required, version)
        # Secondary readers (native reports and recorded domain audits)
        # do not have the main verifier's group table. Rebuild it from
        # the complete sequence, including the non-forecasting commands.
        if groups is None and session.get("timing_effect_version"):
            from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
            if self.groups is None:
                self.groups = confirmation_groups(session)
            ref = event["event_id"]
            require(ref not in self.commands, "A timing intervention was read twice")
            record_confirmation_group(self.groups, event, decision, check, self.commands.__getitem__)
            self.commands[ref] = (dict(action=dict(event["action"])),)
            groups = self.groups
        require((key in decision) == required and (key in check) == required, "Missing or unbound response operator")
        if version is None or self.history and self.history[-1][0] != event["before_ref"]:
            self.history.clear()
            self.domain_excluded = ()
            self.precedent = None
        if version is None:
            self.monitor.verify(session, decision, check, event, prior, response, required)
            return
        a = event["action"]
        command = (a["id"], a.get("x", -1), a.get("y", -1))
        current = self.history[-1][3] if self.history else Screen(prior["frame"][-1])
        current.available_actions = prior.get("available_actions")
        if session.get("timing_probe_version"):
            from scripts.v21_timing_probes import context
            current.context = context(prior)
        if not self.history and self.precedent and self.precedent["advance"] != event["before_ref"]:
            self.precedent = None
        current.precedent = self.precedent
        if required:
            hypothesis = forecast(self.history, event["before_ref"], current, command, version=version,
                                  domain_excluded=self.domain_excluded, timing=timing)
            if timing is not None:
                self.timing.verify(self.history, current, timing, command, decision, check, event, prior, response,
                                   groups, origins=session.get("timing_origin_version") == 1)
            require(encoded(hypothesis) == encoded(decision[key]), "Changed response operator or historical reads")
            require(encoded(settle(hypothesis, event, prior, response)) == encoded(check[key]),
                    "Wrong response effect, boundary or support")
        original = None
        trial = ((decision.get("task_arbitration") or {}).get("comparison") or {}).get("operator_experiment")
        if trial is not None:
            require(required and version >= 10, "Operator experiment outside the active version")
            old = trial["without"]["action"]
            original = forecast(self.history, event["before_ref"], current,
                                (old["id"], old.get("x", -1), old.get("y", -1)), version=version,
                                domain_excluded=self.domain_excluded)
        self.monitor.verify(session, decision, check, event, prior, response, required, original,
                            trace=(self.history, current), domain_excluded=self.domain_excluded, groups=groups)
        if version >= 25 and not session.get("frozen"):
            outcome = (check.get("public_relation_feedback") or {}).get("public_outcome") or {}
            if outcome.get("result") == "advancement" and (source := guide_template(event, prior, response, decision)):
                require(outcome["event"] == event["event_id"] and outcome["before"] == event["before_ref"]
                        and outcome["level"] == prior["levels_completed"] and source not in self.guides,
                        "Changed or duplicated advancing guide")
                self.guides.append(source)
        if continuous_history(event, prior, response):
            after = Screen(response["frame"][-1])
            if version >= 2 and len(response["frame"]) > 1:
                archive = [] if session.get("timing_effect_version") else None
                after.phases = clocks.phase_changes(prior, response, archive=archive)
                after.timing = archive
                if version >= 4:
                    after.pulse = pulse_bounds(prior, response)
                if version >= 24 and command[0] in range(1, 6):
                    after.sweep = measure_sweep(current, response["frame"], after)
                    if (version >= 30 and len(response["frame"]) >= 4 and
                            any(r[1][0] == command[0] and r[3].sweep and
                                (not after.sweep or r[3].sweep[0] != after.sweep[0]) for r in self.history)):
                        after.branch_frames = response["frame"]
            if session.get("timing_effect_version"):
                current.origin = event["before_ref"]
                if session.get("timing_origin_version"):
                    from scripts.v21_timing_effects import reset_condition
                    current.initial = reset_condition(self.last_reset, event, prior)
            self.history.append((event["event_id"], command, current, after))
            # Independently use confirmed sequence numbers, never the solver's selected sources.
            if (command[0] == 6 and "withdraw_click_sequence" in session
                    and session["withdraw_click_sequence"] == event["sequence"]):
                self.domain_excluded = (event["event_id"],)
        else:
            self.history.clear()
            self.domain_excluded = ()
            self.precedent = advancing_repaint(event, prior, response, decision.get(key)) if version >= 44 else None
