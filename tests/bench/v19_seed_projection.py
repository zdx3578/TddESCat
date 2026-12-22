"""Compare queued and activated construction seeds in two synchronized public runs.

Run python -m tests.bench.v19_seed_projection LEGACY_PUBLIC CANDIDATE_PUBLIC
[--steps 9 17 23] [--require-projection]. No Julia evaluation or game access.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v19_cognitive_pages import require
from tests.bench.v14_numeric_process import digest
from tests.bench.v14_program_process import wire_hash
from tests.bench.v18_checkpoint_costs import ROOT


def checkpoints(public):
    head = key = json.loads(read_public_file(public, ROOT)[0])["manifest"]
    records = {}
    while key:
        require(key not in records, "Cyclic checkpoint ancestry")
        record = records[key] = json.loads(public_blob(public, key))
        key = record["parent"]
    pairs = []
    for key, row in reversed(records.items()):
        if row["changes"]["phase"] != "source_semantics":
            continue
        dispatch = row["parent"]
        prior = records[dispatch]
        anchor = row["cognitive_progress"]["open"][row["event"]]
        require(prior["changes"]["phase"] == "dispatch" and anchor["dispatch"] == dispatch
                and anchor["before"] == prior["event"] and anchor["response"] == row["response"],
                "Receipt is not bound to its original dispatch")
        pairs.append(((dispatch, prior), (key, row)))
    return head, pairs


def frames(public, pair, events):
    """Match observable receipts, preserving local IDs for all later source lookups."""
    result = []
    for _, record in pair:
        ref = record["event"]
        event = json.loads(read_public_file(public, Path("events") / (ref + ".json"))[0])
        require(event["event_id"] == ref and record["response"] == event["response_blob"],
                "Checkpoint response was replaced")
        n = event["sequence"]
        require(type(n) is int and events.setdefault(ref, n) == n, "Changed receipt sequence")
        raw = json.loads(public_blob(public, record["response"]))
        result.append(digest([n, event["action"], raw["game_id"], raw["frame"], raw["state"],
                              raw["levels_completed"], raw.get("win_levels"), raw.get("full_reset"),
                              raw.get("available_actions")]))
    anchor = record["cognitive_progress"]["open"][ref]
    require(event["before_ref"] == pair[0][1]["event"] and event["dispatch"]["decision_sha256"] == anchor["decision"]
            and event["dispatch"]["before_response"] == pair[0][1]["response"], "Changed public action binding")
    return result


def normalized(x, events):
    if isinstance(x, str):
        return ("event", events[x]) if x in events else x
    if isinstance(x, list):
        return [normalized(v, events) for v in x]
    if isinstance(x, dict):
        return sorted([(normalized(k, events), normalized(v, events)) for k, v in x.items()], key=lambda p: str(p[0]))
    return x


def path_identity(row, front, program, events):
    """Keep path order and check each local certificate before comparing across run IDs."""
    result = []
    for path in row.get("generation_paths", ()):
        body = {k: v for k, v in path.items() if k != "definition"}
        require(path["definition"] == wire_hash(body) and path["program"] == program,
                "Seed path changed its definition or program")
        require(path["question"] == front[0] and path["catalog"] == front[1],
                "Seed path belongs to another catalog")
        result.append(normalized({k: v for k, v in body.items() if k not in ("question", "catalog")}, events))
    return result


def seed(view, ref, family, front, events, *, active=False):
    row = view.named(ref)
    program = row["program"]
    require(isinstance(program, str), "Missing construction program")
    pending = "pending_base" in row
    if pending:
        require(tuple(row) in (("program", "pending_base"), ("program", "pending_base", "generation_paths")),
                "Deferred seed carries an unverified payload")
        key, version, signature = view.struct(row["pending_base"], "PendingBaseImage", 3)
        require(key == ["symbol", family] and type(version) is int and version == 1
                and isinstance(signature, str), "Wrong seed recipe identity")
        extras = {}
        base = False
    else:
        body = view.value(row["signature"])
        signature = digest([program, body])
        extras = {k: view.value(v) for k, v in row.items() if k not in ("program", "signature", "generation_paths")}
        if "catalog_template" in row:
            fields = ("signature", "program", "library", "catalog_template")
            require(not active and tuple(row) in (fields, (*fields, "generation_paths")) and
                    row["library"] == front[3] and extras["library"] and
                    extras.pop("catalog_template") == digest(["typed-output-template-v1", family, program,
                                                               body, extras["library"]]),
                    "Changed catalog template or unmaterialized active image")
        base = (extras == {"library": []} and body.get("signature_id") == "bound-role-image-v1"
                and not view.vector(front[3]))
        if extras == {"library": []}:
            extras = {}
    paths = view.value(row["generation_paths"]) if "generation_paths" in row else []
    evidence = path_identity({"generation_paths": paths}, front, program, events)
    return dict(program=program, signature=signature, pending=pending, base=base,
                extra=digest(normalized(extras, events)), evidence=digest(evidence))


def bank(public, record, events):
    view = DispatchGraph(record["graph"], lambda ref: public_blob(public, ref))
    run = view.named(view.named(view.root)["run"])
    _, tag, fields = view.node(view.named(run["state"])["knowledge"], "struct")
    require(view.type_name(tag) == "OnlineKnowledge" and len(fields) > 23, "Unknown knowledge layout")
    _, tag, fields = view.node(fields[23], "struct")
    require(view.type_name(tag) == "RelationConstructionBank" and len(fields) >= 4, "Unknown task bank")
    table, queue, _, evaluations = fields[:4]
    tasks, order, active = view.mapping(table), view.vector(queue), view.mapping(evaluations)
    require(len(order) == len(tasks) and set(order) == set(tasks) and active.keys() <= tasks.keys(),
            "Missing or repeated task in the construction schedule")
    result, vectors = {}, set()
    for key in order:
        task = view.named(tasks[key])
        family = view.value(task["family"])
        front = view.struct(task["front"], "RelationConstructionFrontier", 16)
        require(front[0] == task["base_question"], "Task lost its original question")
        sources = []
        for source in view.vector(front[15]):
            row = view.named(source)
            sources.append([events[row["before"]], events[row["event"]], row["readable"],
                            view.value(row["expected"]), view.value(row["rows"])])
        identity = digest([family, view.value(task["selector"]), task["parent"], sources])
        require(identity not in result, "Ambiguous task alignment")
        items = view.vector(task["seeds"])
        vector = task["seeds"][1]
        require(vector not in vectors, "Two tasks share one mutable seed queue")
        vectors.add(vector)
        tested = {}
        for program, ref in view.mapping(front[12]).items():
            verdict = view.value(ref)
            paths = path_identity(verdict, front, program, events)
            material = {k: v for k, v in verdict.items() if k != "generation_paths"}
            tested[program] = digest([normalized(material, events), paths])
        pending = None
        if key in active:
            evaluation = view.named(active[key])
            pending = seed(view, evaluation["image"], family, front, events, active=True)
            require(not pending["pending"], "An evaluation still holds a recipe")
        result[identity] = dict(key=key, initial=key == front[0], family=family, turn=front[13], tested=tested, active=pending,
                                seeds=[seed(view, ref, family, front, events) for ref in items])
    return result, view.decodes


def check_pair(before, after, identities, templates):
    require(list(before) == list(after), "Task queue order or source identity changed")
    totals = Counter()
    for identity, left in before.items():
        right = after[identity]
        pair = left["key"], right["key"]
        require(identities.setdefault(identity, pair) == pair, "A task changed identity within one run")
        require(all(left[k] == right[k] for k in ("family", "initial", "turn", "tested", "active")),
                "Construction cursor, result or active program differs")
        require(len(left["seeds"]) == len(right["seeds"]), "Incomplete seed queue")
        for a, b in zip(left["seeds"], right["seeds"], strict=True):
            require(not a["pending"], "The baseline must contain full seed signatures")
            require(all(a[k] == b[k] for k in ("program", "signature", "extra", "evidence")),
                    "Seed program, signature, order or proof changed")
            if b["pending"]:
                family = left["family"]
                require(left["initial"] and a["base"] and templates.setdefault(family, a["signature"]) == a["signature"],
                        "An external seed was treated as a built-in template")
                totals["recipes"] += 1
            else:
                totals["direct"] += 1
    return totals


def consumed(before, after):
    """A vanished recipe must be traceable to the same task's evaluation or tested program."""
    applied = []
    require(before.keys() <= after.keys(), "Dropped construction task")
    # The post-service queue records the order of last service, even
    # when a window moves a later question into the first slice.
    for identity, current in after.items():
        if identity not in before:
            continue
        old = before[identity]
        pending = [x for x in old["seeds"] if x["pending"]]
        left = [x for x in current["seeds"] if x["pending"]]
        require(len(left) <= len(pending), "Unexpected new recipe for an existing task")
        used = len(pending) - len(left)
        require(all((a["program"], a["signature"]) == (b["program"], b["signature"])
                    for a, b in zip(pending[used:], left, strict=True)), "Changed remaining recipe order")
        for item in pending[:used]:
            p = item["program"]
            active = current["active"]
            require((p in current["tested"] and p not in old["tested"])
                    or (active and active["program"] == p and active["signature"] == item["signature"]),
                    "Recipe vanished without matching materialization evidence")
            applied.append((identity, p))
    return applied


