"""Recover the four dynamic GAP admission facts from the sealed predecessor."""
import json
from pathlib import Path

import numpy as np

from scripts.v14_public_prefix import public_blob, read_public_file
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v21_revisit_proofs import _context
from scripts.v22_operational import action, digest, legal, require
from tests.bench.check_effect_confirmation import independent_observation, next_question
from tests.bench.v14_computation_process import response_context


def journal(public, event, prior):
    before = event["before_ref"]
    root = Path("learning/cognitive-journal")

    def load(phase):
        pointer, _ = read_public_file(public, root/(before+"-"+phase+".json"))
        key = json.loads(pointer)["manifest"]
        obj = json.loads(public_blob(public, key))
        require(obj["changes"]["phase"] == phase and obj["event"] == before and
                type(obj["sequence"]) is int and obj["sequence"]+1 == event["sequence"] and
                obj["response"] == event["dispatch"]["before_response"], "crossed task checkpoint")
        return key, obj

    start, settled = load("settled")
    end, dispatch = load("dispatch")
    require(dispatch["parent"] == start and json.loads(public_blob(public, settled["response"])) == prior,
            "task source differs from the committed prefix")
    graph = DispatchGraph(settled["graph"], lambda key: public_blob(public, key))
    run = graph.named(graph.named(graph.root)["run"])
    require(run["ticket"] is None, "task starts with a pending dispatch")
    return graph, graph.named(run["state"]), dict(before=before, settled=start, dispatch=end)


def history_cell(graph, relations, prior, before):
    """Decode the declared pre-action suffix only for a matching history test."""
    context = response_context(prior)
    agenda = graph.struct(relations, "RelationAgenda", 32)
    scope = graph.mapping(agenda[23]).get(context)
    if scope is None:
        return None
    width, receipts = graph.struct(scope, "RelationHistoryScope", 2)
    samples, index = graph.vector(agenda[1]), agenda[27]
    require(type(width) is int and width > 0 and type(receipts) is bool and
            type(index) is int and 0 <= index <= len(samples), "invalid task history scope")
    echo = prior["action_input"]
    command = (echo["id"], echo["data"].get("x", -1), echo["data"].get("y", -1))
    path = []
    cursor = index
    if not cursor and command[0]:
        if not samples:
            return None
        cursor = len(samples)
    while cursor and len(path) < width:
        row = graph.struct(samples[cursor-1], "RelationSample", 17)
        effect = graph.struct(row[0], "PublicEffects", 14)
        cmd = action(graph.mapping(effect[2]))
        if not path and (effect[0] != before or row[4] != context or cmd != command or
                         (not index and row[9] is not True)):
            return None
        if not index:
            break
        path.append((cmd, row[5]) if receipts else cmd)
        require(type(row[6]) is int and 0 <= row[6] < cursor, "noncausal task history")
        cursor = row[6]
    return digest(["public_pre_action_suffix", context, width, receipts]), digest(path[::-1])


def repeated_question(public, graph, group):
    references = graph.vector(group[9])
    rows = [graph.named(ref) for ref in references]
    require(rows and [o["event"] for o in rows] == [group[0], *graph.vector(group[8])] and
            rows[-1]["event"] == group[7], "broken confirmation suffix")
    if len(rows) == 1:
        return "reproduce_response"
    kind, window = rows[0]["response_window"]
    require(kind == "symbol" and window in {"ordered", "final", "indexed", "public_result"},
            "unsupported confirmation window")

    def read(ref):
        data, _ = read_public_file(public, Path("events")/(ref+".json"))
        event = json.loads(data)
        require(event["event_id"] == ref and event["completion"] == "confirmed", "unconfirmed question source")
        return event, json.loads(public_blob(public, event["response_blob"]))

    last, prior = read(group[1])
    results = []
    for row in rows:
        event, after = read(row["event"])
        require(event["before_ref"] == row["before_ref"] == last["event_id"] and
                last["sequence"]+1 == event["sequence"] and event["action"] == graph.mapping(group[2]) and
                _context(prior, digest) == row["before_digest"], "borrowed confirmation source")
        results.append(independent_observation(prior, after, window))
        last, prior = event, after
    return next_question(results)


