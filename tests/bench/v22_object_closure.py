"""Reconstruct complete object and withdrawal paths from independently verified inputs."""
from collections import Counter, defaultdict

from scripts.v22_operational import action, digest, require


def reference(row):
    return {k: row[k] for k in ("step", "event", "command", "action", "before", "decision", "prefix")}


def withdrawal(row, paid):
    """Keep the supplier as the unit of withdrawal even on same-command retries."""
    groups = {}
    for item in row["refused"]:
        order = item["order"]
        key = item["supplier"]
        require(item["decision"] == row["decision"] and item["issued"] == row["action"]
                and key not in item["issued_supplier"] and key not in paid
                and item["missing"], "withdrawal got credit or lost its reason")
        attempt = list(action(item["attempted"]))
        block = groups.setdefault(order, dict(order=order, attempted=attempt, removed=[]))
        require(block["attempted"] == attempt, "multiple actions in one trial")
        for mismatch in item["missing"]:
            reason, target, observed = (mismatch[k] for k in ("reason", "target", "observed"))
            require(reason == "protected" or (reason == "omitted" and observed is None)
                    or (reason == "overwritten" and observed is not None and target[:2] == observed[:2]
                        and target != observed), "unsupported withdrawal condition")
        block["removed"].append({k: item[k] for k in ("supplier", "kind", "question", "missing")})
    require(list(groups) == list(range(1, row["retries"]+1))
            and [f for block in groups.values() for f in block["removed"]] == row["failures"],
            "missing or reordered arbitration retry")
    if not groups:
        return None
    for order, trial in groups.items():
        trial["reselected"] = groups[order+1]["attempted"] if order < len(groups) else row["action"]
    issued = row["refused"][0]["issued_supplier"]
    require(all(i["issued_supplier"] == issued for i in row["refused"]) and paid.issubset(issued),
            "reassignment of settled suppliers")
    return dict(**reference(row), retries=list(groups.values()), issued=issued)


def member_image(positions, origin):
    return frozenset((x+origin[0], y+origin[1], v) for x, y, v in positions)


def direct_index(payments, steps, *, indexed=False):
    """Index actual payments, including readers after the first consumed proposal."""
    by_source = defaultdict(list)
    seen = set()
    for paid in payments:
        identity = paid["event"], paid["supplier"]
        require(identity not in seen, "duplicate paid object")
        seen.add(identity)
        goals = frozenset(tuple(t[:3]) for t in paid["goals"])
        members = paid["members"]
        require(len(goals) == len(members) == len(paid["goals"]) and
                goals == member_image(members, paid["origin"]), "partial later payment")
        for i, (ref, binding) in enumerate(paid["source_atoms"], 1):
            require(ref in steps and steps[ref]["step"] < paid["step"], "noncausal payment dependency")
            by_source[ref, member_image(members, binding)].append(
                (paid, binding, i) if indexed else (paid, binding))
    return by_source


def payment_key(row, payment):
    """Bind paid output to its exact decision, receipt and original supplier."""
    fields = ("event", "step", "action", "program", "origin", "group", "supplier", "question",
              "members", "goals", "observed", "positive", "negative", "source_atoms", "primary", "changed", "hit")
    return digest([reference(row), [payment[k] for k in fields]])


def question_outcomes(offers, refused, paid):
    # An issued question may also have dropped or withdrawn alternative suppliers.
    rejected = {r["supplier"] for r in refused if r["kind"] == "operational"}
    outcomes = {}
    for item in offers:
        key = item["supplier"]
        status = 3 if key in paid else 2 if key in rejected else int(item["admitted"])
        outcomes[item["question"]] = max(status, outcomes.get(item["question"], 0))
    labels = ("not_admitted", "read_without_issue", "withdrawn", "signed")
    return dict(Counter(labels[code] for code in outcomes.values()))


def validate_payment(row, use):
    q = digest(["operational", [use["program"], use["origin"], use["group"]]])
    require(q == use["question"] and use["supplier"] == digest(["operational", [q, row["action"]]])
            and all(use[k] == row[k] for k in ("step", "event", "action", "segment"))
            and use["supplier"] not in {r["supplier"] for r in row["refused"]}, "crossed paid handoff")
    received = use["observed"]
    goals = use["goals"]
    require(goals and all(len(g) == 4 for g in goals), "empty or partial answer")
    require((received is None and use["hit"] is None) or
            (isinstance(received, list) and len(received) == len(goals)
             and all(type(c) is int and 0 <= c <= 255 for c in received)
             and use["hit"] is (received == [g[3] for g in goals])), "changed handoff result")
    ids = use["positive"] + use["negative"]
    require(use["positive"] and use["negative"] and len(ids) == len(set(ids)) and
            all(type(i) is int and 1 <= i <= len(use["source_atoms"]) for i in ids), "unbound source role")


