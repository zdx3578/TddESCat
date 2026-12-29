"""Follow scoped reductions, withdrawals, source selection and grounded uses on one paid prefix.

No request counter enters this module. An eligible root, a registered permission and
a measured later use are different observations, even when they share a command.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import json

from scripts.v14_public_prefix import continuous_history, expand_public_decision, public_blob, read_public_file
from scripts.v21_control_components import checked_control_components, checked_followup
from scripts.v21_effect_invention import PORTS, digest as phase_digest
from scripts.v21_effect_release import unresolved
from scripts.v21_goal_settlements import service_scope
from scripts.v21_scoped_claims import ScopedAudit, adjudicate, checked_dispatch_uses, receipt_root, withdrawal_effect
from scripts.v22_health import History, identity, rate, require
from scripts.v22_origin_routes import OriginRouteReview
from scripts.v22_proof_replay import (
    Dependencies, active_consumers, before_dispatch, independent_sources, revision_sources, settled,
)


from scripts.v22_effect_metrics import PROOFS as TASK_RATES


def rates(task, counts):
    answer = {}
    for label, (hit, trial) in TASK_RATES[task].items():
        a, b = counts.get(hit, 0), counts.get(trial, 0)
        require(type(a) is int and type(b) is int and 0 <= a <= b, "invalid proof rate " + label)
        answer[label] = rate(a, b)
    return answer


def reduce_claims(previous, fresh, removed):
    """Recompute the entire affected scope. Never let a subsequent positive erase a counterexample."""
    by_id = {}
    for fact in (*previous, *fresh):
        require(by_id.setdefault(fact["id"], fact) == fact, "contradictory scoped fact")
    require(len({(f["scope"], f["purpose"], f["reader"]) for f in by_id.values()}) <= 1,
            "crossed scoped audience")
    dead = {k for k, f in by_id.items() if {k, f["proof"], f["group"], f["event"]} & removed}
    live = [f for k, f in by_id.items() if k not in dead and f.get("resolves") not in dead | removed]
    answer = adjudicate(live)
    return dict(answer, sources=sorted(r["id"] for r in live))


def binding(image, part, command, extent, grant, invalid):
    """Freeze role identities, image type and phase, not just a program's display name."""
    program, contract = image["program"], image["binding"]
    definition = image["definition"]
    require(definition == part["definition"] and contract["purpose"] == "public_phase"
            and contract["extent"] == extent and contract["command"] == command,
            f"foreign grounding scope {definition}")
    require(all(program[k] == part[k] for k in ("phase", "old", "value")), f"changed phase {definition}")
    roles = program["readers"]
    require(all(r.get("kind") for r in roles) and (len(roles) == 1 if image["ports"] is None else
            roles == [PORTS[i - 1]["p"] for i in image["ports"]]), f"missing required role {definition}")
    require(definition not in invalid and set(image["path"]["sources"]).isdisjoint(invalid)
            and part["admission"] == (grant and grant["id"]) and part["admission"] not in invalid,
            f"withdrawn or missing grounding permission {definition}")
    return image["role"]


def phase_result(part, reply):
    """Compare the pre-action obligations directly at their promised public stage."""
    index = part["phase"]["index"]
    frames = reply["frame"]
    require(index is None or type(index) is int and index >= 0, "invalid phase position")
    if index is not None and index >= len(frames):
        return "refuted", [], "missing_phase"
    stage = frames[-1 if index is None else index]
    cells = part["cells"]
    if not cells:
        return "no_targets", [], "no_targets"
    require(len({(x, y) for x, y, _ in cells}) == len(cells)
            and all(0 <= y < len(stage) and 0 <= x < len(stage[y]) for x, y, _ in cells),
            "duplicate or invalid phase target")
    wrong = [[x, y] for x, y, _ in cells if stage[y][x] != part["value"]]
    if wrong:
        return "refuted", wrong, "wrong_value"
    if unresolved(part):
        return "unresolved", [], "unresolved_release"
    return "supported", [], None


def new_permission(image, step, groups, invalid):
    events = [pair["event"] for pair in image["sources"]]
    sources, reason, overlap = independent_sources(events, groups, excluded=[step["group"]], invalid=invalid)
    if reason == "eligible":
        if step["group"] is None or step["group"] in invalid:
            reason = "unconfirmed"
        elif step["before"] in image["path"]["sources"]:
            reason, overlap = "training_input", step["before"]
        elif len(sources) < 2:
            reason = "insufficient_groups"
    proof = dict(definition=image["definition"], event=step["event"], before=step["before"],
                 group=step["group"], source_groups=sources)
    grant = dict(proof, id=phase_digest(proof)) if reason == "eligible" else None
    return grant, dict(problem=image["path"]["question"], version=image["definition"],
                       reads=events, groups=sources, reason=reason, collision=overlap, expected=bool(grant))


