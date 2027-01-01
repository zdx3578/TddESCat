"""Reconstruct prospective typed relations from issued commands and public frames."""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts import v22_application_evidence as evidence
from scripts import v22_effect_completion as completion
from scripts import v22_factor_uses as factor_uses
from scripts import v22_factor_trials as factor_trials
from scripts import v22_recursive_trials as whole_trials
from scripts import v22_revision_trials as revision_trials
from scripts import v22_experiment_placements as placement, v22_placement_evidence as positions
from scripts import v22_experiment_applications as consumer
from scripts import v22_experiment_discrimination as contrasts
from scripts import v22_experiment_composition as comp, v22_experiment_readers as ext, v22_search_reach as reach
from scripts.v22_generated_reads import Prefix, points
from scripts.v22_operational import action, digest, legal, require

MODES = ("full", "shadow", "no_discovery", "no_retention", "no_opportunity", "no_failure")


def representatives(samples, frame, commands):
    known = {tuple(s.command) for s in samples}
    groups = {}
    for c in map(tuple, commands):
        a, x, y = c
        if a not in range(1, 7):
            continue
        require(legal(c, frame, [a]), "incomplete search command")
        key = c if c in known else (a, -2, int(frame[y, x]) if a == 6 else -1)
        groups.setdefault(key, c)
    return list(groups.values())


def proposal_commands(ranked, selected, before, decision):
    """Rebuild the pre-arbitration ranking. Only the winning command can be inserted or rescored."""
    marker = decision["search_experiment"].get("competition")
    require(isinstance(marker,dict) and set(marker)=={"slot","version","seal"}
            and type(marker["version"]) is int and marker["version"]==1
            and type(marker["slot"]) is int and 0<=marker["slot"]<=len(ranked)
            and selected in ranked and len(set(ranked))==len(ranked), "missing or changed proposal inventory")
    slot = marker["slot"]
    commands = list(ranked)
    extra = decision.get("scalar_supplement")
    if extra is not None:
        initial,work = decision["scalar_work"],extra["work"]
        ordinary = [tuple(v["action"]) for v in initial["competition"]]
        require(work["before"]==initial["before"]==before and
                [tuple(v["action"]) for v in work["competition"]]==[selected] and
                selected not in ordinary and set(ordinary)<=set(ranked),
                "unbound post-arbitration command")
        commands.remove(selected)
        if slot:
            commands.insert(slot-1,selected)
    else:
        require(slot==commands.index(selected)+1, "unexplained command insertion")
    require(marker["seal"]==digest(commands),"changed proposal inventory")
    return commands


def resumed_input(samples, problem, previous, port, sources, activated):
    """Check the opening receipt and find the first net change at the newly usable address."""
    slot = previous["slot"]
    require(port > 0 and type(slot) is int and 0 < slot <= len(samples)
            and samples[slot-1].before == previous["before"] and samples[slot-1].event == previous["event"],
            "detached missing-input receipt")
    if port not in activated:
        activated[port] = next((i for i, s in enumerate(samples, 1)
                                if s.prior[port-1] != s.windows[-1][port-1]), 0)
    start = activated[port]
    require(start >= slot, "input already visible before the opening receipt")
    return dict(problem=problem, previous=dict(previous), input=port, appeared=samples[start-1].event,
                source=sources[0], support=len(sources))


