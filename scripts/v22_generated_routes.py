"""Check experiment and handoff receipts from the sealed public prefix."""

from collections import Counter, defaultdict

import numpy as np

from scripts.v22_generated_outcomes import assess_handoff, fulfilled_scope, verify_priority
from scripts.v22_generated_reads import Prefix, points
from scripts.v22_generated_value import ValueReview
from scripts.v22_operational import action, digest, legal, require


def scope_of(offer):
    e, plan = offer["effect"], offer["plan"]
    return digest([offer["kind"], offer["command"], e["members"], e["guards"], e["phase"],
                   e["prior"], e["value"], None if plan is None else plan["caller"]])


def probe_for(before, offer):
    effect, plan = offer["effect"], offer["plan"]
    scope = scope_of(offer)
    proof = digest([scope, effect["sources"], None if plan is None else plan["sources"]])
    require(offer["scope"] == scope and offer["proof"] == proof and type(offer["fresh"]) is bool,
            "changed generated purpose, command, or evidence")
    question = digest(["effect_discrimination", ["generated_route", offer["command"], scope]])
    return dict(question=question, before=before, command=offer["command"], kind=offer["kind"],
                scope=scope, proof=proof, fresh=offer["fresh"])


def companion(issue, arb):
    """A passive experiment receives the winning command without voting."""
    if "companion" not in issue:
        require(not issue["served"] or arb.get("service_vote_version") != 1
                or issue["question"] in arb["ranking_ready"], "missing companion declaration")
        return False
    offer, q = issue["offer"], issue["question"]
    unranked = bool(q and arb.get("service_vote_version") == 1 and q not in arb["ranking_ready"])
    eligible = bool(unranked and offer and offer["kind"] == "experiment"
                    and offer["command"] == issue["selected"] == issue["without"] and not issue["changed"])
    require(issue["companion"] is eligible and (not unranked or issue["served"] is eligible),
            "detached or incorrectly billed generated companion")
    if eligible:
        require(arb["choice"]["question"] != q and q in arb["ready"] and arb["served"].count(q) == 1,
                "repeated, ranked or unbound generated companion")
    return eligible


def verify_service(decision, contract, event, check):
    issue, paid = decision["generated_route"], check["generated_route"]
    probe = probe_for(issue["before"], issue["offer"])
    companion(issue, decision["task_arbitration"])
    require(issue["version"] in (1, 2, 3, 4, 5) and issue["served"] is True and paid["served"] is True
            and contract["source"] == "effect_discrimination" and contract["reason"] == "test_generated_route"
            and contract["subject"] == [probe["scope"]] and contract["queries"] == []
            and contract["before_ref"] == issue["before"] == paid["before"] == event["before_ref"]
            and contract["question"] == paid["question"] == issue["question"] == probe["question"]
            and contract["generated_probe"] == probe
            and contract["action"] == decision["action"] == event["action"]
            and list(action(event["action"])) == issue["selected"] == paid["selected"] == probe["command"]
            and paid["event"] == event["event_id"], "unpaid generated question")
    return (("resolved", "generated_response") if paid["boundary"] == "continuous"
            else ("pending", "generated_boundary"))


def use_key(command, effect):
    return digest([command, effect["members"], effect["phase"], effect["prior"],
                   sorted(set(tuple(x) for x in effect["guards"]))])


def frozen_effects(samples, frame, command, *, prefix=None, focus=None):
    """Recover the decision table using the independent raw-history reader."""
    if prefix is None:
        prefix = Prefix(samples, frame, command)
    elif prefix.command != command:
        prefix = (prefix.with_command(command) if hasattr(prefix, "with_command")
                  else Prefix(samples, frame, command))
    last = next((i for i in reversed(range(len(samples))) if samples[i].command == command), None)
    predictions = {}

    def declare(sites, phase, old, value, ports, evidence):
        key = digest([sites, phase, old, value])
        guards = [[*points(prefix.width, [k])[0], colour] for lag, k, colour in ports if not lag and k > 0]
        alternatives = [dict(value=v, sources=sorted(evidence[v])) for v in sorted(evidence)]
        predictions[key] = dict(id=key, members=points(prefix.width, sites), phase=phase,
                                prior=old, value=value, guards=guards, evidence=alternatives,
                                sources=sorted(set().union(*evidence.values())),
                                rivals=sorted(set(evidence)-{value}))

    for sites, values in prefix.groups():
        if focus is not None and focus.isdisjoint(sites):
            continue
        old = int(prefix.current[sites[0]-1])
        if any(prefix.current[i-1] != old for i in sites):
            continue
        kinds = defaultdict(set)

        def add(active, values=values, old=old, kinds=kinds):
            for i in active:
                v = values[i]
                if not v or v//256 == old:
                    kinds[v % 256 if v else old].add(samples[i].event)

        status, path, active, _, _ = prefix.query(values)
        if status in ("known", "inseparable"):
            add(active)
        main = next(iter(kinds)) if status == "known" and kinds else None
        fixed, _, active, _, _ = prefix.query(values, control=True)
        if fixed == "known":
            add(active)
        if last is not None:
            add([last])
        if kinds and set(kinds) != {old}:
            declare(sites, 0, old, min(kinds) if main is None else main, path, kinds)
    for sites, words in prefix.groups(phase=True):
        if focus is not None and focus.isdisjoint(sites):
            continue
        status, path, active, _, _ = prefix.query(words)
        if status != "known" or not words[active[0]]:
            continue
        word = words[active[0]]
        old = word[0][1]
        if any(prefix.current[i-1] != old for i in sites):
            continue
        for phase, _, value in word:
            if value != word[-1][-1]:
                declare(sites, phase, old, value, path, {value: {samples[i].event for i in active}})
    return predictions


def render(frame, effects):
    predicted = frame.copy()
    for item in effects:
        if not item["phase"]:
            for x, y in item["members"]:
                predicted[y, x] = item["value"]
    return predicted


