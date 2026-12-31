"""从已付款的原候选与后继记录重建搜索来源的逐轮移除对照。"""
from collections import defaultdict
from hashlib import sha256
import json

from scripts.v14_public_prefix import checked_payment_seal, public_blob, read_public_file
from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import action, digest, require


def deletion(arb, paid):
    """Only call after Fairness has reconstructed the original and early/late deletions."""
    ledger = arb["source_replay"]
    trials = [t for t in ledger["contrasts"] if t["source"]=="search_experiment"]
    require(len(trials)==1, "missing or repeated experiment removal")
    entry = trials[0]
    current = ledger["actual"]["choice"]
    prior = entry["replay"]["choice"]
    require(prior is not None and current=={k:arb["choice"][k] for k in ("question","action")},
            "unknown or different search winner")
    selected = list(action(current["action"]))
    without = list(action(prior["action"]))
    late = list(action(entry["late"]["action"]))
    changed = selected!=without
    other = current["question"]!=prior["question"]
    require(paid["selected"]==selected and paid["without"]==without and
            (not paid["served"] or paid["offered"]==selected) and
            entry["changed_command"] is paid["changed"] is changed and
            entry["changed_question"] is paid["changed_question"] is other,
            "detached removal from the issued search")
    stage = ("changed_served" if paid["served"] else "changed_unserved") if changed else (
        "same_command_new_question" if other else "unchanged")
    return dict(stage=stage,positions=entry["removed"],without=without,late=late,
                different_population=entry["changed_candidates"],proof=digest(entry))


class Removals:
    """Run through the last proposal. Missing external evidence leaves a visible unverified suffix."""
    def __init__(self, public, rows=None):
        self.public = public
        self.stop = self.index = self.visual = None
        self.last = None if rows is None else max((r["step"] for r in rows
                         if (r.get("search_experiment") or {}).get("status")=="proposal"),default=0)
        if self.last is None or self.last:
            from tests.bench.v14_program_process import Evidence, Fairness

            self.session = self.read("learning/session.json")
            require(self.session["frozen"] is False and self.session["paid_check_version"]==1
                    and self.session["source_route_version"]==1, "unverified service history")
            self.service, self.evidence = Fairness(), Evidence()

    def read(self,path):
        return json.loads(read_public_file(self.public,path)[0])

    def receipt(self, ref):
        event = self.read("events/"+ref+".json")
        require(event["event_id"]==ref and event["completion"]=="confirmed","unconfirmed round source")
        return event,json.loads(public_blob(self.public,event["response_blob"]))

    def projected(self, row):
        # Never infer a prior projected permission from the candidate being checked.
        if self.index is None:
            from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report

            root = self.public.parents[2] if self.public.parent.name=="transport-retry" else self.public.parents[1]
            path = diagnostic_report_path(root)
            if not path.is_file():
                self.stop = dict(step=row["step"],event=row["event"],reason="missing_projected_verification")
                return None
            stamp = file_digest(path)
            verified = read_diagnostic_report(root)["independent_verification"]
            require(stamp==file_digest(path),"changed continuation report")
            self.index = defaultdict(set)
            self.known = set(verified["event_ids"])
            for item in verified["projected_distinction_continuations"]:
                require(item["event"] in self.known,"unconfirmed projected source")
                self.index[item["event"]].add(item["question"])
        require(row["event"] in self.known,"crossed projected history")
        return self.index[row["event"]]

    def advance(self, row, decision):
        ref = row["event"]
        event = self.read("events/"+ref+".json")
        name = row["command"]+".json"
        raw,_ = read_public_file(self.public,"checks/"+name)
        check = json.loads(raw)
        require(event["event_id"]==ref and event["completion"]=="confirmed" and
                event["before_ref"]==row["before"]==decision["before_ref"] and
                event["command_ref"]==row["command"] and event["action"]==decision["action"],
                "different removal receipt")
        checked_payment_seal(self.public,self.session,decision,event,row["decision"],sha256(raw).hexdigest())
        self.checked_round(row,event,decision,check)

    def checked_round(self, row, event, decision, check, *, preceding=None, response=None):
        """Replay an already authenticated payment, including its preceding visual observation."""
        from scripts.v14_public_validation import checked_visual_preparation, checked_visual_continuations

        require(event["event_id"]==row["event"] and event["before_ref"]==row["before"]
                and event["command_ref"]==row["command"], "different service receipt")
        name = row["command"]+".json"
        arb = decision.get("task_arbitration") or {}
        continued = set()
        if any((o.get("projected_distinction") or {}).get("previous") is not None
               for o in arb.get("candidates",())):
            projected = self.projected(row)
            if projected is None:
                return
            continued.update(projected)
        version = self.session.get("visual_preparation_version",0)
        if version:
            frontier = version>=2
            previous,prior = self.receipt(event["before_ref"]) if preceding is None else preceding
            require(previous["event_id"]==event["before_ref"], "wrong prior service event")
            continued.update(checked_visual_continuations(decision,event,previous,prior,self.visual,
                              required="isolated_probe" not in decision,frontier_experiments=frontier))
            self.visual = None
            if decision.get("visual_preparation") is not None or check.get("visual_preparation_confirmation") is not None:
                prediction,_ = read_public_file(self.public,"predictions/"+name)
                require(sha256(prediction).hexdigest()==event["dispatch"]["prediction_sha256"],
                        "different preparation prediction")
                data = response if response is not None else json.loads(public_blob(self.public,event["response_blob"]))
                self.visual = checked_visual_preparation(decision,check,json.loads(prediction),event,prior,
                                  data,self.receipt,frontier_experiments=frontier)
        self.service.consume(event,decision,check,self.evidence,continued)

    def consume(self, row, decision):
        if self.last is not None and row["step"]>self.last:
            return None
        if self.stop is None:
            self.advance(row,decision)
        paid = row.get("search_experiment") or {}
        if paid.get("status")!="proposal":
            return None
        if self.stop is not None:
            return dict(stage="unknown",since=self.stop["step"])
        arb = decision["task_arbitration"]
        require("service_index" in arb and "comparison_scope" in arb["choice"]
                and decision.get("question_contracts") is not None and decision.get("source_route_version")==1,
                "skipped removal reconstruction")
        return deletion(arb,paid)
