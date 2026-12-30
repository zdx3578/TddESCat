"""Receipt-scoped V22 experiment, construction, compression and generator reviews."""
from collections import Counter, defaultdict
from hashlib import sha256
import json

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import public_blob, public_library_head, read_public_file
from scripts.v21_common_actions import binding
from scripts.v22_collection_io import table_digest
from scripts.v22_growth_readers import GapRetry, Gaps, OWNERS, Patterns, live_reader, prerequisites, programs
from scripts.v22_growth_routes import information
from scripts.v22_health import History, identity, rate, require
from scripts.v22_proof_replay import Dependencies, settled


from scripts.v22_effect_metrics import GROWTH as TASK_RATES


def rates(task, counts):
    result = {}
    for name, (n, d) in TASK_RATES[task].items():
        a, b = counts.get(n, 0), counts.get(d, 0)
        require(type(a) is type(b) is int and 0 <= a <= b, "invalid growth rate " + name)
        result[name] = rate(a, b)
    return result


def program_use(event, decision, check):
    call = decision.get("program")
    if not call:
        return None
    result = check.get("program") or {}
    service = call["service_question"]
    served = decision["task_arbitration"]["served"]
    matches = {r["question"] for r in decision["question_contracts"] if r["source"] == "program"
               and r["subject"] and r["subject"][0] == service and r["action"] == event["action"]
               and r["before_ref"] == event["before_ref"] and r["question"] in served}
    paid = [r for r in check["question_settlement"]["questions"] if r["question"] in matches
            and r["source"] == "program" and r["event"] == event["event_id"] and r["attempted"] is True
            and r["action"] == event["action"] and r["before_ref"] == event["before_ref"]]
    require(len(paid) == 1 and all(result.get(k) == v for k, v in call.items())
            and service[:2] == [call["publication"], call["definition"]] and service[3] == call["index"],
            "macro reader did not pay its issued step")
    return dict(publication=call["publication"], definition=call["definition"], index=call["index"],
                length=call["length"], training=call["training_events"], question=paid[0]["question"],
                feedback=result["feedback"], status=paid[0]["status"])


