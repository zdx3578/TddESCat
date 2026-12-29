"""Recover actual demonstration, correction and use edges from already replayed payments.

A rule id alone cannot identify a proof. Later proofs of the same rule, different
members on a single command and same-role payments must remain distinguishable.
"""
from collections import Counter, defaultdict

from scripts.v22_generated_methods import method_definition, project, syntax, table
from scripts.v22_operational import require
from tests.bench.v14_computation_process import digest


def shape(program):
    """Quotient only visible slot names. Preserve the old key and ordered additions."""
    ports = []
    while program != ["slot", 0]:
        require(isinstance(program, list) and len(program) == 3 and program[:2] == ["call", "join"]
                and isinstance(program[2], list) and len(program[2]) == 2, "invalid key extension")
        program, right = program[2]
        require(isinstance(right, list) and len(right) == 3 and right[:2] == ["call", "read"]
                and isinstance(right[2], list) and len(right[2]) == 1, "invalid visible read")
        slot = right[2][0]
        require(isinstance(slot, list) and len(slot) == 2 and slot[0] == "slot" and type(slot[1]) is int
                and slot[1] > 0 and slot[1] not in ports, "changed port, alias or old key")
        ports.append(slot[1])
    return len(ports)


def demand(record, member):
    """One question at one instant; distinct cached values are different questions."""
    return record["purpose"], record["binding"], record["rows"][0][0], member


def answered(uses, records):
    out = {}
    for use in uses:
        if use["status"] == "unknown":
            continue
        for site in use["members"]:
            q = demand(records[use["id"]], site)
            alternatives, truth = out.setdefault(q, (set(), use["actual"]))
            require(truth == use["actual"], "same question received different outcomes")
            alternatives.add(use["expected"])
    return out


def compare(other, question, use):
    result = other.get(question)
    if result is None:
        return "absent"
    require(result[1] == use["actual"], "different payment for the same historical question")
    return "same" if use["expected"] in result[0] else "different"


