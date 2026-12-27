"""Close the live monitor against the separate all-steps receipt audit."""
from collections import Counter

from scripts.v21_scoped_claims import program_receipts
from scripts.v22_health import rates, require
from scripts.v22_live_health import LiveHealth, VERSION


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
        require((actual["event"], actual["step"], actual["decision"], actual["boundary"]) ==
                (measured["event"], measured["step"], detail["decision"], measured["boundary"]),
                "different receipt or action")
        if actual["boundary"] != "continuous":
            return
        prediction = actual["prediction"]
        for field, expected in (("actual", "actual"), ("final_predicted", "predicted"),
                                ("final_hits", "hits"), ("false_empty", "false_empty")):
            require(counts[field] == prediction[expected], "independent forecast mismatch "+field)
        require(counts["final_single_exact"]+counts["final_multi_exact"] == prediction["exact_nonempty"]
                and sum(actual["changes"]) == counts["phase_edits"] and counts["restored"] == actual["restored"],
                "independent step mismatch")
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
        return dict(version=VERSION, game=snapshot["game"], actions=snapshot["steps"], chain=snapshot["chain"],
                    totals=dict(totals), programs=dict(self.settlements), rates=rates(totals))


def batch_health(rows):
    require(len(set(row["game"] for row in rows)) == len(rows), "duplicate game")
    totals = Counter()
    programs = Counter()
    per_game = {}
    for row in rows:
        health = row["health"]
        require(health["version"] == VERSION and health["game"] == row["game"] and
                health["actions"] == row["receipts"]["actions"], "wrong game health report")
        totals.update(health["totals"])
        programs.update(health["programs"])
        per_game[row["game"]] = dict(chain=health["chain"], steps=health["actions"],
                                    multi=health["rates"].get("final_multi"), objects=health["rates"]["objects"],
                                    control=health["rates"]["control"])
    return dict(version=VERSION, games=per_game, totals=dict(totals), programs=dict(programs),
                rates=rates(totals), independent_intervention_required=True)

