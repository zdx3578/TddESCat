"""Independent arithmetic and missing-evidence checks for confirmed question receipts."""


def unbound_base_reason(reason):
    # The producer joins a sorted set. Arbitrary substrings or duplicated reasons
    # must not create a settlement for an unrecognised request.
    if reason in ("click_role_unproved", "competing_predictions"):
        return True
    parts = reason.split(",")
    causes = set(parts)
    # These are failed qualifications of distinct candidate mechanisms.
    # They may coexist on a single unbound action. The offer, command,
    # lack of queries and lack of control are checked separately.
    missing = {"incomplete_effect_binding", "competing_measurement_successors", "unresolved_condition",
               "unqualified_joint_effects", "unverified_competing_binding"}
    return (parts == sorted(causes) and not causes.isdisjoint(missing)
            and causes <= missing | {"learned_condition_unknown", "entry_colors_out_of_scope"})


def _translated_support(effect, tables):
    """Only a unique departure and arrival of the very same shape can be paired."""
    from tests.bench.v14_numeric_process import shape

    start = effect["before"]
    cells = (*start, *effect["after"], *effect["changed"], effect["values"])
    if (not start or any(type(v) is not int for cell in cells for v in cell)
            or any(len(cell) != 3 for cell in start)
            or any(type(n) is not int for n in effect["context"].values())):
        raise ValueError("Invalid displacement or component cells")
    color = start[0][2]
    key = shape(color, [(x, y) for x, y, _ in start])
    old, new = (t.get(key, set()) for t in tables)
    if len(old - new) != 1 or len(new - old) != 1:
        return None
    a, b = next(iter(old - new)), next(iter(new - old))
    if a & b:
        return None
    dx, dy = (v-u for u, v in zip(min(a), min(b), strict=True))
    if (start != [[x, y, color] for x, y in sorted(a)]
            or effect["after"] != [[x, y, color] for x, y in sorted(b)]
            or effect["values"] != [dx, dy] or sorted(map(list, a | b)) != effect["changed"]
            or effect["context"] != dict(unmatched_before=1, stationary=len(old)-1)):
        raise ValueError("Translation differs from the original component pair")
    return a | b


def _recolored_support(effect, tables):
    """Only the same complete, stationary component may account for a pigment change."""
    old, new = effect["before"], effect["after"]
    if (not old or len(old) != len(new) or effect["context"] != {}
            or any(len(cell) != 3 or any(type(v) is not int for v in cell) for cell in (*old, *new))
            or any(type(v) is not int for v in effect["values"])
            or any(len(p) != 2 or any(type(v) is not int for v in p) for p in effect["changed"])):
        raise ValueError("Malformed component recoloring")
    from tests.bench.v14_numeric_process import shape

    points = frozenset((x, y) for x, y, _ in old)
    colors = [old[0][2], new[0][2]]
    if (len(points) != len(old) or colors[0] == colors[1] or effect["values"] != colors
            or effect["changed"] != sorted(map(list, points))
            or any(cells != [[x, y, color] for x, y in sorted(points)]
                   or points not in table.get(shape(color, points), ())
                   for table, color, cells in zip(tables, colors, (old, new), strict=True))):
        raise ValueError("Pigment effect differs from a complete stationary component")
    return points


def count_residual(evidence, event, prior, response, groups):
    """Prove the uncovered pixels once, after counts, translations and recolorings.

    For this proof both endpoints must have a changed component in its entirety
    for every claimed departure or arrival. An outline that merely shrank cannot
    justify counting a disappearance. Leave other interpretations to other readers.
    """
    from tests.bench.v14_numeric_process import shape

    if (not evidence or not evidence.get("residual") or evidence.get("complete") is not True
            or evidence["alternatives"] or evidence["live_meters"] or evidence["uncertain_meters"]
            or evidence["public_delta"] or any(e["family"] not in ("count", "translation", "pigment") for e in evidence["effects"])):
        return False
    if (evidence["action"] != event["action"] or evidence["before_ref"] != event["before_ref"]
            or evidence["event_ref"] != event["event_id"]):
        raise ValueError("Count residual belongs to a different event")
    before, after = prior["frame"][-1], response["frame"][-1]
    changed = {(x, y) for y, (a, b) in enumerate(zip(before, after, strict=True))
               for x, (u, v) in enumerate(zip(a, b, strict=True)) if u != v}
    whole = set()
    tables = []
    for index in (-1, len(response["frame"]) - 1):
        table = {}
        for color, cells in groups(index):
            if cells <= changed:
                whole.update(cells)
            table.setdefault(shape(color, cells), set()).add(cells)
        tables.append(table)
    residual = changed - whole
    if (not residual or sorted(map(list, residual)) != evidence["residual"]
            or any(type(v) is not int for cell in evidence["residual"] for v in cell)):
        return False
    covered = set()
    assigned = set()
    for effect in evidence["effects"]:
        if effect["family"] in ("translation", "pigment"):
            pair = (_translated_support(effect, tables) if effect["family"] == "translation"
                    else _recolored_support(effect, tables))
            if not pair or not pair <= changed or not covered.isdisjoint(pair):
                return False
            assigned.update(pair)
            covered.update(pair)
            continue
        context = effect["context"]
        if context["domain"] != dict(exclusions=[], include_displays=False):
            return False
        template = tuple(map(tuple, context["prototype"]))
        old, new = (t.get(template, set()) for t in tables)
        delta = len(new) - len(old)
        affected = set().union(*(old ^ new))
        if (not delta or effect["values"] != [delta] or not affected <= changed
                or context["before_count"] != len(old) or context["after_count"] != len(new)
                or sorted(map(list, affected)) != effect["changed"]):
            raise ValueError("Count coverage disagrees with the original whole components")
        if not assigned.isdisjoint(affected):
            return False
        covered.update(affected)
    return covered == whole


