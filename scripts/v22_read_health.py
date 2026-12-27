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


def measured_methods(audit):
    """Join the generator's actual applications to unique action receipts, after independent replay."""
    from scripts.v22_health import identity

    report = audit.read_health.report()
    comparisons = audit.reader.comparisons()
    published = {p["definition"]: p for p in comparisons["publications"]}
    require(list(report["grants"]) == list(published) and len(published) == len(comparisons["publications"]),
            "Missing read publication")
    for row in report["events"]:
        current = row["sample"]
        if current and current["publication"]:
            g = published.get(current["publication"])
            require(g and g["through"] == current["order"] and g["prior"] == current["proof"]
                    and g["parent"] == current["program"] and g["roots"] == current["roots"],
                    "Detached generation publication")
    paid = [row for row in report["events"] if (row["sample"] or {}).get("work")]
    requests = 0
    require(len(paid) == len(comparisons["applications"]), "Missing read application")
    for row, actual in zip(paid, comparisons["applications"], strict=True):
        sample = row["sample"]
        g = published.get(sample["proof"])
        require(g and g["through"] < sample["order"] and g["parent"] == sample["parent"] == actual["before"]
                and g["child"] == actual["after"] and sample["root"] not in g["roots"]
                and row["event"] == actual["event"] == sample["event"]
                and row["before"] == sample["before"]
                and sample["root"] == actual["root"] and sample["order"] == actual["order"]
                and sample["proof"] == actual["grant"] and sample["program"] == actual["after"]
                and len(actual["pairs"]) == sample["questions"], "Mixed read application, price or grant")
        requests += sample["questions"]
    require(requests == comparisons["charged"], "Missing paid read question")
    return dict(**report, version=1, prices=identity(comparisons), charged=requests,
                speed_gain=None, control_gain=None), comparisons


def method_counts(report):
    """Rebuild each denominator from distinct transactions. Count questions and paid steps separately."""
    counts = Counter()
    events, grants, activated, eligible = set(), {}, set(), set()
    roots = set()
    segment = prior_event = None
    for_boundary = True
    for row in report["events"]:
        require(row["event"] not in events, "Repeated read event")
        events.add(row["event"])
        if for_boundary or prior_event != row["before"]:
            roots.clear()
            segment = row["before"]
        require(segment == row["segment"], "Detached read segment")
        prior_event = row["event"]
        for_boundary = row["status"] == "boundary"
        sample = row["sample"]
        if not sample:
            require(row["status"] in ("boundary", "insufficient_history") and "local_reuse" not in row,
                    "Missing read transaction")
            continue
        require(not for_boundary and sample["status"] == row["status"]
                and type(sample["questions"]) is int and sample["questions"] >= 0
                and sample["reasons"].keys() == grants.keys(), "Unmatched read status or prior grants")
        roots.add(sample["root"])
        counts["transactions"] += 1
        require(row["event"] == sample["event"] and row["before"] == sample["before"]
                and sample["order"] == counts["transactions"], "Unbound read action")
        if sample["opportunity"] is not None:
            counts.update(assessed=1, opportunities=int(sample["opportunity"]["witness"] is not None))
        counts["question_events"] += int(bool(sample["questions"]))
        work = sample["work"]
        uses = []
        for key, reason in sample["reasons"].items():
            grant = grants[key]
            grant["reasons"][reason] += 1
            if reason in ("used", "lower_priority"):
                require(sample["questions"] and (not grant["prior"] or
                        sample["reasons"][grant["prior"]] in ("used", "lower_priority")),
                        "Read with unavailable parent")
                grant["eligible"] += 1
                eligible.add(key)
            if reason == "used":
                uses.append(key)
        proof = sample["proof"]
        require(uses == ([proof] if work else []) and (proof is None or proof in grants)
                and bool(work) == bool(proof and sample["questions"]), "Read grant used before publication")
        if work:
            current = grants[proof]
            require(row["local_reuse"] is (current["local"] and current["segment"] == segment),
                    "Detached generation segment")
            savings = work["savings"]
            if savings is not None:
                expected = {k: work["parent"][k] - work["child"][k] for k in ("states", "extensions")}
                status = ("regressed" if min(expected.values()) < 0 else "reduced" if min(expected.values()) > 0
                          else "partial" if max(expected.values()) > 0 else "equal")
                require(expected == savings and status == work["status"], "Changed read work comparison")
            else:
                require(work["status"] == "incomplete", "Missing read work")
            activated.add(proof)
            if report["grants"][sample["proof"]]["prior"]:
                counts.update(descendant_uses=1, local_descendant_uses=int(row["local_reuse"]))
            counts.update(used=1, charged=sample["questions"], local_reuse=int(row["local_reuse"]))
            counts[work["status"]] += 1
            if work["savings"] is not None:
                counts["comparable"] += 1
        publication = sample["publication"]
        require(bool(publication) == (sample["status"] == "verified"), "Missing read publication")
        if publication:
            require(publication not in grants and publication in report["grants"], "Foreign or duplicate read grant")
            local = set(sample["roots"]) <= roots and (not proof or
                    grants[proof]["local"] and grants[proof]["segment"] == segment)
            grants[publication] = dict(event=row["event"], prior=proof, segment=segment, local=local,
                                       eligible=0, reasons=Counter())
    require(grants == report["grants"] and report["charged"] == counts["charged"]
            and all(report["counts"].get(key, 0) == counts[key] for key in
                    ("transactions", "assessed", "opportunities", "question_events", "used", "local_reuse",
                     "comparable", "reduced", "regressed", "equal", "partial", "incomplete")),
            "Unmatched read application counts")
    counts.update(published=len(grants), activated=len(activated), eligible=len(eligible),
                  no_later_opportunity=len(grants) - len(eligible))
    return {"method_"+k: v for k, v in counts.items()}


def match_methods(report, steps, summary):
    from scripts.v22_operational import action

    require(report["game"] == summary["game"] and len(steps) == len(report["events"]) == summary["actions"]
            and report["version"] == 1 and report["speed_gain"] is None and report["control_gain"] is None,
            "Wrong read scope or unsupported gain")
    for signed, replay in zip(steps, report["events"], strict=True):
        require(all(signed[k] == replay[k] for k in ("event", "before", "command", "decision"))
                and tuple(signed["action"]) == action(replay["action"]), "Detached read consumer")
    return dict(report, last_prefix=summary["last_prefix"], populations=method_counts(report))
