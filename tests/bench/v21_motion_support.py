"""Replay withdrawal of each paid prediction on the first control service."""
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v20_target_audit import require
from scripts.v21_motion_applications import reconstruct
from scripts.v21_motion_priority import priority_read
from scripts.v21_scoped_claims import ScopedAudit, adjudicate, digest, receipt_root
from tests.bench.v21_domain_matrix import confirmed


def read_motion_proof(public):
    ledger, groups, receipts = ScopedAudit(), ConfirmationGroups(), {}
    ref = json.loads((public / "learning/cognitive-current.json").read_bytes())["manifest"]
    selected, binding, payment, calibration = None, None, None, None
    for _, _, e, before, after, d, c in confirmed(public, 1000000):
        key = e["event_id"]
        receipts[key] = (e, after)
        if not d:
            continue
        groups[key] = c["coverage"]["confirmation_group"]
        r = c["scoped_settlement"]
        require(r["root"] == receipt_root(e), "Unbound scoped payment")
        if selected:
            entries = [p for p in d.get("motion_priority", ()) if p["reader"] == selected["question"]
                       and p["target"] == selected["scope"]]
            if not entries:
                continue
            first, = entries
            offer, = [q for q in d["task_arbitration"]["candidates"] if q["question"] == selected["question"]]
            expected = priority_read(offer, ledger, None)
            require(expected == first and len(first["issued"]) == 1 and first["status"] == "supported",
                    "A later actual ranking did not read this payment")
            return binding, selected, offer, ledger, calibration, e["sequence"]
        if r.get("motion_payment"):
            payment = r["motion_payment"]
            ledger.motion_paid[payment["previous"]] = payment
        if r.get("motion_application"):
            require(payment and payment["event"] == e["before_ref"], "Missing actual return")
            while ref:
                raw = (public / "blobs" / ref).read_bytes()
                require(sha256(raw).hexdigest() == ref, "Changed recovery graph")
                manifest = json.loads(raw)
                if manifest["event"] == e["before_ref"]:
                    break
                ref = manifest["parent"]
            require(ref and manifest["cognitive_progress"]["completed"] == e["before_ref"],
                    "Missing source checkpoint")
            use, = [u["control_use"] for u in d["question_contracts"] if (u.get("control_use") or {}).get("application")]
            meter = use["definition"]["target"]["meter_motion"]
            binding = dict(manifest=ref, seal=e["dispatch"]["decision_sha256"], original_version=d["motion_application_version"],
                           version=2, before=e["before_ref"], dispatches=0)
            facts = [f for f in r["facts"] if f["purpose"] != "motion_prediction"]
            selected = reconstruct(ledger, d, e, r["root"], groups, facts, (before, after),
                                   receipts.__getitem__, 2)["motion_application"]
            require(facts == r["facts"] and selected["selected"] == selected["supports"][0]
                    and len(selected["supports"]) == 2 and all(selected[k] == v for k, v in r["motion_application"].items()),
                    "Changed paid application")
            # Keep the historical ranking under its own protocol until we have
            # found and checked its first real read.
            ledger.motion_applications[key] = r["motion_application"]
            calibration = meter["binding"]["calibrated_at"]
        for row in r["facts"]:
            ledger.history[row["scope"]][row["id"]] = row
    raise ValueError("No actual later ranking for this paid application")


def expected_motion_proof(public):
    binding, paid, offer, original, calibration, later = read_motion_proof(public)
    a, b = paid["supports"]
    history = original.history[digest(["control-service", paid["question"], paid["scope"]])]
    service = history[paid["control"]]
    require(len(history) == 1 and service["eligible"] and service["outcome"] == "supported",
            "A historical scope pooled different applications")

    def trial(ids):
        ledger = copy(original)
        ledger.motion_applications = {paid["event"]: paid}
        removed = set(ids)
        grant = paid["grant"] not in removed and calibration not in removed
        active = grant and paid["resolution"] not in removed
        if calibration in removed:
            removed.update((a, b))
        if not active or {a, b} <= removed:
            removed.add(service["id"])
        ledger.removed = removed
        live = [] if service["id"] in removed else [service]
        return dict(grant=grant, paid=active, state=adjudicate(live)["judgment"],
                    priority=priority_read(offer, ledger, None) if active else None,
                    retained=[x["id"] for x in paid["results"] if x["id"] not in removed])

    cases = [dict(reason=name, ids=ids, first_read=trial(ids)) for name, ids in (
        ("preferred", [a]), ("alternative", [b]), ("both", [a, b]), ("reversed", [b, a]),
        ("service", [service["id"]]), ("grant", [paid["grant"]]), ("return", [paid["resolution"]]),
        ("calibration", [calibration]))]
    return dict(binding, application=paid, baseline=trial([]), cases=cases), later


def verify_motion_proof(expected, report):
    require(digest(expected) == digest(report), "A paid alternative or its authority changed during withdrawal")


if __name__ == "__main__":
    expected, reader = expected_motion_proof(Path(sys.argv[1]))
    verify_motion_proof(expected, json.loads(Path(sys.argv[2]).read_bytes()))
    print(json.dumps(dict(original=expected["seal"], supports=len(expected["application"]["supports"]),
                          cases=len(expected["cases"]), later=reader, dispatches=expected["dispatches"])))
