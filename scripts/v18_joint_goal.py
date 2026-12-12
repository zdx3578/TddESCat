"""Reconstruct joint output goals from earlier independent final-port checks."""

from collections import defaultdict

from tests.bench.v14_computation_process import action_key
from tests.bench.v14_policy_evidence import projected_command_legal, successor_key
from tests.bench.v14_preimage_evidence import typed_definition


def joint_sources(event, rows, declarations, verified):
    """Keep even conflicting and unread bindings. Only the first identical reading is indexed."""
    from scripts.v14_public_validation import semantic_digest

    seen, qualified = set(), []
    for check in rows:
        observation = check.get("typed_observation")
        if not observation:
            continue
        key = semantic_digest([observation[k] for k in ("model", "port", "interface", "operand", "value")])
        ref = check["query_ref"]
        q = declarations[ref]
        reads = q.get("output_reads") or []
        original = dict(interface=typed_definition(q), operand=q["operand"], value=check["raw_value"],
                        model=q.get("open_owner"), port=q["port"], query=ref, status=check["status"])
        if (original != observation or check["event"] != event["event_id"] or q["query_ref"] != ref
                or q["before_ref"] != event["before_ref"] or q["action"] != event["action"]
                or not q.get("open_owner") or q["holds"] is not True
                or check["status"] not in ("supported", "refuted")):
            raise ValueError("Typed preparation changed an original event or measured output")
        if key in seen:
            continue
        seen.add(key)
        valid = (verified.get(ref) == check["status"] == check["agreement"] == "supported"
                 and check["raw_effect"] is True and check["applicability"] == "applicable"
                 and check["observable"] is True and check["independent"] is True
                 and check["joint_status"] == "established" and q.get("holds") is True and q["guard"] == "proven"
                 and check["phase"] == q["phase"] == -1 and check["window"] == q["window"] == "final"
                 and observation["value"] == q["value"]
                 and bool(reads) and observation["interface"] == reads[0]["definition"])
        origin = {k: q[k] for k in ("definition_version", "channel", "before_ref", "action")}
        qualified.append((observation, origin, valid))
    return qualified


def joint_source_queries(targets, rows, candidate, action, source):
    """Each target needs a unique matching port on the same event and rule."""
    refs = []
    for target in targets:
        matches = [(o, q, valid) for o, q, valid in rows
                   if o["model"] == candidate["rule"] and o["operand"] == target["operand"]
                   and o["interface"] == target["interface"]]
        if len(matches) != 1:
            return []
        observed, q, valid = matches[0]
        port = observed["port"]
        if (not valid or observed["value"] != target["value"] or q["definition_version"] != candidate["mechanism"]
                or q["before_ref"] != source["before"] or q["action"] != action
                or type(port) is not int or not 1 <= port <= len(candidate["bindings"])
                or candidate["bindings"][port-1] != observed["operand"]
                or q["channel"] not in candidate["expected"] or candidate["expected"][q["channel"]] != observed["value"]
                or not isinstance(observed["query"], str) or not observed["query"] or observed["query"] in refs):
            return []
        refs.append(observed["query"])
    return refs


def joint_terminals(complete, branches):
    """No hidden state can choose a different stop decision for an identical visible answer."""
    classes = defaultdict(list)
    for label, eligible in branches:
        classes[label].append(eligible)
    return {label for label, qualifications in classes.items() if complete and all(qualifications)}


def checked_joint_goal(proof, event, prior, receipt, visits, outputs):
    from scripts.v14_public_validation import checked_receipt_successor, semantic_digest

    inputs = proof["projected_inputs"]
    goal = inputs.get("joint_goal")
    if goal is None:
        if any("joint_goal" in edge for row in inputs["bindings"] for edge in row["edges"]):
            raise ValueError("Joint edge lost its original public goal")
        return
    if outputs is None or visits is None:
        raise ValueError("Joint goal without the typed output and receipt ledgers")
    views = {v["id"]: v for v in inputs["views"]}
    preparation = goal["preparation"]
    command = action_key(goal["goal_action"])
    if (goal["relation"] != "public_advancement" or goal["level"] != prior["levels_completed"]
            or goal["outcome_query"] != "level_increased_or_win" or not goal["reads"]
            or preparation["kind"] != "joint_effect_values" or preparation["phase"] != "final"
            or not preparation["rows"] or any(receipt(r)[0]["sequence"] >= event["sequence"] for r in goal["reads"])
            or goal["definition"] != semantic_digest([goal["level"], goal["source_level"], views[1]["actions"],
                                                       goal["goal_action"], preparation, sorted(goal["reads"])])):
        raise ValueError("Joint projection altered its original preparation or cutoff")
    original = [{k: o[k] for k in ("interface", "operand", "value")}
                for o, _, _ in outputs.get(goal["reads"][0], ())
                if o["model"] == preparation["producer"] and o["status"] == "supported"]
    if original != preparation["rows"]:
        raise ValueError("Joint goal no longer describes the outputs of its original producer")
    transitions = {(t["state"], tuple(t["action"])): t for t in proof["transitions"]}
    expected_goals = set()
    for row in inputs["bindings"]:
        state, action = row["state"], row["action"]
        if state in proof["belief"] and state != 1:
            # The factored copies must carry exactly the original edge, including its proof.
            continue
        origin = views[state]
        transition = transitions[state, tuple(action)]
        complete = transition["complete"] and transition["domain"] == "proven" and not transition["failed"]
        branches = []
        for edge in row["edges"]:
            info = edge["joint_goal"]
            target = views[edge["target"]]
            witness = info["witness"]
            sources = []
            if witness is not None:
                if (action_key(witness["action"]) != action or witness["game"] != prior["game_id"]
                        or witness["level"] != goal["level"] or witness["cutoff"] != event["sequence"]
                        or witness["before"] != origin["frame"] or witness["actions"] != origin["actions"]
                        or witness["after"] != target["frame"] or witness["next_actions"] != target["actions"]
                        or origin["shape"] != target["shape"] or witness["history"] != origin["history"]
                        or witness.get("partition") != row.get("partition")):
                    raise ValueError("Joint goal substituted an incoming receipt")
                checked_receipt_successor(witness, witness["action"], event, receipt, visits, allow_partition=True)
                candidates = [c for c in row["candidates"] if
                              c["rule"] == edge["rule"] and c["expected"] == edge["expected"]]
                for link in witness["sources"]:
                    results = [joint_source_queries(preparation["rows"], outputs.get(link["event"], ()),
                                                    c, witness["action"], link) for c in candidates]
                    if not results or any(q != results[0] for q in results):
                        raise ValueError("Ambiguous incoming goal binding")
                    sources.append(dict(**link, queries=results[0]))
            eligible = bool(sources) and all(s["queries"] for s in sources) and projected_command_legal(target, command)
            if (set(info) != {"sources", "eligible", "terminal", "witness"}
                    or info["sources"] != sources or info["eligible"] is not eligible):
                raise ValueError("Joint goal mixed different observations, rules or versions")
            branches.append((successor_key(target), eligible))
        terminal = joint_terminals(complete, branches)
        for edge, (label, _) in zip(row["edges"], branches, strict=True):
            stop = label in terminal
            if edge["joint_goal"]["terminal"] is not stop or (edge["target"] in proof["goal"]) != stop:
                raise ValueError("Joint goal stopped before all visible alternatives were satisfied")
            if stop:
                expected_goals.add(edge["target"])
    if expected_goals != set(proof["goal"]) or expected_goals.intersection(proof["belief"]):
        raise ValueError("Joint goal introduced an unsupported terminal state")
