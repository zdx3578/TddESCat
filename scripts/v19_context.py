"""Independent checks for the bounded public change experiment (protocol 2)."""

from itertools import combinations

from scripts.v14_effect_alternatives import ConfirmationGroups, outside_confirmation_sources, source_assessment
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, canonical


def change_readout(prior, after, *, spatial=False):
    """Read adjacent public frames directly, without planner edits or identities."""
    if after["state"] != "NOT_FINISHED" or not after["frame"]:
        return None
    old = prior["frame"][-1]
    phases, moments, locations = [], [], []
    for new in after["frame"]:
        shape = [len(new), len(new[0])]
        if len(old) != shape[0] or any(len(row) != shape[1] for row in old + new):
            return None
        by_pair = {}
        for y, row in enumerate(new):
            for x, color in enumerate(row):
                if old[y][x] != color:
                    by_pair.setdefault((old[y][x], color), []).append((x, y))
        signed, counts = [], []
        for (a, b), points in sorted(by_pair.items()):
            counts.append([a, b, len(points)])
            other = by_pair.get((b, a), ())
            if a < b and len(points) == len(other):
                signed.append([a, b, *(sum(p[i]-q[i] for p, q in zip(points, other)) for i in (0, 1))])
        phases.append([shape, counts])
        moments.append(signed)
        if spatial:
            edits = sorted((x, y, a, b) for (a, b), points in by_pair.items() for x, y in points)
            locations.append([v for point in edits for v in point])
        old = new
    summary = canonical([prior["levels_completed"], prior["available_actions"], after["available_actions"], phases])
    result = dict(summary=summary, detail=canonical([summary, moments]))
    if spatial:
        result.update(spatial=canonical(locations))
    return result


def prefix(before, receipt):
    rows = []
    while len(rows) < 16:
        event, raw = receipt(before)
        if event["action"]["id"] not in range(1, 7):
            break
        parent = event["before_ref"]
        _, prior = receipt(parent)
        if receipt_boundary(event, prior, raw) != "continuous":
            break
        reading = change_readout(prior, raw, spatial=True)
        if reading is None:
            break
        if (event["event_id"] != before or event["action"]["id"] not in prior["available_actions"]
                or any(r["event"] == before for r in rows)):
            raise ValueError("Invalid context prefix")
        rows.append(dict(event=before, before=parent, command=action_key(event["action"]), **reading))
        before = parent
    return rows[::-1]


def minimum_columns(rows, examples, width, *, extended=False):
    """Exhaust the public columns. Locations enter only for a proven collision."""
    fields = ("command", "detail")
    columns = [(lag, field) for lag in range(width + 1) for field in fields]
    conflicts = [(i, j) for i, j in combinations(examples, 2) if rows[i+1]["detail"] != rows[j+1]["detail"]]
    if not conflicts:
        return []
    cuts = [{k for k, (lag, field) in enumerate(columns) if rows[i-lag][field] != rows[j-lag][field]}
            for i, j in conflicts]
    if any(not cut for cut in cuts) and extended:
        columns = [(lag, field) for lag in range(width + 1) for field in (*fields, "spatial")]
        cuts = [{k for k, (lag, field) in enumerate(columns) if rows[i-lag][field] != rows[j-lag][field]}
                for i, j in conflicts]
    if any(not cut for cut in cuts):
        raise ValueError("Available readings do not separate these contexts")
    choices = (s for n in range(1, len(columns)+1) for s in combinations(range(len(columns)), n)
               if all(not cut.isdisjoint(s) for cut in cuts))
    best = min(choices, key=lambda s: (sum(1+columns[k][0] for k in s), len(s), s))
    return [dict(lag=columns[k][0], field=columns[k][1]) for k in best]


