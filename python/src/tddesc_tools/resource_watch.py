"""Sample native jobs outside the solver's evidence tree. Observations never change budgets."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections import deque
from contextlib import contextmanager, nullcontext
from pathlib import Path
from statistics import median
from threading import Event, Lock, Thread
from time import monotonic, monotonic_ns, thread_time_ns, time_ns
from uuid import uuid4

MIB = 1024 * 1024
# Floors separate timer granularity and background noise from step changes.
# Keep every raw sample, even below these alert thresholds.
FLOORS = dict(cpu_percent=40, rss_bytes=64*MIB, threads=4, read_bps=MIB, write_bps=MIB,
              available_bytes=128*MIB, free_bytes=128*MIB, rx_bps=65536, tx_bps=65536,
              gpu_percent=20, gpu_mib=64, queries=128, decision_seconds=1, check_bytes=MIB,
              nodes=1024, checkpoint_seconds=1, operations=32, reads=32, templates=1, rows=128, hits=1024,
              identities=128, ns=1_000_000)


class Changes:
    """Compare both directions to the preceding sample, retaining a short local baseline."""
    def __init__(self):
        self.history = {}

    def observe(self, values):
        # Reject an unsupported unit before modifying any rolling baseline.
        floors = {name: FLOORS[name.rsplit(".", 1)[-1]] for name in values}
        alerts = []
        for name, now in values.items():
            floor = floors[name]
            history = self.history.setdefault(name, deque(maxlen=7))
            if history:
                base = history[-1]
                delta = now - base
                if (abs(delta) >= floor and (max(now, base) >= 2*min(now, base)
                                             or abs(delta) >= max(4*floor, base/4))):
                    alerts.append(dict(metric=name, previous=base, baseline=median(history), current=now,
                                       direction="increase" if delta > 0 else "decrease"))
            history.append(now)
        return alerts


def review_targets(changes):
    targets = set()
    for row in changes:
        metric = row["metric"]
        if metric.startswith("projection_programs."):
            targets.add("compare_candidate_selected_and_transferred_programs")
        elif metric.startswith("action.") and metric.endswith(".queries"):
            targets.add("compare_role_inputs_guards_and_distinct_predictions")
        elif metric.startswith("ranking.projection."):
            targets.add("compare_declaration_bodies_aliases_and_reused_partitions")
        elif metric.startswith("ranking.") and metric.endswith((".identities", ".ns")):
            targets.add("compare_deferred_identities_and_restoration_cost")
        elif metric.startswith("ranking.") and metric.endswith(".queries"):
            targets.add("inspect_competing_predictions")
        elif metric.startswith("ranking.") and metric.endswith((".reads", ".templates")):
            targets.add("inspect_meter_projection_and_rejections")
        elif metric.startswith("ranking.") and metric.endswith(".operations"):
            targets.add("inspect_scalar_evaluation_and_verification")
        elif metric.endswith((".nodes", ".checkpoint_seconds", ".check_bytes", ".hits")):
            targets.add("compare_checkpoint_traversal_and_serialized_evidence")
        elif metric == "action.decision_seconds":
            targets.add("compare_ranking_arbitration_and_planning_times")
        elif metric.startswith("host."):
            targets.add("check_host_load_before_attributing_to_solver")
        else:
            targets.add("correlate_process_tree_with_child_lifetime_and_stage")
    return sorted(targets)


def _read_proc(path):
    # Short-lived procfs files report a nominal size of zero. Read to EOF,
    # including long children lists, without a per-open text wrapper.
    with open(path, "rb", buffering=0) as stream:
        return stream.read().decode()


def io_bytes(base):
    io = dict(line.split(": ") for line in _read_proc(f"{base}/io").splitlines())
    return dict(read=int(io["read_bytes"]), write=int(io["write_bytes"]))


def process_tree(root):
    """PID-level I/O can inherit reaped children's counters. Keep task counters separately."""
    processes, pending, visited = {}, [root], set()
    missing = set()
    while pending:
        pid = pending.pop()
        if pid in visited:
            continue
        visited.add(pid)
        base = f"/proc/{pid}"
        try:
            fields = _read_proc(f"{base}/stat").rsplit(")", 1)[1].split()
            record = dict(ticks=int(fields[11])+int(fields[12]), threads=int(fields[17]), tasks={},
                          rss=int(fields[21])*os.sysconf("SC_PAGE_SIZE"))
            processes[pid, int(fields[19])] = record
            try:
                names = os.listdir(f"{base}/task")
            except OSError:
                names = ()
                missing.add("task_io_partial")
            for name in names:
                task = f"{base}/task/{name}"
                try:
                    pending.extend(map(int, _read_proc(f"{task}/children").split()))
                    started = int(_read_proc(f"{task}/stat").rsplit(")", 1)[1].split()[19])
                    record["tasks"][int(name), started] = io_bytes(task)
                except (OSError, IndexError, ValueError, KeyError):
                    missing.add("task_io_partial")
            if len(record["tasks"]) != record["threads"]:
                missing.add("task_io_partial")
            record.update(io_bytes(base))
        except (OSError, IndexError, ValueError, KeyError):
            missing.add("process_tree_partial")
    return processes, missing


