"""Compact deterministic paths and per-cursor payments from frozen public choices."""
import json

import numpy as np

from scripts.v14_control_qualification import checked_public_branches, check_selected_goal_feedback
from scripts.v14_public_prefix import read_public_file
from scripts.v21_control_components import checked_control_components
from scripts.v22_health import identity, require
from scripts.v22_numeric_bindings import binding_scope, check_offer
from tests.bench.v14_policy_evidence import (
    check_task_mapping, observable_successor, projected_command_legal,
)
from tests.bench.v21_common_sdk import evaluate, initial


def common_path(plan, before, prior, *, control=None):
    """Freeze every command and member obligation. Discard the image immediately."""
    require(plan["origin"] == before and sorted(prior["available_actions"]) == plan["menu"] and plan["path"],
            "foreign common plan")
    predicted = initial(plan)
    require(np.array_equal(predicted, prior["frame"][-1]), "changed common origin")
    condition = None
    if "purpose" in plan:
        if control is not None:
            check_offer(control, plan)
        condition = binding_scope(plan)
        colors = [int(predicted[y, x]) for x, y in plan["sites"]]
        source = list(range(1, len(colors)+1))
        roles = plan["question"].get("components", [plan["question"]])
    else:
        require(plan["answer"]["status"] == "yes", "unsupported legacy common plan")
    path = []
    for key, row, positions in zip(plan["path"], plan["steps"], plan["trace"], strict=True):
        require(type(key) is int and 0 < key <= len(plan["bindings"]) and
                row["command"] == plan["bindings"][key-1] and
                projected_command_legal(dict(actions=plan["menu"]), row["command"]), "illegal common path")
        seen = set()
        for x, y, old, new in row["writes"]:
            require((x, y) not in seen and 0 <= x < predicted.shape[1] and 0 <= y < predicted.shape[0] and
                    predicted[y, x] == old and new != old, "stale common path")
            seen.add((x, y))
            predicted[y, x] = new
        if "purpose" in plan:
            # Replay even the unissued suffix from the same start. A preferred
            # binding has to realize each signed position and member value.
            moved = [None]*len(source)
            for i, destination in enumerate(plan["moves"][key-1]):
                moved[destination-1] = source[i]
            source = moved
            values = [colors[i-1] for i in source]
            occupancy = [i for role in roles for i, color in enumerate(values, 1) if color == role["color"]]
            require(row["source"] == source and row["values"] == values and positions == occupancy and
                    all(predicted[y, x] == color for group, color in zip(plan["members"], values, strict=True)
                        for x, y in group), "changed common member projection")
        obligation = dict(command=row["command"], members=plan["members"], question=plan["question"],
                          positions=positions, sites=plan["sites"], side=row["side"], values=row["values"],
                          expected=predicted.ravel(order="F").tolist(), extent=plan["extent"], origin=before)
        path.append(dict(command=row["command"], proof=identity(obligation)))
    if condition is not None:
        path[0]["condition"] = condition
    return path


