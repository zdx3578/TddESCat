"""Independent finite interpreter and causal ledger for learned phase writes.

No Julia masks, grouped columns, final observation or future closure is used
to choose targets. Confirmation identities are read only after settlement.
"""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import heapq

from tests.bench.v14_computation_process import digest as wire_hash
from scripts.v14_public_prefix import continuous_history, receipt_boundary
from scripts import v21_effect_motion as motion
from scripts import v21_effect_release as temporal
from scripts import v21_effect_transport as transport
from scripts.v21_effect_tasks import canonical, grade, phase, points, project, readings, require


def digest(value):
    return sha256(canonical(value)).hexdigest()


def catalog():
    fields = [dict(p=dict(kind="neighbor", port=i), cost=1, inputs=[]) for i in range(1, 5)]
    alternatives = []
    for key in range(3):
        alternatives.append(dict(key=key, steps=[dict(producer=p, version=1)
                                                 for p in ("before_filter", f"project_{key}")]))
        for operation, axes in (("add", [0]), ("min", [1, 2]), ("max", [1, 2])):
            for axis in axes:
                if axis and key == axis:
                    continue
                alg = dict(leaf="project" if axis else "unit", summary="number",
                           merge=operation, view="result", output="number")
                reader = dict(kind="fold", key=key, axis=axis, algebra=alg,
                              projection="gap" if axis else "quantity")
                fields.append(dict(p=reader, cost=1, inputs=[[f"index-{key}", 1]]))
    return dict(version=1, ports=fields, alternatives=alternatives)


CATALOG = catalog()
PORTS = CATALOG["ports"]
CATALOG_ID = digest(CATALOG)


def columns(frame, old, readers):
    # All eligible sites, not just those for which Julia reported a write.
    sites = [(x, y) for x, y in points(frame) if frame[y][x] == old]
    result = []
    for r in readers:
        if r["kind"] == "neighbor":
            result.append([readings(frame, *s)[r["port"] - 1] for s in sites])
            continue
        key, axis = r["key"], r["axis"]
        groups = defaultdict(list)
        keys = [s[key - 1] if key else None for s in sites]
        for k, site in zip(keys, sites, strict=True):
            groups[k].append(site[axis - 1] if axis else 1)
        fold = {"add": sum, "min": min, "max": max}[r["algebra"]["merge"]]
        bounds = {k: fold(v) for k, v in groups.items()}
        result.append([abs(bounds[k] - site[axis - 1]) if axis else bounds[k]
                       for k, site in zip(keys, sites, strict=True)])
    return sites, (zip(*result, strict=True) if result else (() for _ in sites))


@lru_cache(maxsize=8192)
def least_cover(cuts):
    # Independent uniform-cost search in increasing total paid inputs.
    pending, seen = [(0, 0, ())], {()}
    while pending:
        _, _, choice = heapq.heappop(pending)
        left = next((c for c in cuts if set(choice).isdisjoint(c)), None)
        if left is None:
            return list(choice)
        for candidate in left:
            new = tuple(sorted((*choice, candidate)))
            if new in seen:
                continue
            shared = {p for i in new for p, _ in PORTS[i - 1]["inputs"]}
            heapq.heappush(pending, (len(new) + len(shared), len(new), new))
            seen.add(new)
    raise ValueError("Unsatisfiable separation")


def examples(rows, index, old):
    data = {}
    total = 0
    for i, (_, _, frame, frames) in enumerate(rows, 1):
        sites, values = columns(frame, old, [p["p"] for p in PORTS])
        actual = frames[-1 if index is None else index]
        for (x, y), v in zip(sites, values, strict=True):
            data.setdefault(v, ((i, x, y), defaultdict(set)))[1][actual[y][x]].add(i)
        total += len(sites)
    return total, data


