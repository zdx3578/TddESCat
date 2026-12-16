"""Audit frozen action–object readers. Confirmation groups do not imply independent trials."""

from collections import Counter, defaultdict

from scripts.v14_effect_alternatives import ConfirmationGroups, source_assessment


def stability_contract(session):
    version = session.get("action_object_stability_version", 0)
    if (type(version) is not int or version not in (0, 1)
            or version and (session.get("action_object_contract_version") != 6
                            or session.get("cognitive_closure_version", 0) < 29)):
        raise ValueError("Unsupported action–object stability contract")
    return version


def check_stability_dispatch(decision, version):
    field = "action_object_stability_version"
    if version or field in decision:
        if not version or type(decision.get(field)) is not int or decision[field] != version:
            raise ValueError("Frozen action–object stability contract differs from its session")


def training_refs(contract, phase):
    if phase:
        return {r[k] for r in contract["public_query"]["sources"] for k in ("before", "event")}
    probe = contract["role_binding_probe"]
    return {*probe["reads"], *(probe.get("validation") or {}).get("reads", ())}


def phase_reading(expected, observed):
    if observed is None:
        observed = [None] * len(expected)
    if not expected or len(expected) != len(observed) or None in expected:
        raise ValueError("Invalid ordered interpretation domain")
    missing = [i for i, value in enumerate(observed) if value is None]
    conflict = any(b is not None and a != b for a, b in zip(expected, observed, strict=True))
    return ("refuted" if conflict else "unread" if missing else "supported"), missing


def reader_scope(contract, read, issued, phase, group, groups, digest, event=None):
    refs = sorted(training_refs(contract, phase).union(issued["training"], read["reads"]))
    if isinstance(groups, ConfirmationGroups):
        assessment = source_assessment(groups, event, refs)
    else:
        sources = sorted({groups.get(r, r) for r in refs})
        assessment = dict(source_groups=sources, source_outside=group not in sources)
    stage, definition = ("ordered_phase", read["model"]) if phase else ("joint_role_final", read["origin"])
    if phase and len(read["expected"]) == 1:
        stage = "endpoint_phase"
    purpose = dict(reason=contract["reason"], selected_control=contract.get("control_use") is not None)
    identity = digest([stage, purpose, read["unit"], read["version"], read["context"], read["scope"],
                       read["action"], definition, read["expected"]])
    return dict(group=group, **assessment,
                stage=stage, purpose=purpose, identity=identity, inputs=digest(refs))


def checked_stability(decision, check, verified, roles, event, units, groups, uses, digest):
    """The caller has checked the readers and answers against the original public observations."""
    ref = event["event_id"]
    group = groups[ref]
    answers = {a["question"]: a for a in (check.get("question_settlement") or {}).get("questions", ())}
    consumers = {u["consumer"]: u for u in uses}
    rows = []
    for contract in decision.get("question_contracts", ()):
        question = contract["question"]
        query = contract.get("public_query") or {}
        if query.get("kind") == "phase_response_contrast" and any(
                s["event"] not in groups or groups[s["event"]] != s.get("group") for s in query["sources"]):
            raise ValueError("Ordered phase source changed its original confirmation group")
        read = contract.get("action_object_read")
        phase = read is not None
        if phase:
            answer = (answers.get(question) or {}).get("observed") or {}
            if question not in verified or not answer.get("values"):
                raise ValueError("Missing original phase settlement for an action–object reader")
            result, missing = phase_reading(read["expected"], answer["values"])
        else:
            probe = contract.get("role_binding_probe") or {}
            read = (probe.get("action_object") or {}).get("read")
            if read is None or "joint" not in probe["premise"]:
                continue
            answer = (roles or {}).get(question)
            if question not in verified or not answer or answer.get("group") != group:
                raise ValueError("Missing original joint-role settlement for an action–object reader")
            missing = [] if answer["window"]["readable"] else [answer["window"]["index"]]
            result = "unread" if missing else "supported" if answer["anchors"] == read["expected"] else "refuted"

        kind = "phase_interpretations" if phase else "role_interpretations"
        issued = units[read["source"]][kind][read["context"], read["scope"]]
        if (issued["version"] != read["version"] or issued["issued_sequence"] >= event["sequence"]
                or read["before_ref"] != event["before_ref"] or read["action"] != event["action"]):
            raise ValueError("Stability reader detached from its original version, cutoff or command")
        scope = reader_scope(contract, read, issued, phase, group, groups, digest, ref)
        consumer = None
        if not missing:
            consumer = "action-object-read/" + digest([ref, question, read["unit"], read["version"]])
            use = consumers.pop(consumer, None)
            if not use or use["result"] != result:
                raise ValueError("Complete action–object reading differs from its actual consumer")
        rows.append(dict(scope, event=ref, question=question,
                         source=read["source"], issued_at=read["issued_at"], version=read["version"],
                         scope=read["scope"], action=read["action"],
                         result=result, missing=missing, consumer=consumer))
    expected = dict(version=1, rows=rows)
    actual = (check.get("action_object_unit") or {}).get("stability")
    if consumers or len({u["consumer"] for u in uses}) != len(uses) or digest(actual) != digest(expected):
        raise ValueError("Action–object stability omits or changes a frozen reader or its original sources")
    return expected


