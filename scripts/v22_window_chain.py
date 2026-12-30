"""Reconcile paid commands, step diagnoses, independent replies and unduplicated clock intervals."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

from scripts import v22_chain_review as chain, v22_capabilities as capabilities
from scripts import v22_lifecycle as lifecycle, v22_live_health as live, v22_review_timing as timing
from scripts.v22_capabilities import require
from scripts.v22_chain_review import read, write
from scripts.v22_health import History, identity
from scripts.v22_health_catalog import catalog, coverage, live_rates

WIDTH = 5
TASKS = {f"{n:02d}" for n in range(1, 79)}
PANELS = ("capability", "generated_reads", "generated_route", "generated_methods")
GRADES = {"equivalent", "partial", "uncovered", "no_opportunity"}
BLIND = {"dimensions": 63, "dependencies": 189, "feedback": 140, "layers": 7}


def task_readings(groups):
    keys = [k for assigned in groups.values() for k in assigned]
    require(len(keys) == len(TASKS) and set(keys) == TASKS and
            groups.keys() <= {"reading", "reviewed", "kernel_only", "waiting", "separate_check"},
            "omitted or duplicated health task")
    return groups


def check_blind(review):
    """Each unsupported relation retains a reason. It cannot be counted as a measured zero."""
    require(set(review["grades"]) == GRADES and len(review["views"]) == 11 and
            len({row["index"] for row in review["views"]}) == 11, "wrong blind reference")
    result = {}
    for name, n in BLIND.items():
        rows = review[name]
        field = ("index",) if name == "dimensions" else ("layer",) if name == "layers" else ("source", "target")
        keys = {tuple(r[k] for k in field) for r in rows}
        statuses = Counter(row["status"] for row in rows)
        reasons = Counter(row["reason"] for row in rows if row["status"] == "unverified")
        require(len(rows) == len(keys) == n and statuses.keys() <= GRADES | {"unverified"} and
                review["counts"][name] == {g: statuses[g] for g in GRADES} and
                dict(reasons) == review["unresolved"]["reasons"][name] and
                review["unresolved"]["counts"][name] == statuses["unverified"], "changed blind coverage")
        result[name] = dict(review["counts"][name], unverified=statuses["unverified"])
    return result


class Followups:
    """Track a signal only on its own opportunities. A boundary censors outstanding work."""
    def __init__(self, game, launch):
        self.game = game
        self.version = launch["step_health_version"]
        require(self.version == live.VERSION and launch["step_health_contract"] == catalog()["digest"],
                "different step health contract")
        self.chain = identity([self.version, game, WIDTH, launch["step_health_contract"]])
        self.pending, self.bindings, self.histories = {}, {}, {}
        self.counts, self.requests = Counter(), Counter()
        self.segment = self.step = 0

    def clear(self):
        self.counts.update(censored_signals=len(self.pending), censored_bindings=len(self.bindings))
        self.pending.clear()
        self.histories.clear()
        self.bindings.clear()

    def read(self, row, sample):
        self.step += 1
        step, action = self.step, row["action"]
        detail = sample["details"]
        require(sample["parent"] == self.chain and sample["game"] == self.game and sample["version"] == self.version
                and step == row["step"] and all(row[k] == sample[k] for k in
                                               ("segment", "boundary", "action", "step", "event")) and
                all(row[k] == detail[k] for k in ("decision", "before", "source", "command")) and
                row["progress"] == [detail["level"], detail["next_level"]] and action == detail["selected_action"]
                and action[0] in detail["menu"] and len(set(detail["menu"])) == len(detail["menu"]),
                "detached action, decision or diagnosis")
        route = row.get("generated_route")
        if route is not None:
            require(route["selected"] == action and route["menu"] == detail["menu"] and
                    all(route[k] == row[k] for k in ("before", "event", "boundary")) and
                    (not route["changed"] or (route["without"] and route["without"] != action)),
                    "unrelated control or ablation")
        for k in ("capability", "generated_reads"):
            if row.get(k):
                require(all(row[k][slot] == row[slot] for slot in ("before", "event")), "foreign generated use")
        require(type(row["segment"]) is int and row["segment"] >= self.segment, "reversed diagnostic segment")
        censored = []
        if self.segment < row["segment"]:
            censored.extend(self.pending.items())
            self.clear()
            self.segment = row["segment"]
        boundary = row["boundary"] != "continuous"
        signals = sample["signals"]
        plain = {key for key in signals if "/" not in key}
        prefix = "ACTION"+str(action[0])+"/"
        require(set(signals) == plain | {prefix+k for k in plain} and (not boundary or not signals),
                "unpaired signal or cross-boundary recovery")
        for key, signal in signals.items():
            success = signal["event"] in ("ok", "recovered")
            if key in plain:
                require(success == (signals[prefix+key]["event"] in ("ok", "recovered")),
                        "different action and pooled observation")
            history = self.histories.setdefault(key, History(WIDTH))
            require(identity(history.update(step, success)) == identity(signal), "changed failure or recovery")
            if success:
                self.pending.pop(key, None)
            else:
                self.pending.setdefault(key, step)
        require(sample["pending"] == sorted(self.pending) and sample["feedback"] == live.feedback(sample),
                "lost failure, route or unresolved diagnosis")
        bindings = []
        if boundary:
            require(sample["censored"] == sample["pending"], "boundary lost unresolved work")
            censored.extend(self.pending.items())
            self.clear()
            self.segment += 1
        else:
            bindings = live.revisit_failures(self.bindings, detail, Counter(), step)
            require("censored" not in sample and bindings == detail["binding_reviews"],
                    "lost or fabricated binding recheck")
        requests = detail.get("requests_since_snapshot", {})
        require(sum(requests.values()) == sample["counts"].get("native_requests", 0), "kernel denominator changed")
        self.counts.update(sample["counts"])
        self.requests.update(requests)
        self.chain = identity(sample)
        return dict(step=step, event=row["event"], action=action, before=row["before"], command=row["command"],
                    prefix=row["prefix"], boundary=row["boundary"], decision=row["decision"], source=row["source"],
                    progress=row["progress"], question=detail.get("question"), response=sample["response"],
                    chain=self.chain, receipt=identity(row), feedback=sample["feedback"],
                    censored=dict(censored), open_signals=len(self.pending), open_bindings=len(self.bindings),
                    binding_reviews=dict(Counter(x["state"] for x in bindings)),
                    failures=len(row["failures"]), refusals=len(row["refused"]),
                    modules={k: identity(row[k]) if k in row else None for k in PANELS},
                    control=None if route is None else {k: route[k] for k in
                            ("changed", "served", "without", "matched", "unread", "damage", "outside", "withdrawn")})

    def close(self, health):
        require(health["chain"] == self.chain and health["actions"] == self.step and
                health["game"] == self.game and self.counts == Counter(health["totals"]) and
                self.requests == Counter(health["requests"]) and health["capabilities"] ==
                coverage(live_rates(self.counts), self.requests), "changed terminal health or measured tasks")
        return task_readings(health["capabilities"]["groups"])



def physical_windows(rows, summary, trace):
    windows = lifecycle.verify_windows(rows, summary, trace)
    clocks = lifecycle.check_clocks(rows, trace, preview=False)
    for panel, old in zip(windows, summary["windows"], strict=True):
        part = rows[panel["first"]-1:panel["last"]]
        projections = [r["projection"] for r in part if "projection" in r]
        forecasts = [q for p in projections for q in (*p.get("previous_trials", ()), p)]
        costs = lifecycle.counts(trace["per_command"][r["command"]] for r in part)
        fields = dict(statuses=Counter(r["boundary"] for r in part), losses=panel["failures"],
                      reranked=len(forecasts)-len(projections), forecasts=Counter(p["status"] for p in forecasts),
                      projection=+lifecycle.counts(p["evidence"]["summary"] for p in forecasts if p.get("evidence")),
                      biggest_stage=max(costs, key=costs.get) if costs else None,
                      work=+lifecycle.counts(r.get("counts") or {} for r in part))
        require(identity(fields) == identity({k: old[k] for k in fields}), "changed cost, loss or forecast count")
        panel.update(phases_ns=dict(costs), statuses=fields["statuses"],
                     modules={name: old[name] for name in PANELS})
    require(sum(p["measured_ns"] for p in windows) == clocks["measured_ns"], "double-counted command cost")
    return windows, clocks


def checksums(attempt, audit, health):
    from scripts import v22_reflection as reflection
    from scripts.v22_settled_effects import diagnostic

    saved = attempt["reflection"]
    raw = json.dumps(audit, sort_keys=True, allow_nan=False).encode()
    require(sha256(raw).hexdigest() == saved["report"], "changed reflection report")
    reflection.bind_read_methods(audit, health, attempt["receipts"])
    result = reflection.outcome_summary(audit)
    expected = dict(result, feedback_effects=diagnostic(audit["feedback_effects"], health),
                    controls=audit["window_controls"]["counts"], terminal=audit["terminal_sha256"],
                    chain=audit["receipt_chain_sha256"], ledger=audit["ledger_sha256"],
                    sampler=audit["sampler_sha256"], recheck=audit["recheck_version"], report=saved["report"])
    require(identity(expected) == identity(saved), "changed independent completion")
    return result


def latency_windows(raw, windows, audit, *, missing=()):
    """Use the whole trajectory for lag, then attribute a retry to the step where it was submitted."""
    rows, requests = raw["rows"], raw["requests"]
    require(len(rows) == audit["ordinary"] and len(windows) == len(audit["windows"]), "wrong window population")
    samples = timing.intervals(rows)
    first = timing.disposition_samples(rows, requests)
    issues = audit["feedback_effects"]["problems"]
    expected = timing.linked_dispositions({"problems": issues}, rows)
    require([{k: v for k, v in r.items() if k != "at"} for r in requests] == expected,
            "lost or unrelated first disposition")
    submitted = defaultdict(list)
    for work, sample in zip(requests, first, strict=True):
        require((work["first"] is None) == (work["at"] is None), "missing disposition time")
        submitted[work["start"]].append(sample)
    origins = defaultdict(list)
    for issue in issues:
        origins[issue["start"]].append(issue)
    focus = {w["window"]: w for w in audit["computation_windows"]}
    planned = [f"window/{w['first']}/{w['last']}" for w in windows]
    require(len(focus) == len(audit["computation_windows"]) and focus.keys() <= set(planned)
            and [key for key in planned if key not in focus] == list(missing), "unreported missing window")
    seen = set()
    totals = Counter()
    for window, settled in zip(windows, audit["windows"], strict=True):
        start, end = window["first"], window["last"]
        require((settled["start"], settled["end"], settled["tail"]) == (start, end, window["tail"]) and
                not seen.intersection(range(start, end+1)), "overlap or missing tail in independent response")
        seen.update(range(start, end+1))
        residual = settled["terminal_residuals"]
        require(residual["due"] == 3*(end-start+1) ==
                sum(residual.get(k, 0) for k in ("verified", "violated", "inconclusive")),
                "shifted residual check")
        problems = [r for i in range(start, end+1) for r in origins[i]]
        attempts = [r for i in range(start, end+1) for r in submitted[i]]
        entry = focus.get(f"window/{start}/{end}")
        window.update(latency=timing.combined(samples[start-1:end], attempts)["totals"],
                      residuals=residual, independent=identity(settled), computation=entry,
                      problem_states=Counter(p["state"] for p in problems), owners=Counter(p["owner"] for p in problems))
        totals.update(issues=len(problems), attempts=len(attempts), unmeasured=int(entry is None))
    require(seen == set(range(1, len(rows)+1)) and totals["attempts"] == len(requests) and
            totals["issues"] == len(issues) and totals["unmeasured"] == len(missing), "unreviewed reaction or payment")
    return samples, first


def actions(public, attempt, health, launch, trace, rows, raw, windows):
    """One sequential read of the diagnostics, retaining cross-window and per-action histories."""
    from scripts.v22_step_recheck import game_reading
    from scripts.v22_step_sources import original_records, paid_reading

    history = Followups(attempt["game"], launch)
    original = original_records(public, attempt["game"])
    independent = []
    events = []
    segment = 0
    for event in health["evidence"]["events"]:
        if not event["action"][0]:
            segment += 1
            continue
        require(len(events) < len(rows) and rows[len(events)]["segment"] == segment, "lost reset or boundary")
        segment += int(rows[len(events)]["boundary"] != "continuous")
        events.append(event)
    data = []
    for window in windows:
        first, last = window["first"], window["last"]
        counts, requests = Counter(), Counter()
        for i in range(first-1, last):
            row, step, stamp = rows[i], events[i], raw["rows"][i]
            _, sample = read(live.root_for(public), f"step-{i+1:06d}.json")
            checked = history.read(row, sample)
            command = next(original, None)
            require(command is not None, "unbound diagnostic without original confirmation")
            independent.append(paid_reading(*command, row, sample))
            del command
            require(all(checked[k] == step[k] for k in ("step", "event", "command", "before", "action", "response"))
                    and all(checked[k] == stamp[k] for k in ("step", "event", "action", "chain")),
                    "step evidence, health and latency disagree")
            checked["measured_ns"] = sum(trace["per_command"][row["command"]].values())
            counts.update(sample["counts"])
            requests.update(sample["details"].get("requests_since_snapshot", {}))
            data.append(checked)
        rates = live_rates(counts)
        signals = [x for d in data[first-1:last] for x in d["feedback"]]
        window.update(live_tasks=task_readings(coverage(rates, requests)["groups"]),
                      measured={k: [v["hits"], v["trials"]] for k, v in rates.items() if v["trials"]},
                      feedback=Counter(x["state"] for x in signals if "/" not in x["metric"]),
                      by_action_feedback=Counter(x["state"] for x in signals if "/" in x["metric"]),
                      native_requests=requests, open_signals=dict(history.pending),
                      open_bindings=len(history.bindings), censored=sum(len(d["censored"]) for d in data[first-1:last]))
    require(next(original, None) is None and len(events) == len(rows) == len(data) == len(raw["rows"]),
            "different number of paid steps")
    trailing = dict(history.pending) if segment > history.segment else {}
    if segment > history.segment:
        history.clear()
    live_tasks = history.close(health)
    return dict(steps=data, windows=windows, live_tasks=live_tasks, chain=history.chain,
                step_recheck=game_reading(attempt["game"], independent),
                censored_on_final_reset=trailing, open_signals=history.pending,
                open_bindings=list(history.bindings.values()))


def delivery_windows(windows, evidence, replay, events):
    """Keep physical follow-up calls, first reads and paid commands in separate populations."""
    actual = {item["attempt"]: item for item in evidence["timeline"]}
    require(len(actual) == len(evidence["timeline"]) == evidence["dispositions"].get("effective", 0),
            "missing or duplicate effective diagnosis")
    used = {n for n, item in actual.items() if "first_read" in item}
    active = set(evidence["currently_unread"])
    require(len(used) == evidence["first_reads"] and sorted(set(actual)-used) == evidence["unread"] and
            sorted(active) == evidence["currently_unread"] and
            active <= set(evidence["unread"]) and
            Counter(actual[n]["reader"] for n in used) == Counter(evidence["readers"]),
            "wrong first-use or unread denominator")
    by_ref = {e["event"]: e for e in events}
    require(len(by_ref) == len(events), "duplicate review source")
    successors = {a["event"]: b["event"] for a, b in zip(events, events[1:])}
    physical = Counter()
    followed, physical_inputs = set(), set()
    require(replay["supported"] is (replay["reads"] is not None) and
            (replay["supported"] or not replay["published"]), "inapplicable consumer evidence")
    for readout in replay["reads"] or ():
        reader, calls, detail = (readout[k] for k in ("reader", "inputs", "evidence"))
        require(reader in ("owner_followup", "reset_boundary"), "foreign physical reader")
        expected = (["owners/"+detail["event"]] if reader == "owner_followup" else
                    ["dispatch/"+detail["reset"], "dispatch/"+detail["successor"]])
        call = (reader, *calls)
        require(call not in followed and all(type(n) is int and n in used for n in calls)
                and [actual[n]["obligation"] for n in calls] == expected,
                "wrong physical reader input")
        if reader == "reset_boundary":
            a, b = detail["reset"], detail["successor"]
            require(successors.get(a) == b and not by_ref[a]["action"][0] and by_ref[b]["action"][0],
                    "displaced RESET consumer")
        followed.add(call)
        physical_inputs.update((n, reader) for n in calls)
        physical[reader] += 1
    require(all((n, actual[n]["reader"]) in physical_inputs for n in used
                if actual[n]["reader"] in ("owner_followup", "reset_boundary")), "missing physical read")
    resets = []
    for window in windows:
        window["readers"] = Counter()
        window["unread"] = []
        window["followups"] = []
    for note in evidence["followups"]:
        span = note["window"].split("/")
        require(len(span) == 3 and span[0] == "window" and 1 <= int(span[1]) <= int(span[2])
                <= windows[-1]["last"], "invalid window follow-up")
        windows[(int(span[1])-1)//WIDTH]["followups"].append(note)
    for n, item in actual.items():
        kind, key = item["obligation"].split("/", 1)
        if kind == "window":
            start, end = map(int, key.split("/"))
            require(1 <= start <= end <= windows[-1]["last"], "foreign window timeline")
            step = start
        else:
            require(kind in ("dispatch", "settlement", "owners") and key in by_ref, "foreign reading source")
            if not by_ref[key]["action"][0]:
                require(kind == "dispatch", "charged RESET settlement")
                resets.append(item)
                continue
            step = by_ref[key]["step"]
        window = windows[(step-1)//WIDTH]
        require(window["first"] <= step <= window["last"], "previous window credited for late use")
        if n in used:
            window["readers"][item["reader"]] += 1
        else:
            window["unread"].append(dict(item, active=n in active))
    require(sum(sum(w["readers"].values())+len(w["unread"]) for w in windows)+len(resets) == len(actual) and
            sorted(x["attempt"] for x in resets if x["attempt"] not in used) == evidence["unread_reset_dispatches"],
            "missing or extra effective review")
    return dict(physical_calls=physical if replay["supported"] else None, first_inputs=evidence["readers"],
                consumers=replay, resets=resets,
                worker_cpu_seconds=evidence["worker_cpu_seconds"],
                worker_occupied_seconds=evidence["worker_occupied_seconds"], dispositions=evidence["dispositions"],
                active_unread=sorted(active), unread=evidence["unread"], charged_to_solver=False)


def prediction_contrasts(rows, summary):
    """Count positions in comparable predictions, never distinct colours, actions or method definitions."""
    finite = Counter(summary["capability"])
    panels = {}
    for index, name in enumerate(("plain", "last")):
        counts = Counter()
        for row in rows:
            part = row.get("capability")
            if not part or part["status"] not in ("settled", "partial"):
                continue
            size, missing = part["revision"]["positions"], part["missing"][0]
            baseline, picked = part["errors"][index], part["errors"][2]
            require(part["selected"] in (1, 2) and picked == part["errors"][part["selected"]-1]
                    and all(type(n) is int and 0 <= n <= size for n in (missing, baseline, picked))
                    and (part["status"] == "partial") == bool(missing), "wrong paid finite errors")
            counts.update(positions=size, uncovered=missing, baseline_errors=baseline, selected_errors=picked)
            if missing:
                # Both prediction errors are still measured on every pixel, but the reconstructed
                # joint reader cannot yet separate improvements from regressions for the whole step.
                counts.update(partial_positions=size, partial_delta=baseline-picked)
            else:
                joint = part["outcomes"][2] if index+1 != part["selected"] else picked
                require(0 <= joint <= min(baseline, picked) and baseline+picked-joint <= size,
                        "inconsistent jointly wrong positions")
                counts.update(complete_improved=baseline-joint, complete_regressed=picked-joint,
                              complete_positions=size)
        delta = counts["baseline_errors"]-counts["selected_errors"]
        require(counts["positions"] == finite["positions"] and counts["uncovered"] == finite["uncovered"]
                and counts["baseline_errors"] == finite[name+"_errors"]
                and counts["selected_errors"] == finite["selected_errors"] and
                delta == finite["better_than_"+name] ==
                counts["complete_improved"]-counts["complete_regressed"]+counts["partial_delta"],
                "incorrect finite baseline comparison")
        panels["finite_vs_"+name] = dict(counts, observations=counts["positions"], unit="paid_position",
                                         unavailable=finite["unavailable"], learning=finite["learning"],
                                         boundary=finite["boundary"], delta=delta if counts["positions"] else None,
                                         status="measured" if counts["positions"] else "no_comparable_prediction")
    panels["method_vs_same_precolour"] = method_contrast(summary["generated_methods"])
    return panels


def method_contrast(counts):
    methods = Counter(lifecycle.checked_counts(counts))
    count = methods["role_terminal"]
    require(count <= methods["used"] and count == sum(methods[key] for key in
            ("improved", "regressed", "both_right", "both_wrong")), "lost terminal method use")
    state = ("measured" if count else "other_roles_only" if methods["used"] else
             "unsettled" if methods["proposed"] else "no_use" if methods["conflicts"] else "no_opportunity")
    return dict(
        observations=count, unit="paid_terminal_output", status=state, unknown_all_roles=methods["unknown"],
        improved=methods["improved"], regressed=methods["regressed"], both_right=methods["both_right"],
        both_wrong=methods["both_wrong"], delta=methods["improved"]-methods["regressed"] if count else None)


def cohort(games):
    """Keep no-use cases visible, including when every measured game regressed."""
    require(games and all(row.keys() == next(iter(games.values())).keys() for row in games.values()),
            "different cohorts in prediction panels")
    result = {}
    for panel in next(iter(games.values())):
        data = {name: games[name][panel] for name in sorted(games)}
        measured = [k for k, v in data.items() if v["status"] == "measured"]
        require(len({v["unit"] for v in data.values()}) == 1 and all(
                type(v["observations"]) is int and v["observations"] >= 0 and
                ((v["observations"] > 0 and type(v["delta"]) is int and abs(v["delta"]) <= v["observations"])
                 if k in measured else (v["observations"] == 0 and v["delta"] is None)) for k, v in data.items()),
                "unmeasured comparison charged as a tie")

        def aggregate(names):
            return dict(games=len(names), observations=sum(data[k]["observations"] for k in names),
                        delta=sum(data[k]["delta"] for k in names) if names else None)

        outcomes = Counter(v["status"] for v in data.values() if v["status"] != "measured")
        outcomes.update("improved" if data[k]["delta"] > 0 else "regressed" if data[k]["delta"] < 0 else "tie"
                        for k in measured)
        winner = max((k for k in measured if data[k]["delta"] > 0), key=lambda k: data[k]["delta"], default=None)
        largest = max(measured, key=lambda k: data[k]["observations"], default=None)
        result[panel] = dict(games=data, outcomes=outcomes, total=aggregate(measured), largest_gain=winner,
                             without_largest_gain=aggregate([k for k in measured if k != winner]) if winner else None,
                             most_observations=largest, without_most_observations=aggregate(
                                [k for k in measured if k != largest]) if largest else None, causal_gain=None)
    return result


def archived_methods(metrics):
    """Historical service trials can be compared on terminal positions, not on unrelated roles."""
    games = {game: {k: v for k, v in counts.items() if k != "status"}
             for game, counts in metrics["games"].items()}
    require(identity(lifecycle.method_totals({k: [v] for k, v in games.items()})) == identity(metrics),
            "different method outcomes or exclusion group")
    report = cohort({k: dict(terminal=method_contrast(v)) for k, v in games.items()})["terminal"]
    totals = method_contrast(metrics["totals"])
    require(report["total"]["observations"] == totals["observations"] and
            report["total"]["delta"] == totals["delta"], "lost or extra method settlement")
    if report["largest_gain"]:
        reduced = method_contrast(metrics["without_largest_gain"])
        require(report["largest_gain"] == metrics["largest_gain"]
                and report["without_largest_gain"]["observations"] == reduced["observations"]
                and report["without_largest_gain"]["delta"] == reduced["delta"], "wrong largest contributor")
    return dict(report, all_positions=totals, scope="historical_revisions", baseline=metrics["baseline"],
                unit=totals["unit"], net_savings_ns=None)


def review_game(root, attempt, launch, health, summary):
    from scripts.v19_reflection_audit import reopen_consumers

    checks = root/"checks"/attempt["game"]
    public = Path(attempt["public"]).resolve(strict=True)
    require(public.is_relative_to(root/"captures"/attempt["game"]), "foreign capture")
    _, trace = read(checks, "receipts/timing.json")
    _, rows = read(checks, "receipts/steps.json")
    _, audit = read(checks, "reflection.json")
    require(audit["implementation"] == launch["commit"] and
            audit["source_sha256"] == launch["launch_build"]["source_sha256"]
            and audit["ordinary"] == attempt["receipts"]["actions"], "different independent collection")
    closed = checksums(attempt, audit, health)
    windows, clocks = physical_windows(rows, attempt["receipts"], trace)
    require(clocks == summary["clocks"], "different paid command timing")
    data = timing.checked(checks/"review-latency.json", attempt["review_latency"], health)
    markers = {e["event"]: dict(at=e["reviewed"], chain=e["chain"]) for e in data["rows"]}
    require(data == timing.measure(public, health["evidence"], health["chain"], markers,
                                   feedback=audit["feedback_effects"]), "unbound diagnosis or review latency")
    detail = actions(public, attempt, health, launch, trace, rows, data, windows)
    samples, requests = latency_windows(data, windows, audit, missing=closed["missing_windows"])
    events = health["evidence"]["events"]
    consumers = reopen_consumers(public, audit, events)
    detail["delivery"] = delivery_windows(windows, audit["review_delivery"], consumers, events)
    for window, paid in zip(windows, summary["windows"], strict=True):
        require(all(paid[k] == window[k] for k in ("first", "last", "tail", "measured_ns", "progress",
                                                    "changes", "failures")), "different lifecycle window")
        window["ordered"] = paid.get("ordered")  # Only the batch challenge reopens ordered phase programs.
    detail.update(clocks=clocks, closure=closed, measured_scope="selected_commands_only",
                  timing=attempt["review_latency"], reflection=attempt["reflection"]["report"],
                  predictions=prediction_contrasts(rows, attempt["receipts"]),
                  net_savings_ns=None, causal_gain=None)
    return detail, samples, requests


def public_windows(root, build, papers, output):
    """Read only sealed public attempts, with a fresh independent check of all original paid steps."""
    from scripts.v22_collection_io import read_health
    from scripts.v22_step_recheck import aggregate

    _, manifest = read(root, "manifest.json")
    _, status = read(root, "status.json")
    launch, summary, kind = manifest["launch"], status["summary"], status["stage"]
    records = lifecycle.review(root/"checks", root/"captures", papers, build=build, challenge=True)
    blind = check_blind(records["blind"])
    files, games, predictions = {}, {}, {}
    samples, responses, independent = [], [], []
    counts = Counter()
    saved = kind+"-lifecycle.json"
    files[saved] = write(output, saved, records)
    for game in manifest["games"]:
        _, attempt = read(root, f"checks/{game}/status.json")
        require(attempt["game"] == game and game not in games, "wrong or duplicate case")
        health = read_health(root, attempt, launch)
        detail, paid, first = review_game(root, attempt, launch, health, records["games"][game])
        del health
        samples.extend(paid)
        responses.extend(first)
        independent.extend(detail["step_recheck"]["steps"])
        games[game] = detail["timing"]
        predictions[game] = detail["predictions"]
        times, closed = detail["clocks"], detail["closure"]
        counts.update(selected=len(paid), measured_ns=times["measured_ns"], outside_ns=times["outside_ns"],
                      open_intervals=len(times["open_intervals"]), windows=closed["windows"], tails=closed["tails"],
                      missing_windows=len(closed["missing_windows"]), unreliably_sampled=int(not closed["sampling_reliable"]),
                      active_unread=closed["active_unread"], pending=closed["terminal_pending"],
                      violated=closed["residuals"].get("violated", 0),
                      inconclusive=closed["residuals"].get("inconclusive", 0))
        saved = kind+"-"+game+".json"
        files[saved] = write(output, saved, detail)
    _, actual = read(root, "checks/review-latency.json", summary["review_latency"])
    require(identity(actual) == identity(dict(version=1, games=games, **timing.combined(samples, responses))),
            "changed measured batch latency")
    _, batch = read(root, "checks/health.json", summary["step_health"])
    tasks = task_readings(batch["capabilities"]["groups"])
    require(len(games) == 25 and counts["selected"] == summary["selected"] == len(samples) == len(independent) and
            counts["measured_ns"] == records["counts"]["observed"]["elapsed_ns"] and
            all(counts[k] == summary["reflection"]["counts"][k]
                for k in ("windows", "tails", "active_unread", "missing_windows")),
            "different public populations or costs")
    return dict(artifacts=files, selected=summary["selected"], charged=summary["actual"], counts=counts,
                original_timing=summary["review_latency"], latency=actual["totals"], blind=blind, health=tasks,
                step_recheck=aggregate(independent),
                predictions=cohort(predictions), earlier_charges=summary["actual"]-summary["selected"],
                net_savings_ns=None, causal_gain=None)


def verification_launch(root, status, launch, policy):
    """Bind a case to both original launch records, including the measured worker allowance."""
    from scripts.v22_acceptance import capacity

    stamp, checks = read(root, "checks/manifest.json")
    workers, start = status["workers"], status["start"]
    require(type(workers) is int and workers > 0 and
            all(type(start[k]) is int and start[k] > 0 for k in ("available", "cores", "free_disk")) and
            len(start["load"]) == 3 and all(type(n) in (int, float) and isfinite(n) and n >= 0 for n in start["load"])
            and start["free_disk"] >= policy["minimum_disk_gib"] << 30 and
            workers == capacity(policy, start, workers, status["stage"]), "unbound native process allowance")
    require(identity(checks) == identity(dict(launch, workers=workers)), "replaced verification launch")
    return stamp


def case_launch(root, build, game=None):
    """The collection may still be running. Verify its immutable launch before opening any game."""
    from scripts.v22_evidence_effects import verified_build
    from scripts.v22_phase_contract import projection_for_launch

    require(re.fullmatch("[0-9a-f]{40}", build), "unidentified public build")
    stamp, status = read(root, "status.json")
    require(status["schema"] == 22 and status["stage"] in chain.PUBLIC and
            type(status["started_ns"]) is int and status["started_ns"] > 0 and
            ("complete" not in status or type(status["complete"]) is bool), "wrong public stage")
    seal = status["manifest"] if status.get("complete") is True else None
    source, manifest = read(root, "manifest.json", seal)
    settings = chain.settings(build)
    require(game is None or game in settings["games"], "foreign public case")
    pinned = json.loads(capabilities.git("show", build+":config/official-public25-sources.json"))
    chain.verify_manifest(manifest, build, status["stage"], settings, pinned)
    start, launch = read(root, "captures/collection-start.json")
    require(identity(manifest["launch"]) == identity(launch), "replaced launch")
    checked = verification_launch(root, status, launch, settings["config"]["resources"])
    verified_build(manifest, launch)
    projection_for_launch(launch)
    _, version, _ = capabilities.launch_accounting(manifest)
    require(version == launch["review_verification"] and launch["effect_review_version"] == 1 and
            launch["read_health_version"] == 1, "different review protocols")
    return launch, dict(manifest=source, launch=start, checks=checked, stage=status["stage"], build=build,
                        workers=status["workers"], status=stamp, complete=status.get("complete"))


def case_receipts(root, game, launch):
    """Reopen the published case and its original selected attempt, including discarded charges."""
    from scripts.v21_capture_identity import original_case, require_original
    from scripts.v22_receipts import receipt_evidence

    checks = root/"checks"/game
    seal, row = read(checks, "status.json")
    require(row["status"] == "audited" and row["game"] == game and
            all(k in row for k in ("receipts", "original", "review_latency", "reflection"))
            and not any(k.endswith("_error") for k in row), "missing or incomplete sealed game")
    directory = checks/"receipts"
    public = lifecycle.chain.selected_capture(root/"captures", directory, game, preview=False)
    original = original_case(root/"captures"/game, game, launch)
    require_original(original, game, launch["budget"], row)
    bound, summary = read(directory, "summary.json")
    attempts = original["attempts"]
    earlier = sum(a["charged_actions"] for a in attempts[:-1])
    require(summary["game"] == game and summary["partial"] is False and
            identity(summary) == identity(row["receipts"]) and summary["receipt_evidence"] == receipt_evidence(directory)
            and summary["actions"] == attempts[-1]["charged_actions"], "changed or partial receipts")
    trace = lifecycle.timeline(directory, preview=False, public=public)
    return row, trace, dict(status=seal, summary=bound, timing=trace["timing"],
                            selected=summary["actions"], earlier=earlier, charged=summary["actions"]+earlier)


def one_case(root, build, game, output):
    """A narrow independent check of a sealed case. Expensive raw program challenges stay in batch review."""
    from scripts.v22_collection_io import read_health

    root = root.resolve(strict=True)
    output = output.resolve()
    require(not output.is_relative_to(root) and not output.is_relative_to(capabilities.ROOT)
            and not output.exists(), "case output must be a new file outside evidence and code")
    launch, scope = case_launch(root, build, game)
    row, trace, claims = case_receipts(root, game, launch)
    health = read_health(root, row, launch)
    detail, _, _ = review_game(root, row, launch, health, trace)
    for path, seal in (("manifest.json", scope["manifest"]), ("captures/collection-start.json", scope["launch"]),
                       ("checks/manifest.json", scope["checks"]), ("status.json", scope["status"]),
                       (f"checks/{game}/status.json", claims["status"]),
                       (f"checks/{game}/receipts/summary.json", claims["summary"]),
                       (f"checks/{game}/receipts/timing.json", claims["timing"])):
        read(root, path, seal)
    detail.update(scope=scope, game=game, payments=claims, formal_acceptance=False, batch_review=False,
                  raw_program_challenge=None, ordered_recheck=None, method_reconstruction=None)
    return dict(game=game, output=str(output), sha256=write(output.parent, output.name, detail),
                actions=claims["selected"], windows=len(detail["windows"]), formal_acceptance=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--game", required=True)
    parser.add_argument("--output", type=Path, required=True)
    print(json.dumps(one_case(**vars(parser.parse_args())), sort_keys=True))


if __name__ == "__main__":
    main()
