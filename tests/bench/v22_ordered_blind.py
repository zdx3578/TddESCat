"""Fresh obligations only. Preserve basic operations and all historical payments."""
from collections import Counter
from copy import deepcopy

from scripts.v22_method_clients import clients
from scripts.v22_operational import digest, require
from scripts.v22_ordered_revisions import apply_generator, constraints, generator, integrated
from scripts.v22_revision_study import withdrawn_copy
from scripts.v22_visible_maps import visible_view
from tests.bench.check_effect_confirmation import changed
from tests.bench.v22_ordered_effects import Audit


def independence(event, decision, check, prior, data):
    """Mirror the dispatcher's rule on the old protocol, including unchanged probes."""
    controlled = (decision.get("effect_comparison") or {}).get("stage") == "one_condition"
    allowed = event["action"]["id"] not in (0, 7) and (changed(prior, data) or data.get("full_reset") or controlled)
    repeat = decision.get("repeat_confirmation")
    group = repeat["group"] if repeat else event["event_id"] if allowed else None
    claims = [check[owner][key] for owner, key in (("source_independence", "group"),
              ("coverage", "confirmation_group")) if owner in check]
    require(claims and all(c == group for c in claims), "missing or inconsistent public group")
    return group


def preconditions(sources, problem, events):
    """Never upgrade a withheld earlier target to a later, previously unseen one."""
    require(len(sources) == 2 and len({s["purpose"] for s in (*sources, problem)}) == 3,
            "expected independent purposes")
    claimed = set()
    for s in (*sources, problem):
        require(s["roots"] and not claimed.intersection(s["roots"]) and
                all(events[e]*2 < s["at"] for e in s["roots"]), "aliased or later evidence")
        claimed.update(s["roots"])
    last = max(s["at"] for s in sources)
    return dict(prior_failure=last < problem["at"]-1,
                prior_problem=last < 2*min(events[e] for e in problem["roots"]))


def strict_verdict(item):
    """An even match against a cached, equally expressive direct scan is not a gain."""
    return (all(item[k] for k in ("prior_problem", "prior_failure", "distinct_row", "new_context", "erased",
                                  "prepublished")) and not item["denied"] and not item["probe"] and
            item["status"] == "supported" and item["closure"] != item["expected"])


def answer(plan, n):
    votes = {c["members"][0]: c["expected"] for c in integrated(plan)["calls"]}
    votes.update((c["member"], c["expected"]) for c in plan["ordered"]["choices"])
    return votes.get(n)


