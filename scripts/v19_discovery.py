"""Recheck delayed questions from public inputs, independently of the planner."""

from scripts.v14_effect_alternatives import outside_confirmation_sources
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, canonical, frame_identity, response_context


def ordered_answer(raw):
    return [canonical([response_context(raw), [frame_identity(f) for f in raw["frame"][:-1]]]),
            raw["state"], False]


def checked_suffix_prediction(query, before, action, receipt, visits=None):
    """Rebuild both the historical support and the new binding before looking at its answer."""
    material = query["material"]
    width, columns = material["width"], material["selected"]
    if (material["version"] != 1 or material["readout"] != "ordered_receipt_state_and_progress"
            or type(width) is not int or not 1 <= width <= 64 or not columns
            or any(type(c["lag"]) is not int or not 1 <= c["lag"] <= width
                   or c["field"] not in ("command", "receipt") for c in columns)
            or query["definition"] != canonical(material) or query["before"] != before
            or material["command"] != action_key(action) or action["id"] not in range(1, 7)
            or len(set(map(canonical, columns))) != len(columns)):
        raise ValueError("Invalid ordered suffix definition")
    current, public = receipt(before)
    if action["id"] not in public["available_actions"] or public["state"] != "NOT_FINISHED":
        raise ValueError("Ordered suffix is outside the current public menu")

    def row(ref):
        event, after = receipt(ref)
        parent = event["before_ref"]
        _, prior = receipt(parent)
        if (event["event_id"] != ref or receipt_boundary(event, prior, after) != "continuous"
                or after["state"] != "NOT_FINISHED" or after["game_id"] != public["game_id"]
                or after["levels_completed"] != public["levels_completed"]
                or event["action"]["id"] not in prior["available_actions"]):
            raise ValueError("Ordered suffix crossed a public boundary")
        return event, prior, after

    def binding(ref, reads):
        lead, start, answer = row(ref)
        if (lead["action"]["id"] not in range(1, 7)
                or [response_context(start), action_key(lead["action"]), ordered_answer(answer)[0],
                    response_context(answer)] != material["input"]):
            raise ValueError("Preceding ordered answer changed")
        reads.update((ref, lead["before_ref"]))
        cursor = lead["before_ref"]
        history = []
        while len(history) < width:
            prior, raw = receipt(cursor)
            if not prior["action"]["id"] or not prior["before_ref"]:
                break
            _, previous = receipt(prior["before_ref"])
            if receipt_boundary(prior, previous, raw) != "continuous":
                break
            reads.add(cursor)
            history.append([action_key(prior["action"]), ordered_answer(raw)[0]])
            cursor = prior["before_ref"]
        return [history[c["lag"]-1][c["field"] == "receipt"] if c["lag"] <= len(history) else []
                for c in columns]

    cases = material["cases"]
    training, table, seen = set(), {}, set()
    cutoff = 0
    for case in cases:
        ref = case["event"]
        target, _, raw = row(ref)
        key = binding(case["lead"], training)
        answer = ordered_answer(raw)
        if (target["action"] != action or target["before_ref"] != case["lead"] or ref in seen
                or case["key"] != key or case["answer"] != answer or table.setdefault(canonical(key), answer) != answer
                or not cutoff < target["sequence"] < current["sequence"]):
            raise ValueError("Invalid source, collision or future evidence in ordered suffix")
        cutoff = target["sequence"]
        training.add(ref)
        seen.add(ref)
    if (len({tuple(v) for v in table.values()}) < 2 or material["cutoff"] != cases[-1]["event"]
            or material["training"] != sorted(training) or before in training):
        raise ValueError("Ordered suffix lacks a source-separated distinction")
    if visits is not None:
        required = set()
        for ref in visits:
            target, _ = receipt(ref)
            if target["action"] != action:
                continue
            lead, answer = receipt(target["before_ref"])
            if not lead["before_ref"] or not lead["action"]["id"]:
                continue
            _, start = receipt(lead["before_ref"])
            if (receipt_boundary(lead, start, answer) == "continuous" and answer["state"] == "NOT_FINISHED"
                    and [response_context(start), action_key(lead["action"]), ordered_answer(answer)[0],
                         response_context(answer)] == material["input"]):
                required.add(ref)
        if seen != required:
            raise ValueError("An ordered suffix omitted a previous public visit")
    reads = training.copy()
    live = binding(before, reads)
    expected = table.get(canonical(live))
    if (live != query["key"] or expected is None or query["expected"] != expected
            or query["reads"] != sorted(reads)):
        raise ValueError("The new prefix does not rebind the frozen suffix")
    return expected


