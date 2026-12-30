"""Reopen each original dispatch and compare raw settlements against the live and retrospective checks."""
from hashlib import sha256
import json

import numpy as np

from scripts.check_v13_process import check_dispatch_seal, check_receipt_command
from scripts.v14_click_binding import CLICK_CLASSES, checked_click_binding
from scripts.v14_public_prefix import (checked_payment_index, checked_payment_seal, confirmed_public_response,
                                       ordered_event_paths, read_public_file)
from scripts.v20_control import checked_action_opportunities, command
from scripts.v22_chain_review import fields
from scripts.v22_health import identity, require
from scripts.v22_live_health import check_scorecard_open
from scripts.v22_step_recheck import command_reading, frame


def original_dispatches(public, game):
    """每次公开实收先独立对上物理派发。尚无检查的尾步仍算实收。"""
    def load(name):
        return json.loads(read_public_file(public, name)[0], object_pairs_hook=fields)

    previous = prior = None
    for index, path in enumerate(ordered_event_paths(public), 1):
        event = load(path.relative_to(public))
        ref, key = event["command_ref"], event["event_id"]
        require(path.stem == key and key.endswith("-"+ref) and ref == f"c{int(ref[1:]):09d}" and
                event["before_ref"] == (previous["event_id"] if previous else None),
                "bad original chronology")
        order = load("commands/"+ref+".json")
        check_receipt_command(order, event, game)
        if index == 1:
            require(not event["action"]["id"], "unobserved initial menu")
            if ref == "c000000002":
                check_scorecard_open(public, event, game)
            else:
                require(ref == "c000000001", "lost initial command")
        else:
            require(event["sequence"] == previous["sequence"]+1, "lost confirmation")
        require(event["sequence"] == int(ref[1:]), "shifted dispatch")
        data = confirmed_public_response(public, event, order)
        if event["action"]["id"]:
            decision = check_dispatch_seal(public, event, order, (previous, prior))
            require(decision is not None, "unsigned paid decision")
            yield event, decision, prior, data
            del decision
        else:
            require(event.get("dispatch") is None, "forecast charged to a reset")
        previous, prior = event, data


def original_records(public, game):
    """Read only the signed subset needed here. Query verdicts have their own independent replay."""
    session = json.loads(read_public_file(public, "learning/session.json")[0], object_pairs_hook=fields)
    paid = []
    for event, decision, prior, data in original_dispatches(public, game):
        ref = event["command_ref"]
        raw = read_public_file(public, "checks/"+ref+".json")[0]
        checked_payment_seal(public, session, decision, event, event["dispatch"]["decision_sha256"],
                             sha256(raw).hexdigest())
        checked = json.loads(raw, object_pairs_hook=fields)
        del raw
        paid.append(ref)
        yield event, decision, checked, prior, data
        del decision, checked
    checked_payment_index(public, session, paid)


def domain(event, prior, data):
    if prior["game_id"] != data["game_id"]:
        return "different_game"
    if prior["guid"] != data["guid"]:
        return "different_session"
    if data["full_reset"]:
        return "reset"
    if prior["levels_completed"] != data["levels_completed"]:
        return "level_boundary"
    if prior["state"] != "NOT_FINISHED":
        return "inactive_predecessor"
    if event["action"]["id"] == 7:
        return "isolated"
    if data["state"] != "NOT_FINISHED":
        return "terminal"
    if any(np.shape(img) != np.shape(prior["frame"][-1]) for img in data["frame"]):
        return "frame_domain_changed"
    return "continuous"