class Effects:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.session = json.loads(read_public_file(public, "learning/session.json")[0])
        self.groups = confirmation_groups(self.session)
        self.events, self.steps, self.index = {}, [], {}
        self.rows = {task: [] for task in TASK_RATES}
        self.patterns, self.gaps = Patterns(public), Gaps(public)
        self.prefix = self.game = self.previous = self.result = None
        self.segment, self.resets = 0, 0
        self.enabled = self.session.get("knowledge_release_version") == 1 and not self.session["frozen"]

    def check(self, event, decision, check, prior, data, ledger):
        ref = event["event_id"]
        try:
            self._check(event, decision, check, prior, data, ledger)
        except (KeyError, TypeError, AssertionError, IndexError, ValueError, OSError) as exc:
            raise ValueError(f"growth {ref}: {exc}") from exc

    def _check(self, event, decision, check, prior, data, ledger):
        ref = event["event_id"]
        require(self.result is None and ref not in self.events and event["completion"] == "confirmed",
                "duplicate or unconfirmed growth evidence")
        self.game = self.game or data["game_id"]
        require(self.game == data["game_id"], "mixed growth games")
        self.events[ref] = {k: event[k] for k in ("action", "sequence", "before_ref")}
        prefix = self.prefix or identity([self.game])
        self.prefix = getattr(ledger, "prefix", None)
        if self.prefix is None:
            from scripts.v22_receipts import observation
            self.prefix = identity([prefix, binding(event["action"]), observation(data)])
        if not event["action"]["id"]:
            require(decision is check is None, "RESET paid growth work")
            self.patterns.reset_frames.add(ref)
            self.resets += 1
            self.segment += 1
            self.previous = ref
            return
        raw = ledger.rows[-1]
        require(raw["event"] == ref == check["event_ref"] and raw["step"] == len(self.steps)+1
                and raw["before"] == event["before_ref"] == self.previous == decision["before_ref"]
                and raw["command"] == event["command_ref"] == decision["command_id"]
                and raw["decision"] == event["dispatch"]["decision_sha256"]
                and raw["segment"] == self.segment and prefix == raw["prefix"]
                and list(raw["action"]) == binding(event["action"])
                and event["action"] == decision["action"] == check["action"], "foreign growth receipt")
        record_confirmation_group(self.groups, event, decision, check, lambda k: (self.events[k], None))
        step = {k: raw[k] for k in ("step", "event", "before", "segment", "command", "decision", "boundary", "prefix")}
        step.update(action=list(raw["action"]), group=self.groups[ref], response=event["response_blob"],
                    sequence=event["sequence"])
        self.steps.append(step)
        self.index[ref] = step
        self.previous = ref
        current = dict(step=step["step"], event=ref)
        continuous = step["boundary"] == "continuous"
        if not continuous:
            self.segment += 1
        if decision.get("information_route_version") == 1 and "isolated_probe" not in decision:
            result = information(event, decision, check, prior, data, self.groups, self.events, continuous,
                                 model_read=lambda ref: json.loads(public_blob(self.public,ref)))
            if result["routing"] or result["branches"]:
                self.rows["53"].append(dict(current, **result))
        if not self.enabled:
            return
        pointer = json.loads(read_public_file(self.public, "learning/cognitive-journal/"+step["before"]+"-dispatch.json")[0])
        before = json.loads(public_blob(self.public, pointer["manifest"]))
        require(before["event"] == step["before"] and before["changes"]["phase"] == "dispatch"
                and before["sequence"] < step["sequence"], "foreign construction cutoff")
        head = before["knowledge_release"]["library"].get("construction")
        made = self.patterns.release(head, self.index)
        uses, unknown = self.patterns.check(event, decision, check, prior, data, self.groups, continuous, before)
        if made or uses or unknown:
            self.rows["56"].append(dict(current, made=made, uses=uses, unbound=unknown, dispatch=pointer["manifest"]))
        use = program_use(event, decision, check)
        if use:
            live_reader([use["publication"], use["definition"]], use["training"],
                        Dependencies(self.public, before).invalid)
            self.rows["57"].append(dict(current, use=use))
        if self.session.get("generator_lineage_version"):
            checkpoint, manifest = settled(self.public, step)
            result = self.gaps.check(step, manifest, self.groups, self.index, self.game)
            if result["diagnoses"] or result["changes"]:
                self.rows["70"].append(dict(current, checkpoint=checkpoint, **result))

    def finish(self, summary):
        require(summary["game"] == self.game and summary["actions"] == len(self.steps)
                and summary["last_prefix"] == self.prefix and summary["resets"] == self.resets,
                "wrong growth prefix or horizon")
        if self.result is None:
            if self.enabled and self.steps:
                # Releases visible only at close have no prospective reader on this prefix.
                tail = self.patterns.release(public_library_head(self.public).get("construction"), self.index)
                if tail:
                    self.rows["56"].append(dict(step=len(self.steps), event=self.steps[-1]["event"],
                                                made=tail, uses=[], unbound=0, dispatch=None))
                for anchor, job in programs(self.public, self.index):
                    self.rows["57"].append(dict(step=self.index[anchor]["step"], event=anchor, job=job))
                self.rows["57"].sort(key=lambda r: (r["step"], (r.get("job") or {}).get("job", "~")))
            tasks = {k: summarize(k, rows, self.steps, self.width) for k, rows in self.rows.items()}
            self.result = dict(version=1, width=self.width, game=self.game, actions=len(self.steps),
                               last_prefix=self.prefix, commitments=summary["commitments"], steps=self.steps,
                               tasks=tasks, evidence=table_digest([self.steps, self.rows], depth=3), control_gain=None)
        return self.result


