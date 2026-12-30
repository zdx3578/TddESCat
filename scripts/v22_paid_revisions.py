"""Rebuild generated readers on the commands the solver actually dispatched.

The direct arm receives the same past frames. It never contributes a vote.
Comparisons are conditional on these commands, not alternate game outcomes.
"""
from collections import Counter

from scripts.v22_capabilities import require
from scripts.v22_generated_methods import project, table
from scripts.v22_feedback_removal import FeedbackRemoval, linked_notice
from tests.bench.v21_common_online import binding, classify


def dropped_input(original, repaired, failure, site, *, version=3):
    """Exhibit the two different answers that collide on the old projection."""
    old, new = original["ports"], repaired["ports"]
    proof = repaired.get("failure")
    # A refuted literal has no published definition. From v4 it can
    # contribute a demonstration, but can never impersonate a method.
    require(type(version) is int and version in (1, 2, 3, 4, 5, 6, 7, 8), "unknown paid revision protocol")
    literal = (version >= 4 and original["method"] is None and original["definition"] is None
               and proof and proof["parent"] is None and proof["ports"] == old
               and proof["program"] == original["program"])
    require(new[:len(old)] == old and len(old) < len(new) == len(set(new)) and
            original["binding"] == repaired["binding"] and original["purpose"] == repaired["purpose"] and
            site in original["members"] and site in repaired["members"] and
            failure["member"] == site and original["id"] == failure["id"] and
            (original["method"] or literal) and original["method"] == repaired["parent"] and
            failure["status"] == "refuted" and failure["event"] == repaired["events"][-1] and
            failure["group"] == repaired["groups"][-1] and original["sequence"] < failure["sequence"] <= repaired["sequence"],
            "different target, role or ancestral failure")
    rows, target = repaired["rows"], repaired["target"]
    sensors, prior_sensors = repaired.get("sensors", []), original.get("sensors", [])
    added = len(sensors)-len(prior_sensors)
    # A new sensor extends all earlier rows. It cannot rewrite old inputs.
    compatible = (sensors[:len(prior_sensors)] == prior_sensors and added >= 0 and
                  len(set(sensors)) == len(sensors) and len(rows)-1 == len(original["rows"]) and
                  all(len(b) == len(a)+added and tuple(b[:len(a)]) == tuple(a)
                      for a, b in zip(original["rows"], rows[:-1], strict=True)))
    require(len(rows) == len(target) == len(repaired["events"]) == len(repaired["groups"]) and
            compatible and target[:-1] == original["target"] and
            repaired["events"][:-1] == original["events"] and repaired["groups"][:-1] == original["groups"] and
            len(set(repaired["groups"])) == len(rows), "changed inputs or reused correction evidence")
    before = table(rows[:-1], target[:-1], old)
    after = table(rows, target, new)
    key = project(rows[-1], old)
    require(before and after and list(key) == failure["inputs"] and
            before.get(key) == failure["expected"] != failure["actual"] == target[-1] and
            after.get(project(rows[-1], new)) == target[-1] and table(rows, target, old) is None,
            "deleting added inputs did not recover the measured failure")
    prior = next(i for i, row in enumerate(rows[:-1]) if project(row, old) == key)
    return dict(original=original["id"], reader=repaired["id"], method=original["method"],
                replacement_method=repaired["method"], purpose=repaired["purpose"], member=site, ports=new,
                added=new[len(old):], old_ports=old, old_input=list(key), old_expected=failure["expected"],
                failure=failure["event"], released=repaired["sequence"], binding=repaired["binding"],
                events=[repaired["events"][prior], failure["event"]], groups=repaired["groups"],
                answers=[target[prior], target[-1]],
                projections=[list(project(rows[i], new)) for i in (prior, -1)])


def repayment(witness, plan, paid, call, use):
    site, reader = witness["member"], witness["reader"]
    require(use["id"] == call["id"] == reader and site in call["members"] and site in use["members"] and
            paid["group"] not in witness["groups"] and paid["event"] not in witness["events"] and
            plan["sequence"] > witness["released"] and call["expected"] == use["expected"] and
            use["purpose"] == call["purpose"] == witness["purpose"] and
            len(call["inputs"]) == 1+len(witness["ports"]) and use["actual"] is not None and
            use["status"] == ("supported" if call["expected"] == use["actual"] else "refuted"),
            "unpaid, substituted or repeated reader")
    prior = call["inputs"][:1+len(witness["old_ports"])]
    comparable = prior == witness["old_input"]
    lost = int(witness["old_expected"] != use["actual"]) if comparable else None
    return dict(witness, event=paid["event"], sequence=plan["sequence"], command=plan["command"],
                group=paid["group"], inputs=call["inputs"], status=use["status"], expected=use["expected"],
                actual=use["actual"], recovered=comparable, previous_error=lost,
                avoided=None if not comparable else lost-int(use["status"] == "refuted"))


