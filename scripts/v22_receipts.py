"""V22 action, population and prediction denominators recovered from signed decisions and public replies."""
from collections import Counter, defaultdict
import json
from statistics import mean

from scripts.v14_public_prefix import review_revision_headers
from scripts.v21_collect import save
from scripts.v21_capture_identity import file_digest
from scripts.v22_generated_methods import MethodReview, review_method_payment
from scripts.v22_paid_chain import payment_evidence
from scripts.v22_commitment import comparison_ticket
from scripts.v22_operational import digest, legal, require
from scripts.v22_timing import timing
from scripts import v22_step_contract
from scripts.v22_unified_search import count_chains
from scripts import v22_search_experiments
from scripts.v22_projection import ProjectionLedger
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_finite_capabilities import FiniteAudit, finite_window
from scripts.v22_generated_routes import (RouteReview, by_action as route_actions, summary as route_summary,
                                          totals as route_totals)
from scripts.v22_object_history import classify_law, deletion_evidence, history_report, link_uses, refusal_rows, scope_guards, sufficient_readings
from tests.bench.v22_object_closure import handoffs, payment_key, question_outcomes
from tests.bench.v21_common_online import audit, binding, classify, edits, image

METRICS = {
    "precision": ("hits", "predicted"),
    "recall": ("hits", "actual"),
    "complete": ("exact_nonempty", "nonempty"),
    "false_alarm": ("false_empty", "empty"),
    "object_success": ("object_hits", "object_compared"),
    "changed_success": ("changed_hits", "changed_compared"),
}


def batch_horizon(games, budget, ledger):
    """Count paid attempts and surviving actions separately for each game."""
    require(type(budget) is int and budget in (50, 300) and len(games) == len(set(games)) == 25
            and set(games) == set(ledger), "invalid public horizon")
    rows = {}
    for game in games:
        row = ledger[game]
        count, prior, win = row["selected"], row["earlier"], row["win"]
        require(type(count) is int and type(prior) is int and type(win) is bool and 0 <= count <= budget
                and 0 <= prior <= budget-count, "invalid per-game charges")
        paid = count + prior
        rows[game] = dict(planned=budget, charged=paid, selected=count, earlier=prior,
                          early_win=win and count < budget, incomplete=not win and paid < budget)
    return dict(games=rows, planned=25*budget, selected=sum(r["selected"] for r in rows.values()),
                charged=sum(r["charged"] for r in rows.values()),
                full_charges=all(r["charged"] == budget for r in rows.values()),
                full_horizon=all(r["selected"] == budget for r in rows.values()),
                early_wins=[g for g in games if rows[g]["early_win"]],
                incomplete=[g for g in games if rows[g]["incomplete"]])


def ratios(counts):
    return {k: counts.get(n, 0)/counts[d] if counts.get(d) else None for k, (n, d) in METRICS.items()}


def endpoint(forecast):
    return {tuple(e[1:]) for e in forecast["edits"] if e[0] == 0}


def prediction(ticket, truth):
    after = endpoint(ticket["forecast"])
    other = comparison_ticket(ticket)
    before = after if other is None else endpoint(other["forecast"])
    plus, minus = after-before, before-after
    diff = dict(added_correct=sorted(plus & truth), lost_correct=sorted(minus & truth),
                added_wrong=sorted(plus-truth), removed_wrong=sorted(minus-truth))
    tally = Counter(predicted=len(after), actual=len(truth), hits=len(after & truth),
                    nonempty=int(bool(truth)), empty=int(not truth),
                    false_empty=int(not truth and bool(after)), silent_nonempty=int(bool(truth) and not after),
                    exact_nonempty=int(bool(truth) and after == truth),
                    previous_exact_nonempty=int(bool(truth) and before == truth),
                    second_compositions=int(other is not None), previous_hits=len(before & truth),
                    previous_predicted=len(before), **{k: len(v) for k, v in diff.items()})
    return diff, tally


def route_contrast(arb, command):
    rows = [c for c in (arb.get("source_replay") or {}).get("contrasts", ()) if c["source"] == "operational"]
    require(len(rows) <= 1, "Repeated early remapping")
    test = (arb.get("comparison") or {}).get("operational_experiment")
    variants = {}
    if rows:
        row, = rows
        variants.update(early=row["replay"]["choice"], late=row["late"],
                        direct_only=(row.get("direct_only") or {}).get("choice"), restored=row.get("restored"))
    if test:
        variants["ranking"] = test["without"]
    out = {name: binding(item["action"]) if item else None for name, item in variants.items()}
    if rows:
        require(rows[0]["changed_command"] == (None if out["early"] is None else out["early"] != command), "early comparison")
    if test:
        require(test["changed_command"] == (out["ranking"] != command), "ranking comparison")
    return out