def outcome(task, row):
    """Return counters and a comparable verdict for one evidence row. Missing results stay outside accuracy."""
    kind = row["kind"]
    c = Counter()
    if task == "04" and kind == "reduction":
        good = row["expected"] == row["actual"]
        supported = row["expected"] == "supported"
        c.update(reductions=1, correct_reductions=int(good), should_keep=int(supported),
                 false_retractions=int(supported and not good), should_close=int(not supported),
                 missed_retractions=int(not supported and row["actual"] == "supported"),
                 revisions=int(bool(row["revision"])), withdrawn_facts=len(row["withdrawn"]))
        return c, good
    if task == "04" and kind == "history":
        c.update(history_reads=1, stale_uses=int(row["stale"]))
        return c, not row["stale"]
    if task == "42" and kind == "withdrawal":
        good = row["expected"] is row["actual"]
        if row["root"]:
            c.update(withdrawals=1, confirmed_withdrawals=int(good))
        else:
            c.update(should_close=int(not row["expected"]), should_keep=int(row["expected"]),
                     missed_retractions=int(not good and row["actual"]),
                     false_retractions=int(not good and row["expected"]),
                     preserved_alternatives=int(bool(good and row["alternative"])))
        return c, good
    if task == "42" and kind == "cache":
        c.update(subsequent_reads=row["reads"], stale_cache=len(row["stale"]))
        return c, not row["stale"]
    if task == "60" and kind in ("phase_admission", "generator_root"):
        c[kind] += 1
        if row["reason"] == "not_selected" and not row["actual"]:
            c["legal_alternatives"] += 1
            return c, None
        eligible, admitted = row["expected"], row["actual"]
        prefix = "phase_" if kind == "phase_admission" else ""
        c[prefix + "eligible"] += int(eligible)
        c[prefix + "ineligible"] += int(not eligible)
        c[prefix + "false_admissions"] += int(admitted and not eligible)
        c[prefix + "missed_admissions"] += int(eligible and not admitted)
        return c, eligible is admitted
    if task == "60" and kind == "later_use":
        c.update(later_groups=1, new_groups=int(row["new"]))
        return c, None
    if task == "60" and kind == "generator_reader":
        c.update(generator_readers=1, independent_readers=int(row["reason"] == "eligible"))
        return c, None
    if task == "60" and kind == "publication":
        c["publication_" + row["status"]] += 1
        return c, None
    if task == "61" and kind == "unpaid":
        reasons = row["reasons"]
        require(set(reasons) <= {"not_selected", "missing_role", "no_targets"}
                and all(type(n) is int and n > 0 for n in reasons.values()), "invalid unapplied query")
        c.update(reasons)
        c.update(applicable=sum(reasons.values()), bound=reasons.get("not_selected", 0))
        return c, None
    if task == "61" and kind == "grounding":
        c.update(applicable=1, bound=int(row["bound"]), selected=int(row["selected"]),
                 valid=int(row["valid"]), issued=int(bool(row["use"])))
        require(row["bound"] and row["selected"] and row["valid"] and row["use"],
                "grounding without a signed reader")
        if row["reason"]:
            c[row["reason"]] += 1
        if row["verdict"] in ("refuted", "supported"):
            c.update(comparable=1, realized=int(row["verdict"] == "supported"))
            return c, row["verdict"] == "supported"
        return c, None
    if task == "61" and kind == "revision":
        c.update(revisions=1, approved=int(bool(row["approval"])), awaiting_reuse=int(not row["reuses"]))
        return c, None
    if task == "61" and kind == "reuse":
        c.update(independent_reuses=1, repaired=int(row["verdict"] == "supported"))
        return c, None
    raise ValueError(f"unknown proof observation {task}/{kind}")


