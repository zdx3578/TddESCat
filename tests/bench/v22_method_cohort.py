"""Independent replay of signed source and target method obligations."""
from hashlib import sha256
import json

from scripts.v14_public_prefix import (checked_payment_seal, ordered_event_paths, public_blob,
                                       read_public_check, read_public_file)
from scripts.v22_finite_capabilities import FiniteAudit
from scripts.v22_generated_methods import MethodReview, method_totals, review_method_payment
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_generated_routes import RouteReview
from scripts.v22_receipts import observation
from scripts.v22_revision_study import verified_methods
from tests.bench.v21_common_online import binding, classify
from tests.bench.v22_transfer_audit import digest, require
from tests.bench.v22_transfer_evidence import load
from tests.bench.v22_transfer_receipts import signed


def recheck_methods(public, directory, receipt):
    """Resolve clients from the issued command before rebuilding each method invocation."""
    session = load(public, "learning/session.json")
    require(session.get("common_action_version") == receipt["protocol"] >= 57 and not session["frozen"],
            "unsigned method session")
    review = MethodReview()
    from scripts.v22_phase_contract import public_reader_contracts
    strict, projected, available = public_reader_contracts(public)
    reads = GeneratedReadAudit(strict_regions=strict, strict_projection=projected, strict_availability=available)
    finite, routes = FiniteAudit(), RouteReview()
    cases, prior, previous = [], None, None
    prefix = digest([receipt["game"]])
    for path in ordered_event_paths(public):
        event = load(public, "events/"+path.name)
        data = json.loads(public_blob(public, event["response_blob"]))
        cmd = binding(event["action"])
        require(data["game_id"] == receipt["game"] and event["event_id"] == path.stem
                and event["completion"] == "confirmed", "foreign method history")
        if not cmd[0]:
            reads.reset()
            routes.reset()
        else:
            name = event["command_ref"]+".json"
            decision, seal = signed(public, "decisions/"+name)
            raw = read_public_file(public, "checks/"+name)[0]
            require(prior and previous == decision["before_ref"] == event["before_ref"]
                    and decision["action"] == event["action"] and seal == event["dispatch"]["decision_sha256"],
                    "crossed method decisions")
            checked_payment_seal(public, session, decision, event, seal, sha256(raw).hexdigest())
            check = read_public_check(public, name, raw=raw)
            boundary = classify(prior, event, data)
            continuous = boundary == "continuous"
            if continuous and not decision.get("adjacent_effect"):
                boundary = "isolated_probe"
            routes.verify(event, decision, check, prior, data, boundary, reads.samples, len(cases)+1, prefix)
            reads.verify(event, decision, check, prior, data, boundary)
            finite.verify(event, decision, check, prior, data, boundary, reads.predictions)
            value = review_method_payment(review, event, decision, check, prior, data, cmd, continuous)
            row = dict(event=event["event_id"])
            if value is not None:
                row.update(generated_methods=value, method_evidence=review.evidence)
            cases.append(row)
        prior, previous = data, event["event_id"]
        prefix = digest([prefix, cmd, observation(data)])
    require(prefix == receipt["last_prefix"], "different method command population")
    return verified_methods(receipt, load(directory, "receipts/steps.json"), cases)


class MethodCohort:
    """Keep the long archive and both fresh target arms separate."""
    def __init__(self, games):
        self.games = set(games)
        self.rows = {k: {} for k in ("source", "cold", "sealed")}

    def add(self, arm, game, data, stored):
        require(game in self.games and arm in self.rows and game not in self.rows[arm]
                and digest(data) == digest(stored.get("generated_methods")), "substituted method ledger")
        self.rows[arm][game] = [data]

    def verify(self, report):
        observed = {}
        for arm, rows in self.rows.items():
            require(set(rows) == self.games, "missing game or target method checks")
            table = method_totals(rows)
            stored = (report.get("source_generated_methods") if arm == "source" else
                      report["arms"][arm]["solver"].get("generated_methods"))
            require(digest(table) == digest(stored), "changed method totals or exclusion sensitivity")
            observed[arm] = table["totals"]
        return observed