def accepts(positive, output):
    # In the Boolean product, complementary vectors must map to opposite
    # values. Zero and one are fixed. Unmentioned pairs always extend.
    values = {(0,)*len(positive): 0, (1,)*len(positive): 1}
    for column, bit in zip(zip(*positive), output, strict=True):
        opposite = tuple(1-x for x in column)
        if values.setdefault(column, bit) != bit or values.setdefault(opposite, 1-bit) != 1-bit:
            return False
    return True


def check_program(cases, key, program):
    answers = list(dict.fromkeys(c["answer"] for c in cases))
    if len(answers) == 1:
        if program is not None:
            raise ValueError("Unnecessary program for a single observed answer")
        return answers[0]
    atoms = []
    for j in range(len(key)):
        values = []
        for case in cases:
            value = case["key"][j]
            if value not in values:
                values.append(value)
        atoms.extend(dict(port=j+1, value=v) for v in values[1:])
    if (not program or program["atoms"] != atoms or [p["answer"] for p in program["programs"]] != answers):
        raise ValueError("Changed context branch language")

    def bits(k):
        return tuple(int(k[a["port"]-1] == a["value"]) for a in atoms)

    matches = set()
    for p in program["programs"]:
        answer = p["answer"]
        pos = list(dict.fromkeys(bits(c["key"]) for c in cases if c["answer"] == answer))
        neg = {bits(c["key"]) for c in cases if c["answer"] != answer}
        ids = [i for group in p["groups"] for i in group]
        if (not all(p["groups"]) or any(type(i) is not int for i in ids)
                or sorted(ids) != list(range(1, len(pos)+1))):
            raise ValueError("Invalid partition of context examples")
        for group in p["groups"]:
            branch = [pos[i-1] for i in group]
            if any(accepts(branch, y) for y in neg):
                raise ValueError("A context branch accepts a rival answer")
            if accepts(branch, bits(key)):
                matches.add(answer)
    if len(matches) != 1:
        raise ValueError("Ambiguous context program")
    return matches.pop()


def first_revision_review(rows, paid, columns, before, training, expected, *, command=None):
    """Reconstruct eligibility from the ordered prefix without using the new response."""
    if expected is None or before in training or not 0 < paid < len(rows)-1:
        return False
    def key(i):
        return [rows[i-c["lag"]][c["field"]] for c in columns]
    live = rows[-1]
    return before == live["event"] and not any(
        rows[i]["summary"] == live["summary"] and key(i) == key(len(rows)-1)
        and (command is None or rows[i+1]["command"] == command) for i in range(paid+1, len(rows)-1))