def validate_route(route, total, data):
    answer = route["value"]
    indexed = {first: (v, set(sources) == {answer}) for v, (first, sources) in data.items()}
    require(total == route["locations"] and len(data) == route["distinct"] and
            sum(len(s) > 1 and answer in s for _, s in data.values()) == route["ambiguous"],
            "Dropped an observation or counterexample")
    cuts = []
    for w in route["conflict"]:
        # The learned search consumes the ordered prefix of these witnesses.
        # Any separating pair would prove a conflict, but substituting a later
        # one would silently alter the search observations used for learning.
        first = {}
        for site, (vector, truth) in indexed.items():
            earlier, prior = first.setdefault(project(vector, w["selected"]), (site, truth))
            if truth != prior:
                require((earlier, site) == (tuple(w["left"]), tuple(w["right"])), "Changed first phase conflict")
                break
        else:
            raise ValueError("Spurious phase conflict")
        a, b = (indexed[tuple(w[k])] for k in ("left", "right"))
        diff = tuple(i for i, (x, y) in enumerate(zip(a[0], b[0], strict=True), 1) if x != y)
        require(a[1] != b[1] and list(diff) == w["cut"] and set(diff).isdisjoint(w["selected"])
                and least_cover(tuple(cuts)) == w["selected"]
                and w["deletion"] == [dict(omitted=1, assignment=[a[1], b[1]])],
                "Unfounded distinction in a phase program")
        cuts.append(diff)
    selected = least_cover(tuple(cuts))
    require(selected == route["selected"], "Nonminimal shared read set")
    groups = defaultdict(set)
    negatives = set()
    for v, (_, s) in data.items():
        key = project(v, selected)
        if set(s) == {answer}:
            groups[key].update(s[answer])
        else:
            negatives.add(key)
    require(negatives.isdisjoint(groups), "Selected inputs fail an earlier negative example")
    guards = [dict(g=list(key), origins=sorted(s)) for key, s in sorted(groups.items()) if len(s) >= 2]
    if guards:
        require([w["removed"] for w in route["deletions"]] == selected, "Missing ablation")
        for w in route["deletions"]:
            a, b = (indexed[tuple(w[k])] for k in ("left", "right"))
            kept = [i for i in selected if i != w["removed"]]
            require(a[1] != b[1] and project(a[0], kept) == project(b[0], kept), "Redundant carrier")
    return guards


def check_image(image, rows, command, binding, route, guards):
    sources = [pair for _, pair, _, _ in rows]
    p = dict(version=1, phase=route["phase"], old=route["old"], value=route["value"], guards=guards,
             output="phase_position_color", coverage="explicit")
    if route.get("transport", {}).get("status") == "candidate" and "selection" in route["transport"]:
        feature = motion.reader(route["transport"])
        extended = "code" in feature
        p.update(paths=[CATALOG["alternatives"][0]],
                 split="destination_guard" if extended else "component_flow",
                 transport_version=5 if extended else 4, readers=[feature])
        lowering = "guarded_flow_1" if extended else "component_flow_1"
    elif route.get("transport", {}).get("status") == "candidate":
        proof = route["transport"]
        costs, = proof["costs"]
        direction, = proof["good"]
        orientation = "pull" if "arrival" in proof or costs["pull"] <= costs["scatter"] else "scatter"
        p.update(paths=[CATALOG["alternatives"][0]], split="shifted_fibre", transport_version=1,
                 readers=[dict(kind="transport", direction=direction, orientation=orientation)])
        if "refinement" in proof:
            p["readers"][0]["context"] = proof["refinement"]["readers"]
            p["transport_version"] = 2
        lowering = "transport_1"
        if "arrival" in proof:
            p["readers"][0].update(source=p["old"], member=False)
            p.update(split="fibre_difference", transport_version=3)
            lowering = "fibre_difference_1"
    else:
        readers = [PORTS[i - 1]["p"] for i in route["selected"]]
        keys = {r["key"] for r in readers if r["kind"] == "fold"}
        paths = [a for a in CATALOG["alternatives"] if a["key"] in keys]
        p.update(readers=readers, paths=paths, split="half")
        lowering = "group_scatter_1"
    full = dict(question=digest(dict(binding=binding, sources=sources)), catalog=CATALOG_ID,
                program=p, route=route, methods=[], applications=[],
                sources=sorted({ref for pair in sources for ref in pair.values()}))
    path_id = wire_hash(full)
    del full["program"]
    core = dict(binding=binding, program=p, interface="before_to_phase_writes", lowering=lowering)
    expected = dict(**core, sources=sources, path=dict(definition=path_id, **full),
                    definition=digest(dict(**core, path=path_id)))
    require(canonical(image) == canonical(expected) and binding["command"] == list(command),
            "Changed program or training path")


def emitted_rows(frame, phase_index, entries):
    options = defaultdict(lambda: defaultdict(set))
    for p in entries:
        if p.get("release", {}).get("fit", {}).get("status") == "blocked":
            continue
        for x, y, value, source in temporal.alternatives(p):
            options[x, y][value].add(source)
        for x, y, proof in p["cells"]:
            options[x, y][p["value"]].add(f"{p['definition']}/{proof}")
    conflicts, writes, proofs = [], [], []
    for (x, y), values in sorted(options.items()):
        if len(values) != 1:
            alternatives = [dict(value=v, proof=sorted(refs)) for v, refs in sorted(values.items())]
            conflicts.append(dict(point=[x, y], options=alternatives))
            continue
        value, refs = next(iter(values.items()))
        writes.append([x, y, frame[y][x], value])
        if not proofs or proofs[-1]["proof"] != sorted(refs):
            proofs.append(dict(first=[x, y], proof=sorted(refs)))
    return dict(phase=phase(phase_index), closed=True, full=len(writes) == len(frame) * len(frame[0]),
                writes=writes, holds=[], conflicts=conflicts, proofs=proofs)