def paid_readings(issue, frames):
    out = []
    forecast = next((r for r in issue["predictions"] if r["command"] == issue["selected"]), None)
    if forecast:
        for e in forecast["effects"]:
            phase = e["phase"] or len(frames)
            observed = [int(frames[phase-1][y, x]) for x, y in e["members"]] if phase <= len(frames) else []
            out.append(dict(key=use_key(issue["selected"], e), id=e["id"], members=e["members"],
                            phase=e["phase"], value=e["value"], observed=observed,
                            matched=all(x == e["value"] for x in observed) if observed else None))
    return out


def rebuild_guards(frame, samples, caller, sites, prior, value, *, allow_absent=False):
    """Replay joint deletion from raw images, never from the claimed port list."""
    positive, bad = [], []
    for row in samples:
        if row.command != caller or any(row.prior[k-1] != prior for k in sites):
            continue
        matches = all(row.edits.get(k) == 256*prior+value for k in sites)
        (positive if matches else bad).append(row)
    require(positive, "no positive occurrence for consumer guard")
    if not bad:
        return [], [], sorted(row.event for row in positive)
    current = frame.ravel()
    for source in reversed(positive):
        path, remaining = [], bad
        while remaining:
            # Only a currently bound port that distinguishes the earliest
            # surviving counterexample is eligible. Break equal gains by site.
            candidates = np.flatnonzero((source.prior == current) & (remaining[0].prior != current)).tolist()
            if not candidates:
                break
            k = max(candidates, key=lambda j: sum(row.prior[j] != current[j] for row in remaining))
            path.append(k)
            remaining = [row for row in remaining if row.prior[k] == current[k]]
        if remaining:
            continue

        def matches(row, removed=None):
            return all(row.prior[k] == current[k] for k in path if k != removed)

        for k in reversed(path.copy()):
            if not any(matches(row, k) for row in bad):
                path.remove(k)
        support = sorted(row.event for row in positive if matches(row))
        guards, drops = [], []
        for k in path:
            counterexample = next(row.event for row in bad if matches(row, k))
            y, x = divmod(k, frame.shape[1])
            guards.append([x, y, int(current[k])])
            drops.append(dict(guard=guards[-1], source=source.event, counterexample=counterexample))
        return guards, drops, support
    if allow_absent:
        return None
    raise ValueError("no surviving external guard")


def source_coverage(command, samples, frame, required, holds, sources):
    width = frame.shape[1]
    observed = set()
    for sample in samples:
        if tuple(sample.command) != command:
            continue
        if any(sample.prior[y*width+x] != frame[y, x] for x, y in required.keys() | holds.keys()):
            continue
        if any(1+y*width+x in sample.words for x, y in holds):
            return False, True
        observed.add(sample.event)
    return bool(observed and observed == set(sources)), False


def verify_subgoal(plan, effect, command, frame, samples, table):
    """Reconstruct joint witnesses, explicitly keeping unobserved guard paths open."""
    caller = plan["caller"]
    sites = [x+1 + y*frame.shape[1] for x, y in effect["members"]]
    a, b = effect["prior"], effect["value"]
    require(effect["phase"] == 0 and a != b and effect["id"] == digest([sites, 0, a, b]),
            "wrong target role")
    controls = [[x, y, a] for x, y in effect["members"]]
    wanted = sorted([q for q in controls if frame[q[1], q[0]] != a])
    guards = [q for q in effect["guards"] if q not in wanted]
    holds = sorted([q for q in controls if q not in wanted] + guards)
    require(wanted and wanted == plan["wanted"] and sorted(effect["guards"]) == sorted(wanted+guards)
            and holds == plan["holds"] and all(frame[y, x] == v for x, y, v in guards)
            and not any([x, y] in effect["members"] for x, y, v in guards), "changed generated antecedent")

    expected, drops, origin = rebuild_guards(frame, samples, caller, sites, a, b)
    require(guards == expected and effect.get("guard_witnesses") == drops,
            "changed or absent guard and deletion proof")
    require(origin and origin == effect["sources"] and effect["evidence"] == [dict(value=b, sources=origin)]
            and effect["rivals"] == [], "invented consumer or historical support")
    require(any(members == sites for members, _ in Prefix(samples, frame, caller).groups()),
            "paid only a fragment of a previously joint consumer")
    require(command in plan["candidates"] and not (set(map(tuple, plan["blocked"])) &
            set(map(tuple, plan["candidates"]))), "inadmissible preparatory command")
    # A witness is a single historical occurrence for the entire demand.
    # The same colour in distinct episodes cannot be spliced together.
    rows = defaultdict(dict)
    required = {(x, y): v for x, y, v in wanted}
    keep = {(x, y): v for x, y, v in holds}
    for item in table.values():
        for x, y in item["members"]:
            if (x, y) in keep:
                require(all(e["value"] == keep[x, y] for e in item["evidence"]), "known protected loss")
            if item["phase"] or (x, y) not in required and (x, y) not in keep:
                continue
            for witness in item["evidence"]:
                for ref in witness["sources"]:
                    rows[ref][x, y] = witness["value"]
    require(any(required.items() <= r.items() for r in rows.values()) and set(rows) <= set(plan["sources"])
            and set(origin) <= set(plan["sources"]), "unwitnessed conditional preparation")
    complete = {**required, **keep}
    covered = True
    if "protected" in plan:
        covered, damage = source_coverage(tuple(command), samples, frame, required, keep, rows)
        require(not damage and plan["protected"] == sorted(guards) and (command in plan["covered"]) == covered,
                "uncovered or damaged protected input")
    require((command in plan["universal"]) == (covered and all(complete.items() <= r.items() for r in rows.values()))
            and (command in plan["possible"]) == any(complete.items() <= r.items() for r in rows.values())
            and (command in plan["unknown"]) == (not covered or any(len(r) != len(complete)
                and r.items() <= complete.items() for r in rows.values())), "unsafe command projection")


