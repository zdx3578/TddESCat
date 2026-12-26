"""Audit common actions from the exact pre-dispatch domain and public receipts."""
from collections import Counter
from math import comb

from scripts.v21_common_bindings import verify_shared_selection
from scripts.v21_permutation_routes import replay
from scripts.v21_inverse_actions import verify_inverse, verify_purpose
from scripts.v21_source_routes import domain


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def binding(action):
    return [action["id"], action.get("x", -1), action.get("y", -1)]


def controls_without_proposal(arb, previous, continued):
    live = [p for p in arb["candidates"] if p["ready"]]
    exposed = [p for p in live if "common_probe" in p]
    require(len(exposed) <= 1, "A common action cannot buy multiple votes")
    unchanged = [{k: v for k, v in p.items() if k != "common_probe"} for p in live
                 if not (p.get("common_probe") or {}).get("supplied")]
    report = arb.get("common_route")
    require((report is not None) == bool(exposed and unchanged), "Missing common action counterfactual")
    if not report:
        return
    initial, active, revised = domain(arb, unchanged, previous, continued)
    result = replay(revised, unchanged, initial, active, "actual", observed=report["without"])
    require(result == report["without"], "Common action withdrawal changes the original service round")
    for field, key in (("command", "action"), ("question", "question")):
        require(report["changed_" + field] is (result["choice"][key] != arb["choice"][key]),
                "Claimed command or question change does not match the unassisted choice")


def verify_worker(backend, before):
    from tests.bench.v14_program_process import wire_hash

    require(backend["status"] == "completed" and backend["elapsed_ns"] > 0, "Missing worker result")
    scope = backend["scope"]
    require(scope["protocol"] == "compute/v2" and scope["operation"] == "common_experiment"
            and scope["backend_pin"] == backend["pin"] and scope["snapshot"] == before == scope["evidence_cutoff"]
            and isinstance(scope["request_id"], int), "Mismatched worker scope")
    data, answer = backend["input"], backend["result"]
    actions = data["actions"]
    deps = backend["read_dependencies"]
    require(scope["input_digest"] == wire_hash(data) and len(deps) == len(data)
            and {r["field"]: r["sha256"] for r in deps} == {k: wire_hash(v) for k, v in data.items()},
            "Missing or changed worker inputs")
    classes = {tuple(None if x is None else tuple(x) for x in row) for row in data["predictions"]}
    require(len(classes) == answer["classes"] and all(len(r) == len(actions) for r in classes), "Class drift")
    require(len({tuple(a) for a in actions}) == len(actions) == len(data["costs"]) == len(data["changes"]),
            "Repeated or unpriced command")
    timing = answer.get("timing")
    ranks = []
    for i, cost in enumerate(data["costs"]):
        known = [r[i] for r in classes if r[i] is not None]
        # Count distinct continuations within each readout class first.
        within = Counter(known)
        read, follow = (Counter(x[j] for x in known) for j in (0, 1))
        pairs = (comb(len(known), 2) - sum(comb(n, 2) for n in read.values())
                 - sum(comb(n, 2) for n in follow.values()) + sum(comb(n, 2) for n in within.values()))
        require(pairs == answer["separated"][i] and len(classes)-len(known) == answer["unknown"][i],
                "Unmeasured class counted as a separation")
        stable = timing["at"][i] if timing else 0
        ranks.append((cost if data["supported"] else 0, stable if data["supported"] else 0,
                      -pairs, cost, stable, data["changes"][i]))
    tied = [i+1 for i, rank in enumerate(ranks) if rank == min(ranks)]
    require(tied == answer["tied"] and tied[0] == answer["selected"], "Changed worker choice")
    proof = data.get("proof")
    if proof:
        n = len(proof["moves"][0])
        sizes = proof.get("sizes")
        if sizes is None:
            sizes = [len(proof["initial"])]
        require(all(w > 0 for w in sizes) and sum(sizes) == len(proof["initial"]) == len(proof["targets"]),
                "Invalid occupancy classes")

        def canonical(raw):
            result = []
            for width in sizes:
                i = len(result)
                result.extend(sorted(raw[i:i+width]))
            return result

        require(all(sorted(p) == list(range(1, n+1)) for p in proof["moves"]), "Not a bijection")
        require(len(proof["paths"]) == len(answer["traces"]) == len(actions)
                and len(proof["bindings"]) == len(proof["moves"])
                and all(len(path) == len(trace) for path, trace in zip(proof["paths"], answer["traces"]))
                and all(1 <= key <= len(proof["moves"]) for path in proof["paths"] for key in path)
                and all(len(set(s)) == len(s) > 0 and all(1 <= j <= n for j in s)
                        for s in (proof["initial"], proof["targets"])), "Invalid linked control proof")
        for i, path in enumerate(proof["paths"]):
            require(proof["bindings"][path[0]-1] == actions[i] and len(path) == data["costs"][i],
                    "Unbound initial action")
            positions = proof["initial"]
            for step, key in enumerate(path):
                positions = canonical([proof["moves"][key-1][j-1] for j in positions])
                require(positions == answer["traces"][i][step] and
                        (positions == canonical(proof["targets"])) == (step == len(path)-1), "Bad projected path")
        require(timing == verify_inverse(proof, answer["traces"]), "unverified timing")
    else:
        require(answer["traces"] is None and timing is None, "Unmeasured trace without a frozen proof")
    return actions[answer["selected"]-1]


def verify_selection(decision, event, *, history=None):
    ticket = decision.get("adjacent_effect")
    if not ticket or ticket.get("version", 0) < 2:
        return
    control = ticket.get("control")
    arbitration = decision.get("task_arbitration") or {}
    proposals = [p for p in arbitration.get("candidates", []) if "common_probe" in p]
    if not control or control["status"] != "offered":
        require(not proposals, "Uncommitted common proposal")
        return
    require(event["before_ref"] == ticket["before"] == control["before"]
            and control["issued"] == binding(event["action"]) == binding(decision["action"]),
            "Wrong event or issued binding")
    require(verify_worker(control["backend"], ticket["before"]) == control["command"],
            "Proposed command changed after worker judgment")
    require(len(proposals) == 1, "Duplicated or lost proposal")
    option, = proposals
    require(not option["control"] and option["source"] == "intervention"
            and option["reason"] in ("sample_action_alternative", "probe_visible_object", "retest_observed_coordinate")
            and binding(option["action"]) == control["command"] == control["probe"]["command"]
            and option["common_probe"] == control["probe"], "Borrowed control qualification")
    selected = arbitration["choice"].get("common_probe") == control["probe"]
    require(control["matched"] is (control["issued"] == control["command"])
            and control["adopted"] is (selected and control["matched"]), "Unissued action received credit")
    require(set(control["sources"]) <= set(ticket["reads"]), "Missing action dependencies")
    verify_shared_selection(control, option, history)
    if control["plan"]:
        plan = control["plan"]
        if ticket.get("version", 0) >= 4:
            verify_purpose(control)
        require(control["step"] == 1 and plan["origin"] == ticket["before"] and plan["id"] == control["id"],
                "Attempt to replace an initial commitment")
        proof = control["backend"]["input"]["proof"]
        roles = plan["question"].get("components")
        require(proof.get("sizes") == ([len(c["start"]) for c in roles] if roles else None),
                "Worker exchanged unlike roles")
        require(proof["moves"] == plan["moves"] and proof["targets"] == plan["question"]["targets"]
                and proof["initial"] == plan["question"]["start"] and plan["bindings"] == proof["bindings"]
                and plan["path"] == proof["paths"][control["backend"]["result"]["selected"]-1],
                "Worker and solver used different projections")
