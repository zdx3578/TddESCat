"""Independent V22 settlement of typed policy guards, deterministic paths and integer ports."""
from collections import Counter, defaultdict
from hashlib import sha256
import json

from scripts.v14_effect_alternatives import confirmation_groups, record_confirmation_group
from scripts.v14_public_prefix import read_public_file
from scripts.v22_health import History, identity, rate, require
from scripts.v22_numeric_expressions import Expressions, provenance
from scripts.v22_numeric_guards import Guards
from scripts.v22_numeric_plans import Plans
from scripts.v22_operational import action


from scripts.v22_effect_metrics import NUMERIC as TASK_RATES


def rates(task, counts):
    require(all(type(v) is int and v >= 0 for v in counts.values()), "invalid numeric count")
    result = {}
    for name, (numerator, denominator) in TASK_RATES[task].items():
        hits, trials = counts.get(numerator, 0), counts.get(denominator, 0)
        require(hits <= trials, "invalid numeric population "+name)
        result[name] = rate(hits, trials)
    return result


def _guards(row, counts, qualified, used, sequence):
    kind, status = row["kind"], row["status"]
    if kind == "omitted":
        counts["missing"] += 1
        return None, status
    if kind == "guard":
        key = row["partition"]
        require(key not in qualified, "repeated guard partition")
        if "submission" in row:
            proof = row["submission"]
            snapshot, recorded = row["snapshot"], row["event"]
            require(status != "verified" and proof["snapshot"] == snapshot and proof["recorded_at"] == recorded
                    and snapshot in sequence and sequence[snapshot] < sequence[recorded]
                    and len(set(proof["checkpoints"])) == len(proof["checkpoints"])
                    == 2 * (sequence[recorded]-sequence[snapshot])
                    and all(isinstance(k, str) and len(k) == 64 for k in [proof["input"], *proof["checkpoints"]]),
                    "unbound delayed guard refusal")
            counts["delayed_refusals"] += 1
        else:
            require(row["snapshot"] == row["event"], "relocated policy refusal")
        qualified[key] = row["version"] if status == "verified" else None
        require((status != "verified" or row["eligible"] and row["operands"] > 0 and row["held"] >= 2
                 and row["fit"] >= 2 and row["holdout"] == ["matched"] * row["held"]) and
                (not row["history"] or row["conflict"] == "insufficient"), "invalid guard permission")
        counts.update(opportunities=1, eligible=int(row["eligible"]), history=int(row["history"]),
                      held_examples=row["held"], verified=int(status == "verified"))
        if status != "verified":
            counts["refused_"+status] += 1
        if status in ("held_out_failed", "counterexample"):
            return False, status
        return None, None if status == "verified" else status
    require(kind == "branch" and qualified.get(row["partition"]) == row["version"], "unverified branch")
    counts["branch_reads"] += 1
    if status == "unissued":
        return None, "unissued"
    used.add(row["partition"])
    counts["used_branches"] += 1
    counts["changed_commands"] += int(row["changed"])
    if status == "unresolved":
        return None, "missing_policy_result"
    require(status in ("established", "refuted"), "ambiguous policy result")
    # A false test permitting the other arm is not a control for the unchosen arm.
    counts.update(permitted_compared=1, permitted_failed=int(status == "refuted"))
    return status == "established", None


