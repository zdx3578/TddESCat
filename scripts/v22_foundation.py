"""Diagnose signed changes before attributing a success to a later abstraction.

Use the public prefix only. Ordered changes, promised endpoint values and the
counterfactual removal of a component are different populations.
"""
from collections import Counter, defaultdict, deque

from scripts.v22_health import rate, require


STAGES = ("local", "generated", "members", "registered", "final")

READINGS = {
    "phase_precision": ("phase_right", "phase_writes"),
    "phase_recall": ("phase_right", "phase_truth"),
    "phase_change_coverage": ("phase_truth", "phase_edits"),
    "phase_all_recall": ("phase_right", "phase_edits"),
    "participation_precision": ("touch_right", "touch_writes"),
    "participation_recall": ("touch_right", "touch_truth"),
    "participation_coverage": ("touch_truth", "participating"),
    "return_recall": ("return_right", "return_truth"),
    "return_coverage": ("return_truth", "restored"),
    "object_change": ("bound_change_right", "bound_change"),
    "object_hold": ("bound_hold_right", "bound_hold"),
    "contact_coverage": ("contact_answers", "contact_queries"),
    "contact_accuracy": ("contact_correct", "contact_tested"),
    "contact_holds": ("contact_hold_correct", "contact_hold"),
    "object_joint": ("bound_intact", "bound_sets"),
    "object_mixed": ("bound_mixed_right", "bound_mixed"),
    "object_composed": ("bound_composed", "bound_sets"),
    "object_and_process": ("bound_order_right", "bound_order_known"),
    "object_process_coverage": ("bound_order_known", "bound_steps"),
    "local_repaired": ("local_fixed", "local_defects"),
    "composition_damage": ("new_final_defects", "final_defects"),
    "composition_clean": ("clean_compositions", "tested_compositions"),
    "process_and_screen": ("trace_frame_hits", "trace_frame_trials"),
    "exact_after_fault": ("corrected_frame", "upstream_failure"),
}


def defect(x, y, before, wanted, written):
    old = int(before[y, x])
    return dict(x=x, y=y, before=old, actual=wanted, forecast=written,
                kind="omitted" if written == old else "spurious" if wanted == old else "wrong_value")


def residuals(before, outputs, truth, counts, signals):
    """A repair cuts the error path. A subsequent error starts a new path at that coordinate."""
    origins, affected, entries = {}, set(), {}
    for stage in STAGES:
        if stage == "final":
            upstream = bool(affected)
        writes = outputs[stage]
        missed, extra = truth-writes, writes-truth
        target = {(x, y): new for x, y, _, new in missed}
        got = {(x, y): new for x, y, _, new in extra}
        errors = target.keys() | got.keys()
        introduced, corrected = errors-origins.keys(), origins.keys()-errors
        for key in corrected:
            del origins[key]
        for key in introduced:
            origins[key] = stage
        affected.update(errors)
        entries[stage] = dict(open=len(errors), introduced=len(introduced), repaired=len(corrected))
        first = min(errors, default=None)
        if first is not None:
            x, y = first
            old = int(before[y, x])
            entries[stage]["first"] = defect(x, y, before, target.get(first, old), got.get(first, old))
        if truth or writes:
            signals["endpoint_"+stage] = not errors
        if stage == "local":
            local = errors
        else:
            counts["defects_opened_"+stage] = len(introduced)
            counts["defects_fixed_"+stage] = len(corrected)
    unresolved = Counter(origins.values())
    inherited = unresolved["local"]
    new = len(origins)-inherited
    counts.update(local_defects=len(local), local_fixed=len(local)-inherited, final_defects=len(origins),
                  new_final_defects=new, upstream_failure=int(upstream),
                  corrected_frame=int(upstream and not origins))
    if truth or affected:
        counts.update(tested_compositions=1, clean_compositions=int(not affected))
    if local:
        signals["local_repair"] = not inherited
    if origins:
        signals["no_new_final_defects"] = not new
    for stage in STAGES:
        counts["surviving_"+stage] = unresolved[stage]
    sources = {stage: min(point for point, origin in origins.items() if origin == stage)
               for stage in STAGES if unresolved[stage]}
    return dict(stages=entries, surviving=dict(unresolved),
                first_by_origin={stage: list(point) for stage, point in sources.items()})


