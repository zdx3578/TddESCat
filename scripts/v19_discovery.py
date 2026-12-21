"""Recheck delayed questions from public inputs, independently of the planner."""

from scripts.v14_effect_alternatives import outside_confirmation_sources
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, canonical, frame_identity, response_context


def ordered_answer(raw):
    return [canonical([response_context(raw), [frame_identity(f) for f in raw["frame"][:-1]]]),
            raw["state"], False]


def check_suffix_minimum(histories, answers, columns):
    """Recompute the optimum from conflicting row pairs and the claimed upper bound."""
    width = max(map(len, histories))
    chosen = tuple(2 * (c["lag"] - 1) + (c["field"] == "receipt") for c in columns)
    costs = [k // 2 + 1 for k in range(2 * width)]

    def rank(ids):
        return sum(costs[i] for i in ids), len(ids), ids

    def read(row, col):
        return row[col // 2][col % 2] if col // 2 < len(row) else []

    bound = rank(chosen)
    if chosen != tuple(sorted(set(chosen))):
        raise ValueError("Noncanonical ordered suffix columns")
    cuts = set()
    for i, left in enumerate(histories):
        for j in range(i):
            if answers[i] == answers[j]:
                continue
            right = histories[j]
            cut = frozenset(k for k in range(2 * min(width, bound[0])) if read(left, k) != read(right, k))
            if cut.isdisjoint(chosen):
                raise ValueError("Suffix columns do not separate the original conflicting answers")
            cuts.add(cut)
    pending, visited = [()], set()
    while pending:
        ids = pending.pop()
        if ids in visited or rank(ids) >= bound:
            continue
        visited.add(ids)
        missing = [cut for cut in cuts if cut.isdisjoint(ids)]
        if not missing:
            raise ValueError("A cheaper or earlier suffix representation exists")
        pending.extend(tuple(sorted((*ids, k))) for k in min(missing, key=len))


def checked_suffix_prediction(query, before, action, receipt, visits=None):
    """Rebuild both the historical support and the new binding before looking at its answer."""
    material = query["material"]
    width, columns = material["width"], material["selected"]
    version = material["version"]
    if (type(version) is not int or version not in (1, 2) or material["readout"] != "ordered_receipt_state_and_progress"
            or type(width) is not int or width < 1 or (version == 1 and width > 64) or not columns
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

    histories = []

    def binding(ref, reads, *, training=False):
        lead, start, answer = row(ref)
        if (lead["action"]["id"] not in range(1, 7)
                or [response_context(start), action_key(lead["action"]), ordered_answer(answer)[0],
                    response_context(answer)] != material["input"]):
            raise ValueError("Preceding ordered answer changed")
        reads.update((ref, lead["before_ref"]))
        cursor = lead["before_ref"]
        history = []
        visited = {ref}
        while (training and version == 2) or len(history) < width:
            if cursor in visited:
                raise ValueError("Cyclic ordered suffix")
            visited.add(cursor)
            prior, raw = receipt(cursor)
            if not prior["action"]["id"] or (version == 2 and prior["action"]["id"] == 7):
                break
            if not prior["before_ref"]:
                raise ValueError("Missing predecessor in ordered suffix")
            _, previous = receipt(prior["before_ref"])
            if receipt_boundary(prior, previous, raw) != "continuous":
                break
            if version == 2 and (prior["event_id"] != cursor or raw["state"] != "NOT_FINISHED"
                                 or prior["action"]["id"] not in previous["available_actions"]):
                raise ValueError("Invalid ordered suffix predecessor")
            reads.add(cursor)
            history.append([action_key(prior["action"]), ordered_answer(raw)[0]])
            cursor = prior["before_ref"]
        if training:
            histories.append(history)
        return [history[c["lag"]-1][c["field"] == "receipt"] if c["lag"] <= len(history) else []
                for c in columns]

    cases = material["cases"]
    training, table, seen = set(), {}, set()
    cutoff = 0
    for case in cases:
        ref = case["event"]
        target, _, raw = row(ref)
        key = binding(case["lead"], training, training=True)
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
    if version == 2:
        if max(map(len, histories)) != width:
            raise ValueError("Changed the ordered suffix history width")
        check_suffix_minimum(histories, [c["answer"] for c in cases], columns)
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


def checked_suffix_offers(decision, event, receipt, visits, version, registry=None):
    def suffix(p):
        return p.get("reason") in ("test_context_suffix", "test_context_transfer", "test_conditional_history")

    arbitration = decision.get("task_arbitration") or {}
    offers = [p for p in arbitration.get("candidates", ()) if suffix(p)]
    contracts = [c for c in decision.get("question_contracts", ()) if suffix(c)]
    evidence = {}
    if not offers and not contracts:
        return evidence
    served = {p["question"] for p in offers} & set(arbitration["served"])
    if (version not in (1, 2, 3, 4, 5, 6, 7) or decision.get("recursive_discovery_version") != version
            or {c["question"] for c in contracts} != served or len(contracts) != len(served)
            or any(not any(all(c[k] == p[k] for k in ("source", "action", "subject", "question"))
                           for p in offers) for c in contracts)):
        raise ValueError("Unregistered ordered suffix or missing contract")
    for p in offers:
        query = p["subject"][-1]
        if p["reason"] == "test_conditional_history":
            from scripts.v19_conditional_history import checked_history_offer

            if version not in (5, 6, 7):
                raise ValueError("Unregistered conditional test")
            checked_history_offer(p, event["before_ref"], receipt, registry, arbitration["remaining_actions"])
            continue
        if p["reason"] == "test_context_transfer":
            from scripts.v19_context import binding_evidence, checked_prediction
            if (version not in (2, 3, 4, 5, 6, 7) or p["source"] != "relation" or p["control"] is not False
                    or p["question"] != canonical(["relation", ["context_transfer", query["definition"], query["key"]]])):
                raise ValueError("Invalid or unregistered public context experiment")
            checked_prediction(query, event["before_ref"], p["action"], receipt, version=version,
                               service_version=arbitration.get("revision_service_version", 1))
            if "rebound" in query:
                scope = canonical([query["material"]["input"], query["material"]["command"]])
                if (registry or {}).get(scope) != (query["definition"], query["rebound"]):
                    raise ValueError("Rebinding did not come from the last settled definition")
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


def checked_receipt_source(material, event, receipt):
    """Rebuild the complete phase relation, then repeat the lower solver's collisions."""
    from scripts.v14_public_validation import minimal_distinction_cover
    from scripts.v14_public_prefix import receipt_boundary

    _, prior = receipt(event["before_ref"])
    _, after = receipt(event["event_id"])
    source = material["receipt"]
    phase = source["phase"]
    if (type(phase) is not int or not 1 <= phase <= len(after["frame"])
            or material["reads"] != [event["before_ref"]]
            or receipt_boundary(event, prior, after) != "continuous"):
        raise ValueError("Illegal receipt source or phase")
    old = prior["frame"][-1] if phase == 1 else after["frame"][phase-2]
    new = after["frame"][phase-1]
    rows = sorted((x, y, a, b) for y, (r, s) in enumerate(zip(old, new, strict=True))
                  for x, (a, b) in enumerate(zip(r, s, strict=True)) if a != b)
    if not 2 <= len(rows) <= 64:
        raise ValueError("Receipt task outside the declared finite edit domain")
    if material["family"] == "numeric_guard":
        i, fields = source["anchor"], source["fields"]
        if type(i) is not int or not 1 <= i <= len(rows) or fields not in (["x"], ["y"], ["x", "y"]):
            raise ValueError("Invalid anchor or columns")
        anchor = rows[i-1]
        origins = [k for k, r in enumerate(rows, 1) if r[2] == anchor[2] and r[3] != anchor[3]]
        pairs = [[[anchor[j], rows[k-1][j]] for j in ["xy".index(f) for f in fields]] for k in origins]
    else:
        origins, pairs, clauses = [], [], []
        while True:
            key = minimal_distinction_cover(clauses, origins)["selected"]
            positions = {}
            for j, r in enumerate(rows, 1):
                prefix = (r[2:], *(r[k-1] for k in key))
                i = positions.setdefault(prefix, j)
                if i != j:
                    origins.append([i, j])
                    pairs.append([[rows[i-1][k], r[k]] for k in range(2)])
                    clauses.append([k for k in (1, 2) if rows[i-1][k-1] != r[k-1]])
                    break
            else:
                break
    if (pairs != material["pairs"] or origins != [r["source"] for r in material["proof"]["requirements"]]):
        raise ValueError("Discovery solver input differs from the paid public edits")


def checked_discovery_sources(sources, excluded):
    """Replay prior solver traces and their private deletion witnesses."""
    from scripts.v14_public_validation import minimal_distinction_cover
    from tests.bench.v14_computation_process import digest

    blocked = set(excluded)
    families, definitions = set(), set()
    for material in sources:
        family, rows, proof = material["family"], material["pairs"], material["proof"]
        minimum = 1 if family == "numeric_guard" and "receipt" in material else 2
        reads = {material["event"], *material["reads"]}
        if (not reads.isdisjoint(blocked) or family in families or family not in ("numeric_guard", "count_decoder")
                or not rows or len(rows) > 64 or len({len(row) for row in rows}) != 1
                or not minimum <= len(rows[0]) <= 64 or len(proof["selected"]) < minimum):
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


def window_generator(discovery):
    cert = discovery.get("generator") or {}
    if cert.get("version") == 3:
        return cert["active"]["generator"]["body"]


def checked_discovery_window(body):
    """Audit attribution separately from the already reconstructed preservation result."""
    from tests.bench.v14_computation_process import digest

    discovery = body.get("discovery")
    if discovery is None:
        return
    rows = body["interventions"]
    if (type(discovery["version"]) is not int or discovery["version"] not in (1, 2, 3, 4, 5)
            or body["phase"] != "settled" or body["frozen"]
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
    checked_transfers(body["preservation_problems"], discovery["methods"], sources, discovery["version"],
                      generator=window_generator(discovery))


def checked_menu_transfer(body, groups):
    from scripts.v14_public_diagnosis_audit import preservation_problem
    from tests.bench.v14_computation_process import digest
    from scripts.v19_method_order import checked_ablation

    discovery = body["discovery"]
    menu = discovery["menu"]
    refs = {r[k] for r in body["interventions"] for k in ("event", "before")}
    sources = checked_discovery_sources(discovery["sources"], refs)
    from scripts.v14_effect_alternatives import source_group
    blocked = {source_group(groups, k) for k in refs}
    for source in discovery["sources"]:
        cohort = {source_group(groups, k) for k in [source["event"], *source["reads"]]}
        if None in blocked or None in cohort:
            raise ValueError("A method source or held-out window lacks confirmed ancestry")
        if blocked & cohort:
            raise ValueError("The held-out menu and learning sources share a confirmation group")
        blocked.update(cohort)
    targets = []
    for r in body["interventions"]:
        view = r["public_observation"]
        ids = sorted(a for a in view["before"]["available_actions"] if 1 <= a <= 6 and a != r["action"]["id"])
        if (not ids or view["after"]["state"] != "NOT_FINISHED"
                or any(p["changed"] is None for p in view["phases"])):
            continue
        needs = [dict(action=dict(id=a)) for a in ids]
        event, prior = r["event"], r["before"]
        strategies = [dict(event=event, before=prior, group=source_group(groups, event),
                           prior_group=source_group(groups, prior), menu=sorted(view["after"]["available_actions"]))]
        status, cover = preservation_problem(needs, strategies)
        if discovery["version"] >= 4 and len(targets) < len(menu["methods"]):
            status, cover = primary_outcome(status, cover, menu["methods"][len(targets)]["audit"])
        targets.append(dict(cohort=digest(["menu", prior, event]), needs=needs, strategies=strategies,
                            status=status, cover=cover))
    if targets != menu["problems"]:
        raise ValueError("The held-out tasks no longer enumerate the public menus")
    active = (discovery.get("modifier") or {}).get("active") or {}
    checked_transfers(targets, menu["methods"], sources, discovery.get("version", 1),
                      generator=window_generator(discovery), modifier=active.get("program"))
    for lane, methods in ((targets, menu["methods"]), (body["preservation_problems"], discovery["methods"])):
        for target, result in zip(lane, methods, strict=True):
            proof = result["audit"]
            if proof["status"] not in ("not_triggered", "withdrawn") and proof.get("primary") != "base_search":
                checked_ablation(target, proof, discovery["sources"], discovery["version"])


def primary_outcome(status, cover, audit):
    if audit["status"] in ("not_triggered", "verified"):
        return status, cover
    return "pending_method", None


def checked_primary_problem(row, audit, sources, *, generator=None):
    from scripts.v14_public_diagnosis_audit import preservation_problem
    from scripts.v19_method_order import replay_order
    from tests.bench.v14_computation_process import digest

    task = {k: row[k] for k in ("needs", "strategies")}
    status, cover = preservation_problem(**task)
    if (row["status"], row["cover"]) != primary_outcome(status, cover, audit):
        raise ValueError("A non-producing method supplied a preservation result")
    if cover is None:
        if audit != dict(status="not_triggered", reason=status):
            raise ValueError("An unreadable or empty target claimed a primary search")
        return True
    if audit.get("problem") != digest(task):
        raise ValueError("Primary search changed its frozen task")
    if audit["status"] == "withdrawn":
        definition = audit.get("definition")
        method = dict(version=1, programs=[dict(op="different", outer="all", inner="any")], sources=sources)
        actual = digest(method)
        if (len(sources) != 2 or not isinstance(definition, str) or not definition or actual == definition
                or audit != dict(status="withdrawn", reason="changed_definition", method=method,
                                 problem=digest(task), definition=definition, actual=actual,
                                 invalid_sources=[definition], producer=None)):
            raise ValueError("Missing invalidated method identity or spurious output")
        return True
    if len(sources) == 2:
        return False
    grammar = dict(version=1, programs=[dict(op=op, outer="all", inner="any") for op in ("equal", "different")],
                   sources=[])
    replay = replay_order(task, {}, cold=True, version=4, body=generator)
    if (audit.get("primary") != "base_search" or audit["method"] != grammar or audit["definition"] != digest(grammar)
            or "comparison" in audit or "rewrite" in audit or type(audit["elapsed_ns"]) is not int
            or audit["elapsed_ns"] < 0 or audit["producer"] != ("base_search" if replay[0] == "verified" else None)
            or replay != (audit["status"], audit["paths"], audit["executions"], audit["work"])):
        raise ValueError("Base search did not reproduce its original task and cost")
    return True


def checked_transfers(problems, methods, sources, version=1, *, generator=None, modifier=None):
    from tests.bench.v14_computation_process import digest

    for row, result in zip(problems, methods, strict=True):
        audit = result["audit"]
        if row["cohort"] != result["cohort"]:
            raise ValueError("Discovery changed its transfer target")
        if version == 5 and ("execution" in audit) != (audit["status"] not in ("not_triggered", "withdrawn")):
            raise ValueError("Missing or misplaced generator execution")
        if "execution" in audit:
            from scripts.v19_method_order import checked_generator, generator_body

            checked_generator(row, audit, generator or generator_body(), modifier=modifier)
        if version in (4, 5) and checked_primary_problem(row, audit, sources, generator=generator):
            continue
        triggered = bool(len(sources) == 2 and row["needs"] and row["strategies"]
                         and all(s["menu"] is not None for s in row["strategies"]))
        if not triggered:
            if audit["status"] != "not_triggered" or "primary" in audit or "producer" in audit:
                raise ValueError("Claimed a discovery without a readable target")
            continue
        expected = dict(op="different", outer="all", inner="any")
        method = dict(version=1, programs=[expected], sources=sources)
        if audit["method"] != method or audit["definition"] != digest(method):
            raise ValueError("Transferred method changed its sources or quantifiers")
        arms = audit["comparison"]
        reference = arms[2] if len(arms) == 5 else {}
        if version in (2, 3, 4, 5):
            rewritten = "order" in audit.get("rewrite", {})
            primary = "learned_order" if rewritten else "default_order"
            producer = primary if audit["status"] == "verified" else (None if version in (4, 5) else "fallback")
            if rewritten:
                reference = audit["rewrite"]
            if (audit.get("primary") != primary or "producer" not in audit or audit.get("producer") != producer
                    or type(audit.get("elapsed_ns")) is not int or audit["elapsed_ns"] < 0
                    or audit["elapsed_ns"] != reference.get("elapsed_ns")):
                raise ValueError("The measured primary search lost its producer")
        elif "primary" in audit or "producer" in audit:
            raise ValueError("Legacy comparisons cannot claim primary adoption")
        design = [(False, False, False), (False, True, False), (True, False, False),
                  (True, True, False), (True, False, True)]
        if ([(a["method"], a["lower"], a["reverse_order"]) for a in arms] != design
                or any(a["elapsed_ns"] < 0 or a["work"] < 0 or a["executions"] > a["attempts"]
                       or not set(a["transfer"]) <= (set(sources) if a["lower"] else set()) for a in arms)
                or reference["status"] != audit["status"] or reference["work"] != audit["work"]
                or reference.get("attempts", len(reference.get("paths", ()))) != len(audit["paths"])
                or reference["executions"] != audit["executions"]):
            raise ValueError("Invalid transfer comparison or missing control arm")
        if version in (3, 4, 5):
            from scripts.v19_method_order import replay_order

            preferences = {w["field"]: w["preferred"] for w in
                           audit.get("rewrite", {}).get("order", {}).get("material", {}).get("witnesses", ())}
            result = replay_order(row, preferences, version=version, body=generator)
            if result != (audit["status"], audit["paths"], audit["executions"], audit["work"]):
                raise ValueError("Conversion did not restore the original task on all its rows")
            continue
        program = dict(**expected, left=["action", "id"], right=["menu"], quantifier="all", recovery="requirement")
        accepted = [p["program"] for p in audit["paths"] if p["accepted"]]
        if (accepted != ([program] if audit["status"] == "verified" else [])
                or any(p["source"] is not None for p in audit["paths"])
                or any(a["chosen"] != (program if a["status"] == "verified" else None) for a in arms)):
            raise ValueError("Discovery promoted a strategy instead of restoring a requirement")


def discovery_window_report(body, *, checked_answers=None):
    """Summarize only independently reconstructed window records."""
    from collections import Counter

    d = body["discovery"]
    result = dict(learning=d["learning"], sources=[s["event"] for s in d["sources"]])
    for name, tasks, methods in (("control", body["preservation_problems"], d["methods"]),
                                 ("menu", d.get("menu", {}).get("problems", ()), d.get("menu", {}).get("methods", ()))):
        audits = [m["audit"] for m in methods]
        arms = []
        for i in range(5):
            runs = [a["comparison"][i] for a in audits if "comparison" in a]
            if runs:
                arms.append(dict(design=[runs[0][k] for k in ("method", "lower", "reverse_order")],
                                 **{k: sum(r[k] for r in runs) for k in ("work", "executions", "attempts", "elapsed_ns")}))
        rewrites = [a["rewrite"] for a in audits if "rewrite" in a]
        result[name] = dict(tasks=len(tasks), results=dict(Counter(p["status"] for p in tasks)),
                            generation=dict(Counter(a["status"] for a in audits)), comparison=arms,
                            rewrite=dict(Counter(r["status"] for r in rewrites)),
                            same_recovery=sum(r.get("same_result") is True for r in rewrites),
                            rewritten_work=sum(r.get("work", 0) for r in rewrites))
        if d.get("version") in (2, 3, 4, 5):
            result[name].update(producers=dict(Counter(a.get("producer", "not_triggered") for a in audits)),
                                primary_work=sum(a.get("work", 0) for a in audits),
                                primary_elapsed_ns=sum(a.get("elapsed_ns", 0) for a in audits))
    rows = [r.get("discovery") or {} for r in body["interventions"]]
    categories = [r["category"] for r in rows if "category" in r]
    if categories:
        from scripts.v19_action_category import category_report
        result["action_category"] = category_report(categories)
        if checked_answers is None:
            answers = [r["effect_queries"] for r in body["interventions"] if "effect_queries" in r]
        else:
            answers = [checked_answers[r["event"]] for r in body["interventions"] if r["event"] in checked_answers]
        if len(answers) == len(body["interventions"]):
            result["effect_queries"] = dict(per_action=list(map(len, answers)), total=sum(map(len, answers)),
                                            status=dict(Counter(q["status"] for group in answers for q in group)))
    result.update(context_gaps=dict(Counter(g["status"] for r in rows for g in r.get("roles", ())
                                            if g.get("kind") == "context_gap")),
                  joint_plans=dict(Counter(g["family"]["status"] for r in rows for g in r.get("roles", ())
                                           if g.get("kind") == "family_control")),
                  conditional_tests=sum(p["kind"] == "conditional_history" for r in rows for p in r.get("offers", ())),
                  settlements=dict(Counter(s["reason"] for r in rows for s in r.get("settlements", ()))))
    return result


def checked_family_control(row, arbitration, decision=None, *, event=None, receipt=None, samples=None, site_domain=None):
    """Recompute minimax ranks without the runtime's world-tagged graph."""
    from tests.bench.check_real_public import projection_guarantees

    proof = arbitration.get("planning_proofs", {}).get(row["projection"])
    audited = (decision or {}).get("family_audit_version") == 1
    if audited and proof is None:
        proof = decision.get("family_proofs", {}).get(row["projection"])
    if (not proof or canonical(proof) != row["projection"] or not audited and not any(
            (p.get("root_consequence") or {}).get("domain", {}).get("projection") == row["projection"]
            and p["root_consequence"]["domain"]["goal_ref"] == row["goal"]
            for p in arbitration["candidates"])):
        raise ValueError("Family policy is not bound to the original planning domain")
    result = row["family"]
    if (result["scope"] != "declared_model" or not 0 <= result["work"] <= 10000
            or type(result["chosen"]) is not bool or result["elapsed_ns"] < 0):
        raise ValueError("Invalid joint planning audit")
    guarded = "contact_boundary" in proof.get("projected_inputs", {})
    if guarded != ("contact_boundary" in result):
        raise ValueError("Changed the contact obligation or its verification scope")
    if guarded:
        from scripts.v21_contact_boundary import checked_contact_boundary
        if not audited or event is None or receipt is None or samples is None:
            raise ValueError("Unbound contact preparation evidence")
        checked_contact_boundary(proof, row, event, receipt, samples, site_domain)
    wire = {k: v for k, v in proof.items() if k != "projected_inputs"}
    wire["max_work"] = 10000
    root = frozenset(proof["belief"])
    successors, ranks, missing, interrupted = projection_guarantees(wire)
    if audited:
        from scripts.v19_family_audit import check_comparison
        version = decision.get("family_diagnosis_version", 0)
        if type(version) is not int or version not in (0, 1):
            raise ValueError("Unknown common-policy diagnosis version")
        if version or "diagnosis" in result:
            # The root-comparison graph also explores actions after the
            # goal. A terminal policy makes no claim about those successors.
            missing = (missing and ranks.get(root) != 0) or bool(proof.get("projected_inputs", {}).get("frontier"))
        check_comparison(result, proof, successors, ranks, missing, interrupted, require_diagnosis=bool(version))
    if result["status"] != "solved":
        allowed = ("no_policy_in_scope", "incomplete", "uncertified", "work_limit")
        if audited:
            allowed += ("depth_limit",)
        if result["chosen"] or result["status"] not in allowed:
            raise ValueError("An unverified policy was adopted")
        return
    # The full projected inputs and all raw transitions are separately
    # verified by checked_projected_sources. Only the root set varies here.
    if interrupted or root not in ranks or ranks[root] != result["rank"]:
        raise ValueError("Unreconstructed common-policy rank")
    common = set.intersection(*(set(map(tuple, r["actions"])) for r in proof["enabled"] if r["state"] in root))
    costs = []
    if ranks[root]:
        for action in sorted(common, key=repr):
            branches, _ = successors(root, action)
            if not branches:
                continue
            merged = frozenset().union(*branches.values())
            _, pooled, gap, cut = projection_guarantees(dict(wire, belief=list(merged)))
            if cut:
                raise ValueError("Masked family search exceeded its proven budget")
            missing |= gap
            visible = 1 + max(ranks[s] for s in branches.values()) if all(s in ranks for s in branches.values()) else None
            costs.append((action, visible, pooled.get(merged)))
    if result["complete"] and missing:
        raise ValueError("Unknown successors are not a complete family")
    unavailable = "infeasible" if result["complete"] else "unresolved"
    expected = []
    for action, visible, pooled in costs:
        hidden = 1 + pooled if pooled is not None else unavailable
        gain = None
        if result["complete"] and visible is not None:
            gain = hidden-visible if pooled is not None else "enables_completion"
        expected.append(dict(action=list(action), visible=visible or unavailable, hidden=hidden, gain=gain))
    chosen = next((r["action"] for r in expected if r["visible"] == ranks[root]), None)
    if result["front"] != expected or result["command"] != chosen:
        raise ValueError("Family policy changed the common command or its masked continuation")


def checked_discovery_step(decision, check, event, verified, version, bindings=None, receipt=None, registry=None, *, samples=None, site_domain=None):
    """Attribute an opportunity, the chosen command and the paid result separately."""
    from tests.bench.v14_computation_process import digest

    offers = decision.get("discovery_offers", [])
    roles = decision.get("discovery_obligations", [])
    sources = check.get("discovery_sources", [])
    withdrawals = check.get("generation_withdrawals", [])
    basis = (check.get("public_relation_feedback") or {}).get("delayed_history")
    arb = decision.get("task_arbitration") or {}
    programs = [p["question"] for p in arb.get("candidates", ()) if p["reason"] == "test_conditional_history"]
    if len(programs) > 1 or programs != [p["question"] for p in offers if p["kind"] == "conditional_history"]:
        raise ValueError("Conditional history program changed before dispatch")
    if registry is not None:
        registry.pop("conditional_history", None)
    contexts = {}
    for candidate in arb.get("candidates", ()):
        if candidate["reason"] == "test_context_transfer":
            contexts[candidate["question"]] = candidate
    reported = [p["question"] for p in offers if p["kind"] == "context_transfer"]
    if (contexts and version not in (2, 3, 4, 5, 6, 7) or sorted(contexts) != sorted(reported) or set(contexts) != set(bindings or ())):
        raise ValueError("Context discovery omitted or duplicated an actual candidate")
    category = check.get("action_category")
    if "action_category" in check:
        from scripts.v19_action_category import checked_category
        if version not in (5, 6, 7) or receipt is None or not isinstance(category, dict):
            raise ValueError("Unregistered action category")
        checked_category(event, receipt, check, extended=version >= 6)
    service = []
    if decision.get("family_audit_version") == 1:
        from scripts.v19_family_audit import family_ledger
        service = family_ledger(decision, check, event, [r for r in roles if r.get("kind") == "family_control"])
    if not (offers or roles or sources or basis or withdrawals or category):
        return None
    if (version not in (1, 2, 3, 4, 5, 6, 7) or decision.get("recursive_discovery_version") != version
            or offers != check.get("discovery_offers", []) or roles != check.get("discovery_obligations", [])):
        raise ValueError("Discovery changed the frozen candidate list")
    for source in sources:
        material = source["material"]
        if version >= 6 and event["before_ref"] not in material["reads"]:
            raise ValueError("Missing solver input predecessor")
        if "receipt" in material:
            if version not in (4, 5, 6, 7) or receipt is None:
                raise ValueError("Receipt solver evidence requires the recorded public inputs")
            checked_receipt_source(material, event, receipt)
        if (material["event"] != event["event_id"] or digest(material) != source["definition"]
                or checked_discovery_sources([material], ()) != [source["definition"]]):
            raise ValueError("Discovery substituted another solver trace")
    for withdrawal in withdrawals:
        path = withdrawal["path"]
        causes = withdrawal["causes"]
        kept = withdrawal["kept"]
        refs = {path["definition"], path["question"], path["catalog"], *path["sources"], *path["methods"]}
        if (version not in (5, 6, 7) or withdrawal["stage"] not in ("cached", "candidate")
                or digest({k: v for k, v in path.items() if k != "definition"}) != path["definition"]
                or not causes or sorted(set(causes)) != causes or not set(causes) <= refs
                or path["definition"] in kept or len(kept) != len(set(kept))):
            raise ValueError("Changed a withdrawn derivation or the reason for its removal")
    gaps, policies = [], []
    for role in roles:
        if role.get("kind") == "family_control":
            if version not in (4, 5, 6, 7):
                raise ValueError("Unregistered family policy")
            checked_family_control(role, arb, decision, event=event, receipt=receipt, samples=samples, site_domain=site_domain)
            policies.append(role)
            continue
        if role.get("kind") == "context_gap":
            from scripts.v19_context import prefix
            rows = prefix(event["before_ref"], receipt)
            if (version not in (4, 5, 6, 7) or role["before"] != event["before_ref"] or len(rows) < 3
                    or role["reads"] != [r["event"] for r in rows] or role["input"] != rows[-1]["summary"]
                    or not any(r["command"] == role["command"] for r in rows[1:-1])
                    or role["status"] not in ("withdrawn", "new_response", "work_limit", "fixed_conflict",
                                              "insufficient_reads", "ambiguous", "incomplete")):
                raise ValueError("Changed the public basis of a pending context")
            gaps.append(role)
            continue
        probe = role["witness"].get("probe")
        if probe is None:
            continue
        ports, joint = probe["ports"], probe["bindings"]
        if (not ports or not joint or sorted(set(ports)) != ports
                or any(type(i) is not int or not 1 <= i <= len(probe["mixed"]) for i in ports)):
            raise ValueError("Invalid joint role domain")
        if any(len(r) != len(probe["mixed"]) for r in joint):
            raise ValueError("Changed the full binding arity")
        if "deletion" in probe:
            deletion = probe["deletion"]
            if [d["omitted"] for d in deletion] != list(range(1, len(ports)+2)):
                raise ValueError("Joint exclusion omitted a deletion certificate")
            for d in deletion:
                assignment = d["assignment"]
                omitted = d["omitted"] - 2
                if (len(assignment) != len(probe["mixed"]) or (omitted >= 0 and assignment not in joint)
                        or any((assignment[p-1] != probe["mixed"][p-1]) != (k == omitted)
                               for k, p in enumerate(ports))):
                    raise ValueError("Invalid private witness for a retained role port")
        projected = [[r[i-1] for i in ports] for r in joint]
        wanted = [probe["mixed"][i-1] for i in ports]
        if (wanted != probe["requested"] or wanted in projected
                or set(map(canonical, projected)) != set(map(canonical, probe["admissible"]))
                or any(not any(row[:i]+row[i+1:] == wanted[:i]+wanted[i+1:] for row in projected)
                       for i in range(len(ports)))):
            raise ValueError("Joint probe is realizable or contains a redundant port")
    results = []
    uses = []
    history = None
    for p in offers:
        q = p["question"]
        same = p["action"] == event["action"]
        served = same and q in arb["served"]
        selected = same and q == arb["choice"]["question"]
        candidates = [c for c in arb["candidates"] if c["question"] == q and c["action"] == p["action"]]
        if (p["same_command"] != same or p["served"] != served or p["selected"] != selected
                or not candidates or served and q not in verified):
            raise ValueError("Discovery changed the actual dispatch or its settlement")
        if p["kind"] in ("ordered_suffix", "context_transfer", "conditional_history"):
            reason = {"ordered_suffix": "test_context_suffix", "context_transfer": "test_context_transfer",
                      "conditional_history": "test_conditional_history"}[p["kind"]]
            valid = any(c["reason"] == reason and c["subject"][-1]["definition"] == p["definition"]
                        and c["subject"][-1]["reads"] == p["dependencies"] for c in candidates)
        else:
            valid = p["kind"] == "projected_suffix" and any(
                (c.get("projected_distinction") or {}).get("digest") == p["definition"] for c in candidates)
        if not valid:
            raise ValueError("Delayed experiment changed its frozen definition")
        if p["kind"] == "conditional_history":
            from scripts.v19_conditional_history import history_record
            observed = (next(r["observed"] for r in check["question_settlement"]["questions"]
                             if r["question"] == q) if served else None)
            history = history_record(arb, candidates[0], event, verified[q] if served else None, observed)
            if served:
                history["confirmation_group"] = check["coverage"]["confirmation_group"]
            if registry is not None and history["outcome"] == "history_branch_observed":
                ref = event["event_id"]
                registry["conditional_history"] = (p["definition"], observed["next"], ref,
                                                   [*candidates[0]["subject"][-1]["paid"], ref])
        if p["kind"] == "context_transfer":
            proposal = contexts[q]
            if proposal["ready"] != p["ready"] or (selected and not served):
                raise ValueError("Invalid context service or readiness")
            query = proposal["subject"][-1]
            material = query["material"]
            scope = canonical([material["version"], material["span"], material["input"], material["command"]])
            details = dict(bindings[q])
            details["question"] = q
            details.update(ranking_ready=q in arb.get("ranking_ready", arb.get("ready", ())),
                           revision_review=query.get("revision_review", False))
            if served:
                record = check["question_settlement"]["questions"]
                reading = next(r["observed"] for r in record if r["question"] == q)
                details.update(outside=reading["outside"], actual=reading["actual"])
                if "source" in reading:
                    details.update(source=reading["source"], outcome_read=reading["outcome"], review=reading["review"])
            if "rebound" in query:
                details.update(rebound=query["rebound"])
            owner = canonical([material["input"], material["command"]])
            if (registry is not None and served and verified[q][1] == "context_supported"
                    and "rebound" not in query):
                registry[owner] = (query["definition"], dict(cutoff=event["event_id"], reason="context_supported"))
            if served and verified[q][1] in ("context_refuted", "context_measured"):
                from scripts.v19_context import revision_basis, separation_witnesses
                revision = revision_basis(query, event, receipt)
                if registry is not None:
                    registry.pop(owner, None)
                    if reading.get("revision", {}).get("status") == "refined":
                        registry[owner] = (reading["revision"]["definition"],
                                           dict(cutoff=event["event_id"], reason=verified[q][1]))
                diagnostic = dict(status=revision["status"], runtime=reading.get("revision", {}).get("status"))
                if diagnostic["runtime"] == "refined":
                    diagnostic["definition"] = reading["revision"]["definition"]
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
    step = dict(event=event["event_id"], action=event["action"], offers=results,
                role_obligations=len(roles)-len(gaps)-len(policies),
                sources=[s["definition"] for s in sources], history=basis)
    if category is not None:
        step["category"] = category
    if history is not None:
        step["conditional_history"] = history
    if policies:
        step.update(family_control=policies)
    if service:
        step.update(family_service=service)
    if withdrawals:
        step.update(withdrawals=withdrawals)
    if gaps:
        step.update(context_gaps=gaps)
    if uses:
        from scripts.v19_context import rank_dependency, review_priority_dependency
        for use in uses:
            if use["revision_review"] and use["outcome"] != "not_served":
                comparison = review_priority_dependency(arb, use["question"])
                if comparison is not None:
                    use["review_priority"] = comparison
        step.update(contexts=uses, context_ranking=rank_dependency(arb))
        if any(u["selected"] and "rebound" in u for u in uses):
            step.update(rebound_ranking=rank_dependency(arb, rebound_only=True))
    return step