def summarize(task, rows, steps, width):
    require(type(width) is int and width > 0, "invalid growth windows")
    c = Counter()
    histories, pending, revisions = {}, {}, []
    verdicts = defaultdict(list)
    first = issued_error = None
    seen, sources, used, offers, claims, trials = set(), {}, set(), {}, {}, {}
    releases, admissions, opportunities = {}, set(), set()
    index = {x["event"]: x for x in steps}
    latest = len(steps)
    anchors = {}
    if task == "56":
        for i, step in enumerate(steps):
            ref = step["before"]
            if not i or ref != steps[i-1]["event"]:
                require(ref not in index and ref not in anchors, "invalid reset predecessor")
                anchors[ref] = step
    by_action = Counter()
    before = 0
    net = Counter()

    def unique(key):
        require(key not in seen, "duplicate growth obligation " + str(key))
        seen.add(key)

    def outcome(key, hit, proof):
        nonlocal first
        scope = identity([s["segment"], s["action"][0], key])
        require(type(hit) is bool, "invalid growth verdict")
        verdicts[scope, n].append(hit)
        if not hit and first is None:
            first = dict(step=n, event=s["event"], scope=scope, proof=proof)

    for row in rows:
        n = row["step"]
        require(type(n) is int and 1 <= n <= latest and n >= before, "disordered growth event")
        before, s = n, steps[n-1]
        require(row["event"] == s["event"], "detached growth row")
        e, segment = s["event"], s["segment"]
        by_action[str(s["action"][0])] += 1
        if task == "53":
            unique(e)
            route = row["routing"]
            if route:
                require(route["before"] == s["before"] and 0 <= route["rank_reads"] <= route["ready"] <= route["direct"],
                        "changed information ranking population")
                c.update(routes=1, direct=route["direct"], ready=route["ready"], rank_reads=route["rank_reads"],
                         variants=route["variants"], elapsed_ns=route["elapsed_ns"], allocated=route["allocated"])
                if route["direct"] or route["scored"]:
                    c.update(scored=1, ranked=int(bool(route["rank_reads"] or route["scored"])),
                             selected=int(route["selected"]),
                             changed_command=int(s["action"] != route["alternative"]),
                             changed_question=int(route["question"] != route["without"]),
                             changed_candidates=int(route["eligible"] != route["eligible_without"]))
                    c["no_design_for_issued"] += int("forecast" not in route)
                    if "observed" in route:
                        c["paid_outcomes"] += 1
                    for version in route.get("versions", [route] if "version" in route else []):
                        key = segment, version["model"], version["version"]
                        if key in offers and key not in used and version["ready"] and s["group"] is not None:
                            parent = offers[key]
                            if s["group"] != parent["group"] and parent["group"] is not None:
                                if key not in opportunities:
                                    c["later_ranking_opportunities"] += 1
                                    opportunities.add(key)
                                    parent["opportunity"] = e
                                if version["rank_reads"]:
                                    c["reused"] += 1
                                    used.add(key)
                                    parent["reuse"] = e
                    if "revised" in route:
                        key = segment, route["model"], route["revised"]
                        require(route["revised"] != route["version"] and key not in offers, "repeated posterior update")
                        revision = dict(event=e, group=s["group"], parent=route["version"], child=route["revised"],
                                        consumer=route["consumer"], opportunity=None, reuse=None)
                        offers[key] = revision
                        revisions.append(revision)
                        c["updated"] += 1
                else:
                    c["unscored_history"] += 1
            for branch in row["branches"]:
                require(len({tuple(model[0]) for model in branch["models"]}) == len(branch["models"]),
                        "duplicate model in paid decision partition")
                by_command = Counter(tuple(model[2]) for model in branch["models"])
                pairs_all = (sum(by_command.values())**2 - sum(k*k for k in by_command.values())) // 2
                left = Counter(tuple(model[2]) for model in branch["models"] if model[1] == branch["actual"])
                pairs_left = (sum(left.values())**2 - sum(k*k for k in left.values())) // 2 if left else None
                require((pairs_all, pairs_left) == (branch["before"], branch["after"]), "changed exclusion census")
                unique((e, branch["question"]))
                remaining, pairs = branch["after"], branch["before"]
                c["branches"] += 1
                if not branch["dispatch"] or not pairs:
                    continue
                c["pairs"] += pairs
                if remaining is None:
                    c["unknown_pairs"] += pairs
                    pending[branch["question"]] = (n, "unmatched_successor")
                    continue
                require(0 <= remaining <= pairs, "impossible residual")
                c.update(comparable_pairs=pairs, excluded=pairs-remaining)
                if branch["expected"] is not None:
                    numerator, denominator = branch["expected"]
                    require(0 <= numerator <= denominator*pairs and denominator > 0, "invalid expected gain")
                    if numerator:
                        outcome(branch["scope"], remaining < pairs, branch["question"])
        elif task == "56":
            unique((e, row["dispatch"] is None))
            require(row["dispatch"] is not None or n == latest and not row["uses"] and not row["unbound"],
                    "backdated publication at close")
            for item in row["made"]:
                unique(item["proof"])
                require(len(set(item["roots"])) == 2 and all(index[k]["step"] < n+int(row["dispatch"] is None)
                        for k in item["roots"]), "future construction root")
                sources.setdefault(item["definition"], set()).update(item["roots"])
                c.update(generated=1, exact=1, shared=sum(len(t["paths"]) > 1 for t in item["slots"]))
            c["unbound"] += row["unbound"]
            for use in row["uses"]:
                version, defs = use["version"], use["definitions"]
                unique((e, version, tuple(defs), use["semantics"]))
                require(defs and set(defs) <= sources.keys() and use["parts"] and use["group"] == s["group"],
                        "missing mechanism supplier")
                roots = set(use["roots"]).union(*(sources[d] for d in defs))
                context = roots - index.keys()
                require(all(r in anchors and anchors[r]["step"] <= n for r in context) and
                        use.get("reset_reads", []) == sorted(context), "unverified reset condition")
                if context:
                    require(not use["new_binding"] and not use["separate"], "reset is not a confirmation")
                    c["reset_conditioned"] += 1
                ordinary = roots - context
                require(all(index[r]["step"] < n for r in ordinary), "premature pattern use")
                groups = {index[k]["group"] for k in ordinary}
                if context:
                    groups.add(None)
                require(use["separate"] is (None not in groups and s["group"] is not None and s["group"] not in groups),
                        "wrong pattern origin")
                c.update(readers=1, declarations=len(use["parts"]), issued=int(use["issued"]))
                used.update(defs)
                deferred = {}
                for name, channel in (("motion", "translation-"), ("pigment", "pigment-")):
                    for ref in use.get("dependent_" + name + "s", ()):
                        require(ref not in deferred, "duplicate dependent component")
                        deferred[ref] = channel, name
                for part in use["parts"]:
                    unique((e, part[0]))
                    if part[0] in deferred:
                        prefix, name = deferred.pop(part[0])
                        require(part[2].startswith(prefix) and part[6] is not None and part[-1] is None,
                                "dependent reading received credit")
                        c["dependent_" + name + "_observations"] += 1
                    if part[-1] is not None:
                        require(part[-1] is ((part[4] == part[6]) is part[5]), "changed group member")
                        c.update(compared=1, correct=int(part[-1]))
                require(not deferred, "unknown dependent component")
                wrong = [p for p in use["parts"] if p[-1] is False]
                whole = all(p[-1] is not None for p in use["parts"])
                # A known counterexample settles the conjunction even when
                # other predicates have no observable endpoint.
                if wrong or whole:
                    c.update(decided=1, intact=int(not wrong))
                    if use["issued"]:
                        c.update(issued_decided=1, issued_intact=int(not wrong))
                        if wrong and issued_error is None:
                            issued_error = dict(step=n, event=e, version=version, proof=wrong[0])
                if not whole:
                    c["partially_observed"] += 1
                if wrong:
                    failure = wrong[0]
                    for item in wrong:
                        pending[item[0]] = (n, "counterexample")
                    outcome(version, False, failure)
                elif whole:
                    outcome(version, True, use["parts"][0][0])
                same_segment = (all(index[r]["segment"] == segment for r in ordinary)
                                and all(anchors[r]["segment"] == segment for r in context))
                if not same_segment:
                    c["cross_segment_readers"] += 1
                if same_segment and use["separate"] and use["new_binding"] and whole:
                    if use["issued"]:
                        c.update(applications=1, hits=int(not wrong))
                    key = segment, version
                    signature = version, use["semantics"], tuple(defs)
                    if not wrong:
                        admissions.add((e, signature))
                    inherited = claims.get(key)
                    if inherited and inherited["semantics"] == use["semantics"] and inherited["definitions"] == defs:
                        origin = index[inherited["event"]]
                        eligible = [v for v in use["approvals"] if (v, signature) in admissions
                                    and origin["step"] < index[v]["step"] < n and index[v]["segment"] == segment
                                    and len({s["group"], index[v]["group"], origin["group"]}) == 3]
                        if eligible and inherited["reuse"] is None and origin["group"] is not None:
                            if key not in opportunities:
                                opportunities.add(key)
                                c["qualified_opportunities"] += 1
                                inherited.update(admission=eligible[0], opportunity=e)
                            if use["issued"]:
                                c.update(reused=1, repaired=int(not wrong))
                                inherited["reuse"] = e
                                if not wrong:
                                    for cause in inherited["causes"]:
                                        pending.pop(cause, None)
                for edit in use["revisions"]:
                    require(set(edit["causes"]) <= {p[0] for p in wrong}, "unrelated pattern counterexample")
                    if not edit["causes"] or not edit["same_domain"] or edit["restored"]:
                        c["other_replacements"] += 1
                        continue
                    require(edit["child"] != version, "empty mechanism revision")
                    # A new history changes the version even when the executable
                    # meaning is unchanged. Its original failure remains open.
                    if edit["semantics"] == use["semantics"]:
                        c["evidence_only_replacements"] += 1
                        continue
                    key = segment, edit["child"]
                    require(key not in claims, "ambiguous revision ancestry")
                    link = dict(event=e, parent=version, causes=edit["causes"], child=edit["child"],
                                semantics=edit["semantics"], definitions=defs, admission=None, opportunity=None, reuse=None)
                    claims[key] = link
                    revisions.append(link)
                    for cause in link["causes"]:
                        pending[cause] = (n, "revision_without_later_use")
                    c["revisions"] += 1
        elif task == "57":
            if "job" in row:
                job = row["job"]
                unique(job["job"])
                unique(job["source"])
                require(max(index[x]["step"] for x in job["reads"]) == n
                        and (not job["complete"] or job["terminal"] and job["verified"])
                        and (not job["terminal"] or job["verified"] > 0), "unbound sequence evidence")
                c.update(submitted=1, programs=job["programs"], rounds=job["verified"], terminal=int(job["terminal"]),
                         fixed=int(job["complete"]), definitions=job["definitions"], published=len(job["released"]))
                if job["verified"]:
                    cost = job["cost"]
                    require(cost["final_total"] == cost["output_programs"]+cost["new_definitions"]+cost["initial_library"],
                            "changed macro costs")
                    net["full_nodes"] += cost["pre_rewrite_input"] - cost["final_total"]
                    net["incremental_nodes"] += cost["ratio_numerator"] - cost["final_total"]
                    for i, path, definition, args, proof in job["calls"]:
                        unique((job["job"], i, tuple(path)))
                        require(0 <= i < job["programs"] and definition and args and proof, "unbound call")
                        c.update(replacements=1, exact=1)
                if not job["released"]:
                    pending[job["job"]] = (n, job["assessment"])
                for d in job["released"]:
                    releases[job["publication"], d] = job
            else:
                unique(e)
                call = row["use"]
                key = call["publication"], call["definition"]
                if key not in releases:
                    c["external_or_unavailable"] += 1
                    continue
                require(set(call["training"]) <= index.keys() and e not in call["training"]
                        and all(index[x]["step"] < n for x in call["training"]), "training reuse")
                if any(index[x]["segment"] != segment for x in call["training"]):
                    c["cross_segment_readers"] += 1
                    continue
                c["issued_steps"] += 1
                used.add(key)
                if call["feedback"] in ("advance", "complete", "refuted"):
                    outcome([*key, call["index"]], call["feedback"] != "refuted", call["question"])
        else:
            unique(e)
            for change in row["changes"]:
                key, status = change["request"], change["status"]
                require(key in offers and offers[key]["step"] < n, "premature gap transition")
                link = offers[key]
                if index[link["event"]]["segment"] != segment:
                    c["cross_segment_transitions"] += 1
                    continue
                if status == "comparison":
                    require(link["record"] == change["record"] and not link["permit"], "repeated gap permission")
                    link["permit"] = e
                    pending[key] = (n, "no_independent_target")
                    changed = trials[key].update(key, "permission")
                    c.update(supplied=1, released=int(changed))
                elif status == "adopted":
                    require(link["trial"] and link["trial_record"] == change["record"] and not link["adopted"],
                            "adoption without independent trial")
                    link["adopted"] = e
                    c["adopted"] += 1
                    pending[key] = (n, "adoption_without_later_reader")
                elif status == "withdrawn":
                    trials[key].update(key, None, withdrawn=True)
                    link["withdrawn"] = e
                    pending.pop(key, None)
                    c["withdrawn"] += 1
                else:
                    pending[key] = (n, status)
            for d in row["diagnoses"]:
                unique(d["record"])
                blocks = prerequisites(observations=not d["open"],
                        roots=len(d["roots"]) == 2 and d["status"] != "insufficient_roots",
                        permission=None, method=d["status"] != "no_extension")
                require(d["blocks"] == blocks and d["owners"] == [OWNERS[b] for b in blocks]
                        and len(set(d["roots"])) == len(d["roots"]) <= 2, "wrong gap owner")
                c["windows"] += 1
                if blocks:
                    pending[d["record"]] = (n, blocks[0])
                    c.update(requests=1, located=1)
                    c[blocks[0]] += 1
                elif not d["request"]:
                    pending[d["record"]] = (n, d["status"])
                if d["request"]:
                    key = d["request"]
                    require(not blocks and key not in offers and d["status"] == "proposed", "false gap wake")
                    link = dict(step=n, event=e, parent=d["parent"], child=d["child"], request=key,
                                record=d["record"], permit=None, trial=None, adopted=None, reuse=None, withdrawn=None)
                    revisions.append(link)
                    offers[key] = link
                    trials[key] = GapRetry(key)
                    c["proposed"] += 1
                    pending[key] = (n, "permission")
                if d["trial"]:
                    key = d["trial"]
                    link = offers[key]
                    if index[link["event"]]["segment"] != segment:
                        c["cross_segment_trials"] += 1
                        continue
                    require(link["permit"] and not link["withdrawn"] and index[link["permit"]]["step"] < n
                            and link["parent"] == d["parent"], "unlicensed retry")
                    if not link["trial"]:
                        changed = trials[key].update(key, "independent_root", retry=True)
                        c.update(supplied=1, released=int(changed), ready=1, retried=1)
                        link.update(trial=e, trial_record=d["record"], trial_status=d["transfer"])
                        pending[key] = (n, "trial_without_adoption")
                for r in d["consumers"]:
                    unique((d["record"], r["cohort"], r["reader"]))
                    key = r["ancestors"][-1]
                    link = offers[key]
                    if index[link["event"]]["segment"] != segment:
                        c["cross_segment_readers"] += 1
                        continue
                    require(link["child"] == r["version"] and link["trial"] and not link["withdrawn"],
                            "inactive gap descendant")
                    c.update(consumers=1, independent=int(r["reason"] == "eligible"))
                    if r["reason"] == "eligible" and link["adopted"] and index[link["adopted"]]["step"] < n:
                        link["reuse"] = link["reuse"] or e
                        pending.pop(key, None)
    if task == "70":
        c["unconsumed_permits"] = sum(bool(v["permit"] and not v["trial"] and not v["withdrawn"])
                                      for v in revisions)
        c["unresolved_proposals"] = sum(not v["permit"] and not v["withdrawn"] for v in revisions)
        c["independent_versions"] = sum(bool(v["reuse"]) for v in revisions)
    if task == "56":
        c.update(patterns=len(sources), used_patterns=len(used), queries=c["declarations"]+c["unbound"])
    if task == "57":
        c["used"] = len(used)
    for (key, n), values in sorted(verdicts.items(), key=lambda pair: pair[0][1]):
        h = histories.setdefault(key, History(width))
        signal = h.update(n, all(values))
        if h.trials % width == 0 and signal["trend"] == "worsening_twice":
            c["worsening"] += 1
    require(all(type(v) is int and v >= 0 for v in c.values()), "negative growth population")
    status = "observed" if rows else "no_observation"
    reasons = []
    if task == "53":
        if not c["scored"] and c["routes"]:
            status = "no_scored_opportunity"
        if c["scored"] and not c["selected"]:
            reasons.append("not_selected_by_information")
        if c["paid_outcomes"] and not c["comparable_pairs"]:
            reasons.append("no_frozen_disagreeing_continuations")
        if c["updated"] > c["reused"]:
            reasons.append("weight_revision_without_later_rank")
        if c["changed_command"]:
            reasons.append("independent_control_required")
    if task == "56":
        if c["patterns"] > c["used_patterns"]:
            reasons.append("pattern_not_read")
        if c["unbound"]:
            reasons.append("no_committed_effect")
        if c["reset_conditioned"]:
            reasons.append("reset_condition_without_confirmation")
        if c["partially_observed"]:
            reasons.append("missing_predicate_observation")
        for name in ("motion", "pigment"):
            if c["dependent_" + name + "_observations"]:
                reasons.append("dependent_" + name + "_without_joint_binding")
        if c["evidence_only_replacements"]:
            reasons.append("unchanged_executable_meaning")
        if c["issued"] and not c["applications"]:
            reasons.append("no_independent_issued_group")
    if task == "57":
        if c["submitted"] > c["fixed"]:
            reasons.append("no_full_fixed_point")
        if c["published"] > c["used"]:
            reasons.append("publication_without_service")
        if c["submitted"]:
            reasons.append("no_paired_runtime_saving")
    if task == "70" and c["requests"]:
        reasons.append("no_credit_across_distinct_windows")
    return dict(counts=dict(c), rates=rates(task, c), events=rows, first_error=first, by_action=dict(by_action),
                pending={k: dict(step=i, age=latest-i, reason=r) for k, (i, r) in pending.items()},
                history={k: h.read() for k, h in histories.items()}, revisions=revisions, signed=dict(net),
                status=status, reasons=reasons, last_checked=latest,
                **(dict(first_issued_error=issued_error) if task == "56" else {}))


