"""Read-only verification of a completed transfer stage. No solver or SDK calls."""
from collections import Counter
from hashlib import file_digest, sha256
import json
from pathlib import Path
import sys

import numpy as np

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v14_public_prefix import checked_payment_seal, ordered_event_paths, public_blob, read_public_file
from tests.bench.v22_transfer_audit import digest, require, verify_frozen
from tests.bench.v22_transfer_receipts import audit_target, command_of, dispatch, signed


def load(folder, name, seal=None):
    record, observed = signed(folder, name)
    require(seal is None or observed == seal, "changed " + str(name))
    return record


def public_rows(game, public):
    """Reconstruct the paid upstream prefix without importing the production selector."""
    session = load(public, "learning/session.json")
    require(not session["frozen"] and (session.get("transport_library") or {}).get("version") != 2,
            "preconditioned source")
    previous = prior = None
    for path in ordered_event_paths(public):
        event = load(public, Path("events")/path.name)
        cmd = command_of(event["action"])
        require(event["completion"] == "confirmed" and event["event_id"] == path.stem
                and (previous is None or event["sequence"] > previous["sequence"]), "unordered source receipt")
        if cmd[0]:
            decision = dispatch(public, session, game, prior, previous, event,
                                np.asarray(prior["frame"][-1], np.uint8), target=False)
            payment = read_public_file(public, Path("checks")/(event["command_ref"]+".json"), digest=True)[0]
            checked_payment_seal(public, session, decision, event, event["dispatch"]["decision_sha256"], payment)
        else:
            require(cmd == (0, -1, -1), "bad reset")
        current = json.loads(public_blob(public, event["response_blob"]))
        require(current["game_id"] == game and current["guid"], "different source game")
        yield dict(event=path.stem, response=current, action=cmd)
        previous, prior = event, current


def paid_attempts(root, game, attempts):
    """Count attempts directly in the durable ledger, including the discarded retry prefix."""
    require([a["attempt"] for a in attempts] in (["initial"], ["initial", "transport-retry"])
            and [a["selected"] for a in attempts] == [False]*(len(attempts)-1)+[True], "unknown attempt order")
    spent = Counter()
    for record in attempts:
        folder = root/game/game
        if record["attempt"] == "transport-retry":
            folder = folder/"transport-retry"
        public = folder/"public"
        signatures = sha256()
        charges = Counter()
        for path in sorted((public/"commands").glob("*.json")):
            raw = read_public_file(public, Path("commands")/path.name)[0]
            data = json.loads(raw)
            require(path.stem == data["command_id"], "changed raw command")
            signatures.update(sha256(raw).digest())
            charges["commands"] += 1
            if data["completion"] in ("confirmed", "sent", "outcome_unknown"):
                charges["charged_actions"] += data["kind"] == "action"
                charges["resets"] += data["kind"] == "reset"
                charges["unconfirmed"] += data["completion"] != "confirmed" and data["kind"] in ("action", "reset")
        require(signatures.hexdigest() == record["command_chain"] and charges["commands"]
                and all(record[key] == charges[key] for key in ("commands", "charged_actions", "resets", "unconfirmed"))
                and not (record["selected"] and charges["unconfirmed"]), "incorrect payment or reset census")
        spent.update(charges)
    return public, spent


def pair_boundary(cold, sealed):
    first = None
    shared = Counter()
    for i in range(max(len(cold), len(sealed))):
        if i == min(len(cold), len(sealed)):
            first = "end"
            break
        a, b = cold[i], sealed[i]
        require(a["prefix"] == b["prefix"], "invalid paired input")
        if a["command"] != b["command"]:
            first = "command"
            break
        if a["after"] != b["after"]:
            first = "response"
            break
        if a["command"][0]:
            shared.update(actions=1, continuous=int(a["valid"]))
            if a["valid"] and "predicted" in a and "predicted" in b:
                shared["forecast"] += 1
        else:
            shared["resets"] += 1
    return first, shared