def checked_prediction(query, before, action, receipt, *, version=3, service_version=1):
    rows = prefix(before, receipt)
    command = action_key(action)
    if (len(rows) < 3 or action["id"] not in receipt(before)[1]["available_actions"]
            or action["id"] not in range(1, 7)):
        raise ValueError("No eligible public context")
    current = rows[-1]["summary"]

    def eligible(i):
        return rows[i]["summary"] == current and rows[i+1]["command"] == command

    ids = [i for i in range(len(rows)-2) if eligible(i)]
    if not ids:
        raise ValueError("No earlier witness for this context")
    width = min(3, ids[0])
    columns = minimum_columns(rows, ids, width, extended=version >= 6)

    def binding(i):
        return [rows[i-c["lag"]][c["field"]] for c in columns]

    cases = [dict(lead=rows[i]["event"], event=rows[i+1]["event"], key=binding(i),
                  answer=rows[i+1]["detail"]) for i in ids]
    key = binding(len(rows)-1)
    known = any(c["key"] == key for c in cases)
    if (not known and version < 4
            or eligible(-2) and not any(c["key"] == binding(-2) and c["answer"] == rows[-1]["detail"]
                                        for c in cases)):
        raise ValueError("Unseen binding or an unexamined contradicting response")
    rebound = query.get("rebound")
    if rebound is not None:
        reason, cutoff = rebound["reason"], rebound["cutoff"]
        paid = next((i for i, r in enumerate(rows) if r["event"] == cutoff), -1)
        if (version not in (4, 5, 6, 7) or set(rebound) != {"reason", "cutoff"} or paid < 1
                or reason not in ("context_supported", "context_refuted", "context_measured")
                or not eligible(paid-1) or paid == len(rows)-1):
            raise ValueError("Rebinding has no applicable earlier test")
        # The supported definition was trained BEFORE dispatch, the repaired
        # definition after it. New rows may verify but cannot silently retrain it.
        stop = paid - 2 if reason == "context_supported" else paid
        old = [(i, c) for i, c in zip(ids, cases, strict=True) if i < stop]
        if (not old or any(not any(c["key"] == p["key"] and c["answer"] == p["answer"]
                                  for _, p in old) for c in cases)):
            raise ValueError("An intervening answer invalidates the frozen definition")
        ids, cases = zip(*old)
    training = sorted({r[f] for i in ids for r in rows[i-width:i+2] for f in ("before", "event")})
    program = query["material"]["program"]
    for c in cases:
        if check_program(cases, c["key"], program) != c["answer"]:
            raise ValueError("Invalid program on its training domain")
    expected = check_program(cases, key, program) if known else None
    material = dict(version=2 if version >= 6 else 1, span=16, input=current, command=command, width=width,
                    selected=columns, cases=cases, training=training, program=program)
    reads = sorted([rows[0]["before"], *(r["event"] for r in rows)])
    rebuilt = dict(before=before, definition=canonical(material), material=material,
                   key=key, expected=expected, reads=reads)
    if rebound is not None:
        rebuilt["rebound"] = rebound
        if (version >= 6 and reason == "context_refuted"
                and first_revision_review(rows, paid, columns, before, training, expected,
                                          command=command if service_version == 4 else None)):
            rebuilt["revision_review"] = True
    if canonical(query) != canonical(rebuilt):
        raise ValueError("Context experiment does not reconstruct from the available prefix")
    return expected


def source_review(groups, event, training, actual, expected):
    ledger = groups if isinstance(groups, ConfirmationGroups) else ConfirmationGroups(groups)
    a = source_assessment(ledger, event, training)
    source = dict(status=a["source_status"], group=ledger.get(event), source_groups=a["source_groups"],
                  missing=a["missing_sources"], overlap=a["overlapping_sources"])
    outcome = ("unread" if actual is None else "measurement" if expected is None else
               "agreement" if actual == expected else "conflict")
    review = ("repeat_read" if actual is None else None if a["source_outside"] else
              "recheck_conflict" if actual != expected and expected is not None else
              "resolve_sources" if source["missing"] and not source["overlap"] else "independent_repeat")
    return dict(source=source, outcome=outcome, review=review)


def checked_answer(contract, row, event, prior, response, receipt, prediction, groups, *, version,
                   service_version=1, review_sources=False):
    q = contract["question"]
    query = contract["subject"][-1]
    question = dict(kind="context_transfer", window="ordered_receipt", question=q, obligation=query)
    if (contract.get("public_query") != question or row.get("public_query") != question
            or prediction["predicted_values"].get("question-"+q) != contract
            or not set(query["reads"]) <= set(prediction["event_reads"])
            or q != canonical(["relation", ["context_transfer", query["definition"], query["key"]]])):
        raise ValueError("Unfrozen context prediction")
    expected = checked_prediction(query, event["before_ref"], event["action"], receipt,
                                  version=version, service_version=service_version)
    reading = change_readout(prior, response) if receipt_boundary(event, prior, response) == "continuous" else None
    actual = reading and reading["detail"]
    outside = outside_confirmation_sources(groups, event["event_id"], query["material"]["training"])
    observed = dict(definition=query["definition"], actual=actual, outside=outside)
    if review_sources:
        observed.update(source_review(groups, event["event_id"], query["material"]["training"], actual, expected))
        outside = observed["outside"] = observed["source"]["status"] == "separate"
    if version >= 3 and outside and actual is not None and actual != expected:
        revision = (row.get("observed") or {}).get("revision")
        checked_revision(revision, query, event, receipt)
        observed.update(revision=revision)
    if row.get("observed") != observed:
        raise ValueError("Changed context readout or confirmation group")
    if actual is None:
        return "pending", "context_unread"
    if not outside:
        if review_sources:
            return "pending", "context_overlap" if observed["source"]["overlap"] else "context_missing_sources"
        return "resolved", "context_training_group"
    if expected is None:
        return "resolved", "context_measured"
    return "resolved", "context_supported" if actual == expected else "context_refuted"


