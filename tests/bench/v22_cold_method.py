"""Exact-proof transfer evaluated at the same times as recomputation from scratch."""
from collections import Counter

from scripts.v22_generated_methods import MethodReview, observed_row, project
from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_revision_study import withdrawn_copy
from tests.bench.v22_binding_controls import Neutral, Unrestricted
from tests.bench.v22_method_ancestry import demand
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_transfer_source_rule import PARENT, plant


def cold_root(record, roots):
    return record["method"] == PARENT and record["teaching"] == roots


def answers(records, uses):
    table = {}
    for u in uses:
        status, expected, actual = u["status"], u["expected"], u["actual"]
        require(status == ("unknown" if actual is None else "supported" if expected == actual else "refuted"),
                "wrong status")
        for member in u["members"]:
            question = demand(records[u["id"]], member)
            require(question not in table, "duplicate vote")
            table[question] = u
    return table


def compare(ledger, baseline):
    counts = Counter(u["status"] for u in ledger.values())
    samples = Counter(u["status"] for u in baseline.values())
    common = same = gained = lost = 0
    real = {k for k, u in ledger.items() if u["actual"] is not None}
    previous = {k for k, u in baseline.items() if u["actual"] is not None}
    for key in real.intersection(previous):
        a, b = ledger[key], baseline[key]
        require(a["actual"] == b["actual"], "counterfactual changed the response")
        common += 1
        same += int(a["expected"] == b["expected"])
        gained += int(a["status"] == "supported" and b["status"] == "refuted")
        lost += int(a["status"] == "refuted" and b["status"] == "supported")
    return dict(common=common, same=same, differs=common-same, gained=gained, lost=lost,
                absent=len(previous-real), added=len(real-previous), supported=counts["supported"],
                refuted=counts["refuted"], unknown=counts["unknown"],
                baseline_supported=samples["supported"], baseline_refuted=samples["refuted"],
                baseline_unknown=samples["unknown"])


def summarize(games):
    def increment(g):
        c = games[g]["comparisons"]["cold"]
        return c["supported"]-c["baseline_supported"]

    def summary(items):
        keys = tuple(next(iter(games.values()))["comparisons"])
        return dict(games=len(items), counts=sum((Counter(games[g]["counts"]) for g in items), Counter()),
                    comparisons={k: sum((Counter(games[g]["comparisons"][k]) for g in items), Counter())
                                 for k in keys})
    omit = max(sorted(games), key=increment)
    return dict(total=summary(games), omitted=omit, other=summary(games.keys()-{omit}))


def ancestry(library, record, teaching):
    if cold_root(record, teaching):
        return "original"
    if record["method"] and teaching < record["teaching"]:
        key = record["method"]
        while key is not None:
            if key == PARENT:
                return "descendant"
            key = library.methods[key]["parent"]
    return "independent"


def index(plan, ledger):
    table = {}
    for call in plan["calls"]:
        record = ledger.active[call["id"]]
        for n in call["members"]:
            key = demand(record, n)
            require(key not in table, "duplicate question before dispatch")
            table[key] = call["expected"]
    return table