def discover(samples, frame, commands, history, mode, remaining, offer, *,
             projections=None, available=True, audit=None, pending=None, readers=None, scope=None,
             discrimination=False, prior_predictions=None):
    """A forward interpreter. The learning process uses the reverse input index instead."""
    from scripts.v22_generated_routes import frozen_effects

    require(mode in MODES and type(remaining) is int and remaining > 0, "invalid search permission")
    active = representatives(samples, frame, commands)
    prefix = Prefix(samples, frame, None)
    blocks = list(prefix.groups())
    width = frame.shape[1]
    counters = dict(commands=len(active), blocks=len(blocks), attempted=0, matched=0,
                    failures=0, opportunities=0, masked=0, aliases=0, waiting=0)
    waiting = winner = best = None
    candidates, permissions = [], {}
    held = set()
    if discrimination:
        require(scope is not None and scope.tests is not None, "missing discrimination inputs")
        if offer and offer["kind"] in ("continue", "prepare") and offer.get("plan"):
            holds = "holds" if offer["kind"] == "prepare" else "protected"
            held = {1+y*width+x for x, y, _ in offer["plan"].get(holds, [])}
    # None selects the original producer. A new producer starts with an
    # empty map, filled only after independently verified, continuous receipts.
    frontier = None if pending is None else dict(pending=[], resumed=[])
    if scope is not None:
        require(frontier is not None, "missing question history for reachability")
        frontier["transitions"] = []
        if scope.tests is not None:
            frontier["extensions"] = []
        frontier["eligible"] = sorted(map(reach.code, active)) if available and remaining > 1 else []
        counters.update(explorations=0, joint=0)
    activated = {}
    known = {tuple(s.command) for s in samples}
    supplied, evidence = {}, defaultdict(list)
    projections = {} if projections is None else projections
    for i, s in enumerate(samples):
        evidence[s.command[0]].append(i)
    by_button = defaultdict(list)
    for c in active:
        by_button[c[0]].append(c)
    fixed = np.asarray([sites[0]-1 for sites, _ in blocks], dtype=np.int64)
    matches = {}

    def reference(c, k, default):
        key = c if c in known else None
        if key not in supplied:
            if c not in projections:
                projections[c] = frozen_effects(samples, frame, list(c), prefix=prefix)
            supplied[key] = {e["members"][0][1] * width + e["members"][0][0] + 1: e["value"]
                             for e in projections[c].values() if e["phase"] == 0}
        return supplied[key].get(k, default)

    def value(image, c, port):
        return int(image[port-1 if port else c[2] * width + c[1]])

    for sites, _ in blocks:
        if remaining <= 1 or not available:
            break
        k = sites[0]
        prior = int(prefix.current[k-1])
        protected = not held.isdisjoint(sites)
        require(all(prefix.current[j-1] == prior for j in sites), "split observable role")
        for button, options in by_button.items():
            rows = [samples[i] for i in evidence[button] if samples[i].prior[k-1] == prior]
            if not any(k in s.edits for s in rows):
                continue
            sources = [s.event for s in rows]
            answers = [int(s.windows[-1][k-1]) for s in rows]
            other = next((s for s, v in zip(sources, answers) if v != answers[0]), None)
            conflict = [sources[0], other] if other else []
            problem = digest([samples[0].before, button, sites, prior, 0])
            counters["attempted"] += 1
            # Evaluate the fixed and projected addresses on the original
            # input at each step. Never use the response as an address.
            ports = None
            for s, answer in zip(rows, answers):
                key = s.event, answer
                if key not in matches:
                    alternatives = set((1+fixed[s.prior[fixed] == answer]).tolist())
                    if button == 6 and value(s.prior, s.command, 0) == answer:
                        alternatives.add(0)
                    matches[key] = alternatives
                ports = matches[key].copy() if ports is None else ports.intersection(matches[key])
                if not ports:
                    break
            if not ports:
                counters["waiting"] += 1
                if audit is not None:
                    audit.append(dict(problem=problem, trigger="failure" if conflict else "prerequisite",
                                      command_class=button, prior=prior, site=k, members=len(sites), conflict=conflict,
                                      options=0, masked=0, aliases=0, status="missing_input"))
                if conflict:
                    counters["failures"] += 1
                    if readers is not None and readers.command[0] == button and mode not in ("no_failure", "no_discovery"):
                        readers.domain = prefix, fixed
                        readers.gaps.append(dict(problem=problem, sites=sites, prior=prior, conflict=conflict,
                                                 sources=sources, answers=answers,
                                                 reference=reference(tuple(readers.command), k, prior)))
                    if waiting is None:
                        waiting = dict(problem=problem, conflict=conflict, reason="no_matching_input",
                                       wake="new_projection_or_role_split")
                if frontier is not None and (not conflict or scope is not None):
                    frontier["pending"].append(dict(problem=problem, button=button, site=k, members=len(sites),
                                                     prior=prior, source=sources[0], support=len(sources)))
                    if audit is not None:
                        audit[-1].update(source=sources[0], support=len(sources))
                continue
            counters["matched"] += 1
            ports = sorted(ports)
            basis = None if scope is None else reach.Basis(scope, prefix, fixed, sites, prior, rows, answers, ports)
            if readers is not None and readers.command[0] == button:
                selected = tuple(readers.command)
                original = reference(selected, k, prior)
                explicit = k in supplied[selected if selected in known else None]
                readers.collect(prefix, problem, sites, prior, sources, answers, conflict, ports.copy(), original, explicit, basis)
            fallback = ports[0]
            resumed = None
            if pending and problem in pending and mode not in ("shadow", "no_discovery", "no_retention"):
                resumed = resumed_input(samples, problem, pending[problem], fallback, sources, activated)
                frontier["resumed"].append(resumed)
            old = None if mode == "no_retention" else history.get(problem)
            accepted = bool(old and old["status"] == "retained" and old["port"] in ports and old["event"] in sources)
            if accepted:
                ports.remove(old["port"])
                ports.insert(0, old["port"])
            query = None
            for c in options:
                readings = {}
                reads = clicks = 0
                cold = None
                for p in ports:
                    output = value(prefix.current, c, p)
                    readings.setdefault(output, p)
                    if p == fallback:
                        cold = output
                    reads += 1
                    clicks += int(p == 0)
                baseline = reference(c, k, prior)
                cause = (dict(trigger="failure" if conflict else "opportunity") if basis is None
                         else reach.motivation(basis, c, conflict, mode, problem))
                if cause.get("test"):
                    frontier["extensions"].append(dict(problem=problem, command=list(c), site=k, sites=sites,
                                                        prior=prior, sources=sources, reference=baseline, **cause["test"]))
                if basis is not None and cause["reach"]["kind"] in reach.NEW:
                    frontier["transitions"].append(dict(problem=problem, command=list(c), failed=bool(conflict),
                                                         distinct=list(readings) != [baseline], reach=cause["reach"]))
                if list(readings) == [baseline]:
                    continue
                trigger = cause["trigger"]
                counters[{"failure":"failures", "opportunity":"opportunities", "exploration":"explorations"}[trigger]] += 1
                if basis is not None and conflict and cause["reach"]["kind"] in reach.NEW:
                    counters["joint"] += 1
                if audit is not None:
                    if query is None:
                        query = dict(problem=problem, trigger=trigger, command_class=button, prior=prior, site=k,
                                     members=len(sites), conflict=conflict, options=0, masked=0, aliases=0,
                                     status="matched")
                        audit.append(query)
                    query["options"] += 1
                    if basis is not None:
                        causes = query.setdefault("triggers", {})
                        causes[trigger] = causes.get(trigger, 0)+1
                        if len(causes)>1:
                            query["trigger"] = "mixed"
                if mode in ("no_discovery", "no_"+trigger):
                    counters["masked"] += 1
                    if query:
                        query["masked"] += 1
                    continue
                if (offer and offer["kind"] == "experiment" and offer["command"] == list(c)
                        and offer["effect"]["phase"] == 0 and offer["effect"]["members"] == points(width, sites)
                        and set(readings).issubset(offer["trial"]["answers"])):
                    counters["aliases"] += 1
                    if query:
                        query["aliases"] += 1
                    continue
                if discrimination:
                    if c not in permissions:
                        if c not in projections and offer and offer["kind"] in ("prepare", "continue"):
                            projections[c] = frozen_effects(samples, frame, list(c), prefix=prefix)
                        permissions[c] = contrasts.protection(samples, frame, c, offer, projections.get(c, {}).values())
                    if permissions[c] != "clear":
                        continue
                    if protected:
                        permissions[c] = "at_risk"
                        continue
                else:
                    # Frozen producers before discrimination used this lexicographic order.
                    rank = (bool(old), bool(conflict), len(sites), len(readings))
                    if best is not None and rank <= best:
                        continue
                    best = rank
                vote = dict(problem=problem, **cause, conflict=conflict,
                            command=list(c), prior=prior, sites=sites, phase=0, sources=sources,
                            answers=answers, ports=list(readings.values()), values=list(readings), reference=baseline,
                            path="reuse" if accepted else "reproof" if old else "new", previous=old,
                            fallback=cold if old else None)
                if discrimination:
                    candidates.append((vote, ports, dict(reads=reads, clicks=clicks)))
                else:
                    winner = vote
            if resumed is not None and audit is not None:
                if query is None:
                    # This input now works, but agrees on every current
                    # alternative. It closes a prerequisite without a vote.
                    query = dict(problem=problem, trigger="prerequisite", command_class=button, prior=prior, site=k,
                                 members=len(sites), conflict=conflict, options=0, masked=0, aliases=0,
                                 status="input_ready")
                    audit.append(query)
                query["resumed"] = resumed
    if discrimination:
        candidates = [row for row in candidates if permissions[tuple(row[0]["command"])] == "clear"]
        stamp = contrasts.discriminate(active, candidates, frontier["extensions"], scope.groups, permissions)
        if discrimination == 2 and mode not in ("shadow", "no_failure", "no_retention", "no_discovery"):
            stamp = contrasts.revisit_preparation(stamp, candidates, scope, samples, active,
                                                   offer, width, prior_predictions or {})
        frontier["discrimination"] = stamp
        if stamp["winner"] is not None:
            winner = candidates[stamp["winner"]-1][0]
    if winner:
        n = len(winner["ports"])
        # Historical input coordinates can coincide even when their new
        # readings differ. The learner shares the corresponding operation
        # on the training prefix and expands both paths at the live call.
        used = set(winner["sources"])
        clicks = [s.command[1]+s.command[2]*width+1 for s in samples if s.event in used]
        nodes = len({tuple(clicks if p == 0 else [p]*len(clicks)) for p in winner["ports"]})
        verified = dict(nodes=nodes, executions=len(winner["sources"])*(1+n+nodes),
                        distinct=len(set(winner["values"] + [winner["reference"]])), weighted=False,
                        complete=True, operations=["at"], projection="click" if 0 in winner["ports"] else None)
        winner = dict(winner, verification=verified, binding=digest([samples[-1].event, winner, verified]))
    if waiting is None and frontier is not None and frontier["pending"]:
        waiting = dict(problem=frontier["pending"][0]["problem"], conflict=[], reason="missing_input",
                       wake="new_visible_input")
    status = ("deadline" if remaining <= 1 else "withdrawn" if not available else
              ("shadow" if mode == "shadow" else "proposal") if winner else "waiting" if waiting else "no_opportunity")
    result = dict(status=status, counts=counters, unresolved=waiting, choice=winner)
    if frontier is not None:
        result["frontier"] = frontier
    return result


