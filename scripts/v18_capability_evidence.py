"""Join independently checked public observations at the time of the later use.

The per-game auditor supplies the checked rows. These links do not qualify a
build, create a grant, or revise an earlier intervention or window verdict.
"""

from collections import Counter, defaultdict


def visible_alternatives(choices):
    """Count different public outcomes, independently of rule names or hidden contexts."""
    return {(p["projected_sha256"], tuple(sorted(p["coverage"]["next_actions"]))) for p in choices}


def same_answer_conflict(query):
    """Conservative witness after checked_policy_conflict has certified every deletion.

    All proper deletion cells must have the *same* first command as a winning
    witness. If it produces one public answer on the core yet the full core
    fails, a common continuation of that answer would contradict the failure.
    """
    conflict, proof = query["conflict"], query["proof"]
    deletion = conflict.get("deletion", ())
    if conflict["status"] != "conflict" or len(deletion) < 2 or any(not d["rank"] for d in deletion):
        return None
    command = deletion[0]["action"]
    if any(d["action"] != command for d in deletion):
        return None
    core = set(conflict["core"])
    steps = [t for t in proof["transitions"] if t["state"] in core and t["action"] == command]
    if len(steps) != len(core) or any(not t["complete"] or t["failed"] or t["domain"] != "proven" for t in steps):
        return None
    successors = {s for t in steps for s in t["successors"]}
    labels = {o["state"]: o["labels"] for o in proof["observations"]}
    answers = {label for s in successors for label in labels[s]}
    if len(answers) != 1 or len(successors) < 2 or not all(labels[s] for s in successors):
        return None
    return dict(action=command, core=sorted(core), answer=next(iter(answers)), successors=sorted(successors))


def grant_result(*, verified, conflict, status, outside, group, origin_group):
    if not verified or conflict:
        return "unverified"
    if status == "unread":
        return "unread"
    if status == "refuted":
        return "refuted"
    if not outside or group == origin_group:
        return "same_source"
    if status != "supported":
        raise ValueError("Unknown scoped control status")
    return "supported"


