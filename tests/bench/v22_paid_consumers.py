# ruff: noqa: E402
"""逐动作重算原签严格扩展、整体试验和撤票结果。只访问公开记录和批次封存信息。

在生成批次的干净源码树运行，可把此文件送入 python -B -。--prefix 只读已付款
的连续前缀，无论已有多少回执都不会产生整批结论。只向标准输出发出 JSON。
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import numpy as np

ROOT = Path.cwd() if __file__ == "<stdin>" else Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]

from scripts import (v22_effect_completion as effects, v22_recursive_trials as whole,
                     v22_revision_trials as revision, v22_step_contract)
from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
from scripts.v14_click_binding import checked_click_binding
from scripts.v21_click_grid import check_grid_protocol
from scripts.v22_feedback_effects import _dispatch_inventory
from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group, source_assessment
from scripts.v14_public_prefix import (check_event_names, checked_payment_index, checked_payment_seal,
                                       confirmed_public_response, ordered_event_paths, read_public_check,
                                       read_public_file, receipt_boundary)
from scripts.v21_effect_tasks import EffectAudit, continuous_history, grade
from scripts.v21_source_routes import supplier
from scripts.v22_application_evidence import ApplicationHistory
from scripts.v22_fibre_contract import public_protocol
from scripts.v22_generated_reads import GeneratedReadAudit
from scripts.v22_generated_routes import RouteReview
from scripts.v22_live_health import check_scorecard_open
from scripts.v22_operational import action, digest, require
from scripts.v22_phase_contract import public_reader_contracts
from scripts.v22_placement_evidence import PlacementHistory
from scripts.v22_public_trajectory import physical
from scripts.v22_receipts import observation
from scripts.v22_search_experiments import summary as experiment_counts
from scripts.v22_step_readings import endpoint
from scripts.v22_unified_search import verify_launch
from scripts.v22_growth_votes import Removals
from tests.bench.v21_common_online import classify

ACTIONS = tuple(range(1, 8))


def payload(folder, name):
    return json.loads(read_public_file(folder, name)[0])


def original_targets(order, forecast, before):
    """Identify strict differences before examining any receipt, including blocked ones."""
    placements = order.get("placements")
    if not placements or placements["state"] != "checked":
        return []
    frame = np.asarray(before, dtype=np.uint8)
    edits = endpoint(forecast, frame) if forecast else []
    images = defaultdict(set)
    for x, y, a, b in edits:
        images[a, b].add(1+x+frame.shape[1]*y)
    answer = []
    for i, item in enumerate(placements["obstacles"], 1):
        if "obligation" not in item:
            continue
        claim = item["obligation"]
        a, b = item["prior"], item["value"]
        targets = set(claim["targets"])
        protected = targets & images[a, b]
        require(claim["protected"] == sorted(protected) and protected and protected < targets and
                len(targets) == len(claim["targets"]), "inconsistent protected terminal image")
        added = sorted(targets-protected)
        slot = item.get("slot")
        if slot:
            law = placements["programs"][slot-1]
            require(law["targets"] == claim["targets"] and law["domain"] == digest(claim),
                    "unbound terminal domain")
        else:
            law = None
        answer.append(dict(index=i, slot=slot, prior=a, value=b, targets=sorted(targets),
                           protected=sorted(protected), added=added, omitted=sorted(set(added) & set(claim["omitted"])),
                           strict=not claim["foreign"] and images[a, b] < targets, contested=claim["contested"],
                           problem=law and law["problem"], trigger=item.get("trigger"),
                           contrast=law and law["contrast"]["state"]))
    return answer


def terminal_gate(task):
    """只读动作前原任务。与空白终值义务不同的任务必须继续保留。"""
    base = effects.baseline(task)
    if base["end_count"] is not None:
        return "fixed_extent"
    if len(base["relations"]) != 1:
        return "relation_count"
    if base["trace"]["reason"] != "observational":
        return "other_purpose"
    relation, = base["relations"]
    if relation["phase"] != dict(kind="final", index=None):
        return "other_phase"
    if not relation["closed"] or relation["full"] or any(
            relation[k] for k in ("writes", "holds", "proofs", "conflicts")):
        return "not_blank"
    return "blank"


def progress(candidates, decision, check, event, groups, before, after):
    """One signed domain counts once even when it has several readers or proof alternatives."""
    order = decision["search_experiment"]
    params = order["placements"]
    payments = check["search_experiment"]
    gate = terminal_gate(decision["action_effect_task"])
    use = decision["action_effect_task"].get("completion")
    require(not use or gate == "blank", "replaced an existing commitment")
    result = check["action_effect_task"].get("completion")
    taken = {part["slot"]: part for part in (use or {}).get("partitions", ())}
    rows = defaultdict(list)
    for q, reply in zip(params["rows"], payments["placements"], strict=True):
        require(q["binding"] == reply["binding"], "different placement payment")
        rows[q["slot"]].append((q, reply))
    seen = set()
    basis = source_assessment(groups, event["event_id"], order["reads"][1:])
    initial, actual = np.asarray(before).ravel(), np.asarray(after).ravel()
    records = []
    for item in candidates:
        slot = item["slot"]
        family = rows.get(slot, [])
        base = item.copy()
        if family:
            p, r = family[0]
            require(slot not in seen and all((a["path"], a["use"], b["group"], b["status"], b["separation"]) ==
                    (p["path"], p["use"], r["group"], r["status"], r["separation"]) for a, b in family),
                    "duplicated or split domain result")
            seen.add(slot)
            base.update(path=p["path"], authorized=p["use"], ancestor=p["ancestor"], status=r["status"],
                        separation=r["separation"], bindings=[q["binding"] for q, _ in family])
        else:
            base.update(path=None, authorized=False, status=None)
        base.update(consumed=slot in taken, feedback=None, added_hits=None, exact=None)
        if slot in taken:
            part = taken[slot]
            require(use["version"] == 3 and base["authorized"] and base["strict"] and
                    not item["omitted"] and not item["contested"] and
                    all(part[key] == item[key] for key in ("prior", "value", "targets", "protected", "added")),
                    "issued extension outside pre-action permission")
            base.update(feedback=result["status"], grants=[g for g in use["grants"]
                                                          if g["binding"] in base["bindings"]])
            require(base["grants"], "consumption without original payment")
        if payments["boundary"] == "continuous":
            truth = set((np.flatnonzero((initial == item["prior"]) & (actual == item["value"]))+1).tolist())
            base.update(added_hits=len(truth.intersection(item["added"])), exact=truth == set(item["targets"]))
        records.append(base)
    require(taken.keys() <= seen, "unidentified terminal consumer")
    return dict(state=params["state"], terminal_gate=gate, roots=basis, programs=len(params["programs"]),
                rows=len(params["rows"]), used=sum(int(p["use"]) for p in params["rows"]),
                positions=len((params.get("consumer") or {}).get("edits", [])), records=records,
                outcome=result)


def settlement(decision, check, event, question, verify):
    """Reopen both the contract and the unique answer for a served question."""
    issued = [p for p in decision["question_contracts"] if p["question"] == question]
    paid = [p for p in check["question_settlement"]["questions"] if p["question"] == question]
    require(len(issued) == len(paid) == 1 and paid[0]["attempted"] is True
            and paid[0]["event"] == event["event_id"] and paid[0]["before_ref"] == event["before_ref"]
            and paid[0]["action"] == event["action"], "missing or repeated question receipt")
    require(verify(decision, issued[0], event, check) == (paid[0]["status"], paid[0]["reason"]),
            "different experimental service payment")


def ballots(decision, check, event, *, inventory=None):
    """按提案动作数席位，按同源同问题数读者。不同落点可共享一个问题。"""
    arb = decision["task_arbitration"]
    winner = arb["choice"]
    require(winner["action"] == event["action"], "different selected command")
    owner = supplier(winner) or winner["source"]
    sources = defaultdict(Counter)
    sources[owner]["primary"] += 1
    ranked = set(arb.get("ranking_ready") or arb.get("ready", ()))
    served = set(arb["served"])
    ready, readers = set(), set()
    proposed = defaultdict(lambda: defaultdict(Counter))
    for i, p in enumerate(arb["candidates"]):
        name, key = supplier(p) or p["source"], p["question"]
        slot = p["action"]["id"]
        require(type(slot) is int and slot in ACTIONS, "unknown proposed action")
        offer = proposed[str(slot)][name]
        offer.update(offers=1, ready=int(p["ready"]))
        if inventory is not None:
            offer["reason_"+inventory["decisions"][i]] += 1
        out = sources[name]
        out.update(offers=1, ready=int(p["ready"]))
        if not p["ready"]:
            continue
        token = (name, key)
        if token not in ready:
            ready.add(token)
            out["ranked"] += int(key in ranked)
        if key not in served:
            continue
        if p["action"] != event["action"]:
            offer["other_command_same_question"] += 1
            continue
        if token in readers:
            continue
        readers.add(token)
        chosen = token == (owner, winner["question"])
        offer["served_questions"] += 1
        out.update(served=1, secondary=int(key in ranked and not chosen), companion=int(key not in ranked))
        if name in ("whole_experiment", "revision_experiment"):
            service = whole if name == "whole_experiment" else revision
            settlement(decision, check, event, key, service.verify_service)
    witnessed = {q for _, q in readers}
    phase = arb.get("phase_companion")
    if phase:
        require(phase["action"] == event["action"] and phase["question"] not in witnessed,
                "invalid phase companion")
        witnessed.add(phase["question"])
    require(served == witnessed and (owner, winner["question"]) in readers,
            "unbound service or winner")
    for cut in (arb.get("source_replay") or {}).get("contrasts", ()):
        name = cut["source"]
        require(name in sources, "removed an absent source")
        other = cut["replay"]["choice"]
        changed = None if not other else other["action"] != event["action"]
        question = None if not other else other["question"] != winner["question"]
        require(changed is cut["changed_command"] and question is cut["changed_question"], "wrong source contrast")
        sources[name].update(removals=1, changed_action=int(changed is True), changed_question=int(question is True),
                             unresolved=int(changed is None))
    return dict(winner=owner, question=winner["question"], sources=dict(sources),
                proposed={k: dict(v) for k, v in proposed.items()})


def result_sources(order, paid, groups):
    """Check even a historical positive against today's complete source requirement."""
    result = {}
    event = paid["event"]
    for key, program, receipt in (
        ("whole", order.get("whole_trial"), paid.get("whole_trial")),
        ("trial", order.get("revision", {}).get("trial"), paid.get("revision", {}).get("trial")),
        ("prediction", order.get("revision", {}).get("prediction"), paid.get("revision", {}).get("prediction")),
    ):
        require((program is None) == (receipt is None), "missing service result")
        if not program:
            continue
        sources = program["sources"]
        require(set(sources) <= set(order["reads"]) and event not in order["reads"]
                and [groups.get(e) for e in sources] == program["origins"]
                and receipt["binding"] == program["binding"] and receipt["group"] == groups[event],
                "detached service ancestor")
        required = sources if key == "whole" else [*sources, order["before"]]
        origin = source_assessment(groups, event, required)
        item = dict(problem=program["problem"], binding=program["binding"], sources=sources, roots=origin,
                    stage=program["stage"], parent=program["parent"], status=receipt["status"],
                    separation=receipt["separation"])
        if key == "whole":
            item.update(gain=receipt["gain"], failure=(receipt["failure"] or {}).get("layer"),
                        supports=receipt["supports"], prediction=program["predicted"],
                        abstracted=program["abstracted"])
        elif key == "prediction":
            item.update(correct=receipt["correct"], targets=len(program["forecast"]),
                        witnesses=len(program["witnesses"]),
                        **{k: len(receipt[k]) for k in ("missed", "wrong", "extra")})
        else:
            item.update(kind=program["kind"], guaranteed=program["guaranteed"])
        result[key] = item
    return result