class Ancestry:
    def __init__(self):
        self.readers = {}
        self.claims = {}
        self.by_examples = {}
        self.first_payment = {}
        self.first_unknown = {}
        self.failures = {}
        self.first_role = {}
        self.first_member = {}
        self.first_syntax = {}
        self.sequence = {}
        self.uses = defaultdict(Counter)
        self.counts = Counter()
        self.witnesses = {}
        self.shapes = {}
        self.methods = {}
        self.paid_methods = set()
        self.challenged = defaultdict(set)

    def resolve_failure(self, r, site):
        f = r["failure"]
        key = f["event"], r["parent"], r["purpose"], tuple(r["events"][:-1]), site
        require(key in self.failures and site in r["members"], "foreign counterexample or member")
        payment = self.failures[key]
        prior = self.readers[payment["id"]]
        old, new = prior["ports"], r["ports"]
        require(prior["method"] == r["parent"] and prior["definition"] == f["parent"]
                and prior["program"] == f["program"] and f["ports"] == old and new[:len(old)] == old
                and shape(r["program"]) > shape(prior["program"]) and r["program"] == syntax(new)
                and r["events"][-1] == payment["event"] and payment["status"] == "refuted"
                and f["row"] == len(r["rows"]) and f["expected"] == payment["expected"] != payment["actual"]
                and payment["actual"] == r["target"][-1] and payment["sequence"]*2 == f["issued"]
                and f["settled"] == f["issued"]+1 <= r["at"] and f["issued"] > prior["at"]
                and list(project(r["rows"][-1], old)) == payment["inputs"]
                and table(r["rows"], r["target"], old) is None
                and table(r["rows"], r["target"], new)[project(r["rows"][-1], new)] == payment["actual"],
                "unbound, replayed or ineffective structural correction")
        return payment

    def publication(self, review, p, seq):
        m = review.library.methods[p["id"]]
        pair = tuple(p["demonstrations"])
        proofs = [pr for pr in m["proofs"] if tuple(t["scope"] for t in pr["examples"]) == pair]
        require(len(proofs) == 1 and len(set(pair)) == 2 and p["claim"] not in self.claims,
                "ambiguous, missing or repeated teaching pair")
        proof = proofs[0]
        teachers = []
        support = set()
        for example in proof["examples"]:
            r = self.readers[example["id"]]
            use = self.first_payment[r["id"]]
            local = set(r["roots"]) | {use["before"], use["event"], use["group"]}
            require(r["method"] is None and use["sequence"] <= seq and not support.intersection(local)
                    and r["parent"] == p["parent"] and use["status"] == "supported"
                    and digest(dict(reader=r["scope"], site=use["member"])) == example["scope"]
                    and shape(r["program"]) == m["arity"] and p["definition"] == method_definition(m["arity"], p.get("discovery")),
                    "dependent, renamed or reassigned demonstration")
            support.update(local)
            teachers.append(use)
        require(support == set(p["support"]) and max(u["sequence"] for u in teachers) == seq,
                "wrong proof support or payment time")
        row = dict(p, sequence=seq, ordinal=self.counts["events"], teachers=teachers, arity=m["arity"])
        self.claims[p["claim"]] = row
        self.by_examples[p["id"], pair] = p["claim"]
        self.counts[p["status"]] += 1
        if p["status"] == "published":
            self.methods[p["id"]] = row
            self.counts["new_method_shape_in_game"] += int(m["arity"] not in self.shapes.values())
            if "discovery" in p:
                # Keep graph novelty separate from a new ordering/address in a known family.
                self.counts["new_definition_in_game"] += int(p["definition"] not in self.shapes)
                self.counts["same_shape_new_parameters"] += int(m["arity"] in self.shapes.values()
                                                                and p["definition"] not in self.shapes)
                for step in p["discovery"]["steps"]:
                    self.counts["search_with_anchor"] += int(bool(step["anchor"]))
                    self.counts["search_with_test"] += int(bool(step["tests"]))
                    self.counts["search_with_preferences"] += int(bool(step["prefer"] or step["postpone"]))
            self.shapes[p["definition"]] = m["arity"]
        if p["parent"]:
            ancestor = self.methods[p["parent"]]
            require(ancestor["arity"] < row["arity"] and ancestor["generation"]+1 == p["generation"],
                    "parent identity changed without structural repair")
            causes = [self.resolve_failure(self.readers[t["id"]], t["member"]) for t in teachers]
            require(len({t["event"] for t in causes}) == 2, "same event reused to revise a method")
            row["counterexamples"] = causes
            self.counts["structural_"+p["status"]] += 1
            for cause in causes:
                self.challenged[cause["id"]].add(p["claim"])
        else:
            require(p["generation"] == 1, "orphan method")

    def reader(self, review, item, seq):
        r = review.active[item["id"]]
        require(r["id"] not in self.readers and r["program"] == syntax(r["ports"])
                and shape(r["program"]) == len(r["ports"]), "unknown primitive or rebadged reader")
        row = dict(item, sequence=seq, ordinal=self.counts["events"], **{k: r[k] for k in ("rows", "target", "roots", "binding", "at")})
        self.readers[r["id"]] = row
        self.counts[r["origin"]] += 1
        if r["failure"]:
            for site in r["members"]:
                self.resolve_failure(row, site)
            self.counts["changed_readers"] += 1
            if review.version >= 4 and r["failure"]["parent"] is None:
                self.counts["from_direct_failure"] += 1
                self.counts["bound_after_direct_failure"] += int(bool(r["method"]))
        question = (r["purpose"], tuple(r["ports"]), tuple(r.get("sensors", ())))
        row["first_syntax"] = self.first_syntax.setdefault(question, seq) == seq
        if not r["method"]:
            return
        proof = review.library.proof(r["method"], r["roots"], r["at"])
        require(proof and r["teaching"] == proof["roots"] and r["roots"].isdisjoint(proof["roots"]),
                "missing disjoint proof at the invocation")
        pair = tuple(t["scope"] for t in proof["examples"])
        row["claim"] = self.by_examples[r["method"], pair]
        p = self.claims[row["claim"]]
        teachers = [self.readers[t["id"]] for t in p["teachers"]]
        roles = {t["purpose"] for t in teachers}
        row["third"] = len(roles) == 2 and r["purpose"] not in roles
        row["rebound"] = all(r["ports"] != t["ports"] for t in teachers)
        row["first_role"] = self.first_role[r["purpose"]] == self.sequence[r["events"][1]]
        require(p["sequence"] < seq and p["definition"] == r["definition"] and p["parent"] == r["parent"]
                and row["third"] == r["cross_purpose"] and row["rebound"] == r["unseen"]
                and all(shape(r["program"]) == shape(t["program"]) for t in teachers),
                "changed claim, role, binding or generated architecture")
        if review.version >= 3:
            search = r["search"]
            require(search["ports"] == r["ports"] and p["discovery"], "missing learned binding")
            self.counts["bound"] += 1
            for field in ("probes", "comparisons", "predicates"):
                self.counts["binding_"+field] += search[field]
            if search["site"]:
                self.counts["extended"] += 1
                self.counts["wide_probes"] += search["probes"]
            retained = (r["failure"] or {}).get("ports", [])
            width = len(r["rows"][0])-int(bool(search["site"]))
            standard = None
            for col in range(1, width):
                if col in retained:
                    continue
                self.counts["literal_probes"] += 1
                if table(r["rows"], r["target"], [*retained, col]) is not None:
                    standard = [*retained, col]
                    break
            self.counts["different_from_concrete"] += int(standard != r["ports"])
            row["changed"] = standard != r["ports"]
        self.counts["rebound" if row["rebound"] else "same_binding"] += 1
        self.counts["third_readers"] += int(row["third"])
        self.counts["descendant_readers"] += int(r["generation"] > 1)

    def explain(self, key):
        """Minimal causal closure. Preserve counterexamples and their exact payments."""
        nodes, proofs = {}, {}

        def visit(rid):
            if rid in nodes:
                return
            r = self.readers[rid]
            nodes[rid] = {k: v for k, v in r.items() if k not in ("members", "roots")}
            nodes[rid]["member_count"] = len(r["members"])
            if r["method"]:
                require(r["claim"] in self.claims, "missing issuance proof")
                p = self.claims[r["claim"]]
                proofs[p["claim"]] = p
                for t in p["teachers"]:
                    visit(t["id"])
                for u in p.get("counterexamples", []):
                    visit(u["id"])
            if r["failure"]:
                u = self.resolve_failure(r, r["members"][0])
                nodes[rid]["from_payment"] = u
                visit(u["id"])

        visit(key)
        return dict(readers=nodes, claims=proofs)

    def remember(self, label, use):
        self.witnesses.setdefault(label, use)

    def outcome(self, r, u, restored, neutral):
        c = self.counts
        self.paid_methods.add(r["method"])
        c["used"] += 1
        if r.get("changed"):
            c["changed_binding_payments"] += 1
            c["changed_binding_"+u["status"]] += 1
            self.remember("changed_binding", u)
        if r.get("search", {}).get("site"):
            c["extended_"+u["status"]] += 1
            self.remember("extended", u)
        c[u["status"]] += 1
        key = demand(r, u["member"])
        change = u["direct"]
        c["direct_"+change] += 1
        if neutral is not None:
            u["neutral"] = compare(neutral, key, u)
            if u["neutral"] != "same":
                self.remember("search_"+u["neutral"], u)
        if restored is not None:
            u["alternative"] = compare(restored, key, u)
            c["alternative_"+u["alternative"]] += 1
        c["unseen_ports"] += int(r["rebound"])
        c["first_role_binding"] += int(r["first_syntax"])
        if u["status"] == "refuted":
            self.remember("counterexample", u)
        if r["third"]:
            self.remember("third", u)
            c["third"] += 1
            c["third_"+u["status"]] += 1
            c["third_first_role"] += int(r["first_role"])
            c["third_rebound"] += int(r["rebound"])
        if r["generation"] == 1:
            return
        c["descendant"] += 1
        c["descendant_"+u["status"]] += 1
        c["descendant_direct_"+change] += 1
        self.remember("descendant", u)
        p = self.claims[r["claim"]]
        parents = [self.readers[x["id"]] for x in p["counterexamples"]]
        if not any(a["third"] for a in parents):
            return
        c["after_third"] += 1
        c["after_third_rebound"] += int(r["rebound"])
        c["after_third_first_syntax"] += int(r["first_syntax"])
        c["after_third_new_case"] += int(r["rebound"] and u["first_member"])
        c["after_third_"+u["status"]] += 1
        c["after_third_direct_"+change] += 1
        if neutral is not None:
            c["after_third_neutral_"+u["neutral"]] += 1
            if u["neutral"] != "same":
                self.remember("after_third_search_"+u["neutral"], u)
        actual = [x for x in p["counterexamples"] if self.readers[x["id"]]["third"]]
        first = [x for x in actual if self.readers[x["id"]]["first_role"]]
        fresh = [x for x in actual if x["first_member"]]
        c["after_first_role"] += int(bool(first))
        c["after_fresh_member"] += int(bool(fresh))
        c["after_same_claim"] += int(len({a["claim"] for a in parents}) == 1)
        self.remember("after_third", u)
        if r["rebound"] and fresh:
            self.remember("strict", u)
            c["strict"] += 1
            c["strict_"+u["status"]] += 1
            c["strict_direct_"+change] += 1
            c["strict_first_binding"] += int(r["first_syntax"])
            c["strict_first_role"] += int(bool(first))
            c["strict_renewed_role"] += int(r["third"])

    def note(self, review, plan, paid, direct, restored=None, *, neutral=None):
        seq, event = plan["sequence"], paid["event"]
        self.sequence[event] = seq
        self.counts["events"] += 1
        for raw in paid["conflicts"]:
            self.first_role.setdefault(raw["purpose"], seq)
            for site in raw["members"]:
                self.first_member.setdefault((raw["purpose"], site), seq)
        calls = {(row["id"], site): row for row in plan["calls"] for site in row["members"]}
        for use in paid["uses"]:
            rid = use["id"]
            r = self.readers[rid]
            for site in use["members"]:
                call = calls.pop((rid, site))
                self.uses[rid][use["status"]] += 1
                if use["status"] == "unknown":
                    self.counts["unknown"] += int(bool(r["method"]))
                    self.first_unknown.setdefault(rid, dict(sequence=seq, ordinal=self.counts["events"], event=event,
                        group=paid["group"], expected=call["expected"], actual=use["actual"], member=site,
                        same_group=paid["group"] in r["groups"], groups=r["groups"]))
                    continue
                require(seq > r["sequence"] and event not in r["events"] and site in r["members"]
                        and call["expected"] == use["expected"] and paid["group"] not in r["groups"],
                        "unissued or self-paid method")
                u = dict(id=rid, sequence=seq, ordinal=self.counts["events"], before=plan["before"],
                         event=event, group=paid["group"], direct=compare(direct, demand(r, site), use),
                         command=plan["command"], member=site, inputs=call["inputs"], expected=use["expected"],
                         actual=use["actual"], status=use["status"],
                         first_member=self.first_member[r["purpose"], site] == self.sequence[r["events"][1]])
                if use["status"] == "supported":
                    self.first_payment.setdefault(rid, u)
                elif r["method"] or review.version >= 4:
                    key = event, r["method"], r["purpose"], tuple(r["events"]), site
                    require(key not in self.failures, "ambiguous counterexample attribution")
                    self.failures[key] = u
                if r["method"]:
                    self.outcome(r, u, restored, neutral)
        require(not calls, "unsettled pre-action call")
        for c, u in zip(plan.get("challenges", ()), paid.get("challenges", ()), strict=True):
            rid = c["id"]
            r = self.readers[rid]
            site, = c["members"]
            self.counts["withheld_"+u["status"]] += 1
            if u["status"] == "refuted":
                key = event, r["method"], r["purpose"], tuple(r["events"]), site
                require(key not in self.failures and c["expected"] != u["actual"] and seq > r["sequence"]
                        and paid["group"] not in r["groups"] and event not in r["events"], "invalid screened refutation")
                self.failures[key] = dict(id=rid, sequence=seq, ordinal=self.counts["events"], before=plan["before"],
                    event=event, group=paid["group"], command=plan["command"], member=site,
                    inputs=c["inputs"], expected=c["expected"], actual=u["actual"], status="refuted", withheld=True)
        for p in paid["publications"]:
            self.publication(review, p, seq)
        for item in paid["repairs"]:
            self.reader(review, item, seq)

    def report(self):
        c = self.counts.copy()
        used = set()
        for rid, r in self.readers.items():
            if not r["method"]:
                continue
            tally = self.uses[rid]
            if not (tally["supported"] or tally["refuted"]):
                c["never_paid"] += 1
                c["unknown_only" if tally["unknown"] else "never_called"] += 1
                c["third_never_paid"] += int(r["third"])
                c["descendant_never_paid"] += int(r["generation"] > 1)
                continue
            c["paid_readers"] += 1
            used.add(r["claim"])
        c["unused_methods"] = len(set(self.methods)-self.paid_methods)
        c["unused_proofs"] = len(set(self.claims)-used)
        c["counterexamples_revising_method"] = len(self.challenged)
        c["third_readers_revising_method"] = sum(self.readers[k]["third"] for k in self.challenged)
        witnesses = {k: dict(payment=u, **self.explain(u["id"])) for k, u in self.witnesses.items()}
        require(c["used"] == c["supported"]+c["refuted"] == sum(c["direct_"+k] for k in
                ("absent", "different", "same")) and c["generated"] == c["paid_readers"]+c["never_paid"],
                "lost actual, uncalled or counterfactual rows")
        return dict(counts=dict(+c), shapes=self.shapes, witnesses=witnesses)