def _plans(row, step, counts, paths):
    lane, root, index = row["lane"], row["root"], row["index"]
    require(lane in ("common", "projected") and type(index) is int and 1 <= index <= row["length"],
            "invalid deterministic cursor")
    key = lane, root
    conditional = "condition" in row
    if conditional:
        require(lane == "common" and row["condition"]["guarantee"]["status"]
                in ("conflict", "pending", "conditional"), "invalid conditional plan")
        lane = "conditional_common"
    if index == 1:
        require(key not in paths and "first_failure" not in row and identity(row["path"]) == row["version"] and
                len(row["path"]) == row["length"] and row["first"] == step["step"], "replayed plan origin")
        paths[key] = (row, row["path"])
        counts[lane+"_fragments"] += 1
        counts[lane+"_dispatched"] += int(row["issued"])
        prefix = legal = 0
    else:
        previous, path = paths[key]
        after_error = previous.get("continue_failed", False)
        first = previous.get("first_failure",previous["index"] if after_error else None)
        require(previous["index"] + 1 == index and previous["step"] + 1 == step["step"] and
                row.get("first_failure") == first and ("first_failure" in row) == (first is not None) and
                (after_error or previous["status"] == "continued"
                 or previous.get("reason") == "uncommitted_intermediate_frames")
                and all(previous[k] == row[k] for k in ("problem", "version", "length", "first", "deadline", "segment")),
                "detached deterministic cursor")
        prefix, legal = previous["prefix"], previous["legal_prefix"]
    path = paths[key][1]
    require(row.get("condition") == path[0].get("condition"), "changed common guarantee")
    slot = path[index-1]
    status, issued = row["status"], row["issued"]
    if "continue_failed" in row:
        require(row["continue_failed"] is True and row["lane"] == "common" and issued and status == "failed"
                and index < row["length"] and row["evidence"], "unpaid suffix after a failed comparison")
    after_failure = "first_failure" in row
    require(row["proof"] == slot["proof"] and row["expected"] == slot["command"] and
            status in ("continued", "completed", "failed", "pending", "aborted", "unissued") and
            (not issued or row["expected"] == step["action"] and step["segment"] == row["segment"]
             and step["step"] <= row["deadline"]) and
            (status != "completed" or index == row["length"] and not row["unresolved"]) and
            (status != "continued" or index < row["length"]) and
            (status == "failed") == (row["error"] is not None) and
            row["legal_prefix"] == legal + int(issued) and row["prefix"] == prefix + int(
                issued and status in ("completed", "continued") and not row["unresolved"] and not after_failure),
            "inconsistent deterministic settlement")
    paths[key] = row, path
    counts[lane+"_cursors"] += 1
    counts[lane+"_issued"] += int(issued)
    if after_failure:
        counts[lane+"_after_failure"] += 1
    if status in ("continued", "completed", "failed"):
        require(issued, "unsigned deterministic outcome")
        counts[lane+"_compared"] += 1
        counts[lane+"_valid"] += int(status != "failed")
        if status != "continued" and not after_failure:
            counts[lane+"_due"] += 1
            counts[lane+"_completed"] += int(status == "completed")
        if conditional:
            # A checked trial can refute its chosen binding. Even if it
            # succeeds it cannot pay for a deterministic commitment.
            counts[lane+"_failed"] += int(status == "failed")
            return None, "conditional_"+row["condition"]["guarantee"]["reason"]
        return status != "failed", None
    counts[lane+"_"+status] += 1
    return None, row["reason"]


