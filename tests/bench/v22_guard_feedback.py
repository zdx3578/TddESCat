"""Withhold exactly one failed outcome while preserving the reader's raw input history."""
from collections import Counter

from scripts.v22_generated_reads import Prefix
from scripts.v22_guard_review import GuardReview
from scripts.v22_operational import require
from tests.bench.v22_guard_absence import AbsenceReview
from tests.bench.v22_reversible_delay import Restrict


def history_at(prefix, index):
    """Reconstruct the prefix at publication, excluding its own payment."""
    require(0 <= index <= len(prefix.samples), "outside the actual prefix")
    if index == len(prefix.samples):
        return prefix
    before = prefix.samples[index]
    return Prefix(prefix.samples[:index], before.prior.reshape(-1, prefix.width), before.command)


def answer(prefix, sites):
    """Solve again on an already bound caller, including alternate tests."""
    prior, = {int(prefix.current[i-1]) for i in sites}
    values = []
    for s in prefix.samples:
        v = s.edits.get(sites[0], 0)
        require(all(s.edits.get(i, 0) == v for i in sites), "changed the caller's role")
        values.append(v)
    if not any(values):
        return dict(status="no_obligation", value=None, path=[], support=[])
    status, path, active, steps, _ = prefix.query(values)
    forecast = None
    if status == "known":
        value = values[active[0]]
        if value and value//256 != prior:
            status = "inapplicable"
        else:
            # A legal certificate exists iff each opposing row is separated
            # by an available guard which agrees on the complete active set.
            lost = {i for i, v in enumerate(values) if v != value}
            candidates = dict.fromkeys((a, b) for a, b, _ in path)
            for *_, tied in steps:
                candidates.update(dict.fromkeys(tied))
            for port in candidates:
                column = prefix.column(port)
                if column[-1] != -1 and all(column[i] == column[-1] for i in active):
                    lost = {i for i in lost if column[i] in (-1, column[-1])}
                    if not lost:
                        break
            if lost:
                status = "missing_read"
            else:
                forecast = value % 256 if value else prior
    return dict(status=status, value=forecast, path=path, support=[prefix.samples[k].event for k in active])


def suppress(prefix, sites, event):
    alternate = answer(Restrict(prefix, {event}), sites)
    require(event not in alternate["support"], "withheld outcome was reused as a label")
    return alternate


def contrast(prefix, event, sites, read):
    full = answer(prefix, sites)
    alternative = suppress(prefix, sites, event)
    values = [s.edits.get(sites[0], 0) for s in prefix.samples]
    steps = prefix.query(values)[3]
    proof = next((q for q in prefix.repairs(steps, values, sites) if q["id"] == read["id"]), None)
    require(proof and proof["conflict"] == read["conflict"] and event in proof["conflict"] and
            read["port"] == proof["added"], "different or unissued repair")
    return {"with": full, "without": alternative, "kept_port": read["port"] in [p[:2] for p in alternative["path"]]}


def intervention(prefix, event, sites, read, published):
    """Withhold the same label at first publication and before the later call."""
    current = contrast(prefix, event, sites, read)
    previous = published.get(read["id"])
    issued = current
    if previous is not None:
        start = next((i for i, s in enumerate(prefix.samples) if s.event == previous["event"]), None)
        require(start is not None and prefix.samples[start].before == previous["before"], "unavailable first use")
        issued = contrast(history_at(prefix, start), event, sites, read)
    return dict(program=read["id"], port=read["port"], conflict=read["conflict"],
                publication=previous, at_issue=issued, at_use=current)


def requests(prefix, old, part, published):
    added = [r for r in part["added"] if r["primary"]]
    if not added:
        return None
    sites = part["sites"]
    variants = [intervention(prefix, old["event"], sites, r, published) for r in added]
    original = variants[0]["at_use"]
    require(original["with"]["value"] == part["value"] and
            all(q["at_use"]["without"] == original["without"] for q in variants),
            "unbound current outcome or inconsistent substitution")
    failure = dict(zip(old["sites"], old["actual"], strict=True))
    return dict(failure=old["event"], old_step=old["step"], old_seal=old["seal"], kind=old["kind"],
                old=old["value"], failed=[i for i in sites if failure[i] != old["value"]],
                role=part["id"], sites=sites, variants=variants)