def first_paid_answer(use, index, rows):
    """Find a later output using this exact observed answer, including confirmed holds."""
    domain = frozenset(tuple(t[:3]) for t in use["goals"])
    nxt = use["next_consumption"]
    if nxt:
        require(nxt["event"] in rows and use["step"] < nxt["step"] == rows[nxt["event"]]["step"]
                and 0 <= nxt["served"] <= nxt["ready"], "crossed first reader")
    received = use["observed"]
    choices = index.get((use["event"], domain), ())
    if not choices:
        require(not nxt or not nxt["served"], "missing issued reader")
        return None, False
    require(nxt and received is not None, "issued without observed input")
    first_count = 0
    best = None
    for other, binding, i in choices:
        require(other["step"] >= nxt["step"], "consumer precedes first reader")
        atom = [use["event"], binding]
        if other["event"] == nxt["event"] and binding == nxt["binding"] and other["program"] == nxt["program"]:
            first_count += 1
        positive = i in other["positive"]
        if not positive and i not in other["negative"]:
            continue
        u, v = other["origin"]
        x0, y0 = binding
        restored = {(x-u+x0, y-v+y0, prior): new if positive else prior
                    for x, y, prior, new in other["goals"]}
        require(restored.keys() == domain and (not positive or other["action"][0] == use["action"][0]),
                "changed response support")
        after = [restored[tuple(t[:3])] for t in use["goals"]]
        require(after == received, "different answer at original bound members")
        if best and (best["step"], best["supplier"]) <= (other["step"], other["supplier"]):
            continue
        delta = [[x, y, predicted, actual] for (x, y, _, predicted), actual
                 in zip(use["goals"], after, strict=True) if predicted != actual]
        require(not delta or other["program"] != use["program"], "same version changed a prediction")
        best = dict(**reference(rows[other["event"]]), program=other["program"], supplier=other["supplier"],
                    question=other["question"], role="positive" if positive else "hold_contrast",
                    source=atom, position=i, moved=binding != other["origin"], origin=other["origin"],
                    primary=other["primary"], difference=delta, hit=other["hit"])
    require(first_count == nxt["served"], "first payment has different readers")
    return best, best is None


def split_sources(uses):
    """Follow only strict subgroups of a refuted answer into paid supports.

    This measures use of the old observation as evidence. The later command
    can be different, so these rows cannot establish whole-object repair.
    """
    by_site = defaultdict(list)
    refuted = {}
    for use in uses:
        if use["hit"] is not False:
            continue
        key = (use["event"], use["supplier"])
        domain = {tuple(t[:3]): i for i, t in enumerate(use["goals"])}
        refuted[key] = (domain, use)
        for site in domain:
            by_site[use["event"], site].append(key)
    pending = defaultdict(lambda: defaultdict(list))
    for use in uses:
        u, v = use["origin"]
        for role, rows in (("positive", use["positive"]), ("hold_contrast", use["negative"])):
            for index in rows:
                event, binding = use["source_atoms"][index-1]
                a, b = binding
                x, y, old, _ = use["goals"][0]
                candidates = by_site.get((event, (x-u+a, y-v+b, old)))
                if not candidates:
                    continue
                answer = {(x-u+a, y-v+b, c): value if role == "positive" else c
                          for x, y, c, value in use["goals"]}
                for key in candidates:
                    domain, source = refuted[key]
                    if not answer.keys() < domain.keys():
                        continue
                    require(source["step"] < use["step"] and
                            all(source["observed"][domain[s]] == value for s, value in answer.items()),
                            "subgroup does not explain the observed members")
                    members = sorted(domain[site]+1 for site in answer)
                    pending[key][use["event"]].append(dict(
                        supplier=use["supplier"], program=use["program"], question=use["question"],
                        role=role, position=index, binding=binding, members=members, primary=use["primary"],
                        hit=use["hit"], step=use["step"], event=use["event"]))
    answers = {}
    for key, by_event in pending.items():
        domain, source = refuted[key]
        missed = {i for i, (g, v) in enumerate(zip(source["goals"], source["observed"], strict=True), 1)
                  if g[3] != v}
        for group in by_event.values():
            positions = [i for part in group for i in part["members"]]
            if len(positions) != len(domain) or len(set(positions)) != len(domain):
                continue
            if len({part["supplier"] for part in group}) != len(group):
                continue
            if key in answers and answers[key]["step"] <= group[0]["step"]:
                continue
            for part in group:
                part["refuted_members"] = sorted(missed.intersection(part["members"]))
            answers[key] = dict(event=group[0]["event"], step=group[0]["step"], sources=group,
                                outcome="miss" if any(i["hit"] is False for i in group) else
                                ("hit" if all(i["hit"] is True for i in group) else "unknown"))
    return answers


