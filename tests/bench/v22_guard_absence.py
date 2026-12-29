"""Follow the first exact-domain opportunity of each previously unanswered question."""

from collections import Counter, defaultdict

from scripts.v22_guard_objects import revised
from scripts.v22_operational import require


def missing(prefix, row):
    status = row["status"]
    if status == "inseparable":
        require(row["conflict"] and len(row["conflict"]) == 2, "missing opposing observations")
        a, b = (i-1 for i in row["conflict"])
        site = row["sites"][0]
        require(0 <= a < b < len(prefix.samples) and not prefix.ports(a, b) and
                prefix.samples[a].edits.get(site) != prefix.samples[b].edits.get(site),
                "distinguishable observations called undecidable")
        return status
    if status in ("inapplicable", "missing_read", "withdrawn"):
        return status
    require(status == "unseen", "unsupported absence classification")
    site = row["sites"][0]-1
    seen = False
    for sample in prefix.samples:
        if sample.command == prefix.command:
            if sample.prior[site] == row["prior"]:
                return "binding"
            seen = True
    return "prior" if seen else "command"


class AbsenceReview:
    def __init__(self):
        self.waiting = defaultdict(list)
        self.counts = defaultdict(Counter)
        self.plan = None

    def expire(self):
        require(self.plan is None, "outstanding question during a gap")
        for items in self.waiting.values():
            for q in items:
                self.counts[q["reason"]]["expired"] += 1
        self.waiting.clear()

    def prepare(self, prefix, issue, step):
        require(self.plan is None, "overlapping unanswered obligations")
        command = tuple(prefix.command)
        new, uses, carry = [], [], []
        for r in issue["rows"]:
            if r["status"] == "known":
                continue
            reason = missing(prefix, r)
            conflict = [prefix.samples[k-1].event for k in r["conflict"] or ()]
            new.append(dict(step=step, reason=reason, conflict=conflict,
                            **{k: r[k] for k in ("sites", "prior", "id", "path")}))
            self.counts[reason]["opened"] += 1
        if self.waiting.get(command):
            known = {s.event: i+1 for i, s in enumerate(prefix.samples)}
            index = {k: r for r in issue["rows"] for k in r["sites"]}
            current = {p["id"]: p for p in issue["repairs"]}
            for q in self.waiting[command]:
                if any(prefix.current[k-1] != q["prior"] for k in q["sites"]):
                    carry.append(q)
                    continue
                sites = set(q["sites"])
                require(q["event"] in known and q["step"] < step and sites <= index.keys(),
                        "detached unanswered membership")
                parts = []
                for first in sorted({index[k]["sites"][0] for k in sites}):
                    r = index[first]
                    require(set(r["sites"]) <= sites and q["prior"] == r["prior"], "foreign unanswered member")
                    added = revised(r, q, current) if r["causes"] else []
                    paid = r["status"] == "known"
                    parts.append(dict(sites=r["sites"], id=r["id"], value=r["value"], status=r["status"],
                                      direct=paid and known[q["event"]] in r["support"], added=added))
                uses.append(dict(question=q, parts=parts))
        self.waiting[command] = carry
        self.plan = command, new, uses

    def settle(self, event, sample):
        require(self.plan is not None, "unrequested missing-row response")
        command, new, uses = self.plan
        self.plan = None
        for trial in uses:
            q = trial["question"]
            c = self.counts[q["reason"]]
            if sample is None:
                c["boundary"] += 1
                trial["status"] = "boundary"
                continue
            parts = trial["parts"]
            if any(p["value"] is None for p in parts):
                c["unanswered"] += 1
                trial["status"] = "unanswered"
                continue
            direct = any(p["direct"] for p in parts)
            added = any(r["primary"] for p in parts for r in p["added"])
            correct = 0
            for p in parts:
                values = [int(sample.windows[-1][k-1]) for k in p["sites"]]
                p["observed"] = values
                correct += values.count(p["value"])
            exact = correct == len(q["sites"])
            trial["status"] = "paid"
            c.update(paid=1, direct=int(direct), new_primary=int(added), both=int(direct and added),
                     complete_direct=int(direct and exact), complete_new=int(added and exact), exact=int(exact),
                     answered_members=len(q["sites"]), correct=correct)
        if sample is None:
            for q in new:
                self.counts[q["reason"]]["boundary_at_issue"] += 1
            self.expire()
        else:
            require(sample.event == event and command == tuple(sample.command), "foreign response")
            self.waiting[command].extend(dict(q, event=event) for q in new)
        return uses

    def finish(self):
        require(self.plan is None, "missing obligation response")
        counts = {key: value.copy() for key, value in self.counts.items()}
        for tasks in self.waiting.values():
            for q in tasks:
                counts[q["reason"]]["pending"] += 1
        for c in counts.values():
            require(c["opened"] == sum(c[k] for k in ("expired", "boundary", "boundary_at_issue",
                                                       "unanswered", "paid", "pending")),
                    "unaccounted unanswered question")
        return counts
