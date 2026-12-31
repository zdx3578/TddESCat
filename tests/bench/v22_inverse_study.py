"""同一批事前签发的终值上比较原色、生成程序、条件修订和再验证修订。"""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gzip
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v21_capture_identity import ROOT, file_digest
from scripts.v21_collect import save
from scripts.v22_operational import digest, require
from tests.bench import v22_inverse_calls as calls
from tests.bench import v22_inverse_reads as inv
from tests.bench.v22_inverse_calls import ARMS, before_calls, measure, settle
from tests.bench import v22_terminal_archive as long
from tests.bench.v22_gain_tasks import population
from tests.bench.v22_task_cut import archive

def load(path):
    return json.loads(path.read_bytes())


def record(stream, body):
    print(json.dumps(body, separators=(",", ":")), file=stream)


def replay(game, source, actions, log, positions, native, prior_inputs, length):
    archive_counts, unique, by_action, by_ports = Counter(), Counter(), defaultdict(Counter), defaultdict(Counter)
    history, readers, previous, prior, before = inv.Reads(), {}, None, None, None
    cost = Counter()
    for i, item in enumerate(actions):
        event, cmd = digest([source, i]), item["action"]
        if not cmd[0]:
            history, previous, before = inv.Reads(), None, event
            prior = item["response"]["frame"][-1]
            picture = inv.Picture(prior)
            record(native, dict(op="start", game=game, frame=prior))
            continue
        entry = next(log)
        plan = entry["issue"]["plan"]
        require(plan["before"] == before and plan["command"] == cmd and plan["sequence"] == i,
                "different pre-action projection")
        targets, origins = before_calls(plan, readers, prior, cmd, previous)
        key = (picture.seal, *cmd)
        unique_input = key not in prior_inputs
        prior_inputs.add(key)
        query = bool(targets)
        if query:
            start = perf_counter_ns()
            packet = history.freeze(cmd, picture, targets)
            cost["freeze_ns"] += perf_counter_ns()-start
            start = perf_counter_ns()
            history.verify(packet, cmd, picture, targets)
            cost["cold_check_ns"] += perf_counter_ns()-start
        else:
            packet = dict(answers=[])
        record(native, dict(op="issue", command=cmd, targets=targets))
        # Only now open the corresponding reply. A transition boundary
        # cannot provide new training rows or a counterfactual observation.
        close = entry["closed"]
        receipt = close["receipt"]
        continuous = close["boundary"] == "continuous"
        after = item["response"]["frame"][-1]
        next_picture = inv.Picture(after)
        require(entry["event"] == receipt["event"] == event and plan["seal"] == receipt["seal"]
                and (not continuous or (picture.shape == next_picture.shape and cmd[0] != 7)),
                "wrong issue, answer or segment")
        facts = settle(receipt, origins, packet, prior, after, continuous)
        expected = entry["checked"]
        check = Counter()
        measure(check, facts)
        require(all(check[k] == expected.get(k, 0) for k in ("improved", "regressed"))
                and check["compared"] == expected.get("role_terminal", 0), "changed paid denominator")
        counts = Counter(check)
        counts["proposed"] = len(targets)
        counts["unresolved"] = len(targets)-len(facts)
        archive_counts.update(counts)
        by_action[cmd[0]].update(counts)
        if unique_input:
            unique.update(counts)
        for f in facts:
            by_ports[str(f["ports"])].update(points=1, improved=int(f["values"][0] != f["actual"] == f["values"][1]),
                                            regressed=int(f["values"][0] == f["actual"] != f["values"][1]))
        record(positions, dict(game=game, step=archive_counts["events"], before=before, event=event, command=cmd,
                               original=plan["seal"], first=unique_input, boundary=close["boundary"],
                               packet=packet if query else None, facts=facts))
        unpaid = sorted(n for u in receipt["uses"] if u["purpose"] == "terminal" and u["method"]
                        and u["status"] == "unknown" for n in u["members"])
        record(native, dict(op="close", frame=after, event=event, continuous=continuous, unpaid=unpaid))
        for repair in receipt["repairs"]:
            if repair["purpose"] == "terminal" and repair["method"]:
                readers[repair["id"]] = repair
        if continuous:
            history.observe(cmd, event, picture, next_picture)
        else:
            history = inv.Reads()
        before, previous, prior, picture = event, cmd if continuous else None, after, next_picture
    require(archive_counts["events"] == length, "wrong horizon")
    return dict(totals=archive_counts, first=unique, commands=by_action, ports=by_ports, cost=cost)