def held_targets(ticket, prior):
    # Explicitly promised holds only. Other unchanged pixels are not obligations.
    sites = set(map(tuple, (ticket["forecast"].get("quotient") or {}).get("held", ())))
    for b in ticket["generation"]["programs"]["bindings"]:
        if b["status"] == "issued":
            sites.update(tuple(p[1:3]) for p in b.get("held", ()))
    # Plans are compared again after the sealed schedule is read as JSON.
    return [[x, y, int(prior[y, x])] for x, y in sorted(sites)]


def make_pairs(decision, prior, position, prefix):
    """Select every eligible contrast using no contemporary receipt fields."""
    ticket = decision.get("adjacent_effect")
    if not ticket:
        return []
    proof = ticket.get("operational") or {}
    command = binding(decision["action"])
    menu = prior["available_actions"]
    frame = image(prior["frame"][-1])
    variants = route_contrast(decision["task_arbitration"], command)
    rows = {}
    for c in proof.get("claims", ()):
        options = {}
        if c["kind"] == "operational":
            options["witness"] = c["opponent"]
            if proof["primary"] == c["supplier"]:
                options.update(variants)
            offer = decision["operational_domain"]["offers"][c["slot"]-1]
            p = decision["operational_domain"]["programs"][offer["program"]-1]
            identity = [c["kind"], p["axes"], p["pattern"], offer["group"]]
            axes = sufficient_readings(p, "axes")
            if len(axes) > 1:
                identity.append(["axis_agreement", p["axis_agreement"], axes[1:]])
            if any("generated" in key for key in axes):
                policies = p["reader"]["policies"]
                identity.append([item["code"] for item in policies] if p["reader"].get("agreement") == 1
                                else policies[0]["code"])
            family = digest(identity)
            basis = offer["basis"]
        else:
            require(c["kind"] == "adjacent" and ticket["adopted"], "unpaid branch")
            options["adjacent"] = ticket["route"]["baseline"]
            family = digest([c["kind"], sorted(ticket["route"].keys())])
            basis = "adjacent"
        # A local identity is an explicit postcondition, never a predicted write.
        targets = sorted(t for t in c["targets"] if t[2] != t[3])
        frozen = {tuple(t[:3]) for t in c["targets"] if t[2] == t[3]}
        frozen.update(map(tuple, held_targets(ticket, frame)))
        holds = list(map(list, sorted(frozen)))
        require(targets and not {tuple(t[:2]) for t in targets}.intersection(t[:2] for t in frozen),
                "incompatible action goals")
        for reason, alt in options.items():
            if alt is None or command == alt:
                continue
            require(legal(alt, frame, menu) and legal(command, frame, menu), "illegal branch")
            key = digest([prefix, family, command, alt, targets, holds])
            item = rows.setdefault(key, dict(id=key, prefix=prefix, step=position, before=decision["before_ref"],
                                             family=family, kind=c["kind"], basis=basis, selected=command,
                                             alternative=alt, goals=targets, holds=holds, horizon="endpoint",
                                             excluded="isolated" if 7 in (command[0], alt[0]) else None,
                                             reasons=[], suppliers=[]))
            if reason not in item["reasons"]:
                item["reasons"].append(reason)
            if c["supplier"] not in item["suppliers"]:
                item["suppliers"].append(c["supplier"])
    return list(rows.values())


def opportunities(d, menu, command, by_action):
    record = d.get("action_opportunities")
    if not record:
        require(command[0] == 7 or d.get("isolated_probe") is not None, "missing opportunities")
        for a in menu:
            by_action[a].update(menus=1, unreported_offers=1)
        return
    rows = record["actions"]
    require(sorted(r["id"] for r in rows) == sorted(menu) and record["command"] == command, "menu coverage")
    for r in rows:
        a = r["id"]
        require(0 <= r["ready"] <= r["offered"] <= r["legal"] and r["selected"] == int(a == command[0]),
                "action parameter census")
        by_action[a].update(menus=1, legal=r["legal"], offered=r["offered"], ready=r["ready"],
                            offers=int(bool(r["offered"])), admitted=int(bool(r["ready"])),
                            unoffered=int(not r["offered"]), unselected=int(bool(r["ready"]) and not r["selected"]))


