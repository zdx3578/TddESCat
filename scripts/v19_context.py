"""Independent checks for the bounded public change experiment (protocol 2)."""

from itertools import combinations

from scripts.v14_effect_alternatives import outside_confirmation_sources
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import action_key, canonical


def change_readout(prior, after):
    """Read adjacent public frames directly, without planner edits or identities."""
    if after["state"] != "NOT_FINISHED" or not after["frame"]:
        return None
    old = prior["frame"][-1]
    phases, moments = [], []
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
        old = new
    summary = canonical([prior["levels_completed"], prior["available_actions"], after["available_actions"], phases])
    return dict(summary=summary, detail=canonical([summary, moments]))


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
        reading = change_readout(prior, raw)
        if reading is None:
            break
        if (event["event_id"] != before or event["action"]["id"] not in prior["available_actions"]
                or any(r["event"] == before for r in rows)):
            raise ValueError("Invalid context prefix")
        rows.append(dict(event=before, before=parent, command=action_key(event["action"]), **reading))
        before = parent
    return rows[::-1]


def minimum_columns(rows, examples, width):
    """Exhaust the at most eight public columns, independently of conflict cuts."""
    columns = [(lag, field) for lag in range(width + 1) for field in ("command", "detail")]
    conflicts = [(i, j) for i, j in combinations(examples, 2) if rows[i+1]["detail"] != rows[j+1]["detail"]]
    if not conflicts:
        return []
    cuts = [{k for k, (lag, field) in enumerate(columns) if rows[i-lag][field] != rows[j-lag][field]}
            for i, j in conflicts]
    if any(not cut for cut in cuts):
        raise ValueError("The public context is still inconsistent")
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


def checked_prediction(query, before, action, receipt):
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
    columns = minimum_columns(rows, ids, width)

    def binding(i):
        return [rows[i-c["lag"]][c["field"]] for c in columns]

    cases = [dict(lead=rows[i]["event"], event=rows[i+1]["event"], key=binding(i),
                  answer=rows[i+1]["detail"]) for i in ids]
    key = binding(len(rows)-1)
    if (not any(c["key"] == key for c in cases)
            or eligible(-2) and not any(c["key"] == binding(-2) and c["answer"] == rows[-1]["detail"]
                                        for c in cases)):
        raise ValueError("Unseen binding or an unexamined contradicting response")
    training = sorted({r[f] for i in ids for r in rows[i-width:i+2] for f in ("before", "event")})
    program = query["material"]["program"]
    expected = check_program(cases, key, program)
    material = dict(version=1, span=16, input=current, command=command, width=width,
                    selected=columns, cases=cases, training=training, program=program)
    reads = sorted([rows[0]["before"], *(r["event"] for r in rows)])
    rebuilt = dict(before=before, definition=canonical(material), material=material,
                   key=key, expected=expected, reads=reads)
    if canonical(query) != canonical(rebuilt):
        raise ValueError("Context experiment does not reconstruct from the available prefix")
    return expected


def checked_answer(contract, row, event, prior, response, receipt, prediction, groups):
    q = contract["question"]
    query = contract["subject"][-1]
    question = dict(kind="context_transfer", window="ordered_receipt", question=q, obligation=query)
    if (contract.get("public_query") != question or row.get("public_query") != question
            or prediction["predicted_values"].get("question-"+q) != contract
            or not set(query["reads"]) <= set(prediction["event_reads"])
            or q != canonical(["relation", ["context_transfer", query["definition"], query["key"]]])):
        raise ValueError("Unfrozen context prediction")
    expected = checked_prediction(query, event["before_ref"], event["action"], receipt)
    reading = change_readout(prior, response) if receipt_boundary(event, prior, response) == "continuous" else None
    actual = reading and reading["detail"]
    outside = outside_confirmation_sources(groups, event["event_id"], query["material"]["training"])
    if row.get("observed") != dict(definition=query["definition"], actual=actual, outside=outside):
        raise ValueError("Changed context readout or confirmation group")
    if actual is None:
        return "pending", "context_unread"
    if not outside:
        return "resolved", "context_training_group"
    return "resolved", "context_supported" if actual == expected else "context_refuted"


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
            if result != "not_served":
                by_use[use["binding"]] = row
                by_scope[scope] = row
    paid = [r for r in rows if r["outcome"] != "not_served"]
    ranked = [dict(event=step["event"], **step["context_ranking"]) for step in steps if step.get("context_ranking")]
    compared = [r for r in ranked if r["status"] == "compared"]
    return dict(offers=len(rows), served=len(paid), selected=sum(r["selected"] for r in rows),
                rank_tests=len(compared), command_changes=sum(r["command_changed"] for r in compared), rankings=ranked,
                outcomes=dict(results), repeated_bindings=sum(r["previous_dispatch"] is not None for r in paid),
                same_definition=sum(r["reuse"] == "same_definition" for r in paid),
                refined=sum(bool(r["columns"]) for r in paid), observations=rows)


def rank_dependency(arb):
    """Remove the whole experiment family only from this frozen ranking."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking

    if arb.get("action_comparison_version") != 3 or arb.get("service_vote_version") != 1:
        return None
    offers = [p for p in arb["candidates"] if p["ready"]]
    excluded = {p["question"] for p in offers if p["reason"] == "test_context_transfer"}
    ready = set(arb["ranking_ready"])
    if not excluded:
        return None
    priority = frozen_history_priority(arb)

    def rank(candidates, eligible, check):
        choice, scope, _ = frozen_offer_ranking(candidates, eligible, arb["service_index"], priority=priority,
                                                compatible=True, arbitration=arb, check_report=check)
        if check and choice != arb["choice"]:
            raise ValueError("Could not reproduce the original context experiment ranking")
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
    return dict(status="compared", actual=actual, without_context=other,
                command_changed=actual["action"] != other["action"],
                leader_changed=actual["question"] != other["question"],
                scope_changed=actual["scope"] != other["scope"])