def task_io(current, previous, seconds):
    """Only charge the same task across both samples. Preserve inclusive deltas as diagnostics."""
    def flatten(processes):
        return {(pid, tid): io for pid, p in processes.items() for tid, io in p["tasks"].items()}

    now, then = flatten(current), flatten(previous)
    common = now.keys() & then.keys()
    live = {}
    detail = dict(surviving=len(common), entered=len(now) - len(common), left=len(then) - len(common))
    if seconds <= 0 or not previous:
        return live, detail
    pids = current.keys() & previous.keys()
    for field in ("read", "write"):
        if pids and all(field in current[i] and field in previous[i] for i in pids):
            raw = sum(max(0, current[i][field] - previous[i][field]) for i in pids)
            detail["wait_inclusive_" + field + "_bytes"] = raw
        if common:
            amount = sum(max(0, now[i][field] - then[i][field]) for i in common)
            live["tree." + field + "_bps"] = round(amount / seconds, 2)
            detail["surviving_" + field + "_bytes"] = amount
    return live, detail


def io_scope_changes(detail, seconds):
    """Short-lived tasks can also disappear between samples. Preserve large unmatched deltas."""
    gaps = {}
    for field in ("read", "write"):
        raw = detail.get("wait_inclusive_" + field + "_bytes")
        charged = detail.get("surviving_" + field + "_bytes")
        if raw is not None and seconds > 0 and raw - (charged or 0) >= seconds * FLOORS[field + "_bps"]:
            gaps[field] = dict(wait_inclusive=raw, surviving=charged)
    return gaps


def process_metrics(current, previous, seconds, *, io_detail=None):
    if not current:
        return {}
    metrics = dict(rss_bytes=sum(p["rss"] for p in current.values()),
                   threads=sum(p["threads"] for p in current.values()))
    common = current.keys() & previous.keys()
    if common and seconds > 0:
        delta = sum(max(0, current[i]["ticks"] - previous[i]["ticks"]) for i in common)
        metrics["cpu_percent"] = round(delta / seconds / (os.sysconf("SC_CLK_TCK") / 100), 2)
    live, detail = task_io(current, previous, seconds)
    if io_detail is not None:
        io_detail.update(detail)
    return {**{"tree." + key: value for key, value in metrics.items()}, **live}


def network_totals():
    interfaces = [line.split(":", 1)[1].split() for line in Path("/proc/net/dev").read_text().splitlines()[2:]]
    return tuple(sum(int(row[i]) for row in interfaces) for i in (0, 8))


