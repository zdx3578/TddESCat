"""Explain changed count refutations in a sealed readout contrast.

Recompute the comparison once. Only replay numeric inputs for changed branches
and their actual representatives. Equalities here concern those paid events.
They do not establish interchangeable programs, transfer a qualification, or
assert that a later dispatch encountered and revoked the same qualification.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v14_public_prefix import (
    committed_action_verdicts, inspect_ledger_work, public_blob, read_public_file, receipt_boundary,
)
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v19_query_cost import wire
from tests.bench.v14_numeric_process import components, digest, integer_program, numeric_port_role, read_state, scoped_read
from tests.bench.v19_readout_contrast import branch_key, contrast
from tests.bench.v19_window_evidence import require


def count_expression(expr):
    """Candidate aliases of a readable count. Keep named operands and joint guards intact."""
    if expr["ports"]:
        return expr
    # The unbound leaf is the nonnegative count x. Decode both expressions
    # independently on the original inputs before accepting any pairing.
    # abs(x), min(x,x), max(x,x) -> x, 0-x -> -x. Other codes stay distinct.
    code = {"3": "0", "7": "0", "8": "0", "13": "2"}.get(expr["code"], expr["code"])
    guard = expr["guard"]
    if len(guard) == 1 and guard[0][0] == "role-members":
        guard = [["value", guard[0][1]]]
    return dict(expr, code=code, guard=guard)


def correspondence(row, indices):
    """Preserve source order, relation evidence and the geometry of each consulted role."""
    reading, q, verdict, scope = row
    expr = q["expression"]
    require(scope and scope["family"] == "count" and scope["unit"] == "discrete-component"
            and expr and q["numeric_scope"] == digest([q["definition_version"], q["port"], q["channel"]]),
            "Missing scoped count program")
    names = set(expr["ports"]) | {key for key, _ in expr["guard"]}
    roles = {}
    for key in names:
        if key.startswith("definition-role/"):
            role = scope["language"][key]
            roles[key] = dict(role, observed_at=indices[role["observed_at"]],
                              reads=[indices[e] for e in role["reads"]])
    reads = [indices[e] for e in q["reads"]]
    require(len(reads) == len(set(reads)), "Repeated direct read")
    return wire([reading, q["port"], q["predicate"], q["source_slice"], q["relation_reads"], q["definition_reads"],
                 reads, roles, count_expression(expr), verdict["raw_value"]])


def changed_pairs(before, after, old_indices, new_indices):
    """Find a unique new paid branch per lost one. Several old spellings can share it."""
    lost = before.keys() - after.keys()
    added = after.keys() - before.keys()
    lookup = defaultdict(list)
    for key, row in after.items():
        lookup[correspondence(row, new_indices)].append(key)
    pairs = []
    for key in sorted(lost):
        candidates = lookup[correspondence(before[key], old_indices)]
        require(len(candidates) == 1, "Missing or ambiguous retained refutation")
        pairs.append((key, candidates[0]))
    require(added <= {k for _, k in pairs}, "Unexplained new refutation")
    return pairs


def validate_reading(q, verdict, x, state, observed):
    """Verify the arithmetic, applicable guard and direction of the observed contradiction."""
    require(type(x) is int and x >= 0 and type(q["operand"]["count"]) is int and x == q["operand"]["count"]
            and x == state["features"].get("value") == state["features"]["role-members"],
            "Missing or non-cardinal count")
    require(all(verdict[k] == q[k] for k in ("query_ref", "definition", "definition_version", "qualification",
                                             "semantic_digest", "channel", "context", "phase", "window"))
            and verdict["agreement"] == verdict["status"] == "refuted"
            and verdict["observable"] is True and q["window"] == "final"
            and type(observed) is int and type(verdict["raw_value"]) is int and type(verdict["actual"]) is int
            and q["semantics"] in ("sufficient", "total")
            and verdict["raw_value"] == verdict["actual"] == observed,
            "Counterexample detached from its public receipt")
    for expr in (q["expression"], count_expression(q["expression"])):
        z = integer_program(int(expr["code"]), iter(expr["ports"]), x, state["slots"])
        require(type(z) is int and z >= 0 and type(q["value"]) is int and z == q["value"]
                and all(state["features"].get(k) == v for k, v in expr["guard"]),
                "Unreadable or inconsistent arithmetic or inner guard")
    effect = q["value"] == observed
    require(verdict["raw_effect"] is effect and (
        q["guard"] == "proven" and q["holds"] is True and not effect
        or q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total" and effect),
        "Wrong polarity of count refutation")


def feedback_proof(view, keys, event):
    """Look up each side's own (definition, qualification) in the next frozen state."""
    run = view.named(view.named(view.root)["run"])
    knowledge = view.struct(view.named(run["state"])["knowledge"], "OnlineKnowledge", 25)
    found = set()
    for pair, ref in view.digest_pairs(knowledge[16]):
        if pair in keys:
            value = view.named(ref)
            require(value["status"] == ["symbol", "refuted"] and value["event"] == event,
                    "Counterexample refers to another event")
            found.add(pair)
    require(keys == found, "Missing refuted qualification")
    return len(found)


