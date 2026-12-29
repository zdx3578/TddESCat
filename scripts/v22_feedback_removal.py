"""Check the effect of suppressing one notification on an already settled prefix.

Withdraw the invalid reader in both histories, and give both histories the
same commands. Only the first refutation of one reader per observed purpose
and origin is muted. The branch may still infer or re-prove any alternative.
"""
from collections import Counter
from copy import deepcopy

from scripts.v22_generated_methods import MethodReview
from scripts.v22_operational import digest, require
from tests.bench.v22_method_ancestry import answered, demand


def contrast(actual, alternative, issued):
    if alternative is None:
        return "unknown" if issued else "missing"
    possibilities, truth = alternative
    require(issued and possibilities and truth == actual["actual"], "different or unpaid alternative")
    if len(possibilities) > 1:
        return "competing"
    return "substitute" if actual["expected"] in possibilities else "different"


class Muted(MethodReview):
    def can_correct(self, item):
        if item["id"] == self.blocked:
            require(super().can_correct(item), "ineligible feedback removal")
            self.notices += 1
            return False
        return super().can_correct(item)


class Experiment:
    def __init__(self, original, reader, paid, plan):
        self.model = Muted(original.version)
        self.model.__dict__.update(deepcopy(vars(original)))
        self.model.blocked = reader["id"]
        self.model.notices = 0
        withdrawn = [r for r in paid["withdrawn"] if r["cause"] == "refutation" and r["id"] == reader["id"]]
        require(len(withdrawn) == 1 and withdrawn[0]["members"], "missing initial withdrawal")
        self.record = dict(sequence=plan["sequence"], confirmation=paid["group"], event=paid["event"],
                           reader=reader["id"], binding=reader["binding"], purpose=reader["purpose"],
                           origin=reader["origin"], method=reader["method"], command=list(plan["command"]),
                           withdrawn=deepcopy(withdrawn[0]), sealed=plan["seal"], revisions=[], later=[])
        self.pending = {}
        self.retired = set()
        self.current = None

    def replay(self, args, plan, paid):
        active = dict(self.model.active)
        alternative, outcome = self.model.simulate(*args)
        require(alternative["command"] == plan["command"] and alternative["before"] == plan["before"]
                and alternative["sequence"] == plan["sequence"] and outcome["event"] == paid["event"]
                and outcome["group"] == paid["group"], "changed feedback prefix")
        if self.model.blocked is not None:
            # Validate the actual receipt before comparing the changed revision.
            require(alternative == plan and outcome["uses"] == paid["uses"]
                    and self.record["withdrawn"] in outcome["withdrawn"] and self.model.notices,
                    "suppression altered original observations, uses or withdrawal")
            self.record.update(suppressed=self.model.notices, normal=digest(paid["repairs"]),
                               muted=digest(outcome["repairs"]))
            self.model.blocked = None
        self.current = (alternative["sequence"], outcome["event"], outcome["group"])
        self.proposed = {demand(active[c["id"]], n) for c in alternative["calls"] for n in c["members"]}
        self.actual = answered(outcome["uses"], active)

    def register(self, key, witness, readers):
        evidence = self.record
        require(key not in self.pending and key == (witness["reader"], witness["member"])
                and key[1] in evidence["withdrawn"]["members"] and witness["original"] == evidence["reader"]
                and witness["failure"] == evidence["event"] and witness["released"] >= evidence["sequence"]
                and witness["purpose"] == evidence["purpose"] and witness["binding"] == evidence["binding"],
                "substituted feedback client or correction")
        self.pending[key] = demand(readers[key[0]], key[1])
        other = self.model.active.get(key[0])
        evidence["revisions"].append(dict(reader=key[0], member=key[1], sequence=witness["released"],
                                          method=witness["replacement_method"],
                                          also_revised=other is not None and key[1] in other["members"]))

    def consume(self, key, payment):
        question = self.pending.pop(key)
        require(self.current == (payment["sequence"], payment["event"], payment["group"])
                and payment["group"] != self.record["confirmation"]
                and payment["event"] != self.record["event"] and payment["sequence"] > payment["released"]
                and payment["reader"] == key[0] and payment["member"] == key[1],
                "lost independent payment after feedback")
        other = self.actual.get(question)
        state = contrast(payment, other, question in self.proposed)
        compared = dict(status=state, alternate=[] if other is None else sorted(other[0]),
                        **{k: payment[k] for k in ("sequence", "event", "group", "reader", "member",
                                                   "expected", "actual", "command", "recovered")})
        self.record["later"].append(compared)
        return state

    def report(self):
        r = self.record
        require(len(r["revisions"]) == len(self.retired)+len(self.pending)+len(r["later"]),
                "lost or repeated feedback result")
        return dict(r, waiting=sorted(self.pending), retired=sorted(self.retired))