def phase(before, audit, event, decision, check, data):
    """Use the sealed producer's partition rules, even for older stand-alone phase readers."""
    task = decision["action_effect_task"]
    command, relations, end = audit.prepare(effects.baseline(task), before, event["action"])
    frame = before[1]["frame"][-1]
    frames = data["frame"]
    if "completion" in task:
        # The search verifier has already reconstructed both issuance and grants.
        outcome, _ = effects.grade_use(decision, decision["search_experiment"], check["search_experiment"],
                                       before[1], data, event)
    else:
        outcome, _ = grade(frame, relations, frames, receipt_boundary(event, before[1], data), end, command[0] == 7)
        outcome.update(seal=task["seal"], event=event["event_id"])
    require(digest(outcome) == digest(check["action_effect_task"]), "wrong terminal receipt")
    if continuous_history(event, before[1], data):
        src = dict(event_id=event["event_id"], before_id=event["before_ref"])
        audit.history.append((command, src, frame, frames))
    else:
        audit.reset()


def observer(public, launch, session):
    verify_launch(public, launch)
    commit = launch["commit"]
    pin = payload(public, "supervision.json")
    require(pin["solver_source_sha256"] == launch["launch_build"]["source_sha256"]
            and session["paid_check_version"] == 1 and session["confirmation_source_version"] == 2
            and not session["frozen"], "unverified producer or payment")
    require(all(public_reader_contracts(public, commit)), "missing original readers")
    # RouteReview and ExperimentReview reconstruct the actual menu, readers, bindings,
    # proposals and admissions. The separate unified-search inventory is not evaluated here.
    ledger = SimpleNamespace(generated_reads=GeneratedReadAudit(), route_review=RouteReview(),
                             previous=None, step=0, prefix=digest([payload(public, "arc-source.json")["game_id"]]))
    ledger.method_protocol = public_protocol(public, pin=pin, commit=commit)
    v22_step_contract.configure(ledger, commit, session=session, build=pin["solver_source_sha256"])
    experiments = ledger.route_review.experiments
    require(experiments and experiments.fill_effects == 3 and experiments.placements == 11
            and experiments.whole_protocol and experiments.revision_protocol, "incomplete observer contract")
    return ledger