def click_reading(event, decision, check, prior, data, menu):
    """Count screen positions separately from support classes, proposals and candidate occurrences."""
    grid = {}
    trace = checked_click_binding(decision, check, event, prior, data, required=True,
                                  grid_report=grid, expand_grid=True)
    if "6" not in menu:
        require(trace is None and not grid, "click address outside a menu")
        return None
    row = menu["6"]
    domain = decision["click_binding_domain"]
    ready = {command(c["action"])[1:] for c in decision["task_arbitration"]["candidates"]
             if c["action"]["id"] == 6 and c["ready"]}
    classes = {tuple(p["point"]): p["kind"] for p in grid["details"]["points"]}
    require(set(domain["counts"]) == set(CLICK_CLASSES) and sum(domain["counts"].values()) == row["legal"]
            and len(classes) == grid["point_count"] == row["offered"] and len(ready) == row["ready"]
            and ready <= classes.keys(), "unpaid public parameter domain")
    chosen = None if not trace else trace["selected"]["kind"]
    if trace:
        require(tuple(trace["selected"]["point"]) in ready and chosen in CLICK_CLASSES,
                "issued click outside the ready set")
    for kind in CLICK_CLASSES:
        total = domain["counts"][kind]
        offers = grid["counts"][kind]
        admitted = sum(classes[p] == kind for p in ready)
        require(type(total) is int and int(chosen == kind) <= admitted <= offers <= total,
                "unbound grid proposal or selected support")
        row[kind+"_legal"] = total
        row[kind+"_offered"] = offers
        row[kind+"_ready"] = admitted
        row[kind+"_selected"] = int(chosen == kind)
    return dict(partition=domain["partition"], selected=chosen, grid=grid["seal"],
                grid_evidence=grid["evidence"], proposals=grid["reader_count"],
                phase_evidence=identity(trace) if trace else None)


def plan_reading(control, cmd, before, after, sample):
    """A prefix may be judged now, while the final target is still pending."""
    detail, counters = sample["details"], sample["counts"]
    plan = control or {}
    offered = plan.get("status") == "offered"
    adopted = offered and plan["adopted"]
    now = plan.get("current") if adopted else None
    require(counters.get("plan_offered", 0) == int(offered)
            and counters.get("plan_adopted", 0) == int(adopted)
            and counters.get("prefix_compared", 0) == int(bool(now)), "lost prefix opportunity")
    if not now:
        require(detail.get("prefix") is None, "unissued prefix judged")
        return dict(prefix="no_opportunity", screen="no_opportunity", target="no_opportunity",
                    reason="measurement" if adopted else "not_selected" if offered else "unoffered")
    require(now["command"] == plan["issued"] == cmd and now["step"] == plan["step"]
            and 1 <= now["step"] <= now["length"] and now["extent"] == list(after.shape),
            "detached control prefix")
    expected = np.asarray(now["expected"]).reshape(after.shape, order="F")
    roles = now["question"].get("components", [now["question"]])
    members = set()
    complete, wrong = True, 0

    def value(site):
        x, y = site
        require(type(x) is type(y) is int and 0 <= x < after.shape[1] and 0 <= y < after.shape[0],
                "target outside the paid reply")
        return int(after[y, x])

    for group, color in zip(now["members"], now["values"], strict=True):
        readings = []
        for site in group:
            readings.append(value(site))
            x, y = site
            require((x, y) not in members and expected[y, x] == color, "unbound or repeated plan member")
            members.add((x, y))
        require(group, "empty plan member")
        wrong += sum(v != color for v in readings)
        complete &= len(set(readings)) == 1
    positions = []
    assigned = refs = True
    for role in roles:
        indices = [i for i, site in enumerate(now["sites"], 1) if value(site) == role["color"]]
        assigned &= len(indices) == len(role["start"])
        positions.extend(indices)
        refs &= all(value(site) == ref.get("color", role["color"]) for ref in role["refs"] for site in ref["pixels"])
    projected = assigned and positions == now["positions"]
    reached = complete and refs and assigned and positions == now["question"]["targets"]
    screen_errors = int(np.count_nonzero(expected != after))
    known = now["side"] != "unknown"
    due = now["step"] == now["length"]
    observed = dict(id=plan["id"], step=now["step"], length=now["length"], missed=wrong,
                    complete=complete, references=refs, projected=projected, goal=reached,
                    screen=screen_errors, covered=known, outside=screen_errors-wrong)
    require(identity(detail["prefix"]) == identity(observed)
            and counters.get("planned_end", 0) == int(due)
            and counters.get("goal_reached", 0) == int(due and reached), "prefix, members or target changed")
    changed = int(np.count_nonzero(before != after))
    inside = sum(int(before[y, x] != after[y, x]) for x, y in members)
    return dict(prefix="fulfilled" if not wrong and projected and refs else "violated",
                screen="unknown" if not known else "violated" if screen_errors else "fulfilled",
                target="not_due" if not due else "fulfilled" if reached else "violated",
                id=plan["id"], members=len(members), inside_changes=inside, outside_changes=changed-inside,
                missed_members=wrong, outside_errors=screen_errors-wrong if known else None)


