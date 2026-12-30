"""Independent trace from a newly exposed demand to the next actual use.

All perturbations apply strictly to the already published offer, before
arbitration. They never relabel actual history, recompute a later policy, or
infer the result of an action that was never observed.
"""
from collections import Counter, defaultdict

from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_generated_routes import RouteReview, verify_service
from scripts.v22_operational import digest, require
from scripts.v22_route_scope import bound, measure
from tests.bench.v22_dispatch_witnesses import bases, clauses, layer, leading, provenance


def prior_question(offer, invoice, step):
    """Earliest cover by the *currently admitted* roots, preserving the real chronology."""
    events = invoice["origins"]
    indices = {item["step"] for item in events.values()}
    require(len(indices) == len(events) and all(0 < i < step for i in indices), "future or repeated demand source")
    first = {name: min(events[r]["step"] for r in v["roots"]) for name, v in invoice["roles"].items()}
    related = sum(events[r]["command"] == role["command"] for role in invoice["roles"].values() for r in role["roots"])
    scope = offer["scope"]
    signal = [scope, [[k, v["demand"]] for k, v in sorted(invoice["roles"].items())]]
    return dict(demand=digest(signal), first_demand=max(first.values()), first_by_role=first, sources=len(events),
                same_command_supports=related, role_supports=sum(len(role["roots"]) for role in invoice["roles"].values()),
                confirmations=len(invoice["confirmation"]), missing_groups=len(invoice["unconfirmed"]))


def classify_effect(observed):
    if observed is None:
        return None
    throughout, endpoint = (len(observed[k]["violations"]) for k in ("throughout", "endpoint"))
    members = observed["member_results"]
    require(members and observed["goal"] == all(members), "partial answer claimed full goal")
    return dict(target=observed["goal"], members=len(members), matched=sum(members),
                safe=bool(observed["goal"] and not throughout and not endpoint),
                throughout=throughout, endpoint=endpoint, outside=observed["external"]["changed"],
                read_changes=observed["reads"]["changed"])


def read_invoice(plan, record, arms):
    """Only an independently executed supplier deletion can measure its consequence."""
    require(all(record[k] == plan[k] for k in ("id", "prefix", "selected", "alternative")),
            "different comparison")
    eligible = leading(plan) and record["reproduced"] is True
    complete = eligible and record["comparable"]
    progress = record["progress"]
    result = dict(reproduced=record["reproduced"], comparable=record["comparable"], direct=eligible,
                  progress=(progress[0]-progress[1]) if eligible and None not in progress else None,
                  target=None, safe=None, outside=None)
    if complete:
        selected, alternative = (classify_effect(arms[key]) for key in ("selected", "alternative"))
        result.update(target=int(selected["target"])-int(alternative["target"]),
                      safe=int(selected["safe"])-int(alternative["safe"]),
                      outside=selected["outside"]-alternative["outside"],
                      selected=selected, alternative=alternative)
    return result