def review_dispatch(ledger, event, decision, check, prior, data):
    """Rebuild the signed step and the paid experiment independently of the original batch summary."""
    command = list(action(event["action"]))
    prefix = ledger.prefix
    ledger.prefix = digest([prefix, command, observation(data)])
    if not command[0]:
        ledger.generated_reads.reset()
        ledger.route_review.reset()
        return
    ledger.step += 1
    reader = ledger.route_review.experiments
    ledger.previous = v22_step_contract.verify(
        ledger.step_review, event, decision, check, prior, ledger.step, ledger.previous,
        experiments=True, factors=bool(reader.factor_protocol), repairs=ledger.revision_inputs,
        directed=getattr(ledger, "directed", None), response=data)
    boundary = classify(prior, event, data)
    if not decision.get("adjacent_effect") and boundary == "continuous":
        boundary = "isolated_probe"
    route = ledger.route_review.verify(event, decision, check, prior, data, boundary,
                                       ledger.generated_reads.samples, ledger.step, prefix)
    ledger.generated_reads.verify(event, decision, check, prior, data, boundary)
    trial = (route or {}).get("search_experiment")
    require((trial is not None) == ("search_experiment" in decision), "unreconstructed signed experiment")
    return dict(event=event["event_id"], before=event["before_ref"], step=ledger.step, prefix=prefix,
                action=command, decision=event["dispatch"]["decision_sha256"], command=event["command_ref"],
                search_experiment=trial, boundary=boundary)


