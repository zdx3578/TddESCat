"""Recompute a first-role correction only when a signed literal program independently rebuilt it."""
from collections import Counter
from copy import deepcopy
from pathlib import Path

from scripts.v22_generated_methods import MethodReview, article, ink, method_definition, observed_row, project, table
from scripts.v22_method_clients import measured
from scripts.v22_operational import digest, require
from scripts.v22_revision_binding import learn
from tests.bench.v14_computation_process import digest as term_digest
from tests.bench.v22_binding_controls import Unrestricted
from tests.bench.v22_cold_method import answers, cold_root, index
from tests.bench.v22_method_ancestry import demand
from tests.bench.v22_method_chains import Direct
from tests.bench.v22_ordered_query import bind
from tests.bench.v22_source_reproof import CHOSEN, PARENT, SEAL, REPORT, materials, plant, replay

COMMITMENT = "57eb791445654a1048103c687335d9d5cb70e4ee"


def ready(e, roles):
    if e["purpose"] not in roles and not e["first"]:
        return False
    solved = table(e["rows"], e["target"], e["ports"])
    return bool(solved and solved.get(project(e["query"], e["ports"])) == e["actual"] and
                not table(e["rows"], e["target"], e["failure"]["ports"]))


def pair(earlier, current, roles, donor):
    """Use the first recoverable pair. Never search for one maximizing test gain."""
    if not ready(current, roles) or donor.intersection(current["support"]):
        return None
    for prior in earlier:
        if ((prior["purpose"] in roles) == (current["purpose"] in roles)
                or not ready(prior, roles)
                or not set(prior["support"]).isdisjoint((*donor, *current["support"]))):
            continue
        binding = learn(prior, current)
        if binding is not None:
            return prior, current, binding
    return None


def as_correction(item, other, site):
    if not other or other["method"] is not None or site not in item["members"] or site not in other["members"]:
        return False
    keys = ("purpose", "binding", "events", "groups", "rows", "target", "ports", "program", "at", "sensors")
    return (all(item.get(k) == other.get(k) for k in keys) and item["failure"]
            and other["failure"] == dict(item["failure"], parent=None))


def install(learner, mix, source, prior):
    left, right, rule = mix
    support = set(left["support"]) | set(right["support"])
    proof, = source["proofs"]
    require(proof["roots"].isdisjoint(support) and len(left["ports"]) == len(right["ports"]) >
            source["arity"], "circular or unextended proof")
    depth = source["generation"]+1
    width = len(left["ports"])
    desc = method_definition(width, rule)
    settled = 2*max(left["verified"], right["verified"])+1
    fact = dict(definition=desc, roots=sorted(support | proof["roots"]), through=settled,
                parent=source["definition"], generation=depth)
    claim = term_digest(fact)
    key = article(claim, PARENT, depth, settled, desc)
    learned = dict(definition=desc, parent=PARENT, generation=depth, arity=width, discovery=rule,
                   proofs=[dict(roots=support, at=settled, examples=(left, right))])
    require(key not in learner.library.methods, "reused declaration")
    learner.library.methods[key] = learned
    matches = sorted(mid for mid, m in prior.items() if m["definition"] == desc and m["parent"] == PARENT)
    return dict(key=key, definition=desc, generation=depth, parent=PARENT, proof=claim, binding=rule,
                teachers=[left, right], support=sorted(support), time=settled//2,
                known=matches, known_shape=any(t["arity"] == width for t in prior.values()))


def problem(r, u, seq, before, event, group, row):
    ports = r["ports"]
    failure = dict(parent=r["definition"], issued=seq*2, settled=seq*2+1, row=len(r["rows"])+1,
                   event=event, expected=u["expected"], ports=ports, program=r["program"])
    return dict(events=[*r["events"], event], groups=[*r["groups"], group],
                dependencies=sorted({*r["dependencies"], before}), at=2*seq+1, members=u["members"],
                rows=[*r["rows"], row], target=[*r["target"], u["actual"]], purpose=r["purpose"],
                binding=r["binding"], sensors=r.get("sensors", []), ports=ports, parent=r["method"], failure=failure)