class Blind(Audit):
    """Independent per-use counterfactuals evaluated before any current settlement."""
    def __init__(self, known=()):
        super().__init__()
        self.known = set(known)
        self.previously_seen = set()
        self.contexts = set()
        self.proofs = []
        self.publications = {}
        self.prior_samples = set()

    def predict(self, seq, before, cmd, image, ticket):
        ledger = self.live
        operands = clients(ticket, before, cmd, image, bounded=True)
        inputs = seq, before, cmd, image, *operands
        plan = ledger.forecast(*inputs)
        ready = ledger.previous and ledger.previous["event"] == before and ledger.sequence+1 == seq and cmd[0] not in (0, 7)
        profile = operands[-1]
        view = visible_view(profile, cmd, ledger.previous["command"], len(image)*len(image[0])) if ready else None
        samples = {}
        context = digest((image, cmd))
        for item in [*plan["ordered"]["probes"], *plan["ordered"]["choices"]]:
            job = item["request"]
            n = item["member"]
            t = ledger.ordered.active[job]
            problem = ledger.ordered.requests[job]
            sources = [next(w for w in ledger.ordered.witnesses if w["scope"] == scope)
                       for scope in t["method"]["sources"]]
            timing = preconditions(sources, problem, self.events)
            learned = generator(*sources)
            recovered = apply_generator(learned, constraints(problem))
            require(recovered == t["claim"]["program"] and t["method"]["at"] < seq*2 and
                    all(w["at"] <= t["method"]["at"] for w in sources), "different blind construction")
            branch, banned = withdrawn_copy(ledger, problem["parent"])
            branches = dict(ancestor=branch.forecast(*inputs))
            unrestricted = deepcopy(ledger)
            for key, trial in list(unrestricted.ordered.active.items()):
                if trial["method"]["body"] == learned:
                    del unrestricted.ordered.active[key]
            branches["equivalent"] = unrestricted.forecast(*inputs)
            roots = {f"source_{j}": src["test"] for j, src in enumerate(sources)}
            roots["failure"] = problem["event"]
            if t["paid"]:
                roots["proof"] = t["proof"]["event"]
            for label, root in roots.items():
                other = deepcopy(ledger)
                other.ordered.activate(seq*2, {root})
                branches[label] = other.forecast(*inputs)
            require(all(not any(x["id"] == item["id"] for field in ("probes", "choices")
                                for x in branch["ordered"][field]) for branch in branches.values()),
                    "revoked order answer remains callable")
            if t["paid"]:
                require(any(x["id"] == t["trial"] for x in branches["proof"]["ordered"]["probes"]),
                        "lost retest after removing only authorization")
            alternatives = {k: answer(b, n) for k, b in branches.items()}
            row = view["row"]
            distinct = (digest(row) not in self.previously_seen and row not in problem["question"]["rows"]
                        and row not in problem["operands"] and
                        all(row not in s["rows"] and row != s["query"] for s in sources))
            samples[item["id"]] = dict(item, sequence=seq, before=before, command=cmd, **timing,
                prepublished=self.publications.get(problem["parent"], seq) < problem["at"]//2,
                denied=problem["denied"], distinct_row=distinct, new_context=context not in self.known,
                new_value=(n, item["expected"]) not in self.prior_samples, context=context, row=row,
                sources=[s["scope"] for s in sources], proved_at=[s["at"]//2 for s in sources],
                triggered_at=problem["at"]//2, derived_at=t["method"]["at"]//2,
                probe_at=t["proof"]["at"]//2 if t["paid"] else None, removed=banned, alternatives=alternatives,
                erased=all(alternatives[k] != item["expected"] for k in ("ancestor", "equivalent")))
        return plan, samples, context, view

    def observe(self, args, pair=None):
        seq, before, event, group, cmd, image, _, _, ticket, check = args
        self.events.setdefault(before, seq-1)
        plan, samples, context, view = self.predict(seq, before, cmd, image, ticket)
        if pair:
            require(plan == pair[0] and type(plan["version"]) is int and plan["version"] == 7,
                    "wrong issue on blinded prefix")
        if group is not None:
            self.events.setdefault(group, seq)
        start = len(self.evidence)
        super().observe(args, pair)
        self.known.add(context)
        self.contexts.add(context)
        if view:
            self.previously_seen.add(digest(view["row"]))
        for name in self.live.library.methods:
            self.publications.setdefault(name, seq)
        for r in self.evidence[start:]:
            if "call" not in r:
                continue
            c = r["call"]
            direct = r["answers"]["closure"]
            row = dict(samples.pop(c["id"]), probe=c["probe"], status=c["status"], actual=c["actual"],
                       closure=direct[0] if direct else None, event=event, group=group, answers=r["answers"])
            row.update(strict=strict_verdict(row))
            self.proofs.append(row)
        require(not samples, "missing prospective order test")
        c = check.get("capability", {})
        if c.get("status") == "settled":
            self.prior_samples.update(enumerate(c["values"]["totals"], 1))

    def report(self):
        result = super().report()
        result["observations"] = self.proofs
        result["contexts"] = sorted(self.contexts)
        result["strict"] = Counter(k for row in self.proofs if not row["probe"]
                                   for k in ("prior_failure", "prior_problem", "distinct_row", "new_context",
                                             "new_value", "erased", "prepublished", "denied", "strict") if row[k])
        return result
