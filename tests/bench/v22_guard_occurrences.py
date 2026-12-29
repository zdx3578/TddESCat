"""Reconstruct guard uses from sealed dispatches, separately by source cohort."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from resource import getrusage, RUSAGE_SELF
from time import perf_counter

from scripts.v22_guard_review import GuardReview
from scripts.v22_operational import digest, require
from tests.bench.v22_generated_reads import SOURCE, check_binding, checksum, classify, receipt_of


def legacy(row, directory, observer, write):
    game = row["game"]
    source, = SOURCE.glob(game+"-*.jsonl.gz")
    trace = directory/("events-"+source.name)
    summary = directory/"review-02"/game/"summary.json"
    require(checksum(source) == row["source"] and checksum(trace) == row["trace"] and
            checksum(summary) == row["report"], "different original schedule or dispatch")
    detail = json.loads(summary.read_bytes())
    steps = json.loads(summary.with_name("steps.json").read_bytes())
    require(digest(steps) == detail["commitments"] and len(steps) == row["events"], "shifted review")
    with gzip.open(source, "rb") as archive, gzip.open(trace, "rb") as tickets:
        for line in archive:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                observer.reset()
                ref, prior = receipt_of(packet, next(archive))
                continue
            if packet["kind"] != "dispatch":
                continue
            issued = json.loads(next(tickets))
            observer.prepare(ref, prior, packet["value"]["action"], issued["issue"])
            settled = json.loads(next(tickets))
            following, data = check_binding(packet, issued, settled, ref, next(archive))
            boundary = classify(prior, settled["event"], data)
            case = observer.settle(following, data, settled["result"], boundary)
            old = steps[case["step"]-1]
            require(old["event"] == following and old["before"] == ref and old["boundary"] == boundary and
                    (old.get("generated_reads") or {}).get("seal") == case.get("seal"), "different signed plan")
            write(case)
            ref, prior = following, data
        require(next(tickets, None) is None and len(observer.seen) == row["events"], "extra or missing issue")
    require(checksum(source) == row["source"] and checksum(trace) == row["trace"] and
            checksum(summary) == row["report"], "archive changed during observation")
    c = observer.counts
    old = Counter(detail["generated_reads"])
    require(c["primary"]+c["other"] == old["deletions"] and c["primary"] ==
            old["essential"]+old["replaced"]+old["unmeasured"] and c["groups"] == old["known"] and
            c["with_joint"] == old["joint"], "lost previously checked erase obligation")
    return dict(case="legacy", game=game, source=row["source"], schedule=row["report"],
                issued=row["trace"], commitments=detail["commitments"])


def menu(row, directory, observer, write):
    from scripts.v22_phase_trials import Log, event_key
    from tests.bench.v21_unseen_protocol import RESET
    game = row["game"].split("-")[0]
    trace = directory/(game+"-r01")/"paid.jsonl.gz"
    require(checksum(trace) == row["trace"], "different active trial")
    with gzip.open(trace, "rb") as raw:
        log = Log(raw, row["intent"], False)
        require(log.issue(0, RESET) is None, "unearned reset")
        before = log.link
        first = log.record(0, "reply")
        prior = dict(game_id="anonymous", guid="episode", **first)
        ref = event_key(before, 0, first)
        require(log.record(0, "settled")["anchor"] == ref, "unbound initial response")
        for i in range(1, row["menu"]["attempted"]+1):
            cmd = log.record(i, "menu")["proposal"]["command"]
            ticket = log.issue(i, cmd)
            observer.prepare(ref, prior, cmd, ticket["generated_reads"])
            before = log.link
            after = log.record(i, "reply")
            visible = dict(game_id="anonymous", guid="episode", **after)
            following = event_key(before, i, after)
            event = dict(event_id=following, before_ref=ref, sequence=i, action=ticket["action"])
            receipt = log.record(i, "settled")
            boundary = classify(prior, event, visible)
            require(receipt["boundary"] == boundary, "changed action boundary")
            write(observer.settle(following, visible, receipt["check"]["generated_reads"], boundary))
            ref, prior = following, visible
        require(log.finish() == row["chain"] and checksum(trace) == row["trace"], "partial or changed trial")
    return dict(case="menu", game=game, source=row["intent"], issued=row["trace"], commitments=row["chain"])


def line(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()+b"\n"


def observe(adapter, row, directory, output):
    start = perf_counter()
    observer = GuardReview()
    path = output/(row["game"].split("-")[0]+".jsonl.gz")
    with path.open("xb") as stream, gzip.GzipFile(filename="", fileobj=stream, mode="wb", mtime=0,
                                                compresslevel=3) as compressed:
        origin = adapter(row, directory, observer, lambda body: compressed.write(line(body)))
    result = dict(**origin, **observer.finish(), trace=checksum(path))
    path.with_name(result["game"]+".json").write_bytes(line(result))
    print(line(dict(game=origin["game"], seconds=round(perf_counter()-start, 3),
                    peak_kib=getrusage(RUSAGE_SELF).ru_maxrss, size=path.stat().st_size,
                    counts=result["counts"])).decode().strip(), flush=True)
    return result


def totals(results):
    tables, objects = defaultdict(Counter), defaultdict(Counter)
    counts = Counter()
    for r in results:
        counts.update(r["counts"])
        for key, values in r["effects"].items():
            tables[key].update(values)
        for key, values in r["objects"].items():
            objects[key].update(values)
    return dict(counts=counts, effects=tables, objects=objects)


def run(kind, directory, output, select=(), *, manifest=None):
    if kind == "legacy":
        from tests.bench.v22_phase_holdout import enrollment
        fixed = enrollment()
        require(checksum(directory/"counts.json") == fixed["old_schedule"], "changed original enrollment")
        rows = [r for r in fixed["cases"] if r["case"] == "legacy"]
        adapter = legacy
    elif kind == "menu":
        from tests.bench.v22_phase_menu_withdrawal import STUDY_RESULT, RESULT_STAMP
        require(checksum(STUDY_RESULT) == RESULT_STAMP, "changed active trial commitment")
        rows = json.loads(STUDY_RESULT.read_bytes())["cases"]
        adapter = menu
    elif kind == "ordinary":
        from tests.bench.v22_guard_ordinary import ordinary
        require(manifest and manifest.is_file(), "missing original source commitments")
        rows = json.loads(manifest.read_bytes())["cases"]
        adapter = ordinary
    else:
        raise ValueError("unavailable observation cohort")
    if select:
        rows = [r for r in rows if r["game"].split("-")[0] in select]
        require(len(rows) == len(select), "missing selection")
    require(rows and len({r["game"].split("-")[0] for r in rows}) == len(rows), "empty or repeated game")
    output.mkdir(parents=True)
    results = [observe(adapter, row, directory, output) for row in rows]
    summary = dict(case=kind, games=[r["game"] for r in results], selected=bool(select),
                   commitments=digest(results), **totals(results))
    (output/"summary.json").write_bytes(line(summary))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("legacy", "menu", "ordinary"))
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--select", nargs="+")
    parser.add_argument("--manifest", type=Path)
    opts = parser.parse_args()
    run(opts.kind, opts.directory, opts.output, opts.select, manifest=opts.manifest)