def inverse_image(plan, effect, frame, samples, commands, projections, prefix):
    """Independently recover the whole finite preimage, not just the chosen arm.

    Commands never observed in this prefix share their query result. Only
    member and guard groups can influence this inverse image.
    """
    required = {(x, y): v for x, y, v in plan["wanted"]}
    holds = {(x, y): v for x, y, v in plan["holds"]}
    complete = required | holds
    focus = {x+1+y*frame.shape[1] for x, y in complete}
    seen = {tuple(row.command) for row in samples}
    groups = defaultdict(list)
    for c in commands:
        groups[c if c in seen else None].append(c)
    support = defaultdict(set)
    rows, blocked = {}, set()
    for k, peers in groups.items():
        table = next((projections[c] for c in peers if c in projections), None)
        if table is None:
            table = frozen_effects(samples, frame, list(peers[0]), prefix=prefix, focus=focus)
        evidence = defaultdict(dict)
        for item in table.values():
            for x, y in item["members"]:
                if (x, y) not in complete:
                    continue
                for answer in item["evidence"]:
                    value = answer["value"]
                    if (x, y) in holds and value != holds[x, y]:
                        blocked.add(k)
                    if item["phase"]:
                        continue
                    if required.get((x, y)) == value:
                        support[x, y].add(k)
                    for event in answer["sources"]:
                        evidence[event][x, y] = value
        rows[k] = evidence
    # Ineligible rows do not contribute an uncovered guard or acquire
    # universal status from an empty set of observed successors.
    anchor = min(required, key=lambda pt: len(support[pt]))
    result = {key: [] for key in ("candidates", "blocked", "possible", "unknown", "universal")}
    if "protected" in plan:
        result.update(covered=[], negative=[])
    origins = set(effect["sources"])
    for k in support[anchor]:
        peers = groups[k]
        covered = True
        if "protected" in plan:
            covered, damage = source_coverage(k, samples, frame, required, holds, rows[k])
            if damage:
                blocked.add(k)
        if k in blocked:
            result["blocked"].extend(peers)
            continue
        values = rows[k].values()
        if any(required.items() <= row.items() for row in values):
            result["candidates"].extend(peers)
            origins.update(rows[k])
        possible = any(complete.items() <= row.items() for row in values)
        if possible:
            result["possible"].extend(peers)
        if covered and values and all(complete.items() <= row.items() for row in values):
            result["universal"].extend(peers)
        unknown = not covered or not values or any(row.items() < complete.items() for row in values)
        if unknown:
            result["unknown"].extend(peers)
        if "protected" in plan and covered:
            result["covered"].extend(peers)
            if not possible and not unknown:
                result["negative"].extend(peers)
    require(tuple(plan["caller"]) in commands and plan["sources"] == sorted(origins)
            and all(plan[key] == [list(c) for c in sorted(peers)] for key, peers in result.items()),
            "changed command domain, partial witnesses or preimage")


def effect_binding(offer, table):
    """Compare all generators on exactly the same prior, sites, phase and outcome."""
    a = offer["effect"]
    for b in table.values():
        if a["phase"] != b["phase"] or a["members"] != b["members"]:
            continue
        errors = []
        for slot, key in ((2, "prior"), (4, "value")):
            if a[key] != b[key]:
                errors.extend([slot, j, 1, 2] for j in range(1, len(a["members"])+1))
        return dict(status="natural" if a["id"] == b["id"] and not errors else "rejected",
                    failures=errors, missing=[])
    return dict(status="missing")


def binding_proof(live, before, reads, caller_admitted, frame, forecast):
    """Recompute a binding even if a different program won the current round."""
    if live is None:
        return dict(status="absent")
    past = live["event"]
    if past != before:
        return dict(status="expired", event=past)
    if not set(live["sources"]) <= reads:
        return dict(status="withdrawn", event=past)
    if not caller_admitted:
        return dict(status="unavailable", event=past)
    plan = live["plan"]
    if any(frame[y, x] != v for x, y, v in plan["wanted"]+plan["holds"]):
        return dict(status="lost", event=past)
    return dict(effect_binding(live, forecast()), event=past)


def opportunity(command, effect, last, history, width):
    """Reconstruct whether another represented answer can change the empirical decision."""
    old = last["reuse"]
    if old is None or old["first"] or old["actual"] or old["prior"] or old["avoided"]:
        return None
    if (not old["same"] or old["previous"] != last["id"] or last["id"] != effect["id"]
            or last["rivals"] != sorted(effect["rivals"]) or effect["phase"] or not effect["rivals"]):
        return None
    support = {r["value"]: r["sources"] for r in effect["evidence"]}
    answers = sorted(support)
    weights = [len(support[a]) for a in answers]
    winner = effect["value"]
    if sum(weights) != len(effect["sources"]) or any(
            len(support[winner]) <= len(support[v])+1 for v in answers if v != winner):
        return None
    conditions = [[x, y, effect["prior"]] for x, y in effect["members"]]+sorted(effect["guards"])

    def mismatch(ref):
        frame = history[ref].prior
        for x, y, value in conditions:
            present = int(frame[x+width*y])
            if present != value:
                return [ref, x, y, value, present]
        return None

    for ref in old["opened"], old["event"]:
        if ref not in support[winner] or ref not in history or history[ref].command != command or mismatch(ref):
            return None
    misses = []
    for value in answers:
        if value == winner:
            continue
        for ref in support[value]:
            if ref not in history or history[ref].command != command:
                return None
            row = mismatch(ref)
            if not row:
                return None
            misses.append(row)
    if not misses:
        return None
    token = effect["prior"]*256+winner if winner != effect["prior"] else None
    for ref, record in history.items():
        if (record.command == command and not mismatch(ref)
                and any(record.edits.get(x+width*y+1) != token for x, y in effect["members"])):
            return None
    scope = scope_of(dict(kind="experiment", command=command, plan=None, effect=effect))
    return dict(key=use_key(command, effect), command=command, program=effect["id"], scope=scope,
                opened=old["opened"], event=old["event"], first=old["first"], prior=old["prior"],
                actual=old["actual"], avoided=old["avoided"], answers=answers, weights=weights,
                post=[winner]*len(answers), misses=sorted(misses))