# The observer knows the admitted interpreter signatures. A change requires
# an updated independent interpreter, never an optimistic fallback.
CATALOG = digest([1, [["at", ["image", "site"], "colour", "inside", False],
                       ["click", ["command"], "site", "parameterized", False]]])


def probe_for(before, choice):
    identity = ["search_experiment", choice["problem"], choice["command"]]
    return dict(before=before, question=digest(["effect_discrimination", identity]),
                command=choice["command"], problem=choice["problem"], binding=choice["binding"])


def passive_search(order, arb):
    """A paid reader with no vote and an unchanged winner after full deletion."""
    q = order["question"]
    if "companion" not in order:
        require(not order["served"] or order["ranked"] is True, "undeclared passive search")
        return False
    require(order["companion"] is True and order["authority"] is False
            and order["served"] is True and order["ranked"] is False
            and order["status"] == "proposal" and q and arb.get("service_vote_version") == 1
            and q not in arb["ranking_ready"] and q in arb["served"] and q in arb["ready"]
            and arb["choice"]["question"] != q and not order["changed"] and not order["changed_question"]
            and list(action(arb["choice"]["action"])) == order["choice"]["command"]
            == order["selected"] == order["without"], "unbound passive search service")
    return True


def verify_service(decision, contract, event, check):
    order, response = decision["search_experiment"], check["search_experiment"]
    probe = probe_for(event["before_ref"], order["choice"])
    passive = passive_search(order, decision.get("task_arbitration", {}))
    require(order["status"] == "proposal" and order["served"] is True and (order["ranked"] is True or passive)
            and order["authority"] is False and response["served"] is True
            and contract["source"] == "effect_discrimination" and contract["reason"] == "test_search_experiment"
            and contract["subject"] == [probe["problem"]] and contract["queries"] == []
            and contract["before_ref"] == order["before"] == response["before"] == event["before_ref"]
            and contract["question"] == response["question"] == order["question"] == probe["question"]
            and contract["search_probe"] == probe and order["seal"] == response["seal"]
            and contract["action"] == decision["action"] == event["action"]
            and list(action(event["action"])) == order["selected"] == response["selected"] == probe["command"]
            and response["event"] == event["event_id"], "unbound search service")
    return (("resolved", "search_measured") if response["status"] in ("supported", "refuted")
            else ("pending", "search_unread"))