def batch(rows):
    totals = {task: Counter() for task in TASK_RATES}
    net = Counter()
    games, events = set(), set()
    for row in rows:
        game, summary, health = row["game"], row["receipts"], row["health"]
        report = health["growth_effects"]
        steps, tasks = report["steps"], report["tasks"]
        require(type(report["version"]) is int and report["version"] == 1
                and game == report["game"] == summary["game"] and game not in games
                and report["last_prefix"] == summary["last_prefix"] and report["commitments"] == summary["commitments"]
                and report["actions"] == summary["actions"] == len(steps) and report["control_gain"] is None
                and tasks.keys() == totals.keys(), "foreign growth scope or unsupported gain")
        games.add(game)
        require(sha256(b"".join(bytes.fromhex(s["decision"]) for s in steps)).hexdigest() == report["commitments"],
                "changed growth commitments")
        require(len({s["command"] for s in steps}) == len(steps) and all(s["step"] == i
                for i, s in enumerate(steps, 1)), "duplicate or disordered growth actions")
        for step in steps:
            require(step["event"] not in events, "duplicate growth event")
            events.add(step["event"])
        if "relations" in health and "origins" in health["relations"]:
            for origin, step in zip(health["relations"]["origins"]["steps"], steps, strict=True):
                require(all(origin[k] == step[k] for k in ("step", "event", "command", "before", "decision")),
                        "foreign growth commitment")
        detail = {k: t["events"] for k, t in tasks.items()}
        require(table_digest([steps, detail], depth=3) == report["evidence"], "changed growth evidence")
        anchors = {ref for r in detail["56"] for use in r["uses"] for ref in use.get("reset_reads", [])}
        if anchors:
            public = health.get("evidence", {}).get("events", [])
            resets = {e["event"] for e in public if e["action"] == [0, -1, -1] and e.get("group") is None}
            require(anchors <= resets and [(e["event"], e["before"]) for e in public if e["action"][0]]
                    == [(s["event"], s["before"]) for s in steps], "missing original reset for growth")
        for k, table in tasks.items():
            rebuilt = summarize(k, detail[k], steps, report["width"])
            # summarize returns the exact event list just hashed above. Its reconstructed
            # counts, errors, history and all other fields still need independent comparison.
            if table["events"] is rebuilt["events"]:
                saved = {field: value for field, value in table.items() if field != "events"}
                computed = {field: value for field, value in rebuilt.items() if field != "events"}
            else:
                saved, computed = table, rebuilt
            require(identity(saved) == identity(computed), "changed growth count, trend or outcome " + k)
            totals[k].update(rebuilt["counts"])
            if k == "57":
                net.update(rebuilt["signed"])
    tasks = {k: dict(counts=dict(c), rates=rates(k, c)) for k, c in totals.items()}
    tasks["57"]["signed"] = dict(net)
    return dict(version=1, tasks=tasks, games=sorted(games), control_gain=None)
