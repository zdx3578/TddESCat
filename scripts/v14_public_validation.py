"""Capture bounded public-game comparisons and grade the full P44 receipt chain."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import statistics
import tomllib

from scripts.evaluate_public25 import prepare_cases, evaluate_game, official_bundle, sha256_file
from scripts.check_v13_process import audit_case, check_profile, check_command_binding, public_response
from tests.bench.check_public25 import source_manifest
from tddesc_tools.public_run import compute_paths
from tddesc_tools.isolation import validate_public_access
from tddesc_tools.suite import learning_build_identity
from tests.bench.check_real_public import frozen_public_experiment, public_scorecard_win
from tests.bench.measurement_audit import receipts
from tddesc_tools.run import STATUS_EXIT, aggregate_status, read_task, runtime_paths, worktree_digest, write_json


def diagnostic(root, args):
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    if args.game not in suite["game_ids"] or args.budget < 1:
        raise ValueError("Unknown game or invalid action budget")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    runtime = runtime_paths(root)
    template = args.agent.resolve()
    identity = {"git_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
                "solver_sources": worktree_digest(root, sources_only=True),
                "agent_template": hashlib.sha256(template.read_bytes()).hexdigest(),
                "game": args.game, "ordinary_action_budget": args.budget, "scope": "development"}
    write_json(out / "identity.json", identity)
    prepare_cases(out, [args.game], template, suite, args.bundle.resolve())
    case = out / args.game
    cfg = case / "agent.toml"
    lines = cfg.read_text().splitlines()
    options = [i for i, line in enumerate(lines) if line.startswith("max_ordinary_actions = ")]
    if options:
        assert len(options) == 1
        lines[options[0]] = f"max_ordinary_actions = {args.budget}"
    else:
        lines.insert(lines.index("[execution]") + 1, f"max_ordinary_actions = {args.budget}")
    cfg.write_text("\n".join(lines) + "\n")
    result = evaluate_game(case, args.game, runtime)
    public = case / result.get("selected_attempt", "") / "public"
    try:
        actual = audit_game(public, args.game) if (public / "events").is_dir() else {"error": "no_confirmed_trace"}
    except (OSError, KeyError, AssertionError, ValueError) as exc:
        actual = {"error": type(exc).__name__, "detail": str(exc)}
    source_at_end = worktree_digest(root, sources_only=True)
    actions = actual.get("ordinary_actions", 0)
    finished = (
        result.get("worker_exit") == 0 and result.get("capture_exit") == 0 and result.get("verified") is True
        and 0 < actions <= args.budget and (actions == args.budget or actual.get("WIN") is True)
        and source_at_end == identity["solver_sources"]
    )
    write_json(out / "diagnostic.json", {"environment_run": result, "independent_verification": actual,
        "solver_sources_at_end": source_at_end, "budget_completed_or_won": finished, "P44": "single-game diagnostic"})
    return 0 if finished else 1


def selected_public_supports(frame, point, previous):
    """Separate two simultaneously visible instances even after a history change."""
    cells={(x,y) for y,row in enumerate(frame) for x in range(len(row))}
    selected=None
    co_visible=[]
    while cells:
        start=cells.pop()
        color=frame[start[1]][start[0]]
        found={start}
        todo=[start]
        while todo:
            x,y=todo.pop()
            for q in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)):
                if q in cells and frame[q[1]][q[0]] == color:
                    cells.remove(q)
                    found.add(q)
                    todo.append(q)
        encoded=bytes([color])+b"".join(bytes(q) for q in sorted(found))
        digest=hashlib.sha256(encoded).hexdigest()
        if digest in previous:
            co_visible.append(digest)
        if point in found:
            selected=digest
    return selected,co_visible


def semantic_digest(value):
    encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(encoded.encode()).hexdigest()


def has_public_component(frame, cells):
    """Check the entire bound monochrome component against public pixels."""
    if not cells:
        return False
    x, y, color = next(iter(cells))
    if not (0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == color):
        return False
    todo, found = [(x, y)], {(x, y, color)}
    while todo:
        x, y = todo.pop()
        for a, b in ((x+1,y), (x-1,y), (x,y+1), (x,y-1)):
            cell = (a,b,color)
            if 0 <= b < len(frame) and 0 <= a < len(frame[b]) and frame[b][a] == color and cell not in found:
                if cell not in cells:
                    return False
                found.add(cell)
                todo.append((a,b))
    return found == cells


def independently_read_port(q, row, before, after):
    actual = row.get("raw_value")
    if row.get("observable") is not True or actual is None or q["holds"] is None:
        return None
    family = q["channel"].split("-", 1)[0]
    if family not in ("translation", "pigment") or not isinstance(q["operand"], list):
        return None
    old = {tuple(c) for c in q["operand"]}
    if not old or not has_public_component(before, old):
        return None
    if family == "translation":
        dx, dy = actual
        new = {(x+dx, y+dy, c) for x,y,c in old}
    else:
        new = {(x,y,actual) for x,y,c in old}
    if not has_public_component(after, new) or (new != old and
            (has_public_component(before, new) or has_public_component(after, old))):
        return None
    expected = "supported" if ((actual == q["value"]) == q["holds"]) else "refuted"
    if row["status"] in ("supported", "refuted") and row["status"] != expected:
        raise ValueError("Scoped model agreement contradicts the public pixels")
    x0, y0 = min(p[0] for p in old), min(p[1] for p in old)
    return {"support": sorted(old), "template": sorted((x-x0,y-y0,c) for x,y,c in old)}


def checked_query_contracts(decision, check, prediction, event, prior, response, earlier):
    if "adopted_proofs" not in decision:
        return [], []
    choice = (decision.get("task_arbitration") or {}).get("choice", {})
    frozen = prediction.get("predicted_values", {})
    queries = {q["query_ref"]: q for q in decision.get("effect_declarations", [])}
    endpoint = {q["query_ref"]: q for t in (decision.get("public_relation_task") or {}).get("transitions", [])
                for q in t.get("query_refs", [])}
    adopted = set()
    for proof in decision["adopted_proofs"]:
        ref = proof["query_ref"]
        q = endpoint[ref] if proof["kind"] == "endpoint" else queries[ref]
        if (proof != frozen.get("control-proof-"+ref) or proof["before_ref"] != event["before_ref"] or
                proof["action"] != event["action"] or proof["question"] != choice.get("question") or
                proof["consumer"] != choice.get("source") or choice.get("control") is not True or
                (proof["kind"]=="effect" and "qualification" in q and
                 (proof.get("qualification")!=q["qualification"] or proof.get("definition")!=q["definition"])) or
                any(proof[k] != q[k] for k in ("definition_version","semantic_digest","operand","phase","window"))):
            raise ValueError("Control proof differs from the winning proposal or its frozen prediction")
        adopted.add(ref)
    if any(frozen.get("question-"+c["question"])!=c for c in decision.get("question_contracts",())):
        raise ValueError("Served question differs from its pre-command contract")
    for c in decision.get("question_contracts",()):
        model=c.get("model")
        if model:
            name=model["kind"]+"_prediction"
            forecast=decision.get(name) or {}
            target=forecast.get("model_ref")
            if model.get("ticket"):
                matches=[t for t in forecast.get("future_tests",()) if t["id"]==model["ticket"]]
                if len(matches)!=1:
                    raise ValueError("The frozen history request lacks its multi-step forecast")
                target=matches[0]["model_ref"]
            if (forecast.get("digest")!=model["digest"] or target!=model["model_ref"] or
                    frozen.get(name)!=model["digest"] or forecast.get("before_ref")!=event["before_ref"] or
                    forecast.get("action")!=event["action"]):
                raise ValueError("Scientific question lost its pre-dispatch model prediction")
    facts = []
    for row in check.get("effect_query_checks", []):
        q = queries[row["query_ref"]]
        ref = semantic_digest(dict(definition_version=q["definition_version"], obligation={"definition":q["definition"],"port":q["port"]},
            binding=q["operand"],before_ref=event["before_ref"],action=event["action"],context=q["context"],window=q["window"],phase=q["phase"]))
        pre = frozen.get("claim-"+ref, {})
        if (ref != q["query_ref"] or q["action"] != event["action"] or q["before_ref"] != event["before_ref"] or
                q["definition_version"] != row["definition_version"] or q["semantic_digest"] != row["semantic_digest"] or
                ("qualification" in q and (pre.get("qualification")!=q["qualification"] or row.get("qualification")!=q["qualification"])) or
                any(pre.get(k) != q[k] for k in ("value","holds","channel","definition_version","before_ref","phase","window"))):
            raise ValueError("Query changed between forecast and receipt")
        if row["status"] not in ("supported","refuted") or q["guard"] != "proven" or q["window"] != "final":
            continue
        role = independently_read_port(q,row,prior["frame"][-1],response["frame"][-1])
        if role and q["reads"] and set(q["reads"]) <= earlier:
            facts.append(dict(role,ref=ref,version=q["definition_version"],semantics=q["semantic_digest"],
                              port=q["port"],status=row["status"],adopted=ref in adopted,reads=q["reads"]))
    return facts, sorted(adopted)


def revision_witnesses(events):
    sources, revisions, witnesses = {}, {}, []
    for event in events:
        for row in event["verified_ports"]:
            key = (row["version"], row["semantics"], row["port"])
            if row["adopted"] and row["status"]=="supported":
                for source, contradiction, change in revisions.get(key, []):
                    witnesses.append({"prior":source["event"],"counterexample":contradiction,
                        "old_definition":change["withdrawn"],"new_definition":row["version"],
                        "adopted_query":row["ref"],"new_action":event["action"],"confirmed_successor":event["event"]})
            if row["status"] == "supported":
                if not row["adopted"]:
                    continue
                sources.setdefault(key, []).append({**row,"event":event["event"],"level":event["level"]})
                continue
            for change in event["revisions"]:
                if row["ref"] not in change.get("refuted_queries", ()) or not change.get("domain_continuous"):
                    continue
                if (change["event_ref"] != event["event"] or change["withdrawn"] != row["version"] or
                        change["parent_semantics"] != row["semantics"] or any(
                            semantic_digest(change[meaning]) != change[digest] for meaning,digest in
                            (("parent_meaning","parent_semantics"),("replacement_meaning","replacement_semantics")))):
                    raise ValueError("Invalid definition revision lineage")
                if change["parent_semantics"] == change["replacement_semantics"]:
                    continue
                for source in sources.get(key, []):
                    if source["template"] != row["template"] or source["event"] == event["event"]:
                        continue
                    cross_level = source["level"] < event["level"]
                    co_visible = source["support"] != row["support"] and has_public_component(
                        event["prefix_frame"], {tuple(p) for p in source["support"]})
                    if cross_level or co_visible:
                        new = (change["replacement"],change["replacement_semantics"],row["port"])
                        revisions.setdefault(new, []).append((source,event["event"],change))
    return witnesses


def check_ledger(decision, check, event, prior, response, preceding_pending):
    settled = check.get("question_settlement")
    if settled is None or "question_contracts" not in decision:
        return None
    data = check["coverage"]
    domain = data["domain"]
    ready = decision["task_arbitration"]
    frozen = {c["question"]:c for c in decision["question_contracts"]}
    outcomes = {r["question"]:r for r in settled["questions"]}
    pending = set(settled["before"])
    if (decision["pending_before"] != settled["before"] or preceding_pending is not None and pending != preceding_pending
            or settled["event"] != event["event_id"] or data["intervention"] != event["event_id"]
            or data["action"] != event["action"] or data["before"] != event["before_ref"]
            or sorted(domain["available"]) != sorted(prior["available_actions"]) or domain["level"] != prior["levels_completed"]
            or domain["parameter_count"] != sum(4096 if a==6 else 1 for a in prior["available_actions"])
            or set(frozen) != set(ready["served"]) or set(outcomes) != set(frozen)
            or len(outcomes)!=len(settled["questions"]) or len(frozen)!=len(decision["question_contracts"])
            or ready["choice"]["question"] not in frozen):
        raise ValueError("Public action domain or question settlement is inconsistent")
    frames = [{"ordinal":i,"blob":event["response_blob"],"shape":[len(f),len(f[0])]} for i,f in enumerate(response["frame"])]
    evidence = check["evidence"]
    if (data["ordered_frames"] != frames or data["unexplained_pixels"] != len(evidence["residual"])
            or data["role_alternatives"] != evidence["alternatives"]):
        raise ValueError("Coverage ledger changed the public trajectory or unresolved evidence")
    outputs = {r["query_ref"]:r for r in check["effect_query_checks"]}
    declarations = {q["query_ref"]:q for q in decision.get("effect_declarations", ())}
    if set(declarations) != set(outputs) or {r["query_ref"] for r in data["queries"]} != set(outputs):
        raise ValueError("Coverage ledger omitted a frozen effect query")
    for unit in data["queries"]:
        ref = unit["query_ref"]
        q = declarations[ref]
        if (unit["role"] != q["operand"] or unit["pre_action_references"] != q["reads"] or
                unit["expected"] != q["value"] or unit["asserted"] != q["holds"] or unit["verdict"] != outputs[ref]["status"]):
            raise ValueError("Role, context or verdict differs from its frozen query")
    for key, contract in frozen.items():
        row = outcomes[key]
        if (row["attempted"] is not True or row["event"] != event["event_id"] or
                any(contract[k] != row[k] for k in ("source","before_ref","action","queries")) or
                contract["action"] != event["action"] or contract["before_ref"] != event["before_ref"]):
            raise ValueError("Question outcome was assigned to a different intervention")
        if row["status"] == "pending":
            pending.add(key)
        elif row["status"] == "resolved":
            pending.discard(key)
        else:
            raise ValueError("Unknown question settlement status")
    if pending != set(settled["after"]):
        raise ValueError("Unanswered scientific question lost across confirmed receipt")
    return pending


def original_play_counts(prefix):
    plays = []
    for event, packet in prefix:
        fresh = event["action"]["id"] == 0 and (not plays or packet.get("full_reset") is True)
        if fresh:
            plays.append({"game":packet["game_id"],"guid":packet["guid"],"actions":0,"resets":0})
        elif not plays or plays[-1]["guid"]!=packet["guid"] or plays[-1]["game"]!=packet["game_id"]:
            raise ValueError("Resumption crosses an unobserved game or play")
        else:
            reset = event["action"]["id"] == 0
            if reset and packet.get("full_reset") is not False:
                raise ValueError("Ambiguous public RESET in resumed prefix")
            plays[-1]["actions"] += 1
            plays[-1]["resets"] += int(reset)
        plays[-1].update(state=packet["state"],level=packet["levels_completed"])
    return plays


def confirmed_resumptions(public, ledger_events, obligations, paths):
    def blob(ref):
        if not isinstance(ref,str) or len(ref)!=64 or any(c not in "0123456789abcdef" for c in ref):
            raise ValueError("Invalid resumption blob reference")
        raw=(public/"blobs"/ref).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=ref:
            raise ValueError("Resumption source digest mismatch")
        return json.loads(raw)
    result=[]
    for marker in sorted((public/"learning/online-resumes").glob("*.json")):
        receipt=json.loads(marker.read_bytes())
        watermark=receipt["watermark"]
        first=next((r for r in obligations if r["before"]==watermark),None)
        if watermark not in ledger_events or not first:
            continue
        token=receipt.get("resume_id","")
        if len(token)!=32 or any(c not in "0123456789abcdef" for c in token):
            continue
        origin=public.parent/"private/online-resumes"/(token+".json")
        if not origin.is_file():
            continue
        native=json.loads(origin.read_bytes())
        proof=receipt["transport"]
        if (origin.is_symlink() or origin.stat().st_mode & 0o077 or native["resume_id"]!=token or
                native["interrupted"]!=receipt["supervision"] or native["supervisor"]!=receipt["supervisor"] or
                native["native_access_sha256"]!=sha256_file(public/"native-access.json") or
                native["interrupted"]["state"] not in ("RUNNING","FAILED") or
                (native["last_command"] or "")>=first["command"]):
            raise ValueError("The coordinator did not attest this interrupted native session")
        manifest=blob(receipt["cognitive_manifest"])
        before=[]
        for event_path in paths:
            event=json.loads(event_path.read_bytes())
            packet=public_response(public,event)
            before.append((event,{k:packet[k] for k in ("game_id","guid","state","levels_completed","full_reset") if k in packet}))
            if event["event_id"]==watermark:
                break
        cut,_=before[-1]
        score=blob(proof["response"])
        plays=original_play_counts(before)
        actual=[dict(game=env["id"],guid=r["guid"],actions=r["actions"],resets=r.get("resets",0),
                     state=r["state"],level=r["levels_completed"]) for env in score["environments"] for r in env["runs"]]
        opens=[json.loads(c.read_bytes()) for c in (public/"commands").glob("*.json")]
        opened=[c for c in opens if c["kind"]=="open_scorecard" and c["completion"]=="confirmed" and c["sequence"]<cut["sequence"]]
        if (len(opened)!=1 or blob(opened[0]["response_blob"])["card_id"]!=proof["card_id"] or
                proof["method"]!="GET" or proof["route"]!="/api/scorecard/"+proof["card_id"] or proof["http_status"]!=200 or
                score["card_id"]!=proof["card_id"] or actual!=plays or proof["plays"]!=plays or
                proof["actions"]!=len(before) or proof["ordinary"]!=sum(bool(e["action"]["id"]) for e,_ in before) or
                manifest["event"]!=watermark or manifest["response"]!=cut["response_blob"] or manifest["sequence"]!=cut["sequence"] or
                receipt["pending"]!=ledger_events[watermark] or receipt["command"]!=first["command"]):
            raise ValueError("Restored ledger, scorecard and next confirmed command disagree")
        if not native.get("cognitive_before") or "confirmed_before" not in native:
            continue
        earlier=blob(native["cognitive_before"])
        committed=native["confirmed_before"]
        prior_index=next((i for i,(ev,_) in enumerate(before) if ev["event_id"]==earlier["event"]),None)
        if prior_index is None or earlier["build"]!=manifest["build"] or earlier["sequence"]!=before[prior_index][0]["sequence"]:
            raise ValueError("Original cognitive cutoff is not on the recovered event chain")
        source_descriptors={e["event_id"]:sha256_file(p) for (e,_),p in zip(before,paths)}
        original=[dict(sequence=e["sequence"],event=e["event_id"],command=e["command_ref"],response=e["response_blob"],
                       descriptor_sha256=source_descriptors[e["event_id"]]) for e,_ in before]
        reprocessed=[e["event_id"] for e,_ in before[prior_index+1:]]
        if (not committed or original[:len(committed)]!=committed or len(original)-len(committed) not in (0,1)
                or reprocessed!=receipt["reprocessed"] or len(reprocessed)>1 or
                not any(t["kind"] in ("action","reset") and t["completion"]=="confirmed" and
                        t["command_id"]==first["command"] for t in opens)):
            raise ValueError("Pre-interruption receipts or exactly-once tail settlement changed")
        result.append(dict(watermark=watermark,next_confirmed=first["event"],command=first["command"],
                           resume_id=token,pending=receipt["pending"],manifest=receipt["cognitive_manifest"],
                           original_manifest=native["cognitive_before"],reprocessed=reprocessed,
                           confirmed_before=len(committed),confirmed_restored=len(before)))
    return result


def audit_game(public, game):
    paths = sorted((public / "events").glob("*.json"), key=lambda p: int(p.stem.rsplit("-c",1)[-1]))
    if not paths:
        raise ValueError("Missing official public receipts")
    reset_count = 0
    receipt_hashes = []
    previous = None
    session = None
    transitions = []
    available = set()
    attempted = set()
    levels = []
    sources = Counter()
    verified_predictions = []
    selected_supports=set()
    timing = {}
    wall_times = []
    opening = (public / "supervisor.lock").stat().st_mtime_ns if (public / "supervisor.lock").is_file() else None
    startup = {}
    prior_published = None
    obligations = []
    preceding_pending = None
    ledger_events = {}
    expected_sources = {}
    for path in paths:
        raw = path.read_bytes()
        event = json.loads(raw)
        response = public_response(public,event)
        ref = event["event_id"]
        check_command_binding(public, event, game)
        published = (public / "events" / (ref + ".json")).stat().st_mtime_ns
        published_interval = (published - prior_published) / 1e9 if prior_published is not None and published > prior_published else None
        prior_published = published
        if opening is not None and published >= opening:
            if not startup:
                startup["supervisor_lock_to_confirmed_reset_seconds"] = (published - opening) / 1e9
            if event["action"]["id"] and "supervisor_lock_to_first_confirmed_action_seconds" not in startup:
                startup["supervisor_lock_to_first_confirmed_action_seconds"] = (published - opening) / 1e9
        command = event["command_ref"]
        sent = json.loads((public / "commands" / (command + ".json")).read_bytes())
        action = event["action"]
        assert sent["completion"] == "confirmed" and sent["event_id"] == ref and sent["sequence"] == event["sequence"]
        assert sent["request_sha256"] == event["request_sha256"] and sent["response_blob"] == event["response_blob"]
        assert response["game_id"] == event["version_refs"]["game"] == game
        assert response["action_input"]["id"] == action["id"]
        reset_count += action["id"] == 0
        receipt_hashes.append(dict(event=ref, descriptor_sha256=hashlib.sha256(raw).hexdigest(),command=command,
                                   request_sha256=event["request_sha256"], response_sha256=event["response_blob"],frames=event["frame_count"]))
        assert event["before_ref"] == (previous[0]["event_id"] if previous else None)
        if session is None or (action["id"] == 0 and response.get("full_reset") is True):
            assert action["id"] == 0 and response["levels_completed"] == 0
            session = response["guid"]
        else:
            assert session == response["guid"]
            if action["id"] == 0:
                assert response.get("full_reset") is False
        if action["id"] != 0:
            prior = previous[1]
            assert action["id"] in prior["available_actions"]
            if action["id"] == 6:
                for k in ("x", "y"):
                    assert 0 <= action[k] < 64 and action[k] == response["action_input"]["data"][k]
            context = (int(prior["levels_completed"]), hashlib.sha256(
                bytes(v for row in prior["frame"][-1] for v in row)).hexdigest(), tuple(sorted(prior["available_actions"])))
            available.add(context)
            attempted.add((context, action["id"], action.get("x"), action.get("y")))
            decision = json.loads((public / "decisions" / (command + ".json")).read_bytes())
            check = json.loads((public / "checks" / (command + ".json")).read_bytes())
            assert check["event_ref"] == ref and decision["before_ref"] == previous[0]["event_id"]
            assert decision["action"] == action == check["action"]
            sources[(decision.get("task_arbitration") or {}).get("choice", {}).get("source", decision.get("reason", "unknown"))] += 1
            wall_times.append({"event": ref, "action":action, "durable_receipt_to_receipt_seconds": published_interval,
                               "confirmed_to_decision_seconds": decision.get("confirmed_to_decision_seconds"),
                               "decision_seconds": decision.get("decision_seconds"),
                               "transport_round_trip_seconds": check.get("round_trip_seconds")})
            for stage, elapsed in decision.get("timing_seconds", {}).items():
                assert elapsed >= 0
                timing.setdefault(stage, []).append(elapsed)
            if response["levels_completed"] > prior["levels_completed"]:
                levels.append({"event": ref, "from": prior["levels_completed"], "to": response["levels_completed"]})
            evidence = check.get("evidence", {})
            relation = check.get("public_relation_feedback") or {}
            coverage = check.get("coverage") or {}
            support,co_visible=None,[]
            binding=relation.get("binding")
            if action["id"]==6 and binding is not None:
                point=(action["x"],action["y"])
                assert tuple(binding["point"]) == point
                support,co_visible=selected_public_supports(prior["frame"][-1],point,selected_supports)
                assert support is not None
                selected_supports.add(support)
            future = check.get("effect_query_checks", [])
            new_uses = []
            earlier = set(expected_sources)
            for declaration in decision.get("effect_declarations", []):
                read = set(declaration.get("reads", ()))
                if read and read <= earlier and any(expected_sources[k] < prior["levels_completed"] for k in read):
                    new_uses.append({"definition": declaration["definition"], "reads": sorted(read),
                                     "settled": [r["status"] for r in future if r["definition"] == declaration["definition"]]})
            declared_by_id = {q["definition"]: q for q in decision.get("effect_declarations", [])}
            queries = [{"definition": q["definition"], "channel": q["channel"], "status": q["status"],
                        "guard":declared_by_id[q["definition"]].get("guard"), "context":q["context"],
                        "reads": declared_by_id[q["definition"]]["reads"]} for q in future]
            arbitration = decision.get("task_arbitration") or {}
            control = (arbitration.get("choice") or {}).get("control") is True
            prediction = json.loads((public/"predictions"/(command+".json")).read_bytes())
            if prediction["created_before_command"] != {"command_id":command,"sequence":event["sequence"]} or prediction["action"]!=action:
                raise ValueError("Forecast belongs to a different command")
            facts, uses = checked_query_contracts(decision,check,prediction,event,prior,response,earlier)
            preceding_pending = check_ledger(decision,check,event,prior,response,preceding_pending)
            if preceding_pending is not None:
                ledger_events[ref] = sorted(preceding_pending)
            if control and not frozen_public_experiment(decision,event,prior,check,exploration_only=False):
                raise ValueError("A claimed control was outside the frozen ready ranking")
            effects = evidence.get("effects", ())
            obligations.append({"queries": queries, "action_consumer": uses,"verified_ports":facts,
                "prefix_frame":prior["frame"][-1] if facts and check.get("revisions") else [],
                "selected_support":support,"co_visible_earlier_supports":co_visible,
                "command":command,"before_history_event": event["before_ref"], "confirmation_comparability": check.get("repeat_confirmation"),
                "effect_families": dict(Counter(str(ef.get("family",ef.get("kind","unresolved"))) for ef in effects)),
                "remaining_questions": arbitration.get("ready"),"blocked_questions": arbitration.get("blocked"),
                "served_questions":arbitration.get("served"),"selected_question":(arbitration.get("choice") or {}).get("question"), "event": ref, "before": event["before_ref"], "action": action, "available": prior["available_actions"],
                "level": prior["levels_completed"], "frames": event["frame_count"], "role_binding": relation.get("binding"),
                "candidate_roles": evidence.get("candidate_roles"), "evidence_complete": evidence.get("complete"),
                "unexplained_pixels": len(evidence.get("residual", ())), "declared_obligations": coverage.get("obligations"),
                "group": relation.get("confirmation_group"), "revisions": check.get("revisions", []),
                "prior_level_reuse": new_uses, "causal_qualification": coverage.get("qualification", "unknown")})
            rows = check.get("effect_query_checks", [])
            if rows:
                declared = {q["definition"] for q in decision.get("effect_declarations", [])}
                assert all(q["definition"] in declared and q["event"] == ref for q in rows)
                verified_predictions.append({"event": ref, "outcomes": dict(Counter(q["status"] for q in rows)),
                                             "definitions": sorted({q["definition"] for q in rows})})
        transitions.append(ref)
        expected_sources[ref] = response["levels_completed"]
        previous = event, response
    final = previous[1]
    win, scorecard_sha = public_scorecard_win(public, game, final)
    catalog_size = sum(sum(4096 if a == 6 else 1 for a in ctx[2]) for ctx in available)
    p45 = revision_witnesses(obligations)
    for row in obligations:
        row.pop("prefix_frame")
    p46 = bool(obligations) and len(ledger_events) == len(obligations)
    resumed = confirmed_resumptions(public,ledger_events,obligations,paths)
    return {"game_id": game, "ordinary_actions": len(paths)-reset_count, "receipt_hashes":receipt_hashes,
        "event_ids": transitions, "scorecard_sha256": scorecard_sha, "state": final["state"], "WIN": win,
        "grouped_interventions": len({x["event"] for x in obligations}),
        "confirmed_resets": reset_count, "observed_public_contexts": len(available),
        "P45_confirmed_revisions": p45, "P46_current_ledger": p46, "resumed_ledgers": resumed, "obligation_ledger": obligations, "assessed_queries": verified_predictions, "dispatch_sources": dict(sources), "progress": levels,
        "action_parameter_reach": {"seen": len(attempted), "still_unvisited": catalog_size - len(attempted),
                                   "enumerated_in_observed_contexts": catalog_size},
        "coverage": "observed contexts and actual parameter visits; causal sufficiency requires separate experiments",
        "timing_seconds": timing, "startup":startup, "per_action": wall_times,
        "durable_timestamp_source": "original event-file publication times; unavailable after reordered or lossy copying"}


def same_public_projection(template, public, game, *, ordinary_cap=None):
    expected = tomllib.loads(template.read_text())
    live = tomllib.loads((public / "agent.toml").read_text())
    if ordinary_cap is not None:
        expected["execution"]["max_ordinary_actions"] = ordinary_cap
    # The supervisor allocates a new local port, game ID and absolute binary paths for each cold session.
    expected["environment"].update(game_id=game, base_url=live["environment"]["base_url"])
    for field in ("engine", "policy_file"):
        expected["learning"][field] = str((template.parent / expected["learning"][field]).resolve())
    expected["compute"] = {k: str(v) for k, v in compute_paths(template, expected).items()}
    return expected == live


def audit(root, args):
    campaign = args.campaign.resolve()
    suite = read_task(root / "config/acceptance/arc_public25.toml")
    catalog = suite["game_ids"]
    bundle = official_bundle(root, suite, getattr(args, "bundle", None))
    verified_sources = source_manifest(bundle / "offline_public_games_manifest.json", bundle / "environment_files", catalog)
    template = (getattr(args, "agent", None) or root / "config/v14_public25.toml").resolve()
    build = learning_build_identity(root, runtime_paths(root), compute_paths=compute_paths(template, tomllib.loads(template.read_text())))
    assert len(catalog) == len(set(catalog)) == 25
    metadata = json.loads((campaign / "manifest.json").read_bytes())
    recorded = json.loads((campaign / "public25.json").read_bytes())
    unbounded = metadata.get("command_budget") == "unlimited" and metadata.get("ordinary_action_budget") == "unlimited"
    stable = (metadata.get("execution_mode") == "native_host" and recorded.get("stable_build") is True and recorded.get("ending_build") == metadata.get("learning_build") == build
              and metadata.get("official_sources") == verified_sources and metadata.get("agent_sha256") == sha256_file(template)
              and metadata.get("catalog_sha256") == verified_sources["catalog_sha256"] and metadata.get("game_ids") == catalog
              and metadata.get("commit") == subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip())
    records = {row["game_id"]: row for row in recorded["games"]}
    assert len(records) == len(recorded["games"]) == 25 and set(records) == set(catalog)
    games, failures = {}, {}
    for game in catalog:
        row = records[game]
        attempt = row.get("selected_attempt", "")
        assert attempt in ("", "transport-retry")
        public = campaign / game / attempt / "public"
        try:
            audited = audit_game(public, game)
            state = json.loads((public / "supervision.json").read_bytes())
            if state.get("execution_mode") != "native_host":
                raise ValueError("Capture lacks native solver supervision")
            access = json.loads((public / "native-access.json").read_bytes())
            validate_public_access(access, root=root, public=public)
            source = json.loads((public / "arc-source.json").read_bytes())
            audited["build_match"] = state.get("learning_build") == metadata.get("learning_build") and stable
            installed = verified_sources["games"][game]
            audited["official"] = (source["environment"] == "official_offline_http" and source["game_id"] == game
                                   and source.get("catalog_sha256") == verified_sources["catalog_sha256"]
                                   and source.get("game_source_sha256") == installed["source_sha256"]
                                   and source.get("metadata_sha256") == installed["metadata_sha256"]
                                   and all(source.get(k)==verified_sources[k] for k in ("toolkit","engine")))
            exact = audit_case(public, game, row)
            audited["independent_replay"] = exact["replay_verified"]
            audited["causal_coverage"] = exact["causal_coverage"]
            check_profile(public / "agent.toml", game)
            audited["effective_profile_match"] = (same_public_projection(template, public, game)
                                                  and state.get("config_sha256") == sha256_file(public / "agent.toml"))
            audited["confirmed_scorecard_win"] = exact["verified_win"]
            config = tomllib.loads((public / "agent.toml").read_text())["execution"]
            audited["unbounded_action_count"] = config["max_public_commands"] == "unlimited" and "max_ordinary_actions" not in config
            audited["qualified"] = (unbounded and audited["unbounded_action_count"] and audited["WIN"] and row.get("worker_exit") == 0 and row.get("verified") is True and
                                   state["state"] == "FINISHED" and audited["build_match"] and audited["official"]
                                   and audited["effective_profile_match"] and exact["verified_win"])
            games[game] = audited
        except (AssertionError, OSError, RuntimeError, ValueError, KeyError) as exc:
            failures[game] = f"{type(exc).__name__}: {exc}"
    wins = sum(row["qualified"] for row in games.values())
    status = len(catalog) == len(games) == wins == 25 and not failures
    certified = {g:v for g,v in games.items() if v["official"] and v["build_match"] and v["effective_profile_match"] and v["independent_replay"]}
    revisions = {g:v["P45_confirmed_revisions"] for g,v in certified.items() if v["P45_confirmed_revisions"]}
    running = recorded.get("status")=="IN_PROGRESS"
    if running:
        prerequisite = "NOT_RUN"
    elif failures or not stable or len(certified)!=25:
        prerequisite = "FAIL"
    else:
        prerequisite = None
    resumed = {g:v["resumed_ledgers"] for g,v in certified.items() if v["resumed_ledgers"]}
    ledger_complete = len(certified)==25 and all(v["P46_current_ledger"] for v in certified.values())
    ended = any(v["state"] in ("WIN","GAME_OVER") for v in certified.values())
    verdicts = {"P44":prerequisite or ("PASS" if status else "FAIL"),
                "P45":prerequisite or ("PASS" if revisions else "UNCOVERED"),
                "P46":prerequisite or ("PASS" if ledger_complete and ended and resumed else "UNCOVERED")}
    write_json(args.output, {**verdicts, "required_wins": 25, "wins": wins,
               "fixed_current_build": stable,"cross_level_revision_witnesses":revisions,"resumed_ledgers":resumed,
               "ledger_scope":"confirmed obligations and explicit remaining questions; causal closure graded separately",
               "campaign_manifest": metadata, "games": games, "unverified": failures})
    return STATUS_EXIT[aggregate_status(verdicts.values())]


def compare(args):
    def arm(directory):
        root = directory.resolve()
        identity = json.loads((root / "identity.json").read_bytes())
        result = json.loads((root / "diagnostic.json").read_bytes())
        env = result["environment_run"]
        public = root / identity["game"] / env.get("selected_attempt", "") / "public"
        rows = sorted(receipts(public).values(), key=lambda r: r[0]["sequence"])
        material = [(e["action"], r["levels_completed"], r["state"], r["available_actions"],
                     hashlib.sha256(json.dumps(r["frame"], separators=(",", ":")).encode()).hexdigest()) for e, r in rows]
        audited = audit_game(public, identity["game"])
        usage = {}
        for line in (public / "solver-usage.txt").read_text().splitlines():
            line = line.strip()
            for key, name in (("User time (seconds)", "cpu_user_seconds"), ("System time (seconds)", "cpu_system_seconds"),
                              ("Maximum resident set size (kbytes)", "peak_rss_kib")):
                if line.startswith(key + ":"):
                    usage[name] = float(line.split(":", 1)[1])
        cost = {"cold_capture_through_close_seconds": env["capture_seconds"], "solver_usage": usage,
                "stored_public_bytes": sum(f.stat().st_size for f in public.rglob("*") if f.is_file()),
                "cold_supervisor_start": audited["startup"], "per_action_seconds": audited["per_action"],
                "action_phase_seconds": {k: {"total": sum(v), "median": statistics.median(v), "observations": len(v)}
                                         for k, v in audited["timing_seconds"].items()}}
        return identity, material, {"game_id": audited["game_id"], "build": identity,
            "source_unchanged": identity["solver_sources"] == result["solver_sources_at_end"], "cost": cost,
            "actual_actions": audited["ordinary_actions"], "observed_progress": audited["progress"], "WIN": audited["WIN"],
            "dispatch_sources": audited["dispatch_sources"], "cross_level_revisions": audited["P45_confirmed_revisions"],
            "obligation_ledger": audited["P46_current_ledger"], "coverage": audited["action_parameter_reach"]}

    a, first, baseline = arm(args.baseline)
    b, second, candidate = arm(args.candidate)
    if a["game"] != b["game"] or a["ordinary_action_budget"] != b["ordinary_action_budget"]:
        raise ValueError("Both controllers must have the same public game and ordinary action budget")
    shared = next((i for i, (x,y) in enumerate(zip(first, second)) if x != y), min(len(first), len(second)))
    read_only = json.loads(args.replay.read_bytes()) if args.replay else None
    write_json(args.output, {"game": a["game"], "ordinary_action_budget": a["ordinary_action_budget"],
        "shared_observed_prefix_including_reset": shared, "initial_observation_matches": bool(shared),
        "first_unpaired_actions": [trace[shared][0] if shared < len(trace) else None for trace in (first, second)],
        "H1_read_only": None if read_only is None else read_only["H1_workload_equivalence"],
        "H2_read_only_costs": None if read_only is None else read_only["arms"],
        "H2_public_rollout_costs": {"baseline": baseline["cost"], "candidate": candidate["cost"]},
        "H3_observed_controls": {"baseline": baseline, "candidate": candidate},
        "causal_comparison": "independent public rollouts after their first observed divergence",
        "P44": "not_decided_by_a_bounded_pair"})
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    small = sub.add_parser("diagnostic")
    small.add_argument("--game", required=True)
    small.add_argument("--budget", required=True, type=int)
    small.add_argument("--output", required=True, type=Path)
    small.add_argument("--agent", required=True, type=Path)
    small.add_argument("--bundle", required=True, type=Path)
    full = sub.add_parser("audit")
    full.add_argument("--campaign", required=True, type=Path)
    full.add_argument("--bundle", type=Path)
    full.add_argument("--agent", type=Path)
    full.add_argument("--output", required=True, type=Path)
    pair = sub.add_parser("compare")
    pair.add_argument("--baseline", type=Path, required=True)
    pair.add_argument("--candidate", type=Path, required=True)
    pair.add_argument("--replay", type=Path)
    pair.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.operation == "compare":
        return compare(args)
    root = Path.cwd()
    return diagnostic(root, args) if args.operation == "diagnostic" else audit(root, args)


if __name__ == "__main__":
    raise SystemExit(main())