def summarize(task, rows, steps, width):
    """Group aliases before advancing a history. A success in another scope cannot close a pending issue."""
    counts, seen, histories, groups = Counter(), set(), {}, defaultdict(list)
    first = None
    require(type(width) is int and width > 0, "invalid proof window")
    for row in rows:
        require(type(row["step"]) is int and 1 <= row["step"] <= len(steps), "invalid proof event step")
        step = steps[row["step"] - 1]
        require(row["step"] == step["step"] and row["event"] == step["event"], "changed proof payment")
        key = (row["step"], row["kind"], row["problem"], row.get("version"), row.get("source"),
               row.get("failure"), row.get("use"), row.get("cohort"), row.get("status"))
        require(key not in seen, "duplicate proof observation")
        seen.add(key)
        samples, ok = outcome(task, row)
        counts.update(samples)
        if ok is not None:
            series = identity([step["attempt"], step["segment"], step["action"][0], row["kind"],
                               row["problem"], row.get("version")])
            groups[series, row["step"]].append(ok)
            if not ok and (first is None or row["step"] < first["step"]):
                first = row
    for (key, position), results in sorted(groups.items(), key=lambda x: x[0][1]):
        histories.setdefault(key, History(width)).update(position, all(results))
        counts.update(compared_groups=1, correct_groups=int(all(results)))
    history = {key: h.read() for key, h in histories.items() if h.start or h.trials >= width}
    pending, problem = {}, {}
    if task == "61":
        from scripts.v22_repair_review import repair_review
        additional, pending, cases = repair_review(rows, steps)
        counts.update(additional)
        problem = dict(problems=cases)
    scores = rates(task, counts)
    last = steps[-1]["step"] if steps else None
    return dict(**problem, counts=dict(counts), rates=scores, first_error=first, history=history, evidence=identity(rows),
                last_checked=last, pending={key: dict(since=n, age=last-n) for key, n in pending.items()},
                status="checked" if any(r["trials"] for r in scores.values()) else "no_opportunity")