def admission(arb, plan, selected, *, companions=False, predictions=None, recursive=None, placements=None,
              revision_preview=None):
    offers = [(i, c) for i, c in enumerate(arb["candidates"], 1) if "search_probe" in c]
    trials = [c for c in (arb.get("source_replay") or {}).get("contrasts", []) if c["source"] == "search_experiment"]
    require(len(offers) == len(trials) == int(plan["status"] == "proposal"), "unreplayed experiment")
    question = without = None
    ranked = served = changed = changed_question = passive = False
    if offers:
        probe = probe_for(plan["before"], plan["choice"])
        question = probe["question"]
        i, proposal = offers[0]
        trial = trials[0]
        other = trial["replay"]["choice"]
        without = list(action(other["action"]))
        changed = selected != without
        changed_question = arb["choice"]["question"] != other["question"]
        ranked = question in arb["ranking_ready"]
        served = question in arb["served"]
        passive = (companions and not ranked and arb.get("service_vote_version") == 1 and not changed
                   and not changed_question and selected == probe["command"] and arb["choice"]["question"] != question)
        require(trial["removed"] == [i] and trial["changed_command"] is changed
                and trial["changed_question"] is changed_question
                and proposal["source"] == "effect_discrimination" and proposal["reason"] == "test_search_experiment"
                and proposal["subject"] == [probe["problem"]] and proposal["control"] is False
                and proposal["ready"] is True and proposal["question"] == question and proposal["search_probe"] == probe
                and list(action(proposal["action"])) == probe["command"]
                and (served and not ranked) == passive and (not passive or "control_use" not in proposal)
                and (not served or selected == probe["command"]), "altered binding removal")
    body = dict(plan, selected=selected, question=question, ranked=ranked, served=served, without=without,
                changed=changed, changed_question=changed_question, authority=False)
    revision = revision_trials.admission(arb, plan["before"], selected, revision_preview)
    if revision:
        body["revision"] = revision
    whole = whole_trials.admission(arb, plan, selected)
    if whole:
        body["whole_admission"] = whole
    factor = factor_trials.admission(arb, plan, selected)
    if factor:
        body["factor_admission"] = factor
    if passive:
        body["companion"] = True
        passive_search(body, arb)
    if predictions is not None:
        body["predictions"] = predictions
    if recursive is not None:
        body["recursive"] = recursive
    if placements is not None:
        body["placements"] = placements
    return dict(body, seal=digest(body))