def revision_lineages(steps):
    """Join only an actual refutation to the exact child version it published."""
    revisions = {}
    for step in steps:
        event = step.get("event")
        for use in step.get("contexts", ()):
            rebound = use.get("rebound") or {}
            if rebound.get("reason") == "context_refuted":
                parent = revisions.get((rebound["cutoff"], use["definition"], use["scope"]))
                if parent is not None:
                    ranking = step.get("rebound_ranking") or {}
                    changed = (use["selected"] and ranking.get("status") == "compared"
                               and ranking["actual"]["question"] == use["question"]
                               and ranking["command_changed"] is True)
                    priority = use.get("review_priority")
                    if priority and (priority["question"] != use["question"] or use["outcome"] == "not_served"
                                     or priority["actual"]["action"] != step["action"]
                                     or priority["command_changed"] is not (
                                         step["action"] != priority["without_priority"]["action"])
                                     or action_key(step["action"]) != use["command"]
                                     or use.get("revision_review") is not True
                                     or use["selected"] != (priority["actual"]["question"] == use["question"])):
                        raise ValueError("Revision service comparison changed its served question or command")
                    extra = dict(review_priority=priority) if priority else {}
                    parent["uses"].append(dict(event=event, before=use["before"], question=use["question"],
                        selected=use["selected"], dispatched=use["outcome"] != "not_served",
                        command_changed=changed, outside=use.get("outside"), outcome=use["outcome"],
                        changed_and_supported=bool(changed and use.get("outside") is True
                                                   and use["outcome"] == "context_supported"
                                                   and use["expected"] is not None and use.get("actual") == use["expected"]),
                        ranking_ready=use.get("ranking_ready"), review=use.get("revision_review", False),
                        comparison=ranking if use["selected"] else None,
                        prediction_changed=use["expected"]!=parent["expected"] if use["expected"] is not None else None,
                        expected=use["expected"], actual=use.get("actual"), **extra))
            revision = use.get("post_receipt") or {}
            if (use["outcome"] == "context_refuted" and use.get("outside") is True
                    and revision.get("runtime") == "refined" and revision.get("definition")):
                key = (event, revision["definition"], use["scope"])
                revisions[key] = dict(refutation=event, parent=use["definition"], child=revision["definition"],
                                      parent_publication=use.get("rebound"), parent_selected=use.get("selected"),
                                      question=use["question"], scope=use["scope"], expected=use["expected"],
                                      actual=use["actual"], deletion=revision["deletion"], uses=[])
    return list(revisions.values())