def _expressions(row, step, counts, groups, seen, failures):
    if row["kind"] == "arithmetic":
        work = row["work"]
        require(row["version"] == step["decision"] and work["requests"] == work["evaluations"]+work["hits"]
                and 0 <= row["bound"] <= row["selected"] <= work["requests"], "invalid arithmetic population")
        counts.update(work)
        counts.update(bound=row["bound"], selected_calculations=row["selected"])
        return None, "no_bound_declaration" if row["selected"] and not row["bound"] else None
    require(row["kind"] == "expression" and row["syntax"] == identity(row["expression"]) and
            row["scope"] == identity([row["version"], row["port"], row["channel"]]) and
            row["declarations"] == sum(row["votes"].values()) > 0 and row["training"] == sorted(set(row["training"]))
            and row["event"] not in row["training"], "invalid expression scope")
    key = step["segment"], row["problem"], row["version"], row["semantic"], row["syntax"]
    comparable = row["status"] == "compared"
    separate = row["source"] == "separate" and row["fully_sourced"]
    confirmation = key, step["group"]
    repeated = comparable and separate and confirmation in seen
    require(all(r in groups for r in row["training"]) and
            row["source"] == provenance(groups, row["event"], row["training"]) and
            row["repeated_group"] is repeated and row["independent"] is (separate and not repeated),
            "foreign or repeated expression source")
    independent = comparable and row["independent"]
    require(row["first"] is (independent and key not in seen), "repeated or omitted first independent reading")
    counts.update(declarations=row["declarations"], expressions=1, selected_readers=row["selected"],
                  control_readers=row["controlled"], withdrawals=int("withdrawal" in row))
    if "dependent_unknown" in row["votes"]:
        unresolved = row["votes"]["dependent_unknown"]
        require(type(unresolved) is int and 0 < unresolved <= row["declarations"]
                and type(row["expected"]) is type(row["actual"]) is int
                and (not comparable or unresolved < row["declarations"]), "invalid dependent quantity")
        counts["dependent_unknown"] += unresolved
    for polarity in ("refuted", "supported", "unknown"):
        if "exclusion_" + polarity not in row["votes"]:
            continue
        exclusions = row["votes"]["exclusion_" + polarity]
        require(type(exclusions) is int and 0 < exclusions <= row["declarations"]
                and type(row["expected"]) is type(row["actual"]) is int
                and (polarity == "unknown" or (row["expected"] == row["actual"]) is (polarity == "refuted")),
                "invalid signed exclusion")
        counts[polarity + "_exclusions"] += exclusions
    if not comparable:
        require(row["status"] in ("outside", "no_answer", "boundary"), "invalid integer outcome")
        counts[row["status"]] += 1
        return None, row["status"]
    hit = row["expected"] == row["actual"]
    require(type(row["expected"]) is type(row["actual"]) is int and
            row["votes"].get("confirmed" if hit else "refuted", 0) > 0 and
            (row["difference"] is None) == hit, "ambiguous integer comparison")
    counts.update(compared=1, exact=int(hit))
    if not hit:
        failures[step["event"], row["problem"], row["version"]] = row.get("withdrawal")
    if not independent:
        reason = "repeated_group" if repeated else row["source"] if row["fully_sourced"] else "incomplete_training"
        counts[reason] += 1
        return None, reason
    seen.add(key)
    seen.add(confirmation)
    counts.update(first_compared=int(row["first"]), first_exact=int(row["first"] and hit))
    change = row.get("revision")
    if change and change["state"] in ("reused", "reopened"):
        parent = failures.get((change["failure"], row["problem"], change["parent"]))
        approval = change["admission"]
        require(parent and parent["replacement"] == row["version"] and parent["after"] == row["semantic"] and
                change["failure"] in row["training"] and change["child_hit"] == hit and
                approval["event"] in groups and groups[approval["event"]] == approval["group"] and
                approval["group"] != step["group"] and approval["syntax"] == row["syntax"],
                "unlinked expression reuse")
        counts.update(reused_compared=1, reused_exact=int(hit), child_only=int(hit and not change["parent_hit"]),
                      parent_only=int(not hit and change["parent_hit"]))
    return hit, None


