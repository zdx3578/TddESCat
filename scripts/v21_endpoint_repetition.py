"""Rebuild one bounded experiment on a newly observed input to a public permutation."""


def check_repetition(offer, event, prior):
    from scripts.v14_public_validation import check_slot_program, semantic_digest
    from tests.bench.replay_endpoint_predictions import exact_rectangle

    q = offer["endpoint_repetition"]
    try:
        n = len(q["boxes"])
        order, colors, observed = q["target"], q["input"], q["observed"]
        signature = semantic_digest(colors)
        previous = prior["action_input"]
        scope = offer["subject"][4]
        if not (offer["source"] == "endpoint" and offer["reason"] == "test_endpoint_transform"
                and offer["ready"] and offer["endpoint_ready"] and not offer["control"]
                and q["before"] == event["before_ref"] and offer["action"]["id"] == previous["id"]
                and (previous["id"] != 6 or all(previous["data"][k] == offer["action"][k] for k in ("x", "y")))
                and signature == q["signature"] and len(colors) == n and all(type(c) is int for c in colors)
                and 0 < len(observed) < n and len(dict(observed)) == len(observed)
                and signature not in dict(observed) and q["before"] in dict(observed).values()
                and q["program"] is not None and all(type(i) is int for i in order)
                and sorted(order) == list(range(1, n + 1))
                and all(exact_rectangle(prior["frame"][-1], box, c) for box, c in zip(q["boxes"], colors))):
            raise ValueError("Missing the fresh public input of an endpoint test")
        check_slot_program(dict(slot_program=q["program"], supported_here=False),
                           dict(program=q["program"], boxes=q["boxes"], source=list(range(1, n + 1)), target=order))
        changed = next(i for i, j in enumerate(order) if colors[i] != colors[j - 1])
        variable = ["slot", q["boxes"][changed], "final", -1]
        if not (variable == q["variable"] == scope["endpoint_variable"]
                and any(m["definition"] == q["definition"] and m["version"] == q["version"]
                        and m["value"] == colors[order[changed] - 1] for m in scope["models"])):
            raise ValueError("Missing the changed output of an endpoint test")
    except (TypeError, IndexError, KeyError, StopIteration) as exc:
        raise ValueError("Invalid endpoint repetition") from exc


def check_frozen_repetition(choice, trials):
    proof = choice.get("endpoint_repetition")
    if proof is None:
        return
    matches = [t for t in trials if (t["key"], t["version"]) == (proof["definition"], proof["version"])]
    if len(matches) != 1:
        raise ValueError("Test did not freeze a unique endpoint model")
    trial = matches[0]
    expected = trial["expected"]
    if not (trial["signature"] == proof["signature"] and trial["slot_program"] == proof["program"]
            and not trial["supported_here"] and trial["joint_applicable"] and trial["scope"] == "hypothesis"
            and expected["boxes"] == proof["boxes"]
            and expected["known"] == expected["total"] == len(proof["target"])
            and expected["colors"] == [proof["input"][i - 1] for i in proof["target"]]
            and [p["sources"] for p in expected["ports"]] == [[i] for i in proof["target"]]):
        raise ValueError("Dispatched endpoint test changed its predictions or scope")