def common_result(slot, control, actual, data, step):
    current = control["current"]
    fields = ("command", "members", "question", "positions", "sites", "side", "values", "expected", "extent", "origin")
    require(slot["proof"] == identity({k: current[k] for k in fields}) and
            current["command"] == control["issued"] == actual["command"] == step["action"] and
            actual["status"] == "checked" and control["id"] == actual["id"] and
            actual["event"] == step["event"] and actual["before"] == step["before"] and
            actual["step"] == current["step"] == control["step"], "changed common obligation or consumer")
    expected = np.asarray(current["expected"]).reshape(current["extent"], order="F")
    index = 0 if step["boundary"] == "level_boundary" else len(data["frame"])-1
    require(actual["index"] == index+1, "changed plan endpoint")
    missed, unread = None, False
    for i, (frame, check) in enumerate(zip(data["frame"], actual["windows"], strict=True)):
        if i > index:
            continue  # Next level, outside the original plan.
        image = np.asarray(frame)
        if image.shape != expected.shape:
            require(check["status"] == "incomparable", "changed plan frame domain")
            unread = True
            continue
        observed = evaluate(image, expected, current, current, current["positions"])
        require(check["status"] == "compared" and check["missed"] == observed.pop("members")
                and all(check[k] == v for k, v in observed.items()), "changed plan assessment")
        reason = next((name for name in ("references", "complete", "projected") if not observed[name]), None)
        if check["missed"]:
            point = next(dict(i=j, p=[x, y], observed=int(image[y, x]), predicted=value)
                         for j, (members, value) in enumerate(zip(current["members"], current["values"], strict=True), 1)
                         for x, y in members if image[y, x] != value)
            require(point == check["first_error"], "wrong first plan mismatch")
            missed = missed or dict(frame=i+1, reason="member", **point)
        elif reason:
            missed = missed or dict(frame=i+1, reason=reason)
        elif observed["covered"] and observed["screen"]:
            missed = missed or dict(frame=i+1, reason="screen", pixels=observed["screen"])
    terminal = current["length"] == current["step"]
    if not unread:
        require(actual["reached"] == observed["goal"], "unverified common endpoint")
        if terminal and not observed["goal"]:
            missed = missed or dict(frame=index+1, reason="goal")
    continuing = actual["continuation"]
    require(type(continuing) is bool and not (terminal and continuing), "plan continued beyond its length")
    if missed is not None:
        return "failed", missed, actual["relation"]
    if unread:
        return "pending", None, "unobserved_successor"
    if terminal:
        return "completed", None, None
    return ("continued", None, None) if continuing else ("aborted", None, actual["relation"])


def deterministic(steps):
    return bool(steps and all(s.get("belief") == [s["before"]] and s.get("next_belief") == [s["after"]]
                              for s in steps) and len({s["before"] for s in steps}) == len(steps))


def projected_path(steps, states=None):
    """Reject non-composable fragments, even when the final state agrees."""
    require(deterministic(steps), "nondeterministic plan")
    path = []
    for i, edge in enumerate(steps):
        child = steps[i+1] if i+1 < len(steps) else None
        require(edge["rank"] == len(steps)-i and edge["next_command"] == (child["action"] if child else None)
                and (not child or edge["after"] == child["before"]), "broken projected suffix")
        if states is None:
            target = edge["successor"]
        else:
            start = states[edge["before"]]
            after = states[edge["after"]]
            require(after["goal"] == (child is None) and projected_command_legal(start, edge["action"])
                    and after["observation"] == edge["label"], "wrong projected state or goal")
            target = dict(frame=after["frame_sha256"], actions=after["actions"], shape=after["shape"])
        path.append(dict(command=edge["action"], proof=identity(edge), target=target))
    return path


def projected_result(slot, feedback, data, level, final):
    actual = observable_successor(data)
    target = slot["target"]
    win = data["state"] == "WIN" and final
    reason = next((k for k in ("shape", "frame", "actions")
                   if target[k] != actual[k] and not (win and k == "actions")), None)
    if reason is None and not win and (data["levels_completed"] != level or data["state"] == "GAME_OVER"):
        reason = "level_or_terminal"
    if reason:
        require(feedback not in ("supported", "achieved"), "false planning continuation")
        return "failed", dict(reason=reason, expected=target, actual=actual), feedback
    if feedback.startswith("suspended"):
        return "pending", None, feedback
    if feedback.startswith("withdrawn"):
        return "failed", dict(reason=feedback), feedback
    require(feedback == ("achieved" if final else "supported"), "premature projected completion")
    # A final frame prediction cannot specify intervening animation frames.
    if len(data["frame"]) > 1:
        return "pending", None, "uncommitted_intermediate_frames"
    return ("completed" if final else "continued"), None, None


