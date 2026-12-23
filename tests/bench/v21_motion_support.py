"""Replay withdrawal of each paid prediction on the first control service."""
from copy import copy
from hashlib import sha256
import json
from pathlib import Path
import sys

from scripts.v14_effect_alternatives import ConfirmationGroups
from scripts.v20_target_audit import require
from scripts.v21_motion_applications import forecasts, reconstruct
from scripts.v21_motion_priority import priority_read
from scripts.v21_scoped_claims import ScopedAudit, adjudicate, digest, receipt_root
from tests.bench.v21_domain_matrix import confirmed


def read_motion_proof(public):
    ledger, groups, receipts = ScopedAudit(), ConfirmationGroups(), {}
    ref = json.loads((public / "learning/cognitive-current.json").read_bytes())["manifest"]
    selected, binding, payment, calibration, repair = None, None, None, None, None
    grants = {}
    for _, _, e, before, after, d, c in confirmed(public, 1000000):
        key = e["event_id"]
        receipts[key] = (e, after)
        if not d:
            continue
        groups[key] = c["coverage"]["confirmation_group"]
        for qualification in c.get("control_qualifications", ()):
            if qualification.get("admitted"):
                grants[qualification["admitted"]["id"]] = qualification["proof_paths"]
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
            return binding, selected, offer, ledger, calibration, repair, e["sequence"]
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
            version, proposed = 2, d
            if d.get("unclaimed_version", 0) >= 8:
                packet = forecasts(ledger, use, groups, receipts.__getitem__, members=d["member_forecast"], repaint=True)
                require(digest({k: v for k, v in packet.items() if k != "repaint"}) == digest(use["application"]),
                        "A projection changed the historical choice")
                if "repaint" in packet:
                    version = 3
                    alternate = dict(use, application=packet)
                    proposed = dict(d, motion_application_version=version, question_contracts=[
                        dict(c, control_use=alternate) if c.get("control_use") is use else c for c in d["question_contracts"]])
                    away = packet["rows"][1]
                    displaced = away["sources"][0]
                    require(displaced in away["member"]["sources"], "Missing shared public sample")
                    proofs = grants[use["grant"]["id"]]
                    require(proofs and all(displaced in p["reads"] for p in proofs), "Different grant ancestry")
                    repair = (away["member"]["method"], displaced)
            binding = dict(manifest=ref, seal=e["dispatch"]["decision_sha256"], original_version=d["motion_application_version"],
                           version=version, before=e["before_ref"], dispatches=0)
            facts = [f for f in r["facts"] if f["purpose"] != "motion_prediction"]
            selected = reconstruct(ledger, proposed, e, r["root"], groups, facts, (before, after),
                                   receipts.__getitem__, version)["motion_application"]
            if version == 3:
                require(facts[-1]["id"] == selected["repaint"]["id"] and not selected["separate"]
                        and selected["selected"] not in selected["disjoint"], "Member and plain path confused")
                facts.pop()
            require(facts == r["facts"] and len(selected["supports"]) == version
                    and selected["selected"] == selected["supports"][0]
                    and all(selected[k] == v for k, v in r["motion_application"].items() if k != "supports"),
                    "Changed paid application")
            # Keep the historical ranking under its own protocol until we have
            # found and checked its first real read.
            ledger.motion_applications[key] = r["motion_application"]
            calibration = meter["binding"]["calibrated_at"]
        for row in r["facts"]:
            ledger.history[row["scope"]][row["id"]] = row
    raise ValueError("No actual later ranking for this paid application")


def expected_motion_proof(public):
    binding, paid, offer, original, calibration, repair, later = read_motion_proof(public)
    paths = paid["supports"]
    a = paths[0]
    rows = [*paid["results"], paid["repaint"]] if repair else paid["results"]
    history = original.history[digest(["control-service", paid["question"], paid["scope"]])]
    service = history[paid["control"]]
    require(len(history) == 1 and service["eligible"] and service["outcome"] == "supported",
            "A historical scope pooled different applications")

    def trial(ids):
        ledger = copy(original)
        ledger.motion_applications = {paid["event"]: paid}
        removed = set(ids)
        if repair:
            member, displaced = repair
            if member in removed or displaced in removed:
                removed.add(paid["results"][1]["id"])
            if displaced in removed:
                removed.update((paid["grant"], paid["repaint"]["id"]))
        grant = paid["grant"] not in removed and calibration not in removed
        active = grant and paid["resolution"] not in removed
        if calibration in removed:
            removed.update(paths)
        if not active or set(paths) <= removed:
            removed.add(service["id"])
        ledger.removed = removed
        live = [] if service["id"] in removed else [service]
        return dict(grant=grant, paid=active, state=adjudicate(live)["judgment"],
                    priority=priority_read(offer, ledger, None) if active else None,
                    retained=[x["id"] for x in rows if x["id"] not in removed])

    cases = [dict(reason=name, ids=ids, first_read=trial(ids)) for name, ids in (
        ("preferred", [a]), ("alternative", paths[1:]), ("both", paths), ("reversed", paths[::-1]),
        ("service", [service["id"]]), ("grant", [paid["grant"]]), ("return", [paid["resolution"]]),
        ("calibration", [calibration]))]
    if repair:
        for name, root in zip(("member", "displaced_source"), repair, strict=True):
            cases.append(dict(reason=name, ids=[root], first_read=trial([root])))
    return dict(binding, application=paid, baseline=trial([]), cases=cases), later


def verify_motion_proof(expected, report):
    require(digest(expected) == digest(report), "A paid alternative or its authority changed during withdrawal")


if __name__ == "__main__":
    expected, reader = expected_motion_proof(Path(sys.argv[1]))
    verify_motion_proof(expected, json.loads(Path(sys.argv[2]).read_bytes()))
    print(json.dumps(dict(original=expected["seal"], supports=len(expected["application"]["supports"]),
                          cases=len(expected["cases"]), later=reader, dispatches=expected["dispatches"])))