def order_profile(windows, phases, truth, counts, signals):
    """Keep the instant of each change, participation and returns to the start distinct."""
    counts["participating"] = counts["actual"] + counts["restored"]
    if not windows:
        return dict(status="unknown", reason="no_ordered_forecast")
    def timed(transitions):
        rows = set()
        for index, window in enumerate(transitions, 1):
            seen = set()
            for x, y, old, new in window:
                require((x, y) not in seen and old != new, "ambiguous ordered transition")
                seen.add((x, y))
                rows.add((index, x, y, old, new))
        return rows
    predicted, observed = timed(windows), timed(phases)
    pred_sites, sites = ({change[1:3] for change in values} for values in (predicted, observed))
    returned = sites-{change[:2] for change in truth}
    errors = predicted ^ observed
    unmatched = {change[1:3] for change in errors}
    counts.update(phase_writes=len(predicted), phase_truth=len(observed), phase_right=len(predicted & observed),
                  touch_writes=len(pred_sites), touch_truth=len(sites), touch_right=len(pred_sites & sites),
                  return_truth=len(returned), return_right=len(returned-unmatched))
    if returned:
        signals["restored_pattern"] = not (returned & unmatched) and len(windows) == len(phases)
        if len(windows) != len(phases):
            counts["return_right"] = 0
    if sites or pred_sites:
        signals["participation"] = sites == pred_sites
    exact = not errors and len(windows) == len(phases)
    if sites or pred_sites or not exact:
        counts.update(trace_frame_trials=1, trace_frame_hits=int(exact and not counts["final_defects"]))
        signals["process_and_screen"] = bool(counts["trace_frame_hits"])
    failed = min(errors, default=None)
    when = None if len(windows) == len(phases) else min(len(windows), len(phases))+1
    if failed and (when is None or failed[0] < when):
        when = failed[0]
    return dict(status="passed" if exact else "failed", first_phase=when,
                first_site=list(failed[1:3]) if failed else None,
                observed_only=len(observed-predicted), forecast_only=len(predicted-observed))


def bound_groups(claims, outputs, after, order, counts, signals):
    """Deduplicate identical obligations within one action, leaving all supplier references attached."""
    groups = defaultdict(list)
    for claim in claims:
        if claim["kind"] == "operational":
            groups[tuple(sorted(map(tuple, claim["targets"])))].append(claim["supplier"])
    if not groups:
        return dict(status="no_signed_group")
    final = {item[:2]: item[3] for item in outputs["final"]}
    obligations = set()
    first = None
    for targets, suppliers in groups.items():
        obligations.update(targets)
        mixed = len({old == new for _, _, old, new in targets}) == 2
        fulfilled = composed = True
        for x, y, old, new in targets:
            forecast, actual = final.get((x, y), old), int(after[y, x])
            fulfilled &= actual == new
            composed &= forecast == new
            if (actual != new or forecast != new) and first is None:
                first = dict(suppliers=suppliers, x=x, y=y, before=old, promise=new, actual=actual, forecast=forecast)
        counts.update(bound_sets=1, bound_intact=int(fulfilled), bound_composed=int(composed),
                      bound_mixed=int(mixed), bound_mixed_right=int(mixed and fulfilled))
    for x, y, old, new in obligations:
        name = "bound_hold" if old == new else "bound_change"
        counts[name] += 1
        counts[name+"_right"] += int(after[y, x] == new)
    ok = first is None
    counts["bound_steps"] = 1
    for name in ("hold", "change", "mixed"):
        prefix = "bound_"+name
        if counts[prefix]:
            signals["object_"+name] = counts[prefix] == counts[prefix+"_right"]
    signals["object_composed"] = counts["bound_composed"] == counts["bound_sets"]
    if order["status"] != "unknown":
        matched = ok and order["status"] == "passed"
        counts.update(bound_order_known=1, bound_order_right=int(matched))
        signals["object_and_process"] = matched
    return dict(status="passed" if ok else "failed", sets=len(groups), obligations=len(obligations), first=first)