def experiment_report(steps):
    """Separate a repeated test of one definition from refitting after new evidence."""
    from collections import Counter

    by_use, by_scope = {}, {}
    rows, results = [], Counter()
    for step in steps:
        for use in step.get("contexts", ()):
            scope = use["scope"]
            result = use["outcome"]
            previous = by_use.get(use["binding"])
            former = by_scope.get(scope)
            row = dict(event=step["event"], **use)
            if previous is None:
                row["reuse"] = "first_binding"
            elif previous["definition"] == use["definition"]:
                row["reuse"] = "same_definition"
            elif previous["expected"] == use["expected"]:
                row["reuse"] = "refit_same_prediction"
            else:
                row["reuse"] = "refit_changed_prediction"
            row["previous_dispatch"] = previous and previous["event"]
            row["after_refutation"] = bool(former and former["outcome"] == "context_refuted")
            rows.append(row)
            results[result] += 1
            if result in ("context_supported", "context_refuted", "context_measured"):
                by_use[use["binding"]] = row
                by_scope[scope] = row
    paid = [r for r in rows if r["outcome"] != "not_served"]
    ranked = [dict(event=step["event"], **step["context_ranking"]) for step in steps if step.get("context_ranking")]
    compared = [r for r in ranked if r["status"] == "compared"]
    rebound_only = [dict(event=step["event"], **step["rebound_ranking"]) for step in steps
                    if step.get("rebound_ranking")]
    return dict(offers=len(rows), served=len(paid), selected=sum(r["selected"] for r in rows),
                rank_tests=len(compared), command_changes=sum(r["command_changed"] for r in compared), rankings=ranked,
                outcomes=dict(results), repeated_bindings=sum(r["previous_dispatch"] is not None for r in paid),
                same_definition=sum(r["reuse"] == "same_definition" for r in paid),
                measured=sum(r["outcome"] == "context_measured" for r in paid),
                rebound_rankings=rebound_only,
                rebound_command_changes=sum(r.get("command_changed") is True for r in rebound_only),
                rebound=sum("rebound" in r for r in paid),
                repaired_rebound=sum(r.get("rebound", {}).get("reason") == "context_refuted" for r in paid),
                refined=sum(bool(r["columns"]) for r in paid), observations=rows,
                revision_lineages=revision_lineages(steps))


def revision_continuations(offers, eligible, version):
    """Check protection before adding expiring reviews, without trusting the reported ready list."""
    if type(version) is not int or version not in (1, 2, 3, 4):
        raise ValueError("Unknown revision service version")
    if any((version == 1 or p["question"] in eligible) and
           (p["control"] or p["source"] == "repeat_confirmation") for p in offers):
        return set()
    return {p["question"] for p in offers if p["source"] == "relation" and p["reason"] == "test_context_transfer"
            and p["subject"][-1].get("revision_review") is True}


def review_priority_dependency(arb, question):
    """Hold all ready offers fixed and remove only this review's branch priority."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    if (arb.get("revision_service_version") != 4 or arb.get("action_comparison_version") != 3
            or arb.get("service_vote_version") != 1 or question not in arb["branch_continuations"]):
        return None
    offers = [p for p in arb["candidates"] if p["ready"]]
    ready = set(arb["ranking_ready"])
    matching = [p for p in offers if p["question"] == question]
    if (len(matching) != 1 or question not in ready or question not in arb["served"]
            or matching[0]["reason"] != "test_context_transfer" or matching[0]["action"] != arb["choice"]["action"]
            or matching[0]["subject"][-1].get("revision_review") is not True):
        raise ValueError("No unique served review for the selected command")

    # Validate admissions, including spatial starts, against the original
    # ballot once. Removing a branch duty in the comparison below must not
    # reopen an experiment outside that round or change its priority list.
    priority = frozen_history_priority(arb)

    def rank(inputs, check):
        leader, scope, _ = frozen_offer_ranking(offers, ready, inputs["service_index"],
            priority=priority, compatible=True, arbitration=inputs, check_report=check)
        if check and leader != inputs["choice"]:
            raise ValueError("Review priority does not reproduce the original choice")
        return dict(action=leader["action"], question=leader["question"], reason=leader["reason"], scope=scope)

    actual = rank(arb, True)
    remaining = [q for q in arb["branch_continuations"] if q != question]
    other = rank(dict(arb, branch_continuations=remaining), False)
    return dict(question=question, actual=actual, without_priority=other,
                command_changed=actual["action"] != other["action"])


def rank_dependency(arb, *, rebound_only=False, history_question=None):
    """Remove the family, or only the selected rebound ticket, before reranking."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    if arb.get("action_comparison_version") != 3 or arb.get("service_vote_version") != 1:
        return None
    offers = [p for p in arb["candidates"] if p["ready"]]
    if history_question is not None:
        excluded = {p["question"] for p in offers if p["reason"] == "test_conditional_history"
                    and p["question"] == history_question == arb["choice"]["question"]}
        label = "without_history_test"
    else:
        excluded = {p["question"] for p in offers if p["reason"] == "test_context_transfer"}
        label = "without_rebound" if rebound_only else "without_context"
    if rebound_only and history_question is None:
        excluded &= {p["question"] for p in offers if p["question"] == arb["choice"]["question"]
                     and p["question"] in excluded and "rebound" in p["subject"][-1]}
    ready = set(arb["ranking_ready"])
    if not excluded:
        return None
    priority = frozen_history_priority(arb)

    def rank(candidates, eligible, check):
        choice, scope, _ = frozen_offer_ranking(candidates, eligible, arb["service_index"], priority=priority,
                                                compatible=True, arbitration=arb, check_report=check)
        if check and choice != arb["choice"]:
            raise ValueError("Could not reproduce the original experiment ranking")
        return dict(action=choice["action"], question=choice["question"], reason=choice["reason"], scope=scope)

    actual = rank(offers, ready, True)
    if not ready - excluded:
        return dict(status="no_remaining_question", actual=actual)
    rest = [p for p in offers if p["question"] not in excluded]
    try:
        other = rank(rest, ready - excluded, False)
    except ValueError:
        # A mandatory service may itself require a withdrawn ticket. There
        # is no alternative decision in that fixed service domain.
        return dict(status="incomparable_service", actual=actual)
    alternative = {label: other}
    return dict(status="compared", actual=actual, **alternative,
                command_changed=actual["action"] != other["action"],
                leader_changed=actual["question"] != other["question"],
                scope_changed=actual["scope"] != other["scope"])