def summarize(task, rows, steps, resets, width):
    counts = Counter()
    reasons = Counter()
    first = None
    pending = {}
    seen, used, independent = set(), set(), set()
    paths, guards, failures, histories = {}, {}, {}, {}
    groups = {r["event"]: None for r in resets}
    delayed = task == "47" and any("submission" in r for r in rows)
    sequence = {r["event"]: r["sequence"] for r in steps} if delayed else {}
    signals = defaultdict(list)
    previous = 0
    for row in rows:
        i = row["step"]
        require(type(i) is int and previous <= i <= len(steps) and i > 0 and steps[i-1]["event"] == row["event"],
                "foreign or unordered numeric event")
        step = steps[i-1]
        for earlier in steps[previous:i]:
            groups[earlier["event"]] = earlier["group"]
        previous = i
        key = (i, row["kind"], row["problem"], row["version"], row.get("syntax"), row.get("root"),
               row.get("origin"), row.get("slot"), row.get("when"))
        require(key not in seen, "duplicate numeric evidence")
        seen.add(key)
        if task == "47":
            hit, reason = _guards(row, counts, guards, used, sequence)
        elif task == "48":
            hit, reason = _plans(row, step, counts, paths)
        else:
            hit, reason = _expressions(row, step, counts, groups, independent, failures)
        if reason:
            reasons[reason] += 1
            if reason in ("unobserved_successor", "uncommitted_intermediate_frames", "missing_policy_result",
                          "no_answer", "synthesis_pending", "pending", "timeout", "unknown", "missing_sources",
                          "insufficient_groups", "incomplete_training") or row.get("status") == "pending":
                pending.setdefault(reason, dict(step=i, event=row["event"], age=len(steps)-i,
                                                problem=row["problem"]))
        if hit is not None:
            scope = identity([step["segment"], step["action"][0], row["kind"], row["problem"],
                              row["version"], row.get("syntax")])
            signals[scope, i].append(hit)
            if not hit and first is None:
                first = dict(step=i, event=row["event"], kind=row["kind"], problem=row["problem"],
                             version=row["version"], index=row.get("index"),
                             evidence=row.get("error") or row.get("difference") or row["status"])
    if task == "47":
        counts.update(used_guards=len(used), distinct_conditions=len({r["problem"] for r in rows if r["kind"]=="guard"}))
    if task == "48":
        for last, _ in paths.values():
            if last["status"] == "continued" or last.get("continue_failed"):
                reasons["truncated"] += 1
                lane = "conditional_common" if "condition" in last else last["lane"]
                counts[lane+"_truncated"] += 1
                pending.setdefault("truncated", dict(step=last["step"], event=last["event"],
                                                     age=len(steps)-last["step"], problem=last["problem"]))
    for (scope, i), results in signals.items():
        histories.setdefault(scope, History(width)).update(i, all(results))
    for fields in TASK_RATES[task].values():
        for key in fields:
            counts.setdefault(key, 0)
    scores = rates(task, counts)
    status = ("compared" if signals else "unverified" if rows else "no_observed_opportunity")
    return dict(counts=dict(counts), rates=scores, first_error=first, reasons=dict(reasons), status=status,
                first_pending=pending,
                histories={k: v.read() for k, v in histories.items()}, last_checked=len(steps),
                evidence=identity(rows), control_gain=None, runtime_repair=None)


def verify_steps(steps, resets, summary):
    require(len(steps) == summary["actions"] and len(resets) == summary["resets"], "missing numeric receipts")
    commands = set()
    events = set()
    digest = sha256()
    segment = last = 0
    before = None
    by_step = defaultdict(list)
    for reset in resets:
        by_step[reset["step"]].append(reset)
    for i in range(len(steps)+1):
        for reset in by_step.pop(i, ()):
            require(reset["event"] not in events and reset["sequence"] > last, "repeated numeric reset")
            before, last = reset["event"], reset["sequence"]
            events.add(before)
            segment += 1
        if i == len(steps):
            break
        row = steps[i]
        require(row["step"] == i+1 and row["event"] not in events and row["command"] not in commands
                and row["before"] == before and row["segment"] == segment and row["sequence"] == last+1
                and type(row["action"][0]) is int and row["action"][0] in range(1, 8), "unbound numeric step")
        commands.add(row["command"])
        events.add(row["event"])
        digest.update(bytes.fromhex(row["decision"]))
        before, last = row["event"], row["sequence"]
        segment += int(row["boundary"] != "continuous")
    require(not by_step and digest.hexdigest() == summary["commitments"], "different numeric dispatch chain")