def checked_suffix_offers(decision, event, receipt, visits, version):
    def suffix(p):
        return p.get("reason") in ("test_context_suffix", "test_context_transfer")

    arbitration = decision.get("task_arbitration") or {}
    offers = [p for p in arbitration.get("candidates", ()) if suffix(p)]
    contracts = [c for c in decision.get("question_contracts", ()) if suffix(c)]
    evidence = {}
    if not offers and not contracts:
        return evidence
    served = {p["question"] for p in offers} & set(arbitration["served"])
    if (version not in (1, 2, 3) or decision.get("recursive_discovery_version") != version
            or {c["question"] for c in contracts} != served or len(contracts) != len(served)
            or any(not any(all(c[k] == p[k] for k in ("source", "action", "subject", "question"))
                           for p in offers) for c in contracts)):
        raise ValueError("Unregistered ordered suffix or missing contract")
    for p in offers:
        query = p["subject"][-1]
        if p["reason"] == "test_context_transfer":
            from scripts.v19_context import binding_evidence, checked_prediction
            if (version not in (2, 3) or p["source"] != "relation" or p["control"] is not False
                    or p["question"] != canonical(["relation", ["context_transfer", query["definition"], query["key"]]])):
                raise ValueError("Invalid or unregistered public context experiment")
            checked_prediction(query, event["before_ref"], p["action"], receipt)
            evidence[p["question"]] = binding_evidence(query, receipt, visits)
            continue
        if (p["source"] != "relation" or p["control"] is not False
                or p["question"] != canonical(["relation", ["ordered_suffix", query["definition"], query["key"]]])):
            raise ValueError("Ordered suffix changed its question or claimed control")
        checked_suffix_prediction(query, event["before_ref"], p["action"], receipt, visits)
    return evidence


def checked_suffix_answer(contract, row, event, prior, response, receipt, prediction, groups):
    q = contract["question"]
    question = contract["public_query"]
    query = question["obligation"]
    if (question != dict(kind="ordered_suffix", window="ordered_receipt", question=q, obligation=query)
            or contract["subject"][-1] != query or row.get("public_query") != question
            or prediction["predicted_values"].get("question-"+q) != contract
            or not set(query["reads"]) <= set(prediction["event_reads"])
            or q != canonical(["relation", ["ordered_suffix", query["definition"], query["key"]]])):
        raise ValueError("Ordered suffix was not frozen at its original dispatch")
    expected = checked_suffix_prediction(query, event["before_ref"], event["action"], receipt)
    actual = ordered_answer(response) if receipt_boundary(event, prior, response) == "continuous" else None
    outside = outside_confirmation_sources(groups, event["event_id"], query["material"]["training"])
    if row.get("observed") != dict(definition=query["definition"], actual=actual, outside=outside):
        raise ValueError("Ordered suffix claimed a different receipt or independent source")
    if actual is None:
        return "pending", "suffix_unread"
    if not outside:
        return "resolved", "suffix_training_group"
    return "resolved", "suffix_supported" if actual == expected else "suffix_refuted"


def checked_peer_census(proof, game, census, *, frozen=False):
    from tests.bench.v14_policy_evidence import confirmed_preparation_reads, projected_command_legal

    delayed = proof["delayed"]
    peer = "right" if delayed["side"] == "left" else "left"
    reads = set()
    previous = None
    for step, edge in zip(delayed["future"]["steps"][:-1], delayed["peer"], strict=True):
        source, target = edge["source"], edge["target"]
        label = canonical({k: target[k] for k in ("frame", "shape", "actions")})
        if (previous is not None and previous != source or not projected_command_legal(source, step["action"])
                or source["id"] != step[peer] or edge["action"] != step["action"]
                or target["id"] != step[peer+"_successor"] or [label] != step[peer+"_output"]
                or target["labels"] != [label] or not edge["receipts"]):
            raise ValueError("Competing preparation changed its public prediction")
        reads.update(confirmed_preparation_reads(census, game, proof["level"], source, step["action"],
                                                 [target], frozen=edge["receipts"] if frozen else None))
        previous = target
    return reads