def evaluate(trial, actual, counts):
    """Count each distinct response role once, separately from its repair ports."""
    variants = trial["variants"]
    earlier = [v for v in variants if v["publication"]]
    affected = [v for v in earlier if not v["at_issue"]["kept_port"]]
    observed = [int(actual[k-1]) for k in trial["sites"]]
    full = variants[0]["at_use"]["with"]["value"]
    alternate = variants[0]["at_use"]["without"]["value"]
    change = "absent" if alternate is None else "same" if alternate == full else "different"
    failed = set(trial["failed"])
    corrected = [k for k in trial["sites"] if k in failed and int(actual[k-1]) == full != trial["old"]]
    strict = bool(affected and corrected and change != "same")
    trial.update(status=change, observed=observed, fixed=corrected, strict=strict)
    counts.update(roles=1, ports=len(variants), already_published=len(earlier), missing_at_issue=len(affected),
                  strict=int(strict), strict_members=len(corrected) if strict else 0)
    counts[change] += 1
    counts[change+"_members"] += len(observed)
    counts[change+"_right"] += observed.count(full)
    if change == "different":
        counts["different_original_wrong"] += observed.count(alternate)
    if strict:
        counts["strict_"+change] += 1
        counts["strict_"+change+"_fixed"] += len(corrected)


class Delivery(GuardReview):
    """Reopen the checked history. No current payment is read during prepare."""
    def __init__(self):
        super().__init__()
        self.gaps = AbsenceReview()
        self.published = {}
        self.effects = {kind: Counter() for kind in ("split", "uniform")}
        self.targets = []
        self.extra = None

    def reset(self):
        super().reset()
        self.gaps.expire()

    def prepare(self, before, prior, command, issue, **context):
        prior_length = len(self.samples)
        super().prepare(before, prior, command, issue, **context)
        if issue is None:
            return
        if prior_length > len(self.samples):
            self.gaps.expire()
        _, _, frame, _, _ = self.pending
        prefix = Prefix(self.samples, frame, command)
        self.gaps.prepare(prefix, issue, len(self.seen)+1)
        self.targets = []
        for trial in self.objects.plan["revisits"]:
            if not trial["overlap"] or None in trial["predicted"]:
                continue
            for part in trial["parts"]:
                claim = requests(prefix, trial["failure"], part, self.published)
                if claim:
                    self.targets.append(claim)

    def settle(self, event, data, result, boundary):
        issue = self.pending[1]
        report = super().settle(event, data, result, boundary)
        self.extra = {k: report[k] for k in ("event", "step", "before", "command")}
        if issue is None:
            return report
        active = boundary == "continuous"
        sample = self.samples[-1] if active else None
        uses = self.gaps.settle(event, sample)
        self.extra.update(seal=report["seal"], unanswered=uses, responses=self.targets)
        if not active:
            for trial in self.targets:
                trial["status"] = "boundary"
                self.effects[trial["kind"]]["boundary"] += 1
            return report
        announced = [p for p in issue["repairs"] if p["id"] not in self.published]
        require(announced == result["repairs"], "a positive repair was missing or late")
        for p in announced:
            self.published[p["id"]] = {k: report[k] for k in ("event", "step", "before", "command", "seal")}
        for claim in self.targets:
            for v in claim["variants"]:
                first = self.published[v["program"]]
                require(claim["old_step"] < first["step"] <= report["step"] and
                        (v["publication"] is not None) == (first["step"] < report["step"]), "misdated activation")
            evaluate(claim, sample.windows[-1], self.effects[claim["kind"]])
        return report

    def detail(self):
        return dict(effects=self.effects, unanswered=self.gaps.finish(), published=len(self.published))
