"""Recover prospective command/trigger contrasts from public images alone."""

from scripts.v14_effect_alternatives import ConfirmationGroups, source_assessment
from scripts.v14_public_prefix import receipt_boundary
from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import face, predict_clocks, section
from scripts.v21_timing_effects import NAMES, edits, compare, interventions


def context(observation):
    return tuple(observation.get(k) for k in ("state", "levels_completed", "win_levels",
                                              "available_actions", "full_reset"))


def wire(writes):
    return bytes(v for row in sorted(writes) for v in row).hex()


def measurements(history, screen, clock):
    k = clock["edge"]
    key = face(clock["box"], k)
    axis = 2 if k <= 2 else 3
    avoided = {tuple(w[:2]) for w in clock["writes"]}
    for i in range(max(1, len(history)-len(clock["loss"])), len(history)):
        event, cmd, a, b = history[i]
        predecessor, trigger = history[i-1][:2]
        if not (1 <= cmd[0] <= 5 and 1 <= trigger[0] <= 5 and a.context == screen.context):
            continue
        box = a.faces.get(key)
        if not box or box[axis] < clock["box"][axis]:
            continue
        # Apply the accumulated strip directly to the old picture. Its
        # normalized image must agree in every pixel with today's screen.
        x, y, w, h = section(box, k, box[axis]-clock["box"][axis])
        prior = [list(line) for line in a.pixels]
        for j in range(y, y+h):
            prior[j][x:x+w] = [clock["color"]]*w
        if prior != screen.pixels:
            continue
        residual = None
        if (not getattr(b, "timing", None)
                and b.ticks.get(key) == (clock["size"], clock["color"])):
            x, y, w, h = section(box, k, clock["size"])
            extra = {e for e in edits(a.pixels, b.pixels) if not (x <= e[0] < x+w and y <= e[1] < y+h)}
            if all(screen.pixels[v][u] == color and (u, v) not in avoided for u, v, color, _ in extra):
                residual = wire(extra)
        yield dict(antecedent=predecessor, event=event, trigger=trigger, id=cmd[0]), residual


def stable(rows):
    values = {v for _, v in rows}
    if len(values) != 1 or None in values:
        return None
    return dict(sources=[r for r, _ in rows], writes=values.pop())


def opportunities(history, screen, scheduled):
    if not scheduled or len(history) < 3 or history[-1][1][0] not in range(1, 6):
        return {}
    clocks = predict_clocks(history, screen, integral=True, rank_duration=True)
    if len(clocks) != 1 or not clocks[0]["size"]:
        return {}
    clock = clocks[0]
    pairs = list(measurements(history, screen, clock))
    previous = history[-1][1]
    lag = stable([(row, v) for row, v in pairs if row["trigger"] == previous])
    if lag is None:
        return {}
    out = {}
    suffix = history[-len(clock["loss"])-1:]
    reads = [suffix[0][2].origin, *(r[0] for r in suffix)]
    brief = {k: clock[k] for k in ("start", "box", "edge", "color", "size")}
    brief["writes"] = wire(clock["writes"])
    for aid in scheduled:
        if aid not in range(1, 6) or any(r["id"] == aid for r in lag["sources"]):
            continue
        direct = stable([(row, v) for row, v in pairs if row["id"] == aid])
        if direct is not None and direct["writes"] != lag["writes"]:
            out[aid] = dict(before=history[-1][0], previous=previous, id=aid, reads=reads,
                            clock=brief, direct=direct, lag=lag)
    return out


def settle(ticket, event, prior, response, groups, *, initial=...):
    test = ticket["test"]
    require(event["before_ref"] == test["before"] and event["action"] == {"id": test["id"]},
            "Temporal experiment changed command or predecessor")
    ref = event["event_id"]
    status = source_assessment(ConfirmationGroups(groups or {}), ref, test["reads"])["source_status"]
    result = dict(event=ref, question=ticket["question"], primary=ticket["primary"], control=False,
                  origin=status, status="unread", matches=[], excluded=[], comparison=None)
    if initial is not ...:
        status = interventions(ConfirmationGroups(groups or {}), ref, test["reads"], initial)
        result.update(intervention=status, conditional_excluded=[])
    old = prior["frame"][-1]
    frames = response["frame"]
    if (len(frames) != 1 or receipt_boundary(event, prior, response) != "continuous"
            or list(map(len, old)) != list(map(len, frames[0]))):
        return result
    actual = edits(old, frames[0])

    def unpack(key):
        raw = bytes.fromhex(test[key]["writes"])
        return {tuple(raw[i:i+4]) for i in range(0, len(raw), 4)}

    clock = unpack("clock")
    answers = (clock, clock | unpack("direct"), clock | unpack("lag"))
    result.update(status="measured", comparison=compare(answers, actual))
    for name, theory in zip(NAMES, answers, strict=True):
        if actual == theory:
            result["matches"].append(name)
        elif clock <= actual:
            if result["origin"] == "separate":
                result["excluded"].append(name)
            if result.get("intervention") == "separate":
                result["conditional_excluded"].append(name)
    return result


def verify_service(offers, decision, check, event, prior, response, groups, counts, *, initial=...):
    arb = decision.get("task_arbitration") or {}
    accepted = []
    counts["offered"] += len(offers)
    for candidate in arb.get("candidates", ()) if offers else ():
        if "timing" not in candidate.get("operator_probe", {}) or candidate["question"] not in arb["served"]:
            continue
        aid = candidate["action"]["id"]
        require(candidate["action"] == arb["choice"]["action"] == event["action"] and aid in offers,
                "Temporal service without matching dispatch")
        accepted.append(dict(question=candidate["question"], primary=candidate["question"] == arb["choice"]["question"],
                             test=offers[aid]))
    key = "timing_experiment"
    require(len(accepted) <= 1 and bool(accepted) == (key in decision) == (key in check),
            "Missing, invented or duplicate temporal experiment")
    if accepted:
        require(encoded(accepted[0]) == encoded(decision[key]), "Changed sealed temporal service")
        measured = settle(accepted[0], event, prior, response, groups, initial=initial)
        require(encoded(measured) == encoded(check[key]), "Changed temporal settlement")
        counts["primary" if measured["primary"] else "accompanying"] += 1
        counts[measured["status"]] += 1
        counts[measured["origin"]] += 1
        counts["exclusive"] += int(len(measured["matches"]) == 1)
        counts["refutations"] += len(measured["excluded"])
        if "intervention" in measured:
            counts["intervention_" + measured["intervention"]] += 1
            counts["conditional_refutations"] += len(measured["conditional_excluded"])