def verify_settlement(reading, report, row, sample):
    """Compare raw payment, live diagnosis and the closed receipt over the same obligations."""
    actual = reading["sites"]
    details = sample["details"]
    counts = sample["counts"]
    covered = reading["mode"] != "unknown"
    exact = reading["endpoint"] == "fulfilled"
    expected = dict(status="settled", covered=covered, exact=exact, changed=actual["actual"],
                    predicted=actual["predicted"], hits=actual["hits"], counts=reading["changes"],
                    missed=actual["actual"]-actual["hits"], wrong=actual["predicted"]-actual["hits"])
    require(identity(expected) == identity({k: report[k] for k in expected})
            and identity(report["ordered"]) == identity(reading["sequence"]), "payment or ordered settlement")
    require(all(row["prediction"][k] == actual[k] for k in ("hits", "predicted", "actual"))
            and row["changes"] == reading["changes"] and row["restored"] == reading["restored"],
            "independent receipt changed the outcome")
    require(all(counts.get("final_"+k) == v for k, v in actual.items()) and
            all(details["layers"]["final"][k] == v for k, v in actual.items() if k != "actual")
            and counts["phase_edits"] == reading["transitions"] and counts["restored"] == reading["restored"]
            and counts.get("abstained", 0) == int(not covered)
            and counts.get("hold_promised", 0) == int(reading["mode"] == "hold")
            and counts.get("hold_correct", 0) == int(reading["mode"] == "hold" and exact),
            "live endpoint diagnosis")
    n = reading["promised"]
    require(details["order"]["received"] == reading["received"] and details["order"]["predicted"] == n
            and details["order"].get("first_error") == reading["first_error"]
            and counts.get("ordered_known", 0) == int(bool(n))
            and counts.get("ordered_exact", 0) == int(reading["ordered"] == "fulfilled"),
            "live ordered diagnosis")


def paid_reading(event, decision, check, prior, data, row, sample):
    cmd = list(command(event["action"]))
    before = frame(prior["frame"][-1])
    details = sample["details"]
    ticket = decision.get("adjacent_effect")
    physical = domain(event, prior, data)
    reported = "isolated_probe" if physical == "continuous" and not ticket else physical
    require(event["action"] == decision["action"] == check["action"] and
            event["before_ref"] == decision["before_ref"] == row["before"] == details["before"]
            and event["command_ref"] == decision["command_id"] == row["command"] == details["command"]
            and event["event_id"] == row["event"] == sample["event"]
            and event["response_blob"] == sample["response"]
            and event["dispatch"]["decision_sha256"] == row["decision"] == details["decision"]
            and event["dispatch"]["before_frame_sha256"] == sha256(before.tobytes(order="F")).hexdigest()
            and prior["available_actions"] == details["menu"] and reported == row["boundary"] == sample["boundary"]
            and cmd == row["action"] == details["selected_action"] == sample["action"]
            and (ticket or cmd[0] == 7 or decision.get("isolated_probe") is not None),
            "detached public opportunity, command or diagnosis")
    census = checked_action_opportunities(decision, event, prior)
    require(identity(census) == identity(details["opportunities"]), "live candidate partition")
    forecast, ordered = {}, {}
    if ticket:
        forecast = ticket["forecast"]
        ordered = ticket["generation"]["ordered"]
        require(ticket["before"] == event["before_ref"] and cmd == forecast["command"]
                and (not ordered["windows"] or ordered["count"] == len(ordered["windows"])),
                "unbound forecast or ordered phases")
    edits = [v[1:] for v in forecast.get("edits", ()) if v[0] == 0]
    reading = command_reading(row["step"], row["segment"], cmd, before, data["frame"], prior["available_actions"],
                              physical, edits, forecast.get("expects_empty", False), ordered=ordered.get("windows"),
                              extent=ordered.get("count"), opportunities=census["actions"])
    reading["click"] = click_reading(event, decision, check, prior, data, reading["menu"])
    reading.update(event=row["event"], before=row["before"], command=row["command"], decision=row["decision"],
                   level=prior["levels_completed"], before_image=event["dispatch"]["before_frame_sha256"],
                   reported_boundary=reported, receipt=event["response_blob"], session=identity(data["guid"]),
                   unanswered_probe=reported == "isolated_probe")
    if reported == "continuous":
        verify_settlement(reading, check["adjacent_effect"], row, sample)
        reading["plan"] = plan_reading(ticket.get("control"), cmd, before, frame(data["frame"][-1]), sample)
    else:
        require("prediction" not in row and "layers" not in details and "order" not in details,
                "forbidden endpoint across diagnostic boundary")
    return reading
