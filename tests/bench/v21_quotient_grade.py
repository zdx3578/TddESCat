"""Read new intervention receipts independently and compare every old physical control."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path
import resource
import time

from tests.bench import v21_competing_grade as old
from tests.bench import v21_control_cap_inputs as inputs
from tests.bench import v21_quotient_dispatch as dispatch
from tests.bench import v21_quotient_readback as readback
from tests.bench.v21_quotient_check import runtime
from tests.bench.v21_quotient_freeze import SCHEMA
from tests.bench.v21_unseen_protocol import digest, require, save


def header(args):
    main = inputs.read(args.sdk/"start.json")
    end = inputs.read(args.sdk/"finish.json")
    require(end["start"] == digest(args.sdk/"start.json")
            and end["ledger"] == digest(args.sdk/"actual.jsonl.gz"), "changed interventions")
    evidence, policies, tables, jobs = dispatch.gated(
        args.previous, args.frozen, args.verified, main["verified"])
    require(main["schema"] == SCHEMA and main["mode"] == "offline" and main["source"] == runtime()
            and main["helper"] == digest(args.project/"scripts/v21_adjacent_interventions.py")
            and main["agenda"] == evidence["files"]["agenda.jsonl.gz"]
            and main["origin"] == evidence["origin"]
            and main["frozen"] == digest(args.frozen/"frozen.json"), "changed sources or intervention list")
    return evidence, policies, tables, jobs, end


def previous_results(root, checked):
    """Only the grader opens previous answers and only after the new SDK ledger has closed."""
    summary = inputs.read(root/"audit/summary.json")
    require(summary["source"] == digest(Path(old.__file__)) and summary["checked"] == checked
            and summary["ledger"] == digest(root/"sdk/actual.jsonl.gz") and
            all(summary["files"][f] == digest(root/"audit"/f) for f in ("sessions.jsonl.gz", "paths.jsonl.gz")),
            "unbound old comparisons")
    samples = {}
    for r in inputs.records(root/"sdk/actual.jsonl.gz"):
        if r["kind"] == "sample":
            samples[r["sample"]] = r["digest"]
    return samples, inputs.records(root/"audit/sessions.jsonl.gz"), inputs.records(root/"audit/paths.jsonl.gz")


def supplemental(counts, windows, events):
    counts["decisions"] += len(events)
    for action in events:
        counts["decision_"+action["decision"]] += 1
    evaluated = [w for w in windows if w["phase"] != "boundary_later"]
    counts["revised"] += any(w["decision"] == "projected" for w in events)
    counts["full_guard_conflict"] += any(w.get("guard") == "mismatch" for w in evaluated)
    for w in evaluated:
        for field in ("references", "uniform", "exterior", "balanced"):
            if w[field] is not None:
                counts[field+"_checked"] += 1
                counts[field+"_missed"] += not w[field]
        if "eligibility" in w:
            counts["eligible_"+w["eligibility"]] += 1


def views(series, status, label):
    for population in (series, "combined", *(("four",) if series in inputs.SERIES[:-1] else ())):
        for key in ("all", label, status):
            yield f"{population}.{key}"


def grade(args):
    start = time.perf_counter_ns()
    evidence, policies, certification, jobs, end = header(args)
    args.output.mkdir(parents=True)
    args.workspace.mkdir(parents=True)
    files, actual = inputs.histories(args.project, args.evidence, evidence["origin"]["game"], args.workspace)
    require(actual == evidence["origin"], "wrong historical tape")
    old_samples, old_sessions, old_paths = previous_results(args.previous, evidence["previous"])
    all_rows = list(inputs.records(args.previous/"frozen/opportunities.jsonl.gz"))
    issues = {(r["series"], r["index"]): r for r in all_rows if r.get("plan")}
    ledger = old.Ledger(files, args.sdk)
    branches = defaultdict(dict)
    totals = Counter()
    checks = Counter()
    missing = set()
    with inputs.writer(args.output/"sessions.jsonl.gz") as write:
        for i, job in enumerate(jobs, 1):
            packet = policies[job["contract"]]
            new = job["labels"] == ["quotient"]
            if new:
                actions = readback.Commands(job, packet, certification[job["contract"]], ledger)
            elif job["commands"] is None:
                actions = old.Commands(job, packet, ledger)
            else:
                actions = job["commands"]
            require(len(actions) == job["budget"], "changed budget")
            session = ledger.session(dict(job, commands=actions))
            audit = actions.complete(session) if new else None
            pair = job["series"], job["index"]
            require(issues[pair]["contract"] == job["contract"] and issues[pair]["prefix"] == job["prefix"],
                    "changed comparison")
            for label in job["labels"]:
                require(label not in branches[pair], "duplicate experiment")
                branches[pair][label] = job, session, audit
            for row in job["skipped"]:
                missing.add((*pair, row["width"], row["reason"]))
            row = dict(id=job["id"], labels=job["labels"], samples=session["samples"], stop=session["stop"])
            if not new:
                previous = next(old_sessions)
                require(dict(previous, samples=row["samples"]) == row and
                        [old_samples[j] for j in previous["samples"]] ==
                        [sample.signature() for sample in session["replies"]], "old physical control changed")
                checks.update(sessions=1, branch_receipts=len(session["replies"]))
            write(row)
            for group in ("all", "quotient" if new else "old"):
                totals[group+"_sessions"] += 1
                totals[group+"_budget"] += job["budget"]
                totals[group+"_issued"] += len(session["replies"])
                totals[group+"_prefix"] += job["index"]+1
                totals[group+"_stop_"+session["stop"]] += 1
            if i % 500 == 0:
                print(i, dict(ledger.counts), flush=True)
    comparisons = ledger.finish(end)
    require(not comparisons["divergent_returns"] and set(branches) == issues.keys()
            and next(old_sessions, None) is None and totals["quotient_sessions"] == len(issues),
            "split or incomplete comparisons")
    metrics = defaultdict(Counter)
    pairs = defaultdict(Counter)
    distinct = defaultdict(set)
    prefixes = defaultdict(set)
    with inputs.writer(args.output/"paths.jsonl.gz") as write:
        for pair, table in branches.items():
            original = issues[pair]
            packet = policies[original["contract"]]
            label = "repeated" if original["repeated"] else "prior"
            scopes = list(views(pair[0], packet["status"], label))
            outcomes = {}
            for arm, node in (("previous", packet["incumbent"]), ("preferred", packet["incumbent"]),
                              ("uniform", packet["uniform"]), ("feedback", packet["selected"]),
                              ("quotient", packet["selected"])):
                if arm == "previous" and not original["previous"] or node["kind"] == "unresolved":
                    require(arm not in table, "unsupported arm")
                    continue
                job, session, audit = table[arm]
                if arm == "quotient":
                    data, windows, events = audit
                else:
                    data, windows = old.grade_path(packet, session, node)
                    events = []
                totals_arm = old.count_path(data, windows, job["budget"])
                if arm == "quotient":
                    supplemental(totals_arm, windows, events)
                commands = [s.command for s in session["replies"]]
                outcomes[arm] = data, commands
                control = table.get(f'historical.{job["budget"]}')
                historical = None
                if control:
                    historical = old.grade_path(packet, control[1])[0]
                    a, b = data["progress"] > 0, historical["progress"] > 0
                    totals_arm["paired"] += 1
                    totals_arm["both" if a and b else "policy_only" if a else "history_only" if b else "neither"] += 1
                else:
                    totals_arm["missing"] += 1
                for group in scopes:
                    title = group+"."+arm
                    metrics[title].update(totals_arm)
                    prefixes[title].add(original["prefix"])
                    distinct[title].add((packet["reference"], inputs.stamp(packet["question"]), inputs.stamp(commands)))
                record = dict(series=pair[0], index=pair[1], prefix=original["prefix"], previous=original["previous"],
                              repeated=original["repeated"], contract=original["contract"], arm=arm,
                              status=packet["status"], session=job["id"], budget=job["budget"], commands=commands,
                              actual=data, windows=windows, historical=historical)
                if arm == "quotient":
                    record["decisions"] = events
                else:
                    require(record == next(old_paths), "previous metrics differ in the new physical comparison")
                    checks["old_paths"] += 1
                write(record)
            for name in ("previous", "preferred", "uniform", "feedback"):
                if name not in outcomes:
                    continue
                a, first = outcomes[name]
                b, second = outcomes["quotient"]
                for group in scopes:
                    old.compare(pairs[group+"."+name+".quotient"], a, b, first, second)
    require(next(old_paths, None) is None, "missing previous result")
    for key in metrics:
        metrics[key]["distinct_frame_question_executed"] = len(distinct[key])
        metrics[key]["distinct_prefixes"] = len(prefixes[key])
    pool = Counter(r["series"]+"."+r["status"] for r in all_rows)
    save(args.output/"summary.json", dict(
        schema=SCHEMA, sources={p.name: digest(p) for p in (Path(__file__), Path(readback.__file__))},
        checked=digest(args.verified), ledger=end["ledger"], old=digest(args.previous/"audit/summary.json"),
        files={f: digest(args.output/f) for f in ("paths.jsonl.gz", "sessions.jsonl.gz")},
        physical=totals, usage=end["counts"], observed=comparisons, prior_controls=checks, opportunities=pool,
        metrics=metrics, pairs=pairs, missing=Counter(x[-1] for x in missing)))
    save(args.output/"resources.json", dict(elapsed_ns=time.perf_counter_ns()-start,
                                           rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
    print(digest(args.output/"summary.json"), totals, checks, comparisons, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("project", "evidence", "previous", "frozen", "verified", "sdk", "workspace", "output"):
        parser.add_argument(field, type=Path)
    grade(parser.parse_args())
