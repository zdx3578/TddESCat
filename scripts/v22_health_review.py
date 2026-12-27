"""Close the live monitor against the separate all-steps receipt audit."""
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import read_public_file
from scripts.v21_scoped_claims import program_receipts
from scripts.v22_health import require
from scripts.v22_health_catalog import coverage, live_rates, verify_native
from scripts.v22_live_health import LiveHealth, VERSION


def verify_process_readings(detail, actual, commitment, counts):
    """Close the offered tie against the candidate ledger and the forecast against the raw settlement."""
    offered = detail.get("coverage")
    admission = actual.get("projection", {}).get("alternatives", {}).get("coverage")
    if admission is not None:
        require((admission["status"] == "offered") == bool(offered), "unmatched coverage opportunity")
    if offered:
        require(admission and all(admission[k] == offered[k] for k in ("index", "sources"))
                and offered["issued"] == (offered["alternative"] == detail["selected_action"])
                and counts["coverage_dispatched"] == int(offered["issued"]), "changed coverage consumer")
    process = detail.get("process") or {}
    settlement = commitment.get("information")
    require(bool(settlement) == ("hit" in process), "unmatched ordered process")
    if settlement:
        outcome = ("refuted" if not process["hit"] else "repeated"
                   if process["mode"] == "candidate" and process["separate"] else "unchanged")
        require(process["actual"] == settlement["actual"] and process["hit"] == settlement["matched"]
                and settlement["outcome"] == outcome and counts["process_used"] == int(process["applied"])
                and counts["process_hits"] == int(process["applied"] and process["hit"])
                and counts["process_retested"] == int(process["separate"])
                and counts["process_confirmed"] == int(process["separate"] and process["hit"]),
                "changed ordered process result")


class Review:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.observer = None
        self.settlements = Counter()

    def check(self, event, decision, check, prior, data, ledger):
        if self.observer is None:
            self.observer = LiveHealth(self.public, None, data["game_id"], self.width, verify=True)
        measured = self.observer.consume(event, decision, prior, data)
        if measured is None:
            return
        actual = ledger.rows[-1]
        counts = Counter(measured["counts"])
        detail = measured["details"]
        snapshot = detail["capacity"]["before_action"]
        if snapshot and snapshot.get("native") is not None:
            path = Path("learning/authority/issued")/(event["command_ref"]+".json")
            issued = json.loads(read_public_file(self.public, path)[0])
            native = snapshot["native"]
            require(issued["session"] == native["session"] and issued["issue"] >= native["sequence"],
                    "capacity reading after issue or from another kernel")
        require((actual["event"], actual["step"], actual["decision"], actual["boundary"]) ==
                (measured["event"], measured["step"], detail["decision"], measured["boundary"]),
                "different receipt or action")
        prefix = detail.get("prefix") or detail.get("promotion_prefix")
        if prefix:
            plan = check["adjacent_effect"]["control"]
            result = plan["windows"][0 if detail.get("promotion_prefix") else -1]
            require(plan["status"] == "checked" and plan["id"] == prefix["id"] and plan["step"] == prefix["step"]
                    and all(result[field] == prefix[field] for field in
                            ("missed", "complete", "references", "projected", "goal", "covered", "screen", "outside")),
                    "changed prefix obligation")
        if actual["boundary"] != "continuous":
            return
        prediction = actual["prediction"]
        for field, expected in (("actual", "actual"), ("final_predicted", "predicted"),
                                ("final_hits", "hits"), ("false_empty", "false_empty")):
            require(counts[field] == prediction[expected], "independent forecast mismatch "+field)
        require(counts["final_single_exact"]+counts["final_multi_exact"] == prediction["exact_nonempty"]
                and sum(actual["changes"]) == counts["phase_edits"] and counts["restored"] == actual["restored"],
                "independent step mismatch")
        verify_process_readings(detail, actual, check["adjacent_effect"], counts)
        ordered = check["adjacent_effect"]["ordered"]
        require((ordered["status"] == "scored") == bool(counts["ordered_known"])
                and (not counts["ordered_known"] or
                     (ordered["exact"] == bool(counts["ordered_exact"]) and
                      ordered["first_error"] == detail["order"]["first_error"])), "phase mismatch")
        claims = {item["supplier"]: (item["hit"], item["law"]) for item in detail["claims"]
                  if item["kind"] == "operational"}
        verified = {item["supplier"]: (item["hit"], item["law"])
                    for item in ledger.uses[-len(claims):]} if claims else {}
        require(len(claims) == len(actual["payments"]) and claims == verified, "changed object outcome")
        dispatch = decision.get("scoped_uses") or {}
        if "applications" in dispatch:
            payments = program_receipts(dispatch, decision, check, event, [prior, data])
            slots = {item["slot"]: item["hit"] for item in detail["programs"]}
            for use, payment in zip(dispatch["applications"], payments, strict=True):
                status = payment["status"]
                self.settlements[use["reader"]+"_"+status] += 1
                if use["reader"] != "phase" and use["role"] != "replaced":
                    require(status == ("supported" if slots[use["slot"]] else "refuted"), "changed program use")

    def finish(self, summary):
        require(self.observer is not None, "missing step stream")
        snapshot = self.observer.snapshot(final=True)
        totals = Counter(snapshot["totals"])
        require(snapshot["game"] == summary["game"] and snapshot["steps"] == summary["actions"]
                and all(totals[field] == summary["counts"].get(field, 0) for field in
                        ("continuous", "object_hits", "object_compared", "object_unknown", "restored")),
                "unreconciled live counters")
        verified = None
        if "native_traffic" in summary:
            require(totals["native_observed"] == totals["sealed"], "unobserved native snapshots")
            verified = verify_native(self.observer.sessions, summary["native_traffic"])
        return dict(version=VERSION, game=snapshot["game"], actions=snapshot["steps"], chain=snapshot["chain"],
                    totals=dict(totals), programs=dict(self.settlements), rates=live_rates(totals),
                    requests=snapshot["requests"], native=verified, capabilities=snapshot["capabilities"])


def batch_health(rows):
    require(len(set(row["game"] for row in rows)) == len(rows), "duplicate game")
    totals = Counter()
    programs = Counter()
    requests = Counter()
    per_game = {}
    for row in rows:
        health = row["health"]
        require(health["version"] == VERSION and health["game"] == row["game"] and
                health["actions"] == row["receipts"]["actions"], "wrong game health report")
        totals.update(health["totals"])
        programs.update(health["programs"])
        requests.update(health["requests"])
        per_game[row["game"]] = dict(chain=health["chain"], steps=health["actions"],
                                    multi=health["rates"].get("final_multi"), objects=health["rates"]["objects"],
                                    control=health["rates"]["control"])
    scores = live_rates(totals)
    return dict(version=VERSION, games=per_game, totals=dict(totals), programs=dict(programs),
                rates=scores, requests=dict(requests), capabilities=coverage(scores, requests, expanded=True),
                independent_intervention_required=True)