def check_numeric_identity(q, pre, row, event, scope_keys, reads):
    fields = ("definition_version", "semantic_digest", "context", "qualification", "channel", "phase", "window")
    if (any(pre[k] != q[k] for k in (*fields, "before_ref", "port", "guard", "holds", "semantics", "value"))
            or any(row[k] != q[k] for k in (*fields, "definition", "query_ref"))
            or not q["reads"] or not set(q["reads"]) <= reads
            or q["before_ref"] != event["before_ref"] or row["event"] != event["event_id"]
            or q["window"] != "final" or q["phase"] != -1
            or "claim-" + q["query_ref"] not in scope_keys):
        raise ValueError("Numeric question changed its frozen sources, time or identity")


def check_numeric_receipt(q, pre, row, event, scope_keys, reads):
    """Only an independent port can receive a measured scalar vote."""
    check_numeric_identity(q, pre, row, event, scope_keys, reads)
    if row["independent"] is not True:
        raise ValueError("Numeric vote lacks an independent port")


def count_owner(q):
    return q["definition_version"], q["semantic_digest"], q["context"]


def joint_count_owners(queries):
    # Many qualifications can alias a single port. A frozen sibling port
    # is evidence of a joint model. The number of declarations is not.
    return {count_owner(q) for q in queries if type(q.get("port")) is int and q["port"] > 1}


def counterexample_ports(queries, contracts, frozen, event, scope_keys, reads, before, after):
    """Reconstruct contrary public observations per joint source.

    Qualifications can repeat the same physical port. Keep its port number
    so that it cannot certify a missing reading of that very port.
    """
    from scripts.v14_public_validation import PublicPortReads

    requested = {count_owner(queries[r["query_ref"]]) for r in contracts
                 if r.get("joint_status") == "refuted" and r.get("observation_reason") == "local_receipt_incomplete"
                 and queries[r["query_ref"]].get("numeric_scope")}
    if not requested:
        return {}
    images = PublicPortReads(before, after)
    found = {}
    for r in contracts:
        if (r.get("joint_status") != "refuted" or r.get("observable") is not True
                or r.get("observation_reason") != "observed" or r.get("raw_effect") is not False):
            continue
        q = queries[r["query_ref"]]
        owner = count_owner(q)
        if (owner not in requested or q.get("joint_prediction") is not None
                or q["guard"] != "proven" or q["holds"] is not True or q["value"] is None
                or not q["channel"].startswith(("translation-", "pigment-"))):
            continue
        check_numeric_identity(q, frozen["claim-"+q["query_ref"]], r, event, scope_keys, reads)
        if (q["action"] != event["action"] or type(q["port"]) is not int or q["port"] < 1
                or r["actual"] != r["raw_value"] or r["raw_value"] == q["value"]
                or r["applicability"] != "applicable" or type(r["independent"]) is not bool
                or r["agreement"] != r["status"]
                or r["status"] != ("refuted" if r["independent"] else "unknown")):
            raise ValueError("Invalid joint counterexample port")
        witness = images.read(q, r)
        if not witness:
            continue
        x, y = (min(c[i] for c in witness["support"]) for i in range(2))
        family = q["channel"].split("-", 1)[0]
        if q["channel"] != f"{family}-{x}-{y}":
            raise ValueError("Joint counterexample moved its component")
        found.setdefault(owner, {}).setdefault(q["port"], set()).add(q["query_ref"])
    return found


def checked_missing_count(q, pre, row, event, scope_keys, reads, scope, joint, counterexamples=None):
    """A dependent port can remain pending, but cannot acquire a measurement."""
    if not missing_count(q, row, scope, counterexamples):
        return None
    check_numeric_identity(q, pre, row, event, scope_keys, reads)
    bound = q["source_slice"] is not None and q["binding"] is not None
    if row["independent"] is not (bound or count_owner(q) not in joint):
        raise ValueError("Incomplete count changed its joint port or binding")
    return "unknown"


def missing_count(q, row, scope, counterexamples=None):
    """A visible raw count alone cannot settle a non-display local count query."""
    if (scope["family"] != "count" or scope["source"]["include_displays"] is not False
            or row.get("observation_reason") != "local_receipt_incomplete"):
        return False
    applicable = q["guard"] == "proven" and q["holds"] is True
    negative = q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
    if not (applicable or negative):
        return False
    expected = "unresolved"
    if counterexamples:
        siblings = counterexamples.get(count_owner(q), {})
        if any(port != q["port"] and refs for port, refs in siblings.items()):
            expected = "refuted"
    if (row["observable"] is not False or row["joint_status"] != expected
            or row["status"] != "unknown" or row["agreement"] != "unknown"
            or row["applicability"] != ("applicable" if applicable else "inapplicable")
            or any(row[k] is not None for k in ("actual", "raw_value", "raw_effect"))):
        raise ValueError("An incomplete count receipt acquired a measurement")
    return True