def interpret(images, admitted, command, previous, history=None, *, admitted_only=False):
    event, prior = previous
    frame = prior["frame"][-1]
    pixels = bytes(frame[y][x] for x, y in points(frame))
    scope = dict(before=event["event_id"], cutoff=event["sequence"], source=event["response_blob"],
                 command=list(command), extent=[len(frame), len(frame[0])], frame=sha256(pixels).hexdigest(),
                 purpose="public_phase", version=1)
    parts, by_phase = [], defaultdict(list)
    # The reference still reads raw public pixels, once per distinct read program.
    observed = {}
    for definition, image in sorted(images.items()):
        p = image["program"]
        boundary = {}
        if p.get("transport_version") in (4, 5):
            sites, cells, projected, updates = motion.evaluate(frame, p, boundary)
        elif "transport_version" in p:
            r, = p["readers"]
            k = r["orientation"]
            seen = (transport.departure(frame, p["old"], r["direction"]) if p["transport_version"] == 3
                    else transport.predict(frame, p["old"], p["value"], r["direction"]))
            sites = transport.colour(frame, p["old"] if k == "pull" else p["value"])
            index, updates = 1, 0
            if "context" in r:
                counts = transport.frontier(frame, p["old"], p["value"], r["direction"], k == "pull")
                values = [transport.observe(field, counts) for field in r["context"]]
                index = next((i for i, g in enumerate(p["guards"], 1) if g["g"] == [values]), None)
                counted = {field["colour"] for field in r["context"] if field["kind"] == "count"}
                updates = sum(counts[c] if c in counted else int(counts[c] > 0)
                              for c in {field["colour"] for field in r["context"]})
            cells = [[x, y, index] for x, y in sorted(seen)] if index else []
            projected = transport.work(frame, p["old"], p["value"], r["direction"])[k]
        else:
            key = p["old"], canonical(p["readers"])
            if key not in observed:
                sites, vectors = columns(frame, p["old"], p["readers"])
                observed[key] = sites, tuple(vectors)
            sites, vectors = observed[key]
            guards = {tuple(g["g"]): i for i, g in enumerate(p["guards"], 1)}
            cells = [[x, y, guards[v]] for (x, y), v in zip(sites, vectors, strict=True) if v in guards]
            projected = len(sites) * len(p["readers"])
            updates = len(sites) * sum(r["kind"] == "fold" for r in p["readers"])
        result = dict(definition=definition, admission=admitted.get(definition, {}).get("id"),
                      phase=p["phase"], old=p["old"], value=p["value"], cells=cells, filtered=len(sites),
                      projected=projected, updates=updates)
        if boundary:
            result["boundary"] = boundary
        if history is not None and cells and temporal.applies(p):
            result["release"] = history.expect(image, cells)
        parts.append(result)
        by_phase[p["phase"]["index"]].append(result)
    relations = [emitted_rows(frame, i, [p for p in by_phase[i] if p["admission"] or not admitted_only])
                 for i in sorted(by_phase)]
    base = dict(scope=scope, end_count=None, relations=relations, trace=dict(parts=parts))
    return dict(**base, seal=digest(base))


def verify_service(decision, prediction, contract, check):
    probe = contract["effect_probe"]
    reading = check["effect_invention"]
    candidate = next(c for c in decision["effect_invention"]["menu"]["calls"] if c["proposed"]
                     and c["command"] == probe["command"])
    require(candidate.get("repairs") == probe.get("repairs")
            and candidate["response"]["seal"] == probe["seal"] == reading["seal"]
            and contract["source"] == "effect_discrimination" and not contract["queries"]
            and contract["reason"] == "test_generated_phase_relation"
            and set(probe["reads"]) <= set(prediction["event_reads"])
            and prediction["predicted_values"]["question-" + contract["question"]] == contract,
            "Unbound generated relation service")
    closed = {p["definition"] for p in reading["parts"] if p["status"] in ("supported", "refuted")}
    return (("resolved", "phase_relation_observed") if set(probe["definitions"]) <= closed else
            ("pending", "phase_relation_unreadable"))


def trial_domain(observation):
    frame = observation["frame"][-1]
    return observation.get("game_id"), observation.get("levels_completed"), tuple(map(len, frame))