class Revisions:
    """Hold only one game's executable history. Withdrawals are per member."""
    def __init__(self, game, version):
        from tests.bench.v22_method_chains import History
        self.game = game
        self.history = History(version)
        self.pending = {}
        self.removal = FeedbackRemoval()
        self.withdrawals = set()
        self.counts, self.examples = Counter(), {}
        self.windows = []
        if version >= 7:
            from scripts.v22_paid_orders import OrderPayments
            self.orders = OrderPayments()

    def consume(self, row, event, decision, check, previous, data):
        plan, paid = decision["generated_methods"], check["generated_methods"]
        command = list(binding(event["action"]))
        require(row["event"] == event["event_id"] == paid["event"] and row["action"] == command and
                plan["before"] == event["before_ref"] == row["before"] and plan["command"] == command,
                "different command at revision replay")
        args = (event["sequence"], event["before_ref"], event["event_id"], paid["group"], command,
                previous["frame"][-1], data["frame"], classify(previous, event, data) == "continuous", decision, check)
        self.observe(row["step"], args, plan, paid)

    def observe(self, step, args, plan, paid, *, entry=None):
        require(step == self.history.proofs.counts["events"]+1, "missing or repeated payment")
        self.removal.advance(self.history.ledger, args, plan, paid)
        prior = self.history.metrics.copy()
        self.history.observe(args, plan, paid, entry=entry)
        delta = self.history.metrics-prior
        while len(self.windows) <= (step-1)//5:
            self.windows.append(Counter())
        self.windows[-1].update(delta)
        self.follow(plan, paid)
        if self.history.ledger.version >= 7:
            self.orders.record(self.history.ledger.ordered, self.pending, plan, paid)

    def follow(self, plan, paid):
        history = self.history.proofs
        calls = {(c["id"], n): c for c in plan["calls"] for n in c["members"] if (c["id"], n) in self.pending}
        for use in paid["uses"]:
            for site in use["members"]:
                key = use["id"], site
                if key not in self.pending:
                    continue
                if use["status"] == "unknown":
                    self.counts["unanswered_invocations"] += 1
                    continue
                witness = self.pending.pop(key)
                paid_use = repayment(witness, plan, paid, calls[key], use)
                self.counts["used"] += 1
                self.counts[use["status"]] += 1
                channel = "different_input"
                if paid_use["recovered"]:
                    channel = {1: "improved", -1: "regressed", 0: "equal"}[paid_use["avoided"]]
                    self.counts["comparable"] += 1
                self.counts[channel] += 1
                state = self.removal.settled(key, paid_use)
                self.examples.setdefault(channel, paid_use)
                if state:
                    label = "blocked_"+state+("_recovered" if paid_use["recovered"] else "_changed")
                    self.examples.setdefault(label, dict(paid_use, notification=state))
        removed = {(r["id"], n) for r in paid["withdrawn"] for n in r["members"]}
        self.withdrawals.update((paid["event"], r["id"], n) for r in paid["withdrawn"]
                                if r["cause"] == "refutation" for n in r["members"])
        reopened = {r.get("reader") for r in paid.get("reopened", ()) if r["status"] == "constructed"}
        for key in removed:
            if key in self.pending:
                self.counts["retired_before_answer"] += 1
                self.removal.retired(key)
                del self.pending[key]
        for item in paid["repairs"]:
            if not item.get("failure"):
                continue
            repaired = history.readers[item["id"]]
            for site in item["members"]:
                failure = history.resolve_failure(repaired, site)
                original = history.readers[failure["id"]]
                require((failure["event"], original["id"], site) in self.withdrawals and
                        (item["id"], site) not in self.pending and
                        (paid["event"] == failure["event"] or item["id"] in reopened),
                        "reader had no actual withdrawal")
                self.pending[item["id"], site] = dropped_input(
                    original, repaired, failure, site, version=self.history.ledger.version)
                self.removal.corrected(self.pending[item["id"], site], history.readers)
                self.counts["repairs"] += 1

    def report(self):
        result = self.history.report()
        c = self.counts.copy()
        c["waiting"] = len(self.pending)
        require(c["repairs"] == c["waiting"]+c["retired_before_answer"]+c["used"] and
                c["used"] == c["supported"]+c["refuted"] == c["different_input"]+c["comparable"] and
                c["comparable"] == c["improved"]+c["regressed"]+c["equal"] and
                sum(self.windows, Counter()) == Counter(result["comparisons"]),
                "lost corrected reader, use or counterfactual")
        if self.history.ledger.version >= 7:
            result["order_revisions"] = self.orders.report()
        return dict(result, repayments=c, examples=self.examples, comparisons_by_window=self.windows,
                    notifications=self.removal.report())


def summarize(games, ledger):
    """Expose verified feedback only after the later, independent use."""
    from tests.bench.v22_method_chains import aggregate
    for game, report in games.items():
        for payment in report["examples"].values():
            evidence = dict(game=game, later=payment["event"], correction=payment)
            same = payment["recovered"] and payment["group"] is not None
            comparison = linked_notice(payment, report["notifications"]["experiments"])
            if comparison:
                evidence["without_notification"] = comparison
            removed = (comparison and not comparison["revision"]["also_revised"]
                       and payment["notification"] in ("missing", "different"))
            grade = "equivalent" if same and removed else "partial"
            ledger.observe(evidence, "反馈闭合", status=grade)
            ledger.edge(("知识维护", "反馈闭合"), grade, evidence)
            ledger.edge(("学习规则", "属性生成"), grade, evidence, feedback=True)
    if not games:
        return None
    # Unanswered common tasks and coverage of additional tasks are separate.
    greatest = max(sorted(games), key=lambda game: games[game]["comparisons"].get("live_supported", 0)
                   - games[game]["comparisons"].get("direct_supported", 0))
    return dict(aggregate(games, greatest), unit="first later answer per corrected reader and member",
                scope="conditional on issued commands", omission="largest difference in unique correct answers",
                counterfactual_game_outcome=None)