def measured_base(q, row, raw):
    """A vote for the requested numeric port only. It grants no model qualification."""
    if (type(raw) is not int or type(q["value"]) is not int or q["guard"] != "proven"
            or q["holds"] is not True or row["observable"] is not True or row["observation_reason"] != "observed"
            or row["applicability"] != "applicable" or type(row["actual"]) is not int or row["actual"] != raw
            or type(row["raw_value"]) is not int or row["raw_value"] != raw
            or row["raw_effect"] is not (raw == q["value"])):
        raise ValueError("Published base output lacks its original numeric observation")
    status = "supported" if raw == q["value"] else "refuted"
    if row["agreement"] != status or row["status"] != status:
        raise ValueError("Published base output disagrees with its observed value")
    return status


def _unbound_offer(contract, decision, event, prediction):
    from scripts.v14_public_validation import semantic_digest

    action = event["action"]
    subject = contract["subject"]
    reason = contract["reason"]
    keys = {"source", "reason", "subject", "action", "question", "before_ref", "queries", "model"}
    if reason == "revise_failed_trace" and "revision_input" in contract:
        keys.add("revision_input")
    if (contract["source"] != "relation" or not isinstance(subject, list)
            or len(subject) != 5 or subject[2] != []
            or (not subject[3] and reason not in ("revise_failed_trace", "test_preparation_omission"))
            or contract.get("model") is not None or set(contract) != keys):
        return None
    command = [action["id"], action.get("x", -1), action.get("y", -1)]
    # ActionAgenda projects the obligation onto the question domain. Two
    # offers can share a paid command and the same tests while only one
    # requests a comparison of still unverified roles.
    fields = []
    obligation = subject[4]
    if reason == "revise_failed_trace":
        if not isinstance(obligation, dict) or "first" not in obligation:
            raise ValueError("Missing original command of the failed trace")
        fields.append(["first", obligation["first"]])
    if reason == "test_preparation_omission":
        if not isinstance(obligation, dict) or not {"producer", "relation"} <= obligation.keys():
            raise ValueError("Missing original writer of the omitted preparation")
        fields.extend([[name, obligation[name]] for name in ("producer", "relation")])
    if reason == "test_concrete_effect" and obligation is not None:
        if (action["id"] == 6 or not isinstance(obligation, dict)
                or set(obligation) != {"comparison", "producers"}
                or obligation["comparison"] != "distinguish_moving_roles"
                or not isinstance(obligation["producers"], list) or not obligation["producers"]
                or not isinstance(subject[3], list)
                or any(not isinstance(p, str) or p not in subject[3] for p in obligation["producers"])):
            raise ValueError("Unbound comparison lacks its own tested producers")
        fields.append(["producers", obligation["producers"]])
    domain = [reason, command, [], subject[3], fields, None, None]
    key = semantic_digest(["relation", domain])
    arbitration = decision["task_arbitration"]
    offers = [p for p in arbitration["candidates"] if p["question"] == key]
    if (subject[:2] != [reason, command] or not isinstance(subject[3], list)
            or any(not isinstance(k, str) or len(k) != 64 for k in subject[3])
            or subject[3] != sorted(set(subject[3])) or contract["question"] != key
            or contract["before_ref"] != event["before_ref"] or key not in arbitration["served"]
            or contract["action"] != action or prediction["predicted_values"].get("question-" + key) != contract
            or not offers or (len(offers) != 1 and (
                reason not in ("test_preparation_omission", "revise_failed_trace")
                or any(semantic_digest(o) != semantic_digest(offers[0]) for o in offers[1:])))
            or offers[0]["control"] is not False or offers[0]["ready"] is not True
            or "scientific_question" in offers[0] or any(offers[0][k] != contract[k] for k in
                                                       ("source", "reason", "subject", "action"))):
        raise ValueError("Unbound relation probe differs from the paid command or frozen producer")
    return key


def _own_transitions(contract, task, prediction, event, endpoints):
    """The selected task owns its full port set, even when it has no competing model."""
    subject = contract["subject"]
    if (task["action"] != event["action"] or task.get("obligation") != subject[4]
            or subject[3] != sorted({r["producer"] for r in task["contracts"]})
            or not set(task["reads"]) <= set(prediction["event_reads"])):
        raise ValueError("Relation task changed the paid command, producer or obligations")
    ports = {}
    for t in task["transitions"]:
        for q in t["query_refs"]:
            ref = q["query_ref"]
            if ref in ports or q["before_ref"] != event["before_ref"]:
                raise ValueError("Duplicate or stale transition port")
            ports[ref] = (t["key"], t["version"], q["window"], q["phase"], q["context"])
    if not ports or contract["queries"] != sorted(ports):
        raise ValueError("Relation did not freeze all its transition ports")
    for ref, binding in ports.items():
        port = endpoints.get(ref)
        if port is None:
            return False
        if binding != tuple(port[k] for k in ("key", "version", "window", "phase", "context")):
            raise ValueError("Relation borrowed a different transition measurement")
    return True