def gpu_metrics():
    executable = shutil.which("nvidia-smi", path="/usr/bin:/bin")
    if not executable:
        raise FileNotFoundError("nvidia-smi")
    result = subprocess.run([executable, "--query-gpu=index,utilization.gpu,memory.used",
                             "--format=csv,noheader,nounits"], capture_output=True, text=True,
                            check=True, timeout=1.5)
    values = {}
    for line in result.stdout.splitlines():
        device, use, memory = map(int, line.split(","))
        values.update({f"host.gpu{device}.gpu_percent": use, f"host.gpu{device}.gpu_mib": memory})
    if not values:
        raise ValueError("No GPU readings")
    return values


def program_metrics(decision):
    """Count program uses per proposal, never distinct definitions or control grants."""
    action = decision["action"]
    selected = (action["id"], action.get("x", -1), action.get("y", -1))
    from scripts.v22_ranking_attempts import expand_ranking_attempts
    stages = [expand_ranking_attempts(decision)["scalar_work"]]
    if decision.get("scalar_supplement"):
        stages.append(decision["scalar_supplement"]["work"])
    matches = live = chosen = transferred = chosen_transfers = 0
    pending = restored = restore_ns = planning_ns = 0
    for stage in stages:
        for vote in stage["competition"]:
            if decision.get("count_partition_version") == 1:
                for group in vote["attempts"]:
                    row = group.get("demand") or {}
                    stats = row.get("partition")
                    if row.get("physical"):
                        planning_ns += row["physical"]["planning_ns"]
                    if stats is not None:
                        pending += stats["postponed"]
                        restored += stats["restored"]
                        restore_ns += stats["restore_ns"]
            plan = vote.get("projection", {})
            count, reused = plan.get("programs", 0), plan.get("transferred", 0)
            if type(count) is not int or type(reused) is not int or not 0 <= reused <= count:
                raise ValueError("Invalid program use or transfer count")
            live += count
            transferred += reused
            if tuple(vote["action"]) == selected:
                matches += 1
                chosen, chosen_transfers = count, reused
    if matches != 1:
        raise ValueError("Missing or ambiguous selected program owner")
    extra = {}
    if decision.get("count_partition_version") == 1:
        extra = {"ranking.postponed.identities": pending, "ranking.unbuilt.identities": pending - restored,
                 "ranking.restored.identities": restored, "ranking.restore.ns": restore_ns}
    if decision.get("count_plan_version") == 1:
        extra["ranking.planning.ns"] = planning_ns
    return {**extra, "projection_programs.candidate.operations": live,
            "projection_programs.selected.operations": chosen,
            "projection_programs.outside_action.operations": live-chosen,
            "projection_programs.transferred.operations": transferred,
            "projection_programs.selected_transfers.operations": chosen_transfers}


