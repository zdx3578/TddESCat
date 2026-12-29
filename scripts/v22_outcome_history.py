"""Score empirical response distributions on strictly later paid observations.

Only the auditor consumes these scores. A change across segments is a reason
to compare observations, never a causal finding or an instruction to act.
"""
from collections import Counter, defaultdict
from fractions import Fraction

from scripts.v22_object_history import classify_law
from scripts.v22_operational import digest, require

ZERO = (Fraction(),)*3


def normalize(values):
    mass = sum(values)
    require(mass > 0 and all(v >= 0 for v in values), "empty outcome distribution")
    return tuple(Fraction(v, mass) for v in values)


def plus(left, right):
    return tuple(a+b for a, b in zip(left, right, strict=True))


def loss(prior, observed):
    """Mean multiclass Brier score for a uniformly drawn position."""
    require(sum(prior) == sum(observed) == 1, "incomplete outcome mass")
    return 1+sum(p*(p-2*y) for p, y in zip(prior, observed, strict=True))


class Estimate:
    def __init__(self):
        self.total = ZERO
        self.sources = 0
        self.seal = None
        self.event = None
        self.first_segment = None

    def accept(self, row, values):
        self.total = plus(self.total, values)
        self.sources += 1
        self.event = row["event"]
        if self.first_segment is None:
            self.first_segment = row["segment"]
        self.seal = digest([self.seal, self.event, row["prefix"], list(map(str, values))])


class Context:
    """Keep a frozen earlier sample separate from all subsequent observations."""
    def __init__(self):
        self.current = None
        self.earlier = [0]*3
        self.recent = [0]*3
        self.last = None
        self.previous = None

    def compare(self, row, outcome):
        if row["segment"] != self.current:
            self.earlier = list(plus(self.earlier, self.recent))
            self.recent = [0]*3
            self.previous = self.last
            self.current = row["segment"]
        if not self.previous:
            status = "changed_design"
        elif outcome == 2 or not sum(self.earlier[:2]):
            status = "unknown"
        else:
            status = "in_support" if self.earlier[outcome] else "counterexample"
        contrast = dict(status=status, before=self.earlier.copy(), recent=self.recent.copy(),
                        prior_event=self.previous)
        self.recent[outcome] += 1
        self.last = row["event"]
        return contrast


def grouped(rows, uses, proofs):
    """Independently bind the learned projection to the legal earlier inputs."""
    if not uses:
        return {}
    events = {}
    prefixes = set()
    segment = -1
    for step, row in enumerate(rows, 1):
        require(step == row["step"] and row["event"] not in events and row["prefix"]
                and row["prefix"] not in prefixes and type(row.get("segment")) is int
                and row["segment"] >= max(0, segment), "invalid outcome timeline")
        prefixes.add(row["prefix"])
        events[row["event"]] = row
        segment = row["segment"]
    result = defaultdict(lambda: defaultdict(dict))
    suppliers = set()
    for use in uses:
        event = use["event"]
        require(event in events and use["fixed_target"] in proofs, "unpaid occurrence")
        row, proof = events[event], proofs[use["fixed_target"]]
        receipt = (event, use["supplier"])
        require(receipt not in suppliers and (use["hit"] is None or type(use["hit"]) is bool)
                and all(row[k] == use[k] for k in ("step", "segment", "action"))
                and row["progress"][0] == use["level"] and proof["version"] == use["program"],
                "unbound response")
        suppliers.add(receipt)
        support = proof["support"]
        require(all(ref in events and events[ref]["step"] < row["step"] for ref in support),
                "nonhistorical outcome support")
        previous = events[row["before"]]["action"][0] if row["before"] in support else 0
        law = classify_law(use, previous)
        require(law == use["law"], "incorrect response identity")
        position = tuple(use["origin"])
        value = 2 if use["hit"] is None else int(not use["hit"])
        outcome, programs = result[event][law].setdefault(position, (value, set()))
        require(outcome == value, "inconsistent aliases")
        programs.add(use["program"])
    return result


def review(rows, uses, proofs):
    data = grouped(rows, uses, proofs)
    pooled, estimates = Estimate(), defaultdict(Estimate)
    contexts, buckets = defaultdict(Context), {}
    counts = Counter(positions=0, aliases=0, priced=0, unknown=0)
    forecasts, contrasts = [], []
    total = baseline = Fraction()
    for row in rows:
        event = row["event"]
        if event not in data:
            continue
        segment = row["segment"]
        grouped_values = ZERO
        # Every law consumes the same frozen baseline. An event contributes
        # one mass per law regardless of the number of producing programs.
        for law, positions in sorted(data[event].items()):
            c = Counter(v[0] for v in positions.values())
            counts.update(positions=len(positions), unknown=c[2], law_events=1)
            observed = normalize([c[i] for i in range(3)])
            grouped_values = plus(grouped_values, observed)
            estimate = estimates[law]
            witness = dict(event=event, step=row["step"], prefix=row["prefix"], segment=segment, law=law)
            if estimate.sources:
                prior, common = normalize(estimate.total), normalize(pooled.total)
                plan = dict(witness, sources=estimate.sources, prior_event=estimate.event, seal=estimate.seal,
                            prior=list(map(str, prior)), pooled=list(map(str, common)), pooled_seal=pooled.seal)
                score, other = loss(prior, observed), loss(common, observed)
                counts.update(priced=1, different_pooled=int(prior != common))
                total += score
                baseline += other
                forecasts.append(dict(plan=plan, outcome=list(map(str, observed)),
                                      loss=str(score), pooled_loss=str(other)))
                n, actual = buckets.get(prior, (0, ZERO))
                buckets[prior] = n+1, plus(actual, observed)
            for origin, (value, programs) in sorted(positions.items()):
                # Program, origin, command, selection source and level are
                # excluded from the pooled comparison and restored here.
                design = (law, origin, tuple(row["action"]), row["progress"][0], row["source"], tuple(sorted(programs)))
                context = contexts[design]
                earlier = estimate.sources and estimate.first_segment < segment
                assessment = context.compare(row, value)
                if earlier:
                    counts["across_"+assessment["status"]] += 1
                    contrasts.append(dict(witness, design=digest(design), origin=list(origin),
                                          command=row["action"], outcome=value, **assessment))
            estimate.accept(row, observed)
        pooled.accept(row, normalize(grouped_values))
    counts["aliases"] = len(uses)-counts["positions"]
    bins = [dict(prior=list(map(str, prior)), events=n, actual=list(map(str, normalize(actual))))
            for prior, (n, actual) in sorted(buckets.items())]
    n = len(forecasts)
    require(n == sum(b["events"] for b in bins) == counts["priced"] and counts["aliases"] >= 0,
            "missing response history")
    return dict(counts=counts, forecasts=forecasts, contrasts=contrasts, bins=bins,
                labels=["hit", "missed", "unknown"], mean_loss=str(total/n) if n else None,
                mean_pooled_loss=str(baseline/n) if n else None, causal_authority=False, control_authority=False)