class Plans:
    def __init__(self, public):
        self.public = public
        self.active = {}

    def _open(self, lane, root, goal, step, path, remaining):
        require(path and type(remaining) is int and remaining >= 1, "missing plan budget")
        return dict(kind="plan", lane=lane, root=root, problem=goal, version=identity(path), path=path,
                    first=step["step"], length=len(path), index=1, deadline=step["step"]+remaining-1,
                    prefix=0, legal_prefix=0, level=step["level"], segment=step["segment"], unresolved=False)

    def _result(self, cursor, status, *, issued, error=None, reason=None, evidence=None, continue_failed=False):
        lane = cursor["lane"]
        first = cursor["index"] == 1
        row = {k: v for k, v in cursor.items() if k != "path"}
        slot = cursor["path"][cursor["index"]-1]
        row.update(status=status, issued=issued, expected=slot["command"], proof=slot["proof"],
                   error=error, reason=reason, evidence=evidence)
        if first:
            row["path"] = cursor["path"]
        if continue_failed:
            require(lane == "common" and issued and status == "failed" and error
                    and cursor["index"] < cursor["length"] and evidence, "unbound continuation after failure")
            row["continue_failed"] = True
            cursor.setdefault("first_failure",cursor["index"])
        if issued:
            cursor["legal_prefix"] += 1
            if status in ("continued", "completed") and not cursor["unresolved"] and "first_failure" not in cursor:
                cursor["prefix"] += 1
        if cursor["unresolved"] and status == "completed":
            row.update(status="pending", reason="prior_unobserved_successor")
        row.update(prefix=cursor["prefix"], legal_prefix=cursor["legal_prefix"])
        if continue_failed or status == "continued" or (status == "pending" and reason == "uncommitted_intermediate_frames"
                                    and cursor["index"] < cursor["length"]):
            cursor["index"] += 1
            cursor["unresolved"] |= status == "pending"
            self.active[lane] = cursor
        return row

    def inspect(self, step, event, decision, check, prior, data, sequence):
        rows = []
        remaining = decision["task_arbitration"].get("remaining_actions")
        ctrl = (decision.get("adjacent_effect") or {}).get("control") or {}
        common = ctrl.get("status") == "offered"
        policy = decision.get("policy") or {}
        plan = policy.get("goal_plan")
        operation = policy.get("operation")
        projected = plan or operation in ("freeze_observed_goal_policy", "revalidate_goal_suffix")
        for lane, cursor in list(self.active.items()):
            slot = cursor["path"][cursor["index"]-1]
            reason = None
            if cursor["segment"] != step["segment"] or cursor["level"] != step["level"]:
                reason = "boundary"
            elif step["step"] > cursor["deadline"]:
                reason = "deadline"
            elif not projected_command_legal(dict(actions=prior["available_actions"]), slot["command"]):
                reason = "menu"
            resumed = (common and ctrl["id"] == cursor["root"] if lane == "common" else
                       projected and (plan or {}).get("root_command", policy.get("parent_command")) == cursor["root"]
                       and operation != "freeze_observed_goal_policy")
            require(not (reason and resumed and (lane != "common" or ctrl["adopted"])), "issued invalid suffix")
            if not resumed:
                del self.active[lane]
                reason = reason or (ctrl.get("interrupted") or {}).get("reason") or policy.get("withdrawn_suffix")
                rows.append(self._result(cursor, "aborted", issued=False, reason=reason or "not_reissued"))
        if common and (ctrl.get("plan") or ctrl.get("current") or "common" in self.active):
            cursor = self.active.pop("common", None)
            if cursor is None:
                p = ctrl["plan"]
                require(p and p["id"] == ctrl["id"] and ctrl["step"] == 1, "detached common suffix")
                require(decision["adjacent_effect"].get("version", 0) < 4 or "purpose" in p,
                        "missing common proof")
                path = common_path(p, step["before"], prior, control=ctrl)
                cursor = self._open("common", p["id"], identity(p["question"]), step, path, remaining)
                if "condition" in path[0]:
                    cursor["condition"] = path[0]["condition"]
            else:
                require(not ctrl.get("plan"), "replaced common suffix")
            actual = check["adjacent_effect"]["control"]
            require(ctrl["step"] == cursor["index"], "wrong common cursor")
            if not ctrl["adopted"]:
                require(actual["status"] == "not_dispatched", "unissued common payment")
                rows.append(self._result(cursor, "unissued", issued=False, reason="not_dispatched"))
            else:
                require(ctrl["current"]["length"] == cursor["length"], "shortened common obligation")
                status, error, reason = common_result(cursor["path"][cursor["index"]-1], ctrl, actual, data, step)
                rows.append(self._result(cursor, status, issued=True, error=error, reason=reason,
                                         evidence=identity(actual["windows"]),
                                         continue_failed=status == "failed" and actual["continuation"]))
        if plan:
            checked_control_components(decision, check, event, prior, data)
            if decision.get("control_components_version"):
                question = decision["task_arbitration"]["choice"]["question"]
                paid = [c for c in check.get("control_qualifications", ())
                        if c["participation"] == "dispatch" and c["question"] == question]
                owners = [c["control_use"] for c in decision["question_contracts"]
                          if c["question"] == question and "control_use" in c]
                require(len(owners) == len(paid) == 1, "projected command missing a unique control payment")
                target = owners[0]["definition"]["target"]
                check_selected_goal_feedback(decision, check, target, paid[0]["status"], step["event"],
                                             paid[0]["result"])
                if deterministic(policy["steps"]):
                    require(target["successor"] == policy["steps"][0]["successor"],
                            "projection substituted another goal successor")
        if projected:
            projected_row = self._projected(step, prior, data, policy, check, sequence, remaining)
            if projected_row:
                rows.append(projected_row)
        return rows

    def _projected(self, step, prior, data, note, check, sequence, remaining):
        cursor = self.active.pop("projected", None)
        plan = note.get("goal_plan")
        states = None
        if note["operation"] == "freeze_observed_goal_policy":
            name = "plans/"+step["command"]+".json"
            require(note["artifact"] == name, "foreign projected plan")
            frozen = json.loads(read_public_file(self.public, name)[0])
            require(frozen["before_ref"] == step["before"], "foreign projected start")
            check_task_mapping(frozen, prior, sequence, step["before"])
            edges = frozen["steps"]
            if len(frozen["roots"]) != 1 or not deterministic(edges):
                return None
            states = {s["id"]: s for s in frozen["states"]}
            require(frozen["roots"] == [edges[0]["before"]] and
                    states[frozen["roots"][0]]["frame_sha256"] == observable_successor(prior)["frame"] and
                    states[frozen["roots"][0]]["actions"] == sorted(prior["available_actions"]), "wrong root")
            for s in edges:
                matching = [x for x in frozen["edges"] if (x["before"], x["action"]) == (s["before"], s["action"])]
                require(matching and {x["after"] for x in matching} == {s["after"]} and
                        any(x["rule"] == s["rule"] and x["expected"] == s["expected"] for x in matching),
                        "ambiguous projected successor")
            goal = identity(frozen["goal"])
        else:
            edges = note["steps"]
            if not deterministic(edges) and cursor is None:
                return None
            if plan:
                checked_public_branches(edges, note["goal"]["goal_action"], step["level"], plan["rank"])
                goal = identity(note["goal"])
                require(plan["previous"] == (step["before"] if cursor else None) and
                        plan["root_command"] == (cursor["root"] if cursor else step["command"]), "detached goal")
            else:
                require(cursor, "orphan projected suffix")
                goal = cursor["problem"]
        require(note["projected_steps_sha256"] == identity(edges) and note["projected_state"] == edges[0]["before"],
                "unsealed projected trace")
        if cursor is None:
            cursor = self._open("projected", step["command"], goal, step, projected_path(edges, states), remaining)
        require(goal == cursor["problem"] and [identity(e) for e in edges] ==
                [s["proof"] for s in cursor["path"][cursor["index"]-1:]], "projected suffix changed")
        slot = cursor["path"][cursor["index"]-1]
        require(slot["command"] == step["action"] and projected_command_legal(
                dict(actions=prior["available_actions"]), slot["command"]), "unissued projected command")
        result = check["policy"]
        require(result["projected_steps_sha256"] == note["projected_steps_sha256"] and
                all(result.get(k) == note.get(k) for k in ("goal_plan", "steps", "projected_state")),
                "wrong goal payment")
        status, error, reason = projected_result(slot, result["feedback"], data, step["level"],
                                                 cursor["index"] == cursor["length"])
        return self._result(cursor, status, issued=True, error=error, reason=reason,
                            evidence=identity([result["feedback"], step["receipt"]]))
