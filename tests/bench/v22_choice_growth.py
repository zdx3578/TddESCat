"""Read signed public decisions, separate repeated commands from repeated work.

This is a diagnostic. An absent receipt is never evidence for a successful
check. Only identical visible prefixes can support a paired comparison.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import resource


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def decode(path, signature=None):
    raw = path.read_bytes()
    if signature is not None:
        require(signature == sha256(raw).hexdigest(), f"unbound dispatch or response {path}")
    return json.loads(raw)


def command(action):
    return action["id"], action.get("x", -1), action.get("y", -1)


def query_counts(batch):
    """Report multiplicity before comparing answer values within each reader."""
    if batch is None:
        return dict.fromkeys(("readers", "definitions", "visits", "bindings", "bound_commands", "commands",
                              "single", "split", "empty", "unresolved", "proposals", "query_served",
                              "query_selected", "query_changed", "roles", "units"))
    definitions, bindings, pairs, actions = set(), set(), set(), set()
    roles, units = Counter(), Counter()
    single = split = empty = visits = unresolved = 0
    for row in batch["readers"]:
        probe = row["probe"]
        role, action = probe["kind"], command(row["action"])
        roles[role] += 1
        actions.add(action)
        binding = probe.get("binding") or {}
        instance = binding.get("instance")
        if instance is not None:
            bindings.add(instance)
            units[binding["unit"]] += 1
            pairs.add((action, instance))
        alternatives = probe.get("alternatives") or ()
        visits += len(alternatives)
        if not alternatives:
            empty += 1
            continue
        values = set()
        missing = False
        for alternative in alternatives:
            if isinstance(alternative, dict) and isinstance(alternative.get("definition"), str):
                definitions.add(alternative["definition"])
            if not isinstance(alternative, dict) or alternative.get("value") is None:
                missing = True
                continue
            value = alternative["value"]
            values.add((type(value), value if type(value) in (int, bool, str, float) else digest(value)))
        if missing:
            unresolved += 1
        elif len(values) == 1:
            single += 1
        else:
            split += 1
    proposals = batch["proposals"]
    return dict(readers=len(batch["readers"]), definitions=len(definitions), visits=visits, bindings=len(bindings),
                bound_commands=len(pairs), commands=len(actions), single=single, split=split, empty=empty,
                unresolved=unresolved, proposals=len(proposals), query_served=sum(p["served"] for p in proposals),
                query_selected=sum(p["selected"] for p in proposals), query_changed=batch["changed"],
                roles=dict(roles), units=dict(units))


def revisions(check):
    """Count numeric slots on both sides. The catalog may be absent for small rows."""
    rows = check["revisions"]
    table = check.get("revision_terms")
    slots = 0
    effects, parents, replacements = set(), set(), set()
    refs = Counter()
    examples = 0
    for row in rows:
        require(row["event_ref"] == check["event_ref"], "other event in revision")
        parents.add(row["withdrawn"])
        replacements.add(row["replacement"])
        refs.update(row["refuted_queries"])
        examples += len(row["counterexamples"])
        for side in ("parent", "replacement"):
            meaning = row[side+"_meaning"]
            effects.add(meaning["effect"])
            numeric = meaning["numeric"]
            columns = numeric if table is None else numeric["slots"]
            slots += sum(map(len, columns))
    require(table is None or slots == table["count"], "inconsistent numeric slot count")
    return dict(revisions=len(rows), models=len(parents), replacements=len(replacements), effects=len(effects),
                slots=slots, catalog=None if table is None else len(table["terms"]), refuted=sum(refs.values()),
                unique_refuted=len(refs), counterexamples=examples)


def verify_rejections(public, name, check):
    # Reconstruct the ordered effect verdicts from the original declaration.
    # Consumers can share a version, so match each subscription separately.
    from scripts.v14_public_prefix import read_public_check
    verified = read_public_check(public, name, revision_headers=True)
    rejected = {}
    verdicts = verified["effect_query_checks"]
    for verdict in verdicts:
        if verdict.get("status") == "refuted" and verdict["event"] == check["event_ref"]:
            rejected.setdefault(verdict["definition_version"], []).append(verdict["query_ref"])
    for row in check["revisions"]:
        require(row["refuted_queries"] == rejected.get(row["withdrawn"], []), "unwitnessed revision")
    return dict(verdicts=len(verdicts), versions=len(rejected), rejected=sum(map(len, rejected.values())))


def movement(prior, data):
    def pixels(frame):
        return tuple(value for row in frame for value in row)

    def changed(a, b):
        return sum(i != j for i, j in zip(a, b, strict=True))

    start = old = pixels(prior["frame"][-1])
    counts = []
    for frame in data["frame"]:
        current = pixels(frame)
        counts.append(changed(old, current))
        old = current
    return counts, changed(start, old)


def record(public, event, prior, data, verify):
    name = event["command_ref"]+".json"
    f = public/"decisions"/name
    c = public/"checks"/name
    signature = event["dispatch"]["decision_sha256"]
    require(isinstance(signature, str), "missing dispatch signature")
    decision = decode(f, signature)
    check = decode(c)
    arb = decision["task_arbitration"]
    choice = arb["choice"]
    evidence = check["evidence"]
    require(decision["command_id"] == event["command_ref"]
            and event["event_id"] == check["event_ref"] == evidence["event_ref"]
            and event["before_ref"] == evidence["before_ref"]
            and decision["action"] == choice["action"] == check["action"] == evidence["action"] == event["action"],
            f"different action or event {name}")
    comparison = arb.get("comparison") or {}
    issue = decision.get("generated_route") or {}
    settled = check.get("generated_route") or {}
    if issue:
        require(command(event["action"]) == tuple(issue["selected"]) == tuple(settled["selected"])
                and issue["served"] == settled["served"] and settled["event"] == event["event_id"],
                "different generated decision")
    notices = revisions(check)
    cross = verify_rejections(public, name, check) if verify and notices["refuted"] else None
    counts, endpoint = movement(prior, data)
    effects = [dict(kind=x["family"], count=len(x["changed"]), sites=x["changed"][:6])
               for x in evidence["effects"]]
    projection = (decision.get("scalar_work") or {}).get("projection") or {}
    return dict(event=event["event_id"], signature=signature, decision_bytes=f.stat().st_size,
                check_bytes=c.stat().st_size, action=command(choice["action"]), source=choice["source"],
                reason=choice["reason"], control=choice["control"], unvisited=choice.get("unvisited"),
                unit=comparison.get("unit"), tie=comparison.get("reason"),
                unknown=len(comparison["unknown"]) if comparison else None, ready=len(arb["ranking_ready"]),
                served=len(arb["served"]), offers=dict(Counter(p["source"] for p in arb["candidates"])),
                ordered=counts, endpoint=endpoint, levels=data["levels_completed"]-prior["levels_completed"],
                observed=effects, experiments=issue.get("experiments"), plans=issue.get("plans"),
                paid=issue.get("served"), changed=issue.get("changed"), outside=settled.get("outside"),
                scalar_requests=projection.get("requests"), scalar_reused=projection.get("reused"),
                verified_rejections=cross, **query_counts(decision.get("query_batch")), **notices)


def scan(public, *, partial=False, steps=None, verify=False):
    session = decode(public/"learning/session.json")
    rows, seen = [], {}
    events = sorted((public/"events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c", 1)[1]))
    prior = previous = prefix = pending = game = None
    for idx, path in enumerate(events):
        event = decode(path)
        action = command(event["action"])
        key = event["command_ref"]
        binding = decode(public/"commands"/(key+".json"))
        require(event["event_id"] == path.stem and key == binding["command_id"]
                and event["completion"] == "confirmed"
                and all(binding.get(k) == event.get(k) for k in ("event_id", "sequence", "completion",
                                                                  "before_ref", "response_blob", "dispatch")),
                "inconsistent command chain")
        if action[0] and not (public/"checks"/(key+".json")).is_file():
            require(partial and idx == len(events)-1, f"missing check at {key}")
            pending = path.stem
            break
        blob = event["response_blob"]
        data = decode(public/"blobs"/blob, blob)
        echo = data["action_input"]
        require(action == (echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1))
                and event["frame_count"] == len(data["frame"]), "different action response")
        if game is None:
            game = data["game_id"]
        require(game == data["game_id"], "different game")
        visible = [data[k] for k in ("game_id", "state", "levels_completed", "win_levels", "full_reset",
                                     "available_actions", "frame")]
        after = digest([prefix, action, visible])
        if action[0]:
            require(previous and event["before_ref"] == previous["event_id"]
                    and event["dispatch"]["before_response"] == previous["response_blob"]
                    and action[0] in prior["available_actions"], "missing prior observation")
            row = record(public, event, prior, data, verify)
            row.update(n=len(rows)+1, before=prefix, after=after, repeat_of=seen.get(action))
            seen[action] = row["n"]
            rows.append(row)
            if len(rows) == steps:
                break
        else:
            seen.clear()
        previous, prior, prefix = event, data, after
    require(game is not None and (steps is None or len(rows) == steps), "missing requested history")
    totals = {}
    for field in ("decision_bytes", "check_bytes", "readers", "visits", "single", "split", "slots", "revisions",
                  "refuted", "query_served", "query_selected", "changed", "paid", "levels"):
        values = [row[field] for row in rows if row[field] is not None]
        totals[field] = dict(known=len(values), total=sum(values) if values else None)
    return dict(public=str(public), game=game, version=session["common_action_version"], pending=pending,
                steps=len(rows), repeated=sum(bool(x["repeat_of"]) for x in rows), totals=totals, rows=rows)


def compare(left, right):
    require(left["game"] == right["game"], "different game")
    result = dict(common_steps=0, different_context=None, different_command=None, different_outcome=None,
                  priority=[], workload=[])
    for a, b in zip(left["rows"], right["rows"]):
        n = a["n"]
        if a["before"] != b["before"]:
            result["different_context"] = n
            break
        priority = ("source", "reason", "tie", "unknown", "unit", "control", "unvisited")
        workload = ("offers", "readers", "visits", "definitions", "scalar_requests", "scalar_reused")
        if a["action"] == b["action"] and a["after"] == b["after"]:
            workload += ("revisions", "models", "slots", "catalog", "refuted")
        for key, fields in (("priority", priority), ("workload", workload)):
            changed = [f for f in fields if a[f] != b[f]]
            if changed:
                result[key].append(dict(n=n, fields=changed))
        if a["action"] != b["action"]:
            result["different_command"] = n
            break
        if a["after"] != b["after"]:
            result["different_outcome"] = n
            break
        result["common_steps"] = n
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path, nargs="+")
    parser.add_argument("--steps", type=int)
    parser.add_argument("--partial", action="store_true", help="allow a single unsettled trailing receipt")
    parser.add_argument("--verify-refutations", action="store_true",
                        help="read sealed effect verdicts for every step citing a refutation")
    args = parser.parse_args()
    if args.verify_refutations:
        import sys
        root = Path.cwd() if __file__ == "<stdin>" else Path(__file__).resolve().parents[2]
        sys.path[:0] = [str(root), str(root/"scripts"), str(root/"python/src")]
    runs = [scan(public, partial=args.partial, steps=args.steps, verify=args.verify_refutations)
            for public in args.public]
    comparisons = [compare(runs[0], other) for other in runs[1:]]
    print(json.dumps(dict(runs=runs, comparisons=comparisons,
                          peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss), sort_keys=True))