def observation(row):
    snapshot = {k: row[k] for k in ("state", "levels_completed", "win_levels", "full_reset",
                                     "available_actions", "frame")}
    snapshot["action_input"] = {k: row["action_input"][k] for k in ("id", "data")}
    return snapshot


def window_edges(prior, current):
    before = image(prior["frame"][-1])
    frames = [image(f) for f in current["frame"]]
    touched, counts, old = set(), [], before
    for f in frames:
        edge = edits(old, f)
        touched.update(t[:2] for t in edge)
        counts.append(len(edge))
        old = f
    truth = edits(before, old)
    return truth, counts, len(touched)-len(truth)


def position_inputs(game, level, frames, previous, command, after):
    """Pure image work. Callers must establish source identity and admissibility separately."""
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v14_computation_process import frame_identity
    from tests.bench.v21_position_prefix import domains

    readings = []
    if command[0] == 6:
        obs = dict(game_id=game, levels_completed=level, frame=frames)
        for scope, (x, y), cells in domains(obs, previous):
            changed = any(after[j][i] != scope["pigment"] for i, j in cells)
            readings.append((semantic_digest(scope), (command[1]-x, command[2]-y), changed))
    return [frame_identity(f) for f in frames], readings


def position_recovery(decision, before, prior, previous, sources, *, project=position_inputs):
    """Rebuild the effective suffix and the numerical question before looking at its reply."""
    trace = decision.get("position_recovery")
    arbitration = decision["task_arbitration"]
    offers = [p for p in arbitration.get("candidates", ()) if p.get("reason") == "test_position_disagreement"]
    if trace is None:
        require(not offers, "position proposal without evidence")
        return None
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v21_position_prefix import check_field, domains, eligible

    report = decision["operational_domain"]
    require(trace["version"] == 1 and trace["before"] == report["stamp"]["before"] == before
            and not report["stamp"]["locked"] and 6 in prior["available_actions"] and
            not any(p["command"][0] == 6 and p["admitted"] for p in report["offers"]),
            "position recovery displaced an exact binding")
    suffix = []
    cursor = before
    for ref in reversed(report["events"]):
        if ref != cursor:
            break
        require(ref in sources, "unconfirmed position source")
        item = sources[ref]
        suffix.append((ref, item))
        cursor = item["before"]
    require(sum(r["action"]["id"] == 6 for _, r in suffix) >= 2, "insufficient position history")
    prefix = ""
    tables = defaultdict(dict)
    for ref, item in reversed(suffix):
        obs, action = item["prior"], item["action"]
        require(obs["game_id"] == prior["game_id"] and obs["levels_completed"] == prior["levels_completed"],
                "position source from another task")
        frames, readings = project(obs["game_id"], obs["levels_completed"], obs["frame"],
                                   item["previous"], tuple(binding(action)), item["after"])
        prefix = semantic_digest(dict(prefix=prefix, game=obs["game_id"].split("-")[0],
                                      levels_completed=obs["levels_completed"], state=obs["state"],
                                      frames=frames, available_actions=obs["available_actions"], action=action))
        for scope, point, changed in readings:
            table = tables[scope]
            require(prefix not in table, "repeated position source")
            table[prefix] = (point, changed, item["before"], ref)
    require(prefix == trace["prefix"], "changed position prefix")
    rows = {semantic_digest(r["scope"]): r for r in trace["reviews"]}
    require(len(rows) == len(trace["reviews"]), "duplicate position prediction")
    proposed = {}
    reused = []
    visits = 0
    for scope, origin, cells in domains(prior, previous):
        key = semantic_digest(scope)
        table = tables.get(key)
        if not table or not eligible(table):
            continue
        require(key in rows, "missing position review")
        row = rows.pop(key)
        # No reference to the current action or the current result enters the fit.
        action = check_field(scope, origin, cells, table, dict(row, exact=None), {"id": 0})
        visits += row["evaluated"]
        for root in row["training"]["known"]:
            point, changed, _, ref = table[root]
            used = sources[ref].get("position")
            if used and used["scope"] == key:
                require(used["offset"] == list(point) and used["changed"] is changed,
                        "changed position feedback")
                reused.append(dict(event=ref, scope=key, question=used["question"], root=root, changed=changed))
        if action:
            proposed[key] = (action, dict(before=before, scope=key, origin=list(origin),
                                          offset=row["proposal"]["point"], sources=row["training"]["known"],
                                          query="support_changed", window="last"))
    require(not rows, "unsupported position scope")
    questions = []
    for offer in offers:
        subject = offer["subject"]
        obligation = subject[-1]
        domain = subject[:4]+[[["scope", obligation["scope"]]], None, None]
        require(len(subject) == 5 and subject[:3] == [offer["reason"], list(binding(offer["action"])), []]
                and offer["question"] == digest(["relation", domain]), "changed position identity")
        selected = proposed.pop(obligation["scope"], None)
        require(selected == (offer["action"], obligation) and offer["source"] == "relation" and
                offer["control"] is False, "unbound or controlling position action")
        questions.append(offer["question"])
    require(not proposed, "unread position question")
    winning = arbitration["choice"]
    chosen = winning["reason"] == "test_position_disagreement"
    require(not chosen or winning["question"] in questions, "position choice lost its supplier")
    selected = None
    if chosen:
        offer = next(p for p in offers if p["question"] == winning["question"])
        question = offer["subject"][-1]
        selected = dict(question=offer["question"], action=offer["action"], scope=question["scope"],
                        offset=question["offset"])
    return dict(prefix=prefix, scopes=len(trace["reviews"]), visits=visits,
                questions=questions, chosen=chosen, selected=selected, control=False, reused=reused)


