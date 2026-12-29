"""Native snapshot reviewers. The supervisor enumerates work and checks worker liveness."""

from collections import Counter, deque
from contextlib import contextmanager
from hashlib import sha256
import json
from math import ceil
import os
from pathlib import Path
import select
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, process_time, thread_time_ns, time_ns

if __name__ == "__main__":
    repository = Path(__file__).resolve().parents[3]
    sys.path[:0] = [str(repository / "python/src"), str(repository)]

from tddesc_tools.deep_review import REVIEW_FOLLOWUPS_VERSION, coverage, inspect
from tddesc_tools.review_consumers import owner_followup, reset_boundary
from tddesc_tools.execution_pressure import (
    COMPRESSION_REVIEW_VERSION, DECISION_PRESSURE_VERSION, INVESTIGATIONS_VERSION, PROGRAM_SAMPLES_VERSION,
    REUSE_ANALYSIS_VERSION, REVIEW_CADENCE_VERSION, REVIEW_DELIVERY_VERSION, REVIEW_OUTCOMES_VERSION, PhaseReader,
)
from tddesc_tools.reuse_analysis import inspect_reuse
from tddesc_tools.review_catalog import ReviewCatalog
from tddesc_tools.resource_watch import checkpoint_reviews
from tddesc_tools.window_observer import WINDOW_SIZE, receipt_paths

FIELDS = {"resident_workers", "max_workers", "review_seconds", "max_gap_seconds", "catchup_seconds"}


def settings(data):
    cfg = data.get("introspection")
    if cfg is None:
        return None
    if (not isinstance(cfg, dict) or cfg.keys() != FIELDS or
            not all(type(v) is int and 0 < v <= sys.maxsize for v in cfg.values()) or
            cfg["resident_workers"] > cfg["max_workers"]):
        raise ValueError("Invalid introspection configuration")
    return cfg


def worker(public):
    """One private pipe. No game or solver protocol, budgets or output access."""
    print(json.dumps(dict(ready=os.getpid())))
    for raw in sys.stdin:
        ticket = json.loads(raw)
        start, cpu = monotonic(), process_time()
        try:
            result = inspect(public, ticket["task"])
        except Exception as error:
            result = dict(status="inconclusive", checker_error=type(error).__name__, detail=str(error))
        print(json.dumps(dict(attempt=ticket["attempt"], result=result,
                              cpu=process_time()-cpu, elapsed=monotonic()-start)))


def target_capacity(cfg, rates, pending, means, utilization=None):
    """Separate occupied worker-seconds from CPU. Avoid an invented CPU utilization."""
    def load(index):
        arrival = sum(rate * means[k][index] for k, rate in rates.items() if k in means)
        backlog = sum(n * means[k][index] for k, n in pending.items() if k in means) / cfg["catchup_seconds"]
        rotation = max((row[index] for row in means.values()), default=0) / cfg["review_seconds"]
        return dict(arrival=arrival, backlog=backlog, rotation=rotation)
    cpu, occupied = load(0), load(1)
    required = ceil(sum(cpu.values())/utilization) if utilization else None
    workers = max(cfg["resident_workers"], required or 0, ceil(sum(occupied.values())))
    return dict(cpu=cpu, worker_seconds=occupied, measured_utilization=utilization, demand_cores=required,
                target=workers, unmeasured=sorted((pending.keys() | rates.keys()) - means.keys()))


def continuous_prefix(ordered, complete):
    for i, key in enumerate(ordered):
        if key not in complete:
            return i
    return len(ordered)


class ReviewCadence:
    """Use physical completions, including the intervals before and after rotation."""

    def __init__(self):
        self.beat = self.max_beat = 0.
        self.anchor = self.max_rotation = None

    def completed(self, elapsed, repeat):
        if self.anchor is None:
            self.anchor = elapsed
        elif repeat:
            self.max_rotation = max(self.max_rotation or 0., elapsed - self.anchor)
            self.anchor = elapsed

    def measure(self, elapsed, cfg):
        self.max_beat = max(self.max_beat, elapsed - self.beat)
        self.beat = elapsed
        gap = None if self.anchor is None else max(self.max_rotation or 0., elapsed - self.anchor)
        return dict(heartbeat_gap=self.max_beat, rotation_gap=gap,
                    timely=self.max_beat <= cfg["max_gap_seconds"] and (
                        gap is None or gap <= cfg["review_seconds"] + cfg["max_gap_seconds"]))