def verify_short(directory):
    pop = population()
    folder = directory/"revisions"
    status = load(directory/"status.json")
    report = load(folder/"report.json")
    require(status["stage"] == "methods" and status["complete"] and pop == load(directory/"population.json")
            and status["summary"]["observed_revisions"]["report"] == file_digest(folder/"report.json")
            and report["method_protocol"] == long.PROTOCOL and report["trace"] == file_digest(folder/"review.jsonl.gz"),
            "detached short methods population")
    return pop["captures"], report


def run(directory, output, *, archive_root=None, reference=None):
    extended = archive_root is not None
    require(extended == (reference is not None) and not output.is_relative_to(ROOT), "use a new external directory")
    seen = set()
    if extended:
        samples = long.population(archive_root)
        earlier, _ = verify_short(reference)
        for game, src in sorted(earlier.items()):
            prior = None
            for item in archive(game, src):
                if item["action"][0]:
                    seen.add((prior, *item["action"]))
                prior = inv.Picture(item["response"]["frame"][-1]).seal
        reg = load(directory/"registration.json")
        summary = load(directory/"summary.json")
        require(reg["scope"] == "long_method_diagnostic" and reg["reviewer"] == long.reviewer()
                and reg["review"] == long.REVIEW and samples == reg["captures"]
                and reg["native_protocol"] == long.PROTOCOL
                and reg["horizon"] == long.HORIZON and summary["games"].keys() == samples.keys()
                and summary["registration"] == file_digest(directory/"registration.json"), "unsealed long run")
    else:
        samples, report = verify_short(directory)
    horizon = long.HORIZON if extended else 50
    output.mkdir(parents=True, exist_ok=False)
    files = ("receipts.jsonl.gz", "native.jsonl.gz")
    save(output/"frozen.json", dict(horizon=horizon, sources=samples, arms=ARMS, initial_inputs=len(seen),
                                   reviewed=file_digest(directory/"summary.json") if extended else None,
                                   exclusions=sorted(seen),
                                   code={f.name: file_digest(f) for f in (Path(__file__), Path(inv.__file__), Path(calls.__file__))},
                                   scope="issued_terminal_sites", control=False, formal_acceptance=False))
    seal = file_digest(output/"frozen.json")
    games = {}
    with ExitStack() as stack:
        records, native = [stack.enter_context(gzip.open(output/name, "xt", encoding="utf-8")) for name in files]
        if not extended:
            log = map(json.loads, stack.enter_context(gzip.open(directory/"revisions/review.jsonl.gz")))
        for game, source in sorted(samples.items()):
            if extended:
                path = directory/(game+".json")
                evidence = load(path)
                trace = directory/(game+".jsonl.gz")
                require(summary["games"][game] == file_digest(path) and evidence["registration"] == summary["registration"]
                        and evidence["source"] == source and evidence["trace"] == file_digest(trace), "unbound long trace")
                log = map(json.loads, stack.enter_context(gzip.open(trace)))
                actions = long.inputs(archive_root, game, source)
            else:
                actions = archive(game, source)
            result = replay(game, source, actions, log, records, native, seen, horizon)
            games[game] = result
            if extended:
                require(next(log, None) is None, "extra long receipts")
            reference_counts = evidence["cases"] if extended else report["metrics"]["games"][game]
            for key in ("improved", "regressed"):
                require(result["totals"][key] == reference_counts[key], "wrong historical outcomes")
        require(next(log, None) is None, "extra archived receipts")
    totals = {}
    for field in ("totals", "first", "cost"):
        counter = Counter()
        for item in games.values():
            counter.update(item[field])
        totals[field] = dict(counter)
    require(file_digest(output/"frozen.json") == seal, "changed commitments")
    save(output/"summary.json", dict(**totals, registration=seal, games=games,
                                     outputs={name: file_digest(output/name) for name in files}))
    print(horizon, len(samples), totals["totals"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("directory", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--archive", type=Path)
    p.add_argument("--reference", type=Path)
    args = p.parse_args()
    run(args.directory, args.output.resolve(), archive_root=args.archive, reference=args.reference)