def pending_observed_relation(contract, decision, event, prediction, prior, receipt, check_at, endpoints=None):
    """An older producer can motivate a replay. It cannot settle the current question."""
    from tests.bench.v14_computation_process import response_context

    if (contract["reason"] != "establish_observed_relation"
            or receipt is None or check_at is None or decision.get("coverage_predecessor_version") != 1):
        return None
    key = _unbound_offer(contract, decision, event, prediction)
    task = decision.get("public_relation_task") or {}
    selected = task.get("intent") == contract["reason"]
    if (key is None or selected != bool(contract["queries"])
            or any(p.get("question") == key for p in decision["adopted_proofs"])):
        return None
    if selected and not _own_transitions(contract, task, prediction, event, endpoints or {}):
        return None
    _, command, _, producers, obligation = contract["subject"]
    if not isinstance(obligation, dict) or set(obligation) != {"prior", "route"}:
        raise ValueError("Missing observed relation replay obligation")
    source = obligation["prior"]
    reads = prediction["event_reads"]
    if source not in reads or source == event["event_id"]:
        raise ValueError("Relation replay did not read the earlier intervention")
    old, after = receipt(source)
    before = old["before_ref"]
    if (old["event_id"] != source or old["sequence"] >= event["sequence"] or old["action"] != event["action"]
            or before not in reads or after["state"] != "NOT_FINISHED" or after["game_id"] != prior["game_id"]):
        raise ValueError("Relation replay changed the earlier action or its temporal scope")
    # CoverageHistory.consume has already verified the live pre-action suffix, including
    # reset boundaries, against the original actions and intermediate frames.
    coverage = decision["context_coverage"]
    context = response_context(prior)
    original, raw = receipt(before)
    if (original["event_id"] != before or original["sequence"] >= old["sequence"]
            or raw["game_id"] != prior["game_id"] or response_context(raw) != context
            or coverage["context"] != context
            or obligation["route"] != [context, coverage["history"]["value"], command]):
        raise ValueError("Observed relation replay has a different public context or suffix")
    feedback = check_at(source)["public_relation_feedback"]
    if (feedback["event"] != source or feedback["before"] != before or feedback["context"] != context
            or (feedback["producer"] or {}).get("key") not in producers):
        raise ValueError("Observed relation lacks its original producer")
    return "pending", "requires_further_evidence" if selected else "needs_observation"


def pending_preparation_omission(contract, decision, check, event, prediction, prior, response,
                                  receipt, check_at, endpoints, history):
    """Verify a historical contrast. Neither the contrast nor a co-served vote proves causation."""
    from tests.bench.v14_computation_process import response_context
    from tests.bench.v14_numeric_process import digest

    task = decision.get("public_relation_task") or {}
    if (history is None or receipt is None or check_at is None or decision.get("coverage_predecessor_version") != 1
            or task.get("intent") != "test_preparation_omission" or not contract["queries"]):
        return None
    key = _unbound_offer(contract, decision, event, prediction)
    if (key is None or any(p.get("question") == key for p in decision["adopted_proofs"])
            or not _own_transitions(contract, task, prediction, event, endpoints)):
        return None
    trial = task["obligation"]
    # The index derives the exact wire, including all outside pixel runs
    # and alternative writers, on the earlier consumer's real prefix.
    if history.closed_omission is None:
        return None
    current, index, expected = history.closed_omission
    if (current.event != event["event_id"] or current.before != event["before_ref"]
            or current.context != response_context(prior) or decision["context_coverage"]["context"] != current.context
            or list(current.action) != contract["subject"][1] or digest(trial) != expected):
        raise ValueError("Omission service changed the pre-existing trial")
    baseline = history.rows[index]
    command = event["action"]
    consumed, actual = receipt(baseline.event)
    before, source = receipt(baseline.before)
    if (consumed["event_id"] != baseline.event or consumed["before_ref"] != baseline.before
            or before["event_id"] != baseline.before or consumed["action"] != command
            or baseline.action != current.action or response_context(source) != baseline.context
            or any(source[k] != prior[k] for k in ("game_id", "guid", "levels_completed"))):
        raise ValueError("Omission service moved its original comparison")
    edges = []
    needed = set()
    for fact in trial["candidates"]:
        writer = history.rows[fact["writer"]]
        refs = [writer.before, writer.event]
        if current.previous:
            refs.append(history.rows[current.previous].event)
        refs.extend([baseline.before, baseline.event])
        reads = list(dict.fromkeys(refs))
        needed.update(reads)
        edges.append(dict(fact, writer_event=writer.event, kind="role_support", input_port=0,
                          action=None, comparison=0, tested_producer=None, usage="omission_test",
                          since=fact["writer"], through=fact["writer"], reads=reads,
                          scope="historical_contrast", baseline=baseline.event))
    supplied = [e for e in task["fact_reads"] if e["usage"] != "dispatch_legality"]
    if not edges or digest(supplied) != digest(edges) or not needed.issubset(task["reads"]):
        raise ValueError("Omission did not read its historical writers and consumer")

    def signature(e, report):
        record = report["evidence"]
        if (record["action"] != command or record["event_ref"] != e["event_id"]
                or record["before_ref"] != e["before_ref"]):
            raise ValueError("Contrast borrowed another event's effects")
        return [[part[k] for k in ("family", "before", "after", "values")] for part in record["effects"]]

    earlier = signature(consumed, check_at(baseline.event))
    result = signature(event, check)
    advanced = response["levels_completed"] > prior["levels_completed"]
    same = (advanced == (actual["levels_completed"] > source["levels_completed"])
            and actual["state"] == response["state"]
            and (advanced or response["state"] != "NOT_FINISHED" or result == earlier))
    unchanged = (all(response[k] == prior[k] for k in ("levels_completed", "state", "available_actions"))
                 and all(frame == prior["frame"][-1] for frame in response["frame"]))
    observation = "changed_to_no_effect" if unchanged else "same_response" if same else "different_response"
    expected = dict(status=observation, writer=trial["writer"], consumer=baseline.event, baseline_effects=len(earlier),
                    candidates=trial["candidates"], uncontrolled=trial["uncontrolled"], isolated=trial["isolated"],
                    scope="observed_context")
    relation = check["public_relation_feedback"]
    feedback = relation["feedback"]
    status = dict(intent=task["intent"], result="observed", state=response["state"], advanced=advanced, tests=[])
    if (relation["event"] != current.event or relation["before"] != current.before or relation["context"] != current.context
            or digest(relation["fact_flow"]["confirmed_task"]) != digest(status)
            or any(feedback[k] != status[k] for k in ("intent", "result", "tests"))
            or digest(feedback.get("omission")) != digest(expected)):
        raise ValueError("Omission observation does not match its ordered public effects")
    return "pending", "requires_further_evidence"