class Joint:
    def __init__(self, basis):
        self.source, _ = deepcopy(basis)
        proof, = self.source["proofs"]
        self.donor = proof["roots"]
        self.old = {e["purpose"] for e in proof["examples"]}
        self.live, self.simple, self.isolated = (MethodReview(7) for _ in range(3))
        self.same_scope = Unrestricted(7)
        self.heads = {}
        self.witnesses = {}
        self.simple.library = Direct(7)
        self.isolated.library = Direct(7)
        plant(self.live, self.source)
        plant(self.isolated, self.source)
        self.pending = []
        self.arrived = {}
        self.same_failure = {}
        self.tried = set()
        self.declaration = None
        self.meter = Counter()
        self.issued = []
        self.payout = []
        self.times = {}

    def before(self, args, packet):
        seq, before, cmd, image, requests, profile = args
        current = self.live.forecast(*args)
        direct = self.simple.forecast(*args)
        require(current == packet["issue"]["plan"] and direct == packet["plans"]["direct"],
                "different original or direct pre-issue")
        self.visible = {k: dict(t) for k, t in self.live.active.items()}
        self.independent = {k: dict(t) for k, t in self.simple.active.items()}
        self.prior = self.live.previous
        self.direct_calls = index(direct, self.simple)
        self.queries = []
        self.direct_answers = {key: {} for key in ("cold", "neutral", "concrete")}
        for name in self.direct_answers:
            for c in packet["plans"][name]["calls"]:
                for n in c["members"]:
                    k = c["purpose"], c["inputs"][0], n
                    require(k not in self.direct_answers[name], "repeated comparison ballot")
                    self.direct_answers[name][k] = c["expected"]
        if not self.declaration:
            return []
        ledger = self.isolated
        ledger.previous, ledger.sequence = self.live.previous, self.live.sequence
        self.same_scope.previous, self.same_scope.sequence = self.live.previous, self.live.sequence
        proposal = ledger.forecast(*args)
        literal = self.same_scope.forecast(*args)
        unlearned = index(literal, self.same_scope)
        base = index(current, self.live)
        self.meter["screened"] += sum(len(c["members"]) for c in proposal["challenges"])
        self.meter["unavailable"] += proposal["unknown"]
        for c in proposal["calls"]:
            t = ledger.active[c["id"]]
            require(c["method"] == self.declaration["key"] and t["at"] < seq*2, "unexpected source")
            for site in c["members"]:
                row = observed_row(image, site, cmd, self.prior["command"], t, profile)
                query = demand(t, site)
                other = {k: values.get((query[0], query[2], site)) for k, values in self.direct_answers.items()}
                other.update(live=base.get(query), direct=self.direct_calls.get(query), restricted=unlearned.get(query))
                competitor = next((call["id"] for call in current["calls"] if site in call["members"]
                                   and demand(self.visible[call["id"]], site) == query), None)
                originals = []
                for prior in self.heads[c["id"]]:
                    match = self.visible.get(prior)
                    if not match or site not in match["members"]:
                        continue
                    seen = observed_row(image, site, cmd, self.prior["command"], match, profile)
                    originals.append(dict(id=prior, value=match["reference"].get(project(seen, match["ports"])),
                                          offered=prior == competitor))
                checked = project(row, t["ports"])
                require(checked == tuple(c["inputs"]) and t["reference"][checked] == c["expected"],
                        "different bound key")
                self.queries.append(dict(id=t["id"], when=seq, before=before, command=cmd, role=t["purpose"],
                                         member=site, expected=c["expected"], row=row, ports=t["ports"],
                                         alternatives=other, fresh=row not in t["rows"], originals=originals,
                                         winner=competitor))
        self.literal_calls = literal["calls"]
        return self.queries

    def learned(self, args, uses, direct):
        seq, before, event, group, cmd, image, _, continuous, _, _ = args
        if not continuous or self.declaration or not group:
            return
        for key, u in uses.items():
            t = self.visible[u["id"]]
            site = key[-1]
            if (t["parent"] != PARENT or not t["failure"] or u["status"] != "supported"
                    or u["id"] in self.tried):
                continue
            first = self.arrived[t["purpose"]] == t["events"][1]
            if t["purpose"] not in self.old and not first:
                continue
            index_key = tuple(t["events"]), t["purpose"], site
            paid = direct.get(key)
            other = self.independent.get(paid["id"]) if paid else None
            if (index_key not in self.same_failure or not as_correction(t, other, site)
                    or paid["status"] != "supported" or paid["actual"] != u["actual"]):
                self.meter["not_joint"] += 1
                continue
            self.tried.add(u["id"])
            query = observed_row(image, site, cmd, self.prior["command"], t, self.profile)
            support = sorted({*t["roots"], before, group, event})
            require(group == event and event not in t["events"] and t["at"] < seq*2 and
                    self.donor.isdisjoint(support), "non-independent payment")
            evidence = dict(id=u["id"], literal=other["id"], source=t["scope"], site=site, first=first,
                            scope=term_digest(dict(reader=t["scope"], site=site)), purpose=t["purpose"],
                            verified=seq, test=event, support=support, at=t["at"], events=t["events"],
                            ports=t["ports"], origin=t["origin"], failure=t["failure"], rows=t["rows"],
                            target=t["target"], query=query, actual=u["actual"],
                            previous=self.same_failure[index_key])
            self.meter["qualified"] += 1
            matched = pair(self.pending, evidence, self.old, self.donor)
            if matched is not None:
                self.declaration = install(self.isolated, matched, self.source, self.live.library.methods)
                self.meter["published"] += 1
                return
            self.pending.append(evidence)

    def after(self, pre, args, output):
        seq, before, event, group, cmd, image, frames, continuous, ticket, check = args
        self.times[event] = seq
        requests, self.profile = pre[-2:]
        self.isolated.library.delayed.begin(event, image)
        self.same_scope.library.delayed.begin(event, image)
        self.settle(args, requests)
        current, settled = self.live.simulate(*args)
        direct, paid = self.simple.simulate(*args)
        require(digest(settled) == digest(output["closed"]["paid"]) and
                digest(paid) == output["controls"]["direct"] and not self.simple.library.methods,
                "different physical or direct settlement")
        uses = answers(self.visible, settled["uses"])
        simple = answers(self.independent, paid["uses"])
        for case in settled["conflicts"]:
            self.arrived.setdefault(case["purpose"], event)
        for u in settled["uses"]:
            if u["status"] == "supported":
                t = self.visible[u["id"]]
                self.witnesses.setdefault(u["id"], dict(verified=seq, test=event,
                    support=sorted({*t["roots"], before, group, event})))
        if not continuous:
            return
        for key, u in uses.items():
            old = self.visible[u["id"]]
            if u["status"] != "refuted" or not cold_root(old, self.donor):
                continue
            q = simple.get(key)
            if q and q["status"] == "refuted" and (q["expected"], q["actual"]) == (u["expected"], u["actual"]):
                other = self.independent[q["id"]]
                if (not other["method"] and old["program"] == other["program"] and
                        old["events"] == other["events"] and old["groups"] == other["groups"]):
                    self.same_failure[tuple([*old["events"], event]), old["purpose"], key[-1]] = dict(
                        time=seq, event=event, method=u["id"], literal=q["id"], member=key[-1],
                        expected=u["expected"], actual=u["actual"])
        if self.declaration:
            self.construct(args, settled)
        self.learned(args, uses, simple)

    def construct(self, args, settled):
        seq, before, event, group, cmd, image, _, _, _, _ = args
        rule = self.declaration
        for u in settled["uses"]:
            r = self.visible[u["id"]]
            if u["status"] != "refuted" or not cold_root(r, self.donor):
                continue
            self.meter["later_refuted"] += len(u["members"])
            require(group == event and seq > rule["time"], "late or repeated signature")
            rows = {observed_row(image, n, cmd, self.prior["command"], r, self.profile) for n in u["members"]}
            require(len(rows) == 1, "different original projections")
            request = problem(r, u, seq, before, event, group, rows.pop())
            support = {*request["events"], *request["groups"], *request["dependencies"]}
            if support.intersection((*rule["support"], *self.donor)):
                self.meter["overlap"] += len(u["members"])
                continue
            self.same_scope.library.repair(self.same_scope.active, request["at"], request["members"],
                request["events"], request["groups"], request["dependencies"], request["rows"],
                request["target"], request["purpose"], None, dict(request["failure"], parent=None),
                request["binding"], request["sensors"])
            model = self.isolated
            program = model.library.repair(model.active, request["at"], request["members"], request["events"],
                                           request["groups"], request["dependencies"], request["rows"],
                                           request["target"], request["purpose"], request["parent"],
                                           request["failure"], request["binding"], request["sensors"])
            if not program or not program["method"]:
                if program:
                    del model.active[program["id"]]
                self.meter["unconstructed"] += len(u["members"])
                continue
            require(program["method"] == rule["key"] and program["generation"] == 2,
                    "substitution by a previous macro")
            old = [p for p in settled["repairs"] if p["events"] == request["events"] and
                   p["purpose"] == r["purpose"] and set(p["members"]).intersection(u["members"])]
            self.heads[program["id"]] = [o["id"] for o in old]
            fresh = all(self.times[e] > rule["time"] for e in request["events"])
            self.issued.append(deepcopy(dict(time=seq, first=u["id"], current=program, request=request,
                                             later=fresh, old=[p["ports"] for p in old])))
            self.meter["programs"] += 1
            self.meter["outputs"] += len(u["members"])
            self.meter["later_problem"] += int(fresh)
            self.meter["changed_program"] += int(all(p["ports"] != program["ports"] for p in old))

    def settle(self, args, requests):
        seq, _, event, group, cmd, _, frames, continuous, _, check = args
        if not self.declaration:
            return
        observed = measured(requests, frames, event, cmd, check, self.profile) if continuous else {}
        for c in self.literal_calls:
            rid = c["id"]
            r = self.same_scope.active[rid]
            if not continuous or not group or group in r["groups"]:
                continue
            for n in c["members"]:
                actual = ink(frames[-1], n) if r["purpose"] == "terminal" else observed.get(
                    (r["purpose"], r["rows"][0][0], n))
                if actual is not None and actual != c["expected"]:
                    r["members"] = [k for k in r["members"] if k != n]
            if not r["members"]:
                del self.same_scope.active[rid]
        for trial in self.queries:
            rid, n, role = trial["id"], trial["member"], trial["role"]
            r = self.isolated.active[rid]
            truth = None
            if continuous and group and group not in r["groups"] and group not in r["teaching"]:
                truth = ink(frames[-1], n) if role == "terminal" else observed.get((role, r["rows"][0][0], n))
            status = "unknown" if truth is None else "supported" if truth == trial["expected"] else "refuted"
            if status == "refuted":
                r["members"] = [k for k in r["members"] if k != n]
                if not r["members"]:
                    del self.isolated.active[rid]
            if truth is not None:
                for other, v in trial["alternatives"].items():
                    classification = ("absent" if v is None else "same" if v == trial["expected"]
                                      else "gained" if truth == trial["expected"]
                                      else "lost" if truth == v else "both_wrong")
                    self.meter[other+"_"+classification] += 1
            self.meter[status] += 1
            self.payout.append(dict(trial, group=group, event=event, actual=truth, status=status))

    def report(self):
        if self.declaration:
            previous = []
            for known in self.declaration["known"]:
                proof = self.live.library.methods[known]["proofs"][0]
                teachers = []
                for t in proof["examples"]:
                    row = {k: t[k] for k in ("id", "at", "scope", "events", "purpose", "ports", "failure",
                                             "rows", "target", "query", "actual")}
                    teachers.append(dict(row, **self.witnesses[t["id"]]))
                previous.append(dict(id=known, examples=teachers))
            self.declaration["predecessors"] = previous
        return dict(counts=self.meter, declaration=self.declaration, pending=len(self.pending),
                    queries=self.payout, issued=self.issued, arrivals=self.arrived)


def run(root, source, panel):
    identity, basis = materials(root, source, panel)
    results = {}
    for title in CHOSEN:
        model = Joint(basis)
        stream = replay(root, title, identity)
        before, _ = next(stream)
        model.times[before] = 21
        for step, args, packet in stream:
            model.before(args, packet)
            settled, output, _ = next(stream)
            model.after(args, settled, output)
        results[title] = model.report()
        print(title, model.meter, flush=True)
    return dict(source=SEAL, study=REPORT, rule=COMMITMENT, authority=False, games=results)


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    for field in ("root", "source", "panel", "target"):
        p.add_argument(field, type=Path)
    a = p.parse_args()
    print(bind(a.target, run(a.root, a.source, a.panel), not a.target.exists()))
