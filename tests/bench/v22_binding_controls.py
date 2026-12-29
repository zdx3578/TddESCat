"""Offline binding controls over the same visible obligations, without dispatch authority."""
from collections import Counter

from scripts.v22_generated_methods import MethodReview, Publications, table
from scripts.v22_operational import require
from scripts.v22_revision_gaps import Delayed, conflict_pairs, discriminate
from tests.bench.v22_method_ancestry import answered, demand, compare


def scan_cost(raw, request, sites, work):
    """Count the native early-stop search and compare it with exhaustive coverage."""
    remaining = pairs = conflict_pairs(request["rows"], request["target"], request["ports"])
    omit = request.get("sensors", ())
    selected = {}
    work["wide_attempts"] += 1
    while remaining:
        work["dense_columns"] += len(raw[0])-len(omit)
        covered = set()
        for index, values in enumerate(zip(*raw, strict=True), 1):
            if index in omit:
                continue
            work["wide_columns"] += 1
            support = {(i, j) for i, j in remaining if values[i] != values[j]}
            if len(support) > len(covered):
                winner, covered = index, support
                if support == remaining:
                    break
        if not covered:
            require(not sites, "reported a solution to an unresolved gap")
            return
        remaining = remaining - covered
        selected[winner] = {(i, j) for i, j in pairs if raw[i][winner-1] != raw[j][winner-1]}
    for key in reversed(list(selected)):
        if all(any(pair in hit for k, hit in selected.items() if k != key) for pair in pairs):
            del selected[key]
    require(list(selected) == sites, "short-circuit and dense image searches disagree")


def delayed_cost(library, plan, work):
    for wake in plan.get("wakes", ()):
        gap = library.delayed.gaps[wake["id"]]
        raw = [library.delayed.history[e][1] for e in gap["events"]]
        scan_cost(raw, gap, wake["positions"], work)


class Neutral(Publications):
    """Preserve the inferred admission, arity and search domain, erase only preferences."""
    def bind(self, rule, question, raw, sensors):
        steps = [dict(anchor=0, tests=[], prefer=[], postpone=[]) for _ in rule["steps"]]
        return super().bind(dict(rule, steps=steps), question, raw, sensors)


class Immediate(Publications):
    """Run unlearned extensions before the next call, including the existing image search."""
    def __init__(self):
        super().__init__(2)
        self.work = Counter()

    def repair(self, state, when, members, events, groups, dependencies, rows, target,
               purpose="terminal", parent=None, failure=None, binding=None, sensors=(), selected=None):
        known = failure["ports"] if failure else []
        if selected is None and len(set(groups)) == len(groups):
            for p in range(1, len(rows[0])):
                if p in known:
                    continue
                self.work["local_columns"] += 1
                if table(rows, target, [*known, p]) is not None:
                    selected = [*known, p]
                    break
            if selected is None:
                raw = [self.delayed.history[e][1] for e in events]
                gap = dict(rows=rows, target=target, ports=known, sensors=sensors)
                extra = discriminate(raw, gap)
                scan_cost(raw, gap, extra, self.work)
                if extra:
                    width = len(rows[0])
                    sensors = [*sensors, *extra]
                    selected = [*known, *range(width, width+len(extra))]
                    rows = [(*row, *(pixels[m-1] for m in extra))
                            for row, pixels in zip(rows, raw, strict=True)]
        return super().repair(state, when, members, events, groups, dependencies, rows, target, purpose,
                              parent, failure, binding, sensors, selected)


class AllPreimages(Delayed):
    """An optimistic direct baseline pays to keep all live demonstration frames."""
    def close(self, active, event, eligible):
        saved = self.history
        super().close(active, event, eligible)
        for reader in active.values():
            for e in reader["events"]:
                self.history[e] = saved[e]


class Concrete(Immediate):
    def __init__(self):
        super().__init__()
        self.delayed = AllPreimages()

    def admit(self, current, event, group, before, settled, site, inputs=None, verdict=None):
        current["checked"] = True


class Unrestricted(MethodReview):
    """Apply the same projection extension to *every* failed direct program."""
    def __init__(self):
        super().__init__(2)
        self.library = Concrete()

    def can_correct(self, item):
        return True


class BindingControls:
    def __init__(self, ledger):
        self.live = ledger
        self.neutral = MethodReview(3)
        self.neutral.library = Neutral(3)
        self.live.library.probe_meter = Counter()
        self.neutral.library.probe_meter = Counter()
        self.delayed = {label: Counter() for label in ("live", "neutral", "legacy", "eager", "concrete")}
        self.concrete = Unrestricted()
        self.legacy = MethodReview(2)
        self.eager = MethodReview(2)
        self.eager.library = Immediate()
        self.counts = Counter()
        self.differences = {}

    def record(self, args, live, paid, readers):
        for label, alternative in (("legacy", self.legacy), ("eager", self.eager),
                                   ("neutral", self.neutral), ("concrete", self.concrete)):
            old = dict(alternative.active)
            # Reuse pre-action image bytes before a replacement or deletion can retire them.
            gaps = dict(alternative.library.delayed.gaps)
            images = dict(alternative.library.delayed.history)
            plan, actual = alternative.simulate(*args)
            if label == "concrete":
                require(not alternative.library.methods and not actual["publications"]
                        and all(not t["method"] for t in actual["repairs"]), "published in concrete-only control")
            for wake in plan["wakes"]:
                gap = gaps[wake["id"]]
                raw = [images[e][1] for e in gap["events"]]
                scan_cost(raw, gap, wake["positions"], self.delayed[label])
            compared = answered(actual["uses"], old)
            c = self.counts
            c[label+"_obligations"] += len(compared)
            c[label+"_supported"] += sum(p == {t} for p, t in compared.values())
            c[label+"_only"] += len(compared.keys()-live.keys())
            c[label+"_only_supported"] += sum(compared[k][0] == {compared[k][1]} for k in compared.keys()-live.keys())
            c["without_"+label] += len(live.keys()-compared.keys())
            c["without_"+label+"_supported"] += sum(live[k][0] == {live[k][1]} for k in live.keys()-compared.keys())
            for k in compared.keys() & live.keys():
                insist, outcome = live[k]
                previous, observed = compared[k]
                require(observed == outcome, "control crossed a target payment")
                c[label+"_changed"] += int(insist != previous)
            for u in paid["uses"]:
                if u["status"] == "unknown" or not u["method"]:
                    continue
                r = readers[u["id"]]
                for member in u["members"]:
                    change = compare(compared, demand(r, member), u)
                    c[label+"_method_"+change] += 1
                    if r["search"]["site"]:
                        c[label+"_wide_"+change] += 1
                    if change != "same":
                        witness = dict(event=args[2], sequence=args[0], member=member, id=r["id"], scope=r["scope"],
                                       purpose=r["purpose"], ports=r["ports"], events=r["events"], search=r["search"],
                                       expected=u["expected"], actual=u["actual"])
                        self.differences.setdefault(label+"_"+change, witness)

    def report(self):
        return dict(counts=dict(self.counts), immediate_work=dict(self.eager.library.work),
                    concrete_work=dict(self.concrete.library.work),
                    live_work=dict(self.live.library.probe_meter), neutral_work=dict(self.neutral.library.probe_meter),
                    delayed_work={k: dict(v) for k, v in self.delayed.items()}, changes=self.differences)