class Experiment:
    def __init__(self, machine, root, times, token):
        self.machine = machine
        self.root = root["proofs"][0]["roots"]
        require(machine.sequence == 21 and max(times.values()) == 20 and set(times) == self.root and
                machine.submit(dict(op="insert", method=PARENT)) == token, "foreign source or later fact")
        machine.state.events.update(times)
        machine.state.publications[PARENT] = 20
        live = machine.state.live
        plant(live, root)
        cold, neutral, direct = (MethodReview(7) for _ in range(3))
        direct.library = Direct(7)
        neutral.library = Neutral(7)
        plant(neutral, root)
        self.arms = dict(cold=cold, neutral=neutral, direct=direct, concrete=Unrestricted(7))
        self.whole = dict(live=live, **self.arms)
        for m in self.whole.values():
            m.library.probe_meter = Counter()
        self.comparisons = {key: Counter() for key in self.arms}
        self.counts = Counter()
        self.examples = []
        self.trials = {}
        self.refuted = []
        self.offspring = {}
        self.first = {}
        self.first_members = []
        self.programs = []

    def preflight(self, cmd):
        machine = self.machine
        seq, before = machine.sequence+1, machine.previous
        image = machine.prior["frame"][-1]
        issue = machine.issue(seq, cmd)
        ticket, plan = issue["ticket"], issue["plan"]
        requests, profile = clients(ticket, before, cmd, image, bounded=True)
        args = seq, before, cmd, image, requests, profile
        self.plans = dict(live=plan, **{k: model.forecast(*args) for k, model in self.arms.items()})
        self.seen = {label: {c["id"]: self.whole[label].active[c["id"]] for c in p["calls"]}
                     for label, p in self.plans.items()}
        self.context = digest((image, cmd))
        self.fresh = self.context not in machine.state.known
        self.counts["new_grid_command"] += int(self.fresh)
        self.counts["unreadable"] += plan["unknown"]
        self.counts["occupied"] += plan["skipped"]
        self.counts["screened"] += sum(len(c["members"]) for c in plan["challenges"])
        for (purpose, _), members in requests.items():
            self.first.setdefault("request_"+purpose, seq)
            self.counts["requests_"+purpose] += len(members)
        self.rows = []
        groups = set()
        live = machine.state.live
        values = {k: index(self.plans[k], model) for k, model in self.whole.items()}
        for c in plan["calls"]:
            r = live.active[c["id"]]
            relation = ancestry(live.library, r, self.root)
            if relation == "independent":
                continue
            third = relation == "original" and r["cross_purpose"]
            kind = "third" if third else relation
            if relation == "original":
                require(third == (r["purpose"] == "reuse") and r["at"] > 41 and
                        all(machine.state.events[e] > 20 for e in r["events"]), "teacher overlap")
            groups.add(kind)
            for n in c["members"]:
                key = demand(r, n)
                exact = observed_row(image, n, cmd, live.previous["command"], r, profile)
                require(list(project(exact, r["ports"])) == c["inputs"] and
                        r["reference"][tuple(c["inputs"])] == c["expected"], "unbound projected row")
                alternatives = {k: value.get(key) for k, value in values.items()}
                self.rows.append(dict(sequence=seq, member=n, purpose=r["purpose"], command=cmd, kind=kind,
                                      id=c["id"], projected=c["inputs"], ports=r["ports"], inputs=exact,
                                      alternatives=alternatives, fresh=self.fresh, context=self.context,
                                      new_row=exact not in r["rows"], generated=r["at"]//2,
                                      first_origin=machine.state.events[r["events"][1]],
                                      from_third=bool(self.offspring.get(r["method"]))))
        erasures = {}
        # Unchanged screens cannot be known before dispatch. Keep testing
        # the deletion until a real, independent use has been observed.
        pending = {k for k in groups if k+"_supported" not in self.first and k+"_refuted" not in self.first}
        for shape in (False, True):
            if not pending:
                break
            branch, disabled = withdrawn_copy(live, PARENT, shape=shape)
            reduced = branch.forecast(*args)
            deletion = machine.submit(dict(op="without", disabled=disabled))
            require(deletion["other"] == reduced, "mismatched ancestor erasure")
            erased = index(reduced, branch)
            label = "same_arity" if shape else "definition"
            for r in self.rows:
                require(r["id"] in deletion["retired"], "deletion did not retire imported reader")
                q = demand(live.active[r["id"]], r["member"])
                r[label] = erased.get(q)
            erasures[label] = dict(roots=disabled, retired=deletion["retired"], seal=reduced["seal"])
        for kind in sorted(pending):
            self.trials.setdefault(kind, []).append(dict(sequence=seq, branches=erasures))
        return dict(issue=issue, context=self.context, plans={k: v for k, v in self.plans.items() if k != "live"},
                    uses=self.rows, erasures=erasures)

    def pay(self, event, group, response):
        machine = self.machine
        seq, before = machine.sequence+1, machine.previous
        image, cmd = machine.prior["frame"][-1], machine.issued["plan"]["command"]
        ticket = machine.issued["ticket"]
        closed = machine.pay(event, group, response)
        paid = closed["paid"]
        args = (seq, before, event, group, cmd, image, response["frame"], closed["boundary"] == "continuous",
                ticket, closed["check"])
        table = answers(self.seen["live"], paid["uses"])
        controls = {}
        for label, model in self.arms.items():
            plan, result = model.simulate(*args)
            require(plan == self.plans[label], "comparison answered a different question")
            other = answers(self.seen[label], result["uses"])
            self.comparisons[label].update(compare(table, other))
            controls[label] = digest(result)
        require(not self.arms["direct"].library.methods and not self.arms["concrete"].library.methods,
                "unsolicited direct publication")
        self.counts["commands"] += 1
        self.counts["independent"] += int(event == group)
        self.counts["uses"] += len(table)
        self.counts["refuted"] += sum(u["status"] == "refuted" for u in table.values())
        self.counts["publications"] += len(paid["publications"])
        for c in paid["conflicts"]:
            purpose = c["purpose"]
            self.first.setdefault("conflict_"+purpose, seq)
            self.counts["conflicts_"+purpose] += len(c["members"])
            if purpose == "reuse" and self.first["conflict_reuse"] == seq:
                self.first_members.append(c)
        for row in self.rows:
            rid, n, kind = row["id"], row["member"], row["kind"]
            old = self.seen["live"][rid]
            used = table[demand(old, n)]
            require(used["id"] == rid and used["expected"] == row["alternatives"]["live"], "moved receipt")
            status = used["status"]
            self.counts[kind+"_"+status] += 1
            self.first.setdefault(kind+"_"+status, seq)
            if status != "unknown":
                require(group == event and event not in self.root, "unqualified usage")
                if self.trials[kind][-1]["sequence"] == seq:
                    require("definition" in row and "same_arity" in row, "unchecked antecedent")
                    self.counts[kind+"_erased"] += int(row["definition"] != used["expected"])
                    self.counts[kind+"_shape_erased"] += int(row["same_arity"] != used["expected"])
                self.counts[kind+"_different_direct"] += int(used["expected"] != row["alternatives"]["direct"])
                self.counts[kind+"_new_row"] += int(row["new_row"])
                self.counts[kind+"_new_context"] += int(row["fresh"])
                self.counts[kind+"_from_third"] += int(row["from_third"])
            if status == "refuted":
                require(any(w["id"] == rid and n in w["members"] and w["cause"] == "refutation"
                            for w in paid["withdrawn"]), "failed projection survived")
                self.refuted.append(dict(id=rid, member=n, kind=kind, event=event, source=old["events"],
                                          expected=used["expected"], ports=old["ports"], actual=used["actual"]))
            if kind == "third" and row["first_origin"] == self.first["conflict_reuse"]:
                self.counts["first_conflict_"+status] += 1
            self.examples.append(dict(row, event=event, group=group, status=status, actual=used["actual"]))
        live = machine.state.live
        for r in paid["repairs"]:
            stored = live.active.get(r["id"])
            if not stored:
                continue
            relation = ancestry(live.library, stored, self.root)
            if relation != "independent":
                role = "third" if relation == "original" and stored["cross_purpose"] else relation
                self.counts[role+"_programs"] += 1
                self.counts[role+"_outputs"] += len(r["members"])
                self.first.setdefault(role+"_construction", seq)
                self.programs.append(dict(sequence=seq, role=role, id=r["id"], purpose=r["purpose"],
                                          method=r["method"], ports=r["ports"], members=r["members"],
                                          events=r["events"], scope=r["scope"], unseen=r["unseen"]))
            if r["parent"] == PARENT and r["failure"]:
                self.counts["corrections"] += 1
                self.counts["corrections_"+r["purpose"]] += 1
        for p in paid["publications"]:
            if p["parent"] != PARENT:
                continue
            method = live.library.methods[p["id"]]
            proof, = [a for a in method["proofs"] if sorted(a["roots"]) == p["support"]]
            require(method["arity"] > live.library.methods[PARENT]["arity"] and p["generation"] > 1,
                    "parameter update presented as new method")
            causes = [f for d in proof["examples"] for f in self.refuted
                      if d["failure"] and d["failure"]["event"] == f["event"]
                      and d["events"][:-1] == f["source"] and f["member"] in d["members"]
                      and f["kind"] == "third" and d["purpose"] == "reuse"
                      and d["failure"]["ports"] == f["ports"] and d["target"][-1] == f["actual"]]
            # Later, disjoint proofs must not rewrite the first attribution.
            self.offspring.setdefault(p["id"], causes)
            self.counts["dependent_"+p["status"]] += 1
            if causes:
                self.counts["third_"+p["status"]] += 1
        return dict(closed=closed, controls=controls)

    def report(self):
        require(self.machine.close()["work"]["checked"] == self.counts["commands"], "missing receipt")
        return dict(counts=self.counts, first=self.first, conflicts=self.first_members, trials=self.trials,
                    examples=self.examples, refuted=self.refuted, offspring=self.offspring, programs=self.programs,
                    comparisons=self.comparisons,
                    searches={name: model.library.probe_meter for name, model in self.whole.items()})