def query_metrics(decision):
    storage = decision.get("effect_declarations_storage")
    total = storage["count"] if storage else len(decision.get("effect_declarations") or ())
    metrics = {"action.queries": total}
    if "query_composition" in decision:
        summary = decision["query_composition"]
        counts, roles, moves = summary["count_queries"], summary["role_count_queries"], summary["translations"]
        if (not all(type(v) is int for v in (counts, roles, moves, summary["queries"]))
                or summary["queries"] != total or not 0 <= roles <= counts or moves < 0 or counts + moves > total):
            raise ValueError("Invalid query composition at resource observation")
        metrics.update({"action.count.queries": counts, "action.role_count.queries": roles,
                        "action.translation.queries": moves})
    work = decision.get("scalar_work") or {}
    if work.get("version") == 2:
        if decision.get("count_branch_demand_version") == 1:
            metrics.update(program_metrics(decision))
        physical, projection = work["physical"], work["projection"]
        metrics.update({"ranking.evaluation.operations": physical["evaluations"],
                        "ranking.saved.operations": physical["saved"],
                        "ranking.verification.operations": physical["checks"],
                        "ranking.meter.reads": projection["covered"],
                        "ranking.reused.reads": projection["reused"],
                        "ranking.rejected.templates": projection["rejected"]})
        for field in ("total", "expanded", "deferred"):
            metrics[f"ranking.{field}.queries"] = sum(row[field] for row in work["competition"])
        plans = [row["projection"] for row in work["competition"] if "projection" in row]
        for row in work["competition"]:
            plan = row.get("projection")
            if plan is not None and (any(type(plan[k]) is not int or plan[k] < 0 for k in ("bodies", "aliases"))
                    or plan["bodies"] + plan["aliases"] != row["total"]):
                raise ValueError("Declaration projection differs from candidate inventory")
        aliases = sum(p["aliases"] for p in plans)
        metrics.update({"ranking.projection.aliases.rows": aliases,
                        "ranking.projection.bodies.rows": metrics["ranking.total.queries"] - aliases,
                        "ranking.projection.verified.rows": sum(p["verified"] for p in plans),
                        "ranking.projection.reused.rows": sum(p.get("reused_rows", 0) for p in plans)})
        if (any(type(v) is not int or v < 0 for k, v in metrics.items() if k.startswith("ranking."))
                or physical["evaluations"] + physical["saved"] != physical["calls"]
                or projection["verified"] + projection["reused"] != projection["covered"]
                or any(r["expanded"] + r["deferred"] != r["total"] for r in work["competition"])):
            raise ValueError("Invalid physical costs at resource observation")
    return metrics


def checkpoint_reviews(examined, queries, total_ns, walk_ns, decision_seconds):
    """Route measured pressure. A large interval isn't proof of waste."""
    review = []
    if walk_ns is not None:
        if total_ns and walk_ns * 2 > total_ns and examined is not None and examined > queries:
            review.append("inspect_reachable_checkpoint_owners")
        if decision_seconds is not None and walk_ns > decision_seconds * 1e9:
            review.append("inspect_walk_exceeding_decision")
    return review


def execution_tail(public):
    """Read one complete observational line, even during a partial append."""
    path = public / "learning/execution.jsonl"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        start = max(0, os.fstat(fd).st_size - 65536)
        stream.seek(start)
        lines = stream.read(65536).split(b"\n")[:-1]
        if start:
            lines = lines[1:]
        if not lines:
            if start:
                raise ValueError("Missing complete execution line in tail")
            return None
        row = json.loads(lines[-1])
    stage = {key: row[key] for key in ("generation", "command", "before", "stage", "monotonic_ns", "sequence")}
    if "program_sample" in row:
        stage["program_elapsed_ns"] = row["program_sample"]["elapsed_ns"]
        stage["interval_numeric_requests"] = row["counters"].get("numeric_read_requests", 0)
    return stage