def checked_delayed_route(proof, note, nodes, prior):
    """Every preparation branch must run the registered suffix, in order."""
    from scripts.v14_public_validation import checked_future_abstraction

    delayed = proof["delayed"]
    side, future = delayed["side"], delayed["future"]
    steps = future["steps"]
    if (delayed["version"] != 1 or delayed["readout"] != "final_frame_shape_and_menu"
            or side not in ("left", "right") or len(steps) < 2 or future["distinction"]["kind"] != "output"
            or delayed["start"] != steps[0][side] or proof["target"] != steps[-1][side]
            or any(s["action"][0] == 7 for s in steps) or note["command"] != steps[-1]["action"]):
        raise ValueError("An experimental suffix changed its terminal test")
    checked_future_abstraction(dict(reason="no_public_distinguishing_command", state=steps[0]["left"],
                                    other=steps[0]["right"], query=dict(future=future)), prior)
    peer = "right" if side == "left" else "left"
    versions = future["versions"]
    if any(value is None for value in versions.values()):
        raise ValueError("Missing version for a delayed distinction")
    for which, case in zip((side, peer), note["comparisons"], strict=True):
        terminal = steps[-1]
        if (not case["complete"] or case["state"] != terminal[which]
                or case["versions"] != {k: versions[k] for k in terminal[which+"_reads"]}
                or [canonical(s) for s in case["successors"]] != terminal[which+"_output"]):
            raise ValueError("Delayed comparison changed its original output")
    if "peer" in delayed:
        endpoint = delayed["peer"][-1]["target"]
        comparison = note["comparisons"][1]
        if any(endpoint[k] != comparison[field] for k, field in (
                ("frame", "before"), ("actions", "source_actions"), ("shape", "source_shape"),
                ("history", "history"), ("history_version", "source_history_version"))):
            raise ValueError("Competing preparation did not reach the compared public input")
    suffix = len(steps)-1
    pending, seen = [proof["root"]], set()
    while pending:
        index = pending.pop()
        if index in seen:
            continue
        seen.add(index)
        node = nodes[index]
        if node["rank"] > suffix:
            if any(nodes[b["next"]]["rank"] < suffix for b in node["branches"]):
                raise ValueError("Preparation bypassed the start of the suffix")
            pending.extend(b["next"] for b in node["branches"])
            continue
        if node["rank"] != suffix:
            raise ValueError("A preparation reached the test too early")
        for step in steps[:-1]:
            factored_root = (step[side] == 1 and node["id"] == proof["root"] and len(node["belief"]) > 1
                             and step[peer] not in node["belief"])
            if (node["action"] != step["action"] or len(node["branches"]) != 1
                    or node["branches"][0]["label"] != step[side+"_output"][0]
                    or (node["belief"] != [step[side]] and not factored_root)
                    or any(s["versions"] != {k: versions[k] for k in step[side+"_reads"]} for s in node["scopes"])):
                raise ValueError("Preparation did not execute its frozen suffix")
            node = nodes[node["branches"][0]["next"]]
            if node["belief"] != [step[side+"_successor"]]:
                raise ValueError("Suffix changed its observable posterior")
        if node["action"] is not None:
            raise ValueError("Delayed experiment inserted an extra step")
    return {k for k, v in versions.items() if k == v}


def checked_discovery_sources(sources, excluded):
    """Replay prior solver traces and their private deletion witnesses."""
    from scripts.v14_public_validation import minimal_distinction_cover
    from tests.bench.v14_computation_process import digest

    blocked = set(excluded)
    families, definitions = set(), set()
    for material in sources:
        family, rows, proof = material["family"], material["pairs"], material["proof"]
        reads = {material["event"], *material["reads"]}
        if (not reads.isdisjoint(blocked) or family in families or family not in ("numeric_guard", "count_decoder")
                or not rows or len(rows) > 64 or len({len(row) for row in rows}) != 1
                or not 2 <= len(rows[0]) <= 64 or len(proof["selected"]) < 2):
            raise ValueError("Invalid or overlapping discovery source family")
        clauses = [[i for i, (a, b) in enumerate(row, 1) if a != b] for row in rows]
        origins = [r["source"] for r in proof["requirements"]]
        if (proof["status"] != "covered" or proof != minimal_distinction_cover(clauses, origins)
                or family == "numeric_guard" and any(s not in reads for s in origins if isinstance(s, str))):
            raise ValueError("Source computation lost a deletion or a separating clause")
        blocked.update(reads)
        families.add(family)
        definitions.add(digest(material))
    return sorted(definitions)


