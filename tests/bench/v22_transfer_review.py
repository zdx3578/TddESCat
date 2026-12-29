"""Read-only verification of a completed transfer stage. No solver or SDK calls."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root/"python/src"), str(root/"scripts"), str(root)]

from scripts.v14_public_prefix import checked_payment_seal, ordered_event_paths, public_blob, read_public_file
from scripts import v22_window_archive as windows
from tests.bench.v22_transfer_audit import digest, family, require, verify_frozen
from tests.bench.v22_transfer_evidence import (collection, load, recorded_case, recorded_root, terminal,
                                               verify_receipt_files)
from tests.bench.v22_transfer_receipts import audit_target, command_of, dispatch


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


def check_game_usage(audit, packet):
    """Count only roles present in a sealed library of other game families."""
    target = family(audit["game"])
    require(packet["arm"] == audit["arm"] and packet["target"] == target
            and bool(packet["sources"]) == (packet["arm"] == "sealed")
            and all(s["family"] != target for s in packet["sources"]), "same-family source")
    table = {tuple(r[:4]): r[4] for r in packet["table"]}
    require(len(table) == len(packet["table"]) and (not table or packet["sources"]), "unowned game table")
    total = Counter()
    for row in audit["rows"]:
        matched = set()
        accepted = set()
        for slot, item in enumerate(row.get("keys", ()), 1):
            if item.get("kind") == "continuation":
                require("game_key" not in item and item["game"] == 2, "level row imported a game role")
                continue
            key = tuple(item["game_key"])
            answer = table.get(key)
            if answer is None:
                require(item["game"] in (2, 7, 8), "missing external witness")
                continue
            matched.add(slot)
            codes = {0: (3,), 5: (4,), 6: (5,)}.get(answer, (1, 9))
            require(item["game"] in codes, "changed external role")
            if item["game"] == 1:
                accepted.add(slot)
        paid = [g["slot"] for g in row["groups"] if "game" in g["providers"]]
        require(len(paid) == len(set(paid)) and set(paid) <= accepted and (not paid or row["valid"]),
                "unsupported cross-game payment")
        expected = dict(game_queries=len(matched), game_used=len(paid))
        require(all(row.get("counts", {}).get(k, 0) == v for k, v in expected.items()), "altered game counts")
        total.update(expected)
    require(all(audit["counts"][k] == v for k, v in total.items())
            and audit["providers"]["game"].get("used", 0) == total["game_used"], "incorrect game totals")
    return total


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


def pairing_metrics(cold, sealed):
    first, shared = pair_boundary(cold, sealed)
    limit = shared["actions"] + shared["resets"]
    mismatch = None
    if first:
        mismatch = dict(index=limit, kind=first)
        if first != "end":
            a, b = cold[limit], sealed[limit]
            field = "command" if first == "command" else "after"
            mismatch.update(step=a["step"], prefix=a["prefix"], cold=a[field], sealed=b[field])

    delta = Counter()
    groups = {"cold": Counter(), "sealed": Counter()}
    examples = []
    for a, b in zip(cold[:limit], sealed[:limit], strict=True):
        if not a["command"][0]:
            continue
        require(a["step"] == b["step"] and a["valid"] == b["valid"], "different receipt boundaries")
        if not a["valid"]:
            continue
        groups["cold"].update(a.get("counts", {}))
        groups["sealed"].update(b.get("counts", {}))
        if b.get("groups"):
            examples.append(dict(step=b["step"], before=b["prefix"], command=b["command"],
                                 signatures=[a["decision"], b["decision"]], usage=b["groups"]))
        if "predicted" not in a or "predicted" not in b:
            continue
        # Reconstruct four disjoint sets of edits from the common outcome.
        require(a["changed"] == b["changed"], "changed truth on common prefix")
        left, right = (set(map(tuple, r["predicted"])) for r in (a, b))
        old, new = (set(map(tuple, r["correct"])) for r in (a, b))
        require(old <= left and new <= right and (old & right) == (new & left), "inconsistent forecast truth")
        delta.update(added_correct=len((right-left) & new), lost_correct=len((left-right) & old),
                     added_wrong=len((right-left)-new), removed_wrong=len((left-right)-old))
    unmatched = {arm: sum(bool(r["command"][0]) for r in data[limit:])
                 for arm, data in (("cold", cold), ("sealed", sealed))}
    return dict(first_difference=mismatch, aligned=shared, forecast_change=delta, same_prefix=groups,
                unmatched=unmatched, usage=examples)


def check_pairing(game, audits, comparison):
    actual = dict(game=game, **pairing_metrics(audits["cold"], audits["sealed"]))
    require(digest(actual) == digest(comparison), "changed paired prefix or forecast increments")
    return actual


def check(root, source=None):
    stage = load(root, "status.json")
    require(stage["complete"] is True and stage["stage"] == "transfer", "unsealed transfer stage")
    pin = load(root, "manifest.json", stage["manifest"])
    report = load(root, "summary.json", stage["summary"]["digest"])
    plan = load(root, "schedule.json", report["schedule"])
    ledger = load(root, "payments.json", report["payments"])
    priors = load(root, "upstream.json", plan["source"]["receipts"])
    original_source = Path(plan["source"]["path"])
    source = (source or original_source).resolve(strict=True)
    require(original_source.is_absolute() and ".." not in original_source.parts
            and not source.is_relative_to(root) and not root.is_relative_to(source), "nested source")
    enrollment = load(root, "enrollment.json")
    require(enrollment == dict(source={k: v for k, v in plan["source"].items() if k != "receipts"},
                                horizon=plan["horizon"], schedule=plan["schedule"]), "changed enrollment")
    upstream = load(source, "status.json", plan["source"]["status"])
    upstream_pin = load(source, "manifest.json", plan["source"]["manifest"])
    games, launch = pin["games"], pin["launch"]
    rows = collection(source, upstream_pin, upstream, pin)
    require(stage["schema"] == 22 and digest(rows) == plan["source"]["rows"]
            and digest(upstream_pin["launch"]) == plan["source"]["launch"]
            and stage["summary"]["source"] == str(original_source)
            and pin["stage"] == "transfer" and upstream["stage"] == upstream_pin["stage"] == "public300"
            and upstream["complete"] is True and upstream["manifest"] == plan["source"]["manifest"]
            and upstream_pin["source_tree"] == pin["source_tree"]
            and upstream_pin["launch"]["commit"] == launch["commit"] == pin["verifier"]["commit"]
            and upstream_pin["launch"]["official"] == launch["official"] and not pin["verifier"]["dirty"]
            and upstream["ended_ns"] < stage["started_ns"] < plan["publication"]["sealed_ns"]
            < plan["signed_ns"] < stage["ended_ns"] and plan["target_sha"] == stage["manifest"]
            and plan["horizon"] == launch["budget"] == pin["config"]["stages"]["transfer"]
            and ledger["schedule"] == report["schedule"] and len(ledger["pairs"]) == len(games) == 25
            and [r["game"] for r in priors] == games == upstream_pin["games"], "incorrect deployment or chronology")
    methods = None
    if pin["config"]["solver_protocol"] >= 57:
        from tests.bench.v22_method_cohort import MethodCohort, recheck_methods
        methods = MethodCohort(games)
    paths = {}
    for row, capture in zip(priors, rows, strict=True):
        game = row["game"]
        recorded, _ = recorded_case(source, upstream_pin["launch"], capture, after=upstream["started_ns"],
                                    before=upstream["ended_ns"])
        path, charges = paid_attempts(source/"captures", game, row["attempts"])
        case = load(source, Path("checks/batch")/(game+".json"))
        paid = terminal(path, capture["original"], case, game, upstream_pin["launch"]["budget"])
        checks = Path("checks")/game
        windows.verify(source/checks, upstream_pin["launch"], capture)
        receipts = load(source, checks/"receipts/summary.json")
        verify_receipt_files(source/checks, upstream_pin["launch"], receipts)
        require(load(source, checks/"status.json") == capture and receipts == capture["receipts"]
                and receipts["protocol"] == pin["config"]["solver_protocol"] and receipts["partial"] is False
                and row["public"] == str(original_source/path.relative_to(source)) and path == recorded
                and row["attempts"] == capture["original"]["attempts"]
                and row["selected"] == capture["original"]["selected"]
                and row["original"] == digest(capture["original"]) and row["prefix"] == receipts["last_prefix"]
                and row["commitments"] == receipts["commitments"] and row["actions"] == receipts["actions"]
                == case["actions"] and paid == charges["charged_actions"] == row["paid"], "incorrect source cut")
        if methods:
            methods.add("source", game, recheck_methods(path, source/checks, receipts), row)
        paths[game] = path
    review = verify_frozen(root/"sources", plan["publication"], games, games,
                           read=lambda game: public_rows(game, paths[game]))
    require(review == report["source"], "different source computation")
    seed = pin["config"]["stages"]["bootstrap_seed"]
    ordered = sorted(games, key=lambda g: digest([seed, g]))
    require([row["game"] for row in plan["schedule"]] == ordered, "changed target order")
    baseline = int(digest([seed, "order"]), 16) & 1
    measured = "v22_transfer_effects.py" in pin["verifier"]["scripts"]
    require(("transfer_effects" in report) == measured, "unbound transfer effects")
    effects = []
    total = {"cold": Counter(), "sealed": Counter()}
    costs = {arm: Counter() for arm in total}
    wins = Counter()
    archives = {arm: [] for arm in total}
    target_root = None
    aligned, improvements, unmatched = Counter(), Counter(), Counter()
    for index, game in enumerate(ordered):
        order = plan["schedule"][index]["arms"]
        expected = ["sealed", "cold"] if (index + baseline) % 2 else ["cold", "sealed"]
        chain = ledger["pairs"][index]
        require(order == expected == [p["arm"] for p in chain], "unbalanced order")
        pair = load(root, Path("pairs")/(game+".json"), report["pairs"][game])
        require(pair["game"] == game and pair["order"] == order, "different target pairing")
        previous = plan["signed_ns"]
        audits = {}
        for arm, payment in zip(order, chain, strict=True):
            checks = root/arm/"checks"/game
            load(checks, "diagnostic.command.json", payment["command"])
            status = load(checks, "target.json", payment["status"])
            profile = root/arm/"profiles"/game
            name = "v21_common_public25.toml"
            agent = read_public_file(profile, name, digest=True)[0]
            checksum = plan["publication"]["packets"][game][arm]
            seal = load(profile, "launch.json")
            require(seal == plan["profiles"][game][arm]
                    == dict(launch, agent=agent, transfer=dict(arm=arm, library=checksum))
                    and payment["game"] == status["game"] == game, "different solver profile")
            recorded, previous = recorded_case(root/arm, seal, status, arm=arm, after=previous, before=stage["ended_ns"])
            windows.verify(checks, seal, status)
            archives[arm].append(status)
            target_root = target_root or recorded_root(status).parent
            public, charges = paid_attempts(root/arm/"captures", game, status["original"]["attempts"])
            require(public == recorded and recorded_root(status) == target_root/arm,
                    "mixed or substituted target directories")
            case = load(checks, "census.json", payment["census"])
            paid = terminal(public, status["original"], case, game, seal["budget"])
            packet = Path("sources")/(game+"-"+arm+".json")
            audit = audit_target(public, game, root/packet, checksum, recorded_packet=target_root/packet)
            check_game_usage(audit, load(root, packet, checksum))
            receipts = load(checks, "receipts/summary.json")
            verify_receipt_files(checks, seal, receipts)
            target = pair["targets"][arm]
            accounting = dict(charged_actions=paid, earlier_actions=paid-case["actions"], resets=charges["resets"],
                              attempts=len(status["original"]["attempts"]))
            require(digest(audit) == digest(load(checks, "transfer.json", payment["review"]))
                    and status["review"] == payment["review"] and status["census"] == payment["census"]
                    and status["receipts"] == receipts and receipts["protocol"] == pin["config"]["solver_protocol"]
                    and receipts["game"] == game and receipts["partial"] is False
                    and all(audit[k] == target[k] for k in audit if k != "rows")
                    and target["charges"] == accounting and paid == charges["charged_actions"]
                    and target["official"] == {k: case[k] for k in ("state", "levels", "target_levels", "win",
                                                                  "scorecard_sha256")}
                    and seal["agent"] == case["template"] and audit["terminal"] == case["state"]
                    and audit["counts"]["actions"] == case["actions"] == receipts["actions"],
                    "incorrect transfer reports")
            if methods:
                methods.add(arm, game, recheck_methods(public, checks, receipts), target)
            costs[arm].update(accounting)
            wins[arm] += case["win"]
            total[arm].update(audit["counts"])
            audits[arm] = audit["rows"]
        comparison = check_pairing(game, audits, pair["comparison"])
        require(("transfer_effects" in pair) == measured, "missing paired effect review")
        if measured:
            from scripts.v22_transfer_effects import verify_transfer
            item = verify_transfer(root, game, audits, pin["config"]["stages"]["diagnosis"])
            require(digest(item) == digest(pair["transfer_effects"]), "changed paired effect evidence")
            effects.append(item)
        aligned.update(comparison["aligned"])
        improvements.update(comparison["forecast_change"])
        unmatched.update(comparison["unmatched"])
    if measured:
        from scripts.v22_transfer_effects import transfer_batch
        require(digest(transfer_batch(effects)) == digest(report["transfer_effects"]), "changed transfer effects")
    summary = stage["summary"]
    if windows.report_name(launch) == windows.ARCHIVE:
        require(all(windows.summary(archives[a]) == report["arms"][a]["window_archives"]
                    == summary["window_archives"][a] for a in total), "changed target window reports")
    require(dict(improvements) == report["forecast_change"] == summary["forecast_change"]
            and dict(unmatched) == report["unmatched"] == summary["unmatched"]
            and aligned == Counter(report["aligned"]) == Counter(summary["paired"])
            and report["planned_per_arm"] == len(games)*launch["budget"] and len(games) == summary["games"]
            and summary["source_actions"] == review["source"]["actions"] == sum(row["actions"] for row in priors)
            and all(total[a] == Counter(report["arms"][a]["counts"])
                    and costs[a] == Counter(report["arms"][a]["costs"]) and wins[a] == report["arms"][a]["wins"]
                    and summary["arms"][a] == dict(planned_actions=report["planned_per_arm"],
                                                  actual=costs[a]["charged_actions"], selected=total[a]["actions"],
                                                  wins=wins[a]) for a in total), "altered totals")
    return dict(games=len(games), commit=launch["commit"], actions={k: c["actions"] for k, c in total.items()},
                generated_methods=methods.verify(report) if methods else None,
                transfer_effects=report.get("transfer_effects"),
                aligned=aligned, counts=total, forecast_change=improvements, unmatched=unmatched)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--source", type=Path, help="Local copy of the original sealed public300")
    args = parser.parse_args()
    print(json.dumps(check(args.directory.resolve(strict=True), args.source), ensure_ascii=False))