class InventionAudit:
    def __init__(self, *, compare_reads=False):
        self.compare_reads = compare_reads
        self.read_health = None
        if compare_reads:
            from scripts.v22_read_health import ReadHealth
            self.read_health = ReadHealth()
        self.counts = Counter()
        # Only a count survives breaks. Never carry values or bindings
        # from older interrupted runs into the current contiguous suffix.
        self.domain_trials = Counter()
        self.generated = {}
        self.reader = None
        self.reset()

    def reset(self, *, anchor=None, group=None):
        if self.read_health is not None:
            self.read_health.reset()
        self.history = []
        # A boundary ends the old learning suffix. Its returned frame is
        # still the predecessor of the next action. Preserve that one
        # receipt's confirmation origin, never any earlier teaching rows.
        self.groups = {anchor: group} if anchor is not None and group is not None else {}
        self.live = {}
        self.admitted = {}

    def release_history(self, previous):
        older = self.domain_trials[trial_domain(previous[1])] > len(self.history)
        return temporal.History(self.history, previous, interrupted=older)

    def prepare(self, decision, command, previous, frozen, arbitration=None, *, release=False, admitted_only=False,
                repair_probes=False, lineage=None):
        menu = decision["menu"]
        version = menu.get("repair_version", 0)
        require(type(version) is int and version == int(repair_probes) and
                (not repair_probes or admitted_only and not frozen), "Changed phase repair protocol")
        legal = sorted(set(previous[1]["available_actions"]) & set(range(1, 7)))
        commands = list(map(tuple, menu["commands"]))
        require(menu["legal"] == legal and commands == sorted(set(commands)) and
                all(len(k) == 3 and k[0] in legal and
                    ((k[0] == 6 and 0 <= k[1] < 64 and 0 <= k[2] < 64) or k[0] != 6 and k[1:] == (-1, -1))
                    for k in commands), "Invalid prospective menu")
        allowed = set(commands) | {(k, -1, -1) for k in legal if k != 6}
        relevant, excluded = defaultdict(dict), []
        frame = previous[1]["frame"][-1]
        for definition, image in sorted(self.live.items()):
            b = image["binding"]
            key = tuple(b["command"])
            if key[0] not in legal:
                reason = "unavailable"
            elif key not in allowed:
                reason = "unbound_menu_position"
            elif b["extent"] != [len(frame), len(frame[0])]:
                reason = "extent"
            else:
                relevant[key][definition] = image
                continue
            excluded.append(dict(definition=definition, reason=reason))
        calls, offers, selected = [], [], None
        experiment = menu.get("experiment", True)
        require(type(experiment) is bool, "Bad experiment authorization")
        if not frozen:
            history = None
            if release and any(temporal.applies(im["program"]) for group in relevant.values() for im in group.values()):
                history = self.release_history(previous)
            for key, images in sorted(relevant.items()):
                response = interpret(images, self.admitted, key, previous, history, admitted_only=admitted_only)
                defs = [p["definition"] for p in response["trace"]["parts"] if p["admission"] and p["cells"]]
                eligible = bool(experiment and key in commands and all(not r["conflicts"] for r in response["relations"])
                                and not any(temporal.unresolved(p) for p in response["trace"]["parts"]
                                            if p["admission"] or not admitted_only))
                trial = {}
                if repair_probes and eligible and not defs and lineage is not None:
                    repairs = lineage.repair_witnesses(response["trace"]["parts"])
                    if repairs:
                        trial["repairs"] = repairs
                        defs = sorted({r["definition"] for r in repairs})
                proposed = bool(eligible and defs)
                calls.append(dict(command=list(key), response=response, proposed=proposed, **trial))
                if proposed:
                    refs = {s for d in defs for s in images[d]["path"]["sources"]}
                    if not trial:
                        refs |= {self.admitted[d][s] for d in defs for s in ("before", "event")}
                    refs.update(source for part in response["trace"]["parts"] if "release" in part
                                if part["admission"] or not admitted_only
                                for source in part["release"]["sources"])
                    offers.append(dict(before=previous[0]["event_id"], command=list(key), seal=response["seal"],
                                       definitions=defs, reads=sorted(refs), **trial))
                if key == command:
                    selected = response
        require(canonical(calls) == canonical(menu["calls"]) and menu["excluded"] == excluded,
                "Omitted or altered generated relation")
        # Actual read prices apply to the whole pre-action menu. A
        # scored physical command is a subset, never an additional charge.
        for call in calls:
            for part in call["response"]["trace"]["parts"]:
                if "release" in part:
                    read = part["release"]
                    for zone in (("menu", "sent") if tuple(call["command"]) == command else ("menu",)):
                        prefix = "release_" + zone + "_"
                        self.counts[prefix + "calls"] += 1
                        self.counts[prefix + "links"] += len(read["sources"]) - 1
                        self.counts[prefix + "inspected"] += read["inspected"]
                        self.counts[prefix + "queries"] += len(read["reads"])
                        self.counts[prefix + "absent"] += sum(not d for d, _ in read["reads"])
                        self.counts[prefix + "contested"] += sum(1 for _ in temporal.alternatives(part))
                        self.counts[prefix + "fit_" + read["fit"]["status"]] += 1
                if "boundary" not in part:
                    continue
                for zone in (("menu", "sent") if tuple(call["command"]) == command else ("menu",)):
                    prefix = "destination_" + zone + "_"
                    self.counts[prefix + "parts"] += 1
                    self.counts[prefix + "emitted"] += int(bool(part["cells"]))
                    self.counts[prefix + "admitted"] += int(bool(part["cells"] and part["admission"]))
                    for metric, amount in part["boundary"].items():
                        self.counts[prefix + metric] += amount
        self.counts["proposed"] += len(offers)
        participation = "same_command" if selected else "no_method"
        if arbitration is not None:
            actual = [c for c in arbitration["candidates"] if "effect_probe" in c]
            require(all(c["control"] is False and c["reason"] == "test_generated_phase_relation" for c in actual)
                    and sorted((c["effect_probe"] for c in actual), key=digest) == sorted(offers, key=digest),
                    "Phase proposals did not enter arbitration")
            if any(c["question"] in arbitration["served"] for c in actual):
                participation = ("primary_experiment" if "effect_probe" in arbitration["choice"] else "shared_experiment")
        require(decision["command"] == list(command) and decision["participation"] == participation,
                "Wrong dispatch attribution")
        self.counts[participation] += 1
        return selected

    def judge(self, selected, event, frame, frames, boundary):
        if not selected:
            return dict(parts=[], seal=None, judgment=None)
        graded, changes = grade(frame, selected["relations"], frames, boundary, None, False)
        graded.update(seal=selected["seal"], event=event["event_id"])
        parts = []
        for part in selected["trace"]["parts"]:
            index = part["phase"]["index"]
            i = len(frames) - 1 if index is None else index
            wrong = []
            if boundary != "continuous" or i < len(frames) and changes[i] is None:
                status = "unreadable"
            elif i >= len(frames):
                status = "refuted"
            elif not part["cells"]:
                status = "no_targets"
            else:
                wrong = [[x, y] for x, y, _ in part["cells"] if frames[i][y][x] != part["value"]]
                status = "refuted" if wrong else "unresolved" if temporal.unresolved(part) else "supported"
            parts.append(dict(definition=part["definition"], status=status, wrong=wrong))
        for v in graded["verdicts"]:
            if v["score"] is None:
                continue
            self.counts["predicted"] += v["score"]["predicted"]
            self.counts["correct"] += v["score"]["correct"]
            for k in ("extra", "wrong"):
                self.counts[k] += len(v["score"][k])
        return dict(parts=parts, seal=selected["seal"], judgment=graded)

    def graduate(self, event, parts, frame=None, frames=None, *, branches=False):
        decisions = []
        for result in parts:
            definition = result["definition"]
            image = self.live[definition]
            outcome = result["status"]
            decision = dict(definition=definition)
            if outcome == "no_targets" and image["program"].get("transport_version") in (2, 4, 5):
                p = image["program"]
                i = p["phase"]["index"]
                after = frames[-1 if i is None else i]
                new = any(frame[y][x] == p["old"] and after[y][x] == p["value"] for x, y in points(frame))
                outcome = "new_obligation" if new else "awaiting_recurrence"
            elif branches and outcome == "no_targets" and definition not in self.admitted:
                outcome = "awaiting_recurrence"
            if outcome in ("refuted", "new_obligation") or (outcome == "no_targets" and definition not in self.admitted):
                del self.live[definition]
                self.admitted.pop(definition, None)
            if outcome == "supported":
                target = event["event_id"]
                before = event["before_ref"]
                group = self.groups[target]
                origins = {self.groups[r["event"]] for r in image["sources"]}
                separate = group is not None and None not in origins and group not in origins
                if definition in self.admitted:
                    outcome = "used"
                elif separate and len(origins) >= 2 and before not in image["path"]["sources"]:
                    proof = dict(definition=definition, event=target, before=before, group=group,
                                 source_groups=sorted(origins))
                    outcome = "admitted"
                    decision["admission"] = self.admitted[definition] = dict(**proof, id=digest(proof))
                elif separate and len(origins) < 2:
                    outcome = "additional_training"
                    del self.live[definition]
                else:
                    outcome = "not_independent"
            self.counts[outcome] += 1
            if "transport_version" in image["program"]:
                self.counts["transport_" + outcome] += 1
                if image["program"]["transport_version"] == 2:
                    self.counts["transport_guard_" + outcome] += 1
                if image["program"]["transport_version"] == 3:
                    self.counts["departure_" + outcome] += 1
                if image["program"]["transport_version"] == 4:
                    self.counts["motion_" + outcome] += 1
                if image["program"]["transport_version"] == 5:
                    self.counts["boundary_" + outcome] += 1
            elif image["program"]["paths"]:
                self.counts["recursive_" + outcome] += 1
            decisions.append(dict(**decision, status=outcome))
        return decisions

    def validate_generation(self, generation, command, *, read_version=0, transport_version=0, audience=None):
        branches = audience is not None
        rows = [t for t in self.history if t[0] == command]
        require(generation["missing"] == [], "Missing production grammar")
        require(("read_generation" in generation) == bool(read_version and len(rows) >= 2),
                "Missing or unexpected read generator")
        routes = []
        accepted = {i["definition"]: i for i in generation["accepted"]}
        require(len(accepted) == len(generation["accepted"]), "Duplicate program version")
        if branches and len(rows) >= 2:
            expected = []
            for item in generation["accepted"]:
                method = item["program"]
                program = digest(dict(method, guards=[g["g"] for g in method["guards"]]))
                expected.append(dict(program=program, definition=item["definition"]))
            require(generation.get("instances") == expected, "Changed executable or binding")
        else:
            require("instances" not in generation, "Unregistered phase instances")
        if len(rows) < 2:
            require(not accepted and not generation["paths"], "No grounded training yet")
            return
        frame = rows[-1][2]
        binding = dict(command=list(command), extent=[len(frame), len(frame[0])], purpose="public_phase")
        lengths = {len(t[-1]) for t in rows}
        fixed = len(lengths) == 1
        held = set()
        for d, i in list(self.live.items()):
            if i["binding"] != binding:
                continue
            p = i["program"]
            index = p["phase"]["index"]
            if fixed == (index is None):
                del self.live[d]
                self.admitted.pop(d, None)
            else:
                held.add((index, p["old"], p["value"]))
        covered = defaultdict(set)
        for part in audience or ():
            if (part["definition"] in self.live and
                    part.get("release", {}).get("fit", {}).get("status") != "blocked"):
                k = (part["phase"]["index"], part["old"], part["value"])
                covered[k].update((x, y) for x, y, _ in part["cells"])
        paths = iter(generation["paths"])
        for index in range(lengths.pop()) if fixed else [None]:
            frequency = Counter()
            for _, _, frame, frames in rows:
                final = frames[-1 if index is None else index]
                frequency.update({(frame[y][x], final[y][x]) for x, y in points(frame)
                                  if frame[y][x] != final[y][x]})
            by_old, by_value, attempted = {}, {}, set()
            for (old, value), count in sorted(frequency.items()):
                if count < 2:
                    continue
                uncovered = None
                if (index, old, value) in held:
                    if not branches:
                        continue
                    uncovered = {(x, y) for x, y in points(frame)
                                 if frame[y][x] == old and final[y][x] == value} - covered[index, old, value]
                    if not uncovered:
                        continue
                path = next(paths, None)
                require(path and (path["phase"], path["old"], path["value"]) == (phase(index), old, value),
                        "Missing repeated output path")
                image = accepted.pop(path.get("definition"), None)
                route = image["path"]["route"] if image else path
                require((route["phase"], route["old"], route["value"]) == (phase(index), old, value)
                        and route["status"] == path["status"], "Different synthesis task")
                require(("transport" in route) == bool(transport_version), "Missing or unexpected transport study")
                shifted = False
                if transport_version:
                    witness = transport.reconstruct(rows, index, old, value, by_value, transport_version)
                    require(canonical(witness) == canonical(route["transport"]), "Wrong transport reconstruction")
                    shifted = witness["status"] == "candidate"
                    self.counts["transport_trials"] += 1
                    base = witness.get("base", witness)
                    if "selection" in witness:
                        study = witness["selection"]
                        self.counts["motion_trials"] += 1
                        self.counts["motion_fit_" + study["status"]] += 1
                        for trial in study.get("trials", ()):
                            if "observations" in trial:
                                self.counts["boundary_trials"] += 1
                                self.counts["boundary_" + trial["status"]] += 1
                                self.counts["boundary_training_groups"] += trial["observations"]
                                self.counts["boundary_training_sites"] += trial["sites"]
                            else:
                                self.counts["motion_partitions"] += 1
                                self.counts["motion_groups"] += trial.get("groups", 0)
                    if "arrival" in base:
                        self.counts["departure_trials"] += 1
                        self.counts["departure_full_checks"] += sum(t["tested"] for t in base["samples"])
                        for sample in base["samples"]:
                            if sample["status"] not in ("stationary", "constrained"):
                                self.counts["departure_rejected_" + sample["status"]] += 1
                    if value not in attempted:
                        attempted.add(value)
                        self.counts["transport_fibres"] += 1
                        study = base.get("arrival", base)
                        self.counts["transport_divisors"] += sum(t["tested"] for t in study["samples"])
                if shifted:
                    require(set(route) == {"phase", "old", "value", "transport", "status"},
                            "Undeclared transported input")
                    if "selection" in witness:
                        guards = witness["selection"]["trials"][-1]["guards"]
                        category = "boundary" if "code" in witness["selection"]["trials"][-1] else "motion"
                        self.counts[category + "_versions"] += 1
                    elif "arrival" in witness:
                        guards = [dict(g=[False], origins=witness["origins"])]
                        self.counts["departure_versions"] += 1
                    elif "refinement" in witness:
                        guards = witness["refinement"]["guards"]
                        self.counts["transport_guard_versions"] += 1
                    else:
                        guards = [dict(g=[value], origins=witness["origins"])]
                else:
                    if old not in by_old:
                        by_old[old] = examples(rows, index, old)
                    guards = validate_route(route, *by_old[old])
                    if read_version:
                        routes.append(route)
                if not guards:
                    require(not image and path["status"] == "unconfirmed_guard", "Unsupported emitted guard")
                    continue
                groups = [guards]
                if branches and not shifted:
                    if uncovered is not None:
                        readers = [PORTS[k-1]["p"] for k in route["selected"]]
                        sites, vectors = columns(rows[-1][2], old, readers)
                        needed = {tuple(v) for xy, v in zip(sites, vectors, strict=True) if xy in uncovered}
                        guards = [g for g in guards if tuple(g["g"]) in needed]
                        if not guards:
                            require(not image and path["status"] == "outside_residual",
                                    "Bound a guard outside the uncovered sites")
                            continue
                    groups = [[g] for g in guards]
                    require(isinstance(path.get("siblings"), list)
                            and len(path["siblings"]) == len(groups)-1, "Omitted sibling guards")
                else:
                    require("siblings" not in path, "Foreign phase bindings")
                require(image and path["status"] == "candidate", "Skipped answer")
                siblings = [image] + [accepted.pop(s, None) for s in path.get("siblings", ())]
                for item, signatures in zip(siblings, groups, strict=True):
                    require(item is not None, "Unregistered phase binding")
                    check_image(item, rows, command, binding, route, signatures)
                    definition = item["definition"]
                    require(definition not in self.generated, "Repeated training version")
                    self.generated[definition] = self.live[definition] = item
                    self.counts["versions"] += 1
                    if shifted:
                        self.counts["transport_versions"] += 1
                    else:
                        self.counts["recursive_versions"] += bool(item["program"]["paths"])
        require(next(paths, None) is None and not accepted, "Extra training or hidden rows")
        if read_version:
            self.reader.verify(generation["read_generation"], [r[1] for r in rows], self.groups, routes)

    def verify(self, session, decision, check, event, previous, response, *, confirmed_groups=None, lineage=None):
        key = "effect_invention"
        version = session.get(key + "_version", 0)
        branches = session.get("phase_branch_version", 0)
        require(type(branches) is int and branches in (0, 1, 2) and (not branches or version == 1)
                and (branches != 2 or not session["frozen"] and session.get("effect_transport_version") == 6)
                and type(decision.get("phase_branch_version", 0)) is int
                and decision.get("phase_branch_version", 0) == branches, "Changed phase branch version")
        transport_version = session.get("effect_transport_version", 0)
        require(type(transport_version) is int and transport_version in (0, 1, 2, 3, 4, 5, 6)
                and (not transport_version or version and session["frozen"] is False
                     and session.get("confirmation_source_version") == 2)
                and type(decision.get("effect_transport_version", 0)) is int
                and decision.get("effect_transport_version", 0) == transport_version,
                "Changed transport protocol")
        read_version = session.get("read_generation_version", 0)
        require(type(read_version) is int and read_version in (0, 1)
                and (not read_version or version and session["frozen"] is False
                     and session.get("confirmation_source_version") == 2)
                and type(decision.get("read_generation_version", 0)) is int
                and decision.get("read_generation_version", 0) == read_version,
                "Changed read generator protocol")
        factor = session.get("read_factor_version", 0)
        require(type(factor) is int and 0 <= factor <= read_version
                and type(decision.get("read_factor_version", 0)) is int
                and decision.get("read_factor_version", 0) == factor, "Wrong read factor protocol")
        opportunity = session.get("read_opportunity_version", 0)
        require(type(opportunity) is int and 0 <= opportunity <= factor
                and type(decision.get("read_opportunity_version", 0)) is int
                and decision.get("read_opportunity_version", 0) == opportunity, "Wrong read opportunity protocol")
        if read_version and self.reader is None:
            from scripts.v21_read_generation import ReadGenerationAudit
            self.reader = ReadGenerationAudit(compare_uses=self.compare_reads, factorized=bool(factor),
                                              opportunity=bool(opportunity))
        if self.reader is not None:
            require(self.reader.factorized == bool(factor), "Changed read computation protocol")
            require(self.reader.opportunity == bool(opportunity), "Changed read opportunity protocol")
        require((self.reader is not None) == bool(read_version), "Replaced generation ledger")
        require(type(version) is int and version in (0, 1) and (key in decision) == (key in check) == bool(version),
                "Wrong phase invention protocol")
        if not version:
            return
        a, prior, frozen = event["action"], previous[1], session["frozen"]
        command = (a["id"], a.get("x", -1), a.get("y", -1))
        selected = self.prepare(decision[key], command, previous, frozen, decision.get("task_arbitration"),
                                release=transport_version == 6, admitted_only=bool(branches),
                                repair_probes=branches == 2, lineage=lineage)
        frame, frames = prior["frame"][-1], response["frame"]
        boundary = receipt_boundary(event, prior, response)
        observed = self.judge(selected, event, frame, frames, boundary)
        if branches and selected:
            # Reconstruct all trials too. Promotion can never erase an
            # error by moving a failing cell out of the published image.
            by_phase = defaultdict(list)
            for part in selected["trace"]["parts"]:
                by_phase[part["phase"]["index"]].append(part)
            union = [emitted_rows(frame, i, rows) for i, rows in by_phase.items()]
            graded, _ = grade(frame, union, frames, boundary, None, False)
            for verdict in graded["verdicts"]:
                if (score := verdict["score"]) is not None:
                    for field in ("correct", "predicted", "extra", "wrong"):
                        self.counts["all_trials_" + field] += (len(score[field]) if field in ("extra", "wrong")
                                                              else score[field])
        row = check[key]
        require(canonical({k: row[k] for k in observed}) == canonical(observed), "Wrong generated relation receipt")
        self.counts["actions"] += 1
        if command[0] != 7:
            aligned = boundary == "continuous"
            for actual in frames:
                aligned = aligned and list(map(len, actual)) == list(map(len, frame))
                if aligned:
                    self.counts["eligible"] += len(frame) * len(frame[0])
                    self.counts["changed"] += sum(frame[y][x] != actual[y][x] for x, y in points(frame))
                else:
                    self.counts["unaligned_phases"] += 1
        else:
            self.counts["isolated"] += 1
        generation = row["generation"]
        if frozen:
            require(generation is None, "Frozen run trained a phase program")
            return
        ref = event["event_id"]
        confirmation = check.get("repeat_confirmation") or {}
        group = confirmation.get("group")
        if session.get("confirmation_source_version") == 2:
            require(confirmation.get("origin", group) == group and
                    (confirmed_groups is None or ref in confirmed_groups and confirmed_groups[ref] == group),
                    "Phase generation used another confirmation origin")
        domain = trial_domain(prior)
        if trial_domain(response) == domain:
            self.domain_trials[domain] += 1
        if not continuous_history(event, prior, response):
            expected = [dict(definition=d, status="boundary") for d in sorted(self.live)]
            require(generation == dict(decisions=expected, paths=[], accepted=[], missing=[]),
                    "Carried a generated phase program beyond its boundary")
            if read_version and self.read_health is not None:
                self.read_health.accept(event, previous, None, boundary=True)
            self.reset(anchor=ref, group=group)
            return
        self.groups[ref] = group
        expected = self.graduate(event, observed["parts"], frame, frames, branches=branches)
        require(generation["decisions"] == expected, "Unpaid or overlapping admission")
        self.history.append((command, dict(before=event["before_ref"], event=event["event_id"]), frame, frames))
        audience = (selected["trace"]["parts"] if selected else []) if branches else None
        self.validate_generation(generation, command, read_version=read_version, transport_version=transport_version,
                                 audience=audience)
        if read_version and self.read_health is not None:
            sample = self.reader.last if "read_generation" in generation else None
            self.read_health.accept(event, previous, sample)

    def report(self):
        summary = dict(self.counts, outside=self.counts["changed"] - self.counts["correct"] - self.counts["wrong"])
        if self.reader is not None:
            summary["read_generation"] = self.reader.report()
        return summary