class RouteReview:
    """An independent state machine. Only verified, issued events enter its history."""

    def __init__(self):
        self.version = None
        self.experiments = None
        self.scheduled = []
        self.issued = []
        self.reset()

    def reset(self):
        if self.experiments is not None:
            self.experiments.reset()
        self.anchor = None
        self.live = None
        self.failed = set()
        self.retired = {}
        self.returned = {}
        self.fulfilled = {}
        self.values = ValueReview()
        self.paid = set()
        self.pending = {}
        self.opportunities = {}
        self.attempts = Counter()
        self.stats = defaultdict(lambda: dict(closed=0, used=0, avoided=0, events=[]))

    def align(self, samples, decision, before):
        """Mirror the contiguous admissible suffix before the new result is paid."""
        domain = decision.get("operational_domain") or {}
        if "events" in domain and not domain.get("stamp", {}).get("locked"):
            available = set(domain["events"])
            removed = next((j+1 for j in reversed(range(len(samples)))
                            if samples[j].event not in available), 0)
            if removed:
                samples = samples[removed:]
        anchor = samples[0].before if samples else before
        if self.anchor is not None and self.anchor != anchor:
            self.reset()
        self.anchor = anchor
        return samples

    def account(self, issue, checks, event):
        paid = {c["id"]: c for c in checks}
        for row in issue["predictions"]:
            command = row["command"]
            if command != issue["selected"]:
                continue
            for e in row["effects"]:
                if e["phase"]:
                    continue
                reading = paid.get(e["id"])
                if not reading:
                    continue
                key = reading["key"]
                last = self.opportunities.pop(key, None)
                if not e["rivals"]:
                    continue
                require(reading["id"] == e["id"] and len(reading["observed"]) == len(e["members"]),
                        "incomplete forecast reuse")
                actual = sum(v != e["value"] for v in reading["observed"])
                rivals = sorted(e["rivals"])
                reuse = None
                if last is not None:
                    require(event != last["event"], "duplicate forecast reuse")
                    prior = sum(v != last["value"] for v in reading["observed"])
                    reuse = dict(opened=last["event"], event=event, previous=last["id"],
                                 same=last["rivals"] == rivals, first=last["actual"],
                                 actual=actual, prior=prior, avoided=prior-actual)
                self.opportunities[key] = dict(command=command, members=e["members"], id=e["id"],
                                               guards=e["guards"], prior=e["prior"], value=e["value"],
                                               rivals=rivals, actual=actual, event=event, reuse=reuse)

    def rested(self, decision, frame, samples, projections, prefix, reads):
        issue = decision["generated_route"]
        expected = []
        if self.opportunities and decision["task_arbitration"].get("remaining_actions", 2) > 1:
            admitted = {action(r["action"]) for r in decision["candidates"]}
            records = {s.event: s for s in samples if s.event in reads}
            width = frame.shape[1]
            ready = defaultdict(list)
            for key, old in self.opportunities.items():
                cmd, u = tuple(old["command"]), old["reuse"]
                if (not u or u["first"] or u["prior"] or u["actual"] or not u["same"]
                        or key in self.pending or cmd not in admitted
                        or any(frame[y, x] != v for x, y, v in old["guards"])
                        or any(frame[y, x] != old["prior"] for x, y in old["members"])):
                    continue
                ready[cmd].append((key, old))
            for cmd, items in ready.items():
                table = projections.get(cmd)
                if table is None:
                    focus = {x+1+width*y for _, item in items for x, y in item["members"]}
                    table = frozen_effects(samples, frame, list(cmd), prefix=prefix, focus=focus)
                for key, old in items:
                    e = table.get(old["id"])
                    if not e or use_key(list(cmd), e) != key:
                        continue
                    proof = opportunity(list(cmd), e, old, records, width)
                    if proof and digest([proof["scope"], e["sources"], None]) not in self.failed:
                        expected.append(proof)
        reported = [r for r in issue["rested"] if "redirect" in r]
        require(len(reported) <= 1, "charged multiple experiments to one decision")
        if reported:
            record, = reported
            source = next((r for r in expected if r["key"] == record.get("key")), None)
            selected = issue["offer"]
            require(source is not None and selected and selected["kind"] == "experiment"
                    and selected["scope"] not in {r["scope"] for r in expected}
                    and selected["effect"]["phase"] == 0
                    and len(selected["effect"]["members"]) == len(self.opportunities[source["key"]]["members"])
                    and self.attempts[source["scope"]] == self.attempts[selected["scope"]]
                    and self.stats[source["key"]]["avoided"] >= 0
                    and self.stats[selected["trial"]["key"]]["avoided"] >= 0,
                    "transferred an experiment outside its eligible class")
            source.update(redirect=selected["scope"], attempts=self.attempts[source["scope"]])
        require(issue["rested"] == sorted(expected, key=lambda p: p["key"])
                and issue["experiments"] >= len(expected)+len(reported),
                "changed first reuse or unjustified experimental transfer")

    def experiment(self, offer):
        trial, effect = offer["trial"], offer["effect"]
        key = use_key(offer["command"], effect)
        require(key not in self.pending, "double-billed experiment")
        counts = [len(v["sources"]) for v in effect["evidence"]]
        n = sum(counts)
        calibrated = n == len(effect["sources"])
        gain = (n-max(counts))*len(effect["members"])/n if calibrated else None
        risk = dict(groups=len(counts), changes=True, before=gain, after=0 if calibrated else None, gain=gain)
        history = self.stats[key]
        chance = history["used"]/history["closed"] if history["closed"] else None
        demand = dict(key=key, command=offer["command"], id=effect["id"],
                      answers=[v["value"] for v in effect["evidence"]], weights=counts if calibrated else None,
                      risk=risk, chance=chance, expected=chance*gain if calibrated and chance is not None else None,
                      realised=history["avoided"]/history["used"] if history["used"] else None,
                      closed=history["closed"], used=history["used"], events=history["events"])
        require(len(counts) >= 2 and trial == demand, "unearned expected information or reuse")

    def validate(self, event, decision, check, frame, menu, samples, *, level=None):
        issue = decision["generated_route"]
        arb = decision["task_arbitration"]
        before, selected = event["before_ref"], list(action(event["action"]))
        if self.version is None:
            self.version = issue["version"]
        require(issue["version"] == self.version and self.version in (1, 2, 3, 4, 5)
                and ("answered" in issue) == (self.version >= 2)
                and ("rested" in issue) == (self.version >= 3)
                and ("reconsidered" in issue) == (self.version == 4)
                and ("valuation" in issue) == (self.version == 5)
                and (self.version == 5) == (decision.get("step_review_version", 0) == 1),
                "changed generated route journal")
        require(issue["before"] == before and issue["selected"] == selected
                and selected[0] in range(1, 7) and legal(selected, frame, menu)
                and list(action(arb["choice"]["action"])) == selected, "wrong route prefix or command")
        replay = [x for x in (arb.get("source_replay") or {}).get("contrasts", ()) if x["source"] == "generated_route"]
        candidates = [p for p in arb.get("candidates", ()) if "generated_probe" in p]
        offer, question = issue["offer"], issue["question"]
        companion(issue, arb)
        require(len(candidates) == len(replay) == int(offer is not None)
                and issue["served"] == (question is not None and question in arb["served"]),
                "missing supplier-removal or receipt")
        without = list(action(replay[0]["replay"]["choice"]["action"])) if replay else None
        changed = bool(replay and without != selected)
        require(issue["without"] == without and issue["changed"] is changed
                and (not replay or replay[0]["changed_command"] is changed), "wrong removed command")
        needed = {tuple(c) for c in (selected, without, offer and offer["command"]) if c and c[0] != 7}
        claimed = issue["predictions"]
        require({tuple(r["command"]) for r in claimed} == needed and len(needed) == len(claimed),
                "missing precommitted arm")
        projections = {}
        prefix = Prefix(samples, frame, selected)
        for row in claimed:
            c = row["command"]
            require(row["before"] == before and legal(c, frame, menu) and c[0] in range(1, 7),
                    "unavailable complete command")
            expected = frozen_effects(samples, frame, c, prefix=prefix)
            actual = {r["id"]: r for r in row["effects"]}
            require(actual == expected and len(actual) == len(row["effects"]), "changed member prediction or evidence")
            projections[tuple(c)] = expected
        reads = set(decision["generated_reads"]["reads"])
        if self.live is None:
            require(issue.get("rebind") == {"status": "absent"}, "unopened successor binding")
        else:
            caller = self.live["plan"]["caller"]
            admitted = legal(caller, frame, menu) and any(action(r["action"]) == tuple(caller)
                                                          for r in decision["candidates"])

            def projection():
                if tuple(caller) in projections:
                    return projections[tuple(caller)]
                # A rejected continuation need not appear among the selected
                # action, its removal contrast or the next proposed action.
                focus = {x+1+y*frame.shape[1] for x, y in self.live["effect"]["members"]}
                return frozen_effects(samples, frame, caller, prefix=prefix, focus=focus)

            proof = binding_proof(self.live, before, reads, admitted, frame, projection)
            require(issue.get("rebind") == proof, "different successor binding or omitted failed generator")
        if self.version >= 3:
            self.rested(decision, frame, samples, projections, prefix, reads)
        if self.version >= 2:
            self.resolutions(issue, decision, frame, samples, projections, prefix, reads)
        if self.version == 4:
            verify_priority(self, decision, frame, menu, samples, projections, prefix, reads)
        if self.version == 5:
            require(type(level) is int and type(decision["step_review_version"]) is int,
                    "missing review version or public level for valued route")
            self.values.verify(self, decision, frame, menu, level, samples, projections, prefix, reads)
        if offer:
            p, = candidates
            probe = probe_for(before, offer)
            require(p["generated_probe"] == probe and question == probe["question"] == p["question"]
                    and p["ready"] is True and p["control"] is False and p["reason"] == "test_generated_route"
                    and p["source"] == "effect_discrimination" and p["subject"] == [probe["scope"]]
                    and list(action(p["action"])) == offer["command"]
                    and offer["proof"] not in self.failed
                    and offer["fresh"] == (offer["kind"] == "continue" or offer["scope"] not in self.paid),
                    "repeated, altered or controlling experiment")
            if issue["served"]:
                require(offer["command"] == selected, "served an unissued command")
            kind, command, e = offer["kind"], offer["command"], offer["effect"]
            source = projections[tuple(command)]
            if kind == "prepare":
                require(issue["plans"] > 0 and issue["joins"]["reachable"] == issue["plans"],
                        "missing preparatory paths")
                require(("protected" in offer["plan"]) == (self.experiments is not None),
                        "missing or unsolicited handoff coverage")
                verify_subgoal(offer["plan"], e, command, frame, samples, source)
                if issue["served"]:
                    ranked = {action(row["action"]) for row in decision["candidates"]}
                    admitted = {c for c in ranked if 1 <= c[0] <= 6 and legal(c, frame, menu)}
                    inverse_image(offer["plan"], e, frame, samples, admitted, projections, prefix)
            else:
                require(source.get(e["id"]) == e, "caller never forecast this outcome")
                if kind == "continue":
                    require(self.live and self.live["event"] == offer["opened"] == before
                            and issue["rebind"]["status"] == "natural" and issue["rebind"]["failures"] == []
                            and issue["rebind"]["missing"] == [] and offer["plan"] == self.live["plan"]
                            and offer["plan"]["caller"] == command and self.live["target"] == e["id"],
                            "expired, incomplete or unbound continuation")
                    reads.update(self.live["sources"])
                else:
                    require(kind == "experiment" and issue["experiments"] > 0, "unknown caller")
                    self.experiment(offer)
                    reads.update(offer["trial"]["events"])
        else:
            require(not question and not any(p["reason"] == "test_generated_route" for p in arb.get("candidates", ())),
                    "anonymous generated service")
        require(issue["reads"] == sorted(reads) and issue["scope"] == digest(issue["reads"])
                and reads <= set(check["read_events"]), "late read or changed scope")
        return projections

    @staticmethod
    def confirmed(issue, checks):
        paid = {r["id"] for r in checks if r["matched"] is True}
        return {tuple(map(tuple, e["members"])): e for row in issue["predictions"]
                if row["command"] == issue["selected"] for e in row["effects"]
                if e["id"] in paid and e["phase"] == 0 and e["prior"] != e["value"]
                and not e["guards"] and not e["rivals"]}

    def finish(self, live, issue, checks, event):
        for members, second in self.confirmed(issue, checks).items():
            first = live["leg"].get(members)
            if not first or (first["value"], first["prior"]) != (second["prior"], second["value"]):
                continue
            key = (tuple(live["command"]), tuple(issue["selected"]), second["id"])
            self.returned[key] = dict(opened=live["event"], event=event, predecessor=first["id"])

    def resolutions(self, issue, decision, frame, samples, projections, prefix, reads):
        """Rebuild all already-answered inverse pairs from their separate raw receipts."""
        expected = {}
        if issue["plans"] and self.returned:
            admitted = {action(r["action"]) for r in decision["candidates"]}
            tables = projections.copy()
            for (command, caller, program), old in self.returned.items():
                if command not in admitted or caller not in admitted or not {old["event"], old["opened"]} <= reads:
                    continue
                if command not in tables:
                    tables[command] = frozen_effects(samples, frame, list(command), prefix=prefix)
                first = tables[command].get(old["predecessor"])
                if not first or first["guards"] or first["rivals"] or old["opened"] not in first["sources"]:
                    continue
                sites = [x+1 + y*frame.shape[1] for x, y in first["members"]]
                prior, value = first["value"], first["prior"]
                require(digest([sites, 0, prior, value]) == program, "incorrect inverse program")
                # Any other answer at the same member input needs an external
                # guard or an unresolved reading. Either opens a new question.
                rows = [r for r in samples if tuple(r.command) == caller
                        and all(r.prior[k-1] == prior for k in sites)]
                if not any(r.event == old["event"] for r in rows) or any(
                        r.edits.get(k) != 256*prior+value for r in rows for k in sites):
                    continue
                guards = [[x, y, prior] for x, y in first["members"]]
                scope = digest(["prepare", list(command), first["members"], guards, 0, prior, value, list(caller)])
                expected[scope] = dict(old, scope=scope, program=program, command=list(command), caller=list(caller))
        reported = {r["scope"]: r for r in issue["answered"]}
        require(expected == reported and len(reported) == len(issue["answered"])
                and (issue["offer"] or {}).get("scope") not in expected,
                "reused a settled inverse or suppressed a new question")

    def close(self, issue, event_id, readings, boundary, menu):
        closed, reused = [], []
        current = {e["key"]: e for e in readings}
        for key, old in sorted(self.pending.items()):
            new = current.get(key)
            used = new is not None and new["matched"] is not None
            if not used and not boundary and old["command"][0] in menu:
                continue
            stat = self.stats[key]
            if used:
                a = sum(x != old["value"] for x in new["observed"])
                b = sum(x != new["value"] for x in new["observed"])
                reused.append(dict(key=key, opened=old["event"], event=event_id, old=old["value"],
                                   current=new["value"], prior=a, actual=b, avoided=a-b))
                stat["used"] += 1
                stat["avoided"] += a-b
            stat["closed"] += 1
            stat["events"] = list(dict.fromkeys([*stat["events"], old["event"], event_id]))
            del self.pending[key]
            closed.append(key)
        if not boundary and issue["served"] and issue["offer"]["kind"] == "experiment":
            key = issue["offer"]["trial"]["key"]
            new = current[key]
            if new["matched"] is not None:
                self.pending[key] = dict(event=event_id, command=issue["selected"], value=new["value"],
                                         program=new["id"])
        return closed, reused

    def evidence(self, offer, previous, event, readings, closed, reused):
        """Keep one attributed use per receipt. Missing uses earn no credit."""
        proposal = None
        if offer:
            old = self.retired.get(offer["scope"])
            revisions = [old["event"]] if old and old["proof"] != offer["proof"] else []
            sources = set(offer["effect"]["sources"])
            if offer["plan"]:
                sources.update(offer["plan"]["sources"])
            if offer["opened"]:
                sources.add(offer["opened"])
            if offer.get("trial"):
                sources.update(offer["trial"]["events"])
            proposal = dict(program=offer["effect"]["id"], proof=offer["proof"], sources=sorted(sources),
                            opened=offer["opened"], revisions=revisions)
        end = used = None
        if closed:
            k = closed[0]
            end = dict(key=k, opened=previous[k]["event"], event=event, program=previous[k]["program"],
                       current_program=None, old=None, current=None, prior=None, actual=None, avoided=None)
            if reused:
                first = reused[0]
                k = first["key"]
                current = next(r for r in readings if r["key"] == k)
                used = dict(first, program=previous[k]["program"], current_program=current["id"])
                if k == end["key"]:
                    end = used
        return dict(proposal=proposal, closed=end, reused=used)

    def verify(self, event, decision, check, prior, data, boundary, samples, step, prefix):
        issue = decision.get("generated_route")
        if issue is None:
            require("generated_route" not in check and "generated_reads" not in decision,
                    "missing or retrospective generated route")
            if self.experiments is not None:
                self.experiments.observe(event, decision, prior, data)
            if event["action"]["id"] == 7 or self.experiments is not None and "isolated_probe" in decision:
                self.reset()
            return None
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        samples = self.align(samples, decision, event["before_ref"])
        projections = self.validate(event, decision, check, frame, prior["available_actions"], samples,
                                    level=prior["levels_completed"])
        experiment = None
        if self.experiments is not None:
            experiment = self.experiments.verify(event, decision, check, prior, data, boundary, samples, projections)
        selected = issue["selected"]
        plan = paired_request(event, issue, frame, projections, step, prefix)
        if plan:
            self.scheduled.append(plan)
        # No outcome has entered the plan above this line.
        event_id = event["event_id"]
        paid = issue["offer"] if issue["served"] else None
        cut = boundary != "continuous"
        live = self.live
        opened = live and live["event"]
        status = ("boundary" if cut else "expired") if opened else None
        self.live = None
        frames = [np.asarray(f, dtype=np.uint8) for f in data["frame"]]
        checks = [] if cut else paid_readings(issue, frames)
        damage = []
        error = outside = outcome = None
        progress = data["levels_completed"]-prior["levels_completed"]
        if not cut:
            whole = render(frame, projections[tuple(selected)].values())
            error = int(np.count_nonzero(whole != frames[-1]))
        if paid:
            self.paid.add(paid["scope"])
            self.attempts[paid["scope"]] += 1
            target = paid["effect"]["members"]
            if paid["kind"] == "prepare":
                p = paid["plan"]
                target = [v[:2] for v in p["wanted"]]
                status = "boundary"
                if not cut:
                    damage = [[i, x, y, a, int(f[y, x])] for i, f in enumerate(frames, 1)
                              for x, y, a in p["holds"] if f[y, x] != a]
                    met = all(frames[-1][y, x] == a for x, y, a in p["wanted"])
                    status = "violated" if damage else "ready" if met else "refuted"
                    if status == "ready":
                        self.live = dict(event=event_id, effect=paid["effect"], sources=sorted({event_id, *p["sources"]}),
                                         plan=p, target=paid["effect"]["id"], command=selected,
                                         leg=self.confirmed(issue, checks))
                        if self.version == 4:
                            e = paid["effect"]

                            def hits(field):
                                return sum(int(field[y, x]) == e["value"] for x, y in e["members"])

                            self.live.update(before=issue["before"], prior=hits(frame), ready=hits(frames[-1]))
            if paid["kind"] == "continue":
                met = any(r["id"] == paid["effect"]["id"] and r["matched"] is True for r in checks)
                if not cut:
                    damage = [[i, x, y, a, int(f[y, x])] for i, f in enumerate(frames, 1)
                              for x, y, a in paid["plan"].get("protected", ()) if f[y, x] != a]
                status = "boundary" if cut else "violated" if damage else "executed" if met else "refuted"
                if status == "executed":
                    self.finish(live, issue, checks, event_id)
                    if self.version == 4:
                        observed = next(c["observed"] for c in checks if c["id"] == paid["effect"]["id"])
                        outcome = assess_handoff(live, selected, event_id, observed, progress)
                        self.fulfilled[fulfilled_scope(live["effect"], live["plan"])] = outcome
            if not cut:
                changes = frames[-1] != frame
                for x, y in target:
                    changes[y, x] = False
                outside = int(changes.sum())
        withdrawn = paid["proof"] if paid and status in ("violated", "refuted") else None
        if withdrawn:
            self.failed.add(withdrawn)
        if not cut and self.version >= 3:
            self.account(issue, checks, event_id)
        previous = self.pending.copy()
        closed, reused = self.close(issue, event_id, checks, cut, data["available_actions"])
        evidence = self.evidence(issue["offer"], previous, event_id, checks, closed, reused)
        evidence["answered"] = next(iter(issue.get("answered", ())), None)
        if withdrawn:
            self.retired[paid["scope"]] = dict(event=event_id, proof=withdrawn)
        elif paid and not cut:
            self.retired.pop(paid["scope"], None)
        handoff = dict(status=status, opened=opened)
        if self.version == 4:
            handoff.update(outcome=outcome)
        answer = dict(event=event_id, before=issue["before"], selected=selected, served=issue["served"],
                      question=issue["question"], checks=checks, handoff=handoff,
                      damage=damage, outside=outside, error=error, progress=progress, boundary=boundary,
                      withdrawn=withdrawn, reused=reused, closed=closed, pending=len(self.pending))
        if self.version == 5:
            answer["valuation"] = self.values.settle(issue, answer, frame, frames, live)
        if cut:
            self.reset()
        require(digest(answer) == digest(check["generated_route"]), "fabricated generated verification")
        row = dict(event=event_id, before=issue["before"], selected=selected, without=issue["without"],
                   changed=issue["changed"], served=issue["served"], kind=(issue["offer"] or {}).get("kind"),
                   experiments=issue["experiments"], plans=issue["plans"], handoff=status, opened=opened,
                   checks=len(checks), matched=sum(c["matched"] is True for c in checks),
                   unread=sum(c["matched"] is None for c in checks), damage=len(damage),
                   outside=outside, error=error, progress=progress, reused=len(reused),
                   avoided=sum(c["avoided"] for c in reused), closed=len(closed), pending=len(self.pending),
                   pair=plan and plan["id"], mode=plan and plan["mode"],
                   offered=issue["offer"] and issue["offer"]["command"], boundary=boundary,
                   pending_by_action=Counter(r["command"][0] for r in self.pending.values()),
                   closed_by_action=Counter(previous[k]["command"][0] for k in closed),
                   answered_by_action=Counter(r["command"][0] for r in issue.get("answered", ())),
                   withdrawn=withdrawn, menu=prior["available_actions"], evidence=evidence,
                   answered=len(issue.get("answered", ())), version=issue["version"],
                   companion=issue.get("companion", False))
        if self.version >= 3:
            row["rested"] = len(issue["rested"])
            row["redirected"] = sum("redirect" in r for r in issue["rested"])
            evidence["rested"] = next(iter(issue["rested"]), None)
        if self.version == 4:
            proof = issue["reconsidered"]
            moved = bool(proof and proof["redirect"])
            evidence.update(outcome=outcome, reconsidered=proof)
            row.update(reconsidered=int(bool(proof)), transferred=int(moved),
                       reconsidered_by_action={proof["command"][0]: 1} if proof else {},
                       transferred_by_action={issue["offer"]["command"][0]: 1} if moved else {},
                       handoff_net=outcome and outcome["net"])
        if self.version == 5:
            row["valuation"] = answer["valuation"]
            row["priced_redirect"] = issue["valuation"]["alternative"] is not None
        if experiment is not None:
            row["search_experiment"] = experiment
        self.issued.append(row)
        return row


