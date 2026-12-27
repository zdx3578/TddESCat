"""Observe already verified transport receipts. This module never sends actions."""
from collections import Counter, deque
import json
import sys

from scripts.v22_health import Monitor, identity, require
from scripts.v22_operational import action
from scripts.v22_step_readings import read_step

VERSION = 1


def root_for(public):
    # One supervisor owns each attempt. Keep diagnostic outputs outside learner inputs.
    return public.parent/"grade"/"step-health"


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
    return output


def inventory(detail):
    snapshot = detail["capacity"]["before_action"]
    if not snapshot or snapshot["quotient"] is None:
        return None
    bank = snapshot["quotient"]
    result = {field: value for field, value in bank.items() if field != "work"}
    result.update(bank["work"])
    require(all(type(value) is int and value >= 0 for value in result.values()), "invalid capacity value")
    return result


def shift(prior, current):
    if prior is None or current is None:
        return None
    keys = prior.keys() | current.keys()
    return {name: current.get(name, 0)-prior.get(name, 0) for name in sorted(keys)
            if current.get(name, 0) != prior.get(name, 0)}


class LiveHealth:
    def __init__(self, public, write, game, width, *, verify=False):
        self.root = root_for(public)
        self.write = write
        self.verify = verify
        self.monitor = Monitor(game, width)
        self.laws = {}
        self.seen_commands = {}
        self.previous = None
        self.previous_action = 0
        self.inventory = None
        self.recent = deque(maxlen=2*width)
        self.last_check = None
        self.clicks = set()
        self.chain = identity([VERSION, game, width])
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

    def clear(self):
        self.laws.clear()
        self.seen_commands.clear()
        self.previous_action = 0
        self.inventory = None
        self.recent.clear()

    def consume(self, event, decision, prior, data):
        require(event["before_ref"] == self.previous and event["sequence"] == self.sequence+1
                and data["game_id"] == self.monitor.game, "gap in public prefix")
        cmd = list(action(event["action"]))
        row = None
        if not cmd[0]:
            self.monitor.boundary()
            self.clear()
            self.last_check = None
        else:
            step = self.monitor.steps+1
            status, counts, signals, detail = read_step(event, decision, prior, data, self.previous_action,
                                                       self.laws, step)
            if cmd[0] == 6:
                point = tuple(cmd[1:])
                counts["distinct_click_coordinates"] = int(point not in self.clicks)
                self.clicks.add(point)
            if status == "continuous":
                scope = identity([prior["levels_completed"], sorted(prior["available_actions"]),
                                  prior["frame"][-1], cmd])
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
            row = self.monitor.record(event["event_id"], cmd, prior["available_actions"], status, counts, signals, detail)
            row["feedback"] = feedback(row)
            self.last_check = dict(step=step, boundary=status, action=cmd, feedback=row["feedback"],
                                   capacity_watch=detail.get("capacity_watch"), capacity_delta=detail.get("capacity_delta"),
                                   capacity=detail["capacity"])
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
                if warnings:
                    print(f"逐步复核 {self.monitor.game} 第 {step} 步 {' '.join(warnings)} {path}", flush=True)
            self.chain = digest
            if status != "continuous":
                self.clear()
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
        value = dict(self.monitor.snapshot(), version=VERSION, last_receipt=self.previous,
                     status="observed_tail" if final else "observing", chain=self.chain,
                     latest_inventory=self.inventory, window=self.monitor.width, sequence=self.sequence,
                     latest_check=self.last_check)
        if self.verify:
            require(final and identity(json.loads((self.root/"latest.json").read_bytes())) == identity(value)
                    and len(list(self.root.glob("step-*.json"))) == self.monitor.steps, "stale monitor tail")
        else:
            self.publish("latest.json", value)
        return value