def handoffs(game, ledger, *, comparisons=None):
    """Use audited decisions and replies. Never join independent capability counters."""
    rows = {r["event"]: r for r in ledger.rows}
    require(len(rows) == len(ledger.rows) and [r["step"] for r in ledger.rows] == list(range(1, len(rows)+1)),
            "non-unique action order")
    direct = direct_index(ledger.uses, rows, indexed=True)
    paths, groups, actual = [], defaultdict(lambda: defaultdict(list)), defaultdict(list)
    totals = Counter(actions=len(rows))
    later, corrected, pairs, linked = set(), set(), set(), set()
    for use in ledger.uses:
        event, supplier = use["event"], use["supplier"]
        require(event in rows, "missing delivery event")
        row = rows[event]
        validate_payment(row, use)
        actual[event].append(payment_key(row, use))
        reuse, unrelated = first_paid_answer(use, direct, rows)
        key = (event, supplier)
        control = None if comparisons is None else comparisons.get(key)
        if control:
            require(use["primary"] and use["changed"] and control["id"] in use["pairs"]
                    and control["id"] in row["pairs"] and control["alternative"] == row["comparisons"]["early"]
                    and control["alternative"] != row["action"], "different control trial")
            linked.add(key)
            if control.get("reproduced") and control["status"] == "selected_only":
                require(use["hit"] is True, "arm hit disagrees with original")
                pairs.add(control["id"])
                totals["selected_only"] += 1
        totals["primary" if use["primary"] else "secondary"] += 1
        if reuse:
            later.add(reuse["event"])
            totals["reused"] += 1
            totals["reused_as_"+reuse["role"]] += 1
            totals["moved"] += int(reuse["moved"])
            if reuse["difference"]:
                totals["refutation_reused"] += 1
                if reuse["role"] == "positive" and reuse["hit"] is True:
                    totals["corrected_hit"] += 1
                    corrected.add(reuse["event"])
                if reuse["role"] == "hold_contrast":
                    totals["refutation_as_contrast"] += 1
            else:
                totals["confirmed_reused"] += 1
        fate = {None: "unknown", True: "confirmed", False: "refuted"}[use["hit"]]
        totals[fate] += 1
        totals["other_dependency"] += int(unrelated)
        totals["payments"] += 1
        path = dict(**reference(row), supplier=supplier, question=use["question"], program=use["program"],
                    goals=use["goals"], received=use["observed"], verdict=fate, changed=use["changed"],
                    first_reader=use["next_consumption"], reuse=reuse, control=control)
        groups[event][use["question"]].append(path)
        paths.append(path)
    require(not comparisons or linked == comparisons.keys(), "unattached fork")
    split = split_sources(ledger.uses)
    for path in paths:
        partial = split.get((path["event"], path["supplier"]))
        path["split"] = partial
        if partial:
            totals["split_evidence"] += 1
            totals["split_"+partial["outcome"]] += 1
    totals["unique_split_events"] = len({r["event"] for r in split.values()})
    windows = []
    for start in range(0, len(ledger.rows), 5):
        part = ledger.rows[start:start+5]
        end = part[-1]["step"]
        outcomes = Counter()
        for row in part:
            event = row["event"]
            require(row["payments"] == actual[event] and row["opportunities"].get("signed", 0) == len(groups[event]),
                    "paid event or question differs")
            outcomes.update({k: n for k, n in row["opportunities"].items() if k != "signed"})
        for family in (family for row in part for family in groups[row["event"]].values()):
            if all(p["received"] is None for p in family):
                outcomes["awaiting_receipt"] += 1
            elif not any(p["reuse"] and p["reuse"]["step"] <= end for p in family):
                outcomes["awaiting_reuse"] += 1
            else:
                outcomes["reused_in_window"] += 1
        require(sum(outcomes.values()) == sum(sum(r["opportunities"].values()) for r in part),
                "overlapping handoff buckets")
        windows.append(dict(first=start+1, last=end, tail=len(part)<5, outcomes=dict(outcomes)))
    totals.update(questions=sum(sum(r["opportunities"].values()) for r in ledger.rows),
                  unique_later_events=len(later), unique_corrected_events=len(corrected), unique_pairs=len(pairs))
    return dict(game=game, counts=dict(totals), windows=windows, paths=paths, causal_authority=False)


