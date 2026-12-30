"""Observe already verified transport receipts. This module never sends actions."""
from collections import Counter, deque
from hashlib import sha256
import json
import sys

from scripts.v22_foundation import FoundationWindows
from scripts.v22_foundation_review import verify_foundation
from scripts.v22_health import Monitor, identity, rate, require
from scripts.v22_health_catalog import capture_native, catalog, coverage, live_rates
from scripts.v22_operational import action
from scripts.v22_role_health import RoleHealth
from scripts.v22_step_readings import menu_reading, read_step, revisit_programs

VERSION = 4


def root_for(public):
    # One supervisor owns each attempt. Keep diagnostic outputs outside learner inputs.
    return public.parent/"grade"/"step-health"


def check_scorecard_open(public, event, game):
    """The recorder's opening request occupies slot one without creating a game event."""
    from scripts.check_v13_process import check_receipt_command
    from scripts.v14_public_prefix import public_blob, read_public_file

    require(event["command_ref"] == "c000000002" and event["before_ref"] is None
            and event["action"] == {"id": 0}, "missing first reset")
    opening = json.loads(read_public_file(public, "commands/c000000001.json")[0])
    require(opening["command_id"] == "c000000001" and type(opening["sequence"]) is int
            and opening["sequence"] == 1 and opening["before_ref"] is None
            and opening["kind"] == "open_scorecard" and opening["path"] == "/api/scorecard/open"
            and opening["completion"] == "confirmed" and 200 <= opening["http_status"] < 300
            and opening.get("event_id") is None and not opening.get("dispatch")
            and sha256(opening["request_body"].encode()).hexdigest() == opening["request_sha256"],
            "unverified scorecard opening")
    body = json.loads(opening["request_body"])
    require(body == {} or isinstance(body, dict) and set(body) == {"competition_mode"}
            and body["competition_mode"] is True, "invalid scorecard request")
    card = json.loads(public_blob(public, opening["response_blob"]))["card_id"]
    reset = json.loads(read_public_file(public, "commands/c000000002.json")[0])
    check_receipt_command(reset, event, game, allow_sent=True)
    require(isinstance(card, str) and card and json.loads(reset["request_body"]) == dict(game_id=game, card_id=card),
            "reset from another scorecard")


def self_alerts(decision, detail, counts, status):
    """Show what the solver had already predicted. Group eligibility and
    the active lineage are verified separately after the paid checkpoint."""
    use = decision.get("self_application")
    if not use:
        return None
    require(type(use["version"]) is int and use["version"] in (1, 2)
            and ("baseline" not in use and "candidates" not in use if use["version"] == 1 else
                 use.get("control") is False and isinstance(use.get("baseline"), list)
                 and isinstance(use.get("candidates"), list))
            and use["before"] == decision["before_ref"] and
            use["command"] == decision["command_id"] and use["action"] == decision["action"]["id"],
            "detached diagnostic forecast")
    rules = {x["task"]: x["warn"] for x in use["rules"]}
    require(len(rules) == len(use["rules"]) and all(v is None or type(v) is bool for v in rules.values()),
            "diagnostic truth values")
    results = {}
    if status == "continuous" and use["status"] == "read":
        if counts["final_predicted"]:
            results["wrong_write"] = counts["final_predicted"] > counts["final_hits"]
        if counts["final_actual"]:
            results["missed_change"] = counts["final_actual"] > counts["final_hits"]
        order = detail["foundation"]["order"]["status"]
        if order in ("passed", "failed"):
            results["ordered_path"] = order == "failed"
        work = use["work"]
        if work and work["tested"]:
            results["empty_expansion"] = not (work["offered"] or work["probes"])
    return dict(status=use["status"], record=use["record"], generator=use["generator"],
                alarms=sorted(k for k, v in rules.items() if v is True),
                missed=sorted(k for k, failed in results.items() if failed and not rules.get(k)),
                false=sorted(k for k, failed in results.items() if not failed and rules.get(k)),
                pending_lineage=True)