def check(root):
    stage = load(root, "status.json")
    require(stage["complete"] is True and stage["stage"] == "transfer", "unsealed transfer stage")
    pin = load(root, "manifest.json", stage["manifest"])
    report = load(root, "summary.json", stage["summary"]["digest"])
    plan = load(root, "schedule.json", report["schedule"])
    ledger = load(root, "payments.json", report["payments"])
    priors = load(root, "upstream.json", plan["source"]["receipts"])
    source = Path(plan["source"]["path"])
    upstream = load(source, "status.json", plan["source"]["status"])
    upstream_pin = load(source, "manifest.json", plan["source"]["manifest"])
    games, launch = pin["games"], pin["launch"]
    require(pin["stage"] == "transfer" and upstream["stage"] == upstream_pin["stage"] == "public300"
            and upstream["complete"] is True and upstream["manifest"] == plan["source"]["manifest"]
            and upstream_pin["source_tree"] == pin["source_tree"]
            and upstream_pin["launch"]["commit"] == launch["commit"] == pin["verifier"]["commit"]
            and upstream_pin["launch"]["official"] == launch["official"] and not pin["verifier"]["dirty"]
            and upstream["ended_ns"] < stage["started_ns"] < plan["publication"]["sealed_ns"]
            < plan["signed_ns"] < stage["ended_ns"] and plan["target_sha"] == stage["manifest"]
            and plan["horizon"] == launch["budget"] == pin["config"]["stages"]["transfer"]
            and ledger["schedule"] == report["schedule"] and len(ledger["pairs"]) == len(games) == 25
            and [r["game"] for r in priors] == games == upstream_pin["games"], "incorrect deployment or chronology")
    paths = {}
    for row in priors:
        game = row["game"]
        path, charges = paid_attempts(source/"captures", game, row["attempts"])
        require(Path(row["public"]) == path and charges["charged_actions"] == row["paid"], "incorrect source cut")
        paths[game] = path
    review = verify_frozen(root/"sources", plan["publication"], games, games,
                           read=lambda game: public_rows(game, paths[game]))
    require(review == report["source"], "different source computation")
    seed = pin["config"]["stages"]["bootstrap_seed"]
    ordered = sorted(games, key=lambda g: digest([seed, g]))
    require([row["game"] for row in plan["schedule"]] == ordered, "changed target order")
    baseline = int(digest([seed, "order"]), 16) & 1
    total = {"cold": Counter(), "sealed": Counter()}
    aligned = Counter()
    for index, game in enumerate(ordered):
        order = plan["schedule"][index]["arms"]
        expected = ["sealed", "cold"] if (index + baseline) % 2 else ["cold", "sealed"]
        chain = ledger["pairs"][index]
        require(order == expected == [p["arm"] for p in chain], "unbalanced order")
        pair = load(root, Path("pairs")/(game+".json"), report["pairs"][game])
        previous = plan["signed_ns"]
        audits = {}
        for arm, payment in zip(order, chain, strict=True):
            checks = root/arm/"checks"/game
            started = load(checks, "diagnostic.command.json", payment["command"])
            status = load(checks, "target.json", payment["status"])
            require(previous < started["start_ns"] < started["end_ns"] < stage["ended_ns"]
                    and started["returncode"] == 0 and status["commit"] == launch["commit"]
                    and status["status"] == "audited" and payment["game"] == status["game"] == game
                    and status["arm"] == arm and status["budget"] == launch["budget"]
                    and not any(status["stages"].values()), "failed, substituted or concurrent targets")
            previous = started["end_ns"]
            public, charges = paid_attempts(root/arm/"captures", game, status["original"]["attempts"])
            profile = root/arm/"profiles"/game
            template = Path(started["argv"][started["argv"].index("--agent")+1])
            with template.open("rb") as stream:
                agent = file_digest(stream, "sha256").hexdigest()
            checksum = plan["publication"]["packets"][game][arm]
            require(Path(status["public"]) == public and template.parent == profile
                    and load(profile, "launch.json") == plan["profiles"][game][arm]
                    == dict(launch, agent=agent, transfer=dict(arm=arm, library=checksum)),
                    "different solver profile")
            case = load(checks, "census.json", payment["census"])
            audit = audit_target(public, game, root/"sources"/(game+"-"+arm+".json"), checksum)
            require(digest(audit) == digest(load(checks, "transfer.json", payment["review"]))
                    and audit["counts"] == pair["targets"][arm]["counts"]
                    and charges["charged_actions"] == pair["targets"][arm]["charges"]["charged_actions"]
                    and (charges["charged_actions"] == launch["budget"] or case["win"] and case["scorecard_sha256"])
                    and audit["terminal"] == case["state"], "incorrect transfer reports")
            total[arm].update(audit["counts"])
            audits[arm] = audit["rows"]
        first, shared = pair_boundary(audits["cold"], audits["sealed"])
        require(first == (pair["comparison"]["first_difference"] or {}).get("kind")
                and shared == Counter(pair["comparison"]["aligned"]), "paired after divergence")
        aligned.update(shared)
    require(aligned == Counter(report["aligned"]) and all(
        total[arm] == Counter(report["arms"][arm]["counts"]) for arm in total), "altered totals")
    return dict(games=len(games), commit=launch["commit"], actions={k: c["actions"] for k, c in total.items()},
                aligned=aligned, counts=total)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(check(parser.parse_args().directory.resolve()), ensure_ascii=False))