class ProofEffects:
    """One reader per public run. The outer review can inject already verified source and phase passes."""
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.sources = self.phase_report = None
        self.own_sources = False
        self.scoped = ScopedAudit()
        self.registry, self.previous = {}, {}
        self.images, self.grants, self.denied, self.edges = {}, {}, set(), {}
        self.steps, self.rows = [], {k: [] for k in TASK_RATES}
        self.records, self.offers, self.approvals = {}, {}, {}
        self.used_groups = set()
        self.offered_revisions = defaultdict(list)
        self.lengths = defaultdict(set)
        self.seen = set()
        self.enabled = self.session.get("scoped_use_version") in (5, 6) and not self.session["frozen"]
        self.publication = None
        self.result = None

        @lru_cache(maxsize=8)
        def receipt(ref):
            require(ref in self.seen, "unpaid or future proof reference")
            event = json.loads(read_public_file(public, "events/" + ref + ".json")[0])
            require(event["event_id"] == ref, "foreign proof receipt")
            return event, json.loads(public_blob(public, event["response_blob"]))
        self.receipt = receipt

    def append(self, task, kind, **fields):
        step = self.steps[-1]
        self.rows[task].append(dict(step=step["step"], event=step["event"], kind=kind, **fields))

    def reset(self, event):
        self.images.clear()
        self.lengths.clear()
        self.grants.clear()
        self.previous.clear()
        path = "attempts/" + event["command_ref"] + ".json"
        row = json.loads(read_public_file(self.public, path)[0]) if (self.public/path).exists() else {}
        self.scoped.reset(event, row.get("goal_interruption"), row.get("motion_interruption"))

    def scoped_facts(self, event, decision, check, prior, data):
        """Reconstruct the audience from the sealed declarations, then reduce authoritative paid facts."""
        d = expand_public_decision(self.public, decision)
        if self.publication is None and any(q.get("output_reads") and q.get("qualification_origin")
                                            for q in d.get("effect_declarations", ())):
            from scripts.v14_public_validation import construction_proofs_by_dispatch
            self.publication = construction_proofs_by_dispatch(self.public, receipt=self.receipt)
        dispatch = checked_dispatch_uses(self.session, d, event, self.publication)
        checked_control_components(d, check, event, prior, data)
        followup = checked_followup(d, check, event, prior, data, d.get("public_goal_recheck"), self.previous)
        self.previous = {k: check[k] for k in ("control_components",) if k in check}
        controls, cuts = {}, set()
        for row in check.get("control_qualifications", ()):
            scope, reader = row["scope"], row["question"]
            controls[reader] = dict(receipt=row, verified=False)
            if row.get("admitted"):
                contract, = [q["control_use"] for q in d["question_contracts"] if q["question"] == reader]
                self.registry[scope] = dict(definition=contract["definition"], grant=row["admitted"], withdrawn=False)
            if row.get("withdrawal"):
                grant = row["withdrawal"]["grant"]
                require(row["grant"]["id"] == grant and row["status"] == "refuted", "unrelated grant withdrawal")
                cuts.update([scope, grant])
                self.registry[scope]["withdrawn"] = True
        paid = check["scoped_settlement"]
        _, forced = withdrawal_effect(self.session, event["sequence"], event["event_id"], dispatch["constructed"], paid)
        cuts.update(forced)
        if "withdraw" in paid:
            # A motion control is a consumer of alternative supports, not a third forced root.
            cuts.difference_update(forced)
            cuts.update([paid["withdraw"]] if isinstance(paid["withdraw"], str) else paid["withdraw"])
        protected = {service_scope(r["reader"], r["target"]) for r in dispatch["services"]
                     if r["target"] is not None and "control" in r["roles"]}
        for edge in dispatch["constructed"]:
            if edge["purpose"] == "control":
                protected.add(edge["scope"])
            require(self.denied.isdisjoint({edge["version"], edge["definition"], edge["proof"]}),
                    f"retired scoped proof {edge['id']}")
        for reading in d.get("scoped_history", ()):
            stale = sorted((self.denied | self.scoped.removed) & set(reading["sources"]))
            require(reading["scope"] not in protected or reading["status"] not in ("refuted", "conflict"),
                    f"reused refuted control scope {reading['scope']}")
            self.append("04", "history", problem=reading["scope"], status=reading["status"],
                        sources=reading["sources"], stale=bool(stale), obsolete=stale)
            require(not stale, f"stale scoped history {reading['scope']}")
        # This reader verifies the reduction only. No borrowed control or query accuracy.
        self.scoped.observe(self.session, dispatch, d, check, event, self.sources.groups, {}, {}, controls,
                            followup=followup, registry=self.registry, frames=(prior, data), receipt=self.receipt)
        current = defaultdict(list)
        for fact in paid["facts"]:
            current[fact["scope"]].append(fact)
        for update in paid["updates"]:
            scope = update["scope"]
            prior_rows = self.scoped.history[scope]
            fresh = current[scope]
            require(fresh, "orphan scoped conclusion")
            answer = reduce_claims(prior_rows.values(), [], self.scoped.removed | self.denied)
            expected = answer["judgment"]
            require(answer["revision"] == update["revision"] and expected == update["judgment"],
                    f"changed scoped reduction {scope}")
            self.append("04", "reduction", problem=scope, purpose=fresh[0]["purpose"], reader=fresh[0]["reader"],
                        facts=sorted(r["id"] for r in fresh), version=identity(expected["proofs"]),
                        expected=expected["status"], actual=update["judgment"]["status"],
                        support=expected["support"], against=expected["against"], unread=expected["unread"],
                        withdrawn=sorted(self.scoped.removed & prior_rows.keys()), revision=answer["revision"])
        return cuts

    def observe_length(self, command, size):
        """Only the issued command provides a new sample for its timing law."""
        lengths = self.lengths[tuple(command)]
        if len(lengths) == 1 and size not in lengths:
            # Menus include other actions and other click positions. Losing a
            # fixed phase for this command cannot retire their definitions.
            stale = [key for key, image in self.images.items()
                     if image["binding"]["command"] == command and image["program"]["phase"]["index"] is not None]
            for key in stale:
                del self.images[key]
                self.grants.pop(key, None)
        lengths.add(size)
        return len(lengths) == 1

    def grounding(self, event, decision, check, prior, data):
        step = self.steps[-1]
        ticket, result = decision["effect_invention"], check["effect_invention"]
        menu, generation = ticket["menu"], result["generation"]
        command, frame = ticket["command"], prior["frame"][-1]
        require(command == step["action"], "unissued grounding command")
        extent = [len(frame), len(frame[0])]
        live = continuous_history(event, prior, data)
        uses = {u["slot"]: u for u in decision["scoped_uses"]["applications"] if u["reader"] == "phase"}
        selected, observed, cache, cuts = set(), set(), set(), set()
        for call in menu["calls"]:
            chosen = call["command"] == command
            unpaid = Counter()
            response = call["response"]
            require(response["scope"]["before"] == step["before"] and response["scope"]["command"] == call["command"],
                    "unrelated grounding role or command")
            for slot, part in enumerate(response["trace"]["parts"], 1):
                name = part["definition"]
                require(name in self.images and name not in observed, f"stale or repeated phase reader {name}")
                observed.add(name)
                image = self.images[name]
                grant = self.grants.get(name)
                role = binding(image, part, call["command"], extent, grant, self.denied)
                paid = chosen and slot in uses
                blocked = part.get("release", {}).get("fit", {}).get("status") == "blocked"
                bound = bool(part["cells"]) and not blocked
                require(paid == (chosen and bound), f"unpaid grounding {name}")
                reason = ("missing_role" if blocked else "no_targets" if not bound else "not_selected"
                          if not chosen else "boundary" if not live else None)
                verdict = wrong = use = stage = None
                if paid:
                    use = uses[slot]
                    require(use["definition"] == name and use["reader"] == "phase", "changed selected grounding")
                    selected.add(slot)
                    if grant:
                        cache.add(grant["id"])
                    cache.add(name)
                if chosen and live:
                    verdict, wrong, actual_reason = phase_result(part, data)
                    receipt, change = result["parts"][slot-1], generation["decisions"][slot-1]
                    stage = change["status"]
                    require(receipt == dict(definition=name, status=verdict, wrong=wrong)
                            and change["definition"] == name, f"phase obligation mismatch {name}")
                    if paid:
                        reason = actual_reason
                    if verdict == "supported" and grant is None:
                        candidate, evidence = new_permission(image, step, self.sources.groups, self.denied)
                        admitted = stage == "admitted"
                        self.append("60", "phase_admission", **evidence, actual=admitted,
                                    approval=(change.get("admission") or {}).get("id"))
                        require(candidate == change.get("admission") and admitted == bool(candidate),
                                f"invalid phase source admission {name}")
                        if admitted:
                            self.grants[name] = candidate
                            self.edges[candidate["id"]] = name
                    if grant and paid and step["group"] and verdict in ("refuted", "supported"):
                        group = step["group"]
                        independent = (group not in [grant["group"], *grant["source_groups"]]
                                       and step["before"] not in {grant["before"], grant["event"]}
                                       and step["before"] not in image["path"]["sources"])
                        if (name, group) not in self.used_groups:
                            self.used_groups.add((name, group))
                            self.append("60", "later_use", problem=image["path"]["question"], version=name,
                                        use=use["id"], approval=grant["id"], group=group, new=independent)
                    if verdict == "refuted":
                        require(stage == "refuted", f"unretired phase refutation {name}")
                        cuts.add(name)
                    if stage in ("refuted", "new_obligation", "additional_training", "withdrawn"):
                        self.images.pop(name)
                        self.grants.pop(name, None)
                if not paid:
                    if live and grant and bound and call["proposed"] and not chosen:
                        # The unchosen command has no outcome. Only the earlier, public input
                        # can show that a separate request for this version was possible.
                        self.offered_revisions[name].append(dict(
                            step=step["step"], event=step["event"], command=call["command"], slot=slot,
                            approval=grant["id"], seal=response["seal"], before=step["before"],
                            prior_group=self.sources.groups.get(step["before"])))
                    unpaid[reason] += 1
                    continue
                valid = (bound and chosen and use["definition"] == name and use["slot"] == slot
                         and use["reader"] == "phase" and use["binding"] == identity([
                             step["before"], command, [response["seal"], part["admission"], part["phase"],
                                                       part["old"], part["value"], part["cells"]]]))
                require(valid, f"wrong binding on selected phase {name}")
                self.append("61", "grounding", problem=image["path"]["question"], version=name, role=role,
                            birth=image["birth"], binding=use["binding"], phase=part["phase"],
                            command=call["command"], slot=slot, bound=bound, selected=paid,
                            valid=valid, use=use["id"], reader=use["role"],
                            admission=part["admission"], verdict=verdict, reason=reason, stage=stage,
                            purpose=use["question"], wrong=wrong or [], first_wrong=wrong[0] if wrong else None)
            if unpaid:
                # One reference to the original sealed call recovers all candidate slots.
                self.append("61", "unpaid", problem=response["seal"], command=call["command"], reasons=dict(unpaid))
        excluded = {v["definition"] for v in menu["excluded"]}
        require(selected == uses.keys() and not observed & excluded
                and self.images.keys() - observed == excluded, "lost applicable or excluded grounding")
        step["excluded"] = dict(Counter(x["reason"] for x in menu["excluded"]))
        if self.denied and cache:
            stale = sorted(self.denied & cache)
            self.append("42", "cache", problem=step["before"], reads=len(cache), stale=stale)
            require(not stale, "stale proof cache " + str(stale[:1]))
        if not live:
            self.images.clear()
            self.grants.clear()
            self.lengths.clear()
            return cuts
        fixed = self.observe_length(command, len(data["frame"]))
        for image in generation["accepted"]:
            name = image["definition"]
            require(image["binding"]["command"] == command and image["binding"]["extent"] == extent
                    and fixed == (image["program"]["phase"]["index"] is not None),
                    f"foreign command or phase for generated program {name}")
            require(name not in self.images and name not in cuts and name not in self.denied
                    and all(r["event"] in self.seen and r["before"] in self.seen for r in image["sources"]),
                    f"foreign or stale generated program {name}")
            # Keep the inputs, never duplicate the generated search trace.
            self.images[name] = dict(definition=name, birth=step["event"], sources=image["sources"],
                                     binding=image["binding"],
                                     role=identity([image["binding"], image["program"]["phase"],
                                                    image["program"]["readers"], image["path"]["sources"]]),
                                     ports=image["path"]["route"].get("selected"),
                                     program={k: image["program"][k] for k in ("phase", "old", "value", "readers")},
                                     path={k: image["path"][k] for k in ("question", "sources")})
        return cuts

    def checkpoint(self, cuts):
        step = self.steps[-1]
        token, manifest = settled(self.public, step)
        step["checkpoint"] = token
        head = (manifest.get("self_diagnosis") or {}).get("record")
        ticket = manifest.get("generator_revision")
        deps = None
        if cuts:
            deps = Dependencies(self.public, manifest)
            step["prior_checkpoint"], before = before_dispatch(self.public, step)
            for row in deps.revoked(cuts, self.edges, before):
                self.append("42", "withdrawal", **row)
                require(row["actual"] == row["expected"], f"broken proof at {row['problem']} {row['broken']}")
                if not row["expected"]:
                    self.denied.add(row["problem"])
        if ticket:
            require(ticket["event"] == step["event"], "foreign generator commitment")
            for item in ticket["results"]:
                if "kind" in item:
                    continue
                key = item["id"]
                require(key in self.offers, "generator publication without source")
                proposal, origin, cutoff = self.offers[key]
                require(cutoff < step["sequence"], "generator claimed its own window")
                deps = deps or Dependencies(self.public, manifest)
                ledger = deps.graph.mapping(deps.state["generator"])
                status = item["status"]
                entry = "adopt/" if status == "adopted" else "claim/"
                record = json.loads(ledger[entry + key])
                require(record["status"] == status and record["id"] == key, "uncommitted generator receipt")
                if status == "comparison":
                    require(origin == item["record"] == record["record"] and deps.invalid.isdisjoint(record["reads"])
                            and all({r["id"], r["owner"], *r["reads"], *r["groups"]} <= set(record["reads"])
                                    for r in proposal["roots"]), "generator lost a selected source")
                    self.approvals[key] = step["event"]
                if status == "adopted":
                    require(key in self.approvals and record["record"] == item["record"]
                            and record["definition"] == proposal["child"]["definition"]
                            and deps.invalid.isdisjoint(record["reads"]), "unapproved generator adoption")
                self.append("60", "publication", problem=proposal["scope"]["window"], version=key,
                            record=item["record"], status=status, comparison=self.approvals.get(key))
        if not head or head in self.records:
            return
        pending = {}
        cursor = head
        while cursor and cursor not in self.records:
            require(cursor not in pending, "cyclic generator window")
            rec = json.loads(public_blob(self.public, cursor))
            pending[cursor] = rec
            cursor = rec["previous_record"]
        require(cursor == next(reversed(self.records), None), "generator window fork")
        for ref, rec in reversed(pending.items()):
            require(rec["game"] == self.game and rec["source_sequence"] <= step["sequence"]
                    and rec["raw_cutoff"] in self.seen and rec["end_step"] <= step["step"]
                    and self.steps[rec["end_step"]-1]["event"] == rec["last_event"],
                    "foreign generator source event")
            discovery = rec.get("discovery") or {}
            cert = discovery.get("generator")
            if cert and rec["phase"] == "settled" and not rec["frozen"]:
                deps = deps or Dependencies(self.public, manifest)
                if cert["version"] == 3:
                    for reader in active_consumers(rec, deps, self.sources.groups, self.records):
                        self.append("60", "generator_reader", record=ref, **reader)
                samples = revision_sources(rec, self.sources.groups, self.records, deps.invalid)
                window = {s["event"] for s in self.steps[rec["start_step"]-1:rec["end_step"]]}
                for row in samples:
                    row["window_reads"] = sorted(window.intersection(row["reads"]))
                    self.append("60", "generator_root", record=ref, **row)
                    require(row["expected"] == row["actual"], f"wrong generator root {row['source']}")
                proposal = cert["proposal"]
                if proposal.get("status") == "proposed":
                    require(sum(r["actual"] for r in samples) == 2 and proposal["id"] not in self.offers,
                            "unpaired generator proposal")
                    self.offers[proposal["id"]] = proposal, ref, rec["source_sequence"]
            self.records[ref] = dict(discovery=dict(generator=cert), id=rec["id"], game=rec["game"],
                                     source_sequence=rec["source_sequence"])

    def check(self, event, decision, check, prior, data, ledger):
        if not self.enabled:
            return
        ref = event["event_id"]
        require(self.result is None, "proof review already closed")
        require(ref not in self.seen and event["completion"] == "confirmed", "duplicate or unconfirmed proof receipt")
        self.seen.add(ref)
        if self.sources is None:
            self.sources = OriginRouteReview(self.public, width=self.width)
            self.own_sources = True
        if self.own_sources:
            self.sources.check(event, decision, check)
        if not event["action"]["id"]:
            self.reset(event)
            return
        raw = ledger.rows[-1]
        origin = self.sources.steps[-1]
        self.game = data["game_id"]
        require(raw["event"] == ref == origin["event"] == check["event_ref"]
                and raw["command"] == event["command_ref"] == origin["command"] == decision["command_id"]
                and raw["step"] == len(self.steps)+1 == origin["step"]
                and raw["before"] == event["before_ref"] == decision["before_ref"]
                and raw["decision"] == event["dispatch"]["decision_sha256"]
                and decision["action"] == event["action"] == check["action"], f"foreign proof receipt {ref}")
        step = {k: raw[k] for k in ("event", "before", "step", "command", "decision", "segment", "prefix", "boundary")}
        step.update(action=list(raw["action"]), root=receipt_root(event), group=self.sources.groups[ref],
                    attempt=event["intervention_group"], sequence=event["sequence"], response=event["response_blob"],
                    origin_proofs=len(origin.get("slots", [])))
        self.steps.append(step)
        try:
            cuts = self.scoped_facts(event, decision, check, prior, data)
            if self.session.get("phase_branch_version"):
                cuts.update(self.grounding(event, decision, check, prior, data))
            self.checkpoint(cuts)
        except (ValueError, KeyError, TypeError, IndexError, AssertionError) as exc:
            raise ValueError(f"{ref} proof audit failed: {exc}") from exc

    def revisions(self, summary):
        """Bind a later read to its actual counterexample and independent grant, never to a name alone."""
        if self.phase_report is None:
            from tests.bench.v22_phase_consumption import review
            self.phase_report = review(self.public, summary["game"], self.steps, summary["last_prefix"])
        report = self.phase_report
        require(report["status"] == "verified" and report["game"] == summary["game"]
                and report["last_prefix"] == summary["last_prefix"] and report["causal_authority"] is False,
                "unverified phase ancestry")
        paid = {r["use"]: r for r in self.rows["61"] if r["kind"] == "grounding" and r["stage"] is not None}
        checked, by_event = set(), {}
        for action, step in zip(report["actions"], self.steps, strict=True):
            require(all(action[k] == step[k] for k in ("step", "event", "before", "decision", "command",
                                                        "segment", "response", "attempt", "root", "group")),
                    "mixed phase proof prefix")
            by_event[step["event"]] = step
            for item in action["phase"]:
                use = item["use"]
                require(use in paid and use not in checked, "unknown or repeated grounded use")
                row = paid[use]
                require(row["event"] == step["event"] and row["version"] == item["definition"]
                        and row["slot"] == item["slot"] and row["reader"] == item["role"]
                        and row["binding"] == item["binding"]
                        and row["admission"] == item["admission"] and row["phase"]["index"] == item["phase"]
                        and row["stage"] == item["decision"] and row["verdict"] == item["verdict"]
                        and row["purpose"] == item["question"] and row["wrong"] == item["wrong"],
                        "changed grounded phase result")
                checked.add(use)
        require(checked == paid.keys(), "missing independent grounded result")
        reused, applications = set(), defaultdict(list)
        for row in paid.values():
            if row["admission"]:
                applications[row["version"]].append(row)
        for link in report["lineage"]["links"]:
            parent, child = link["parent"]["definition"], link["child"]["definition"]
            failure = paid[link["failure"]["use"]]
            grant = (link.get("validation") or {}).get("grant")
            birth = by_event[link["child"]["event"]]
            require(parent == failure["version"] and failure["verdict"] == "refuted" and link["witnesses"],
                    "repair without a paid parent failure")
            uses = []
            if grant:
                protected = set(grant["source_groups"]) | {grant["group"], by_event[failure["event"]]["group"]}
                training = {e for source in link["child"]["sources"] for e in source.values()}
                held = {grant["before"], grant["event"]} | training
                for row in applications[child]:
                    current = by_event[row["event"]]
                    require(grant["id"] == row["admission"] and current["step"] > by_event[grant["event"]]["step"]
                            and all(current[k] == birth[k] for k in ("segment", "attempt")), "stale repair reuse")
                    if (not current["group"] or current["group"] in protected or current["before"] in held
                            or row["verdict"] not in ("supported", "refuted")):
                        continue
                    if row["verdict"] == "supported" and not any(
                            u["use"] == row["use"] and u["independent"] and u["emitted"] for u in link["reuses"]):
                        continue
                    uses.append(row["use"])
                    if row["use"] not in reused:
                        self.rows["61"].append(dict(kind="reuse", step=row["step"], event=row["event"],
                                                    problem=row["problem"], version=child, use=row["use"],
                                                    verdict=row["verdict"], approval=grant["id"]))
                        reused.add(row["use"])
            self.rows["61"].append(dict(kind="revision", step=birth["step"], event=birth["event"],
                                        problem=failure["problem"], version=child, parent=parent,
                                        failure=failure["use"], witnesses=link["witnesses"],
                                        approval=grant and grant["id"], reuses=uses,
                                        validation=grant and link["validation"]["use"],
                                        training_groups=grant["source_groups"] if grant else [],
                                        training_inputs=sorted(training) if grant else [],
                                        offers=self.offered_revisions.get(child, []) if grant else []))
        self.rows["61"].sort(key=lambda r: r["step"])

    def finish(self, summary):
        if not self.enabled:
            return {}
        require(summary["game"] == self.game and summary["actions"] == len(self.steps)
                and self.steps[-1]["event"] == self.sources.steps[-1]["event"], "incomplete proof review")
        if self.result is not None:
            require(self.result["proof_effects"]["last_prefix"] == summary["last_prefix"], "changed final prefix")
            return self.result
        if self.session.get("phase_branch_version"):
            self.revisions(summary)
        tasks = {task: dict(rows=rows, **summarize(task, rows, self.steps, self.width))
                 for task, rows in self.rows.items()}
        self.result = dict(proof_effects=dict(version=1, game=self.game, actions=len(self.steps), width=self.width,
                                              last_prefix=summary["last_prefix"], steps=self.steps, tasks=tasks,
                                              control_gain=None, prediction_gain=None))
        return self.result