def origin_evidence(public, graph, group, cmd, before, sequence):
    """Bind the proposed repeat to the original paid action and input snapshot."""
    origin = group[0]
    data, _ = read_public_file(public, Path("events")/(origin+".json"))
    event = json.loads(data)
    first = graph.named(graph.vector(group[9])[0])
    require(event["event_id"] == origin == first["event"] and event["completion"] == "confirmed"
            and event["before_ref"] == group[1] == first["before_ref"] and
            type(event["sequence"]) is int and 0 < event["sequence"] < sequence and
            (event["sequence"] == sequence-1) == (origin == before) and
            digest(event["action"]) == digest(cmd), "unpaid or crossed confirmation origin")
    key = event["dispatch"]["before_response"]
    initial = json.loads(public_blob(public, key))
    require(_context(initial, digest) == first["before_digest"] and
            [initial["game_id"], initial["guid"], initial["levels_completed"]] == group[3:6],
            "borrowed confirmation scene")
    return dict(event=origin, before=group[1], input=key, receipt=event["response_blob"])


def confirmation(public, graph, state, prior, before, sequence):
    pending, registry, _, _ = graph.struct(state["confirmations"], "EffectConfirmationState", 4)
    groups = graph.mapping(registry)
    require(pending is None or pending in groups, "missing pending confirmation")
    if prior["full_reset"] or prior["state"] != "NOT_FINISHED":
        return None

    frame = np.asarray(prior["frame"][-1])

    def read(origin):
        g = graph.struct(groups[origin], "EffectConfirmationGroup", 16)
        require(g[0] == origin, "changed confirmation identity")
        if (g[3:6] != [prior["game_id"], prior["guid"], prior["levels_completed"]] or
                any(graph.node(g[6], "tuple")[1] != [len(f), len(f[0])] for f in prior["frame"])):
            return None
        cmd = graph.mapping(g[2])
        if not legal(action(cmd), frame, prior["available_actions"]):
            return None
        return g, cmd

    first = read(pending) if pending is not None else None
    if first and first[0][7] == before:
        g, cmd = first
        question = repeated_question(public, graph, g)
        require(question is not None, "sequential confirmation already resolved")
        return dict(subject=[pending, question, "sequential"], action=cmd), origin_evidence(
            public, graph, g, cmd, before, sequence)
    scene = _context(prior, digest)
    matching = []
    for origin in groups:
        item = first if pending == origin else read(origin)
        if not item:
            continue
        g, cmd = item
        if g[7] == before or (g[13] is None and pending != origin):
            continue
        if graph.named(graph.vector(g[9])[0])["before_digest"] != scene:
            continue
        if origin == pending:
            question = repeated_question(public, graph, g)
            if question is None:
                continue
        else:
            kind, question = g[13]
            require(kind == "symbol" and question in {"reproduce_response", "observe_readable_response",
                    "test_response_transfer", "distinguish_history_response", "test_refined_history"},
                    "unknown confirmation purpose")
        matching.append((len(graph.vector(g[14])), origin, question, cmd, g[15]))
    cell = False
    for _, origin, question, cmd, test in sorted(matching):
        if test is not None:
            if cell is False:
                cell = history_cell(graph, state["relations"], prior, before)
            scope = graph.named(test)
            if (cell is None or cell[0] != scope["definition"] or cell[1] not in graph.mapping(scope["outcomes"])
                    or cell[1] in graph.mapping(scope["heldout"])):
                continue
        group = graph.struct(groups[origin], "EffectConfirmationGroup", 16)
        return dict(subject=[origin, question, "revisit"], action=cmd), origin_evidence(
            public, graph, group, cmd, before, sequence)
    return None


def read_task_prefix(public, event, prior):
    graph, state, source = journal(public, event, prior)
    if state["continuation"] is not None:
        require({"command", "target", "model", "policy"} <= graph.named(state["continuation"]).keys(),
                "invalid task continuation")
    if state["program_cursor"] is not None:
        graph.struct(state["program_cursor"], "ProgramCursor", 7)
    if state["relation_policy_cursor"] is not None:
        graph.struct(state["relation_policy_cursor"], "RelationPolicyCursor", 9)
    selected = confirmation(public, graph, state, prior, event["before_ref"], event["sequence"])
    offer, origin = selected or (None, None)
    facts = dict(confirmation=offer is not None, continuation=state["continuation"] is not None,
                 program=state["program_cursor"] is not None, policy=state["relation_policy_cursor"] is not None)
    return facts, dict(source, confirmation=offer, origin=origin, facts=facts)


def check_confirmation(candidates, source):
    matches = [dict(action=c["action"], subject=c["subject"]) for c in candidates if c["source"] == "repeat_confirmation"]
    expected = source["confirmation"]
    require(digest(matches) == digest([] if expected is None else [expected]),
            "confirmation consumer differs from the pre-action question")