def same_postcondition(payment, plan):
    changes = sorted(t for t in payment["goals"] if t[2] != t[3])
    holds = {tuple(t[:3]) for t in payment["goals"] if t[2] == t[3]}
    reserved = set(map(tuple, plan["holds"]))
    return (bool(changes) and changes == plan["goals"] and holds <= reserved
            and not {tuple(t[:2]) for t in changes}.intersection(t[:2] for t in reserved))


def later_comparison(other, row, chain, cases, excluded, arms, events):
    """Bind the early ablation of the later command to its own physical arm."""
    opponent = row.get("comparisons", {}).get("early")
    ids = [test["id"] for test in chain.get("early", ())]
    require(len(ids) <= 1, "multiple early alternatives for a later issue")
    if not ids:
        require(not other["primary"] or opponent is None or opponent == row["action"],
                "missing early ablation of a later issue")
        return dict(alternative=opponent, status="unchanged" if opponent == row["action"] else "not_paired")
    key, = ids
    case = cases.get(key)
    plan = case["plan"] if case else excluded.get(key)
    require(plan and plan["prefix"] == row["prefix"] and plan["step"] == row["step"]
            and plan["command"] == row["command"] and plan["decision_sha256"] == row["decision"]
            and plan["selected"] == row["action"] != opponent == plan["alternative"]
            and other["supplier"] in plan["suppliers"] and same_postcondition(other, plan)
            and "early" in plan["reasons"] and key in other["pairs"], "later contrast changed supplier or target")
    data = dict(alternative=opponent, id=key, goals=plan["goals"], holds=plan["holds"])
    if not case:
        require(plan["excluded"] and chain["early"][0]["verdict"] == "excluded", "unexplained exclusion")
        return dict(data, status="excluded")
    witness = chain["early"][0]
    pair = arms[witness["arm"]]
    proof = pair["evidence"]
    selected = proof["selected"]
    same = selected.get("receipt") == digest(events[other["event"]]["response"])
    require(witness["arm"] == pair["index"] and case["verdict"] == witness["verdict"]
            and pair["selected_reproduced"] == witness["reproduced"] == same,
            "later branch not bound to receipt")
    aligned = all(r["status"] == "aligned" for r in proof.values())
    require(set(proof) == {"selected", "alternative"} and
            aligned == (case["verdict"] != "incomparable"), "unbound later branch")
    if aligned:
        for side in ("selected", "alternative"):
            effect = case["effects"][side]
            require(len(effect["changes"]) == len(plan["goals"]) and len(effect["holds"]) == len(plan["holds"])
                    and effect["hit"] is (all(effect["changes"]) and all(effect["holds"])),
                    "partial later branch outcome")
        a, b = (case["effects"][k]["hit"] for k in ("selected", "alternative"))
        require(case["verdict"] == (("both" if b else "selected_only") if a else
                                    ("alternative_only" if b else "neither")), "incorrect later paired result")
    return dict(data, status=case["verdict"], reproduced=same, arm=pair["index"],
                responses={k: v["sha256"] for k, v in proof.items()}, effects=case.get("effects"))