class FeedbackRemoval:
    """Create trials before looking at any later use or whether a repair works."""
    def __init__(self):
        self.trials = {}
        self.by_event = {}
        self.open = {}

    def advance(self, before, args, plan, paid):
        for use in paid["uses"]:
            if use["status"] != "refuted":
                continue
            reader = before.active[use["id"]]
            category = reader["purpose"], reader["origin"]
            if category in self.trials or not before.can_correct(reader):
                continue
            trial = self.trials[category] = Experiment(before, reader, paid, plan)
            self.by_event[paid["event"], reader["id"]] = trial
        for trial in self.trials.values():
            trial.replay(args, plan, paid)

    def corrected(self, witness, readers):
        trial = self.by_event.get((witness["failure"], witness["original"]))
        if trial is None:
            return
        key = witness["reader"], witness["member"]
        require(key not in self.open, "duplicate notification")
        trial.register(key, witness, readers)
        self.open[key] = trial

    def settled(self, key, payment):
        trial = self.open.pop(key, None)
        return trial.consume(key, payment) if trial else None

    def retired(self, key):
        trial = self.open.pop(key, None)
        if trial:
            del trial.pending[key]
            trial.retired.add(key)

    def report(self):
        rows = [t.report() for t in self.trials.values()]
        counts = Counter(blocked=len(rows), suppressed=sum(t["suppressed"] for t in rows),
                         waiting=len(self.open), retired=sum(len(t["retired"]) for t in rows),
                         revised=sum(len(t["revisions"]) for t in rows), answered=sum(len(t["later"]) for t in rows))
        for item in rows:
            for row in item["later"]:
                state = row["status"]
                result = "_supported" if row["actual"] == row["expected"] else "_refuted"
                counts[state] += 1
                counts[state+result] += 1
                counts["answered"+result] += 1
                if row["recovered"]:
                    counts[state+"_prior_input"] += 1
                if len(row["alternate"]) == 1:
                    suffix = "_supported" if row["alternate"][0] == row["actual"] else "_refuted"
                    counts["alternative"+suffix] += 1
        require(counts["answered_supported"]+counts["answered_refuted"] == counts["answered"]
                and counts["alternative_supported"]+counts["alternative_refuted"]
                == counts["different"]+counts["substitute"], "lost a comparable alternative")
        require(counts["waiting"] == sum(len(t["waiting"]) for t in rows)
                and counts["answered"]+counts["waiting"]+counts["retired"] == counts["revised"],
                "incomplete first-notification history")
        return dict(counts=counts, experiments=rows)


def linked_notice(payment, experiments):
    """Return only the original notification and the exact later comparison."""
    state = payment.get("notification")
    if state is None:
        return None
    matched = [r for r in experiments if r["event"] == payment["failure"] and r["reader"] == payment["original"]]
    require(len(matched) == 1, "missing or duplicate notice")
    r = matched[0]
    require(r["method"] == payment["method"] and r["binding"] == payment["binding"]
            and r["purpose"] == payment["purpose"] and r["confirmation"] in payment["groups"]
            and r["confirmation"] != payment["group"] and r["suppressed"] > 0
            and r["withdrawn"]["cause"] == "refutation" and r["withdrawn"]["id"] == r["reader"]
            and payment["member"] in r["withdrawn"]["members"], "unbound notification")
    rows = [[x for x in r[k] if x["reader"] == payment["reader"] and x["member"] == payment["member"]]
            for k in ("revisions", "later")]
    require(all(len(row) == 1 for row in rows), "missing or duplicate notification replay")
    revision, later = (row[0] for row in rows)
    require(r["sequence"] <= revision["sequence"] == payment["released"] < later["sequence"]
            and revision["method"] == payment["replacement_method"] and later["status"] == state
            and all(later[k] == payment[k] for k in ("expected", "actual", "sequence", "event", "group",
                                                     "recovered", "command")), "swapped correction or repayment")
    other = later["alternate"]
    require(other == sorted(set(other)) and state == contrast(payment, (set(other), later["actual"]) if other else None,
                                                             state != "missing"), "changed alternative")
    detail = {k: v for k, v in r.items() if k not in {"later", "revisions", "waiting", "retired"}}
    return dict(detail, revision=revision, payment=later)
