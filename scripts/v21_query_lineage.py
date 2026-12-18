"""Follow verified V21 query heads. Separate recorded event references from actual repeated readings."""
from collections import Counter
import re

from scripts.v19_action_coverage import legal_key
from scripts.v20_target_audit import require
from scripts.v21_effect_readers import port_condition


def indexed(records, key):
    result = {r[key]: r for r in records}
    require(len(result) == len(records), f"Duplicate query evidence for {key}")
    return result


def duties(binding):
    """The existing verify_binding check has rebuilt these scopes and keys from their typed definitions."""
    output = []
    for task in binding.get("duties", ()):
        rejected = binding["rejections"][task["rejection"] - 1]
        plan = rejected["plan"]
        answer = plan["projection"]["answers"][task["use"] - 1]
        requirement = answer["requirement"]
        port = plan["ports"][requirement["port"] - 1]
        # The sealed attempt binds condition.version to active_id(model).
        # A rule id names the output family, never its withdrawn guard version.
        # A separate per-port scope can survive a change in a sibling.
        condition = rejected["condition"]
        version = local = None
        if condition is not None:
            version = condition.get("version")
            require(isinstance(version, str) and re.fullmatch(r"mechanism-[0-9a-f]{64}", version)
                    and set(condition["reads"]) <= set(binding["reads"]), "Invalid frozen mechanism version")
            if "ports" in condition:
                local = port_condition(condition, rejected["evidence"], requirement["port"])["version"]
        output.append(dict(task, reader=port["reader"], rule=rejected["evidence"]["rule"],
                           mechanism_version=version, port_version=local,
                           requirement=requirement, forecast=answer["value"], gap=answer["gap"]))
    return output


def paid_uses(binding, outcome):
    """Keep questions without individual readings distinct from verified empty outstanding lists."""
    if "checks" not in outcome:
        require("duties" not in binding, "Lost the individual effects of a served request")
        return None
    tasks = duties(binding)
    checks = indexed(outcome["checks"], "duty")
    remaining = []
    for i, t in enumerate(tasks, 1):
        if t["status"] == "due":
            require(i in checks and t["reader"] in outcome["readers"], "Missing due reader in paid service")
            check = checks.pop(i)
            require((check["verdict"] == "unread") == (check["value"] is None),
                    "Missing value changed the outcome of a blocked reader")
            t["check"] = check
        if t["status"] not in ("due", "resolved") or t.get("check", {}).get("verdict") == "unread":
            remaining.append(i)
    require(not checks and remaining == outcome["remaining"] and outcome["complete"] is (not remaining),
            "Missing or invented outstanding sibling")
    return dict(duties=tasks, remaining=[tasks[i - 1]["key"] for i in remaining], complete=outcome["complete"])


def reuse(binding, prior, offer, before, retired):
    """Only link the same duty on the same request and full binding to its frozen previous event."""
    tasks = duties(binding)
    active = set(offer["readers"]) if offer else set()
    due = {t["key"] for t in tasks if t["status"] == "due" and t["reader"] in active}
    links = []
    for task in tasks:
        if task["status"] not in ("resolved", "waiting"):
            continue
        source = prior.get(task["previous"])
        require(source and source["action"] == binding["action"] and source["uses"],
                "Duty names another request, command or event")
        old, = [t for t in source["uses"]["duties"] if t["key"] == task["key"] and "check" in t]
        settled = task["status"] == "resolved"
        require((old["check"]["verdict"] != "unread") == settled and old["rule"] == task["rule"]
                and old["requirement"] == task["requirement"]
                and old["port_version"] == task["port_version"]
                and (task["port_version"] is not None or old["mechanism_version"] == task["mechanism_version"])
                and (settled or old["attempt"] == task["attempt"]), "Wrong prior effect or unread trial")
        residual = sorted(set(source["uses"]["remaining"]) & due)
        selected = bool(offer and offer["selected"] and offer["served"])
        # If a remaining sibling shares this reader, the prior result does
        # not demonstrate a smaller set of probes for the winning command.
        suppressed = bool(selected and task["reader"] and task["reader"] not in offer["readers"])
        source_version, current_version = old["mechanism_version"], task["mechanism_version"]
        # Unconditioned rules have no active mechanism to retire. Rebinding
        # can preserve a local measurement without restoring its old parent.
        withdrawn = retired.get(source_version) or retired.get(current_version)
        live = not withdrawn
        linked = bool(settled and live and residual and suppressed and before == source["event"])
        saved = task.get("rechecked")
        if saved is not None:
            from tests.bench.v14_computation_process import digest
            verified = dict(key=task["key"], event=task["previous"],
                            value=old["check"]["value"], verdict=old["check"]["verdict"])
            require(settled and digest(saved) == digest(dict(verified, seal=digest(verified)))
                    and saved["event"] in binding["reads"], "Recheck changed its original measured value")
        links.append(dict(previous=task["previous"], key=task["key"], status=task["status"],
                          source_version=source_version, current_version=current_version, port_version=task["port_version"],
                          previous_verdict=old["check"]["verdict"], siblings_due=residual,
                          retired=None if live else withdrawn, selected=selected, suppressed=suppressed,
                          next_choice_used_resolution=linked, measured_value_use=linked if saved is not None else None))
    return links