def paired_request(event, issue, frame, projections, step, prefix):
    """Freeze both arms on the same opportunity, including an unchanged choice.

    For a declined proposal the learner's command belongs to the alternative
    arm only. Matching commands can check reproducibility but never direction.
    """
    offer, selected, without = issue["offer"], issue["selected"], issue["without"]
    if not offer or not without or without[0] == 7:
        return None
    offered = offer["command"]
    require((selected != without) is issue["changed"] and (not issue["served"] or selected == offered),
            "changed offer was not paid")
    if selected != offered:
        other = offered
        arm = "alternative"
        mode = "indirect" if issue["changed"] else "retained"
    else:
        other = without
        arm = "selected"
        mode = ("changed" if issue["served"] else "indirect") if issue["changed"] else "replicated"
    a, b = projections[tuple(selected)], projections[tuple(other)]
    focal = offer["effect"]
    # Output probes with a nonfinal time window cannot stand for endpoint control.
    if focal["phase"]:
        return None
    if offer["kind"] == "prepare":
        targets = offer["plan"]["wanted"]
        guards = offer["plan"]["holds"]
    else:
        targets = [[x, y, focal["value"]] for x, y in focal["members"]]
        guards = focal["guards"]
    target = {(x, y) for x, y, v in targets}
    protected = [list(q) for q in sorted({tuple(q) for q in guards if tuple(q[:2]) not in target})]
    left = render(frame, a.values())
    right = render(frame, b.values())
    goals = [[x, y, int(frame[y, x]), expected if selected == offered else int(left[y, x]),
              expected if other == offered else int(right[y, x])] for x, y, expected in targets]
    proposed = left if arm == "selected" else right
    require(goals and len(goals) == len(target), "lost joint target members")

    def compressed(f):
        return [[int(x), int(y), int(f[y, x])] for y, x in zip(*np.where(f != frame), strict=True)]

    task = dict(step=step, prefix=prefix, before=issue["before"], selected=selected, alternative=other,
                mode=mode, served=issue["served"], generated_arm=arm, without=without,
                goals=goals, holds=protected, kind=offer["kind"], family=offer["scope"], proof=offer["proof"],
                command=event["command_ref"], decision_sha256=event["dispatch"]["decision_sha256"],
                predicted=dict(selected=compressed(left), alternative=compressed(right)),
                separates=any(a != b for x, y, old, a, b in goals),
                proposal_matches=all(expected == proposed[y, x] for x, y, expected in targets))
    if issue.get("companion"):
        require(mode == "replicated" and offer["kind"] == "experiment" and issue["served"],
                "passive reading claimed a different action")
        task["companion"] = True
    return dict(task, id=digest(task))


