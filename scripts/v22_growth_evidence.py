"""Account only for opportunities independently reconstructed by the public receipt observers."""
from collections import Counter, defaultdict
from scripts.v22_experiment_readers import PredictionHistory
from scripts.v22_application_evidence import ApplicationHistory
from scripts.v22_placement_evidence import PlacementHistory
from scripts.v22_operational import require

PEERS = ("original", "unchanged", "latest")
OPEN = {"unanswered", "missing_input", "no_delivery", "removed", "masked", "unserved",
        "withdrawn", "unconfirmed", "refuted", "waiting", "not_selected", "unpriced", "unverified"}


def comparison(new, old):
    if new is None:
        return "both_missing" if old is None else "lost_correct" if old == 0 else "lost_wrong"
    if old is None:
        return "added_correct" if new == 0 else "added_wrong"
    if not old:
        return "both_right" if not new else "regressed"
    return "improved" if not new else "both_wrong"


def locate(row):
    return {k:row.get(k) for k in ("step","command","action","before","event","prefix","after_prefix","decision")}


class Growth:
    """One live trajectory. Keys denote obligations. Multiple proofs do not add observations."""

    def __init__(self):
        self.states = {}
        self.by_trigger = defaultdict(set)
        self.used = set()
        self.restricted = {}
        self.opportunities = set()
        self.independent = {}
        self.assignments = set()
        self.predictions = PredictionHistory()
        self.applications = ApplicationHistory()
        self.placements = PlacementHistory()
        self.chains = {}
        self.recoveries = {}
        self.first = {}
        self.window_first = {}
        self.step = 0
        self.all_counts = Counter()
        self.counts = Counter()
        self.local = set()
        self.start = 1

    def track(self, family, problem, cause, status, row):
        key = family,problem
        self.local.add(key)
        self.by_trigger[cause].add(key)
        self.counts[family+"_occurrences"] += 1
        self.counts["trigger_"+cause] += 1
        if key not in self.states:
            self.counts[family+"_new"] += 1
            self.states[key] = dict(family=family, problem=problem, initial=cause, first=locate(row))
        record = self.states[key]
        record.update(status=status, last=locate(row), cause=cause)
        if status in OPEN:
            self.first.setdefault("interrupted", dict(record))
            self.window_first.setdefault("interrupted", dict(record))
        return key

    def grouping(self, row, q):
        if q["status"] != "checked":
            self.counts["partition_"+q["status"]] += 1
            return
        counts = self.counts
        counts.update({"frame_"+k:v for k,v in q["paths"].items()})
        counts["partition_checked"] += 1
        for request in q["queries"]:
            answer = request["resolution"]
            outcome = answer["status"] if answer else "no_delivery"
            self.track("evidence", request["problem"], request["condition"], outcome, row)
            counts["evidence_"+outcome] += 1
            if outcome in ("supported","refuted"):
                require(request["old"] and answer["prior"] == request["old"], "lost waiting predecessor")
                counts["evidence_revisited"] += 1
                counts["evidence_members"] += answer["tested"]
                counts["evidence_correct"] += answer["correct"]
        trigger, problem = q["trigger"], q["problem"]
        chain = q["chain"]
        key = "partition",problem
        if chain:
            require(chain["origin"] != row["event"] and chain["receiver"] == row["event"],
                    "self-certified consumer")
            if chain["used"]:
                self.used.add(key)
                counts["partition_reused"] += 1
                counts["direct_same"] += 1
                counts["conditional_only"] += int(chain["conditional_gain"])
                if key in self.restricted and self.restricted[key]["event"] == chain["origin"]:
                    loss = self.restricted.pop(key)
                    self.recoveries.setdefault(("partition", loss["event"]),
                                               dict(family="partition", problem=problem, loss=loss, reuse=locate(row)))
                    counts["partition_recovered"] += 1
            elif q["witness"] and key in self.used:
                self.restricted[key] = locate(row)
                counts["partition_restricted_after_use"] += 1
        if trigger not in ("none","masked") or key in self.states:
            new = trigger not in ("none","masked")
            status = ("published" if q["published"] else "no_delivery") if new else (
                "used" if chain and chain["used"] else "withdrawn" if q["revoked"] else "masked")
            self.track("partition", problem, trigger, status, row)
        if q.get("method"):
            method = q["method"]
            counts["generator_induced"] += int(method["solved"])
            counts["generator_restricted"] += int(bool(method["withdrawn"]))
            counts["generator_conditional"] += int(method["gain"])
            counts["generator_used"] += int(method["applied"])
            if method["applied"]:
                prior = q["prior_method"]
                require(prior and prior["enabled"] and prior["confirmed"] in self.opportunities and
                        prior["confirmed"] != row["event"] and method["valid"] and method["gain"] and
                        q["witness"] and chain and not chain["used"] and not chain["valid_sibling"],
                        "unconfirmed intervention by generator")
                # The regular plan and its siblings failed. A projection it
                # superseded can still work on this same occurrence. Keep
                # that comparison separate from the direct whole-domain guard.
                old = chain["prior_valid"]
                require(old is None or type(old) is bool, "invalid superseded projection verdict")
                outcome = "missing" if old is None else "valid" if old else "failed"
                counts["generator_prior_"+outcome] += 1
                counts["generator_direct_same"] += 1
                evidence = dict(at=locate(row), proof=prior["confirmed"], definition=prior["definition"],
                                fields=prior["fields"], prior_valid=old, direct_same=True)
                self.first.setdefault("conditional_method", evidence)
                self.window_first.setdefault("conditional_method", evidence)
                if old is False:
                    self.first.setdefault("method_over_prior", evidence)
                    self.window_first.setdefault("method_over_prior", evidence)

    def score(self, row, q):
        key = q["problem"], q["confirmation"]
        require(q["served"] and q["separation"] == "separate" and q["confirmation"]
                and q["confirmation"] not in q["origins"] and q["errors"]
                and (q["errors"][0] == 0) == (q["result"] == "supported"),
                "missing independent experiment payment")
        if key in self.assignments:
            self.counts["repeat_confirmation"] += 1
            return
        self.assignments.add(key)
        self.counts["independent"] += 1
        # Version 1 settles the first port even when other hypotheses
        # remain. Never choose a better port after seeing this receipt.
        single = len(q["values"]) == 1
        self.counts["single_answer" if single else "multiple_answers"] += 1
        for name in PEERS:
            verdict = comparison(q["errors"][0],q["peers"][name])
            self.counts["first_port_"+name+"_"+verdict] += 1
            if single:
                self.counts[name+"_"+verdict] += 1
        predecessor = q["previous"]
        current = dict(problem=q["problem"], trigger=q["trigger"], issue=locate(row), binding=q["binding"],
                       confirmation=q["confirmation"], sources=q["sources"], origins=q["origins"],
                       offered=q["offered"], ports=q["ports"], choices=q["values"], single=single,
                       chosen=q["values"][0], sites=q["sites"],
                       actual=q["actual"], errors=q["errors"], peers=q["peers"], without=q["without"],
                       changed=q["changed"], result=q["result"], fallback=q["fallback"], retained=q["retained"],
                       withdrawn=q["withdrawn"], feedback=q["feedback"], path=q["path"])
        self.first.setdefault("independent", current)
        self.window_first.setdefault("independent", current)
        prior = self.independent.get((q["problem"], (predecessor or {}).get("event")))
        self.independent[q["problem"], row["event"]] = current
        if not prior or prior["binding"] != predecessor["binding"] or prior["confirmation"] == q["confirmation"]:
            return
        require(prior["issue"]["step"] < row["step"] and q["binding"] != prior["binding"], "replayed grant")
        if prior["withdrawn"] and q["path"] in ("reproof","reuse") and not q["errors"][0]:
            self.recoveries.setdefault(("experiment", prior["issue"]["event"]),
                                       dict(family="experiment", loss=prior, reuse=current))
            self.counts["reproved_after_loss"] += 1
        # A changed command needs a physical fork. A retained rule has to
        # beat its live recomputation at a later, independently paid use.
        if (prior["result"] == "supported" and q["result"] == "supported"
                and prior["retained"] == q["ports"][0] and q["path"] == "reuse"
                and q["feedback"] is not None and q["feedback"] > 0 and not q["changed"]
                and q["peers"]["original"] > 0 and prior["issue"]["event"] in q["sources"]
                and prior["trigger"] in ("failure","opportunity") and not prior["changed"]):
            payment = dict(first=prior, reuse=current)
            self.chains.setdefault(q["problem"],payment)
            self.window_first.setdefault("local_chain",payment)

    def experiment(self, row, q):
        if "factors" in q:
            self.counts.update(q["factors"])
        def remember(name, record):
            self.first.setdefault(name, record)
            self.window_first.setdefault(name, record)
        if "revision" in q:
            from scripts.v22_revision_trials import counts as revision_counts
            revision = q["revision"]
            self.counts.update(revision_counts(revision))
            for role in ("trial", "prediction"):
                record = revision["payment"][role]
                if record is not None:
                    remember("revision_"+role+"_"+record["status"], dict(event=locate(row), **revision))
        if "whole" in q:
            from scripts.v22_recursive_trials import counts
            item = q["whole"]
            self.counts.update(counts(item))
            remember("whole_"+item["trial"]["stage"]+"_"+item["payment"]["status"],
                     dict(issue=locate(row), **item))
        if "predictions" in q:
            self.predictions.record(q, locate(row), self.counts, remember)
        if "recursive" in q:
            self.applications.record(q, locate(row), self.counts, remember)
        if "placements" in q:
            self.placements.record(q, locate(row), self.counts, remember)
        chosen = q["problem"]
        require(sum(x["problem"] == chosen for x in q["candidates"]) == int(chosen is not None),
                "unobserved or repeated experiment")
        for item in q["candidates"]:
            if item["status"] in ("missing_input", "input_ready"):
                status = item["status"]
            elif item["options"] == item["masked"]:
                status = "masked"
            elif item["options"] == item["aliases"]:
                status = "alias"
            elif item["problem"] != chosen:
                status = "not_selected"
            elif not q["served"]:
                status = "unserved"
            elif q["result"] == "unknown":
                status = "unconfirmed"
            else:
                status = q["result"]
            self.track("experiment",item["problem"],item["trigger"],status,row)
            self.counts["experiment_"+status] += 1
        if not chosen:
            return
        self.counts["experiment_bound"] += 1
        prefix = "experiment_"+q["trigger"]+"_"
        for name in ("ranked","served","changed","changed_question"):
            self.counts[prefix+name] += int(q[name])
        if q.get("companion"):
            require(q["served"] and not q["ranked"] and not q["changed"] and not q["changed_question"],
                    "unbound passive search contribution")
            self.counts[prefix+"companion"] += 1
        if q["result"] in ("supported","refuted"):
            self.score(row,q)
        elif q["served"]:
            self.counts["unknown_truth"] += 1

    def ingest(self, row):
        require(row["step"] == self.step+1 and row["event"] not in self.opportunities,
                "missing or repeated public occurrence")
        self.step += 1
        self.opportunities.add(row["event"])
        if "unified_search" in row:
            self.grouping(row,row["unified_search"])
        if "search_experiment" in row:
            self.experiment(row,row["search_experiment"])
        else:
            self.counts["outside_experiment"] += 1

    def close(self):
        report = dict(first=self.start,last=self.step,counts=dict(self.counts),unique=len(self.local),
                      cases=self.window_first,
                      states=dict(Counter(self.states[k]["status"] for k in self.local)))
        self.all_counts.update(self.counts)
        self.window_first = {}
        self.local.clear()
        self.counts.clear()
        self.start = self.step+1
        return report

    def result(self):
        require(not self.counts and self.start == self.step+1, "unpaid tail window")
        first_open = next((d for d in self.states.values() if d["status"] in OPEN),None)
        return dict(version=1, actions=self.step, counts=dict(self.all_counts), unique=len(self.states),
                    by_trigger={k:len(v) for k,v in self.by_trigger.items()},
                    outcomes=dict(Counter(x["family"]+"_"+x["status"] for x in self.states.values())),
                    first=self.first, first_unresolved=first_open, first_success=next(iter(self.chains.values()),None),
                    first_recovery=next(iter(self.recoveries.values()),None), local_chains=len(self.chains),
                    causes=dict(Counter(x["first"]["trigger"] for x in self.chains.values())),
                    recovery=dict(Counter(x["family"] for x in self.recoveries.values())),
                    coverage=["actual_reader_demands","partition_calls","experiment_candidates"],
                    all_consumers=False, closure_rate=None, control_gain=None, stable_gain=None)


def summarize(rows):
    state = Growth()
    windows = []
    for row in rows:
        state.ingest(row)
        if state.step % 5 == 0:
            windows.append(state.close())
    if state.step % 5:
        windows.append(state.close())
    return windows, state.result()