def position_feedback(result, prior, previous, action, observed):
    """Credit only the selected question, and only upon receiving a comparable response."""
    from tests.bench.v21_position_prefix import domains
    from scripts.v14_public_validation import semantic_digest

    asked = result["selected"]
    if asked is None or binding(asked["action"]) != binding(action):
        return None
    changed = None
    if observed is not None:
        scope, origin, cells = next(d for d in domains(prior, previous) if semantic_digest(d[0]) == asked["scope"])
        require(asked["offset"] == [action["x"]-origin[0], action["y"]-origin[1]], "position offset changed")
        changed = any(observed[y][x] != scope["pigment"] for x, y in cells)
    return dict(asked, changed=changed)


class Receipts:
    def __init__(self, projections=None, *, native=False, authority=None, strict_regions=True, strict_projection=True,
                 strict_availability=True):
        self.authority = authority
        self.native = native
        self.projections = projections
        self.by_action = {a: Counter() for a in range(1, 8)}
        self.rows = []
        self.pairs = []
        self.reset = []
        self.uses = []
        self.history = {}
        self.position_events = {}
        self.generated_reads = GeneratedReadAudit(strict_regions=strict_regions, strict_projection=strict_projection,
                                                   strict_availability=strict_availability)
        self.finite = FiniteAudit()
        self.route_review = RouteReview()
        self.unified_search = None
        self.previous = None
        self.generated_methods = MethodReview()
        self.method_protocol = None
        self.revision_inputs = False
        self.step_review = None
        self.followup_seal = None
        self.objects = None
        self.deletions = {}
        self.open = defaultdict(list)
        self.prefix = None
        self.step = 0
        self.segment = 0

    def __call__(self, event, decision, check, prior, data):
        if self.authority is not None:
            self.authority.check(event, decision, prior)
        cmd = binding(event["action"])
        event_id = event["event_id"]
        previous, self.previous = self.previous, cmd[0]
        if self.prefix is None:
            self.prefix = digest([data["game_id"]])
        prefix = self.prefix
        self.prefix = digest([prefix, cmd, observation(data)])
        if not cmd[0]:
            self.generated_reads.reset()
            if self.objects is not None:
                self.objects.reset()
            self.route_review.reset()
            self.reset.append(dict(event=event_id, step=self.step, prefix=prefix, state=data["state"]))
            self.segment += 1
            return
        self.step += 1
        self.followup_seal = v22_step_contract.verify(self.step_review, event, decision, check, prior,
                                                      self.step, self.followup_seal,
                                                      experiments=self.route_review.experiments is not None,
                                                      factors=bool(getattr(self.route_review.experiments, "factor_protocol", 0)),
                                                      directed=getattr(self, "directed", None), response=data,
                                                      repairs=self.revision_inputs)
        a = cmd[0]
        ticket = decision.get("adjacent_effect")
        boundary = classify(prior, event, data)
        valid_history = boundary == "continuous"
        if not ticket and valid_history:
            boundary = "isolated_probe"
        arb = decision["task_arbitration"]
        agenda = arb.get("native_agenda")
        if self.native and arb.get("service_index") is not None:
            require(agenda and agenda["version"] == 1, "missing native service proof")
        report = decision.get("operational_domain") or {}
        proof = (ticket or {}).get("operational") or {}
        claims = proof.get("claims", ())
        attempts = proof.get("attempts", ())
        offers = report.get("offers", ())
        variants = route_contrast(arb, cmd)
        count = self.by_action[a]
        opportunities(decision, prior["available_actions"], cmd, self.by_action)
        if agenda:
            count.update(native_orders=1, service_commands=agenda["commands"], service_diagrams=agenda["diagrams"])
        count.update(issued=1, sealed=int(ticket is not None), attempts=len(attempts),
                     excluded=sum(len(x["failures"]) for x in attempts), reopened=len(decision.get("unsent_revisions", ())),
                     locked=int(report.get("stamp", {}).get("locked", False)), **{boundary: 1})
        for o in offers:
            self.by_action[o["command"][0]].update(object_proposals=1, object_admissions=int(o["admitted"]),
                                                   capacity_exclusions=int(not o["admitted"]))
        for test, instead in variants.items():
            count[test+("_unknown" if instead is None else "_changed" if cmd != instead else "_same")] += 1
        plans = make_pairs(decision, prior, self.step, prefix)
        for plan in plans:
            plan.update(decision_sha256=event["dispatch"]["decision_sha256"], command=event["command_ref"])
        self.pairs.extend(plans)
        results = {r["supplier"]: r for r in (check.get("adjacent_effect") or {}).get("operational", ())}
        row = dict(step=self.step, event=event_id, prefix=prefix, before=event["before_ref"], command=event["command_ref"],
                   action=cmd, decision=event["dispatch"]["decision_sha256"], segment=self.segment,
                   progress=[prior["levels_completed"], data["levels_completed"]], boundary=boundary,
                   source=arb["choice"]["source"], comparisons=variants, locked=report.get("stamp", {}).get("locked"),
                   trials=len(offers), admitted=sum(o["admitted"] for o in offers),
                   retries=len(attempts), failures=[f for x in attempts for f in x["failures"]],
                   counts=report.get("counts"), census=report.get("census"), pairs=[p["id"] for p in plans])
        route = self.route_review.verify(event, decision, check, prior, data, boundary,
                                         self.generated_reads.samples, self.step, prefix)
        if route is not None:
            row["generated_route"] = route
            if "search_experiment" in route:
                row["search_experiment"] = route["search_experiment"]
        if self.objects is not None:
            objects = self.objects.verify(self.generated_reads.samples, event, decision, check, prior, data, boundary)
            if objects is not None:
                row["generated_objects"] = objects
        prepare = self.unified_search.prepare if self.unified_search and self.unified_search.domain else None
        discovery = self.generated_reads.verify(event, decision, check, prior, data, boundary, before_search=prepare)
        if discovery is not None:
            row["generated_reads"] = discovery
        if self.unified_search:
            experiments = self.route_review.experiments
            groups = experiments.groups if experiments is not None else None
            row["unified_search"] = self.unified_search.verify(event, decision, check, prior,
                                                                self.generated_reads.samples, groups=groups)
            row["after_prefix"] = self.prefix
        elif self.unified_search is False:
            require(all("unified_search" not in entry for entry in (decision, check)), "unlicensed search")
        capability = self.finite.verify(event, decision, check, prior, data, boundary, self.generated_reads.predictions)
        if capability is not None:
            row["capability"] = capability
        recovered = position_recovery(decision, event["before_ref"], prior, previous, self.position_events)
        from scripts.v22_fibre_contract import require_payment_version
        require_payment_version(self.method_protocol,decision,check)
        methods = review_method_payment(self.generated_methods, event, decision, check, prior, data, cmd, valid_history)
        if methods is not None:
            row["generated_methods"] = methods
            row["method_evidence"] = self.generated_methods.evidence
            row["paid_chain"] = payment_evidence(event, decision, check, row)
        feedback = None
        if recovered is not None:
            feedback = position_feedback(recovered, prior, previous, event["action"],
                                         data["frame"][-1] if valid_history else None)
            row["position_recovery"] = dict(recovered, feedback=feedback)
            self.by_action[6].update(position_opportunity=1, position_reviews=recovered["scopes"],
                                     position_proposed=len(recovered["questions"]), position_visits=recovered["visits"],
                                     position_chosen=int(recovered["chosen"]), position_issued=int(feedback is not None),
                                     position_read_again=len(recovered["reused"]))
        if self.projections is not None:
            if "isolated_probe" in decision:
                version = decision.get("dispatch_registration_version")
                require(type(version) is int and version == 1 and ticket is None
                        and isinstance(decision["isolated_probe"], dict), "unregistered isolated probe")
            row["projection"] = self.projections.check(event, prior, report, data, valid_history,
                                                       review=decision.get("controller_review"),
                                                       isolated=decision.get("isolated_probe"),
                                                       candidates=arb.get("candidates", ()), decision=decision)
            task = row["projection"].get("tasks")
            if task is not None and recovered is not None:
                require(task["blocked"]["positions"] == 0, "position consumer without permission")
        primary = proof.get("primary")
        paid = {c["supplier"] for c in claims}
        require(len(paid) == len(claims) and
                (primary is None or any(c["kind"] == "operational" and c["supplier"] == primary for c in claims)),
                "Repeated supplier or unbound primary")
        row["refused"] = refusal_rows(attempts, paid, cmd, row["decision"])
        row["payments"] = []
        row["opportunities"] = question_outcomes(offers, row["refused"], paid)
        self.rows.append(row)
        link_uses(self.open, report, self.step, event_id, self.segment, paid)
        for c in claims:
            targets = c["targets"]
            if c["kind"] != "operational":
                count["adjacent_paid"] += 1
                continue
            offered = offers[c["slot"]-1]
            p = report["programs"][offered["program"]-1]
            hit = results[c["supplier"]]["hit"]
            changed = results[c["supplier"]]["changed"]
            count.update(object_paid=1, object_hits=int(hit is True), object_compared=int(hit is not None),
                         object_unknown=int(hit is None), object_primary=int(c["supplier"] == primary),
                         object_changed=int(changed is True), changed_hits=int(changed is True and hit is True),
                         changed_compared=int(changed is True and hit is not None))
            use = dict(step=self.step, event=event_id, segment=self.segment, action=cmd, program=p["version"],
                       readings=p["axes"], alternatives=p["alternatives"], source_atoms=p["atoms"], members=p["pattern"],
                       requirements=p["deletions"], supplier=c["supplier"], origin=offered["origin"],
                       basis=offered["basis"], question=c["question"], goals=targets, experiment=c["experiment"],
                       positive=c["positive"], negative=c["negative"], opponent=c["opponent"],
                       primary=c["supplier"] == primary, changed=changed, hit=hit, next_consumption=None)
            if "axis_agreement" in p:
                use["axis_agreement"] = p["axis_agreement"]
            if any("generated" in key for key in sufficient_readings(use)):
                if p["reader"].get("agreement") == 1:
                    use["reader_codes"] = [item["code"] for item in p["reader"]["policies"]]
                else:
                    use["reader_code"] = p["reader"]["policies"][0]["code"]
            support = report["events"]
            require(event_id not in support, "post-action evidence entered the learned scope")
            key = digest([p["version"], support])
            if key not in self.deletions:
                witnesses = deletion_evidence(p, [self.history[k] for k in support])
                self.deletions[key] = dict(version=p["version"], support=support, **witnesses)
            guards = scope_guards(use, self.deletions[key])
            if guards:
                use["scope_guards"] = guards
            use.update(level=prior["levels_completed"], fixed_target=key,
                       pairs=[plan["id"] for plan in plans if c["supplier"] in plan["suppliers"]])
            before = event["before_ref"]
            supported = self.history[before]["command"][0] if before in support else 0
            use["law"] = classify_law(use, supported)
            use.update(group=offered["group"], observed=results[c["supplier"]]["observed"])
            row["payments"].append(payment_key(row, use))
            self.uses.append(use)
            self.open[event_id].append(use)
        if valid_history:
            self.position_events[event_id] = dict(prior=prior, previous=previous, before=event["before_ref"],
                                                  action=event["action"], position=feedback, after=data["frame"][-1])
            self.history[event_id] = dict(event=event_id, before=event["before_ref"], command=cmd,
                                          prior=image(prior["frame"][-1]), after=image(data["frame"][-1]), frames=data["frame"])
        if boundary != "continuous":
            self.segment += 1
            return
        truth, counts, restored = window_edges(prior, data)
        diff, tally = prediction(ticket, truth)
        count.update(tally)
        count.update(windows=len(counts), restored=restored, static=int(not any(counts)),
                     recovered=int(not truth and any(counts)), delayed=int(not counts[0] and any(counts)),
                     unscoped_change=int(bool(truth) and not claims))
        sites = {tuple(t[:2]) for c in claims for t in c["targets"]}
        if sites:
            count["outside_wrong"] += sum(t[:2] not in sites for t in endpoint(ticket["forecast"])-truth)
        row.update(changes=counts, restored=restored, contribution=diff, prediction=tally)

    def finish(self, audited, timings):
        require(self.step == audited["totals"]["actions"] and len(self.reset) == audited["totals"]["reset"]
                and len(self.uses) == audited["totals"]["operational_paid"]
                and len({p["id"] for p in self.pairs}) == len(self.pairs), "lost payments or repeated contrasts")
        totals = sum(self.by_action.values(), Counter())
        require(totals["issued"] == self.step and totals["continuous"] == audited["totals"]["continuous"]
                and totals["hits"] == audited["totals"]["hits"] and totals["actual"] == audited["totals"]["changed"]
                and totals["hits"]-totals["previous_hits"] == totals["added_correct"]-totals["lost_correct"],
                "inconsistent endpoint denominator")
        windows = []
        for first in range(0, self.step, 5):
            part = self.rows[first:first+5]
            counters = sum((Counter(r.get("counts") or {}) for r in part), Counter())
            phases = sum((Counter(timings["per_command"][r["command"]]) for r in part), Counter())
            projections = [r["projection"] for r in part if "projection" in r]
            forecasts = [q for p in projections for q in (*p.get("previous_trials", ()), p)]
            measured = sum((Counter(p["evidence"]["summary"]) for p in forecasts if p.get("evidence")), Counter())
            discoveries = Counter()
            for r in part:
                discoveries.update(r.get("generated_reads", {}).get("counts", {}))
            windows.append(dict(**({"unified_search": count_chains(part)} if self.unified_search else {}),
                                capability=finite_window(part), generated_reads=discoveries, generated_route=route_summary(part),
                                generated_by_action=route_actions(part), first=first+1, last=first+len(part), tail=len(part)<5,
                                checked=len(part), statuses=Counter(r["boundary"] for r in part),
                                reranked=len(forecasts)-len(projections), forecasts=Counter(p["status"] for p in forecasts), projection=measured,
                                losses=sum(len(r["failures"]) for r in part), work=counters, phases_ns=phases,
                                generated_methods=sum((Counter(r.get("generated_methods", {})) for r in part), Counter()),
                                biggest_stage=max(phases, key=phases.get) if phases else None,
                                progress=[part[0]["progress"][0], part[-1]["progress"][1]]))
            if self.route_review.experiments is not None:
                windows[-1]["search_experiment"] = v22_search_experiments.summary(part)
        extra = {} if self.route_review.experiments is None else {
            "search_experiment": v22_search_experiments.totals(w["search_experiment"] for w in windows)}
        if self.unified_search and self.unified_search.version == 2:
            from scripts.v22_growth_evidence import summarize
            periods, extra["growth"] = summarize(self.rows)
            for window,period in zip(windows,periods,strict=True):
                require((window["first"],window["last"]) == (period["first"],period["last"]),
                        "shifted growth accounting")
                window["growth"] = period
        return dict(game=audited["game"], peak=audited["peak"], actions=self.step, resets=len(self.reset),
                    **({"unified_search": count_chains(self.rows)} if self.unified_search else {}),
                    **extra,
                    generated_methods=sum((Counter(r.get("generated_methods", {})) for r in self.rows), Counter()),
                    last_prefix=self.prefix, protocol=audited["version"], commitments=audited["commitment_sha256"],
                    by_action={k: dict(counts=d, rates=ratios(d), opportunity="available" if d["menus"] else "none")
                               for k, d in self.by_action.items()}, counts=totals, rates=ratios(totals),
                    generated_reads=sum((Counter(w["generated_reads"]) for w in windows), Counter()),
                    capability=finite_window(self.rows),
                    generated_route=route_summary(self.rows),
                    generated_by_action=route_actions(self.rows),
                    windows=windows, plans=len(self.pairs), consumption=sum(bool(u["next_consumption"]) for u in self.uses))