def measure(order, event, boundary, data, groups, *, prior=None, bridge_version=2, member_relations=None):
    status = "unknown" if order["served"] else "not_issued"
    actual, errors = [], []
    reference = net = feedback = separation = withdrawn = retained = None
    if order["served"] and boundary == "continuous":
        choice = order["choice"]
        group = groups.get(event)
        missing = group is None or None in order["origins"]
        overlap = group is not None and any(groups.get(r) == group for r in order["reads"])
        separation = "overlap" if overlap else "unknown" if missing else "separate"
        image = np.asarray(data["frame"][-1], dtype=np.uint8).ravel()
        actual = [int(image[k-1]) for k in choice["sites"]]
        errors = [sum(c != v for c in actual) for v in choice["values"]]
        reference = sum(c != choice["reference"] for c in actual)
        if separation == "separate":
            net = reference-errors[0]
            if choice["fallback"] is not None:
                feedback = sum(c != choice["fallback"] for c in actual)-errors[0]
            status = "refuted" if errors[0] else "supported"
            if errors[0]:
                withdrawn = choice["binding"]
            retained = next((p for p, e in zip(choice["ports"], errors) if not e), None)
    payment = dict(version=1, event=event, before=order["before"], seal=order["seal"], served=order["served"],
                   selected=order["selected"], question=order["question"], status=status, boundary=boundary,
                   separation=separation, actual=actual, errors=errors, reference=reference, net=net,
                   feedback=feedback, withdrawn=withdrawn, retained=retained)
    if "revision" in order:
        payment["revision"] = revision_trials.measure(order, event, boundary, data, groups, prior,
                                                     bridge_version=bridge_version, member_relations=member_relations)
    if "whole_trial" in order:
        payment["whole_trial"] = whole_trials.measure(order, event, boundary, data, groups, prior)
    if "factor_trial" in order:
        payment["factor_trial"] = factor_trials.measure(order, event, boundary, data, groups)
    if order.get("frontier", {}).get("extensions"):
        image = np.asarray(data["frame"][-1], dtype=np.uint8).ravel() if boundary == "continuous" else None
        payment["extensions"] = reach.observe_extensions(order, groups, event, image)
    if "predictions" in order:
        image = np.asarray(data["frame"][-1], dtype=np.uint8).ravel() if boundary == "continuous" else None
        payment["predictions"] = ext.measure(order, event, boundary, image, groups)
    if "recursive" in order:
        image = np.asarray(data["frame"][-1], dtype=np.uint8).ravel() if boundary == "continuous" else None
        payment["recursive"] = comp.measure(order, event, boundary, image, groups)
    if "placements" in order:
        image = np.asarray(data["frame"][-1], dtype=np.uint8).ravel() if boundary == "continuous" else None
        payment["placements"] = placement.measure(order, event, boundary, prior, image, groups)
    return payment


def after_reset(order, observed):
    """Mirror pay! after GeneratedRoutes has cleared the previous segment.

    The observation is unchanged. An old stamp cannot authorize a new
    payment from the empty book. Every row sharing a denied problem loses
    its permission, but a fresh question may still be unanswered.
    """
    require(observed["boundary"] != "continuous", "unexpected book reset")
    paid = dict(observed)
    if "placements" in order:
        rows = order["placements"]["rows"]
        denied = {p["problem"] for p in rows if p["previous"] is not None}
        paid["placements"] = [
            dict(r, status="withdrawn") if p["problem"] in denied else r
            for p, r in zip(rows, observed["placements"], strict=True)]
    if "recursive" in order:
        payments = []
        for p, r in zip(order["recursive"]["rows"], observed["recursive"], strict=True):
            row = dict(r)
            expired = (p.get("application") or {}).get("previous") is not None
            if expired:
                row["application"] = dict(r["application"], status="withdrawn", withdrawn=None)
                if r.get("challenge") is not None:
                    row["challenge"] = dict(r["challenge"], verdict="withdrawn", survivor=None, broken=None)
                if r.get("scope") is not None:
                    row["scope"] = dict(r["scope"], verdict="withdrawn", survivor=None)
            if r.get("transport") is not None and (expired or any(
                    t["previous"] is not None for t in p["transport"]["routes"])):
                row["transport"] = dict(r["transport"], status="withdrawn")
            payments.append(row)
        paid["recursive"] = payments
    return paid


