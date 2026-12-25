"""Verify signed paths, phase provenance and per-dispatch outcomes. No SDK or predictor needed."""

from contextlib import contextmanager
from pathlib import Path
import argparse
import gzip
import json
import resource
import time

from tests.bench import v21_ordered_audit, v21_path_freeze, v21_path_metrics, v21_path_records
from tests.bench.v21_path_metrics import aggregate, review_game
from tests.bench.v21_path_records import check_order, verify
from tests.bench.v21_unseen_protocol import BATCHES, canonical, digest, require, save


@contextmanager
def archive(path):
    with path.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0, compresslevel=5) as out:
        yield lambda value: out.write(canonical(value) + b"\n")


def review(folder, experiment, ordered, dest):
    path = folder / "sealed.json"
    raw = digest(path)
    manifest = json.loads(path.read_bytes())
    batch = manifest["source"]["batch"]
    games = {}
    dest.mkdir()
    detail = dest / "starts.jsonl.gz"
    with archive(detail) as emit:
        def receive(name, rows):
            require(name not in games, "duplicated game")
            games[name] = review_game(name, rows, emit)
            print(batch, name, len(rows), flush=True)

        totals = verify(folder, experiment, ordered, receive)
    require(raw == digest(path), "changed seal")
    summary = aggregate(games.values())
    require(sum(summary["stops"].values()) == totals["dispatch"], "missing action")
    if not manifest["pilot"]:
        require(totals["dispatch"] == 7500 and len(games) == 25, "partial cohort")
    result = dict(batch=batch, source=manifest["source"], pilot=manifest["pilot"], records=totals,
                  starts=digest(detail), by_game=games, summary=summary)
    save(dest / "findings.json", result)
    return result


def run(experiment, ordered, dest, sources):
    started = time.perf_counter_ns()
    dest.mkdir(parents=True, exist_ok=False)
    combined, resources = {}, {}
    for folder in sources:
        sealed = json.loads((folder / "sealed.json").read_bytes())
        batch = sealed["source"]["batch"]
        require(batch in BATCHES and batch not in combined, "repeated cohort")
        checkpoint = time.perf_counter_ns()
        result = review(folder, experiment, ordered, dest / batch)
        combined[batch] = result
        resources[batch] = dict(elapsed_ns=time.perf_counter_ns() - checkpoint, seal=digest(folder / "sealed.json"),
                                findings=digest(dest / batch / "findings.json"),
                                raw_bytes=sum(p.stat().st_size for p in folder.iterdir()),
                                raw={k: sealed[k] for k in ("elapsed_ns", "child_maxrss_kib", "python_maxrss_kib")})
    require(combined, "empty review")
    full = set(combined) == set(BATCHES) and all(not entry["pilot"] for entry in combined.values())
    reference = next(iter(combined.values()))["source"]
    require(all(t["source"]["model"] == reference["model"] and t["source"]["policy"] == reference["policy"]
                for t in combined.values()), "cannot pool different predictors")
    summary = aggregate(row["summary"] for row in combined.values())
    save(dest / "summary.json", dict(complete=full, series={k: {field: row[field] for field in
         ("records", "summary", "pilot", "starts")} for k, row in combined.items()}, summary=summary))
    files = [Path(__file__), Path(check_order.__code__.co_filename),
             *(Path(mod.__file__) for mod in (v21_ordered_audit, v21_path_metrics, v21_path_records, v21_path_freeze))]
    save(dest / "resources.json", dict(series=resources, code={p.name: digest(p) for p in files},
         elapsed_ns=time.perf_counter_ns() - started, maxrss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
         summary=digest(dest / "summary.json")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("experiment", "ordered", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("sessions", nargs="+", type=Path)
    args = parser.parse_args()
    run(args.experiment, args.ordered, args.output, args.sessions)


if __name__ == "__main__":
    main()