class SolverPressure:
    """Visit every committed phase, including those between physical samples."""
    def __init__(self, public, write):
        self.public, self.write = public, write
        self.head = self.phase = None
        self.changes = Changes()
        self.timeouts = set()
        self.checked = set()
        self.source = None

    def poll(self):
        from scripts.v14_public_prefix import public_blob, read_public_file
        marker = Path("learning/cognitive-current.json")
        if not (self.public/marker).is_file():
            return
        ref = json.loads(read_public_file(self.public, marker)[0])["manifest"]
        pending = {}
        while ref and ref != self.head:
            if ref in pending:
                raise ValueError("Cyclic checkpoint lineage")
            epoch = json.loads(public_blob(self.public, ref))
            pending[ref] = epoch
            ref = epoch["parent"]
        if ref != self.head:
            raise ValueError("Changed checkpoint lineage")
        for digest, epoch in reversed(pending.items()):
            self.observe(digest, epoch)
            self.head = digest
            self.phase = epoch["changes"]["phase"]

    def observe(self, digest, epoch):
        from scripts.v14_public_prefix import read_public_file
        phase = epoch["changes"]["phase"]
        progress = epoch["cognitive_progress"]
        event = epoch["event"]
        info = dict(manifest=digest, phase=phase, event=event, confirmed=progress["counts"]["N"])
        metrics = {phase+".nodes": epoch["graph"]["nodes"]}
        # Graph slots can include unreachable rows on older shared pages.
        # Sealed hits can repeat and are not a count of distinct nodes.
        changes = epoch["changes"]
        if "examined" in changes and "reachable" in changes:
            examined, reachable = changes["examined"], changes["reachable"]
            if not 0 <= examined <= reachable <= epoch["graph"]["nodes"]:
                raise ValueError("Invalid checkpoint traversal counters")
            metrics[phase+".examined.nodes"] = examined
            metrics[phase+".reachable.nodes"] = reachable
        if "sealed" in changes:
            metrics[phase+".sealed.hits"] = changes["sealed"]
        timing = epoch.get("parent_timing")
        if timing and timing["manifest"] == self.head and self.phase:
            if "publish_and_sync_ns" in timing:
                metrics[self.phase+".publish_and_sync.checkpoint_seconds"] = timing["publish_and_sync_ns"] / 1e9
            metrics[self.phase+".checkpoint_seconds"] = timing["total_before_publication_ns"] / 1e9
            for stage, ns in timing.get("stages_ns", {}).items():
                metrics[f"{self.phase}.{stage.removesuffix('_ns')}.checkpoint_seconds"] = ns / 1e9
            info["timed_parent"] = self.head
            if self.phase == "source_semantics" and self.source:
                previous, examined, queries, seconds = self.source
                review = checkpoint_reviews(examined, queries, timing["total_before_publication_ns"],
                                            timing.get("stages_ns", {}).get("walk_and_evidence_refs_ns"), seconds)
                if review:
                    self.write("alert", reason="checkpoint_pressure", timed_event=previous, review=review, **info)
        elif self.head:
            self.write("coverage_gap", unavailable=["parent_timing"], expected_parent=self.head, **info)
        self.source = None
        for key, work in progress.get("open", {}).items():
            if (work.get("status") == "T" or work.get("first_timeout") or work.get("endpoint_timeout")):
                if key not in self.timeouts:
                    self.timeouts.add(key)
                    self.write("alert", reason="cognitive_timeout", affected=key, **info)
        if phase == "source_semantics":
            receipt = json.loads(read_public_file(self.public, Path("events")/(event+".json"))[0])
            if receipt["action"]["id"]:
                cmd = receipt["command_ref"]
                raw = read_public_file(self.public, Path("decisions")/(cmd+".json"))[0]
                if hashlib.sha256(raw).hexdigest() != receipt["dispatch"]["decision_sha256"]:
                    raise ValueError("Changed decision at resource observation")
                decision = json.loads(raw)
                metrics.update(query_metrics(decision))
                info.update(command=cmd, before=receipt.get("before_ref"))
                if "scalar_supplement" in decision:
                    from scripts.v19_query_cost import supplement_pressure
                    extra = supplement_pressure(decision)
                    if extra:
                        info["scalar_supplement"] = extra
                        metrics["supplement.evaluation.operations"] = extra["physical"]["evaluations"]
                        metrics["supplement.total.queries"] = extra["candidates"]["total"]
                if "ranking.meter.reads" in metrics:
                    work = decision["scalar_work"]
                    info["ranking"] = dict(route=work["route"], physical=work["physical"],
                                           projection=work["projection"], candidates=len(work["competition"]))
                    if metrics["ranking.rejected.templates"]:
                        self.write("alert", reason="meter_projection_rejected",
                                   review=["inspect_meter_projection_and_rejections"], **info)
                if "query_composition" in decision:
                    info["query_composition"] = decision["query_composition"]
                metrics["action.decision_seconds"] = decision["decision_seconds"]
                self.source = (event, changes.get("examined"), metrics["action.queries"], decision["decision_seconds"])
                info["timing_seconds"] = decision.get("timing_seconds", {})
                info["source"] = decision["task_arbitration"]["choice"]["source"]
        if phase == "settled" and event not in self.checked:
            receipt = json.loads(read_public_file(self.public, Path("events")/(event+".json"))[0])
            if receipt["action"]["id"]:
                path = self.public / "checks" / (receipt["command_ref"] + ".json")
                if path.parent == self.public/"checks" and path.is_file():
                    metrics["action.check_bytes"] = path.lstat().st_size
                self.checked.add(event)
        changes = self.changes.observe(metrics)
        self.write("checkpoint", values=metrics, **info)
        if changes:
            review = review_targets(changes)
            if (metrics.get("ranking.total.queries", 0) > 2 * metrics.get("action.queries", 0) and
                    any(c["metric"].startswith(("action.", "ranking.")) for c in changes)):
                review.append("inspect_work_on_other_candidates")
            if (any(c["metric"].startswith("action.") and c["metric"].endswith(".queries") for c in changes)
                    and 2 * metrics.get("action.role_count.queries", 0) > metrics.get("action.queries", 0)):
                review.append("inspect_role_count_expansion")
            self.write("alert", reason="solver_work_change", changes=changes, review=review, **info)


