"""Reconstruct both levels of search, authorizations and actual projected uses from the receipts."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v21_effect_invention import PORTS, columns, digest, require
from scripts.v21_effect_tasks import points, project, readings
from scripts.v21_generator_edits import compare, oracle, reconstruct, strict, unpack, verify_admission, verify_derivation
from scripts.v21_read_generation import question
from tests.bench.v14_construction_process import components

SEAL = "75523a338c3962ea3b66a4a959f98af5151c3d50e9a0eaffaa90c76f11ccff78"
MANIFEST = Path(__file__).with_name("v21_cross_family_sources.json")
STAGES = ("discover", "admit", "next-discover", "next-audit", "third-audit")
ARMS = ("old", "library", "expanded", "ordered", "learned", "masked", "restored")
LIMIT = 100000


def load(path):
    return json.loads(path.read_bytes())


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def shape(frame):
    return len(frame), len(frame[0])


def write_table(before, after):
    changed = defaultdict(set)
    for x, y in points(before):
        if before[y][x] != after[y][x]:
            changed[before[y][x]].add(after[y][x])
    for old, targets in sorted(changed.items()):
        sites, vectors = columns(before, old, [p["p"] for p in PORTS])
        table = list(zip(vectors, (after[y][x] for x, y in sites), strict=True))
        for value in sorted(targets):
            yield "writes", [old, value], PORTS, table


def region_table(frame):
    owner, groups, offsets = components(frame, False)
    # Independent ordering and incidence. Count each side of every
    # interface from its own component, not from a global edge table.
    rows = []
    edges = []
    for number, (color, pixels) in enumerate(groups):
        border = [owner.get((x + dx, y + dy)) for x, y in pixels for dx, dy in offsets
                  if owner.get((x + dx, y + dy)) != number]
        neighbours = set(border) - {None}
        sizes = [len(groups[j][1]) for j in neighbours]
        x, y = zip(*pixels, strict=True)
        outer = border.count(None)
        rows.append((color, len(pixels), max(x)-min(x)+1, max(y)-min(y)+1, outer, len(border)-outer,
                     len(neighbours), len({groups[j][0] for j in neighbours}), sum(sizes), max(sizes, default=0)))
        edges.append(neighbours)
    ordered = sorted(range(len(groups)), key=lambda i: min((y, x) for x, y in groups[i][1]))
    material = [(rows[i], len({groups[k][0] for j in edges[i] for k in edges[j]})) for i in ordered]
    ports = [dict(cost=1, inputs=[] if k < 4 else [["edges", 1]]) for k in range(10)]
    return "regions", [], ports, material


def time_table(history):
    frames = [frame for _, frame in history]
    if len(frames) < 2 or len(set(map(shape, frames))) != 1:
        return None
    rows = []
    for x, y in points(frames[0]):
        colors = tuple(f[y][x] for f in frames)
        values = colors + readings(frames[0], x, y) + readings(frames[-1], x, y)
        rows.append((values, next((j for j, v in enumerate(colors) if v != colors[0]), 0)))
    return "temporal", [len(frames)], [dict(cost=1, inputs=[]) for _ in rows[0][0]], rows


def reduce_task(kind, key, ports, table):
    partition = defaultdict(set)
    for vector, answer in table:
        partition[vector].add(answer)
    rows = [(v, (ys == {key[-1]} if kind == "writes" else tuple(sorted(ys)))) for v, ys in partition.items()]
    info = dict(kind=kind, key=key, interface=digest(dict(kind=kind, ports=ports)), count=len(table),
                distinct=len(partition), ambiguous=sum(len(ys) > 1 for ys in partition.values()))
    return rows, info


def bind(rows, selected):
    answers = {}
    for features, value in rows:
        if answers.setdefault(project(features, selected), value) != value:
            return None
    return answers


def run_search(rows, ports, rules):
    q = question(ports)
    work = 0
    counts = dict.fromkeys(("states", "calls", "created", "removed", "probes", "refused", "reads"), 0)
    history = []
    actual = []
    while work < LIMIT:
        bound = LIMIT - work
        out = reconstruct(q, rules, bound)
        history.append(out)
        actual.append(dict(q=dict(q, rows=q["rows"].copy()), limit=bound, trace=out))
        for k in counts:
            counts[k] += out[k]
        work += out["states"]
        if out["status"] == "work_limit":
            break
        selected = out["selected"]
        require(selected == oracle(q), "Nonoptimal read projection")
        first = {}
        for features, value in rows:
            other, answer = first.setdefault(project(features, selected), (features, value))
            if answer == value:
                continue
            cut = [i for i, (x, y) in enumerate(zip(other, features, strict=True), 1) if x != y]
            require(cut and not set(cut).intersection(selected), "Invalid counterexample")
            # The two-call independent relation check charges one empty
            # cover, a zero-step empty table, two deletion bindings, the
            # one-clause search and two bindings, separate from DFS states.
            work += 6 + len(cut)
            if work <= LIMIT:
                q["rows"].append(cut)
            break
        else:
            data = dict(status="solved", selected=selected, work=work, rounds=len(history), counters=counts)
            return data, history, actual
    return dict(status="work_limit", selected=[], work=LIMIT, rounds=len(history), counters=counts), history, None


def first_change(masked, learned):
    for k, (a, b) in enumerate(zip(masked, learned), 1):
        j = compare(a, b)["first"]
        if j is not None:
            return dict(round=k, j=j, original=a["forks"][j-1] if j <= len(a["forks"]) else None,
                        replacement=b["forks"][j-1] if j <= len(b["forks"]) else None)
    return None


def check_programs(programs, parent, prior, extended=False):
    require(set(programs) == set(ARMS), "Missing or additional study arms")
    rules = {label: unpack(program) for label, program in programs.items()}
    require(programs["old"] == programs["library"] and not rules["old"]
            and programs["learned"] == programs["restored"] == parent
            and programs["masked"] == prior, "Misapplied grant or mask")
    all_operators = list(range(1, 8))
    if extended:
        all_operators += list(range(-1, -8, -1))
    order = dict.fromkeys([s for s, _ in rules["learned"]] + all_operators)
    require(rules["expanded"] == [(s, ()) for s in all_operators]
            and rules["ordered"] == [(s, ()) for s in order], "Changed grammar")
    return rules


def audit_task(task, packet, programs, rules, order, library, stats):
    kind, key, ports, table = task
    rows, info = reduce_task(*task)
    require(info | dict(order=order) == {k: v for k, v in packet.items()
                                        if k not in {"attempts", "change", "evidence"}}, "Different public task")
    require(set(packet["attempts"]) == set(ARMS), "Missing study outcome")
    traces = {}
    results = {}
    projections = library.get(info["interface"], [])
    reusable = next((i for i, p in enumerate(projections, 1) if bind(rows, p) is not None), None)
    candidate = example = None
    for name in ARMS:
        arm = packet["attempts"][name]
        # Only the independent checker shares its identical reconstructions.
        code = tuple(rules[name])
        if code not in results:
            results[code] = run_search(rows, ports, rules[name])
        expected, traces[name], material = results[code]
        selected = expected["selected"]
        index = projections.index(selected)+1 if material and selected in projections else None
        fixed = dict(expected, program=programs[name]["definition"],
                     reusable=None if name == "old" else reusable, index=None if name == "old" else index)
        costs = {k: arm[k] for k in ("ns", "bytes", "gc_ns", "compilation_ns")}
        require(arm == fixed | costs and all(map(strict, costs.values())),
                f"Changed execution at {order} {name} {arm} vs {fixed}")
        stats[name].update(expected["counters"])
        stats[name].update(costs)
        stats[name].update(tasks=1, solved=int(material is not None), work=arm["work"],
                           reused=int(arm["index"] is not None), usable=int(arm["reusable"] is not None))
        if name == "learned" and material is not None:
            example = [dict(entry, parent=programs[name]["definition"], order=order) for entry in material]
            candidate = dict(kind=kind, key=key, selected=selected, table=bind(rows, selected),
                             interface=info["interface"])
            require(candidate["table"] is not None and all(bind(rows, [j for j in selected if j != i]) is None
                                                         for i in selected), "Unnecessary reading")
    change = first_change(traces["masked"], traces["learned"])
    require(change == packet["change"], "Inaccurate first differing expansion")
    stats["uses"].update(changed=int(change is not None), rows=len(table), distinct=len(rows),
                         ambiguous=info["ambiguous"])
    return candidate, example


def reapply_writes(programs, frame, after):
    if shape(frame) != shape(after):
        return None
    attempted = defaultdict(set)
    for p in programs:
        old, value = p["key"]
        sites, data = columns(frame, old, [PORTS[i-1]["p"] for i in p["selected"]])
        for site, v in zip(sites, data, strict=True):
            if p["table"].get(v, False):
                attempted[site].add(value)
    predictions = sorted((x, y, next(iter(v))) for (x, y), v in attempted.items() if len(v) == 1)
    return dict(offered=len(predictions), conflicts=len(attempted)-len(predictions), seal=digest(predictions),
                right=sum(after[y][x] == value for x, y, value in predictions),
                changes=sum(frame[y][x] != after[y][x] for x, y in points(frame)))


def reapply(p, task):
    table = task[-1]
    known = right = 0
    for vector, y in table:
        answers = p["table"].get(project(vector, p["selected"]), ())
        if len(answers) == 1:
            known += 1
            right += answers[0] == y
    return dict(key=p["key"], tests=len(table), known=known, right=right)


def check_source(base, entry, *, fixed_receipts=True):
    game = entry["game"]
    directory = base / game / game / "public"
    files = sorted((directory / "events").glob("*.json"))
    gamefile = directory / "arc-source.json"
    source = load(gamefile)
    pins = load(MANIFEST.parents[2] / "config/official-public25-sources.json")
    require(checksum(gamefile) == entry["source"] and source["game_id"] == game
            and source["game_source_sha256"] == pins["games"][game]["source_sha256"]
            and source["catalog_sha256"] == pins["catalog_sha256"]
            and source["metadata_sha256"] == pins["games"][game]["metadata_sha256"]
            and source["environment"] == "official_offline_http", "Different public game")
    require(len(files) == entry["receipts"] and (not fixed_receipts or len(files) == 11)
            and sha256("".join(map(checksum, files)).encode()).hexdigest() == entry["events"], "Altered responses")
    return directory, files


def audit_batch(base, batch, stage, state, examples, seen, stats, added):
    entry = batch["entry"]
    source = entry["source"]
    programs = batch["programs"]
    rules = check_programs(programs, state["program"], state["prior"], state.get("extended", False))
    require(batch["first_order"] == state["order"]+1 and source not in state["roots"], "Repeated or reordered root")
    state["roots"].add(source)
    policy = state.get("policy")
    if policy:
        from tests.bench.v21_fresh_family import classify_endpoint, incoming_stage
    directory, files = check_source(base, entry, fixed_receipts=not policy)
    ordinary = 0
    previous = before = prior = None
    history = []
    carriers = {}
    opportunities = iter(batch["opportunities"])
    for path in files:
        event = load(path)
        response = public_response(directory, event)
        require(event["before_ref"] == (previous[0]["event_id"] if previous else None)
                and response["game_id"] == entry["game"], "Broken public chain")
        check_command_binding(directory, event, entry["game"], previous=previous)
        action = event["action"]
        command = (action["id"], action.get("x", -1), action.get("y", -1))
        frame = response["frame"][-1]
        group = None
        if command[0]:
            check = load(directory / "checks" / (event["command_ref"] + ".json"))
            require(check["event_ref"] == event["event_id"] and check["action"] == action, "Unbound confirmation")
            group = (check.get("repeat_confirmation") or {}).get("group")
        current = dict(event=event["event_id"], group=group)
        for key in (current["event"], group, event["response_blob"]):
            if key:
                require(state["owners"].setdefault(key, source) == source, "Shared raw material across games")
        if not command[0]:
            require(policy or previous is None, "Unexpected reset")
            history.clear()
            carriers.clear()
            stats["uses"]["reset"] += 1
        else:
            record = next(opportunities)
            score = None
            queries = []
            sources = []
            consumed = []
            stats["uses"].update(opportunities=1)
            if 1 <= command[0] <= 6:
                ordinary += 1
            gate = "isolated" if command[0] == 7 else None
            boundary = None
            if policy:
                gate = incoming_stage(ordinary, command[0], history, policy["exclude"])
                boundary = classify_endpoint(event, response, ordinary, policy["old"], policy["owners"],
                                             source, policy["exclude"])
                stats["uses"]["endpoint_" + boundary["endpoint"]] += 1
            if gate is not None:
                status = gate
                carriers.clear()
                history.clear()
            elif stage < 3:
                sources = [prior, current] if policy else [current]
                score = reapply_writes(carriers.get((command, shape(before)), []), before, frame)
                if score is None:
                    status = "unaligned"
                else:
                    if policy and boundary["endpoint"] != "fresh":
                        status = "excluded_response"
                    else:
                        queries = list(write_table(before, frame))
                        status = "writes" if queries else "unchanged"
                    stats["uses"].update({k: v for k, v in score.items() if k != "seal"})
            elif stage < 5:
                sources = [prior]
                queries = [region_table(before)]
                status = "regions"
            else:
                sources = [s for s, _ in history]
                task = time_table(history)
                queries = [] if task is None else [task]
                status = "temporal" if queries else "insufficient_history"
            eligible = all(s["group"] is not None for s in sources)
            active = []
            stats["uses"][status] += 1
            for task, packet in zip(queries, record["packets"], strict=True):
                if stage > 2:
                    interface = digest(dict(kind=task[0], ports=task[2]))
                    for old in carriers.get((interface, shape(before)), []):
                        result = reapply(old, task)
                        consumed.append(result)
                        stats["uses"].update({k: v for k, v in result.items() if k != "key"})
                state["order"] += 1
                candidate, material = audit_task(task, packet, programs, rules, state["order"], state["library"], stats)
                evidence = []
                if candidate is not None:
                    active.append(candidate)
                    if eligible:
                        for actual in material:
                            key = (source, digest(actual["q"]))
                            if key not in seen:
                                seen.add(key)
                                packet_data = dict(actual, root=source)
                                identity = digest(packet_data)
                                examples.append(dict(packet_data, id=identity))
                                evidence.append(identity)
                        if stage == 1:
                            programs_for_type = added[candidate["interface"]]
                            if candidate["selected"] not in programs_for_type:
                                programs_for_type.append(candidate["selected"])
                require(packet["evidence"] == evidence, "Omitted or duplicated generation evidence")
            if (boundary["endpoint"] == "fresh" if policy else command[0] != 7):
                if stage < 3:
                    carriers[command, shape(before)] = active
                else:
                    for item in active:
                        carriers[item["interface"], shape(before)] = [item]
                history = [*history[-3:], (current, frame)]
            else:
                history.clear()
                carriers.clear()
            expected = dict(sequence=event["sequence"], before=event["before_ref"], action=list(command),
                            current=current, status=status, sources=sources, consumed=consumed, score=score)
            if policy:
                expected["boundary"] = boundary
            require(expected == {k: v for k, v in record.items() if k != "packets"},
                    f"Changed source, cutoff or actual use for {event['event_id']}")
        previous, prior, before = (event, response), current, frame
    require(next(opportunities, None) is None, "Orphaned opportunities")
    if policy:
        require(ordinary <= entry["budget"], "Extra ordinary commands")
        stats["uses"]["unissued"] += entry["budget"] - ordinary


def verify(base, directory, development=None, reanalysis=None, *, fresh=False):
    policy = registration = None
    if fresh:
        from tests.bench.v21_fresh_family import verify_seal
        from tests.bench.v21_fresh_sources import FRESH_SEAL, preregistration
        require(development is None and reanalysis is None, "Mixed source contracts")
        registration = FRESH_SEAL
        specs = preregistration()
        policy = dict(old=set(specs["old_phases"]), exclude=specs["exclude_through"], owners={})
    require(reanalysis is None or not development and reanalysis in ("extend", "open"),
            "Changed language comparison")
    manifest = (base / "sources.json") if fresh else development or MANIFEST
    raw = verify_seal(base) if fresh else load(manifest)
    if fresh:
        base = base / "cases"
    groups = raw["groups"]
    require(fresh or development or (checksum(manifest) == SEAL and raw["batch"] == base.name), "Wrong holdout")
    require(len({e["game"] for e in groups}) == len({e["events"] for e in groups}) == len(groups),
            "Repeated game or receipt")
    state = dict(roots=set(), owners={}, order=0, library={}, grant=None, policy=policy)
    for stage, name in enumerate(STAGES, 1):
        expected = [e for e in groups if e["stage"] == name]
        if development and not expected:
            continue
        data = load(directory / f"{stage}.json")
        state["extended"] = fresh or reanalysis == "open" or reanalysis == "extend" and stage >= 3
        require(data.get("reanalysis") == reanalysis and data.get("extended", False) is state["extended"],
                "Read material cannot be relabelled as a fresh holdout")
        require(data.get("registration") == registration and data["stage"] == stage
                and data["development"] is bool(development) and data["digest"] == checksum(manifest)
                and (development or len(expected) == (3 if fresh else 4))
                and [g["entry"] for g in data["batches"]] == expected, "Changed registered group")
        if stage == 1:
            state["prior"] = state["program"] = data["batches"][0]["programs"]["old"]
        stats, examples, seen, added = defaultdict(Counter), [], set(), defaultdict(list)
        for batch in data["batches"]:
            audit_batch(base, batch, stage, state, examples, seen, stats, added)
        if stage == 1:
            state["library"] = added
        require(data["examples"] == examples, "Different learning subset")
        decision = data["decision"]
        if fresh and stage == 3 and state["grant"] is None:
            require(decision == {"status": "no_parent"} and data["cost"] is None, "Absent first generation")
            state.update(edit=decision, training=[])
        elif stage in (1, 3):
            require(((decision.get("work") or {}).get("language") == "open") is (state["extended"] and bool(examples)),
                    "Wrong generator edit language")
            verify_derivation(state["program"], decision, examples)
            state.update(edit=decision, training=examples)
        elif stage in (2, 4):
            verify_admission(state, decision, examples)
        else:
            require(decision is None and data["cost"] is None, "Last audit was used for fitting")
        print(json.dumps(dict(stage=stage, reanalysis=reanalysis, status=decision and decision["status"], examples=len(examples),
                              roots=len({e["root"] for e in examples}), graph=unpack(state["program"]), stats=stats,
                              cost=data["cost"]), sort_keys=True), flush=True)
    require(len(state["roots"]) == len(groups), "Missing sealed material")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--development", type=Path)
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--reanalysis", choices=("extend", "open"))
    args = parser.parse_args()
    verify(args.base, args.directory, args.development, args.reanalysis, fresh=args.fresh)