def save_read_evidence(path, value):
    # 多进程各有哈希种子。固定映射顺序，保留数组顺序，分块写避免一次分配全部回执。
    pending = path.with_suffix(".part")
    with pending.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        stream.write("\n")
    pending.replace(path)


def receipt_evidence(directory):
    # 固定名称和顺序。逐文件以原始字节封存，避免在内存里重建全部窗口。
    names = ("steps.json", "uses.json", "deletions.json", "law_history.json", "handoffs.json")
    return digest([[name, file_digest(directory/name)] for name in names])


def inspect(public, directory, *, partial=False, require_projections=False, require_native=False, require_modes=True,
            health_review=None, review_times=None, strict_regions=True, strict_projection=True,
            strict_availability=True, meta_session=None):
    from scripts.v22_authority import AuthorityAudit
    from scripts.v22_fibre_contract import public_protocol
    from scripts.v22_phase_contract import producer_availability, producer_contract, producer_projection, supervision
    # Use the same signed producer for every obligation before opening any result.
    producer = supervision(public)
    require(strict_regions is producer_contract(producer) and strict_projection is producer_projection(producer)
            and strict_availability is producer_availability(producer),
            "reader contract differs from the original production build")
    method_protocol = public_protocol(public, pin=producer)
    directory.mkdir(parents=True, exist_ok=False)
    authority = AuthorityAudit(public) if require_native else None
    ledger = Receipts(ProjectionLedger(public, require_projections), native=require_native, authority=authority,
                      strict_regions=strict_regions, strict_projection=strict_projection,
                      strict_availability=strict_availability)
    ledger.method_protocol = method_protocol
    from scripts import v22_unified_search
    from scripts.v14_public_prefix import read_public_file
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    v22_step_contract.configure(ledger, producer["implementation_commit"], session=session, build=producer["solver_source_sha256"])
    v22_unified_search.configure(ledger, producer["implementation_commit"], producer["solver_source_sha256"], session)

    def reviewed(event, decision, check, prior, data):
        ledger(event, decision, check, prior, data)
        if meta_session is not None:
            command = binding(event["action"])
            aligned = bool(command[0] and decision.get("adjacent_effect") and
                           classify(prior, event, data) == "continuous")
            meta_session.audit(command, prior, data, aligned)
        if health_review is not None:
            health_review.check(event, decision, check, prior, data, ledger)
            if review_times is not None:
                review_times.mark(event, health_review.observer.chain)
    with review_revision_headers(public):
        result = audit(public, partial=partial, on_receipt=reviewed, revision_headers=True)
    require(result["version"] >= 56, "not a V22 ledger")
    timed = timing(public, [r["command"] for r in ledger.rows], partial=partial)
    summary = ledger.finish(result, timed)
    if authority is not None:
        summary["authority"] = authority.summary()
        require(authority.ordinary == summary["actions"], "unowned native action")
        if not partial:
            from scripts.v21_action_category import ACTION_OPERATIONS
            from scripts.v22_native_traffic import verified_traffic
            summary["native_traffic"] = verified_traffic(public, ledger.rows, ACTION_OPERATIONS, require_modes=require_modes)
    history = history_report(ledger.uses)
    save_read_evidence(directory/"handoffs.json", handoffs(result["game"], ledger))
    summary.update(partial=partial, object_chains=history["complete"], reissued=history["reissued"],
                   refusals=sum(len(row["refused"]) for row in ledger.rows))
    for name, item in (("audit", result), ("timing", timed), ("plans", ledger.pairs), ("uses", ledger.uses),
                       ("generated-plans", ledger.route_review.scheduled), ("steps", ledger.rows), ("resets", ledger.reset), ("deletions", ledger.deletions),
                       ("law_history", history)):
        emit = save_read_evidence if name in ("steps", "uses", "deletions", "law_history") else save
        emit(directory/(name+".json"), item)
    summary["receipt_evidence"] = receipt_evidence(directory)
    save(directory/"summary.json", summary)
    return summary