def audit(legacy, candidate, *, steps=None, require_projection=False):
    head_a, a = checkpoints(legacy)
    head_b, b = checkpoints(candidate)
    n = min(len(a), len(b))
    require(steps is None or (steps and len(set(steps)) == len(steps) and
                              all(type(i) is int and 1 <= i <= n for i in steps)), "Requested step not synchronized")
    ids, templates, counters = {}, {}, Counter()
    earlier, later, rows, activated = {}, {}, [], set()
    for i, (x, y) in enumerate(zip(a, b), 1):
        if steps and i > max(steps):
            break
        require(frames(legacy, x, earlier) == frames(candidate, y, later), "Different public action or frame")
        if steps and i not in steps:
            continue
        stats = {}
        counts = []
        for phase, left, right in zip(("dispatch", "source"), x, y, strict=True):
            old, p = bank(legacy, left[1], earlier)
            current, q = bank(candidate, right[1], later)
            total = check_pair(old, current, ids, templates)
            stats[phase] = dict(legacy=left[0], candidate=right[0], tasks=len(current), recipes=total["recipes"],
                                direct=total["direct"], pages=[p, q])
            counts.append(current)
        used = consumed(*counts)
        activated.update(used)
        counters["materialized"] += len(used)
        counters["dispatch_recipes"] += stats["dispatch"]["recipes"]
        counters["remaining_recipes"] += stats["source"]["recipes"]
        rows.append(dict(step=i, **stats, materialized=len(used), materialized_ids=digest(used)))
    require(not require_projection or counters["dispatch_recipes"] > 0 and counters["materialized"] > 0,
            "No materialized recipe was observed")
    return dict(heads=[head_a, head_b], common=n, verified=len(rows), task_identities=len(ids),
                templates=templates, distinct_activations=len(activated), totals=dict(counters), checks=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--steps", nargs="+", type=int)
    parser.add_argument("--require-projection", action="store_true")
    print(json.dumps(audit(**vars(parser.parse_args())), indent=2))