class CapabilityEvidence:
    def __init__(self):
        self.events = set()
        self.last = None
        self.grants = {}
        self.joint = {}
        self.preparations = {}
        self.reads = defaultdict(list)

    def mark(self, key, status, **evidence):
        self.reads[key].append(dict(event=self.last, status=status, **evidence))

    def observe(self, event, decision, ranking, controls, withdrawals, recheck, experiment,
                probes, transfers, questions, constructions):
        ref = event["event_id"]
        if ref in self.events:
            raise ValueError("Repeated ordinary action in the independently checked prefix")
        self.last = ref
        choice = (decision.get("task_arbitration") or {}).get("choice") or {}
        policy = decision.get("policy") or {}
        self._controls(controls, ranking or {}, choice, withdrawals)
        self._policy(controls.get(choice.get("question")), policy, recheck, event)
        self._experiments(experiment, probes, transfers, questions, decision)
        for use in constructions:
            if use["purpose"] not in ("control", "prediction"):
                continue
            status = ("supported" if use["source_outside_support"] else
                      "refuted" if use["verified"] and use["status"] == "refuted" else "unverified")
            self.mark("definition_read", status, definition=use["definition"], purpose=use["purpose"])
        self.events.add(ref)

    def _controls(self, controls, ranking, choice, withdrawals):
        for offer in ranking.get("available", ()):
            origin = self.grants.get(offer["grant"])
            if origin is not None:
                if origin["withdrawn"] or origin["source"] != offer["grant_event"] or origin["scope"] != offer["scope"]:
                    raise ValueError("An inactive or unrelated grant returned to a later ranking")
                origin["comparisons"] += 1
        for question, item in controls.items():
            r = item["receipt"]
            if r.get("representative", question) != question:
                continue
            if r["admitted"] is not None:
                key = r["admitted"]["id"]
                if key in self.grants:
                    raise ValueError("Repeated admission of the same control evidence")
                self.grants[key] = dict(source=self.last, scope=r["scope"], group=r["group"],
                                        verified=item["verified"], comparisons=0, dispatches=0, withdrawn=None)
            grant = r.get("grant")
            if grant is None:
                continue
            key = grant["id"]
            origin = self.grants.get(key)
            if origin is None:
                # A frozen session may import pre-existing evidence. Its original
                # qualification has not been independently observed in this prefix.
                self.mark("grant_reuse", "outside_prefix", grant=key, source=grant["event"])
                continue
            if (origin["withdrawn"] or origin["source"] not in self.events or origin["source"] != grant["event"]
                    or origin["scope"] != r["scope"]):
                raise ValueError("Control reuse preceded, changed or outlived its original qualification")
            if r.get("participation", "dispatch") == "dispatch" and question == choice.get("question"):
                compared = any(p["question"] == question and p["grant"] == key and p["action"] == choice["action"]
                               for p in ranking.get("available", ()))
                status = grant_result(verified=compared and origin["verified"] and item["verified"],
                                      conflict=r.get("scope_conflict"), status=r["status"], outside=r["source_outside"],
                                      group=r["group"], origin_group=origin["group"])
                self.mark("grant_reuse", status, grant=key, scope=r["scope"], source=origin["source"],
                          question=question, group=r["group"], action=choice["action"])
                origin["dispatches"] += 1
            if r.get("withdrawal"):
                origin["withdrawn"] = self.last
        for row in withdrawals:
            origin = self.grants.get(row["withdrawal"]["grant"])
            if origin is not None:
                origin["withdrawn"] = self.last

    def _policy(self, main, policy, recheck, event):
        if recheck:
            source = recheck["link"]["event"]
            previous = self.joint.get(source)
            if previous is not None:
                resumed = policy.get("prepared_goal") or (policy.get("goal_plan") or {}).get("previous")
                actual = bool(resumed) and event["action"] == previous["next_action"]
                if not previous["qualified"]:
                    result = "unverified_origin"
                elif not actual:
                    result = "not_adopted"
                elif not main or not main["verified"] or main["receipt"].get("scope_conflict"):
                    result = "unverified"
                elif main["receipt"]["status"] == "supported" and not main["receipt"]["source_outside"]:
                    result = "same_source"
                else:
                    result = main["receipt"]["status"]
                previous["consumer"] = self.last
                self.mark("visible_continuation", result, source=source, selected=actual, reason=recheck["reason"],
                          action=event["action"], scope=previous["scope"], outcomes=previous["outcomes"],
                          prior_group=previous["group"], group=main["receipt"]["group"] if main else None,
                          adopted=bool(actual and previous["adopted"] and main and main["receipt"].get("grant")))
        choices = policy.get("projected_choices") or ()
        if not main or len(choices) < 2 or not (policy.get("goal_plan") or {}).get("rank"):
            return
        r = main["receipt"]
        n = len(visible_alternatives(choices))
        if n < 2:
            return
        measured = main["verified"] and not r.get("scope_conflict")
        self.joint[self.last] = dict(scope=r["scope"], outcomes=n, branches=len(choices), rules=len({c["rule"] for c in choices}),
            next_action=r["result"].get("next_action"), consumer=None,
            qualified=bool(measured and r["source_outside"] and r["status"] == "supported"),
            status=r["status"] if measured else "unverified", group=r["group"], adopted=bool(r.get("grant")))

    def _experiments(self, experiment, probes, transfers, questions, decision):
        if experiment:
            parent = experiment.get("previous")
            if parent is not None and self.preparations.get(parent) != "effect_prepared":
                raise ValueError("Experimental follow-up has no earlier confirmed preparation")
            outcome = experiment["outcome"] or "not_selected"
            self.mark("pre_progress", outcome, source=parent, goal=experiment["selected"], offers=len(experiment["offered"]))
            if experiment["selected"] is not None:
                self.preparations[self.last] = outcome
        if probes["problems"] or probes["selected"]:
            status = ("revised" if probes.get("revised") else "resolved" if probes.get("resolved") else
                      "unread" if probes["selected"] else "not_selected" if probes["offered"] else "no_offer")
            self.mark("policy_conflict", status, problems=probes["problems"], testable=probes["testable"])
        for proof in probes.get("same_answer", ()):
            self.mark("same_answer_conflict", "selected" if proof["selected"] else "not_selected", **proof)
        for source in probes["reread"]:
            self.mark("successor_review", "reread", source=source)
        for q, result in transfers.items():
            origin = result["transfer"]["basis"]
            self.mark("history_projection", questions[q][1], source=origin["cutoff"], question=q, proof=origin["proof"],
                      witnesses=result["transfer"]["sources"])
        for c in decision.get("question_contracts", ()):
            if (c.get("public_query") or {}).get("kind") == "ordered_control":
                self.mark("ordered_comparison", questions.get(c["question"], (None, "unverified"))[1],
                          question=c["question"], operation=c["reason"], trial=c["public_query"]["trial"])

    def report(self):
        topics = {}
        for key in ("grant_reuse", "visible_continuation", "pre_progress", "policy_conflict", "same_answer_conflict", "successor_review",
                    "history_projection", "ordered_comparison", "definition_read"):
            rows = self.reads[key]
            topics[key] = dict(events=len({r["event"] for r in rows}), counts=dict(Counter(r["status"] for r in rows)),
                               readings=rows)
        waiting = dict(
            grant_comparison=[key for key, g in self.grants.items() if not g["withdrawn"] and not g["comparisons"]],
            grant_dispatch=[key for key, g in self.grants.items() if not g["withdrawn"] and g["comparisons"]
                            and not g["dispatches"]],
            visible_continuation=[ref for ref, p in self.joint.items() if p["qualified"] and not p["consumer"]],
            preparation_followup=sorted({ref for ref, status in self.preparations.items() if status == "effect_prepared"}
                                         - {r["source"] for r in self.reads["pre_progress"]}),
            conflict_review=sorted({r["event"] for r in self.reads["policy_conflict"] if r["status"] == "revised"}
                                   - {r["source"] for r in self.reads["successor_review"]}))
        return dict(version=1, through=self.last, checked_ordinary=len(self.events), awaiting=waiting,
                    scope="independently_checked_public_prefix", grants=self.grants, branching_plans=self.joint,
                    evidence=topics)