def checked_discovery_window(body):
    """Audit attribution separately from the already reconstructed preservation result."""
    from tests.bench.v14_computation_process import digest

    discovery = body.get("discovery")
    if discovery is None:
        return
    rows = body["interventions"]
    if (discovery["version"] != 1 or body["phase"] != "settled" or body["frozen"]
            or len(rows) != len(discovery["obligations"])):
        raise ValueError("Discovery is outside a settled learning window")
    for original, reported in zip(rows, discovery["obligations"], strict=True):
        gaps = [dict(goal=o["goal"], state=o["gap"]["state"], other=o["gap"]["other"],
                     future=o["gap"]["query"]["future"])
                for o in original.get("abstract_query_obligations", ())
                if o["gap"]["reason"] == "no_public_distinguishing_command" and "future" in o["gap"]["query"]]
        if (any(original[k] != reported[k] for k in ("event", "action", "verdict"))
                or reported["observed"] != original.get("discovery") or reported["delayed_gaps"] != gaps):
            raise ValueError("Window dropped a discovery obligation or reassigned an intervention")
    sources = checked_discovery_sources(discovery.get("sources", []), {r["event"] for r in rows})
    if (discovery["learning"] == "generated") != (len(sources) == 2):
        raise ValueError("Insufficient prior source families for a discovery claim")
    for row, result in zip(body["preservation_problems"], discovery["methods"], strict=True):
        audit = result["audit"]
        if row["cohort"] != result["cohort"]:
            raise ValueError("Discovery changed its transfer target")
        triggered = bool(len(sources) == 2 and row["needs"] and row["strategies"]
                         and all(s["menu"] is not None for s in row["strategies"]))
        if not triggered:
            if audit["status"] != "not_triggered":
                raise ValueError("Claimed a discovery without a readable target")
            continue
        expected = dict(op="different", outer="all", inner="any")
        method = dict(version=1, programs=[expected], sources=sources)
        if audit["method"] != method or audit["definition"] != digest(method):
            raise ValueError("Transferred method changed its sources or quantifiers")
        arms = audit["comparison"]
        design = [(False, False, False), (False, True, False), (True, False, False),
                  (True, True, False), (True, False, True)]
        if ([(a["method"], a["lower"], a["reverse_order"]) for a in arms] != design
                or any(a["elapsed_ns"] < 0 or a["work"] < 0 or a["executions"] > a["attempts"]
                       or not set(a["transfer"]) <= (set(sources) if a["lower"] else set()) for a in arms)
                or arms[2]["status"] != audit["status"] or arms[2]["work"] != audit["work"]
                or arms[2]["attempts"] != len(audit["paths"]) or arms[2]["executions"] != audit["executions"]):
            raise ValueError("Invalid transfer comparison or missing control arm")
        program = dict(**expected, left=["action", "id"], right=["menu"], quantifier="all", recovery="requirement")
        accepted = [p["program"] for p in audit["paths"] if p["accepted"]]
        if (accepted != ([program] if audit["status"] == "verified" else [])
                or any(p["source"] is not None for p in audit["paths"])
                or any(a["chosen"] != (program if a["status"] == "verified" else None) for a in arms)):
            raise ValueError("Discovery promoted a strategy instead of restoring a requirement")


