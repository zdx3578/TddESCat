"""Check both separately issued legs of a short reversible motion experiment."""

from scripts.v21_metered_motion import motion_scene, reading, transition
from tests.bench.v14_computation_process import digest


def require(condition, reason):
    if not condition:
        raise ValueError("Return experiment " + reason)


def request_of(offer):
    return ((offer.get("spatial_service") or {}).get("origin") or {}).get("motion_experiment")


def experiment_questions(offers, enabled, ready, continued, visual, history):
    """A live plan, paid history, grant or repeat confirmation retains its turn."""
    if not enabled or history or not continued <= visual or any(
            p["question"] in ready | continued and (p["control"] or p["source"] == "repeat_confirmation")
            for p in offers):
        return set()
    for phase in ("restore_input", "validate_return"):
        ordered = [p["question"] for p in offers if (request_of(p) or {}).get("phase") == phase]
        if ordered:
            return set(ordered) if len(ordered) == 1 else set()
    return set()


def check_experiment(offer, decision, registry, reads, previous, prior, receipt):
    from scripts.v14_public_validation import transition_condition_continuous
    from scripts.v21_control_service import MEASURE

    pair = request_of(offer)
    service = offer.get("spatial_service")
    if pair is None:
        require(not (service and service["origin"]["reason"] == MEASURE and "metered_offer" in offer),
                "lost the first paid inverse")
        return
    remaining = decision["task_arbitration"]["remaining_actions"]
    version = decision.get("motion_experiment_version")
    require(version in (1, 2) and type(remaining) is int and
            offer["reason"] == MEASURE and offer["ready"] and not offer["control"]
            and offer["control_use"]["mode"] == "validate" and offer["control_use"]["grant"] is None,
            "changed the proposed service or took control")
    d = service["definition"]
    t = d["target"]
    start, end = t["binding"]["point"], t["destination"]
    training = set(service["origin"]["reads"])
    if pair["phase"] == "validate_return":
        m = t["meter_motion"]
        reverse = previous["action"]
        seed, turn = previous["before_ref"], previous["event_id"]
        seed_row, a = receipt(seed)
        debit = transition(t["role"], end, start, m, a, prior)
        law = digest([prior["game_id"], prior["guid"], prior["levels_completed"], t["role"], d["action"],
                      reverse, [v-u for u, v in zip(start, end, strict=True)], m])
        require(remaining >= 3 and reverse != d["action"] and reverse["id"] in range(1, 6)
                and previous["completion"] == seed_row["completion"] == "confirmed"
                and seed_row["sequence"] < previous["sequence"] and seed_row["action"]["id"] not in (0, 7)
                and reverse["id"] in prior["available_actions"] and transition_condition_continuous(previous, a, prior)
                and {seed, turn} <= training <= reads and debit and debit["complete"]
                and debit["observed"] > 3*m["cost"] and offer["metered_offer"]["definition"] == d
                and offer["metered_offer"]["training"] == service["origin"]["reads"]
                and not any((row.get("motion_experiment") or {}).get("law") == law for row in registry.values()),
                "used an ineligible or previously served inverse")
        expected = dict(version=version, phase="validate_return", seed=seed, turn=turn, reverse=reverse,
                        law=law, input=debit["observed"])
    else:
        parent = registry.get(pair["scope"])
        require(remaining >= 2 and parent and not parent["withdrawn"] and parent["grant"]
                and parent.get("motion_experiment") and "metered_offer" not in offer,
                "borrowed an unissued or retired permission")
        request = parent["motion_experiment"]
        grant, initial = parent["grant"], parent["definition"]
        t0 = initial["target"]
        m = t0["meter_motion"]
        _, turn = receipt(request["turn"])
        confirmed = transition(t0["role"], end, start, m, turn, prior)
        value = reading(prior["frame"][-1], m)
        require(previous["completion"] == "confirmed" and previous["event_id"] == grant["event"]
                and previous["sequence"] == grant["sequence"] and grant["before"] == request["turn"]
                and previous["before_ref"] == request["turn"] == service["witness"]
                and {request["seed"], request["turn"], grant["event"]} <= training <= reads
                and initial["action"] == previous["action"] and request["reverse"] == d["action"]
                and digest(initial) == pair["scope"] == grant["scope"] and transition_condition_continuous(previous, turn, prior)
                and t0["destination"] == start and t0["binding"]["point"] == end and t0["role"] == t["role"]
                and t0["signal"] == t["signal"] and confirmed and confirmed["complete"] and value > 2*m["cost"]
                and motion_scene(turn, m) == initial["context"]["scene"] and confirmed["input"] == request["input"],
                "lost the issued target, turn, or inverse")
        expected = dict(version=version, phase="restore_input", request=request, scope=grant["scope"],
                        grant=grant["id"], event=grant["event"], expected=value-m["cost"])
    require(digest(expected) == digest(pair), "changed its frozen obligation")


def register_experiment(row, use):
    intent = (use.get("origin") or {}).get("motion_experiment")
    if intent and use.get("participation") == "dispatch" and intent["phase"] == "validate_return":
        row["motion_experiment"] = intent