def value_counts(row, owner):
    """Attribute a later use to its paid opening, not the later reader's action."""
    if row["priced_redirect"]:
        owner(row["offered"][0]).update(value_redirect=1)
    for unknown in row["valuation"]["unpriced"]:
        owner(unknown["command"][0]).update(value_unpriced=1)
    for settled in row["valuation"]["completed"]:
        counts = owner(settled["command"][0])
        counts.update(value_completed=1)
        key = "value_"+settled["kind"]+"_"
        counts.update({key+k: int(settled[k]) for k in
                       ("members", "hits", "complete", "net", "actions", "displaced", "delay",
                        "outside", "touched", "windows", "violations", "progress")})


def summary(rows):
    rows = list(rows)
    observations = [r["generated_route"] for r in rows if r.get("generated_route")]
    counts = Counter(reviewed=len(observations))
    for r in observations:
        counts.update(issued=int(r["served"]), changed=int(r["changed"]), paired=int(bool(r["pair"])),
                      answered=r.get("answered", 0), companions=int(r.get("companion", False)),
                      checks=r["checks"], matched=r["matched"], unread=r["unread"], damage=r["damage"],
                      closed=r["closed"], reused=r["reused"], avoided=r["avoided"], progress=r["progress"],
                      withdrawn=int(bool(r["withdrawn"])), exact=int(r["error"] == 0),
                      outside=r["outside"] or 0, scoped=int(r["outside"] is not None))
        if "rested" in r:
            counts.update(rested=r["rested"], redirected=r["redirected"])
        if "reconsidered" in r:
            counts.update(reconsidered=r["reconsidered"], transferred=r["transferred"],
                          handoff_restored=int(r["handoff_net"] == 0), handoff_net=r["handoff_net"] or 0)
        if "valuation" in r:
            value_counts(r, lambda code: counts)
        if r["mode"]:
            counts["paired_"+r["mode"]] += 1
        if r["kind"]:
            counts.update({"offered_"+r["kind"]: 1, "paid_"+r["kind"]: int(r["served"]),
                           "changed_"+r["kind"]: int(r["changed"])})
        if r["handoff"]:
            counts["handoff_"+r["handoff"]] += 1
    if observations:
        counts["pending_at_end"] = (rows[-1].get("generated_route") or {}).get("pending", 0)
    return counts