def checked_discovery_step(decision, check, event, verified, version, bindings=None, receipt=None):
    """Attribute an opportunity, the chosen command and the paid result separately."""
    from tests.bench.v14_computation_process import digest

    offers = decision.get("discovery_offers", [])
    roles = decision.get("discovery_obligations", [])
    sources = check.get("discovery_sources", [])
    basis = (check.get("public_relation_feedback") or {}).get("delayed_history")
    arb = decision.get("task_arbitration") or {}
    contexts = {}
    for candidate in arb.get("candidates", ()):
        if candidate["reason"] == "test_context_transfer":
            contexts[candidate["question"]] = candidate
    reported = [p["question"] for p in offers if p["kind"] == "context_transfer"]
    if (contexts and version not in (2, 3) or sorted(contexts) != sorted(reported) or set(contexts) != set(bindings or ())):
        raise ValueError("Context discovery omitted or duplicated an actual candidate")
    if not (offers or roles or sources or basis):
        return None
    if (version not in (1, 2, 3) or decision.get("recursive_discovery_version") != version
            or offers != check.get("discovery_offers", []) or roles != check.get("discovery_obligations", [])):
        raise ValueError("Discovery changed the frozen candidate list")
    for source in sources:
        material = source["material"]
        if (material["event"] != event["event_id"] or digest(material) != source["definition"]
                or checked_discovery_sources([material], ()) != [source["definition"]]):
            raise ValueError("Discovery substituted another solver trace")
    for role in roles:
        probe = role["witness"].get("probe")
        if probe is None:
            continue
        ports, bindings = probe["ports"], probe["bindings"]
        if (not ports or not bindings or sorted(set(ports)) != ports
                or any(type(i) is not int or not 1 <= i <= len(probe["mixed"]) for i in ports)):
            raise ValueError("Invalid joint role domain")
        projected = [[r[i-1] for i in ports] for r in bindings]
        wanted = [probe["mixed"][i-1] for i in ports]
        if (wanted != probe["requested"] or wanted in projected
                or set(map(canonical, projected)) != set(map(canonical, probe["admissible"]))
                or any(not any(row[:i]+row[i+1:] == wanted[:i]+wanted[i+1:] for row in projected)
                       for i in range(len(ports)))):
            raise ValueError("Joint probe is realizable or contains a redundant port")
    results = []
    uses = []
    for p in offers:
        q = p["question"]
        same = p["action"] == event["action"]
        served = same and q in arb["served"]
        selected = same and q == arb["choice"]["question"]
        candidates = [c for c in arb["candidates"] if c["question"] == q and c["action"] == p["action"]]
        if (p["same_command"] != same or p["served"] != served or p["selected"] != selected
                or not candidates or served and q not in verified):
            raise ValueError("Discovery changed the actual dispatch or its settlement")
        if p["kind"] in ("ordered_suffix", "context_transfer"):
            reason = "test_context_suffix" if p["kind"] == "ordered_suffix" else "test_context_transfer"
            valid = any(c["reason"] == reason and c["subject"][-1]["definition"] == p["definition"]
                        and c["subject"][-1]["reads"] == p["dependencies"] for c in candidates)
        else:
            valid = p["kind"] == "projected_suffix" and any(
                (c.get("projected_distinction") or {}).get("digest") == p["definition"] for c in candidates)
        if not valid:
            raise ValueError("Delayed experiment changed its frozen definition")
        if p["kind"] == "context_transfer":
            proposal = contexts[q]
            if proposal["ready"] != p["ready"] or (selected and not served):
                raise ValueError("Invalid context service or readiness")
            query = proposal["subject"][-1]
            material = query["material"]
            scope = canonical([material["version"], material["span"], material["input"], material["command"]])
            details = dict(bindings[q])
            if served and verified[q][1] == "context_refuted":
                from scripts.v19_context import revision_basis, separation_witnesses
                revision = revision_basis(query, event, receipt)
                record = (check["question_settlement"] or {})["questions"]
                reading = next(r["observed"] for r in record if r["question"] == q)
                diagnostic = dict(status=revision["status"], runtime=reading.get("revision", {}).get("status"))
                if revision["status"] == "refined":
                    diagnostic.update(selected=revision["material"]["selected"],
                                      deletion=separation_witnesses(revision["material"]))
                details.update(post_receipt=diagnostic)
            uses.append(dict(scope=scope, definition=p["definition"], before=query["before"], **details,
                             binding=canonical([scope, material["selected"], query["key"]]),
                             command=material["command"], expected=query["expected"],
                             columns=material["selected"], training_cases=len(material["cases"]),
                             selected=selected, outcome=verified[q][1] if served else "not_served"))
        results.append(dict(**p, settlement=verified[q] if served else None))
    if basis:
        if basis.get("cutoff", (basis.get("material") or {}).get("cutoff")) != event["event_id"]:
            raise ValueError("Suffix refinement changed its cutoff")
        if basis["status"] == "proposed" and canonical(basis["material"]) != basis["definition"]:
            raise ValueError("Changed suffix definition")
    step = dict(event=event["event_id"], action=event["action"], offers=results, role_obligations=len(roles),
                sources=[s["definition"] for s in sources], history=basis)
    if uses:
        from scripts.v19_context import rank_dependency
        step.update(contexts=uses, context_ranking=rank_dependency(arb))
    return step