def binding_evidence(query, receipt, visits):
    """Show precisely what the coarser readout contributed at dispatch."""
    material = query["material"]
    event, current = receipt(query["before"])
    _, prior = receipt(event["before_ref"])
    current_read = change_readout(prior, current)
    lead = action_key(event["action"])
    witnesses = []
    for case in material["cases"]:
        if case["key"] != query["key"]:
            continue
        earlier, after = receipt(case["lead"])
        _, old = receipt(earlier["before_ref"])
        read = change_readout(old, after)
        if read["summary"] != current_read["summary"] or case["answer"] != query["expected"]:
            raise ValueError("The earlier binding does not support this prediction")
        witnesses.append(dict(lead=case["lead"], response=case["event"],
                              command=action_key(earlier["action"]),
                              same_detail=read["detail"] == current_read["detail"]))
    return dict(lead_command=lead, prior_full_context_visits=len(visits), witnesses=witnesses,
                deletion=separation_witnesses(material))


def separation_witnesses(material):
    """On removal of each positive-cost column a real pair must collide."""
    proof = []
    for j, column in enumerate(material["selected"]):
        for a, b in combinations(material["cases"], 2):
            x, y = a["key"], b["key"]
            if a["answer"] != b["answer"] and x[j] != y[j] and x[:j]+x[j+1:] == y[:j]+y[j+1:]:
                proof.append(dict(column=column, responses=[a["event"], b["event"]]))
                break
        else:
            raise ValueError("An extra context column lacks a deletion witness")
    return proof


def revision_basis(query, event, receipt):
    """Fit to the new prefix only after the paid observation, never to score it."""
    rows = prefix(event["event_id"], receipt)
    command = action_key(event["action"])
    original = query["material"]
    if len(rows) < 3:
        return dict(status="expired")
    current = rows[-2]["summary"]
    if current != original["input"] or command != original["command"]:
        raise ValueError("Refinement changed the failed experiment")
    ids = [i for i in range(len(rows)-1) if rows[i]["summary"] == current and rows[i+1]["command"] == command]
    if len({rows[i+1]["detail"] for i in ids}) < 2:
        return dict(status="expired")
    width = min(3, ids[0])
    try:
        columns = minimum_columns(rows, ids, width, extended=original["version"] == 2)
    except ValueError:
        return dict(status="insufficient_reads" if original["version"] == 2 else "fixed_conflict")
    cases = [dict(lead=rows[i]["event"], event=rows[i+1]["event"],
                  key=[rows[i-c["lag"]][c["field"]] for c in columns], answer=rows[i+1]["detail"]) for i in ids]
    training = sorted({r[f] for i in ids for r in rows[i-width:i+2] for f in ("before", "event")})
    return dict(status="refined", material=dict(version=original["version"], span=16, input=current, command=command,
                                                width=width, selected=columns, cases=cases, training=training))