def family_history(reviewed, positions, applications):
    """Recover earlier role bindings and transport programs instead of counting a new claim as reuse."""
    query = reviewed["search_experiment"]
    location = {key: reviewed[key] for key in ("step", "event", "before", "action", "decision", "prefix")}
    counts, links = Counter(), []

    def remember(kind, item):
        if kind.startswith("application_transport_") or kind in ("placement_restriction", "placement_conditional_reuse"):
            links.append(dict(kind=kind, witness=item))

    if "placements" in query:
        positions.record(query, location, counts, remember)
    if "recursive" in query:
        applications.record(query, location, counts, remember)
    rest = {k: v for k, v in query.items() if k not in ("placements", "recursive")}
    counts.update(experiment_counts([dict(search_experiment=rest)]))
    keep = ("application_transport_", "placement_", "all_", "revision_", "whole_")
    return dict(counts={k: v for k, v in counts.items() if v and k.startswith(keep)}, links=links)


def click_reading(session, decision, check, event, prior, data, request):
    """重建完整点击分区，保留所选点全部单位映射以及请求和实收坐标。"""
    check_grid_protocol(session, decision)
    if event["action"]["id"] != 6:
        return None
    grid = {}
    trace = checked_click_binding(decision, check, event, prior, data, required=True, grid_report=grid)
    require(trace and grid.get("evidence") == "frozen" and grid["address"], "missing click grid")
    selected = trace["selected"]["point"]
    sent = [request["x"], request["y"]]
    echo = data["action_input"]
    returned = [echo["data"]["x"], echo["data"]["y"]]
    require(type(echo["id"]) is int and echo["id"] == 6 and
            all(type(n) is int for n in (*sent, *returned)) and
            grid["address"]["point"] == selected == sent == returned, "changed click request or echo")
    return dict(address=grid["address"], seal=grid["seal"], sent=sent, returned=returned,
                partition=trace["partition"], phases=trace["phases"])