def dimensions(row, decision, check, previous):
    """ReceiptAudit has verified the context, command, complete source rows and their multiplicities."""
    plan, result = decision.get("receipt_dimensions"), check.get("receipt_dimensions")
    if plan is None:
        require(result is None, "Invented receipt source")
        return None
    require(plan["before"] == row["before"] and list(plan["command"]) == row["key"]
            and result["event"] == row["event"], "Receipt prediction changed its command")
    sources = []
    for ref, r in indexed(plan["rows"], "source").items():
        source = previous.get(ref)
        require(source and source["before"] == r["prior"] and source["action"] == row["action"]
                and source["receipt"] and source["receipt"]["actual"] == r["values"],
                "Receipt dimension borrowed the current or an unrelated result")
        sources.append(dict(source=ref, prior=r["prior"], multiplicity=r["multiplicity"],
                            service=bool(source["services"])))
    return dict(schema=plan["schema"], sources=sources, stage="after_selection", **result)


def revisions(check, ref):
    """Only the named retired version invalidates that rule. Do not attach sibling refutations."""
    output = []
    for revision in check.get("revisions", ()):
        old = revision.get("withdrawn")
        if isinstance(old, str):
            require(revision["event_ref"] == ref, "Revision on a different receipt")
            output.append(dict(withdrawn=old, replacement=revision.get("replacement"),
                               refutations=len(set(revision.get("refuted_queries", ())))))
    return output


class QueryLineage:
    """Read fully audited rows once in order. The query id alone survives RESET and is not a lineage key."""

    def __init__(self):
        self.events = {}
        self.last = None
        self.active = {}
        self.lineages = []
        self.retired = {}
        self.routes = {}

    def observe(self, row, decision, check, continuous):
        event, before, action = row["event"], row["before"], row["action"]
        batch = decision["query_batch"]
        require(event not in self.events and row["step"] == len(self.events) + 1
                and batch["before"] == before and action == decision["action"] == check["action"]
                and event == check["event_ref"], "Repeated or disconnected query receipt")
        if before != self.last:
            self.active.clear()
        receipt = dimensions(row, decision, check, self.events)
        current = dict(event=event, before=before, step=row["step"], group=row["group"], action=action,
                       effect_query_version=batch.get("effect_query_version"),
                       continuous=continuous, receipt=receipt, services=[], revisions=revisions(check, event),
                       retired_routes=[], attempts=[], changed=batch["changed"], without=batch["without"])
        if "endpoint_evidence_version" in batch:
            current["endpoint_evidence"] = check.get("query_endpoint_evidence", [])
            current["endpoint_rechecks"] = [dict(request=a["id"], **b["endpoint_recheck"])
                                             for a in batch["attempts"] for b in a["bindings"]
                                             if "endpoint_recheck" in b]
        offers = indexed(batch["proposals"], "question")
        results = indexed(check["query_results"], "question")
        require(set(results) == {key for key, p in offers.items() if p["served"]}, "Lost a paid probe")
        proposals = {}
        for p in offers.values():
            cmd = legal_key(p["action"], row["menu"])
            for request in p["requests"]:
                require((request, cmd) not in proposals, "Repeated offer for this request and binding")
                proposals[request, cmd] = p
        served = {}
        observations = {}
        for key, r in results.items():
            p = offers[key]
            require(p["action"] == action and r["event"] == event and r["requests"] == p["requests"]
                    and [o["id"] for o in r["outcomes"]] == r["requests"], "Misattributed query service")
            local = indexed(r["observations"], "id")
            require(set(local) == set(p["readers"]) and not (observations.keys() & local.keys()),
                    "Same receipt reader credited twice or detached from dispatch")
            observations.update(local)
            for o in r["outcomes"]:
                require(o["id"] not in served and set(o["readers"]) <= local.keys(), "Repeated or foreign answer")
                served[o["id"]] = (o, p)
        # Multiple requests can share one observation. It belongs to this event only.
        current["observations"] = observations
        for request, a in indexed(batch["attempts"], "id").items():
            head = self.active.get(request)
            if not head:
                lineage = dict(id=request, first=before, request=a["request"], first_gap=None, events=[])
                self.lineages.append(lineage)
                head = self.active[request] = dict(lineage=lineage, paid={}, last=None)
            lineage = head["lineage"]
            require(a["request"] == lineage["request"] and a["before"] == before and a["previous"] == head["last"]
                    and a["attempt"] == len(lineage["events"]) + 1, "Missing request predecessor")
            if a["request"]["use"] == "slot_route":
                require(a["request"]["proof"] not in self.routes, "Retired slot route resurfaced")
            if lineage["first_gap"] is None and a["reason"] != "ready":
                lineage["first_gap"] = dict(before=before, event=event, step=row["step"], reason=a["reason"])
            item = {k: a[k] for k in ("id", "attempt", "previous", "reason", "change", "version", "pending_since")}
            item.update(first=lineage["first"], bindings=[])
            for b in a["bindings"]:
                proposal = proposals.pop((request, legal_key(b["action"], row["menu"])), None)
                links = reuse(b, head["paid"], proposal, before, self.retired)
                item["bindings"].append(dict(action=b["action"], statuses=Counter(t["status"] for t in b.get("duties", ())),
                    question=proposal["question"] if proposal else None, uses=links,
                    prior_service_refs=sorted(head["paid"].keys() & set(b["reads"]))))
            current["attempts"].append(item)
            lineage["events"].append(event)
            head["last"] = before
            if request not in served:
                continue
            outcome, proposal = served.pop(request)
            binding, = [b for b in a["bindings"] if b["action"] == action]
            require(a["reason"] != "ready" and binding["readers"] == outcome["readers"],
                    "A non-blocked or unrelated reader was credited")
            used = paid_uses(binding, outcome)
            answer = dict(id=request, first=lineage["first"], event=event, step=row["step"], action=action,
                          question=proposal["question"], selected=proposal["selected"], readers=outcome["readers"],
                          status=outcome["status"], uses=used)
            current["services"].append(answer)
            head["paid"][event] = answer
            if a["request"]["use"] == "slot_route" and any(
                    "route" in observations[i]["excluded"] for i in outcome["readers"]):
                proof = a["request"]["proof"]
                self.routes[proof] = event
                current["retired_routes"].append(proof)
        require(not proposals and not served, "Response did not name an original request")
        for change in current["revisions"]:
            self.retired[change["withdrawn"]] = dict(event=event, step=row["step"], **change)
        if not continuous:
            self.active.clear()
        self.events[event] = current
        self.last = event

    def report(self):
        rows = list(self.events.values())
        return dict(lineages=self.lineages, steps=rows, counts=counts(rows))