class ExperimentReview:
    """Keep only independently measured prior events across consecutive decision points."""

    def __init__(self, mode, build, *, bound_competition=False, waiting_protocol=False, companions=False,
                 discrimination=False, readers=False, reachability=False, composition=False, extensions=False, definitions=False,
                 applications=False, products=False, challenges=False, scopes=False, trial_reuse=False, transport=False,
                 placements=False, fill_effects=False, factor_protocol=False, whole_protocol=False,
                 revision_protocol=False):
        self.mode, self.build = mode, build
        self.bound_competition = bound_competition
        self.waiting_protocol = waiting_protocol
        self.companions = companions
        self.discrimination = discrimination
        self.readers = readers
        self.reachability = reachability
        self.composition = composition
        self.definitions = definitions
        self.applications = applications
        self.products = products
        self.challenges = challenges
        self.scopes = scopes
        self.trial_reuse = trial_reuse
        self.transport = transport
        self.placements = placements
        self.fill_effects = fill_effects
        self.factor_protocol = factor_protocol
        self.whole_protocol = whole_protocol
        self.revision_protocol = 5 if revision_protocol is True else revision_protocol
        self.extensions = extensions
        self.groups = {}
        self.reset()

    def reset(self):
        self.factors = factor_uses.Review(self.factor_protocol) if self.factor_protocol else None
        self.wholes = {}
        self.revisions = {}
        self.motion = (revision_trials.motion.MotionReview(refine_parts=self.revision_protocol >= 4,
                                                         rank_guards=self.revision_protocol >= 5)
                       if self.revision_protocol else None)
        self.last = None
        self.cursors = []
        self.tests = {} if self.extensions else None
        self.history = {}
        self.predictions = {}
        self.recipes = {}
        self.usage = {}
        self.position_history = {}
        self.effect_grants = completion.Grants()
        self.pending = {} if self.waiting_protocol else None

    def observe(self, event, decision, prior, data):
        from tests.bench.check_effect_confirmation import changed

        received = event["event_id"]
        require(received not in self.groups, "duplicate experimental occurrence")
        repeat = decision.get("repeat_confirmation")
        controlled = (decision.get("effect_comparison") or {}).get("stage") == "one_condition"
        eligible = event["action"]["id"] not in (0, 7) and (
            changed(prior, data) or data.get("full_reset") or controlled)
        self.groups[received] = repeat["group"] if repeat else received if eligible else None

    def verify(self, event, decision, check, prior, data, boundary, samples, projections):
        before, received = event["before_ref"], event["event_id"]
        require(self.last in (None, before) and received not in self.groups and received != before
                and event["completion"] == "confirmed" and event["action"] == decision["action"],
                "discontinuous experimental event")
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        menu = sorted(set(prior["available_actions"]))
        arb = decision["task_arbitration"]
        ranked = [action(c["action"]) for c in decision["candidates"]]
        selected = list(action(event["action"]))
        if self.bound_competition:
            ranked = proposal_commands(ranked,tuple(selected),before,decision)
        commands = [c for c in ranked if c[0] in menu]
        remaining = decision["step_review"]["route"]["remaining"]
        require(remaining == arb.get("remaining_actions", remaining), "changed experiment budget")
        route = decision["generated_route"]
        candidates = []
        pool = None
        if self.readers and tuple(selected) in set(map(tuple, commands)):
            pool = ext.Readers(samples, selected, self.predictions, self.groups, route["offer"], self.mode)
        explored = discover(samples, frame, commands, self.history, self.mode, remaining, route["offer"],
                            projections=projections, available=route["rebind"] != {"status": "withdrawn"},
                            audit=candidates, pending=self.pending, readers=pool,
                            discrimination=self.discrimination, prior_predictions=self.predictions,
                            scope=reach.Scope(self.cursors, self.groups, self.tests) if self.reachability else None)
        counts = explored["counts"]
        require(len({q["problem"] for q in candidates}) == len(candidates)
                and sum(q["status"] == "missing_input" for q in candidates) == counts["waiting"]
                and all(sum(q[k] for q in candidates) == counts[k] for k in ("aliases", "masked"))
                and all(sum(q.get("triggers", {q["trigger"]:max(q["options"], 1)}).get(t, 0)
                            for q in candidates) == counts.get(name, 0)
                        for t, name in (("failure", "failures"), ("opportunity", "opportunities"),
                                        ("exploration", "explorations"))),
                "unobserved or duplicated candidate relation")
        choice = explored["choice"]
        anchor = samples[0].before if samples else before
        reads = [anchor] + [s.event for s in samples]
        origins = [self.groups.get(s) for s in choice["sources"]] if choice else []
        protection = dict(remaining=remaining, image=digest([list(frame.shape), sha256(frame.tobytes(order="F")).hexdigest()]))
        plan = dict(version=1, before=before, anchor=anchor, build=self.build, catalog=CATALOG, mode=self.mode, menu=menu,
                    protection=protection, reads=reads, origins=origins, **explored)
        if self.whole_protocol and samples and route["rebind"] != {"status": "withdrawn"}:
            whole = whole_trials.propose(self.wholes, plan, samples, frame, representatives(samples, frame, commands),
                                         route["offer"], self.groups, version=whole_trials.trial_version(self.build))
            if whole:
                plan["whole_trial"] = whole
        revision_preview = None
        if self.revision_protocol:
            revision_preview = revision_trials.propose(self.motion, self.revisions, plan, samples, frame,
                                                       representatives(samples, frame, commands), route, self.groups)
        if self.factor_protocol >= 3 and self.factors.published:
            trial = factor_trials.propose(self.factors, plan, samples, frame, representatives(samples, frame, commands),
                                          projections, route["offer"], self.groups)
            if trial:
                plan["factor_trial"] = trial
        if self.bound_competition:
            slot = ranked.index(tuple(selected))+1 if tuple(selected) in ranked else 0
            plan["competition"] = dict(version=1,slot=slot,seal=digest(ranked))
        signed = decision["search_experiment"].get("predictions")
        predictions = ext.check_forecast(pool.predictions(choice) if pool else [], signed)
        recursive = None
        if self.composition:
            recursive = comp.commitment(pool, self.recipes, choice, predictions, decision["adjacent_effect"]["forecast"],
                                        decision["search_experiment"].get("recursive"), definitions=self.definitions,
                                        application_history=self.usage if self.applications else None,
                                        products=self.products, challenges=self.challenges, scopes=self.scopes,
                                        trial_reuse=self.trial_reuse, transport=self.transport)
        placements = None
        if self.placements:
            placements = placement.commitment(pool, self.position_history, frame, plan, predictions, recursive,
                                              decision["adjacent_effect"]["forecast"],
                                              decision["search_experiment"].get("placements"),
                                              version=int(self.placements))
        order = admission(arb, plan, selected, companions=self.companions,
                          predictions=predictions, recursive=recursive, placements=placements,
                          revision_preview=revision_preview)
        require(reads == decision["generated_reads"]["reads"] and reads[-1] == before
                and digest(order) == digest(decision["search_experiment"]), "altered prospective search")
        completion.verify_order(decision, order, frame, self.effect_grants, self.fill_effects)
        frozen = self.factors.prepare(order, frame, decision,
                                      prefix=[s.prior for s in samples]) if self.factor_protocol else None
        # Freeze the peers before looking at the response. Exact commands include both click axes.
        peer = next((s for s in reversed(samples) if choice and list(s.command) == choice["command"]), None)
        latest = None if peer is None else [int(peer.windows[-1][i-1]) for i in choice["sites"]]
        # The response enters only after the complete contract has been reproduced.
        self.observe(event, decision, prior, data)
        result = measure(order, received, boundary, data, self.groups, prior=frame.ravel(),
                         bridge_version=self.revision_protocol if self.revision_protocol < 3 else 2,
                         member_relations=self.revision_protocol >= 3)
        if boundary != "continuous":
            result = after_reset(order, result)
        require(digest(result) == digest(check["search_experiment"]), "incorrect experimental receipt")
        if self.whole_protocol:
            whole_trials.retain(self.wholes, order, result)
        if self.revision_protocol:
            revision_trials.retain(self.revisions, order, result)
            if boundary != "continuous":
                self.motion = revision_trials.motion.MotionReview(refine_parts=self.revision_protocol >= 4,
                                                                rank_guards=self.revision_protocol >= 5)
        if self.factor_protocol:
            factors = self.factors.settle(frozen, order, result, check["factor_uses"], data, self.groups)
            if boundary != "continuous":
                self.factors = factor_uses.Review(self.factor_protocol)
        if self.fill_effects:
            completion.verify_use(decision, order, result, prior, data, event, check)
            completion.remember(self.effect_grants, order, result)
        terminal = {}
        if recursive is not None and self.applications:
            terminal["grid"] = evidence.grid(recursive, decision["adjacent_effect"]["forecast"], frame, data, boundary)
        spatial = None
        if placements is not None:
            whole = positions.grid(placements, decision["adjacent_effect"]["forecast"], frame, data, boundary)
            spatial = dict(issue=placements, payments=result["placements"], reads=reads, grid=whole)
        self.last = received
        if self.reachability:
            if boundary != "continuous":
                self.cursors.clear()
                if self.tests is not None:
                    self.tests.clear()
            elif self.mode not in ("shadow", "no_discovery", "no_retention") and plan["frontier"]["eligible"]:
                for test in plan["frontier"].get("extensions", ()):
                    if not test["masked"]:
                        for item in test["experiments"]:
                            self.tests.setdefault(item["key"], dict(event=received, before=before, seal=order["seal"]))
                cursor = dict(before=before, event=received, slot=len(reads), seal=order["seal"],
                              eligible=plan["frontier"]["eligible"])
                if self.discrimination == 2:
                    if order["ranked"] or order["served"]:
                        cursor["reserved"] = order["question"]
                    opening = contrasts.preparation_failure(order, route, check.get("generated_route"), self.groups,
                                                           frame, data["frame"][-1], received)
                    if opening is not None:
                        cursor["preparation"] = opening
                self.cursors.append(cursor)
        if boundary != "continuous":
            self.predictions.clear()
            self.recipes.clear()
            self.usage.clear()
            self.position_history.clear()
        else:
            if placements is not None:
                placement.retain(self.position_history, order, result["placements"], received)
            if predictions is not None:
                ext.retain(self.predictions, order, result["predictions"], received)
            if recursive is not None:
                comp.retain(self.recipes, order, result["recursive"], received)
                if self.applications:
                    consumer.retain(self.usage, order, result["recursive"], received)
        if self.waiting_protocol and boundary != "continuous":
            self.pending.clear()
        elif self.waiting_protocol and self.mode not in ("shadow", "no_discovery", "no_retention"):
            for row in plan["frontier"]["resumed"]:
                del self.pending[row["problem"]]
            opening = dict(before=before, event=received, slot=len(reads), seal=order["seal"])
            for row in plan["frontier"]["pending"]:
                self.pending.setdefault(row["problem"], opening)
        assessed = result["status"] in ("supported", "refuted")
        if assessed and self.mode != "no_retention":
            self.history[choice["problem"]] = dict(event=received, binding=choice["binding"], port=result["retained"],
                                                    status="retained" if result["retained"] is not None else "restricted",
                                                    retired=result["withdrawn"])
        reference = None
        if choice:
            actual = result["actual"]
            reference = dict(original=result["reference"],
                             unchanged=sum(v != choice["prior"] for v in actual) if actual else None,
                             latest=(sum(a != b for a,b in zip(actual, latest, strict=True))
                                     if actual and latest is not None else None),
                             latest_event=None if peer is None else peer.event)
        return dict(event=received, before=before, mode=self.mode, status=plan["status"], seal=order["seal"],
                    **({"factors": factors} if self.factor_protocol else {}),
                    **({"revision": dict(issue=order["revision"], payment=result["revision"])}
                       if "revision" in order else {}),
                    **({"whole": dict(trial=order["whole_trial"], issued=order["whole_admission"],
                                    payment=result["whole_trial"])} if "whole_trial" in order else {}),
                    **({"frontier": plan["frontier"]} if self.waiting_protocol else {}),
                    candidates=candidates, missing=plan["unresolved"], confirmation=self.groups[received],
                    origins=origins, errors=result["errors"], actual=result["actual"], peers=reference,
                    **({k: choice[k] for k in ("sites", "values", "prior", "reference", "conflict", "ports",
                                               "sources", "fallback", "verification")} if choice else {}),
                    **({k:choice[k] for k in ("legacy_trigger", "reach")} if choice and self.reachability else {}),
                    **({k:choice[k] for k in ("test", "guard")} if choice and self.extensions else {}),
                    counts=plan["counts"], trigger=choice and choice["trigger"], path=choice and choice["path"],
                    problem=choice and choice["problem"], binding=choice and choice["binding"],
                    previous=choice and choice["previous"], implementations=0 if not choice else len(choice["ports"]),
                    executed=0 if not choice else choice["verification"]["executions"], selected=selected,
                    offered=choice and choice["command"], without=order["without"], changed=order["changed"],
                    changed_question=order["changed_question"], ranked=order["ranked"], served=order["served"],
                    **({"companion": True} if "companion" in order else {}),
                    **({"predictions": dict(issue=predictions, payments=result["predictions"])}
                       if predictions is not None else {}),
                    **({"extensions": dict(issue=plan["frontier"]["extensions"], trials=result["extensions"])}
                       if "extensions" in result else {}),
                    **({"placements": spatial} if spatial is not None else {}),
                    **({"recursive": dict(issue=recursive, payments=result["recursive"], **terminal)}
                       if recursive is not None else {}),
                    result=result["status"], separation=result["separation"], net=result["net"], feedback=result["feedback"],
                    boundary=boundary, withdrawn=result["withdrawn"], retained=result["retained"])


