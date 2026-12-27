"""Independent response ablation on an audited, fixed public prefix.

Only the response table is intervened on. Commands, their order, the
object discovery and the later binding stay fixed. There is no dispatch.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import json

import numpy as np

from scripts.v14_public_prefix import ordered_event_paths, public_blob
from scripts.v22_operational import (
    action, check_program, digest, features, legal, members, projection, require, response_frontier,
)
from scripts.v22_reader_check import generated_sections
from tests.bench.v22_object_closure import direct_index, issued_reference, payment_key, validate_payment


def predict(pattern, rows, table, command, origin, previous):
    """Intersect all supported explanations, preserving gaps and conflicts."""
    inputs, values, _, reader, minima = table
    if not rows or (reader and command[0] != 6):
        return dict(answer=None, missing=True, conflict=False)
    query = features(pattern, origin, command, previous, reader)
    answers, missing, conflict = set(), False, False
    for name in minima:
        key = projection(query, name)
        known = {v for point, v in zip(inputs, values, strict=True) if projection(point, name) == key}
        missing |= not known
        conflict |= None in known
        answers.update(known - {None})
    if reader:
        points = [(r["command"][1]-o[0], r["command"][2]-o[1]) for r, o in rows]
        section = generated_sections(reader, pattern, points, values, (command[1]-origin[0], command[2]-origin[1]))
        missing |= bool(section["missing"])
        conflict |= section["conflict"]
        answers.update(section["claims"])
    conflict |= len(answers) > 1
    value = list(next(iter(answers))) if len(answers) == 1 and not missing and not conflict else None
    return dict(answer=value, missing=missing, conflict=conflict)


def withdraw(pattern, rows, history, source):
    # A measured event can have several spatial bindings. Deleting one
    # example would leak the very same observation through the others.
    retained = [(r, o) for r, o in rows if r["event"] != source]
    require(len(retained) < len(rows), "missing intervened response")
    return retained, response_frontier(pattern, retained, history)


def probes(old, current, binding, history, before, frame, menu):
    position = tuple(current["origin"])
    point = history[old["event"]]
    original = point["command"]
    a, x, y = original
    rebased = (a, x-binding[0]+position[0], y-binding[1]+position[1]) if a == 6 else original

    def predecessor(key):
        return history[key]["command"][0] if key in history else 0
    tests = dict(source=(original, tuple(binding), predecessor(point["before"])),
                 consumer=(tuple(current["action"]), position, predecessor(before)))
    if legal(rebased, frame, menu):
        tests["translated"] = (rebased, position, predecessor(before))
    return tests


def answer_at(use, pattern, origin, *, observed=False):
    cells = {(x-origin[0], y-origin[1], colour): value
             for (x, y, colour, guess), value in zip(
                 use["goals"], use["observed"] if observed else [g[3] for g in use["goals"]], strict=True)}
    require(cells.keys() == set(pattern) and len(cells) == len(use["goals"]), "incomplete intervention")
    return [cells[key] for key in pattern]


def consumers(ledger):
    steps = {r["event"]: r for r in ledger.rows}
    require(len(steps) == len(ledger.rows), "repeated event")
    index = direct_index(ledger.uses, steps, indexed=True)
    pending = defaultdict(list)
    for old in ledger.uses:
        row = steps[old["event"]]
        validate_payment(row, old)
        require(payment_key(row, old) in row["payments"], "unaudited payment")
        if old["hit"] is not False:
            continue
        domain = frozenset(tuple(t[:3]) for t in old["goals"])
        for current, binding, i in index.get((old["event"], domain), ()):
            pending[current["event"]].append((old, current, binding, i))
    return steps, pending


def describe(table):
    inputs, values, obstruction, reader, minima = table
    return dict(rows=len(inputs), unresolved=values.count(None), obstruction=obstruction,
                readings=[list(k) for k in minima], reader=digest(reader["policies"]) if reader else None)


def compare(event, before, domain, steps, records, observations):
    by_id = {k: records[k] for k in domain["events"]}
    require(len(by_id) == len(domain["events"]) and event not in by_id, "unfrozen intervention")
    history = list(by_id.values())
    patterns = members(history, domain.get("member_version", 1))
    frame = np.asarray(before["frame"][-1], dtype=np.uint8)
    menu = before["available_actions"]
    require(domain["stamp"]["before"] == steps[event]["before"] and menu == domain["stamp"]["menu"]
            and sha256(frame.tobytes(order="F")).hexdigest() == domain["stamp"]["frame"], "moved frozen frame")
    offers = {o["supplier"]: o for o in domain["offers"]}
    results, prepared, removals = [], {}, {}
    for old, current, binding, index in observations:
        source = old["event"]
        offer = offers[current["supplier"]]
        k = offer["program"]
        program = domain["programs"][k-1]
        require(k >= 1 and offer["command"] == current["action"] and offer["origin"] == current["origin"]
                and offer["admitted"] and program["version"] == current["program"]
                and program["atoms"] == current["source_atoms"] and program["atoms"][index-1] == [source, binding]
                and program["pattern"] == current["members"], "crossed issued evidence")
        if k not in prepared:
            proof = check_program(program, history, patterns, by_id,
                                  translated_frame=frame if domain.get("translation_review") else None)
            pattern, _, rows, inputs, values = proof[:5]
            prepared[k] = pattern, rows, (inputs, values, program["obstruction"],
                                          program.get("reader"), program["alternatives"])
        pattern, rows, table = prepared[k]
        if (k, source) not in removals:
            removals[k, source] = withdraw(pattern, rows, by_id, source)
        reduced, alternate = removals[k, source]
        expected = answer_at(old, pattern, binding)
        received = answer_at(old, pattern, binding, observed=True)
        actual = [int(records[source]["after"][y+binding[1], x+binding[0]]) for x, y, _ in pattern]
        require(received == actual and expected != actual and tuple(old["action"]) == records[source]["command"]
                and tuple(old["origin"]) == tuple(binding), "unverified refutation")
        conditions = probes(old, current, binding, by_id, steps[event]["before"], frame, menu)
        contrasts = {}
        for label, question in conditions.items():
            full = predict(pattern, rows, table, *question)
            less = predict(pattern, reduced, alternate, *question)
            contrasts[label] = dict(query=question, with_source=full, without_source=less,
                                    restores_error=less["answer"] == expected and full["answer"] != expected)
        require(contrasts["consumer"]["with_source"]["answer"] == answer_at(current, pattern, current["origin"]),
                "unreproduced later answer")
        require(contrasts["source"]["with_source"]["answer"] in (None, received), "unreproduced source")
        results.append(dict(source=issued_reference(steps[source], old), consumer=issued_reference(steps[event], current),
                            position=index, binding=binding, expected=expected, observed=actual,
                            role="positive" if index in current["positive"] else
                            "hold_contrast" if index in current["negative"] else "input",
                            before=describe(table), removed=describe(alternate), probes=contrasts))
    return results

def response_ablation(public, game, ledger):
    steps, pending = consumers(ledger)
    counts = Counter()
    records, pairs = {}, []
    prior = None
    for path in ordered_event_paths(public) if pending else ():
        event = json.loads(path.read_bytes())
        key = event["event_id"]
        require(key == path.stem and event["completion"] == "confirmed", "unsettled intervention")
        cmd = action(event["action"])
        if not cmd[0]:
            prior = json.loads(public_blob(public, event["response_blob"]))
            continue
        owner = steps[key]
        require(owner["before"] == event["before_ref"] and owner["command"] == event["command_ref"]
                and tuple(owner["action"]) == cmd and owner["decision"] == event["dispatch"]["decision_sha256"]
                and key not in records and prior["game_id"] == game, "unbound intervention prefix")
        if key in pending:
            raw = (public/"decisions"/(owner["command"]+".json")).read_bytes()
            require(sha256(raw).hexdigest() == owner["decision"], "changed public decision")
            domain = json.loads(raw)["operational_domain"]
            pairs.extend(compare(key, prior, domain, steps, records, pending.pop(key)))
            if not pending:
                break
        reply = json.loads(public_blob(public, event["response_blob"]))
        records[key] = dict(event=key, before=owner["before"], command=cmd,
                            prior=np.asarray(prior["frame"][-1], dtype=np.uint8),
                            after=np.asarray(reply["frame"][-1], dtype=np.uint8), frames=reply["frame"])
        prior = reply
    require(not pending, "orphan refutation")
    sources, targets, restores = set(), set(), set()
    for item in pairs:
        s, t = item["source"], item["consumer"]
        addr = s["event"], s["supplier"]
        sources.add(addr)
        targets.add((t["event"], t["supplier"]))
        counts[item["role"]] += 1
        counts["frontier_changed"] += int(item["before"]["readings"] != item["removed"]["readings"])
        for label, test in item["probes"].items():
            counts[label+"_probes"] += 1
            counts[label+"_changed"] += int(test["with_source"]["answer"] != test["without_source"]["answer"])
            counts[label+"_restores_error"] += int(test["restores_error"])
        if item["probes"]["source"]["restores_error"]:
            restores.add(addr)
            source = item["probes"]["source"]["with_source"]
            if source["answer"] == item["observed"]:
                counts["correct_source"] += 1
            elif source["conflict"]:
                counts["blocked_conflict"] += 1
            else:
                counts["unsupported_source"] += 1
    counts.update(sources=len(sources), consumers=len(targets), edges=len(pairs), restored_sources=len(restores),
                  restored_events=len({r[0] for r in restores}))
    return dict(game=game, counts=dict(counts), paths=pairs, fixed_members=True, causal_authority=False)
