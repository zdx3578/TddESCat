"""Follow independently verified type-based control through one public session."""

from collections import defaultdict

from scripts.v14_effect_alternatives import alternate_validation


class EffectControlEvidence:
    def __init__(self):
        self.session_start = None
        self.sessions = {}
        self.active = {}
        self.by_operand = defaultdict(set)
        self.uses = {}
        self.constructions = {}
        self.records = []

    def start_session(self, event):
        self.session_start = event
        self.sessions[event] = event
        self.active.clear()
        self.by_operand.clear()
        self.uses.clear()

    @staticmethod
    def scope(action, declarations):
        return tuple(sorted(action.items())), tuple(sorted(
            (q["port"], q["definition_version"], q["definition"], q["qualification"],
             q["qualification_origin"]["evidence"]) for q in declarations))

    @staticmethod
    def operands(q):
        return [(q["definition"], q["qualification"]),
                *((r["definition"], r["scope"]) for r in q.get("output_reads", ()))]

    def live_tokens(self, declarations, feedback, groups):
        tokens = {}
        for q in declarations:
            # The grant already checked its own revalidation list. Later
            # refutations of the same operands are checked against its receipt.
            source = alternate_validation(dict(q, output_revalidation=[]), feedback, groups)
            if source is None or self.sessions.get(source) != self.session_start:
                return None
            support = feedback[self.operands(q)[0]]["control_validation"]
            for key in self.operands(q)[1:]:
                counterexample = feedback.get(key)
                if (counterexample and counterexample["status"] == "refuted" and
                        counterexample["event"] != source and counterexample["sequence"] > support["sequence"]):
                    return None
            tokens[q["port"]] = source, support["query"]
        if len({source for source, _ in tokens.values()}) != 1:
            return None
        return tokens

    def retire(self, scope, event):
        row, declarations, _ = self.active.pop(scope)
        row["qualification_ended"] = event
        for key in {key for q in declarations for key in self.operands(q)}:
            watchers = self.by_operand[key]
            watchers.remove(scope)
            if not watchers:
                del self.by_operand[key]

    def register_construction(self, source, read_training, verify_training):
        key = tuple(source[k] for k in ("definition", "evidence", "question"))
        if key not in self.constructions:
            verify_training(*key)
            samples = read_training(*key)["samples"]
            self.constructions[key] = dict(source, samples=[dict(event=s["event"], before=s["before"])
                                                            for s in samples])

    def observe(self, event, decision, closed, verified_questions, feedback, groups, refutations,
                read_training, verify_training):
        ref = event["event_id"]
        self.sessions[ref] = self.session_start
        queries = {q["query_ref"]: q for q in decision.get("effect_declarations", ())}
        proofs = decision.get("adopted_proofs", ())
        if proofs and all(p["kind"] == "effect" and p.get("control_validation") for p in proofs):
            adopted = [queries[p["query_ref"]] for p in proofs]
            known = self.active.get(self.scope(event["action"], adopted))
            if known is not None:
                row, _, tokens = known
                actual = {q["port"]: (p["control_validation"]["event"], p["control_validation"]["query"])
                          for p, q in zip(proofs, adopted, strict=True)}
                refs = {p["query_ref"] for p in proofs}
                confirmed = closed.get("independent") and set(closed.get("confirmed_control", ())) == refs
                refuted = {r["query"] for r in refutations if r["source_event"] == ref} & refs
                if actual == tokens and (confirmed or refuted):
                    use = dict(event=ref, before=event["before_ref"], response_sha256=event["response_blob"],
                               question=proofs[0]["question"], consumer=proofs[0]["consumer"],
                               outcome="supported" if confirmed else "refuted",
                               queries=[dict(query=p["query_ref"], validation=p["control_validation"]) for p in proofs])
                    if confirmed:
                        row.setdefault("first_adoption", use)
                        row["adoption_count"] += 1
                    for p in proofs:
                        self.uses[ref, p["query_ref"]] = row, use

        for impact in refutations:
            consumed = self.uses.get((impact["source_event"], impact["query"]))
            if consumed is not None:
                row, use = consumed
                row["counterexamples"].append(dict(impact, affected_use=use))

        affected = {scope for q in queries.values() for key in self.operands(q)
                    for scope in self.by_operand.get(key, ())}
        for scope in affected:
            row, required, previous = self.active[scope]
            current = self.live_tokens(required, feedback, groups)
            if current is None:
                self.retire(scope, ref)
            elif current != previous:
                self.active[scope] = row, required, current

        if closed["verdict"] not in ("L", "R"):
            return
        for contract in decision.get("question_contracts", ()):
            if verified_questions.get(contract["question"]) != ("resolved", "effect_control_validated"):
                continue
            required = sorted((queries[q] for q in contract["queries"]), key=lambda q: q["port"])
            tokens = self.live_tokens(required, feedback, groups)
            if tokens != {q["port"]: (ref, q["query_ref"]) for q in required}:
                raise ValueError("Verified control experiment lost its complete qualification")
            scope = self.scope(event["action"], required)
            if scope in self.active:
                self.retire(scope, ref)
            ports = []
            for q in required:
                origin = q["qualification_origin"]
                definition = q["output_reads"][0]["definition"]
                construction = dict(definition=definition, question=origin["question"], evidence=origin["evidence"])
                ancestors = origin.get("ancestor_evidence", ())
                for source in [construction, *ancestors]:
                    self.register_construction(source, read_training, verify_training)
                training = q["reads"][:origin["read_count"]]
                validation = feedback[q["definition"], q["qualification"]]["control_validation"]
                ports.append(dict(port=q["port"], query=q["query_ref"], definition=q["definition"],
                                  version=q["definition_version"], qualification=q["qualification"], value=q["value"],
                                  construction=construction, ancestors=ancestors, validation=validation,
                                  training_in_session=all(self.sessions.get(source) == self.session_start
                                                          for source in training)))
            winner = decision["task_arbitration"]["choice"]
            row = dict(session_start=self.session_start, event=ref, before=event["before_ref"],
                       response_sha256=event["response_blob"], action=event["action"], question=contract["question"],
                       selected_question=winner["question"], selected_source=winner["source"],
                       ports=ports, adoption_count=0, counterexamples=[])
            self.records.append(row)
            self.active[scope] = row, required, tokens
            for key in {key for q in required for key in self.operands(q)}:
                self.by_operand[key].add(scope)

    def result(self, choices):
        by_impact = {choice["impact"]: choice for choice in choices}
        for row in self.records:
            for impact in row["counterexamples"]:
                choice = by_impact.get(impact["id"])
                if choice and self.sessions.get(choice["event"]) == row["session_start"]:
                    impact["next_choice"] = choice
        return dict(constructions=list(self.constructions.values()), validations=self.records)