def game_rows(public, launch, *, partial):
    """A payment file is the commit point. Never advance over an open tail."""
    game = public.parent.parent.name if public.parent.name == "transport-retry" else public.parent.name
    require(game in launch["games"] and public.name == "public", "foreign game source")
    session = payload(public, "learning/session.json")
    ledger = observer(public, launch, session)
    groups, events = confirmation_groups(session), {}
    audit, scheduling = EffectAudit(), Removals(public)
    positions, applications = PlacementHistory(), ApplicationHistory()
    rows, issued = [], set()
    prior = pending = None
    resets = 0
    for path in ordered_event_paths(public):
        event = payload(public, path.relative_to(public))
        check_event_names(event)
        key, cmd = event["event_id"], event["command_ref"]
        button = event["action"]["id"]
        require(key == path.stem and key not in events and event["sequence"] == int(cmd[1:])
                and event["before_ref"] == (prior[0]["event_id"] if prior else None)
                and (event["sequence"] == prior[0]["sequence"]+1 if prior else not button and event["sequence"] in (1, 2)),
                "lost public receipt or changed order")
        if prior is None and event["sequence"] == 2:
            check_scorecard_open(public, event, game)
        name = cmd + ".json"
        open_tail = bool(partial and button and not (public/"learning/paid-checks"/name).is_file())
        command = payload(public, "commands/"+name)
        check_receipt_command(command, event, game, allow_sent=open_tail)
        decision = check_dispatch_seal(public, event, command, prior)
        if button:
            require(cmd not in issued and decision and button in prior[1]["available_actions"], "duplicate or illegal order")
            initial = prior[1]["frame"][-1]
            forecast = (decision.get("adjacent_effect") or {}).get("forecast")
            order = decision.get("search_experiment")
            candidates = original_targets(order, forecast, initial) if order else []
        data = confirmed_public_response(public, event, command)
        if open_tail:
            winner = decision["task_arbitration"]["choice"]
            require(winner["action"] == event["action"], "tail command differs from the winning offer")
            pending = dict(event=key, before=event["before_ref"], action=list(action(event["action"])), command=cmd,
                           source=supplier(winner) or winner["source"], response=event["response_blob"],
                           decision=event["dispatch"]["decision_sha256"])
            break
        events[key] = event
        if not button:
            require(decision is None, "reset used as a trial")
            review_dispatch(ledger, event, None, None, prior[1] if prior else None, data)
            audit.reset()
            scheduling.visual = None
            resets += 1
            prior = event, data
            continue
        issued.add(cmd)
        raw = read_public_file(public, "checks/"+name)[0]
        seal, payment = event["dispatch"]["decision_sha256"], sha256(raw).hexdigest()
        checked_payment_seal(public, session, decision, event, seal, payment)
        check = read_public_check(public, name, raw=raw)
        del raw
        record_confirmation_group(groups, event, decision, check, lambda ref: (events[ref], None))
        scheduling.checked_round(dict(step=len(rows)+1, event=key, before=event["before_ref"], command=cmd),
                                 event, decision, check, preceding=prior, response=data)
        require(scheduling.stop is None, "missing independent projected continuation")
        reviewed = review_dispatch(ledger, event, decision, check, prior[1], data)
        phase(prior, audit, event, decision, check, data)
        image = physical(len(rows)+1, resets, event, decision, prior[1], data)
        require(reviewed["event"] == key and reviewed["decision"] == seal and
                reviewed["step"] == len(rows)+1 and reviewed["command"] == cmd, "swapped step")
        inventory = _dispatch_inventory(public, session, decision, event, prior[1])
        record = dict(step=reviewed["step"], event=key, before=event["before_ref"], command=cmd,
                      prefix=reviewed["prefix"], action=list(action(event["action"])), group=groups[key],
                      decision=seal, response=event["response_blob"], payment=payment, boundary=reviewed["boundary"],
                      available=sorted(set(prior[1]["available_actions"])), arbitration=ballots(decision, check, event, inventory=inventory),
                      inventory=dict(root=inventory["root"], mode=inventory["mode"], primary=inventory["primary"]),
                      screen={k: image[k] for k in ("menu", "endpoint", "ordered", "mode", "boundary", "guard",
                                                    "progress", "restored", "sites", "transitions") if k in image})
        if button == 6:
            record["click"] = click_reading(session, decision, check, event, prior[1], data,
                                            json.loads(command["request_body"]))
        if order:
            paid = check["search_experiment"]
            require(reviewed["search_experiment"]["confirmation"] == groups[key], "different original root")
            record.update(family_history(reviewed, positions, applications))
            record["sources"] = result_sources(order, paid, groups)
            if "placements" in order:
                record["placement"] = progress(candidates, decision, check, event, groups, initial, data["frame"][-1])
        rows.append(record)
        prior = event, data
    if not partial:
        checked_payment_index(public, session, issued)
        require(rows and len(rows) <= launch["budget"], "wrong game coverage")
    return dict(game=game, rows=rows, resets=resets, pending_tail=pending, evidence=digest(rows))