def verified_handoffs(game, ledger, report, linked, timeline):
    """Read raw-pair comparisons only after the complete wire audit."""
    require(report["game"] == linked["game"] == game, "different handoff game")
    cases = {r["plan"]["id"]: r for r in report["cases"]}
    excluded = {p["id"]: p for p in report.get("excluded", ())}
    observations = {r["event"]: r for r in timeline if r["action"][0] != 0}
    steps = {row["event"]: row for row in ledger.rows}
    require(len(steps) == len(observations) == len(ledger.rows) and steps.keys() == observations.keys(),
            "different issued events")
    matches = {}
    for use, chain in zip(ledger.uses, linked["chains"], strict=True):
        require(all(use[k] == chain[k] for k in ("step", "event", "supplier", "action", "law", "origin")),
                "different paid source")
        row = steps[use["event"]]
        original = observations[use["event"]]
        require(all(row[k] == original[k] for k in ("step", "command", "prefix", "decision"))
                and list(original["action"]) == row["action"], "unrelated independent receipt")
        if use["primary"] and use["changed"]:
            comparison = later_comparison(use, row, chain, cases, excluded, report["arms"], observations)
            require("id" in comparison, "changed control without a matching plan")
            comparison["issued"] = issued_reference(row, use)
            matches[use["event"], use["supplier"]] = comparison
    return handoffs(game, ledger, comparisons=matches)


def issued_reference(row, use):
    return dict(**reference(row), question=use["question"], program=use["program"], supplier=use["supplier"])


def followup_paths(report):
    """Resolve each actual reuse back to its own independently checked payment.

    A successful contrast on the source decision (or a neighbouring supplier)
    cannot validate a revised answer. Even a reproduced early ablation is
    attributed to the decision, not to an individual program in isolation.
    """
    paths = report["paths"]
    by_key = {(r["event"], r["supplier"]): r for r in paths}
    require(len(by_key) == len(paths) == report["counts"].get("payments", 0), "repeated response owner")
    counts = Counter(links=0, corrected=0, corrected_hit=0, compared=0, selected_only=0,
                     corrected_selected_only=0)
    links, events, pairs = [], set(), set()
    for row in paths:
        expected = [g[3] for g in row["goals"]]
        received = row["received"]
        verdict = ("unknown" if received is None else "confirmed" if received == expected else "refuted")
        require(row["verdict"] == verdict and (received is None or len(expected) == len(received)),
                "different source verdict")
        control = row["control"]
        if control is not None:
            require(row["changed"] and control.get("issued") == issued_reference(row, row)
                    and control["alternative"] != row["action"] and same_postcondition(row, control),
                    "foreign paired receipt")
        use = row["reuse"]
        if use is None:
            continue
        key = (use["event"], use["supplier"])
        later = by_key.get(key)
        require(later and issued_reference(later, later) == issued_reference(use, use)
                and later["step"] > row["step"] and use["source"][0] == row["event"]
                and received is not None, "reuse points to a different issue")
        positive = use["role"] == "positive"
        require(positive or use["role"] == "hold_contrast", "unknown response role")
        u, v = use["origin"]
        a, b = use["source"][1]
        image = {(x-u+a, y-v+b, old): new if positive else old for x, y, old, new in later["goals"]}
        require(len(image) == len(row["goals"]) == len(later["goals"])
                and image.keys() == {tuple(t[:3]) for t in row["goals"]}
                and [image[tuple(t[:3])] for t in row["goals"]] == received
                and (not positive or row["action"][0] == later["action"][0])
                and use["moved"] is ((u, v) != (a, b)), "different rebound answer")
        delta = [[x, y, guess, actual] for (x, y, _, guess), actual in zip(row["goals"], received, strict=True)
                 if guess != actual]
        require(use["difference"] == delta and (not delta or later["program"] != row["program"])
                and use["hit"] is {"confirmed": True, "refuted": False, "unknown": None}[later["verdict"]],
                "unbound correction or followup verdict")
        corrected = positive and bool(delta)
        probe = later["control"]
        compared = None
        if probe:
            require(use["primary"] and probe.get("issued") == issued_reference(later, later),
                    "different primary followup")
            if probe.get("reproduced") and probe["status"] in ("selected_only", "alternative_only", "both", "neither"):
                compared = dict(id=probe["id"], outcome=probe["status"], arm=probe["arm"],
                                responses=probe["responses"])
        gain = bool(compared and compared["outcome"] == "selected_only")
        require(not gain or use["hit"] is True, "followup gain on missed target")
        counts["links"] += 1
        counts["corrected"] += int(corrected)
        counts["corrected_hit"] += int(corrected and use["hit"] is True)
        counts["compared"] += int(compared is not None)
        counts["selected_only"] += int(gain)
        if corrected and gain:
            counts["corrected_selected_only"] += 1
            events.add(later["event"])
            pairs.add(compared["id"])
        links.append(dict(source=issued_reference(row, row), changed=row["changed"], verdict=verdict,
                          answer=digest([row["goals"], received]), role=use["role"], binding=use["source"][1],
                          position=use["position"], correction=delta if corrected else None,
                          consumer=issued_reference(later, later), origin=use["origin"], moved=use["moved"],
                          primary=use["primary"], consumer_changed=later["changed"], outcome=later["verdict"],
                          comparison=compared))
    counts.update(unique_corrected_selected_events=len(events), unique_corrected_selected_pairs=len(pairs))
    require(len(links) == report["counts"].get("reused", 0)
            and counts["corrected_hit"] == report["counts"].get("corrected_hit", 0), "lost issued reuse")
    return dict(game=report["game"], counts=dict(counts), paths=links, causal_authority=False)


