"""Compare the signed input and paid reader with the maintained checkpoint ticket."""
from hashlib import sha256
import json

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v22_health import identity, require


def read_ticket(public, manifest, stage, step):
    from scripts.v18_numeric_dispatch import DispatchGraph

    graph = DispatchGraph(manifest["graph"], lambda ref: public_blob(public, ref))
    run = graph.named(graph.named(graph.root)["run"])
    if stage == "dispatch":
        ticket = run["ticket"]
    else:
        work = graph.named(run["intervention"])
        require(work["stage"] == ["symbol", stage] and work["event"] == step["event"]
                and work["before"] == step["before"] and work["response"] == step["response"]
                and work["failure"] is None, "58 detached intervention")
        ticket = work["ticket"]
    data = graph.named(ticket)
    item = graph.named(data["item"])
    require(data["kind"] == ["symbol", "action"] and data["before"] == step["before"]
            and data["decision_sha256"] == step["decision"] and graph.value(item["action"]) == step["action_record"]
            and graph.mapping(data["decision_record"])["command_id"] == step["command"], "58 replaced dispatch")
    reads = graph.vector(data["read_events"])
    return reads, dict(slot=ticket[1], decoded=len(graph.visited),
                       sparse=sum("base" in graph.directory[p] for p in graph.visited))


def first_difference(expected, actual):
    if actual == expected:
        return None
    pos = next((j for j, (old, new) in enumerate(zip(expected, actual)) if old != new),
               min(len(expected), len(actual)))
    return dict(index=pos, expected=expected[pos] if pos < len(expected) else None,
                actual=actual[pos] if pos < len(actual) else None)


def source_ticket(public, step, event, check, before, seen):
    """Follow a single changed view, never scan or deserialize unrelated cognitive owners."""
    from scripts.v22_evidence_effects import checkpoint
    from tests.bench.v18_checkpoint_costs import public_cursor_clock, checked_cursor_clock, checked_pages, measured_time

    raw, _ = read_public_file(public, "predictions/"+step["command"]+".json")
    require(sha256(raw).hexdigest() == event["dispatch"]["prediction_sha256"], "58 prediction changed")
    expected = json.loads(raw)["event_reads"]
    require(isinstance(expected, list) and all(r in seen and r != step["event"] for r in expected),
            "58 foreign or future read source")
    dispatch, parent = checkpoint(public, before, "dispatch")
    source, child = checkpoint(public, event, "source_semantics")
    require(child["parent"] == dispatch and parent["build"] == child["build"], "58 dispatch ancestry")
    record = child["cognitive_progress"]["open"][step["event"]]
    require(record["dispatch"] == dispatch and all(record[k] == step[k] for k in ("before", "response", "decision"))
            and record["stage"] == "source_semantics", "58 foreign ticket consumer")
    changes = child["changes"]
    inc = changes.get("incremental")
    if not inc:
        return dict(status="unobserved", dispatch=dispatch, source=source)
    require(type(inc["full_walk"]) is bool and all(type(inc[k]) is int and inc[k] >= 0 for k in
            ("new_slots", "changed_slots", "unchanged_slots")) and
            sum(inc[k] for k in ("new_slots", "changed_slots", "unchanged_slots")) == changes["examined"],
            "58 unaccounted checkpoint visits")
    pages = checked_pages(child["graph"], changes, parent["graph"])
    # Reapply just the published replacements, including pages now clipped at the tail.
    new = child["graph"]["pages"]
    rebuilt = list(parent["graph"]["pages"][:len(new)])
    rebuilt.extend([None]*(len(new)-len(rebuilt)))
    for number in changes["changed_pages"]:
        rebuilt[number-1] = new[number-1]
    require(rebuilt == new, "58 stale page in replayed continuation")
    prior, prior_trace = read_ticket(public, parent, "dispatch", step)
    current, trace = read_ticket(public, child, "source_semantics", step)
    actual = check.get("read_events")
    error = None
    for stage, reads in (("dispatch", prior), ("continuation", current), ("settlement", actual)):
        if reads is not None and (diff := first_difference(expected, reads)):
            error = dict(stage=stage, **diff)
            break
    # A later seal measures the complete cost, including publication. A missing seal
    # after a restart cannot be replaced by the dispatch cost or a zero duration.
    _, fit = checkpoint(public, event, "event_fit")
    visited = set()
    while fit["parent"] != source:
        key = fit["parent"]
        require(key and key not in visited, "58 cyclic fit ancestry")
        visited.add(key)
        fit = json.loads(public_blob(public, key))
        require(fit["event"] == step["event"] and fit["changes"]["phase"] == "event_fit",
                "58 foreign continuation cursor")
    timer, _ = measured_time(None, source, fit.get("parent_timing"))
    checked_cursor_clock(timer, child, parent, lambda: public_cursor_clock(public, child))
    elapsed = timer["total_before_publication_ns"] + timer["publish_and_sync_ns"] if timer else None
    return dict(status="fallback" if inc["full_walk"] else "incremental", dispatch=dispatch, source=source,
                expected=identity(expected), rows=len(expected), unique=len(set(expected)),
                prior=identity(prior), current=identity(current), reader=identity(actual) if actual is not None else None,
                first_difference=error, prior_trace=prior_trace, trace=trace, examined=changes["examined"],
                modified=inc["changed_slots"], added=inc["new_slots"], elapsed_ns=elapsed, **pages)