def feedback(row):
    """Diagnostic work only. Preserve the originating step and scope on every recheck."""
    output = []
    for name, signal in row["signals"].items():
        if signal["event"] == "ok" and signal["trend"] not in ("worse", "worsening_twice"):
            continue
        origin = signal["followup_of"] or signal["first_failure"] or row["step"]
        output.append(dict(metric=name, origin=origin, observed=row["step"], state=signal["event"],
                           trend=signal["trend"], attempts_failed=signal["streak"]))
    watch = row["details"].get("capacity_watch", {})
    if watch.get("state") in ("growing_without_scored_use", "growing_with_lower_rate"):
        output.append(dict(metric="capacity", origin=watch["earlier"]["first"], observed=row["step"],
                           state="check_growth", trend=watch["state"], attempts_failed=None))
    for name, finding in row["details"].get("growth_review", {}).items():
        if finding["status"] in ("lower", "lower_twice", "lost_observations"):
            output.append(dict(metric="growth_"+name, origin=finding["windows"][-1]["first"],
                               observed=row["step"], state="check_growth", trend=finding["status"],
                               attempts_failed=None))
    for metric, finding in row["details"].get("foundation_alerts", {}).items():
        output.append(dict(metric=metric, origin=finding["first_failure"], observed=row["step"],
                           state="check_foundation", trend=finding["trend"], attempts_failed=None))
    return output


def growth_observations(detail, counts):
    # Sizes are measured at dispatch. Only the right-hand values use the subsequent reply.
    scope = detail["capacity"]
    bank = scope["before_action"] or {}
    quotient = bank.get("quotient") or {}
    axes = scope["dimensions"]["axes"]
    return dict(
        evidence=(bank.get("evidence"), counts["final_multi_exact"], counts["final_multi"]),
        dimensions=(None if axes is None else len(axes), counts["object_hits"], counts["object_compared"]),
        hierarchy=(quotient.get("work", {}).get("maximum_quotient_depth"), counts["program_hits"],
                   counts["program_compared"]),
        composition=(scope["composition"]["offers"], counts["control_full"], counts["control_compared"]),
        operators=(quotient["member_rules"]+quotient["endpoint_rules"] if quotient else None,
                   counts["program_hits"], counts["program_compared"]),
        methods=(scope["methods"]["phase_calls"], counts["ordered_exact"], counts["ordered_known"]))


def review_growth(history, width):
    """Compare mean active sizes and ratios of sums. An absent producer breaks the comparison."""
    samples = list(history)
    report = {}
    for name, (active, _, _) in samples[-1][1].items():
        windows = []
        for end in range(len(samples), width-1, -width):
            window = samples[end-width:end]
            values = [snapshot[name] for _, snapshot in window]
            if any(row[0] is None for row in values):
                break
            windows.append(dict(first=window[0][0], last=window[-1][0],
                                mean_size=sum(value[0] for value in values)/width,
                                **rate(sum(value[1] for value in values), sum(value[2] for value in values))))
        status = "unobserved" if active is None else "insufficient"
        if len(windows) >= 2:
            def compare(new, old):
                if new["mean_size"] <= old["mean_size"]:
                    return "not_growing"
                if not new["trials"] or not old["trials"]:
                    return "lost_observations" if old["trials"] else "not_paired"
                return "lower" if new["hits"]*old["trials"] < old["hits"]*new["trials"] else "no_decline"
            status = compare(windows[0], windows[1])
            if len(windows) == 3 and status == compare(windows[1], windows[2]) == "lower":
                status = "lower_twice"
        report[name] = dict(active=active, status=status, windows=windows)
    return report


def inventory(detail):
    snapshot = detail["capacity"]["before_action"]
    if not snapshot or snapshot["quotient"] is None:
        return None
    bank = snapshot["quotient"]
    result = {field: value for field, value in bank.items() if field != "work"}
    result.update({key: snapshot[key] for key in ("evidence", "revision_scopes", "adjacent_banks")})
    result.update(bank["work"])
    require(all(type(value) is int and value >= 0 for value in result.values()), "invalid capacity value")
    return result