def subsequent(use, index, steps, chains, cases, excluded, arms, events):
    """Never combine a shifted proposal with a different supplier's hit."""
    target = frozenset(tuple(t[:3]) for t in use["goals"])
    result = dict(issued=None, moved=None, moved_primary_hit=None)
    choices = index.get((use["event"], target), ())
    for other, binding in choices:
        moved = other["origin"] != binding
        eligible = dict(issued=True, moved=moved,
                        moved_primary_hit=moved and other["primary"] and other["hit"] is True)
        for name, allowed in eligible.items():
            if not allowed:
                continue
            row = steps[other["event"]]
            current = result[name]
            if current is not None and (row["step"], other["supplier"]) >= (current["step"], current["supplier"]):
                continue
            require(use["step"] < row["step"] and row["step"] >= use["next_consumption"]["step"],
                    "issue precedes consumption")
            result[name] = dict(**reference(row), source=[use["event"], binding], supplier=other["supplier"],
                                origin=other["origin"], moved=moved, program=other["program"], primary=other["primary"],
                                goals=other["goals"], hit=other["hit"])
    later = result["moved_primary_hit"]
    if later:
        other = next(paid for paid, binding in choices if paid["event"] == later["event"] and
                     paid["supplier"] == later["supplier"] and binding == later["source"][1])
        event = other["event"]
        later["comparison"] = later_comparison(other, steps[event], chains[event, other["supplier"]],
                                                cases, excluded, arms, events)
    return result


def next_uses(use, by_event, steps):
    """Follow the exact source preimage. A different offer may have shifted without winning."""
    nxt = use["next_consumption"]
    later = steps[nxt["event"]]
    require(use["step"] < later["step"] == nxt["step"] and 0 <= nxt["served"] <= nxt["ready"],
            "invalid successor order")
    atom = [use["event"], nxt["binding"]]
    issued = []
    for other in by_event[nxt["event"]]:
        if other["program"] != nxt["program"] or atom not in other["source_atoms"]:
            continue
        current = {(x+nxt["binding"][0], y+nxt["binding"][1], v) for x, y, v in other["members"]}
        rebound = {(x+other["origin"][0], y+other["origin"][1], v) for x, y, v in other["members"]}
        require(current == {tuple(t[:3]) for t in use["goals"]}
                and rebound == {tuple(t[:3]) for t in other["goals"]}
                and len(rebound) == len(other["goals"]) == len(current), "successor dropped bound members")
        issued.append(dict(supplier=other["supplier"], origin=other["origin"], hit=other["hit"],
                           moved=other["origin"] != nxt["binding"], primary=other["primary"],
                           goals=other["goals"]))
    require(len(issued) == nxt["served"], "reuse lacks a paid successor")
    return dict(**reference(later), program=nxt["program"], source=atom,
                version_changed=nxt["program"] != use["program"], admitted=nxt["ready"], issued=issued)


