"""Offline binding controls over the same visible obligations, without dispatch authority."""
from collections import Counter

from scripts.v22_generated_methods import MethodReview, Publications, observed_row, project, table
from scripts.v22_method_clients import clients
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
    def __init__(self, version=2):
        super().__init__(version)
        self.library = Concrete()

    def can_correct(self, item):
        return True


class BindingControls:
    def __init__(self, ledger):
        self.live = ledger
        self.neutral = MethodReview(ledger.version)
        self.neutral.library = Neutral(ledger.version)
        self.live.library.probe_meter = Counter()
        self.neutral.library.probe_meter = Counter()
        self.delayed = {k: Counter() for k in ("live", "direct", "neutral", "legacy", "eager", "concrete")}
        version = ledger.version if ledger.version >= 4 else 2
        self.concrete = Unrestricted(version)
        self.legacy = MethodReview(ledger.version-1)
        self.legacy.library.probe_meter = Counter()
        self.eager = MethodReview(version)
        self.eager.library = Immediate()
        if version >= 4:
            self.eager.library.delayed = AllPreimages()
        self.counts = Counter()
        self.differences = {}
        self.match = None

    def record(self, args, live, paid, readers):
        for label, alternative in (("legacy", self.legacy), ("eager", self.eager),
                                   ("neutral", self.neutral), ("concrete", self.concrete)):
            old = dict(alternative.active)
            prior_frame = alternative.previous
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
            if label == "neutral":
                self.match = compared
            c = self.counts
            if self.live.version >= 4:
                c[label+"_proposed"] += sum(len(t["members"]) for t in plan["calls"])
                c[label+"_unknown"] += plan["unknown"]
                c[label+"_shadowed"] += plan.get("skipped", 0)
                c[label+"_competing"] += sum(len(p) > 1 for p, _ in compared.values())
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
                if self.live.version >= 4 and insist != previous:
                    c[label+("_improved" if insist == {outcome} else "_lost" if previous == {outcome}
                            else "_both_wrong")] += 1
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
                        if label == "neutral" and self.live.version >= 4 and r["changed"] and not r["search"]["site"]:
                            # Change only the selected argument on the identical local conflict.
                            # Use the real visible input, not the prediction or any new verdict.
                            retained = (r["failure"] or {}).get("ports", [])
                            plain = next(([*retained, pos] for pos in range(1, len(r["rows"][0]))
                                if pos not in retained and table(r["rows"], r["target"], [*retained, pos]) is not None), None)
                            if plain is not None:
                                _, profile = clients(args[8], args[1], args[4], args[5])
                                query = observed_row(args[5], member, args[4], prior_frame["command"], r, profile)
                                original = table(r["rows"], r["target"], r["ports"])[project(query, r["ports"])]
                                other = table(r["rows"], r["target"], plain).get(project(query, plain))
                                require(original == u["expected"], "changed forecast on the same input")
                                if other != original:
                                    sign = "right" if original == u["actual"] else "wrong"
                                    c["local_change_"+sign] += 1
                                    witness.update(local_control=dict(ports=plain, query=query, expected=other,
                                        rows=r["rows"], target=r["target"], generation=r["generation"]))
                        self.differences.setdefault(label+"_"+change, witness)

    def report(self):
        return dict(counts=dict(self.counts), immediate_work=dict(self.eager.library.work),
                    concrete_work=dict(self.concrete.library.work), legacy_work=dict(self.legacy.library.probe_meter),
                    live_work=dict(self.live.library.probe_meter), neutral_work=dict(self.neutral.library.probe_meter),
                    delayed_work={k: dict(v) for k, v in self.delayed.items()}, changes=self.differences)