def shift(prior, current):
    if prior is None or current is None:
        return None
    keys = prior.keys() | current.keys()
    return {name: current.get(name, 0)-prior.get(name, 0) for name in sorted(keys)
            if current.get(name, 0) != prior.get(name, 0)}


def revisit_failures(pending, detail, counts, step):
    """Track identical-program retries. Cross-version effects require the paid phase review."""
    findings, observations = [], {}
    for claim in detail["claims"]:
        if claim["kind"] == "operational":
            key = identity(["object", claim["law"], claim["origin"]])
            observations[key] = ("object", claim["hit"])
    for item in detail["programs"]:
        key = identity(["program", item["question"], sorted(set(item["definitions"]))])
        observations[key] = ("program", item["hit"] and observations.get(key, (None, True))[1])
    for key, (metric, hit) in observations.items():
        prior = pending.get(key)
        if hit and not prior:
            continue
        note = dict(metric=metric, key=key, origin=prior["origin"] if prior else step,
                    observed=step, failures=(prior["failures"] if prior else 0) + int(not hit),
                    state="retested_hit" if hit else "failed_again" if prior else "first_failure")
        counts[metric+"_"+note["state"]] += 1
        findings.append(note)
        if hit:
            del pending[key]
        else:
            pending[key] = note
    return findings