def pending_revision(contract, decision, event, prediction, prior, receipt, check_at, endpoints):
    """A failed attempt motivates a new question. It supplies no causal answer."""
    from tests.bench.v14_computation_process import response_context

    task = decision.get("public_relation_task") or {}
    if (contract["reason"] != "revise_failed_trace" or receipt is None or check_at is None
            or decision.get("coverage_predecessor_version") != 1):
        return None
    selected = task.get("intent") == contract["reason"]
    key = _unbound_offer(contract, decision, event, prediction)
    if key is None or any(p.get("question") == key for p in decision["adopted_proofs"]):
        return None
    if selected:
        if "revision_input" in contract:
            raise ValueError("Selected revision claimed a co-served reading")
        if not contract["queries"] or not _own_transitions(contract, task, prediction, event, endpoints):
            return None
    elif contract["queries"] or contract["subject"][3] or (task and task["action"] != event["action"]):
        raise ValueError("Co-served revision borrowed another task's endpoints")
    obligation = contract["subject"][4]
    if (set(obligation) != {"event", "initial", "first", "level", "attempt", "attribution", "role",
                            "prefix", "experiment_path", "cursor"} or obligation["attribution"] != "unresolved"
            or any(type(obligation[k]) is not int for k in ("level", "attempt", "cursor"))
            or type(obligation["first"]) is not list or any(type(k) is not int for k in obligation["first"])
            or obligation["prefix"] != [] or obligation["experiment_path"] != [] or obligation["cursor"] != 1):
        return None
    end = obligation["event"]
    # A legacy co-served contract names its motive in the signed subject.
    # It has no paid transition and makes no claim of having read one.
    if "revision_input" in contract and (contract["revision_input"] != end or prediction["event_reads"].count(end) != 1):
        raise ValueError("Unbound revision input")
    if (selected and end not in task["reads"]) or end == event["event_id"]:
        raise ValueError("Revision did not read the previous failure")
    last, lost = receipt(end)
    restart, current = receipt(event["before_ref"])
    if (last["event_id"] != end or lost["state"] != "GAME_OVER"
            or restart["event_id"] != event["before_ref"] or current != prior
            or restart["before_ref"] != end or restart["action"] != {"id": 0}
            or not last["sequence"]+1 == restart["sequence"] == event["sequence"]-1
            or prior["state"] != "NOT_FINISHED" or prior.get("full_reset") is not False
            or any(lost[k] != prior[k] for k in ("game_id", "guid", "levels_completed"))):
        return None
    feedback = check_at(end)["public_relation_feedback"]
    failure = feedback["failure"]
    if (feedback["event"] != end or feedback["before"] != last["before_ref"] or not failure
            or failure["attribution"] != "unresolved" or feedback["attempt"] != obligation["attempt"]
            or type(failure["history"]) is not list or not failure["history"] or failure["history"][-1] != end):
        raise ValueError("Failure identity, attempt or history changed")
    # Walk the public predecessor chain, since the same level can be opened
    # repeatedly with the same screen and command.
    ref = end
    start = None
    for source in reversed(failure["history"]):
        if source != ref:
            raise ValueError("Non-contiguous failure history")
        step, after = receipt(source)
        ref = step["before_ref"]
        earlier, before = receipt(ref)
        if (step["event_id"] != source or earlier["event_id"] != ref or step["action"]["id"] == 0
                or not step["sequence"] == earlier["sequence"]+1 or before["state"] != "NOT_FINISHED"
                or any(before[k] != after[k] or before[k] != prior[k] for k in ("game_id", "guid"))):
            raise ValueError("Failure history crossed a different session or attempt")
        if before["levels_completed"] != prior["levels_completed"]:
            break
        start = step, before
    if start is None or (earlier["action"]["id"] != 0 and before["levels_completed"] == prior["levels_completed"]):
        return None
    step, before = start
    context = response_context(before)
    first = step["action"]
    first_feedback = check_at(step["event_id"])["public_relation_feedback"]
    now = response_context(prior)
    if (first_feedback["event"] != step["event_id"] or first_feedback["before"] != step["before_ref"]
            or first_feedback["attempt"] != obligation["attempt"] or first_feedback["context"] != context
            or (first_feedback.get("binding") or {}).get("appearance") != obligation["role"]
            or obligation["first"] != [first["id"], first.get("x", -1), first.get("y", -1)]
            or context != obligation["initial"] or obligation["level"] != prior["levels_completed"]
            or decision["context_coverage"]["context"] != now
            or (now == context and contract["subject"][1] == obligation["first"])):
        raise ValueError("Revision changed its first action or starting context")
    return "pending", "requires_further_evidence" if selected else "needs_observation"