def entries(rows):
    """Perturbations share a physical trial. Report it only once per prefix."""
    counts = Counter(paired_progress=0, paired_target=0, paired_safe=0, paired_outside=0,
                     progress_pairs=0, target_pairs=0, arbiter_pairs=0, arbiter_progress=0,
                     independent_full_scope=0, requests=0, no_request=0)
    cuts, kinds, arms = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    actions = {str(i): Counter(menus=0, issued=0, requests=0, direct=0) for i in range(1, 8)}
    provenance_counts = Counter()
    for row in rows:
        for code, menu in row.get("menu", {}).items():
            actions[str(code)].update(menu)
        actions[str(row["action"][0])]["issued"] += 1
        claim = row.get("request")
        counts["steps"] += 1
        if not claim:
            counts["no_request"] += 1
            continue
        pair = claim["pair"]
        direct = claim["direct"]
        changed = claim["changed"]
        verified = bool(pair and pair["direct"])
        distinct = bool(pair and pair["reproduced"])
        paid = verified and pair["progress"] is not None
        target_paid = verified and pair["target"] is not None
        comparable = distinct and pair["arbiter_progress"] is not None
        kind = claim["kind"]
        source = claim.get("qualification", {})
        coverage = source.get("coverage", "unknown")
        grant = row.get("native", {}).get("training", "unknown")
        quality = ["roles_"+coverage, "all_reads_"+grant, "transitions_"+source.get("training", "unknown"),
                   "declared_"+source.get("declaration", "unknown")]
        provenance_counts.update(quality)
        if changed:
            provenance_counts.update("changed_"+g for g in quality)
        if direct:
            provenance_counts.update("direct_"+g for g in quality)
        counts.update(requests=1, ranked=int(claim["ranked"]), dispatch=int(claim["served"]),
                      companion=int(claim["companion"]), changed=int(changed), indirectly_changed=int(changed and not direct),
                      directly_changed=int(direct), controller_winner=int(row["control"]),
                      unconfirmed=claim["missing_groups"], first_use=int(bool(claim["reused"])),
                      independent_full_scope=int(direct and grant == coverage == "separate"),
                      fresh=int(claim.get("fresh", False)), first_issue=int(claim.get("first_issue") == row["step"]),
                      first_service=int(claim.get("first_service") == row["step"]),
                      observed_progress=row["progress"], service_progress=row["progress"] if claim["served"] else 0,
                      direct_progress=row["progress"] if direct else 0,
                      measured=int(verified), missing_receipt=int(direct and not paid),
                      unmeasured_arbiter=int(changed and not comparable),
                      different_replay=int(bool(pair and not pair["reproduced"])),
                      prefix_mismatch=sum(proof["status"] == "divergent" for proof in pair["proofs"]) if pair else 0,
                      boundary_arms=sum(proof["status"] == "boundary" for proof in pair["proofs"]) if pair else 0)
        if comparable:
            counts.update(arbiter_progress=pair["arbiter_progress"], arbiter_pairs=1)
        if paid:
            counts.update(paired_progress=pair["progress"], progress_pairs=1)
        if target_paid:
            counts.update(paired_target=pair["target"], paired_safe=pair["safe"],
                          paired_outside=pair["outside"], target_pairs=1)
            for label in ("selected", "alternative"):
                arms[label].update(pair[label])
            for name in ("target", "safe"):
                counts[name+("_won" if pair[name] > 0 else "_lost" if pair[name] < 0 else "_tied")] += 1
        if claim["reused"]:
            counts["avoided"] += claim["reused"]["avoided"]
        issued = actions[str(claim.get("proposed", row["action"])[0])]
        group = kinds[kind]
        for cell in (issued, group):
            cell.update(requests=1, served=int(claim["served"]), changed=int(changed), direct=int(direct),
                        ranked=int(claim["ranked"]), reused=int(bool(claim["reused"])),
                        declined=int(not claim["served"]), paired=int(paid),
                        missing_receipt=int(direct and not paid))
            if target_paid:
                cell.update(target_pairs=1, paired_target=pair["target"], paired_safe=pair["safe"],
                            paired_outside=pair["outside"])
            if paid:
                cell.update(paired_progress=pair["progress"])
        if claim["current"] and claim["served"]:
            o = claim["current"]
            group.update(comparable=1, target=int(o["target"]), safe=int(o["safe"]), endpoint=o["endpoint"],
                         throughout=o["throughout"], outside=o["outside"], read_changes=o["read_changes"])
        if claim.get("next"):
            group["next_"+claim["next"]["status"]] += 1
        elif claim["handoff"]:
            group["handoff_"+claim["handoff"]] += 1
        for name in ("one", "confirmation", "equivalent", "all"):
            part = claim["cut"][name]
            tested = [part] if name == "all" else list(part.values())
            target = cuts[name]
            varied = sum(v["changed"] for v in tested)
            target.update(tests=len(tested), retained=sum(not v["lost"] for v in tested),
                          rebound=sum(bool(v["rebound"]) and not v["lost"] for v in tested),
                          changed=varied, changed_prefixes=int(bool(varied)),
                          measured_prefixes=int(bool(varied and verified)))
            if varied and comparable:
                target.update(arbiter_progress=pair["arbiter_progress"], arbiter_pairs=1)
            if varied and paid:
                target.update(progress=pair["progress"], progress_pairs=1)
            if varied and target_paid:
                target.update(target_pairs=1, target=pair["target"], safe=pair["safe"], outside=pair["outside"])
    return dict(counts=counts, cuts=dict(cuts), kinds=dict(kinds), arms=dict(arms), actions=actions,
                provenance=provenance_counts)


