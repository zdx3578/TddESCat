"""Audit individual read erasures and later repairs on the same public events.

All positions are indexed by their original issued group.  Each condition
links to one or several positions, and each group may have several conditions.
Keep those two denominators separate.  Use only already authenticated sources.
"""
from collections import Counter, defaultdict
from hashlib import sha256

import numpy as np

from scripts.v22_generated_reads import Prefix, original, uses_and_failures
from scripts.v22_guard_objects import ObjectReview
from scripts.v22_guard_orders import cuts, joint_order, paid_effect
from scripts.v22_operational import digest, legal, require


def declarations(prefix, issue):
    for ordinal, row in enumerate(issue["rows"], 1):
        if row["status"] != "known":
            continue
        proof = row["conditions"]
        trials = list(cuts(prefix, row))
        orders = [dict(joint_order(prefix, row, key), rank=i) for i, key in enumerate(proof["keys"], 1)
                  if len(key) >= 2]
        yield dict(ordinal=ordinal, id=row["id"], n=len(row["sites"]), cuts=trials, orders=orders)


def charge(counts, tables, plan, issue, actual):
    for item in plan:
        row = issue["rows"][item["ordinal"]-1]
        effect = paid_effect(row, actual)
        item["paid"] = effect
        counts["groups"] += 1
        counts["with_joint"] += int(bool(item["orders"]))
        tables["all_groups"].update(effect)
        essential = set()
        for cut in item["cuts"]:
            tier = "primary" if cut["key"] == 1 else "other"
            label = tier+"."+cut["status"]
            counts[tier] += 1
            counts[label] += 1
            tables[label].update(effect)
            tables[label+"."+cut["loss"]].update(effect)
            if tier == "primary" and cut["status"] == "required":
                essential.add(cut["guard"])
                lag, site, _ = cut["test"]
                kind = "history" if lag else "pixel" if site else "command"
                tables["necessary_by_port."+kind].update(effect)
                counts["necessary_by_port."+kind] += 1
        if essential:
            counts["unique_groups"] += 1
            tables["unique_groups"].update(effect)
        for order in item["orders"]:
            counts["joint_keys"] += 1
            if not order["strict"]:
                counts["not_strict"] += 1
                continue
            counts["strict"] += 1
            counts["nontrivial_common"] += int(order["blocks"][0] > 1)
            counts["incomplete_support"] += int(bool(order["omitted"]))
            if order["rank"] != 1 or order["omitted"]:
                continue
            counts["primary_strict"] += 1
            tables["primary_strict"].update(effect)
            if set(order["key"][:2]) <= essential:
                counts["irreplaceable_pair"] += 1
                tables["irreplaceable_pair"].update(effect)


class GuardReview:
    def __init__(self):
        self.objects = ObjectReview()
        self.counts = Counter()
        self.tables = defaultdict(Counter)
        self.samples = []
        self.seen = set()
        self.pending = None

    def reset(self):
        require(self.pending is None, "reset before receipt")
        self.objects.expire()
        self.samples.clear()

    def prepare(self, before, prior, command, issue, *, retired=(), revoked=(), isolated=False):
        require(self.pending is None, "outstanding guard obligation")
        if issue is None:
            require(command[0] == 7 or isolated, "dropped decision")
            self.pending = before, None, np.asarray(prior["frame"][-1], dtype=np.uint8), command, []
            return
        frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
        require(not isolated and issue["before"] == before and issue["command"] == command and
                issue["version"] == 1 and issue["extent"] == list(frame.shape) and
                legal(command, frame, prior["available_actions"]) and
                issue["image"] == sha256(frame.tobytes(order="F")).hexdigest() and
                issue["seal"] == digest({k: v for k, v in issue.items() if k != "seal"}),
                "changed pre-action reading")
        lost = max((i+1 for i, s in enumerate(self.samples) if s.event in revoked), default=0)
        if lost:
            self.objects.expire()
            self.counts["lost_sources"] += lost
            del self.samples[:lost]
        expected = [s.before for s in self.samples]+[before]
        require(issue["reads"] == expected and issue["anchor"] == expected[0] and
                issue["status"] == ("frozen" if self.samples else "no_samples") and
                (not self.samples or self.samples[-1].event == before and
                 np.array_equal(self.samples[-1].windows[-1], frame.ravel())), "non-contiguous evidence")
        prefix = Prefix(self.samples, frame, command)
        prefix.verify_rows(issue, Counter(), retired)
        plan = list(declarations(prefix, issue))
        self.objects.issue(len(self.seen)+1, prefix, issue)
        self.pending = before, issue, frame, command, plan

    def settle(self, event, data, result, boundary):
        require(self.pending is not None and event not in self.seen, "unbound or repeated payment")
        before, issue, frame, command, plan = self.pending
        require(event != before, "repeated identity")
        self.seen.add(event)
        self.counts["actions"] += 1
        self.pending = None
        form = dict(step=len(self.seen), before=before, event=event, command=command)
        if issue is None:
            require(result is None, "unsolicited answer")
            if boundary == "isolated_probe" and 1 <= command[0] <= 6:
                self.samples.append(original(dict(event_id=event, before_ref=before), command, frame.ravel(),
                                             [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]))
            else:
                self.reset()
            self.counts["excluded"] += 1
            return dict(**form, status="excluded")
        continuous = boundary == "continuous"
        require(result and result["event"] == event and result["source"] == issue["seal"] and
                result["status"] == ("settled" if continuous else boundary), "detached response")
        actual, observation = None, None
        if continuous:
            windows = [np.asarray(f, dtype=np.uint8).ravel() for f in data["frame"]]
            observation = original(dict(event_id=event, before_ref=before), command, frame.ravel(), windows)
            expected, _ = uses_and_failures(issue, observation, frame.shape[1])
            require(expected == result["uses"], "missing, changed or foreign payments")
            self.samples.append(observation)
            actual = windows[-1]
            self.counts["paid"] += 1
        else:
            require(not result["uses"], "paid beyond a boundary")
            self.samples.clear()
            self.counts["boundary"] += 1
        ledger = self.objects.settle(event, observation)
        charge(self.counts, self.tables, plan, issue, actual)
        return dict(**ledger, status=result["status"], groups=plan)

    def finish(self):
        require(self.pending is None, "missing payment")
        return dict(counts=self.counts, effects=dict(self.tables), objects=self.objects.finish())