def pending_concrete_effect(contract, decision, event, prediction, endpoints):
    """An unbound relation probe can certify a pending request, never its satisfaction.

    The selected relation task supplies the transition ports only to
    contracts with the same intent. A co-served question about the very
    same command must not borrow another task's endpoint readings.
    """
    if contract["reason"] != "test_concrete_effect":
        return None
    key = _unbound_offer(contract, decision, event, prediction)
    if key is None:
        return None
    action, subject, reason = event["action"], contract["subject"], contract["reason"]
    task = decision.get("public_relation_task") or {}
    if task.get("intent") == reason:
        if task["action"] != action or subject[3] != sorted({r["producer"] for r in task["contracts"]}):
            return None
        ports = {q["query_ref"]: (t["key"], t["version"]) for t in task.get("transitions", ())
                 for q in t.get("query_refs", ())}
        if contract["queries"] != sorted(ports):
            raise ValueError("Unbound relation probe omitted or reassigned a transition port")
        if not ports.keys() <= endpoints.keys():
            return None
        for ref, identity in ports.items():
            if (endpoints[ref]["key"], endpoints[ref]["version"]) != identity:
                raise ValueError("Endpoint reading belongs to a different transition")
    elif contract["queries"] or any(p.get("question") == key for p in decision["adopted_proofs"]):
        return None
    return "pending", "requires_further_evidence" if contract["queries"] else "needs_observation"


def established_joint_ports(trial, readings, before, frame):
    """Prove one complete joint observation without granting any new independent votes.

    A shared pixel can be settled by a successful conjunction even though it
    cannot separate the participating roles. Rebuild the physical ports and all
    their aliases from the parts. An unbound, contradictory or partially read
    conjunction cannot justify any of these dependent votes.
    """
    from collections import Counter, defaultdict

    claim = trial["expected"]
    if (claim["kind"] != "joint_support" or trial.get("joint_applicable", True) is not True
            or trial.get("numeric_applicability", "proven") != "proven" or claim["conflict"]
            or claim["conflicts"] or claim["pending"] or not claim["claims"]):
        raise ValueError("Dependent vote lacks a complete applicable joint claim")
    writers = Counter()
    aliases = defaultdict(list)
    for index, part in enumerate(claim["claims"], 1):
        if (part["kind"] != "support_transform" or part["unbound"] or part["missing"]
                or not part["cells"] or part["total"] != part["known"] or part["known"] != len(part["cells"])):
            raise ValueError("Dependent vote borrowed an incomplete joint role")
        seen = set()
        for x, y, positive, ink in part["cells"]:
            if ((x, y) in seen or not 0 <= y < len(before) or not 0 <= x < len(before[y])
                    or before[y][x] != part["source_color"] or positive not in (0, 1)
                    or not 0 <= y < len(frame) or not 0 <= x < len(frame[y])
                    or (frame[y][x] == ink) != bool(positive)):
                raise ValueError("Joint role disagrees with a required pixel")
            seen.add((x, y))
            writers[x, y] += 1
            aliases[x, y, positive, part["query_color"], ink].append(index)
    overlap = sorted([x, y] for (x, y), count in writers.items() if count > 1)
    if (claim["overlap"] != overlap or claim["write_set"] != sorted(map(list, writers))
            or claim["known"] != len(writers) or claim["total"] != len(writers)):
        raise ValueError("Joint role changed its physical writes or overlap")
    ports = set()
    phase = claim.get("frame_index", -1)
    for q in trial["query_refs"]:
        if q["window"] == "recovery":
            continue
        operand = q["operand"]
        if operand[0] != "part" or operand[2][0] != "pixel":
            raise ValueError("Complete joint role has an unbound port")
        _, x, y, positive, color = operand[2]
        owners = aliases.pop((x, y, positive, color, q["expected"]), None)
        ref = q["query_ref"]
        row = readings.get(ref, {})
        if (not owners or ref in ports or operand[1] != owners[0] or q.get("aliases") != owners
                or row.get("aliases") != owners or q["phase"] != phase
                or q["window"] != ("final" if phase == -1 else "indexed")
                or q["independent"] is not (writers[x, y] == 1)
                or row.get("independent") is not q["independent"] or row.get("joint_status") != "established"
                or row.get("observable") is not True or row.get("applicability") != "applicable"
                or row.get("raw_value") != frame[y][x] or row.get("raw_effect") is not True
                or row.get("agreement") != "established"):
            raise ValueError("Joint pixel is missing or has inconsistent owners or readings")
        ports.add(ref)
    if aliases:
        raise ValueError("Joint result omitted a required pixel")
    return ports


def program_port_measurements(missing, declarations, check, prediction, event, prior, response, earlier, receipt):
    """Recompute only missing scalar votes for the already served program.

    Keep these votes local. Resolving a step grants no control certificate,
    no model-training evidence and no answer to any other question.
    """
    from scripts.v14_public_prefix import receipt_boundary
    from tests.bench.v14_numeric_process import compare_numeric, components

    requested = {r for r in missing if declarations[r].get("numeric_scope")
                 and declarations[r].get("guard") == "proven" and declarations[r]["holds"] is True
                 and isinstance(declarations[r].get("expression"), dict)
                 and declarations[r]["expression"].get("code") is not None}
    if not requested or earlier is None or receipt is None or receipt_boundary(event, prior, response) != "continuous":
        return {}
    previous, original = receipt(event["before_ref"])
    if previous["event_id"] != event["before_ref"] or original != prior:
        raise ValueError("Program measurement has another input frame")
    frames, scalars, votes, seen = {}, {}, {}, set()

    def groups(i):
        if i not in frames:
            frames[i] = components(prior["frame"][-1] if i == -1 else response["frame"][i])
        return frames[i]

    frozen = prediction["predicted_values"]
    reads, scope = set(prediction["event_reads"]), set(prediction["query_scope"])
    for row in check["effect_query_checks"]:
        ref = row["query_ref"]
        if ref not in requested:
            continue
        if ref in seen:
            raise ValueError("Duplicate program measurement")
        seen.add(ref)
        if row.get("independent") is not True or row.get("observation_reason") != "observed":
            continue
        q = declarations[ref]
        check_numeric_receipt(q, frozen["claim-" + ref], row, event, scope, reads)
        compare_numeric(q, row, prediction, earlier, prior, response, event["action"],
                        previous["action"]["id"], groups, scalars)
        votes[ref] = measured_base(q, row, scalars[q["numeric_scope"]][2])
    return votes