class Deliveries:
    def __init__(self, regions, projected, available=True):
        self.reads = GeneratedReadAudit(strict_regions=regions, strict_projection=projected, strict_availability=available)
        self.routes = RouteReview()
        self.schedule = {}
        self.events = {}
        self.scopes = {}
        self.first_services = {}
        self.history = {}
        self.opening = None

    def reset(self):
        self.reads.reset()
        self.routes.reset()
        self.events.clear()
        self.scopes.clear()
        self.first_services.clear()
        self.history.clear()
        self.opening = None

    def prepare(self, row, issue, samples, prior):
        offer = issue["offer"]
        source = row["suppliers"].get("generated_route")
        if not offer:
            require(not source, "vote without a request")
            return None
        require(source and len(source["slots"]) == 1 and source["without"] == issue["without"]
                and source["early"] is issue["changed"] and issue["without"] is not None,
                "unverified supplier removal")
        selected, offered = issue["selected"], offer["command"]
        table, = [t["effects"] for t in issue["predictions"] if t["command"] == offered]
        roles = clauses(offer, table, samples, len(prior["frame"][-1][0]), opening=self.opening)
        changes = layer(roles, self.events, selected, issue["without"])
        require(changes["origins"].keys() <= set(issue["reads"]), "late source or deleted event")
        demand = prior_question(offer, changes, row["step"])
        source = provenance(changes, row["confirmation"])
        source.update(bases([r.before for r in samples]+[row["before"]], offer, changes,
                            self.events, row["confirmation"]))
        first_service = (self.first_services.setdefault(demand["demand"], row["step"]) if issue["served"]
                         else self.first_services.get(demand["demand"]))
        return dict(**demand, cut=changes, proof=offer["proof"], scope=offer["scope"],
                    qualification=source, first_service=first_service, fresh=offer["fresh"],
                    effect=offer["effect"]["id"], kind=offer["kind"], question=issue["question"],
                    first_issue=self.scopes.setdefault(demand["demand"], row["step"]),
                    proposed=offered, selected=selected, without=issue["without"],
                    caller=(offer.get("plan") or {}).get("caller"), changed=issue["changed"],
                    direct=bool(issue["changed"] and issue["served"] and offered == selected),
                    companion=issue.get("companion", False), served=issue["served"], current=None,
                    service="authorized" if issue["served"] else "not_served", reused=None, pair=None)

    def consume(self, row, event, decision, check, prior, data):
        issue = decision.get("generated_route")
        boundary = row["boundary"]
        if not decision.get("adjacent_effect") and boundary == "continuous":
            boundary = row["boundary"] = "isolated_probe"
        samples = self.reads.samples
        request = None
        if issue:
            previous = self.routes.anchor
            samples = self.routes.align(samples, decision, event["before_ref"])
            if previous is not None and self.routes.anchor != previous:
                # The admitted suffix moved. Original prior events retain their
                # physical identities, but delayed service cannot cross scope.
                self.opening = None
                self.history.clear()
                self.scopes.clear()
                self.first_services.clear()
            request = self.prepare(row, issue, samples, prior)
        # Validate all offered roles and commit both arms before reading any current result.
        route = self.routes.verify(event, decision, check, prior, data, boundary, samples, row["step"], row["prefix"])
        self.reads.verify(event, decision, check, prior, data, boundary)
        ref, step = row["event"], row["step"]
        if route:
            row["route_version"] = route["version"]
            if route["opened"]:
                parent = self.history.get(route["opened"])
                require(parent and parent["kind"] == "prepare" and parent["served"]
                        and parent["handoff"] == "ready" and route["opened"] == row["before"],
                        "incorrect caller")
                parent["next"] = dict(step=step, event=ref, status=route["handoff"],
                                      action=row["action"], progress=row["progress"])
            for trial in check["generated_route"]["reused"]:
                old = self.history.get(trial["opened"])
                require(old and old["kind"] == "experiment" and old["served"] and old["reused"] is None,
                        "missing, stale or repeated use")
                old["reused"] = dict(trial, step=step)
        self.opening = None
        if request:
            arb = decision["task_arbitration"]
            contracts = [q for q in decision["question_contracts"] if "generated_probe" in q]
            require(len(contracts) == int(request["served"]), "wrong number of paid questions")
            if contracts:
                verify_service(decision, contracts[0], event, check)
            request.update(ranked=request["question"] in arb["ranking_ready"], handoff=route["handoff"],
                           withdrawal=route["withdrawn"], pair_id=route["pair"])
            if route["pair"]:
                plan = self.routes.scheduled[-1]
                require(plan["id"] == route["pair"] and leading(plan) == request["direct"], "changed trial")
                before = prior["frame"][-1]
                scope = bound(decision, plan, before)
                if boundary == "continuous":
                    value = measure(scope, plan, before, data["frame"], "selected")
                    request["current"] = classify_effect(value)
                request["contract"] = digest(scope)
                self.schedule[plan["id"]] = (scope, request)
            if request["kind"] == "prepare" and request["served"] and route["handoff"] == "ready":
                self.opening = (ref, request["cut"]["roles"])
            row["request"] = self.history[ref] = request
        self.events[ref] = dict(step=step, command=row["action"], group=row["confirmation"])
        if boundary not in ("continuous", "isolated_probe"):
            self.reset()
