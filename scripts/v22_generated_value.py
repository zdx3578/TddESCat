"""Rebuild version 5 rankings and outcome prices from issued public receipts."""

import numpy as np

from scripts.v22_operational import action, digest, legal, require


def context(proposal, frame, menu, level):
    effect, plan = proposal["effect"], proposal.get("plan")
    members = effect["members"]
    inputs = None
    if proposal["kind"] == "prepare":
        safety = proposal.get("safety")
        if safety is None:
            safety = [proposal["command"] in plan[k] for k in ("universal", "possible", "unknown")]
        wanted = sorted([x, y, effect["prior"]] for x, y in members if frame[y, x] != effect["prior"])
        inputs = [plan["caller"], effect["value"], wanted, plan["holds"], safety]
    return digest([proposal["kind"], members, effect["phase"], effect["prior"], sorted(effect["guards"]),
                   [int(frame[y, x]) for x, y in members], inputs, list(frame.shape), level, sorted(set(menu))])


def score(row):
    return [row["net"], int(row["complete"]), row["progress"],
            *[-row[k] for k in ("violations", "outside", "touched", "windows", "actions", "displaced", "delay")]]


def dominates(a, b):
    lower, upper = a["lower"], b["upper"]
    return lower != upper and all(x >= y for x, y in zip(lower, upper, strict=True))


def exposure(frame, frames, members):
    mask = np.ones_like(frame, dtype=bool)
    for x, y in members:
        mask[y, x] = False
    endpoints = np.count_nonzero((frame != frames[-1]) & mask)
    touched = np.zeros_like(mask)
    windows = 0
    for current in frames:
        change = (frame != current) & mask
        touched |= change
        windows += int(change.sum())
        frame = current
    return dict(outside=int(endpoints), touched=int(touched.sum()), windows=windows)


def trials(book, decision, frame, menu, samples, projections, prefix):
    """Rebuild complete command experiments, taking only one unseen command representative."""
    from scripts.v22_generated_routes import frozen_effects, scope_of, use_key
    observed = {tuple(r.command) for r in samples}
    representatives = {}
    for candidate in decision["candidates"]:
        command = action(candidate["action"])
        if 1 <= command[0] <= 6 and legal(command, frame, menu):
            representatives.setdefault(command if command in observed else None, command)
    entries = []
    for c in representatives.values():
        if c not in projections:
            projections[c] = frozen_effects(samples, frame, list(c), prefix=prefix)
        for effect in projections[c].values():
            if not effect["rivals"]:
                continue
            cmd = list(c)
            key = use_key(cmd, effect)
            if key in book.pending:
                continue
            proposal = dict(kind="experiment", effect=effect, command=cmd, plan=None)
            scope = scope_of(proposal)
            if digest([scope, effect["sources"], None]) in book.failed:
                continue
            stats = book.stats[key]
            avoided = stats["avoided"]/stats["used"] if stats["used"] else None
            weights = [len(a["sources"]) for a in effect["evidence"]]
            n = sum(weights)
            gain = (n-max(weights))*len(effect["members"])/n if n == len(effect["sources"]) else 0
            expected = gain*stats["used"]/stats["closed"] if stats["closed"] else gain
            rank = ((avoided or 0) >= 0, -book.attempts[scope], avoided or 0, expected, len(weights))
            entries.append(dict(proposal, scope=scope, rank=rank, realised=avoided))
    return sorted(entries, key=lambda p: p["rank"], reverse=True)