class ReviewService:
    """Single writer. Reopen original refs on restart, with a new physical attempt id."""

    def __init__(self, public, cfg, stream, sampler):
        self.public, self.cfg, self.stream, self.sampler = public, cfg, stream, sampler
        self.stop = Event()
        self.workers = {}
        self.tasks, self.results, self.arrival = {}, {}, {}
        self.queue, self.rotation = deque(), deque()
        self.events, self.actions = [], []
        self.source = None
        self.walk = {}
        self.reviewed_owners = set()
        self.attempts = self.worker_failures = 0
        self.head = self.diagnosis = self.event_stamp = None
        self.start = self.last_report = self.last_rotation = monotonic()
        self.last_error = self.summary = None
        self.service, self.arrivals = {}, Counter()
        cpus = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else (os.cpu_count() or 1)
        self.limit = min(cfg["max_workers"], cpus)
        self.restarts = Counter()
        self.failures = set()
        self.high = 0
        self.phases = PhaseReader(public)
        self.phases.observe_reuse = self.inspect_reuse
        self.phases.decisions.on_progress = lambda **fields: self.log("program_progress", **fields)
        self.catalog = ReviewCatalog()
        self.review_ns = {}
        self.previous_focus = {}
        self.pressure_due = set()
        self.promoted_stages = set()
        self.cadence = ReviewCadence()
        # Keep one effective physical reply per logical obligation. A
        # duplicate still costs CPU but cannot reset the first-read clock.
        self.generation = Counter()
        self.effective = {}
        self.first_read = set()
        self.successors, self.boundary_inputs = {}, set()
        self.deferred_windows = {}
        self.scheduled = set()

    def log(self, kind, **details):
        elapsed = monotonic() - self.start
        if kind == "checked":
            self.cadence.completed(elapsed, details["repeat"])
        elif kind in ("heartbeat", "end"):
            cadence = self.cadence.measure(elapsed, self.cfg)
            details["cadence"] = cadence
            if kind == "end" and not cadence["timely"]:
                details["checker"] = "inconclusive"
                if self.summary is not None:
                    self.summary["checker"] = details["checker"]
        self.stream.write(json.dumps(dict(kind=kind, time_ns=time_ns(), elapsed_seconds=elapsed,
                                          **details), separators=(",", ":")) + "\n")

    def launch(self):
        child = subprocess.Popen([sys.executable, "-B", "-I", "-u", str(Path(__file__).resolve()), str(self.public)],
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
        self.workers[child] = dict(active=None, since=monotonic(), ready=False)
        self.high = max(self.high, len(self.workers))
        self.log("worker_start", pid=child.pid)

    def retire(self, child):
        child.stdin.close()
        try:
            child.wait(timeout=self.cfg["max_gap_seconds"])
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
        child.stdout.close()
        del self.workers[child]

    def submit(self, key, task):
        if key in self.tasks:
            if self.tasks[key] == task:
                return
            if task["kind"] != "window":
                self.failures.add(key)
                self.log("conflict", obligation=key, previous=self.tasks[key], incoming=task)
                return
            self.log("revision", obligation=key, previous=self.tasks[key], incoming=task)
            self.results.pop(key, None)
            self.effective.pop(key, None)
            self.review_ns.pop(key, None)
            self.scheduled.discard(key)
            if key in self.rotation:
                self.rotation.remove(key)
            for dependency in self.window_keys(self.tasks[key]):
                self.deferred_windows.pop(dependency, None)
        self.generation[key] += 1
        self.tasks[key] = task
        self.queue.append((key, task, False))
        self.arrivals[task["kind"]] += 1
        self.arrival[key] = monotonic()
        self.log("due", obligation=key, source=task)

    def discover(self, *, final=False):
        from scripts.v14_public_prefix import check_event_names, public_blob, read_public_file

        directory = self.public / "events"
        if directory.is_dir() and (final or directory.stat().st_mtime_ns != self.event_stamp):
            stamp = directory.stat().st_mtime_ns
            prior = self.events[-1] if self.events else None
            for index, path in enumerate(receipt_paths(directory, None if final else prior)):
                if final and index < len(self.events):
                    if path.stem != self.events[index]:
                        raise ValueError("Terminal receipt inventory differs from observed stream")
                    continue
                event = json.loads(read_public_file(self.public, path.relative_to(self.public))[0])
                check_event_names(event)
                if event["event_id"] != path.stem:
                    raise ValueError("Wrong public receipt path")
                self.submit("dispatch/"+path.stem, dict(kind="dispatch", event=path.stem, previous=prior))
                self.events.append(path.stem)
                prior = path.stem
                if event["action"]["id"]:
                    self.actions.append(path.stem)
                    self.inspect_decision(event)
            if final:
                inventory = {p.stem for p in directory.glob("*.json")}
                if inventory != set(self.events):
                    raise ValueError("Incomplete terminal receipt inventory")
            self.event_stamp = stamp
        pointer = "learning/cognitive-current.json"
        if not (self.public / pointer).is_file():
            return
        cursor = json.loads(read_public_file(self.public, pointer)[0])["manifest"]
        pending = {}
        while cursor != self.head:
            if not cursor or cursor in pending:
                raise ValueError("Discontinuous committed history")
            pending[cursor] = epoch = json.loads(public_blob(self.public, cursor))
            cursor = epoch["parent"]
        for ref, epoch in reversed(pending.items()):
            timing = epoch.get("parent_timing") or {}
            if self.source and timing.get("manifest") == self.head:
                source_event, examined, step = self.source
                self.walk[source_event] = dict(manifest=self.head, step=step, examined=examined,
                    walk_ns=timing.get("stages_ns", {}).get("walk_and_evidence_refs_ns"),
                    total_ns=timing["total_before_publication_ns"])
            self.source = None
            if epoch["changes"]["phase"] == "source_semantics":
                self.source = (epoch["event"], epoch["changes"].get("examined"),
                               epoch["cognitive_progress"]["counts"]["N"])
            for row in epoch["cognitive_progress"].get("closed", ()):
                event = row["event"]
                self.submit("settlement/"+event, dict(kind="settlement", event=event, manifest=ref))
            current = (epoch.get("self_diagnosis") or {}).get("record")
            if current and current != self.diagnosis:
                end = epoch["cognitive_progress"]["counts"]["N"]
                if end > len(self.actions):
                    self.event_stamp = None
                    if not final:
                        return
                    raise ValueError("Missing actions before window")
                start = ((end-1)//WINDOW_SIZE)*WINDOW_SIZE + 1
                self.submit(f"window/{start}/{end}", dict(kind="window", manifest=ref, start=start,
                            end=end, events=self.actions[start-1:end]))
                self.diagnosis = current
            self.head = ref

    def inspect_reuse(self, old, new):
        # Julia closes scopes at the producer. No frame or result from
        # another generation is imported into a live solver.
        for report in inspect_reuse(old, new):
            self.log("reuse_analysis", **report)

    def inspect_decision(self, event):
        # The completed decision intervals precede the receipt. Do not wait
        # for the fit, the checkpoint owner scan or the next five-step close.
        key = "dispatch/" + event["event_id"]
        profile = None
        try:
            self.phases.refresh()
            profile = self.phases.decisions.report(event["command_ref"], event["before_ref"])
        except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
            self.log("execution_gap", event=event["event_id"], detail=str(exc))
        focus = profile and profile["focus"]
        window = (len(self.actions)-1)//WINDOW_SIZE
        scopes = {(window, focus)} if focus is not None else set()
        if profile:
            scopes.update((window, *op) for op in profile.get("opportunities", ()))
        promote = bool(scopes - self.promoted_stages)
        if promote:
            self.promoted_stages.update(scopes)
            self.pressure_due.add(key)
        self.log("decision_pressure", version=DECISION_PRESSURE_VERSION, event=event["event_id"],
                 before=event["before_ref"], command=event["command_ref"], profile=profile,
                 priority=key if promote else None)

    def route(self, task, result):
        event = task["event"]
        source = self.walk.get(event)
        if not source or "queries" not in result:
            return
        targets = checkpoint_reviews(source["examined"], result["queries"], source["total_ns"],
                                     source["walk_ns"], result["decision_seconds"])
        if targets:
            key = (source["step"]-1)//WINDOW_SIZE
            investigate = "inspect_walk_exceeding_decision" in targets and key not in self.reviewed_owners
            self.log("route", event=event, targets=targets, inspect_owners=investigate,
                     decision_seconds=result["decision_seconds"], **source)
            self.consume("route", ["settlement/"+event])
            if investigate:
                self.reviewed_owners.add(key)
                self.submit("owners/"+event, dict(kind="owners", event=event, manifest=source["manifest"],
                                                 followups=REVIEW_FOLLOWUPS_VERSION))

    def followup(self, key, task, result):
        if result["status"] != "verified":
            return
        if task["kind"] == "owners":
            self.log("owner_followup", evidence=owner_followup(self.public, task, result))
            self.consume("owner_followup", [key])
        elif task["kind"] == "dispatch":
            # Either worker can finish first. Only the immediate successor of
            # an accepted RESET is eligible for a boundary check.
            before, event = task.get("previous"), task["event"]
            if before:
                self.successors[before] = event
            for reset, successor in ((before, event), (event, self.successors.get(event))):
                if not reset or not successor:
                    continue
                keys = ("dispatch/"+reset, "dispatch/"+successor)
                first, issued = (self.results.get(k, {}) for k in keys)
                if (first.get("status") != "verified" or issued.get("status") != "verified"
                        or first.get("action") != {"id": 0} or not issued["action"]["id"]):
                    continue
                pair = tuple(self.effective[k] for k in keys)
                if pair not in self.boundary_inputs:
                    proof = reset_boundary(self.public, reset, first, successor, issued)
                    self.log("reset_boundary", evidence=proof)
                    self.consume("reset_boundary", keys)
                    self.boundary_inputs.add(pair)

    def consume(self, reader, keys):
        inputs = sorted(self.effective[k] for k in keys if k in self.effective)
        first = [attempt for attempt in inputs if attempt not in self.first_read]
        self.first_read.update(first)
        self.log("review_read", reader=reader, inputs=inputs, first=first)

    @staticmethod
    def window_keys(task):
        return [prefix+"/"+event for event in task["events"] for prefix in ("dispatch", "settlement")]

    def close_review(self, key):
        if key in self.scheduled or self.results.get(key, {}).get("status") != "verified":
            return
        task = self.tasks[key]
        # A fast window check must not silently omit slower paid inputs.
        # Keep the original watermark. Wake only on its missing inputs.
        pending = [k for k in self.window_keys(task) if k not in self.results]
        if pending:
            for k in pending:
                self.deferred_windows[k] = key
            return
        self.scheduled.add(key)
        self.schedule_review(task, self.window(task["start"], task["end"]))

    def result(self, child, receipt):
        state = self.workers[child]
        if not state["ready"]:
            if receipt != {"ready": child.pid}:
                raise ValueError("Reviewer identity changed")
            state["ready"] = True
            self.log("ready", pid=child.pid)
            return
        key, task, repeat = state["active"]
        if type(receipt["attempt"]) is not int or receipt["attempt"] != state["attempt"]:
            raise ValueError("Reviewer returned the wrong attempt")
        result = receipt["result"]
        original = self.results.get(key)
        stale = self.tasks[key] != task
        self.log("checked", pid=child.pid, obligation=key, repeat=repeat, superseded=stale,
                 latency_seconds=monotonic()-state["since"], **receipt)
        count, cpu, elapsed = self.service.get(task["kind"], (0, 0., 0.))
        self.service[task["kind"]] = (count+1, cpu+receipt["cpu"], elapsed+receipt["elapsed"])
        disposition = "superseded" if stale else "duplicate" if original == result else "effective"
        previous = self.effective.get(key)
        if disposition == "effective":
            self.effective[key] = receipt["attempt"]
        self.log("review_admission", attempt=receipt["attempt"], disposition=disposition,
                 previous=previous, current=self.effective.get(key))
        if not stale:
            if not repeat:
                self.review_ns[key] = round(receipt["elapsed"]*1e9)
            if original is not None and original != result:
                self.log("reopened", obligation=key, previous=original, current=result)
                if {original["status"], result["status"]} == {"verified", "violated"}:
                    self.failures.add(key)
            self.results[key] = result
            if disposition == "effective":
                self.followup(key, task, result)
            if not repeat and task["kind"] != "owners":
                # Reorder only periodic checks. Never displace a first
                # verification, close an open task or send a game command.
                if key in self.pressure_due:
                    self.pressure_due.remove(key)
                    self.rotation.appendleft(key)
                    self.log("priority_recheck", obligation=key)
                else:
                    self.rotation.append(key)
            if not repeat and task["kind"] == "settlement":
                self.route(task, result)
            if task["kind"] == "window":
                snapshot = self.window(task["start"], task["end"])
                self.log("window", **snapshot)
                self.consume("window", [*self.window_keys(task), key])
                self.close_review(key)
            elif key in self.deferred_windows:
                self.close_review(self.deferred_windows.pop(key))

        state["active"] = None

    def schedule_review(self, task, snapshot):
        events = task["events"]
        try:
            profile = self.phases.window([e.rsplit("-", 1)[1] for e in events])
        except (ValueError, KeyError, IndexError, TypeError, OSError) as exc:
            self.log("execution_gap", manifest=task["manifest"], detail=str(exc))
            return
        wall = sum(self.review_ns.get(k+"/"+e, 0) for e in events for k in ("settlement", "dispatch"))
        wall += self.review_ns.get(f"window/{task['start']}/{task['end']}", 0)
        observations = [self.results.get("settlement/"+e, {}) for e in events]
        targets = self.catalog.request("inspection_order", profile=profile, observations=observations, cost=wall)
        focus = {r["kind"]:r["source"] for r in targets}
        # Change the next periodic verification only. Never displace a
        # first check, resequence gameplay, or rotate an unresolved item.
        selected = None
        route_reason = ("pending_inputs" if snapshot["pending"] else
                        "incomplete_profile" if profile["missing_commands"] else
                        "unchanged_focus" if focus == self.previous_focus else "no_rotating_target")
        if (not snapshot["pending"] and self.rotation and focus != self.previous_focus
                and not profile["missing_commands"]):
            stage = focus.get("stage")
            largest = max(events, key=lambda e: self.phases.stages[
                self.phases.commands[e.rsplit("-", 1)[1]]][stage])
            prefix = "dispatch" if stage in ("public_roundtrip", "verify_ticket") else "settlement"
            selected = prefix+"/"+largest
            if selected in self.rotation:
                route_reason = "already_next" if self.rotation[0] == selected else "advanced"
                self.rotation.remove(selected)
                self.rotation.appendleft(selected)
            else:
                selected = None
        self.log("computation_window", investigation_version=INVESTIGATIONS_VERSION,
                 manifest=task["manifest"], evidence=profile, due_recheck=selected, route_reason=route_reason,
                 targets=targets, previous=self.previous_focus, method=snapshot.get("reader"))
        self.consume("computation_window", [*self.window_keys(task), f"window/{task['start']}/{task['end']}"])
        self.previous_focus = focus

    def window(self, start, end):
        refs = self.actions[start-1:end]
        outcomes = self.results
        keys = [kind+"/"+e for e in refs for kind in ("dispatch", "settlement")] + [f"window/{start}/{end}"]
        record = outcomes.get(keys[-1], {})
        pending = [k for k in keys if k not in outcomes]
        status = coverage("violated" if k in self.failures else outcomes.get(k, {}).get("status", "inconclusive")
                          for k in keys)
        settlements = [outcomes.get("settlement/"+e, {}) for e in refs]
        answers = sum((Counter(row.get("reported_answers", {})) for row in settlements), Counter())
        return dict(start=start, end=end, events=refs, pending=pending, structural_checks=status,
                    reader=record.get("reader"),
                    reported_world_answers=dict(answers), residual_checks=record.get("residuals"),
                    pending_requests=record.get("pending_requests"), record=record.get("record"),
                    independent_model_review="awaiting_terminal_audit", control_success=None)

    def busy_owners(self):
        return sum(bool(s["active"]) and s["active"][1]["kind"] == "owners" for s in self.workers.values())

    def next_check(self):
        # A second long graph walk may not take the last regular reviewer.
        # On a single-worker host, retain all work and report actual gaps.
        if self.busy_owners() < max(1, self.limit - self.cfg["resident_workers"]):
            return self.queue.popleft()
        for index, entry in enumerate(self.queue):
            if entry[1]["kind"] != "owners":
                del self.queue[index]
                return entry
        return None

    def worker_target(self, estimate):
        base = self.cfg["resident_workers"]
        walks = self.busy_owners() + sum(task["kind"] == "owners" for _, task, _ in self.queue)
        return min(self.limit, max(base + walks, min(estimate, len(self.workers) + len(self.queue))))

    def poll(self, child):
        state = self.workers[child]
        try:
            if select.select([child.stdout], [], [], 0)[0]:
                raw = child.stdout.readline()
                if not raw:
                    raise EOFError("No heartbeat")
                self.result(child, json.loads(raw))
            if child.poll() is not None:
                raise EOFError("Reviewer exited")
            if state["ready"] and state["active"] is None:
                while self.queue:
                    entry = self.next_check()
                    if entry is None:
                        break
                    key, task, repeat = entry
                    if self.tasks[key] != task:
                        continue
                    self.attempts += 1
                    state.update(active=(key, task, repeat), since=monotonic(), attempt=self.attempts)
                    self.log("review_request", pid=child.pid, attempt=self.attempts, obligation=key,
                             generation=self.generation[key], repeat=repeat)
                    child.stdin.write((json.dumps(dict(attempt=self.attempts, task=task))+"\n").encode())
                    break
            elif monotonic()-state["since"] > self.cfg["catchup_seconds"]:
                raise TimeoutError("No reviewer output before catch-up deadline")
        except (OSError, EOFError, ValueError, KeyError, TypeError) as error:
            self.worker_failures += 1
            self.log("worker_gap", pid=child.pid, detail=str(error), current=state["active"])
            if state["active"] is not None:
                key, task, repeat = state["active"]
                self.restarts[key] += 1
                if not self.stop.is_set() or self.restarts[key] == 1:
                    self.queue.appendleft((key, task, repeat))
            self.retire(child)

    def capacity(self, now):
        means = {k: (cpu/n, elapsed/n) for k, (n, cpu, elapsed) in self.service.items()}
        cpu = sum(x[1] for x in self.service.values())
        wall = sum(x[2] for x in self.service.values())
        utilization = min(cpu / wall, 1) if wall and cpu else None
        rates = {k: n / (now-self.start) for k, n in self.arrivals.items()}
        pending = Counter(task["kind"] for _, task, _ in self.queue)
        return target_capacity(self.cfg, rates, pending, means, utilization)

    def summary_fields(self):
        required = ["dispatch/"+ref for ref in self.events] + ["settlement/"+e for e in self.actions]
        windows = [self.window(start, min(start+WINDOW_SIZE-1, len(self.actions)))
                   for start in range(1, len(self.actions)+1, WINDOW_SIZE)]
        required += [f"window/{w['start']}/{w['end']}" for w in windows]
        required += [key for key in self.tasks if key.startswith("owners/")]
        pending = [k for k in required if k not in self.results]
        missing = {key for key in required if key not in self.results}
        checks = coverage("violated" if key in self.failures else self.results.get(key, {}).get("status", "inconclusive")
                          for key in set(required) | self.tasks.keys())
        sampler = self.sampler.health() if self.sampler else None
        health = ("observed" if not self.last_error and sampler and sampler["status"] == "observed"
                  and not self.worker_failures and self.high >= self.cfg["resident_workers"]
                  and not missing and checks["due"] else "inconclusive")
        done = {e for e in self.actions if "dispatch/"+e in self.results and "settlement/"+e in self.results}
        return dict(checker=health, receipts=len(self.events), ordinary=len(self.actions), manifest=self.head,
                    structural_checks=checks, physical_attempts=self.attempts, unique_outputs=len(self.results),
                    pending=pending, conflicts=sorted(self.failures), windows=windows, sampler=sampler,
                    worker_failures=self.worker_failures, peak_workers=self.high, last_error=self.last_error,
                    continuous=dict(delivered=len(self.actions), executed=continuous_prefix(self.actions, done),
                                    independent_model=0, repair_confirmed=None),
                    service=self.service, detector_calibration="not_established")

    def sweep(self, final):
        now = monotonic()
        try:
            self.discover(final=final)
            self.phases.refresh()
            self.last_error = None
        except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
            detail = f"{type(exc).__name__}: {exc}"
            if self.last_error != detail:
                self.log("inventory_gap", detail=detail)
                self.last_error = detail
        for child in list(self.workers):
            self.poll(child)
        if not final and now-self.last_rotation >= self.cfg["review_seconds"] and self.rotation:
            key = self.rotation.popleft()
            self.rotation.append(key)
            if key in self.results:
                self.queue.append((key, self.tasks[key], True))
                self.log("review_rotation", obligation=key, generation=self.generation[key])
            self.last_rotation = now
        capacity = self.capacity(now)
        target = self.worker_target(capacity["target"])
        if self.queue and not self.queue[0][2] and now-self.arrival[self.queue[0][0]] > self.cfg["catchup_seconds"]:
            target = min(self.limit, max(target, len(self.workers)+1))
        if not final or self.queue or self.busy_owners():
            while len(self.workers) < target:
                self.launch()
        if now-self.last_report >= self.cfg["max_gap_seconds"]/2:
            ages = [now-self.arrival[k] for k, _, repeat in self.queue if not repeat]
            self.log("heartbeat", workers=len(self.workers), active=sum(bool(s["active"]) for s in self.workers.values()),
                     capacity=capacity, target=target, busy_owners=self.busy_owners(),
                     pending=len(self.queue), oldest_seconds=max(ages, default=None),
                     outputs=len(self.results), last_manifest=self.head, receipts=len(self.events),
                     sampler=self.sampler.health() if self.sampler else None, observer_gap_seconds=now-self.last_report)
            self.last_report = now

    def run(self):
        started_cpu = thread_time_ns()
        try:
            while True:
                final = self.stop.is_set()
                self.sweep(final)
                if final and not self.queue and not any(s["active"] for s in self.workers.values()):
                    break
                if final and monotonic()-self.closing > self.cfg["catchup_seconds"]:
                    self.last_error = "Review backlog at close"
                    break
                if final:
                    select.select([c.stdout for c in self.workers], [], [], .05)
                else:
                    self.stop.wait(.2)
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            print("INTROSPECTION_ERROR", self.last_error, file=sys.stderr, flush=True)
        finally:
            for child in list(self.workers):
                self.retire(child)
            self.summary = self.summary_fields()
            self.log("end", observer_cpu_ns=thread_time_ns()-started_cpu,
                     close_wait_seconds=monotonic()-self.closing if self.stop.is_set() else None,
                     **self.summary)


@contextmanager
def review_service(public, cfg, sampler, state):
    if not cfg:
        yield
        return
    path = public.parent / "grade" / state["introspection_log"]
    path.parent.mkdir(exist_ok=True)
    with path.open("x", encoding="utf-8", buffering=1) as stream:
        review = ReviewService(public, cfg, stream, sampler)
        review.log("start", version=1, investigation_version=INVESTIGATIONS_VERSION,
                   review_followups_version=REVIEW_FOLLOWUPS_VERSION,
                   decision_pressure_version=DECISION_PRESSURE_VERSION, reuse_version=REUSE_ANALYSIS_VERSION,
                   program_samples_version=PROGRAM_SAMPLES_VERSION, compression_review_version=COMPRESSION_REVIEW_VERSION,
                   review_cadence_version=REVIEW_CADENCE_VERSION, review_delivery_version=REVIEW_DELIVERY_VERSION, review_outcomes_version=REVIEW_OUTCOMES_VERSION,
                   settings=cfg, build=state["solver_source_sha256"],
                   implementation=state["implementation_commit"], config=state["config_sha256"],
                   checker=sha256(Path(sys.modules[inspect.__module__].__file__).read_bytes()).hexdigest(),
                   host_limit=review.limit, host=os.uname().nodename, sampler=Path(sampler.stream.name).name if sampler else None)
        observer = Thread(target=review.run, name="review-supervisor")
        observer.start()
        try:
            yield review
        finally:
            review.closing = monotonic()
            review.stop.set()
            observer.join()
            stream.flush()
            os.fsync(stream.fileno())
            print("INTROSPECTION", path, (review.summary or {}).get("checker", "inconclusive"), flush=True)


if __name__ == "__main__":
    worker(Path(sys.argv[1]))