def proof_batch(rows):
    """Rebuild all denominators from per-use records and reconcile their paid roots with independent readers."""
    if not any("proof_effects" in r["health"] for r in rows):
        return {}
    totals = {task: Counter() for task in TASK_RATES}
    games = set()
    for row in rows:
        health = row["health"]
        report = health.get("proof_effects")
        require(report and report["version"] == 1 and row["game"] not in games
                and report["game"] == row["game"] and report["actions"] == health["actions"] == len(report["steps"])
                and report["last_prefix"] == row["receipts"]["last_prefix"] and report["tasks"].keys() == totals.keys()
                and report["control_gain"] is report["prediction_gain"] is None, "invalid proof scope or gain")
        games.add(row["game"])
        steps = report["steps"]
        require(len({s["root"] for s in steps}) == len({s["event"] for s in steps}) == len(steps)
                and all(s["step"] == i for i, s in enumerate(steps, 1)), "missing or repeated proof receipt")
        if "relations" in health:
            for origin, step in zip(health["relations"]["origins"]["steps"], steps, strict=True):
                require(all(origin[k] == step[k] for k in ("event", "step", "command", "segment", "before", "decision"))
                        and step["origin_proofs"] == len(origin.get("slots", [])), "foreign proof reader")
        if "phase_consumption" in health:
            slots = {r["use"] for event in health["phase_consumption"]["events"] for r in event["readers"]}
            require(slots == {r["use"] for r in report["tasks"]["61"]["rows"]
                              if r["kind"] == "grounding" and r["stage"] is not None},
                    "grounding consumption disagreement")
        for task, counters in totals.items():
            table = report["tasks"][task]
            detail = table["rows"]
            expected = summarize(task, detail, steps, report["width"])
            require(identity(expected) == identity({k: v for k, v in table.items() if k != "rows"}),
                    "changed proof population " + task)
            counters.update(expected["counts"])
    tasks = {k: dict(counts=dict(c), rates=rates(k, c)) for k, c in totals.items()}
    return dict(proof_effects=dict(version=1, tasks=tasks, control_gain=None, prediction_gain=None))
