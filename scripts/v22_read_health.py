"""Read-only attribution on verified read-generator transactions and their original receipts."""
from collections import Counter, defaultdict

from scripts.v21_effect_invention import require
from scripts.v22_health import History, rate


class ReadHealth:
    """One instance per attempt. Only a verified ReadGenerationAudit.last may enter here."""

    def __init__(self):
        self.steps = []
        self.seen = set()
        self.counts = Counter()
        self.grants = {}
        self.windows = []
        self.first = {}
        self.order = 0
        self.game = None
        self.reset()

    def reset(self):
        self.segment = self.previous = None
        self.roots = set()
        self.series = defaultdict(lambda: History(5))

    def compare(self, step):
        sample = step["sample"]
        key = sample["proof"]
        work = sample["work"]
        status = work["status"]
        self.counts[status] += 1
        if work["savings"] is None:
            return
        self.counts["comparable"] += 1
        for k, v in work["savings"].items():
            self.counts[k + "_saved"] += v
        if status == "regressed":
            self.first.setdefault(key, dict(event=step["event"], command=step["command"], root=sample["root"],
                                            segment=step["segment"], **work))
        current = self.series[key].update(sample["order"], status != "regressed")
        step["stability"] = current
        worsening = current["trend"] == "worsening_twice"
        self.counts["worsening"] += worsening
        if current["trials"] % 5 == 0:
            self.windows.append(dict(segment=step["segment"], grant=key, end=step["event"],
                                     failures=current["failures_latest_first"][0], worsening=worsening))

    def accept(self, event, previous, sample, *, boundary=False):
        game = previous[1]["game_id"]
        before = event["before_ref"]
        ref = event["event_id"]
        require(ref not in self.seen and game == (self.game or game) and before == previous[0]["event_id"]
                and (self.previous is None or self.previous == before), "Unbound read health prefix")
        self.game = game
        self.segment = self.segment or before
        step = dict(event=ref, command=event["command_ref"], action=event["action"], before=before,
                    decision=(event.get("dispatch") or {}).get("decision_sha256"),
                    segment=self.segment, sample=sample)
        if sample is None:
            step["status"] = "boundary" if boundary else "insufficient_history"
        else:
            require(not boundary and sample["event"] == ref and sample["before"] == before
                    and sample["order"] == self.order+1
                    and set(sample["reasons"]) == self.grants.keys(), "Unbound read health receipt")
            self.order += 1
            step["status"] = sample["status"]
            self.roots.add(sample["root"])
            self.counts["transactions"] += 1
            self.counts["question_events"] += int(bool(sample["questions"]))
            assessment = sample["opportunity"]
            if assessment is not None:
                self.counts["assessed"] += 1
                self.counts["opportunities"] += int(assessment["witness"] is not None)
            reasons = sample["reasons"]
            used = [k for k, v in reasons.items() if v == "used"]
            require(used == ([sample["proof"]] if sample["work"] else []), "Unmatched read health grant")
            for key, reason in reasons.items():
                grant = self.grants[key]
                grant["reasons"][reason] += 1
                if reason in ("used", "lower_priority"):
                    grant["eligible"] += 1
            if used:
                self.counts["used"] += 1
                grant = self.grants[used[0]]
                # The program may be transferable. Its earlier episode cannot
                # earn local revision credit without its own complete proof.
                step["local_reuse"] = grant["local"] and grant["segment"] == self.segment
                self.counts["local_reuse"] += step["local_reuse"]
                self.compare(step)
            new = sample["publication"]
            if new:
                prior = sample["proof"]
                require(new not in self.grants, "Duplicate read publication")
                local = set(sample["roots"]) <= self.roots and (not prior or
                        self.grants[prior]["local"] and self.grants[prior]["segment"] == self.segment)
                self.grants[new] = dict(event=ref, prior=prior, segment=self.segment, local=local,
                                        eligible=0, reasons=Counter())
        self.seen.add(ref)
        self.previous = ref
        self.steps.append(step)

    def report(self):
        counts = self.counts
        ratios = dict(
            changeable=rate(counts["opportunities"], counts["assessed"]),
            # A later query can be unavailable through an overlap or withdrawal.
            activated=rate(counts["used"], counts["question_events"]),
            improved=rate(counts["reduced"], counts["comparable"]),
            degraded=rate(counts["regressed"], counts["comparable"]),
            consumed=rate(sum(g["reasons"]["used"] > 0 for g in self.grants.values()), len(self.grants)))
        return dict(game=self.game, events=self.steps, counts=dict(counts), grants=self.grants, ratios=ratios,
                    windows=self.windows, first_regression=self.first)