def checked_selection(use, chain, steps, deletions, cases, arms, events):
    row = steps[use["event"]]
    require(row["source"] == "operational" and use["primary"] and use["changed"] and use["hit"]
            and chain["complete"] and chain["discriminated"] and use["next_consumption"]["ready"],
            "unverified global object selection")
    early, = chain["early"]
    case = cases[early["id"]]
    plan, arm = case["plan"], arms[early["arm"]]
    require(case["verdict"] == "selected_only" and arm["selected_reproduced"]
            and case["effects"]["selected"]["hit"] and not case["effects"]["alternative"]["hit"]
            and len(case["effects"]["selected"]["changes"]) == len(plan["goals"])
            and len(case["effects"]["selected"]["holds"]) == len(plan["holds"])
            and all(case["effects"]["selected"]["changes"]) and all(case["effects"]["selected"]["holds"])
            and plan["prefix"] == row["prefix"] and plan["command"] == row["command"]
            and plan["step"] == use["step"] and plan["decision_sha256"] == row["decision"]
            and plan["selected"] == row["action"] != plan["alternative"] == row["comparisons"]["early"]
            and "early" in plan["reasons"] and plan["id"] in use["pairs"]
            and use["supplier"] in plan["suppliers"] and same_postcondition(use, plan),
            "unbound full-domain intervention")
    evidence = arm["evidence"]
    require(set(evidence) == {"selected", "alternative"}
            and evidence["selected"]["receipt"] == digest(events[use["event"]]["response"])
            and all(r["status"] == "aligned" for r in evidence.values()), "reply not reproduced")
    tested = deletions[use["fixed_target"]]
    require(tested["version"] == use["program"] and tested["goal_offsets"] == digest(use["members"])
            and tested["goal_size"] == len(use["goals"]) == len(use["members"]) >= 2
            and digest([use["program"], tested["support"]]) == use["fixed_target"]
            and all(steps[ref]["step"] < row["step"] for ref in tested["support"])
            and {ref for ref, _ in use["source_atoms"]} <= set(tested["support"]),
            "stale or partial member evidence")
    return row, plan, case, arm, evidence, tested


def success(use, chain, steps, by_event, deletions, cases, arms, events):
    row, plan, case, arm, evidence, tested = checked_selection(use, chain, steps, deletions, cases, arms, events)
    witnesses = {name: tested["readings"][name] for name in use["readings"]}
    require(witnesses and all(x["status"] == "separated" and x["witness"]
                              and x["witness"]["left_answer"] != x["witness"]["right_answer"]
                              for x in witnesses.values()), "no separating evidence for chosen reader")
    family = {}
    if "reader_codes" in use:
        family["codes"] = use["reader_codes"]
    if "axis_agreement" in use or "axis_deletions" in tested:
        from scripts.v22_object_history import sufficient_readings
        readings = sufficient_readings(use)
        cuts = tested.get("axis_deletions", [])
        require(len(readings) > 1 and [e["axes"] for e in cuts] == readings
                and cuts[0]["readings"] == witnesses, "missing sufficient reading family")
        for item in cuts:
            require(set(item["axes"]) == set(item["readings"])
                    and all(x["status"] == "separated" and x["witness"]
                            and x["witness"]["left_answer"] != x["witness"]["right_answer"]
                            for x in item["readings"].values()), "unproven alternative projection")
        family["axis_deletions"] = cuts
    later = next_uses(use, by_event, steps)
    return dict(**reference(row), **family, supplier=use["supplier"], program=use["program"], law=use["law"],
                members=use["members"], sources=use["source_atoms"], readings=witnesses,
                code=use.get("reader_code"), deletion=use["fixed_target"], basis=use["basis"], origin=use["origin"],
                goals=plan["goals"], holds=plan["holds"], branch=plan["id"], alternative=plan["alternative"],
                arm=arm["index"], responses={k: v["sha256"] for k, v in evidence.items()},
                effects=case["effects"], next=later)


