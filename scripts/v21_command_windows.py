"""Join verified ordinary interventions, opportunities and control evidence by receipt and full action."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_public_prefix import continuous_history, public_blob, read_public_check
from scripts.v14_public_validation import audit_game, checked_capture
from scripts.v14_public_windows import verify_capture_windows
from scripts.v19_action_coverage import ACTIONS, action_domains, legal_key
from scripts.v20_target_audit import load, require
from scripts.v21_click_readers import audit_capture
from scripts.v21_public25 import SUITE
from scripts.v21_query_lineage import QueryLineage, counts as lineage_counts
from tddesc_tools.window_observer import WINDOW_SIZE
from tests.bench.check_effect_confirmation import projected_response


def candidate_index(decision, row):
    """Keep the full command and zero-based indices in the sealed task_arbitration.candidates array."""
    offered = {}
    excluded = []
    for index, c in enumerate(decision["task_arbitration"]["candidates"]):
        if c["action"]["id"] not in row["menu"]:
            excluded.append(index)
            continue
        key = legal_key(c["action"], row["menu"])
        record = offered.setdefault(key, dict(action=c["action"], candidates=[], ready=[], sources=Counter()))
        record["candidates"].append(index)
        record["sources"][c["source"]] += 1
        if c["ready"] is True:
            record["ready"].append(index)
    chosen = legal_key(row["action"], row["menu"])
    ready = {key for key, offer in offered.items() if offer["ready"]}
    for keys, field in ((offered, "offered"), (ready, "ready")):
        require(sorted({k[0] for k in keys}) == row[field] and
                sorted([x, y] for i, x, y in keys if i == 6) == row[field + "6"],
                "Changed full candidate command or readiness")
    require(chosen in ready, "Confirmed command lacks a ready proposal")
    proposals = []
    batch = decision["query_batch"]
    for index, p in enumerate(batch["proposals"]):
        key = legal_key(p["action"], row["menu"])
        require(not p["served"] or chosen == key, "A different proposal was served")
        proposals.append(dict(index=index, action=p["action"], question=p["question"],
                              served=p["served"], selected=p["selected"]))
    require(len(proposals) == row["proposals"], "Changed query proposal count")
    baseline = batch["without"]["action"]
    require(batch["changed"] is (legal_key(baseline, row["menu"]) != chosen), "Incorrect frozen command baseline")
    return dict(offers=list(offered.values()), outside_menu=excluded, query_offers=proposals,
                query_baseline=baseline, query_changed=batch["changed"])


def effect_counts(check, event):
    """A read of zero is observable. Port support need not have a distinct confirmation group."""
    if check.get("effect_query_checks") is None:
        return dict(state="unknown", statuses=None, counts=None)
    ports = check["effect_query_checks"]
    counts = Counter(ports=0, read=0, unread=0, numeric_zero=0, individually_read_supported=0)
    statuses = Counter(supported=0, refuted=0, unknown=0, inapplicable=0)
    for p in ports:
        require(p["event"] == event and p["observable"] is (p["actual"] is not None)
                and p["status"] in statuses, "Effect port detached from receipt")
        statuses[p["status"]] += 1
        counts["ports"] += 1
        if p["observable"]:
            counts["read"] += 1
            if type(p.get("actual")) in (int, float) and p["actual"] == 0:
                counts["numeric_zero"] += 1
        else:
            counts["unread"] += 1
        if p.get("independent") is True and p["observable"] and p["status"] == "supported":
            counts["individually_read_supported"] += 1
    state = ("no_query" if not ports else "unread" if not counts["read"] else
             "partial" if counts["unread"] else "read")
    return dict(state=state, counts=counts, statuses=statuses,
                read_outcomes=Counter(p["status"] for p in ports if p["observable"]),
                unread_outcomes=Counter(p["status"] for p in ports if not p["observable"]),
                windows=Counter(p["window"] for p in ports), reasons=Counter(p["observation_reason"] for p in ports))


def projected_verdict(expected, observed, window, stage, rebound):
    """Compare only the originally requested projection, mirroring EffectConfirmation.compare_response."""
    if window == "public_result":
        return "same_at_origin" if expected == observed else "different"
    if expected["pattern"] is None or observed["pattern"] is None:
        return "unresolved"
    if expected["pattern"] != observed["pattern"]:
        return "no_change" if not observed["changed"] and expected["changed"] else "different"
    if not observed["changed"]:
        return "same_no_change"
    same = expected["origin"] == observed["origin"]
    if stage == "other_binding":
        return "matches_rebound" if observed["origin"] == rebound else "same_fixed_response" if same else "other_displacement"
    return "same_at_origin" if same else "same_displaced"


def comparison(record, trial, feedback, earlier, receipt):
    """Read a predeclared comparison from both original response pairs. Never upgrade a repeat to independence."""
    ref = record["event"]
    if feedback is None:
        require(trial is None, "Missing outcome of a predeclared comparison")
        return dict(state="unknown")
    require(feedback["event"] == ref, "Comparison names another receipt")
    if not trial:
        require(feedback.get("stage") in (None, "seed") and feedback.get("verdict") in (None, "unjudged"),
                "Post-hoc comparison has no frozen trial")
        return dict(state="not_requested", status=feedback["status"])
    seed, stage = trial["seed"], trial["stage"]
    source = earlier.get(seed)
    require(source and source["boundary"] == "continuous" and stage in ("repeat", "one_condition", "other_binding")
            and source["action"] == trial["source_action"] and trial["action"] == record["action"]
            and seed in trial["reads"] and source["before"] in trial["reads"]
            and source["action"]["id"] != 7 and record["action"]["id"] != 7,
            "Comparison lost its earlier full source or command")
    if stage == "repeat":
        require(source["action"] == record["action"] and record["group"] == seed == source["group"],
                "A repeat changed its full binding or confirmation group")
    expected = trial["expected"]
    window = expected["window"]
    require(window == source["published_window"], "Comparison changed the original response window")
    left = projected_response(receipt(source["before"]), receipt(seed), window)
    require(expected[window] == left, "Frozen response differs from its source projection")
    result = dict(seed=seed, source_action=source["action"], stage=stage, window=window,
                  status=feedback["status"], seed_group=source["group"], group=record["group"],
                  different_groups=(source["group"] != record["group"] if source["group"] and record["group"] else None))
    if record["boundary"] != "continuous":
        require(feedback["status"] == "scene_boundary" and feedback.get("verdict") is None,
                "Cross-boundary comparison credited a result")
        return dict(result, state="unread", reason=record["boundary"])
    require(feedback["stage"] == stage and feedback["status"] != "scene_boundary", "Comparison changed its stage")
    right = projected_response(receipt(record["before"]), receipt(ref), window)
    if "actual" in feedback:
        require(feedback["actual"]["window"] == window and feedback["actual"][window] == right,
                "Comparison substituted its observed output")
    rebound = None
    if stage == "other_binding" and expected["changed"] and expected["origin"] is not None:
        origin = projected_response(receipt(source["before"]), receipt(seed), "ordered")["origin"]
        rebound = [x + record["action"][k] - source["action"][k] for x, k in zip(origin, ("x", "y"), strict=True)]
        require(rebound == expected["rebound_origin"], "Changed the point for a rebound click")
    verdict = projected_verdict(left, right, window, stage, rebound)
    require(feedback["verdict"] == verdict, "Comparison verdict differs from public responses")
    return dict(result, state="unread" if verdict == "unresolved" else "comparable", verdict=verdict)


def link_controls(rows, control):
    """Audited by control_report. Retirements belong to the affected grant, even on another paid action."""
    events = {r["event"]: r for r in rows}
    grants = {}
    for r in rows:
        r.update(scopes=[], opportunities=[], revoked=[])
    for c in control["receipts"]:
        row = events[c["event"]]
        require(row["action"] == c["action"] and row["before"] == c["before"] and row["group"] == c["group"],
                "Control scope detached from paid action")
        if c["issued"]:
            require(c["issued"] not in grants, "Duplicate authorization")
            grants[c["issued"]] = (row, c)
        row["scopes"].append(c)
    for field, key in (("opportunities", "opportunities"), ("withdrawals", "revoked")):
        for item in control[field]:
            row = events[item["event"]]
            origin, issuance = grants[item["grant"]]
            require(origin["step"] <= row["step"] and issuance["scope"] == item["scope"],
                    "Inactive control or withdrawal without source")
            if key == "opportunities":
                require(origin["step"] < row["step"] and origin["action"] == item["action"] and
                        (not item["confirmed"] or row["action"] == item["action"]), "Revisit changed binding")
            row[key].append(dict(item, action=origin["action"], grant_event=origin["event"]))
    for r in rows:
        require(r["reported_grants"] == sum(bool(c["issued"]) for c in r["scopes"]),
                "Reported grants differ from the audited scoped control evidence")


def layer_counts(rows, action):
    paid = [r for r in rows if r["action"]["id"] == action]

    def gather(key):
        return [v for r in rows for v in r[key] if v["action"]["id"] == action]

    proposals, queries = gather("offers"), gather("query_offers")
    scopes, opportunities, revoked = gather("scopes"), gather("opportunities"), gather("revoked")
    adoptions = [c for c in scopes if c["controlled"] and c["grant"]]
    effects = [r["effects"] for r in paid]
    counts = Counter(ports=0, read=0, unread=0, numeric_zero=0, individually_read_supported=0)
    statuses = Counter(supported=0, refuted=0, unknown=0, inapplicable=0)
    read, unread = Counter(), Counter()
    for e in effects:
        if e["state"] != "unknown":
            counts.update(e["counts"])
            statuses.update(e["statuses"])
            read.update(e["read_outcomes"])
            unread.update(e["unread_outcomes"])
    return dict(
        candidate_rows=sum(len(p["candidates"]) for p in proposals), proposed_commands=len(proposals),
        ready_commands=sum(bool(p["ready"]) for p in proposals), query_proposals=len(queries),
        query_served=sum(p["served"] for p in queries), query_selected=sum(p["selected"] for p in queries),
        query_changed=sum(r["query_changed"] for r in paid),
        bound_input=sum(r["binding"] in ("click_object", "spatial_forecast") for r in paid),
        binding_unknown=sum(r["binding"] in ("click_ambiguous", "unresolved", "click_unread") for r in paid),
        phases_read=sum(n is not None for r in paid for n in r["phase_changes"]),
        phases_unread=sum(n is None for r in paid for n in r["phase_changes"]),
        unchanged_phases=sum(n == 0 for r in paid for n in r["phase_changes"]),
        unread=len(paid)-sum(r["readable"] for r in paid),
        port_states=Counter(e["state"] for e in effects), known_ports=counts, port_statuses=statuses,
        read_outcomes=read, unread_outcomes=unread,
        visible_pairs=sum(bool(r["contrast"]["reference"]) for r in paid),
        comparisons=Counter(r["comparison"]["state"] for r in paid),
        comparable=sum(r["comparison"]["state"] == "comparable" for r in paid),
        comparable_other_group=sum(r["comparison"]["state"] == "comparable" and
                                   r["comparison"]["different_groups"] is True for r in paid),
        scope_receipts=len(scopes), scope_statuses=Counter(c["status"] for c in scopes),
        scope_outside_support=sum(bool(c["outside"] and c["group"] and c["verified"] and not c["conflict"]
                                       and c["status"] == "supported") for c in scopes),
        grants=sum(bool(c["issued"]) for c in scopes), active_reencounters=len(opportunities),
        ready_reencounters=sum(c["ready"] for c in opportunities),
        eligible_reencounters=sum(c["eligible"] for c in opportunities),
        confirmed_reencounters=sum(c["confirmed"] for c in opportunities),
        selected_adoptions=len(adoptions), independently_supported=sum(c["independent_adoption"] for c in adoptions),
        independently_refuted=sum(c["independent_refutation"] for c in adoptions),
        unread_adoptions=sum(c["status"] == "unread" for c in adoptions), withdrawals=len(revoked),
        shared_withdrawals=sum(c["shared"] for c in revoked),
        interpretation_withdrawals=sum(r["interpretation_withdrawals"] for r in paid))


def layers(rows):
    domains = action_domains(rows)
    for i in ACTIONS:
        domain = domains[str(i)]
        domain.update(layer_counts(rows, i))
        require(domain["control_adoptions"] in (None, domain["selected_adoptions"]) and
                domain["independent_support"] in (None, domain["independently_supported"])
                and domain["reported_grants"] == domain["grants"], "Scope counts differ from domain coverage")
    return domains


def split_windows(rows, windows, control):
    require([r["step"] for r in rows] == list(range(1, len(rows)+1))
            and len(set(r["event"] for r in rows)) == len(rows), "Repeated or missing ordinary step")
    output = []
    for start, audited in zip(range(0, len(rows), WINDOW_SIZE), windows, strict=True):
        part = rows[start:start+WINDOW_SIZE]
        first, last = part[0]["step"], part[-1]["step"]
        require((audited["start"], audited["end"]) == (first, last), "Different verified ordinary window")
        output.append(dict(first=first, last=last, tail=len(part) < WINDOW_SIZE,
                           events=[r["event"] for r in part], domains=layers(part)))
    full = layers(rows)
    for key in ("scope_receipts", "grants", "active_reencounters", "ready_reencounters", "eligible_reencounters",
                "confirmed_reencounters", "selected_adoptions", "independently_supported", "independently_refuted",
                "unread_adoptions", "withdrawals"):
        expected = len(control[key]) if key == "withdrawals" else control[key]
        require(sum(d[key] for d in full.values()) == expected ==
                sum(d[key] for w in output for d in w["domains"].values()), "Control counts do not reconcile")
    return full, output


def audit_session(directory, *, lineage=False):
    """The verified diagnostic selects the actual attempt, including a transport retry if any."""
    capture = checked_capture(directory)
    public, summary = capture["public"], capture["summary"]
    origin = summary["origin"]
    game = summary["game_id"]
    require(origin["attempt_completed_or_won"] and origin["replay_verified"] and summary["source_unchanged"]
            and not summary["unverified_questions"] and game == directory.name, "Incomplete ordinary diagnosis")
    verified = verify_capture_windows(capture, audit_game, compact=True)
    coverage = verified["action_coverage_v19"]
    recorded = audit_capture(public, game)
    require(verified["terminal_diagnosis"] and coverage["independent_model_complete"]
            and recorded["launch_state"] == "FINISHED" and recorded["commit"] == origin["commit"]
            and recorded["build"] == origin["source_sha256"] and recorded["resets"] == verified["resets"]
            and recorded["cognitive_manifest"] == coverage["origin"]["manifest"]
            and summary["actual_actions"] == len(recorded["trace"]), "Mismatched capture identity or coverage")

    control = verified["scoped_control"]
    joined = command_evidence(public, recorded, coverage, control, verified["windows"], lineage=lineage)
    resets = [r for r, (command, _) in zip(capture["receipts"], capture["trace"], strict=True) if not command["id"]]
    require(len(resets) == recorded["resets"], "Reset inventory mismatch")
    return dict(**joined, game=game, source=recorded["source"], origin=origin, through=recorded["through"],
                chain=recorded["event_chain"], manifest=recorded["cognitive_manifest"],
                state=verified["state"], win=verified["win"], resets=resets, ordinary=len(joined["trace"]),
                budget=summary["build"]["ordinary_action_budget"],
                launch_build=sha256(json.dumps(summary["build"]["launch_build"], sort_keys=True).encode()).hexdigest(),
                control={k: v for k, v in control.items() if not isinstance(v, list)})


def command_evidence(public, recorded, coverage, control, audited_windows, *, lineage):
    """Bind one already audited prefix to the same ordered receipts and exact candidate commands."""
    @lru_cache(maxsize=16)
    def receipt(ref):
        event = load(public / "events" / (ref + ".json"))
        require(event["event_id"] == ref and event["completion"] == "confirmed", "Wrong public receipt")
        return json.loads(public_blob(public, event["response_blob"]))

    history = QueryLineage() if lineage else None
    rows = recorded["trace"]
    earlier = {}
    join = ("step", "event", "before", "command", "action", "key", "menu", "offered", "ready", "question",
            "check_sha256", "group", "unit", "readable", "isolated", "reported_grants")
    for row, verified_row in zip(rows, coverage["observations"], strict=True):
        require(verified_row["reviewed"] and row["check_sha256"] and
                all(row[k] == verified_row[k] for k in join) and row["dispatch"] == verified_row["decision_sha256"],
                "Window observations do not match the exact verified command")
        name = row["command"] + ".json"
        decision = load(public / "decisions" / name, row["dispatch"])
        raw = (public / "checks" / name).read_bytes()
        require(sha256(raw).hexdigest() == row["check_sha256"], "Outcomes changed since verification")
        check = read_public_check(public, name, raw=raw, revision_headers=True)
        row.update(candidate_index(decision, row))
        row.update({k: verified_row[k] for k in ("reviewed", "binding", "boundary", "motion", "control_adoptions",
                                                 "independent_support") if k in verified_row})
        row["reported_revisits"] = row.pop("revisits")
        row["effects"] = effect_counts(check, row["event"])
        row["published_window"] = ((check.get("effect_comparison") or {}).get("actual") or {}).get("window")
        row["comparison"] = comparison(row, decision.get("effect_comparison"), check.get("effect_comparison"),
                                       earlier, receipt)
        row["before_level"] = receipt(row["before"])["levels_completed"]
        row["after_level"] = receipt(row["event"])["levels_completed"]
        if history is not None:
            history.observe(row, decision, check, continuous_history(row, receipt(row["before"]), receipt(row["event"])))
        earlier[row["event"]] = row
    link_controls(rows, control)
    domains, windows = split_windows(rows, audited_windows, control)
    for action, result in domains.items():
        base = coverage["domains"][action]
        require(all(result[k] == v for k, v in base.items()), "Domain counts differ from independent coverage")
    extra = {}
    if history is not None:
        extra["query_lineage"] = history.report()
        for w in windows:
            w["lineage_counts"] = lineage_counts([history.events[ref] for ref in w["events"]])
    return dict(**extra, domains=domains, windows=windows, trace=rows)


def batch(sessions, requested):
    require([s["game"] for s in sessions] == requested and len(set(requested)) == len(requested) > 0,
            "Repeated or omitted game")
    builds = {(r["origin"]["commit"], r["origin"]["source_sha256"], r["launch_build"], r["budget"],
               r["origin"]["agent_template"], json.dumps(r["origin"]["diagnostic_overrides"], sort_keys=True))
              for r in sessions}
    require(len(builds) == 1, "Incompatible builds or budgets")
    commit, build, _, budget, _, _ = builds.pop()
    return dict(schema=1, scope="bounded_ordinary_diagnostics", commit=commit, build=build, budget=budget,
                ordinary=sum(r["ordinary"] for r in sessions), resets=sum(len(r["resets"]) for r in sessions),
                earlier_charges=sum(r["origin"]["earlier_charges"] for r in sessions),
                windows=sum(len(r["windows"]) for r in sessions),
                tails=sum(w["tail"] for r in sessions for w in r["windows"]), sessions=sessions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Root with one verified diagnostic directory per game")
    parser.add_argument("--games", nargs="+", help="Full public game IDs, defaults to all 25")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--lineage", action="store_true", help="Trace prior blocked duties and actual later uses")
    args = parser.parse_args()
    suite = tomllib.loads(SUITE.read_text())["game_ids"]
    games = args.games or suite
    require(len(set(suite)) == len(suite) == 25 and set(games) <= set(suite) and len(set(games)) == len(games),
            "Unknown or repeated public game")
    require(not args.output.resolve().is_relative_to(args.root.resolve()), "Write only outside the source archive")
    reports = []
    for game in games:
        report = audit_session(args.root / game, lineage=args.lineage)
        reports.append(report)
        print(game, report["origin"]["commit"][:10], report["ordinary"], len(report["windows"]), flush=True)
    ledger = batch(reports, games)
    args.output.write_text(json.dumps(ledger, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    print(ledger["ordinary"], "ordinary,", ledger["windows"], "windows,", ledger["tails"], "tails")


if __name__ == "__main__":
    main()
