"""Read one public dispatch snapshot. Keep failed collections, paid prefixes and unstarted work separate."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
import re
import sys

if __name__ == "__main__":
    ROOT = Path(__file__).resolve().parents[1]
    sys.path[:0] = [str(ROOT), str(ROOT/"scripts"), str(ROOT/"python/src")]

from scripts import v22_window_chain as windows
from scripts.v14_public_prefix import ordered_event_paths, public_blob, read_public_file
from scripts.v14_public_validation import diagnostic_report_path, read_diagnostic_report
from scripts.v19_reflection_audit import sampling
from scripts.v21_capture_identity import STAGES, original_case, require_original
from scripts.v21_collect import arguments
from scripts.v22_acceptance import admission_limit
from scripts.v22_capabilities import ROOT as SOURCE, require
from scripts.v22_chain_review import fields, read, write
from scripts.v22_health import identity
from tests.bench.v18_checkpoint_costs import (JOURNAL, PHASES, ROOT as HEAD, checked_cursor_clock, checked_pages,
                                             measured_time, natural, public_cursor_clock)


def admissions(record, jobs, policy, games):
    """Replay actual release decisions. The queue may still contain jobs with no start record."""
    require(type(record["version"]) is int and record["version"] == 1 and type(record["jobs"]) is int
            and record["jobs"] == jobs and identity(record["policy"]) == identity(policy), "foreign resource policy")
    started, released, stamp = [], 0, 0
    for entry in record["decisions"]:
        active, available, limit = entry["active"], entry["available"], entry["limit"]
        require(natural(entry["time_ns"]) and entry["time_ns"] >= stamp and natural(active) and
                active < jobs and natural(available) and natural(limit) and
                limit == admission_limit(policy, available, jobs), "wrong native admission")
        stamp = entry["time_ns"]
        finished = len(started)-active
        count = max(0, limit-active)
        require(finished >= released and entry["start"] == games[len(started):len(started)+count],
                "changed dispatch population")
        started.extend(entry["start"])
        released = finished
    done = record["completed"]
    require(len(set(done)) == len(done) >= released and set(done) <= set(started), "unbound completion")
    return started, done


def stage_samples(folder, stage, command):
    paths = list(folder.glob(f"resources-{stage}-*.jsonl"))
    if not paths:
        return dict(reliable=False, reason="no_resource_ledger")
    require(len(paths) == 1 and re.fullmatch(f"resources-{stage}-[0-9a-f]{{32}}.jsonl", paths[0].name),
            "ambiguous stage sampler")
    raw = read_public_file(folder, paths[0].name)[0]
    seal = sha256(raw).hexdigest()
    if not raw or not raw.endswith(b"\n"):
        return dict(reliable=False, reason="incomplete_resource_ledger", sha256=seal)
    rows = [json.loads(line, object_pairs_hook=fields) for line in raw.splitlines()]
    if rows[0]["kind"] != "start" or rows[-1]["kind"] != "end":
        return dict(reliable=False, reason="unsealed_resource_ledger", sha256=seal)
    last = 0
    require(all(row["kind"] not in ("start", "end") for row in rows[1:-1]), "restarted stage sampler")
    for row in rows:
        require(type(row["elapsed"]) in (int, float) and isfinite(row["elapsed"]) and row["elapsed"] >= last
                and natural(row["time_ns"]) and command["start_ns"] <= row["time_ns"] <= command["end_ns"],
                "displaced resource observation")
        last = row["elapsed"]
    result = sampling(rows, 4.0, role=stage)
    return dict(result, sha256=seal, coverage=rows[-1]["coverage"])


def stage_commands(folder, row, launch, public):
    result, previous = {}, 0
    require(list(row["stages"]) == list(STAGES[:len(row["stages"])]), "reordered capture phases")
    for stage, code in row["stages"].items():
        stamp, command = read(folder, stage+".command.json")
        begin, end = command["start_ns"], command["end_ns"]
        expected = arguments(stage, row["game"], Path(row["capture"]), folder, bundle=launch["bundle"], public=public,
                             limit=launch["budget"], agent=Path(launch["build_root"])/"config/v21_common_public25.toml",
                             seal=launch)
        require(natural(begin) and natural(end) and previous <= begin < end and
                type(code) is type(command["returncode"]) is int and code == command["returncode"]
                and command["argv"] == expected, "changed phase invocation or exit code")
        previous = end
        raw = read_public_file(folder, stage+".log")[0]
        tail = raw.rstrip().rsplit(b"\n", 1)[-1] if code else b""
        result[stage] = dict(returncode=code, command=stamp, log=sha256(raw).hexdigest(), elapsed_ns=end-begin,
                             failure_tail=tail[:500].decode(errors="replace") if tail else None,
                             resources=stage_samples(folder, stage, command))
    return result


def cursor_kind(record, prior):
    def owner(item):
        work = (item or {}).get("knowledge_release", {}).get("pending", {}).get("open_construction")
        return None if work is None else work["cursors"]

    marker = owner(record)
    if marker is None:
        return "absent"
    if isinstance(marker, list):
        return "inline"
    require(isinstance(marker, dict), "unknown construction cursor")
    return "reuse" if marker == owner(prior) else "write"


def clock_reading(entry, ref, seal, replaced, record, prior, contract):
    """A failed cost is retained as evidence of refusal. Its elapsed value cannot earn measured credit."""
    kind = cursor_kind(record, prior)
    try:
        timer, gap = measured_time(entry, ref, seal, superseded=replaced)
        checked_cursor_clock(timer, record, prior, contract)
    except ValueError as failure:
        raw = entry["timing"] if entry and entry["manifest"] == ref and entry.get("timing") else seal
        total = raw.get("total_before_publication_ns") if raw else None
        costs = raw.get("stages_ns") if raw else None
        excess = None
        if natural(total) and isinstance(costs, dict) and all(natural(v) for v in costs.values()):
            excess = max(0, sum(costs.values()) - total)
        return dict(status="rejected", reason=str(failure), excess_lower_bound_ns=excess, cursor=kind)
    if gap:
        return dict(status="unmeasured", reason=gap, cursor=kind)
    return dict(status="measured", before_ns=timer["total_before_publication_ns"],
                sync_ns=timer.get("publish_and_sync_ns"), cursor=kind)


def checkpoint_review(public):
    """Check only immutable ancestors of this head. Superseded journal slots may be timed by a child."""
    pointer = read_public_file(public, HEAD)[0]
    current = head = json.loads(pointer, object_pairs_hook=fields)["manifest"]
    record = json.loads(public_blob(public, head), object_pairs_hook=fields)
    producer = {"build": record["build"]}
    events = [p.stem for p in ordered_event_paths(public)]
    require(record["event"] in events, "unconfirmed checkpoint root")
    position = events.index(record["event"])
    unlinked = events[position+1:]

    @lru_cache(maxsize=1)
    def contract():
        return public_cursor_clock(public, producer)

    seen, slots, result = set(), set(), []
    child = None
    while current:
        event, phase = record["event"], record["changes"]["phase"]
        require(current not in seen and phase in PHASES and record["schema_version"] == 3 and
                identity(producer["build"]) == identity(record["build"]), "changed checkpoint ancestry")
        seen.add(current)
        source = json.loads(read_public_file(public, f"events/{event}.json")[0], object_pairs_hook=fields)
        require(position >= 0 and source["event_id"] == events[position] == event and
                source["response_blob"] == record["response"] and
                source["sequence"] == record["sequence"], "detached checkpoint response")
        ancestor = record["parent"]
        prior = None if ancestor is None else json.loads(public_blob(public, ancestor), object_pairs_hook=fields)
        require(prior["event"] in (source["before_ref"], event) if prior else
                source["before_ref"] is None and record.get("parent_timing") is None, "detached checkpoint parent")
        if prior is None or prior["event"] != event:
            position -= 1
        pages = checked_pages(record["graph"], record["changes"], prior and prior["graph"])
        slot = JOURNAL / f"{event}-{phase}.json"
        try:
            raw = read_public_file(public, slot)[0]
            journal, stamp = json.loads(raw, object_pairs_hook=fields), sha256(raw).hexdigest()
        except FileNotFoundError:
            journal, stamp = None, None
        seal = (child or {}).get("parent_timing")
        status = clock_reading(journal, current, seal, slot in slots, record, prior, contract)
        result.append(dict(status, event=event, phase=phase, manifest=current, journal=stamp, pages=pages,
                           successor_seal=seal is not None, superseded=slot in slots))
        slots.add(slot)
        current, child, record = ancestor, record, prior
    require(position == -1 and read_public_file(public, HEAD)[0] == pointer, "incomplete or changed checkpoint root")
    statuses = Counter(item["status"] for item in result)
    groups = Counter((item["cursor"], item["status"]) for item in result)
    return dict(head=head, count=len(result), counts=statuses, slots=len(slots), unlinked_events=unlinked,
                writes={key: {kind: groups[key, kind] for kind in statuses} for key, _ in groups},
                missing_sync=sum(item["status"] != "measured" or item["sync_ns"] is None for item in result),
                refused_excess_lower_bound_ns=sum(item.get("excess_lower_bound_ns") or 0 for item in result),
                first_failure=next((r["manifest"] for r in reversed(result) if r["status"] == "rejected"), None),
                scope="reachable_page_directories_and_times", checkpoints=result[::-1])


def paid_prefix(public, destination, launch, count):
    """Reopen decisions and step diagnoses only. No batch, program, checkpoint or feedback acceptance."""
    from scripts.v22_live_health import LiveHealth
    from scripts.v22_phase_contract import producer_contract, producer_projection, supervision
    from scripts.v22_prefix_review import boundary
    from scripts.v22_receipts import inspect
    from scripts.v22_step_recheck import game_reading
    from scripts.v22_step_sources import paid_reading

    pin = supervision(public)
    reg = producer_contract(pin, launch["commit"])
    projection = producer_projection(pin, launch["commit"])
    cut, waiting = boundary(public, count)
    require(cut is not None and waiting is None, "missing paid evidence")
    game = public.parent.parent.name if public.parent.name == "transport-retry" else public.parent.name
    observer = LiveHealth(public, None, game, windows.WIDTH, verify=True)
    followups = windows.Followups(observer.monitor.game, launch)
    details, independent = [], []

    class RawSteps:
        def check(self, event, decision, check, prior, data, ledger):
            sample = observer.consume(event, decision, prior, data)
            if decision is not None:
                detail = followups.read(ledger.rows[-1], sample)
                require(detail["event"] == event["event_id"] and detail["response"] == event["response_blob"]
                        and detail["chain"] == observer.chain, "detached diagnostic")
                independent.append(paid_reading(event, decision, check, prior, data, ledger.rows[-1], sample))
                details.append(detail)

    summary = inspect(public, destination, partial=True, require_projections=True, require_native=True,
                      health_review=RawSteps(), strict_regions=reg, strict_projection=projection)
    live = observer.snapshot(final=True)
    require(live["steps"] == count == summary["actions"] == len(details) and summary["partial"] is True
            and cut == (count+summary["resets"], live["last_receipt"])
            and live["pending"] == sorted(followups.pending), "wrong paid prefix or unresolved signals")
    readings = followups.close(dict(live, actions=live["steps"]))
    _, rows = read(destination, "steps.json")
    _, trace = read(destination, "timing.json")
    windows.lifecycle.original_timing(public, trace, preview=False)
    panels, clocks = windows.physical_windows(rows, summary, trace)
    for panel in panels:
        last = details[panel["last"]-1]
        panel.update(open_signals=last["open_signals"], open_bindings=last["open_bindings"])
    return dict(status="partial", formal_acceptance=False, count=count, chain=live["chain"], clocks=clocks,
                windows=panels, observations=details, activity=readings, coverage="decisions_and_step_diagnoses",
                step_recheck=game_reading(game, independent),
                predictions=windows.prediction_contrasts(rows, summary), receipt_evidence=summary["receipt_evidence"])


def classification(status):
    """An audited exit alone is insufficient. The collector may subsequently fail independent review."""
    problems = {k: v.splitlines()[-1] for k, v in status.items() if k.endswith("_error")}
    codes = status["stages"]
    require(status["status"] in ("failed", "unsealed", "audited") and all(type(n) is int for n in codes.values()),
            "unfinished worker listed as completed")
    if status["status"] != "audited" or problems or any(codes.values()) or "failure" in status:
        return "failed", problems
    require(set(codes) == set(STAGES) and all(k in status for k in
            ("original", "receipts", "reflection", "review_latency")), "incomplete audited case")
    return "awaiting_batch_review", problems


def charges(attempts, budget):
    names = [a["attempt"] for a in attempts]
    require(names in ([], ["initial"], ["initial", "transport-retry"]), "unexpected attempt order")
    if not attempts or any(a[k] is None for a in attempts for k in ("charged_actions", "resets", "unconfirmed")):
        return dict(charged=None, resets=None, unconfirmed=None, over_budget=None)
    require(all(natural(a[k]) for a in attempts for k in ("charged_actions", "resets", "unconfirmed", "commands"))
            and all(a["unconfirmed"] <= a["charged_actions"] + a["resets"] <= a["commands"] for a in attempts),
            "unknown or excessive payments")
    charged = sum(a["charged_actions"] for a in attempts)
    return dict(charged=charged, resets=sum(a["resets"] for a in attempts),
                unconfirmed=sum(a["unconfirmed"] for a in attempts), over_budget=charged > budget)


def finished_case(root, game, launch, output, *, clocks, replay):
    from scripts.v21_capture_identity import attempt_ledger

    folder, capture = root/"checks"/game, root/"captures"/game
    seal, row = read(folder, "status.json")
    require(row["game"] == game and row["budget"] == launch["budget"] and row["capture"] == str(capture)
            and capture.resolve() == capture, "foreign case or horizon")
    outcome, problems = classification(row)
    bound = "original" in row
    original, run = {}, None
    if bound:
        report = read_diagnostic_report(capture) if diagnostic_report_path(capture).is_file() else None
        original = original_case(capture, game, launch, report=report)
        require(identity(row["original"]) == identity(original), "different original collection")
        attempts = original["attempts"]
        run = None if not report else report.get("environment_run")
    else:
        require(outcome == "failed", "missing original")
        attempts = attempt_ledger(capture, game)
        if "observed_attempts" in row:
            require(identity(row["observed_attempts"]) == identity(attempts), "changed observed payments")
    payments = charges(attempts, launch["budget"])
    if outcome == "awaiting_batch_review":
        require_original(original, game, launch["budget"], row)
    selected = original.get("selected")
    public = capture/game/("" if selected == "initial" else "transport-retry")/"public" if selected else None
    if public:
        require(public.resolve(strict=True) == public and row["public"] == str(public)
                and row["commit"] == launch["commit"] and attempts[-1]["selected"] is True,
                "foreign public attempt")
    checks = stage_commands(folder, row, launch, public)
    data = dict(game=game, result=outcome, status=seal, errors=problems, failure=row.get("failure"), phases=checks,
                bound=bound, original_status=(original.get("origin") or {}).get("status"),
                original_error=(original.get("origin") or {}).get("detail"), completed=original.get("completed"),
                attempts=attempts, **payments, checkpoint_review=None, paid_prefix=None)
    if run:
        data["runtime"] = {k: run.get(k) for k in ("capture_exit", "worker_exit", "replay_exit", "state",
                                                     "actions", "confirmed_actions", "resets", "peak_levels")}
    if clocks and public and (public/HEAD).is_file():
        report = checkpoint_review(public)
        rows = report.pop("checkpoints")
        report["entries"] = write(output, game+"-checkpoints.json", rows)
        data["checkpoint_review"] = report
    if replay:
        require(outcome == "failed" and public and natural(payments["charged"]) and payments["unconfirmed"] == 0,
                "only selected failed attempts with confirmed commands can receive a partial review")
        target = output/(game+"-partial")
        detail = paid_prefix(public, target, launch, attempts[-1]["charged_actions"])
        data["paid_prefix"] = dict(sha256=write(target, "partial-review.json", detail), count=detail["count"],
                                   chain=detail["chain"], formal_acceptance=False)
    read(folder, "status.json", seal)
    return data


def summary(games, started, done, rows):
    require(len(games) == len(set(games)) and [row["game"] for row in rows] == done, "changed dispatch results")
    failed = [row["game"] for row in rows if row["result"] == "failed"]
    sealed = [row["game"] for row in rows if row["result"] == "awaiting_batch_review"]
    require(len(failed)+len(sealed) == len(done), "missing completion disposition")
    unknown = [row["game"] for row in rows if row["charged"] is None]
    return dict(failed=failed, awaiting_batch_review=sealed, dispatched_pending=[g for g in started if g not in done],
                undispatched=[g for g in games if g not in started], unknown_charges=unknown,
                known_completed_worker_charges=sum(row["charged"] for row in rows if row["charged"] is not None),
                known_unconfirmed=sum(row["unconfirmed"] for row in rows if row["unconfirmed"] is not None),
                over_budget=[r["game"] for r in rows if r["over_budget"]])


def review(root, build, output, *, clocks=False, replay=()):
    root = root.resolve(strict=True)
    output = output.resolve()
    launch, scope = windows.case_launch(root, build)
    require(not output.exists() and not any(output.is_relative_to(p) for p in
            (root, SOURCE, Path(launch["build_root"]), Path(launch["bundle"]))), "output is not independent")
    sampled = {}
    for name, required in (("status.json", scope["status"]), ("checks/dispatch.json", None)):
        content = read_public_file(root, name)[0]
        require(required is None or sha256(content).hexdigest() == required, "stage changed during opening")
        sampled[name] = content
    raw = sampled["checks/dispatch.json"]
    stamp, record = sha256(raw).hexdigest(), json.loads(raw, object_pairs_hook=fields)
    _, config = read(root, "manifest.json", scope["manifest"])
    games = order = launch["games"]
    if (root/"checks/schedule.json").exists():
        scope["schedule"], schedule = read(root, "checks/schedule.json")
        times = schedule["elapsed_ns"]
        order = sorted(games, key=lambda g: -times[g])
        require(schedule["policy"] == "longest_processing_time_first" and set(times) == set(games)
                and all(natural(t) and t > 0 for t in times.values()) and schedule["order"] == order, "foreign schedule")
    started, done = admissions(record, scope["workers"], config["config"]["resources"], order)
    require(scope["complete"] is not True or set(done) == set(games), "missing completed workers")
    require(len(set(replay)) == len(replay) and set(replay) <= set(done), "unknown or pending case for replay")
    output.mkdir(parents=True, exist_ok=False)
    for name, content in sampled.items():
        with (output/Path(name).name).open("xb") as snapshot:
            snapshot.write(content)
    rows = [finished_case(root, game, launch, output, clocks=clocks or game in replay, replay=game in replay)
            for game in done]
    for path, seal in (("manifest.json", scope["manifest"]), ("checks/manifest.json", scope["checks"]),
                       ("captures/collection-start.json", scope["launch"])):
        read(root, path, seal)
    result = dict(scope=scope, dispatch=stamp, cases=rows, summary=summary(games, started, done, rows),
                  formal_acceptance=False, source="completed_workers_at_dispatch_snapshot")
    return dict(output=str(output), sha256=write(output, "review.json", result), summary=result["summary"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--build", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clocks", action="store_true", help="Reopen reachable checkpoint clocks of completed workers")
    parser.add_argument("--replay", action="append", default=[], metavar="GAME",
                        help="Additionally check the selected paid decisions and step diagnoses of this failed case")
    print(json.dumps(review(**vars(parser.parse_args())), sort_keys=True))


if __name__ == "__main__":
    main()