class Effects:
    def __init__(self, public, width):
        self.public, self.width = public, width
        self.groups = confirmation_groups(json.loads(read_public_file(public, "learning/session.json")[0]))
        self.guards = Guards(public)
        self.plans = Plans(public)
        self.expressions = Expressions(public)
        self.steps, self.resets = [], []
        self.rows = {task: [] for task in TASK_RATES}
        self.sequence, self.events = {}, {}
        self.previous = None
        self.game = None

    def check(self, event, decision, check, prior, data, ledger):
        ref = event["event_id"]
        self.game = self.game or data["game_id"]
        require(ref not in self.sequence and event["completion"] == "confirmed" and self.game == data["game_id"],
                "foreign or repeated numeric event")
        self.events[ref] = dict(action=event["action"])
        if not event["action"]["id"]:
            self.resets.append(dict(event=ref, sequence=event["sequence"], step=len(self.steps)))
            self.previous = None
            self.expressions.boundary()
        else:
            actual = ledger.rows[-1]
            require(actual["event"] == ref and actual["step"] == len(self.steps)+1 and
                    actual["decision"] == event["dispatch"]["decision_sha256"] and
                    actual["before"] == event["before_ref"] == decision["before_ref"] and
                    actual["command"] == event["command_ref"] == decision["command_id"] and
                    tuple(actual["action"]) == action(event["action"]) and
                    decision["action"] == event["action"] == check["action"] and check["event_ref"] == ref,
                    "unbound numeric settlement")
            record_confirmation_group(self.groups, event, decision, check, lambda r: (self.events[r],))
            step = {k: actual[k] for k in ("event", "step", "segment", "before", "command", "decision", "boundary")}
            step.update(sequence=event["sequence"], receipt=event["response_blob"], action=list(actual["action"]),
                        group=self.groups.get(ref), level=prior["levels_completed"])
            self.steps.append(step)
            self.guards.inspect(decision, check, event, prior, data)
            for row in self.plans.inspect(step, event, decision, check, prior, data, self.sequence):
                self.rows["48"].append(dict(row, step=step["step"], event=ref))
            for row in self.expressions.inspect(event, decision, check, step, prior, data, self.sequence.keys(),
                                                self.groups, self.previous):
                self.rows["49"].append(dict(row, step=step["step"], event=ref))
            self.previous = step["action"][0]
            if step["boundary"] != "continuous":
                self.expressions.boundary()
                self.previous = None
        self.sequence[ref] = event["sequence"]

    def finish(self, summary):
        require(summary["game"] == self.game and type(self.width) is int and self.width > 0, "wrong numeric scope")
        verify_steps(self.steps, self.resets, summary)
        outcomes = self.guards.finish(self.sequence, self.steps, summary.get("partial", False))
        self.rows["47"] = [dict(row, step=s["step"], event=s["event"]) for s in self.steps
                           for row in outcomes.get(s["event"], ())]
        for rows in self.rows.values():
            rows.sort(key=lambda r: (r["step"], r["kind"] == "branch", r["kind"],
                                      r["problem"], r["version"], r.get("syntax", "")))
        tasks = {task: dict(events=rows, **summarize(task, rows, self.steps, self.resets, self.width))
                 for task, rows in self.rows.items()}
        return dict(version=1, game=self.game, width=self.width, actions=summary["actions"],
                    last_prefix=summary["last_prefix"], steps=self.steps, resets=self.resets, tasks=tasks,
                    chain=identity([self.game, self.steps, self.resets, summary["last_prefix"]]))


def batch(rows):
    games = set()
    totals = {task: Counter() for task in TASK_RATES}
    for row in rows:
        game, summary, health = row["game"], row["receipts"], row["health"]
        report = health["numeric_effects"]
        require(game not in games and game == summary["game"] == report["game"] and
                report["version"] == 1 and report["tasks"].keys() == TASK_RATES.keys() and
                report["actions"] == summary["actions"] and report["last_prefix"] == summary["last_prefix"] and
                type(report["width"]) is int and report["width"] > 0, "invalid numeric scope")
        games.add(game)
        steps, resets = report["steps"], report["resets"]
        require(report["chain"] == identity([game, steps, resets, summary["last_prefix"]]), "changed numeric chain")
        verify_steps(steps, resets, summary)
        if "relations" in health:
            for source, step in zip(health["relations"]["origins"]["steps"], steps, strict=True):
                require(all(source[k] == step[k] for k in
                            ("event", "step", "segment", "command", "before", "decision", "receipt")),
                        "foreign numeric payment")
        for task, total in totals.items():
            table = report["tasks"][task]
            result = summarize(task, table["events"], steps, resets, report["width"])
            require(identity(result) == identity({k: v for k, v in table.items() if k != "events"}),
                    "changed numeric population "+task)
            total.update(result["counts"])
    return dict(version=1, tasks={task: dict(counts=dict(c), rates=rates(task, c)) for task, c in totals.items()})