def partial_motion_votes(wanted, declarations, check, prediction, event, prior, response, scope, reads):
    """A visible counterexample and an unmeasured sibling can coexist.

    Rebuild both component assignments before accepting an abstention. The
    contrary displacement can refute the tuple. A matching displacement
    can also leave a stationary pigment reading unresolved. A qualification
    cannot be its own sibling. Neither observation grants individual credit.
    """
    from scripts.v21_revisit_proofs import _visible_trace
    from tests.bench.v14_numeric_process import components, shape

    candidates = [r for r in check["effect_query_checks"] if r["query_ref"] in wanted]
    owners = {count_owner(declarations[r["query_ref"]]) for r in candidates
              if r.get("observation_reason") == "local_receipt_incomplete"
              and r["joint_status"] in ("refuted", "unresolved") and r.get("independent") is False}
    if owners:
        owners.intersection_update(count_owner(declarations[r["query_ref"]]) for r in candidates
                                   if r["channel"].startswith("translation-") and r.get("independent") is False
                                   and r.get("observation_reason") == "observed")
    if not owners:
        return {}
    evidence = check["evidence"]
    if (evidence["action"] != event["action"] or evidence["before_ref"] != event["before_ref"]
            or evidence["event_ref"] != event["event_id"]):
        raise ValueError("Inconsistent partial motion history")
    single = len(response["frame"]) == 1
    if not single and not _visible_trace(evidence, prior, response):
        raise ValueError("Inconsistent partial motion history")
    geometry = {-1: components(prior["frame"][-1]), len(response["frame"])-1: components(response["frame"][-1])}
    if single:
        # A complete endpoint can still leave unexplained pixels. Reconstruct
        # every covered change before treating a stationary member as readable.
        if not count_residual(evidence, event, prior, response, geometry.__getitem__):
            raise ValueError("Inconsistent partial motion residual")
        residual = set(map(tuple, evidence["residual"]))
    tables = []
    for group in geometry.values():
        table = {}
        for color, cells in group:
            table.setdefault(shape(color, cells), set()).add(cells)
        tables.append(table)
    motions, pigments = {}, set()
    for effect in evidence["effects"]:
        if effect["family"] == "translation":
            motions.setdefault(tuple(map(tuple, effect["before"])), []).append(effect)
        elif effect["family"] == "pigment":
            pigments.add(tuple(map(tuple, effect["before"])))

    # Geometry is shared by all qualifications. Declarations, verdicts and
    # their exact ports are still checked one by one.
    images, ports, support, verified, seen = {}, {}, {}, {}, set()
    ambiguous, joint, stationary = {}, {}, {}
    for row in candidates:
        ref = row["query_ref"]
        q = declarations[ref]
        owner = count_owner(q)
        if owner not in owners or row.get("independent") is not False:
            continue
        if any(q.get(k) is not None for k in ("numeric_scope", "binding", "expression", "joint_prediction", "source_slice")):
            continue
        positive = q["guard"] == "proven" and q["holds"] is True
        negative = q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
        if not (positive or negative) or q["value"] is None:
            continue
        check_numeric_identity(q, prediction["predicted_values"]["claim-"+ref], row, event, scope, reads)
        port = q["port"]
        if (ref in seen or type(port) is not int or port < 1 or q["action"] != event["action"]
                or row["applicability"] != ("applicable" if positive else "inapplicable")):
            raise ValueError("Changed partial motion port")
        seen.add(ref)
        if joint.setdefault(owner, row["joint_status"]) != row["joint_status"]:
            raise ValueError("Inconsistent partial motion joint status")
        basis = tuple(map(tuple, q["operand"]))
        if not basis or any(len(cell) != 3 or any(type(n) is not int for n in cell) for cell in basis):
            raise ValueError("Invalid partial motion basis")
        if single and basis not in motions and (not q["channel"].startswith("translation-")
                or basis in pigments or q["value"] != [0, 0] or any(type(n) is not int for n in q["value"])):
            continue
        if basis not in images:
            color = basis[0][2]
            cells = frozenset((x, y) for x, y, _ in basis)
            key = shape(color, cells)
            old, new = (t.get(key, set()) for t in tables)
            if basis != tuple((x, y, color) for x, y in sorted(cells)) or cells not in old:
                raise ValueError("Foreign partial motion operand")
            actual = None
            if basis in motions:
                motion, = motions[basis]
                if not _translated_support(motion, tables):
                    continue
                actual = motion["values"]
            elif single:
                # A unique whole component may have disappeared into a different
                # support. A distinct unsubstituted sibling can remain in place.
                if len(old) != 1 or new - old:
                    continue
                if cells in new and cells.isdisjoint(residual):
                    actual = [0, 0]
            elif cells in new:
                # Multi-transition receipts cannot identify the same member
                # by equal endpoints. A new copy elsewhere is not a departure
                # of this origin. The sibling can still refute the tuple.
                actual = None
            elif new - old:
                # Multiple departing copies compete for the new support. Without
                # an identified origin, no one copy inherits the displacement.
                # A unique departure with a new image still requires its receipt.
                if key not in ambiguous:
                    departed = old - new
                    if len(departed) < 2 or any(tuple((x, y, color) for x, y in sorted(group)) in motions
                                                for group in departed):
                        departed = set()
                    ambiguous[key] = departed
                if cells not in ambiguous[key]:
                    continue
            x, y = min(a for a, _ in cells), min(b for _, b in cells)
            images[basis] = f"translation-{x}-{y}", actual
        name, actual = images[basis]
        pigment = q["channel"].startswith("pigment-")
        if pigment:
            # A displacement does not establish a recolouring in place.
            # Reconstruct the *entire* origin in the final component table.
            # A uniform background covering the old cells need not be a
            # component with exactly that support.
            if actual is None or basis in pigments:
                continue
            if basis not in stationary:
                cells = frozenset((x, y) for x, y, _ in basis)
                x, y, _ = basis[0]
                final = response["frame"][-1][y][x]
                stationary[basis] = cells in tables[1].get(shape(final, cells), ())
            if stationary[basis]:
                continue
            name, actual = "pigment-" + name.removeprefix("translation-"), None
        present = actual is not None
        if (q["channel"] != name or row["observable"] is not present
                or row["observation_reason"] != ("observed" if present else "local_receipt_incomplete")
                or row["status"] != "unknown" or row["agreement"] != "unknown"
                or row["raw_value"] != actual or row["actual"] != actual
                or row["raw_effect"] is not (actual == q["value"] if present else None)):
            raise ValueError("Inconsistent partial motion evidence")
        group = ports.setdefault(owner, {})
        binding = (name, basis, q["value"])
        if group.setdefault(port, binding) != binding:
            raise ValueError("A joint motion port changed binding")
        verified[ref] = owner
        contrary, absent, observed, missing_color = support.setdefault(owner, (set(), set(), set(), set()))
        if pigment:
            missing_color.add(basis)
        elif not present:
            absent.add(basis)
        else:
            observed.add(basis)
            if actual != q["value"]:
                contrary.add(basis)
    complete = set()
    for owner, (contrary, absent, observed, missing_color) in support.items():
        if not observed or not (absent or missing_color) or not missing_color <= observed:
            continue
        if joint[owner] == ("refuted" if contrary else "unresolved"):
            complete.add(owner)
    return {ref: "unknown" for ref, owner in verified.items() if owner in complete}