def close_game(game, ledger, report, linked, timeline):
    """Only call after independent decision, original HTTP and branch reconstruction."""
    require(game == linked["game"] == report["game"], "cross-game object chain")
    rows = {r["event"]: r for r in ledger.rows}
    require(len(rows) == len(ledger.rows) and [r["step"] for r in ledger.rows] == list(range(1, len(rows)+1)),
            "ambiguous actual action order")
    events = {r["event"]: r for r in timeline if r["action"][0] != 0}
    require(list(events) == list(rows) and len(events) == sum(r["action"][0] != 0 for r in timeline),
            "different public actions")
    for r in ledger.rows:
        event = events[r["event"]]
        require(all(r[k] == event[k] for k in ("step", "command", "prefix", "decision"))
                and list(event["action"]) == r["action"], "different issued command")
    cases = {r["plan"]["id"]: r for r in report["cases"]}
    uses = defaultdict(list)
    for u in ledger.uses:
        row = rows[u["event"]]
        require(u["step"] == row["step"] and u["action"] == row["action"], "foreign paid claim")
        uses[u["event"]].append(u)
    direct = direct_index(ledger.uses, rows)
    excluded = {p["id"]: p for p in report.get("excluded", ())}
    chains = {(c["event"], c["supplier"]): c for c in linked["chains"]}
    from scripts.v22_object_history import scope_guards
    rejected, completed, limited = [], [], []
    for row in ledger.rows:
        rejected_row = withdrawal(row, {u["supplier"] for u in uses[row["event"]]})
        if rejected_row:
            rejected.append(rejected_row)
    for u, chain in zip(ledger.uses, linked["chains"], strict=True):
        require(all(u[k] == chain[k] for k in ("step", "event", "supplier", "action", "law", "origin")),
                "reordered supplier link")
        proof = ledger.deletions.get(u.get("fixed_target"), {})
        guards = scope_guards(u, proof)
        require(guards == u.get("scope_guards", []) == chain.get("scope_guards", []),
                "missing or borrowed role boundary")
        if guards:
            require(not chain["connected"], "domain guard claimed a known response")
            if chain["complete"] and chain["discriminated"]:
                row, plan, _, _, _, _ = checked_selection(u, chain, rows, ledger.deletions,
                                                          cases, report["arms"], events)
                limited.append(dict(**reference(row), supplier=u["supplier"], program=u["program"],
                                    branch=plan["id"], deletion=u["fixed_target"],
                                    restrictions=[dict(cut, atoms=[u["source_atoms"][i-1] for i in cut["rows"]])
                                                  for cut in guards]))
        if chain["connected"]:
            verified = success(u, chain, rows, uses, ledger.deletions, cases, report["arms"], events)
            verified["subsequent"] = subsequent(u, direct, rows, chains, cases, excluded, report["arms"], events)
            completed.append(verified)
    reissued = sum(bool(c["next"]["issued"]) for c in completed)
    require((len(completed), reissued) == (linked["verified"], linked["reissued"]),
            "inconsistent object chain totals")
    hits = [c["subsequent"]["moved_primary_hit"] for c in completed if c["subsequent"]["moved_primary_hit"]]
    discriminated = [h for h in hits if h["comparison"].get("reproduced") and
                     h["comparison"]["status"] == "selected_only"]
    counts = dict(actions=len(rows), connected=len(completed), reissued=reissued,
                  later_issued=sum(c["subsequent"]["issued"] is not None for c in completed),
                  later_moved=sum(c["subsequent"]["moved"] is not None for c in completed),
                  later_moved_primary_hit=len(hits), later_selected_only=len(discriminated),
                  later_unique_events=len({h["event"] for h in hits}),
                  later_unique_pairs=len({h["comparison"]["id"] for h in discriminated}),
                  translated=sum(c["basis"] == "translated" for c in completed),
                  reissued_elsewhere=sum(any(i["moved"] for i in c["next"]["issued"]) for c in completed),
                  reissued_hit=sum(any(i["hit"] is True for i in c["next"]["issued"]) for c in completed),
                  rebound_hit=sum(any(i["primary"] and i["hit"] is True and
                                      (c["basis"] == "translated" or i["moved"]) for i in c["next"]["issued"])
                                  for c in completed),
                  version_changed=sum(c["next"]["version_changed"] for c in completed), refusal_steps=len(rejected),
                  object_refusals=sum(i["kind"] == "operational" for r in ledger.rows for i in r["refused"]),
                  refused=sum(len(r["refused"]) for r in ledger.rows),
                  retries=sum(len(r["retries"]) for r in rejected))
    result = dict(game=game, counts=counts, successes=completed, withdrawals=rejected, causal_authority=False)
    if limited:
        counts["scope_limited"] = len(limited)
        result["scope_limited"] = limited
    return result


def coverage(games, budget=50):
    require(type(budget) is int and budget in (50, 300), "unbound object horizon")
    require(len({r["game"] for r in games}) == len(games), "duplicate object review")
    totals = Counter()
    for r in games:
        totals.update(r["counts"])
    return dict(games=len(games), counts=dict(totals), complete_horizon=len(games) == 25
                and all(type(r["counts"]["actions"]) is int and r["counts"]["actions"] == budget for r in games),
                success_games=sum(r["counts"]["connected"] > 0 for r in games),
                rejection_games=sum(r["counts"]["object_refusals"] > 0 for r in games),
                causal_authority=False)