def by_action(rows):
    """Attribute a declined proposal to its own command, never to the winner."""
    results = {}
    for code in range(1, 8):
        selected = [row for row in rows if row.get("generated_route")
                    and row["generated_route"]["selected"][0] == code]
        scores = summary(selected)
        for key in list(scores):
            if key.startswith(("offered_", "value_")) or key in ("closed", "answered", "reconsidered", "transferred"):
                del scores[key]
        scores.update(menus=0, offers=0, issued=0, attempts=len(selected),
                      no_answer=0, incomparable=0, declined=0, excluded=0)
        results[code] = scores
    for row in rows:
        audit = row.get("generated_route")
        if not audit:
            continue
        if "valuation" in audit:
            value_counts(audit, results.__getitem__)
        for code in audit["menu"]:
            results[code].update(menus=1, excluded=int(code == 7))
        # A missing command can close a previous experiment. A confirmed
        # inverse can release an unrelated command. Attribute both to the
        # original question even if a different command won this round.
        # Attribute a handoff review to the displaced producer and the
        # opportunity to its new producer, separately from issued actions.
        for key in ("answered", "closed", "reconsidered", "transferred"):
            if key not in audit:
                continue
            owners = audit.get(key+"_by_action", {audit["selected"][0]: audit.get(key, 0)})
            require(sum(owners.values()) == audit.get(key, 0), "lost source of a closed question")
            for code, n in owners.items():
                results[int(code)][key] += n
        if audit["offered"]:
            results[audit["offered"][0]].update(offers=1, declined=int(not audit["served"]),
                                                **{"offered_"+audit["kind"]: 1})
        boundary = audit["boundary"] != "continuous"
        results[audit["selected"][0]].update(incomparable=int(boundary),
            no_answer=int(not boundary and audit["checks"] == audit["unread"]))
    last = (rows[-1].get("generated_route") or {}) if rows else {}
    for code, counts in results.items():
        waiting = last.get("pending_by_action", {})
        counts["pending_at_end"] = waiting.get(code, waiting.get(str(code), 0))
    return results


def totals(parts):
    """Counter addition silently clips losses below zero."""
    result = Counter()
    for part in parts:
        result.update(part)
    return result