def summary(rows):
    """Occurrences and comparisons have different denominators. Keep negative deltas."""
    counts = Counter()
    for row in rows:
        trial = row.get("search_experiment")
        if trial is None:
            counts["out_of_scope"] += 1
            continue
        counts["reviewed"] += 1
        if "whole" in trial:
            counts.update(whole_trials.counts(trial["whole"]))
        if "revision" in trial:
            counts.update(revision_trials.counts(trial["revision"]))
        counts["state_"+trial["status"]] += 1
        counts["program_executions"] += trial["executed"]
        counts["implementations"] += trial["implementations"]
        counts["roles"] += trial["counts"]["attempted"]
        counts["missing"] += trial["counts"]["waiting"]
        if "frontier" in trial:
            for key in ("pending", "resumed"):
                counts["prerequisite_"+key] += len(trial["frontier"][key])
            if "transitions" in trial["frontier"]:
                for changed in trial["frontier"]["transitions"]:
                    counts["new_"+changed["reach"]["kind"]] += 1
                    counts["new_with_failure"] += int(changed["failed"])
                    counts["new_same_reference"] += int(not changed["distinct"])
                counts["explorations"] += trial["counts"]["explorations"]
                counts["joint_triggers"] += trial["counts"]["joint"]
        for field in ("failures", "opportunities", "aliases", "masked"):
            counts[field] += trial["counts"][field]
        if "predictions" in trial:
            p = trial["predictions"]
            counts.update(ext.counts(p["issue"], p["payments"]))
        if "recursive" in trial:
            counts.update(evidence.application_counts(trial))
        if "placements" in trial:
            counts.update(positions.counts(trial))
        if not trial["binding"]:
            continue
        for use in ("all", trial["trigger"]):
            prefix = use+"_"
            counts[prefix+"verified"] += 1
            if trial.get("companion"):
                counts[prefix+"companion"] += 1
            for key in ("ranked", "served", "changed", "changed_question"):
                counts[prefix+key] += int(trial[key])
            counts[prefix+"proposed"] += int(trial["status"] == "proposal")
            counts[prefix+trial["result"]] += 1
            counts[prefix+"withdrawn"] += int(trial["withdrawn"] is not None)
            counts[prefix+"applied_"+trial["path"]] += int(trial["served"])
            if trial["net"] is not None:
                counts[prefix+"independent"] += 1
                counts[prefix+"net_member_hits"] += trial["net"]
            if trial["feedback"] is not None:
                counts[prefix+"feedback_compared"] += 1
                counts[prefix+"feedback_member_hits"] += trial["feedback"]
    return dict(counts)


def totals(rows):
    counts = Counter()
    for row in rows:
        counts.update(row)
    return dict(counts)