def summarize(games):
    """proposed 按候选自己的动作，sources 按实发动作回看同轮所有来源。
    strict_authorized 表示原程序许可，strict_eligible 另需原任务为空白终值。
    只有 consumed_domains 计入实际写入，确认是否独立再另行判断。
    """
    totals = Counter(issued=0, continuous=0, strict_domains=0, strict_assigned=0, strict_eligible=0,
                     consumed_domains=0, consumed_actions=0, consumed_added_sites=0, consumed_verified_supported=0,
                     whole_proposed=0, whole_served=0, whole_supported=0, whole_refuted=0,
                     service_trial_orders=0, service_prediction_orders=0)
    actions = {a: Counter(menus=0, issued=0, continuous=0) for a in ACTIONS}
    sources = defaultdict(Counter)
    donors = {a: defaultdict(Counter) for a in ACTIONS}
    proposed = {a: defaultdict(Counter) for a in ACTIONS}
    seen = set()
    for game in games:
        require(game["game"] not in seen and game["evidence"] == digest(game["rows"]), "changed game stream")
        seen.add(game["game"])
        for index, row in enumerate(game["rows"], 1):
            a = row["action"][0]
            require(index == row["step"] and a in ACTIONS and a in row["available"], "unavailable or duplicate action")
            for slot in row["available"]:
                actions[slot]["menus"] += 1
            n = Counter(issued=1, group_missing=int(row["group"] is None),
                        group_repeated=int(row["group"] is not None and row["group"] != row["event"]))
            n[row["boundary"]] += 1
            if "screen" in row:
                screen = row["screen"]
                for name in ("endpoint", "ordered"):
                    n[name+"_"+screen[name]] += 1
                n["guard_"+screen["guard"]["status"]] += 1
                n["progress"] += int(screen["progress"][1] > screen["progress"][0])
                for source, score in screen["menu"].items():
                    actions[int(source)].update({"menu_"+k: v for k, v in score.items() if k != "menu"})
                n.update({"site_"+k: v for k, v in screen.get("sites", {}).items()})
                n.update(transitions=screen.get("transitions", 0), restored=screen.get("restored", 0))
            n.update(row.get("counts", {}))
            for slot, records in row["arbitration"].get("proposed", {}).items():
                for name, counts in records.items():
                    proposed[int(slot)][name].update(counts)
            for name, counts in row["arbitration"]["sources"].items():
                sources[name].update(counts)
                donors[a][name].update(counts)
            for name, result in row.get("sources", {}).items():
                kind = "service_" + name + "_"
                n[kind+"orders"] += 1
                n[kind+result["status"]] += 1
                n[kind+"roots_"+result["roots"]["source_status"]] += 1
                if result["status"] in ("refuted", "supported", "distinguished"):
                    require(result["separation"] == "separate", "unpaid confirmation")
                    if result["roots"]["source_outside"]:
                        n[kind+"verified_"+result["status"]] += 1
                    else:
                        n[kind+"unresolved_ancestry"] += 1
            if "placement" in row:
                entry = row["placement"]
                n.update(signed_placement_uses=entry["used"], signed_placement_edits=entry["positions"])
                n["placement_orders_"+entry["state"]] += 1
                added = set()
                for obs in entry["records"]:
                    n["mixed_obligations"] += 1
                    if not obs["strict"]:
                        continue
                    n["strict_domains"] += 1
                    n["strict_omitted"] += int(bool(obs["omitted"]))
                    n["strict_assigned"] += int(bool(obs["slot"]))
                    n["strict_path_" + (obs["path"] or "none")] += 1
                    n["strict_status_" + (obs["status"] or "none")] += 1
                    if obs["authorized"]:
                        n["strict_authorized"] += 1
                        n["strict_gate_"+entry["terminal_gate"]] += 1
                        n["strict_eligible"] += int(entry["terminal_gate"] == "blank")
                    n["strict_compared"] += int(obs["exact"] is not None)
                    n["strict_exact"] += int(obs["exact"] is True)
                    if obs["consumed"]:
                        require(not added.intersection(obs["added"]), "double payment for terminal position")
                        added.update(obs["added"])
                        n["consumed_domains"] += 1
                        n["consumed_"+obs["feedback"]] += 1
                        n["consumed_roots_"+entry["roots"]["source_status"]] += 1
                        if entry["roots"]["source_outside"]:
                            n["consumed_verified_"+obs["feedback"]] += 1
                n["consumed_added_sites"] += len(added)
                if added:
                    n["consumed_actions"] += 1
                    receipt = entry["outcome"]
                    if receipt["image"] is not None:
                        image = receipt["image"]
                        require(len(added) <= image["added"], "lost terminal edits")
                        n.update(endpoint_added=image["added"], endpoint_protected=image["protected"],
                                 endpoint_damaged=image["held"], endpoint_external_errors=image["external"],
                                 endpoint_whole_net=image["net"], endpoint_net_sites=image["before"]-image["after"])
            actions[a].update(n)
            totals.update(n)
    return dict(totals=totals, sources=dict(sources),
                actions={f"ACTION{k}": dict(counts=actions[k], sources=dict(donors[k]), proposed=dict(proposed[k])) for k in ACTIONS})