def local_motion_votes(missing, declarations, check, prediction, event, prior, response):
    """Compare frozen predicates on a public component, never credit control.

    These are dependent ports. A positive test and its negative total
    counterpart can disagree even when they use the very same displacement.
    """
    from scripts.v14_public_prefix import receipt_boundary
    from scripts.v14_public_validation import PublicPortReads

    wanted = {k for k in missing if declarations[k]["channel"].startswith(("translation-", "pigment-"))
              and declarations[k].get("window") == "final" and declarations[k].get("phase") == -1}
    if not wanted or receipt_boundary(event, prior, response) != "continuous":
        return {}
    images = PublicPortReads(prior["frame"][-1], response["frame"][-1])
    scope, reads = set(prediction["query_scope"]), set(prediction["event_reads"])
    votes = partial_motion_votes(wanted, declarations, check, prediction, event, prior, response, scope, reads)
    wanted = {k for k in wanted - votes.keys() if declarations[k]["channel"].startswith("translation-")}
    observed = {}
    for row in check["effect_query_checks"]:
        ref = row["query_ref"]
        if (ref not in wanted or row.get("independent") is not False or row.get("observable") is not True
                or row.get("observation_reason") != "observed"
                or row.get("joint_status") not in ("established", "refuted")):
            continue
        q = declarations[ref]
        if q.get("expression") is not None or q.get("binding") is not None or q.get("joint_prediction") is not None:
            continue
        positive = q["guard"] == "proven" and q["holds"] is True
        negative = q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
        if not (positive or negative):
            continue
        check_numeric_identity(q, prediction["predicted_values"]["claim-"+ref], row, event, scope, reads)
        if ref in votes or q["action"] != event["action"]:
            raise ValueError("Repeated or retargeted motion question")
        witness = images.read(q, row)
        if not witness:
            continue
        raw = row["raw_value"]
        x, y = (min(c[i] for c in witness["support"]) for i in range(2))
        # A failed tuple need not refute each member. Accept its negative
        # local reading only when that exact public displacement failed.
        # A disproven total condition can predict this absence correctly.
        if row["joint_status"] == "refuted" and raw == q["value"]:
            continue
        status = "supported" if (raw == q["value"]) == q["holds"] else "refuted"
        if (q["channel"] != f"translation-{x}-{y}" or row["actual"] != raw
                or row["applicability"] != ("applicable" if positive else "inapplicable")
                or row["raw_effect"] is not (raw == q["value"]) or row["status"] != status
                or row["agreement"] != status
                or observed.setdefault(q["channel"], (witness, raw)) != (witness, raw)):
            raise ValueError("Inconsistent local motion evidence")
        votes[ref] = status
    return votes