def terminal_timing(public, head):
    """The last committed graph has no descendant to report its publication cost."""
    from scripts.v14_public_prefix import public_blob, read_public_file
    session = Path("learning/session.json")
    if not (public/session).is_file():
        return None
    version = json.loads(read_public_file(public, session)[0]).get("terminal_timing_version", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unknown terminal timing protocol")
    if not version:
        return None
    raw = read_public_file(public, "learning/terminal-timing.json")[0]
    cost = json.loads(raw)
    if not head or not isinstance(cost, dict) or cost.get("manifest") != head:
        raise ValueError("Terminal timing is not bound to the final graph")
    epoch = json.loads(public_blob(public, head))
    event, phase = epoch["event"], epoch["changes"]["phase"]
    journal = json.loads(read_public_file(public, f"learning/cognitive-journal/{event}-{phase}.json")[0])
    stages = cost.get("stages_ns")
    if not isinstance(stages, dict) or "walk_and_evidence_refs_ns" not in stages:
        raise ValueError("Missing traversal timing")
    total = cost.get("total_before_publication_ns")
    if (any(type(n) is not int or n < 0 for n in [total, cost.get("publish_and_sync_ns"), *stages.values()])
            or any(n > total for n in stages.values()) or journal["manifest"] != head
            or journal["timing"] != dict(total_before_publication_ns=total, stages_ns=stages)):
        raise ValueError("Final timing differs from the committed journal")
    return dict(sha256=hashlib.sha256(raw).hexdigest(), **cost)


class ResourceWatch:
    def __init__(self, pid, stream, *, interval, public, max_gap=None, tree_gate=None):
        self.pid, self.stream, self.interval, self.public = pid, stream, interval, public
        self.tree_gate = tree_gate
        self.start = self.last = self.progress = monotonic()
        self.previous, self.network = {}, None
        self.stamp = None
        self.changes = Changes()
        self.missing = set()
        self.next_stall = 60
        self.stop = Event()
        self.alerts = 0
        self.samples = 0
        self.max_gap = max_gap if max_gap is not None else interval * 2
        self.max_observed_gap = 0.
        self.last_success = self.start
        self.errors = self.gaps = 0
        self.checkpoint_errors = 0
        self.sampling_cpu_ns = 0
        self.sampling_wall_ns = 0
        self.failure = None
        self.activity = None
        self.activity_at = self.start
        self.peaks = {}
        self.lock = Lock()
        self.pressure = SolverPressure(public, self.write) if public is not None else None

    def checkpoints(self):
        if self.pressure is None:
            return
        try:
            self.pressure.poll()
        except (OSError, KeyError, TypeError, ValueError, ImportError) as exc:
            self.checkpoint_errors += 1
            self.write("coverage_gap", unavailable=["checkpoint"], error=str(exc))

    def write(self, kind, **data):
        row = dict(kind=kind, time_ns=time_ns(), elapsed=round(monotonic()-self.start, 3), **data)
        with self.lock:
            try:
                self.stream.write(json.dumps(row, separators=(",", ":")) + "\n")
            except OSError as exc:
                self.failure = str(exc)
                print("RESOURCE_MONITOR_ERROR", exc, file=sys.stderr, flush=True)
                self.stop.set()
                return
        if kind == "alert":
            self.alerts += 1
            print("RESOURCE_ALERT", json.dumps(row, separators=(",", ":")), file=sys.stderr, flush=True)

    def sample(self):
        io_detail = {}
        # The regression runner can start many large process trees together.
        # Serialize only their procfs walks. Queue time remains part of the
        # wall cost and the original completion-gap check stays in force.
        queued = monotonic_ns()
        with self.tree_gate if self.tree_gate is not None else nullcontext():
            if self.tree_gate is not None:
                io_detail["tree_wait_ns"] = monotonic_ns() - queued
            now = monotonic()
            gap = now - self.last
            self.last = now
            current, missing = process_tree(self.pid)
        values = process_metrics(current, self.previous, gap, io_detail=io_detail)
        self.previous = current
        ambiguous = io_scope_changes(io_detail, gap)
        if ambiguous:
            self.write("alert", reason="io_accounting_scope", interval_seconds=gap, counters_bytes=ambiguous,
                       review=["check_reaped_children_and_short_lived_tasks_before_attributing_io"])
        try:
            values["host.free_bytes"] = shutil.disk_usage(self.stream.name).free
            info = Path("/proc/meminfo").read_text().split("MemAvailable:")[1]
            values["host.available_bytes"] = int(info.split()[0])*1024
        except (OSError, IndexError, ValueError):
            missing.add("host_memory_or_disk")
        try:
            totals = network_totals()
            if self.network and gap > 0:
                for key, new, old in zip(("host.rx_bps", "host.tx_bps"), totals, self.network):
                    if new >= old:
                        values[key] = round((new-old)/gap, 2)
            self.network = totals
        except (OSError, IndexError, ValueError):
            self.network = None
            missing.add("host_network")
        try:
            values.update(gpu_metrics())
        except subprocess.TimeoutExpired:
            self.write("alert", reason="gpu_sampler_timeout", seconds=1.5)
            missing.add("host_gpu")
        except (OSError, subprocess.SubprocessError, ValueError):
            missing.add("host_gpu")
        if self.public is not None:
            self.checkpoints()
            try:
                stage = execution_tail(self.public)
                if stage is not None:
                    if self.activity != stage:
                        self.activity, self.activity_at = stage, now
                    age_ns = monotonic_ns() - stage["monotonic_ns"]
                    if age_ns < 0:
                        raise ValueError("Execution heartbeat clock differs from host monotonic clock")
                    io_detail["execution"] = dict(stage, observed_unchanged_seconds=now-self.activity_at,
                                                  activity_age_seconds=age_ns / 1e9)
            except (OSError, KeyError, ValueError, TypeError):
                missing.add("execution_heartbeat")
            # Observe only publication markers. No private game data or process arguments.
            stamp = []
            for file in ("events.jsonl", "learning/cognitive-current.json"):
                try:
                    stamp.append((self.public/file).lstat().st_mtime_ns)
                except FileNotFoundError:
                    stamp.append(None)
            if self.stamp != stamp:
                self.progress, self.next_stall, self.stamp = now, 60, stamp
            if now-self.progress >= self.next_stall:
                self.write("alert", reason="no_new_receipt_or_checkpoint", seconds=now-self.progress,
                           execution=io_detail.get("execution"), monitor_alive=True)
                self.next_stall *= 2
        for key, value in values.items():
            self.peaks[key] = max(value, self.peaks.get(key, value))
        self.write("sample", interval_seconds=gap, processes=len(current), missing=sorted(missing),
                   io_accounting=io_detail, values=values)
        if self.failure is None:
            self.samples += 1
            self.check_gap(monotonic())
        if missing - self.missing:
            self.write("coverage_gap", unavailable=sorted(missing-self.missing))
        self.missing = missing
        alerts = self.changes.observe(values)
        if alerts:
            self.write("alert", reason="resource_change", changes=alerts, review=review_targets(alerts),
                       manifest=self.pressure.head if self.pressure else None)

    def check_gap(self, now):
        gap = now - self.last_success
        self.max_observed_gap = max(gap, self.max_observed_gap)
        if gap > self.max_gap:
            self.gaps += 1
            self.write("alert", reason="sampling_gap", seconds=gap)
        self.last_success = now

    def health(self):
        age = monotonic() - self.last_success
        return dict(samples=self.samples, errors=self.errors, checkpoint_errors=self.checkpoint_errors,
                    gaps=self.gaps, age_seconds=age,
                    max_observed_gap=max(self.max_observed_gap, age), output_failure=self.failure,
                    status="inconclusive" if (self.failure or not self.samples or self.errors or self.gaps or self.checkpoint_errors
                                             or age > self.max_gap) else "observed")

    def run(self):
        while not self.stop.is_set():
            start = monotonic()
            cpu, wall = thread_time_ns(), monotonic_ns()
            try:
                self.sample()
            except Exception as exc:
                print("RESOURCE_MONITOR_ERROR", type(exc).__name__, str(exc), file=sys.stderr, flush=True)
                self.errors += 1
                self.write("coverage_gap", unavailable=["sampler"], error=type(exc).__name__, detail=str(exc))
            self.sampling_cpu_ns += thread_time_ns() - cpu
            self.sampling_wall_ns += monotonic_ns() - wall
            self.stop.wait(max(0, self.interval - (monotonic()-start)))


@contextmanager
def watch_resources(directory, pid, role, *, public=None, interval=2.0, max_gap=None, tree_gate=None):
    """Keep telemetry out of solver inputs. A missing sensor must not stop the child."""
    path = Path(directory) / f"resources-{role}-{uuid4().hex}.jsonl"
    try:
        path.parent.mkdir(exist_ok=True)
        stream = path.open("x", encoding="utf-8", buffering=1)
    except OSError as exc:
        print("RESOURCE_MONITOR_ERROR", exc, file=sys.stderr, flush=True)
        yield None
        return
    with stream:
        watch = ResourceWatch(pid, stream, interval=interval, public=public, max_gap=max_gap, tree_gate=tree_gate)
        watch.write("start", version=3, root=pid, role=role, interval=interval, platform=sys.platform,
                    max_gap_seconds=watch.max_gap,
                    tree_io_scope="common task IDs and start ticks only, excluding inherited child I/O",
                    host_scope="all devices and interfaces including loopback", floors=FLOORS)
        thread = Thread(target=watch.run, name="resource-watch", daemon=True)
        thread.start()
        try:
            yield watch
        finally:
            watch.stop.set()
            thread.join()
            cpu, wall = thread_time_ns(), monotonic_ns()
            watch.checkpoints()
            head = watch.pressure.head if watch.pressure else None
            timing = None
            if public is not None and head:
                try:
                    timing = terminal_timing(public, head)
                except (OSError, KeyError, TypeError, ValueError, ImportError) as exc:
                    watch.checkpoint_errors += 1
                    watch.write("coverage_gap", unavailable=["terminal_timing"], error=str(exc))
            watch.write("end", terminal_timing=timing, sampling_cpu_ns=watch.sampling_cpu_ns,
                        sampling_wall_ns=watch.sampling_wall_ns, closing_cpu_ns=thread_time_ns()-cpu,
                        closing_wall_ns=monotonic_ns()-wall, samples=watch.samples, alerts=watch.alerts, peaks=watch.peaks,
                        coverage=watch.health(), unsealed_timing=head if timing is None else None)