class ValueReview:
    """One continuous suffix. Keep independently paid rows, not the solver's summary."""

    def __init__(self):
        self.outcomes = {}
        self.prepared = None
        self.pending = {}
        self.ordinal = 0
        self.last = None

    def descriptor(self, book, proposal, frame, menu, level, reads):
        scope = proposal["scope"]
        binding = context(proposal, frame, menu, level)
        rows = self.outcomes.get((scope, binding), ())
        attempts = book.attempts[scope]
        history = None
        if rows and len(rows) == attempts:
            sources = list(dict.fromkeys(r[k] for r in rows for k in ("before", "opened", "event")))
            if set(sources) <= reads:
                axes = list(zip(*map(score, rows), strict=True))
                history = dict(n=len(rows), events=sources, lower=list(map(min, axes)), upper=list(map(max, axes)))
        return dict(scope=scope, command=proposal["command"], kind=proposal["kind"],
                    context=binding, attempts=attempts, history=history)

    def verify(self, book, decision, frame, menu, level, samples, projections, prefix, reads):
        from scripts.v22_generated_outcomes import preparations
        issue = decision["generated_route"]
        require(self.last is None or self.last == issue["before"], "discontinuous value ledger")
        offer = issue["offer"]
        prior = alternative = None
        compared = 0

        def describe(p):
            return self.descriptor(book, p, frame, menu, level, reads)

        if offer is not None:
            prior = describe(offer)
            kind = prior["kind"]
            # Check the original order independently, even if somebody
            # replaces a priced winner with a never-issued candidate.
            if (self.outcomes and kind in ("prepare", "experiment")
                    and not any("redirect" in x for x in issue["rested"])):
                if kind == "prepare":
                    ordered = [dict(p, kind=kind) for p in preparations(
                        book, decision, frame, menu, samples, projections, prefix)]
                else:
                    ordered = trials(book, decision, frame, menu, samples, projections, prefix)
                require(ordered, "unearned value comparator")
                original = ordered[0]
                prior = describe(original)
                rested = {x["scope"] for x in issue["rested"]}
                if prior["history"]:
                    for item in ordered[1:]:
                        if (item["command"] == prior["command"] or
                                book.attempts[item["scope"]] != prior["attempts"]):
                            continue
                        if kind == "experiment" and (item["scope"] in rested or item["realised"] is None
                                or original["realised"] is None or item["realised"] < original["realised"]):
                            continue
                        other = describe(item)
                        if other["context"] != prior["context"] or not other["history"]:
                            continue
                        compared += 1
                        if (dominates(other["history"], prior["history"])
                                and (alternative is None or other["scope"] < alternative["scope"])):
                            alternative = other
                require((alternative or prior) == describe(offer), "incorrect Pareto winner")
        expected = dict(version=1, before=issue["before"], authority=False, prior=prior,
                        alternative=alternative, compared=compared)
        expected["seal"] = digest(expected)
        require(digest(issue["valuation"]) == digest(expected), "unearned value or changed measurement domain")

    def settle(self, issue, receipt, frame, frames, live):
        sealed = issue["valuation"]
        self.ordinal += 1
        self.last = event = receipt["event"]
        paid = issue["offer"] if issue["served"] else None
        cut = receipt["boundary"] != "continuous"
        completed, unpriced = [], []
        opened = None

        def expired(start, reason):
            unpriced.append(dict(scope=start["scope"], command=start["command"], opened=start["opened"], reason=reason))

        def record(start, sites, hits, net):
            diff = exposure(frame, frames, sites)
            violations = start["violations"] + (len(receipt["damage"]) if start["kind"] == "prepare" else 0)
            result = {key: start[key] for key in ("kind", "command", "scope", "context", "before", "opened", "members")}
            result.update(event=event, complete=hits == len(sites) and violations == 0, hits=hits, net=net,
                          progress=receipt["progress"]+start["progress"], violations=violations,
                          actions=1+int(start["kind"] == "prepare"), delay=self.ordinal-start["ordinal"],
                          displaced=start["displaced"]+int(start["kind"] == "prepare" and issue["changed"]),
                          **{k: start[k]+v for k, v in diff.items()})
            records = self.outcomes.setdefault((start["scope"], start["context"]), [])
            require(all(x["event"] != event and x["opened"] != start["opened"] for x in records),
                    "paid twice for the same decision")
            records.append(result)
            completed.append(result)

        require((live is None) == (self.prepared is None), "missing prior subgoal valuation")
        if live is not None:
            start, self.prepared = self.prepared, None
            require(live["event"] == start["opened"], "stale preparation")
            if cut or paid is None or paid["kind"] != "continue":
                expired(start, "boundary" if cut else "expired")
            else:
                target = live["effect"]
                hits = sum(int(frames[-1][y, x] == target["value"]) for x, y in target["members"])
                record(start, target["members"], hits, hits-start["initial"])
        reused = {x["key"]: x for x in receipt["reused"]}
        for key in receipt["closed"]:
            start = self.pending.pop(key)
            if cut or key not in reused:
                expired(start, "boundary" if cut else "unavailable")
            else:
                actual = reused[key]
                reading, = [r for r in receipt["checks"] if r["key"] == key]
                require(start["opened"] == actual["opened"], "stale reuse")
                record(start, reading["members"], start["members"]-actual["actual"], actual["avoided"])
        if paid and paid["kind"] in ("prepare", "experiment"):
            selected = sealed["alternative"] or sealed["prior"]
            target = paid["effect"]
            opening = dict(kind=paid["kind"], command=paid["command"], scope=paid["scope"], context=selected["context"],
                           before=issue["before"], opened=event, ordinal=self.ordinal, members=len(target["members"]),
                           initial=sum(int(frame[y, x] == target["value"]) for x, y in target["members"]),
                           violations=len(receipt["damage"]), displaced=int(issue["changed"]), progress=receipt["progress"])
            if cut:
                expired(opening, "boundary")
            else:
                opened = dict(opening, **exposure(frame, frames, target["members"]))
                if paid["kind"] == "prepare":
                    if receipt["handoff"]["status"] == "ready":
                        self.prepared = opened
                    else:
                        expired(opened, receipt["handoff"]["status"])
                else:
                    key = paid["trial"]["key"]
                    if any(r["key"] == key and r["matched"] is not None for r in receipt["checks"]):
                        require(key not in self.pending, "valued experiment already billed")
                        self.pending[key] = opened
                    else:
                        expired(opened, "unread")
        return dict(version=1, source=sealed["seal"], event=event, ordinal=self.ordinal, opened=opened,
                    completed=completed, unpriced=unpriced, progress=receipt["progress"], boundary=receipt["boundary"])