def contact_effects(report, command, before, after, counts, signals):
    """Score the binary competitor only on the actual command.
    A rejected alternative needs its own intervention unless the same command
    was independently issued. A binary change is not a correct full target.
    """
    joint = report.get("joint") or {}
    if joint.get("version") != 2:
        return None
    rows = joint["contacts"]
    require(len(rows) == report["counts"]["contact_uses"], "unaccounted contact trial")
    seen, tested, waiting, first = set(), {}, Counter(), None
    for row in rows:
        slot, answer = row["slot"], row["status"]
        require(1 <= slot <= len(joint["order"]) and slot not in seen
                and answer in ("unknown", "split", "split_unknown", "change", "hold"), "unbound contact claim")
        seen.add(slot)
        k = joint["order"][slot-1]
        offer = report["offers"][k-1] if k > 0 else joint["rejected"][-k-1]
        p = offer["program"]
        program = report["programs"][p-1] if p > 0 else joint["programs"][-p-1]
        a, u, v = offer["command"]
        require(a == 6 and row["color"] == int(before[v, u]) and (answer != "hold" or k < 0),
                "contact binding changed")
        counts["contact_queries"] += 1
        if answer in ("unknown", "split", "split_unknown"):
            waiting[answer] += 1
            continue
        counts["contact_answers"] += 1
        if tuple(offer["command"]) != tuple(command):
            waiting["other_command/"+answer] += 1
            continue
        key = program["version"], tuple(offer["origin"])
        if key in tested:
            require(tested[key] == answer, "conflicting duplicate contact")
            continue
        tested[key] = answer
        x, y = key[1]
        changed = any(int(after[y+dy, x+dx]) != old for dx, dy, old in program["pattern"])
        ok = changed == (answer == "change")
        counts.update(contact_tested=1, contact_correct=int(ok), contact_hold=int(answer == "hold"),
                      contact_hold_correct=int(answer == "hold" and ok))
        if not ok and first is None:
            first = dict(slot=slot, program=key[0], origin=list(key[1]), color=row["color"],
                         answer=answer, witness=row["witness"], actual="change" if changed else "hold")
    if tested:
        signals["contact_correct"] = first is None
    return dict(queries=len(rows), compared=len(tested), pending=dict(waiting), first=first)


def observe_foundation(ticket, before, after, phases, truth, outputs, claims, counts, signals):
    endpoint = residuals(before, outputs, truth, counts, signals)
    order = order_profile(ticket["generation"]["ordered"]["windows"], phases, truth, counts, signals)
    bound = bound_groups(claims, outputs, after, order, counts, signals)
    return dict(endpoint=endpoint, order=order, objects=bound)


class FoundationWindows:
    """Non-overlapping opportunity windows, settled separately per action and per reset segment."""
    def __init__(self, width):
        self.width = width
        self.partial = {}
        self.closed = defaultdict(lambda: deque(maxlen=3))
        self.first = {}
        self.last = 0

    def clear(self):
        self.partial.clear()
        self.closed.clear()
        self.first.clear()

    def update(self, step, action, counts):
        require(step > self.last, "duplicate foundation event")
        self.last = step
        completed = {}
        for name, (num, den) in READINGS.items():
            hits, trials = counts.get(num, 0), counts.get(den, 0)
            require(0 <= hits <= trials, "invalid basic population "+name)
            if not trials:
                continue
            bad = hits if name == "composition_damage" else trials-hits
            key = f"ACTION{action}/{name}"
            if bad:
                self.first.setdefault(key, step)
            row = self.partial.setdefault(key, dict(first=step, events=0, hits=0, trials=0))
            row.update(last=step, events=row["events"]+1, hits=row["hits"]+hits, trials=row["trials"]+trials)
            if row["events"] != self.width:
                continue
            seq = self.closed[key]
            seq.append(self.partial.pop(key))
            if len(seq) < 2:
                continue
            def worse(new, old):
                delta = new["hits"]*old["trials"]-old["hits"]*new["trials"]
                return delta > 0 if name == "composition_damage" else delta < 0
            if worse(seq[-1], seq[-2]):
                repeated = len(seq) == 3 and worse(seq[1], seq[0])
                completed[key] = dict(trend="worsening_twice" if repeated else "worse",
                                      first_failure=self.first[key], windows=list(seq))
        return completed

    def snapshot(self):
        return dict(first_failure=dict(self.first),
                    tails={k: dict(first=v["first"], last=v["last"], events=v["events"],
                                   **rate(v["hits"], v["trials"])) for k, v in self.partial.items()})