class LiveHealth:
    def __init__(self, public, write, game, width, *, verify=False):
        self.public = public
        self.root = root_for(public)
        self.write = write
        self.verify = verify
        self.monitor = Monitor(game, width)
        self.foundation = FoundationWindows(width)
        self.roles = RoleHealth(public)
        self.laws = {}
        self.programs = {}
        self.unresolved = {}
        self.menu = {number: Counter() for number in range(1, 8)}
        self.requests = Counter()
        self.sessions = {}
        self.native = None
        self.seen_commands = {}
        self.previous = None
        self.previous_action = 0
        self.inventory = None
        self.recent = deque(maxlen=2*width)
        self.growth = deque(maxlen=3*width)
        self.last_check = None
        self.clicks = set()
        self.chain = identity([VERSION, game, width, catalog()["digest"]])
        self.sequence = 0
        self.fault = None
        self.started = False

    def publish(self, filename, value):
        require(not self.verify, "read-only verification")
        self.root.mkdir(parents=True, exist_ok=True)
        self.write(self.root/filename, value)

    def fail(self, reason):
        # A broken observer cannot silently continue across a missing observation.
        # The original five-action observer and the solver remain independent.
        if self.fault is None:
            self.fault = dict(version=VERSION, status="monitor_gap", after=self.previous,
                              sequence=self.sequence, game=self.monitor.game, reason=str(reason))
            print("逐步监控中断", self.monitor.game, self.previous, str(reason), file=sys.stderr, flush=True)
            try:
                self.publish("latest.json", self.fault)
            except OSError as exc:
                print("逐步监控无法落盘", str(exc), file=sys.stderr, flush=True)

    def accept(self, event, decision, prior, data):
        if self.fault:
            return
        try:
            self.consume(event, decision, prior, data)
        except (ValueError, TypeError, OSError, IndexError, KeyError, AttributeError, OverflowError) as error:
            self.fail(error)

    def clear(self, *, isolated=None, terminal=None, restart=None):
        self.roles.clear(isolated=isolated, terminal=terminal, restart=restart)
        self.foundation.clear()
        self.monitor.totals["censored_bindings"] += len(self.unresolved)
        self.unresolved.clear()
        self.laws.clear()
        self.programs.clear()
        self.seen_commands.clear()
        self.previous_action = 0
        self.inventory = None
        self.recent.clear()
        self.growth.clear()

    def consume(self, event, decision, prior, data):
        expected = self.sequence+1
        if not self.started and event["sequence"] == 2:
            check_scorecard_open(self.public, event, self.monitor.game)
            expected = 2
        require(event["before_ref"] == self.previous and type(event["sequence"]) is int and event["sequence"] == expected
                and data["game_id"] == self.monitor.game, "gap in public prefix")
        cmd = list(action(event["action"]))
        row = None
        if not cmd[0]:
            self.monitor.boundary()
            self.clear(restart=(event, prior, data))
            self.last_check = None
        else:
            step = self.monitor.steps+1
            status, counts, signals, detail = read_step(event, decision, prior, data, self.previous_action,
                                                       self.laws, step)
            menu_reading(detail["opportunities"], prior["available_actions"], cmd, counts, self.menu)
            snapshot = detail["capacity"]["before_action"]
            native = snapshot.get("native") if snapshot else None
            if native is not None:
                session = native["session"]
                changed = self.native is None or session != self.native["session"]
                require(not changed or session not in self.sessions, "resumed closed kernel")
                latest, delta = capture_native(self.native, native)
                if changed:
                    self.inventory = None
                    self.recent.clear()
                    self.growth.clear()
                self.sessions[session] = self.native = latest
                self.requests.update(delta)
                counts.update(native_observed=1, native_requests=sum(delta.values()))
                detail.update(requests_since_snapshot=delta, includes_startup=changed)
            if cmd[0] == 6:
                point = tuple(cmd[1:])
                counts["distinct_click_coordinates"] = int(point not in self.clicks)
                self.clicks.add(point)
            if status == "continuous":
                if not self.verify:
                    # A separate replay also runs at receipt closure. Reject
                    # inconsistent observations before they can steer learning.
                    verify_foundation(prior, data, decision["adjacent_effect"], counts, detail["foundation"],
                                      domain=decision.get("operational_domain"))
                detail["foundation_alerts"] = self.foundation.update(step, cmd[0], counts)
                revisit_programs(detail["programs"], self.programs, counts, signals, step)
                detail["binding_reviews"] = revisit_failures(self.unresolved, detail, counts, step)
                scope = identity([prior["levels_completed"], sorted(prior["available_actions"]),
                                  prior["frame"][-1], cmd])
                detail["public_query"] = scope
                now = detail["layers"]["final"]
                earlier = self.seen_commands.get(scope)
                if earlier:
                    counts["repeated_input"] = 1
                    previous_result = earlier["result"]
                    current = now["result"]
                    same = earlier["trace"] == identity(data["frame"])
                    detail["same_input"] = dict(previous_step=earlier["step"], same_trace=same,
                                                previous_result=previous_result, current_result=current)
                    if same:
                        counts["repeat_miss_opportunity"] = int(previous_result != "exact")
                        counts.update(same_trace=1, repeat_fixed=int(previous_result != "exact" and current == "exact"),
                                      repeat_lost=int(previous_result == "exact" and current != "exact"))
                        if earlier["kind"] != "empty":
                            signals["same_query"] = current == "exact"
                    else:
                        counts["ambiguous_input"] = 1
                self.seen_commands[scope] = dict(step=step, trace=identity(data["frame"]),
                                                 result=now["result"], kind=detail["kind"])
                current = inventory(detail)
                detail["capacity_delta"] = shift(self.inventory, current)
                self.inventory = current
                self.previous_action = cmd[0]
                self.recent.append((step, counts))
                if current is not None:
                    detail["capacity_watch"] = self.watch_size(step, current, counts)
                self.growth.append((step, growth_observations(detail, counts)))
                detail["growth_review"] = review_growth(self.growth, self.monitor.width)
                for name, finding in detail["growth_review"].items():
                    counts["growth_"+name+"_"+finding["status"]] = 1
            detail["role_recovery"] = self.roles.consume(event, decision, prior, data, status, counts, signals)
            preview = self_alerts(decision, detail, counts, status)
            if preview is not None:
                detail["self_forecast"] = preview
            row = self.monitor.record(event["event_id"], cmd, prior["available_actions"], status, counts, signals, detail)
            row["feedback"] = feedback(row)
            self.last_check = dict(step=step, boundary=status, action=cmd, feedback=row["feedback"],
                                   foundation=detail.get("foundation"), foundation_alerts=detail.get("foundation_alerts"),
                                   growth_review=detail.get("growth_review", {}),
                                   binding_reviews=detail.get("binding_reviews", []),
                                   capacity_watch=detail.get("capacity_watch"), capacity_delta=detail.get("capacity_delta"),
                                   capacity=detail["capacity"])
            if preview is not None:
                self.last_check["self_forecast"] = preview
            row["response"] = event["response_blob"]
            row["parent"] = self.chain
            row["version"] = VERSION
            filename = f"step-{step:06d}.json"
            path = self.root/filename
            digest = identity(row)
            if path.is_file():
                require(identity(json.loads(path.read_bytes())) == digest, "changed recovered step")
            else:
                require(not self.verify, "missing recorded step")
                self.publish(filename, row)
                warnings = [r["metric"] for r in row["feedback"] if "/" not in r["metric"] and
                            (r["state"] in ("first", "recovered", "check_growth") or r["trend"] == "worsening_twice"
                             or r["attempts_failed"] == self.monitor.width)]
                warnings.extend(detail.get("foundation_alerts", {}))
                if warnings:
                    print(f"逐步复核 {self.monitor.game} 第 {step} 步 {' '.join(warnings)} {path}", flush=True)
            self.chain = digest
            if status != "continuous":
                self.clear(isolated=(event, prior, data) if status == "isolated" else None,
                           terminal=(event, prior, data) if status == "terminal" else None)
        self.previous = event["event_id"]
        self.sequence = event["sequence"]
        self.started = True
        if not self.verify:
            self.snapshot()
        return row

    def watch_size(self, step, current, counts):
        # New rules and better performance need separate observations. Never credit causality.
        total = current["endpoint_rules"]+current["member_rules"]
        counts["bank_observed"] = 1
        counts["rule_samples"] = total
        width = self.monitor.width
        result = dict(active=total, state="insufficient")
        if len(self.recent) == 2*width and all(row["bank_observed"] for _, row in self.recent):
            earlier, later = list(self.recent)[:width], list(self.recent)[width:]
            def summarize(window):
                amounts = sum((row for _, row in window), Counter())
                return dict(first=window[0][0], last=window[-1][0], rules=window[-1][1]["rule_samples"],
                            multi=amounts["final_multi"], correct=amounts["final_multi_exact"],
                            adopted=amounts["program_compared"], supported=amounts["program_hits"])
            left, right = summarize(earlier), summarize(later)
            result.update(earlier=left, later=right)
            if right["rules"] > left["rules"]:
                if not right["adopted"]:
                    result["state"] = "growing_without_scored_use"
                elif left["multi"] and right["multi"]:
                    diff = right["correct"]*left["multi"]-left["correct"]*right["multi"]
                    result["state"] = "growing_with_lower_rate" if diff < 0 else "growing"
                else:
                    result["state"] = "growing_unpaired"
            else:
                result["state"] = "flat_or_rebuilt"
        counts[result["state"]+"_readings"] = 1
        return result

    def snapshot(self, *, final=False):
        if self.fault or not self.started:
            return
        value = self.reading(final=final)
        if self.verify:
            require(final and identity(json.loads((self.root/"latest.json").read_bytes())) == identity(value)
                    and len(list(self.root.glob("step-*.json"))) == self.monitor.steps, "stale monitor tail")
        else:
            self.publish("latest.json", value)
        return value

    def reading(self, *, final=False):
        """Compute from the consumed events only. No tail I/O or final attestation."""
        value = dict(self.monitor.snapshot(), version=VERSION, last_receipt=self.previous,
                     status="observed_tail" if final else "observing", chain=self.chain,
                     latest_inventory=self.inventory, window=self.monitor.width, sequence=self.sequence,
                     latest_check=self.last_check, foundation=self.foundation.snapshot())
        value["rates"] = live_rates(self.monitor.totals)
        value["requests"] = dict(self.requests)
        value["open_bindings"] = list(self.unresolved.values())
        value["capabilities"] = coverage(value["rates"], self.requests)
        for number, census in self.menu.items():
            action = value["by_action"][str(number)]
            action["parameters"] = dict(census)
            action["rates"] = live_rates(action["counts"])
        return value