def header(root, producer, *, partial):
    raw = read_public_file(root, "manifest.json")[0]
    manifest = json.loads(raw)
    status = payload(root, "status.json")
    signed = sha256(raw).hexdigest()
    launch = manifest["launch"]
    games = launch["games"]
    require(manifest["stage"] == status["stage"] == "public"+str(launch["budget"])
            and status["schema"] == 22 and launch["budget"] in (50, 300)
            and manifest["games"] == games and len(games) == len(set(games)) == 25
            and manifest["verifier"]["dirty"] is False
            and manifest["verifier"]["commit"] == launch["commit"] == producer
            and manifest["source_sha256"] == launch["launch_build"]["source_sha256"],
            "changed launch or producer")
    if not partial:
        require(status.get("complete") is True and status.get("manifest") == signed and
                status["started_ns"] < status["ended_ns"], "unfinished or altered acceptance")
        result = status["summary"]
        require(result["games"] == len(games) and result["planned_actions"] == len(games)*launch["budget"]
                and not result["lengths"]["incomplete"], "incomplete horizon")
        for name, key in (("collection-evidence", "collection_evidence"), ("health", "step_health"),
                          ("review-latency", "review_latency")):
            require(read_public_file(root, "checks/"+name+".json", digest=True)[0] == result[key],
                    "changed closure evidence")
        require(payload(root, "checks/collection-evidence.json")["status"] == "verified", "missing closure")
    return launch, signed, status