def replay(public, events, closed, i, rows):
    event, prior = events[i], events[i-1]

    def blob(key):
        return public_blob(public, key)

    before = json.loads(blob(prior["response_blob"]))
    after = json.loads(blob(event["response_blob"]))
    require(event["before_ref"] == prior["event_id"] and prior["response_blob"] == event["dispatch"]["before_response"]
            and receipt_boundary(event, before, after) == "continuous",
            "Count refutation spans a boundary")
    frame, post = before["frame"][-1], after["frame"][-1]
    groups, post_groups = components(frame), components(post)
    inputs, keys, cases = {}, set(), Counter()
    for _, q, verdict, scope in rows:
        key = q["numeric_scope"]
        if key not in inputs:
            x, state = read_state(scope, frame, groups, event["action"], prior["action"]["id"])
            observed, _ = scoped_read(scope, post, post_groups)
            support = numeric_port_role(scope, frame, groups)["support"]
            inputs[key] = x, state, observed, [list(cell) for cell in support]
        require(inputs[key][3] == q["operand"]["support"], "Published count support changed")
        validate_reading(q, verdict, *inputs[key][:3])
        cases[wire([inputs[key][0], q["value"], verdict["raw_value"], q["guard"], q["semantics"]])] += 1
        keys.add((q["definition"], q["qualification"]))
    evidence = dict(cases=cases, qualifications=len(keys), next_dispatch=None, refuted_keys=None)
    if i + 1 < len(events):
        later = events[i+1]
        seal = inspect_ledger_work(public, later, closed[later["event_id"]], committed=True)
        epoch = json.loads(blob(seal["dispatch"]))
        require(later["before_ref"] == event["event_id"]
                and epoch["response"] == event["response_blob"] == later["dispatch"]["before_response"]
                and epoch["changes"]["phase"] == "dispatch", "Unlinked next dispatch")
        view = DispatchGraph(epoch["graph"], blob)
        view.forecasts(later, seal["decision_sha256"])
        evidence.update(next_dispatch=seal["dispatch"], refuted_keys=feedback_proof(view, keys, event["event_id"]))
    return evidence


def project(left, right, report):
    """Reject stale or edited contrasts, including omitted refutation opportunities."""
    require(left.resolve() != right.resolve(), "Expected separate source directories")
    n = len(report["steps"])
    changed = {s["step"] for s in report["steps"]
               if any(s["branches"][k].get("refuted", 0) for k in ("lost", "added"))}
    captured = defaultdict(dict)

    def receive(public, indices, reading, q, verdict, scope):
        i = len(indices)
        if i in changed:
            key = (reading, branch_key(q, indices))
            records = captured[public, i]
            require(key not in records, "Ambiguous repeated branch with different proof identities")
            records[key] = reading, q, verdict, scope

    actual = contrast(left, right, n, on_refutation=receive)
    require(wire(actual) == wire(report), "Contrast differs from sealed public prefixes")
    sources = {}
    for public in (left, right):
        paths = sorted((public / "events").glob("*.json"))[:n + 1]
        events = [json.loads(read_public_file(public, Path("events") / p.name)[0]) for p in paths]
        require(all(e["event_id"] == p.stem for e, p in zip(events, paths, strict=True)),
                "Event identity changed")
        head = json.loads(read_public_file(public, "learning/cognitive-current.json")[0])["manifest"]
        sources[public] = events, committed_action_verdicts(public, head)
    steps = []
    totals = Counter(lost=0, added=0, matched=0, representatives=0)
    for i in sorted(changed):
        before, after = captured[left, i], captured[right, i]
        li, ri = [{e["event_id"]: j for j, e in enumerate(sources[p][0][:i])} for p in (left, right)]
        pairs = changed_pairs(before, after, li, ri)
        reps = Counter(y for _, y in pairs)
        queries = [[before[x][1]["query_ref"], after[y][1]["query_ref"]] for x, y in pairs]
        edits, reads, identifier_changes = Counter(), Counter(), Counter()
        for x, y in pairs:
            old, new = before[x][1], after[y][1]
            a, b = old["expression"], new["expression"]
            edits[wire([a["code"], b["code"], a["guard"], b["guard"]])] += 1
            reads[wire(sorted(li[e] for e in old["reads"]))] += 1
            for field in ("definition", "definition_version", "qualification", "numeric_scope", "query_ref"):
                identifier_changes[field] += int(old[field] != new[field])
        counts = dict(lost=len(before.keys() - after.keys()), added=len(after.keys() - before.keys()),
                      matched=len(pairs), representatives=len(reps))
        totals.update(counts)
        steps.append(dict(step=i, **counts, edits=edits, source_ordinals=reads, multiplicities=Counter(reps.values()),
                          query_pairs_sha256=digest(queries), identifier_changes=identifier_changes,
                          before=replay(left, *sources[left], i, (before[x] for x, _ in pairs)),
                          after=replay(right, *sources[right], i, (after[y] for y in reps))))
    return dict(scope="observed count refutations only", prefix=actual["prefix"], totals=totals, steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("left", "right", "comparison"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(project(args.left, args.right, json.loads(args.comparison.read_bytes())), ensure_ascii=False))
