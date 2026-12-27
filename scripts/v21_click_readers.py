"""Trace confirmed ACTION6/ACTION7 inputs and their actual public readers. Read-only, no SDK calls."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import tomllib

from scripts.v14_click_binding import checked_click_binding, click_partition
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import (
    live_cognitive_progress, ordered_event_paths, public_blob, read_public_check, read_public_decision_and_prediction,
)
from scripts.v14_public_validation import (
    action_object_observation, checked_construction_sources, checked_phase_response_observation,
    checked_prefix_response, checked_question_outcomes, checked_transient_questions,
)
from scripts.v14_public_windows import original_launch_identity
from scripts.v19_action_category import checked_category
from scripts.v19_action_coverage import action_domains, check_domain, click_evidence, isolated_evidence, legal_key
from scripts.v20_target_audit import load, require
from scripts.v21_native_report import VisibleContrasts, visual_response
from scripts.v21_public25 import SUITE
from scripts.v21_queries import audit
from tests.bench.v14_computation_process import history_question_verifier, response_context
from tests.bench.v14_numeric_process import checked_endpoint_windows, digest


VISITS = {"visited_declared_public_binding", "visited_public_action", "visited_scheduled_public_binding"}


def bound_commands(decision, check, event):
    """Join contracts by exact question and command, never by an action ID alone."""
    action, ref = event["action"], event["event_id"]
    command = legal_key(action, [action["id"]])
    contracts = decision["question_contracts"]
    settlement = check["question_settlement"]
    rows = {r["question"]: r for r in settlement["questions"]}
    require(settlement["event"] == ref and len(rows) == len(settlement["questions"]) == len(contracts)
            and rows.keys() == {c["question"] for c in contracts}, "Changed question set")
    for c in contracts:
        r = rows[c["question"]]
        require(all(legal_key(x["action"], [action["id"]]) == command for x in (c, r)) and
                c["before_ref"] == event["before_ref"] and
                r["event"] == ref and r["attempted"] is True and
                all(c[k] == r[k] for k in ("action", "source", "before_ref", "queries")),
                "Question did not consume this exact confirmed command")
    return rows


def isolated_read(decision, check, event, phases):
    require(legal_key(event["action"], [7])[0] == 7, "Expected a seventh command")
    result = isolated_evidence(decision, check, event["event_id"])
    require(result["status"] == "verified" and not check.get("query_results") and
            not any(c["reason"] == "probe_blocked_query" for c in decision["question_contracts"]),
            "Seventh command entered a continuous experiment")
    return dict(**result, later_contracts=[], changed=[p["phase"] for p in phases if (p["from_before"] or {}).get("changed")],
                unread=[p["phase"] for p in phases if p["from_before"] is None])


def prefix_comparisons(decision, check, event, before, response, receipt, prediction):
    """A confirmed standalone ACTION7 can still leak into a later comparison."""
    contracts = [c for c in decision["question_contracts"]
                 if (c.get("public_query") or {}).get("kind") == "prefix_contrast_response"]
    if not contracts:
        return []
    rows = bound_commands(decision, check, event)
    comparisons = []
    for c in contracts:
        row = rows[c["question"]]
        q = c["public_query"]
        status, answer = checked_prefix_response(c, row, decision, event, before, response, receipt, prediction)
        require((status, answer) == (row["status"], row["reason"]), "Unconfirmed prefix comparison")
        references = dict.fromkeys([q["baseline_event"], q["baseline_before"], *q["baseline_history"],
                                    q["before"], *q["current_history"], event["event_id"]])
        isolated = [ref for ref in references if receipt(ref)[0]["action"]["id"] == 7]
        require(not isolated or "prefix_history_version" not in decision, "New comparison crossed an isolated receipt")
        comparisons.append(dict(question=c["question"], status=status, answer=answer,
                                version=decision.get("prefix_history_version", "legacy"), isolated_refs=isolated,
                                **{k: q[k] for k in ("baseline_event", "baseline", "prefix", "history_scope",
                                                      "baseline_history", "current_history")}))
    return comparisons


def affected_regions(frame, selected, effects, final):
    """Intersect reported write footprints with the input component. Never infer a moving identity."""
    part = selected["component"]
    cells = click_partition(frame)[0][part["root"]][1] if part else None
    def present(view, x, y):
        return type(x) is int and type(y) is int and 0 <= y < len(view) and 0 <= x < len(view[y])

    out = []
    for i, effect in enumerate(effects, 1):
        changed = {tuple(point) for point in effect["changed"]}
        require(len(changed) == len(effect["changed"]) and all(
            present(frame, x, y) and present(final, x, y) and frame[y][x] != final[y][x] for x, y in changed)
            and all(present(view, x, y) and type(color) is int and view[y][x] == color
                    for view, key in ((frame, "before"), (final, "after")) for x, y, color in effect[key]),
            "Reported effect differs from its original ordered frames")
        overlap = len(changed & cells) if cells is not None else None
        out.append(dict(index=i, family=effect["family"], cells=len(changed), in_input=overlap,
                        footprint=digest(sorted(changed))))
    return out


def verify_residuals(questions, event, prior, response):
    seen = set()
    for r in questions:
        body = {k: v for k, v in r.items() if k != "id"}
        require(r["event"] == event["event_id"] and r["blob"] == event["response_blob"]
                and r["before_ref"] == event["before_ref"]
                and legal_key(r["action"], prior["available_actions"]) == legal_key(event["action"], prior["available_actions"])
                and r["shape"] == [len(prior["frame"][-1]), len(prior["frame"][-1][0])]
                and r["points"] and all(type(x) is int and type(y) is int and
                                        0 <= x < r["shape"][1] and 0 <= y < r["shape"][0] for x, y in r["points"])
                and type(r["phase"]) is int
                and r["id"] == digest(body) and r["id"] not in seen and r["game"] == prior["game_id"]
                and r["level"] == prior["levels_completed"] and r["available"] == sorted(prior["available_actions"])
                and (r["window"] == "final" and r["phase"] == -1 or
                     r["window"] == "indexed" and 0 <= r["phase"] < len(response["frame"]) - 1),
                "Residual question changed coordinate, phase or source")
        seen.add(r["id"])
    checked_transient_questions(event, prior, response, questions)


def dependency_refs(record):
    """Only explicit references inside the hypothesis. Generic before_ref is not reuse."""
    if isinstance(record, dict):
        for key, value in record.items():
            if key in ("reads", "event_reads", "training") and isinstance(value, list):
                yield from (v for v in value if isinstance(v, str))
            elif key == "prior" and isinstance(value, str):
                yield value
            else:
                yield from dependency_refs(value)
    elif isinstance(record, list):
        for value in record:
            yield from dependency_refs(value)


def click_record(row, d, check, event, prior, response, trace, verified, endpoint_windows):
    feedback = check["public_relation_feedback"]
    require(feedback["event"] == event["event_id"] and feedback["before"] == event["before_ref"],
            "Effect feedback belongs to another public receipt")
    evidence = check["evidence"]
    require(evidence["action"] == event["action"] and evidence["event_ref"] == event["event_id"]
            and evidence["before_ref"] == event["before_ref"], "Reported effects use a different input")
    binding = click_evidence(trace, event, row["grid_to_screen"])
    address = binding["grid_to_screen"]
    raw = bound_commands(d, check, event)
    questions = []
    for c in d["question_contracts"]:
        q = raw[c["question"]]
        questions.append(dict(id=c["question"], source=c["source"], request=c["reason"],
                              status=q["status"], answer=q["reason"], checked=c["question"] in verified,
                              ports=len(c["queries"])))
    residuals = feedback["residual_questions"]
    verify_residuals(residuals, event, prior, response)
    sources = checked_construction_sources(check, event, prior, response, required=True)
    checked_phase_response_observation(check, event, prior, response)
    action = event["action"]
    batch = d.get("query_batch") or {}
    requests = [a for a in batch.get("attempts", ()) if any(b["action"] == action for b in a["bindings"])]
    proposals = [p for p in batch.get("proposals", ()) if p["action"] == action]
    settled = [o for a in check.get("query_results", ()) for o in a["outcomes"]]
    require({o["id"] for o in settled} == {i for p in proposals if p["served"] for i in p["requests"]},
            "Blocked click consumed an unrelated question")
    # A query, a confirmed output, and a residual for future synthesis can
    # coexist on the same command. They must keep separate denominators.
    row["click"] = dict(
        input=binding, phases=trace["phases"],
        mapping="public_component" if address["mappings"] else "unread",
        command="ACTION6:{}:{}".format(*binding["screen"]),
        input_lineage=(feedback.get("binding") or {}).get("lineage"),
        interpretation_uses=len(check["action_object_unit"].get("interpretation_uses", ())),
        visual=visual_response(event, prior, response), consumers=questions,
        checked_reads=[q["request"] for q in questions if q["checked"] and
                       q["answer"] not in VISITS and q["status"] == "resolved"],
        pending=[q["request"] for q in questions if q["status"] == "pending"],
        unchecked=[q["request"] for q in questions if not q["checked"]],
        blocked=dict(requests=[a["id"] for a in requests], proposals=len(proposals),
                     served=sum(p["served"] for p in proposals), outcomes=settled),
        effects=affected_regions(prior["frame"][-1], trace["selected"], evidence["effects"], response["frame"][-1]),
        comparison=(check.get("effect_comparison") or {}).get("status"),
        producer=(feedback.get("producer") or {}).get("key"),
        transitions=len(feedback.get("transition_observations", ())),
        phase_response=bool(feedback.get("phase_response")),
        endpoint_reads=Counter(w["window"] for w in endpoint_windows),
        construction=Counter(s["origin"]["reason"] for s in sources),
        source_ids=[s["id"] for s in sources], residual_ids=[q["id"] for q in residuals],
        residuals=Counter(q["window"] for q in residuals),
        residual_phases=sorted({q["phase"] for q in residuals}),
        unresolved=feedback.get("unresolved", []), later_contracts=[])


def window_counts(rows):
    clicks = [r["click"] for r in rows if "click" in r]
    isolated = [r["isolation"] for r in rows if "isolation" in r]
    domains = action_domains(rows)
    for action, domain in domains.items():
        paid = [r for r in rows if str(r["action"]["id"]) == action]
        domain.update(visible_contrasts=Counter(r["contrast"]["kind"] for r in paid),
                      reported_control_choices=sum(r["control"] for r in paid),
                      reported_control_revisits=sum(r["revisits"].get(action, 0) for r in rows),
                      interpretation_withdrawals=sum(r["interpretation_withdrawals"] for r in paid))
    grid_counts = {}
    grids = [r["grid_to_screen"] for r in rows if "grid_to_screen" in r]
    if grids:
        grid_counts = dict(
            grid_evidence=Counter(g["evidence"] for g in grids), grid_points=sum(g["point_count"] for g in grids),
            grid_multi_unit_points=sum(g["multi_unit"] for g in grids),
            grid_kinds=sum((Counter(g["counts"]) for g in grids), Counter()),
            grid_mapped=sum(bool(c["input"]["grid_to_screen"]["mappings"]) for c in clicks),
            grid_multi_unit=sum(len(c["input"]["grid_to_screen"]["mappings"]) > 1 for c in clicks))
    return dict(
        **grid_counts, domains=domains, first=rows[0]["step"], last=rows[-1]["step"], ordinary=len(rows),
        verdicts=Counter(r["verdict"] for r in rows),
        local_effect=sum(r["local_effect"] for r in rows), proposals=sum(r["proposals"] for r in rows),
        any_unresolved=sum(bool(r["unresolved"]) for r in rows),
        menu6=sum(6 in r["menu"] for r in rows), menu7=sum(7 in r["menu"] for r in rows),
        offers6=sum(6 in r["offered"] for r in rows), offers7=sum(7 in r["offered"] for r in rows),
        offered_points=sum(len(r["offered6"]) for r in rows), ready_points=sum(len(r["ready6"]) for r in rows),
        clicks=len(clicks), coordinates=len({tuple(c["input"]["screen"]) for c in clicks}),
        roles=Counter(c["input"]["kind"] for c in clicks), visual=Counter(c["visual"] for c in clicks),
        primary=Counter(r["primary"] for r in rows if "click" in r),
        checked=sum(bool(c["checked_reads"]) for c in clicks),
        checked_contracts=sum(len(c["checked_reads"]) for c in clicks),
        checked_and_pending=sum(bool(c["checked_reads"] and c["pending"]) for c in clicks),
        unserved_residual=sum(bool(c["residuals"]) and not c["checked_reads"] for c in clicks),
        checked_kinds=Counter(k for c in clicks for k in set(c["checked_reads"])),
        pending=sum(bool(c["pending"]) for c in clicks),
        unchecked=sum(bool(c["unchecked"]) for c in clicks),
        blocked_attempts=sum(bool(c["blocked"]["requests"]) for c in clicks),
        blocked_served=sum(bool(c["blocked"]["served"]) for c in clicks),
        registered=sum(bool(c["construction"]) for c in clicks),
        residual=sum(bool(c["residuals"]) for c in clicks),
        unresolved=sum(bool(c["unresolved"]) for c in clicks),
        reasons=Counter(reason for c in clicks for reason in set(c["unresolved"])),
        effect=sum(bool(c["effects"]) for c in clicks),
        off_input=sum(any(v["cells"] and v["in_input"] == 0 for v in c["effects"]) for c in clicks),
        producer=sum(c["producer"] is not None for c in clicks),
        transition=sum(bool(c["transitions"]) for c in clicks),
        later=sum(bool(c["later_contracts"]) for c in clicks),
        comparisons=sum(len(r.get("prefix_comparisons", ())) for r in rows),
        crossed7=sum(bool(c["isolated_refs"]) for r in rows for c in r.get("prefix_comparisons", ())),
        isolated=len(isolated), visible7=sum(bool(i["changed"]) for i in isolated),
        referenced7=sum(bool(i["later_contracts"]) for i in isolated),
        unread7=sum(bool(i["unread"]) for i in isolated))


def split_windows(rows):
    require([r["step"] for r in rows] == list(range(1, len(rows)+1)) and
            len({r["event"] for r in rows}) == len(rows), "Repeated or missing paid step")
    return [window_counts(rows[i:i+5]) for i in range(0, len(rows), 5)]


def audit_capture(public, game, *, expand_grid=False):
    public = Path(public)
    state = load(public / "supervision.json")
    require(original_launch_identity(public, state) == "verified", "Unverified native launch")
    session = load(public / "learning/session.json")
    require(not session["frozen"], "Cannot combine frozen reuse with ordinary interventions")
    # The existing checker binds sealed commands and reconstructs every V21
    # query, including unrelated commands competing for the same opportunity.
    snapshot = live_cognitive_progress(public, verify_receipts=True)
    require(snapshot and snapshot["committed_counts_match"], "Missing or inconsistent cognitive ledger")
    ledger = {r["event"]: r for r in snapshot["confirmed_actions"]}
    checked = audit(public)
    query_index = {r["event"]: r for r in checked["trace"]}
    groups = confirmation_groups(session)
    steps, earlier, inputs = [], set(), {}
    comparisons, visits = {}, {}
    chain, prior = sha256(), None
    contrasts = VisibleContrasts()
    paths = ordered_event_paths(public)
    events = {path.stem: load(path) for path in paths}

    @lru_cache(maxsize=32)
    def receipt(ref):
        e = events[ref]
        return e, json.loads(public_blob(public, e["response_blob"]))

    history_answer = history_question_verifier(public, receipt)
    for ref in events:
        event, response = receipt(ref)
        require(response["game_id"] == game and ref == event["event_id"] and event["completion"] == "confirmed"
                and event["before_ref"] == (prior[0]["event_id"] if prior else None), "Discontinuous capture")
        chain.update(sha256((public / "events" / (ref + ".json")).read_bytes()).digest())
        action = event["action"]
        if not action["id"]:
            contrasts = VisibleContrasts()
            prior = event, response
            earlier.add(ref)
            continue
        _, before = prior
        key = legal_key(action, before["available_actions"])
        name = event["command_ref"] + ".json"
        decision, prediction = read_public_decision_and_prediction(public, name)
        check = read_public_check(public, name, revision_headers=True)
        evidence = ledger[ref]["evidence"]
        seal = evidence.get("check_sha256")
        require(ledger[ref]["command"] == event["command_ref"] and ledger[ref]["response"] == event["response_blob"]
                and (not seal or sha256((public / "checks" / name).read_bytes()).hexdigest() == seal),
                "Cognitive closure changed during reader reconstruction")
        require(seal or key[0] not in (6, 7) and not any(
            (c.get("public_query") or {}).get("kind") == "prefix_contrast_response" for c in decision["question_contracts"]),
            "Cannot credit a click or prefix comparison without a closed cognitive verdict")
        require(check["event_ref"] == ref and decision["action"] == check["action"] == action and
                decision["before_ref"] == event["before_ref"] and ref in query_index,
                "Missing online query or wrong action")
        check_domain(decision, check, before["available_actions"], key)
        record_confirmation_group(groups, event, decision, check, receipt)
        arbitration = decision["task_arbitration"]
        choice = arbitration["choice"]
        require(legal_key(choice["action"], before["available_actions"]) == key, "Incorrect arbitration winner")
        candidates = [c for c in arbitration["candidates"] if c["action"]["id"] in before["available_actions"]]
        offered = {legal_key(c["action"], before["available_actions"]) for c in candidates}
        ready = {legal_key(c["action"], before["available_actions"]) for c in candidates if c.get("ready") is True}
        require(key in ready and key in offered, "Dispatch absent from the original ready candidates")
        grants = [q for q in check.get("control_qualifications", ())
                  if q.get("representative", q["question"]) == q["question"] and q.get("admitted")]
        revisits = {(str(c["action"]["id"]), grant) for c in candidates
                    if (grant := (c.get("control_use") or c.get("control_refutation") or {}).get("grant"))}
        grid = {}
        trace = checked_click_binding(decision, check, event, before, response, required=True,
                                      grid_report=grid, expand_grid=expand_grid)
        row = dict(step=len(steps)+1, event=ref, command=event["command_ref"], before=event["before_ref"],
                   action=action, menu=before["available_actions"], primary=choice["reason"], source=choice["source"],
                   key=list(key), group=groups[ref], question=choice["question"], control=bool(choice.get("control")),
                   verdict=ledger[ref]["verdict"], verdict_source=ledger[ref]["source"], check_sha256=seal,
                   reported_grants=len(grants), revisits=Counter(a for a, _ in revisits),
                   offered=sorted({k[0] for k in offered}), ready=sorted({k[0] for k in ready}),
                   offered6=sorted([x, y] for i, x, y in offered if i == 6),
                   ready6=sorted([x, y] for i, x, y in ready if i == 6),
                   contrast=contrasts.observe(event, before, response),
                   local_effect=sum(a["use"] == "local_effect" for a in query_index[ref]["attempts"]),
                   proposals=query_index[ref]["proposals"],
                   unresolved=(check.get("public_relation_feedback") or {}).get("unresolved", []),
                   response=event["response_blob"], dispatch=event["dispatch"]["decision_sha256"])
        if grid:
            require(grid["point_count"] == len(row["offered6"]),
                    "Click mapping lost a concrete candidate")
            row["grid_to_screen"] = grid
        row["prefix_comparisons"] = prefix_comparisons(decision, check, event, before, response, receipt, prediction)
        origin = response_context(before)
        visit = (origin, action["id"], action.get("x"), action.get("y"))
        observed = action_object_observation(event, prior, response, row["dispatch"])
        unit = check["action_object_unit"]
        require(all(unit[k] == v for k, v in observed.items()), "Action unit no longer binds ordered public frames")
        row.update(unit=unit["initial"]["unit"], isolated=key[0] == 7, binding="ordinary_command",
                   phase_changes=[(p["from_before"] or {}).get("changed") for p in observed["phases"]],
                   readable=any(p["from_before"] is not None for p in observed["phases"]),
                   interpretation_withdrawals=sum(len(c.get("withdrawals", ())) for c in unit["revisions"]),
                   category=check["action_category"]["status"])
        if key[0] in (6, 7):
            if key[0] == 7:
                row["binding"] = "isolated_command"
                checked_category(event, receipt, check)
                row["isolation"] = isolated_read(decision, check, event, observed["phases"])
                inputs[ref] = row["isolation"]
            else:
                windows = checked_endpoint_windows(decision, check, prediction, event, before, response,
                                                   earlier, support_questions=True)
                verified = checked_question_outcomes(
                    decision, check, event, before, response, windows, (), receipt=receipt,
                    prediction=prediction, comparisons=comparisons, first_binding=visit not in visits,
                    binding_visits=visits, history_groups=groups, history_answer=history_answer)
                click_record(row, decision, check, event, before, response, trace, verified, windows)
                del grid["address"]
                inputs[ref] = row["click"]
                row["binding"] = "click_" + row["click"]["input"]["kind"]
        # Count direct, explicit uses, not the mere appearance of an event as
        # the successor's current input or as global prediction provenance.
        for c in decision["question_contracts"]:
            for source in sorted(set(dependency_refs(c)) & inputs.keys()):
                if source not in (event["before_ref"], ref):
                    inputs[source]["later_contracts"].append(dict(step=row["step"], event=ref,
                                                                 question=c["question"], reason=c["reason"]))
        visits[visit] = ref
        steps.append(row)
        earlier.add(ref)
        prior = event, response
    require(steps and len(steps) == checked["actions"] and list(ledger) == [r["event"] for r in steps]
            and snapshot["confirmed"] == prior[0]["event_id"], "Incomplete confirmed ordinary prefix")
    return dict(game=game, source=str(public.resolve()), commit=state["implementation_commit"],
                build=state["solver_source_sha256"], launch_state=state["state"],
                cognitive_manifest=snapshot["receipt_verification"]["manifest"],
                event_chain=chain.hexdigest(), resets=len(events)-len(steps), through=prior[0]["command_ref"],
                totals=window_counts(steps), windows=split_windows(steps), trace=steps)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Campaign root containing GAME/[GAME/]public")
    parser.add_argument("--games", nargs="+", help="Only these full game IDs, otherwise all 25")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expand-click-grid", action="store_true", help="Include the address table for all candidates")
    args = parser.parse_args()
    suite = tomllib.loads(SUITE.read_text())["game_ids"]
    games = args.games or suite
    require(len(set(suite)) == len(suite) == 25 and set(games) <= set(suite) and len(games) == len(set(games)),
            "Unknown or repeated public game")
    rows = []
    for game in games:
        root = args.root / game
        options = [p for p in (root/"public", root/game/"public") if p.is_dir()]
        require(len(options) == 1, "Missing or ambiguous native input for " + game)
        rows.append(audit_capture(options[0], game, expand_grid=args.expand_click_grid))
        print(game, rows[-1]["commit"][:10], rows[-1]["totals"]["ordinary"],
              rows[-1]["totals"]["clicks"], rows[-1]["totals"]["isolated"], flush=True)
    require(not any(args.output.resolve().is_relative_to(Path(row["source"])) for row in rows),
            "Refusing to write a report over the public evidence")
    args.output.write_text(json.dumps(rows, ensure_ascii=False, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