def run(root, *, partial):
    def git(*args):
        return subprocess.check_output(["git", "-C", ROOT, *args], text=True).strip()
    producer = git("rev-parse", "HEAD")
    require(not git("status", "--porcelain", "--untracked-files=no"), "changed reader checkout")
    launch, sha, state = header(root, producer, partial=partial)
    results, waiting = [], []
    for game in launch["games"]:
        require(Path(game).name == game and game not in (".", ".."), "invalid game name")
        directory = root/"captures"/game/game
        public, retry = directory/"public", directory/"transport-retry"/"public"
        if not partial:
            published = payload(root, "checks/"+game+"/status.json")
            selected = Path(published["public"])
            require(selected in (public, retry) and published["status"] == "audited", "foreign selected attempt")
            public = selected
        elif (retry/"learning/session.json").is_file():
            public = retry
        if partial and not (public/"learning/session.json").is_file():
            waiting.append(game)
            continue
        result = game_rows(public, launch, partial=partial)
        result["attempt"] = str(public.relative_to(root))
        if not partial:
            require(published["receipts"]["actions"] == len(result["rows"])
                    and published["receipts"]["partial"] is False, "changed or incomplete game ledger")
        results.append(result)
    audit = summarize(results)
    if not partial:
        require(not waiting and state["summary"]["selected"] == audit["totals"]["issued"]
                and header(root, producer, partial=False) == (launch, sha, state), "changed closing ledger")
    pending = [row["pending_tail"] for row in results if row["pending_tail"]]
    coverage = dict(initialized=len(results), resets=sum(g["resets"] for g in results),
                    with_payment=sum(bool(g["rows"]) for g in results), paid=audit["totals"]["issued"],
                    tails=len(pending), pending_actions=Counter(f"ACTION{r['action'][0]}" for r in pending),
                    pending_sources=Counter(r["source"] for r in pending))
    return dict(producer=producer, manifest=sha, source=launch["launch_build"]["source_sha256"], coverage=coverage,
                scope="paid_prefix" if partial else "sealed_selected_actions",
                formal_acceptance=False, unstarted=waiting, budget=launch["budget"], games=results, **audit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prefix", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.root.resolve(), partial=args.prefix), ensure_ascii=False, sort_keys=True, separators=(",", ":")))