def counts(rows):
    attempts = [a for r in rows for a in r["attempts"]]
    services = [q for r in rows for q in r["services"]]
    effects = [s["uses"] for s in services if s["uses"]]
    bindings = [b for a in attempts for b in a["bindings"]]
    links = [u for b in bindings for u in b["uses"]]
    dimensions = [r["receipt"] for r in rows if r["receipt"]]
    typed = all(r["effect_query_version"] in (1, 2) for r in rows)
    paid = [r for r in rows if r["services"]]
    additional = {}
    if any("endpoint_evidence" in r for r in rows):
        additional = dict(endpoint_evidence=sum(len(r.get("endpoint_evidence", ())) for r in rows),
                          endpoint_rechecks=sum(len(r.get("endpoint_rechecks", ())) for r in rows))
    return dict(**additional, effect_protocol="per_duty" if typed else "request_only", request_ids=len({a["id"] for a in attempts}), attempts=len(attempts),
                lineages=len({(a["id"], a["first"]) for a in attempts}),
                uses=Counter(d["status"] for d in services),
                service_events=len(paid), request_services=len(services),
                confirmation_groups=len({r["group"] for r in paid if r["group"]}),
                service_group_unknown=sum(r["group"] is None for r in paid),
                observation_rows=sum(len(r["observations"]) for r in rows),
                changed=sum(r["changed"] for r in rows), paid_with_duties=len(effects),
                complete=sum(e["complete"] for e in effects),
                check_verdicts=Counter(t["check"]["verdict"] for e in effects for t in e["duties"] if "check" in t),
                remaining_occurrences=sum(len(e["remaining"]) for e in effects),
                partial=sum(bool(e["remaining"]) and any(t.get("check", {}).get("verdict") not in (None, "unread")
                            for t in e["duties"]) for e in effects),
                bindings_read_prior_event=sum(bool(b["prior_service_refs"]) for b in bindings),
                prior_duty_states=Counter(u["status"] for u in links),
                next_choice_used_resolution=sum(any(u["next_choice_used_resolution"] for a in r["attempts"]
                                                    for b in a["bindings"] for u in b["uses"]) for r in rows) if typed else None,
                measured_value_use=sum(any(u["measured_value_use"] for a in r["attempts"]
                                           for b in a["bindings"] for u in b["uses"]) for r in rows)
                if rows and all(r["effect_query_version"] == 2 for r in rows) else None,
                receipt_dimensions=len(dimensions),
                receipt_outcomes=Counter(d["joint"] for d in dimensions),
                receipt_sources=sum(len(d["sources"]) for d in dimensions),
                mechanism_revisions=sum(len(r["revisions"]) for r in rows),
                slot_retirements=sum(len(r["retired_routes"]) for r in rows))