def _group_rates(groups):
    outcomes = {}
    for group, readings in groups.items():
        values = {r["result"] for r in readings}
        outcomes[group] = ("supported" if values == {"supported"} else
                           "mixed" if {"supported", "refuted"} <= values else
                           "refuted" if "refuted" in values else "unread")
    counts = Counter(outcomes.values())
    total = len(outcomes)
    decidable = counts["supported"] + counts["refuted"]
    return dict(outcomes=outcomes, counts=dict(counts), total=total, decidable=decidable,
                support_rate=counts["supported"]/total if total else None,
                unresolved_rate=(counts["unread"]+counts["mixed"])/total if total else None,
                decidable_support_rate=counts["supported"]/decidable if decidable else None)


def stability_outcomes(units, *, whole_prefix=False):
    """Keep historical verdicts immutable. A withdrawal only removes subsequent availability."""
    by_identity = defaultdict(lambda: defaultdict(list))
    consumers, withdrawn, earlier, questions = {}, {}, [], set()
    for unit in units:
        receipt = unit["source"]["event"]
        stability = unit["stability"]
        if type(stability.get("version")) is not int or stability["version"] != 1:
            raise ValueError("Unsupported action–object stability reading")
        for row in stability["rows"]:
            key = receipt, row["question"]
            if row["event"] != receipt or key in questions:
                raise ValueError("Duplicated or misattributed action–object probe")
            questions.add(key)
            by_identity[row["identity"]][row["group"]].append(row)
            consumer = row["consumer"]
            if consumer is not None:
                if consumer in consumers or consumer in withdrawn:
                    raise ValueError("Repeated or already withdrawn action–object consumer")
                consumers[consumer] = row
        for revision in unit["revisions"]:
            for w in revision.get("withdrawals", ()):
                consumer = w["consumer"]
                prior = consumers.get(consumer)
                if (consumer in withdrawn or w["withdrawn_at"] != receipt or revision["issued_at"] != receipt
                        or w["superseded_by"] != revision["version"] or w["version"] == revision["version"]
                        or (prior is None and whole_prefix)
                        or (prior is not None and (prior["version"], prior["source"]) !=
                            (w["version"], revision["source"]))):
                    raise ValueError("Withdrawal detached from the original action–object consumer or revision")
                if prior is None:
                    earlier.append(w)
                withdrawn[consumer] = w
    scopes = []
    for identity, groups in sorted(by_identity.items()):
        rows = [r for items in groups.values() for r in items]
        # A repeat may already have entered the later reader's training set.
        # Exclude that entire group from the outside denominator, never just its last answer.
        ungrouped = sorted({r["event"] for r in groups.pop(None, ())})
        unknown = {g for g, rs in groups.items() if any(r.get("source_status") == "unknown" for r in rs)}
        outside = {g: rs for g, rs in groups.items() if all(r["source_outside"] for r in rs)}
        overlap = {g: rs for g, rs in groups.items() if g not in outside and g not in unknown}
        description = {k: rows[0][k] for k in ("stage", "purpose", "source", "issued_at", "version", "scope", "action")}
        scopes.append(dict(identity=identity, **description, probes=len(rows), missing=sum(bool(r["missing"]) for r in rows),
                           events={g: sorted({r["event"] for r in rs}) for g, rs in groups.items()},
                           ungrouped=ungrouped, unknown_groups=sorted(unknown),
                           required=_group_rates(groups), outside=_group_rates(outside), overlap=_group_rates(overlap),
                           withdrawals=[withdrawn[r["consumer"]] for r in rows if r["consumer"] in withdrawn],
                           unwithdrawn=[r["consumer"] for r in rows if r["consumer"] and r["consumer"] not in withdrawn]))
    return dict(version=1, independent_sampling=False, probes=len(questions), consumers=len(consumers), withdrawals=len(withdrawn),
                prior_window_withdrawals=earlier, scopes=scopes)