def checked_revision(revision, query, event, receipt):
    if not revision or revision["retired"] != query["definition"] or revision["cutoff"] != event["event_id"]:
        raise ValueError("A refutation lost its original evidence or cutoff")
    actual = {k: v for k, v in revision.items() if k not in ("retired", "cutoff")}
    if actual == dict(status="work_limit"):
        return
    expected = revision_basis(query, event, receipt)
    if expected["status"] == "refined":
        material = expected["material"]
        program = actual["material"]["program"]
        for case in material["cases"]:
            if check_program(material["cases"], case["key"], program) != case["answer"]:
                raise ValueError("Refinement lost an observed answer")
        separation_witnesses(material)
        material["program"] = program
        expected["definition"] = canonical(material)
    if canonical(actual) != canonical(expected):
        raise ValueError("Context revision changed the public counterexample or minimum readout")


def replay_refutations(capture):
    """Re-run only the failed queries. Compare the pre-response proof before admitting any repair."""
    import json
    from functools import lru_cache
    from pathlib import Path
    from scripts.v14_public_prefix import public_blob, read_public_file
    from scripts.v19_retrospective import run_discovery_julia

    summary = capture["summary"]
    if summary["origin"]["status"] != "verified_bounded_launch":
        raise ValueError("Revisions require a verified public launch")
    public = capture["public"]

    @lru_cache(maxsize=32)
    def receipt(ref):
        event = json.loads(read_public_file(public, Path("events") / (ref+".json"))[0])
        return event, json.loads(public_blob(public, event["response_blob"]))

    tasks, queries = [], []
    for row in summary.get("context_experiments", {}).get("observations", ()):
        if row["outcome"] != "context_refuted":
            continue
        event, _ = receipt(row["event"])
        decision = json.loads(read_public_file(public, Path("decisions") / (event["command_ref"]+".json"))[0])
        arb = decision["task_arbitration"]
        offers = [p["subject"][-1] for p in arb["candidates"] if p["reason"] == "test_context_transfer"
                  and p["action"] == event["action"] and p["question"] in arb["served"]
                  and p["subject"][-1]["definition"] == row["definition"]]
        if len(offers) != 1:
            raise ValueError("Ambiguous original forecast")
        queries.append(offers[0])
        history = prefix(event["before_ref"], receipt)
        refs = [history[0]["before"], *(r["event"] for r in history), row["event"]]
        records = []
        for ref in refs:
            source, _ = receipt(ref)
            records.append(dict(event=source, response=public_blob(public, source["response_blob"]).decode()))
        tasks.append(dict(game=summary["game_id"], prefix=records, rebound=offers[0].get("rebound"),
                          extended=offers[0]["material"]["version"] == 2))
    if not tasks:
        return []
    replay = run_discovery_julia("v19_replay_context.jl", tasks)
    evidence = []
    for query, task, result in zip(queries, tasks, replay, strict=True):
        event = task["prefix"][-1]["event"]
        if result["event"] != event["event_id"] or canonical(result["query"]) != canonical(query):
            raise ValueError("Replay changed the forecast before seeing the counterexample")
        revision = result["revision"]
        checked_revision(revision, query, event, receipt)
        evidence.append(dict(event=event["event_id"], forecast=canonical(query), revision=revision))
    return evidence