def aggregate(rows):
    require(rows and len({r["game"] for r in rows}) == len(rows) and not any(r["partial"] for r in rows),
            "partial or repeated run")
    counts = sum((Counter(r["counts"]) for r in rows), Counter())
    per_game = {}
    for k in METRICS:
        values = [r["rates"][k] for r in rows if r["rates"][k] is not None]
        per_game[k] = dict(games=len(values), mean=mean(values) if values else None)
    extra = {}
    if any("search_experiment" in r for r in rows):
        require(all("search_experiment" in r for r in rows), "mixed experimental protocol")
        extra["search_experiment"] = v22_search_experiments.totals(r["search_experiment"] for r in rows)
    return dict(games=len(rows), counts=counts, rates=ratios(counts), game_means=per_game, **extra,
                generated_route=route_totals(r.get("generated_route", {}) for r in rows),
                generated_by_action={a: route_totals(r.get("generated_by_action", {}).get(a, {}) for r in rows)
                                     for a in range(1, 8)},
                actions=sum(r["actions"] for r in rows), peak_levels=sum(r["peak"] for r in rows),
                by_action={a: sum((Counter(r["by_action"][a]["counts"]) for r in rows), Counter()) for a in range(1, 8)},
                consumption=sum(r["consumption"] for r in rows), plans=sum(r["plans"] for r in rows),
                **{k: sum(r.get(k, 0) for r in rows) for k in ("object_chains", "reissued", "refusals")})
